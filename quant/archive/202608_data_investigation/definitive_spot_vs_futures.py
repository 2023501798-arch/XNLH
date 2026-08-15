#!/usr/bin/env python3
"""
Definitive check: are DB 1H bars spot or futures?
Compare DB volume vs live Futures API volume vs live Spot API volume
for the SAME 1H bar.
"""
import sqlite3
import requests
import datetime

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

# Get the last completed 1H bar from DB
# (not the current forming one)
db_row = conn.execute("""
    SELECT ts, open, high, low, close, volume 
    FROM ohlcv_1h 
    WHERE symbol='BTC' 
    ORDER BY ts DESC 
    LIMIT 1
""").fetchone()

db_ts, db_o, db_h, db_l, db_c, db_v = db_row
print(f"DB last bar: {db_ts}")
print(f"  O={db_o} H={db_h} L={db_l} C={db_c} V={db_v}")

# Parse timestamp
dt = datetime.datetime.fromisoformat(db_ts.replace('T',' '))
start_ms = int(dt.timestamp() * 1000)

# Fetch the SAME bar from Futures API
print(f"\nFetching same bar from APIs (start={start_ms})...")

# Futures
fut_url = "https://fapi.binance.com/fapi/v1/klines"
fut_params = {"symbol": "BTCUSDT", "interval": "1h", "startTime": start_ms, "limit": 1}
fut_resp = requests.get(fut_url, params=fut_params, timeout=10)
fut_data = fut_resp.json()
if fut_data:
    f_o, f_h, f_l, f_c, f_v = float(fut_data[0][1]), float(fut_data[0][2]), float(fut_data[0][3]), float(fut_data[0][4]), float(fut_data[0][5])
    print(f"Futures: O={f_o} H={f_h} L={f_l} C={f_c} V={f_v}")
else:
    print("Futures: no data")
    f_v = None

# Spot
spot_url = "https://api.binance.com/api/v3/klines"
spot_params = {"symbol": "BTCUSDT", "interval": "1h", "startTime": start_ms, "limit": 1}
spot_resp = requests.get(spot_url, params=spot_params, timeout=10)
spot_data = spot_resp.json()
if spot_data:
    s_o, s_h, s_l, s_c, s_v = float(spot_data[0][1]), float(spot_data[0][2]), float(spot_data[0][3]), float(spot_data[0][4]), float(spot_data[0][5])
    print(f"Spot:    O={s_o} H={s_h} L={s_l} C={s_c} V={s_v}")
else:
    print("Spot: no data")
    s_v = None

# Compare
print(f"\n=== VERDICT ===")
print(f"DB volume:       {db_v:,.2f}")
if f_v is not None:
    print(f"Futures volume:  {f_v:,.2f}  (diff from DB: {abs(db_v - f_v)/f_v*100:.1f}%)")
if s_v is not None:
    print(f"Spot volume:     {s_v:,.2f}  (diff from DB: {abs(db_v - s_v)/s_v*100:.1f}%)")

if f_v is not None and abs(db_v - f_v)/f_v < 0.05:
    print("\n>>> DB matches FUTURES data <<<")
elif s_v is not None and abs(db_v - s_v)/s_v < 0.05:
    print("\n>>> DB matches SPOT data <<<")
else:
    print(f"\n>>> DB matches NEITHER (futures diff={abs(db_v-f_v)/f_v*100:.1f}% spot diff={abs(db_v-s_v)/s_v*100:.1f}%) <<<")

# Also check a historical bar (2021-06-01 00:00)
print(f"\n=== Historical bar check: 2021-06-01 00:00 ===")
hist_ts = '2021-06-01T00:00:00'
hist_row = conn.execute("""
    SELECT ts, open, high, low, close, volume 
    FROM ohlcv_1h 
    WHERE symbol='BTC' AND ts=? 
""", (hist_ts,)).fetchone()

if hist_row:
    print(f"DB: O={hist_row[1]} H={hist_row[2]} L={hist_row[3]} C={hist_row[4]} V={hist_row[5]}")
    
    # Check futures historical
    hist_dt = datetime.datetime(2021, 6, 1, 0, 0, 0, tzinfo=datetime.timezone.utc)
    hist_ms = int(hist_dt.timestamp() * 1000)
    
    fut_hist = requests.get(fut_url, params={"symbol": "BTCUSDT", "interval": "1h", "startTime": hist_ms, "limit": 1}, timeout=10)
    if fut_hist.json():
        fh = fut_hist.json()[0]
        print(f"Futures: O={float(fh[1])} H={float(fh[2])} L={float(fh[3])} C={float(fh[4])} V={float(fh[5])}")
        print(f"  Volume diff: {abs(hist_row[5] - float(fh[5]))/float(fh[5])*100:.1f}%")
    
    spot_hist = requests.get(spot_url, params={"symbol": "BTCUSDT", "interval": "1h", "startTime": hist_ms, "limit": 1}, timeout=10)
    if spot_hist.json():
        sh = spot_hist.json()[0]
        print(f"Spot: O={float(sh[1])} H={float(sh[2])} L={float(sh[3])} C={float(sh[4])} V={float(sh[5])}")
        print(f"  Volume diff: {abs(hist_row[5] - float(sh[5]))/float(sh[5])*100:.1f}%")

conn.close()
