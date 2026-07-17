"""
双方向 Alpha 共存验证实验
=========================
实验一：Long/Short 信号时间重叠率
实验二：Long 信号后多久出现 Short
实验三：Long/Short 收益相关性
实验四：资金利用率提升
"""
import sys
sys.path.insert(0, '/opt/xnlh/quant/backtest')
import ob_signals
ob_signals.DB_PATH = '/opt/xnlh/data/orderbook.db'

from ob_signals import SignalFactory, load_orderbook, split_by_symbol
import pandas as pd
import numpy as np

df = load_orderbook(start='2026-07-07 21:30:00')
factory = SignalFactory()

short_fn = factory.get('ask_pressure')
long_fn = factory.get('imb_short')

coins = split_by_symbol(df)

all_rows = []
for sym, df_sym in coins.items():
    df_sym = df_sym.copy()
    df_sym['sig_short'] = short_fn(df_sym, threshold=0.3).values
    df_sym['sig_long'] = long_fn(df_sym, threshold=0.7).values
    all_rows.append(df_sym)

merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)

# US hours filter
merged['hour'] = merged['timestamp'].dt.hour + merged['timestamp'].dt.minute / 60.0
us = merged[(merged['hour'] >= 22.0) | (merged['hour'] < 4.0)].copy()

total_rows = len(us)
short_rows = us[us['sig_short'] == 1]
long_rows = us[us['sig_long'] == 1]
both_rows = us[(us['sig_short'] == 1) & (us['sig_long'] == 1)]

print("=" * 65)
print("  双方向 Alpha 共存验证")
print("  SHORT: ask_pressure<-0.3 | LONG: imb_short>0.7")
print("=" * 65)

# === 实验一：时间重叠率 ===
print(f"\n--- 实验一：信号时间重叠率 ---")
print(f"  US时段总行数: {total_rows}")
print(f"  SHORT 信号: {len(short_rows)} 次 ({len(short_rows)/total_rows*100:.1f}%)")
print(f"  LONG  信号: {len(long_rows)} 次 ({len(long_rows)/total_rows*100:.1f}%)")
print(f"  同时触发:   {len(both_rows)} 次")
if len(short_rows) > 0 and len(long_rows) > 0:
    overlap_rate = len(both_rows) / min(len(short_rows), len(long_rows)) * 100
    print(f"  重叠率:     {overlap_rate:.1f}% (同时/较少信号)")
    jaccard = len(both_rows) / (len(short_rows) + len(long_rows) - len(both_rows)) * 100
    print(f"  Jaccard:    {jaccard:.1f}%")

# Per-symbol overlap
print(f"\n  各标的重叠:")
for sym in sorted(us['symbol'].unique()):
    s = us[us['symbol'] == sym]
    sc = (s['sig_short'] == 1).sum()
    lc = (s['sig_long'] == 1).sum()
    bc = ((s['sig_short'] == 1) & (s['sig_long'] == 1)).sum()
    if sc == 0 and lc == 0:
        continue
    overlap = bc / min(sc, lc) * 100 if sc > 0 and lc > 0 else 0
    print(f"    {sym:12s}: S={sc:4d} L={lc:4d} both={bc:3d} overlap={overlap:.1f}%")

# === 实验二：Long 之后多久出现 Short ===
print(f"\n--- 实验二：Long 信号后出现 Short 的时间间隔 ---")
long_short_intervals = []
for sym in sorted(us['symbol'].unique()):
    s = us[us['symbol'] == sym].copy()
    long_times = s[s['sig_long'] == 1]['timestamp'].values
    short_times = set(s[s['sig_short'] == 1]['timestamp'].values)
    for lt in long_times:
        # Find next short signal within 30 minutes
        future_shorts = s[(s['timestamp'] > lt) &
                          (s['timestamp'] <= lt + pd.Timedelta(minutes=30)) &
                          (s['sig_short'] == 1)]
        if len(future_shorts) > 0:
            first_short = future_shorts.iloc[0]['timestamp']
            interval = (first_short - pd.Timestamp(lt)).total_seconds() / 60.0
            long_short_intervals.append(interval)

if long_short_intervals:
    print(f"  Long后30min内出现Short: {len(long_short_intervals)}/{len(long_rows)} 次 ({len(long_short_intervals)/len(long_rows)*100:.1f}%)")
    print(f"  平均间隔: {np.mean(long_short_intervals):.1f} 分钟")
    print(f"  中位间隔: {np.median(long_short_intervals):.1f} 分钟")
    print(f"  最短: {np.min(long_short_intervals):.1f} 分钟")
    print(f"  最长: {np.max(long_short_intervals):.1f} 分钟")
else:
    print(f"  Long后30min内出现Short: 0/{len(long_rows)} 次 (0%)")

# === 实验三：收益相关性 ===
print(f"\n--- 实验三：Long/Short 收益相关性 ---")

# Simulate both directions independently, get per-hour PnL
tp_short, sl_short = 0.005, 0.01
tp_long, sl_long = 0.01, 0.005
slip = 2.0 / 10000

