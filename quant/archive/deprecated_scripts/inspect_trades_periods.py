import sqlite3
import pandas as pd

conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')

print("=== TRADES TABLE RAW (30~41) ===")
df_trades = pd.read_sql('SELECT rowid, trade_id, symbol, direction, entry_price, exit_price, pnl, ts, entry_time, signal_period FROM trades ORDER BY rowid DESC LIMIT 10', conn_log)
print(df_trades.to_string())

print("\n=== SIGNALS TABLE RAW ===")
df_sig = pd.read_sql('SELECT rowid, ts, symbol, direction, score, reason FROM signals ORDER BY rowid DESC LIMIT 15', conn_log)
print(df_sig.to_string())

conn_log.close()
