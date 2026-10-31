"""
Universe Engine — 每日运行入口
================================
Frozen Strategy + Adaptive Universe

Pipeline:
  1. Scanner: 扫描 Hyperliquid 股票永续合约 (HIP-2 DEX 标的) → 更新 symbols 表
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
    """扫描 Hyperliquid 股票/TradFi 永续合约，同步到 symbols 表"""
    import json
    from quant.hl.symbols import get_symbol_resolver
    from .db import get_symbol_info, upsert_symbol

    print("=" * 70)
    print("  Step 1: Hyperliquid Universe Scanner")
    print("=" * 70)

    resolver = get_symbol_resolver()
    meta_path = os.path.join(_QUANT_DIR, 'data', 'hl_meta.json')
    if not os.path.exists(meta_path):
        print(f"  ⚠ hl_meta.json not found at {meta_path}")
        return 0

    with open(meta_path, 'r', encoding='utf-8') as f:
        meta_data = json.load(f)

    symbols_meta = meta_data.get('symbols', {})
    hip2_stocks = {
        k: v for k, v in symbols_meta.items()
        if v.get('category') == 'hip2_stock' or k.startswith('XYZ-')
    }
    print(f"  Scanning {len(hip2_stocks)} Hyperliquid stock perp contracts from meta...")

    added = 0
    updated = 0

    for name, s in hip2_stocks.items():
        clean = resolver.from_hl_symbol(name)
        stock_code = clean
        base = clean

        sz_dec = int(s.get('sz_decimals', s.get('szDecimals', 2)))
        price_dec = int(s.get('price_decimals', max(0, 6 - sz_dec)))
        step = 10.0 ** (-sz_dec)
        status = 'DELISTED' if s.get('is_delisted') else 'TRADING'

        info = SymbolInfo(
            symbol=name,
            base_asset=base,
            stock_code=stock_code,
            market='perp',
            listing_date=None,
            status=status,
            step_size=step,
            min_qty=step,
            min_cost=10.0,
            price_precision=price_dec,
        )

        existing = get_symbol_info(name) or get_symbol_info(f"{clean}USDT") or get_symbol_info(clean)
        if existing:
            info.state = existing.get('state') or 'UNSEEN'
            info.state_since = existing.get('state_since')
            upsert_symbol(info)
            updated += 1
        else:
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

    # T-FIX-15 (fail-closed): 检查生产池标的拉新状态。
    # 若当前 PRODUCTION 或 trading_log.db pool_symbols 中有标的拉新失败，严禁带病计算，中止选股。
    if failed:
        from .db import get_symbols_by_state
        from quant.hl.symbols import get_symbol_resolver
        resolver = get_symbol_resolver()
        prod_symbols = {s['symbol'] for s in get_symbols_by_state('PRODUCTION')}
        try:
            from trading.db import get_connection
            with get_connection('trading_log.db') as t_conn:
                rows = t_conn.execute("SELECT symbol FROM pool_symbols").fetchall()
                prod_symbols.update(r[0] for r in rows)
        except Exception:
            pass

        norm_prod = set()
        for s in prod_symbols:
            norm_prod.add(s)
            norm_prod.add(resolver.to_hl_symbol(s))
            norm_prod.add(resolver.from_hl_symbol(s))
            norm_prod.add(s.replace('XYZ-', '').replace('USDT', ''))

        failed_pool = [sym for sym, err in failed if sym in norm_prod or resolver.from_hl_symbol(sym) in norm_prod]
        if failed_pool:
            msg = (f"[T-FIX-15] 生产池关键标的拉新失败: {failed_pool} — "
                   f"中止选股 (fail-closed, 拒绝带病计算)")
            print(f"CRITICAL: {msg}")
            try:
                from trading.alert import TelegramAlert
                TelegramAlert().error(msg)
            except Exception:
                pass
            raise RuntimeError(msg)
        else:
            print(f"  WARNING: 非生产池标的拉取失败 ({len(failed)} 个): {[f[0] for f in failed[:5]]}...")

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
    pending = conn.execute("SELECT v FROM kv WHERE k='rotation_bridge_pending'").fetchone()
    if pending:
        import json
        decision = json.loads(pending[0])
        current = sorted(s['symbol'] for s in get_all_symbols() if s.get('state') == 'PRODUCTION')
        conn.close()
        if current != decision['pool']:
            raise RuntimeError('Pending rotation pool changed; refusing to bridge a different decision')
        print('  [rotate] Pending bridge: retry the frozen pool without rotating again')
        return True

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
        return False

    # 2026-08-24 复审修复 (P1): 轮换戳只在池子真实收敛到 v2 目标时才写 —
    # 旧逻辑 due=True 无条件盖戳, registry 内部 fail-safe 吞掉选股失败也照盖,
    # 池子最长静默冻结 28 天且无告警。未收敛 → 不盖章 + Telegram 告警, 次日重试。
    prod_after = {s['symbol'] for s in get_all_symbols() if s.get('state') == 'PRODUCTION'}
    try:
        from .asset_score_v2 import compute_asset_scores
        states_now = {s['symbol']: s.get('state', 'UNSEEN') for s in get_all_symbols()}
        non_promotable = ('QUARANTINE', 'DECAY')
        pool_sz = int(ASSET_SCORE_V2.get('production_pool_size', 5))
        cands = compute_asset_scores(today, pool_size=50)
        eligible = [r for r in cands if states_now.get(r['symbol']) not in non_promotable or r['symbol'] in prod_after]
        target = {r['symbol'] for r in eligible[:pool_sz]}
    except Exception as sel_err:
        target = None
        print(f'  [rotate] 目标池复核失败 ({sel_err}) — 视为未收敛')

    converged = (target is not None and prod_after == target)
    if converged:
        import json
        decision = json.dumps({'date': today, 'pool': sorted(prod_after)})
        conn.execute("INSERT OR REPLACE INTO kv VALUES ('rotation_bridge_pending', ?)", (decision,))
        conn.commit()
        print(f"  轮换已收敛到 v2 目标池，等待桥接提交 {today}")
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
    if not converged:
        raise RuntimeError('Rotation did not converge; no completion stamp written')
    return True


def _finish_rotation_bridge():
    """Stamp only after the frozen registry pool has been committed to the trading pool."""
    import json
    from .config import _DB_PATH
    with sqlite3.connect(_DB_PATH) as conn:
        pending = conn.execute("SELECT v FROM kv WHERE k='rotation_bridge_pending'").fetchone()
        if not pending:
            raise RuntimeError('Bridge succeeded but pending rotation decision is missing')
        decision = json.loads(pending[0])
        current = sorted(s['symbol'] for s in get_all_symbols() if s.get('state') == 'PRODUCTION')
        if current != decision['pool']:
            raise RuntimeError('Registry pool changed during bridge; refusing completion stamp')
        conn.execute("INSERT OR REPLACE INTO kv VALUES ('last_rotation_date', ?)", (decision['date'],))
        conn.execute("DELETE FROM kv WHERE k='rotation_bridge_pending'")


def step45_bridge():
    """选股池 → 交易模块 桥接 (2026-08-22 验收立项; 2026-08-23 审计修复)

    把当前 PRODUCTION 池同步进交易配置 (等权分配, 精度三级回退解析)。
    返回 True/False 由主流程检查并决定是否提交轮换日期 (桥接失败已推 Telegram; 引擎维持旧池运行,
    由整点热切换机制在写入成功后自动装载, 不依赖任何重启握手)。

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
        from quant.hl.symbols import get_symbol_resolver
        resolver = get_symbol_resolver()
        from .config import _DB_PATH
        conn = sqlite3.connect(_DB_PATH)
        rows = conn.execute(
            "SELECT symbol FROM symbols WHERE state='PRODUCTION'").fetchall()
        conn.close()
        pool = sorted(dict.fromkeys(resolver.from_hl_symbol(r[0]) for r in rows))
        if not pool:
            print("  生产池为空 — 不写握手标记 (守卫将推迟重启)")
            _alert_bridge_fail('PRODUCTION 池为空')
            return False
        # 价格提示: 优先查 hyperliquid_1h.db ohlcv_1h
        prices = {}
        for b in pool:
            try:
                c2 = sqlite3.connect(_STOCK_PERP_DB_PATH)
                hl_sym = resolver.to_hl_symbol(b)
                row2 = c2.execute(
                    'SELECT close FROM ohlcv_1h WHERE symbol=? OR symbol=? '
                    'ORDER BY ts DESC LIMIT 1',
                    (hl_sym, b)).fetchone()
                if not row2:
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
        print("  引擎将在下个整点周期自动热装载新池 (无需重启)")
        return True
    except Exception as e:
        print(f"  [PoolBridge] FAILED: {type(e).__name__}: {e}")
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

    判定与执行均已接线: Rust 引擎 (engine.rs:330 check_breadth_gate →
    gate.rs 读 kv.breadth_gate_state) 已据此拦截开仓, 不再是"仅记录+告警"。
    fail-closed: 判定 FAIL (数据/覆盖不足) 不覆盖上周状态。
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
    # CON-002 §4.3: Live execution code MUST acquire process lock (flock) on the first line.
    lock_file = None
    lock_path = os.environ.get('XNLH_RUN_DAILY_LOCK', '/tmp/xnlh_run_daily.lock')
    try:
        import fcntl
        lock_file = open(lock_path, 'w')
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (ImportError, AttributeError):
        pass  # Non-Unix environments (Windows dev)
    except (BlockingIOError, OSError) as e:
        print(f"  [FATAL] Another instance of run_daily is already running (locked at {lock_path}): {e}")
        sys.exit(1)

    init_db()

    args = sys.argv[1:]
    scan_only = '--scan-only' in args
    eval_only = '--eval-only' in args
    force_rotate = '--force-rotate' in args
    skip_refresh = '--skip-refresh' in args  # 离线复盘/测试用: 跳过数据拉新
    # 2026-09-19: 只跑选股数据管线 (step1~step35), 轮换决策与写池交给 xnlh-ops rotate。
    # 背景: Rust 侧只移植了决策层 (三层打分 + 状态机 + 写池), 数据层
    # (rolling_eval / asset_scores / context_features 三张表) 仍由 Python 计算。
    # 没有它, Rust rotate 读到的三张表会一直停在最后一次 Python 运行日。
    data_only = '--data-only' in args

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

    if data_only:
        print("\n" + "=" * 70)
        print("  [DataOnly] 选股数据管线完成 (rolling_eval / asset_scores / context_features)")
        print("  轮换决策与写池交给 xnlh-ops rotate (本进程不碰生产池)")
        print("=" * 70)
        return

    due_rotate = step4_rotate(force=force_rotate)
    if due_rotate:
        if not step45_bridge():
            print("  [FATAL] Rotation bridge failed; decision remains pending for retry")
            if lock_file is not None:
                lock_file.close()
            sys.exit(1)
        _finish_rotation_bridge()
    else:
        print("\n  [Bridge] 非轮换周 (due=False) — 跳过 pool_bridge, 生产池维持物理冻结")
    step46_breadth_gate()
    step5_report()

    print("\n" + "=" * 70)
    print("  Done!")
    print("=" * 70)
    if lock_file is not None:
        lock_file.close()


if __name__ == '__main__':
    # Dispatch explicit offline commands before the production lock/global DB initialization.
    if len(sys.argv) > 1 and sys.argv[1] in (
            'catalog-prepare', 'catalog-readiness', 'catalog-evaluate'):
        from quant.universe.catalog_pipeline import run_cli
        raise SystemExit(run_cli(sys.argv[1:]))
    main()
