#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
加密永续数据全量抓取 (Binance USDT-M 永续)
==========================================
⚠ 币安时代保留脚本 (2026-09 起非生产路径): 生产数据已全量切至 Hyperliquid,
  同源的 master_fetch.py (TradFi 永续抓取) 已随 T-66 退役删除。
分工沿革:
  - master_fetch.py   抓 contractType=TRADIFI_PERPETUAL (股票/商品/外汇) -> alpha_os.db  [已删除]
  - 本脚本            抓 contractType=PERPETUAL        (加密)            -> crypto_perp.db
  分开建库, 避免污染各自宇宙 (refresh_alpha_os 的宇宙 = 库内既有 symbol)。

标的筛选: quoteAsset=USDT AND status=TRADING AND contractType=PERPETUAL
          AND 24h 成交额 >= MIN_QUOTE_VOL, 按成交额降序取 TOP_N。

⚠️ 本地环境可能被币安地域屏蔽 (见 universe/data_refresh.py 注释),
   需在新加坡服务器上执行。

用法:
  python fetch_crypto_perp.py --top 200 --min-vol 5000000
  python fetch_crypto_perp.py --status
  python fetch_crypto_perp.py --symbols BTC,ETH,SOL      # 只抓指定标的
"""
import argparse
import json
import os
import sqlite3
import sys
import time
import urllib.request
from datetime import datetime, timezone

_QUANT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_DATA_DIR = os.environ.get('XNLH_DATA_DIR', os.path.join(_QUANT_DIR, 'data'))
DB_PATH = os.path.join(_DEFAULT_DATA_DIR, 'crypto_perp.db')

FAPI_INFO = 'https://fapi.binance.com/fapi/v1/exchangeInfo'
FAPI_KLINES = 'https://fapi.binance.com/fapi/v1/klines'
FAPI_TICKER24 = 'https://fapi.binance.com/fapi/v1/ticker/24hr'

INTERVALS = {
    '1h': {'table': 'ohlcv_1h', 'batch': 1500},
    '1d': {'table': 'ohlcv_1d', 'batch': 1500},
}
MAX_RECORDS = 30000        # 单标的单周期最多抓取根数 (~3.4年 1h)
PAGE_SLEEP = 0.15          # 尊重 fapi 限频
UA = {'User-Agent': 'XNLH/2.0'}


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def get_crypto_perp_symbols(top_n=200, min_quote_vol=5_000_000, verbose=True):
    """返回 [(base_symbol, day_quote_volume), ...] 按成交额降序。"""
    info = _get(FAPI_INFO, timeout=60)
    contracts = {}
    for s in info.get('symbols', []):
        if (s.get('quoteAsset') == 'USDT'
                and s.get('status') == 'TRADING'
                and s.get('contractType') == 'PERPETUAL'):
            contracts[s['symbol']] = s

    tickers = _get(FAPI_TICKER24, timeout=60)
    rows = []
    for t in tickers:
        sym = t.get('symbol')
        if sym not in contracts:
            continue
        try:
            qv = float(t.get('quoteVolume', 0))
        except (TypeError, ValueError):
            continue
        if qv < min_quote_vol:
            continue
        rows.append((sym.replace('USDT', ''), qv))

    rows.sort(key=lambda x: -x[1])
    if verbose:
        print(f'  exchangeInfo PERPETUAL 合约: {len(contracts)} 个')
        print(f'  成交额 >= {min_quote_vol:,.0f} USDT/24h: {len(rows)} 个')
    return rows[:top_n]


def fetch_klines_paginated(symbol, interval, batch_size, max_records=MAX_RECORDS):
    """分页抓取全历史。返回 [(ts, symbol, o, h, l, c, v), ...] 升序; 失败返回 []。"""
    pair = symbol + 'USDT'
    all_rows = []
    end_time = None
    failed = False
    while len(all_rows) < max_records:
        url = f'{FAPI_KLINES}?symbol={pair}&interval={interval}&limit={batch_size}'
        if end_time:
            url += f'&endTime={end_time}'
        try:
            rows = _get(url, timeout=30)
            if not isinstance(rows, list) or not rows:
                break
            for k in rows:
                ts = datetime.fromtimestamp(k[0] / 1000, tz=timezone.utc)
                all_rows.append((ts.strftime('%Y-%m-%d %H:%M:%S'), symbol,
                                 float(k[1]), float(k[2]), float(k[3]),
                                 float(k[4]), float(k[5])))
            end_time = rows[0][0] - 1
            if len(rows) < batch_size:
                break
            time.sleep(PAGE_SLEEP)
        except Exception as e:
            print(f'    {symbol} {interval}: ERROR {type(e).__name__}: {str(e)[:80]}')
            failed = True
            break
    if failed:
        print(f'    {symbol} {interval}: ABORTED (保留库内既有数据)')
        return []
    if len(all_rows) >= max_records:
        print(f'    {symbol} {interval}: WARNING 达到 max_records={max_records}')
    seen, uniq = set(), []
    for r in all_rows:
        if r[0] not in seen:
            seen.add(r[0])
            uniq.append(r)
    uniq.sort(key=lambda x: x[0])
    return uniq


def init_tables(conn):
    for iv, cfg in INTERVALS.items():
        tbl = cfg['table']
        conn.execute(f'CREATE TABLE IF NOT EXISTS {tbl} ('
                     'ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, '
                     'close REAL, volume REAL, PRIMARY KEY (ts, symbol))')
        conn.execute(f'CREATE INDEX IF NOT EXISTS idx_{tbl}_sym_ts ON {tbl}(symbol, ts)')
    conn.commit()


def show_status(conn, verbose=False):
    print('\n=== crypto_perp.db 状态 ===')
    for iv, cfg in INTERVALS.items():
        tbl = cfg['table']
        try:
            rows = conn.execute(
                f'SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM {tbl} '
                'GROUP BY symbol ORDER BY symbol').fetchall()
        except Exception as e:
            print(f'  [{tbl}] 读取失败: {e}')
            continue
        if not rows:
            print(f'  [{tbl}] 空')
            continue
        tot = sum(r[1] for r in rows)
        print(f'  [{tbl}] {len(rows)} 标的, {tot:,} bars')
        if verbose:
            for sym, cnt, mn, mx in rows:
                print(f'    {sym:<12} {cnt:>7} bars  {mn} ~ {mx}')
        else:
            print(f'    bar数中位 {int(sorted(r[1] for r in rows)[len(rows)//2])}, '
                  f'区间 {min(r[2] for r in rows)} ~ {max(r[3] for r in rows)}')


def main():
    ap = argparse.ArgumentParser(description='加密永续数据抓取 (Binance USDT-M)')
    ap.add_argument('--top', type=int, default=200, help='按成交额取前 N 个标的')
    ap.add_argument('--min-vol', type=float, default=5_000_000,
                    help='24h 最小成交额 (USDT)')
    ap.add_argument('--symbols', type=str, default=None,
                    help='只抓指定标的 (逗号分隔 base, 如 BTC,ETH,SOL)')
    ap.add_argument('--interval', type=str, default='1h,1d',
                    help='周期, 逗号分隔 (默认 1h,1d)')
    ap.add_argument('--max-records', type=int, default=MAX_RECORDS)
    ap.add_argument('--status', action='store_true', help='只显示库状态')
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()

    db = DB_PATH
    os.makedirs(os.path.dirname(db), exist_ok=True)
    conn = sqlite3.connect(db, timeout=30)
    init_tables(conn)

    if args.status:
        show_status(conn, args.verbose)
        conn.close()
        return

    intervals = [s.strip() for s in args.interval.split(',') if s.strip()]
    for iv in intervals:
        if iv not in INTERVALS:
            print(f'❌ 不支持的周期: {iv} (支持 {list(INTERVALS)})')
            sys.exit(1)

    print('🚀 加密永续数据抓取')
    print(f'  目标库: {db}')
    print(f'  周期: {intervals}')

    if args.symbols:
        symbols = [(s.strip().upper(), 0.0)
                   for s in args.symbols.split(',') if s.strip()]
        print(f'  指定标的: {len(symbols)} 个')
    else:
        print(f'  筛选标的 (top {args.top}, 24h成交额>= {args.min_vol:,.0f}) ...')
        try:
            symbols = get_crypto_perp_symbols(args.top, args.min_vol)
        except Exception as e:
            print(f'❌ 获取标的失败: {type(e).__name__}: {e}')
            print('   本地可能被币安地域屏蔽, 请在新加坡服务器上执行。')
            sys.exit(1)
        print(f'  选中 {len(symbols)} 个: '
              f'{", ".join(s for s, _ in symbols[:15])} ...')

    total_bars = {iv: 0 for iv in intervals}
    ok_syms = {iv: 0 for iv in intervals}
    for i, (sym, qv) in enumerate(symbols, 1):
        print(f'[{i:>3}/{len(symbols)}] {sym:<12} 24h额={qv/1e6:>9,.1f}M')
        for iv in intervals:
            tbl = INTERVALS[iv]['table']
            recs = fetch_klines_paginated(sym, iv, INTERVALS[iv]['batch'],
                                          args.max_records)
            if recs:
                conn.execute(f'DELETE FROM {tbl} WHERE symbol=?', (sym,))
                conn.executemany(
                    f'INSERT OR REPLACE INTO {tbl} '
                    '(ts, symbol, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?)',
                    recs)
                conn.commit()
                total_bars[iv] += len(recs)
                ok_syms[iv] += 1
                print(f'  {iv:<3} {len(recs):>7} bars  {recs[0][0]} ~ {recs[-1][0]}')
            else:
                print(f'  {iv:<3} NO DATA')
            time.sleep(0.1)

    print('\n=== 汇总 ===')
    for iv in intervals:
        print(f'  {iv:<3}: {ok_syms[iv]} 标的, {total_bars[iv]:,} bars')
    show_status(conn, False)
    conn.close()


if __name__ == '__main__':
    main()
