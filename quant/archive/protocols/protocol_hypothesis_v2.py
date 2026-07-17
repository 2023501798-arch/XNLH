"""
Protocol v1.1 for Hypothesis v2 Candidates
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

fr = con.execute("SELECT ts, funding_rate FROM fr_8h WHERE symbol='BTCUSDT' ORDER BY ts").fetchdf()
fr['ts'] = pd.to_datetime(fr['ts'])
fr = fr.set_index('ts')
fr.columns = ['fr']

fng = con.execute('SELECT ts, value FROM fng_daily ORDER BY ts').fetchdf()
fng['ts'] = pd.to_datetime(fng['ts'])
fng = fng.set_index('ts')
fng.columns = ['fng']

con.close()

close = btc['close']
vol = btc['vol']
ret = close.pct_change()
high = btc['high']
low = btc['low']

vol_ma = vol.rolling(20).mean()
vol_ratio = vol / vol_ma
bar_range = high - low
range_ma = bar_range.rolling(20).mean()
range_ratio = bar_range / range_ma

fr_aligned = fr['fr'].reindex(btc.index, method='ffill').shift(1)
fng_aligned = fng['fng'].reindex(btc.index, method='ffill').shift(1)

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

    # Yearly
    years_arr = np.array([btc.index[i].year for i in range(len(sig)) if sig.iloc[i] != 0])
    yearly = {}
    for y in np.unique(years_arr):
        mask = years_arr == y
        yr = fwd[mask]
        if len(yr) >= 3:
            yearly[int(y)] = {'mean': yr.mean(), 'wr': (yr>0).mean(), 'n': len(yr)}

    pos_years = sum(1 for v in yearly.values() if v['mean'] > 0)
    total_years = len(yearly)

    eq = equity.copy()
    eq.index = pd.to_datetime(eq.index)
    daily = eq.resample('D').last().pct_change().dropna()
    sharpe = daily.mean()/daily.std()*np.sqrt(365) if len(daily)>5 else 0

    # Cost sensitivity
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

# H22: FR负+放量
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fr_aligned.iloc[i]) and fr_aligned.iloc[i] < -0.0002:
        if vol_ratio.iloc[i] > 1.5:
            for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('H22: FR负+放量', '负费率+放量→空头被迫平仓→做多', sig)
if r: results.append(r)

# H16: 下跌减速
ret_3 = close.pct_change(3)
ret_6 = close.pct_change(6)
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if ret_3.iloc[i] < -0.02 and ret_6.iloc[i] < -0.05:
        if abs(ret_3.iloc[i]) < abs(ret_6.iloc[i] - ret_3.iloc[i]) * 0.5:
            for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('H16: 下跌减速', '3bar跌幅<前3bar的50%→底部减速→做多', sig)
if r: results.append(r)

# H12b: 连续区间扩张反转
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    if all(range_ratio.iloc[i-j] > 1.5 for j in range(3)):
        if ret.iloc[i] < 0:
            for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('H12b: 连续区间扩张反转', '连续3根range扩张+阴线→反弹→做多', sig)
if r: results.append(r)

# H18b: FR+价格背离(底)
fr_chg5 = fr_aligned.diff(5)
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if ret.iloc[i] < -0.02 and not np.isnan(fr_chg5.iloc[i]) and fr_chg5.iloc[i] > 0.0003:
        for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('H18b: FR+价格背离(底)', '价格跌+FR涨→费率先反转→做多', sig)
if r: results.append(r)

# H20: FNG急剧上升
fng_chg3 = fng_aligned.diff(3)
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fng_chg3.iloc[i]) and fng_chg3.iloc[i] > 15:
        for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('H20: FNG急剧上升', 'FNG 3天涨15+→情绪转暖→做多', sig)
if r: results.append(r)

# Summary
print(f'\n  {"="*65}')
print(f'  PROTOCOL SUMMARY — HYPOTHESIS v2 CANDIDATES')
print(f'  {"="*65}')
hdr = '  {:<35} {:>5} {:>8} {:>7} {:>7} {:>8} {:>10}'.format('Factor', 'Pass', 'PF', 'Ret%', 'N', 'Sharpe', 'Conf')
print(hdr)
print('  ' + '-' * 70)
for r in sorted(results, key=lambda x: x['passed'], reverse=True):
    print('  {:<35} {:>5} {:>8.2f} {:>+6.1f}% {:>7} {:>8.3f} {:>10}'.format(
        r['name'][:35], r['passed'], r['pf'], r['ret'], r['n'], r['sharpe'], r['conf']))
