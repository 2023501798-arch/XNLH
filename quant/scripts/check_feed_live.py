import os, sys, subprocess, json

KEY = os.path.expanduser("~/.ssh/xnlh-new")
HOST = "admin@8.219.7.110"
PORT = "2222"

probe_code = """
import sqlite3, json, subprocess

res = {}
try:
    conn = sqlite3.connect("/opt/xnlh/data/alpha_os.db")
    c = conn.cursor()
    c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='feed_sync_meta'")
    has_meta = bool(c.fetchone())
    res["has_meta"] = has_meta
    if has_meta:
        c.execute("SELECT symbol, last_bar_ts, synced_at, bars_count FROM feed_sync_meta")
        res["meta"] = c.fetchall()
    
    c.execute("SELECT symbol, MAX(ts), COUNT(1) FROM ohlcv_1h GROUP BY symbol")
    res["bars"] = c.fetchall()
    conn.close()
except Exception as e:
    res["db_err"] = str(e)

try:
    conn_tr = sqlite3.connect("/opt/xnlh/data/trading_log.db")
    c_tr = conn_tr.cursor()
    c_tr.execute("SELECT MAX(ts), COUNT(1) FROM signals")
    res["signals_stat"] = c_tr.fetchone()
    c_tr.execute("SELECT ts, symbol, direction, score, confidence, reason, status FROM signals ORDER BY rowid DESC LIMIT 10")
    res["signals_latest"] = c_tr.fetchall()
    conn_tr.close()
except Exception as e:
    res["signals_err"] = str(e)

try:
    p = subprocess.run(["cat", "/etc/systemd/system/xnlh-real.service"], capture_output=True, text=True, timeout=5)
    res["unit_file"] = p.stdout
except Exception as e:
    res["unit_err"] = str(e)

try:
    p = subprocess.run(["ls", "-la", "/opt/xnlh/logs"], capture_output=True, text=True, timeout=5)
    res["logs_dir"] = p.stdout
except Exception as e:
    res["ls_err"] = str(e)

try:
    p = subprocess.run(["tail", "-n", "35", "/opt/xnlh/data/logs/trading.log"], capture_output=True, text=True, timeout=5)
    res["log_tail"] = p.stdout
except Exception as e:
    res["log_err"] = str(e)

print(json.dumps(res))
"""

p = subprocess.run(
    ["ssh", "-i", KEY, "-p", PORT, "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", HOST, "python3 -"],
    input=probe_code,
    capture_output=True,
    text=True,
    timeout=30
)

if p.returncode != 0:
    print(f"SSH Failed: {p.stderr}")
    sys.exit(p.returncode)

try:
    data = json.loads(p.stdout)
    print("=== feed_sync_meta ===")
    if data.get("has_meta"):
        for r in data.get("meta", []):
            print(f"  {r[0]}: last_bar={r[1]}, synced_at={r[2]}, count={r[3]}")
    else:
        print("  (feed_sync_meta table does not exist yet)")

    print("\n=== ohlcv_1h Latest Bars ===")
    for r in data.get("bars", []):
        print(f"  {r[0]}: max_ts={r[1]}, count={r[2]}")

    print("\n=== signals in trading_log.db ===")
    print("  signals_stat:", data.get("signals_stat"))
    for s in data.get("signals_latest", []):
        print("  latest:", s)

    print("\n=== unit_file ===")
    print(data.get("unit_file", "").strip())

    print("\n=== logs_dir ===")
    print(data.get("logs_dir", "").strip())

    print("\n=== trading.log Tail ===")
    print(data.get("log_tail", "").strip())
except Exception as e:
    print(f"Parse error: {e}, stdout: {p.stdout}")
