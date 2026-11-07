#!/usr/bin/env python3
"""Keep every closed 1m candle of the live xyz perps.

The exchange serves only the latest 5000 or so (3.5 days), and old minutes cannot be fetched later.
Runs once a day from cron, in the hours when both markets are shut and the engine holds nothing,
because this shares a REST rate limit with the engine. A missed run is made up by the next one.
"""
import csv
import gzip
import html
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

INFO_URL = 'https://api.hyperliquid.xyz/info'
DEX = 'xyz'
LOOKBACK_DAYS = 3
REQUEST_GAP_S = 15
TIMEOUT_S = 30
HEADER = ('t', 'o', 'h', 'l', 'c', 'v', 'n')
SYMBOL = re.compile(r'[A-Za-z0-9_-]+')
DAY_MS = 86_400_000
MINUTE_MS = 60_000
MINUTES_PER_DAY = 1440


class RateLimited(Exception):
    pass


def default_dir():
    root = os.environ.get('XNLH_DATA_DIR')
    return Path(root) / 'candles_1m' if root else Path(__file__).resolve().parents[1] / 'data' / 'candles_1m'


def post(payload):
    request = urllib.request.Request(INFO_URL, data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise RateLimited() from error
        raise


def live_coins(ask):
    universe = ask({'type': 'meta', 'dex': DEX})['universe']
    return [asset['name'] for asset in universe if not asset.get('isDelisted')]


def day_start_ms(day):
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp() * 1000)


def day_path(base, symbol, day):
    return base / symbol / f'{day:%Y%m%d}.csv.gz'


def held_rows(path):
    """Minutes in a day file. Missing or unreadable counts as none, so it gets fetched again."""
    try:
        return gzip.decompress(path.read_bytes()).count(b'\n') - 1
    except (OSError, EOFError, zlib.error):
        return 0


def closed_days(now):
    today = now.date()
    return [today - timedelta(days=n) for n in range(LOOKBACK_DAYS, 0, -1)]


def clean_rows(bars, start_ms):
    """Exact exchange strings, one row per minute. Anything malformed refuses the whole day."""
    rows = {}
    for bar in bars:
        at = int(bar['t'])
        if not start_ms <= at < start_ms + DAY_MS or at % MINUTE_MS:
            raise ValueError(f'bar time {at} is outside the day')
        for key in 'ohlcv':
            if not math.isfinite(float(bar[key])):
                raise ValueError(f'bar {at} has a bad {key}')
        rows[at] = (at, bar['o'], bar['h'], bar['l'], bar['c'], bar['v'], int(bar['n']))
    return [rows[at] for at in sorted(rows)]


def write_day(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = io.StringIO(newline='')
    writer = csv.writer(text, lineterminator='\n')
    writer.writerow(HEADER)
    writer.writerows(rows)
    partial = path.with_name(path.name + '.part')
    partial.write_bytes(gzip.compress(text.getvalue().encode(), mtime=0))
    partial.replace(path)


def sync_coin(coin, symbol, days, base, ask):
    """Return (day files written, bars the exchange returned)."""
    start = day_start_ms(days[0])
    bars = ask({'type': 'candleSnapshot',
                'req': {'coin': coin, 'interval': '1m', 'startTime': start,
                        'endTime': day_start_ms(days[-1]) + DAY_MS - 1}})
    written = 0
    for day in days:
        begin = day_start_ms(day)
        rows = clean_rows([b for b in bars if begin <= int(b['t']) < begin + DAY_MS], begin)
        path = day_path(base, symbol, day)
        # A retry can return less, once the exchange has dropped the oldest minutes.
        if len(rows) > held_rows(path):
            write_day(path, rows)
            written += 1
    return written, len(bars)


def run(base, now, ask=post, pause=time.sleep):
    """Fetch what is missing. One coin failing costs only that coin. Return the problems found."""
    days = closed_days(now)
    try:
        coins = live_coins(ask)
    except (OSError, ValueError, KeyError, TypeError, RateLimited) as error:
        return [f'cannot list coins: {type(error).__name__}']

    problems, wanted, written, returned, short, first = [], 0, 0, 0, 0, True
    for coin in coins:
        symbol = coin.split(':', 1)[-1]
        if not SYMBOL.fullmatch(symbol):
            problems.append(f'{coin}: unusable name')
            continue
        # Not "file exists": a short day is retried until it leaves the exchange's window.
        missing = [day for day in days if held_rows(day_path(base, symbol, day)) < MINUTES_PER_DAY]
        if not missing:
            continue
        wanted += 1
        if not first:
            pause(REQUEST_GAP_S)
        first = False
        try:
            files, bars = sync_coin(coin, symbol, missing, base, ask)
            written += files
            returned += bars
            short += sum(held_rows(day_path(base, symbol, day)) < MINUTES_PER_DAY for day in missing)
        except RateLimited:
            # The engine shares this limit. Back off for the day; the next run makes it up.
            problems.append(f'rate limited at {coin}, stopped')
            break
        except (OSError, ValueError, KeyError, TypeError) as error:
            problems.append(f'{coin}: {type(error).__name__}')
    if wanted and not returned and not problems:
        problems.append(f'{wanted} coins wanted data and none came back')
    print(f'{now:%Y-%m-%d %H:%M} coins {len(coins)}, fetched {wanted}, day files {written}, still short {short}, problems {len(problems)}')
    return problems


def main():
    problems = run(default_dir(), datetime.now(timezone.utc))
    for problem in problems:
        print(f'PROBLEM {problem}')
    if problems:
        from quant.trading.alert import TelegramAlert
        shown = '\n'.join(problems[:10])
        TelegramAlert().send(f'📉 <b>1m 行情抓取有问题</b>\n{html.escape(shown)}\n共 {len(problems)} 项，'
                             f'{LOOKBACK_DAYS} 天内修好，下一次运行会补上。')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
