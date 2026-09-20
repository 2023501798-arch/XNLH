"""
Integration Verify — 选股↔交易模块结合 + 数据库链路 全链验证 (本地, 零网络)
==========================================================================
验证链路:
  [A] 选股层   universe.db → AssetScore v2 select_pool → Top N 生产池
  [B] 数据层   stock_perp.db 每标的 K 线充足性 → market_store 写/读/单调性 roundtrip
  [C] 信号层   build_breakout_opening_signal (物理同源) 出信号
  [D] 执行层   RiskController.approve → OrderManager.process_intent → 合法订单
  [E] 状态层   trading/state.py 键值 roundtrip (peak/stop/last_signal)

用法: python quant/scripts/verify_integration.py [--pool 5]
退出码: 0 = 全链 PASS; 1 = 任一环节 FAIL
"""
import os
import sys
import tempfile

# GBK 控制台自守卫: 中文/符号打印不再因编码崩 (假 FAIL 根因)
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

HERE = os.path.dirname(os.path.abspath(__file__))
QUANT = os.path.dirname(HERE)
PROJECT = os.path.dirname(QUANT)
sys.path.insert(0, QUANT)
sys.path.insert(0, PROJECT)

# 数据目录以 config.paths 单一事实源为准 —— 旧回退硬编码 quant/data, 数据迁至
# 根 data/ 后该路径只剩 0 字节桩库, volume-gate 双源失败 → 全链假红。
try:
    from config.paths import DATA_DIR as _DATA_DIR
    os.environ.setdefault('XNLH_DATA_DIR', str(_DATA_DIR))
except Exception:
    pass

PASS, FAIL = [], []


def check(name, fn):
    try:
        detail = fn()
        PASS.append((name, detail))
        print(f'  [PASS] {name}' + (f' — {detail}' if detail else ''))
    except Exception as e:
        FAIL.append((name, f'{type(e).__name__}: {e}'))
        print(f'  [FAIL] {name} — {type(e).__name__}: {e}')


# ===== [A] 选股层 =====
def a_select_pool():
    from quant.universe.asset_score_v2 import select_pool
    from quant.universe.config import _DB_PATH
    import sqlite3
    conn = sqlite3.connect(_DB_PATH)
    row = conn.execute("SELECT MAX(eval_date) FROM asset_scores").fetchone()
    conn.close()
    if not row or not row[0]:
        raise RuntimeError('asset_scores 为空')
    pool = select_pool(row[0])
    if len(pool) < 3:
        raise RuntimeError(f'池子过小: {len(pool)}')
    syms = [p['symbol'] for p in pool]

    # 验收 note (2026-08-22): 自动为选出的标的装配交易配置 —
    # 精度三级回退 (symbols 表 → 价格推导 → 冻结默认), persist=False
    # 只更新内存, 让 [D] 执行层下单走正确 stepSize/precision。
    from trading.pool_bridge import sync_pool, to_base
    bases = [to_base(s) for s in syms]
    report = sync_pool(bases, persist=False)

    from trading.strategy_config import SYMBOL_CONFIG
    for b in bases:
        cfg = SYMBOL_CONFIG.get(b)
        if not cfg or cfg.get('step_size', 0) <= 0:
            raise RuntimeError(f'{b} 桥接装配失败: {cfg}')

    src = {SYMBOL_CONFIG[b].get('_source', '?') for b in bases}
    return f'{len(pool)} 标的 @ {row[0]}: {",".join(syms[:5])} | 精度来源 {sorted(src)}'
# select_pool 内部用 sqlite3.connect(db_path) 直连, 依赖 _DB_PATH 存在


