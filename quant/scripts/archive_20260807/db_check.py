import sqlite3, os

dbs = {
    'trading_log': '/opt/xnlh/data/trading_log.db',
    'alpha_os': '/opt/xnlh/data/alpha_os.db',
    'funding_binance': '/opt/xnlh/data/funding_binance.db',
}

for name, path in dbs.items():
    if not os.path.exists(path):
        continue
    size = os.path.getsize(path) / 1024 / 1024
    print(f"\n{'='*60}")
    print(f"  {name}.db  ({size:.1f} MB)")
    print(f"{'='*60}")
    
    conn = sqlite3.connect(path)
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    
    for (t,) in tables:
        try:
            count = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            # Get oldest and newest ts if ts column exists
            cols = [c[1] for c in conn.execute(f"PRAGMA table_info({t})").fetchall()]
            if 'ts' in cols:
                try:
                    min_ts = conn.execute(f"SELECT MIN(ts) FROM {t}").fetchone()[0]
                    max_ts = conn.execute(f"SELECT MAX(ts) FROM {t}").fetchone()[0]
                    print(f"  {t:<30} {count:>10,} rows  ({min_ts} -> {max_ts})")
                except:
                    print(f"  {t:<30} {count:>10,} rows")
            else:
                print(f"  {t:<30} {count:>10,} rows")
        except Exception as e:
            print(f"  {t:<30} ERROR: {e}")
    
    conn.close()

# Also check WAL files
print(f"\n{'='*60}")
print(f"  WAL/journal files:")
print(f"{'='*60}")
for name, path in dbs.items():
    for suffix in ['-wal', '-shm', '-journal']:
        p = path + suffix
        if os.path.exists(p):
            sz = os.path.getsize(p) / 1024
            print(f"  {os.path.basename(p)}: {sz:.1f} KB")
