"""Read-only observations for the panel: account, recorder, live outcomes, data freshness, services.

Every section is built on its own; a section that cannot be read says so and the others still show.
Nothing here writes, holds a key or places an order.
"""
import gzip
import json
import os
import subprocess
import time
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

INFO_URL = 'https://api.hyperliquid.xyz/info'
SERVICES = ('xnlh-dashboard', 'xnlh-market-collector', 'xnlh-onchain-recorder')
PRICE_NAMES = ('template:binaryPrice', 'template:priceTouch', 'Recurring')


def section(build, *args):
    try:
        return {'ok': True, **build(*args)}
    except Exception as error:  # one unreadable part must not blank the page
        return {'ok': False, 'error': f'{type(error).__name__}: {error}'[:200]}


def _info(body, timeout=8):
    req = urllib.request.Request(INFO_URL, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def account(address, start_equity, fetch=_info):
    """Perp margin plus spot USDC of the public address. Outcome balances sit in spot as +<encoding>."""
    if not address:
        return {'configured': False}
    perp = fetch({'type': 'clearinghouseState', 'user': address})
    spot = fetch({'type': 'spotClearinghouseState', 'user': address})
    perp_value = float(perp['marginSummary']['accountValue'])
    usdc_rows = [b for b in spot.get('balances', []) if b.get('coin') == 'USDC']
    usdc = sum(float(b['total']) for b in usdc_rows)
    usdc_free = sum(float(b['total']) - float(b.get('hold') or 0) for b in usdc_rows)
    outcomes = [b for b in spot.get('balances', []) if str(b.get('coin', '')).startswith('+') and float(b.get('total', 0))]
    positions = [p['position'] for p in perp.get('assetPositions', []) if float(p['position'].get('szi', 0))]
    open_orders = fetch({'type': 'openOrders', 'user': address})
    equity = perp_value + usdc
    out = {'configured': True, 'equity': equity, 'perp_value': perp_value, 'spot_usdc': usdc,
           'withdrawable': float(perp.get('withdrawable', 0)) + usdc_free, 'perp_positions': len(positions),
           'outcome_positions': len(outcomes), 'open_orders': len(open_orders or [])}
    if start_equity:
        out['stop_room'] = equity - (start_equity - 200.0)
    return out


def _last_line(path):
    """Last complete JSON line of a gzip file whose final member may still be half written."""
    last = None
    try:
        with gzip.open(path, 'rt') as fh:
            for line in fh:
                try:
                    last = json.loads(line)
                except ValueError:
                    break
    except (EOFError, OSError, zlib.error):
        pass
    return last


def _hours(now, back):
    return [(now - timedelta(hours=h)).strftime('%Y%m%d_%H') for h in range(back)]


def _newest(folder, hours):
    for hour in hours:
        path = folder / f'{hour}.jsonl.gz'
        if path.exists():
            return path
    return None


def recorder(root, now):
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError('录制目录不存在')
    hours = _hours(now, 48)
    meta_file = _newest(root / 'meta' / 'outcomes', hours)
    meta = _last_line(meta_file) if meta_file else None
    newest = 0.0
    today = now.strftime('%Y%m%d')
    files, size = 0, 0
    for kind in ('book', 'trade', 'ctx'):
        for path in (root / kind).glob(f'*/{today}_*.jsonl.gz'):
            st = path.stat()
            files += 1
            size += st.st_size
            newest = max(newest, st.st_mtime)
    return {'outcomes_live': len(meta['outcomes']) if meta else 0, 'last_write_age_s': (now.timestamp() - newest) if newest else None,
            'today_files': files, 'today_mb': round(size / 1e6, 1)}


def _fields(description):
    return dict(kv.split(':', 1) for kv in (description or '').split('|') if ':' in kv)


def _dir(coin):
    return coin.replace(':', '_').replace('#', 'o')


def outcomes(root, now, limit=60):
    root = Path(root)
    hours = _hours(now, 48)
    meta_file = _newest(root / 'meta' / 'outcomes', hours)
    meta = _last_line(meta_file) if meta_file else None
    if not meta:
        raise FileNotFoundError('还没有合约清单')
    recent = hours[:3]
    marks, rows = {}, []
    for o in meta['outcomes']:
        if o.get('name') not in PRICE_NAMES:
            continue
        d = _fields(o.get('description'))
        under = d.get('perp') or d.get('underlying')
        target = d.get('threshold') or d.get('targetPrice') or d.get('target')
        expiry = d.get('time') or d.get('expiry')
        book_file = _newest(root / 'book' / _dir(f"#{10 * int(o['outcome'])}"), recent)
        book = _last_line(book_file) if book_file else None
        bid = float(book['bids'][0][0]) if book and book.get('bids') else None
        ask = float(book['asks'][0][0]) if book and book.get('asks') else None
        if under not in marks:
            ctx_file = _newest(root / 'ctx' / _dir(under), recent)
            ctx = _last_line(ctx_file) if ctx_file else None
            marks[under] = float(ctx['markPx']) if ctx and ctx.get('markPx') else None
        rows.append({'outcome': int(o['outcome']), 'kind': 'touch' if o['name'] == 'template:priceTouch' else 'above',
                     'underlying': under, 'target': float(target) if target else None, 'expiry': expiry,
                     'mark': marks[under], 'bid': bid, 'ask': ask, 'mid': (bid + ask) / 2 if bid is not None and ask is not None else None})
    rows.sort(key=lambda r: (r['expiry'] or '', r['underlying'] or ''))
    return {'count': len(rows), 'rows': rows[:limit]}


def _age(path, now):
    return now.timestamp() - path.stat().st_mtime if path and path.exists() else None


def _newest_file(folder, pattern):
    best = None
    for path in Path(folder).glob(pattern):
        if best is None or path.stat().st_mtime > best.stat().st_mtime:
            best = path
    return best


def data(data_dir, now):
    d = Path(data_dir)
    candles = _newest_file(d / 'candles_1m', 'BTC/*.csv.gz') or _newest_file(d / 'candles_1m', '*/*.csv.gz')
    hour = now.strftime('%Y%m%d_%H')
    prev = (now - timedelta(hours=1)).strftime('%Y%m%d_%H')
    collector = next((p for h in (hour, prev) for p in (d / 'trades').glob(f'*/{h}.jsonl.gz')), None)
    backup = _newest_file(d / 'backup', 'trading_log_daily_*.db.gz')
    return {'candles_1m_day': candles.name[:8] if candles else None, 'collector_age_s': _age(collector, now),
            'server_backup_age_s': _age(backup, now), 'local_pull_age_s': _age(d / 'last_local_pull', now)}


def services(run=subprocess.run):
    out = {}
    for name in SERVICES:
        try:
            out[name] = run(['systemctl', 'is-active', name], capture_output=True, text=True, timeout=5).stdout.strip() or 'unknown'
        except (OSError, subprocess.SubprocessError):
            out[name] = 'unknown'
    return {'units': out}


def overview(data_dir, address, start_equity, now=None, fetch=_info, run=subprocess.run):
    now = now or datetime.now(timezone.utc)
    onchain = Path(data_dir) / 'onchain'
    return {'generated_at': now.strftime('%Y-%m-%d %H:%M:%S'), 'server_time_ms': int(time.time() * 1000),
            'account': section(account, address, start_equity, fetch), 'recorder': section(recorder, onchain, now),
            'outcomes': section(outcomes, onchain, now), 'data': section(data, data_dir, now), 'services': section(services, run)}
