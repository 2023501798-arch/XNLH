"""
币安 vision 数据补全 (通用版) — 按 symbol 参数拉取 USDT-M 合约 1H/5m
====================================================
用法:
    D:/XNLH/.venv/Scripts/python.exe D:/XNLH/quant/data/fetchers/fetch_binance_vision.py SOXL 1h
    D:/XNLH/.venv/Scripts/python.exe D:/XNLH/quant/data/fetchers/fetch_binance_vision.py SNDK 1h
"""
import io
import os
import sys
import sqlite3
import zipfile
from datetime import datetime

import pandas as pd
import requests

try:
    from data.market_store import ensure_table, upsert_klines
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from market_store import ensure_table, upsert_klines

sys.stdout.reconfigure(encoding='utf-8')

HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
BASE = 'https://data.binance.vision/data/futures/um'

DB_1H = 'd:/XNLH/data/semiconductor_data.db'
DB_5M = 'd:/XNLH/data/semiconductor_5m_data.db'

# 2026-01 起有数据; 404 自动跳过 (上市晚的标的拿不到更早月份)。
# 2026-08-18 修复: 原写死到 2026-08-14 后永久断链, 改为从 START_MONTH 滚动到当前。
START_MONTH = '2026-01'

def _rolling_ranges():
    """完整月份用 monthly zip, 当月用 daily zip 滚动到今天 (UTC)。"""
    now = datetime.utcnow()
    cur_month = f'{now.year}-{now.month:02d}'
    months, y, m = [], int(START_MONTH[:4]), int(START_MONTH[5:])
    while f'{y}-{m:02d}' < cur_month:
        months.append(f'{y}-{m:02d}')
        m += 1
        if m > 12:
            y, m = y + 1, 1
    days = [f'{cur_month}-{d:02d}' for d in range(1, now.day + 1)]
    return months, days

MONTHS, DAYS = _rolling_ranges()


def fetch_zip(url):
    r = requests.get(url, headers=HEADERS, timeout=60)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return zipfile.ZipFile(io.BytesIO(r.content))


def parse_candles(zf):
    name = zf.namelist()[0]
    with zf.open(name) as f:
        df = pd.read_csv(f, header=None)
    if str(df.iloc[0, 0]).startswith('open_time'):
        df = df.iloc[1:].reset_index(drop=True)
    df = df.iloc[:, :6]
    df.columns = ['open_time', 'open', 'high', 'low', 'close', 'volume']
    t = df['open_time'].astype('int64')
    t = t.where(t < 10**14, t // 1000)
    df['ts'] = pd.to_datetime(t, unit='ms', utc=True).dt.strftime('%Y-%m-%d %H:%M:%S')
    for c in ['open', 'high', 'low', 'close', 'volume']:
        df[c] = pd.to_numeric(df[c])
    return df[['ts', 'open', 'high', 'low', 'close', 'volume']]


def collect(symbol_upper, tf):
    frames = []
    urls = [f'{BASE}/monthly/klines/{symbol_upper}/{tf}/{symbol_upper}-{tf}-{m}.zip' for m in MONTHS]
    urls += [f'{BASE}/daily/klines/{symbol_upper}/{tf}/{symbol_upper}-{tf}-{d}.zip' for d in DAYS]
    failed_urls = []  # P1 fail-closed: any non-missing failure aborts before DB write
    missing = 0
    for url in urls:
        tag = url.split('/')[-1]
        try:
            zf = fetch_zip(url)
            if zf is None:
                missing += 1
                continue
            df = parse_candles(zf)
            frames.append(df)
            print(f'  {tag:32s} {len(df):5d} bars')
        except Exception as e:
            failed_urls.append(tag)
            print(f'  {tag:32s} ERROR {type(e).__name__}: {e}')
    if failed_urls:
        raise SystemExit(
            f'ABORTED: {len(failed_urls)}/{len(urls)} source files failed '
            f'({failed_urls[:3]}...) - existing DB data left untouched')
    if missing:
        print(f'  NOTE: {missing} source files not published yet (treated as normal)')
    if not frames:
        raise SystemExit(f'no data fetched for {symbol_upper} {tf}')
    return pd.concat(frames).drop_duplicates(subset='ts').sort_values('ts').reset_index(drop=True)


def check_gaps(df, minutes):
    t = pd.to_datetime(df['ts'])
    diff = t.diff().dropna().dt.total_seconds() / 60
    gaps = diff[diff != minutes]
    if len(gaps):
        idx = gaps.index[:6]
        print(f'  缺口 {len(gaps)} 处:')
        for i in idx:
            print(f'    {df["ts"].iloc[i-1]} -> {df["ts"].iloc[i]}  ({int(gaps.loc[i])}min)')
    else:
        print('  连续性: 无缺口')
    return len(gaps)


def main():
    if len(sys.argv) < 2:
        print('usage: python fetch_binance_vision.py SYMBOL [1h|5m]')
        raise SystemExit(2)
    symbol = sys.argv[1]          # e.g. SOXL
    tf = sys.argv[2] if len(sys.argv) > 2 else '1h'
    symbol_upper = f'{symbol.upper()}USDT'
    db = DB_1H if tf == '1h' else DB_5M
    table = 'ohlcv_1h' if tf == '1h' else 'ohlcv_5m'

    print(f'=== {symbol_upper} {tf} @ {db} ===')
    df = collect(symbol_upper, tf)
    print(f'  合计 {len(df)} bars  {df["ts"].iloc[0]} ~ {df["ts"].iloc[-1]}')
    check_gaps(df, 60 if tf == '1h' else 5)

    out = df.copy()
    out.insert(1, 'symbol', symbol.upper())
    con = sqlite3.connect(db)
    ensure_table(con, table)   # 先建表再删 — fresh DB 上旧实现 DELETE 直接报 no such table
    con.execute("DELETE FROM " + table + " WHERE symbol=?", (symbol.upper(),))
    con.commit()
    con.close()
    rows = [tuple(r) for r in out.itertuples(index=False)]
    n = upsert_klines(db, tf, rows)   # 写入收口到 market_store ('5m' 已纳入 TABLES)
    con = sqlite3.connect(db)
    span = con.execute("SELECT MIN(ts), MAX(ts) FROM " + table + " WHERE symbol=?",
                       (symbol.upper(),)).fetchone()
    con.close()
    print(f'  已写入 {table}: {n} bars  {span[0]} ~ {span[1]}')


if __name__ == '__main__':
    main()
