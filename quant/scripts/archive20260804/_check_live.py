#!/usr/bin/env python3
"""Check live trading PnL."""
import sqlite3, sys

DB = '/opt/xnlh/data/trading_log.db'
conn = sqlite3.connect(DB)
c = conn.cursor()

# Recent trades
print("=== RECENT TRADES (last 20) ===")
c.execute('SELECT symbol, direction, entry_price, exit_price, pnl, pnl_pct, exit_type, entry_time, exit_time FROM trades ORDER BY entry_time DESC LIMIT 20')
for r in c.fetchall():
    dirn = 'LONG' if r[1] == 1 else 'SHORT'
    ep = f'{r[3]:.4f}' if r[3] else 'N/A'
    pn = f'{r[4]:>+8.2f}' if r[4] is not None else 'N/A'
    pp = f'{r[5]*100:>+6.2f}%' if r[5] is not None else 'N/A'
    et = r[6] or 'OPEN'
    print(f'  {r[7]:>22} {r[0]:>5} {dirn:>5} entry={r[2]:.4f} exit={ep} pnl={pn} ({pp}) {et:>25}')

# Summary
print("\n=== SUMMARY ===")
c.execute("SELECT COUNT(*), SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END), SUM(pnl), AVG(pnl_pct) FROM trades WHERE exit_type IS NOT NULL")
r = c.fetchone()
print(f"  Total closed: {r[0]}  Wins: {r[1]}  WR: {r[1]/r[0]*100:.1f}%  Total PnL: {r[2]:+.2f} USDT  AvgPnL: {r[3]*100:+.3f}%")

# Today's trades
print("\n=== TODAY (2026-08-03) ===")
c.execute("SELECT symbol, direction, entry_price, exit_price, pnl, pnl_pct, exit_type, entry_time, exit_time FROM trades WHERE entry_time >= '2026-08-03' ORDER BY entry_time")
for r in c.fetchall():
    dirn = 'LONG' if r[1] == 1 else 'SHORT'
    print(f'  {r[7]:>22} {r[0]:>5} {dirn:>5} entry={r[2]:.4f} exit={r[3]:.4f} pnl={r[4]:>+8.2f} ({r[5]*100:>+6.2f}%) {r[6]:>25}')

# Current positions
print("\n=== CURRENT POSITIONS ===")
c.execute("SELECT symbol, direction, entry_price, entry_time FROM trades WHERE exit_type IS NULL ORDER BY entry_time")
for r in c.fetchall():
    dirn = 'LONG' if r[1] == 1 else 'SHORT'
    print(f'  {r[3]:>22} {r[0]:>5} {dirn:>5} entry={r[2]:.4f}')

conn.close()
