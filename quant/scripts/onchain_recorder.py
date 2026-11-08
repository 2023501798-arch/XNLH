#!/usr/bin/env python3
"""Read-only Hyperliquid recorder for on-chain research: outcome markets and the perps they price off.

Records, per coin and UTC hour, gzip JSON lines under <data-dir>/<kind>/<coin>/<YYYYMMDD_HH>.jsonl.gz:
  book    l2Book, top levels, sampled each second when they change (outcome Yes sides and the busiest perps)
  trade   every trade with both addresses, without the transaction hash (outcome Yes and No sides, busiest perps)
  ctx     activeAssetCtx (mark, oracle, mid, open interest, funding), sampled each second when changed
  meta    the live price outcome list, written when it changes
  settle  the settlement of each price outcome that left the list

Public data only: no keys, no orders, nothing written outside <data-dir>. Files older than --ttl-days are removed.
"""
import argparse
import asyncio
import json
import logging
import signal
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from quant.scripts.market_collector import MarketDataWriter, acquire_process_lock

try:
    import websockets
except ImportError:  # checked at start
    websockets = None

INFO_URL = 'https://api.hyperliquid.xyz/info'
WS_URL = 'wss://api.hyperliquid.xyz/ws'
KINDS = ('book', 'trade', 'ctx', 'meta', 'settle')
PRICE_NAMES = ('template:binaryPrice', 'template:priceTouch', 'Recurring')
log = logging.getLogger('onchain_recorder')


