"""
Fetch and Inspect SNDK, MU, SOXL Data on Cloud Server
"""
import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

def run_remote_python(code):
    full_cmd = ['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no', f'ubuntu@{SERVER}', 
                f"/opt/xnlh/.venv/bin/python -c \"{code}\""]
    res = subprocess.run(full_cmd, capture_output=True, text=True, timeout=25)
    return res.stdout, res.stderr

script = """
import ccxt, json
ex = ccxt.binance()
markets = ex.load_markets()
print('Total Spot/All Markets:', len(markets))
symbols = [s for s in markets.keys() if any(k in s for k in ['SND', 'MU', 'SOX', 'NVDA', 'TSLA', 'AAPL', 'STOCK', 'BUSD', 'USDT'])]
print('Some matching symbols:', [s for s in symbols if 'SND' in s or 'MU' in s or 'SOX' in s or 'NVDA' in s][:30])

ex_f = ccxt.binance({'options': {'defaultType': 'future'}})
markets_f = ex_f.load_markets()
print('Total Futures Markets:', len(markets_f))
symbols_f = [s for s in markets_f.keys() if any(k in s for k in ['SND', 'MU', 'SOX', 'NVDA', 'TSLA', 'AAPL'])]
print('Some futures matching symbols:', symbols_f[:30])
"""

out, err = run_remote_python(script)
print("Remote Output:\n", out)
if err:
    print("Remote Err:\n", err)
