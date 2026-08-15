import sqlite3
conn = sqlite3.connect(r'd:\XNLH\data\alpha_os.db')
cur = conn.cursor()

# OHLCV data range per symbol
print("=== ohlcv_1h ===")
cur.execute("SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h GROUP BY symbol ORDER BY symbol")
for row in cur.fetchall():
    print(f"  {row[0]}: {row[1]} rows, {row[2]} -> {row[3]}")

# OI data range per symbol
print("\n=== open_interest ===")
cur.execute("SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM open_interest GROUP BY symbol ORDER BY symbol")
for row in cur.fetchall():
    print(f"  {row[0]}: {row[1]} rows, {row[2]} -> {row[3]}")

# Sample some rows to see ts format
print("\n=== Sample ohlcv rows ===")
cur.execute("SELECT * FROM ohlcv_1h WHERE symbol='ETH-BINANCE' ORDER BY ts LIMIT 3")
for row in cur.fetchall():
    print(f"  {row}")
cur.execute("SELECT * FROM ohlcv_1h WHERE symbol='ETH-BINANCE' ORDER BY ts DESC LIMIT 3")
for row in cur.fetchall():
    print(f"  {row}")

print("\n=== Sample OI rows ===")
cur.execute("SELECT * FROM open_interest WHERE symbol='ETH-BINANCE' ORDER BY ts LIMIT 3")
for row in cur.fetchall():
    print(f"  {row}")

conn.close()
