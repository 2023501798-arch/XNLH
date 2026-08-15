import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

def run_remote(cmd):
    full_cmd = ['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no', f'ubuntu@{SERVER}', cmd]
    res = subprocess.run(full_cmd, capture_output=True, text=True, timeout=15)
    return res.stdout, res.stderr

print("=== 1. Check Systemd Services ===")
out, err = run_remote('systemctl is-active xnlh-real xnlh-data xnlh-dashboard')
print("Services Status:\n" + out)

print("=== 2. Check Running Python Processes ===")
out, err = run_remote('ps aux | grep python')
for line in out.splitlines():
    if 'grep' not in line:
        print(line)

print("\n=== 3. Check Database Shadow Positions & Orders ===")
out, err = run_remote('sqlite3 /opt/xnlh/data/trading_log.db "SELECT * FROM shadow_positions;"')
print("Positions:\n" + (out if out.strip() else "(Empty - No open positions)"))

out, err = run_remote('sqlite3 /opt/xnlh/data/trading_log.db "SELECT count(*) FROM orders WHERE status=\'open\';"')
print("Open Orders Count:\n" + (out if out.strip() else "0"))

print("\n=== 4. Check RegimeGate State on Cloud ===")
out, err = run_remote('sqlite3 /opt/xnlh/data/trading_log.db "SELECT symbol, state, last_check_ts FROM regime_gate_state;"')
print("RegimeGate States:\n" + (out if out.strip() else "(None)"))
