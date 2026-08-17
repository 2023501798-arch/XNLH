import os
import time
import hmac
import hashlib
import requests
from dotenv import load_dotenv

load_dotenv('/opt/xnlh/.env')
api_key = os.getenv('BINANCE_API_KEY')
api_secret = os.getenv('BINANCE_API_SECRET')

print(f'API Key loaded: {api_key[:6]}...')

timestamp = int(time.time() * 1000)
query_string = f'timestamp={timestamp}'
signature = hmac.new(api_secret.encode('utf-8'), query_string.encode('utf-8'), hashlib.sha256).hexdigest()

url = f'https://fapi.binance.com/fapi/v1/stock/contract?{query_string}&signature={signature}'
headers = {
    'X-MBX-APIKEY': api_key
}

print('Sending POST request to https://fapi.binance.com/fapi/v1/stock/contract...')
resp = requests.post(url, headers=headers, timeout=10)
print(f'Status: {resp.status_code}')
print(f'Response: {resp.text}')
