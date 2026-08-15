import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

script = '''# -*- coding: utf-8 -*-
import urllib.request, json, sqlite3, time
from datetime import datetime, timezone

DB_PATH = '/opt/xnlh/data/semiconductor_5m_data.db'
conn = sqlite3.connect(DB_PATH)

for instId in ['SPCX-USDT-SWAP', 'SPCX-USDT']:
    print("Testing OKX " + instId + "...")
    url = 'https://www.okx.com/api/v5/market/candles?instId=' + instId + '&bar=5m&limit=100'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            candles = data.get('data', [])
            print("  Result for " + instId + ": " + str(len(candles)) + " candles")
            if candles:
                all_rows = []
                after = None
                for p in range(50):
                    p_url = 'https://www.okx.com/api/v5/market/candles?instId=' + instId + '&bar=5m&limit=100'
                    if after:
                        p_url += '&after=' + str(after)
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
                
                conn.executemany('INSERT OR REPLACE INTO ohlcv_5m VALUES (?,?,?,?,?,?,?)', all_rows)
                conn.commit()
                print("  Successfully inserted " + str(len(all_rows)) + " 5m bars for SPCX!")
                break
    except Exception as e:
        print("  Error for " + instId + ": " + str(e))

cur = conn.cursor()
cur.execute("SELECT symbol, count(*), min(ts), max(ts) FROM ohlcv_5m GROUP BY symbol")
for r in cur.fetchall():
    print(r)
conn.close()
'''

upload_res = subprocess.run([
    'ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
    f'ubuntu@{SERVER}', "cat << 'EOF' > /tmp/pull_spcx.py\n" + script + "\nEOF"
], capture_output=True, text=True)

run_res = subprocess.run([
    'ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
    f'ubuntu@{SERVER}', 'python3 /tmp/pull_spcx.py'
], capture_output=True, text=True, timeout=60)
print('STDOUT:', run_res.stdout)
print('STDERR:', run_res.stderr)

# Compress and re-download DB
subprocess.run(['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no', f'ubuntu@{SERVER}', 'gzip -f -c /opt/xnlh/data/semiconductor_5m_data.db > /opt/xnlh/data/semiconductor_5m_data.db.gz'], check=True)

local_gz = 'd:/XNLH/data/semiconductor_5m_data.db.gz'
subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no', f'ubuntu@{SERVER}:/opt/xnlh/data/semiconductor_5m_data.db.gz', local_gz], check=True)

import gzip, shutil
local_db = 'd:/XNLH/data/semiconductor_5m_data.db'
with gzip.open(local_gz, 'rb') as f_in:
    with open(local_db, 'wb') as f_out:
        shutil.copyfileobj(f_in, f_out)

if os.path.exists(local_gz):
    os.remove(local_gz)

print("Updated local DB!")
