import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

# Count signal_generated after restart
c1 = conn.execute("SELECT COUNT(*) FROM event_log WHERE event_type='signal_generated' AND timestamp > '2026-08-03T20:14'").fetchone()[0]
print("signal_generated after restart: %d" % c1)

# Count all events after restart
c2 = conn.execute("SELECT COUNT(*) FROM event_log WHERE timestamp > '2026-08-03T20:14'").fetchone()[0]
print("total events after restart: %d" % c2)

# Show recent events
rows = conn.execute("SELECT timestamp, event_type, symbol FROM event_log WHERE timestamp > '2026-08-03T20:14' ORDER BY timestamp DESC LIMIT 30").fetchall()
print("\nRecent events:")
for r in rows:
    print("  %s  %-25s  %s" % (r[0][:19], r[1], r[2] or '--'))

# Check active_stop_orders
print("\nactive_stop_orders:")
rows = conn.execute("SELECT symbol, order_type, order_id, price, created_at FROM active_stop_orders").fetchall()
for r in rows:
    print("  %s %s id=%s price=%s created=%s" % (r[0], r[1], r[2], r[3], r[4]))
if not rows:
    print("  (none)")

# Check signals table count by status
print("\nSignals by status:")
rows = conn.execute("SELECT status, COUNT(*) FROM signals GROUP BY status").fetchall()
for r in rows:
    print("  %s: %d" % (r[0], r[1]))

# Check decision_log recent
print("\nRecent decisions:")
rows = conn.execute("SELECT timestamp, symbol, action, reason FROM decision_log ORDER BY timestamp DESC LIMIT 10").fetchall()
for r in rows:
    print("  %s  %5s  %-15s  %s" % (r[0][:19], r[1], r[2], r[3]))

# Today's equity curve
print("\nToday's equity:")
rows = conn.execute("SELECT timestamp, equity FROM equity WHERE timestamp LIKE '2026-08-03%' ORDER BY timestamp").fetchall()
for r in rows:
    print("  %s  %.2f" % (r[0][:19], r[1]))
if not rows:
    print("  (none)")

conn.close()
