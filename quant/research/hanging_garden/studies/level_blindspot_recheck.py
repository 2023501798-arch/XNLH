#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复验: L2 采集 5→20 档后, "盘外成交"盲区补掉多少?
方法: 直接读原始分片(l2_market + trades), 逐标的 merge_asof 对齐,
      把成交价匹配到 L2 档位(1..5 与 1..20 两种口径), 对比切换前后窗口。
"""
from __future__ import annotations

import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent          # studies/
DATA = _HERE.parent / 'data'                 # hanging_garden/data
STALE_MS = 30_000
N_MAX = 20

WINDOWS = {
    'PRE (5档时代)': ('2026-09-20 12:00', '2026-09-21 09:00'),
    'POST(20档时代)': ('2026-09-21 12:00', '2026-09-22 09:00'),
}


def ms(s: str) -> int:
    return int(datetime.strptime(s, '%Y-%m-%d %H:%M')
               .replace(tzinfo=timezone.utc).timestamp() * 1000)


def shard_range(fname: str):
    dt = datetime.strptime(fname.split('.')[0], '%Y%m%d_%H').replace(tzinfo=timezone.utc)
    t = int(dt.timestamp() * 1000)
    return t, t + 3_600_000


def symbol_dirs(sub: str):
    return sorted(p for p in (DATA / sub).iterdir() if p.is_dir())


def load_l2_symbol(sym_dir: Path, lo: int, hi: int):
    ts_l, mid_l, b_l, a_l, nlev_l = [], [], [], [], []
    for f in sorted(sym_dir.glob('*.jsonl.gz')):
        a, b = shard_range(f.name)
        if b <= lo or a >= hi:
            continue
        with gzip.open(f, 'rt', encoding='utf-8') as fh:
            for line in fh:
                if '"l2_snapshot"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get('data_kind') != 'l2_snapshot':
                    continue
                ts = d.get('ts')
                mid = d.get('mid')
                if not isinstance(ts, int) or not (lo <= ts < hi) or mid is None:
                    continue
                bids = d.get('bids') or []
                asks = d.get('asks') or []
                bp = [p for p, _ in bids[:N_MAX]]
                ap = [p for p, _ in asks[:N_MAX]]
                ts_l.append(ts); mid_l.append(float(mid))
                b_l.append(bp); a_l.append(ap); nlev_l.append(len(bp))
    n = len(ts_l)
    B = np.full((n, N_MAX), np.nan); A = np.full((n, N_MAX), np.nan)
    for i, (bp, ap) in enumerate(zip(b_l, a_l)):
        B[i, :len(bp)] = bp
        A[i, :len(ap)] = ap
    df = pd.DataFrame({'ts': ts_l, 'mid': mid_l, 'nlev': nlev_l})
    for k in range(N_MAX):
        df[f'b{k+1}'] = B[:, k]
        df[f'a{k+1}'] = A[:, k]
    return df


def load_tr_symbol(sym_dir: Path, lo: int, hi: int):
    rows = []
    for f in sorted(sym_dir.glob('*.jsonl.gz')):
        a, b = shard_range(f.name)
        if b <= lo or a >= hi:
            continue
        with gzip.open(f, 'rt', encoding='utf-8') as fh:
            for line in fh:
                if '"trade"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get('data_kind') != 'trade':
                    continue
                ts = d.get('ts'); px = d.get('px'); side = d.get('side')
                if not isinstance(ts, int) or not (lo <= ts < hi) or not px or side not in ('A', 'B'):
                    continue
                rows.append((ts, float(px), side))
    return pd.DataFrame(rows, columns=['ts', 'px', 'side'])


def run_window(label: str, lo: int, hi: int) -> dict:
    tot_tr = tot_al = 0
    m5 = m20 = 0
    off5_beyond = off5_between = 0
    off20_beyond = off20_between = 0
    hist = np.zeros(N_MAX + 1, dtype=np.int64)
    lev_depth = []
    for sd in symbol_dirs('l2_market'):
        sym = sd.name
        td = DATA / 'trades' / sym
        if not td.is_dir():
            continue
        l2 = load_l2_symbol(sd, lo, hi)
        tr = load_tr_symbol(td, lo, hi)
        if l2.empty or tr.empty:
            continue
        lev_depth.append(float(l2['nlev'].mean()))
        tr = tr.sort_values('ts')
        l2 = l2.sort_values('ts')
        m = pd.merge_asof(tr, l2, on='ts', direction='backward', tolerance=STALE_MS)
        m = m[m['mid'].notna()]
        if m.empty:
            continue
        px = m['px'].to_numpy(float)
        is_buy = (m['side'] == 'A').to_numpy()
        lvl = np.zeros(len(m), dtype=int)
        for k in range(N_MAX):
            col = np.where(is_buy, m[f'b{k+1}'].to_numpy(float), m[f'a{k+1}'].to_numpy(float))
            hit = (lvl == 0) & np.isclose(px, col, rtol=1e-9)
            lvl[hit] = k + 1
        in5 = lvl >= 1
        in5 &= lvl <= 5
        in20 = lvl >= 1
        off5 = ~in5
        off20 = ~in20
        b5 = m['b5'].to_numpy(float); a5 = m['a5'].to_numpy(float)
        beyond5 = off5 & ((px < b5) | (px > a5))
        b20 = m['b20'].to_numpy(float); a20 = m['a20'].to_numpy(float)
        beyond20 = off20 & ((px < b20) | (px > a20))
        n = len(m)
        tot_tr += len(tr); tot_al += n
        m5 += int(in5.sum()); m20 += int(in20.sum())
        off5_beyond += int(beyond5.sum()); off5_between += int((off5 & ~beyond5).sum())
        off20_beyond += int(beyond20.sum()); off20_between += int((off20 & ~beyond20).sum())
        hist += np.bincount(lvl, minlength=N_MAX + 1)
        print(f"    {sym:<7} trades={len(tr):>7,} aligned={n:>7,} "
              f"match@5={in5.mean()*100:>6.2f}% match@20={in20.mean()*100:>6.2f}% "
              f"book_depth={l2['nlev'].mean():>5.1f}", flush=True)
    return dict(label=label, tot_tr=tot_tr, tot_al=tot_al, m5=m5, m20=m20,
                off5_beyond=off5_beyond, off5_between=off5_between,
                off20_beyond=off20_beyond, off20_between=off20_between,
                hist=hist, lev_depth=float(np.mean(lev_depth)) if lev_depth else 0.0)


def main() -> int:
    print('=' * 100)
    print('  L2 采集 5→20 档盲区复验 (切换 2026-09-21 ~10:07 UTC)')
    print('=' * 100)
    results = []
    for label, (a, b) in WINDOWS.items():
        print(f"\n--- {label}  {a} → {b} UTC ---")
        r = run_window(label, ms(a), ms(b))
        results.append(r)

    print('\n' + '=' * 100)
    print('  汇总 (口径: 对齐成功成交中, 成交价落在 L2 档位上的占比)')
    print('=' * 100)
    print(f"  {'窗口':<16}{'成交':>9}{'对齐':>9}{'账面深度':>9}"
          f"{'match@5':>10}{'match@20':>11}{'盘外@5':>10}{'盘外@20':>10}")
    for r in results:
        al = r['tot_al']
        print(f"  {r['label']:<16}{r['tot_tr']:>9,}{al:>9,}{r['lev_depth']:>9.1f}"
              f"{r['m5']/al*100:>9.2f}%{r['m20']/al*100:>10.2f}%"
              f"{(al-r['m5'])/al*100:>9.2f}%{(al-r['m20'])/al*100:>9.2f}%")

    print('\n  盘外成交拆分 (深于可见档 vs 落在档位之间):')
    for r in results:
        al = r['tot_al']
        o5 = al - r['m5']; o20 = al - r['m20']
        print(f"  {r['label']}:")
        print(f"    盘外@5  n={o5:>8,}  深于第5档 {r['off5_beyond']/max(o5,1)*100:>5.1f}%"
              f"  档位之间 {r['off5_between']/max(o5,1)*100:>5.1f}%")
        print(f"    盘外@20 n={o20:>8,}  深于第20档 {r['off20_beyond']/max(o20,1)*100:>5.1f}%"
              f"  档位之间 {r['off20_between']/max(o20,1)*100:>5.1f}%")

    print('\n  档位分布 (对齐成交的 %):')
    for r in results:
        al = r['tot_al']
        parts = [f"L{k}={r['hist'][k]/al*100:.2f}%" for k in range(1, N_MAX + 1) if r['hist'][k]]
        ln = ''
        for p in parts:
            ln += p + ' '
            if len(ln) > 88:
                print('   ', ln); ln = ''
        print('   ', ln)
        deep = sum(r['hist'][6:]) / al * 100
        print(f"    → 第6~20档合计 {deep:.2f}% | 盘外 {r['hist'][0]/al*100:.2f}%")

    if len(results) == 2:
        pre, post = results
        rec = (post['m20'] - post['m5']) / post['tot_al'] * 100
        print('\n' + '=' * 100)
        print('  结论')
        print('=' * 100)
        print(f"  · 切换前盘外占比 (5档口径): {(pre['tot_al']-pre['m5'])/pre['tot_al']*100:.2f}%")
        print(f"  · 切换后盘外占比 @5档口径  : {(post['tot_al']-post['m5'])/post['tot_al']*100:.2f}%")
        print(f"  · 切换后盘外占比 @20档口径 : {(post['tot_al']-post['m20'])/post['tot_al']*100:.2f}%")
        print(f"  · 20 档新增覆盖 (回补)     : {rec:.2f}pp 成交从'盘外'变'可见档位'")
    return 0


if __name__ == '__main__':
    sys.exit(main())
