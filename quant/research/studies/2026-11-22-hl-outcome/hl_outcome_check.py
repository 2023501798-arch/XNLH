#!/usr/bin/env python3
"""Run the frozen check in SPEC.md on recorded Hyperliquid outcome markets.

    python hl_outcome_check.py --count               how many settled contracts are usable (allowed before the run)
    python hl_outcome_check.py --fetch-dvol           download Deribit DVOL hourly bars from 2026-11-09 on
    python hl_outcome_check.py                        the check itself, writes result.json next to the data

Nothing earlier than 2026-11-09 00:00 UTC is read, volatility look-back included (crypto seal).
"""
import argparse
import json
import math
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from quant.research import pm_data  # noqa: E402
from quant.research.pm_pricing import binary_above, realized_vol, touch_down, touch_up  # noqa: E402

SEAL_END = datetime(2026, 11, 9, tzinfo=timezone.utc)
ONCHAIN = ROOT / 'data/research/raw/hyperliquid/onchain'
DERIBIT = ROOT / 'data/research/raw/deribit'
DERIVED = ROOT / 'data/research/derived/hl_outcome_check'
HORIZONS = {'24h': 24 * 3600, '6h': 6 * 3600, '1h': 3600, '15m': 900}
STALE_S, DVOL_STALE_S = 10, 2 * 3600
LOOKBACK_MIN = 240
EDGE, STAKE, PER_CONTRACT, PER_EXPIRY, FEE = 0.02, 10.0, 30.0, 60.0, 0.0014
YEAR_S = 365 * 24 * 3600
SEED, BOOT = 20261108, 10000


def _fields(description):
    return dict(kv.split(':', 1) for kv in (description or '').split('|') if ':' in kv)


def contract_spec(o):
    """{oid, kind, underlying, target, expiry} for a price outcome, or None."""
    d = _fields(o.get('description'))
    name = o.get('name')
    if name == 'template:priceTouch':
        kind, under, target, when = 'touch', d.get('perp'), d.get('target'), d.get('time')
    elif name == 'template:binaryPrice':
        kind, under, target, when = 'above', d.get('perp'), d.get('threshold'), d.get('time')
    elif name == 'Recurring' and d.get('class') == 'priceBinary':
        kind, under, target, when = 'above', d.get('underlying'), d.get('targetPrice'), d.get('expiry')
    else:
        return None
    try:
        expiry = datetime.strptime(when, '%Y%m%d-%H%M').replace(tzinfo=timezone.utc)
        return {'oid': int(o['outcome']), 'kind': kind, 'underlying': under, 'target': float(target), 'expiry': expiry}
    except (TypeError, ValueError):
        return None


def _last(df, t_ms, col, stale_s=STALE_S):
    if df is None or df.empty:
        return None
    rows = df[df['ts'] <= t_ms]
    if rows.empty or t_ms - rows['ts'].iloc[-1] > stale_s * 1000:
        return None
    return rows.iloc[-1] if col is None else rows[col].iloc[-1]


def minute_closes(ctx, t_ms):
    """Mark price sampled at the end of each minute up to t, forward filled."""
    s = ctx[ctx['ts'] <= t_ms].set_index(pd.to_datetime(ctx.loc[ctx['ts'] <= t_ms, 'ts'], unit='ms', utc=True))['markPx']
    return s.resample('1min').last().ffill().dropna()


def vol(closes, minutes):
    """Realized vol over the last `minutes`; NaN when fewer than 80% of the minutes really traded."""
    tail = closes.iloc[-(minutes + 1):]
    if len(tail) < 0.8 * (minutes + 1):
        return float('nan')
    return realized_vol(tail.to_numpy(), minutes)


def dvol_at(dvol, t_ms):
    """Last hourly DVOL bar closed by t, as a fraction; None when absent or older than 2 hours."""
    if dvol is None or dvol.empty:
        return None
    done = dvol[dvol['ts'] + 3600 * 1000 <= t_ms]
    if done.empty or t_ms - (done['ts'].iloc[-1] + 3600 * 1000) > DVOL_STALE_S * 1000:
        return None
    return float(done['close'].iloc[-1]) / 100


