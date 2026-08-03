"""
Backtest Audit System v1.2 — 10 Gate Verification
====================================================
Run all gates to verify the backtest engine is trustworthy.

v1.2 方法论修正 (2026-08):
  B0-1  max_hold 改为时间单位 (24h = 4根6H bar), 与实盘 max_hold_hours 对齐
  B0-2  费率分腿: taker 0.05% / maker 0.02%, 与实盘订单类型对齐
  B0-3  资金费率建模 (保守 0.01%/8h)
  B1-1  信号直接调用 trading.signal_builder.build_signal — 与实盘物理同源
  B1-4  因子跨数据缺口污染 → 缺口 bar 信号置零并计数
  B2-1  默认数据起点前移至 2024-06-01, 报告披露宇宙选择与数据跨度
  B3-4  最小交易数硬门槛 (合计 >= 100)
  B3-5  Monte Carlo 改为 block bootstrap (保留自相关)
  B4-1  止损腿滑点 3x 放大
  B5-3  Gate4/7 双轨对账基于盯市账本, 不再同义反复
  B7-1  绩效基于逐 bar 盯市权益曲线 (MDD/Sharpe 不再虚高)
  B7-3  Gate8 新增随机入场基准 (策略须显著跑赢随机)
  Gate9 参数稳定性门槛硬化 (所有扰动组 PF>1 且 Sharpe>0)
  Gate10 (可选 --wf) 真 Walk-Forward Optimization

Usage:
    python validation/strategy/run_all.py
    python validation/strategy/run_all.py --coin BTC
    python validation/strategy/run_all.py --leverage 3 --wf
"""
import sys
from pathlib import Path as _Path
ROOT = str(_Path(__file__).resolve().parents[2])  # B8-2: 相对推导项目根, 不再硬编码盘符
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3, pandas as pd, numpy as np
from backtest.engine import SLTPEngine
# B1-1: 全系统唯一信号源 — 与实盘 alpha_engine 物理同源, 禁止本地复制实现
from trading.signal_builder import build_signal
from datetime import datetime
import argparse


# ============================================================
#  Data Loading (B8-2: DB 路径走统一解析链)
# ============================================================

def find_alpha_db() -> str:
    """与实盘同一解析链定位 alpha_os.db (config.settings → XNLH_DATA_DIR → ../data)。"""
    try:
        from trading.db import get_db_path
        return get_db_path('alpha_os.db')
    except Exception:
        candidates = [
            _Path(ROOT) / 'data' / 'alpha_os.db',
            _Path(ROOT).parent / 'data' / 'alpha_os.db',
        ]
        for c in candidates:
            if c.exists():
                return str(c)
        raise FileNotFoundError('alpha_os.db not found via any resolution chain')


def load_data(coins=None, start_date='2024-06-01'):
    """Load raw 1H OI + price data (与实盘数据源物理同源), 保留原始列供 build_signal 使用。"""
    if coins is None:
        coins = ['BTC', 'HYPE', 'ZEC']

    db_path = find_alpha_db()
    conn = sqlite3.connect(db_path)

    data = {}
    for coin in coins:
        ohlcv = pd.read_sql(
            'SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts',
            conn, params=(coin,)
        )
        oi = pd.read_sql(
            'SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts',
            conn, params=(coin,)
        )
        data[coin] = {'ohlcv_raw': ohlcv, 'oi_raw': oi}

    conn.close()

    # 生成默认参数 (lookback=24, threshold=20) 的 6H 信号数据
    for coin in coins:
        d6, gap_masked = make_d6(data[coin], coin, lookback=24, threshold=20)
        d6 = d6[d6.index >= start_date]
        data[coin]['d6'] = d6
        data[coin]['gap_masked'] = gap_masked
    return data


