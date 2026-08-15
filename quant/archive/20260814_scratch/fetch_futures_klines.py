"""
Fetch Futures (UM) klines from Binance Vision bulk download.
No API key needed, no geo-block.

URL pattern:
  Daily:  https://data.binance.vision/data/futures/um/daily/klines/{SYMBOL}/{INTERVAL}/{SYMBOL}-{INTERVAL}-{DATE}.zip
  Monthly: https://data.binance.vision/data/futures/um/monthly/klines/{SYMBOL}/{INTERVAL}/{SYMBOL}-{INTERVAL}-{YEAR}-{MONTH}.zip

CSV columns: open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore
"""
import requests
import zipfile
import io
import csv
import sqlite3
import time
from datetime import datetime, timedelta
import calendar
import os

DB_PATH = r"D:\XNLH\data\alpha_os.db"
SYMBOLS = {
    "ETHUSDT": "ETH",
    "ZECUSDT": "ZEC",
    "HYPEUSDT": "HYPE",
}
INTERVAL = "1h"

BASE_URL = "https://data.binance.vision/data/futures/um"

def download_zip(url, timeout=30):
    """Download and extract a zip file from Binance Vision."""
    r = requests.get(url, timeout=timeout)
    if r.status_code == 404:
        return None  # File not available yet
    if r.status_code != 200:
        print(f"    HTTP {r.status_code} for {url}")
        return None
    try:
        z = zipfile.ZipFile(io.BytesIO(r.content))
        for name in z.namelist():
            if name.endswith('.csv'):
                content = z.read(name).decode('utf-8')
                return content
    except Exception as e:
        print(f"    ZIP extract error: {e}")
        return None
    return None

def parse_csv(content):
    """Parse CSV content into list of (ts_iso, open, high, low, close, volume, quote_volume)."""
    rows = []
    reader = csv.reader(io.StringIO(content))
    header = None
    for row in reader:
        if header is None:
            header = row
            continue
        if len(row) < 7:
            continue
        try:
            open_time_ms = int(row[0])
            ts = datetime.utcfromtimestamp(open_time_ms / 1000).isoformat()
            o = float(row[1])
            h = float(row[2])
            l = float(row[3])
            c = float(row[4])
            v = float(row[5])  # base asset volume
            qv = float(row[7]) if len(row) > 7 else 0.0  # quote volume (USDT)
            rows.append((ts, o, h, l, c, v, qv))
        except (ValueError, IndexError):
            continue
    return rows

def get_monthly_range(symbol_binance, start_date, end_date):
    """Generate (year, month) tuples from start to end."""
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
    """Generate daily dates from start to end (inclusive)."""
    dates = []
    d = start_date
    while d <= end_date:
        dates.append(d)
        d += timedelta(days=1)
    return dates

def fetch_symbol_klines(symbol_binance, symbol_db, start_date, end_date, conn):
    """Fetch klines for a symbol, monthly first then daily for current month."""
    cur = conn.cursor()
    
    # Check existing data
    cur.execute("SELECT MAX(ts) FROM ohlcv_1h WHERE symbol=?", (symbol_db,))
    row = cur.fetchone()
    if row[0]:
        existing_max = datetime.fromisoformat(row[0])
        if existing_max >= end_date:
            print(f"  {symbol_db}: already up to date (max={row[0]})")
            return 0
        # Start from after existing data
        start_date = existing_max + timedelta(hours=1)
        # Round to start of month
        start_date = start_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    
    total_inserted = 0
    
    # Phase 1: Monthly files (faster, fewer requests)
    monthly_range = get_monthly_range(symbol_binance, start_date, end_date)
    # Exclude current month (use daily for current month)
    now = datetime.utcnow()
    current_year_month = (now.year, now.month)
    
    for y, m in monthly_range:
        if (y, m) >= current_year_month:
            # Current month - use daily files instead
            continue
        date_str = f"{y}-{m:02d}"
        url = f"{BASE_URL}/monthly/klines/{symbol_binance}/{INTERVAL}/{symbol_binance}-{INTERVAL}-{date_str}.zip"
        print(f"  Monthly: {symbol_binance} {date_str} ...", end=" ", flush=True)
        content = download_zip(url)
        if content is None:
            print("NOT FOUND")
            continue
        rows = parse_csv(content)
        count = 0
        for ts, o, h, l, c, v, qv in rows:
            try:
                cur.execute(
                    "INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (ts, symbol_db, o, h, l, c, v)
                )
                count += 1
            except Exception:
                pass
        conn.commit()
        total_inserted += count
        print(f"{count} rows")
        time.sleep(0.1)  # Be polite
    
    # Phase 2: Daily files for current month
    current_month_start = datetime(now.year, now.month, 1)
    daily_end = datetime.utcnow()
    daily_dates = get_daily_dates(current_month_start, daily_end)
    
    for d in daily_dates:
        date_str = d.strftime("%Y-%m-%d")
        url = f"{BASE_URL}/daily/klines/{symbol_binance}/{INTERVAL}/{symbol_binance}-{INTERVAL}-{date_str}.zip"
        print(f"  Daily: {symbol_binance} {date_str} ...", end=" ", flush=True)
        content = download_zip(url)
        if content is None:
            print("NOT FOUND")
            continue
        rows = parse_csv(content)
        count = 0
        for ts, o, h, l, c, v, qv in rows:
            try:
                cur.execute(
                    "INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (ts, symbol_db, o, h, l, c, v)
                )
                count += 1
            except Exception:
                pass
        conn.commit()
        total_inserted += count
        print(f"{count} rows")
        time.sleep(0.1)
    
    return total_inserted

def main():
    conn = sqlite3.connect(DB_PATH)
    
    # Create table if not exists
    conn.execute("""CREATE TABLE IF NOT EXISTS ohlcv_1h (
        ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
        PRIMARY KEY (ts, symbol))""")
    conn.commit()
    
    end_date = datetime.utcnow()
    
    for binance_sym, db_sym in SYMBOLS.items():
        print(f"\n{'='*60}")
        print(f"Fetching {binance_sym} -> {db_sym}")
        print(f"{'='*60}")
        
        # Determine start date based on symbol
        if db_sym == "ETH":
            start_date = datetime(2020, 1, 1)
        elif db_sym == "ZEC":
            start_date = datetime(2020, 8, 1)
        elif db_sym == "HYPE":
            start_date = datetime(2025, 5, 30)
        else:
            start_date = datetime(2024, 1, 1)
        
        count = fetch_symbol_klines(binance_sym, db_sym, start_date, end_date, conn)
        print(f"  Total inserted: {count}")
    
    # Final summary
    print(f"\n{'='*60}")
    print("Final data summary:")
    print(f"{'='*60}")
    cur = conn.cursor()
    for _, db_sym in SYMBOLS.items():
        cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (db_sym,))
        row = cur.fetchone()
        print(f"  {db_sym}: {row[0]} rows, {row[1]} -> {row[2]}")
    
    conn.close()
    print("\nDone!")

if __name__ == "__main__":
    main()