def fair(kind, S, H, sigma, tau):
    if kind == 'above':
        return binary_above(S, H, sigma, tau)
    return touch_up(S, H, sigma, tau) if H > S else touch_down(S, H, sigma, tau)


def decision_rows(spec, ctx, book, label, dvol=None, listed_ms=None):
    """One row per horizon that passes every freshness rule in SPEC section 4."""
    rows, exp_ms = [], spec['expiry'].timestamp() * 1000
    for name, secs in HORIZONS.items():
        t_ms = exp_ms - secs * 1000
        if t_ms - LOOKBACK_MIN * 60000 < SEAL_END.timestamp() * 1000:
            continue
        if listed_ms is not None and t_ms < listed_ms:
            continue
        S = _last(ctx, t_ms, 'markPx')
        b = _last(book, t_ms, None)
        if S is None or b is None or not b['bids'] or not b['asks']:
            continue
        H = spec['target']
        if spec['kind'] == 'touch':
            seen = ctx[(ctx['ts'] <= t_ms) & (ctx['ts'] >= (listed_ms or 0))]['markPx']
            if seen.empty or seen.max() >= H >= seen.min():
                continue  # touched already, or no history to tell
        closes = minute_closes(ctx, t_ms)
        v60, v240 = vol(closes, 60), vol(closes, 240)
        main = dvol_at(dvol, t_ms) if spec['underlying'] in ('BTC', 'ETH') else v240
        if main is None or not math.isfinite(main):
            continue
        tau = secs / YEAR_S
        bid, ask = float(b['bids'][0][0]), float(b['asks'][0][0])
        row = {'oid': spec['oid'], 'kind': spec['kind'], 'underlying': spec['underlying'], 'horizon': name,
               'expiry': spec['expiry'].isoformat(), 'day': spec['expiry'].strftime('%Y-%m-%d'), 't_ms': t_ms,
               'S': float(S), 'H': H, 'bid': bid, 'ask': ask, 'bid_sz': float(b['bids'][0][1]),
               'ask_sz': float(b['asks'][0][1]), 'mid': (bid + ask) / 2, 'label': float(label),
               'p_main': fair(spec['kind'], S, H, main, tau)}
        for k, s in (('p_v60', v60), ('p_v240', v240)):
            row[k] = fair(spec['kind'], S, H, s, tau) if math.isfinite(s) else float('nan')
        rows.append(row)
    return rows


def _logit(p):
    p = np.clip(np.asarray(p, float), 1e-3, 1 - 1e-3)
    return np.log(p / (1 - p))


def logit_cluster(y, X, groups, iters=50):
    """Logistic regression by Newton steps; standard errors clustered by group (sandwich)."""
    X = np.column_stack([np.ones(len(y)), X])
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-X @ beta))
        H = X.T @ (X * (p * (1 - p))[:, None])
        step = np.linalg.solve(H, X.T @ (y - p))
        beta += step
        if np.max(np.abs(step)) < 1e-10:
            break
    p = 1 / (1 + np.exp(-X @ beta))
    bread = np.linalg.inv(X.T @ (X * (p * (1 - p))[:, None]))
    meat = np.zeros_like(bread)
    for g in np.unique(groups):
        s = (X[groups == g] * (y - p)[groups == g][:, None]).sum(0)
        meat += np.outer(s, s)
    G = len(np.unique(groups))
    se = np.sqrt(np.diag(bread @ meat @ bread) * G / max(G - 1, 1))
    return beta, se


