"""
Universe Engine — 每日运行入口
================================
Frozen Strategy + Adaptive Universe

Pipeline:
  1. Scanner: 扫描 Binance 股票永续合约 → 更新 symbols 表
  2. Rolling Engine: 30D/60D/90D 滚动回测 → SLTPEngine 物理同源
  3. Quality Scorer: 计算 Asset Quality Score (0~100)
  4. Registry: 状态机评估 + 滞后轮换
  5. Report: 生成 DAILY_UNIVERSE_REPORT

Usage:
    python -m quant.universe.run_daily              # 全流程
    python -m quant.universe.run_daily --scan-only   # 只扫描
    python -m quant.universe.run_daily --eval-only   # 只评估+评分+轮换+报告
"""
import sys
import os
from datetime import datetime, timezone

# 确保 quant 在 path
_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)
if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)

from .db import init_db, get_all_symbols, upsert_symbol, get_symbols_by_state
from .models import SymbolInfo
from .config import _STOCK_PERP_DB_PATH, KR_STOCK_CODES
from .rolling_engine import run_daily_evaluation
from .quality_scorer import run_scoring
from .registry import evaluate_transitions
from .report import generate_daily_report
import sqlite3


def step1_scan():
    """扫描 Binance 股票永续合约，同步到 symbols 表"""
    import requests
    from .db import get_conn

    print("=" * 70)
    print("  Step 1: Universe Scanner")
    print("=" * 70)

    # 从 stock_perp.db 读取已下载的标的
    if not os.path.exists(_STOCK_PERP_DB_PATH):
        print(f"  ⚠ stock_perp.db not found at {_STOCK_PERP_DB_PATH}")
        print(f"    Run selection/_download_perp_stocks.py first")
        return 0

    conn = sqlite3.connect(_STOCK_PERP_DB_PATH)

    # 从 Binance API 获取合约信息
    print("  Fetching Binance perpetual exchange info...")
    resp = requests.get('https://fapi.binance.com/fapi/v1/exchangeInfo', timeout=30)
    data = resp.json()
    binance_syms = {s['symbol']: s for s in data.get('symbols', [])}

    # 从 stock_perp.db 获取已有标的
    rows = conn.execute("SELECT symbol, base FROM symbols").fetchall()
    conn.close()

    added = 0
    updated = 0

    for row in rows:
        symbol = row[0]  # e.g. SNDKUSDT
        base = row[1]     # e.g. SNDK

        # 从 API 获取更精确信息
        bs = binance_syms.get(symbol, {})

        # 判断 session
        is_kr = base in KR_STOCK_CODES or bs.get('underlyingType') == 'KR_EQUITY'

        # 判断 stock_code (base asset without USDT)
        stock_code = base

        # 修复: listing_date 从 Binance 毫秒时间戳转为 ISO 字符串
        onboard = bs.get('onboardDate', 0)
        if onboard and isinstance(onboard, int) and onboard > 0:
            listing_date = datetime.fromtimestamp(onboard / 1000, tz=timezone.utc).strftime('%Y-%m-%d')
        else:
            listing_date = None

        # 打回#3 根治 (2026-08-22 验收): 从 exchangeInfo filters 解析精度四件套 —
        # 此前 symbols 表全部是 dataclass 默认值, 三级回退的第①级形同虚设。
        _flt = {f.get('filterType'): f for f in bs.get('filters', [])}
        _tick_s = str(_flt.get('PRICE_FILTER', {}).get('tickSize', '') or '')
        _tick_f = float(_tick_s) if _tick_s else 0.0
        _prec = (len(_tick_s.rstrip('0').split('.')[1])
                 if ('.' in _tick_s.rstrip('0')) else 0) if _tick_f > 0 else 0
        _step = float(_flt.get('LOT_SIZE', {}).get('stepSize', 0) or 0)
        _mnq = float(_flt.get('LOT_SIZE', {}).get('minQty', 0) or 0)
        _mnn = float(_flt.get('MIN_NOTIONAL', {}).get('notional', 0) or 0)

        info = SymbolInfo(
            symbol=symbol,
            base_asset=base,
            stock_code=stock_code,
            market='perp',
            listing_date=listing_date,
            status=bs.get('status', 'TRADING'),
            step_size=_step or 0.01,
            min_qty=_mnq or 0.01,
            min_cost=_mnn or 5.0,
            price_precision=_prec or 2,
        )

        # 检查是否已存在
        from .db import get_symbol_info
        existing = get_symbol_info(symbol)
        if existing:
            # 已存在, 不改状态
            # P# 修复 (2026-08-22 回炉): db.upsert_symbol 的 ON CONFLICT 更新列包含
            #   state/state_since, 而 info 默认 state='UNSEEN' — 原样 upsert 每次扫描都会把
            #   已有标的重置回 UNSEEN。先把 existing 的状态字段回填进 info 再 upsert。
            info.state = existing.get('state') or 'UNSEEN'
            info.state_since = existing.get('state_since')
            upsert_symbol(info)
            updated += 1
        else:
            # 新标的
            info.state = 'UNSEEN'
            upsert_symbol(info)
            added += 1

    print(f"  Added: {added}, Updated: {updated}, Total: {added + updated}")
    return added + updated