def info(body, timeout=20):
    req = urllib.request.Request(INFO_URL, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def fields(description):
    return dict(kv.split(':', 1) for kv in (description or '').split('|') if ':' in kv)


def price_outcomes(meta):
    """Live price-type outcomes as {outcome id: (underlying perp, spec)}."""
    out = {}
    for o in meta.get('outcomes', []):
        if o.get('name') not in PRICE_NAMES:
            continue
        d = fields(o.get('description'))
        if o['name'] == 'Recurring' and d.get('class') != 'priceBinary':
            continue
        perp = d.get('perp') or d.get('underlying')
        if perp:
            out[int(o['outcome'])] = (perp, o)
    return out


def busiest_perps(n):
    meta, ctxs = info({'type': 'metaAndAssetCtxs'})
    vol = [(float(c.get('dayNtlVlm') or 0), u['name']) for u, c in zip(meta['universe'], ctxs) if not u.get('isDelisted')]
    return [name for _, name in sorted(vol, reverse=True)[:n]]


def targets(outcomes, perps):
    """Subscriptions wanted: outcome books and trades, and book, trades and context for each perp in use."""
    subs = set()
    for oid, (perp, _) in outcomes.items():
        subs.add(('l2Book', f'#{10 * oid}'))
        subs.add(('trades', f'#{10 * oid}'))
        subs.add(('trades', f'#{10 * oid + 1}'))
        subs.add(('activeAssetCtx', perp))
    for p in perps:
        subs.update({('l2Book', p), ('trades', p), ('activeAssetCtx', p)})
    return subs


def dir_name(coin):
    return coin.replace(':', '_').replace('#', 'o')


class Recorder:
    def __init__(self, data_dir, n_perps=20, levels=10, ttl_days=14, meta_every=300, perps_every=21600):
        self.root = Path(data_dir)
        self.writers = {k: MarketDataWriter(self.root / k) for k in KINDS}
        self.n_perps, self.levels, self.ttl_days = n_perps, levels, ttl_days
        self.meta_every, self.perps_every = meta_every, perps_every
        self.outcomes, self.perps, self.subs = {}, [], set()
        self.books, self.ctxs, self.last = {}, {}, {}
        self.pending_settle = {}
        self.stats = dict(msgs=0, book=0, trade=0, ctx=0, settle=0, resubscribe=0)
        self.running = True

    def write(self, kind, coin, record, ts_ms=None):
        hour = datetime.fromtimestamp((ts_ms or time.time() * 1000) / 1000, tz=timezone.utc).strftime('%Y%m%d_%H')
        self.writers[kind].write_record(dir_name(coin), record, hour)

    def refresh_lists(self, now):
        if now - getattr(self, '_meta_at', 0) >= self.meta_every:
            self._meta_at = now
            fresh = price_outcomes(info({'type': 'outcomeMeta'}))
            for oid in set(self.outcomes) - set(fresh):
                self.pending_settle[oid] = now + 60
            if set(fresh) != set(self.outcomes):
                self.write('meta', 'outcomes', {'ts': int(now * 1000), 'outcomes': [o for _, o in fresh.values()]})
            self.outcomes = fresh
        if now - getattr(self, '_perps_at', 0) >= self.perps_every:
            self._perps_at = now
            self.perps = busiest_perps(self.n_perps)
            log.info('busiest perps: %s', ','.join(self.perps))
        for oid, due in list(self.pending_settle.items()):
            if now >= due:
                try:
                    res = info({'type': 'settledOutcome', 'outcome': oid})
                except Exception as exc:  # retried next pass
                    log.warning('settledOutcome %s: %s', oid, exc)
                    self.pending_settle[oid] = now + 300
                    continue
                if res:
                    self.write('settle', 'outcomes', {'ts': int(now * 1000), 'outcome': oid, **res})
                    self.stats['settle'] += 1
                    del self.pending_settle[oid]
                elif now - due > 3600:
                    del self.pending_settle[oid]
                else:
                    self.pending_settle[oid] = now + 300

    async def sync_subscriptions(self, ws):
        want = targets(self.outcomes, self.perps)
        for kind, coin in sorted(want - self.subs):
            await ws.send(json.dumps({'method': 'subscribe', 'subscription': {'type': kind, 'coin': coin}}))
        for kind, coin in sorted(self.subs - want):
            await ws.send(json.dumps({'method': 'unsubscribe', 'subscription': {'type': kind, 'coin': coin}}))
        if want != self.subs:
            self.stats['resubscribe'] += 1
        self.subs = want

    def on_message(self, msg):
        ch, data = msg.get('channel'), msg.get('data')
        recv = int(time.time() * 1000)
        if ch == 'l2Book' and isinstance(data, dict):
            self.books[data.get('coin')] = data
        elif ch == 'trades' and isinstance(data, list):
            for t in data:
                coin = t.get('coin')
                self.write('trade', coin, {'ts': t.get('time'), 'recv': recv, 'coin': coin, 'side': t.get('side'), 'px': t.get('px'),
                                           'sz': t.get('sz'), 'tid': t.get('tid'), 'users': t.get('users')},
                           t.get('time'))
                self.stats['trade'] += 1
        elif ch == 'activeAssetCtx' and isinstance(data, dict):
            self.ctxs[data.get('coin')] = data.get('ctx') or {}

    def sample(self):
        now = int(time.time() * 1000)
        for coin, b in list(self.books.items()):
            levels = [lv[:self.levels] for lv in (b.get('levels') or [[], []])]
            key = ('book', coin)
            sig = json.dumps(levels, separators=(',', ':'))
            if self.last.get(key) != sig:
                self.last[key] = sig
                self.write('book', coin, {'ts': b.get('time') or now, 'recv': now, 'coin': coin,
                                          'bids': [(l['px'], l['sz'], l['n']) for l in levels[0]],
                                          'asks': [(l['px'], l['sz'], l['n']) for l in levels[1]]}, now)
                self.stats['book'] += 1
        for coin, c in list(self.ctxs.items()):
            rec = {k: c.get(k) for k in ('markPx', 'oraclePx', 'midPx', 'openInterest', 'funding', 'premium', 'dayNtlVlm')}
            key = ('ctx', coin)
            sig = json.dumps(rec, sort_keys=True)
            if self.last.get(key) != sig:
                self.last[key] = sig
                self.write('ctx', coin, {'ts': now, 'coin': coin, **rec}, now)
                self.stats['ctx'] += 1

    def flush(self):
        for w in self.writers.values():
            w.flush()

    def prune(self):
        cutoff = time.time() - self.ttl_days * 86400
        for f in self.root.glob('*/*/*.jsonl.gz'):
            if f.stat().st_mtime < cutoff:
                f.unlink()

    async def session(self):
        async with websockets.connect(WS_URL, ping_interval=None, open_timeout=15, close_timeout=2, max_size=2 ** 24) as ws:
            self.subs = set()
            last_msg = time.time()

            async def consume():
                nonlocal last_msg
                async for raw in ws:
                    last_msg = time.time()
                    self.stats['msgs'] += 1
                    try:
                        self.on_message(json.loads(raw))
                    except ValueError:
                        continue

            reader = asyncio.create_task(consume())
            try:
                tick = 0
                while self.running and not reader.done():
                    await asyncio.sleep(1)
                    tick += 1
                    now = time.time()
                    if tick % 5 == 1:
                        await asyncio.to_thread(self.refresh_lists, now)
                        await self.sync_subscriptions(ws)
                    self.sample()
                    if tick % 10 == 0:
                        self.flush()
                    if tick % 20 == 0:
                        await ws.send(json.dumps({'method': 'ping'}))
                    if tick % 3600 == 0:
                        self.prune()
                    if tick % 600 == 0:
                        log.info('stats %s subs %d outcomes %d', self.stats, len(self.subs), len(self.outcomes))
                    if now - last_msg > 30:
                        log.warning('no message for 30s, reconnecting')
                        break
                if reader.done():
                    reader.result()
            finally:
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)
                self.flush()

    async def run(self, duration=0):
        started, backoff = time.time(), 2
        self.prune()
        while self.running and not (duration and time.time() - started >= duration):
            try:
                if duration:
                    await asyncio.wait_for(self.session(), timeout=max(1, duration - (time.time() - started)))
                else:
                    await self.session()
                backoff = 2
            except asyncio.TimeoutError:
                break
            except Exception as exc:
                log.warning('session ended: %s: %s, retry in %ss', type(exc).__name__, exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)
        for w in self.writers.values():
            w.close_all()
        log.info('stopped, stats %s', self.stats)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--data-dir', required=True)
    ap.add_argument('--perps', type=int, default=20, help='number of busiest perps to record')
    ap.add_argument('--levels', type=int, default=10)
    ap.add_argument('--ttl-days', type=int, default=14)
    ap.add_argument('--duration', type=int, default=0, help='seconds to run, 0 = forever')
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
    if websockets is None:
        raise SystemExit('websockets is not installed')
    root = Path(a.data_dir)
    root.mkdir(parents=True, exist_ok=True)
    lock = acquire_process_lock(root / 'onchain_recorder.lock')
    rec = Recorder(root, n_perps=a.perps, levels=a.levels, ttl_days=a.ttl_days)

    def stop(*_):
        rec.running = False

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        asyncio.run(rec.run(a.duration))
    finally:
        lock.close()


if __name__ == '__main__':
    main()
