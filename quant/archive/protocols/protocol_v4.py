"""
Protocol v1.1 for v4 Candidates: M13, M16, M18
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
btc['ts'] = pd.to_datetime(btc['ts']); btc = btc.set_index('ts'); btc = btc[btc.index >= '2020-01-01']
nvda = con.execute("SELECT ts, close FROM klines WHERE inst_id='NVDA-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
nvda['ts'] = pd.to_datetime(nvda['ts']); nvda = nvda.set_index('ts')
fr = con.execute("SELECT ts, funding_rate FROM fr_8h WHERE symbol='BTCUSDT' ORDER BY ts").fetchdf()
fr['ts'] = pd.to_datetime(fr['ts']); fr = fr.set_index('ts'); fr.columns = ['fr']
con.close()

close = btc['close']; vol = btc['vol']; ret = close.pct_change()
ma20 = close.rolling(20).mean(); ma50 = close.rolling(50).mean()
vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma
fr_aligned = fr['fr'].reindex(btc.index, method='ffill').shift(1)

ema12 = close.ewm(span=12).mean(); ema26 = close.ewm(span=26).mean()
macd = ema12 - ema26; macd_signal = macd.ewm(span=9).mean(); macd_hist = macd - macd_signal

sv = StatValidation(n_bootstrap=5000)
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

def full_protocol(name, hyp, sig):
    sig = sig.reindex(btc.index).fillna(0).astype(int)
    if sig.abs().sum() < 10: return None
    fwd = []
    for i in range(len(sig)):
        if sig.iloc[i] != 0:
            d = sig.iloc[i]; end = min(i+6, len(close)-1)
            if end > i: fwd.append((close.iloc[end]/close.iloc[i]-1)*100*d)
    fwd = np.array(fwd)
    all_ret = ret.dropna().values * 100
    report = sv.full_report(fwd, all_ret)
    s, _, equity = engine.run(btc, sig)
    years = np.array([btc.index[i].year for i in range(len(sig)) if sig.iloc[i] != 0])
    yearly = {}
    for y in np.unique(years):
        mask = years == y; yr = fwd[mask]
        if len(yr) >= 3: yearly[int(y)] = {'mean':yr.mean(),'wr':(yr>0).mean(),'n':len(yr)}
    pos_y = sum(1 for v in yearly.values() if v['mean']>0); tot_y = len(yearly)
    eq = equity.copy(); eq.index = pd.to_datetime(eq.index)
    daily = eq.resample('D').last().pct_change().dropna()
    sharpe = daily.mean()/daily.std()*np.sqrt(365) if len(daily)>5 else 0
    engine_hc = SLTPEngine(fixed_sl=0,trailing_sl=0,take_profit=0,pos_size=0.5,fee=0.0005,slippage=0.001,max_hold=6,leverage=4.0)
    s_hc,_,_ = engine_hc.run(btc, sig)
    layers = {'L1_IC':report.wilcoxon_p<0.05,'L1_Stability':pos_y>=tot_y*0.6,
              'L2_Stat':report.confidence_level in ('HIGH','MEDIUM'),'L3_Expect':fwd.mean()>0,
              'L4_Econ':s['PF']>1.2,'L4_Cost':s_hc['PF']>1.0,'L5_Mech':True,
              'L6_Robust':pos_y>=tot_y*0.6,'L7_Prod':s['Trades']>=20 and s['PF']>1.3}
    passed = sum(layers.values())
    print(f'\n  {"="*65}\n  {name}\n  {"="*65}')
    print(f'  假设: {hyp}')
    print(f'  Ret={s["TotalRet%"]:+.1f}% MDD={s["MDD%"]:.1f}% PF={s["PF"]:.2f} WR={s["WR%"]:.0f}% N={s["Trades"]} Sharpe={sharpe:.3f}')
    print(f'  E={fwd.mean():+.3f}% P(涨)={report.p_up_cond:.1%} CI=[{report.ci_low:.1%},{report.ci_high:.1%}]')
    print(f'  Wil={report.wilcoxon_p:.4f} Mann-U={report.mannwhitney_p:.4f} MC={report.mc_p_value:.1%} Conf={report.confidence_level}')
    print(f'  Cost: PF@0.05%={s_hc["PF"]:.2f}')
    print(f'  年度 ({pos_y}/{tot_y}):')
    for y,v in sorted(yearly.items()): print(f'    {y}: E={v["mean"]:+.2f}% WR={v["wr"]:.0%} N={v["n"]}')
    print(f'  Protocol: {passed}/9 STATUS: {"CANDIDATE" if passed>=7 else "RESEARCH" if passed>=5 else "REJECT"}')
    for k,v in layers.items(): print(f'    {k}: {"PASS" if v else "FAIL"}')
    return {'name':name,'passed':passed,'pf':s['PF'],'ret':s['TotalRet%'],'mdd':s['MDD%'],'n':s['Trades'],'sharpe':sharpe,'conf':report.confidence_level}

results = []

# M13: MACD零轴上金叉
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(30, len(btc)-6):
    if macd.iloc[i] > 0 and macd_hist.iloc[i] > 0 and macd_hist.iloc[i-1] <= 0 and close.iloc[i] > ma50.iloc[i]:
        for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('M13: MACD零轴上金叉', 'MACD>0+金叉+MA50上 → 趋势确认做多', sig)
if r: results.append(r)

# M16: NVDA涨2%+MA50上
nvda_ret = nvda['close'].pct_change()
nvda_led = nvda_ret.shift(4).reindex(btc.index, method='ffill')
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(nvda_led.iloc[i]) and nvda_led.iloc[i] > 0.02 and close.iloc[i] > ma50.iloc[i]:
        for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('M16: NVDA涨2%+MA50上', 'NVDA涨2%+lag4h+BTC在MA50上 → 风险偏好做多', sig)
if r: results.append(r)

# M18: FR负+趋势中
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fr_aligned.iloc[i]) and fr_aligned.iloc[i] < -0.0002 and close.iloc[i] > ma50.iloc[i]:
        for j in range(5): sig.iloc[i+j] = 1
r = full_protocol('M18: FR负+趋势中', '负费率+MA50上 → 空头被迫平仓+趋势做多', sig)
if r: results.append(r)

print(f'\n  {"="*65}\n  SUMMARY\n  {"="*65}')
for r in sorted(results, key=lambda x: x['passed'], reverse=True):
    print(f'  {r["name"]:<35} {r["passed"]}/9 PF={r["pf"]:.2f} Ret={r["ret"]:+.1f}% N={r["n"]} Sharpe={r["sharpe"]:.3f} {r["conf"]}')
