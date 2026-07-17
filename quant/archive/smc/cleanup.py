"""清理残留文件"""
import shutil
from pathlib import Path

quant = Path(r'D:\XNLH\quant')
archive = quant / 'archive_smc'

for name in ['start_dashboard.bat', 'do_archive.py', 'cleanup.py']:
    f = quant / name
    if f.exists():
        shutil.move(str(f), str(archive / name))
        print(f"  -> {name}")

print("清理完成")
