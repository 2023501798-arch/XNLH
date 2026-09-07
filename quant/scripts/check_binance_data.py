import sqlite3
import os

for db in ['alpha_os.db', 'stock_perp.db']:
    path = f'quant/data/{db}'
    if not os.path.exists(path):
        continue
    conn = sqlite3.connect(path)
    c = conn.cursor()
    c.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [r[0] for r in c.fetchall()]
    print(f"=== {db} (tables: {tables}) ===")
    for t in tables:
        c.execute(f"SELECT COUNT(*) FROM {t}")
        cnt = c.fetchone()[0]
        c.execute(f"PRAGMA table_info({t})")
        cols = [r[1] for r in c.fetchall()]
        print(f"  Table: {t:20s} | 行数: {cnt:10,d} | 字段: {cols}")
    if db == 'stock_perp.db':
        c.execute("SELECT type, COUNT(*) FROM symbols GROUP BY type")
        print("  symbols types:", c.fetchall())
        c.execute("SELECT contract_type, COUNT(*) FROM symbols GROUP BY contract_type")
        print("  symbols contract_type:", c.fetchall())
        c.execute("SELECT underlying_type, COUNT(*) FROM symbols GROUP BY underlying_type")
        print("  symbols underlying_type:", c.fetchall())
        c.execute("SELECT symbol, type, contract_type, underlying_type FROM symbols LIMIT 5")
        print("  sample rows:", c.fetchall())
    elif db == 'alpha_os.db':
        c.execute("SELECT DISTINCT symbol FROM ohlcv_1h")
        syms = [r[0] for r in c.fetchall()]
        crypto = [s for s in syms if not (s.startswith('XYZ-') or s in ['AAPL', 'NVDA', 'TSLA', 'MSFT', 'AMZN', 'GOOGL', 'META'])]
        print(f"  alpha_os.db 1h symbols count: {len(syms)}, crypto-like: {len(crypto)}")

