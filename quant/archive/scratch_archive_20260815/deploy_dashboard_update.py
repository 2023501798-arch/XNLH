"""
Deploy updated Dashboard and MiMo Engine to Cloud Server
"""
import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

FILES_TO_SYNC = [
    ('d:/XNLH/quant/dashboard/app.py', '/opt/xnlh/dashboard/app.py'),
    ('d:/XNLH/quant/dashboard/templates/terminal_v5.html', '/opt/xnlh/dashboard/templates/terminal_v5.html'),
    ('d:/XNLH/quant/trading/mimo_engine.py', '/opt/xnlh/trading/mimo_engine.py'),
    ('d:/XNLH/.env', '/opt/xnlh/.env'),
    ('d:/XNLH/data/semiconductor_data.db', '/opt/xnlh/data/semiconductor_data.db'),
]

print("1. Uploading updated files to cloud server...")
for local_f, remote_f in FILES_TO_SYNC:
    if os.path.exists(local_f):
        print(f"  Uploading {local_f} -> {remote_f}...")
        subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no', local_f, f'ubuntu@{SERVER}:{remote_f}'], check=True)

print("\n2. Restarting xnlh-dashboard on cloud...")
subprocess.run(['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no', f'ubuntu@{SERVER}', 'sudo systemctl restart xnlh-dashboard'], check=True)

print("3. Checking xnlh-dashboard status...")
res = subprocess.run(['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no', f'ubuntu@{SERVER}', 'systemctl is-active xnlh-dashboard'], capture_output=True, text=True)
print("Dashboard Status:", res.stdout.strip())

print("4. Testing /api/llm/market_radar endpoint on remote...")
test_cmd = "curl -s -u admin:dongerssxx. http://127.0.0.1:5002/api/llm/market_radar"
res_api = subprocess.run(['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no', f'ubuntu@{SERVER}', test_cmd], capture_output=True, text=True)
print("Market Radar Response:\n", res_api.stdout[:300], "...")
