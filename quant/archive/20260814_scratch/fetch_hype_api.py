import requests, sqlite3, time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

DB_PATH = 'D:/XNLH/data/alpha_os.db'

# Fetch HYPE 1h klines directly from Binance Futures API
url = "https://fapi.binance.com/fapi/v1/klines"
start_ts = int(datetime(2025, 5, 25, 0, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
end_ts = int(datetime.now(timezone.utc).timestamp() * 1000)

all_bars = []
curr_start = start_ts

print("Fetching HYPE 1H Futures K-lines...")
while curr_start < end_ts:
    params = {
        'symbol': 'HYPEUSDT',
        'interval': '1h',
        'startTime': curr_start,
        'limit': 1500
    }
    try:
        r = requests.get(url, params=params, timeout=10)
        if r.status_code == 200:
            data = r.json()
            if not data:
                break
            for row in data:
                ot = int(row[0])
                dt = datetime.fromtimestamp(ot / 1000, tz=timezone.utc)
                o, h, l, c, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                ts_iso = dt.strftime('%Y-%m-%dT%H:%M:%S')
                all_bars.append((ts_iso, 'HYPE', o, h, l, c, v))
            curr_start = int(data[-1][0]) + 3600000
            print(f"  Fetched up to {all_bars[-1][0]} ({len(all_bars)} bars)")
            if len(data) < 1500:
                break
        else:
            print(f"API returned status {r.status_code}: {r.text}")
            break
    except Exception as e:
        print(f"Error: {e}")
        time.sleep(1)
        break

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()
if all_bars:
    cur.executemany("INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)", all_bars)
    conn.commit()
    print(f"\nSuccessfully inserted {len(all_bars)} HYPE K-lines into {DB_PATH}")

print("\n" + "=" * 80)
print("【最终数据库资产状态】")
print("=" * 80)
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    c_k = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    c_o = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
    print(f"  {sym:<6} | 1H K线: {c_k[0]:>6,} 行 ({str(c_k[1])[:10]} -> {str(c_k[2])[:10]}) | 1H OI: {c_o[0]:>6,} 行 ({str(c_o[1])[:10]} -> {str(c_o[2])[:10]})")

conn.close()