def make_d6(pack, coin, lookback=24, threshold=20):
    """B1-1: 直接调用实盘信号函数生成 6H 信号数据 (含 OHLC/oiv/chg/signal)。

    B1-4: 6H bar 之间存在数据缺口时, 该 bar 的 chg 跨越 >6h 计算被污染,
    其信号强制置零并计数上报。
    """
    d6 = build_signal(coin, pack['ohlcv_raw'], pack['oi_raw'], lookback, threshold)
    if d6 is None or d6.empty:
        return pd.DataFrame(), 0

    # B1-4: 缺口检测 — 相邻 6H bar 间隔 > 6h 表示前一根缺失, chg 被污染
    gaps = d6.index.to_series().diff() > pd.Timedelta(hours=6)
    gap_masked = int(gaps.sum())
    sig = d6['signal'].copy()
    sig[gaps.values] = 0
    d6['signal'] = sig.astype(int)
    return d6, gap_masked


def make_engine(leverage=1.0, **kwargs):
    """Create SLTPEngine with live-identical params (strategy_config v1.1 + v1.2 方法论)."""
    params = dict(
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        pos_size=0.33,
        fee_taker=0.0005,            # B0-2: 实盘市价/STOP_MARKET 均为 taker
        fee_maker=0.0002,            # B0-2: 实盘 TP 为 LIMIT reduceOnly maker
        slippage=0.0005,
        stop_slippage_mult=3.0,      # B4-1: 止损腿劣价放大
        funding_rate_per_8h=0.0001,  # B0-3: 保守资金费假设
        max_hold_hours=24,           # B0-1: 与实盘 max_hold_hours=24 物理一致 (4根6H)
        bar_hours=6,
        bars_per_year=1460, leverage=leverage,
    )
    params.update(kwargs)
    return SLTPEngine(**params)


def run_coin(engine, coin_data):
    """单币回测快捷入口: 返回 (stats, trades, equity)."""
    d6 = coin_data['d6']
    ohlcv = d6[['open', 'high', 'low', 'close']]
    return engine.run(ohlcv, d6['signal'])


# ============================================================
#  Gate 1: Data Integrity (含数据跨度与缺口披露)
# ============================================================

def gate1_data(data):
    results = []
    for coin, cd in data.items():
        df = cd['d6']
        issues = []
        ohlcv = df[['open', 'high', 'low', 'close']]

        dup = ohlcv.index.duplicated().sum()
        if dup > 0:
            issues.append(f'duplicates={dup}')

        nan = ohlcv.isna().sum().sum()
        if nan > 0:
            issues.append(f'nan={nan}')

        inf = np.isinf(ohlcv.select_dtypes(include=[np.number])).sum().sum()
        if inf > 0:
            issues.append(f'inf={inf}')

        bad = ((ohlcv['high'] < ohlcv['low']) | (ohlcv['high'] < ohlcv['open']) |
               (ohlcv['high'] < ohlcv['close']) | (ohlcv['low'] > ohlcv['open']) |
               (ohlcv['low'] > ohlcv['close'])).sum()
        if bad > 0:
            issues.append(f'bad_prices={bad}')

        factor_inf = np.isinf(df['factor']).sum() if 'factor' in df.columns else 0
        if factor_inf > 0:
            issues.append(f'factor_inf={factor_inf}')

        passed = len(issues) == 0
        # B2-1/B1-4: 数据跨度与缺口披露
        results.append({
            'coin': coin, 'passed': passed, 'issues': issues,
            'bars': len(df),
            'range': f'{df.index[0].date()} ~ {df.index[-1].date()}' if len(df) else 'N/A',
            'gap_masked_signals': cd.get('gap_masked', 0),
        })
    return results


# ============================================================
#  Gate 2: Signal Consistency
# ============================================================

def gate2_signal(data, engine):
    results = []
    for coin, cd in data.items():
        d6 = cd['d6']
        ohlcv = d6[['open', 'high', 'low', 'close']]
        signal = d6['signal']
        s, trades, _ = engine.run(ohlcv, signal)

        mismatches = 0
        for t in trades:
            sig_idx = t['entry_idx'] - 1
            if 0 <= sig_idx < len(signal) and signal.iloc[sig_idx] == 0:
                mismatches += 1

        slip = engine.slippage
        price_mismatches = 0
        for t in trades:
            if t['exit_type'] == 'force_close':
                continue
            open_price = ohlcv.iloc[t['entry_idx']]['open']
            if abs(t['entry_price'] - open_price) / open_price > slip + 0.001:
                price_mismatches += 1

        passed = mismatches == 0 and price_mismatches == 0
        results.append({
            'coin': coin, 'passed': passed,
            'trades': len(trades), 'signal_mismatches': mismatches,
            'price_mismatches': price_mismatches,
        })
    return results


