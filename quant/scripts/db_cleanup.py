"""
数据库清理脚本 — 压缩 trading_log.db 和 alpha_os.db
1. trading_log.db: equity 表保留最近1000条, event_log 保留最近1000条, VACUUM
2. alpha_os.db: 删除冗余 ohlcv_binance 表, 删除2025-06-01前旧数据, VACUUM
3. checkpoint WAL
"""
import sqlite3
import os
import time

def vacuum_db(path, name):
    print(f"\n  VACUUM {name}...")
    conn = sqlite3.connect(path)
    before = os.path.getsize(path) / 1024 / 1024
    print(f"    Before: {before:.1f} MB")
    conn.execute("VACUUM")
    conn.close()
    after = os.path.getsize(path) / 1024 / 1024
    print(f"    After:  {after:.1f} MB  (saved {before-after:.1f} MB)")

# ===== 1. trading_log.db =====
print("=" * 60)
print("  Cleaning trading_log.db")
print("=" * 60)

path = '/opt/xnlh/data/trading_log.db'
conn = sqlite3.connect(path)

# Check equity table size
eq_count = conn.execute("SELECT COUNT(*) FROM equity").fetchone()[0]
print(f"\n  equity: {eq_count} rows")
if eq_count > 1000:
    # Delete all but last 1000
    conn.execute("DELETE FROM equity WHERE rowid NOT IN (SELECT rowid FROM equity ORDER BY rowid DESC LIMIT 1000)")
    deleted = eq_count - 1000
    print(f"  Deleted {deleted} old equity rows (kept 1000)")

# Check event_log
ev_count = conn.execute("SELECT COUNT(*) FROM event_log").fetchone()[0]
print(f"  event_log: {ev_count} rows")
if ev_count > 1000:
    conn.execute("DELETE FROM event_log WHERE rowid NOT IN (SELECT rowid FROM event_log ORDER BY rowid DESC LIMIT 1000)")
    deleted = ev_count - 1000
    print(f"  Deleted {deleted} old event_log rows (kept 1000)")

# Check data_snapshots
ds_count = conn.execute("SELECT COUNT(*) FROM data_snapshots").fetchone()[0]
print(f"  data_snapshots: {ds_count} rows")
if ds_count > 50:
    conn.execute("DELETE FROM data_snapshots WHERE rowid NOT IN (SELECT rowid FROM data_snapshots ORDER BY rowid DESC LIMIT 50)")
    print(f"  Deleted {ds_count - 50} old data_snapshots rows")

conn.commit()
conn.close()

vacuum_db(path, 'trading_log.db')

# ===== 2. alpha_os.db =====
print(f"\n{'='*60}")
print("  Cleaning alpha_os.db")
print("=" * 60)

path = '/opt/xnlh/data/alpha_os.db'
conn = sqlite3.connect(path)

# Drop redundant ohlcv_binance table (data is in ohlcv_1h)
tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
if 'ohlcv_binance' in tables:
    count = conn.execute("SELECT COUNT(*) FROM ohlcv_binance").fetchone()[0]
    print(f"\n  Dropping ohlcv_binance ({count} rows) - duplicate of ohlcv_1h")
    conn.execute("DROP TABLE ohlcv_binance")

# Delete old OHLCV data (before 2025-06-01)
old_ohlcv = conn.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE ts < '2025-06-01'").fetchone()[0]
print(f"  Old ohlcv_1h (before 2025-06-01): {old_ohlcv} rows")
if old_ohlcv > 0:
    conn.execute("DELETE FROM ohlcv_1h WHERE ts < '2025-06-01'")
    print(f"  Deleted {old_ohlcv} old ohlcv_1h rows")

# Delete old OI data (before 2025-06-01)
old_oi = conn.execute("SELECT COUNT(*) FROM open_interest WHERE ts < '2025-06-01'").fetchone()[0]
print(f"  Old open_interest (before 2025-06-01): {old_oi} rows")
if old_oi > 0:
    conn.execute("DELETE FROM open_interest WHERE ts < '2025-06-01'")
    print(f"  Deleted {old_oi} old open_interest rows")

# Delete old funding rate (before 2025-06-01)
old_fr = conn.execute("SELECT COUNT(*) FROM funding_rate WHERE ts < '2025-06-01'").fetchone()[0]
print(f"  Old funding_rate (before 2025-06-01): {old_fr} rows")
if old_fr > 0:
    conn.execute("DELETE FROM funding_rate WHERE ts < '2025-06-01'")
    print(f"  Deleted {old_fr} old funding_rate rows")

conn.commit()
conn.close()

vacuum_db(path, 'alpha_os.db')

# ===== 3. Remove old/unused database files =====
print(f"\n{'='*60}")
print("  Removing unused database and data files")
print("=" * 60)

old_files = [
    '/opt/xnlh/data/alpha_os.db.bak_zec_fix_20260803_205522',  # 43MB backup
    '/opt/xnlh/data/all_3_july.db',          # 232KB old july data
    '/opt/xnlh/data/full_july_data.db',       # 148KB old july data
    '/opt/xnlh/data/clean_data.db',           # 0 bytes empty
    '/opt/xnlh/data/ohlcv_binance.db',        # 0 bytes empty
    '/opt/xnlh/data/trading.db',              # 0 bytes empty
    '/opt/xnlh/data/trading_log_shadow_bak.db',  # 336KB old shadow backup
    '/opt/xnlh/data/funding_long.db',         # 112KB old funding data
    '/opt/xnlh/data/binance_ohlcv.csv',       # 4.8MB old CSV
    '/opt/xnlh/data/real.log',                # 338KB old log
    '/opt/xnlh/data/ic_monitor.log',          # 334B old log
]

for f in old_files:
    if os.path.exists(f):
        sz = os.path.getsize(f) / 1024
        print(f"  Removing: {os.path.basename(f)} ({sz:.0f} KB)")
        os.remove(f)
    else:
        print(f"  Already gone: {os.path.basename(f)}")

# ===== 4. Final sizes =====
print(f"\n{'='*60}")
print("  Final database sizes")
print("=" * 60)

for db_name in ['trading_log.db', 'alpha_os.db', 'funding_binance.db']:
    p = f'/opt/xnlh/data/{db_name}'
    if os.path.exists(p):
        sz = os.path.getsize(p) / 1024 / 1024
        conn = sqlite3.connect(p)
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        total_rows = 0
        for (t,) in tables:
            try:
                c = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                total_rows += c
            except:
                pass
        conn.close()
        print(f"  {db_name}: {sz:.1f} MB, {len(tables)} tables, {total_rows:,} rows")

print("\n  Done!")
