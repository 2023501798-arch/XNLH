"""
K线与OI数据源物理验证
====================
1. ohlcv_1h vs ohlcv_binance 是否同源？有没有 spot/futures 基差？
2. OI 数据是否为真实合约持仓量？
3. 实盘引擎到底读的哪张表？
"""
import os
import sys
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.stdout.reconfigure(encoding='utf-8')

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'alpha_os.db')

def main():
    conn = sqlite3.connect(DB_PATH)
    
    print("==========================================================================")
    print("=== K线与OI数据源物理验证 ===")
    print("==========================================================================\n")
    
    # ── 1. ohlcv_1h 与 ohlcv_binance 两张表对比 ──
    print("--- 1. ohlcv_1h vs ohlcv_binance 对比 (BTC) ---")
    
    t1 = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts ASC LIMIT 5", conn)
    t2 = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_binance WHERE symbol='BTC' ORDER BY ts ASC LIMIT 5", conn)
    
    print("ohlcv_1h 前5行:")
    print(t1.to_string(index=False))
    print("\nohlcv_binance 前5行:")
    print(t2.to_string(index=False))
    
    # 找重叠时间段进行价格基差对比
    overlap = pd.read_sql("""
        SELECT a.ts, a.close as close_1h, b.close as close_binance,
               ABS(a.close - b.close) as price_diff,
               ABS(a.close - b.close) / a.close * 100 as diff_pct
        FROM ohlcv_1h a 
        JOIN ohlcv_binance b ON a.ts = b.ts AND a.symbol = b.symbol
        WHERE a.symbol='BTC'
        ORDER BY a.ts ASC
    """, conn)
    
    if not overlap.empty:
        print(f"\n重叠区间: {overlap['ts'].iloc[0]} ~ {overlap['ts'].iloc[-1]} ({len(overlap)} 条)")
        print(f"价格差异统计:")
        print(f"  - 平均差异: {overlap['diff_pct'].mean():.4f}%")
        print(f"  - 最大差异: {overlap['diff_pct'].max():.4f}%")
        print(f"  - 差异为零的比例: {(overlap['diff_pct'] == 0).mean()*100:.1f}%")
        
        # 抽样10条看看
        sample_idx = np.linspace(0, len(overlap)-1, min(10, len(overlap)), dtype=int)
        print("\n抽样对比 (ohlcv_1h close vs ohlcv_binance close):")
        print(overlap.iloc[sample_idx][['ts', 'close_1h', 'close_binance', 'diff_pct']].to_string(index=False))
    else:
        print("⚠️ 两表无时间重叠！")
    
    # ── 2. 检查 ohlcv_1h 的数据来源时间线 ──
    print("\n\n--- 2. ohlcv_1h 各标的数据来源时间线 ---")
    for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
        row = conn.execute(
            "SELECT MIN(ts) as min_ts, MAX(ts) as max_ts, COUNT(*) as cnt FROM ohlcv_1h WHERE symbol=?",
            (sym,)).fetchone()
        print(f"  [{sym}]: {row[2]:,} 条, {row[0]} ~ {row[1]}")
    
    # ── 3. OI 数据验证 ──
    print("\n\n--- 3. open_interest 数据物理验证 ---")
    for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
        oi_sample = pd.read_sql(
            "SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts ASC",
            conn, params=(sym,))
        if oi_sample.empty:
            print(f"  [{sym}]: ❌ 无OI数据")
            continue
        
        # 基本统计
        print(f"  [{sym}]: {len(oi_sample):,} 条, {oi_sample['ts'].iloc[0]} ~ {oi_sample['ts'].iloc[-1]}")
        print(f"    OI 均值: {oi_sample['oi_value'].mean():,.0f}, 中位数: {oi_sample['oi_value'].median():,.0f}")
        print(f"    OI 最小值: {oi_sample['oi_value'].min():,.0f}, 最大值: {oi_sample['oi_value'].max():,.0f}")
        
        # 检查空值
        null_cnt = oi_sample['oi_value'].isna().sum()
        zero_cnt = (oi_sample['oi_value'] == 0).sum()
        print(f"    空值 (NULL): {null_cnt}, 零值: {zero_cnt}")
    
    # ── 4. 实盘引擎到底读的哪张表？ ──
    print("\n\n--- 4. 实盘数据采集代码审计: 到底写入哪张表？ ---")
    
    conn.close()

if __name__ == '__main__':
    main()