# ============================================================
#  Gate 3: Execution Logic
# ============================================================

def gate3_execution(data, engine):
    results = []
    for coin, cd in data.items():
        d6 = cd['d6']
        ohlcv = d6[['open', 'high', 'low', 'close']]
        s, trades, _ = run_coin(engine, cd)
        tp_ok = 0
        tp_bad = 0
        slip = engine.slippage
        for t in trades:
            if t['exit_type'] == 'take_profit':
                if t['direction'] == 1:
                    tp_price = t['entry_price'] * (1 + engine.take_profit)
                    o = ohlcv.iloc[t['exit_idx']]['open']
                    # 跳空高开越过 TP → 按 open 成交 (真实且更优), 否则按 TP 价成交
                    expected = o * (1 - slip) if o >= tp_price else tp_price * (1 - slip)
                else:
                    tp_price = t['entry_price'] * (1 - engine.take_profit)
                    o = ohlcv.iloc[t['exit_idx']]['open']
                    expected = o * (1 + slip) if o <= tp_price else tp_price * (1 + slip)
                if abs(t['exit_price'] - expected) / expected < 0.002:
                    tp_ok += 1
                else:
                    tp_bad += 1

        passed = tp_bad == 0
        results.append({
            'coin': coin, 'passed': passed,
            'tp_verified': tp_ok, 'tp_failed': tp_bad,
        })
    return results


# ============================================================
#  Gate 4: Dual Ledger (B5-3: 盯市账本 vs 交易清算, 不再同义反复)
# ============================================================

def gate4_pnl(data, engine):
    results = []
    for coin, cd in data.items():
        s, trades, _ = run_coin(engine, cd)
        disc = s['discrepancy']
        passed = disc < 0.5  # v1.2: flat bar 相对偏差容忍 0.5%
        results.append({
            'coin': coin, 'passed': passed,
            'discrepancy_pct': disc,
            'trades': len(trades),
        })
    return results


# ============================================================
#  Gate 5: Random Trade Audit + B3-4 最小交易数硬门槛
# ============================================================

def gate5_trade(data, engine, n_sample=20, min_total_trades=100):
    results = []
    total_trades = 0
    for coin, cd in data.items():
        s, trades, _ = run_coin(engine, cd)
        total_trades += len(trades)

        np.random.seed(42)
        sample_idx = np.random.choice(len(trades), min(n_sample, len(trades)), replace=False) \
            if trades else []

        issues = 0
        for idx in sample_idx:
            t = trades[idx]
            if t['entry_idx'] > t['exit_idx']:
                issues += 1
            if not np.isfinite(t['return']):
                issues += 1
            if t['bars_held'] < 0:
                issues += 1

        results.append({
            'coin': coin,
            'sampled': len(sample_idx), 'issues': issues,
            'trades': len(trades),
        })

    # B3-4: 样本量不足 → 整体判定"样本不足, 不予结论" (不是 PASS)
    for r in results:
        r['passed'] = r['issues'] == 0 and total_trades >= min_total_trades
    return results, total_trades


# ============================================================
#  Gate 6: Stress Test (费率敏感性, 分腿同步放大)
# ============================================================

def gate6_stress(data, leverage=1.0):
    fee_levels = [0.0002, 0.0005, 0.001, 0.002, 0.005]
    sharpes = []

    for fee in fee_levels:
        eng = make_engine(leverage=leverage, fee_taker=fee, fee_maker=fee / 2.5, slippage=fee / 2)
        coin_sharpes = []
        for coin, cd in data.items():
            s, _, _ = run_coin(eng, cd)
            coin_sharpes.append(s['Sharpe'])
        sharpes.append(np.mean(coin_sharpes))

    monotonic = all(sharpes[i] >= sharpes[i + 1] for i in range(len(sharpes) - 1))
    nearly_monotonic = sum(1 for i in range(len(sharpes) - 1) if sharpes[i] < sharpes[i + 1]) <= 1

    passed = monotonic or nearly_monotonic
    return {
        'passed': passed,
        'fee_levels': [f'{f * 10000:.0f}bps' for f in fee_levels],
        'sharpes': [f'{s:+.3f}' for s in sharpes],
    }


