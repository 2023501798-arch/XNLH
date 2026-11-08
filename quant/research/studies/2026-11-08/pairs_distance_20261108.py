#!/usr/bin/env python3
"""C-20261108-PAIRS: same-sector distance-method pairs on US stock perps. Spec: pairs_distance_20261108.md (frozen first).

    python quant/research/pairs_distance_20261108.py --sealed <sealed dir> --out <dir>

Read-only on the sealed copy. Writes trades.csv and report.txt.
"""
import argparse
import itertools
import os
import sqlite3
import sys
from datetime import date

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'quant')]

from quant.backtest.presets import BREAKOUT_V20  # noqa: E402
from quant.trading.signal_builder import classify_session, is_us_daylight_saving  # noqa: E402
from quant.universe.taxonomy import CLUSTERS  # noqa: E402

SEAL = '2026-09-29 12:00:00'
SPLIT = date(2026, 7, 1)
DROP_CLUSTERS = {'MISC', 'BEAR_HEDGE', 'RATE_SENSITIVE', 'INSURANCE_HOLDING', 'KOREA'}
DROP_SYMBOLS = {'SOXL', 'SOXS', 'SQQQ', 'TZA', 'UVXY', 'TMF', 'TBT', 'KORU', 'MUU'}
VERSIONS = {'D': dict(daily=True, form=40, trade=10), 'H': dict(daily=False, form=20, trade=5)}
LEG = (BREAKOUT_V20.get('fee_taker') or BREAKOUT_V20.get('fee', 0)) + BREAKOUT_V20.get('slippage', 0)
COST = 4 * LEG
TOP = 5


def universe():
    member = {}
    for cid, c in CLUSTERS.items():
        if cid in DROP_CLUSTERS:
            continue
        for s in c['symbols']:
            base = s.replace('USDT', '')
            if base in DROP_SYMBOLS or classify_session(base) != 'US':
                continue
            member.setdefault(base, set()).add(cid)
    return member


def session_bars(sealed, symbols):
    con = sqlite3.connect(f"file:{os.path.join(sealed, 'alpha_os.db')}?mode=ro", uri=True)
    q = f"SELECT symbol, ts, open, close FROM ohlcv_1h WHERE symbol IN ({','.join('?' * len(symbols))}) AND ts < ?"
    df = pd.read_sql(q, con, params=[*symbols, SEAL])
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.drop_duplicates(['symbol', 'ts'], keep='last')
    df['day'] = df['ts'].dt.date
    dst = {d: is_us_daylight_saving(d) for d in df['day'].unique()}
    first = df['day'].map(lambda d: 13 if dst[d] else 14)
    hour = df['ts'].dt.hour
    df = df[(df['ts'].dt.weekday < 5) & (hour >= first) & (hour <= first + 6)]
    return df


def price_points(df, daily):
    if daily:
        last = df.groupby('day')['ts'].transform('max')
        df = df[df['ts'] == last]
    close = df.pivot(index='ts', columns='symbol', values='close').sort_index()
    opn = df.pivot(index='ts', columns='symbol', values='open').reindex(close.index)
    return close, opn


def run_pair(a, b, close, opn, fi, ti):
    """fi: formation row indices, ti: trading row indices (positions in close)."""
    ca, cb = close[a].to_numpy(), close[b].to_numpy()
    oa, ob = opn[a].to_numpy(), opn[b].to_numpy()
    base_a, base_b = ca[fi[0]], cb[fi[0]]
    s = ca / base_a - cb / base_b
    mu, sd = s[fi].mean(), s[fi].std(ddof=1)
    if not np.isfinite(sd) or sd <= 0:
        return []
    trades, pos, last = [], None, ti[-1]
    for k, t in enumerate(ti):
        if not np.isfinite(s[t]):
            continue
        z = (s[t] - mu) / sd
        nxt = ti[k + 1] if k + 1 < len(ti) else None
        if pos is None:
            if abs(z) > 2 and nxt is not None and np.isfinite(oa[nxt]) and np.isfinite(ob[nxt]):
                pos = dict(sign=np.sign(z), i=nxt, pa=oa[nxt], pb=ob[nxt])
        elif t >= pos['i'] and np.sign(s[t] - mu) != pos['sign']:
            if nxt is not None and np.isfinite(oa[nxt]) and np.isfinite(ob[nxt]):
                trades.append(close_trade(pos, oa[nxt], ob[nxt], 'cross', close.index[nxt]))
            else:
                trades.append(close_trade(pos, ca[t], cb[t], 'cross_end', close.index[t]))
            pos = None
    if pos is not None:
        j = max(i for i in ti if np.isfinite(ca[i]) and np.isfinite(cb[i]))
        trades.append(close_trade(pos, ca[j], cb[j], 'period_end', close.index[j]))
    for tr in trades:
        tr.update(a=a, b=b)
    return trades


