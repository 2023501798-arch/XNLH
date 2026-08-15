"""
Fetch Futures Open Interest from Binance Vision metrics bulk download.

URL: https://data.binance.vision/data/futures/um/{daily|monthly}/metrics/{SYMBOL}/{SYMBOL}-metrics-{DATE}.zip

CSV columns: create_time,symbol,sum_open_interest,sum_open_interest_value,count_toptrader_long_short_ratio,sum_toptrader_long_short_ratio,count_long_short_ratio,sum_taker_long_short_vol_ratio

We aggregate 5-min snapshots to 1-hour: take the last value of each hour.
"""
import requests
import zipfile
import io
import csv
import sqlite3
import time
from datetime import datetime, timedelta
from collections import defaultdict

DB_PATH = r"D:\XNLH\data\alpha_os.db"
SYMBOLS = {
    "ETHUSDT": "ETH",
    "ZECUSDT": "ZEC",
    "HYPEUSDT": "HYPE",
}

BASE_URL = "https://data.binance.vision/data/futures/um"

def download_zip(url, timeout=30):
    r = requests.get(url, timeout=timeout)
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        print(f"    HTTP {r.status_code}")
        return None
    try:
        z = zipfile.ZipFile(io.BytesIO(r.content))
        for name in z.namelist():
            if name.endswith('.csv'):
                return z.read(name).decode('utf-8')
    except Exception as e:
        print(f"    ZIP error: {e}")
        return None
    return None

def parse_metrics(content, symbol_db):
    """Parse metrics CSV and aggregate to 1-hour OI values."""
    # key: hourly ts -> (oi, oi_value)
    hourly = {}
    reader = csv.reader(io.StringIO(content))
    header = next(reader, None)
    for row in reader:
        if len(row) < 4:
            continue
        try:
            # create_time format: "2025-06-01 00:00:00" (UTC)
            dt = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            # Truncate to hour
            hour_dt = dt.replace(minute=0, second=0, microsecond=0)
            ts = hour_dt.isoformat()
            oi = float(row[2])  # sum_open_interest (base asset count)
            oi_value = float(row[3])  # sum_open_interest_value (USDT)
            # Take the last snapshot of each hour
            hourly[ts] = (oi, oi_value)
        except (ValueError, IndexError):
            continue
    return [(ts, symbol_db, oi, oi_value) for ts, (oi, oi_value) in sorted(hourly.items())]

def get_monthly_range(start_date, end_date):
    months = []
    y, m = start_date.year, start_date.month
    while (y, m) <= (end_date.year, end_date.month):
        months.append((y, m))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return months

def get_daily_dates(start_date, end_date):
    dates = []
    d = start_date
    while d <= end_date:
        dates.append(d)
        d += timedelta(days=1)
    return dates

def fetch_symbol_oi(symbol_binance, symbol_db, start_date, end_date, conn):
    cur = conn.cursor()
    
    # Check existing data
    cur.execute("SELECT MAX(ts) FROM open_interest WHERE symbol=?", (symbol_db,))
    row = cur.fetchone()
    if row[0]:
        existing_max = datetime.fromisoformat(row[0])
        if existing_max >= end_date - timedelta(hours=1):
            print(f"  {symbol_db}: OI already up to date (max={row[0]})")
            return 0
        start_date = existing_max + timedelta(hours=1)
        start_date = start_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    
    total = 0
    now = datetime.utcnow()
    current_year_month = (now.year, now.month)
    
    # Monthly files
    for y, m in get_monthly_range(start_date, end_date):
        if (y, m) >= current_year_month:
            continue
        date_str = f"{y}-{m:02d}"
        url = f"{BASE_URL}/monthly/metrics/{symbol_binance}/{symbol_binance}-metrics-{date_str}.zip"
        print(f"  Monthly OI: {symbol_binance} {date_str} ...", end=" ", flush=True)
        content = download_zip(url)
        if content is None:
            print("NOT FOUND")
            continue
        rows = parse_metrics(content, symbol_db)
        count = 0
        for ts, sym, oi, oi_value in rows:
            try:
                cur.execute(
                    "INSERT OR REPLACE INTO open_interest (ts, symbol, oi, oi_value) VALUES (?, ?, ?, ?)",
                    (ts, sym, oi, oi_value)
                )
                count += 1
            except Exception:
                pass
        conn.commit()
        total += count
        print(f"{count} rows")
        time.sleep(0.1)
    
    # Daily files for current month
    current_month_start = datetime(now.year, now.month, 1)
    for d in get_daily_dates(current_month_start, now):
        date_str = d.strftime("%Y-%m-%d")
        url = f"{BASE_URL}/daily/metrics/{symbol_binance}/{symbol_binance}-metrics-{date_str}.zip"
        print(f"  Daily OI: {symbol_binance} {date_str} ...", end=" ", flush=True)
        content = download_zip(url)
        if content is None:
            print("NOT FOUND")
            continue
        rows = parse_metrics(content, symbol_db)
        count = 0
        for ts, sym, oi, oi_value in rows:
            try:
                cur.execute(
                    "INSERT OR REPLACE INTO open_interest (ts, symbol, oi, oi_value) VALUES (?, ?, ?, ?)",
                    (ts, sym, oi, oi_value)
                )
                count += 1
            except Exception:
                pass
        conn.commit()
        total += count
        print(f"{count} rows")
        time.sleep(0.1)
    
    return total

def main():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS open_interest (
        ts TEXT, symbol TEXT, oi REAL, oi_value REAL,
        PRIMARY KEY (ts, symbol))""")
    conn.commit()
    
    end_date = datetime.utcnow()
    
    for binance_sym, db_sym in SYMBOLS.items():
        print(f"\n{'='*60}")
        print(f"Fetching OI: {binance_sym} -> {db_sym}")
        print(f"{'='*60}")
        
        if db_sym == "ETH":
            start_date = datetime(2021, 12, 1)
        elif db_sym == "ZEC":
            start_date = datetime(2021, 12, 1)
        elif db_sym == "HYPE":
            start_date = datetime(2025, 5, 30)
        else:
            start_date = datetime(2024, 1, 1)
        
        count = fetch_symbol_oi(binance_sym, db_sym, start_date, end_date, conn)
        print(f"  Total inserted: {count}")
    
    print(f"\n{'='*60}")
    print("Final OI summary:")
    print(f"{'='*60}")
    cur = conn.cursor()
    for _, db_sym in SYMBOLS.items():
        cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?", (db_sym,))
        row = cur.fetchone()
        print(f"  {db_sym}: {row[0]} rows, {row[1]} -> {row[2]}")
    
    conn.close()
    print("\nDone!")

if __name__ == "__main__":
    main()
