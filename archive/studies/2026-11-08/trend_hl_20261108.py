#!/usr/bin/env python3
"""C-20261108-TREND: multi-horizon time-series momentum on Hyperliquid perps. Spec: trend_hl_20261108.md (frozen first).

    python quant/research/trend_hl_20261108.py --data <dir with candles/ and funding/> --out <dir>

Input is the read-only download (daily candles and hourly funding), already cut at 2026-09-29 12:00 UTC.
"""
import argparse
import glob
import json
import os

import numpy as np
import pandas as pd

START, SPLIT, END = pd.Timestamp('2024-01-01'), pd.Timestamp('2025-07-01'), pd.Timestamp('2026-09-28')
LOOKBACKS = (20, 60, 120)
TARGET_VOL, CAP, TOP, MIN_HISTORY = 0.40, 2.0, 20, 150
COST = 0.00065


def load(data):
    close, notional, funding = {}, {}, {}
    for path in glob.glob(os.path.join(data, 'candles', '*.json')):
        coin = os.path.basename(path)[:-5]
        rows = json.load(open(path))
        if not rows:
            continue
        idx = pd.to_datetime([r['t'] for r in rows], unit='ms').normalize()
        c = pd.Series([float(r['c']) for r in rows], index=idx)
        close[coin] = c[~c.index.duplicated(keep='last')]
        v = pd.Series([float(r['v']) * float(r['c']) for r in rows], index=idx)
        notional[coin] = v[~v.index.duplicated(keep='last')]
    for path in glob.glob(os.path.join(data, 'funding', '*.json')):
        coin = os.path.basename(path)[:-5]
        rows = json.load(open(path))
        if rows:
            s = pd.Series([float(r['fundingRate']) for r in rows], index=pd.to_datetime([r['time'] for r in rows], unit='ms'))
            funding[coin] = s.groupby(s.index.normalize()).sum()
    close = pd.DataFrame(close).sort_index()
    notional = pd.DataFrame(notional).reindex(close.index)
    funding = pd.DataFrame(funding).reindex(index=close.index, columns=close.columns)
    return close, notional, funding


def universes(close, notional):
    months = pd.date_range(START, END, freq='MS')
    out = {}
    for m in months:
        hist = close[close.index < m]
        ok = hist.notna().sum() >= MIN_HISTORY
        last = hist.iloc[-1].notna() if len(hist) else ok
        vol = notional[(notional.index < m) & (notional.index >= m - pd.Timedelta(days=90))].median()
        cand = vol[ok & last].dropna().sort_values(ascending=False)
        out[m] = list(cand.index[:TOP])
    return out


def run(close, notional, funding, signal_fn):
    ret = close.pct_change(fill_method=None)
    sigma = ret.rolling(60, min_periods=40).std() * np.sqrt(365)
    unis = universes(close, notional)
    days = close.index[(close.index >= START - pd.Timedelta(days=1)) & (close.index < END)]
    prev = pd.Series(0.0, index=close.columns)
    rows = []
    for t in days:
        nxt = t + pd.Timedelta(days=1)
        if nxt not in close.index or nxt > END:
            break
        uni = unis.get(pd.Timestamp(nxt.year, nxt.month, 1), [])
        w = pd.Series(0.0, index=close.columns)
        live = [c for c in uni if np.isfinite(close.at[t, c]) and np.isfinite(close.at[nxt, c]) and np.isfinite(sigma.at[t, c])]
        for c in live:
            s = signal_fn(close[c], t)
            if s is None:
                continue
            w[c] = np.clip(s * TARGET_VOL / sigma.at[t, c], -CAP, CAP) / max(len(uni), 1)
        r = ret.loc[nxt].fillna(0.0)
        f = funding.loc[nxt].fillna(0.0)
        gross = float((w * r).sum())
        cost = COST * float((w - prev).abs().sum())
        fund = float((w * f).sum())
        rows.append(dict(day=nxt, gross=gross, cost=cost, funding=fund, net=gross - cost - fund, exposure=float(w.abs().sum()),
                         n=len(live)))
        prev = w
    return pd.DataFrame(rows).set_index('day')


def momentum(c, t):
    hist = c[c.index <= t]
    if len(hist) <= max(LOOKBACKS) or not np.isfinite(hist.iloc[-1]):
        return None
    signs = []
    for n in LOOKBACKS:
        past = hist.iloc[-1 - n]
        if not np.isfinite(past):
            return None
        signs.append(np.sign(hist.iloc[-1] / past - 1))
    return float(np.mean(signs))


def long_only(c, t):
    return 1.0 if np.isfinite(c[c.index <= t].iloc[-1]) else None


def metrics(x):
    eq = (1 + x).cumprod()
    dd = (eq / eq.cummax() - 1).min()
    sharpe = x.mean() / x.std() * np.sqrt(365) if x.std() > 0 else float('nan')
    return dict(days=len(x), ann_return=float(eq.iloc[-1] ** (365 / len(x)) - 1), sharpe=float(sharpe), max_dd=float(dd))


def fmt(m):
    return f"days {m['days']} ann {m['ann_return'] * 100:+.1f}% sharpe {m['sharpe']:+.2f} maxDD {m['max_dd'] * 100:.1f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    close, notional, funding = load(a.data)
    trend = run(close, notional, funding, momentum)
    base = run(close, notional, funding, long_only)
    trend.to_csv(os.path.join(a.out, 'trend_daily.csv'))
    base.to_csv(os.path.join(a.out, 'long_only_daily.csv'))
    lines = [f'# C-20261108-TREND  coins with candles {close.shape[1]}  funding series {funding.notna().any().sum()}']
    res = {}
    for name, d in (('trend', trend), ('long_only', base)):
        for half, part in (('early', d[d.index < SPLIT]), ('late', d[d.index >= SPLIT]), ('all', d)):
            m = metrics(part.net)
            res[(name, half)] = m
            lines.append(f'{name:9} {half:5} {fmt(m)}  gross sharpe {metrics(part.gross)["sharpe"]:+.2f}  cost/yr {part.cost.mean() * 365 * 100:.2f}%  '
                         f'funding/yr {part.funding.mean() * 365 * 100:+.2f}%  avg exposure {part.exposure.mean():.2f}  avg coins {part.n.mean():.1f}')
        yearly = d.net.groupby(d.index.year).apply(lambda x: (1 + x).prod() - 1)
        lines.append(f'{name:9} by year: ' + '  '.join(f'{y} {v * 100:+.1f}%' for y, v in yearly.items()))
    late = trend.index >= SPLIT
    corr = float(np.corrcoef(trend.net[late], base.net[late])[0, 1])
    ok = [res[('trend', 'late')]['sharpe'] >= 0.5, res[('trend', 'early')]['sharpe'] > 0, corr < 0.5,
          res[('trend', 'late')]['max_dd'] >= res[('long_only', 'late')]['max_dd']]
    lines.append(f'\n## 判定\nlate sharpe>=0.5 {ok[0]}  early sharpe>0 {ok[1]}  late corr with long-only {corr:+.2f} (<0.5 {ok[2]})  '
                 f'late maxDD not worse {ok[3]}  => {"PASS" if all(ok) else "FAIL"}')
    text = '\n'.join(lines)
    open(os.path.join(a.out, 'report.txt'), 'w', encoding='utf-8').write(text + '\n')
    print(text)


if __name__ == '__main__':
    main()