# ============================================================
#  Gate 7: Independent Trade Recomputation (B5-3)
# ============================================================

def gate7_replay(data, engine):
    """独立重算 20% 抽样交易: 从 entry/exit 价格 + 费率字段重建 capital_return,
    与引擎输出比对 (容差 1e-6)。"""
    results = []
    for coin, cd in data.items():
        s, trades, _ = run_coin(engine, cd)
        np.random.seed(7)
        n_check = max(1, len(trades) // 5)
        idxs = np.random.choice(len(trades), min(n_check, len(trades)), replace=False) \
            if trades else []
        bad = 0
        for i in idxs:
            t = trades[i]
            gross = (t['exit_price'] / t['entry_price'] - 1) if t['direction'] == 1 \
                else -(t['exit_price'] / t['entry_price'] - 1)
            cap = (gross - t['fee_total'] - t['funding_paid']) * t['pos_size'] * t['leverage']
            if abs(cap - t['capital_return']) > 1e-6:
                bad += 1
        results.append({
            'coin': coin, 'passed': bad == 0,
            'checked': len(idxs), 'mismatch': bad,
        })
    return results


# ============================================================
#  Gate 8: Benchmark + Block Bootstrap MC + Random Baseline
# ============================================================

def _block_bootstrap(rets, block=28, n_iter=300, bars_per_year=1460, seed=42):
    """B3-5: circular block bootstrap — 保留收益自相关, 输出 Sharpe/MDD 分布。"""
    rng = np.random.default_rng(seed)
    n = len(rets)
    if n < block * 4:
        return None
    sharpes, mdds = [], []
    starts = rng.integers(0, n, size=(n_iter, (n + block - 1) // block))
    for s_idx in starts:
        sample = np.concatenate([rets[i:i + block] for i in s_idx])[:n]
        eq = np.cumprod(1 + sample)
        tot = eq[-1] - 1
        ann = (1 + tot) ** (bars_per_year / n) - 1 if tot > -1 else -1.0
        vol = np.std(sample) * np.sqrt(bars_per_year)
        sharpes.append((ann - 0.02) / vol if vol > 0 else 0.0)
        peak = np.maximum.accumulate(eq)
        mdds.append(((eq - peak) / peak).min())
    return {'sharpe_mean': float(np.mean(sharpes)),
            'sharpe_5pct': float(np.percentile(sharpes, 5)),
            'sharpe_95pct': float(np.percentile(sharpes, 95)),
            'mdd_median': float(np.median(mdds)),
            'mdd_5pct': float(np.percentile(mdds, 5))}


def _random_baseline(cd, engine_kwargs, n_iter=100, bars_per_year=1460, seed=0):
    """B7-3: 随机入场基准 — 同参数同出场规则下随机信号的 Sharpe 分布。"""
    d6 = cd['d6']
    ohlcv = d6[['open', 'high', 'low', 'close']]
    real_sig = d6['signal'].values
    density = (real_sig != 0).mean()
    rng = np.random.default_rng(seed)
    sharpes = []
    n = len(ohlcv)
    for k in range(n_iter):
        sig = np.zeros(n, dtype=int)
        fire = rng.random(n) < density
        sig[fire] = rng.choice([-1, 1], size=fire.sum())
        eng = SLTPEngine(**engine_kwargs)
        s, _, _ = eng.run(ohlcv, pd.Series(sig, index=ohlcv.index))
        sharpes.append(s['Sharpe'])
    return np.array(sharpes)


def gate8_benchmark(data, engine):
    results = []
    engine_kwargs = dict(
        fixed_sl=engine.fixed_sl, trailing_sl=engine.trailing_sl, take_profit=engine.take_profit,
        pos_size=engine.pos_size, fee_taker=engine.fee_taker, fee_maker=engine.fee_maker,
        slippage=engine.slippage, stop_slippage_mult=engine.stop_slippage_mult,
        funding_rate_per_8h=engine.funding_rate_per_8h,
        max_hold=engine.max_hold, bar_hours=engine.bar_hours,
        bars_per_year=engine.bars_per_year, leverage=engine.leverage,
    )
    mc_stats = {}
    for coin, cd in data.items():
        d6 = cd['d6']
        ohlcv = d6[['open', 'high', 'low', 'close']]

        # Buy & Hold
        bh = ohlcv['close'] / ohlcv['close'].iloc[0]
        bh_ret = bh.iloc[-1] - 1
        bh_ann = (1 + bh_ret) ** (1460 / len(bh)) - 1 if bh_ret > -1 else -1

        # MA20/60 benchmark
        ma20 = ohlcv['close'].rolling(20).mean()
        ma60 = ohlcv['close'].rolling(60).mean()
        ma_sig = pd.Series(0, index=ohlcv.index, dtype=int)
        ma_sig[ma20 > ma60] = 1
        ma_sig[ma20 < ma60] = -1
        eng_ma = make_engine(leverage=engine.leverage)
        s_ma, _, _ = eng_ma.run(ohlcv, ma_sig)

        # OI Factor
        s_oi, trades, eq = run_coin(engine, cd)

        # B3-5: block bootstrap on mark-to-market bar returns
        bar_rets = eq.pct_change().fillna(0).values
        mc = _block_bootstrap(bar_rets)

        # B7-3: random entry baseline
        baseline = _random_baseline(cd, engine_kwargs, n_iter=60, seed=len(coin))
        beats_random = s_oi['Sharpe'] > np.percentile(baseline, 95)

        results.append({
            'coin': coin,
            'passed': s_oi['Sharpe'] > s_ma['Sharpe'] and beats_random,
            'bh_ann': bh_ann, 'ma_sharpe': s_ma['Sharpe'], 'oi_sharpe': s_oi['Sharpe'],
            'random_95pct': float(np.percentile(baseline, 95)),
            'beats_random': bool(beats_random),
            'mdd': s_oi['MDD%'],
        })
        if mc:
            mc_stats[coin] = mc

    mc_passed = all(v['sharpe_5pct'] > -0.5 for v in mc_stats.values()) if mc_stats else True

    return {
        'coins': results,
        'block_bootstrap': mc_stats,
        'mc_passed': mc_passed,
    }


# ============================================================
#  Gate 9: Parameter Stability (B3-2: 门槛硬化)
# ============================================================

def gate9_stability(data, base_engine):
    """所有扰动组必须 PF>1 且 Sharpe>0 (旧版 std<2.0 恒过, 已废弃)。"""
    coin = list(data.keys())[0]
    cd = data[coin]
    d6 = cd['d6']
    ohlcv = d6[['open', 'high', 'low', 'close']]
    signal = d6['signal']

    results = {}

    def _stability(name, variants):
        sharpes, pfs = [], []
        for mk in variants:
            eng, sig = mk()
            s, _, _ = eng.run(ohlcv, sig)
            sharpes.append(s['Sharpe'])
            pfs.append(s['PF'])
        ok = all(p > 1.0 for p in pfs) and all(sh > 0 for sh in sharpes)
        results[f'{name}_sharpes'] = [round(x, 2) for x in sharpes]
        results[f'{name}_pass'] = bool(ok)
        return ok

    # Threshold (信号需按 threshold 重算 — 仍走 build_signal 物理同源)
    def _thr(pct):
        def mk():
            d6v, _ = make_d6(cd, coin, lookback=24, threshold=pct)
            d6v = d6v[d6v.index >= d6.index[0]]
            return make_engine(leverage=base_engine.leverage), d6v['signal']
        return mk
    _stability('threshold', [_thr(p) for p in [15, 17, 20, 23, 25]])

    # Max hold (时间单位)
    def _hold(h):
        def mk():
            return make_engine(leverage=base_engine.leverage, max_hold_hours=h), signal
        return mk
    _stability('hold', [_hold(h) for h in [12, 18, 24, 36, 48]])

    # Trailing SL
    def _trail(t):
        def mk():
            return make_engine(leverage=base_engine.leverage, trailing_sl=t), signal
        return mk
    _stability('trail', [_trail(t) for t in [0.02, 0.03, 0.04, 0.05, 0.06]])

    results['passed'] = results['threshold_pass'] and results['hold_pass'] and results['trail_pass']
    return results


# ============================================================
#  Gate 10 (可选): 真 Walk-Forward Optimization (B3-1)
# ============================================================

def gate10_wf_optimization(data, engine):
    """复用 validation.pipeline 的 WF-O 实现 (IS 网格寻优 → OOS 应用)。"""
    try:
        from validation.pipeline import UnifiedPipeline
    except Exception as e:
        return {'passed': False, 'error': f'pipeline import failed: {e}'}

    results = []
    ep = dict(
        fixed_sl=engine.fixed_sl, trailing_sl=engine.trailing_sl, take_profit=engine.take_profit,
        pos_size=engine.pos_size, fee_taker=engine.fee_taker, fee_maker=engine.fee_maker,
        slippage=engine.slippage, stop_slippage_mult=engine.stop_slippage_mult,
        funding_rate_per_8h=engine.funding_rate_per_8h,
        max_hold_hours=24, bar_hours=engine.bar_hours,
        bars_per_year=engine.bars_per_year, leverage=engine.leverage,
    )
    for coin, cd in data.items():
        d6 = cd['d6']
        pipe = UnifiedPipeline(engine_params=ep, wf_is_bars=480, wf_oos_bars=240,
                               wf_step=240, wf_min_windows=2, min_oos_trades=30)
        g = pipe._gate3(d6[['open', 'high', 'low', 'close']].reset_index(drop=True),
                        d6['chg'].reset_index(drop=True))
        results.append({'coin': coin, 'passed': g.passed, 'detail': g.detail})
    passed = sum(1 for r in results if r['passed']) >= max(1, len(results) * 2 // 3)
    return {'passed': passed, 'coins': results}


# ============================================================
#  Main: Run All Gates
# ============================================================

def run_audit(coins=None, leverage=1.0, start_date='2024-06-01', with_wf=False):
    if coins is None:
        coins = ['BTC', 'HYPE', 'ZEC']

    data = load_data(coins, start_date)
    engine = make_engine(leverage=leverage)

    print('=' * 60)
    print('  BACKTEST AUDIT SYSTEM v1.2')
    print(f'  Coins: {", ".join(coins)}  Leverage: {leverage}x')
    print(f'  Start: {start_date}')
    print('  ⚠️ B2-1: 宇宙为事后选定 (BTC/HYPE/ZEC), 结果含幸存者偏差,')
    print('     请结合扩展宇宙稳健性测试解读。')
    print('=' * 60)

    gates = []

    # Gate 1
    r = gate1_data(data)
    passed = all(g['passed'] for g in r)
    gates.append(('Data Integrity', passed, r))
    print(f'\n  Gate 1: Data Integrity        {"PASS" if passed else "FAIL"}')
    for g in r:
        print(f'    {g["coin"]}: {g["bars"]} bars [{g["range"]}] 缺口屏蔽信号={g["gap_masked_signals"]}'
              + (f' issues={g["issues"]}' if g['issues'] else ''))

    # Gate 2
    r = gate2_signal(data, engine)
    passed = all(g['passed'] for g in r)
    gates.append(('Signal Consistency', passed, r))
    print(f'  Gate 2: Signal Consistency    {"PASS" if passed else "FAIL"}')

    # Gate 3
    r = gate3_execution(data, engine)
    passed = all(g['passed'] for g in r)
    gates.append(('Execution Logic', passed, r))
    print(f'  Gate 3: Execution Logic       {"PASS" if passed else "FAIL"}')

    # Gate 4
    r = gate4_pnl(data, engine)
    passed = all(g['passed'] for g in r)
    gates.append(('Dual Ledger (M2M)', passed, r))
    print(f'  Gate 4: Dual Ledger (M2M)     {"PASS" if passed else "FAIL"}')
    for g in r:
        print(f'    {g["coin"]}: discrepancy={g["discrepancy_pct"]}%')

    # Gate 5
    r, total_trades = gate5_trade(data, engine)
    passed = all(g['passed'] for g in r)
    gates.append(('Random Trade + MinN', passed, r))
    print(f'  Gate 5: Random Trade + MinN   {"PASS" if passed else "FAIL"}  (total trades={total_trades})')

    # Gate 6
    r = gate6_stress(data, leverage)
    gates.append(('Stress Test', r['passed'], r))
    print(f'  Gate 6: Stress Test           {"PASS" if r["passed"] else "FAIL"}')
    print(f'    Fees: {r["fee_levels"]}')
    print(f'    Sharpes: {r["sharpes"]}')

    # Gate 7
    r = gate7_replay(data, engine)
    passed = all(g['passed'] for g in r)
    gates.append(('Independent Replay', passed, r))
    print(f'  Gate 7: Independent Replay    {"PASS" if passed else "FAIL"}')

    # Gate 8
    r = gate8_benchmark(data, engine)
    all_passed = all(g['passed'] for g in r['coins']) and r['mc_passed']
    gates.append(('Benchmark + MC + Random', all_passed, r))
    print(f'  Gate 8: Benchmark+MC+Random   {"PASS" if all_passed else "FAIL"}')
    for g in r['coins']:
        print(f'    {g["coin"]}: OI Sharpe={g["oi_sharpe"]:+.3f} vs MA={g["ma_sharpe"]:+.3f} '
              f'vs Random95={g["random_95pct"]:+.3f} beats_random={g["beats_random"]} MDD={g["mdd"]}%')
    for c, mc in r['block_bootstrap'].items():
        print(f'    {c} bootstrap: Sharpe[5%]={mc["sharpe_5pct"]:+.3f} '
              f'MDD median={mc["mdd_median"] * 100:.2f}% worst5%={mc["mdd_5pct"] * 100:.2f}%')

    # Gate 9
    r = gate9_stability(data, engine)
    gates.append(('Parameter Stability', r['passed'], r))
    print(f'  Gate 9: Parameter Stability   {"PASS" if r["passed"] else "FAIL"}')
    for k in ['threshold', 'hold', 'trail']:
        print(f'    {k}: sharpes={r[f"{k}_sharpes"]} pass={r[f"{k}_pass"]}')

    # Gate 10 (可选)
    if with_wf:
        r = gate10_wf_optimization(data, engine)
        gates.append(('WF Optimization', r['passed'], r))
        print(f'  Gate 10: WF Optimization      {"PASS" if r["passed"] else "FAIL"}')
        for g in r.get('coins', []):
            print(f'    {g["coin"]}: {g["detail"]}')

    # Summary
    total = len(gates)
    passed_count = sum(1 for _, p, _ in gates if p)
    print(f'\n{"=" * 60}')
    print(f'  RESULT: {passed_count}/{total} PASSED')
    print(f'{"=" * 60}')
    for name, p, _ in gates:
        print(f'  {name:<30s} {"PASS" if p else "FAIL"}')

    return gates


# ===========================================================
#  CLI
# ===========================================================

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Backtest Audit System v1.2')
    parser.add_argument('--coins', default='BTC,HYPE,ZEC', help='Comma-separated coins')
    parser.add_argument('--leverage', type=float, default=1.0, help='Leverage')
    # B2-2: 默认起点前移以覆盖更多市场状态 (原 CLI 默认 2025-12-01 仅约 8 个月)
    parser.add_argument('--start', default='2024-06-01', help='Start date')
    parser.add_argument('--wf', action='store_true', help='Run Gate 10 WF optimization (slow)')
    args = parser.parse_args()

    coins = args.coins.split(',')
    run_audit(coins=coins, leverage=args.leverage, start_date=args.start, with_wf=args.wf)