def sim_trades(df_coin, sig_col, direction, tp, sl):
    """Simulate trades for one symbol one direction."""
    results = []
    in_trade = False
    entry_price = 0
    for _, row in df_coin.iterrows():
        price = row['last_price']
        if not in_trade:
            if row[sig_col] == 1:
                if direction == 'short':
                    entry_price = price * (1 - slip)
                else:
                    entry_price = price * (1 + slip)
                in_trade = True
                entry_time = row['timestamp']
        else:
            if direction == 'short':
                ret = (entry_price - price) / entry_price
            else:
                ret = (price - entry_price) / entry_price
            hours = (row['timestamp'] - entry_time) / pd.Timedelta(hours=1)
            if ret >= tp or ret <= -sl or hours >= 4:
                if direction == 'short':
                    exit_price = price * (1 + slip)
                    actual_ret = (entry_price - exit_price) / entry_price
                else:
                    exit_price = price * (1 - slip)
                    actual_ret = (exit_price - entry_price) / entry_price
                results.append({
                    'entry_time': entry_time,
                    'exit_time': row['timestamp'],
                    'pnl_pct': actual_ret,
                })
                in_trade = False
    return results

# Get hourly PnL for each direction
all_short_pnl = []
all_long_pnl = []

for sym, df_sym in coins.items():
    df_sym = df_sym.copy()
    df_sym['sig_short'] = short_fn(df_sym, threshold=0.3).values
    df_sym['sig_long'] = long_fn(df_sym, threshold=0.7).values

    # Filter US hours
    df_sym['hour'] = df_sym['timestamp'].dt.hour + df_sym['timestamp'].dt.minute / 60.0
    df_sym = df_sym[(df_sym['hour'] >= 22.0) | (df_sym['hour'] < 4.0)]

    short_trades = sim_trades(df_sym, 'sig_short', 'short', tp_short, sl_short)
    long_trades = sim_trades(df_sym, 'sig_long', 'long', tp_long, sl_long)

    for t in short_trades:
        t['hour_bucket'] = t['entry_time'].floor('h')
        all_short_pnl.append(t)
    for t in long_trades:
        t['hour_bucket'] = t['entry_time'].floor('h')
        all_long_pnl.append(t)

# Aggregate by hour
short_hourly = pd.DataFrame(all_short_pnl).groupby('hour_bucket')['pnl_pct'].sum().rename('short_pnl')
long_hourly = pd.DataFrame(all_long_pnl).groupby('hour_bucket')['pnl_pct'].sum().rename('long_pnl')

hourly = pd.concat([short_hourly, long_hourly], axis=1).fillna(0)
corr = hourly['short_pnl'].corr(hourly['long_pnl'])

print(f"  Short 交易数: {len(all_short_pnl)}")
print(f"  Long  交易数: {len(all_long_pnl)}")
print(f"  小时数: {len(hourly)}")
print(f"  相关系数: {corr:.3f}")
if corr < -0.3:
    print(f"  → 强负相关，互相对冲，不建议合并")
elif corr < 0.3:
    print(f"  → 低相关，两个 Alpha 独立，值得合并")
else:
    print(f"  → 强正相关，同涨同跌，有一定对冲效果")

# === 实验四：资金利用率 ===
print(f"\n--- 实验四：资金利用率提升 ---")

# Count concurrent positions
short_only_hours = len(hourly[hourly['short_pnl'] != 0])
long_only_hours = len(hourly[hourly['long_pnl'] != 0])
both_hours = len(hourly[(hourly['short_pnl'] != 0) & (hourly['long_pnl'] != 0)])
total_active_hours = len(hourly[(hourly['short_pnl'] != 0) | (hourly['long_pnl'] != 0)])

print(f"  仅Short活跃小时: {short_only_hours}")
print(f"  仅Long活跃小时:  {long_only_hours}")
print(f"  双方向同时活跃:  {both_hours}")
print(f"  总活跃小时:      {total_active_hours}")
if total_active_hours > 0:
    util_boost = both_hours / total_active_hours * 100
    print(f"  资金利用率提升:  {util_boost:.1f}% (同时持仓占比)")

# Summary
print(f"\n{'=' * 65}")
print(f"  结论")
print(f"{'=' * 65}")
overlap_pct = len(both_rows) / min(len(short_rows), len(long_rows)) * 100 if len(short_rows) > 0 and len(long_rows) > 0 else 0
print(f"  1. 重叠率:   {overlap_pct:.1f}% → {'低重叠，信号独立' if overlap_pct < 30 else '高重叠，抢同一行情'}")
print(f"  2. Long→Short: {'有间隔' if long_short_intervals and np.mean(long_short_intervals) > 5 else '几乎无间隔/无数据'}")
print(f"  3. 相关系数:  {corr:.3f} → {'独立' if abs(corr) < 0.3 else '相关'}")
print(f"  4. 利用率:    {both_hours}/{total_active_hours} 小时同时活跃")
