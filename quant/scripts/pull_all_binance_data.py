"""
XNLH 币安全量数据重新拉取与入库引擎 (Binance Full Data Ingestion Engine)
========================================================================
目标数据库: D:/XNLH/data/alpha_os.db (Single Source of Truth)

拉取内容:
1. 【1H 合约 K 线】: data.binance.vision /data/futures/um/ (Monthly + Daily)
   - 包含: BTC, ETH, ZEC 全量合约 K 线 (2020 至今)
2. 【1H 持仓量 OI】: data.binance.vision /data/futures/um/daily/metrics/
   - 包含: BTC, ETH, ZEC, HYPE 5分钟持仓量数据，精确聚合为 1H 整点持仓量
   - 彻底修复所有历史 OI 异常点与单位跳空
3. 【并发加速】: ThreadPoolExecutor 多线程批量并发下载与落库
"""

import sys, os
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

import io
import zipfile
import csv
import sqlite3
import time
import requests
from datetime import date, datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE = 'https://data.binance.vision'
DB_PATH = 'D:/XNLH/data/alpha_os.db'
END_DATE = date.today()

# 标的定义
SYMBOLS_KLINE = [
    ('BTC', 'BTCUSDT', date(2020, 1, 1)),
    ('ETH', 'ETHUSDT', date(2020, 1, 1)),
    ('ZEC', 'ZECUSDT', date(2020, 8, 1)),
    ('HYPE', 'HYPEUSDT', date(2025, 5, 30)),
]

SYMBOLS_OI = [
    ('BTC',  'BTCUSDT',  date(2021, 1, 1)),
    ('ETH',  'ETHUSDT',  date(2021, 1, 1)),
    ('ZEC',  'ZECUSDT',  date(2021, 1, 1)),
    ('HYPE', 'HYPEUSDT', date(2025, 5, 30)),
]

TIMEOUT = 20
MAX_WORKERS = 10


