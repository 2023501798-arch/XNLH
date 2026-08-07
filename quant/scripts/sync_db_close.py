"""
Sync database state with exchange reality.
User has manually closed all positions on their phone.
Clear: shadow_positions, active_stop_orders, update capital.
"""
import sys
sys.path.insert(0, '/opt/xnlh')
import os
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

import sqlite3
import ccxt
from datetime import datetime, timezone

# 1. Get actual exchange state
api_key = os.environ.get('BINANCE_API_KEY', '')
api_secret = os.environ.get('BINANCE_API_SECRET', '')

exchange = ccxt.binance({
    'enableRateLimit': True,
    'timeout': 10000,
    'options': {
        'defaultType': 'future',
        'warnOnFetchOpenOrdersWithoutSymbol': False,
    },
    'apiKey': api_key,
    'secret': api_secret,
})

balance = exchange.fetch_balance()
usdt_total = float(balance.get('USDT', {}).get('total', 0))
positions = exchange.fetch_positions()
open_pos = [p for p in positions if abs(float(p.get('contracts', 0) or 0)) > 0]
orders = exchange.fetch_open_orders()

print("Exchange reality:")
print(f"  Balance: {usdt_total:.2f} USDT")
print(f"  Positions: {len(open_pos)}")
print(f"  Orders: {len(orders)}")

# 2. Sync database
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

print(f"\n{'='*60}")
print("Syncing database...")
print("=" * 60)

# Clear shadow_positions
count = conn.execute("SELECT COUNT(*) FROM shadow_positions").fetchone()[0]
print(f"\n  shadow_positions: {count} rows -> clearing")
conn.execute("DELETE FROM shadow_positions")

# Clear active_stop_orders
count = conn.execute("SELECT COUNT(*) FROM active_stop_orders").fetchone()[0]
print(f"  active_stop_orders: {count} rows -> clearing")
conn.execute("DELETE FROM active_stop_orders")

# Update capital to match exchange
old_capital = conn.execute("SELECT value FROM shadow_state WHERE key='capital'").fetchone()
old_cap = float(old_capital[0]) if old_capital else 0
print(f"  capital: {old_cap:.2f} -> {usdt_total:.2f}")
conn.execute("UPDATE shadow_state SET value=? WHERE key='capital'", (usdt_total,))

# Update peak_equity if current is higher
peak = conn.execute("SELECT value FROM shadow_state WHERE key='peak_equity'").fetchone()
if peak:
    peak_val = float(peak[0])
    if usdt_total > peak_val:
        print(f"  peak_equity: {peak_val:.2f} -> {usdt_total:.2f} (new peak)")
        conn.execute("UPDATE shadow_state SET value=? WHERE key='peak_equity'", (usdt_total,))
    else:
        print(f"  peak_equity: {peak_val:.2f} (unchanged)")

# Record in event_log - dynamically check columns
now = datetime.now(timezone.utc).isoformat()
try:
    cols = [c[1] for c in conn.execute("PRAGMA table_info(event_log)").fetchall()]
    print(f"  event_log columns: {cols}")
    # Just try to insert with whatever columns exist
    if 'message' in cols:
        conn.execute("INSERT INTO event_log (message) VALUES (?)",
                     (f'[{now}] manual_close: User manually closed all positions. DB synced. Balance={usdt_total:.2f}',))
    else:
        print(f"  Skipping event_log insert (no message column)")
except Exception as e:
    print(f"  event_log insert skipped: {e}")

conn.commit()

# Verify
print(f"\n{'='*60}")
print("Verification:")
print("=" * 60)

sp = conn.execute("SELECT * FROM shadow_positions").fetchall()
print(f"  shadow_positions: {len(sp)} rows")

aso = conn.execute("SELECT * FROM active_stop_orders").fetchall()
print(f"  active_stop_orders: {len(aso)} rows")

state = conn.execute("SELECT * FROM shadow_state").fetchall()
print(f"  shadow_state:")
for s in state:
    print(f"    {s}")

conn.close()
print(f"\n  Done. Dashboard should now show no positions.")
