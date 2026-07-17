"""
假设驱动 v4 — 更多动量 + 波动率 + 跨资产

M9-M20 新假设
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

btc_1h = con.execute("SELECT ts, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
btc_1h['ts'] = pd.to_datetime(btc_1h['ts']); btc_1h = btc_1h.set_index('ts'); btc_1h = btc_1h[btc_1h.index >= '2020-01-01']

eth = con.execute("SELECT ts, close FROM klines WHERE inst_id='ETH-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
eth['ts'] = pd.to_datetime(eth['ts']); eth = eth.set_index('ts')

sol = con.execute("SELECT ts, close FROM klines WHERE inst_id='SOL-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
sol['ts'] = pd.to_datetime(sol['ts']); sol = sol.set_index('ts')

nvda = con.execute("SELECT ts, close FROM klines WHERE inst_id='NVDA-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
nvda['ts'] = pd.to_datetime(nvda['ts']); nvda = nvda.set_index('ts')

xau = con.execute("SELECT ts, close FROM klines WHERE inst_id='XAU-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
xau['ts'] = pd.to_datetime(xau['ts']); xau = xau.set_index('ts')

fr = con.execute("SELECT ts, funding_rate FROM fr_8h WHERE symbol='BTCUSDT' ORDER BY ts").fetchdf()
fr['ts'] = pd.to_datetime(fr['ts']); fr = fr.set_index('ts'); fr.columns = ['fr']

fng = con.execute('SELECT ts, value FROM fng_daily ORDER BY ts').fetchdf()
fng['ts'] = pd.to_datetime(fng['ts']); fng = fng.set_index('ts'); fng.columns = ['fng']

con.close()

close = btc['close']; vol = btc['vol']; ret = close.pct_change()
high = btc['high']; low = btc['low']
vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma
ma20 = close.rolling(20).mean(); ma50 = close.rolling(50).mean()
ma100 = close.rolling(100).mean(); ma200 = close.rolling(200).mean()

atr = pd.Series(0.0, index=btc.index)
for i in range(1, len(btc)):
    tr = max(high.iloc[i]-low.iloc[i], abs(high.iloc[i]-close.iloc[i-1]), abs(low.iloc[i]-close.iloc[i-1]))
    atr.iloc[i] = tr
atr_ma = atr.rolling(20).mean(); atr_ratio = atr / atr_ma

fr_aligned = fr['fr'].reindex(btc.index, method='ffill').shift(1)
fng_aligned = fng['fng'].reindex(btc.index, method='ffill').shift(1)

# RSI
delta = close.diff()
gain = delta.clip(lower=0).rolling(14).mean()
loss = (-delta.clip(upper=0)).rolling(14).mean()
rsi = 100 - 100 / (1 + gain/(loss+1e-10))

# MACD
ema12 = close.ewm(span=12).mean(); ema26 = close.ewm(span=26).mean()
macd = ema12 - ema26; macd_signal = macd.ewm(span=9).mean(); macd_hist = macd - macd_signal

sv = StatValidation(n_bootstrap=5000)
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

results = []

def evaluate(name, hyp, sig, eng=engine):
    sig = sig.reindex(btc.index).fillna(0).astype(int)
    if sig.abs().sum() < 10: return
    fwd = []
    for i in range(len(sig)):
        if sig.iloc[i] != 0:
            d = sig.iloc[i]; end = min(i+6, len(close)-1)
            if end > i: fwd.append((close.iloc[end]/close.iloc[i]-1)*100*d)
    fwd = np.array(fwd)
    all_ret = ret.dropna().values * 100
    report = sv.full_report(fwd, all_ret)
    s, _, _ = eng.run(btc, sig)
    years = np.array([btc.index[i].year for i in range(len(sig)) if sig.iloc[i] != 0])
    yearly = {}
    for y in np.unique(years):
        mask = years == y; yr = fwd[mask]
        if len(yr) >= 3: yearly[int(y)] = yr.mean()
    pos_y = sum(1 for v in yearly.values() if v > 0); tot_y = len(yearly)
    passed = sum([report.wilcoxon_p < 0.05, report.confidence_level in ('HIGH','MEDIUM'),
                  fwd.mean() > 0, s['PF'] > 1.2, pos_y >= tot_y * 0.6])
    status = 'CANDIDATE' if passed >= 4 else 'RESEARCH' if passed >= 3 else 'REJECT'
    print(f'  {name}: {status} Ret={s["TotalRet%"]:+.1f}% PF={s["PF"]:.2f} WR={s["WR%"]:.0f}% N={s["Trades"]} E={fwd.mean():+.3f}% Wil={report.wilcoxon_p:.4f} Y={pos_y}/{tot_y}')
    if status != 'REJECT':
        results.append({'name':name,'status':status,'pf':s['PF'],'ret':s['TotalRet%'],'n':s['Trades'],'wr':s['WR%'],'e':fwd.mean()})

# M9: 趋势中的连续缩量回调 (连续2根缩量阴线在MA50上)
print('\n=== M9: 连续缩量回调 ===')
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(52, len(btc)-6):
    above_ma = close.iloc[i] > ma50.iloc[i]
    two_red = ret.iloc[i] < 0 and ret.iloc[i-1] < 0
    low_vol = vol_ratio.iloc[i] < 0.7 and vol_ratio.iloc[i-1] < 0.7
    if above_ma and two_red and low_vol:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M9: 趋势中连续缩量回调', 'MA50上+连续2阴+连续缩量 → 健康回调', sig)

# M10: 趋势中的RSI回调到40-50区间
print('\n=== M10: 趋势+RSI回调 ===')
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    above_ma = close.iloc[i] > ma50.iloc[i] and ma20.iloc[i] > ma50.iloc[i]
    rsi_pullback = 35 < rsi.iloc[i] < 50
    if above_ma and rsi_pullback:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M10: 趋势+RSI回调40-50', 'MA50上+MA20>MA50+RSI 35-50 → 回调买入', sig)

# M11: 趋势中的布林带下轨反弹
print('\n=== M11: 布林带 ===')
bb_mid = close.rolling(20).mean()
bb_std = close.rolling(20).std()
bb_lower = bb_mid - 2 * bb_std
bb_upper = bb_mid + 2 * bb_std
bb_width = (bb_upper - bb_lower) / bb_mid

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    above_ma = close.iloc[i] > ma50.iloc[i]
    near_lower = close.iloc[i] < bb_lower.iloc[i] * 1.01
    if above_ma and near_lower:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M11: 趋势+布林下轨', 'MA50上+价格触及布林下轨 → 回调买入', sig)

# M12: 布林带收缩后突破
print('\n=== M12: 布林收缩突破 ===')
bb_width_ma = bb_width.rolling(20).mean()
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(42, len(btc)-6):
    squeeze = bb_width.iloc[i] < bb_width_ma.iloc[i] * 0.7
    if squeeze and close.iloc[i] > bb_upper.iloc[i]:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M12: 布林收缩后向上突破', '布林带收缩+向上突破 → 波动率扩张做多', sig)

# M13: 趋势中的MACD零轴上方金叉
print('\n=== M13: MACD零轴上金叉 ===')
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(30, len(btc)-6):
    above_zero = macd.iloc[i] > 0
    golden_cross = macd_hist.iloc[i] > 0 and macd_hist.iloc[i-1] <= 0
    above_ma = close.iloc[i] > ma50.iloc[i]
    if above_zero and golden_cross and above_ma:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M13: MACD零轴上金叉', 'MACD>0+金叉+MA50上 → 趋势确认', sig)

# M14: ETH动量领先 (ETH涨→BTC跟涨)
print('\n=== M14: ETH动量领先 ===')
eth_ret = eth['close'].pct_change()
eth_ma20 = eth['close'].rolling(20).mean()
eth_ma50 = eth['close'].rolling(50).mean()

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(50, len(btc)-6):
    eth_uptrend = eth['close'].iloc[i] > eth_ma50.iloc[i]
    eth_strong = eth_ret.iloc[i] > 0.02
    btc_lagging = ret.iloc[i] < 0.01
    if eth_uptrend and eth_strong and btc_lagging:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M14: ETH强+BTC滞后', 'ETH涨2%+BTC未跟 → BTC将跟涨', sig)

# M15: SOL动量领先 (SOL涨→BTC跟涨)
print('\n=== M15: SOL动量领先 ===')
sol_ret = sol['close'].pct_change()
sol_led = sol_ret.shift(1).reindex(btc.index, method='ffill')

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(sol_led.iloc[i]) and sol_led.iloc[i] > 0.03:
        if close.iloc[i] > ma50.iloc[i]:
            for j in range(5): sig.iloc[i+j] = 1
evaluate('M15: SOL涨3%+MA50上', 'SOL涨3%+BTC在MA50上 → 风险偏好做多', sig)

# M16: NVDA动量领先 (NVDA涨→BTC跟涨)
print('\n=== M16: NVDA动量领先 ===')
nvda_ret = nvda['close'].pct_change()
nvda_led = nvda_ret.shift(4).reindex(btc.index, method='ffill')

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(nvda_led.iloc[i]) and nvda_led.iloc[i] > 0.02:
        if close.iloc[i] > ma50.iloc[i]:
            for j in range(5): sig.iloc[i+j] = 1
evaluate('M16: NVDA涨2%+MA50上', 'NVDA涨2%+BTC在MA50上 → 风险偏好做多', sig)

# M17: 量价齐升确认 (连续3根放量上涨)
print('\n=== M17: 量价齐升 ===')
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(30, len(btc)-6):
    up3 = all(ret.iloc[i-j] > 0.005 for j in range(3))
    vol3 = all(vol_ratio.iloc[i-j] > 1.0 for j in range(3))
    above_ma = close.iloc[i] > ma50.iloc[i]
    if up3 and vol3 and above_ma:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M17: 量价齐升3根', '连续3根放量上涨+MA50上 → 趋势确认', sig)

# M18: FR负+趋势中 (负费率在上涨趋势中 → 更强信号)
print('\n=== M18: FR负+趋势中 ===')
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    fr_neg = not np.isnan(fr_aligned.iloc[i]) and fr_aligned.iloc[i] < -0.0002
    uptrend = close.iloc[i] > ma50.iloc[i]
    if fr_neg and uptrend:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M18: FR负+趋势中', '负费率+MA50上 → 空头被迫平仓+趋势做多', sig)

# M19: FNG恐慌+趋势中
print('\n=== M19: FNG恐慌+趋势中 ===')
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    fng_low = not np.isnan(fng_aligned.iloc[i]) and fng_aligned.iloc[i] < 30
    uptrend = close.iloc[i] > ma100.iloc[i]
    if fng_low and uptrend:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M19: FNG恐慌+趋势中', 'FNG<30+MA100上 → 恐慌回调在上涨趋势中', sig)

# M20: 趋势中的成交量萎缩到极低后放量
print('\n=== M20: 缩量后放量 ===')
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(25, len(btc)-6):
    above_ma = close.iloc[i] > ma50.iloc[i]
    vol_shrink = vol_ratio.iloc[i-1] < 0.5
    vol_expand = vol_ratio.iloc[i] > 1.5
    price_up = ret.iloc[i] > 0
    if above_ma and vol_shrink and vol_expand and price_up:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M20: 缩量后放量涨', 'MA50上+量缩到0.5x后放量1.5x涨 → 趋势重启', sig)

# M21: BTC内部跨周期 (1H涨+4H涨 → 多周期确认)
print('\n=== M21: 多周期确认 ===')
btc1h_ret = btc_1h['close'].pct_change()
btc1h_ma20 = btc_1h['close'].rolling(20).mean()
btc1h_up = (btc_1h['close'] > btc1h_ma20).reindex(btc.index, method='ffill')

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    h4_up = ret.iloc[i] > 0.005
    h1_up = not np.isnan(btc1h_up.iloc[i]) and btc1h_up.iloc[i]
    above_ma = close.iloc[i] > ma50.iloc[i]
    if h4_up and h1_up and above_ma:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M21: 多周期确认(1H+4H)', '4H涨+1H在MA20上+MA50上 → 多周期趋势确认', sig)

# M22: XAU跌+BTC涨 (避险退潮 → BTC受益)
print('\n=== M22: 避险退潮 ===')
xau_ret = xau['close'].pct_change()
xau_led = xau_ret.shift(1).reindex(btc.index, method='ffill')

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    xau_down = not np.isnan(xau_led.iloc[i]) and xau_led.iloc[i] < -0.005
    btc_up = ret.iloc[i] > 0.01
    if xau_down and btc_up:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M22: 避险退潮', 'XAU跌+BTC涨 → 避险退潮风险偏好做多', sig)

# M23: 趋势中的连续更高低点
print('\n=== M23: 更高低点 ===')
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(5, len(btc)-6):
    above_ma = close.iloc[i] > ma50.iloc[i]
    higher_low = low.iloc[i] > low.iloc[i-2]
    higher_high = high.iloc[i] > high.iloc[i-2]
    if above_ma and higher_low and higher_high:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('M23: 趋势中更高高低点', 'MA50上+连续更高高点更低低点 → 趋势延续', sig)

# Summary
print(f'\n{"="*60}')
print(f'  v4 总结: {len(results)} CANDIDATE')
print(f'{"="*60}')
hdr = '  {:<35} {:<10} {:>6} {:>5} {:>6} {:>5}'.format('假设','判定','PF','WR','E_ret','N')
print(hdr); print('  '+'-'*65)
for r in results:
    print('  {:<35} {:<10} {:>6.2f} {:>4.0f}% {:>+5.2f}% {:>5}'.format(
        r['name'][:35],r['status'],r['pf'],r['wr'],r['e'],r['n']))
