# -*- coding: utf-8 -*-
"""
Check: is data before 2025-05 (spot) spliced with data after 2025-05 (futures)?
Compare local DB vs Binance Vision spot vs Binance Vision futures
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import sqlite3, pandas as pd, numpy as np, requests, zipfile, csv
from datetime import datetime

DB = r'D:\XNLH\data\alpha_os.db'

def download_vision(symbol, date_str, market='futures'):
    """Download klines from Binance Vision."""
    if market == 'futures':
        url = f"https://data.binance.vision/data/futures/um/daily/klines/{symbol}/1h/{symbol}-1h-{date_str}.zip"
    else:
        url = f"https://data.binance.vision/data/spot/daily/klines/{symbol}/1h/{symbol}-1h-{date_str}.zip"
    r = requests.get(url, timeout=15)
    if r.status_code != 200:
        return None
    z = zipfile.ZipFile(io.BytesIO(r.content))
    content = z.read(z.namelist()[0]).decode('utf-8')
    reader = csv.reader(io.StringIO(content))
    next(reader)
    rows = {}
    for row in reader:
        # Futures: millisecond (13 digits). Spot: microsecond (16 digits)
        raw_ts = int(row[0])
        if raw_ts > 1e14:  # microsecond
            raw_ts = raw_ts // 1000
        ts = datetime.utcfromtimestamp(raw_ts / 1000).strftime('%Y-%m-%dT%H:00:00')
        rows[ts] = {
            'open': float(row[1]), 'high': float(row[2]),
            'low': float(row[3]), 'close': float(row[4]),
            'volume': float(row[5]),
        }
    return rows

conn = sqlite3.connect(DB)

# Check dates around the split point
# Before: 2025-04-15, 2025-05-01, 2025-05-15
# After:  2025-06-01, 2025-06-15, 2025-07-01
# Also check 2022 and 2023 for reference

test_dates = [
    '2022-06-15',  # old period
    '2023-06-15',  # old period
    '2024-06-15',  # old period
    '2025-01-15',  # old period
    '2025-04-15',  # before split
    '2025-05-15',  # around split
    '2025-06-15',  # after split
    '2025-07-15',  # after split
    '2026-01-15',  # recent
]

for symbol in ['ETH', 'BTC']:
    print(f"\n{'='*90}")
    print(f"  {symbol} — comparing DB vs Binance Vision (spot AND futures)")
    print(f"{'='*90}")
    
    df_db = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{symbol}' ORDER BY ts", conn)
    df_db['ts'] = pd.to_datetime(df_db['ts'], format='mixed', utc=True)
    df_db = df_db.set_index('ts')
    
    print(f"  DB rows: {len(df_db)}, range: {df_db.index[0]} -> {df_db.index[-1]}")
    
    for date_str in test_dates:
        # Get DB data for this date
        day_start = pd.Timestamp(date_str + 'T00:00:00', tz='UTC')
        day_end = pd.Timestamp(date_str + 'T23:00:00', tz='UTC')
        db_day = df_db[(df_db.index >= day_start) & (df_db.index <= day_end)]
        
        if len(db_day) == 0:
            print(f"\n  {date_str}: NOT IN DB")
            continue
        
        # Download futures and spot from Vision
        binance_sym = f"{symbol}USDT"
        fut_data = download_vision(binance_sym, date_str, 'futures')
        spot_data = download_vision(binance_sym, date_str, 'spot')
        
        print(f"\n  {date_str}: DB has {len(db_day)} bars")
        
        if fut_data is None and spot_data is None:
            print(f"    Vision: neither futures nor spot available")
            continue
        
        # Compare close prices
        fut_match = 0
        spot_match = 0
        fut_total = 0
        spot_total = 0
        samples = []
        
        for ts_str, db_row in zip([t.strftime('%Y-%m-%dT%H:00:00') for t in db_day.index], db_day.itertuples()):
            db_close = db_row.close
            db_vol = db_row.volume
            
            if fut_data and ts_str in fut_data:
                fut_total += 1
                if abs(db_close - fut_data[ts_str]['close']) < 0.01:
                    fut_match += 1
            
            if spot_data and ts_str in spot_data:
                spot_total += 1
                if abs(db_close - spot_data[ts_str]['close']) < 0.01:
                    spot_match += 1
            
            # Collect samples for the first bar
            if len(samples) < 3:
                fut_close = fut_data[ts_str]['close'] if fut_data and ts_str in fut_data else None
                spot_close = spot_data[ts_str]['close'] if spot_data and ts_str in spot_data else None
                fut_vol = fut_data[ts_str]['volume'] if fut_data and ts_str in fut_data else None
                spot_vol = spot_data[ts_str]['volume'] if spot_data and ts_str in spot_data else None
                samples.append({
                    'ts': ts_str,
                    'db_close': db_close,
                    'fut_close': fut_close,
                    'spot_close': spot_close,
                    'db_vol': db_vol,
                    'fut_vol': fut_vol,
                    'spot_vol': spot_vol,
                })
        
        fut_pct = f"{fut_match}/{fut_total} ({fut_match/fut_total*100:.0f}%)" if fut_total > 0 else "N/A"
        spot_pct = f"{spot_match}/{spot_total} ({spot_match/spot_total*100:.0f}%)" if spot_total > 0 else "N/A"
        
        print(f"    Close match vs FUTURES: {fut_pct}")
        print(f"    Close match vs SPOT:    {spot_pct}")
        
        for s in samples[:2]:
            print(f"    {s['ts']}: DB close={s['db_close']:.4f} vol={s['db_vol']:.2f} | FUT close={s['fut_close']} vol={s['fut_vol']} | SPOT close={s['spot_close']} vol={s['spot_vol']}")
            
            # Volume ratio check
            if s['fut_vol'] and s['db_vol']:
                print(f"      DB/FUT vol ratio: {s['db_vol']/s['fut_vol']:.3f}")
            if s['spot_vol'] and s['db_vol']:
                print(f"      DB/SPOT vol ratio: {s['db_vol']/s['spot_vol']:.3f}")

conn.close()
