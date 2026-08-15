import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

script = """
import urllib.request, json, sqlite3, time
from datetime import datetime, timezone

DB_PATH = '/opt/xnlh/data/semiconductor_5m_data.db'
conn = sqlite3.connect(DB_PATH)

# Try instId='SPCX-USDT-SWAP' and 'SPCX-USDT'
for instId in ['SPCX-USDT-SWAP', 'SPCX-USDT']:
    print(f"Testing OKX {instId}...")
    url = f'https://www.okx.com/api/v5/market/candles?instId={instId}&bar=5m&limit=100'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            candles = data.get('data', [])
            print(f"  Result for {instId}: {len(candles)} candles")
            if candles:
                all_rows = []
                after = None
                for p in range(50):
                    p_url = f'https://www.okx.com/api/v5/market/candles?instId={instId}&bar=5m&limit=100'
                    if after:
                        p_url += f'&after={after}'
                    req_p = urllib.request.Request(p_url, headers={'User-Agent': 'Mozilla/5.0'})
                    with urllib.request.urlopen(req_p, timeout=10) as r_p:
                        d_p = json.loads(r_p.read().decode()).get('data', [])
                    if not d_p:
                        break
                    for c in d_p:
                        ts_iso = datetime.fromtimestamp(int(c[0])/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
                        all_rows.append((ts_iso, 'SPCX', float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])))
                    after = d_p[-1][0]
                    time.sleep(0.1)
                
                # Deduplicate and insert
                conn.executemany('INSERT OR REPLACE INTO ohlcv_5m VALUES (?,?,?,?,?,?,?)', all_rows)
                conn.commit()
                print(f"  Successfully inserted {len(all_rows)} 5m bars for SPCX!")
                break
    except Exception as e:
        print(f"  Error for {instId}: {e}")

conn.close()
"""

res = subprocess.run([
    'ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
    f'ubuntu@{SERVER}', f"python3 -c \"{script}\""
], capture_output=True, text=True, timeout=60)
print('STDOUT:', res.stdout)
print('STDERR:', res.stderr)
