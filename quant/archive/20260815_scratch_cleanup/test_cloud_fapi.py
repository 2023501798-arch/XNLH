import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

test_script = """
import urllib.request, json
url = 'https://fapi.binance.com/fapi/v1/klines?symbol=SNDKUSDT&interval=5m&limit=5'
req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode())
    print(f'Successfully pulled 5m data from Binance! Sample count: {len(data)}, latest candle: {data[-1]}')
"""

res = subprocess.run([
    'ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
    f'ubuntu@{SERVER}', f"python3 -c \"{test_script}\""
], capture_output=True, text=True, timeout=20)
print('STDOUT:', res.stdout)
print('STDERR:', res.stderr)
