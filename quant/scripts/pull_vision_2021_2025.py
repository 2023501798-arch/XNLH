"""
Binance Vision 2021-2025 Full Data Puller
=========================================
Downloads 5 full years (2021-01-01 ~ 2025-12-31) of official Binance Vision data:
- 1H Klines for BTCUSDT and ETHUSDT (Monthly Zips)
- 5M Metrics for BTCUSDT and ETHUSDT (Daily Zips) -> Downsampled to 1H close snapshot
- Stores directly into d:/XNLH/data/binance_vision_2021_2025.db
"""
import os, sys, io, zipfile, sqlite3, time
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import requests

sys.stdout.reconfigure(encoding='utf-8')

DB_PATH = 'd:/XNLH/data/binance_vision_2021_2025.db'
SYMBOLS = ['BTCUSDT', 'ETHUSDT']
START_YEAR = 2021
END_YEAR = 2025

BASE_KLINE_URL = "https://data.binance.vision/data/futures/um/monthly/klines"
BASE_METRICS_URL = "https://data.binance.vision/data/futures/um/daily/metrics"

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
}

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    
    conn.execute('''
        CREATE TABLE IF NOT EXISTS ohlcv_1h (
            ts TEXT,
            symbol TEXT,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')
    
    conn.execute('''
        CREATE TABLE IF NOT EXISTS open_interest (
            ts TEXT,
            symbol TEXT,
            oi REAL,
            oi_value REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')
    
    conn.execute('CREATE INDEX IF NOT EXISTS idx_kline_ts ON ohlcv_1h(ts)')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_kline_sym ON ohlcv_1h(symbol)')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_oi_ts ON open_interest(ts)')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_oi_sym ON open_interest(symbol)')
    conn.commit()
    conn.close()

def download_kline_month(sym, year, month):
    clean_sym = sym.replace('USDT', '')
    url = f"{BASE_KLINE_URL}/{sym}/1h/{sym}-1h-{year}-{month:02d}.zip"
    try:
        r = requests.get(url, headers=HEADERS, timeout=30)
        if r.status_code != 200:
            return clean_sym, []
        
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            csv_name = z.namelist()[0]
            with z.open(csv_name) as f:
                df = pd.read_csv(f, header=None)
                
        # Header detection
        if isinstance(df.iloc[0, 0], str) and not df.iloc[0, 0].isdigit():
            df = df.iloc[1:].copy()
            
        # Cols: 0: open_time, 1: open, 2: high, 3: low, 4: close, 5: volume
        records = []
        for _, row in df.iterrows():
            ot = int(row[0])
            ts = datetime.fromtimestamp(ot / 1000, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
            o = float(row[1])
            h = float(row[2])
            l = float(row[3])
            c = float(row[4])
            v = float(row[5])
            records.append((ts, clean_sym, o, h, l, c, v))
            
        return clean_sym, records
    except Exception as e:
        print(f"  [ERROR] Kline {sym} {year}-{month:02d}: {e}")
        return clean_sym, []

def download_metrics_day(sym, date_str):
    clean_sym = sym.replace('USDT', '')
    url = f"{BASE_METRICS_URL}/{sym}/{sym}-metrics-{date_str}.zip"
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code != 200:
            return clean_sym, []
            
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            csv_name = z.namelist()[0]
            with z.open(csv_name) as f:
                df = pd.read_csv(f)
                
        # Metrics columns: create_time, symbol, sum_open_interest, sum_open_interest_value
        # create_time can be '2021-01-01 00:00:00' or '2021-01-01T00:00:00'
        df['dt'] = pd.to_datetime(df['create_time'], utc=True)
        df = df.set_index('dt').sort_index()
        
        # Downsample to 1H snapshots: take the last snapshot in each hour
        # Map timestamp to hour start: e.g. 00:55 -> 00:00:00
        d1h = df.resample('1h').last().dropna(subset=['sum_open_interest', 'sum_open_interest_value'])
        
        records = []
        for dt_idx, row in d1h.iterrows():
            ts = dt_idx.strftime('%Y-%m-%dT%H:%M:%S')
            oi = float(row['sum_open_interest'])
            oi_val = float(row['sum_open_interest_value'])
            records.append((ts, clean_sym, oi, oi_val))
            
        return clean_sym, records
    except Exception as e:
        return clean_sym, []

def main():
    print("=" * 80)
    print("  【币安官方 2021-2025 全量数据下载与独立建库】")
    print(f"  目标库: {DB_PATH}")
    print(f"  标的: {SYMBOLS} | 年份: {START_YEAR} ~ {END_YEAR}")
    print("=" * 80)
    
    init_db()
    
    # 1. Download 1H Klines (60 months per symbol = 120 files)
    print("\n1. 正在并发下载 2021~2025 月度 1H K线数据...")
    kline_tasks = []
    for sym in SYMBOLS:
        for y in range(START_YEAR, END_YEAR + 1):
            for m in range(1, 13):
                kline_tasks.append((sym, y, m))
                
    kline_records = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=16) as executor:
        futures = {executor.submit(download_kline_month, sym, y, m): (sym, y, m) for sym, y, m in kline_tasks}
        done_cnt = 0
        for f in as_completed(futures):
            clean_sym, recs = f.result()
            kline_records.extend(recs)
            done_cnt += 1
            if done_cnt % 20 == 0 or done_cnt == len(kline_tasks):
                print(f"   - K线下载进度: {done_cnt}/{len(kline_tasks)} 月度包已完成 (共解析 {len(kline_records):,d} 根 K线)")
                
    # Write Klines to DB
    print(f"   -> 写入 SQLite K线表...")
    conn = sqlite3.connect(DB_PATH)
    conn.executemany("INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)", kline_records)
    conn.commit()
    conn.close()
    print(f"   ✔ K线数据下载写入完毕，耗时 {time.time() - t0:.1f} 秒！")
    
    # 2. Download Daily Metrics (1826 days per symbol = 3652 files)
    print("\n2. 正在并发下载 2021~2025 日度 Metrics 持仓量数据...")
    all_dates = []
    curr = datetime(START_YEAR, 1, 1, tzinfo=timezone.utc)
    end_dt = datetime(END_YEAR, 12, 31, tzinfo=timezone.utc)
    while curr <= end_dt:
        all_dates.append(curr.strftime('%Y-%m-%d'))
        curr += timedelta(days=1)
        
    metrics_tasks = []
    for sym in SYMBOLS:
        for d_str in all_dates:
            metrics_tasks.append((sym, d_str))
            
    print(f"   总计 {len(metrics_tasks)} 个日度度量包，启动 32 线程加速下载...")
    oi_records = []
    t1 = time.time()
    with ThreadPoolExecutor(max_workers=32) as executor:
        futures = {executor.submit(download_metrics_day, sym, d_str): (sym, d_str) for sym, d_str in metrics_tasks}
        done_cnt = 0
        for f in as_completed(futures):
            clean_sym, recs = f.result()
            oi_records.extend(recs)
            done_cnt += 1
            if done_cnt % 500 == 0 or done_cnt == len(metrics_tasks):
                print(f"   - OI 下载进度: {done_cnt}/{len(metrics_tasks)} 日度包 (共解析 {len(oi_records):,d} 条 1H OI)")
                
    # Write OI to DB
    print(f"   -> 写入 SQLite OI 表...")
    conn = sqlite3.connect(DB_PATH)
    conn.executemany("INSERT OR REPLACE INTO open_interest VALUES (?,?,?,?)", oi_records)
    conn.commit()
    conn.close()
    print(f"   ✔ 持仓量数据下载写入完毕，耗时 {time.time() - t1:.1f} 秒！")
    
    print("\n" + "=" * 80)
    print(f"  官方 5 年数据已全部就绪！文件大小: {os.path.getsize(DB_PATH)/(1024*1024):.2f} MB")
    print("=" * 80)

if __name__ == '__main__':
    main()