def step15_refresh_data():
    """选股数据保鲜 (2026-08-23): 评估前增量拉新 stock_perp + 新鲜度断言。

    fail-closed: 数据不新鲜 → 中止本次选股。宁可不选, 不吃旧数据 —
    stock_perp 原更新器 (_download_perp_stocks.py) 已不存在, 数据曾冻结
    在 2026-08-20 且无告警, 属 2026-07 事故起点模式。
    """
    from .data_refresh import refresh_stock_perp, assert_fresh
    n, failed = refresh_stock_perp()
    print(f'  新增 {n} 根 1H K线, 拉取失败标的 {len(failed)}')
    assert_fresh()
    print('  新鲜度断言通过: 全部标的 1H ≤36h')


def step2_evaluate():
    """滚动回测评估"""
    print("\n" + "=" * 70)
    print("  Step 2: Rolling Research Engine")
    print("=" * 70)
    run_daily_evaluation()


def step3_score():
    """计算 Asset Quality Score"""
    print("\n" + "=" * 70)
    print("  Step 3: Asset Quality Scorer")
    print("=" * 70)
    run_scoring()


def step35_v2_pipeline():
    """v2 冻结口径当日数据管线 (2026-08-22 验收, U-C1/U-C2 接线)

    1. 当日 Context 特征 (第三层 ATR 链式重排的数据源; 缺失时链式重排
       静默退化 P50 no-op — 旧管线从不计算, 冻结口径的第三层形同虚设)。
    2. 当日 compute_asset_scores → asset_scores 表, 供 select_pool 轮换取数。
    模块内部自带零前视截断 (特征只用 ts < T00:00 的 bar), 无前视风险。
    """
    print("\n" + "=" * 70)
    print("  Step 3.5: v2 Frozen Selector Pipeline (context + scores)")
    print("=" * 70)
    from .context_features import backfill_context_features
    from .asset_score_v2 import compute_asset_scores
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    backfill_context_features(eval_dates=[today])
    results = compute_asset_scores(today)
    print(f"  v2 scores computed: {len(results)} symbols (target date {today})")