def calibration(df, col='p_main'):
    d = df[np.isfinite(df[col])]
    y = d['label'].to_numpy()
    out = {'n': int(len(d)), 'days': int(d['day'].nunique()),
           'brier_market': float(np.mean((d['mid'] - y) ** 2)), 'brier_model': float(np.mean((d[col] - y) ** 2))}
    out['brier_gain'] = out['brier_market'] - out['brier_model']
    if len(d) >= 20 and d['day'].nunique() >= 2 and 0 < y.mean() < 1:
        lm = _logit(d['mid'])
        beta, se = logit_cluster(y, np.column_stack([lm, _logit(d[col]) - lm]), d['day'].to_numpy())
        out.update(increment=float(beta[2]), increment_t=float(beta[2] / se[2]) if se[2] > 0 else float('nan'))
    return out


def trades(df, col='p_main', edge=EDGE, fee=FEE):
    """Taker trades by the SPEC rule, in decision-time order, inside the per-contract and per-expiry caps."""
    used_c, used_e, out = {}, {}, []
    for r in df.sort_values('t_ms').itertuples():
        p = getattr(r, col)
        if not math.isfinite(p):
            continue
        buy, sell = p - r.ask, r.bid - p
        if max(buy, sell) <= edge:
            continue
        price, depth = (r.ask, r.ask_sz) if buy >= sell else (1 - r.bid, r.bid_sz)
        stake = min(STAKE, depth * price, PER_CONTRACT - used_c.get(r.oid, 0), PER_EXPIRY - used_e.get(r.expiry, 0))
        if stake <= 0 or price <= 0:
            continue
        won = r.label if buy >= sell else 1 - r.label
        units = stake / price
        out.append({'oid': r.oid, 'day': r.day, 'side': 'yes' if buy >= sell else 'no', 'stake': stake,
                    'pnl': units * (won - price - fee)})
        used_c[r.oid] = used_c.get(r.oid, 0) + stake
        used_e[r.expiry] = used_e.get(r.expiry, 0) + stake
    return pd.DataFrame(out, columns=['oid', 'day', 'side', 'stake', 'pnl'])


def trading(df, col='p_main', edge=EDGE, fee=FEE, all_days=None):
    t = trades(df, col, edge, fee)
    days = sorted(all_days if all_days is not None else df['day'].unique())
    daily = t.groupby('day')['pnl'].sum().reindex(days, fill_value=0.0)
    out = {'trades': int(len(t)), 'days': len(days), 'pnl_total': float(daily.sum()),
           'pnl_daily_mean': float(daily.mean()) if len(daily) else float('nan')}
    if len(daily) >= 2:
        rng = np.random.default_rng(SEED)
        boots = rng.choice(daily.to_numpy(), size=(BOOT, len(daily))).mean(1)
        half = len(daily) // 2
        out.update(boot_lo=float(np.quantile(boots, 0.025)), first_half=float(daily.iloc[:half].mean()),
                   second_half=float(daily.iloc[half:].mean()))
    return out


def verdict(cal, trd):
    cal_ok = cal.get('increment', 0) > 0 and cal.get('increment_t', 0) >= 2
    trd_ok = (trd.get('pnl_daily_mean', 0) > 0 and trd.get('boot_lo', -1) > 0
              and trd.get('first_half', 0) > 0 and trd.get('second_half', 0) > 0)
    return {'calibration_pass': bool(cal_ok), 'trading_pass': bool(trd_ok)}


def settled(root):
    """{oid: (spec, label, settled_ms)} for contracts that expired on or after the seal end."""
    out = {}
    for path in sorted((Path(root) / 'settle' / 'outcomes').glob('*.jsonl.gz')):
        for rec in pm_data._lines(path):
            spec = contract_spec(rec.get('spec') or {})
            if spec and spec['expiry'] >= SEAL_END and rec.get('settleFraction') is not None:
                out[spec['oid']] = (spec, float(rec['settleFraction']), rec['ts'])
    return out


def first_seen(root):
    seen = {}
    for path in sorted((Path(root) / 'meta' / 'outcomes').glob('*.jsonl.gz')):
        if path.name[:8] < SEAL_END.strftime('%Y%m%d'):
            continue
        for rec in pm_data._lines(path):
            for o in rec.get('outcomes', []):
                seen.setdefault(int(o['outcome']), rec['ts'])
    return seen


