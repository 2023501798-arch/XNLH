import sqlite3
import pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
print("=== ohlcv_1h 各币种最新 3 行 ===")
for sym in ['BTC', 'HYPE', 'ZEC']:
    df = pd.read_sql_query(f"SELECT ts, symbol, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 3", conn)
    print(f"  {sym}:")
    print(df)

print("\n=== open_interest 各币种最新 3 行 ===")
for sym in ['BTC', 'HYPE', 'ZEC']:
    df = pd.read_sql_query(f"SELECT ts, symbol, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 3", conn)
    print(f"  {sym}:")
    print(df)

conn.close()
