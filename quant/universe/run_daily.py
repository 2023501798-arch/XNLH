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
    from .data_refresh import refresh_stock_perp, assert_fresh, _fetch_listed_symbols, refresh_alpha_os
    listed = None
    try:
        listed = _fetch_listed_symbols()
        print(f'  在市标的 (TRADING): {len(listed)}')
    except Exception as e:
        # 获取失败不豁免任何人 (保守方向), 但要说明本次断言口径
        print(f'  WARNING: exchangeInfo 获取失败, 本次无退市豁免: {e}')
    n, failed = refresh_stock_perp(listed=listed)
    print(f'  新增 {n} 根 1H K线, 拉取失败标的 {len(failed)}')
    assert_fresh(listed=listed)
    print('  新鲜度断言通过: 全部在市标的 1H ≤36h')

    # alpha_os 全宇宙保鲜 (2026-09-03, 面包度门禁数据源): 失败不中止选股
    # (选股不依赖此库), 但必须告警 — 门禁周二判定依赖它的新鲜度。
    try:
        n_ao, failed_ao = refresh_alpha_os()
        print(f'  alpha_os 全宇宙新增 {n_ao} 根 1H K线, 失败 {len(failed_ao)} 标的')
    except Exception as e:
        print(f'  WARNING: alpha_os 全宇宙拉新失败 (门禁数据将陈旧): {e}')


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

    # 2026-08-24 复审修复 (P1): 轮换戳只在池子真实收敛到 v2 目标时才写 —
    # 旧逻辑 due=True 无条件盖戳, registry 内部 fail-safe 吞掉选股失败也照盖,
    # 池子最长静默冻结 28 天且无告警。未收敛 → 不盖章 + Telegram 告警, 次日重试。
    prod_after = {s['symbol'] for s in get_all_symbols() if s.get('state') == 'PRODUCTION'}
    try:
        from .asset_score_v2 import select_pool
        target = {r['symbol'] for r in select_pool(
            today, pool_size=int(ASSET_SCORE_V2.get('production_pool_size', 5)))}
    except Exception as sel_err:
        target = None
        print(f'  [rotate] 目标池复核失败 ({sel_err}) — 视为未收敛')

    converged = (target is not None and prod_after == target)
    if converged:
        conn.execute("INSERT OR REPLACE INTO kv VALUES ('last_rotation_date', ?)", (today,))
        conn.commit()
        print(f"  轮换已收敛到 v2 目标池, 盖章 {today}")
    else:
        try:
            from trading.alert import TelegramAlert
            TelegramAlert().error(
                f'[rotation] 周二轮换未收敛 (生产={sorted(prod_after)} vs 目标={sorted(target) if target is not None else "?"}) '
                f'— 已跳过盖章; 选股 cron 为周频, 下次自动尝试=下周二 12:00 UTC, '
                f'如需立即重试请手动运行 python -m quant.universe.run_daily')
        except Exception:
            pass
        print("  [rotate] 未收敛 — 不盖章 (防静默冻结), 已推 Telegram; 下次自动尝试=下周二")
    conn.close()


