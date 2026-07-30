"""
OI Factor 4-Gate Validation v2
===============================
Factor: oi_chg_6h (OI quantity 6h change - pure OI, not value)
Fix: WF lookback passes full history, not just window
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
from backtest.engine import SLTPEngine, walk_forward

# ============================================================
#  Load Data
# ============================================================

def load_data():
    db_oi = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    oi_btc = pd.read_sql('SELECT ts, open_interest, oi_value FROM metrics_5m WHERE symbol="BTCUSDT" ORDER BY ts', db_oi)
    oi_eth = pd.read_sql('SELECT ts, open_interest, oi_value FROM metrics_5m WHERE symbol="ETHUSDT" ORDER BY ts', db_oi)
    db_oi.close()

    for df in [oi_btc, oi_eth]:
        df['ts'] = pd.to_datetime(df['ts'])
        df.set_index('ts', inplace=True)

    oi_btc_h = oi_btc.resample('1h').last().dropna(subset=['open_interest'])
    oi_eth_h = oi_eth.resample('1h').last().dropna(subset=['open_interest'])

    db_price = sqlite3.connect('D:/XNLH/data/clean_data.db')
    p_btc = pd.read_sql('SELECT ts, close FROM ohlc_1h WHERE symbol="BTC-USDT-SWAP" ORDER BY ts', db_price)
    p_eth = pd.read_sql('SELECT ts, close FROM ohlc_1h WHERE symbol="ETH-USDT-SWAP" ORDER BY ts', db_price)
    db_price.close()

    for df in [p_btc, p_eth]:
        df['ts'] = pd.to_datetime(df['ts'])
        df.set_index('ts', inplace=True)

    btc = oi_btc_h.join(p_btc['close'], how='inner')
    eth = oi_eth_h.join(p_eth['close'], how='inner')

    # Build factors
    for df in [btc, eth]:
        df['oi_chg_6h'] = df['open_interest'].pct_change(6)
        df['oi_chg_24h'] = df['open_interest'].pct_change(24)
        df['oi_accel'] = df['oi_chg_6h'].diff(6)
        df['fwd_6h'] = df['close'].pct_change(6).shift(-6)
        df['fwd_24h'] = df['close'].pct_change(24).shift(-24)

    return btc, eth


# ============================================================
#  Gate 1: Statistical Significance
# ============================================================

def gate1(df, factor='oi_chg_6h', fwd='fwd_6h', name='BTC'):
    print(f'\n{"="*60}')
    print(f'  Gate 1: Statistical Significance — {name} ({factor})')
    print(f'{"="*60}')

    valid = df[[factor, fwd]].dropna()
    x, y = valid[factor].values, valid[fwd].values
    n = len(valid)

    # IC
    ic, p = stats.spearmanr(x, y)
    print(f'\n  IC = {ic:+.4f}, p = {p:.2e}, N = {n}')
    ic_pass = p < 0.01

    # Yearly stability
    yearly = []
    for yr in sorted(valid.index.year.unique()):
        yy = valid[valid.index.year == yr]
        if len(yy) > 100:
            yc, yp = stats.spearmanr(yy[factor], yy[fwd])
            yearly.append((yr, yc, yp < 0.05, len(yy)))

    mean_ic = np.mean([y[1] for y in yearly])
    same_sign = sum(1 for y in yearly if np.sign(y[1]) == np.sign(mean_ic))
    stability = same_sign / len(yearly) if yearly else 0

    for yr, yc, sig, nn in yearly:
        print(f'  {yr}: IC={yc:+.4f} (n={nn}) {"Y" if sig else "N"}')

    stability_pass = stability >= 0.7
    print(f'  Stability = {stability:.0%} ({same_sign}/{len(yearly)})')

    # Permutation
    np.random.seed(42)
    random_ics = np.array([stats.spearmanr(np.random.permutation(x), y)[0] for _ in range(1000)])
    ci_low, ci_high = np.percentile(random_ics, [2.5, 97.5])
    perm_pass = ic < ci_low or ic > ci_high
    print(f'  Perm: IC={ic:+.4f}, 95%CI=[{ci_low:+.4f}, {ci_high:+.4f}] {"PASS" if perm_pass else "FAIL"}')

    # Power
    z_ic = np.arctanh(ic)
    se = 1 / np.sqrt(n - 3)
    power_pass = abs(z_ic / se) > 1.96

    gate_pass = ic_pass and stability_pass and perm_pass and power_pass
    print(f'  Gate 1: {"PASS" if gate_pass else "FAIL"}')
    return gate_pass, {'ic': ic, 'p': p, 'stability': stability, 'n': n, 'yearly': yearly}


# ============================================================
#  Gate 2: Economic Significance
# ============================================================

def gate2(df, factor='oi_chg_6h', fwd='fwd_6h', name='BTC'):
    print(f'\n{"="*60}')
    print(f'  Gate 2: Economic Significance — {name} ({factor})')
    print(f'{"="*60}')

    valid = df[[factor, fwd]].dropna()

    # Quintile
    try:
        valid['q'] = pd.qcut(valid[factor], 5, labels=False, duplicates='drop')
        q_ret = valid.groupby('q')[fwd].mean()
        spread = q_ret.iloc[-1] - q_ret.iloc[0]
        mono = all(q_ret.iloc[i] <= q_ret.iloc[i+1] for i in range(len(q_ret)-1)) or \
               all(q_ret.iloc[i] >= q_ret.iloc[i+1] for i in range(len(q_ret)-1))
        for q in sorted(q_ret.index):
            print(f'  Q{q}: {q_ret[q]*100:+.3f}%')
        print(f'  Spread = {spread*100:+.3f}%, Mono = {mono}')
    except:
        spread = 0
        mono = False

    quintile_pass = abs(spread) > 0.001

    # PF after costs
    cost = 0.0004
    p_high = valid[factor].quantile(0.7)
    p_low = valid[factor].quantile(0.3)
    long_rets = valid[valid[factor] > p_high][fwd] - cost
    short_rets = -valid[valid[factor] < p_low][fwd] - cost
    all_rets = pd.concat([long_rets, short_rets])
    wins = all_rets[all_rets > 0]
    losses = all_rets[all_rets <= 0]
    pf = abs(wins.sum() / losses.sum()) if len(losses) > 0 and losses.sum() != 0 else float('inf')
    wr = len(wins) / len(all_rets) if len(all_rets) > 0 else 0
    print(f'  PF = {pf:.2f}, WR = {wr:.1%}')
    pf_pass = pf > 1.2

    # Decay
    max_ic = 0
    half_life = None
    for h in [3, 6, 12, 24, 48, 72, 96]:
        fwd_h = df['close'].pct_change(h).shift(-h)
        v = pd.DataFrame({'f': df[factor], 'r': fwd_h}).dropna()
        if len(v) > 100:
            ic_h, _ = stats.spearmanr(v['f'], v['r'])
            if abs(ic_h) > abs(max_ic):
                max_ic = ic_h
            if half_life is None and abs(ic_h) <= abs(max_ic) / 2:
                half_life = h
    print(f'  Max IC = {max_ic:+.4f}, Half-life = {half_life}h')
    decay_pass = half_life is not None and half_life <= 48

    gate_pass = quintile_pass and pf_pass and decay_pass
    print(f'  Gate 2: {"PASS" if gate_pass else "FAIL"}')
    return gate_pass, {'spread': spread, 'pf': pf, 'wr': wr, 'half_life': half_life}


# ============================================================
#  Gate 3: Backtest (fixed WF)
# ============================================================

def gate3(df, factor='oi_chg_6h', name='BTC'):
    print(f'\n{"="*60}')
    print(f'  Gate 3: Backtest — {name} ({factor})')
    print(f'{"="*60}')

    ohlcv = df[['close']].copy()
    ohlcv['open'] = ohlcv['close'].shift(1)
    ohlcv['high'] = ohlcv[['close', 'open']].max(axis=1) * 1.001
    ohlcv['low'] = ohlcv[['close', 'open']].min(axis=1) * 0.999
    ohlcv = ohlcv.dropna()

    # Build signal on full data
    factor_vals = df[factor].reindex(ohlcv.index)
    lookback = 168  # 7 days
    signal = pd.Series(0, index=ohlcv.index, dtype=int)

    for i in range(lookback, len(ohlcv)):
        window = factor_vals.iloc[max(0, i-lookback):i].dropna()
        if len(window) < 30:
            continue
        val = factor_vals.iloc[i]
        if pd.isna(val):
            continue
        p_high = np.percentile(window, 75)
        p_low = np.percentile(window, 25)
        p_mid = np.percentile(window, 50)

        prev = signal.iloc[i-1]
        if prev == 0:
            if val > p_high:
                signal.iloc[i] = 1
            elif val < p_low:
                signal.iloc[i] = -1
        elif prev == 1:
            signal.iloc[i] = 0 if val < p_mid else 1
        elif prev == -1:
            signal.iloc[i] = 0 if val > p_mid else -1

    # Full backtest
    engine = SLTPEngine(
        fixed_sl=0.05, trailing_sl=0.03, take_profit=0.08,
        pos_size=0.30, fee=0.0002, slippage=0.0005,
        max_hold=24, bars_per_year=2190, leverage=1.0,
    )
    bt_signal = signal.reindex(ohlcv.index).fillna(0).astype(int)
    stats_dict, trades, equity = engine.run(ohlcv, bt_signal)

    print(f'  AnnRet={stats_dict["AnnRet%"]:+.2f}% Sharpe={stats_dict["Sharpe"]:.3f} '
          f'MDD={stats_dict["MDD%"]:.2f}% Trades={stats_dict["Trades"]} '
          f'WR={stats_dict["WR%"]:.1f}% PF={stats_dict["PF"]:.2f}')

    sharpe_pass = stats_dict['Sharpe'] > 0.5
    mdd_pass = stats_dict['MDD%'] > -15

    # Walk-Forward with proper lookback
    print(f'\n  Walk-Forward (IS=2160h, OOS=1080h, step=1080h)')

    # Build signal on full dataset first, then slice
    full_factor = df[factor]
    full_signal = pd.Series(0, index=df.index, dtype=int)
    for i in range(lookback, len(df)):
        window = full_factor.iloc[max(0, i-lookback):i].dropna()
        if len(window) < 30:
            continue
        val = full_factor.iloc[i]
        if pd.isna(val):
            continue
        p_high = np.percentile(window, 75)
        p_low = np.percentile(window, 25)
        p_mid = np.percentile(window, 50)
        prev = full_signal.iloc[i-1]
        if prev == 0:
            if val > p_high:
                full_signal.iloc[i] = 1
            elif val < p_low:
                full_signal.iloc[i] = -1
        elif prev == 1:
            full_signal.iloc[i] = 0 if val < p_mid else 1
        elif prev == -1:
            full_signal.iloc[i] = 0 if val > p_mid else -1

    # Walk-forward: slice the pre-computed signal
    wf_results = []
    global_returns = []
    start = 0
    wid = 0
    is_bars = 2160
    oos_bars = 1080
    step = 1080

    while start + is_bars + oos_bars <= len(ohlcv):
        oos_start = start + is_bars
        oos_end = start + is_bars + oos_bars

        oos_ohlcv = ohlcv.iloc[oos_start:oos_end].copy().reset_index(drop=True)
        oos_sig = full_signal.reindex(ohlcv.index).iloc[oos_start:oos_end].reset_index(drop=True).fillna(0).astype(int)

        s, t, e = engine.run(oos_ohlcv, oos_sig)
        eq_series = pd.Series(e)
        oos_rets = eq_series.pct_change().fillna(0).values
        global_returns.extend(oos_rets)

        s['window'] = wid
        wf_results.append(s)
        positive = 1 if s['AnnRet%'] > 0 else 0
        print(f'  W{wid}: Ret={s["AnnRet%"]:+.2f}% MDD={s["MDD%"]:.2f}% Trades={s["Trades"]} Sharpe={s["Sharpe"]:.3f}')

        start += step
        wid += 1

    positive_count = sum(1 for r in wf_results if r['AnnRet%'] > 0)
    total_windows = len(wf_results)
    wf_pct = positive_count / total_windows if total_windows > 0 else 0

    # Global stats
    if global_returns:
        glob_eq = np.cumprod(1 + np.array(global_returns))
        tot_ret = glob_eq[-1] - 1
        n_bars = len(global_returns)
        ann_ret = (1 + tot_ret) ** (2190 / n_bars) - 1 if tot_ret > -1 else -1.0
        peak = np.maximum.accumulate(glob_eq)
        mdd = ((glob_eq - peak) / peak).min()
        vol = np.std(global_returns) * np.sqrt(2190)
        sharpe_g = (ann_ret - 0.02) / vol if vol > 0 else 0
        print(f'\n  Global: Ret={tot_ret*100:+.2f}% Sharpe={sharpe_g:.3f} MDD={mdd*100:.2f}%')

    print(f'  WF: {positive_count}/{total_windows} positive ({wf_pct:.0%})')
    wf_pass = wf_pct >= 0.6

    gate_pass = sharpe_pass and mdd_pass and wf_pass
    print(f'  Gate 3: {"PASS" if gate_pass else "FAIL"} (Sharpe={"OK" if sharpe_pass else "FAIL"} MDD={"OK" if mdd_pass else "FAIL"} WF={"OK" if wf_pass else "FAIL"})')
    return gate_pass, {'sharpe': stats_dict['Sharpe'], 'mdd': stats_dict['MDD%'], 'trades': stats_dict['Trades'],
                       'wf_positive': positive_count, 'wf_total': total_windows}


# ============================================================
#  Gate 4: Independence
# ============================================================

def gate4(btc, factor='oi_chg_6h'):
    print(f'\n{"="*60}')
    print(f'  Gate 4: Independence ({factor})')
    print(f'{"="*60}')

    db_f = sqlite3.connect('D:/XNLH/data/features.db')
    feat = pd.read_sql('SELECT ts, ret_6h, ret_24h, rsi, ema_10_20, volatility_24h, mom_6_24 FROM features_1h WHERE symbol="BTC-USDT-SWAP" ORDER BY ts', db_f)
    db_f.close()
    feat['ts'] = pd.to_datetime(feat['ts'])
    feat.set_index('ts', inplace=True)

    merged = btc[[factor, 'fwd_6h']].join(feat, how='inner').dropna()

    print(f'\n  Correlations:')
    corr_pass = True
    for col in ['ret_6h', 'ret_24h', 'rsi', 'ema_10_20', 'volatility_24h', 'mom_6_24']:
        r, _ = stats.spearmanr(merged[factor], merged[col])
        ok = abs(r) < 0.5
        if not ok:
            corr_pass = False
        print(f'    {col:20s}: {r:+.4f} {"OK" if ok else "FAIL"}')

    # Incremental IC
    ic_alone, _ = stats.spearmanr(merged[factor], merged['fwd_6h'])
    combo = merged[factor].rank(pct=True) + merged['ret_6h'].rank(pct=True)
    ic_combo, _ = stats.spearmanr(combo, merged['fwd_6h'])
    incr = abs(ic_combo) - abs(ic_alone)
    print(f'\n  Incremental: OI={ic_alone:+.4f} Combo={ic_combo:+.4f} Delta={incr:+.4f}')
    incr_pass = incr > 0

    gate_pass = corr_pass and incr_pass
    print(f'  Gate 4: {"PASS" if gate_pass else "FAIL"} (corr={"OK" if corr_pass else "FAIL"} incr={"OK" if incr_pass else "FAIL"})')
    return gate_pass, {'corr_ok': corr_pass, 'incremental': incr}


# ============================================================
#  Main
# ============================================================

def main():
    print('='*60)
    print('  OI FACTOR 4-GATE VALIDATION v2')
    print('  Factors: oi_chg_6h, oi_chg_24h, oi_accel')
    print('='*60)

    btc, eth = load_data()
    print(f'\n  BTC: {len(btc)} hours, {btc.index[0].date()} to {btc.index[-1].date()}')
    print(f'  ETH: {len(eth)} hours, {eth.index[0].date()} to {eth.index[-1].date()}')

    # Test multiple factors
    factors_to_test = [
        ('oi_chg_6h', 'fwd_6h'),
        ('oi_chg_24h', 'fwd_24h'),
        ('oi_accel', 'fwd_6h'),
    ]

    for factor, fwd in factors_to_test:
        print(f'\n\n{"#"*60}')
        print(f'  FACTOR: {factor} (fwd={fwd})')
        print(f'{"#"*60}')

        for name, df in [('BTC', btc)]:
            g1, d1 = gate1(df, factor, fwd, name)
            g2, d2 = gate2(df, factor, fwd, name)
            g3, d3 = gate3(df, factor, name)
            g4, d4 = gate4(btc, factor)

            passed = sum([g1, g2, g3, g4])
            verdict = 'VALIDATED' if all([g1, g2, g3, g4]) else 'REJECT'
            print(f'\n  {name} {factor}: {verdict} ({passed}/4)')
            print(f'    G1={g1} G2={g2} G3={g3} G4={g4}')
            print(f'    IC={d1["ic"]:+.4f} PF={d2["pf"]:.2f} Sharpe={d3["sharpe"]:.3f} WF={d3["wf_positive"]}/{d3["wf_total"]}')


if __name__ == '__main__':
    main()
