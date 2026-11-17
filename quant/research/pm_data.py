"""Read what quant/scripts/onchain_recorder.py wrote: <root>/<kind>/<coin dir>/<YYYYMMDD_HH>.jsonl.gz."""
import gzip
import json
import os
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

DEFAULT_ROOT = r'D:\XNLH-backup\onchain' if os.name == 'nt' else '/mnt/d/XNLH-backup/onchain'


def dir_name(coin):
    return coin.replace(':', '_').replace('#', 'o')


def _lines(path):
    """Yield records; a damaged tail (an unfinished gzip member) ends the file instead of failing it."""
    try:
        with gzip.open(path, 'rt') as fh:
            for line in fh:
                try:
                    yield json.loads(line)
                except ValueError:
                    return
    except (EOFError, OSError, zlib.error):
        return


def load(kind, coin, start, end, root=DEFAULT_ROOT):
    """Records of one kind and coin with start <= ts < end (UTC datetimes), sorted by ts."""
    folder = Path(root) / kind / dir_name(coin)
    hour = start.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    rows = []
    while hour < end:
        path = folder / f'{hour:%Y%m%d_%H}.jsonl.gz'
        if path.exists():
            rows.extend(_lines(path))
        hour += timedelta(hours=1)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    lo, hi = start.timestamp() * 1000, end.timestamp() * 1000
    df = df[(df['ts'] >= lo) & (df['ts'] < hi)].sort_values('ts', kind='stable').reset_index(drop=True)
    if kind == 'book':
        df['best_bid'] = [float(b[0][0]) if b else float('nan') for b in df['bids']]
        df['best_ask'] = [float(a[0][0]) if a else float('nan') for a in df['asks']]
        df['mid'] = (df['best_bid'] + df['best_ask']) / 2
    for col in ('px', 'sz', 'markPx', 'oraclePx', 'midPx', 'openInterest', 'funding'):
        if col in df:
            df[col] = pd.to_numeric(df[col], errors='coerce')
    return df


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)
