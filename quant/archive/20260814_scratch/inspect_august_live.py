import sqlite3, pandas as pd

conn = sqlite3.connect('d:/XNLH/quant/data/trading_log.db')
print("=== TRADES ===")
df_trades = pd.read_sql("SELECT * FROM trades WHERE entry_time >= '2026-08-01' OR ts >= '2026-08-01' ORDER BY ts ASC", conn)
print(df_trades[['ts', 'symbol', 'direction', 'entry_price', 'exit_price', 'pnl_pct', 'reason']].to_string())

print("\n=== SIGNALS ===")
df_signals = pd.read_sql("SELECT * FROM signals WHERE ts >= '2026-08-05' ORDER BY ts ASC", conn)
print(df_signals.to_string())

print("\n=== DAILY REPORTS / EVENT LOG ===")
df_events = pd.read_sql("SELECT * FROM event_log WHERE created_at >= '2026-08-05' ORDER BY created_at ASC", conn)
print(df_events[['created_at', 'event_type', 'symbol', 'data']].to_string())
conn.close()
