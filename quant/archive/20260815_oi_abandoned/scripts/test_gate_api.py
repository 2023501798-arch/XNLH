import sys, os, json, requests
sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'
from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

user = os.environ.get('DASHBOARD_USER', '')
pwd = os.environ.get('DASHBOARD_PASS', '')
r = requests.get('http://localhost:5002/api/regime_gate', auth=(user, pwd), timeout=10)
print(f"Status: {r.status_code}")
data = r.json()
print(json.dumps(data, indent=2, ensure_ascii=False))
