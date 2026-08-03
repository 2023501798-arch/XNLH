"""
精确诊断：用同一份 alpha_os.db 数据，分别跑回测逻辑 vs 实盘逻辑，
逐一排查 3 个差异点对 HYPE 7月31日信号的影响。
"""
import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timezone

sym = 'HYPE'
start = '2026-07-20'
end = '2026-08-01'
lookback = 24
threshold = 20

# ============================================================
# 1. 从 alpha_os.db 读 OI 数据（回测和实盘共用同一个数据库）
# ============================================================
db = '/opt/xnlh/data/alpha_os.db'
conn = sqlite3.connect(db)
oi_raw = pd.read_sql_query(
    f"SELECT ts, oi_value FROM open_interest WHERE symbol='{sym}' AND ts >= '{start}' AND ts < '{end}' ORDER BY ts", conn)
conn.close()

oi_raw['ts'] = pd.to_datetime(oi_raw['ts'], format='mixed', utc=True)
oi_raw = oi_raw.set_index('ts').sort_index()
print(f"OI 原始数据行数: {len(oi_raw)}")

# ============================================================
# 差异点 #1: OI 聚合方式
# 回测: resample('6h').last()
# 实盘: resample('1h').last() -> resample('6h').last()
# ============================================================
oi_6h_bt = oi_raw['oi_value'].resample('6h').last().dropna()
oi_1h = oi_raw['oi_value'].resample('1h').last().dropna()
oi_6h_live = oi_1h.resample('6h').last().dropna()

print(f"\n{'='*80}")
print(f"差异点 #1: OI 聚合方式")
print(f"回测 (直接6h) 最后10根:")
print(oi_6h_bt.tail(10).to_string())
print(f"\n实盘 (1h->6h) 最后10根:")
print(oi_6h_live.tail(10).to_string())

merged = pd.DataFrame({'bt': oi_6h_bt, 'live': oi_6h_live}).dropna()
merged['diff'] = merged['bt'] - merged['live']
diff_count = (merged['diff'].abs() > 0.001).sum()
print(f"\n聚合方式差异的bar数: {diff_count} / {len(merged)}")
if diff_count > 0:
    print("有差异的行:")
    print(merged[merged['diff'].abs() > 0.001].to_string())
else:
    print(">>> 差异点 #1 排除: 两种聚合方式结果完全一致 <<<")

# ============================================================
# 差异点 #2: 实盘丢弃最新bar
# 模拟实盘在各个整点执行时的行为
# ============================================================
print(f"\n{'='*80}")
print(f"差异点 #2: 实盘丢弃最新bar")

for sim_hour in ['2026-07-30 18:00:05', '2026-07-31 00:00:05', '2026-07-31 06:00:05', '2026-07-31 12:00:05']:
    sim_time = pd.Timestamp(sim_hour, tz='UTC')
    current_6h_start = sim_time.replace(hour=(sim_time.hour // 6) * 6, minute=0, second=0, microsecond=0)
    
    # 截取到该时刻为止的数据
    oi_up_to_now = oi_6h_bt[oi_6h_bt.index <= sim_time]
    latest_bar_ts = oi_up_to_now.index[-1]
    would_drop = latest_bar_ts >= current_6h_start
    
    # 计算丢弃前信号
    chg_before = oi_up_to_now.pct_change().dropna()
    cur_val = float(chg_before.iloc[-1])
    win = chg_before.iloc[-lookback-1:-1]
    ph = float(np.percentile(win, 80))
    pl = float(np.percentile(win, 20))
    if cur_val >= ph: sig_before = "LONG"
    elif cur_val <= pl: sig_before = "SHORT"
    else: sig_before = "FLAT"
    
    # 计算丢弃后信号
    if would_drop:
        oi_dropped = oi_up_to_now.iloc[:-1]
        chg_after = oi_dropped.pct_change().dropna()
        cur_val2 = float(chg_after.iloc[-1])
        win2 = chg_after.iloc[-lookback-1:-1]
        ph2 = float(np.percentile(win2, 80))
        pl2 = float(np.percentile(win2, 20))
        if cur_val2 >= ph2: sig_after = "LONG"
        elif cur_val2 <= pl2: sig_after = "SHORT"
        else: sig_after = "FLAT"
    else:
        sig_after = sig_before
        cur_val2 = cur_val
    
    changed = "⚠️ 信号翻转!" if sig_before != sig_after else "✓ 一致"
    print(f"\n执行时间: {sim_hour}")
    print(f"  最新bar: {latest_bar_ts}, 会被丢弃? {'是!' if would_drop else '否'}")
    print(f"  丢弃前: chg={cur_val*100:+.4f}%, 信号={sig_before}")
    if would_drop:
        print(f"  丢弃后: chg={cur_val2*100:+.4f}%, 信号={sig_after}")
    print(f"  结论: {changed}")

# ============================================================
# 差异点 #3: 分位数计算差异
# 回测: rolling(24).quantile()
# 实盘: np.percentile() on slice
# ============================================================
print(f"\n{'='*80}")
print(f"差异点 #3: 分位数计算方式 (rolling.quantile vs np.percentile)")

chg_full = oi_6h_bt.pct_change().dropna()

# 回测方式
ph_bt = chg_full.rolling(lookback).quantile((100 - threshold) / 100)
pl_bt = chg_full.rolling(lookback).quantile(threshold / 100)
sig_bt = pd.Series(0, index=chg_full.index)
sig_bt[chg_full >= ph_bt] = 1
sig_bt[chg_full <= pl_bt] = -1

# 实盘方式
sig_live = pd.Series(0, index=chg_full.index)
ph_live_vals = pd.Series(np.nan, index=chg_full.index)
pl_live_vals = pd.Series(np.nan, index=chg_full.index)
for i in range(lookback + 1, len(chg_full)):
    current = float(chg_full.iloc[i])
    window = chg_full.iloc[i - lookback:i]
    ph_val = float(np.percentile(window, 100 - threshold))
    pl_val = float(np.percentile(window, threshold))
    ph_live_vals.iloc[i] = ph_val
    pl_live_vals.iloc[i] = pl_val
    if current >= ph_val:
        sig_live.iloc[i] = 1
    elif current <= pl_val:
        sig_live.iloc[i] = -1

# 聚焦 7月30~31日
focus_start = pd.Timestamp('2026-07-30', tz='UTC')
focus_end = pd.Timestamp('2026-08-01', tz='UTC')
compare = pd.DataFrame({
    'chg%': chg_full * 100,
    'bt_ph%': ph_bt * 100,
    'bt_pl%': pl_bt * 100,
    'live_ph%': ph_live_vals * 100,
    'live_pl%': pl_live_vals * 100,
    'sig_bt': sig_bt,
    'sig_live': sig_live,
    'match': sig_bt == sig_live
})
compare = compare[(compare.index >= focus_start) & (compare.index < focus_end)]
print(f"\n7月30日~31日 逐根6H bar 详细对比:")
pd.set_option('display.float_format', '{:.4f}'.format)
print(compare.to_string())

total_diff = (sig_bt != sig_live).sum()
print(f"\n全时段信号不一致bar数: {total_diff} / {len(sig_bt)}")
