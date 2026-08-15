"""
两个 DB 的 K线/OI 数据逐行物理对比
"""
import sqlite3, pandas as pd, numpy as np, sys
sys.stdout.reconfigure(encoding='utf-8')

DB_A = 'd:/XNLH/data/alpha_os.db'       # 用户DB (实盘采集)
DB_B = 'd:/XNLH/quant/data/alpha_os.db'  # Quant DB

conn_a = sqlite3.connect(DB_A)
conn_b = sqlite3.connect(DB_B)

print("=" * 80)
print("  两个 DB 物理对比")
print("=" * 80)

# 1. 表结构
print("\n--- 1. 各表行数 ---")
for tbl in ['ohlcv_1h', 'open_interest', 'funding_rate', 'ohlcv_binance']:
    for conn, label in [(conn_a, 'UserDB'), (conn_b, 'QuantDB')]:
        try:
            r = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()
            print(f"  [{label}] {tbl}: {r[0]:,}")
        except:
            print(f"  [{label}] {tbl}: 不存在")

# 2. BTC K线对比
print("\n--- 2. BTC K线价格对比 (ohlcv_1h) ---")
a_btc = pd.read_sql("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts", conn_a)
b_btc = pd.read_sql("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts", conn_b)
print(f"  UserDB: {len(a_btc)} 行, {a_btc['ts'].iloc[0]} ~ {a_btc['ts'].iloc[-1]}")
print(f"  QuantDB: {len(b_btc)} 行, {b_btc['ts'].iloc[0]} ~ {b_btc['ts'].iloc[-1]}")

# 合并对比
merged = a_btc.merge(b_btc, on='ts', suffixes=('_user', '_quant'))
print(f"  重叠行数: {len(merged)}")
if len(merged) > 0:
    merged['close_diff'] = merged['close_user'] - merged['close_quant']
    merged['close_diff_pct'] = merged['close_diff'] / merged['close_user'] * 100
    print(f"  close 差值统计:")
    print(f"    均值: {merged['close_diff'].mean():.2f} ({merged['close_diff_pct'].mean():.4f}%)")
    print(f"    中位数: {merged['close_diff'].median():.2f}")
    print(f"    最大: {merged['close_diff'].max():.2f} ({merged['close_diff_pct'].max():.4f}%)")
    print(f"    最小: {merged['close_diff'].min():.2f} ({merged['close_diff_pct'].min():.4f}%)")
    print(f"    完全一致: {(merged['close_diff'] == 0).sum()} / {len(merged)}")
    
    # 差异 > 0.5% 的行
    big_diff = merged[merged['close_diff_pct'].abs() > 0.5]
    print(f"    差异 > 0.5%: {len(big_diff)} 行")
    if len(big_diff) > 0:
        print(f"    前10个大差异:")
        for _, row in big_diff.head(10).iterrows():
            print(f"      {row['ts']}: User={row['close_user']:.2f} Quant={row['close_quant']:.2f} diff={row['close_diff_pct']:.2f}%")

# 3. BTC OI 对比
print("\n--- 3. BTC OI 对比 (open_interest) ---")
a_oi = pd.read_sql("SELECT ts, oi_value FROM open_interest WHERE symbol='BTC' ORDER BY ts", conn_a)
b_oi = pd.read_sql("SELECT ts, oi_value FROM open_interest WHERE symbol='BTC' ORDER BY ts", conn_b)
print(f"  UserDB: {len(a_oi)} 行, {a_oi['ts'].iloc[0]} ~ {a_oi['ts'].iloc[-1]}")
print(f"  QuantDB: {len(b_oi)} 行, {b_oi['ts'].iloc[0]} ~ {b_oi['ts'].iloc[-1]}")

oi_merged = a_oi.merge(b_oi, on='ts', suffixes=('_user', '_quant'))
print(f"  重叠行数: {len(oi_merged)}")
if len(oi_merged) > 0:
    oi_merged['oi_diff_pct'] = (oi_merged['oi_value_user'] - oi_merged['oi_value_quant']) / oi_merged['oi_value_user'].replace(0, np.nan) * 100
    print(f"  OI 差值统计:")
    print(f"    均值: {oi_merged['oi_diff_pct'].mean():.4f}%")
    print(f"    完全一致: {(oi_merged['oi_value_user'] == oi_merged['oi_value_quant']).sum()} / {len(oi_merged)}")
    big_oi = oi_merged[oi_merged['oi_diff_pct'].abs() > 1]
    print(f"    差异 > 1%: {len(big_oi)} 行")

# 4. UserDB 独有行 vs QuantDB 独有行
print("\n--- 4. 独有行分析 ---")
a_ts = set(a_btc['ts'])
b_ts = set(b_btc['ts'])
only_a = a_ts - b_ts
only_b = b_ts - a_ts
print(f"  BTC K线: UserDB独有 {len(only_a)} 行, QuantDB独有 {len(only_b)} 行")
if only_a:
    sample = sorted(only_a)[:5]
    print(f"    UserDB独有样例: {sample}")
if only_b:
    sample = sorted(only_b)[:5]
    print(f"    QuantDB独有样例: {sample}")

# 5. 信号差异验证：同一个 build_signal 在两个 DB 上产出的信号是否不同
print("\n--- 5. 信号差异验证 ---")
import sys as _sys
_sys.path.insert(0, 'd:/XNLH/quant')
from trading.signal_builder import build_signal

for sym in ['BTC', 'ETH']:
    ohlcv_a = pd.read_sql(f"SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", conn_a)
    oi_a = pd.read_sql(f"SELECT ts, symbol, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts", conn_a)
    ohlcv_b = pd.read_sql(f"SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", conn_b)
    oi_b = pd.read_sql(f"SELECT ts, symbol, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts", conn_b)
    
    d6_a = build_signal(sym, ohlcv_a, oi_a, lookback=24, threshold=20)
    d6_b = build_signal(sym, ohlcv_b, oi_b, lookback=24, threshold=20)
    
    if d6_a is None or d6_b is None:
        print(f"  [{sym}]: 信号生成失败")
        continue
    
    # 切到相同时间范围
    common_idx = d6_a.index.intersection(d6_b.index)
    common_idx = common_idx[(common_idx >= '2022-01-01') & (common_idx < '2025-06-01')]
    sa = d6_a.loc[common_idx, 'signal']
    sb = d6_b.loc[common_idx, 'signal']
    
    agree = (sa == sb).sum()
    disagree = (sa != sb).sum()
    
    # 分类不一致
    flip = 0  # 方向相反
    one_zero = 0  # 一个有信号一个没有
    for i in range(len(sa)):
        if sa.iloc[i] != sb.iloc[i]:
            if sa.iloc[i] * sb.iloc[i] < 0:
                flip += 1
            else:
                one_zero += 1
    
    print(f"  [{sym}] 共 {len(common_idx)} 个重叠 bar:")
    print(f"    信号一致: {agree} ({agree/len(common_idx)*100:.1f}%)")
    print(f"    信号不一致: {disagree} ({disagree/len(common_idx)*100:.1f}%)")
    print(f"      其中方向相反: {flip}, 有无信号差异: {one_zero}")

conn_a.close()
conn_b.close()
print("\nDONE")
