#!/usr/bin/env python3
"""Read-only strategy check on data before the 2026-09-29 12:00 UTC seal. Reproduces the numbers in TASK_BOARD.

Run from the repository root:

    python quant/research/quick_check_20261107.py seal --source <gate input live dir> --out <sealed dir>
    XNLH_DATA_DIR=<sealed dir> python quant/research/quick_check_20261107.py backtest --sealed <sealed dir>
    XNLH_DATA_DIR=<sealed dir> python quant/research/quick_check_20261107.py report --sealed <sealed dir> --ledger <ledger copy>

quant/universe/universe.db must point at the sealed copy too. `seal` physically deletes every later row from a copy.
The ledger is only read with WHERE clauses before the seal. Live totals are operations baseline figures.
"""
import argparse
import calendar
import os
import random
import shutil
import sqlite3
import subprocess
import sys
from collections import defaultdict
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'quant')]

SEAL = '2026-09-29 12:00:00'
REGIME = '2026-08-01'
SLOT = 0.20  # capital_return is on one slot; the account sees 0.2x.
LIVE_START, LIVE_NOW, LIVE_PEAK, LIVE_TRADES = 801.81, 752.686439, 805.651642, 39
LIVE_RETURN = LIVE_NOW / LIVE_START - 1
ALIAS = {'SAMSUNG': 'XYZ-SMSN'}


