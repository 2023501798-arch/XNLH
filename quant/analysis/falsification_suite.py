"""
XNLH 策略证伪测试套件 (Falsification Suite)
============================================
8 个独立测试，目标是证伪策略，而非证实。
如果策略通过了所有测试，才有资格认为它不是过拟合。

测试清单:
  1. 随机信号基线对照      — 1000 组随机信号 vs 策略 Sharpe
  2. Deflated Sharpe Ratio — 多重检验校正 (López de Prado)
  3. 最佳期间排除测试      — 去掉最赚钱月，策略是否还盈利
  4. Purged Walk-Forward  — 清洗交叉验证，杜绝数据泄漏
  5. Regime 分割测试       — 牛/熊/震荡分别验证
  6. 信号延迟敏感性        — 延迟 1/2/3 根 bar，alpha 是否存活
  7. 噪声注入鲁棒性        — 因子值加 5%/10%/20% 噪声
  8. 交易成本升级测试      — 费用递增直到策略崩溃

用法:
  python analysis/falsification_suite.py
  python analysis/falsification_suite.py --start 2025-06-01 --end 2026-07-31
  python analysis/falsification_suite.py --tests 1 2 3  # 只跑指定测试
"""
import sys
import os
import argparse
import sqlite3
import warnings
from datetime import datetime, timezone

sys.stdout.reconfigure(encoding='utf-8')

warnings.filterwarnings('ignore')

# ── Path setup ──────────────────────────────────────────────────
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import pandas as pd
import numpy as np
from scipy import stats
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

# ── Config ──────────────────────────────────────────────────────
SYMBOLS = ['BTC', 'HYPE', 'ZEC']
WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}
LOOKBACK = 24
THRESHOLD = 20
SL = 0.05
TP = 0.05
TRAIL = 0.04
FEE = 0.0005
SLIPPAGE = 0.0001
POS_SIZE = 0.40
MAX_HOLD = 4  # 4 x 6H = 24h
CAPITAL = 547.0


def find_db():
    # 优先本地路径，服务器路径放最后
    for p in [os.path.join(_ROOT, 'data', 'alpha_os.db'),
              os.path.join(_ROOT, '..', 'data', 'alpha_os.db'),
              'd:/XNLH/data/alpha_os.db',
              '/opt/xnlh/data/alpha_os.db']:
        if os.path.exists(p):
            return p
    raise FileNotFoundError("alpha_os.db not found")


