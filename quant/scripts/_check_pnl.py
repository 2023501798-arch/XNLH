import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

# Overall stats since 7/24
print("=== Trades since 7/24 (bug period) ===")
rows = conn.execute("""
    SELECT COUNT(*), MIN(ts), MAX(ts),
           SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END),
           SUM(CASE WHEN pnl <= 0 THEN 1 ELSE 0 END),
           ROUND(SUM(pnl), 2)
    FROM trades WHERE ts >= '2026-07-24'
""").fetchone()
print(f"  Total: {rows[0]}, Wins: {rows[3]}, Losses: {rows[4]}, PnL: {rows[5]} USDT")
print(f"  From: {rows[1]}  To: {rows[2]}")
if rows[0] > 0:
    print(f"  Win rate: {rows[3]/rows[0]*100:.1f}%")

# Per-day breakdown
print("\n=== Daily PnL breakdown ===")
rows = conn.execute("""
    SELECT DATE(ts) as day, COUNT(*) as trades,
           SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as wins,
           ROUND(SUM(pnl), 2) as pnl
    FROM trades WHERE ts >= '2026-07-24'
    GROUP BY DATE(ts) ORDER BY day
""").fetchall()
for r in rows:
    wr = r[2]/r[1]*100 if r[1] > 0 else 0
    print(f"  {r[0]}: {r[1]} trades, {r[2]} wins ({wr:.0f}%), PnL={r[3]:+.2f}")

# Per-symbol breakdown
print("\n=== Per-symbol PnL ===")
rows = conn.execute("""
    SELECT symbol, COUNT(*) as trades,
           SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as wins,
           ROUND(SUM(pnl), 2) as pnl
    FROM trades WHERE ts >= '2026-07-24'
    GROUP BY symbol ORDER BY symbol
""").fetchall()
for r in rows:
    wr = r[2]/r[1]*100 if r[1] > 0 else 0
    print(f"  {r[0]}: {r[1]} trades, {r[2]} wins ({wr:.0f}%), PnL={r[3]:+.2f}")

# Exit type breakdown
print("\n=== Exit type breakdown ===")
rows = conn.execute("""
    SELECT exit_type, COUNT(*) as cnt, ROUND(SUM(pnl), 2) as pnl
    FROM trades WHERE ts >= '2026-07-24'
    GROUP BY exit_type ORDER BY cnt DESC
""").fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]} trades, PnL={r[2]:+.2f}")

# Check initial capital vs current
print("\n=== Capital history ===")
rows = conn.execute("""
    SELECT MIN(ts), MAX(ts) FROM trades WHERE ts >= '2026-07-24'
""").fetchone()
rows2 = conn.execute("""
    SELECT ts, equity FROM equity WHERE ts >= '2026-07-24' ORDER BY ts LIMIT 1
""").fetchone()
rows3 = conn.execute("""
    SELECT ts, equity FROM equity ORDER BY ts DESC LIMIT 1
""").fetchone()
if rows2:
    print(f"  Start equity ({rows2[0]}): {rows2[1]:.2f} USDT")
if rows3:
    print(f"  Current equity ({rows3[0]}): {rows3[1]:.2f} USDT")
if rows2 and rows3:
    print(f"  Drawdown: {(rows3[1]/rows2[1]-1)*100:+.2f}%")

conn.close()
