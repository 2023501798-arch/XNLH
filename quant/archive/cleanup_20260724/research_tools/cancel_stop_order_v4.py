"""使用Binance REST API取消条件单"""
import sys, os, time, hmac, hashlib, requests
sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'
from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

api_key = os.getenv('BINANCE_API_KEY')
api_secret = os.getenv('BINANCE_API_SECRET')

base_url = 'https://fapi.binance.com'

def sign(params, secret):
    query = '&'.join(f'{k}={v}' for k, v in params.items())
    signature = hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()
    return query + '&signature=' + signature

headers = {'X-MBX-APIKEY': api_key}

# 取消条件单
print('=== Cancelling algo order ===')
params = {
    'timestamp': str(int(time.time() * 1000)),
}
query = sign(params, api_secret)
url = f'{base_url}/fapi/v1/algo/order?{query}'
resp = requests.delete(url, headers=headers)
print(f'Response status: {resp.status_code}')
print(f'Response text: {resp.text}')

# 验证
print()
print('=== Verification ===')
params = {
    'timestamp': str(int(time.time() * 1000)),
}
query = sign(params, api_secret)
url = f'{base_url}/fapi/v1/algo/openOrders?{query}'
resp = requests.get(url, headers=headers)
print(f'Response status: {resp.status_code}')
print(f'Response text: {resp.text}')
