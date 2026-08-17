import os
import sys
import glob
import sqlite3

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

print("=" * 60)
print("XNLH QUANT SYSTEM - FULL PROJECT SCAN")
print("=" * 60)

# 1. Directory Structure Scan
print("\n[1] DIRECTORY STRUCTURE & MODULES:")
for root, dirs, files in os.walk("d:/XNLH"):
    if any(p in root for p in [".venv", ".git", ".pytest_cache", "__pycache__", "archive", "archive_20260816", "archive_llm"]):
        continue
    rel_path = os.path.relpath(root, "d:/XNLH")
    py_files = [f for f in files if f.endswith(".py")]
    md_files = [f for f in files if f.endswith(".md")]
    db_files = [f for f in files if f.endswith(".db")]
    if py_files or md_files or db_files:
        print(f"  DIR: {rel_path:35s} | Py: {len(py_files):2d} | MD: {len(md_files):2d} | DB: {len(db_files):2d}")

# 2. Database Scan & Timestamp UTC Audit
print("\n[2] DATABASE STATUS & UTC TIMESTAMP AUDIT:")
db_files = glob.glob("d:/XNLH/data/*.db")
for db_path in sorted(db_files):
    db_name = os.path.basename(db_path)
    size_mb = os.path.getsize(db_path) / (1024 * 1024)
    print(f"\n  DB: {db_name} ({size_mb:.2f} MB)")
    try:
        conn = sqlite3.connect(db_path)
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        for t in tables:
            cnt = conn.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
            cols = [c[1] for c in conn.execute(f'PRAGMA table_info("{t}")').fetchall()]
            ts_cols = [c for c in cols if 'time' in c.lower() or 'ts' in c.lower() or 'date' in c.lower()]
            
            utc_violation = 0
            if ts_cols and cnt > 0:
                sample_col = ts_cols[0]
                sample_rows = conn.execute(f'SELECT "{sample_col}" FROM "{t}" ORDER BY rowid DESC LIMIT 5').fetchall()
                sample_val = sample_rows[0][0] if sample_rows else None
                viol = conn.execute(f'SELECT count(*) FROM "{t}" WHERE "{sample_col}" LIKE "%+08:00%" OR "{sample_col}" LIKE "%北京时间%"').fetchone()[0]
                utc_violation = viol
                print(f"     - Table: {t:20s} | Rows: {cnt:7d} | Latest {sample_col}: {str(sample_val)[:25]} | UTC Violations: {utc_violation}")
            else:
                print(f"     - Table: {t:20s} | Rows: {cnt:7d}")
        conn.close()
    except Exception as e:
        print(f"     [ERROR] reading {db_name}: {e}")

# 3. Strategy Configuration & Lock Audit
print("\n[3] CORE ENTRY POINTS & LOCK AUDIT:")
entry_points = [
    "quant/run_real.py",
    "quant/run_dual_shadow.py",
    "quant/trading/engine.py",
    "quant/dashboard/app.py"
]
for ep in entry_points:
    path = os.path.join("d:/XNLH", ep)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        has_lock = ("fcntl" in content or "msvcrt" in content or "lock" in content)
        print(f"  SCRIPT: {ep:30s} | Size: {len(content):6d} chars | Process Lock: {'YES' if has_lock else 'NO'}")

# 4. Signal Builder Uniformity Audit
print("\n[4] SIGNAL CODE UNIFORMITY (Backtest vs Live):")
sig_file = "d:/XNLH/quant/trading/signal_builder.py"
if os.path.exists(sig_file):
    with open(sig_file, "r", encoding="utf-8") as f:
        sig_code = f.read()
    has_dual_mode = "def build_dual_mode_opening_signal" in sig_code
    print(f"  quant/trading/signal_builder.py: build_dual_mode_opening_signal -> {'Present' if has_dual_mode else 'Missing'}")