def step4_rotate(force=False):
    """状态机评估 + 滞后轮换 (Phase 5: 接线 rotation_days 节流)

    冻结口径 Top5+14D 轮换 → 状态机评估每日期照跑(积累数据),
    但池子实际轮换动作按 rotation_days 节流 (上次轮换距今不足则跳过)。
    上次轮换日持久化在 universe.db:kv 表。
    """
    from .config import _DB_PATH, ASSET_SCORE_V2
    rotation_days = ASSET_SCORE_V2.get('rotation_days', 14)
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    conn = sqlite3.connect(_DB_PATH)
    conn.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")
    row = conn.execute("SELECT v FROM kv WHERE k='last_rotation_date'").fetchone()
    conn.commit()

    due = True
    if row and not force:
        try:
            last = datetime.strptime(row[0], '%Y-%m-%d')
            elapsed = (datetime.strptime(today, '%Y-%m-%d') - last).days
            if elapsed < rotation_days:
                print(f"\n{'='*70}\n  Step 4: Registry — ROTATION DEFERRED "
                      f"(rotation_days={rotation_days}, last={row[0]}, elapsed={elapsed}d)\n{'='*70}")
                due = False
        except ValueError:
            pass

    # P# 修复 (2026-08-22 回炉): 未到轮换日不再整体 return — 状态转换评估无条件执行,
    #   仅池子轮换动作(evaluate_transitions 内部的 _check_rotation 循环)受 due 节流,
    #   否则状态机最长 14 天不积累状态数据 (与 step4_rotate 文档声明的意图一致)。
    print("\n" + "=" * 70)
    print("  Step 4: Registry — State Machine + Rotation")
    print("=" * 70)
    transitions = evaluate_transitions(allow_rotation=due)
    print(f"\n  Transitions: {len(transitions)}")

    if not due:
        conn.close()
        return

    conn.execute("INSERT OR REPLACE INTO kv VALUES ('last_rotation_date', ?)", (today,))
    conn.commit()
    conn.close()


def step45_bridge():
    """选股池 → 交易模块 桥接 (2026-08-22 验收立项)

    把当前 PRODUCTION 池同步进交易配置 (等权分配, 精度三级回退解析)。
    失败不阻断管线, 但大声告警 — 配置不同步时交易侧继续按旧池运行,
    属可容忍的降级而非数据风险。引擎为重启装载制: 换池后由运维在
    安全时段(避开 14-16UTC)重启生效。
    """
    print("\n" + "=" * 70)
    print("  Step 4.5: Pool Bridge (universe -> trading)")
    print("=" * 70)
    try:
        from trading.pool_bridge import sync_pool, to_base
        from .config import _DB_PATH
        conn = sqlite3.connect(_DB_PATH)
        rows = conn.execute(
            "SELECT symbol FROM symbols WHERE state='PRODUCTION'").fetchall()
        conn.close()
        pool = sorted(to_base(r[0]) for r in rows)
        if not pool:
            print("  生产池为空, 跳过桥接")
            return
        from quant.data import market_store
        prices = {}
        for b in pool:
            try:
                px = market_store.get_latest_close(_STOCK_PERP_DB_PATH, b)
                if px:
                    prices[b] = px
            except Exception:
                pass
        report = sync_pool(pool, prices=prices, persist=True)
        print(f"  同步 {len(pool)} 标的: added={report['added']} "
              f"removed={report['removed']}")
        print("  引擎需在安全时段重启以装载新池 (避开 14-16UTC)")
    except Exception as e:
        print(f"  [PoolBridge] FAILED (非阻断): {type(e).__name__}: {e}")


def step5_report():
    """生成每日报告"""
    print("\n" + "=" * 70)
    print("  Step 5: Daily Universe Report")
    print("=" * 70)
    generate_daily_report()


def main():
    init_db()

    args = sys.argv[1:]
    scan_only = '--scan-only' in args
    eval_only = '--eval-only' in args
    force_rotate = '--force-rotate' in args
    skip_refresh = '--skip-refresh' in args  # 离线复盘/测试用: 跳过数据拉新

    print("=" * 70)
    print(f"  Universe Engine — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"  Frozen Strategy + Adaptive Universe")
    print("=" * 70)

    if scan_only:
        step1_scan()
        return

    if not eval_only:
        step1_scan()

    if not skip_refresh:
        print("\n" + "=" * 70)
        print("  Step 1.5: Data Refresh (选股前数据保鲜, fail-closed)")
        print("=" * 70)
        try:
            step15_refresh_data()
        except SystemExit:
            raise
        except Exception as e:
            print(f"\n  [FATAL] 选股数据保鲜失败 — 本次选股中止: {e}")
            sys.exit(1)

    step2_evaluate()
    step3_score()
    step35_v2_pipeline()
    step4_rotate(force=force_rotate)
    step45_bridge()
    step5_report()

    print("\n" + "=" * 70)
    print("  Done!")
    print("=" * 70)


if __name__ == '__main__':
    main()