def step45_bridge():
    """选股池 → 交易模块 桥接 (2026-08-22 验收立项; 2026-08-23 审计修复)

    把当前 PRODUCTION 池同步进交易配置 (等权分配, 精度三级回退解析)。
    返回 True/False — main() 据此写轮换握手标记 (_server_rotation_guard
    只在当日标记存在时才重启引擎装载新池)。

    2026-08-23 审计修复:
      1. 价格提示直查 stock_perp.ohlcv (FULL 名键): 旧 market_store 路径
         表名/键名双错位恒空转, 二级精度回退生产不可达;
      2. sync_pool 原子化后失败向上抛 — 本函数捕获并推 Telegram,
         不再只 print (stdout 无人订阅)。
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
            print("  生产池为空 — 不写握手标记 (守卫将推迟重启)")
            _alert_bridge_fail('PRODUCTION 池为空')
            return False
        # 价格提示: stock_perp 以 FULL 名 ('AAOIUSDT') 为键, 1H 最新收盘价
        prices = {}
        for b in pool:
            try:
                c2 = sqlite3.connect(_STOCK_PERP_DB_PATH)
                row2 = c2.execute(
                    'SELECT close FROM ohlcv WHERE symbol=? AND interval=? '
                    'ORDER BY ts DESC LIMIT 1',
                    (b.upper() + 'USDT', '1h')).fetchone()
                c2.close()
                if row2 and row2[0]:
                    prices[b] = float(row2[0])
            except Exception:
                pass
        report = sync_pool(pool, prices=prices, persist=True)
        print(f"  同步 {len(pool)} 标的: added={report['added']} "
              f"removed={report['removed']}")
        print("  引擎需在安全时段重启以装载新池 (避开 14-16UTC)")
        return True
    except Exception as e:
        print(f"  [PoolBridge] FAILED (非阻断): {type(e).__name__}: {e}")
        _alert_bridge_fail(f'{type(e).__name__}: {str(e)[:150]}')
        return False


def _alert_bridge_fail(reason):
    """桥接失败推送 Telegram (2026-08-23 审计修复): 引擎将继续按旧池运行,
    若不吭声, 换池日静默滞留旧池两周无人知。"""
    try:
        from trading.alert import TelegramAlert
        TelegramAlert().error(f'[pool] 周二选股桥接失败, 引擎将维持旧池: {reason}')
    except Exception:
        pass


def _load_env_for_alert():
    """cron 环境无 TELEGRAM_* 变量 — 从 .env 自加载 (heartbeat_real 同款)。

    手动 KEY=VALUE 解析, 不引依赖; 已存在的环境变量不覆盖。
    """
    if os.environ.get('TELEGRAM_BOT_TOKEN'):
        return
    for path in (os.path.join(_PROJECT_DIR, '.env'),
                 '/opt/xnlh/.env'):
        try:
            with open(path, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        k, v = line.split('=', 1)
                        os.environ.setdefault(k.strip(), v.strip())
            if os.environ.get('TELEGRAM_BOT_TOKEN'):
                return
        except Exception:
            continue


def step46_breadth_gate():
    """Step 4.6: 面包度门禁周二自动判定 (2026-09-03 上线, BREADTH_GATE_20260903)

    选股完成后 (step15 已保全宇宙) 判定见顶拐点门禁, 结果写 universe.db
    kv.breadth_gate_state + Telegram 周报; 新触发 / "门禁只保一次"到期 /
    判定 FAIL 均推送告警。

    判定自动化 ≠ 执行自动化: 引擎是否读此状态拦截开仓待 09-23 判决会裁决
    (底稿 §六) — 当前为判定+记录+告警, 引擎行为不变。fail-closed: 判定
    FAIL (数据/覆盖不足) 不覆盖上周状态。
    """
    import json
    import importlib.util
    print("\n" + "=" * 70)
    print("  Step 4.6: Breadth Gate Judgment (周二空窗自动判定)")
    print("=" * 70)
    cb_path = os.path.join(_QUANT_DIR, 'scripts', 'check_breadth.py')
    spec = importlib.util.spec_from_file_location('check_breadth_mod', cb_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    res = mod.judge()
    state = res['state']

    try:
        from .config import _DB_PATH
        conn = sqlite3.connect(_DB_PATH)
        if state != 'FAIL':
            conn.execute(
                'INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)',
                ('breadth_gate_state', json.dumps(res, ensure_ascii=False)))
            conn.execute(
                'INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)',
                ('breadth_gate_judged_at',
                 datetime.now(timezone.utc).isoformat()))
            conn.commit()
        conn.close()
    except Exception as e:
        print(f'  WARNING: breadth_gate 状态写 kv 失败: {e}')

    # 引擎镜像: 同步写入 trading_log.db shadow_state (引擎每周期读的位置)。
    # 引擎接线 (2026-09-03 用户指令): ON → 引擎跳过信号生成, 持仓/风控照管。
    if state != 'FAIL':
        try:
            from trading import state as _tst
            _tst.set_value(
                'trading_log.db', _tst.K_BREADTH_GATE_STATE,
                json.dumps(res, ensure_ascii=False))
            print('  引擎镜像已同步 (trading_log.shadow_state)')
        except Exception as e:
            print(f'  WARNING: 引擎镜像同步失败 (引擎将继续用上周状态): {e}')
            try:
                _load_env_for_alert()
                from trading.alert import TelegramAlert
                TelegramAlert().error(
                    f'[breadth] 门禁状态镜像到引擎失败: {e} — 引擎将沿用上次写入状态, 人工检查')
            except Exception:
                pass
    elif state == 'FAIL':
        # fail-closed: 判定失败不覆盖镜像 — 引擎沿用上次写入的状态
        print('  判定 FAIL — 引擎镜像保留上次写入 (fail-closed)')

    # 管线日志摘要
    if state == 'FAIL':
        print(f"  [FAIL] 面包度不可判: {res['reason']} — 保留上周状态")
    else:
        print(f"  B_now={res['b_now'] * 100:.0f}% (7d {res['b_ref_7d'] * 100:.0f}%, "
              f"{res['drop_pp']:+.0f}pp) | 状态: {state} | 当日新触发: {res['new_trigger']}")
        if state == 'ON' and res['cycle']:
            c = res['cycle']
            print(f"    活跃周期: 自 {c['trigger']} 触发, 周期最低 B={c['min_b'] * 100:.0f}%")

    # Telegram 周报 (判定自动化上线后唯一的例行推送渠道)
    try:
        _load_env_for_alert()
        from trading.alert import TelegramAlert
        if state == 'FAIL':
            TelegramAlert().error(f'[breadth] 周二门禁判定 FAIL: {res["reason"]} — 状态保留上周, 人工介入')
        else:
            lines = [f'📊 <b>面包度门禁周二判定</b>',
                     f'检查日: {res["day"]} (数据截止 {res["asof"]})',
                     f'B_now = {res["b_now"] * 100:.0f}% (7天前 {res["b_ref_7d"] * 100:.0f}%, 变化 {res["drop_pp"]:+.0f}pp)',
                     f'状态: <b>{"🚨 ON (开仓窗关)" if state == "ON" else "✅ OFF (开仓窗正常)"}</b>']
            if state == 'ON' and res['cycle']:
                c = res['cycle']
                lines.append(f'活跃周期: 自 {c["trigger"]} 触发 (周期最低 B={c["min_b"] * 100:.0f}%)')
                if res['needs_human']:
                    lines.append('⚠ <b>活跃超 7 天无恢复 — "门禁只保一次" 到期, 需人工重判</b>')
            TelegramAlert().send('\n'.join(lines))
    except Exception as e:
        print(f'  WARNING: breadth_gate Telegram 推送失败: {e}')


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
    _bridge_ok = step45_bridge()
    step46_breadth_gate()
    step5_report()

    # 2026-08-23 审计修复: 轮换握手标记 — _server_rotation_guard 只在
    # 当日标记存在时才重启引擎装载新池; 选股管线失败/超时 → 不重启
    # (引擎继续按旧池安全运行) 并由守卫推送 Telegram, 消灭"12:30 盲切旧池"窗。
    if _bridge_ok:
        try:
            from .config import _DB_PATH as _udb
            _conn = sqlite3.connect(_udb)
            _conn.execute(
                'INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)',
                ('last_bridge_ok', datetime.now(timezone.utc).isoformat()))
            _conn.commit()
            _conn.close()
            print("  轮换握手标记已写入 (kv.last_bridge_ok)")
        except Exception as e:
            print(f"  WARNING: 轮换握手标记写入失败 (守卫将推迟重启): {e}")

    print("\n" + "=" * 70)
    print("  Done!")
    print("=" * 70)


if __name__ == '__main__':
    main()
