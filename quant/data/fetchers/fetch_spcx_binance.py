"""
SPCX 币安数据补全 — data.binance.vision 官方数据仓库
====================================================
用币安 USDT-M 合约官方历史文件全量替换 SPCX 数据:
- semiconductor_5m_data.db.ohlcv_5m  (5m, 月度zip 2026-05..07 + 日度zip 2026-08-01..14)
- semiconductor_data.db.ohlcv_1h     (1H, 月度zip 2026-05..07 + 日度zip 2026-08-01..14)

背景: SPCX 之前的 5m/1H 数据来自 OKX 标准接口, 只有最近 1440 根 (5m 仅 5 天),
且与池内其他标的 (BTC/ETH/MU/SNDK/SOXL, 均为币安源) 混用不同交易所存在基差偏差。
SPCX 于 2026-05 在币安上市 (2026-04 月度文件 404), vision 从上市日起有完整数据。

用法:
    D:/XNLH/.venv/Scripts/python.exe D:/XNLH/quant/data/fetchers/fetch_spcx_binance.py
"""
import io
import sys
import sqlite3
import zipfile
from datetime import datetime, timezone

import pandas as pd
import requests

sys.stdout.reconfigure(encoding='utf-8')

SYMBOL = 'SPCXUSDT'
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
BASE = 'https://data.binance.vision/data/futures/um'

DB_5M = 'd:/XNLH/data/semiconductor_5m_data.db'
DB_1H = 'd:/XNLH/data/semiconductor_data.db'

MONTHS = ['2026-05', '2026-06', '2026-07']
DAYS = [f'2026-08-{d:02d}' for d in range(1, 15)]


def fetch_zip(url):
    r = requests.get(url, headers=HEADERS, timeout=60)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return zipfile.ZipFile(io.BytesIO(r.content))


def parse_candles(zf, tf):
    name = zf.namelist()[0]
    with zf.open(name) as f:
        df = pd.read_csv(f, header=None)
    if str(df.iloc[0, 0]).startswith('open_time'):
        df = df.iloc[1:].reset_index(drop=True)
    df = df.iloc[:, :6]
    df.columns = ['open_time', 'open', 'high', 'low', 'close', 'volume']
    t = df['open_time'].astype('int64')
    # vision 新文件时间戳可能为微秒, 按数量级统一为毫秒
    t = t.where(t < 10**14, t // 1000)
    df['ts'] = pd.to_datetime(t, unit='ms', utc=True).dt.strftime('%Y-%m-%d %H:%M:%S')
    for c in ['open', 'high', 'low', 'close', 'volume']:
        df[c] = pd.to_numeric(df[c])
    return df[['ts', 'open', 'high', 'low', 'close', 'volume']]


def collect(tf):
    frames = []
    urls = [f'{BASE}/monthly/klines/{SYMBOL}/{tf}/{SYMBOL}-{tf}-{m}.zip' for m in MONTHS]
    urls += [f'{BASE}/daily/klines/{SYMBOL}/{tf}/{SYMBOL}-{tf}-{d}.zip' for d in DAYS]
    for url in urls:
        tag = url.split('/')[-1]
        try:
            zf = fetch_zip(url)
            if zf is None:
                print(f'  {tag:32s} 404 skip')
                continue
            df = parse_candles(zf, tf)
            frames.append(df)
            print(f'  {tag:32s} {len(df):5d} bars  {df["ts"].iloc[0]} ~ {df["ts"].iloc[-1]}')
        except Exception as e:
            print(f'  {tag:32s} ERROR {type(e).__name__}: {e}')
    if not frames:
        raise SystemExit('no data fetched')
    out = pd.concat(frames).drop_duplicates(subset='ts').sort_values('ts').reset_index(drop=True)
    return out


def replace_db(df, db_path, table, symbol):
    df = df.copy()
    df.insert(1, 'symbol', symbol)
    con = sqlite3.connect(db_path)
    con.execute(f"DELETE FROM {table} WHERE symbol='{symbol}'")
    df.to_sql(table, con, if_exists='append', index=False)
    con.commit()
    row = con.execute(
        f"SELECT MIN(ts), MAX(ts), COUNT(*) FROM {table} WHERE symbol='{symbol}'").fetchone()
    con.close()
    return row


def check_gaps(df, minutes):
    t = pd.to_datetime(df['ts'])
    diff = t.diff().dropna().dt.total_seconds() / 60
    gaps = diff[diff != minutes]
    if len(gaps):
        idx = gaps.index[:8]
        print(f'  缺口 {len(gaps)} 处 (示例):')
        for i in idx:
            print(f'    {df["ts"].iloc[i-1]} -> {df["ts"].iloc[i]}  ({int(gaps.loc[i])}min)')
    else:
        print('  连续性: 无缺口')
    return len(gaps)


if __name__ == '__main__':
    for tf, db, table, mins in [('5m', DB_5M, 'ohlcv_5m', 5), ('1h', DB_1H, 'ohlcv_1h', 60)]:
        print(f'\n{"=" * 70}\n  {tf} @ {db}\n{"=" * 70}')
        df = collect(tf)
        print(f'  合计 {len(df)} bars  {df["ts"].iloc[0]} ~ {df["ts"].iloc[-1]}')
        check_gaps(df, mins)
        row = replace_db(df, db, table, 'SPCX')
        print(f'  已写入 {table}: {row[2]} bars  {row[0]} ~ {row[1]}')
