"""
Sync orderbook data from server SQLite to local DuckDB.
Schema maps server orderbook_collector.py (20-level aggregate + OI + FR)
to local orderbook_snapshots table.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, duckdb, subprocess, tempfile, os, time
from pathlib import Path

SERVER = 'root@43.160.193.84'
REMOTE_DB = '/opt/xnlh/data/orderbook.db'
LOCAL_DB = 'D:/XNLH/data/market_data_server.duckdb'

SCHEMA_DUCKDB = """
CREATE TABLE IF NOT EXISTS orderbook_snapshots (
    timestamp TIMESTAMP,
    symbol VARCHAR,
    last_price DOUBLE,
    bid DOUBLE,
    ask DOUBLE,
    spread DOUBLE,
    bid_wall_20 DOUBLE,
    ask_wall_20 DOUBLE,
    imbalance DOUBLE,
    buy_vol_50 DOUBLE,
    sell_vol_50 DOUBLE,
    buy_ratio DOUBLE,
    funding_rate DOUBLE,
    open_interest DOUBLE,
    open_1h DOUBLE,
    high_1h DOUBLE,
    low_1h DOUBLE,
    close_1h DOUBLE,
    vol_1h DOUBLE
)
"""

def acquire_lock():
    """Simple file lock to prevent concurrent DuckDB access."""
    lock_file = Path(LOCAL_DB + '.lock')
    if lock_file.exists():
        # Check if lock is stale (>5 minutes old)
        age = time.time() - lock_file.stat().st_mtime
        if age > 300:
            lock_file.unlink()
        else:
            print(f'DuckDB locked by another process (age={age:.0f}s). Waiting...')
            return False
    lock_file.write_text(str(os.getpid()))
    return True


def release_lock():
    lock_file = Path(LOCAL_DB + '.lock')
    if lock_file.exists():
        lock_file.unlink()


def main():
    if not acquire_lock():
        return

    try:
        _do_sync()
    finally:
        release_lock()


def _do_sync():
    # 1. Download server SQLite
    tmp = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
    tmp.close()
    print(f'Downloading {REMOTE_DB} from {SERVER}...')
    subprocess.run(['scp', f'{SERVER}:{REMOTE_DB}', tmp.name], check=True)
    size = os.path.getsize(tmp.name)
    print(f'Downloaded: {size/1024:.0f} KB')

    try:
        # 2. Read from SQLite
        src = sqlite3.connect(tmp.name)
        rows = src.execute("""
            SELECT timestamp, symbol, last_price, bid, ask, spread,
                   bid_wall_20, ask_wall_20, imbalance,
                   buy_vol_50, sell_vol_50, buy_ratio,
                   funding_rate, open_interest,
                   open_1h, high_1h, low_1h, close_1h, vol_1h
            FROM snapshots ORDER BY timestamp
        """).fetchall()
        src.close()
        print(f'Read {len(rows)} rows from server SQLite')

        if not rows:
            print('No data to sync')
            return

        # 3. Write to DuckDB (use ob_snapshots to avoid schema conflict)
        dst = duckdb.connect(LOCAL_DB)
        dst.execute(SCHEMA_DUCKDB.replace('orderbook_snapshots', 'ob_snapshots'))

        existing = dst.execute("SELECT COUNT(*) FROM ob_snapshots").fetchone()[0]
        print(f'Existing rows in DuckDB ob_snapshots: {existing}')

        # Deduplicate by timestamp + symbol
        if existing > 0:
            max_ts = dst.execute("SELECT MAX(timestamp) FROM ob_snapshots").fetchone()[0]
            new_rows = [r for r in rows if str(r[0]) > str(max_ts)]
            print(f'New rows after {max_ts}: {len(new_rows)}')
        else:
            new_rows = rows
            print(f'Inserting all {len(new_rows)} rows')

        if new_rows:
            dst.executemany("""
                INSERT INTO ob_snapshots
                (timestamp, symbol, last_price, bid, ask, spread,
                 bid_wall_20, ask_wall_20, imbalance,
                 buy_vol_50, sell_vol_50, buy_ratio,
                 funding_rate, open_interest,
                 open_1h, high_1h, low_1h, close_1h, vol_1h)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, new_rows)
            print(f'Inserted {len(new_rows)} new rows')

        # Summary
        total = dst.execute("SELECT COUNT(*) FROM ob_snapshots").fetchone()[0]
        print(f'\nTotal rows in DuckDB ob_snapshots: {total}')
        for r in dst.execute("""
            SELECT symbol, COUNT(*), MIN(timestamp), MAX(timestamp)
            FROM ob_snapshots GROUP BY symbol ORDER BY COUNT(*) DESC
        """).fetchall():
            print(f'  {r[0]}: {r[1]} rows  {r[2]} -> {r[3]}')

        # Also check old table
        old = dst.execute("SELECT COUNT(*) FROM orderbook_snapshots").fetchone()[0]
        print(f'\nOld orderbook_snapshots table: {old} rows (different schema, kept for reference)')
        dst.close()

    finally:
        os.unlink(tmp.name)
        print('\nDone.')

if __name__ == '__main__':
    main()
