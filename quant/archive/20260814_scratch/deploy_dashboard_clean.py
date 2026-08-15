import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

def run_cmd(cmd):
    full_cmd = ['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no', f'ubuntu@{SERVER}', cmd]
    res = subprocess.run(full_cmd, capture_output=True, text=True, timeout=15)
    return res.stdout, res.stderr

print("1. Uploading dashboard files via SCP...")
subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no', 
                'd:/XNLH/quant/dashboard/app.py', f'ubuntu@{SERVER}:/opt/xnlh/dashboard/app.py'], check=True)
subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no', 
                'd:/XNLH/quant/dashboard/templates/terminal_v5.html', f'ubuntu@{SERVER}:/opt/xnlh/dashboard/templates/terminal_v5.html'], check=True)
subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no', 
                'd:/XNLH/quant/trading/mimo_engine.py', f'ubuntu@{SERVER}:/opt/xnlh/trading/mimo_engine.py'], check=True)
subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no', 
                'd:/XNLH/data/semiconductor_data.db', f'ubuntu@{SERVER}:/opt/xnlh/data/semiconductor_data.db'], check=True)
print("Files uploaded!")

print("2. Restarting dashboard process via pkill (systemd auto-restarts)...")
out, err = run_cmd('pkill -f "app.py"')
print("Pkill output:", out, err)

print("3. Checking if dashboard restarted...")
import time
time.sleep(2)
out, err = run_cmd('systemctl is-active xnlh-dashboard')
print("Dashboard service status:", out.strip())

print("4. Testing /api/llm/market_radar...")
out, err = run_cmd('curl -s -u admin:dongerssxx. http://127.0.0.1:5002/api/llm/market_radar')
print("Market Radar response:\n", out[:250], "...")

print("5. Testing /api/llm/guardian...")
out, err = run_cmd('curl -s -u admin:dongerssxx. http://127.0.0.1:5002/api/llm/guardian')
print("Guardian response:\n", out[:250], "...")