def load_data(db_path, symbols, start, end):
    warmup = (pd.Timestamp(start) - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
    end_str = (pd.Timestamp(end) + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    sym_filter = ' OR '.join(f"symbol LIKE '%{s}%'" for s in symbols)
    conn = sqlite3.connect(db_path)
    ohlcv = pd.read_sql_query(
        f"SELECT * FROM ohlcv_1h WHERE ts >= '{warmup}' AND ts < '{end_str}' AND ({sym_filter})", conn)
    oi = pd.read_sql_query(
        f"SELECT * FROM open_interest WHERE ts >= '{warmup}' AND ts < '{end_str}' AND ({sym_filter})", conn)
    conn.close()
    return ohlcv, oi


def make_engine(fee=None, slippage=None, max_hold=None, sl=None, tp=None, trail=None):
    return SLTPEngine(
        fixed_sl=sl or SL,
        trailing_sl=trail or TRAIL,
        take_profit=tp or TP,
        fee=fee or FEE,
        slippage=slippage or SLIPPAGE,
        pos_size=POS_SIZE,
        leverage=1.0,
        max_hold=max_hold or MAX_HOLD,
    )


def run_strategy_backtest(ohlcv_raw, oi_raw, symbols=None, engine=None, start=None, end=None):
    """运行标准策略回测，返回 (metrics_dict, all_trades, all_d6)。"""
    symbols = symbols or SYMBOLS
    engine = engine or make_engine()
    all_trades = []
    all_d6 = {}

    for sym in symbols:
        d6 = build_signal(sym, ohlcv_raw, oi_raw, LOOKBACK, THRESHOLD)
        if d6 is None:
            continue
        _, trades, _ = engine.run(d6, d6['signal'])
        for t in trades:
            t['symbol'] = sym
            t['entry_time'] = d6.index[t['entry_idx']]
            t['exit_time'] = d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1]
        all_trades.extend(trades)
        all_d6[sym] = d6

    # 过滤日期范围
    if start and end:
        all_trades = [t for t in all_trades if start <= str(t['entry_time'])[:10] <= end]

    all_trades.sort(key=lambda x: str(x['exit_time']))

    # 复利计算
    bal = CAPITAL
    wins = 0
    for t in all_trades:
        w = WEIGHTS.get(t['symbol'], 1.0 / len(symbols))
        bal += bal * w * t['net_return']
        if t['net_return'] > 0:
            wins += 1

    n = len(all_trades)
    wr = wins / n * 100 if n > 0 else 0
    total_ret = (bal / CAPITAL - 1) * 100

    # 年化 Sharpe
    returns = [t['net_return'] for t in all_trades]
    if len(returns) > 1:
        arr = np.array(returns)
        # 每笔交易大约 6H*4=24h，一年约 365 笔/标的 * 3 标的
        ann_factor = 365 * 3
        ann_ret = np.mean(arr) * ann_factor
        ann_vol = np.std(arr) * np.sqrt(ann_factor)
        sharpe = (ann_ret) / ann_vol if ann_vol > 0 else 0
    else:
        sharpe = 0

    # PF
    wins_arr = [r for r in returns if r > 0]
    losses_arr = [abs(r) for r in returns if r <= 0]
    pf = sum(wins_arr) / sum(losses_arr) if sum(losses_arr) > 0 else 999

    return {
        'trades': n, 'wins': wins, 'wr': wr,
        'total_ret': total_ret, 'final_capital': bal,
        'sharpe': sharpe, 'pf': pf,
        'returns': returns,
    }, all_trades, all_d6


# ================================================================
# TEST 1: 随机信号基线对照
# ================================================================
def test_1_random_baseline(all_d6, real_sharpe, real_trades):
    """
    生成 1000 组随机信号（交易频率与策略一致），跑回测，
    看策略 Sharpe 是否显著超过随机分布的 95% 分位。
    """
    print(f"\n{'='*80}")
    print(f"  TEST 1: 随机信号基线对照 (1000 组随机信号 vs 策略)")
    print(f"{'='*80}")

    # 计算策略的实际信号频率（非零信号占比）
    total_bars = 0
    signal_bars = 0
    for sym, d6 in all_d6.items():
        total_bars += len(d6)
        signal_bars += (d6['signal'] != 0).sum()

    signal_freq = signal_bars / total_bars if total_bars > 0 else 0.1
    print(f"\n  策略信号频率: {signal_freq:.1%} ({signal_bars}/{total_bars} bars)")
    print(f"  策略 Sharpe: {real_sharpe:.3f}")
    print(f"  模拟 1000 组随机信号 (同频率 {signal_freq:.1%})...")

    engine = make_engine()
    np.random.seed(42)
    random_sharpes = []

    for sim in range(1000):
        if sim % 200 == 0:
            print(f"    进度: {sim}/1000...")

        sim_returns = []
        for sym, d6 in all_d6.items():
            n = len(d6)
            # 生成随机信号：以相同频率随机选 LONG/SHORT
            rand_sig = pd.Series(0, index=d6.index)
            n_signals = int(n * signal_freq)
            indices = np.random.choice(n, size=n_signals, replace=False)
            directions = np.random.choice([-1, 1], size=n_signals)
            for idx, dirn in zip(indices, directions):
                rand_sig.iloc[idx] = dirn

            _, trades, _ = engine.run(d6, rand_sig)
            sim_returns.extend([t['net_return'] for t in trades])

        if len(sim_returns) > 1:
            arr = np.array(sim_returns)
            ann_factor = 365 * 3
            ann_ret = np.mean(arr) * ann_factor
            ann_vol = np.std(arr) * np.sqrt(ann_factor)
            sh = ann_ret / ann_vol if ann_vol > 0 else 0
            random_sharpes.append(sh)

    random_sharpes = np.array(random_sharpes)
    p5 = np.percentile(random_sharpes, 5)
    p25 = np.percentile(random_sharpes, 25)
    p50 = np.percentile(random_sharpes, 50)
    p75 = np.percentile(random_sharpes, 75)
    p95 = np.percentile(random_sharpes, 95)

    # 策略 Sharpe 在随机分布中的百分位
    percentile_rank = (random_sharpes < real_sharpe).mean() * 100

    print(f"\n  ┌─────────────────────────────────────────────────┐")
    print(f"  │ 随机信号 Sharpe 分布 (1000 组):                │")
    print(f"  │   P5:  {p5:>+8.3f}    P25: {p25:>+8.3f}       │")
    print(f"  │   P50: {p50:>+8.3f}    P75: {p75:>+8.3f}       │")
    print(f"  │   P95: {p95:>+8.3f}                             │")
    print(f"  │                                                 │")
    print(f"  │ 策略 Sharpe:  {real_sharpe:>+8.3f}              │")
    print(f"  │ 百分位排名:    {percentile_rank:.1f}%            │")
    print(f"  │                                                 │")
    p_val = (1 - percentile_rank / 100)
    passed = percentile_rank > 95
    print(f"  │ p-value:       {p_val:.4f}                     │")
    print(f"  │ 结论: {'✅ PASS — 策略显著优于随机 (P95 之外)' if passed else '❌ FAIL — 策略不优于随机'} │")
    print(f"  └─────────────────────────────────────────────────┘")

    return {
        'test': 'Random Baseline',
        'passed': passed,
        'real_sharpe': real_sharpe,
        'random_p50': p50,
        'random_p95': p95,
        'percentile_rank': percentile_rank,
        'p_value': p_val,
    }


# ================================================================
# TEST 2: Deflated Sharpe Ratio
# ================================================================
def test_2_deflated_sharpe(real_sharpe, real_trades, n_factors_tested=10):
    """
    López de Prado 的 Deflated Sharpe Ratio:
    考虑多重检验偏差 (试了 N 个因子选了最好的)，计算校正后的 Sharpe。

    DSR = SR * sqrt(1 - max_SR_offset)
    其中 max_SR_offset 由试过的因子数量 N 决定。
    """
    print(f"\n{'='*80}")
    print(f"  TEST 2: Deflated Sharpe Ratio (多重检验校正)")
    print(f"{'='*80}")

    n = len(real_trades)
    print(f"\n  原始 Sharpe: {real_sharpe:.3f}")
    print(f"  交易笔数: {n}")
    print(f"  假设测试过的因子数量 N: {n_factors_tested}")

    # 计算 SR 标准误
    returns = np.array([t['net_return'] for t in real_trades])
    sr_std = np.std(returns) / np.sqrt(n)

    # 非正态性修正 (skew & kurtosis)
    skew = stats.skew(returns) if len(returns) > 8 else 0
    kurt = stats.kurtosis(returns) if len(returns) > 8 else 0
    print(f"  偏度 (Skew): {skew:.3f}")
    print(f"  峰度 (Kurtosis): {kurt:.3f}")

    # Expected Maximum SR under N trials (Bailey & López de Prado 2014)
    # E[max_SR] = SR_0 + Z_alpha * sigma_SR * sqrt(2 * ln(N))
    # 其中 Z_alpha = Φ^{-1}(1 - 1/N)
    if n_factors_tested > 1:
        z_alpha = stats.norm.ppf(1 - 1.0 / n_factors_tested)
        expected_max_random = z_alpha * sr_std * np.sqrt(2 * np.log(n_factors_tested))
    else:
        expected_max_random = 0

    # Deflated Sharpe Ratio
    # DSR = (SR - E[max_random_SR]) / sigma_SR
    dsr = (real_sharpe - expected_max_random) / sr_std if sr_std > 0 else 0

    # DSR p-value (单尾)
    dsr_p = 1 - stats.norm.cdf(dsr)

    print(f"\n  ┌─────────────────────────────────────────────────┐")
    print(f"  │ 多重检验修正:                                  │")
    print(f"  │   N (试过的因子数):  {n_factors_tested}                       │")
    print(f"  │   E[max random SR]:  {expected_max_random:.3f}                 │")
    print(f"  │   SR 标准误:         {sr_std:.4f}                    │")
    print(f"  │                                                 │")
    print(f"  │ Deflated Sharpe Ratio: {dsr:.3f}                  │")
    print(f"  │ DSR p-value:           {dsr_p:.4f}                 │")
    print(f"  │                                                 │")
    passed = dsr_p < 0.05
    print(f"  │ 结论: {'✅ PASS — 校正后仍显著 (p<0.05)' if passed else '❌ FAIL — 多重检验后不显著'} │")
    print(f"  └─────────────────────────────────────────────────┘")

    return {
        'test': 'Deflated Sharpe Ratio',
        'passed': passed,
        'original_sharpe': real_sharpe,
        'dsr': dsr,
        'dsr_p_value': dsr_p,
        'n_factors_tested': n_factors_tested,
    }


# ================================================================
# TEST 3: 最佳期间排除测试
# ================================================================
def test_3_best_period_exclusion(ohlcv_raw, oi_raw, start, end):
    """
    逐月排除测试：每次去掉一个月，看策略在剩余月份是否还盈利。
    特别关注去掉最赚钱月后的表现。
    """
    print(f"\n{'='*80}")
    print(f"  TEST 3: 最佳期间排除测试 (逐月排除)")
    print(f"{'='*80}")

    # 先跑完整回测获取月度收益
    metrics, all_trades, _ = run_strategy_backtest(ohlcv_raw, oi_raw, start=start, end=end)

    # 按月分组
    monthly_returns = {}
    for t in all_trades:
        m = str(t['entry_time'])[:7]
        if m not in monthly_returns:
            monthly_returns[m] = {'trades': [], 'pnl': 0, 'capital': CAPITAL}
        monthly_returns[m]['trades'].append(t)

    # 计算每月独立收益
    month_results = {}
    for m, data in monthly_returns.items():
        bal = CAPITAL
        wins = 0
        for t in data['trades']:
            w = WEIGHTS.get(t['symbol'], 1.0 / len(SYMBOLS))
            bal += bal * w * t['net_return']
            if t['net_return'] > 0:
                wins += 1
        ret = (bal / CAPITAL - 1) * 100
        month_results[m] = {'ret': ret, 'trades': len(data['trades']), 'wr': wins / len(data['trades']) * 100}

    # 按收益排序
    sorted_months = sorted(month_results.items(), key=lambda x: x[1]['ret'], reverse=True)

    print(f"\n  月度收益排名:")
    print(f"  {'Month':<10} {'Return':>8} {'Trades':>7} {'WR':>6}")
    print(f"  {'-'*40}")
    for m, d in sorted_months:
        marker = ' ⭐ BEST' if m == sorted_months[0][0] else ''
        print(f"  {m:<10} {d['ret']:>+7.2f}% {d['trades']:>7} {d['wr']:>5.1f}%{marker}")

    # 排除测试
    print(f"\n  逐月排除测试 (排除某月后，剩余月份复利总收益):")
    print(f"  {'Excluded':<12} {'Remaining Ret':>14} {'Still Profitable?':>18}")
    print(f"  {'-'*50}")

    all_months = [m for m, _ in sorted_months]
    exclusion_results = []

    for excl_month in all_months:
        remaining_trades = [t for t in all_trades if str(t['entry_time'])[:7] != excl_month]
        bal = CAPITAL
        for t in remaining_trades:
            w = WEIGHTS.get(t['symbol'], 1.0 / len(SYMBOLS))
            bal += bal * w * t['net_return']
        ret = (bal / CAPITAL - 1) * 100
        profitable = ret > 0
        exclusion_results.append({'excluded': excl_month, 'ret': ret, 'profitable': profitable})
        marker = ' ⭐' if excl_month == sorted_months[0][0] else ''
        print(f"  {excl_month:<12} {ret:>+13.2f}% {'✅ YES' if profitable else '❌ NO':>18}{marker}")

    # 关键指标
    best_month = sorted_months[0][0]
    best_excl = [r for r in exclusion_results if r['excluded'] == best_month][0]
    worst_excl = min(exclusion_results, key=lambda x: x['ret'])

    passed = best_excl['profitable']

    print(f"\n  ┌─────────────────────────────────────────────────┐")
    print(f"  │ 最赚钱月: {best_month} ({month_results[best_month]['ret']:+.2f}%)          │")
    print(f"  │ 排除后收益: {best_excl['ret']:+.2f}%                           │")
    print(f"  │ 最差排除: 排除 {worst_excl['excluded']} → {worst_excl['ret']:+.2f}%       │")
    print(f"  │ 全部 {len(exclusion_results)} 次排除中盈利次数: {sum(1 for r in exclusion_results if r['profitable'])}/{len(exclusion_results)}                │")
    print(f"  │                                                 │")
    print(f"  │ 结论: {'✅ PASS — 排除最佳月仍盈利' if passed else '❌ FAIL — 收益集中在单月'} │")
    print(f"  └─────────────────────────────────────────────────┘")

    return {
        'test': 'Best Period Exclusion',
        'passed': passed,
        'best_month': best_month,
        'best_month_ret': month_results[best_month]['ret'],
        'excl_best_ret': best_excl['ret'],
        'all_profitable': sum(1 for r in exclusion_results if r['profitable']),
        'total_exclusions': len(exclusion_results),
    }


# ================================================================
# TEST 4: Purged Walk-Forward
# ================================================================
def test_4_purged_walk_forward(all_d6, real_trades):
    """
    Walk-Forward with purge gap: 在 IS 和 OOS 之间留出 max_hold 的 gap，
    防止持仓跨窗口导致数据泄漏。
    """
    print(f"\n{'='*80}")
    print(f"  TEST 4: Purged Walk-Forward (清洗交叉验证)")
    print(f"{'='*80}")

    # 合并所有标的的时间轴
    all_dates = set()
    for sym, d6 in all_d6.items():
        all_dates.update(d6.index)
    all_dates = sorted(all_dates)

    if len(all_dates) < 100:
        print("  ⚠️ 数据不足以进行 Walk-Forward 测试")
        return {'test': 'Purged Walk-Forward', 'passed': False, 'reason': 'insufficient data'}

    total_bars = len(all_dates)
    purge_gap = MAX_HOLD  # 4 bars = 24h

    # 滑动窗口: IS=6个月(~720 bars), OOS=3个月(~360 bars), step=3个月
    is_bars = 720
    oos_bars = 360
    step = 360

    engine = make_engine()
    oos_results = []
    window_idx = 0

    print(f"\n  总数据: {total_bars} bars ({all_dates[0]} → {all_dates[-1]})")
    print(f"  IS={is_bars} bars, OOS={oos_bars} bars, Purge={purge_gap} bars, Step={step}")
    print(f"\n  {'Window':>6} {'IS Period':<26} {'OOS Period':<26} {'Trades':>7} {'WR':>6} {'Ret%':>8} {'PF':>6}")
    print(f"  {'-'*95}")

    start = 0
    while start + is_bars + purge_gap + oos_bars <= total_bars:
        is_start = start
        is_end = start + is_bars
        oos_start = is_end + purge_gap  # purge gap
        oos_end = oos_start + oos_bars

        is_dates = all_dates[is_start:is_end]
        oos_dates = all_dates[oos_start:oos_end]

        # 在 OOS 窗口跑回测
        oos_trades = []
        for sym, d6 in all_d6.items():
            oos_mask = (d6.index >= oos_dates[0]) & (d6.index <= oos_dates[-1])
            if oos_mask.sum() < LOOKBACK:
                continue
            oos_data = d6[oos_mask]
            _, trades, _ = engine.run(oos_data, oos_data['signal'])
            for t in trades:
                t['symbol'] = sym
            oos_trades.extend(trades)

        if oos_trades:
            returns = [t['net_return'] for t in oos_trades]
            n = len(returns)
            wins = sum(1 for r in returns if r > 0)
            wr = wins / n * 100
            # 复利
            bal = 1.0
            for t in oos_trades:
                w = WEIGHTS.get(t['symbol'], 1.0 / len(SYMBOLS))
                bal *= (1 + w * t['net_return'])
            ret = (bal - 1) * 100
            wins_arr = [r for r in returns if r > 0]
            losses_arr = [abs(r) for r in returns if r <= 0]
            pf = sum(wins_arr) / sum(losses_arr) if sum(losses_arr) > 0 else 999
        else:
            n = 0; wr = 0; ret = 0; pf = 0

        oos_results.append({
            'window': window_idx,
            'is_period': f"{str(is_dates[0])[:10]} ~ {str(is_dates[-1])[:10]}",
            'oos_period': f"{str(oos_dates[0])[:10]} ~ {str(oos_dates[-1])[:10]}",
            'trades': n, 'wr': wr, 'ret': ret, 'pf': pf,
        })

        print(f"  {window_idx:>6} {oos_results[-1]['is_period']:<26} {oos_results[-1]['oos_period']:<26} {n:>7} {wr:>5.1f}% {ret:>+7.2f}% {pf:>5.2f}")

        start += step
        window_idx += 1

    if not oos_results:
        print("  ⚠️ 数据不足以生成任何 Walk-Forward 窗口")
        return {'test': 'Purged Walk-Forward', 'passed': False, 'reason': 'no windows'}

    positive_windows = sum(1 for r in oos_results if r['ret'] > 0)
    total_windows = len(oos_results)
    positive_pct = positive_windows / total_windows * 100

    avg_ret = np.mean([r['ret'] for r in oos_results])
    avg_wr = np.mean([r['wr'] for r in oos_results])

    passed = positive_pct >= 60

    print(f"\n  ┌─────────────────────────────────────────────────┐")
    print(f"  │ OOS 窗口总数:    {total_windows}                             │")
    print(f"  │ 正收益窗口:      {positive_windows}/{total_windows} ({positive_pct:.0f}%)              │")
    print(f"  │ 平均收益/窗口:   {avg_ret:+.2f}%                          │")
    print(f"  │ 平均胜率:        {avg_wr:.1f}%                           │")
    print(f"  │                                                 │")
    print(f"  │ 结论: {'✅ PASS — ≥60% OOS 正收益' if passed else '❌ FAIL — OOS 表现不稳定'} │")
    print(f"  └─────────────────────────────────────────────────┘")

    return {
        'test': 'Purged Walk-Forward',
        'passed': passed,
        'total_windows': total_windows,
        'positive_windows': positive_windows,
        'positive_pct': positive_pct,
        'avg_ret': avg_ret,
    }


# ================================================================
# TEST 5: Regime 分割测试
# ================================================================
def test_5_regime_split(all_d6, real_trades):
    """
    按市场状态 (趋势/震荡) 分割交易，验证策略在不同 regime 下是否都盈利。
    用 20-bar SMA 斜率判断趋势/震荡。
    """
    print(f"\n{'='*80}")
    print(f"  TEST 5: Regime 分割测试 (趋势 vs 震荡)")
    print(f"{'='*80}")

    # 对每个标的计算 regime
    regime_trades = {'trend': [], 'range': [], 'volatile': []}

    for sym, d6 in all_d6.items():
        if 'close' not in d6.columns:
            continue
        close = d6['close']
        sma = close.rolling(20).mean()
        slope = sma.pct_change(10)

        # 波动率
        vol = close.pct_change().rolling(20).std()

        for t in [tr for tr in real_trades if tr.get('symbol') == sym]:
            idx = t['entry_idx']
            if idx >= len(slope):
                continue

            s = slope.iloc[idx] if idx < len(slope) else 0
            v = vol.iloc[idx] if idx < len(vol) else 0

            if pd.isna(s) or pd.isna(v):
                regime_trades['range'].append(t)
            elif abs(s) > 0.02:  # 斜率 > 2%
                regime_trades['trend'].append(t)
            elif v > vol.quantile(0.75):  # 高波动
                regime_trades['volatile'].append(t)
            else:
                regime_trades['range'].append(t)

    print(f"\n  {'Regime':<12} {'Trades':>7} {'WR':>6} {'Avg Ret':>9} {'PF':>6} {'Compound':>10}")
    print(f"  {'-'*60}")

    results = {}
    for regime, trades in regime_trades.items():
        if not trades:
            print(f"  {regime:<12} {'N/A':>7}")
            results[regime] = {'passed': True, 'trades': 0}
            continue

        returns = [t['net_return'] for t in trades]
        n = len(returns)
        wins = sum(1 for r in returns if r > 0)
        wr = wins / n * 100
        avg_ret = np.mean(returns) * 100

        wins_arr = [r for r in returns if r > 0]
        losses_arr = [abs(r) for r in returns if r <= 0]
        pf = sum(wins_arr) / sum(losses_arr) if sum(losses_arr) > 0 else 999

        # 复利
        bal = CAPITAL
        for t in trades:
            w = WEIGHTS.get(t['symbol'], 1.0 / len(SYMBOLS))
            bal += bal * w * t['net_return']
        compound = (bal / CAPITAL - 1) * 100

        results[regime] = {
            'trades': n, 'wr': wr, 'avg_ret': avg_ret,
            'pf': pf, 'compound': compound,
            'passed': avg_ret > 0,
        }

        print(f"  {regime:<12} {n:>7} {wr:>5.1f}% {avg_ret:>+8.2f}% {pf:>5.2f} {compound:>+9.2f}%")

    all_pass = all(r['passed'] for r in results.values() if r['trades'] > 0)

    print(f"\n  ┌─────────────────────────────────────────────────┐")
    print(f"  │ 趋势市: {'✅ 正期望' if results['trend']['passed'] else '❌ 负期望'} ({results['trend']['trades']} 笔)              │")
    print(f"  │ 震荡市: {'✅ 正期望' if results['range']['passed'] else '❌ 负期望'} ({results['range']['trades']} 笔)              │")
    print(f"  │ 高波动: {'✅ 正期望' if results['volatile']['passed'] else '❌ 负期望'} ({results['volatile']['trades']} 笔)              │")
    print(f"  │                                                 │")
    print(f"  │ 结论: {'✅ PASS — 全 regime 正期望' if all_pass else '❌ FAIL — 部分 regime 负期望'} │")
    print(f"  └─────────────────────────────────────────────────┘")

    return {'test': 'Regime Split', 'passed': all_pass, **results}


# ================================================================
# TEST 6: 信号延迟敏感性
# ================================================================
def test_6_signal_delay(ohlcv_raw, oi_raw, start, end):
    """
    将信号延迟 1/2/3 根 bar，观察 alpha 衰减。
    如果延迟 1 根就崩，说明 alpha 对时效极度敏感（可能不可靠）。
    """
    print(f"\n{'='*80}")
    print(f"  TEST 6: 信号延迟敏感性 (1/2/3 bar delay)")
    print(f"{'='*80}")

    delays = [0, 1, 2, 3, 5]
    results = {}

    print(f"\n  {'Delay':>6} {'Trades':>7} {'WR':>6} {'Avg Ret':>9} {'PF':>6} {'Sharpe':>8}")
    print(f"  {'-'*55}")

    for delay in delays:
        engine = make_engine()
        all_trades = []

        for sym in SYMBOLS:
            d6 = build_signal(sym, ohlcv_raw, oi_raw, LOOKBACK, THRESHOLD)
            if d6 is None:
                continue

            if delay > 0:
                d6['signal'] = d6['signal'].shift(delay).fillna(0).astype(int)

            _, trades, _ = engine.run(d6, d6['signal'])
            for t in trades:
                t['symbol'] = sym
                t['entry_time'] = d6.index[t['entry_idx']]
            all_trades.extend(trades)

        # 过滤日期
        all_trades = [t for t in all_trades if start <= str(t['entry_time'])[:10] <= end]
        all_trades.sort(key=lambda x: str(t.get('exit_time', '')))

        if not all_trades:
            print(f"  {delay:>6} {'N/A':>7}")
            results[delay] = {'passed': False, 'trades': 0}
            continue

        returns = [t['net_return'] for t in all_trades]
        n = len(returns)
        wins = sum(1 for r in returns if r > 0)
        wr = wins / n * 100
        avg_ret = np.mean(returns) * 100

        wins_arr = [r for r in returns if r > 0]
        losses_arr = [abs(r) for r in returns if r <= 0]
        pf = sum(wins_arr) / sum(losses_arr) if sum(losses_arr) > 0 else 999

        # Sharpe
        arr = np.array(returns)
        ann_factor = 365 * 3
        sharpe = np.mean(arr) * ann_factor / (np.std(arr) * np.sqrt(ann_factor)) if np.std(arr) > 0 else 0

        results[delay] = {
            'trades': n, 'wr': wr, 'avg_ret': avg_ret,
            'pf': pf, 'sharpe': sharpe,
            'passed': avg_ret > 0,
        }

        label = f"{delay} bar" + (" (基准)" if delay == 0 else f" ({delay*6}h)")
        print(f"  {label:>6} {n:>7} {wr:>5.1f}% {avg_ret:>+8.2f}% {pf:>5.2f} {sharpe:>+7.3f}")

    # 分析 alpha 衰减
    base_sharpe = results[0]['sharpe'] if 0 in results else 0
    decay_1 = results.get(1, {}).get('sharpe', 0)
    decay_2 = results.get(2, {}).get('sharpe', 0)
    decay_3 = results.get(3, {}).get('sharpe', 0)

    # 判定: 延迟 1 根后 Sharpe 降幅 < 50% 则 PASS
    sharpe_ratio_1 = decay_1 / base_sharpe if base_sharpe != 0 else 0
    passed = sharpe_ratio_1 > 0.5 and results.get(1, {}).get('passed', False)

    print(f"\n  ┌─────────────────────────────────────────────────┐")
    print(f"  │ 基准 Sharpe (0 delay):  {base_sharpe:>+7.3f}             │")
    print(f"  │ 延迟 1 bar Sharpe:      {decay_1:>+7.3f} (保留 {sharpe_ratio_1:.0%})   │")
    print(f"  │ 延迟 2 bar Sharpe:      {decay_2:>+7.3f} (保留 {decay_2/base_sharpe:.0%})   │" if base_sharpe != 0 else f"  │ 延迟 2 bar Sharpe:      {decay_2:>+7.3f}             │")
    print(f"  │ 延迟 3 bar Sharpe:      {decay_3:>+7.3f} (保留 {decay_3/base_sharpe:.0%})   │" if base_sharpe != 0 else f"  │ 延迟 3 bar Sharpe:      {decay_3:>+7.3f}             │")
    print(f"  │                                                 │")
    print(f"  │ 结论: {'✅ PASS — 延迟 1 bar 保留 >50% alpha' if passed else '❌ FAIL — alpha 时效极敏感'} │")
    print(f"  └─────────────────────────────────────────────────┘")

    return {'test': 'Signal Delay Sensitivity', 'passed': passed, 'results': results}


# ================================================================
# TEST 7: 噪声注入鲁棒性
# ================================================================
def test_7_noise_injection(ohlcv_raw, oi_raw, start, end):
    """
    在因子值 (OI change) 上注入随机噪声，观察信号是否稳定。
    噪声水平: 5%, 10%, 20%。
    """
    print(f"\n{'='*80}")
    print(f"  TEST 7: 噪声注入鲁棒性 (因子值加噪声)")
    print(f"{'='*80}")

    noise_levels = [0, 0.05, 0.10, 0.20, 0.30]
    results = {}

    print(f"\n  {'Noise':>8} {'Trades':>7} {'WR':>6} {'Avg Ret':>9} {'PF':>6} {'Sharpe':>8}")
    print(f"  {'-'*55}")

    for noise in noise_levels:
        engine = make_engine()
        all_trades = []

        for sym in SYMBOLS:
            d6 = build_signal(sym, ohlcv_raw, oi_raw, LOOKBACK, THRESHOLD)
            if d6 is None:
                continue

            if noise > 0:
                # 在 chg (因子值) 上注入高斯噪声
                np.random.seed(42)
                noise_arr = np.random.normal(0, noise, size=len(d6))
                d6_noisy = d6.copy()
                d6_noisy['chg'] = d6['chg'] * (1 + noise_arr)

                # 重新计算信号
                ph = d6_noisy['chg'].rolling(LOOKBACK).quantile((100 - THRESHOLD) / 100)
                pl = d6_noisy['chg'].rolling(LOOKBACK).quantile(THRESHOLD / 100)
                sig = pd.Series(0, index=d6_noisy.index)
                degenerate = (ph == pl) | ph.isna() | pl.isna()
                sig[d6_noisy['chg'] <= pl] = -1
                sig[d6_noisy['chg'] >= ph] = 1
                sig[degenerate] = 0
                d6_noisy['signal'] = sig
            else:
                d6_noisy = d6

            _, trades, _ = engine.run(d6_noisy, d6_noisy['signal'])
            for t in trades:
                t['symbol'] = sym
                t['entry_time'] = d6_noisy.index[t['entry_idx']]
            all_trades.extend(trades)

        all_trades = [t for t in all_trades if start <= str(t['entry_time'])[:10] <= end]
        all_trades.sort(key=lambda x: str(t.get('exit_time', '')))

        if not all_trades:
            print(f"  {noise*100:>7.0f}% {'N/A':>7}")
            results[noise] = {'passed': False, 'trades': 0}
            continue

        returns = [t['net_return'] for t in all_trades]
        n = len(returns)
        wins = sum(1 for r in returns if r > 0)
        wr = wins / n * 100
        avg_ret = np.mean(returns) * 100

        wins_arr = [r for r in returns if r > 0]
        losses_arr = [abs(r) for r in returns if r <= 0]
        pf = sum(wins_arr) / sum(losses_arr) if sum(losses_arr) > 0 else 999

        arr = np.array(returns)
        ann_factor = 365 * 3
        sharpe = np.mean(arr) * ann_factor / (np.std(arr) * np.sqrt(ann_factor)) if np.std(arr) > 0 else 0

        results[noise] = {
            'trades': n, 'wr': wr, 'avg_ret': avg_ret,
            'pf': pf, 'sharpe': sharpe,
            'passed': avg_ret > 0,
        }

        label = f"{noise*100:.0f}%" + (" (基准)" if noise == 0 else "")
        print(f"  {label:>8} {n:>7} {wr:>5.1f}% {avg_ret:>+8.2f}% {pf:>5.2f} {sharpe:>+7.3f}")

    # 判定: 10% 噪声下仍正期望
    passed = results.get(0.10, {}).get('passed', False)

    print(f"\n  ┌─────────────────────────────────────────────────┐")
    print(f"  │ 5% 噪声:  {'✅ 正期望' if results.get(0.05,{}).get('passed') else '❌ 负期望'} (Sharpe: {results.get(0.05,{}).get('sharpe',0):+.3f})           │")
    print(f"  │ 10% 噪声: {'✅ 正期望' if results.get(0.10,{}).get('passed') else '❌ 负期望'} (Sharpe: {results.get(0.10,{}).get('sharpe',0):+.3f})           │")
    print(f"  │ 20% 噪声: {'✅ 正期望' if results.get(0.20,{}).get('passed') else '❌ 负期望'} (Sharpe: {results.get(0.20,{}).get('sharpe',0):+.3f})           │")
    print(f"  │ 30% 噪声: {'✅ 正期望' if results.get(0.30,{}).get('passed') else '❌ 负期望'} (Sharpe: {results.get(0.30,{}).get('sharpe',0):+.3f})           │")
    print(f"  │                                                 │")
    print(f"  │ 结论: {'✅ PASS — 10% 噪声下仍正期望' if passed else '❌ FAIL — 噪声敏感'} │")
    print(f"  └─────────────────────────────────────────────────┘")

    return {'test': 'Noise Injection', 'passed': passed, 'results': results}


# ================================================================
# TEST 8: 交易成本升级测试
# ================================================================
def test_8_cost_escalation(ohlcv_raw, oi_raw, start, end):
    """
    逐步提高交易成本 (fee + slippage)，直到策略变为负期望。
    找到策略的"成本容忍极限"。
    """
    print(f"\n{'='*80}")
    print(f"  TEST 8: 交易成本升级测试 (费用递增直到崩溃)")
    print(f"{'='*80}")

    # 基准费率 0.05% + 0.01% = 0.06%
    # 测试: 1x, 2x, 3x, 5x, 8x, 10x, 15x, 20x
    multipliers = [1, 2, 3, 5, 8, 10, 15, 20]
    base_cost = FEE + SLIPPAGE  # 0.0006

    results = {}

    print(f"\n  {'Cost Mult':>10} {'Fee%':>6} {'Slip%':>6} {'Trades':>7} {'WR':>6} {'Avg Ret':>9} {'PF':>6} {'Sharpe':>8}")
    print(f"  {'-'*70}")

    for mult in multipliers:
        fee = FEE * mult
        slip = SLIPPAGE * mult
        engine = make_engine(fee=fee, slippage=slip)

        metrics, all_trades, _ = run_strategy_backtest(ohlcv_raw, oi_raw, engine=engine, start=start, end=end)

        if all_trades:
            returns = [t['net_return'] for t in all_trades]
            n = len(returns)
            wins = sum(1 for r in returns if r > 0)
            wr = wins / n * 100
            avg_ret = np.mean(returns) * 100
            wins_arr = [r for r in returns if r > 0]
            losses_arr = [abs(r) for r in returns if r <= 0]
            pf = sum(wins_arr) / sum(losses_arr) if sum(losses_arr) > 0 else 999
            sharpe = metrics['sharpe']
        else:
            n = 0; wr = 0; avg_ret = 0; pf = 0; sharpe = 0

        total_cost_bps = (fee + slip) * 10000

        results[mult] = {
            'fee_bps': total_cost_bps,
            'trades': n, 'wr': wr, 'avg_ret': avg_ret,
            'pf': pf, 'sharpe': sharpe,
            'passed': avg_ret > 0,
        }

        print(f"  {mult:>9}x {fee*100:>5.2f}% {slip*100:>5.2f}% {n:>7} {wr:>5.1f}% {avg_ret:>+8.2f}% {pf:>5.2f} {sharpe:>+7.3f}")

    # 找到策略从正变负的拐点
    break_point = None
    for mult in multipliers:
        if not results[mult]['passed'] and break_point is None:
            break_point = mult
            break

    if break_point is None:
        break_point = ">20x"
        break_cost = ">120 bps"
    else:
        break_cost = f"{results[break_point]['fee_bps']:.0f} bps"

    # 判定: 3x 成本以下仍正期望
    passed = results.get(3, {}).get('passed', False)

    print(f"\n  ┌─────────────────────────────────────────────────┐")
    print(f"  │ 基准成本: {base_cost*10000:.0f} bps (fee={FEE*100:.2f}% + slip={SLIPPAGE*100:.2f}%)     │")
    print(f"  │ 成本容忍极限: {break_cost} ({break_point}x)              │")
    print(f"  │ 3x 成本 ({results.get(3,{}).get('fee_bps',0):.0f} bps): {'✅ 正期望' if passed else '❌ 负期望'}              │")
    print(f"  │                                                 │")
    print(f"  │ 结论: {'✅ PASS — 3x 成本存活' if passed else '❌ FAIL — 成本敏感'} │")
    print(f"  └─────────────────────────────────────────────────┘")

    return {'test': 'Cost Escalation', 'passed': passed, 'break_point': break_point, 'results': results}


# ================================================================
# TEST 9: 参数稳定性测试
# ================================================================
def test_9_parameter_stability(ohlcv_raw, oi_raw, start, end):
    """
    在参数空间网格搜索: lookback ∈ {12,18,24,30,36}, threshold ∈ {10,15,20,25,30}
    如果策略只在一个参数组合下盈利，说明是过拟合。
    """
    print(f"\n{'='*80}")
    print(f"  TEST 9: 参数稳定性测试 (网格搜索)")
    print(f"{'='*80}")

    lookbacks = [12, 18, 24, 30, 36]
    thresholds = [10, 15, 20, 25, 30]
    results_grid = {}

    print(f"\n  {'Lookback':>8} {'Thresh':>6} {'Trades':>7} {'WR':>6} {'Avg Ret':>9} {'PF':>6} {'Sharpe':>8}")
    print(f"  {'-'*60}")

    for lb in lookbacks:
        for th in thresholds:
            engine = make_engine()
            all_trades = []

            for sym in SYMBOLS:
                d6 = build_signal(sym, ohlcv_raw, oi_raw, lb, th)
                if d6 is None:
                    continue
                _, trades, _ = engine.run(d6, d6['signal'])
                for t in trades:
                    t['symbol'] = sym
                    t['entry_time'] = d6.index[t['entry_idx']]
                all_trades.extend(trades)

            all_trades = [t for t in all_trades if start <= str(t['entry_time'])[:10] <= end]

            if not all_trades:
                results_grid[(lb, th)] = {'passed': False, 'sharpe': 0, 'avg_ret': 0}
                continue

            returns = [t['net_return'] for t in all_trades]
            n = len(returns)
            wins = sum(1 for r in returns if r > 0)
            wr = wins / n * 100
            avg_ret = np.mean(returns) * 100
            wins_arr = [r for r in returns if r > 0]
            losses_arr = [abs(r) for r in returns if r <= 0]
            pf = sum(wins_arr) / sum(losses_arr) if sum(losses_arr) > 0 else 999

            arr = np.array(returns)
            ann_factor = 365 * 3
            sharpe = np.mean(arr) * ann_factor / (np.std(arr) * np.sqrt(ann_factor)) if np.std(arr) > 0 else 0

            is_default = (lb == LOOKBACK and th == THRESHOLD)
            results_grid[(lb, th)] = {
                'trades': n, 'wr': wr, 'avg_ret': avg_ret,
                'pf': pf, 'sharpe': sharpe, 'passed': avg_ret > 0,
            }

            marker = ' *' if is_default else ''
            print(f"  {lb:>8} {th:>6} {n:>7} {wr:>5.1f}% {avg_ret:>+8.2f}% {pf:>5.2f} {sharpe:>+7.3f}{marker}")

    # 分析: 多少参数组合正期望
    positive_count = sum(1 for v in results_grid.values() if v.get('passed', False))
    total_count = len(results_grid)
    positive_pct = positive_count / total_count * 100

    # 正Sharpe的组合数
    positive_sharpe = sum(1 for v in results_grid.values() if v.get('sharpe', 0) > 0)

    passed = positive_pct >= 80

    print(f"\n  ┌─────────────────────────────────────────────────┐")
    print(f"  │ 参数空间: {total_count} 组合 ({len(lookbacks)}x{len(thresholds)})             │")
    print(f"  │ 正期望组合: {positive_count}/{total_count} ({positive_pct:.0f}%)              │")
    print(f"  │ 正Sharpe组合: {positive_sharpe}/{total_count}             │")
    print(f"  │                                                 │")
    print(f"  │ 结论: {'✅ PASS — ≥80% 参数组合正期望' if passed else '❌ FAIL — 参数过拟合'} │")
    print(f"  └─────────────────────────────────────────────────┘")

    return {'test': 'Parameter Stability', 'passed': passed,
            'positive_pct': positive_pct, 'grid': results_grid}


# ================================================================
# TEST 10: Monte Carlo 交易重排
# ================================================================
def test_10_monte_carlo_shuffle(real_trades):
    """
    把所有交易的顺序打乱 1000 次，模拟不同的交易排序。
    观察最差情况下的最大回撤，评估策略的尾部风险。
    """
    print(f"\n{'='*80}")
    print(f"  TEST 10: Monte Carlo 交易重排 (1000 次)")
    print(f"{'='*80}")

    returns = np.array([t['net_return'] for t in real_trades])
    weights = np.array([WEIGHTS.get(t['symbol'], 1.0 / len(SYMBOLS)) for t in real_trades])
    n = len(returns)
    weighted_returns = returns * weights

    np.random.seed(42)
    n_sims = 1000
    max_dds = []
    final_balances = []

    # 基准（真实顺序）
    cum = np.cumprod(1 + weighted_returns)
    peak = np.maximum.accumulate(cum)
    dd = (cum - peak) / peak
    real_max_dd = abs(dd.min()) * 100
    real_final = (cum[-1] - 1) * 100

    print(f"\n  真实序列: 最终收益={real_final:+.2f}%, 最大回撤={real_max_dd:.2f}%")
    print(f"  模拟 {n_sims} 次随机重排...")

    for sim in range(n_sims):
        shuffled = np.random.permutation(weighted_returns)
        cum = np.cumprod(1 + shuffled)
        peak = np.maximum.accumulate(cum)
        dd = (cum - peak) / peak
        max_dds.append(abs(dd.min()) * 100)
        final_balances.append((cum[-1] - 1) * 100)

    max_dds = np.array(max_dds)
    final_balances = np.array(final_balances)

    p5_dd = np.percentile(max_dds, 5)
    p50_dd = np.percentile(max_dds, 50)
    p95_dd = np.percentile(max_dds, 95)
    p99_dd = np.percentile(max_dds, 99)

    p5_ret = np.percentile(final_balances, 5)
    p50_ret = np.percentile(final_balances, 50)
    p95_ret = np.percentile(final_balances, 95)

    # 破产概率 (最终余额 < 0.5 * 初始资金)
    ruin_threshold = -50.0
    ruin_prob = (final_balances < ruin_threshold).mean() * 100

    print(f"\n  ┌─────────────────────────────────────────────────┐")
    print(f"  │ Monte Carlo 回撤分布 (1000次):                 │")
    print(f"  │   P5:  {p5_dd:.2f}%    P50: {p50_dd:.2f}%              │")
    print(f"  │   P95: {p95_dd:.2f}%   P99: {p99_dd:.2f}%              │")
    print(f"  │                                                 │")
    print(f"  │ Monte Carlo 收益分布:                           │")
    print(f"  │   P5:  {p5_ret:+.2f}%   P50: {p50_ret:+.2f}%             │")
    print(f"  │   P95: {p95_ret:+.2f}%                             │")
    print(f"  │                                                 │")
    print(f"  │ 真实最大回撤: {real_max_dd:.2f}%                      │")
    print(f"  │ 破产概率 (>50%回撤): {ruin_prob:.1f}%                    │")
    print(f"  │                                                 │")
    passed = ruin_prob < 5 and p95_ret > 0
    print(f"  │ 结论: {'✅ PASS — 破产概率<5% 且 P95正收益' if passed else '❌ FAIL — 尾部风险过高'} │")
    print(f"  └─────────────────────────────────────────────────┘")

    return {
        'test': 'Monte Carlo Shuffle',
        'passed': passed,
        'real_max_dd': real_max_dd,
        'p95_dd': p95_dd,
        'p99_dd': p99_dd,
        'ruin_prob': ruin_prob,
    }


# ================================================================
# MAIN
# ================================================================
def main():
    parser = argparse.ArgumentParser(description='XNLH 策略证伪测试套件')
    parser.add_argument('--start', default='2025-06-01', help='Start date')
    parser.add_argument('--end', default='2026-07-31', help='End date')
    parser.add_argument('--n-factors', type=int, default=10, help='假设测试过的因子数量 (DSR用)')
    parser.add_argument('--tests', nargs='+', type=int, default=None, help='只跑指定测试 (1-8)')
    args = parser.parse_args()

    print()
    print('█' * 80)
    print('  XNLH 策略证伪测试套件 (Falsification Suite)')
    print(f'  目标: 尝试证伪策略，而非证实。只有通过全部测试才值得信任。')
    print(f'  回测区间: {args.start} ~ {args.end}')
    print('█' * 80)

    db_path = find_db()
    print(f'\n  加载数据: {db_path}')
    ohlcv_raw, oi_raw = load_data(db_path, SYMBOLS, args.start, args.end)
    print(f'  OHLCV: {len(ohlcv_raw)} rows, OI: {len(oi_raw)} rows')

    # 运行标准策略获取基准
    print(f'\n  运行标准策略回测...')
    metrics, all_trades, all_d6 = run_strategy_backtest(ohlcv_raw, oi_raw, start=args.start, end=args.end)
    print(f'  交易笔数: {metrics["trades"]}, 胜率: {metrics["wr"]:.1f}%, Sharpe: {metrics["sharpe"]:.3f}')
    print(f'  总收益: {metrics["total_ret"]:+.2f}%, PF: {metrics["pf"]:.2f}')

    real_sharpe = metrics['sharpe']

    # 测试注册
    test_registry = {
        1: lambda: test_1_random_baseline(all_d6, real_sharpe, all_trades),
        2: lambda: test_2_deflated_sharpe(real_sharpe, all_trades, args.n_factors),
        3: lambda: test_3_best_period_exclusion(ohlcv_raw, oi_raw, args.start, args.end),
        4: lambda: test_4_purged_walk_forward(all_d6, all_trades),
        5: lambda: test_5_regime_split(all_d6, all_trades),
        6: lambda: test_6_signal_delay(ohlcv_raw, oi_raw, args.start, args.end),
        7: lambda: test_7_noise_injection(ohlcv_raw, oi_raw, args.start, args.end),
        8: lambda: test_8_cost_escalation(ohlcv_raw, oi_raw, args.start, args.end),
        9: lambda: test_9_parameter_stability(ohlcv_raw, oi_raw, args.start, args.end),
        10: lambda: test_10_monte_carlo_shuffle(all_trades),
    }

    tests_to_run = args.tests if args.tests else list(range(1, 11))
    all_results = []

    for test_id in tests_to_run:
        if test_id in test_registry:
            try:
                result = test_registry[test_id]()
                all_results.append(result)
            except Exception as e:
                print(f"\n  ⚠️ Test {test_id} 执行出错: {e}")
                all_results.append({'test': f'Test {test_id}', 'passed': False, 'error': str(e)})

    # 汇总报告
    print(f"\n\n{'█' * 80}")
    print(f"  证伪测试汇总报告 (Falsification Summary)")
    print(f"{'█' * 80}")
    print(f"\n  {'#':>3} {'Test':<30} {'Result':>10}")
    print(f"  {'-'*50}")

    total_pass = 0
    for i, r in enumerate(all_results, 1):
        passed = r.get('passed', False)
        if passed:
            total_pass += 1
        status = '✅ PASS' if passed else '❌ FAIL'
        print(f"  {i:>3} {r.get('test', 'Unknown'):<30} {status:>10}")

    print(f"\n  总计: {total_pass}/{len(all_results)} 通过")

    if total_pass == len(all_results):
        print(f"\n  🏆 策略通过了全部证伪测试。这不代表策略一定赚钱，")
        print(f"     但说明它不是明显的过拟合产物。实盘是最终验证。")
    elif total_pass >= len(all_results) * 0.75:
        print(f"\n  ⚠️ 策略通过了大部分测试，但有 {len(all_results) - total_pass} 项未通过。")
        print(f"     需要仔细检查未通过的测试项，评估风险。")
    else:
        print(f"\n  🚨 策略未通过超过 1/4 的证伪测试，过拟合风险很高。")
        print(f"     建议重新审视策略逻辑和参数选择过程。")

    return all_results


if __name__ == '__main__':
    main()