def seal(args):
    shutil.rmtree(args.out, ignore_errors=True)
    os.makedirs(args.out)
    for name in ('alpha_os.db', 'universe.db'):
        shutil.copyfile(os.path.join(args.source, name), os.path.join(args.out, name))
    os.symlink('alpha_os.db', os.path.join(args.out, 'hyperliquid_1h.db'))
    with sqlite3.connect(os.path.join(args.out, 'alpha_os.db')) as db:
        kind, sample = db.execute('select typeof(ts), ts from ohlcv_1h limit 1').fetchone()
        if kind == 'integer':
            ms = calendar.timegm(datetime(2026, 9, 29, 12).timetuple()) * 1000
            db.execute('delete from ohlcv_1h where ts >= ?', (ms if sample > 10**11 else ms // 1000,))
        else:
            db.execute('delete from ohlcv_1h where julianday(ts) >= julianday(?)', (SEAL,))
        db.execute('delete from feed_sync_meta')
        db.execute('delete from symbol_universe')
    with sqlite3.connect(os.path.join(args.out, 'universe.db')) as db:
        for table, column in (('rolling_eval', 'eval_date'), ('asset_scores', 'eval_date'), ('context_features', 'eval_date'),
                              ('state_log', 'timestamp'), ('daily_reports', 'report_date')):
            db.execute(f'delete from {table} where julianday({column}) >= julianday(?)', (SEAL,))
        db.execute('delete from kv')


def backtest(args):
    s = args.sealed
    common = [sys.executable, 'quant/scripts/run_modular_backtest.py', '--data-dir', s, '--db-ohlcv', f'{s}/hyperliquid_1h.db',
              '--db-alpha', f'{s}/alpha_os.db', '--db-universe', f'{s}/universe.db', '--experiment-db', f'{s}/experiments.db',
              '--end', '2026-09-15']
    subprocess.run([*common, '--gate-refresh-hours', '24', '--gate-refresh-offset-hours', '7.25', '--name', 'GATED'], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    subprocess.run([*common, '--gate', 'passthrough', '--name', 'NO_GATE'], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)


def compound(returns):
    value = 1.0
    for r in returns:
        value *= 1 + r
    return value - 1


def direction(value):
    return 1 if str(value).upper() in ('1', '1.0', 'LONG', 'BUY') else -1


def period_stats(experiments):
    random.seed(20261107)
    for name, ret, mdd, trades in experiments:
        rs = [t['capital_return'] * SLOT for t in trades]
        print(f'\n{name}: {ret:+.2f}% mdd {mdd:.2f}% trades {len(rs)}')
        for label, group in (('before Aug', [t['capital_return'] * SLOT for t in trades if t['exit_time'] < REGIME]),
                             ('Aug onward', [t['capital_return'] * SLOT for t in trades if t['exit_time'] >= REGIME])):
            sims = [compound(random.choices(group, k=LIVE_TRADES)) for _ in range(20000)]
            print(f'  {label}: {len(group)} trades {compound(group):+.2%} P(39 trades <= live) {sum(x <= LIVE_RETURN for x in sims) / len(sims):.1%}')
        rolling = [compound(rs[i:i + LIVE_TRADES]) for i in range(len(rs) - LIVE_TRADES + 1)]
        ordered = sorted(rs, reverse=True)
        print(f'  worst 39 trades {min(rolling):+.2%}; top 10 are {sum(ordered[:10]) / sum(rs):.0%} of net; without them {compound(sorted(rs)[:-10]):+.1%}')


def live_replay(args, ohlcv_frame):
    from quant.universe.rolling_backtest import backtest_window
    import pandas as pd
    ledger = sqlite3.connect(f'file:{args.ledger}?mode=ro&immutable=1', uri=True)
    ledger.row_factory = sqlite3.Row
    live = [dict(r) for r in ledger.execute('select * from trades where exit_time < ? and pnl is not null order by julianday(entry_time)', (SEAL,))]
    for r in live:
        r['entry'], r['dir'] = pd.to_datetime(r['entry_time'], utc=True), direction(r['direction'])
        r['move'] = r['dir'] * (r['exit_price'] / r['entry_price'] - 1)
    start, end = (int(pd.Timestamp(x, tz='UTC').timestamp() * 1000) for x in ('2026-09-12', SEAL))
    model = []
    for symbol in sorted({r['symbol'] for r in live}):
        for t in (backtest_window(symbol, ohlcv_frame(symbol), start, end) or {}).get('trades', []):
            d = dict(t) if isinstance(t, dict) else dict(t.__dict__)
            d['entry'], d['dir'], d['sym'] = pd.to_datetime(d['entry_time'], utc=True), direction(d.get('pos', d.get('direction'))), symbol
            d['move'] = d['dir'] * (d['exit_price'] / d['entry_price'] - 1)
            model.append(d)
    used, pairs = set(), []
    for r in live:
        for i, d in enumerate(model):
            if i not in used and d['sym'] == r['symbol'] and d['dir'] == r['dir'] and abs((d['entry'] - r['entry']).total_seconds()) <= 3600:
                used.add(i)
                pairs.append((r, d))
                break
    print(f"\nlive {len(live)} trades moves {sum(r['move'] for r in live):+.2%} pnl {sum(r['pnl'] for r in live):+.2f}; same symbols and dates in backtest {len(model)} trades moves {sum(d['move'] for d in model):+.2%}")
    print(f"matched {len(pairs)}: live {sum(r['move'] for r, _ in pairs):+.2%} backtest {sum(d['move'] for _, d in pairs):+.2%}")
    gaps = sorted((r['move'] - d['move'], r['symbol'], str(r['entry'])[:16], r['exit_type']) for r, d in pairs)
    print('  largest gaps', [(f'{g:+.2%}', s, e, x) for g, s, e, x in gaps[:2]])
    print('  others within', f'{max(abs(g) for g, *_ in gaps[2:]):.2%}')
    matched = {id(r) for r, _ in pairs}
    print('unmatched live', [(r['symbol'], str(r['entry'])[:13], round(r['pnl'], 2)) for r in live if id(r) not in matched])


def market_shape(bars, runs):
    """Was the market more volatile or more reversal-prone from August, and how far did trades get?"""
    import numpy as np
    import pandas as pd
    frame = pd.read_sql_query('select ts, symbol, open, high, low, close from ohlcv_1h where ts >= ?', bars, params=('2026-06-01',), parse_dates=['ts'])
    assert frame['ts'].max() < pd.Timestamp(SEAL)
    frame['symbol'] = frame['symbol'].str.replace('XYZ-', '', regex=False)
    frame = frame.drop_duplicates(['symbol', 'ts']).sort_values(['symbol', 'ts'])
    frame = frame[frame['close'] > 0]
    closes = frame.groupby('symbol')['close']
    frame['ret'] = closes.pct_change()
    frame['range'] = (frame['high'] - frame['low']) / frame['open']
    frame['next3'] = closes.shift(-3) / frame['close'] - 1
    frame['month'] = frame['ts'].dt.strftime('%Y-%m')
    print('\nmarket by month, active hourly bars:')
    for month, m in frame[(frame['range'] > 0) & frame['ret'].notna()].groupby('month'):
        big = m[m['ret'].abs() >= 0.01]
        follow = (np.sign(big['ret']) * big['next3']).dropna()
        print(f"  {month}: range {m['range'].median():.2%} std {m['ret'].std():.2%}; after a 1% hour {len(follow)} cases, continued {(follow > 0).mean():.0%}")
    lookup = {name: group.set_index('ts') for name, group in frame.groupby('symbol')}
    for experiment, trades in runs:
        groups = {'before Aug': [], 'Aug onward': []}
        skipped = []
        for t in trades:
            sign = direction(t['pos'])
            symbol = t['symbol'].replace('XYZ-', '')
            window = lookup[symbol].loc[pd.Timestamp(str(t['entry_time'])[:19]):pd.Timestamp(str(t['exit_time'])[:19])] if symbol in lookup else []
            if len(window) == 0:
                skipped.append(symbol)
                continue
            best = window['high'].max() / t['entry_price'] - 1 if sign > 0 else 1 - window['low'].min() / t['entry_price']
            worst = window['low'].min() / t['entry_price'] - 1 if sign > 0 else 1 - window['high'].max() / t['entry_price']
            groups['before Aug' if t['exit_time'] < REGIME else 'Aug onward'].append((best, worst, sign * (t['exit_price'] / t['entry_price'] - 1)))
        print(f'{experiment} trades, {len(skipped)} without bars {sorted(set(skipped))}:')
        for label, rows in groups.items():
            x = np.array(rows)
            reached = x[x[:, 0] >= 0.015]
            print(f'  {label}: {len(x)} trades, best {x[:, 0].mean():+.2%}, worst {x[:, 1].mean():+.2%}, final {x[:, 2].mean():+.2%}, '
                  f'reached +1.5% {len(reached) / len(x):.0%}, of those under +0.2% {(reached[:, 2] < 0.002).mean():.0%}')


def report(args):
    from quant.universe.rolling_backtest import load_ohlcv
    s = args.sealed
    runs = sqlite3.connect(f'file:{s}/experiments.db?mode=ro', uri=True)
    runs.row_factory = sqlite3.Row
    bars = sqlite3.connect(f'file:{s}/alpha_os.db?mode=ro', uri=True)
    experiments = []
    for e in runs.execute('select * from experiments order by created_at').fetchall():
        trades = [dict(r) for r in runs.execute('select * from experiment_trades where experiment_id=? order by exit_time', (e['id'],))]
        assert all(t['exit_time'] < SEAL for t in trades), 'trade past the seal'
        experiments.append((e['name'], e['total_ret_pct'], e['mdd_pct'], trades))
    print(f'live since 09-12: {LIVE_RETURN:+.2%}, from peak {LIVE_NOW / LIVE_PEAK - 1:+.2%}, {LIVE_TRADES} trades')
    period_stats(experiments)
    market_shape(bars, [(name, trades) for name, _, _, trades in experiments])

    def names(symbol):
        return [n for n in (ALIAS.get(symbol), f'XYZ-{symbol}', symbol) if n]

    def frame(symbol):
        for name in names(symbol):
            found = load_ohlcv(name, bars)
            if found is not None and len(found) >= 200:
                return found
        raise ValueError(f'no bars for {symbol}')

    live_replay(args, frame)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    p = commands.add_parser('seal')
    p.add_argument('--source', required=True)
    p.add_argument('--out', required=True)
    p.set_defaults(run=seal)
    p = commands.add_parser('backtest')
    p.add_argument('--sealed', required=True)
    p.set_defaults(run=backtest)
    p = commands.add_parser('report')
    p.add_argument('--sealed', required=True)
    p.add_argument('--ledger', required=True)
    p.set_defaults(run=report)
    args = parser.parse_args()
    args.run(args)


if __name__ == '__main__':
    main()
