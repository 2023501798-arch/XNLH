"""使用Binance API直接取消条件单"""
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

# 获取所有条件单
print('=== Fetching algo orders ===')
params = {
    'timestamp': int(time.time() * 1000),
}
query = sign(params, api_secret)
url = f'{base_url}/fapi/v1/algo/openOrders?{query}'
headers = {'X-MBX-APIKEY': api_key}
resp = requests.get(url, headers=headers)
data = resp.json()
print(f'Response: {data}')

if 'data' in data:
    for order in data['data']:
        print(f"  algoId={order.get('algoId')} symbol={order.get('symbol')} side={order.get('side')} qty={order.get('qty')} stopPrice={order.get('stopPrice')} ordType={order.get('ordType')}")

# 取消条件单
print()
print('=== Cancelling algo orders ===')
for order in data.get('data', []):
    algo_id = order.get('algoId')
    symbol = order.get('symbol')
    if algo_id and symbol:
        params = {
            'algoId': algo_id,
            'instId': symbol,
            'timestamp': int(time.time() * 1000),
        }
        query = sign(params, api_secret)
        url = f'{base_url}/fapi/v1/algo/cancel?{query}'
        resp = requests.delete(url, headers=headers)
        result = resp.json()
        print(f'  Cancel {algo_id} ({symbol}): {result}')

# 验证
print()
print('=== Verification ===')
params = {
    'timestamp': int(time.time() * 1000),
}
query = sign(params, api_secret)
url = f'{base_url}/fapi/v1/algo/openOrders?{query}'
resp = requests.get(url, headers=headers)
data = resp.json()
print(f'Algo orders remaining: {len(data.get("data", []))}')
for order in data.get('data', []):
    print(f"  algoId={order.get('algoId')} symbol={order.get('symbol')} side={order.get('side')}")
