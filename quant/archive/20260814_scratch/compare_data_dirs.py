"""
Compare D:/XNLH/data and D:/XNLH/quant/data
==========================================
Deep comparison of:
1. File lists and sizes
2. Database tables, row counts, latest timestamps
3. Code configuration pointers (DATA_ROOT, XNLH_DATA_DIR)
"""
import os, sys, sqlite3
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

def inspect_db(path):
    if not os.path.exists(path): return None
    sz = os.path.getsize(path) / (1024*1024)
    info = {'size_mb': sz, 'tables': {}}
    conn = sqlite3.connect(path)
    tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    for tbl in tables:
        try:
            cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            # Check if there is a 'ts' column
            cols = [c[1] for c in conn.execute(f"PRAGMA table_info({tbl})").fetchall()]
            ts_info = ""
            if 'ts' in cols:
                min_ts, max_ts = conn.execute(f"SELECT MIN(ts), MAX(ts) FROM {tbl}").fetchone()
                ts_info = f" (ts: {min_ts} ~ {max_ts})"
            elif 'timestamp' in cols:
                min_ts, max_ts = conn.execute(f"SELECT MIN(timestamp), MAX(timestamp) FROM {tbl}").fetchone()
                ts_info = f" (ts: {min_ts} ~ {max_ts})"
            info['tables'][tbl] = f"{cnt:,d} rows{ts_info}"
        except Exception as e:
            info['tables'][tbl] = f"Error: {e}"
    conn.close()
    return info

print("=" * 90)
print("  【D:/XNLH/data  VS  D:/XNLH/quant/data 深度全面对比】")
print("=" * 90)

print("\n--- 1. D:/XNLH/data (根级标准数据目录) ---")
for f in sorted(os.listdir('d:/XNLH/data')):
    p = os.path.join('d:/XNLH/data', f)
    if os.path.isfile(p):
        sz = os.path.getsize(p)
        if f.endswith('.db'):
            res = inspect_db(p)
            print(f"  • [DB] {f:<28} 大小: {res['size_mb']:.2f} MB")
            for t, c in res['tables'].items():
                print(f"      - 表 {t:<22}: {c}")
        else:
            print(f"  • [FILE] {f:<26} 大小: {sz/1024:.1f} KB")
    else:
        sub_items = os.listdir(p)
        print(f"  • [DIR]  {f:<26} 包含: {len(sub_items)} 个子项")

print("\n--- 2. D:/XNLH/quant/data (代码包内历史残留目录) ---")
for f in sorted(os.listdir('d:/XNLH/quant/data')):
    p = os.path.join('d:/XNLH/quant/data', f)
    if os.path.isfile(p):
        sz = os.path.getsize(p)
        if f.endswith('.db'):
            res = inspect_db(p)
            print(f"  • [DB] {f:<28} 大小: {res['size_mb']:.2f} MB")
            for t, c in res['tables'].items():
                print(f"      - 表 {t:<22}: {c}")
        else:
            print(f"  • [FILE] {f:<26} 大小: {sz/1024:.1f} KB")
    else:
        sub_items = os.listdir(p)
        print(f"  • [DIR]  {f:<26} 包含: {len(sub_items)} 个子项")

print("\n" + "=" * 90)
