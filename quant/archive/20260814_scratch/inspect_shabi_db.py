"""
Inspect d:/XNLH/shabi/alpha_os.db
"""
import sqlite3
import pandas as pd

p = 'd:/XNLH/shabi/alpha_os.db'
conn = sqlite3.connect(p)
tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
print(f"Tables in {p}: {tables}")

for t in tables:
    cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    print(f"  Table '{t}': {cnt:,} rows")
    if t in ['ohlcv_1h', 'open_interest']:
        symbols = [r[0] for r in conn.execute(f"SELECT DISTINCT symbol FROM {t}").fetchall()]
        print(f"    Symbols: {symbols}")
        for s in symbols:
            min_ts = conn.execute(f"SELECT MIN(ts) FROM {t} WHERE symbol='{s}'").fetchone()[0]
            max_ts = conn.execute(f"SELECT MAX(ts) FROM {t} WHERE symbol='{s}'").fetchone()[0]
            c = conn.execute(f"SELECT COUNT(*) FROM {t} WHERE symbol='{s}'").fetchone()[0]
            print(f"      {s:<6}: {c:>6} rows | {min_ts} ~ {max_ts}")

conn.close()
