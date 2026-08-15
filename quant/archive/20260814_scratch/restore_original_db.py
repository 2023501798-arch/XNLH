"""
Restore d:/XNLH/data/alpha_os.db from d:/XNLH/shabi/alpha_os.db
"""
import shutil
import os
import sqlite3

src = 'd:/XNLH/shabi/alpha_os.db'
dst = 'd:/XNLH/data/alpha_os.db'

print(f"Restoring {src} -> {dst}...")
shutil.copy2(src, dst)
print(f"Restore completed! File size: {os.path.getsize(dst):,} bytes")

# Verify
conn = sqlite3.connect(dst)
for tbl in ['ohlcv_1h', 'open_interest', 'funding_rate']:
    cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
    print(f"  {tbl}: {cnt:,} rows")

symbols = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM ohlcv_1h").fetchall()]
print(f"  Symbols: {symbols}")
for s in symbols:
    cnt = conn.execute(f"SELECT COUNT(*) FROM ohlcv_1h WHERE symbol='{s}'").fetchone()[0]
    min_ts = conn.execute(f"SELECT MIN(ts) FROM ohlcv_1h WHERE symbol='{s}'").fetchone()[0]
    max_ts = conn.execute(f"SELECT MAX(ts) FROM ohlcv_1h WHERE symbol='{s}'").fetchone()[0]
    print(f"    {s:<6}: {cnt:>6} rows ({min_ts} ~ {max_ts})")

conn.close()
