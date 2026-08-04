#!/usr/bin/env python3
"""One-time cleanup: remove old global last_signal_hour key and verify per-symbol keys."""
import sqlite3

DB = "/opt/xnlh/data/trading_log.db"
c = sqlite3.connect(DB)

# 1. Delete old global key
cur = c.execute("DELETE FROM shadow_state WHERE key=?", ("last_signal_hour",))
deleted = cur.rowcount
c.commit()

# 2. Show remaining per-symbol keys
rows = c.execute("SELECT key, value FROM shadow_state WHERE key LIKE 'last_signal_hour_%'").fetchall()
c.close()

print(f"OLD_LOCK_CLEARED: deleted {deleted} global key(s)")
print(f"PER_SYMBOL_LOCKS: {len(rows)} active")
for k, v in rows:
    print(f"  {k} = {v}")