def load_dvol(currency):
    files = sorted(DERIBIT.glob(f'dvol_{currency}_*.json'))
    rows = [r for f in files for r in json.loads(f.read_text())]
    df = pd.DataFrame(rows, columns=['ts', 'open', 'high', 'low', 'close']).drop_duplicates('ts')
    return df.sort_values('ts').reset_index(drop=True)


def fetch_dvol(currency, start, end):
    if start < SEAL_END:
        raise SystemExit('refusing to fetch before 2026-11-09 00:00 UTC (crypto seal)')
    rows, hi = [], int(end.timestamp() * 1000)
    lo = int(start.timestamp() * 1000)
    while hi > lo:
        url = ('https://www.deribit.com/api/v2/public/get_volatility_index_data'
               f'?currency={currency}&start_timestamp={lo}&end_timestamp={hi}&resolution=3600')
        with urllib.request.urlopen(url, timeout=30) as r:
            res = json.load(r)['result']
        rows += [x for x in res['data'] if x[0] >= lo]
        if not res.get('continuation') or res['continuation'] >= hi:
            break
        hi = res['continuation']
    rows = sorted({r[0]: r for r in rows}.values())
    DERIBIT.mkdir(parents=True, exist_ok=True)
    path = DERIBIT / f'dvol_{currency}_{start:%Y%m%d}_{end:%Y%m%d}.json'
    path.write_text(json.dumps(rows))
    print(f'{path}: {len(rows)} bars')


def run(root):
    contracts, seen = settled(root), first_seen(root)
    dvol = {c: load_dvol(c) for c in ('BTC', 'ETH')}
    rows = []
    for oid, (spec, label, _) in contracts.items():
        lo = max(spec['expiry'] - timedelta(hours=24, minutes=LOOKBACK_MIN + 5), SEAL_END)
        ctx = pm_data.load('ctx', spec['underlying'], lo, spec['expiry'], root)
        book = pm_data.load('book', f'#{10 * oid}', lo, spec['expiry'], root)
        if ctx.empty or book.empty:
            continue
        rows += decision_rows(spec, ctx, book, label, dvol.get(spec['underlying']), seen.get(oid))
    df = pd.DataFrame(rows)
    days = sorted({s['expiry'].strftime('%Y-%m-%d') for s, _, _ in contracts.values()})
    result = {'contracts_settled': len(contracts), 'contracts_used': int(df['oid'].nunique()) if len(df) else 0,
              'rows': len(df)}
    if len(df):
        result['main'] = {'calibration': calibration(df), 'trading': trading(df, all_days=days)}
        result['main']['verdict'] = verdict(result['main']['calibration'], result['main']['trading'])
        result['by_kind_horizon'] = {f'{k}/{h}': calibration(g) for (k, h), g in df.groupby(['kind', 'horizon'])}
        result['sensitivity'] = {
            **{f'vol_{c}': calibration(df, f'p_{c}') for c in ('v60', 'v240')},
            **{f'edge_{e}': trading(df, edge=e, all_days=days) for e in (0.01, 0.04)}}
    DERIVED.mkdir(parents=True, exist_ok=True)
    df.to_csv(DERIVED / 'rows.csv', index=False)
    (DERIVED / 'result.json').write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(json.dumps(result.get('main', result), indent=2, ensure_ascii=False))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(ONCHAIN))
    ap.add_argument('--count', action='store_true')
    ap.add_argument('--fetch-dvol', action='store_true')
    a = ap.parse_args(argv)
    if a.count:
        c = settled(a.root)
        days = {s['expiry'].strftime('%Y-%m-%d') for s, _, _ in c.values()}
        print(f'settled contracts usable: {len(c)} over {len(days)} days (need 200 over 10)')
        return 0
    if a.fetch_dvol:
        end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        for cur in ('BTC', 'ETH'):
            fetch_dvol(cur, SEAL_END, end)
        return 0
    run(a.root)
    return 0


if __name__ == '__main__':
    sys.exit(main())
