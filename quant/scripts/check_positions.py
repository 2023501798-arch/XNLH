import sqlite3
import pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
try:
    df = pd.read_sql_query("SELECT * FROM active_positions", conn)
    print(df.to_string())
except Exception as e:
    print(f"Error reading active_positions: {e}")
conn.close()
