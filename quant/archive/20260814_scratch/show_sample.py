import sqlite3
conn = sqlite3.connect(r'd:\XNLH\data\alpha_os.db')
cur = conn.cursor()

print("=== ETH ohlcv samples ===")
cur.execute("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts LIMIT 3")
for row in cur.fetchall():
    print(f"  {row}")
cur.execute("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts DESC LIMIT 3")
for row in cur.fetchall():
    print(f"  {row}")

print("\n=== ETH OI samples ===")
cur.execute("SELECT * FROM open_interest WHERE symbol='ETH' ORDER BY ts LIMIT 3")
for row in cur.fetchall():
    print(f"  {row}")
cur.execute("SELECT * FROM open_interest WHERE symbol='ETH' ORDER BY ts DESC LIMIT 3")
for row in cur.fetchall():
    print(f"  {row}")

print("\n=== HYPE ohlcv samples ===")
cur.execute("SELECT * FROM ohlcv_1h WHERE symbol='HYPE' ORDER BY ts LIMIT 3")
for row in cur.fetchall():
    print(f"  {row}")
cur.execute("SELECT * FROM ohlcv_1h WHERE symbol='HYPE' ORDER BY ts DESC LIMIT 3")
for row in cur.fetchall():
    print(f"  {row}")

print("\n=== HYPE OI samples ===")
cur.execute("SELECT * FROM open_interest WHERE symbol='HYPE' ORDER BY ts LIMIT 3")
for row in cur.fetchall():
    print(f"  {row}")

conn.close()
