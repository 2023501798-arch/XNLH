#!/usr/bin/env python3
"""Check server-side database for data quality around May-June 2026"""
import sqlite3
import pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

# BTC volume around May-June
btc = pd.read_sql("SELECT ts, volume, close FROM ohlcv_1h WHERE symbol='BTC' AND ts >= '2026-05-01' AND ts <= '2026-06-10' ORDER BY ts", conn)
print(f"BTC ohlcv_1h rows (May 1 - Jun 10): {len(btc)}")
if len(btc) > 0:
    btc['ts'] = pd.to_datetime(btc['ts'])
    btc = btc.set_index('ts')
    daily = btc.resample('1D').agg({'volume': 'sum', 'close': 'last'})
    for d, row in daily.iterrows():
        print(f"  {d.strftime('%Y-%m-%d')}: vol={row['volume']:,.0f}  close={row['close']:,.0f}")

# Also check OI data continuity
oi = pd.read_sql("SELECT ts, oi_value FROM open_interest WHERE symbol='BTC' AND ts >= '2026-05-01' AND ts <= '2026-06-10' ORDER BY ts", conn)
print(f"\nBTC OI rows (May 1 - Jun 10): {len(oi)}")
if len(oi) > 0:
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')
    daily_oi = oi.resample('1D').last()
    for d, row in daily_oi.iterrows():
        if pd.notna(row['oi_value']):
            print(f"  {d.strftime('%Y-%m-%d')}: OI={row['oi_value']:,.0f}")

# Check latest data
latest_ohlcv = conn.execute("SELECT MAX(ts) FROM ohlcv_1h WHERE symbol='BTC'").fetchone()
latest_oi = conn.execute("SELECT MAX(ts) FROM open_interest WHERE symbol='BTC'").fetchone()
print(f"\nLatest timestamps:")
print(f"  ohlcv_1h: {latest_ohlcv[0]}")
print(f"  open_interest: {latest_oi[0]}")

# Check if data_log has entries
logs = pd.read_sql("SELECT COUNT(*) as cnt FROM data_log", conn)
print(f"  data_log entries: {logs.iloc[0]['cnt']}")

conn.close()