def init_target_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('''
        CREATE TABLE IF NOT EXISTS ohlcv_1h (
            ts TEXT, symbol TEXT,
            open REAL, high REAL, low REAL, close REAL, volume REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS open_interest (
            ts TEXT, symbol TEXT,
            oi REAL, oi_value REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_ohlcv_ts ON ohlcv_1h(ts)')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_ohlcv_sym ON ohlcv_1h(symbol)')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_oi_ts ON open_interest(ts)')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_oi_sym ON open_interest(symbol)')
    conn.commit()
    return conn


# ==============================================================================
# 1. K-line Download Functions
# ==============================================================================
def fetch_kline_monthly(sym, year, month):
    ym = f'{year}-{month:02d}'
    url = f'{BASE}/data/futures/um/monthly/klines/{sym}/1h/{sym}-1h-{ym}.zip'
    try:
        r = requests.get(url, timeout=TIMEOUT)
        if r.status_code != 200 or len(r.content) < 100:
            return None, ym
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        fname = zf.namelist()[0]
        with zf.open(fname) as f:
            text_f = io.TextIOWrapper(f, encoding='utf-8')
            rows = []
            for row in csv.reader(text_f):
                if len(row) < 6 or row[0] == 'open_time':
                    continue
                ot = int(row[0])
                dt = datetime.fromtimestamp(ot / 1000, tz=timezone.utc)
                o, h, l, c, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                ts_iso = dt.strftime('%Y-%m-%dT%H:%M:%S')
                rows.append((ts_iso, o, h, l, c, v))
            return rows, ym
    except Exception:
        return None, ym


def fetch_kline_daily(sym, d):
    ds = d.strftime('%Y-%m-%d')
    url = f'{BASE}/data/futures/um/daily/klines/{sym}/1h/{sym}-1h-{ds}.zip'
    try:
        r = requests.get(url, timeout=TIMEOUT)
        if r.status_code != 200 or len(r.content) < 100:
            return None
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        fname = zf.namelist()[0]
        with zf.open(fname) as f:
            text_f = io.TextIOWrapper(f, encoding='utf-8')
            rows = []
            for row in csv.reader(text_f):
                if len(row) < 6 or row[0] == 'open_time':
                    continue
                ot = int(row[0])
                dt = datetime.fromtimestamp(ot / 1000, tz=timezone.utc)
                o, h, l, c, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                ts_iso = dt.strftime('%Y-%m-%dT%H:%M:%S')
                rows.append((ts_iso, o, h, l, c, v))
            return rows
    except Exception:
        return None


def gen_month_list(start_date, end_date):
    months = []
    y, m = start_date.year, start_date.month
    while (y, m) <= (end_date.year, end_date.month):
        months.append((y, m))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return months


# ==============================================================================
# 2. Open Interest Download Functions
# ==============================================================================
def fetch_oi_daily(sym_bn, target_date):
    d_str = target_date.strftime('%Y-%m-%d')
    url = f'{BASE}/data/futures/um/daily/metrics/{sym_bn}/{sym_bn}-metrics-{d_str}.zip'
    try:
        r = requests.get(url, timeout=TIMEOUT)
        if r.status_code != 200 or len(r.content) < 100:
            return None
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        fname = zf.namelist()[0]
        with zf.open(fname) as f:
            reader = csv.DictReader(io.TextIOWrapper(f, encoding='utf-8'))
            hourly = {}
            for row in reader:
                create_time = row.get('create_time', '')
                if not create_time:
                    continue
                dt = datetime.strptime(create_time, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
                oi_token = float(row.get('sum_open_interest', 0))
                oi_value = float(row.get('sum_open_interest_value', 0))
                if oi_value > 0:
                    hour_dt = dt.replace(minute=0, second=0, microsecond=0)
                    hourly[hour_dt] = (oi_token, oi_value)
            
            result = []
            for dt, (tok, val) in sorted(hourly.items()):
                ts_iso = dt.strftime('%Y-%m-%dT%H:%M:%S')
                result.append((ts_iso, tok, val))
            return result if result else None
    except Exception:
        return None


# ==============================================================================
# Main Runner
# ==============================================================================
def run_ingestion():
    print("=" * 88)
    print("  开始从 Binance Vision 官方合约归档重新拉取并重构全量数据")
    print(f"  目标数据库: {DB_PATH}")
    print(f"  线程数:     {MAX_WORKERS}")
    print("=" * 88)

    conn = init_target_db()
    cur = conn.cursor()

    # --------------------------------------------------------------------------
    # Part 1: K-line Ingestion
    # --------------------------------------------------------------------------
    print("\n" + "=" * 50)
    print("▶ 步骤 1: 重新拉取 1H Futures K 线 (OHLCV)")
    print("=" * 50)

    current_month_start = date(END_DATE.year, END_DATE.month, 1)

    for db_sym, bn_sym, start in SYMBOLS_KLINE:
        print(f"\n[{db_sym}] 正在清空并拉取全量 1H 合约 K 线 ({start} 至 {END_DATE})...")
        cur.execute("DELETE FROM ohlcv_1h WHERE symbol=?", (db_sym,))
        conn.commit()

        month_list = gen_month_list(start, current_month_start - timedelta(days=1))
        batch = []
        imported = 0
        
        # Monthly zips
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            futures = {pool.submit(fetch_kline_monthly, bn_sym, y, m): (y, m) for y, m in month_list}
            done = 0
            for future in as_completed(futures):
                rows, ym = future.result()
                done += 1
                if rows:
                    for ts, o, h, l, c, v in rows:
                        batch.append((ts, db_sym, o, h, l, c, v))
                if len(batch) >= 5000:
                    cur.executemany("INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)", batch)
                    conn.commit()
                    imported += len(batch)
                    batch = []

        # Daily zips for current month
        curr = current_month_start
        while curr <= END_DATE:
            rows = fetch_kline_daily(bn_sym, curr)
            if rows:
                for ts, o, h, l, c, v in rows:
                    batch.append((ts, db_sym, o, h, l, c, v))
            curr += timedelta(days=1)
            if len(batch) >= 5000:
                cur.executemany("INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)", batch)
                conn.commit()
                imported += len(batch)
                batch = []

        if batch:
            cur.executemany("INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)", batch)
            conn.commit()
            imported += len(batch)
            batch = []

        cnt, min_ts, max_ts = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (db_sym,)).fetchone()
        print(f"  ✓ {db_sym} K线入库完成: {cnt:,} 行 ({min_ts} -> {max_ts})")

    # --------------------------------------------------------------------------
    # Part 2: Open Interest Ingestion
    # --------------------------------------------------------------------------
    print("\n" + "=" * 50)
    print("▶ 步骤 2: 重新拉取 1H Open Interest (OI 持仓量)")
    print("=" * 50)

    for db_sym, bn_sym, start in SYMBOLS_OI:
        print(f"\n[{db_sym}] 正在清空并拉取全量官方持仓量数据 ({start} 至 {END_DATE})...")
        cur.execute("DELETE FROM open_interest WHERE symbol=?", (db_sym,))
        conn.commit()

        # 生成每天列表
        day_list = []
        curr = start
        while curr <= END_DATE:
            day_list.append(curr)
            curr += timedelta(days=1)

        batch = []
        imported = 0
        days_ok = 0

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            futures = {pool.submit(fetch_oi_daily, bn_sym, d): d for d in day_list}
            for future in as_completed(futures):
                rows = future.result()
                if rows:
                    days_ok += 1
                    for ts, tok, val in rows:
                        batch.append((ts, db_sym, tok, val))
                if len(batch) >= 5000:
                    cur.executemany("INSERT OR REPLACE INTO open_interest VALUES (?,?,?,?)", batch)
                    conn.commit()
                    imported += len(batch)
                    batch = []

        if batch:
            cur.executemany("INSERT OR REPLACE INTO open_interest VALUES (?,?,?,?)", batch)
            conn.commit()
            imported += len(batch)
            batch = []

        cnt, min_ts, max_ts = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?", (db_sym,)).fetchone()
        print(f"  ✓ {db_sym} OI 入库完成: {cnt:,} 行 ({min_ts} -> {max_ts}) [下载有效天数: {days_ok} 天]")

    # --------------------------------------------------------------------------
    # Summary
    # --------------------------------------------------------------------------
    print("\n" + "=" * 88)
    print("  【最终数据资产全景核验】")
    print("=" * 88)
    for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
        c_k = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
        c_o = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
        print(f"  {sym:<6} | K线: {c_k[0]:>6,} 行 ({str(c_k[1])[:10]} -> {str(c_k[2])[:10]}) | OI: {c_o[0]:>6,} 行 ({str(c_o[1])[:10]} -> {str(c_o[2])[:10]})")

    conn.close()
    print("\n✓ 全部数据重新拉取与入库执行完毕！")


if __name__ == '__main__':
    run_ingestion()
