import sqlite3
import pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df = pd.read_sql_query("SELECT ts, symbol, direction, entry_price, exit_price, exit_type, pnl, pnl_pct FROM trades WHERE symbol='HYPE' ORDER BY ts DESC LIMIT 8", conn)
conn.close()

print(df.to_string())
