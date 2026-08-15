import urllib.request, json, sqlite3, pandas as pd
from datetime import datetime, timezone

# 1. Binance REST API Direct Test
url = "https://fapi.binance.com/fapi/v1/klines?symbol=ETHUSDT&interval=1h&limit=5"
req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode('utf-8'))
        print("=== BINANCE REST API (fapi.binance.com) ===")
        for bar in data:
            ot_ms = bar[0]
            dt_utc = datetime.fromtimestamp(ot_ms / 1000, tz=timezone.utc)
            print(f"Epoch ms: {ot_ms} -> UTC Time: {dt_utc.strftime('%Y-%m-%d %H:%M:%S %Z')} | Open: {bar[1]} | Close: {bar[4]}")
except Exception as e:
    print(f"API fetch failed: {e}")

# 2. Database `alpha_os.db` Inspection
print("\n=== DATABASE alpha_os.db (Latest 5 rows ETH) ===")
conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
df_alpha = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts DESC LIMIT 5", conn)
print(df_alpha.to_string())

# 3. Database `binance_vision_2021_2025.db` Inspection
print("\n=== DATABASE binance_vision_2021_2025.db (2022-01-01 sample) ===")
conn_v = sqlite3.connect('d:/XNLH/data/binance_vision_2021_2025.db')
df_v = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH' AND ts LIKE '2022-01-01%' ORDER BY ts ASC LIMIT 5", conn_v)
print(df_v.to_string())
conn.close()
conn_v.close()
