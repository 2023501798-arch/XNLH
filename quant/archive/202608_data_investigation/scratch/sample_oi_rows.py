import sqlite3
import pandas as pd

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')

for sym in ['BTC', 'ETH']:
    print(f"\n{'='*30} {sym} Sample OI Rows {'='*30}")
    # 2024 sample
    r24 = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' AND ts >= '2024-06-01' LIMIT 5", conn)
    print("2024 Sample:")
    print(r24)
    
    # 2025-05 sample (before 2025-06-01)
    r25_early = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' AND ts >= '2025-05-25' LIMIT 5", conn)
    print("\n2025 May Sample:")
    print(r25_early)
    
    # 2025-06 sample (after 2025-06-01)
    r25_late = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' AND ts >= '2025-06-01' LIMIT 5", conn)
    print("\n2025 June Sample:")
    print(r25_late)
    
    # 2026 sample
    r26 = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' AND ts >= '2026-07-28' LIMIT 10", conn)
    print("\n2026 July/Aug Sample:")
    print(r26)

conn.close()
