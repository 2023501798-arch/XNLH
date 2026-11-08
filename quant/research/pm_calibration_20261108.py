#!/usr/bin/env python3
"""C-20261108-PMCAL: calibration of Polymarket daily crypto up-or-down markets. Spec: pm_calibration_20261108.md (frozen first).

    python quant/research/pm_calibration_20261108.py --data <dir with btc/ and eth/> --out <report.txt>

Each series directory holds markets.jsonl and prices/<slug>.json, as written by the read-only downloader.
"""
import argparse
import json
import os
from datetime import datetime, timezone

import numpy as np

SEAL = datetime(2026, 9, 29, 12, tzinfo=timezone.utc).timestamp()
SPLIT = datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()
CHECKS = (12, 6, 1)
COSTS = (0.01, 0.02)


def load(series_dir):
    rows = []
    for line in open(os.path.join(series_dir, 'markets.jsonl'), encoding='utf-8'):
        m = json.loads(line)
        end = datetime.fromisoformat(m['end'].replace('Z', '+00:00')).timestamp()
        names, prices = json.loads(m['outcomes']), json.loads(m['outcome_prices'])
        if end >= SEAL or names[0].lower() != 'up' or sorted(prices) != ['0', '1']:
            continue
        path = os.path.join(series_dir, 'prices', m['slug'] + '.json')
        if not os.path.exists(path):
            continue
        hist = json.load(open(path))
        rows.append(dict(slug=m['slug'], end=end, up=1 if prices[0] == '1' else 0,
                         t=np.array([h['t'] for h in hist], float), p=np.array([h['p'] for h in hist], float)))
    return rows


def price_at(r, hours):
    target = r['end'] - hours * 3600
    ok = (r['t'] <= target) & (r['t'] >= target - 1800)
    return r['p'][ok][-1] if ok.any() else None


def slope(p, y):
    x = np.column_stack([np.ones_like(p), p])
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    e = y - x @ beta
    bread = np.linalg.inv(x.T @ x)
    meat = (x * e[:, None]).T @ (x * e[:, None])  # one market per day: each market is its own cluster
    se = np.sqrt(np.diag(bread @ meat @ bread) * len(y) / (len(y) - 2))
    return beta[1], se[1]


def tstat(v):
    v = np.asarray(v, float)
    return (v.mean(), v.mean() / (v.std(ddof=1) / np.sqrt(len(v)))) if len(v) > 2 else (float('nan'), float('nan'))


def section(name, rows, hours):
    pts = [(price_at(r, hours), r['up'], r['end']) for r in rows]
    pts = [x for x in pts if x[0] is not None]
    out = [f'\n## {name} {hours}h before end: markets {len(pts)} of {len(rows)}']
    for half, keep in (('early', lambda e: e < SPLIT), ('late', lambda e: e >= SPLIT), ('all', lambda e: True)):
        sel = [(p, y) for p, y, e in pts if keep(e)]
        if len(sel) < 10:
            out.append(f'{half:5} n={len(sel)}')
            continue
        p, y = np.array(sel).T
        b, se = slope(p, y)
        rule = {}
        for c in COSTS:
            pnl = [y_ - p_ - c if p_ >= 0.75 else (1 - y_) - (1 - p_) - c for p_, y_ in sel if p_ >= 0.75 or p_ <= 0.25]
            rule[c] = (len(pnl), *tstat(pnl))
        out.append(f'{half:5} n={len(sel)} up-rate {y.mean():.3f} mean price {p.mean():.3f}  slope b {b:.3f} se {se:.3f} t(b-1) {(b - 1) / se:+.2f}  '
                   + '  '.join(f'rule cost {c}: n={n} pnl {m:+.4f} t {t:+.2f}' for c, (n, m, t) in rule.items()))
        if half == 'all':
            bins = np.minimum((p * 10).astype(int), 9)
            out.append('deciles: ' + '  '.join(f'{k / 10:.1f}+ {p[bins == k].mean():.2f}->{y[bins == k].mean():.2f}/{(bins == k).sum()}'
                                               for k in range(10) if (bins == k).any()))
    return out, pts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    lines = ['# C-20261108-PMCAL']
    verdict = {}
    for name in ('btc', 'eth'):
        d = os.path.join(a.data, name)
        if not os.path.isdir(d):
            continue
        rows = load(d)
        lines.append(f'\n# {name}: usable markets {len(rows)}')
        for h in CHECKS:
            sec, pts = section(name, rows, h)
            lines += sec
            if name == 'btc' and h == 6:
                verdict = {half: [(p, y) for p, y, e in pts if (e >= SPLIT) == (half == 'late')] for half in ('early', 'late')}
    if verdict:
        res = {}
        for half, sel in verdict.items():
            p, y = np.array(sel).T
            res[half] = slope(p, y)
        late_b, late_se = res['late']
        bias = late_b > 1 and (late_b - 1) / late_se >= 2 and res['early'][0] > 1
        pnl = [y_ - p_ - 0.02 if p_ >= 0.75 else (1 - y_) - (1 - p_) - 0.02 for p_, y_ in verdict['late'] if p_ >= 0.75 or p_ <= 0.25]
        m, t = tstat(pnl)
        lines.append(f'\n## 判定\n冷门偏差: late b {late_b:.3f} t(b-1) {(late_b - 1) / late_se:+.2f}, early b {res["early"][0]:.3f} => {"成立" if bias else "不成立"}')
        lines.append(f'交易规则 (6h, cost 0.02, late): n={len(pnl)} pnl {m:+.4f} t {t:+.2f} => {"可行" if m > 0 and t >= 2 else "不可行"}')
    text = '\n'.join(lines)
    open(a.out, 'w', encoding='utf-8').write(text + '\n')
    print(text)


if __name__ == '__main__':
    main()
