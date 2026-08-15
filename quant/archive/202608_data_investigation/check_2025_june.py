#!/usr/bin/env python3
"""
Check 2025-06-01 BTC bar: is it futures or spot?
Also check the boundary between Vision-downloaded data and live-collected data.
"""
import sqlite3
import requests
import datetime

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

# Check several bars around 2025-06-01
print("=== 2025-06-01 bars in DB ===")
bars = conn.execute("""
    SELECT ts, open, high, low, close, volume 
    FROM ohlcv_1h 
    WHERE symbol='BTC' AND ts >= '2025-05-31T20:00:00' AND ts <= '2025-06-01T08:00:00'
    ORDER BY ts
""").fetchall()

for b in bars:
    print(f"  DB: {b[0]}  O={b[1]} H={b[2]} L={b[3]} C={b[4]} V={b[5]}")

# Check 2025-06-01 00:00 bar against APIs
target_ts = '2025-06-01T00:00:00'
db_bar = conn.execute("""
    SELECT ts, open, high, low, close, volume 
    FROM ohlcv_1h 
    WHERE symbol='BTC' AND ts=?
""", (target_ts,)).fetchone()

if db_bar:
    print(f"\n=== 2025-06-01 00:00 bar comparison ===")
    print(f"DB:    O={db_bar[1]} H={db_bar[2]} L={db_bar[3]} C={db_bar[4]} V={db_bar[5]}")
    
    dt = datetime.datetime(2025, 6, 1, 0, 0, 0, tzinfo=datetime.timezone.utc)
    start_ms = int(dt.timestamp() * 1000)
    
    # Futures API
    fut_url = "https://fapi.binance.com/fapi/v1/klines"
    fut_resp = requests.get(fut_url, params={"symbol": "BTCUSDT", "interval": "1h", "startTime": start_ms, "limit": 1}, timeout=10)
    if fut_resp.json():
        fh = fut_resp.json()[0]
        print(f"Fut:   O={float(fh[1])} H={float(fh[2])} L={float(fh[3])} C={float(fh[4])} V={float(fh[5])}")
        vol_diff_f = abs(db_bar[5] - float(fh[5])) / float(fh[5]) * 100
        print(f"  Volume diff (futures): {vol_diff_f:.1f}%")
    
    # Spot API
    spot_url = "https://api.binance.com/api/v3/klines"
    spot_resp = requests.get(spot_url, params={"symbol": "BTCUSDT", "interval": "1h", "startTime": start_ms, "limit": 1}, timeout=10)
    if spot_resp.json():
        sh = spot_resp.json()[0]
        print(f"Spot:  O={float(sh[1])} H={float(sh[2])} L={float(sh[3])} C={float(sh[4])} V={float(sh[5])}")
        vol_diff_s = abs(db_bar[5] - float(sh[5])) / float(sh[5]) * 100
        print(f"  Volume diff (spot): {vol_diff_s:.1f}%")

# Also check 2025-12-01 (after Vision download cutoff)
print(f"\n=== 2025-12-01 00:00 bar comparison ===")
target_ts2 = '2025-12-01T00:00:00'
db_bar2 = conn.execute("""
    SELECT ts, open, high, low, close, volume 
    FROM ohlcv_1h 
    WHERE symbol='BTC' AND ts=?
""", (target_ts2,)).fetchone()

if db_bar2:
    print(f"DB:    O={db_bar2[1]} H={db_bar2[2]} L={db_bar2[3]} C={db_bar2[4]} V={db_bar2[5]}")
    
    dt2 = datetime.datetime(2025, 12, 1, 0, 0, 0, tzinfo=datetime.timezone.utc)
    start_ms2 = int(dt2.timestamp() * 1000)
    
    fut_resp2 = requests.get(fut_url, params={"symbol": "BTCUSDT", "interval": "1h", "startTime": start_ms2, "limit": 1}, timeout=10)
    if fut_resp2.json():
        fh2 = fut_resp2.json()[0]
        print(f"Fut:   O={float(fh2[1])} H={float(fh2[2])} L={float(fh2[3])} C={float(fh2[4])} V={float(fh2[5])}")
        vol_diff_f2 = abs(db_bar2[5] - float(fh2[5])) / float(fh2[5]) * 100
        print(f"  Volume diff (futures): {vol_diff_f2:.1f}%")
    
    spot_resp2 = requests.get(spot_url, params={"symbol": "BTCUSDT", "interval": "1h", "startTime": start_ms2, "limit": 1}, timeout=10)
    if spot_resp2.json():
        sh2 = spot_resp2.json()[0]
        print(f"Spot:  O={float(sh2[1])} H={float(sh2[2])} L={float(sh2[3])} C={float(sh2[4])} V={float(sh2[5])}")
        vol_diff_s2 = abs(db_bar2[5] - float(sh2[5])) / float(sh2[5]) * 100
        print(f"  Volume diff (spot): {vol_diff_s2:.1f}%")

# Check the transition point: when did Vision download stop and live data begin?
print(f"\n=== Data source boundary check ===")
# Vision download script used END_DATE = date(2025, 6, 1) for futures klines
# So Vision data goes up to 2025-05-31
# Live data (from CCXT/fapi) starts from 2025-06-01 onwards
# Let's check both sides

for check_ts in ['2025-05-31T12:00:00', '2025-06-01T00:00:00', '2025-06-01T12:00:00']:
    db_row = conn.execute("""
        SELECT ts, open, high, low, close, volume 
        FROM ohlcv_1h 
        WHERE symbol='BTC' AND ts=?
    """, (check_ts,)).fetchone()
    
    if not db_row:
        print(f"  {check_ts}: NOT IN DB")
        continue
    
    dt_c = datetime.datetime.fromisoformat(check_ts.replace('T',' ')).replace(tzinfo=datetime.timezone.utc)
    ms = int(dt_c.timestamp() * 1000)
    
    fut_r = requests.get(fut_url, params={"symbol": "BTCUSDT", "interval": "1h", "startTime": ms, "limit": 1}, timeout=10)
    spot_r = requests.get(spot_url, params={"symbol": "BTCUSDT", "interval": "1h", "startTime": ms, "limit": 1}, timeout=10)
    
    fut_match = "MATCH" if fut_r.json() and abs(db_row[5] - float(fut_r.json()[0][5]))/float(fut_r.json()[0][5]) < 0.01 else "NO"
    spot_match = "MATCH" if spot_r.json() and abs(db_row[5] - float(spot_r.json()[0][5]))/float(spot_r.json()[0][5]) < 0.01 else "NO"
    
    print(f"  {check_ts}: DB_V={db_row[5]:.2f}  Fut_V={float(fut_r.json()[0][5]):.2f} [{fut_match}]  Spot_V={float(spot_r.json()[0][5]):.2f} [{spot_match}]")

conn.close()
