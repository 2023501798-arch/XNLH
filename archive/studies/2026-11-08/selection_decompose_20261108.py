#!/usr/bin/env python3
"""D-20261108-SELECT: where does the selection edge come from? Spec: selection_decompose_20261108.md (frozen first).

Run from the repository root on a sealed copy made by quick_check_20261107.py seal:

    XNLH_DATA_DIR=<sealed> python quant/research/selection_decompose_20261108.py --sealed <sealed> --out <dir>

Writes trades.csv, signals.csv and report.txt to --out. Read-only on the sealed copy.
"""
import argparse
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'quant')]

from quant.backtest.presets import BREAKOUT_V20, BREAKOUT_V20_SIGNAL  # noqa: E402
from quant.trading.signal_builder import build_breakout_opening_signal  # noqa: E402
from quant.universe.asset_score_v2 import _compute_long_term_raw, _compute_long_term_rank, compute_asset_scores  # noqa: E402
from quant.universe.config import ASSET_SCORE_V2  # noqa: E402
from quant.universe.rolling_backtest import backtest_window, load_ohlcv  # noqa: E402

SEAL = datetime(2026, 9, 29, 12, tzinfo=timezone.utc)
FIRST, LAST = datetime(2026, 5, 5, tzinfo=timezone.utc), datetime(2026, 9, 22, tzinfo=timezone.utc)
SPLIT = datetime(2026, 7, 21, tzinfo=timezone.utc)
ROUND_TRIP = 2 * (BREAKOUT_V20.get('fee_taker') or BREAKOUT_V20.get('fee', 0)) + 2 * BREAKOUT_V20.get('slippage', 0)


def ms(dt):
    return int(dt.timestamp() * 1000)


def weeks():
    t = FIRST
    while t <= LAST:
        assert t + timedelta(days=7) <= SEAL
        yield t
        t += timedelta(days=7)


def features(uconn, t):
    day = t.strftime('%Y-%m-%d')
    ctx = uconn.execute('SELECT max(eval_date) FROM context_features WHERE eval_date < ?', (day,)).fetchone()[0]
    atr = dict(uconn.execute('SELECT symbol, atr_pct FROM context_features WHERE eval_date = ? AND atr_pct IS NOT NULL', (ctx,)).fetchall())
    raws = []
    for sym in atr:
        lt = _compute_long_term_raw(sym, day, uconn)
        if lt and lt['n_evals'] >= ASSET_SCORE_V2['min_evals']:
            raws.append({'symbol': sym, **lt})
    lscore = dict(zip([r['symbol'] for r in raws], _compute_long_term_rank(raws, ASSET_SCORE_V2)))
    return atr, lscore


def top5(sealed, t):
    rows = compute_asset_scores(t.strftime('%Y-%m-%d'), db_path=os.path.join(sealed, 'universe.db'), read_only=True,
                                context_before=t.strftime('%Y-%m-%d'))
    return {r['symbol'] for r in rows[:5]}


def collect(sealed):
    uconn = sqlite3.connect(f"file:{os.path.join(sealed, 'universe.db')}?mode=ro", uri=True)
    uconn.row_factory = sqlite3.Row
    oconn = sqlite3.connect(f"file:{os.path.join(sealed, 'alpha_os.db')}?mode=ro", uri=True)
    cache, trades, signals = {}, [], []
    for t in weeks():
        atr, lscore = features(uconn, t)
        try:
            picked = top5(sealed, t)
        except Exception as exc:  # descriptive only
            print(f'top5 {t:%Y-%m-%d} failed: {exc}')
            picked = set()
        start, end = ms(t), ms(t + timedelta(days=7))
        for sym, a in atr.items():
            if sym not in cache:
                cache[sym] = load_ohlcv(sym, oconn)
            bars = cache[sym]
            if bars.empty:
                continue
            assert bars['ts'].max() < ms(SEAL)
            res = backtest_window(sym, bars, start, end)
            base = dict(week=t.strftime('%Y-%m-%d'), symbol=sym, atr=a, lscore=lscore.get(sym), top5=sym in picked)
            for tr in (res or {}).get('trades', []):
                trades.append({**base, 'entry_time': tr['entry_time'], 'direction': tr['direction'], 'net': tr['net_return'],
                               'gross': tr['gross_return'], 'exit_type': tr['exit_type']})
            signals.extend({**base, **s} for s in forward_moves(sym, bars, start, end))
        print(f'{t:%Y-%m-%d} symbols={len(atr)} with_L={len(lscore)} trades={len(trades)} signals={len(signals)}', flush=True)
    return pd.DataFrame(trades), pd.DataFrame(signals)


