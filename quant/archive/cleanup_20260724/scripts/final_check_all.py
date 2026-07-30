import sqlite3
import os

db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

print("=" * 60)
print("             FINAL SYSTEM DIAGNOSTIC CHECK              ")
print("=" * 60)

# 1. Check Signal Locks in processed_signals
print("\n1. [SIGNAL LOCKS - processed_signals]")
locks = cursor.execute("SELECT * FROM processed_signals ORDER BY rowid DESC LIMIT 5").fetchall()
for l in locks:
    print(f"   ID: {l['id']} | Symbol: {l['symbol']} | Dir: {l['direction']} | Period: {l['signal_period']}")

# 2. Check Trades Table Locks
print("\n2. [TRADES LOCKS - trades]")
trades = cursor.execute("SELECT rowid, trade_id, symbol, direction, signal_period, ts FROM trades ORDER BY ts DESC LIMIT 5").fetchall()
for t in trades:
    print(f"   RowID: {t['rowid']} | TradeID: {t['trade_id']} | Sym: {t['symbol']} | Dir: {t['direction']} | Period: {t['signal_period']} | TS: {t['ts']}")

# 3. Check Current Time vs Signal Period Alignment
from datetime import datetime, timezone
now_utc = datetime.now(timezone.utc)
current_hour = now_utc.hour
current_6h = (current_hour // 6) * 6
current_period = now_utc.strftime(f'%Y-%m-%d-{current_6h:02d}')
print(f"\n3. [TIME & PERIOD ALIGNMENT]")
print(f"   Current UTC Time  : {now_utc.isoformat()}")
print(f"   Current 6H Period : {current_period}")

conn.close()
print("=" * 60)
