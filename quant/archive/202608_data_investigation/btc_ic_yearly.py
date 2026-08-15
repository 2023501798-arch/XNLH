#!/usr/bin/env python3
"""
BTC IC 逐年分析 — 到底为什么 2025 前后表现天差地别
1. 逐年平均 IC (Spearman)
2. 逐年 IC 正负比例
3. 逐年 OI chg 与 fwd_ret 的关系
4. 关键年份的信号胜率
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3
import pandas as pd, numpy as np
from scipy.stats import spearmanr

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

from trading.signal_builder import build_signal

ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

print("=" * 85)
print("  BTC IC 逐年分析 — 为什么 2025 前后表现天差地别")
print("=" * 85)

d6 = build_signal('BTC', ohlcv_raw, oi_raw, lookback=24, threshold=20)
d6 = d6.copy()

# 计算因子值和前瞻收益
d6['oi_chg'] = d6['oiv'].pct_change(1)
d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1

# 添加年份列
d6['year'] = d6.index.year

print(f"\n  BTC 数据范围: {d6.index[0]} -> {d6.index[-1]}")
print(f"  总 6H bars: {len(d6)}")

# ============================================================
# 1. 逐年 IC 分析
# ============================================================
print(f"\n{'='*85}")
print(f"  1. 逐年 IC (Spearman rank correlation)")
print(f"{'='*85}")
print(f"  {'年份':<6} {'Bars':>6} {'IC':>8} {'IC正%':>7} {'IC负%':>7} {'avg_chg':>10} {'avg_ret':>10} {'信号数':>6} {'信号胜率':>8}")
print(f"  " + "-" * 75)

for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    
    # 全年 IC
    v = yr_data.dropna(subset=['oi_chg', 'fwd_ret'])
    if len(v) < 10:
        continue
    ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
    
    # 滚动 28-bar IC，统计正负比例
    ic_vals = []
    for i in range(28, len(yr_data)):
        chunk = yr_data.iloc[i-28:i]
        cv = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(cv) >= 15:
            ic_i, _ = spearmanr(cv['oi_chg'], cv['fwd_ret'])
            if not np.isnan(ic_i):
                ic_vals.append(ic_i)
    
    if not ic_vals:
        continue
    ic_pos = sum(1 for x in ic_vals if x > 0) / len(ic_vals) * 100
    ic_neg = sum(1 for x in ic_vals if x < 0) / len(ic_vals) * 100
    avg_ic = np.mean(ic_vals)
    
    # 信号统计
    sig_data = yr_data[yr_data['signal'] != 0]
    n_sig = len(sig_data)
    if n_sig > 0:
        # 计算信号收益
        sig_wins = 0
        sig_total = 0
        for idx in sig_data.index:
            row = sig_data.loc[idx]
            fwd = row.get('fwd_ret', np.nan)
            if np.isnan(fwd):
                continue
            sig_total += 1
            if (row['signal'] == 1 and fwd > 0) or (row['signal'] == -1 and fwd < 0):
                sig_wins += 1
        wr = sig_wins / sig_total * 100 if sig_total > 0 else 0
    else:
        wr = 0
    
    avg_chg = v['oi_chg'].mean()
    avg_ret = v['fwd_ret'].mean()
    
    print(f"  {yr:<6} {len(yr_data):>6} {avg_ic:>+8.4f} {ic_pos:>6.1f}% {ic_neg:>6.1f}% {avg_chg:>+10.6f} {avg_ret:>+10.6f} {n_sig:>6} {wr:>7.1f}%")

# ============================================================
# 2. 逐月 IC 热力图 (精简版)
# ============================================================
print(f"\n{'='*85}")
print(f"  2. 逐月 IC (看 IC 翻转时间点)")
print(f"{'='*85}")
print(f"  {'年月':<8} {'IC':>8} {'正/负':>6} {'avg_chg':>10} {'avg_ret':>10}")
print(f"  " + "-" * 50)

d6['ym'] = d6.index.strftime('%Y-%m')
for ym in sorted(d6['ym'].unique()):
    m_data = d6[d6['ym'] == ym]
    v = m_data.dropna(subset=['oi_chg', 'fwd_ret'])
    if len(v) < 10:
        continue
    ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
    avg_chg = v['oi_chg'].mean()
    avg_ret = v['fwd_ret'].mean()
    sign = "+" if ic > 0 else "-"
    print(f"  {ym:<8} {ic:>+8.4f} {sign:>6} {avg_chg:>+10.6f} {avg_ret:>+10.6f}")

# ============================================================
# 3. 关键对比: OI 涨时价格涨还是跌?
# ============================================================
print(f"\n{'='*85}")
print(f"  3. OI 与价格的关系 (核心: OI涨→价格涨 还是 OI涨→价格跌?)")
print(f"{'='*85}")

for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    v = yr_data.dropna(subset=['oi_chg', 'fwd_ret'])
    if len(v) < 10:
        continue
    
    # OI 上涨时 (chg > 0), 价格 fwd_ret 平均是正还是负?
    oi_up = v[v['oi_chg'] > 0]
    oi_down = v[v['oi_chg'] < 0]
    
    ret_when_oi_up = oi_up['fwd_ret'].mean() if len(oi_up) > 0 else 0
    ret_when_oi_down = oi_down['fwd_ret'].mean() if len(oi_down) > 0 else 0
    
    # 相关性
    corr = np.corrcoef(v['oi_chg'], v['fwd_ret'])[0, 1] if len(v) > 2 else 0
    
    # 直接用原始价格和 OI 的相关
    price_oi_corr = np.corrcoef(yr_data['close'], yr_data['oiv'])[0, 1] if len(yr_data) > 2 else 0
    
    print(f"  {yr}: OI涨→6H后收益={ret_when_oi_up:>+10.6f}  OI跌→6H后收益={ret_when_oi_down:>+10.6f}  Pearson={corr:>+.4f}  Price-OI相关={price_oi_corr:>+.4f}")

# ============================================================
# 4. 信号方向 vs 实际方向: 2021-2024 的信号为什么亏
# ============================================================
print(f"\n{'='*85}")
print(f"  4. 信号方向 vs 实际方向 (信号预测对了多少?)")
print(f"{'='*85}")

for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    sig_data = yr_data[(yr_data['signal'] != 0) & yr_data['fwd_ret'].notna()]
    if len(sig_data) < 10:
        continue
    
    # LONG 信号: 预测 fwd_ret > 0
    longs = sig_data[sig_data['signal'] == 1]
    shorts = sig_data[sig_data['signal'] == -1]
    
    long_correct = (longs['fwd_ret'] > 0).sum() if len(longs) > 0 else 0
    short_correct = (shorts['fwd_ret'] < 0).sum() if len(shorts) > 0 else 0
    total_correct = long_correct + short_correct
    total = len(sig_data)
    
    # 平均信号收益 (信号方向 × 实际收益)
    sig_ret = (sig_data['signal'] * sig_data['fwd_ret']).mean()
    
    print(f"  {yr}: LONG={len(longs)}({long_correct}对/{len(longs)-long_correct}错)  SHORT={len(shorts)}({short_correct}对/{len(shorts)-short_correct}错)  总命中率={total_correct/total*100:.1f}%  平均信号收益={sig_ret:+.6f}")

print(f"\n{'='*85}")
print("  DONE.")
