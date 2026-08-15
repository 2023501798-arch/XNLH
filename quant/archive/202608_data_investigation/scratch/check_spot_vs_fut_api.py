import sqlite3
import pandas as pd
import requests
import datetime

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')

test_dates = [
    '2022-06-01T00:00:00',
    '2023-06-01T00:00:00',
    '2024-06-01T00:00:00',
    '2025-05-01T00:00:00',
    '2025-07-01T00:00:00',
]

proxies = {"http": "http://127.0.0.1:7890", "https": "http://127.0.0.1:7890"}

print("=" * 85)
print("  Comparing DB K-lines vs Binance Live Futures API & Spot API")
print("=" * 85)

for ts_str in test_dates:
    dt = datetime.datetime.fromisoformat(ts_str).replace(tzinfo=datetime.timezone.utc)
    ms = int(dt.timestamp() * 1000)
    
    # DB row
    r = conn.execute("SELECT open, high, low, close, volume FROM ohlcv_1h WHERE symbol='BTC' AND ts=?", (ts_str,)).fetchone()
    if not r:
        print(f"{ts_str}: NOT IN DB")
        continue
    db_o, db_h, db_l, db_c, db_v = r
    
    # Futures API
    fut_url = "https://fapi.binance.com/fapi/v1/klines"
    try:
        fut_res = requests.get(fut_url, params={"symbol": "BTCUSDT", "interval": "1h", "startTime": ms, "limit": 1}, proxies=proxies, timeout=10).json()
        if isinstance(fut_res, list) and len(fut_res) > 0:
            f_c = float(fut_res[0][4])
            f_v = float(fut_res[0][5])
        else:
            f_c, f_v = None, None
            print(f"Fut error: {fut_res}")
    except Exception as e:
        f_c, f_v = None, None
        print(f"Fut req error: {e}")
    
    # Spot API
    spot_url = "https://api.binance.com/api/v3/klines"
    try:
        spot_res = requests.get(spot_url, params={"symbol": "BTCUSDT", "interval": "1h", "startTime": ms, "limit": 1}, proxies=proxies, timeout=10).json()
        if isinstance(spot_res, list) and len(spot_res) > 0:
            s_c = float(spot_res[0][4])
            s_v = float(spot_res[0][5])
        else:
            s_c, s_v = None, None
            print(f"Spot error: {spot_res}")
    except Exception as e:
        s_c, s_v = None, None
        print(f"Spot req error: {e}")
    
    print(f"\n[{ts_str}]")
    print(f"  DB:      Close={db_c:,.2f}  Vol={db_v:,.2f}")
    if f_c:
        print(f"  Futures: Close={f_c:,.2f}  Vol={f_v:,.2f}  (Price diff: {abs(db_c-f_c):.2f}, Vol diff: {abs(db_v-f_v)/f_v*100:.1f}%)")
    if s_c:
        print(f"  Spot:    Close={s_c:,.2f}  Vol={s_v:,.2f}  (Price diff: {abs(db_c-s_c):.2f}, Vol diff: {abs(db_v-s_v)/s_v*100:.1f}%)")

conn.close()
