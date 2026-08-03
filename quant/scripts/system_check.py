#!/usr/bin/env python3
"""Comprehensive system health check."""
import sqlite3
import os
from datetime import datetime, timezone, timedelta

DB_TRADING = '/opt/xnlh/data/trading_log.db'
DB_ALPHA = '/opt/xnlh/data/alpha_os.db'

print("=" * 60)
print("SYSTEM HEALTH CHECK")
print(f"UTC Time: {datetime.now(timezone.utc).isoformat()}")
print("=" * 60)

# 1. Check active_stop_orders
print("\n--- Active Stop Orders ---")
conn = sqlite3.connect(DB_TRADING)
rows = conn.execute("SELECT symbol, order_type, order_id, price FROM active_stop_orders").fetchall()
for r in rows:
    print(f"  {r[0]} {r[1]}: id={r[2]} price={r[3]}")
if not rows:
    print("  (none)")
conn.close()

# 2. Check shadow_positions
print("\n--- Shadow Positions ---")
conn = sqlite3.connect(DB_TRADING)
rows = conn.execute("SELECT symbol, side, quantity, entry_price, unrealized_pnl FROM shadow_positions").fetchall()
for r in rows:
    print(f"  {r[0]} {r[1]}: qty={r[2]} entry={r[3]} pnl={r[4]}")
if not rows:
    print("  (none)")
conn.close()

# 3. Check signal locks
print("\n--- Signal Locks ---")
conn = sqlite3.connect(DB_TRADING)
rows = conn.execute("SELECT key, value FROM shadow_state WHERE key LIKE 'last_signal_hour_%'").fetchall()
for r in rows:
    print(f"  {r[0]} = {r[1]}")
conn.close()

# 4. Check recent trades
print("\n--- Recent 5 Closed Trades ---")
conn = sqlite3.connect(DB_TRADING)
rows = conn.execute("""
    SELECT trade_id, symbol, direction, entry_price, exit_price, pnl, exit_type,
           entry_time, exit_time
    FROM trades WHERE trade_id NOT LIKE 'RECON_%'
    ORDER BY rowid DESC LIMIT 5
""").fetchall()
for r in rows:
    print(f"  {r[0][:8] if r[0] else '????'} {r[1]} {r[2]} entry={r[3]} exit={r[4]} pnl={r[5]:.4f} type={r[6]}")
    print(f"    entry_ts={r[7]} exit_ts={r[8]}")
conn.close()

# 5. Check equity curve
print("\n--- Equity (latest 3) ---")
conn = sqlite3.connect(DB_TRADING)
rows = conn.execute("SELECT ts, equity FROM equity ORDER BY rowid DESC LIMIT 3").fetchall()
for r in rows:
    print(f"  {r[0]} | {r[1]:.2f} USDT")
conn.close()

# 6. Check data freshness
print("\n--- Data Freshness (alpha_os.db) ---")
conn = sqlite3.connect(DB_ALPHA)
for symbol in ['BTC', 'HYPE', 'ZEC']:
    row = conn.execute(f"SELECT MAX(ts) FROM open_interest WHERE symbol=?", (symbol,)).fetchone()
    latest_ts = row[0] if row else 'N/A'
    row2 = conn.execute(f"SELECT COUNT(*) FROM open_interest WHERE symbol=?", (symbol,)).fetchone()
    count = row2[0] if row2 else 0
    print(f"  {symbol}: latest={latest_ts} rows={count}")
conn.close()

# 7. Check next signal window
print("\n--- Next Signal Window ---")
now = datetime.now(timezone.utc)
# 6H bars at 00:00, 06:00, 12:00, 18:00 UTC
hour = now.hour
if hour < 6:
    next_bar = now.replace(hour=6, minute=0, second=0, microsecond=0)
elif hour < 12:
    next_bar = now.replace(hour=12, minute=0, second=0, microsecond=0)
elif hour < 18:
    next_bar = now.replace(hour=18, minute=0, second=0, microsecond=0)
else:
    next_bar = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

# Last closed bar
if hour < 6:
    last_bar = (now - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
elif hour < 12:
    last_bar = now.replace(hour=0, minute=0, second=0, microsecond=0)
elif hour < 18:
    last_bar = now.replace(hour=6, minute=0, second=0, microsecond=0)
else:
    last_bar = now.replace(hour=12, minute=0, second=0, microsecond=0)

delta = next_bar - now
print(f"  Last closed bar: {last_bar.isoformat()}")
print(f"  Next signal bar: {next_bar.isoformat()}")
print(f"  Time until next: {delta}")

# 8. Check trade stats
print("\n--- Trade Stats ---")
conn = sqlite3.connect(DB_TRADING)
row = conn.execute("""
    SELECT COUNT(*), 
           SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END),
           SUM(CASE WHEN pnl <= 0 THEN 1 ELSE 0 END),
           SUM(pnl)
    FROM trades WHERE trade_id NOT LIKE 'RECON_%'
""").fetchone()
print(f"  Total: {row[0]} | Wins: {row[1]} | Losses: {row[2]} | PnL: {row[3]:.2f} USDT")
conn.close()

print("\n" + "=" * 60)
print("HEALTH CHECK COMPLETE")
print("=" * 60)
