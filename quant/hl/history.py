"""Opt-in, isolated, exact-contract hourly history. Never opens a live data store."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import math
import time
from pathlib import Path
import sqlite3

from .instruments import canonical, checksum, integer, now_utc, require, resolve_instrument, utc, validate_catalog

HOUR_MS = 3_600_000
MAX_CANDLES = 5000
FORMAT = '%Y-%m-%d %H:%M:%S'
ROOT = Path(__file__).resolve().parents[2]


def offline_root(path):
    """Only an explicit scratch/external workspace may receive offline artifacts."""
    raw = Path(path).expanduser().absolute()
    resolved = raw.resolve()
    require(raw == resolved, 'offline workspace must not traverse symlinks')
    from quant.config.paths import DATA_DIR
    protected = [ROOT, Path(DATA_DIR).resolve(), Path('/opt/xnlh')]
    for parent in protected:
        if resolved == parent or parent in resolved.parents:
            require(parent == ROOT and ROOT / 'scratch' in resolved.parents,
                    f'offline workspace overlaps active project/data: {resolved}')
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def checked_file(path):
    require(not path.is_symlink(), f'offline file must not be a symlink: {path}')
    if path.exists():
        require(path.is_file() and path.stat().st_nlink == 1,
                f'offline file must be a private regular file: {path}')
    return path


def cutoff_ms(value):
    parsed = datetime.strptime(value, '%Y-%m-%d').replace(tzinfo=timezone.utc)
    require(parsed.strftime('%Y-%m-%d') == value, 'evaluation date must be canonical UTC')
    return int(parsed.timestamp() * 1000)


def parse_candles(raw, native_coin, start, end):
    """Validate the entire response before committing anything; end is exclusive."""
    require(isinstance(raw, list) and len(raw) <= MAX_CANDLES, 'invalid candle response length')
    rows = {}
    for item in raw:
        require(isinstance(item, dict) and item.get('s') == native_coin
                and item.get('i') == '1h', 'candle symbol/interval mismatch')
        t, close_t = item.get('t'), item.get('T')
        require(integer(t, maximum=2**53) and t % HOUR_MS == 0,
                'invalid candle open timestamp')
        require(integer(close_t, maximum=2**53) and close_t == t + HOUR_MS - 1,
                'invalid candle close timestamp')
        require(start <= t < end and close_t < end, 'forming/future/out-of-range candle')
        values = []
        for field in ('o', 'h', 'l', 'c', 'v'):
            value = item.get(field)
            require(isinstance(value, (str, int, float)) and not isinstance(value, bool),
                    f'invalid candle {field}')
            number = float(value)
            require(math.isfinite(number) and (number >= 0 if field == 'v' else number > 0),
                    f'non-finite/invalid candle {field}')
            values.append(number)
        o, h, l, c, v = values
        require(l <= min(o, c) <= max(o, c) <= h, 'invalid candle price range')
        row = (t, o, h, l, c, v)
        require(t not in rows or rows[t] == row, 'conflicting duplicate candle')
        rows[t] = row
    return [rows[t] for t in sorted(rows)]


class HistoryWorkspace:
    """One marked SQLite store, keyed by catalog lineage + generation + spec digest."""
    def __init__(self, root, catalog):
        validate_catalog(catalog)
        self.catalog = catalog
        self.root = offline_root(root)
        self.path = checked_file(self.root / 'catalog_history.sqlite')
        with self.lock(), self.connect(create=not self.path.exists()) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            require(not tables or 'offline_history_meta' in tables, 'not a catalog history database')
            if tables:
                require(conn.execute('SELECT version FROM offline_history_meta').fetchall() == [(1,)]
                        and {'candles','attempts','series_manifest','catalog_snapshots'} <= tables,
                        'unknown/incomplete offline history schema')
            else:
                conn.executescript('''
                    CREATE TABLE offline_history_meta(version INTEGER NOT NULL);
                    INSERT INTO offline_history_meta VALUES(1);
                    CREATE TABLE series_manifest(series TEXT PRIMARY KEY, binding_json TEXT NOT NULL);
                    CREATE TABLE catalog_snapshots(digest TEXT PRIMARY KEY, raw_json TEXT NOT NULL);
                    CREATE TABLE candles(
                        series TEXT NOT NULL, t INTEGER NOT NULL,
                        open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL,
                        close REAL NOT NULL, volume REAL NOT NULL,
                        PRIMARY KEY(series,t));
                    CREATE TABLE attempts(
                        series TEXT PRIMARY KEY, instrument_key TEXT NOT NULL,
                        as_of TEXT NOT NULL, start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
                        status TEXT NOT NULL, received_bars INTEGER NOT NULL, error TEXT);
                ''')
            conn.execute('INSERT OR IGNORE INTO catalog_snapshots VALUES(?,?)',
                         (catalog['digest'], canonical(catalog)))

    @contextmanager
    def lock(self):
        path = checked_file(self.root / '.history.lock')
        with path.open('a') as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(file, fcntl.LOCK_UN)

    @contextmanager
    def connect(self, *, create=False):
        checked_file(self.path)
        uri = self.path.as_uri() + ('?mode=rwc' if create else '?mode=rw')
        conn = sqlite3.connect(uri, uri=True, timeout=30)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def item(self, key, as_of):
        require(key in self.catalog['instruments'], f'instrument not discovered: {key}')
        item = self.catalog['instruments'][key]
        return resolve_instrument(self.catalog, item['dex'], item['native_coin'], as_of=as_of)

    def binding(self, item):
        return {'catalog_id': self.catalog['catalog_id'], 'instrument_key': item['key'],
                'generation': item['generation'], 'spec_digest': item['spec_digest']}

    def series(self, item):
        return checksum(self.binding(item))

    def refresh(self, client, key, *, as_of=None, hours=MAX_CANDLES, incremental=True):
        at = as_of or now_utc()
        item = self.item(key, at)
        require(integer(hours, 1, MAX_CANDLES), 'history hours must be in 1..5000 (API retention limit)')
        end = int(utc(at).timestamp() * 1000) // HOUR_MS * HOUR_MS
        start = end - hours * HOUR_MS
        series = self.series(item)
        with self.lock(), self.connect() as conn:
            present = {row[0] for row in conn.execute(
                'SELECT t FROM candles WHERE series=? AND t>=? AND t<?', (series, start, end))}
            missing = next((t for t in range(start, end, HOUR_MS) if t not in present), None)
            # Re-fetch the last two closed bars for corrections; repair the earliest gap first.
            request_start = min(missing if missing is not None else end-HOUR_MS,
                                end-2*HOUR_MS)
            request_start = max(start, request_start) if incremental else start
            status, error, rows = 'ok', None, []
            try:
                raw = client.get_candle_snapshot(item['native_coin'], request_start, end-1)
                rows = parse_candles(raw, item['native_coin'], request_start, end)
                if not rows:
                    status = 'empty'
            except Exception as exc:
                # Persistent failed attempt is essential: old good bars cannot wash away a failed refresh.
                status, error = 'error', f'{type(exc).__name__}: {exc}'
            conn.execute('INSERT OR IGNORE INTO series_manifest VALUES(?,?)',
                         (series, canonical(self.binding(item))))
            if status == 'ok':
                conn.executemany('INSERT OR REPLACE INTO candles VALUES(?,?,?,?,?,?,?)',
                                 [(series, *row) for row in rows])
            conn.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,?,?,?,?,?,?)',
                         (series, key, at, request_start, end, status, len(rows), error))
        return {**self.binding(item), 'status': status, 'as_of': at,
                'requested_start_ms': request_start, 'end_ms': end,
                'received_bars': len(rows), 'error': error}

    def frame(self, key, *, as_of=None):
        import pandas as pd
        item = self.item(key, as_of or now_utc())
        with self.connect() as conn:
            rows = conn.execute(
                'SELECT t,open,high,low,close,volume FROM candles WHERE series=? ORDER BY t',
                (self.series(item),)).fetchall()
        frame = pd.DataFrame(rows, columns=['ts','open','high','low','close','volume'])
        frame['ts'] = pd.to_datetime(frame['ts'], unit='ms', utc=True)
        return frame

    def readiness(self, key, *, cutoff, as_of=None):
        at = as_of or now_utc()
        item = self.item(key, at)
        end = cutoff_ms(cutoff)
        require(end <= int(utc(at).timestamp()*1000), 'evaluation date is in the future')
        from quant.universe.config import ROLLING_WINDOWS
        # Existing evaluator includes the bar exactly longest_window days before its last bar.
        hours = max(int(w.removesuffix('D')) for w in ROLLING_WINDOWS) * 24 + 1
        start = end - hours*HOUR_MS
        series = self.series(item)
        with self.connect() as conn:
            attempt = conn.execute(
                'SELECT status,end_ms,as_of,error FROM attempts WHERE series=?', (series,)).fetchone()
            rows = conn.execute(
                'SELECT t FROM candles WHERE series=? AND t>=? AND t<? ORDER BY t',
                (series, start, end)).fetchall()
        times = {r[0] for r in rows}
        missing = [t for t in range(start,end,HOUR_MS) if t not in times]
        classification = item['classification']
        supported = (classification.get('state') == 'reviewed'
                     and classification.get('asset_class') in ('equity','etf','index')
                     and classification.get('market') in ('US','KR'))
        if not supported:
            state = 'classification_required'
        elif not attempt or attempt[0] != 'ok' or attempt[1] < end or utc(attempt[2]) > utc(at):
            state = 'refresh_required'
        elif missing:
            state = 'insufficient_history'
        else:
            state = 'ready_for_offline_evaluation'
        return {**self.binding(item), 'ready': state == 'ready_for_offline_evaluation',
                'state': state, 'cutoff': cutoff, 'required_bars': hours,
                'covered_bars': len(times), 'missing_bars': len(missing),
                'first_missing_utc': datetime.fromtimestamp(missing[0]/1000,timezone.utc).strftime(FORMAT) if missing else None,
                'last_attempt': attempt, 'selection_enabled': False, 'execution_enabled': False}


class CandleBudget:
    """Process-local conservative budget: at most 120 weighted units/minute, no burst refill.

    This is not a reservation against other processes sharing the same public IP.
    """
    def __init__(self):
        self.next_request = 0.0

    def acquire(self, weight):
        current = time.monotonic()
        if current < self.next_request:
            time.sleep(self.next_request-current)
        self.next_request = time.monotonic() + weight * 60.0 / 120.0
