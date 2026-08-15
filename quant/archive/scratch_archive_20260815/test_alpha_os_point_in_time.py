import sqlite3, pandas as pd
from datetime import datetime

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')

for sym in ['HYPE', 'ZEC', 'ETH']:
    df_k = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2026-07-01' ORDER BY ts ASC", conn)
    print(f"Symbol {sym}: {len(df_k)} 1H bars from {df_k['ts'].min()} to {df_k['ts'].max()}")
    
    # Test point-in-time derivatives lookup at mid-point
    sample_t = df_k['ts'].iloc[len(df_k)//2]
    
    oi_row = conn.execute(f"SELECT oi_value FROM open_interest WHERE symbol='{sym}' AND ts <= '{sample_t}' ORDER BY ts DESC LIMIT 1").fetchone()
    fr_row = conn.execute(f"SELECT rate FROM funding_rate WHERE symbol='{sym}' AND ts <= '{sample_t}' ORDER BY ts DESC LIMIT 1").fetchone()
    fr_hist = [r[0] for r in conn.execute(f"SELECT rate FROM funding_rate WHERE symbol='{sym}' AND ts <= '{sample_t}' ORDER BY ts DESC LIMIT 90").fetchall()]
    
    print(f"  Sample @ {sample_t}:")
    print(f"    OI Nominal USD: {oi_row[0] if oi_row else 'None'}")
    print(f"    Funding Rate: {fr_row[0] if fr_row else 'None'}")
    print(f"    Funding History len: {len(fr_hist)}")

conn.close()
