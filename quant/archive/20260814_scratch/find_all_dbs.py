"""
Find all .db, .bak, .sqlite files across D:/XNLH
"""
import os
from pathlib import Path

root = Path("d:/XNLH")
db_files = []

for dirpath, dirnames, filenames in os.walk(root):
    # skip .git, .venv
    if '.git' in dirpath or '.venv' in dirpath:
        continue
    for f in filenames:
        if any(f.endswith(ext) or ext in f for ext in ['.db', '.bak', '.sqlite', '.tar', '.gz', '.zip']):
            fp = Path(dirpath) / f
            size_mb = fp.stat().st_size / (1024 * 1024)
            mtime = os.path.getmtime(fp)
            from datetime import datetime
            dt = datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M:%S')
            db_files.append((fp, size_mb, dt))

print("Found DB and Backup files:")
for fp, sz, dt in sorted(db_files, key=lambda x: str(x[0])):
    print(f"  {sz:>8.2f} MB | {dt} | {fp}")