def forward_moves(sym, bars, start, end):
    full = bars[bars['ts'] < end].tail(400).copy()
    full['ts'] = pd.to_datetime(full['ts'].astype('int64'), unit='ms', utc=True).astype(str)
    full['symbol'] = sym.replace('USDT', '')
    df = build_breakout_opening_signal(sym.replace('USDT', ''), full, **BREAKOUT_V20_SIGNAL)
    if df is None:
        return []
    sig = df['signal'].to_numpy()
    out = []
    for i in range(1, len(df) - 3):
        if sig[i] == 0 or sig[i - 1] != 0:
            continue
        ts = pd.Timestamp(df['ts'].iloc[i])
        if not (start <= ts.value // 10**6 < end):
            continue
        if (pd.Timestamp(df['ts'].iloc[i + 3]) - ts) != pd.Timedelta(hours=3):
            continue
        entry = df['open'].iloc[i + 1]
        d = sig[i]
        out.append(dict(signal_time=ts.isoformat(), direction=int(d),
                        fwd1=d * (df['close'].iloc[i + 1] / entry - 1), fwd3=d * (df['close'].iloc[i + 3] / entry - 1)))
    return out


def tstat(x):
    x = np.asarray([v for v in x if np.isfinite(v)])
    return (x.mean(), x.mean() / (x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 2 and x.std() > 0 else float('nan'), len(x))


def quintile_table(tr, col, label):
    lines = [f'\n## {label}: 每周五等分，每笔平均 net（%）/ 笔数']
    d = tr.dropna(subset=[col]).copy()
    d['q'] = d.groupby('week')[col].transform(lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) + 1)
    d['half'] = np.where(pd.to_datetime(d['week'], utc=True) < SPLIT, 'first', 'second')
    for name, part in (('all', d), ('first', d[d.half == 'first']), ('second', d[d.half == 'second'])):
        g = part.groupby('q')['net'].agg(['mean', 'count'])
        lines.append(f'{name:6} ' + '  '.join(f'Q{int(q)} {m * 100:+.3f}/{c}' for q, (m, c) in g.iterrows())
                     + f'  Q5-Q1 {(g["mean"].get(5, np.nan) - g["mean"].get(1, np.nan)) * 100:+.3f}')
    per_sym = d.groupby(['week', 'symbol']).agg(f=(col, 'first'), y=('net', 'mean')).reset_index()
    ics = [g['f'].rank().corr(g['y'].rank()) for _, g in per_sym.groupby('week') if len(g) >= 5]
    m, t, n = tstat(ics)
    lines.append(f'weekly Spearman IC mean {m:+.4f} t {t:+.2f} weeks {n}')
    return lines, d


def report(tr, sg):
    out = [f'# D-20261108-SELECT  trades {len(tr)}  signals {len(sg)}  round_trip_cost {ROUND_TRIP * 100:.3f}%',
           f'all trades: mean net {tr.net.mean() * 100:+.3f}%  gross {tr.gross.mean() * 100:+.3f}%  win {(tr.net > 0).mean():.1%}']
    for col, label in (('atr', 'A: ATR'), ('lscore', 'L: L_score')):
        lines, _ = quintile_table(tr, col, label)
        out += lines
    out.append('\n## L 三等分 x A 三等分：每笔平均 net（%）/ 笔数')
    d = tr.dropna(subset=['lscore']).copy()
    for col in ('atr', 'lscore'):
        d[col[0] + 't'] = d.groupby('week')[col].transform(lambda s: pd.qcut(s.rank(method='first'), 3, labels=False) + 1)
    pv = d.groupby(['lt', 'at'])['net'].agg(['mean', 'count'])
    for lt in (1, 2, 3):
        out.append(f'L{lt} ' + '  '.join(f'A{at} {pv.loc[(lt, at), "mean"] * 100:+.3f}/{int(pv.loc[(lt, at), "count"])}'
                                        for at in (1, 2, 3) if (lt, at) in pv.index))
    out.append('\n## P: 生产口径前 5 名 vs 其余（只描述）')
    for flag, g in tr.groupby('top5'):
        out.append(f'top5={flag}: mean net {g.net.mean() * 100:+.3f}% trades {len(g)} win {(g.net > 0).mean():.1%}')
    out.append('\n## 方向诊断：顺信号方向的价格变动（%，不扣成本，先按天平均）')
    sg = sg.copy()
    sg['day'] = sg['signal_time'].str[:10]
    sg['half'] = np.where(pd.to_datetime(sg['week'], utc=True) < SPLIT, 'first', 'second')
    for name, part in (('all', sg), ('first', sg[sg.half == 'first']), ('second', sg[sg.half == 'second'])):
        for h in ('fwd1', 'fwd3'):
            m, t, n = tstat(part.groupby('day')[h].mean())
            out.append(f'{name:6} {h}: mean {m * 100:+.3f} t {t:+.2f} days {n} signals {len(part)}')
    sg['aq'] = sg.groupby('week')['atr'].transform(lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) + 1)
    out.append('fwd3 by A quintile: ' + '  '.join(f'Q{int(q)} {g.fwd3.mean() * 100:+.3f}/{len(g)}' for q, g in sg.groupby('aq')))
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sealed', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--report-only', action='store_true')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.report_only:
        tr, sg = pd.read_csv(os.path.join(a.out, 'trades.csv')), pd.read_csv(os.path.join(a.out, 'signals.csv'))
    else:
        tr, sg = collect(a.sealed)
        tr.to_csv(os.path.join(a.out, 'trades.csv'), index=False)
        sg.to_csv(os.path.join(a.out, 'signals.csv'), index=False)
    text = report(tr, sg)
    open(os.path.join(a.out, 'report.txt'), 'w', encoding='utf-8').write(text + '\n')
    print(text)


if __name__ == '__main__':
    main()
