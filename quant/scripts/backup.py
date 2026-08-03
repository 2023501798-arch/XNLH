"""
XNLH Database Backup
=====================
Daily backup of trading_log.db and alpha_os.db
Keeps last 7 days of backups.
"""
import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

BACKUP_DIR = '/opt/xnlh/data/backups'
DB_FILES = [
    '/opt/xnlh/data/trading_log.db',
    '/opt/xnlh/data/alpha_os.db',
]
KEEP_DAYS = 7


def backup():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    today = datetime.now().strftime('%Y%m%d')
    day_dir = os.path.join(BACKUP_DIR, today)
    os.makedirs(day_dir, exist_ok=True)

    for db_path in DB_FILES:
        if not os.path.exists(db_path):
            print(f'  SKIP: {db_path} not found')
            continue
        name = os.path.basename(db_path)
        dst = os.path.join(day_dir, name)
        # Use SQLite backup API for consistent snapshot
        try:
            src_conn = sqlite3.connect(db_path)
            dst_conn = sqlite3.connect(dst)
            src_conn.backup(dst_conn)
            src_conn.close()
            dst_conn.close()
            size_mb = os.path.getsize(dst) / 1024 / 1024
            print(f'  OK: {name} -> {dst} ({size_mb:.1f} MB)')
        except Exception as e:
            print(f'  FAIL: {name} - {e}')

    # Clean old backups
    try:
        backups = sorted(Path(BACKUP_DIR).iterdir())
        if len(backups) > KEEP_DAYS:
            for old in backups[:-KEEP_DAYS]:
                shutil.rmtree(old)
                print(f'  CLEANED: {old.name}')
    except Exception as e:
        print(f'  CLEANUP ERROR: {e}')

    return day_dir


if __name__ == '__main__':
    print(f'Backup started: {datetime.now()}')
    backup()
    print('Backup done.')

