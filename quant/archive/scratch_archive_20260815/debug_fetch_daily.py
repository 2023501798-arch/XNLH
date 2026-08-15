"""
Debug fetch_stock_daily in ashare_data_store.py
"""
import sys, os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "quant") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "quant"))

from ashare.ashare_data_store import AShareDataStore

store = AShareDataStore()
df = store.fetch_stock_daily("sz000001", datalen=100)
print("Result shape:", df.shape)
if len(df) > 0:
    print(df.head(3))
else:
    print("Empty dataframe! Testing direct request with exception...")
    import requests
    url = "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketData.getKLineData?symbol=sz000001&scale=240&ma=no&datalen=100"
    r = requests.get(url, timeout=5)
    print("Status:", r.status_code)
    print("Content preview:", r.text[:200])
