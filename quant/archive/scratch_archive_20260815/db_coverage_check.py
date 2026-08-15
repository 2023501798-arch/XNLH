import sqlite3, sys
sys.stdout.reconfigure(encoding='utf-8')
conn = sqlite3.connect(r'd:/XNLH/data/semiconductor_data.db')
for row in conn.execute('SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h GROUP BY symbol'):
    print(f'{row[0]}: {row[1]} bars | {row[2]} .. {row[3]}')
conn2 = sqlite3.connect(r'd:/XNLH/data/alpha_os.db')
row = conn2.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol='BTC'").fetchone()
print(f'BTC(alpha_os): {row[0]} bars | {row[1]} .. {row[2]}')
