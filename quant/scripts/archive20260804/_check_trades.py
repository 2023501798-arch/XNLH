#!/usr/bin/env python3
"""Check trades for current 6H period."""
import sqlite3

DB = "/opt/xnlh/data/trading_log.db"
c = sqlite3.connect(DB)

print("=== Trades for 2026-08-03-00 period ===")
rows = c.execute(
    "SELECT trade_id, symbol, direction, entry_price, entry_time, exit_type, signal_period "
    "FROM trades WHERE signal_period='2026-08-03-00' ORDER BY ts"
).fetchall()
for r in rows:
    print(f"  trade_id={r[0]}, symbol={r[1]}, dir={r[2]}, entry={r[3]}, time={r[4]}, exit_type={r[5]}, period={r[6]}")

print(f"\nTotal: {len(rows)} trades")

print("\n=== Current positions on Binance (shadow_positions) ===")
rows = c.execute("SELECT symbol, side, quantity, entry_price FROM shadow_positions").fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]} {r[2]} @ {r[3]}")

print("\n=== Signal locks ===")
rows = c.execute("SELECT key, value FROM shadow_state WHERE key LIKE 'last_signal_hour_%'").fetchall()
for r in rows:
    print(f"  {r[0]} = {r[1]}")

c.close()
