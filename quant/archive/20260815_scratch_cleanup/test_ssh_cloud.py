import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

cmd = "python3 -c \"import ccxt; ex=ccxt.binance({'options':{'defaultType':'future'}}); print('Connected! Sample SNDK 5m:', ex.fetch_ohlcv('SNDK/USDT:USDT', timeframe='5m', limit=2))\""

res = subprocess.run([
    'ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
    f'ubuntu@{SERVER}', cmd
], capture_output=True, text=True, timeout=20)
print('STDOUT:', res.stdout)
print('STDERR:', res.stderr)
