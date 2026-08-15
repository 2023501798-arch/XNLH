"""
Check exact traceback inside fetch_stock_daily.
"""
import sys, os, traceback
import requests
import pandas as pd

url = "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketData.getKLineData?symbol=sz000001&scale=240&ma=no&datalen=100"
resp = requests.get(url, timeout=6)
data = resp.json()
print("Data type:", type(data), "Length:", len(data))

df = pd.DataFrame(data)
print("DF columns:", df.columns)
try:
    df = df.rename(columns={'day': 'date'})
    df['symbol'] = 'sz000001'
    df['date'] = pd.to_datetime(df['date']).dt.date
    for col in ['open', 'high', 'low', 'close', 'volume']:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    df['amount'] = df['close'] * df['volume'] * 100
    df['outstanding_share'] = 1.0
    v_mean = df['volume'].rolling(20).mean()
    df['turnover'] = (df['volume'] / (v_mean + 1e-5)).fillna(1.0)

    cols = ['symbol', 'date', 'open', 'high', 'low', 'close', 'volume', 'amount', 'outstanding_share', 'turnover']
    res = df[cols]
    print("Success! Processed shape:", res.shape)
except Exception as e:
    traceback.print_exc()
