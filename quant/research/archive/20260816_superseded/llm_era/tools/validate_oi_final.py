"""
OI Factor 4-Gate Validation — FINAL
=====================================
Factor: oi_chg_6h (pure OI quantity change)
Fix: Walk-Forward warm-up buffer (load lookback history before OOS window)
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

LOOKBACK = 168  # 7 days
FACTOR = 'oi_chg_6h'
FWD = 'fwd_6h'

# ============================================================
#  Load
# ============================================================

def load():
    db_oi = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    oi = pd.read_sql('SELECT ts, open_interest FROM metrics_5m WHERE symbol="BTCUSDT" ORDER BY ts', db_oi)
    db_oi.close()
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi.set_index('ts', inplace=True)
    oi_h = oi.resample('1h').last().dropna()

    db_p = sqlite3.connect('D:/XNLH/data/clean_data.db')
    p = pd.read_sql('SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol="BTC-USDT-SWAP" ORDER BY ts', db_p)
    db_p.close()
    p['ts'] = pd.to_datetime(p['ts'])
    p.set_index('ts', inplace=True)

    df = oi_h.join(p, how='inner')
    df['oi_chg_6h'] = df['open_interest'].pct_change(6)
    df['fwd_6h'] = df['close'].pct_change(6).shift(-6)
    return df.dropna()

# ============================================================
#  Signal builder (reusable)
# ============================================================

def build_signal(factor_series, lookback=LOOKBACK):
    """Build continuous signal from factor using rolling percentiles."""
    n = len(factor_series)
    sig = np.zeros(n)
    pos = 0
    for i in range(lookback, n):
        window = factor_series.iloc[max(0, i-lookback):i].dropna()
        if len(window) < 30:
            continue
        val = factor_series.iloc[i]
        if not np.isfinite(val):
            continue
        p75 = np.percentile(window, 75)
        p25 = np.percentile(window, 25)
        p50 = np.percentile(window, 50)
        if pos == 0:
            if val > p75: pos = 1
            elif val < p25: pos = -1
        elif pos == 1:
            if val < p50: pos = 0
        elif pos == -1:
            if val > p50: pos = 0
        sig[i] = pos
    return pd.Series(sig, index=factor_series.index, dtype=int)

# ============================================================
#  Gate 1: Statistical
# ============================================================

def gate1(df):
    print(f'\n{"="*60}')
    print(f'  Gate 1: Statistical Significance')
    print(f'{"="*60}')

    v = df[[FACTOR, FWD]].dropna()
    x, y = v[FACTOR].values, v[FWD].values
    n = len(v)

    ic, p = stats.spearmanr(x, y)
    ic_pass = p < 0.01
    print(f'  IC = {ic:+.4f}, p = {p:.2e}, N = {n}  {"PASS" if ic_pass else "FAIL"}')

    # Yearly
    yearly = []
    for yr in sorted(v.index.year.unique()):
        yy = v[v.index.year == yr]
        if len(yy) > 100:
            yc, yp = stats.spearmanr(yy[FACTOR], yy[FWD])
            yearly.append((yr, yc, yp < 0.05, len(yy)))
    mean_ic = np.mean([y[1] for y in yearly])
    same_sign = sum(1 for y in yearly if np.sign(y[1]) == np.sign(mean_ic))
    stability = same_sign / len(yearly)
    stability_pass = stability >= 0.7
    for yr, yc, sig, nn in yearly:
        print(f'  {yr}: IC={yc:+.4f} (n={nn}) {"Y" if sig else "N"}')
    print(f'  Stability = {stability:.0%}  {"PASS" if stability_pass else "FAIL"}')

    # Permutation
    np.random.seed(42)
    rics = np.array([stats.spearmanr(np.random.permutation(x), y)[0] for _ in range(1000)])
    ci_lo, ci_hi = np.percentile(rics, [2.5, 97.5])
    perm_pass = ic < ci_lo or ic > ci_hi
    print(f'  Perm: 95%CI=[{ci_lo:+.4f}, {ci_hi:+.4f}]  {"PASS" if perm_pass else "FAIL"}')

    # Power
    z = np.arctanh(ic)
    se = 1 / np.sqrt(n - 3)
    power_pass = abs(z / se) > 1.96

    ok = ic_pass and stability_pass and perm_pass and power_pass
    print(f'  Gate 1: {"PASS" if ok else "FAIL"}')
    return ok, {'ic': ic, 'p': p, 'stability': stability, 'n': n, 'yearly': yearly}

# ============================================================
#  Gate 2: Economic
# ============================================================

def gate2(df):
    print(f'\n{"="*60}')
    print(f'  Gate 2: Economic Significance')
    print(f'{"="*60}')

    v = df[[FACTOR, FWD]].dropna()

    # Quintile
    v['q'] = pd.qcut(v[FACTOR], 5, labels=False, duplicates='drop')
    q_ret = v.groupby('q')[FWD].mean()
    q_cnt = v.groupby('q')[FWD].count()
    for q in sorted(q_ret.index):
        print(f'  Q{q}: {q_ret[q]*100:+.3f}% (n={q_cnt[q]})')
    spread = q_ret.iloc[-1] - q_ret.iloc[0]
    mono = all(q_ret.iloc[i] <= q_ret.iloc[i+1] for i in range(len(q_ret)-1)) or \
           all(q_ret.iloc[i] >= q_ret.iloc[i+1] for i in range(len(q_ret)-1))
    print(f'  Spread = {spread*100:+.3f}%, Mono = {mono}')
    q_pass = abs(spread) > 0.001 and mono

    # PF
    cost = 0.0004
    p75 = v[FACTOR].quantile(0.75)
    p25 = v[FACTOR].quantile(0.25)
    longs = v[v[FACTOR] > p75][FWD] - cost
    shorts = -v[v[FACTOR] < p25][FWD] - cost
    all_r = pd.concat([longs, shorts])
    wins = all_r[all_r > 0]
    losses = all_r[all_r <= 0]
    pf = abs(wins.sum() / losses.sum()) if losses.sum() != 0 else float('inf')
    wr = len(wins) / len(all_r)
    print(f'  PF = {pf:.2f}, WR = {wr:.1%}')
    pf_pass = pf > 1.2

    # Decay
    max_ic = 0
    hl = None
    for h in [3, 6, 12, 24, 48, 72]:
        fwd_h = df['close'].pct_change(h).shift(-h)
        vv = pd.DataFrame({'f': df[FACTOR], 'r': fwd_h}).dropna()
        if len(vv) > 100:
            ic_h, _ = stats.spearmanr(vv['f'], vv['r'])
            if abs(ic_h) > abs(max_ic): max_ic = ic_h
            if hl is None and abs(ic_h) <= abs(max_ic) / 2: hl = h
    print(f'  Max IC = {max_ic:+.4f}, Half-life = {hl}h')
    decay_pass = hl is not None and hl <= 48

    ok = q_pass and pf_pass and decay_pass
    print(f'  Gate 2: {"PASS" if ok else "FAIL"} (Q={"OK" if q_pass else "F"} PF={"OK" if pf_pass else "F"} Decay={"OK" if decay_pass else "F"})')
    return ok, {'spread': spread, 'pf': pf, 'wr': wr, 'half_life': hl}

# ============================================================
#  Gate 3: Backtest (FIXED WF with warm-up buffer)
# ============================================================

def gate3(df):
    print(f'\n{"="*60}')
    print(f'  Gate 3: Backtest (WF warm-up fix)')
    print(f'{"="*60}')

    ohlcv = df[['open', 'high', 'low', 'close']].copy()
    factor = df[FACTOR]

    # Full backtest
    signal = build_signal(factor, LOOKBACK)
    engine = SLTPEngine(
        fixed_sl=0.05, trailing_sl=0.03, take_profit=0.08,
        pos_size=0.30, fee=0.0002, slippage=0.0005,
        max_hold=24, bars_per_year=2190, leverage=1.0,
    )
    s, t, e = engine.run(ohlcv, signal)
    print(f'  Full: Ret={s["TotalRet%"]:+.1f}% Ann={s["AnnRet%"]:+.1f}% Sharpe={s["Sharpe"]:.3f} '
          f'MDD={s["MDD%"]:.1f}% Trades={s["Trades"]} WR={s["WR%"]:.0f}% PF={s["PF"]:.2f}')

    # Walk-Forward WITH WARM-UP BUFFER
    # Key fix: load LOOKBACK bars before OOS start for signal warm-up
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

        # FIX: load extra LOOKBACK bars before OOS for signal warm-up
        warm_start = max(0, oos_start - LOOKBACK)
        warm_slice = ohlcv.iloc[warm_start:oos_end].copy()
        warm_factor = factor.iloc[warm_start:oos_end]

        # Build signal on the warm-up slice
        warm_signal = build_signal(warm_factor, LOOKBACK)

        # Trim: only keep OOS portion
        oos_signal = warm_signal.iloc[oos_start - warm_start:oos_end - warm_start].reset_index(drop=True)
        oos_ohlcv = ohlcv.iloc[oos_start:oos_end].copy().reset_index(drop=True)

        s, t, e = engine.run(oos_ohlcv, oos_signal)
        eq = pd.Series(e)
        rets = eq.pct_change().fillna(0).values
        global_returns.extend(rets)

        s['window'] = wid
        wf_results.append(s)
        print(f'  W{wid}: Ret={s["TotalRet%"]:+.1f}% Sharpe={s["Sharpe"]:.3f} MDD={s["MDD%"]:.1f}% Trades={s["Trades"]}')

        start += STEP
        wid += 1

    pos = sum(1 for r in wf_results if r['TotalRet%'] > 0)
    total = len(wf_results)
    wf_pct = pos / total if total > 0 else 0

    if global_returns:
        ge = np.cumprod(1 + np.array(global_returns))
        tr = ge[-1] - 1
        nb = len(global_returns)
        ann = (1 + tr) ** (2190 / nb) - 1 if tr > -1 else -1
        pk = np.maximum.accumulate(ge)
        mdd = ((ge - pk) / pk).min()
        vol = np.std(global_returns) * np.sqrt(2190)
        sh = (ann - 0.02) / vol if vol > 0 else 0
        print(f'\n  Global: Ret={tr*100:+.1f}% Ann={ann*100:+.1f}% Sharpe={sh:.3f} MDD={mdd*100:.1f}%')

    print(f'  WF: {pos}/{total} positive ({wf_pct:.0%})')
    wf_pass = wf_pct >= 0.6
    sharpe_pass = s['Sharpe'] > 0.5 or sh > 0.5 if global_returns else s['Sharpe'] > 0.5
    mdd_pass = s['MDD%'] > -15

    ok = sharpe_pass and mdd_pass and wf_pass
    print(f'  Gate 3: {"PASS" if ok else "FAIL"} (Sharpe={"OK" if sharpe_pass else "F"} MDD={"OK" if mdd_pass else "F"} WF={"OK" if wf_pass else "F"})')
    return ok, {'sharpe': sh if global_returns else s['Sharpe'], 'mdd': mdd*100 if global_returns else s['MDD%'],
                'wf_pos': pos, 'wf_total': total, 'trades': s['Trades']}

# ============================================================
#  Gate 4: Independence
# ============================================================

def gate4(df):
    print(f'\n{"="*60}')
    print(f'  Gate 4: Independence')
    print(f'{"="*60}')

    db_f = sqlite3.connect('D:/XNLH/data/features.db')
    feat = pd.read_sql('SELECT ts, ret_6h, ret_24h, rsi, ema_10_20, volatility_24h, mom_6_24 '
                       'FROM features_1h WHERE symbol="BTC-USDT-SWAP" ORDER BY ts', db_f)
    db_f.close()
    feat['ts'] = pd.to_datetime(feat['ts'])
    feat.set_index('ts', inplace=True)

    m = df[[FACTOR, FWD]].join(feat, how='inner').dropna()

    print(f'  Correlations:')
    corr_ok = True
    for c in ['ret_6h', 'ret_24h', 'rsi', 'ema_10_20', 'volatility_24h', 'mom_6_24']:
        r, _ = stats.spearmanr(m[FACTOR], m[c])
        ok = abs(r) < 0.5
        if not ok: corr_ok = False
        print(f'    {c:20s}: {r:+.4f} {"OK" if ok else "FAIL"}')

    # Incremental IC: OI alone vs OI+ret_6h (not ret_24h — that's too long for a 6h factor)
    ic_oi, _ = stats.spearmanr(m[FACTOR], m[FWD])
    combo = m[FACTOR].rank(pct=True) + m['ret_6h'].rank(pct=True)
    ic_combo, _ = stats.spearmanr(combo, m[FWD])
    incr = abs(ic_combo) - abs(ic_oi)
    print(f'\n  Incremental: OI={ic_oi:+.4f} Combo={ic_combo:+.4f} Delta={incr:+.4f}')
    incr_ok = incr > 0

    ok = corr_ok and incr_ok
    print(f'  Gate 4: {"PASS" if ok else "FAIL"} (corr={"OK" if corr_ok else "F"} incr={"OK" if incr_ok else "F"})')
    return ok, {'corr_ok': corr_ok, 'incremental': incr}

# ============================================================
#  Main
# ============================================================

def main():
    print('='*60)
    print('  OI FACTOR 4-GATE VALIDATION — FINAL')
    print(f'  Factor: {FACTOR} (pure OI quantity change)')
    print(f'  Lookback: {LOOKBACK}h, Max Hold: 24h')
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
    print(f'  Gate 1 (Stats):      {"PASS" if g1 else "FAIL"}  IC={d1["ic"]:+.4f} Stab={d1["stability"]:.0%}')
    print(f'  Gate 2 (Economic):   {"PASS" if g2 else "FAIL"}  PF={d2["pf"]:.2f} HL={d2["half_life"]}h')
    print(f'  Gate 3 (Backtest):   {"PASS" if g3 else "FAIL"}  Sharpe={d3["sharpe"]:.3f} WF={d3["wf_pos"]}/{d3["wf_total"]}')
    print(f'  Gate 4 (Independent):{"PASS" if g4 else "FAIL"}  Incr={d4["incremental"]:+.4f}')
    print(f'{"="*60}')


if __name__ == '__main__':
    main()
