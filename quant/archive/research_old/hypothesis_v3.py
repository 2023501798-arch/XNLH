"""
假设驱动因子研究 v3 — 新假设

思路: 之前通过的都是"跌了买"，2026熊市失效。
需要找不依赖方向的因子，或者做空因子。

新假设方向:
1. 波动率交易 — 波动率收缩后扩张 → 顺势
2. 动量因子 — 涨势确认后追涨（非反转）
3. 微观结构 — 大单方向、买卖比
4. 跨资产动量 — 领先指标确认方向
5. 做空信号 — 找能做空的因子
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
btc_1h['ts'] = pd.to_datetime(btc_1h['ts'])
btc_1h = btc_1h.set_index('ts')
btc_1h = btc_1h[btc_1h.index >= '2020-01-01']

fr = con.execute("SELECT ts, funding_rate FROM fr_8h WHERE symbol='BTCUSDT' ORDER BY ts").fetchdf()
fr['ts'] = pd.to_datetime(fr['ts'])
fr = fr.set_index('ts')
fr.columns = ['fr']

fng = con.execute('SELECT ts, value FROM fng_daily ORDER BY ts').fetchdf()
fng['ts'] = pd.to_datetime(fng['ts'])
fng = fng.set_index('ts')
fng.columns = ['fng']

# Cross-asset
eth = con.execute("SELECT ts, close FROM klines WHERE inst_id='ETH-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
eth['ts'] = pd.to_datetime(eth['ts']); eth = eth.set_index('ts')

sol = con.execute("SELECT ts, close FROM klines WHERE inst_id='SOL-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
sol['ts'] = pd.to_datetime(sol['ts']); sol = sol.set_index('ts')

xau = con.execute("SELECT ts, close FROM klines WHERE inst_id='XAU-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
xau['ts'] = pd.to_datetime(xau['ts']); xau = xau.set_index('ts')

nvda = con.execute("SELECT ts, close FROM klines WHERE inst_id='NVDA-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
nvda['ts'] = pd.to_datetime(nvda['ts']); nvda = nvda.set_index('ts')

qqq = con.execute("SELECT ts, close FROM klines WHERE inst_id='QQQ-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
qqq['ts'] = pd.to_datetime(qqq['ts']); qqq = qqq.set_index('ts')

# Orderbook
ob = con.execute("SELECT timestamp, imbalance, spread, buy_ratio FROM orderbook_snapshots ORDER BY timestamp").fetchdf()
ob['timestamp'] = pd.to_datetime(ob['timestamp'])
ob = ob.set_index('timestamp')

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

# ATR
atr = pd.Series(0.0, index=btc.index)
for i in range(1, len(btc)):
    tr = max(high.iloc[i]-low.iloc[i], abs(high.iloc[i]-close.iloc[i-1]), abs(low.iloc[i]-close.iloc[i-1]))
    atr.iloc[i] = tr
atr_ma = atr.rolling(20).mean()

# MACD
ema12 = close.ewm(span=12).mean()
ema26 = close.ewm(span=26).mean()
macd = ema12 - ema26
macd_signal = macd.ewm(span=9).mean()
macd_hist = macd - macd_signal

sv = StatValidation(n_bootstrap=5000)
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

results = []

def evaluate(name, hypothesis, sig, direction='long'):
    sig = sig.reindex(btc.index).fillna(0).astype(int)
    if sig.abs().sum() < 10:
        print(f'  {name}: SKIP (N={sig.abs().sum()})')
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
    s, _, _ = engine.run(btc, sig)

    years = np.array([btc.index[i].year for i in range(len(sig)) if sig.iloc[i] != 0])
    yearly = {}
    for y in np.unique(years):
        mask = years == y
        yr = fwd[mask]
        if len(yr) >= 3:
            yearly[int(y)] = yr.mean()
    pos_years = sum(1 for v in yearly.values() if v > 0)
    total_years = len(yearly)

    passed = sum([
        report.wilcoxon_p < 0.05,
        report.confidence_level in ('HIGH','MEDIUM'),
        fwd.mean() > 0,
        s['PF'] > 1.2,
        pos_years >= total_years * 0.6,
    ])
    status = 'CANDIDATE' if passed >= 4 else 'RESEARCH' if passed >= 3 else 'REJECT'

    print(f'  {name}: {status}  Ret={s["TotalRet%"]:+.1f}% PF={s["PF"]:.2f} WR={s["WR%"]:.0f}% N={s["Trades"]} E={fwd.mean():+.3f}% Wilcoxon={report.wilcoxon_p:.4f} MC={report.mc_p_value:.1%} 年度={pos_years}/{total_years}')

    if status != 'REJECT':
        results.append({'name': name, 'status': status, 'pf': s['PF'], 'ret': s['TotalRet%'],
                        'n': s['Trades'], 'wr': s['WR%'], 'e': fwd.mean(), 'dir': direction})
    return status

# ============================================================
# 动量因子 (做多)
# ============================================================
print('\n=== 动量因子 ===')

# H26: MACD金叉 + 放量
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(30, len(btc)-6):
    if macd_hist.iloc[i] > 0 and macd_hist.iloc[i-1] <= 0:  # MACD cross up
        if vol_ratio.iloc[i] > 1.2:  # volume confirmation
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H26: MACD金叉+放量', 'MACD转正+放量确认→趋势启动', sig)

# H27: 价格突破MA50 + 放量
ma50 = close.rolling(50).mean()
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(51, len(btc)-6):
    if close.iloc[i] > ma50.iloc[i] and close.iloc[i-1] <= ma50.iloc[i-1]:  # cross above MA50
        if vol_ratio.iloc[i] > 1.3:
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H27: 突破MA50+放量', '价格突破MA50+放量→趋势确认', sig)

# H28: 连续上涨+放量 (趋势确认)
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(30, len(btc)-6):
    up3 = all(ret.iloc[i-j] > 0 for j in range(3))
    vol_up = vol_ratio.iloc[i] > 1.2
    above_ma = close.iloc[i] > ma50.iloc[i]
    if up3 and vol_up and above_ma:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('H28: 连续上涨+放量+MA50上', '3连阳+放量+MA50之上→趋势延续', sig)

# H29: ATR收缩后扩张 (波动率突破)
atr_ratio = atr / atr_ma
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(25, len(btc)-6):
    # ATR收缩到0.7以下后扩张到1.3以上
    if atr_ratio.iloc[i-1] < 0.7 and atr_ratio.iloc[i] > 1.3:
        if ret.iloc[i] > 0:  # 方向向上
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H29: ATR收缩后扩张(多)', '波动率收缩后扩张+涨→趋势启动', sig)

# H30: 高位盘整突破
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(20, len(btc)-6):
    # 最近5根bar range很小（盘整）
    recent_range = range_ratio.iloc[i-5:i].mean()
    if recent_range < 0.6:  # 盘整
        if close.iloc[i] > high.iloc[i-5:i].max():  # 向上突破
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H30: 高位盘整突破', '盘整后向上突破→趋势启动', sig)

# ============================================================
# 做空因子
# ============================================================
print('\n=== 做空因子 ===')

# H31: MACD死叉 + 放量
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(30, len(btc)-6):
    if macd_hist.iloc[i] < 0 and macd_hist.iloc[i-1] >= 0:
        if vol_ratio.iloc[i] > 1.2:
            for j in range(5): sig.iloc[i+j] = -1
evaluate('H31: MACD死叉+放量', 'MACD转负+放量→下跌趋势启动', sig, 'short')

# H32: 跌破MA50 + 放量
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(51, len(btc)-6):
    if close.iloc[i] < ma50.iloc[i] and close.iloc[i-1] >= ma50.iloc[i-1]:
        if vol_ratio.iloc[i] > 1.3:
            for j in range(5): sig.iloc[i+j] = -1
evaluate('H32: 跌破MA50+放量', '跌破MA50+放量→下跌确认', sig, 'short')

# H33: 连续下跌+放量
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(30, len(btc)-6):
    down3 = all(ret.iloc[i-j] < 0 for j in range(3))
    vol_up = vol_ratio.iloc[i] > 1.2
    below_ma = close.iloc[i] < ma50.iloc[i]
    if down3 and vol_up and below_ma:
        for j in range(5): sig.iloc[i+j] = -1
evaluate('H33: 连续下跌+放量+MA50下', '3连阴+放量+MA50之下→下跌延续', sig, 'short')

# H34: ATR收缩后扩张(空)
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(25, len(btc)-6):
    if atr_ratio.iloc[i-1] < 0.7 and atr_ratio.iloc[i] > 1.3:
        if ret.iloc[i] < 0:
            for j in range(5): sig.iloc[i+j] = -1
evaluate('H34: ATR收缩后扩张(空)', '波动率收缩后扩张+跌→下跌趋势', sig, 'short')

# H35: FR极端正+价格下跌
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fr_aligned.iloc[i]) and fr_aligned.iloc[i] > 0.001:  # 极端正费率
        if ret.iloc[i] < -0.02:  # 价格跌
            for j in range(5): sig.iloc[i+j] = -1
evaluate('H35: FR极端正+跌', '正费率+价格跌→多头被套→做空', sig, 'short')

# H36: FNG极端贪婪+FNG下降
fng_chg = fng_aligned.diff(3)
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fng_aligned.iloc[i]) and fng_aligned.iloc[i] > 75:  # 极度贪婪
        if not np.isnan(fng_chg.iloc[i]) and fng_chg.iloc[i] < -10:  # FNG下降
            for j in range(5): sig.iloc[i+j] = -1
evaluate('H36: 极度贪婪+FNG转跌', 'FNG>75且下降→贪婪消退→做空', sig, 'short')

# ============================================================
# 双向因子
# ============================================================
print('\n=== 双向因子 ===')

# H37: 动量方向跟随 (MACD方向)
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(30, len(btc)-6):
    if macd.iloc[i] > 0 and macd.iloc[i] > macd.iloc[i-1]:  # MACD向上
        for j in range(5): sig.iloc[i+j] = 1
    elif macd.iloc[i] < 0 and macd.iloc[i] < macd.iloc[i-1]:  # MACD向下
        for j in range(5): sig.iloc[i+j] = -1
evaluate('H37: MACD方向跟随', 'MACD方向+加速→顺势', sig)

# H38: 趋势强度 (ADX方向)
# Simplified ADX: use directional movement
plus_dm = pd.Series(0.0, index=btc.index)
minus_dm = pd.Series(0.0, index=btc.index)
for i in range(1, len(btc)):
    up = high.iloc[i] - high.iloc[i-1]
    down = low.iloc[i-1] - low.iloc[i]
    if up > down and up > 0: plus_dm.iloc[i] = up
    if down > up and down > 0: minus_dm.iloc[i] = down

plus_di = plus_dm.rolling(14).mean() / (atr.rolling(14).mean() + 1e-10) * 100
minus_di = minus_dm.rolling(14).mean() / (atr.rolling(14).mean() + 1e-10) * 100
dx = abs(plus_di - minus_di) / (plus_di + minus_di + 1e-10) * 100
adx = dx.rolling(14).mean()

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(50, len(btc)-6):
    if adx.iloc[i] > 25:  # 趋势强
        if plus_di.iloc[i] > minus_di.iloc[i]:
            for j in range(5): sig.iloc[i+j] = 1
        else:
            for j in range(5): sig.iloc[i+j] = -1
evaluate('H38: ADX趋势跟随', 'ADX>25+方向DI→顺势交易', sig)

# H39: 成交量加权动量
vwap_ret = (close * vol).rolling(6).sum() / vol.rolling(6).sum()
vwap_dev = (close - vwap_ret) / vwap_ret

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(30, len(btc)-6):
    if vwap_dev.iloc[i] > 0.02:  # 价格高于VWAP 2%
        for j in range(5): sig.iloc[i+j] = 1
    elif vwap_dev.iloc[i] < -0.02:  # 价格低于VWAP 2%
        for j in range(5): sig.iloc[i+j] = -1
evaluate('H39: VWAP偏离双向', '价格偏离VWAP→均值回归', sig)

# ============================================================
# 跨资产动量
# ============================================================
print('\n=== 跨资产动量 ===')

# H40: ETH/BTC比率变化方向
eth_btc = eth['close'].reindex(btc.index, method='ffill') / close
eth_btc_chg = eth_btc.pct_change(6)

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(eth_btc_chg.iloc[i]) and eth_btc_chg.iloc[i] > 0.02:  # ETH强于BTC
        if ret.iloc[i] > 0:  # BTC也在涨
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H40: ETH强+BTC涨', 'ETH/BTC比率升+BTC涨→风险偏好→做多', sig)

# H41: QQQ方向领先
qqq_ret = qqq['close'].pct_change()
qqq_led = qqq_ret.shift(4).reindex(btc.index, method='ffill')

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(qqq_led.iloc[i]):
        if qqq_led.iloc[i] > 0.01 and ret.iloc[i] > 0:  # QQQ涨+BTC涨
            for j in range(5): sig.iloc[i+j] = 1
        elif qqq_led.iloc[i] < -0.01 and ret.iloc[i] < 0:  # QQQ跌+BTC跌
            for j in range(5): sig.iloc[i+j] = -1
evaluate('H41: QQQ方向确认', 'QQQ方向+BTC同向→共振确认', sig)

# H42: SOL/BTC领先
sol_ret = sol['close'].pct_change()
sol_led = sol_ret.shift(1).reindex(btc.index, method='ffill')

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(sol_led.iloc[i]) and sol_led.iloc[i] > 0.03:  # SOL涨3%+
        for j in range(5): sig.iloc[i+j] = 1
evaluate('H42: SOL领先涨', 'SOL涨3%+→风险偏好→BTC跟涨', sig)

# Summary
print(f'\n{"="*60}')
print(f'  v3 总结: {len(results)} CANDIDATE')
print(f'{"="*60}')
hdr = '  {:<35} {:<10} {:>6} {:>5} {:>6} {:>5}'.format('假设', '判定', 'PF', 'WR', 'E_ret', 'N')
print(hdr)
print('  ' + '-' * 65)
for r in results:
    print('  {:<35} {:<10} {:>6.2f} {:>4.0f}% {:>+5.2f}% {:>5}'.format(
        r['name'][:35], r['status'], r['pf'], r['wr'], r['e'], r['n']))
