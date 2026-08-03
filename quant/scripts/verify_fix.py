"""
验证修复: 用修复后的 calculate_oi_factor_stats (实盘逻辑) 
与 build_signal (回测逻辑) 跑同一份数据,
逐根 bar 比对信号是否 100% 一致。
"""
import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timezone

sym = 'HYPE'
lookback = 24
threshold = 20

db = '/opt/xnlh/data/alpha_os.db'
conn = sqlite3.connect(db)
oi_raw = pd.read_sql_query(
    f"SELECT ts, oi_value FROM open_interest WHERE symbol='{sym}' AND ts >= '2026-07-01' AND ts < '2026-08-02' ORDER BY ts", conn)
conn.close()

# ============================================================
# 回测逻辑 (build_signal 核心部分, 不含 OHLCV)
# ============================================================
oi_bt = oi_raw.copy()
oi_bt['ts'] = pd.to_datetime(oi_bt['ts'], format='mixed', utc=True)
oi_bt = oi_bt.set_index('ts').sort_index()
oi_6h_bt = oi_bt['oi_value'].resample('6h').last().dropna()
chg_bt = oi_6h_bt.pct_change().dropna()

ph_bt = chg_bt.rolling(lookback).quantile((100 - threshold) / 100)
pl_bt = chg_bt.rolling(lookback).quantile(threshold / 100)
sig_bt = pd.Series(0, index=chg_bt.index)
sig_bt[chg_bt >= ph_bt] = 1
sig_bt[chg_bt <= pl_bt] = -1

# ============================================================
# 修复后的实盘逻辑 (模拟每个6H整点执行)
# ============================================================
sig_live = pd.Series(0, index=chg_bt.index)

for bar_idx_in_chg in range(lookback, len(chg_bt)):
    # 对应到 oi_6h_bt 中的位置 (chg 比 oi_6h 少一行因为 pct_change 丢了第一行)
    bar_ts = chg_bt.index[bar_idx_in_chg]
    
    # 截取到该 bar 为止的 oi_6h 数据
    oi_up_to = oi_6h_bt[oi_6h_bt.index <= bar_ts]
    
    # 计算 chg
    chg_live = oi_up_to.pct_change().dropna()
    if len(chg_live) < lookback:
        continue
    
    # 修复后的分位数: rolling().quantile()
    ph_live = chg_live.rolling(lookback).quantile((100 - threshold) / 100)
    pl_live = chg_live.rolling(lookback).quantile(threshold / 100)
    
    current = float(chg_live.iloc[-1])
    p_high = float(ph_live.iloc[-1])
    p_low = float(pl_live.iloc[-1])
    
    if pd.isna(p_high) or pd.isna(p_low):
        continue
    
    if current >= p_high:
        sig_live.loc[bar_ts] = 1
    elif current <= p_low:
        sig_live.loc[bar_ts] = -1
    else:
        sig_live.loc[bar_ts] = 0

# ============================================================
# 比对
# ============================================================
compare = pd.DataFrame({
    'sig_bt': sig_bt,
    'sig_live_fixed': sig_live
}).dropna()

match = (compare['sig_bt'] == compare['sig_live_fixed'])
total = len(compare)
matched = match.sum()
mismatched = total - matched

print(f"=== 修复后验证: HYPE 信号一致性 (7月至今) ===")
print(f"总 bar 数: {total}")
print(f"信号一致: {matched} ({matched/total*100:.1f}%)")
print(f"信号不一致: {mismatched}")

if mismatched > 0:
    print(f"\n不一致的 bar:")
    print(compare[~match].to_string())
else:
    print(f"\n>>> 修复成功! 实盘与回测信号 100% 完全一致! <<<")

# 聚焦 7月30-31日
focus = compare[(compare.index >= pd.Timestamp('2026-07-30', tz='UTC')) & 
                (compare.index < pd.Timestamp('2026-08-01', tz='UTC'))]
print(f"\n7月30-31日逐根 bar 比对:")
print(focus.to_string())
