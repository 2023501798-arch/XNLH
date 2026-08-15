#!/usr/bin/env python3
"""精确对比两个 DB 的价格和 OI 差异"""
import sqlite3
import pandas as pd

DB1 = 'd:/XNLH/data/alpha_os.db'
DB2 = 'd:/XNLH/quant/data/alpha_os.db'

c1 = sqlite3.connect(DB1)
c2 = sqlite3.connect(DB2)

print("=" * 90)
print("  PRICE + OI COMPARISON")
print("=" * 90)

for sym in ['BTC', 'ETH']:
    print(f"\n  --- {sym} ---")
    print(f"  {'Timestamp':<28} {'DB1 close':>12} {'DB2 close':>12} {'diff%':>8} {'DB1 OI':>16} {'DB2 OI':>16} {'OI diff%':>8}")
    print("  " + "-" * 105)
    
    # 取两个 DB 都有的时间段
    df1_oh = pd.read_sql(f"SELECT ts, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", c1)
    df2_oh = pd.read_sql(f"SELECT ts, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", c2)
    df1_oi = pd.read_sql(f"SELECT ts, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts", c1)
    df2_oi = pd.read_sql(f"SELECT ts, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts", c2)
    
    # 统一时间戳格式
    df1_oh['ts'] = pd.to_datetime(df1_oh['ts'], format='mixed', utc=True)
    df2_oh['ts'] = pd.to_datetime(df2_oh['ts'], format='mixed', utc=True)
    df1_oi['ts'] = pd.to_datetime(df1_oi['ts'], format='mixed', utc=True)
    df2_oi['ts'] = pd.to_datetime(df2_oi['ts'], format='mixed', utc=True)
    
    df1_oh = df1_oh.set_index('ts')
    df2_oh = df2_oh.set_index('ts')
    df1_oi = df1_oi.set_index('ts')
    df2_oi = df2_oi.set_index('ts')
    
    # 找共同时间戳
    common_oh = df1_oh.index.intersection(df2_oh.index)
    common_oi = df1_oi.index.intersection(df2_oi.index)
    
    print(f"  Common OHLCV timestamps: {len(common_oh)}")
    print(f"  Common OI timestamps: {len(common_oi)}")
    
    # 抽样: 每年取 2 个点
    samples = pd.to_datetime([
        '2022-03-15 00:00', '2022-09-15 12:00',
        '2023-03-15 00:00', '2023-09-15 12:00',
        '2024-01-15 00:00', '2024-06-15 12:00',
        '2024-12-15 00:00', '2025-03-15 00:00',
    ], utc=True)
    
    for s in samples:
        # 找最近的
        idx_oh1 = df1_oh.index.get_indexer([s], method='nearest')[0]
        idx_oh2 = df2_oh.index.get_indexer([s], method='nearest')[0]
        idx_oi1 = df1_oi.index.get_indexer([s], method='nearest')[0]
        idx_oi2 = df2_oi.index.get_indexer([s], method='nearest')[0]
        
        c1_close = df1_oh.iloc[idx_oh1]['close']
        c2_close = df2_oh.iloc[idx_oh2]['close']
        oi1 = df1_oi.iloc[idx_oi1]['oi_value'] if idx_oi1 < len(df1_oi) else None
        oi2 = df2_oi.iloc[idx_oi2]['oi_value'] if idx_oi2 < len(df2_oi) else None
        
        close_diff = abs(c1_close - c2_close) / c2_close * 100
        ts_str = str(df1_oh.index[idx_oh1])[:19]
        
        oi_diff_str = ""
        if oi1 and oi2 and oi1 > 0 and oi2 > 0:
            oi_diff = abs(oi1 - oi2) / oi2 * 100
            oi_diff_str = f"{oi_diff:.2f}%"
            print(f"  {ts_str:<28} {c1_close:>12.1f} {c2_close:>12.1f} {close_diff:>7.3f}% {oi1:>16,.0f} {oi2:>16,.0f} {oi_diff_str:>8}")
        else:
            print(f"  {ts_str:<28} {c1_close:>12.1f} {c2_close:>12.1f} {close_diff:>7.3f}% {'N/A':>16} {'N/A':>16} {'N/A':>8}")

# 统计整体价格差异
print(f"\n{'='*90}")
print("  OVERALL PRICE DIFFERENCE STATS")
print(f"{'='*90}")

for sym in ['BTC', 'ETH']:
    df1_oh = pd.read_sql(f"SELECT ts, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", c1)
    df2_oh = pd.read_sql(f"SELECT ts, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", c2)
    df1_oh['ts'] = pd.to_datetime(df1_oh['ts'], format='mixed', utc=True)
    df2_oh['ts'] = pd.to_datetime(df2_oh['ts'], format='mixed', utc=True)
    df1_oh = df1_oh.set_index('ts')
    df2_oh = df2_oh.set_index('ts')
    
    common = df1_oh.index.intersection(df2_oh.index)
    if len(common) > 0:
        merged = df1_oh.loc[common].join(df2_oh.loc[common], lsuffix='_1', rsuffix='_2')
        merged['diff_pct'] = abs(merged['close_1'] - merged['close_2']) / merged['close_2'] * 100
        print(f"\n  {sym} ({len(common)} common bars):")
        print(f"    Mean price diff: {merged['diff_pct'].mean():.4f}%")
        print(f"    Max price diff:  {merged['diff_pct'].max():.4f}%")
        print(f"    Median diff:    {merged['diff_pct'].median():.4f}%")
        print(f"    >0.1% diff:     {(merged['diff_pct'] > 0.1).sum()} bars ({(merged['diff_pct'] > 0.1).sum()/len(merged)*100:.1f}%)")
        print(f"    >1.0% diff:     {(merged['diff_pct'] > 1.0).sum()} bars ({(merged['diff_pct'] > 1.0).sum()/len(merged)*100:.1f}%)")
        
        # 按年统计
        merged['year'] = merged.index.year
        print(f"    By year:")
        for yr in sorted(merged['year'].unique()):
            sub = merged[merged['year'] == yr]
            print(f"      {yr}: mean diff={sub['diff_pct'].mean():.4f}%, max={sub['diff_pct'].max():.4f}%, bars={len(sub)}")

c1.close()
c2.close()
print(f"\n{'='*90}")
print("  DONE.")
