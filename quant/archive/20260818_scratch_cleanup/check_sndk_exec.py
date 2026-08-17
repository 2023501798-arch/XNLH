import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')
import sqlite3
import json

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
cur = conn.cursor()

print("=== SNDK ALL EVENT LOGS ===")
for r in cur.execute("SELECT id, timestamp, event_type, trade_id, symbol, data FROM event_log WHERE symbol='SNDK' OR data LIKE '%SNDK%' ORDER BY id ASC").fetchall():
    print(f"[{r[1]}] {r[2]} | {r[3]} | {r[5]}")

print("\n=== SNDK TRADE RECORD ===")
for r in cur.execute("SELECT * FROM trades WHERE symbol='SNDK'").fetchall():
    print(r)

conn.close()
