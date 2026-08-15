"""
Check if 2025-06 in alpha_os.db came from OKX or Binance
"""
import sqlite3
import pandas as pd

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
df = pd.read_sql("SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h WHERE ts >= '2025-06-01' AND ts <= '2025-06-03' ORDER BY ts", conn)
print("alpha_os.db 2025-06-01 to 2025-06-03:")
print(df[df['symbol'] == 'BTC'].head(10))

# Check data_log in alpha_os.db
df_log = pd.read_sql("SELECT * FROM data_log ORDER BY ts DESC LIMIT 20", conn)
print("\ndata_log table:")
print(df_log)

conn.close()
