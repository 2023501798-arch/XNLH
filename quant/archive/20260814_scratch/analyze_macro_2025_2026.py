"""
Macro Market Structure & Price Action Analysis: 2025-H2 ~ 2026-H1
===================================================================
Inspect:
1. BTC & ETH price range, peak, and drawdowns in 2025-H2 vs 2026-H1
2. HYPE & ZEC explosive momentum runs
3. High Volatility & Derivatives Market Turnover (Why was it a Trader's Paradise?)
"""
import sqlite3
import pandas as pd
import numpy as np

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')

for sym in ['BTC', 'ETH', 'HYPE', 'ZEC']:
    df = pd.read_sql(f"SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2025-06-01' ORDER BY ts ASC", conn)
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    
    # 2025-H2 (2025-06 to 2025-12)
    h2_2025 = df[(df.index >= '2025-06-01') & (df.index < '2026-01-01')]
    # 2026-H1 (2026-01 to 2026-07)
    h1_2026 = df[(df.index >= '2026-01-01') & (df.index < '2026-07-01')]
    
    print(f"\n{'='*75}")
    print(f"  标的: {sym}")
    print(f"{'='*75}")
    if not h2_2025.empty:
        start_p = h2_2025['close'].iloc[0]
        max_p = h2_2025['high'].max()
        min_p = h2_2025['low'].min()
        end_p = h2_2025['close'].iloc[-1]
        print(f"  [2025 下半年] 起步价: ${start_p:,.2f} -> 峰值: ${max_p:,.2f} -> 谷底: ${min_p:,.2f} -> 年末: ${end_p:,.2f} (最大振幅: {(max_p/min_p-1)*100:.1f}%)")
    if not h1_2026.empty:
        start_p = h1_2026['close'].iloc[0]
        max_p = h1_2026['high'].max()
        min_p = h1_2026['low'].min()
        end_p = h1_2026['close'].iloc[-1]
        print(f"  [2026 上半年] 年初价: ${start_p:,.2f} -> 峰值: ${max_p:,.2f} -> 谷底: ${min_p:,.2f} -> 期末: ${end_p:,.2f} (最大振幅: {(max_p/min_p-1)*100:.1f}%)")

conn.close()
