"""
Deep search for all database files and archives on D: drive
"""
import os
from pathlib import Path

search_roots = [
    Path("d:/XNLH"),
    Path("d:/"),
]

found = []

# Search D:/XNLH first
for root in [Path("d:/XNLH")]:
    for dirpath, dirnames, filenames in os.walk(root):
        if '.venv' in dirpath: continue
        for f in filenames:
            ext = os.path.splitext(f)[1].lower()
            if ext in ['.db', '.sqlite', '.sqlite3', '.duckdb', '.parquet', '.feather', '.csv', '.zip', '.tar', '.gz', '.bak']:
                fp = Path(dirpath) / f
                try:
                    sz_mb = fp.stat().st_size / (1024 * 1024)
                    mtime = fp.stat().st_mtime
                    from datetime import datetime
                    dt = datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M:%S')
                    found.append((fp, sz_mb, dt))
                except:
                    pass

print("=" * 80)
print(f"Total files found in d:/XNLH: {len(found)}")
print("=" * 80)
for fp, sz, dt in sorted(found, key=lambda x: -x[1]):
    if sz > 0.01:
        print(f"  {sz:>8.2f} MB | {dt} | {fp}")