# ===== [B] 数据层 =====
def _load_bars(symbol, n=400):
    import sqlite3
    from quant.universe.config import _STOCK_PERP_DB_PATH
    from quant.hl.symbols import get_symbol_resolver
    import pandas as pd
    conn = sqlite3.connect(_STOCK_PERP_DB_PATH)
    resolver = get_symbol_resolver()
    hl_sym = resolver.to_hl_symbol(symbol)
    clean = resolver.from_hl_symbol(symbol)
    candidates = list(dict.fromkeys([symbol, hl_sym, clean, f"{clean}USDT"]))

    # 1. 优先查 ohlcv_1h (hyperliquid_1h.db / alpha_os.db)
    try:
        placeholders = ','.join(['?' for _ in candidates])
        df = pd.read_sql(
            f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
            f"WHERE symbol IN ({placeholders}) ORDER BY ts DESC LIMIT ?",
            conn, params=candidates + [n])
        if not df.empty:
            conn.close()
            return df.iloc[::-1].reset_index(drop=True)
    except Exception:
        pass

    # 2. 兜底旧版 stock_perp.db ohlcv 表
    try:
        df = pd.read_sql(
            "SELECT ts, open, high, low, close, volume FROM ohlcv "
            "WHERE symbol=? AND interval='1h' ORDER BY ts DESC LIMIT ?",
            conn, params=(symbol, n))
        conn.close()
        return df.iloc[::-1].reset_index(drop=True)
    except Exception:
        conn.close()
        return pd.DataFrame()


def b_data_layer():
    from quant.data import market_store
    from quant.universe.config import _STOCK_PERP_DB_PATH
    # P# 修复 (2026-08-22 回炉): 删除原 __wrapped__ 死行 (普通函数无 __wrapped__, 恒为 None 且后续未使用)
    from quant.universe.asset_score_v2 import select_pool
    import sqlite3
    from quant.universe.config import _DB_PATH
    conn = sqlite3.connect(_DB_PATH)
    latest = conn.execute("SELECT MAX(eval_date) FROM asset_scores").fetchone()[0]
    conn.close()
    top = select_pool(latest)[0]['symbol']
    df = _load_bars(top)
    if len(df) < 200:
        raise RuntimeError(f'{top} 仅 {len(df)} 根 K 线 (<200)')
    # market_store roundtrip: 写临时库 → 读回 → 单调性
    tmp = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
    tmp.close()
    rows = [(r['ts'], top, r['open'], r['high'], r['low'], r['close'], r['volume'])
            for _, r in df.tail(50).iterrows()]
    written = market_store.upsert_klines(tmp.name, '1h', rows)
    back = market_store.get_latest_bars(tmp.name, '1h', top, 50)
    mono = market_store.assert_monotonic(tmp.name, top)
    os.unlink(tmp.name)
    if not mono:
        raise RuntimeError('roundtrip 后时序非单调')
    if written != len(back):
        raise RuntimeError(f'写入 {written} 读回 {len(back)}')
    return f'{top}: {len(df)} 根源K线, roundtrip {written} 行单调 ✓'


# ===== [C] 信号层 =====
def c_signal_layer():
    from quant.trading.signal_builder import build_breakout_opening_signal
    from quant.backtest.presets import BREAKOUT_V20_SIGNAL
    from quant.universe.asset_score_v2 import select_pool
    import sqlite3
    from quant.universe.config import _DB_PATH
    conn = sqlite3.connect(_DB_PATH)
    latest = conn.execute("SELECT MAX(eval_date) FROM asset_scores").fetchone()[0]
    conn.close()
    pool = select_pool(latest)
    signaled, checked = 0, 0
    for p in pool[:3]:
        df = _load_bars(p['symbol'])
        if len(df) < 72:
            continue
        checked += 1
        df['symbol'] = p['symbol']
        out = build_breakout_opening_signal(p['symbol'], df, **BREAKOUT_V20_SIGNAL)
        if out is not None and out['signal'].abs().sum() > 0:
            signaled += 1
    if checked == 0:
        raise RuntimeError('池内前 3 标的均无足够 K 线')
    return f'检查 {checked} 标的, {signaled} 个近 8 天有信号 (0 也合法, 不判失败)'


