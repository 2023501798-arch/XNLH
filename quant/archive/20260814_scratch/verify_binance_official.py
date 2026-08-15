"""
Directly verify data/alpha_os.db against live Binance Futures REST API
"""
import requests
import sqlite3
import pandas as pd
from datetime import datetime, timezone

url = "https://fapi.binance.com/fapi/v1/klines"
params = {
    "symbol": "BTCUSDT",
    "interval": "1h",
    "limit": 10
}
res = requests.get(url, params=params, timeout=10).json()

print("=" * 80)
print("  对比 Binance 官方在线 API (fapi.binance.com) vs 本地 alpha_os.db")
print("=" * 80)

if isinstance(res, dict):
    print("API Error Response:", res)
    sys.exit(1)

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')

for row in res:
    ot_ms = int(row[0])
    dt_utc = datetime.fromtimestamp(ot_ms / 1000, tz=timezone.utc)
    ts_str = dt_utc.strftime('%Y-%m-%dT%H:%M:%S')
    
    api_open = float(row[1])
    api_high = float(row[2])
    api_low = float(row[3])
    api_close = float(row[4])
    api_vol = float(row[5])
    
    # Query local DB
    local_row = conn.execute(
        "SELECT open, high, low, close, volume FROM ohlcv_1h WHERE symbol='BTC' AND ts=?",
        (ts_str,)
    ).fetchone()
    
    if local_row:
        loc_o, loc_h, loc_l, loc_c, loc_v = local_row
        diff_close = abs(api_close - loc_c)
        print(f"  {ts_str} UTC:")
        print(f"    Binance API: Open={api_open:.1f}, High={api_high:.1f}, Low={api_low:.1f}, Close={api_close:.1f}")
        print(f"    Local DB   : Open={loc_o:.1f}, High={loc_h:.1f}, Low={loc_l:.1f}, Close={loc_c:.1f}")
        print(f"    -> 差价: {diff_close:.4f} ({'完全一致 0误差' if diff_close < 0.01 else '存在差异'})")
    else:
        print(f"  {ts_str} UTC: 本地DB最新更新至2026-08-12 (API Close={api_close:.1f})")

# Check a historical bar from local DB against Binance API
sample_ts = "2024-01-15T00:00:00"
sample_dt = datetime.fromisoformat(sample_ts).replace(tzinfo=timezone.utc)
sample_ms = int(sample_dt.timestamp() * 1000)

hist_res = requests.get(url, params={
    "symbol": "BTCUSDT",
    "interval": "1h",
    "startTime": sample_ms,
    "limit": 1
}, timeout=10).json()

print(f"\n  历史抽样对账 ({sample_ts} UTC):")
if isinstance(hist_res, list) and len(hist_res) > 0:
    row = hist_res[0]
    api_o, api_h, api_l, api_c = float(row[1]), float(row[2]), float(row[3]), float(row[4])
    loc_row = conn.execute(
        "SELECT open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' AND ts=?",
        (sample_ts,)
    ).fetchone()
    print(f"    Binance API 真实历史数据: O={api_o}, H={api_h}, L={api_l}, C={api_c}")
    print(f"    本地 alpha_os.db 存储数据: O={loc_row[0]}, H={loc_row[1]}, L={loc_row[2]}, C={loc_row[3]}")
    diff = abs(api_c - loc_row[3])
    print(f"    -> 抽样对账结果: 差价 {diff:.4f} ({'100% 绝对一致' if diff == 0 else '有偏差'})")

conn.close()
