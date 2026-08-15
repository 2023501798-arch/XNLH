import os, sqlite3
a = 'd:/XNLH/data/alpha_os.db'
b = 'd:/XNLH/quant/data/alpha_os.db'
print(f"Path A: {a}")
print(f"  exists: {os.path.exists(a)}, size: {os.path.getsize(a) if os.path.exists(a) else 0}")
print(f"Path B: {b}")
print(f"  exists: {os.path.exists(b)}, size: {os.path.getsize(b) if os.path.exists(b) else 0}")
if os.path.exists(a) and os.path.exists(b):
    print(f"Same file: {os.path.samefile(a, b)}")
    # Compare row counts
    for path, label in [(a, 'A'), (b, 'B')]:
        conn = sqlite3.connect(path)
        for table in ['ohlcv_1h', 'open_interest']:
            r = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            print(f"  [{label}] {table}: {r[0]} rows")
        # Check BTC close price at a specific timestamp
        r = conn.execute("SELECT close FROM ohlcv_1h WHERE symbol='BTC' AND ts='2022-06-15T12:00:00' LIMIT 1").fetchone()
        print(f"  [{label}] BTC close @ 2022-06-15T12:00: {r[0] if r else 'N/A'}")
        r = conn.execute("SELECT close FROM ohlcv_1h WHERE symbol='BTC' AND ts='2024-01-15T00:00:00' LIMIT 1").fetchone()
        print(f"  [{label}] BTC close @ 2024-01-15T00:00: {r[0] if r else 'N/A'}")
        conn.close()