# ===== [D] 执行层 =====
def d_execution_layer():
    from trading.risk import RiskController
    from trading.order_manager import OrderManager
    from trading.models import PortfolioTarget, Direction
    from trading.strategy_config import register_symbol, SYMBOL_CONFIG

    rc = RiskController()
    om = OrderManager()
    results = []
    # 用池外已知可交易标的 + 池内首标的各走一遍风控→订单
    test_syms = ['SNDK']
    try:
        from quant.universe.asset_score_v2 import select_pool
        import sqlite3
        from quant.universe.config import _DB_PATH
        conn = sqlite3.connect(_DB_PATH)
        latest = conn.execute("SELECT MAX(eval_date) FROM asset_scores").fetchone()[0]
        conn.close()
        pool = select_pool(latest)
        if pool:
            test_syms.append(pool[0]['symbol'])
    except Exception:
        pass

    for sym in test_syms:
        # 若动态选股池标的未在静态 SYMBOL_CONFIG 中，从 symbols 注册表载入其真实精度并动态注册
        if sym not in SYMBOL_CONFIG:
            try:
                import sqlite3
                from quant.universe.config import _DB_PATH
                conn = sqlite3.connect(_DB_PATH)
                row = conn.execute(
                    "SELECT step_size, min_qty, min_cost, price_precision FROM symbols WHERE symbol=?",
                    (sym,)).fetchone()
                conn.close()
                if row:
                    register_symbol(sym, {
                        'weight': 0.2,
                        'step_size': float(row[0]) if row[0] is not None else 0.01,
                        'min_qty': float(row[1]) if row[1] is not None else 0.01,
                        'min_cost': float(row[2]) if row[2] is not None else 5.0,
                        'price_precision': int(row[3]) if row[3] is not None else 2,
                    })
                else:
                    register_symbol(sym, {
                        'weight': 0.2,
                        'step_size': 0.01,
                        'min_qty': 0.01,
                        'min_cost': 5.0,
                        'price_precision': 2,
                    })
            except Exception:
                pass

        target = PortfolioTarget(symbol=sym, direction=Direction.LONG, weight=0.25,
                                 score=1.0, confidence=0.8, alpha_name='integration_test')
        intents = rc.approve([target], current_positions={}, daily_pnl_pct=0,
                             total_capital=1000.0, available_margin=900.0)
        if not intents:
            raise RuntimeError(f'{sym} 被风控拒绝')
        intent = intents[0]
        order = om.process_intent(intent, current_price=100.0, capital=1000.0,
                                  positions={}, available_free_margin=900.0)
        if order is None:
            raise RuntimeError(f'{sym} 订单生成失败')
        results.append(f"{sym}: {order.direction.name} qty={order.quantity:.4f}")
    return '; '.join(results)


# ===== [E] 状态层 =====
def e_state_layer():
    from trading import state as st
    st.set_peak('TESTINT', 123.45)
    assert st.get_peak('TESTINT') == 123.45, 'peak roundtrip'
    st.set_stop('TESTINT', 97.13)
    assert abs(st.get_stop('TESTINT') - 97.13) < 1e-9, 'stop roundtrip'
    st.set_last_signal_period('TESTINT', '2026-08-22-d')
    assert st.get_last_signal_period('TESTINT') == '2026-08-22-d'
    st.delete_peak('TESTINT'); st.delete_stop('TESTINT')
    # P# 修复 (2026-08-22 回炉): 清理段补删 last_signal 键 — 清除 TESTINT 残留 (含旧版本运行遗留)
    st.delete_last_signal_period('TESTINT')
    assert (st.get_peak('TESTINT') is None and st.get_stop('TESTINT') is None
            and st.get_last_signal_period('TESTINT') is None)
    return 'peak/stop/last_signal 写读删 roundtrip ✓'


# ===== [F] 引擎可实例化 (smoke: 全模块 import 链) =====
def f_engine_import():
    from trading.engine import TradingEngine  # noqa: F401
    from trading.alpha_engine import AlphaEngine
    ae = AlphaEngine()
    return f'TradingEngine import ✓, AlphaEngine(db={os.path.basename(ae.db_path)})'


if __name__ == '__main__':
    print('=' * 70)
    print('  XNLH 集成验证 - 选股<->交易结合 + 数据库链路 (本地零网络)')
    print('=' * 70)
    check('[A] 选股层 select_pool', a_select_pool)
    check('[B] 数据层 K线+market_store roundtrip', b_data_layer)
    check('[C] 信号层 物理同源出信号', c_signal_layer)
    check('[D] 执行层 风控→订单', d_execution_layer)
    check('[E] 状态层 state.py roundtrip', e_state_layer)
    check('[F] 引擎 import 链 smoke', f_engine_import)
    print('=' * 70)
    print(f'  RESULT: {len(PASS)} PASS / {len(FAIL)} FAIL')
    sys.exit(1 if FAIL else 0)
