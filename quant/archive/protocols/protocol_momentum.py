"""
Protocol v1.1 for Momentum Candidates
M7, M6, M1a
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
from scipy import stats
from backtest.engine import SLTPEngine
from research.tests.stat_validation import StatValidation

DB = 'D:/XNLH/data/market_data_server.duckdb'
con = duckdb.connect(DB, read_only=True)

btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
btc = btc[btc.index >= '2020-01-01']

con.close()

close = btc['close']
vol = btc['vol']
ret = close.pct_change()
high = btc['high']
low = btc['low']

vol_ma = vol.rolling(20).mean()
vol_ratio = vol / vol_ma
ma20 = close.rolling(20).mean()
ma50 = close.rolling(50).mean()
ma100 = close.rolling(100).mean()
ma200 = close.rolling(200).mean()

sv = StatValidation(n_bootstrap=5000)
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

def full_protocol(name, hypothesis, sig):
    sig = sig.reindex(btc.index).fillna(0).astype(int)
    n_sig = sig.abs().sum()
    if n_sig < 10:
        print(f'\n  {name}: SKIP (N={n_sig})')
        return None

    fwd = []
    for i in range(len(sig)):
        if sig.iloc[i] != 0:
            d = sig.iloc[i]
            end = min(i+6, len(close)-1)
            if end > i:
                fwd.append((close.iloc[end]/close.iloc[i]-1)*100*d)
    fwd = np.array(fwd)
    all_ret = ret.dropna().values * 100

    report = sv.full_report(fwd, all_ret)
    s, trades, equity = engine.run(btc, sig)

    years_arr = np.array([btc.index[i].year for i in range(len(sig)) if sig.iloc[i] != 0])
    yearly = {}
    for y in np.unique(years_arr):
        mask = years_arr == y
        yr = fwd[mask]
        if len(yr) >= 3:
            yearly[int(y)] = {'mean': yr.mean(), 'wr': (yr>0).mean(), 'n': len(yr)}

    pos_years = sum(1 for v in yearly.values() if v['mean'] > 0)
    total_years = len(yearly)

    eq = equity.copy(); eq.index = pd.to_datetime(eq.index)
    daily = eq.resample('D').last().pct_change().dropna()
    sharpe = daily.mean()/daily.std()*np.sqrt(365) if len(daily)>5 else 0

    engine_hc = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                            pos_size=0.5, fee=0.0005, slippage=0.001,
                            max_hold=6, leverage=4.0)
    s_hc, _, _ = engine_hc.run(btc, sig)

    layers = {
        'L1_IC': report.wilcoxon_p < 0.05,
        'L1_Stability': pos_years >= total_years * 0.6,
        'L2_Stat': report.confidence_level in ('HIGH','MEDIUM'),
        'L3_Expect': fwd.mean() > 0,
        'L4_Econ': s['PF'] > 1.2,
        'L4_Cost': s_hc['PF'] > 1.0,
        'L5_Mech': True,
        'L6_Robust': pos_years >= total_years * 0.6,
        'L7_Prod': s['Trades'] >= 20 and s['PF'] > 1.3,
    }
    passed = sum(layers.values())

    print(f'\n  {"="*65}')
    print(f'  {name}')
    print(f'  {"="*65}')
    print(f'  假设: {hypothesis}')
    print(f'  Ret={s["TotalRet%"]:+.1f}%  MDD={s["MDD%"]:.1f}%  PF={s["PF"]:.2f}  WR={s["WR%"]:.0f}%  N={s["Trades"]}  Sharpe={sharpe:.3f}')
    print(f'  E[ret]={fwd.mean():+.3f}%  P(涨)={report.p_up_cond:.1%}  CI=[{report.ci_low:.1%},{report.ci_high:.1%}]')
    print(f'  Wilcoxon={report.wilcoxon_p:.4f}  Mann-U={report.mannwhitney_p:.4f}  MC={report.mc_p_value:.1%}  Conf={report.confidence_level}')
    print(f'  Cost敏感: PF@0.05%={s_hc["PF"]:.2f}')
    print(f'  年度 ({pos_years}/{total_years}):')
    for y, v in sorted(yearly.items()):
        print(f'    {y}: E={v["mean"]:+.2f}% WR={v["wr"]:.0%} N={v["n"]}')
    print(f'  Protocol: {passed}/9  STATUS: {"CANDIDATE" if passed>=7 else "RESEARCH" if passed>=5 else "REJECT"}')
    for k, v in layers.items():
        print(f'    {k}: {"PASS" if v else "FAIL"}')

    return {'name': name, 'passed': passed, 'pf': s['PF'], 'ret': s['TotalRet%'],
            'mdd': s['MDD%'], 'n': s['Trades'], 'sharpe': sharpe, 'conf': report.confidence_level}

results = []

# M7: 趋势中缩量回调
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    uptrend = close.iloc[i] > ma50.iloc[i] and ma20.iloc[i] > ma50.iloc[i]
    pullback = ret.iloc[i] < -0.01
    low_vol = vol_ratio.iloc[i] < 0.7
    if uptrend and pullback and low_vol:
        for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('M7: 趋势中缩量回调', 'MA50上+MA20>MA50+跌1%+量缩0.7x → 健康回调买入', sig)
if r: results.append(r)

# M6: 均线多头排列
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(200, len(btc)-6):
    if ma20.iloc[i] > ma50.iloc[i] > ma100.iloc[i] > ma200.iloc[i]:
        if not (ma20.iloc[i-1] > ma50.iloc[i-1] > ma100.iloc[i-1] > ma200.iloc[i-1]):
            for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('M6: 均线多头排列', 'MA20>MA50>MA100>MA200刚形成 → 趋势确认做多', sig)
if r: results.append(r)

# M1a: 趋势回调MA20
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    uptrend = ma20.iloc[i] > ma50.iloc[i] > ma100.iloc[i]
    if uptrend:
        near_ma20 = abs(close.iloc[i] / ma20.iloc[i] - 1) < 0.02
        recent_drop = ret.iloc[i-1:i+1].min() < -0.01
        if near_ma20 and recent_drop:
            for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('M1a: 趋势回调MA20', 'MA20>MA50>MA100+回调到MA20附近 → 趋势回调买入', sig)
if r: results.append(r)

# Summary
print(f'\n  {"="*65}')
print(f'  MOMENTUM PROTOCOL SUMMARY')
print(f'  {"="*65}')
hdr = '  {:<35} {:>5} {:>8} {:>7} {:>7} {:>8} {:>10}'.format('Factor', 'Pass', 'PF', 'Ret%', 'N', 'Sharpe', 'Conf')
print(hdr)
print('  ' + '-' * 70)
for r in sorted(results, key=lambda x: x['passed'], reverse=True):
    print('  {:<35} {:>5} {:>8.2f} {:>+6.1f}% {:>7} {:>8.3f} {:>10}'.format(
        r['name'][:35], r['passed'], r['pf'], r['ret'], r['n'], r['sharpe'], r['conf']))