def close_trade(pos, xa, xb, why, when):
    ra, rb = xa / pos['pa'] - 1, xb / pos['pb'] - 1
    gross = -pos['sign'] * (ra - rb)  # z > 0: A rich, short A long B
    return dict(gross=gross, net=gross - COST, exit=why, exit_time=str(when), entry_row=int(pos['i']))


def backtest(close, opn, member, version):
    cfg = VERSIONS[version]
    days = pd.Series(close.index.date)
    uniq = sorted(days.unique())
    rows_by_day = {d: np.flatnonzero(days.to_numpy() == d) for d in uniq}
    syms = [s for s in close.columns if s in member]
    same = [(a, b) for a, b in itertools.combinations(sorted(syms), 2) if member[a] & member[b]]
    cross = [(a, b) for a, b in itertools.combinations(sorted(syms), 2) if not member[a] & member[b]]
    out, start = [], 0
    while start + cfg['form'] < len(uniq):
        fdays, tdays = uniq[start:start + cfg['form']], uniq[start + cfg['form']:start + cfg['form'] + cfg['trade']]
        fi = np.concatenate([rows_by_day[d] for d in fdays])
        ti = np.concatenate([rows_by_day[d] for d in tdays])
        form = close.iloc[fi]
        ok = [s for s in syms if form[s].notna().all() and np.isfinite(close[s].iloc[ti[0]])]
        norm = form[ok] / form[ok].iloc[0]
        for group, pairs in (('same', same), ('cross', cross)):
            cand = [(a, b) for a, b in pairs if a in norm and b in norm]
            if not cand:
                continue
            ssd = [((norm[a] - norm[b]) ** 2).sum() for a, b in cand]
            for (a, b) in [cand[i] for i in np.argsort(ssd)[:TOP]]:
                for tr in run_pair(a, b, close, opn, fi, ti):
                    out.append(dict(version=version, group=group, period=str(tdays[0]),
                                    half='early' if tdays[0] < SPLIT else 'late', **tr))
        start += cfg['trade']
    return out


def stats(x):
    x = np.asarray(x, float)
    if len(x) < 3:
        return f'n={len(x)}'
    t = x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))
    return f'n={len(x):4d} net {x.mean() * 100:+.3f}% t {t:+.2f} win {(x > 0).mean():.0%}'


def report(tr):
    lines = [f'# C-20261108-PAIRS  cost per pair round trip {COST * 100:.3f}%  trades {len(tr)}']
    for (v, g), part in tr.groupby(['version', 'group']):
        lines.append(f'\n## {v} {g}  gross mean {part.gross.mean() * 100:+.3f}%  periods {part.period.nunique()}')
        for h in ('early', 'late'):
            p = part[part.half == h]
            lines.append(f'{h:5}  {stats(p.net)}')
        per = part.groupby('period').net.mean()
        lines.append('per period: ' + '  '.join(f'{k[5:]} {v * 100:+.2f}' for k, v in per.items()))
        lines.append('exits: ' + ', '.join(f'{k} {v}' for k, v in part.exit.value_counts().items()))
    lines.append('\n## 判定')
    for v in VERSIONS:
        s = tr[(tr.version == v) & (tr.group == 'same')]
        c = tr[(tr.version == v) & (tr.group == 'cross')]
        late, early = s[s.half == 'late'].net, s[s.half == 'early'].net
        t = late.mean() / (late.std(ddof=1) / np.sqrt(len(late))) if len(late) > 2 else float('nan')
        ok = [late.mean() > 0 and t >= 2.3, early.mean() > 0, late.mean() > c[c.half == 'late'].net.mean()]
        lines.append(f'{v}: late>0&t>=2.3 {ok[0]}  early>0 {ok[1]}  beats cross {ok[2]}  => {"PASS" if all(ok) else "FAIL"}')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sealed', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    member = universe()
    bars = session_bars(a.sealed, sorted(member))
    print(f'symbols wanted {len(member)} with bars {bars.symbol.nunique()}', flush=True)
    rows = []
    for v, cfg in VERSIONS.items():
        close, opn = price_points(bars, cfg['daily'])
        rows += backtest(close, opn, member, v)
        print(f'{v}: points {len(close)} trades so far {len(rows)}', flush=True)
    tr = pd.DataFrame(rows)
    tr.to_csv(os.path.join(a.out, 'trades.csv'), index=False)
    text = report(tr)
    open(os.path.join(a.out, 'report.txt'), 'w', encoding='utf-8').write(text + '\n')
    print(text)


if __name__ == '__main__':
    main()
