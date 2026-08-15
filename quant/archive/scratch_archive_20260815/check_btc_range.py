import sqlite3
conn = sqlite3.connect(r'd:/XNLH/data/alpha_os.db')
r = conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol='BTC' AND ts >= '2026-07-04'").fetchone()
print(f'BTC bars from Jul 4: {r[0]}, {r[1]} .. {r[2]}')
conn.close()
