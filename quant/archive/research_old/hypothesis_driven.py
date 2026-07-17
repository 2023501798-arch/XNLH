"""
假设驱动因子研究 — 量价关系 + 情绪

不是扫描几百个因子，而是：
1. 提出假设（基于市场微观结构/行为金融）
2. 设计检验
3. 验证

量价关系假设：
  H1: 量价背离 — 价格创新高但量萎缩 → 反转信号
  H2: 放量确认 — 价格突破伴随放量 → 趋势延续
  H3: 缩量企稳 — 暴跌后量萎缩 → 底部信号

情绪假设：
  H4: FR极端 — 费率极端后均值回归
  H5: 恐慌放量 — FNG极低+放量 → 底部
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

con.close()

close = btc['close']
vol = btc['vol']
ret = close.pct_change()
high = btc['high']
low = btc['low']

sv = StatValidation(n_bootstrap=5000)
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

def evaluate(name, hypothesis, sig, df, engine):
    """评估一个假设"""
    sig = sig.reindex(df.index).fillna(0).astype(int)
    if sig.abs().sum() < 10:
        print(f'\n  {name}: SKIP (N={sig.abs().sum()} too few)')
        return None

    close = df['close']
    fwd = []
    for i in range(len(sig)):
        if sig.iloc[i] != 0:
            d = sig.iloc[i]
            end = min(i+6, len(close)-1)
            if end > i:
                fwd.append((close.iloc[end]/close.iloc[i]-1)*100*d)
    fwd = np.array(fwd)
    all_ret = close.pct_change().dropna().values * 100

    report = sv.full_report(fwd, all_ret)
    s, trades, _ = engine.run(df, sig)

    # Yearly
    years = np.array([df.index[i].year for i in range(len(sig)) if sig.iloc[i] != 0])
    yearly = {}
    for y in np.unique(years):
        mask = years == y
        yr = fwd[mask]
        if len(yr) >= 3:
            yearly[int(y)] = {'mean': yr.mean(), 'wr': (yr>0).mean(), 'n': len(yr)}

    pos_years = sum(1 for v in yearly.values() if v['mean'] > 0)
    total_years = len(yearly)

    print(f'\n  {"="*60}')
    print(f'  {name}')
    print(f'  {"="*60}')
    print(f'  假设: {hypothesis}')
    print(f'  结果: Ret={s["TotalRet%"]:+.1f}%  MDD={s["MDD%"]:.1f}%  PF={s["PF"]:.2f}  WR={s["WR%"]:.0f}%  N={s["Trades"]}')
    print(f'  E[ret]={fwd.mean():+.3f}%  P(涨|触发)={report.p_up_cond:.1%}  CI=[{report.ci_low:.1%},{report.ci_high:.1%}]')
    print(f'  Wilcoxon p={report.wilcoxon_p:.4f}  MC={report.mc_p_value:.1%}  Conf={report.confidence_level}')
    print(f'  年度正率: {pos_years}/{total_years}')
    for y, v in sorted(yearly.items()):
        print(f'    {y}: E={v["mean"]:+.2f}% WR={v["wr"]:.0%} N={v["n"]}')

    passed = sum([
        report.wilcoxon_p < 0.05,
        report.confidence_level in ('HIGH','MEDIUM'),
        fwd.mean() > 0,
        s['PF'] > 1.2,
        pos_years >= total_years * 0.6,
    ])
    status = 'CANDIDATE' if passed >= 4 else 'RESEARCH' if passed >= 3 else 'REJECT'
    print(f'  判定: {status} ({passed}/5)')
    return {'name': name, 'status': status, 'pf': s['PF'], 'ret': s['TotalRet%'], 'n': s['Trades']}

results = []

# ============================================================
# H1: 量价背离 (Price-Volume Divergence)
# 假设: 价格创新高但量萎缩 → 顶部信号，做空
# 价格创新低但量萎缩 → 底部信号，做多
# ============================================================
print('\n' + '='*60)
print('  量价关系假设')
print('='*60)

# OBV (On-Balance Volume)
obv = pd.Series(0.0, index=btc.index)
for i in range(1, len(btc)):
    if close.iloc[i] > close.iloc[i-1]:
        obv.iloc[i] = obv.iloc[i-1] + vol.iloc[i]
    elif close.iloc[i] < close.iloc[i-1]:
        obv.iloc[i] = obv.iloc[i-1] - vol.iloc[i]
    else:
        obv.iloc[i] = obv.iloc[i-1]

# H1a: 价格创20期新高，但OBV未创新高 → 做空
price_high20 = close.rolling(20).max()
obv_high20 = obv.rolling(20).max()
sig_h1a = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    if close.iloc[i] >= price_high20.iloc[i] * 0.99:  # near 20-bar high
        if obv.iloc[i] < obv_high20.iloc[i] * 0.95:  # OBV not confirming
            for j in range(5): sig_h1a.iloc[i+j] = -1
r = evaluate('H1a: 量价背离(顶)', '价格新高但OBV未确认 → 做空', sig_h1a, btc, engine)
if r: results.append(r)

# H1b: 价格创20期新低，但OBV未创新低 → 做多
price_low20 = close.rolling(20).min()
obv_low20 = obv.rolling(20).min()
sig_h1b = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    if close.iloc[i] <= price_low20.iloc[i] * 1.01:  # near 20-bar low
        if obv.iloc[i] > obv_low20.iloc[i] * 1.05:  # OBV not confirming
            for j in range(5): sig_h1b.iloc[i+j] = 1
r = evaluate('H1b: 量价背离(底)', '价格新低但OBV未确认 → 做多', sig_h1b, btc, engine)
if r: results.append(r)

# H2: 放量突破 (Volume Breakout)
# 假设: 价格突破20期高点 + 放量 → 趋势延续
vol_ma = vol.rolling(20).mean()
vol_ratio = vol / vol_ma
sig_h2 = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    if close.iloc[i] > price_high20.iloc[i-1]:  # breakout
        if vol_ratio.iloc[i] > 1.5:  # volume confirmation
            for j in range(5): sig_h2.iloc[i+j] = 1
r = evaluate('H2: 放量突破', '价格突破+放量1.5x → 趋势延续', sig_h2, btc, engine)
if r: results.append(r)

# H3: 缩量企稳 (Volume Contraction at Support)
# 假设: 暴跌后量萎缩到0.5x以下 → 底部形成
sig_h3 = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    if ret.iloc[i-1] < -0.03:  # yesterday was a crash
        if vol_ratio.iloc[i] < 0.5:  # volume dried up
            for j in range(5): sig_h3.iloc[i+j] = 1
r = evaluate('H3: 缩量企稳', '暴跌后量缩至0.5x → 底部', sig_h3, btc, engine)
if r: results.append(r)

# H3b: 暴跌后量价收敛 (vol shrinking over 3 bars)
sig_h3b = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    if ret.iloc[i] < -0.03:  # today crash
        # Check if next 3 bars have shrinking volume
        if i+3 < len(btc) and vol_ratio.iloc[i+1] < 0.8 and vol_ratio.iloc[i+2] < 0.6:
            for j in range(3, 6):
                if i+j < len(sig_h3b): sig_h3b.iloc[i+j] = 1
r = evaluate('H3b: 暴跌后量价收敛', '暴跌后连续3根缩量 → 底部', sig_h3b, btc, engine)
if r: results.append(r)

# H4: 量价同步加速 (Volume-Price Acceleration)
# 假设: 连续放量上涨 → 趋势即将见顶
sig_h4 = pd.Series(0, index=btc.index, dtype=int)
for i in range(3, len(btc)-6):
    up3 = all(ret.iloc[i-j] > 0.005 for j in range(3))
    vol_up3 = all(vol_ratio.iloc[i-j] > 1.2 for j in range(3))
    if up3 and vol_up3:
        for j in range(5): sig_h4.iloc[i+j] = -1
r = evaluate('H4: 量价加速(顶)', '连续3根放量上涨 → 做空', sig_h4, btc, engine)
if r: results.append(r)

# ============================================================
# 情绪假设
# ============================================================
print('\n' + '='*60)
print('  情绪假设')
print('='*60)

# H5: FR极端均值回归
fr_aligned = fr['fr'].reindex(btc.index, method='ffill').shift(1)
fr_ma = fr_aligned.rolling(20).mean()
fr_std = fr_aligned.rolling(20).std()
fr_z = (fr_aligned - fr_ma) / (fr_std + 1e-10)

# H5a: FR Z-score < -2 (极端负费率) → 做多
sig_h5a = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 6:
    if not np.isnan(fr_z.iloc[i]) and fr_z.iloc[i] < -2:
        for j in range(5): sig_h5a.iloc[i+j] = 1
        i += 5
    else: i += 1
r = evaluate('H5a: FR极端负(Z<-2)', '资金费率极端负 → 空头拥挤 → 做多', sig_h5a, btc, engine)
if r: results.append(r)

# H5b: FR极端正 → 做空
sig_h5b = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 6:
    if not np.isnan(fr_z.iloc[i]) and fr_z.iloc[i] > 2:
        for j in range(5): sig_h5b.iloc[i+j] = -1
        i += 5
    else: i += 1
r = evaluate('H5b: FR极端正(Z>2)', '资金费率极端正 → 多头拥挤 → 做空', sig_h5b, btc, engine)
if r: results.append(r)

# H6: FNG + 量 (恐慌放量底部)
fng_aligned = fng['fng'].reindex(btc.index, method='ffill').shift(1)
sig_h6 = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fng_aligned.iloc[i]) and fng_aligned.iloc[i] < 20:  # extreme fear
        if vol_ratio.iloc[i] > 2.0:  # volume spike
            for j in range(5): sig_h6.iloc[i+j] = 1
r = evaluate('H6: 恐慌放量(FNG<20+Vol>2x)', '极度恐慌+放量 → 底部', sig_h6, btc, engine)
if r: results.append(r)

# H7: FNG + 价格超跌
sig_h7 = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fng_aligned.iloc[i]) and fng_aligned.iloc[i] < 25:
        if ret.iloc[i] < -0.03:  # price crash
            for j in range(5): sig_h7.iloc[i+j] = 1
r = evaluate('H7: 恐慌超跌(FNG<25+跌3%)', '极度恐慌+价格暴跌 → 底部', sig_h7, btc, engine)
if r: results.append(r)

# H8: FR变化率 (FR从正转负，或从负急剧下降)
fr_chg = fr_aligned.diff(3)  # 3期变化
sig_h8 = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 6:
    if not np.isnan(fr_chg.iloc[i]) and fr_chg.iloc[i] < -0.001:  # FR急剧下降
        for j in range(5): sig_h8.iloc[i+j] = 1
        i += 5
    else: i += 1
r = evaluate('H8: FR急剧下降', '资金费率急剧下降 → 做多', sig_h8, btc, engine)
if r: results.append(r)

# ============================================================
# 量价+情绪组合
# ============================================================
print('\n' + '='*60)
print('  量价+情绪组合假设')
print('='*60)

# H9: 缩量超跌 + FR负 (两个正交信号同时触发)
sig_h9 = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    crash = ret.iloc[i] < -0.03
    low_vol = vol_ratio.iloc[i] < 0.7
    fr_neg = not np.isnan(fr_aligned.iloc[i]) and fr_aligned.iloc[i] < -0.0001
    if crash and low_vol and fr_neg:
        for j in range(5): sig_h9.iloc[i+j] = 1
r = evaluate('H9: 缩量超跌+FR负', '跌3%+量缩+负费率 → 三重底部确认', sig_h9, btc, engine)
if r: results.append(r)

# H10: 放量恐慌 + OBV底背离
sig_h10 = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    crash = ret.iloc[i] < -0.02
    high_vol = vol_ratio.iloc[i] > 1.5
    obv_div = obv.iloc[i] > obv_low20.iloc[i] * 1.05  # OBV not making new low
    if crash and high_vol and obv_div:
        for j in range(5): sig_h10.iloc[i+j] = 1
r = evaluate('H10: 放量恐慌+OBV背离', '放量跌+OBV未新低 → 底部背离', sig_h10, btc, engine)
if r: results.append(r)

# Summary
print('\n' + '='*60)
print('  假设研究总结')
print('='*60)
hdr = '  {:<35} {:<10} {:>8} {:>6} {:>7}'.format('假设', '判定', 'PF', 'WR', 'N')
print(hdr)
print('  ' + '-' * 65)
for r in results:
    print('  {:<35} {:<10} {:>8.2f} {:>5.0f}% {:>7}'.format(
        r['name'][:35], r['status'], r['pf'], r.get('wr', 0), r['n']))
