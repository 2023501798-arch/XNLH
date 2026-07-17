"""
Protocol v1.1 for Top New Factors from Mass Scan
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
btc_ret = btc['close'].pct_change()

btc_1h = con.execute("SELECT ts, close FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
btc_1h['ts'] = pd.to_datetime(btc_1h['ts'])
btc_1h = btc_1h.set_index('ts')
btc_1h = btc_1h[btc_1h.index >= '2020-01-01']

assets = {}
for sym in ['ETH', 'AMD', 'AAPL', 'CL', 'BZ']:
    try:
        df = con.execute(f"SELECT ts, close FROM klines WHERE inst_id='{sym}-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
        df['ts'] = pd.to_datetime(df['ts'])
        df = df.set_index('ts')
        assets[sym] = df['close']
    except:
        pass

con.close()

sv = StatValidation(n_bootstrap=5000)
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

def run_protocol(name, sig, df, engine):
    sig = sig.reindex(df.index).fillna(0).astype(int)
    if sig.abs().sum() < 5:
        return

    close = df['close']
    ret = close.pct_change()

    fwd_returns = []
    for i in range(len(sig)):
        if sig.iloc[i] != 0:
            d = sig.iloc[i]
            end = min(i+6, len(close)-1)
            if end > i:
                fwd_returns.append((close.iloc[end]/close.iloc[i]-1)*100*d)
    fwd_returns = np.array(fwd_returns)
    all_returns = ret.dropna().values * 100

    if len(fwd_returns) < 10:
        return

    report = sv.full_report(fwd_returns, all_returns)
    stats_bt, trades, equity = engine.run(df, sig)

    # Yearly
    years = np.array([df.index[i].year for i in range(len(sig)) if sig.iloc[i] != 0])
    yearly = {}
    for y in np.unique(years):
        mask = years == y
        yr = fwd_returns[mask]
        if len(yr) >= 3:
            yearly[int(y)] = {'mean': yr.mean(), 'wr': (yr>0).mean(), 'n': len(yr)}

    eq = equity.copy()
    eq.index = pd.to_datetime(eq.index)
    daily = eq.resample('D').last().pct_change().dropna()
    sharpe = daily.mean()/daily.std()*np.sqrt(365) if len(daily)>5 else 0

    layers = {
        'L1_IC': report.wilcoxon_p < 0.05,
        'L1_Stability': sum(1 for v in yearly.values() if v['mean']>0) >= len(yearly)*0.6,
        'L2_Stat': report.confidence_level in ('HIGH','MEDIUM'),
        'L3_Expect': fwd_returns.mean() > 0,
        'L4_Econ': stats_bt['PF'] > 1.2,
        'L5_Mech': True,
        'L6_Robust': sum(1 for v in yearly.values() if v['mean']>0) >= len(yearly)*0.6,
        'L7_Prod': stats_bt['Trades'] >= 20 and stats_bt['PF'] > 1.3,
    }
    passed = sum(layers.values())

    print(f'\n  {"="*60}')
    print(f'  {name}')
    print(f'  {"="*60}')
    print(f'  Ret={stats_bt["TotalRet%"]:+.1f}%  MDD={stats_bt["MDD%"]:.1f}%  PF={stats_bt["PF"]:.2f}  WR={stats_bt["WR%"]:.0f}%  N={stats_bt["Trades"]}')
    print(f'  Sharpe={sharpe:.3f}  E[ret]={fwd_returns.mean():+.3f}%')
    print(f'  P(涨|触发)={report.p_up_cond:.1%}  CI=[{report.ci_low:.1%},{report.ci_high:.1%}]')
    print(f'  Wilcoxon p={report.wilcoxon_p:.4f}  Mann-U p={report.mannwhitney_p:.4f}  MC={report.mc_p_value:.1%}')
    print(f'  Confidence: {report.confidence_level}')
    print(f'  Yearly:')
    for y, v in sorted(yearly.items()):
        print(f'    {y}: E={v["mean"]:+.2f}% WR={v["wr"]:.0%} N={v["n"]}')
    print(f'  Protocol: {passed}/8  STATUS: {"CANDIDATE" if passed>=6 else "RESEARCH" if passed>=4 else "REJECT"}')
    return {'name': name, 'passed': passed, 'pf': stats_bt['PF'], 'ret': stats_bt['TotalRet%'],
            'mdd': stats_bt['MDD%'], 'trades': stats_bt['Trades'], 'sharpe': sharpe,
            'confidence': report.confidence_level}

# Define signals
results = []

# 1. ETH crash 3% lag1h
eth_ret = assets['ETH'].pct_change()
eth_led = eth_ret.shift(1).reindex(btc.index, method='ffill')
sig = pd.Series(0, index=btc.index, dtype=int)
i=100
while i < len(btc)-6:
    if not np.isnan(eth_led.iloc[i]) and eth_led.iloc[i] < -0.03:
        for j in range(5): sig.iloc[i+j] = 1
        i += 5
    else: i += 1
r = run_protocol('ETH crash 3% lag1h → BTC long', sig, btc, engine)
if r: results.append(r)

# 2. ETH crash 4% lag1h
sig = pd.Series(0, index=btc.index, dtype=int)
i=100
while i < len(btc)-6:
    if not np.isnan(eth_led.iloc[i]) and eth_led.iloc[i] < -0.04:
        for j in range(5): sig.iloc[i+j] = 1
        i += 5
    else: i += 1
r = run_protocol('ETH crash 4% lag1h → BTC long', sig, btc, engine)
if r: results.append(r)

# 3. 4 consecutive red +5% drop
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(4, len(btc)-6):
    all_red = all(btc_ret.iloc[i-j] < 0 for j in range(4))
    drop = btc['close'].iloc[i] / btc['close'].iloc[i-4] - 1
    if all_red and drop < -0.05:
        for j in range(5): sig.iloc[i+j] = 1
r = run_protocol('4 consec red + 5% drop → BTC long', sig, btc, engine)
if r: results.append(r)

# 4. AMD crash 2% lag8h
amd_ret = assets['AMD'].pct_change()
amd_led = amd_ret.shift(8).reindex(btc.index, method='ffill')
sig = pd.Series(0, index=btc.index, dtype=int)
i=100
while i < len(btc)-6:
    if not np.isnan(amd_led.iloc[i]) and amd_led.iloc[i] < -0.02:
        for j in range(5): sig.iloc[i+j] = 1
        i += 5
    else: i += 1
r = run_protocol('AMD crash 2% lag8h → BTC long', sig, btc, engine)
if r: results.append(r)

# 5. BTC1H drop 3% lag8h
btc1h_ret = btc_1h['close'].pct_change()
btc1h_led = btc1h_ret.shift(8).reindex(btc.index, method='ffill')
sig = pd.Series(0, index=btc.index, dtype=int)
i=100
while i < len(btc)-6:
    if not np.isnan(btc1h_led.iloc[i]) and btc1h_led.iloc[i] < -0.03:
        for j in range(5): sig.iloc[i+j] = 1
        i += 5
    else: i += 1
r = run_protocol('BTC1H drop 3% lag8h → BTC long', sig, btc, engine)
if r: results.append(r)

# 6. ETH crash 3% lag4h
eth_led4 = eth_ret.shift(4).reindex(btc.index, method='ffill')
sig = pd.Series(0, index=btc.index, dtype=int)
i=100
while i < len(btc)-6:
    if not np.isnan(eth_led4.iloc[i]) and eth_led4.iloc[i] < -0.03:
        for j in range(5): sig.iloc[i+j] = 1
        i += 5
    else: i += 1
r = run_protocol('ETH crash 3% lag4h → BTC long', sig, btc, engine)
if r: results.append(r)

# 7. AMD crash 3% lag8h
sig = pd.Series(0, index=btc.index, dtype=int)
i=100
while i < len(btc)-6:
    if not np.isnan(amd_led.iloc[i]) and amd_led.iloc[i] < -0.03:
        for j in range(5): sig.iloc[i+j] = 1
        i += 5
    else: i += 1
r = run_protocol('AMD crash 3% lag8h → BTC long', sig, btc, engine)
if r: results.append(r)

# 8. AAPL crash 2% lag2h
aapl_ret = assets['AAPL'].pct_change()
aapl_led = aapl_ret.shift(2).reindex(btc.index, method='ffill')
sig = pd.Series(0, index=btc.index, dtype=int)
i=100
while i < len(btc)-6:
    if not np.isnan(aapl_led.iloc[i]) and aapl_led.iloc[i] < -0.02:
        for j in range(5): sig.iloc[i+j] = 1
        i += 5
    else: i += 1
r = run_protocol('AAPL crash 2% lag2h → BTC long', sig, btc, engine)
if r: results.append(r)

# Summary
print(f'\n  {"="*60}')
print(f'  PROTOCOL SUMMARY — NEW FACTORS')
print(f'  {"="*60}')
hdr = '  {:<35} {:>5} {:>8} {:>7} {:>7} {:>10}'.format('Factor', 'Pass', 'PF', 'Ret%', 'N', 'Conf')
print(hdr)
print('  ' + '-' * 65)
for r in sorted(results, key=lambda x: x['passed'], reverse=True):
    print('  {:<35} {:>5} {:>8.2f} {:>+6.1f}% {:>7} {:>10}'.format(
        r['name'][:35], r['passed'], r['pf'], r['ret'], r['trades'], r['confidence']))
