"""
Audit trading_log.db
"""
import sqlite3

conn = sqlite3.connect('d:/XNLH/quant/data/trading_log.db')
tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
print(f"Tables in d:/XNLH/quant/data/trading_log.db: {tables}")

for t in tables:
    count = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    print(f"  {t:<20}: {count:,} rows")

# Check trades if exists
if 'trades' in tables:
    r = conn.execute("SELECT COUNT(*), MIN(entry_time), MAX(exit_time) FROM trades").fetchone()
    print(f"\nTrades info: {r[0]} trades, from {r[1]} to {r[2]}")
    symbols = conn.execute("SELECT symbol, COUNT(*) FROM trades GROUP BY symbol").fetchall()
    print(f"  Trades per symbol: {symbols}")

conn.close()
