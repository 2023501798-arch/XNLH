"""
OI Factor 4-Gate Validation
============================
Factor: oi_val_chg_24h (OI value 24h change rate)
Universe: BTC, ETH (4.5 years data)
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
    """Load OI metrics + OHLCV price, merge to hourly."""
    # OI data
    db_oi = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    oi_btc = pd.read_sql('SELECT ts, open_interest, oi_value FROM metrics_5m WHERE symbol="BTCUSDT" ORDER BY ts', db_oi)
    oi_eth = pd.read_sql('SELECT ts, open_interest, oi_value FROM metrics_5m WHERE symbol="ETHUSDT" ORDER BY ts', db_oi)
    db_oi.close()

    for df in [oi_btc, oi_eth]:
        df['ts'] = pd.to_datetime(df['ts'])
        df.set_index('ts', inplace=True)

    oi_btc_h = oi_btc.resample('1h').last().dropna(subset=['open_interest'])
    oi_eth_h = oi_eth.resample('1h').last().dropna(subset=['open_interest'])

    # Price data
    db_price = sqlite3.connect('D:/XNLH/data/clean_data.db')
    p_btc = pd.read_sql('SELECT ts, close FROM ohlc_1h WHERE symbol="BTC-USDT-SWAP" ORDER BY ts', db_price)
    p_eth = pd.read_sql('SELECT ts, close FROM ohlc_1h WHERE symbol="ETH-USDT-SWAP" ORDER BY ts', db_price)
    db_price.close()

    for df in [p_btc, p_eth]:
        df['ts'] = pd.to_datetime(df['ts'])
        df.set_index('ts', inplace=True)

    # Merge
    btc = oi_btc_h.join(p_btc['close'], how='inner')
    eth = oi_eth_h.join(p_eth['close'], how='inner')

    # Build factor
    for df in [btc, eth]:
        df['oi_val_chg_24h'] = df['oi_value'].pct_change(24)
        df['fwd_24h'] = df['close'].pct_change(24).shift(-24)
        df['fwd_48h'] = df['close'].pct_change(48).shift(-48)

    return btc, eth


# ============================================================
#  Gate 1: Statistical Significance
# ============================================================

def gate1_statistical(df, factor_col='oi_val_chg_24h', fwd_col='fwd_24h', name='BTC'):
    """Gate 1: IC, yearly stability, permutation test, power analysis."""
    print(f'\n{"="*60}')
    print(f'  Gate 1: Statistical Significance — {name}')
    print(f'{"="*60}')

    valid = df[[factor_col, fwd_col]].dropna()
    x, y = valid[factor_col].values, valid[fwd_col].values
    n = len(valid)

    # 1a. IC
    ic, p = stats.spearmanr(x, y)
    print(f'\n  [1a] IC (Spearman)')
    print(f'       IC = {ic:+.4f}, p = {p:.2e}')
    print(f'       N = {n}')
    ic_pass = p < 0.01
    print(f'       {"PASS" if ic_pass else "FAIL"}: p < 0.01')

    # 1b. Yearly stability
    print(f'\n  [1b] Yearly Stability')
    yearly = []
    for yr in sorted(valid.index.year.unique()):
        yy = valid[valid.index.year == yr]
        if len(yy) > 100:
            yc, yp = stats.spearmanr(yy[factor_col], yy[fwd_col])
            yearly.append((yr, yc, yp < 0.05, len(yy)))

    mean_ic = np.mean([y[1] for y in yearly])
    same_sign = sum(1 for y in yearly if np.sign(y[1]) == np.sign(mean_ic))
    stability = same_sign / len(yearly) if yearly else 0

    for yr, yc, sig, nn in yearly:
        marker = 'Y' if sig else 'N'
        print(f'       {yr}: IC={yc:+.4f} (n={nn}) {marker}')

    stability_pass = stability >= 0.7
    print(f'       Stability = {stability:.0%} ({same_sign}/{len(yearly)})')
    print(f'       {"PASS" if stability_pass else "FAIL"}: >= 70%')

    # 1c. Permutation test
    print(f'\n  [1c] Permutation Test (1000x)')
    np.random.seed(42)
    real_ic = ic
    random_ics = np.array([stats.spearmanr(np.random.permutation(x), y)[0] for _ in range(1000)])
    ci_low, ci_high = np.percentile(random_ics, [2.5, 97.5])
    perm_p = np.mean(random_ics >= real_ic) if real_ic > 0 else np.mean(random_ics <= real_ic)

    perm_pass = real_ic < ci_low or real_ic > ci_high
    print(f'       Real IC = {real_ic:+.4f}')
    print(f'       95% CI = [{ci_low:+.4f}, {ci_high:+.4f}]')
    print(f'       Perm p = {perm_p:.4f}')
    print(f'       {"PASS" if perm_pass else "FAIL"}: real IC outside 95% CI')

    # 1d. Power analysis
    print(f'\n  [1d] Power Analysis')
    # Effect size (Cohen's d equivalent for correlation)
    z_ic = np.arctanh(ic)
    se = 1 / np.sqrt(n - 3)
    power_z = z_ic / se
    print(f'       z(IC) = {power_z:.2f} (need > 1.96 for 80% power)')
    power_pass = abs(power_z) > 1.96
    print(f'       {"PASS" if power_pass else "FAIL"}: sufficient power')

    gate1_pass = ic_pass and stability_pass and perm_pass and power_pass
    print(f'\n  Gate 1 Result: {"PASS" if gate1_pass else "FAIL"}')
    return gate1_pass, {'ic': ic, 'p': p, 'stability': stability, 'perm_p': perm_p, 'n': n, 'yearly': yearly}


# ============================================================
#  Gate 2: Economic Significance
# ============================================================

def gate2_economic(df, factor_col='oi_val_chg_24h', fwd_col='fwd_24h', name='BTC'):
    """Gate 2: Quintile returns, PF after costs, decay half-life."""
    print(f'\n{"="*60}')
    print(f'  Gate 2: Economic Significance — {name}')
    print(f'{"="*60}')

    valid = df[[factor_col, fwd_col]].dropna()

    # 2a. Quintile returns
    print(f'\n  [2a] Quintile Returns')
    try:
        valid['q'] = pd.qcut(valid[factor_col], 5, labels=False, duplicates='drop')
        q_ret = valid.groupby('q')[fwd_col].mean()
        q_count = valid.groupby('q')[fwd_col].count()

        for q in sorted(q_ret.index):
            print(f'       Q{q}: ret={q_ret[q]*100:+.3f}% (n={q_count[q]})')

        spread = q_ret.iloc[-1] - q_ret.iloc[0]
        mono = all(q_ret.iloc[i] <= q_ret.iloc[i+1] for i in range(len(q_ret)-1)) or \
               all(q_ret.iloc[i] >= q_ret.iloc[i+1] for i in range(len(q_ret)-1))
        print(f'       Spread (Q4-Q0) = {spread*100:+.3f}%')
        print(f'       Monotonic: {mono}')
    except:
        spread = 0
        mono = False
        print(f'       Failed to compute quintiles')

    quintile_pass = abs(spread) > 0.001
    print(f'       {"PASS" if quintile_pass else "FAIL"}: spread != 0')

    # 2b. Profit Factor after costs
    print(f'\n  [2b] Profit Factor (after costs)')
    # Simulate: long when factor > 70th pct, short when < 30th pct
    cost = 0.0004  # 0.02% maker fee * 2 (entry+exit)
    p_high = valid[factor_col].quantile(0.7)
    p_low = valid[factor_col].quantile(0.3)

    long_rets = valid[valid[factor_col] > p_high][fwd_col] - cost
    short_rets = -valid[valid[factor_col] < p_low][fwd_col] - cost
    all_rets = pd.concat([long_rets, short_rets])

    wins = all_rets[all_rets > 0]
    losses = all_rets[all_rets <= 0]
    pf = abs(wins.sum() / losses.sum()) if len(losses) > 0 and losses.sum() != 0 else float('inf')
    wr = len(wins) / len(all_rets) if len(all_rets) > 0 else 0
    avg_ret = all_rets.mean()

    print(f'       Long signals:  n={len(long_rets)}, avg={long_rets.mean()*100:+.3f}%')
    print(f'       Short signals: n={len(short_rets)}, avg={short_rets.mean()*100:+.3f}%')
    print(f'       PF = {pf:.2f}, WR = {wr:.1%}, Avg = {avg_ret*100:+.3f}%')
    pf_pass = pf > 1.2
    print(f'       {"PASS" if pf_pass else "FAIL"}: PF > 1.2')

    # 2c. Decay half-life
    print(f'\n  [2c] Decay Half-Life')
    max_ic = 0
    half_life = None
    for h in [6, 12, 24, 48, 72, 96, 168]:
        fwd = df['close'].pct_change(h).shift(-h)
        v = pd.DataFrame({'f': df[factor_col], 'r': fwd}).dropna()
        if len(v) > 100:
            ic_h, _ = stats.spearmanr(v['f'], v['r'])
            if abs(ic_h) > abs(max_ic):
                max_ic = ic_h
            if half_life is None and abs(ic_h) <= abs(max_ic) / 2:
                half_life = h
            print(f'       {h:3d}h: IC={ic_h:+.4f}')

    print(f'       Max IC = {max_ic:+.4f}')
    if half_life:
        print(f'       Half-life = {half_life}h')
    else:
        print(f'       Half-life: not reached within 168h')
    decay_pass = half_life is not None and half_life <= 72
    print(f'       {"PASS" if decay_pass else "FAIL"}: half-life <= 72h')

    gate2_pass = quintile_pass and pf_pass and decay_pass
    print(f'\n  Gate 2 Result: {"PASS" if gate2_pass else "FAIL"}')
    return gate2_pass, {'spread': spread, 'pf': pf, 'wr': wr, 'half_life': half_life, 'max_ic': max_ic}


# ============================================================
#  Gate 3: Backtest Validation
# ============================================================

def gate3_backtest(df, factor_col='oi_val_chg_24h', name='BTC'):
    """Gate 3: SLTP engine backtest, Walk-Forward, MDD."""
    print(f'\n{"="*60}')
    print(f'  Gate 3: Backtest Validation — {name}')
    print(f'{"="*60}')

    # Prepare OHLCV
    ohlcv = df[['close']].copy()
    ohlcv['open'] = ohlcv['close'].shift(1)
    ohlcv['high'] = ohlcv[['close', 'open']].max(axis=1) * 1.001
    ohlcv['low'] = ohlcv[['close', 'open']].min(axis=1) * 0.999
    ohlcv = ohlcv.dropna()

    # Build signal: continuous, long when factor > 70th pct, short when < 30th pct
    factor = df[factor_col].reindex(ohlcv.index)
    lookback = 48
    signal = pd.Series(0, index=ohlcv.index, dtype=int)

    for i in range(lookback, len(ohlcv)):
        window = factor.iloc[max(0, i-lookback):i].dropna()
        if len(window) < 20:
            continue
        val = factor.iloc[i]
        if pd.isna(val):
            continue
        p_high = np.percentile(window, 70)
        p_low = np.percentile(window, 30)
        p_mid_high = np.percentile(window, 50)
        p_mid_low = np.percentile(window, 50)

        prev_sig = signal.iloc[i-1] if i > 0 else 0
        if prev_sig == 0:
            if val > p_high:
                signal.iloc[i] = 1
            elif val < p_low:
                signal.iloc[i] = -1
        elif prev_sig == 1:
            if val < p_mid_high:
                signal.iloc[i] = 0
            else:
                signal.iloc[i] = 1
        elif prev_sig == -1:
            if val > p_mid_low:
                signal.iloc[i] = 0
            else:
                signal.iloc[i] = -1

    # 3a. Full backtest
    print(f'\n  [3a] Full Backtest')
    engine = SLTPEngine(
        fixed_sl=0.05, trailing_sl=0.03, take_profit=0.08,
        pos_size=0.30, fee=0.0002, slippage=0.0005,
        max_hold=48, bars_per_year=2190, leverage=1.0,
    )

    bt_signal = signal.reindex(ohlcv.index).fillna(0).astype(int)
    stats_dict, trades, equity = engine.run(ohlcv, bt_signal)

    print(f'       AnnRet:  {stats_dict["AnnRet%"]:+.2f}%')
    print(f'       Sharpe:  {stats_dict["Sharpe"]:.3f}')
    print(f'       MDD:     {stats_dict["MDD%"]:.2f}%')
    print(f'       Trades:  {stats_dict["Trades"]}')
    print(f'       WR:      {stats_dict["WR%"]:.1f}%')
    print(f'       PF:      {stats_dict["PF"]:.2f}')
    print(f'       Disc:    {stats_dict["discrepancy"]:.4f}%')

    sharpe_pass = stats_dict['Sharpe'] > 0.5
    mdd_pass = stats_dict['MDD%'] > -15
    print(f'       {"PASS" if sharpe_pass else "FAIL"}: Sharpe > 0.5')
    print(f'       {"PASS" if mdd_pass else "FAIL"}: MDD > -15%')

    # 3b. Walk-Forward
    print(f'\n  [3b] Walk-Forward (IS=90d, OOS=45d, step=45d)')

    def signal_func(slice_df):
        f = df[factor_col].reindex(slice_df.index)
        sig = pd.Series(0, index=slice_df.index, dtype=int)
        for i in range(lookback, len(slice_df)):
            window = f.iloc[max(0, i-lookback):i].dropna()
            if len(window) < 20:
                continue
            val = f.iloc[i]
            if pd.isna(val):
                continue
            p_high = np.percentile(window, 70)
            p_low = np.percentile(window, 30)
            p_mid = np.percentile(window, 50)
            prev = sig.iloc[i-1]
            if prev == 0:
                if val > p_high:
                    sig.iloc[i] = 1
                elif val < p_low:
                    sig.iloc[i] = -1
            elif prev == 1:
                sig.iloc[i] = 0 if val < p_mid else 1
            elif prev == -1:
                sig.iloc[i] = 0 if val > p_mid else -1
        return sig

    # Use 2160 bars (90 days) IS, 1080 bars (45 days) OOS
    wf_results, wf_global = walk_forward(
        ohlcv, signal_func,
        engine_params=dict(fixed_sl=0.05, trailing_sl=0.03, take_profit=0.08,
                          pos_size=0.30, fee=0.0002, slippage=0.0005,
                          max_hold=48, bars_per_year=2190, leverage=1.0),
        is_bars=2160, oos_bars=1080, step=1080,
    )

    positive = sum(1 for r in wf_results if r['AnnRet%'] > 0)
    total = len(wf_results)
    wf_pct = positive / total if total > 0 else 0

    for r in wf_results:
        print(f'       W{r["window"]}: Ret={r["AnnRet%"]:+.2f}% MDD={r["MDD%"]:.2f}% Trades={r["Trades"]} Sharpe={r["Sharpe"]:.3f}')

    if wf_global:
        print(f'\n       Global: Ret={wf_global["Global_TotalRet%"]:+.2f}% Sharpe={wf_global["Global_Sharpe"]:.3f} MDD={wf_global["Global_MDD%"]:.2f}%')

    wf_pass = wf_pct >= 0.6
    print(f'\n       {positive}/{total} positive windows ({wf_pct:.0%})')
    print(f'       {"PASS" if wf_pass else "FAIL"}: >= 60% positive')

    gate3_pass = sharpe_pass and mdd_pass and wf_pass
    print(f'\n  Gate 3 Result: {"PASS" if gate3_pass else "FAIL"}')
    return gate3_pass, {'sharpe': stats_dict['Sharpe'], 'mdd': stats_dict['MDD%'], 'trades': stats_dict['Trades'],
                         'wf_positive': positive, 'wf_total': total, 'wf_global': wf_global}


# ============================================================
#  Gate 4: Independence
# ============================================================

def gate4_independence(btc, eth, factor_col='oi_val_chg_24h'):
    """Gate 4: Correlation with existing validated factors, incremental IC."""
    print(f'\n{"="*60}')
    print(f'  Gate 4: Independence')
    print(f'{"="*60}')

    # Load existing validated factors from features.db
    db_feat = sqlite3.connect('D:/XNLH/data/features.db')
    btc_feat = pd.read_sql('SELECT ts, ret_6h, ret_24h, volatility_24h, rsi, ema_10_20, mom_6_24 FROM features_1h WHERE symbol="BTC-USDT-SWAP" ORDER BY ts', db_feat)
    db_feat.close()

    btc_feat['ts'] = pd.to_datetime(btc_feat['ts'])
    btc_feat.set_index('ts', inplace=True)

    # Merge
    merged = btc[[factor_col]].join(btc_feat, how='inner').dropna()

    print(f'\n  [4a] Correlation with Existing Factors')
    corr_pass = True
    for col in ['ret_6h', 'ret_24h', 'volatility_24h', 'rsi', 'ema_10_20', 'mom_6_24']:
        if col in merged.columns:
            r, _ = stats.spearmanr(merged[factor_col], merged[col])
            status = 'FAIL' if abs(r) > 0.5 else 'OK'
            if abs(r) > 0.5:
                corr_pass = False
            print(f'       {col:20s}: corr={r:+.4f} {status}')

    print(f'       {"PASS" if corr_pass else "FAIL"}: all |corr| < 0.5')

    # 4b. Incremental IC
    print(f'\n  [4b] Incremental IC')
    # Compare: OI factor alone vs OI + ret_24h combined
    fwd = btc['close'].pct_change(24).shift(-24)
    v = pd.DataFrame({'oi': btc[factor_col], 'ret24': btc_feat['ret_24h'], 'fwd': fwd}).dropna()

    ic_oi, _ = stats.spearmanr(v['oi'], v['fwd'])
    # Combined: equal weight
    combined = v['oi'].rank(pct=True) + v['ret24'].rank(pct=True)
    ic_combo, _ = stats.spearmanr(combined, v['fwd'])

    incremental = abs(ic_combo) - abs(ic_oi)
    print(f'       OI alone:     IC={ic_oi:+.4f}')
    print(f'       OI+ret24h:    IC={ic_combo:+.4f}')
    print(f'       Incremental:  {incremental:+.4f}')
    incr_pass = incremental > 0
    print(f'       {"PASS" if incr_pass else "FAIL"}: incremental IC > 0')

    gate4_pass = corr_pass and incr_pass
    print(f'\n  Gate 4 Result: {"PASS" if gate4_pass else "FAIL"}')
    return gate4_pass, {'corr_ok': corr_pass, 'incremental': incremental}


# ============================================================
#  Main
# ============================================================

def main():
    print('='*60)
    print('  OI FACTOR 4-GATE VALIDATION')
    print('  Factor: oi_val_chg_24h (OI value 24h change)')
    print('='*60)

    btc, eth = load_data()
    print(f'\n  BTC: {len(btc)} hours, {btc.index[0].date()} to {btc.index[-1].date()}')
    print(f'  ETH: {len(eth)} hours, {eth.index[0].date()} to {eth.index[-1].date()}')

    results = {}
    for name, df in [('BTC', btc), ('ETH', eth)]:
        g1, g1d = gate1_statistical(df, name=name)
        g2, g2d = gate2_economic(df, name=name)
        g3, g3d = gate3_backtest(df, name=name)
        g4, g4d = gate4_independence(btc, eth)  # Only run once

        results[name] = {
            'gate1': g1, 'gate2': g2, 'gate3': g3, 'gate4': g4,
            'details': {**g1d, **g2d, **g3d, **g4d},
        }

    # Summary
    print(f'\n{"="*60}')
    print(f'  FINAL VERDICT')
    print(f'{"="*60}')
    for name, r in results.items():
        gates = [r['gate1'], r['gate2'], r['gate3'], r['gate4']]
        passed = sum(gates)
        verdict = 'VALIDATED' if all(gates) else 'REJECT'
        print(f'\n  {name}: {verdict} ({passed}/4 gates passed)')
        print(f'    Gate 1 (Stats):       {"PASS" if r["gate1"] else "FAIL"}')
        print(f'    Gate 2 (Economic):    {"PASS" if r["gate2"] else "FAIL"}')
        print(f'    Gate 3 (Backtest):    {"PASS" if r["gate3"] else "FAIL"}')
        print(f'    Gate 4 (Independent): {"PASS" if r["gate4"] else "FAIL"}')

        d = r['details']
        print(f'    IC={d["ic"]:+.4f}  PF={d["pf"]:.2f}  Sharpe={d["sharpe"]:.3f}  MDD={d["mdd"]:.2f}%')
        print(f'    Stability={d["stability"]:.0%}  WF={d["wf_positive"]}/{d["wf_total"]}')

    print(f'\n{"="*60}')


if __name__ == '__main__':
    main()
