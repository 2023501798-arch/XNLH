import subprocess
import json
import sys

HOST = 'admin@8.219.7.110'
PORT = '2222'
KEY = '/home/man_shan_ji/.ssh/xnlh-new'

def run_remote(cmd):
    full_cmd = ['ssh', '-i', KEY, '-p', PORT, '-o', 'ConnectTimeout=10', HOST, cmd]
    res = subprocess.run(full_cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return f"[ERROR: {res.stderr.strip()}]"
    return res.stdout.strip()

print("==================================================")
print("  XNLH 云端生产系统实时巡检 (Live Inspection)")
print("==================================================")

# 1. 服务状态
services = run_remote("systemctl is-active xnlh-real xnlh-dashboard xnlh-market-collector")
print("[1. Services Status]")
for line in services.splitlines():
    print("  -", line)

# 2. 进程与资源占用
ps_out = run_remote("ps -eo pid,user,%cpu,%mem,rss,cmd | grep -E 'xnlh-real|dashboard|market_collector' | grep -v grep")
print("\n[2. Process Resource Usage]")
print(ps_out)

# 3. 内存与磁盘
sys_res = run_remote("free -h && echo '---' && df -h /")
print("\n[3. System Memory & Disk]")
print(sys_res)

# 4. 心跳状态 (JSON)
hb_state = run_remote("cat /opt/xnlh/data/real_heartbeat_state.json 2>/dev/null || echo '{}'")
print("\n[4. Real Heartbeat State]")
print(hb_state)

# 5. 门禁与标的池 (SQLite)
db_info = run_remote("sqlite3 /opt/xnlh/data/trading_log.db 'SELECT key, value FROM shadow_state;' && echo '---' && sqlite3 /opt/xnlh/data/trading_log.db 'SELECT * FROM pool_symbols LIMIT 5;'")
print("\n[5. Shadow State & Pool Symbols]")
print(db_info)

# 6. 最新实盘日志
recent_log = run_remote("tail -n 6 /opt/xnlh/data/logs/trading.log")
print("\n[6. Latest Trading Engine Log (Last 6 Lines)]")
print(recent_log)

print("\n==================================================")
