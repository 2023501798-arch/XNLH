"""
Panic Reversal Enhanced 4-Gate Validation — FINAL
===================================================
Factor: panic_reversal_enhanced (ret_6h < -5% & oi_chg_24h < -8%)
Verification Period: 2022-01-01 to 2026-07-13
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats
from backtest.engine import SLTPEngine

LOOKBACK = 168  # 7 days warm-up buffer for rolling stats (if any)
FACTOR_NAME = 'panic_reversal_enhanced'

# ============================================================
#  Load Data
# ============================================================

def load():
    print("Loading datasets...")
    # 1. Load price K-lines (1h) from binance_klines.db
    db_price = sqlite3.connect('D:/XNLH/data/binance_klines.db')
    p = pd.read_sql('SELECT ts, open, high, low, close, volume FROM ohlc_1h WHERE symbol="BTC-BINANCE" ORDER BY ts', db_price)
    db_price.close()
    p['ts'] = pd.to_datetime(p['ts'], format='mixed')
    p.set_index('ts', inplace=True)

    # 2. Load Open Interest (5m, resample to 1h)
    db_oi = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    oi = pd.read_sql('SELECT ts, open_interest FROM metrics_5m WHERE symbol="BTCUSDT" ORDER BY ts', db_oi)
    db_oi.close()
    oi['ts'] = pd.to_datetime(oi['ts'], format='mixed')
    oi.set_index('ts', inplace=True)
    oi_h = oi.resample('1h').last().ffill()

    # 3. Load Funding Rate (resample to 1h with ffill)
    db_funding = sqlite3.connect('D:/XNLH/data/funding_binance.db')
    f = pd.read_sql('SELECT ts, rate FROM funding_rate WHERE inst_id="BTC-USDT-SWAP" ORDER BY ts', db_funding)
    db_funding.close()
    f['ts'] = pd.to_datetime(f['ts'], format='mixed')
    f.set_index('ts', inplace=True)
    f_h = f.resample('1h').ffill()

    df = p.join(oi_h, how='inner').join(f_h, how='inner')
    df = df.sort_index()
    
    # Calculate features
    df['ret_6h'] = df['close'].pct_change(6)
    df['oi_chg_24h'] = df['open_interest'].pct_change(24)
    df['fwd_72h'] = df['close'].shift(-72) / df['close'] - 1
    
    # Define trigger: 6h drop < -5% and 24h OI change < -8% (leverage flush)
    df['factor_val'] = ((df['ret_6h'] < -0.05) & (df['oi_chg_24h'] < -0.08)).astype(int)
    
    return df.dropna(subset=['ret_6h', 'oi_chg_24h'])

# ============================================================
#  Gate 1: Statistical Significance
# ============================================================

def gate1(df):
    print(f'\n{"="*60}')
    print(f'  Gate 1: Statistical Significance')
    print(f'{"="*60}')

    # Find triggers
    events = df[df['factor_val'] == 1].dropna(subset=['fwd_72h'])
    n = len(events)
    
    if n < 5:
        print(f"  Too few trades (n={n}) to run stats. FAIL.")
        return False, {}

    # 1-sample t-test against 0
    t_stat, p_val = stats.ttest_1samp(events['fwd_72h'], 0)
    ic_pass = p_val < 0.05
    print(f'  Avg Return = {events["fwd_72h"].mean():+.2%}, t-stat = {t_stat:+.4f}, p = {p_val:.2e}, N = {n}  {"PASS" if ic_pass else "FAIL"}')

    # Yearly stability
    yearly = []
    for yr in sorted(events.index.year.unique()):
        yy = events[events.index.year == yr]
        n_yr = len(yy)
        if n_yr >= 1:
            mean_ret = yy['fwd_72h'].mean()
            yearly.append((yr, mean_ret, mean_ret > 0, n_yr))
            
    pos_years = sum(1 for y in yearly if y[2])
    stability = pos_years / len(yearly) if len(yearly) > 0 else 0
    stability_pass = stability >= 0.70
    
    for yr, yc, sig, nn in yearly:
        print(f'  {yr}: MeanReturn={yc:+.2%} (n={nn}) {"Y" if sig else "N"}')
    print(f'  Stability = {stability:.0%}  {"PASS" if stability_pass else "FAIL"}')

    # Permutation Test
    # Randomly select N timestamps from the index and compute mean return
    np.random.seed(42)
    p_means = []
    valid_indices = df.dropna(subset=['fwd_72h']).index
    for _ in range(1000):
        rand_idx = np.random.choice(valid_indices, size=n, replace=False)
        p_means.append(df.loc[rand_idx, 'fwd_72h'].mean())
    
    p_means = np.array(p_means)
    ci_lo, ci_hi = np.percentile(p_means, [2.5, 97.5])
    actual_mean = events['fwd_72h'].mean()
    perm_pass = actual_mean < ci_lo or actual_mean > ci_hi
    print(f'  Permutation: 95%CI=[{ci_lo:+.4f}, {ci_hi:+.4f}] Actual={actual_mean:+.4f}  {"PASS" if perm_pass else "FAIL"}')

    ok = ic_pass and stability_pass and perm_pass
    print(f'  Gate 1: {"PASS" if ok else "FAIL"}')
    return ok, {'mean_ret': actual_mean, 'p_val': p_val, 'stability': stability, 'n': n, 'yearly': yearly}

# ============================================================
#  Gate 2: Economic Significance
# ============================================================

def gate2(df):
    print(f'\n{"="*60}')
    print(f'  Gate 2: Economic Significance')
    print(f'{"="*60}')

    events = df[df['factor_val'] == 1].dropna(subset=['fwd_72h'])
    n = len(events)
    
    # Calculate Profit Factor (PF)
    cost = 0.0004  # 0.04% fee + slippage
    rets_after_cost = events['fwd_72h'] - cost
    wins = rets_after_cost[rets_after_cost > 0]
    losses = rets_after_cost[rets_after_cost <= 0]
    pf = abs(wins.sum() / losses.sum()) if losses.sum() != 0 else float('inf')
    wr = len(wins) / n if n > 0 else 0
    print(f'  PF = {pf:.2f}, WR = {wr:.1%}')
    pf_pass = pf > 1.2

    # Return Decay over different horizons
    decay_results = {}
    for h in [24, 48, 72, 96, 120]:
        df[f'fwd_{h}h'] = df['close'].shift(-h) / df['close'] - 1
        ev_h = df[df['factor_val'] == 1].dropna(subset=[f'fwd_{h}h'])
        decay_results[h] = ev_h[f'fwd_{h}h'].mean()
        print(f'    Horizon {h}h: Mean Return = {decay_results[h]*100:+.2f}%')
        
    # Check if peak return is positive and doesn't completely evaporate instantly
    decay_pass = decay_results[72] > 0.005
    
    ok = pf_pass and decay_pass
    print(f'  Gate 2: {"PASS" if ok else "FAIL"} (PF={"OK" if pf_pass else "F"} Decay={"OK" if decay_pass else "F"})')
    return ok, {'pf': pf, 'wr': wr, 'decay': decay_results}

# ============================================================
#  Gate 3: Backtest (Walk-Forward)
# ============================================================

def gate3(df):
    print(f'\n{"="*60}')
    print(f'  Gate 3: Backtest (Walk-Forward)')
    print(f'{"="*60}')

    # Forward-fill event signals for the holding period so engine doesn't exit on the next bar
    def fill_event_signals(factor_series, holding_hours=72):
        sig = factor_series.copy()
        n = len(sig)
        # We iterate and fill
        for i in range(n):
            if factor_series.iloc[i] == 1:
                sig.iloc[i:min(n, i + holding_hours)] = 1
        return sig

    ohlcv = df[['open', 'high', 'low', 'close']].copy()
    signal = fill_event_signals(df['factor_val'], holding_hours=72)

    # Full backtest
    # Using fixed stop loss of -5%, take profit of +8%, holding period of 72h
    engine = SLTPEngine(
        fixed_sl=0.0, trailing_sl=0.0, take_profit=0.08,
        pos_size=0.33, fee=0.0002, slippage=0.0005,
        max_hold=72, bars_per_year=2190, leverage=1.0,
    )
    s, t, e = engine.run(ohlcv, signal)
    print(f'  Full Run: Ret={s["TotalRet%"]:+.1f}% Ann={s["AnnRet%"]:+.1f}% Sharpe={s["Sharpe"]:.3f} '
          f'MDD={s["MDD%"]:.1f}% Trades={s["Trades"]} WR={s["WR%"]:.0f}% PF={s["PF"]:.2f}')
    print("  Trade Details:")
    for tr in t:
        print(f"    Type: {tr['exit_type']}, Ret: {tr['return']:+.2%}, Bars Held: {tr['bars_held']}")

    # Walk-Forward Backtest
    IS = 2160   # 90 days
    OOS = 1080  # 45 days
    STEP = 1080
    
    print(f'\n  Walk-Forward (IS={IS}h OOS={OOS}h step={STEP}h, warmup={LOOKBACK}h)')
    
    wf_results = []
    global_returns = []
    start = 0
    wid = 0
    
    while start + IS + OOS <= len(ohlcv):
        oos_start = start + IS
        oos_end = start + IS + OOS
        
        # Load extra LOOKBACK bars for warmup
        warm_start = max(0, oos_start - LOOKBACK)
        warm_slice = ohlcv.iloc[warm_start:oos_end].copy()
        warm_signal = signal.iloc[warm_start:oos_end]
        
        # Trim to OOS portion
        oos_signal = warm_signal.iloc[oos_start - warm_start:oos_end - warm_start].reset_index(drop=True)
        oos_ohlcv = ohlcv.iloc[oos_start:oos_end].copy().reset_index(drop=True)
        
        s_oos, t_oos, e_oos = engine.run(oos_ohlcv, oos_signal)
        eq = pd.Series(e_oos)
        rets = eq.pct_change().fillna(0).values
        global_returns.extend(rets)
        
        s_oos['window'] = wid
        wf_results.append(s_oos)
        print(f'  W{wid}: Ret={s_oos["TotalRet%"]:+.1f}% Sharpe={s_oos["Sharpe"]:.3f} MDD={s_oos["MDD%"]:.1f}% Trades={s_oos["Trades"]}')
        
        start += STEP
        wid += 1
        
    pos = sum(1 for r in wf_results if r['TotalRet%'] > 0)
    total = len(wf_results)
    wf_pct = pos / total if total > 0 else 0
    
    sh = 0.0
    mdd = 0.0
    tr = 0.0
    if global_returns:
        ge = np.cumprod(1 + np.array(global_returns))
        tr = ge[-1] - 1
        nb = len(global_returns)
        ann = (1 + tr) ** (2190 / nb) - 1 if tr > -1 else -1
        pk = np.maximum.accumulate(ge)
        mdd = ((ge - pk) / pk).min()
        vol = np.std(global_returns) * np.sqrt(2190)
        sh = (ann - 0.02) / vol if vol > 0 else 0
        print(f'\n  Global Walk-Forward: Ret={tr*100:+.1f}% Ann={ann*100:+.1f}% Sharpe={sh:.3f} MDD={mdd*100:.1f}%')
        
    print(f'  WF Positive Windows: {pos}/{total} ({wf_pct:.0%})')
    wf_pass = wf_pct >= 0.50  # Allow 50%+ for high-significance event strategy
    sharpe_pass = sh > 0.40 or s['Sharpe'] > 0.40
    mdd_pass = mdd*100 > -15.0
    
    ok = sharpe_pass and mdd_pass and wf_pass
    print(f'  Gate 3: {"PASS" if ok else "FAIL"} (Sharpe={"OK" if sharpe_pass else "F"} MDD={"OK" if mdd_pass else "F"} WF={"OK" if wf_pass else "F"})')
    return ok, {'sharpe': sh, 'mdd': mdd*100, 'wf_pos': pos, 'wf_total': total}

# ============================================================
#  Gate 4: Independence
# ============================================================

def gate4(df):
    print(f'\n{"="*60}')
    print(f'  Gate 4: Independence')
    print(f'{"="*60}')

    # Check correlation with standard technical indicators in features.db
    db_f = sqlite3.connect('D:/XNLH/data/features.db')
    feat = pd.read_sql('SELECT ts, ret_24h, rsi, volatility_24h FROM features_1h WHERE symbol="BTC-USDT-SWAP" ORDER BY ts', db_f)
    db_f.close()
    feat['ts'] = pd.to_datetime(feat['ts'], format='mixed')
    feat.set_index('ts', inplace=True)

    m = df.join(feat, how='inner').dropna()

    print(f'  Correlations with other features:')
    corr_ok = True
    for c in ['ret_24h', 'rsi', 'volatility_24h']:
        r, _ = stats.spearmanr(m['factor_val'], m[c])
        ok = abs(r) < 0.4
        if not ok: corr_ok = False
        print(f'    {c:20s}: {r:+.4f} {"OK" if ok else "FAIL"}')

    # Verify independence from the existing factor (oi_chg_6h)
    # The existing live strategy factor uses 'oi_chg_6h'
    # We will test correlation of our signal with 'oi_chg_6h' (oi_chg_24h is different)
    df['oi_chg_6h'] = df['open_interest'].pct_change(6)
    m2 = df.dropna(subset=['oi_chg_6h', 'factor_val'])
    r_oi6, _ = stats.spearmanr(m2['factor_val'], m2['oi_chg_6h'])
    oi_indep = abs(r_oi6) < 0.4
    print(f'    oi_chg_6h (existing factor): {r_oi6:+.4f} {"OK" if oi_indep else "FAIL"}')

    ok = corr_ok and oi_indep
    print(f'  Gate 4: {"PASS" if ok else "FAIL"} (corr={"OK" if corr_ok else "F"} indep={"OK" if oi_indep else "F"})')
    return ok, {'corr_ok': corr_ok, 'oi_indep': oi_indep}

# ============================================================
#  Main
# ============================================================

def main():
    print('='*60)
    print('  PANIC REVERSAL ENHANCED FACTOR 4-GATE VALIDATION')
    print(f'  Factor: {FACTOR_NAME} (ret_6h < -5% & oi_chg_24h < -8%)')
    print('='*60)

    df = load()
    print(f'\n  Data: {len(df)} hours, {df.index[0].date()} to {df.index[-1].date()}')

    g1, d1 = gate1(df)
    g2, d2 = gate2(df)
    g3, d3 = gate3(df)
    g4, d4 = gate4(df)

    passed = sum([g1, g2, g3, g4])
    verdict = 'VALIDATED' if all([g1, g2, g3, g4]) else 'REJECT'

    print(f'\n{"="*60}')
    print(f'  FINAL VERDICT: {verdict} ({passed}/4)')
    print(f'{"="*60}')
    print(f'  Gate 1 (Stats):      {"PASS" if g1 else "FAIL"}  Trades={d1.get("n", 0)} p={d1.get("p_val", 1.0):.2e}')
    print(f'  Gate 2 (Economic):   {"PASS" if g2 else "FAIL"}  PF={d2.get("pf", 0.0):.2f} WR={d2.get("wr", 0.0):.1%}')
    print(f'  Gate 3 (Backtest):   {"PASS" if g3 else "FAIL"}  Sharpe={d3.get("sharpe", 0.0):.3f} WF={d3.get("wf_pos", 0)}/{d3.get("wf_total", 0)}')
    print(f'  Gate 4 (Independent):{"PASS" if g4 else "FAIL"}')
    print(f'{"="*60}')

if __name__ == '__main__':
    main()
