import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')

for sym in ['BTC', 'ETH']:
    print(f"\n{'='*30} {sym} {'='*30}")
    df = pd.read_sql(f"""
        SELECT ts, open, high, low, close, volume 
        FROM ohlcv_1h 
        WHERE symbol='{sym}' AND ts >= '2025-05-20' AND ts <= '2025-06-10'
        ORDER BY ts
    """, conn)
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    for i in range(0, len(df), 6):
        r = df.iloc[i]
        print(f"  {r['ts'].strftime('%Y-%m-%d %H:%M')} | O={r['open']:.2f} C={r['close']:.2f} | Vol={r['volume']:,.2f}")

conn.close()
