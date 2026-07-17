"""
假设驱动因子研究 v2 — 更多假设

量价关系 (续):
  H11: VWAP偏离 — 价格远离VWAP → 均值回归
  H12: 价格区间扩张 — 连续大K线后 → 反转
  H13: 内外包 — inside bar后突破方向
  H14: 量趋势 — 量连续萎缩 → 底部
  H15: 多周期RSI — 1H+4H RSI同时超卖
  H16: 价格速度 — 急速下跌后减速 → 底部
  H17: 高低点序列 — 连续更低高点 → 趋势反转

情绪 (续):
  H18: FR + 价格背离 — 价格涨但FR跌 → 顶
  H19: FR均值回归 — FR从极端回归 → 方向
  H20: FNG变化率 — FNG急剧变化 → 动量
  H21: FNG + 量组合 — 恐慌+缩量 → 底
  H22: FR + 量组合 — 负费率+放量 → 底

跨资产:
  H23: ETH/BTC比率 — ETH强于BTC → 风险偏好上升
  H24: 避险联动 — XAU涨+BTC跌 → 确认做空
  H25: 美股联动 — SPY/QQQ跌+BTC跌 → 共振底部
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
eth_1h = con.execute("SELECT ts, close FROM klines WHERE inst_id='ETH-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
eth_1h['ts'] = pd.to_datetime(eth_1h['ts'])
eth_1h = eth_1h.set_index('ts')

xau_1h = con.execute("SELECT ts, close FROM klines WHERE inst_id='XAU-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
xau_1h['ts'] = pd.to_datetime(xau_1h['ts'])
xau_1h = xau_1h.set_index('ts')

spy_1h = con.execute("SELECT ts, close FROM klines WHERE inst_id='SPY-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
spy_1h['ts'] = pd.to_datetime(spy_1h['ts'])
spy_1h = spy_1h.set_index('ts')

qqq_1h = con.execute("SELECT ts, close FROM klines WHERE inst_id='QQQ-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
qqq_1h['ts'] = pd.to_datetime(qqq_1h['ts'])
qqq_1h = qqq_1h.set_index('ts')

con.close()

close = btc['close']
vol = btc['vol']
ret = close.pct_change()
high = btc['high']
low = btc['low']
open_ = btc['open']

sv = StatValidation(n_bootstrap=5000)
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

# Common indicators
vol_ma = vol.rolling(20).mean()
vol_ratio = vol / vol_ma
atr = pd.Series(0.0, index=btc.index)
for i in range(1, len(btc)):
    tr = max(high.iloc[i]-low.iloc[i], abs(high.iloc[i]-close.iloc[i-1]), abs(low.iloc[i]-close.iloc[i-1]))
    atr.iloc[i] = tr
atr = atr.rolling(14).mean()

# RSI 4H
delta = close.diff()
gain = delta.clip(lower=0).rolling(14).mean()
loss = (-delta.clip(upper=0)).rolling(14).mean()
rsi_4h = 100 - 100 / (1 + gain/(loss+1e-10))

# RSI 1H
delta_1h = btc_1h['close'].diff()
gain_1h = delta_1h.clip(lower=0).rolling(14).mean()
loss_1h = (-delta_1h.clip(upper=0)).rolling(14).mean()
rsi_1h = 100 - 100 / (1 + gain_1h/(loss_1h+1e-10))

# VWAP (rolling 20 bars)
typical = (high + low + close) / 3
vwap = (typical * vol).rolling(20).sum() / vol.rolling(20).sum()
vwap_dev = (close - vwap) / vwap

# FR aligned
fr_aligned = fr['fr'].reindex(btc.index, method='ffill').shift(1)
fr_ma = fr_aligned.rolling(20).mean()
fr_std = fr_aligned.rolling(20).std()
fr_z = (fr_aligned - fr_ma) / (fr_std + 1e-10)

# FNG aligned
fng_aligned = fng['fng'].reindex(btc.index, method='ffill').shift(1)

results = []

def evaluate(name, hypothesis, sig):
    sig = sig.reindex(btc.index).fillna(0).astype(int)
    if sig.abs().sum() < 10:
        print(f'\n  {name}: SKIP (N={sig.abs().sum()})')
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
            yearly[int(y)] = {'mean': yr.mean(), 'wr': (yr>0).mean(), 'n': len(yr)}

    pos_years = sum(1 for v in yearly.values() if v['mean'] > 0)
    total_years = len(yearly)

    passed = sum([
        report.wilcoxon_p < 0.05,
        report.confidence_level in ('HIGH','MEDIUM'),
        fwd.mean() > 0,
        s['PF'] > 1.2,
        pos_years >= total_years * 0.6,
    ])
    status = 'CANDIDATE' if passed >= 4 else 'RESEARCH' if passed >= 3 else 'REJECT'

    print(f'\n  {name}: {status}')
    print(f'    假设: {hypothesis}')
    print(f'    Ret={s["TotalRet%"]:+.1f}% PF={s["PF"]:.2f} WR={s["WR%"]:.0f}% N={s["Trades"]} E={fwd.mean():+.3f}%')
    print(f'    P(涨)={report.p_up_cond:.1%} Wilcoxon={report.wilcoxon_p:.4f} MC={report.mc_p_value:.1%}')
    print(f'    年度: {pos_years}/{total_years}')

    return {'name': name, 'status': status, 'pf': s['PF'], 'ret': s['TotalRet%'],
            'n': s['Trades'], 'wr': s['WR%'], 'e': fwd.mean()}

# ============================================================
# H11: VWAP偏离
# ============================================================
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    if vwap_dev.iloc[i] < -0.05:  # 价格低于VWAP 5%
        for j in range(5): sig.iloc[i+j] = 1
evaluate('H11: VWAP偏离(低于5%)', '价格远低于VWAP → 均值回归做多', sig)

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    if vwap_dev.iloc[i] > 0.05:  # 价格高于VWAP 5%
        for j in range(5): sig.iloc[i+j] = -1
evaluate('H11b: VWAP偏离(高于5%)', '价格远高于VWAP → 均值回归做空', sig)

# ============================================================
# H12: 价格区间扩张后反转
# ============================================================
bar_range = high - low
range_ma = bar_range.rolling(20).mean()
range_ratio = bar_range / range_ma

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    if range_ratio.iloc[i] > 2.5 and ret.iloc[i] < -0.02:  # 超大阴线
        for j in range(5): sig.iloc[i+j] = 1
evaluate('H12: 大阴线反转', '超大阴线(2.5x range) → 做多', sig)

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    # 连续3根range扩张
    if all(range_ratio.iloc[i-j] > 1.5 for j in range(3)):
        if ret.iloc[i] < 0:  # 最后一根是阴线
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H12b: 连续区间扩张反转', '连续3根range扩张+阴线 → 做多', sig)

# ============================================================
# H13: Inside Bar突破
# ============================================================
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(2, len(btc)-6):
    inside = high.iloc[i] < high.iloc[i-1] and low.iloc[i] > low.iloc[i-1]
    if inside:
        # 检查下一根bar方向
        if i+1 < len(btc):
            if close.iloc[i+1] > high.iloc[i]:  # 向上突破
                for j in range(1, 5):
                    if i+j < len(sig): sig.iloc[i+j] = 1
evaluate('H13: Inside Bar向上突破', 'Inside bar后向上突破 → 做多', sig)

# ============================================================
# H14: 量趋势萎缩
# ============================================================
vol_trend = vol_ratio.rolling(5).mean()
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(25, len(btc)-6):
    # 量连续5根萎缩到0.6x以下
    if vol_trend.iloc[i] < 0.6:
        # 但价格在近期低点附近
        if close.iloc[i] < close.rolling(20).mean().iloc[i] * 0.97:
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H14: 缩量底部', '量萎缩到0.6x+价格低于MA20 → 底部', sig)

# ============================================================
# H15: 多周期RSI超卖
# ============================================================
rsi_1h_aligned = rsi_1h.reindex(btc.index, method='ffill')
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(rsi_4h.iloc[i]) and rsi_4h.iloc[i] < 30:
        if not np.isnan(rsi_1h_aligned.iloc[i]) and rsi_1h_aligned.iloc[i] < 25:
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H15: 多周期RSI超卖', '4H RSI<30 + 1H RSI<25 → 做多', sig)

# ============================================================
# H16: 下跌减速
# ============================================================
ret_3 = close.pct_change(3)  # 3-bar return
ret_6 = close.pct_change(6)  # 6-bar return
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    # 最近3根跌但比前3根跌得少（减速）
    if ret_3.iloc[i] < -0.02 and ret_6.iloc[i] < -0.05:
        if abs(ret_3.iloc[i]) < abs(ret_6.iloc[i] - ret_3.iloc[i]) * 0.5:  # 减速
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H16: 下跌减速', '3bar跌幅<前3bar跌幅的50% → 底部减速', sig)

# ============================================================
# H17: 更低高点序列反转
# ============================================================
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(5, len(btc)-6):
    # 连续3根更低高点
    lh = all(high.iloc[i-j] < high.iloc[i-j-1] for j in range(3))
    # 但最后一根收盘高于前一根收盘（反转信号）
    if lh and close.iloc[i] > close.iloc[i-1]:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('H17: 更低高点反转', '连续更低高点后收阳 → 趋势反转做多', sig)

# ============================================================
# H18: FR + 价格背离
# ============================================================
fr_chg5 = fr_aligned.diff(5)
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    # 价格涨但FR跌
    if ret.iloc[i] > 0.02 and not np.isnan(fr_chg5.iloc[i]) and fr_chg5.iloc[i] < -0.0003:
        for j in range(5): sig.iloc[i+j] = -1
evaluate('H18: FR+价格背离(顶)', '价格涨+FR跌 → 做空', sig)

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    # 价格跌但FR涨（费率先于价格反转）
    if ret.iloc[i] < -0.02 and not np.isnan(fr_chg5.iloc[i]) and fr_chg5.iloc[i] > 0.0003:
        for j in range(5): sig.iloc[i+j] = 1
evaluate('H18b: FR+价格背离(底)', '价格跌+FR涨 → 费率先反转 → 做多', sig)

# ============================================================
# H19: FR均值回归
# ============================================================
sig = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 6:
    if not np.isnan(fr_z.iloc[i]) and fr_z.iloc[i] < -2:
        # 等FR开始回升
        for k in range(1, 4):
            if i+k < len(btc) and not np.isnan(fr_z.iloc[i+k]) and fr_z.iloc[i+k] > fr_z.iloc[i]:
                for j in range(k, k+5):
                    if i+j < len(sig): sig.iloc[i+j] = 1
                break
        i += 5
    else: i += 1
evaluate('H19: FR极端后回升', 'FR Z<-2后开始回升 → 做多', sig)

# ============================================================
# H20: FNG急剧变化
# ============================================================
fng_chg3 = fng_aligned.diff(3)
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fng_chg3.iloc[i]) and fng_chg3.iloc[i] > 15:  # FNG 3天涨15+
        for j in range(5): sig.iloc[i+j] = 1
evaluate('H20: FNG急剧上升', 'FNG 3天涨15+ → 情绪转暖 → 做多', sig)

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fng_chg3.iloc[i]) and fng_chg3.iloc[i] < -15:  # FNG 3天跌15+
        for j in range(5): sig.iloc[i+j] = -1
evaluate('H20b: FNG急剧下降', 'FNG 3天跌15+ → 情绪转冷 → 做空', sig)

# ============================================================
# H21: FNG + 缩量
# ============================================================
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fng_aligned.iloc[i]) and fng_aligned.iloc[i] < 25:
        if vol_ratio.iloc[i] < 0.6:  # 缩量
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H21: 恐慌缩量', 'FNG<25+量缩0.6x → 恐慌见底 → 做多', sig)

# ============================================================
# H22: FR负 + 放量
# ============================================================
sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fr_aligned.iloc[i]) and fr_aligned.iloc[i] < -0.0002:
        if vol_ratio.iloc[i] > 1.5:  # 放量
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H22: FR负+放量', '负费率+放量 → 空头被迫平仓 → 做多', sig)

# ============================================================
# H23: ETH/BTC比率
# ============================================================
eth_close = eth_1h['close'].reindex(btc.index, method='ffill')
eth_btc_ratio = eth_close / close
eth_btc_chg = eth_btc_ratio.pct_change(6)

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(eth_btc_chg.iloc[i]) and eth_btc_chg.iloc[i] > 0.03:  # ETH强于BTC 3%+
        for j in range(5): sig.iloc[i+j] = 1
evaluate('H23: ETH强于BTC', 'ETH/BTC比率上升3%+ → 风险偏好 → 做多', sig)

# ============================================================
# H24: 避险联动
# ============================================================
xau_ret = xau_1h['close'].pct_change()
xau_led = xau_ret.shift(1).reindex(btc.index, method='ffill')

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(xau_led.iloc[i]) and xau_led.iloc[i] > 0.01:  # XAU涨1%+
        if ret.iloc[i] < -0.01:  # BTC跌
            for j in range(5): sig.iloc[i+j] = -1
evaluate('H24: 避险联动', 'XAU涨+BTC跌 → 避险确认 → 做空', sig)

# ============================================================
# H25: 美股共振底部
# ============================================================
spy_ret = spy_1h['close'].pct_change()
spy_led = spy_ret.shift(4).reindex(btc.index, method='ffill')

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(spy_led.iloc[i]) and spy_led.iloc[i] < -0.015:  # SPY跌1.5%+
        if ret.iloc[i] < -0.02:  # BTC也跌
            for j in range(5): sig.iloc[i+j] = 1
evaluate('H25: 美股共振底部', 'SPY跌1.5%+BTC跌2% → 共振底部 → 做多', sig)

# ============================================================
# Summary
# ============================================================
print('\n' + '='*60)
print('  假设研究 v2 总结')
print('='*60)
hdr = '  {:<30} {:<10} {:>6} {:>5} {:>6} {:>7}'.format('假设', '判定', 'PF', 'WR', 'E_ret', 'N')
print(hdr)
print('  ' + '-' * 65)
for r in results:
    print('  {:<30} {:<10} {:>6.2f} {:>4.0f}% {:>+5.2f}% {:>7}'.format(
        r['name'][:30], r['status'], r['pf'], r['wr'], r['e'], r['n']))

passed = [r for r in results if r['status'] == 'CANDIDATE']
print(f'\n  CANDIDATE: {len(passed)} / {len(results)}')
