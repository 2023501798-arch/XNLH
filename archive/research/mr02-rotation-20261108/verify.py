#!/usr/bin/env python3
"""Independent SQL/exports verification; no selector or simulator imports."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3


def close(a, b):
    if not math.isclose(a, b, abs_tol=1e-10, rel_tol=1e-10):
        raise AssertionError((a, b))


def verify(spec_path, results_path):
    spec = json.loads(spec_path.read_text())
    result = json.loads(results_path.read_text())
    source = Path(spec['source']['path'])
    assert hashlib.sha256(source.read_bytes()).hexdigest() == spec['source']['sha256']
    assert not Path(str(source) + '-wal').exists() or Path(str(source) + '-wal').stat().st_size == 0
    conn = sqlite3.connect(source.as_uri() + '?mode=ro&immutable=1', uri=True)
    conn.execute('PRAGMA query_only=ON')
    seal = datetime.fromisoformat(spec['source']['seal_exclusive'])
    assert conn.execute('SELECT count(*) FROM ohlcv_1h WHERE julianday(ts) IS NULL '
                        'OR julianday(ts)>=julianday(?)', (seal.isoformat(),)).fetchone()[0] == 0
    sql_memberships = {}
    cfg = spec['universe']
    for selection in result['selections']:
        at = datetime.fromisoformat(selection['asof'])
        last = (at - timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        first = last - timedelta(hours=cfg['history_hours'] - 1)
        candidates = []
        for symbol in spec['symbols']:
            rows = conn.execute(
                'SELECT ts,open,high,low,close,volume FROM ohlcv_1h WHERE symbol=? '
                'AND ts>=? AND ts<=? ORDER BY ts',
                (spec['source']['stored_symbols'][symbol], first.strftime('%Y-%m-%d %H:%M:%S'),
                 last.strftime('%Y-%m-%d %H:%M:%S'))).fetchall()
            if len(rows) != cfg['history_hours']:
                continue
            expected = [first + timedelta(hours=i) for i in range(cfg['history_hours'])]
            stamps = [datetime.fromisoformat(r[0]).replace(tzinfo=timezone.utc) for r in rows]
            if stamps != expected:
                continue
            def valid(row):
                _, o, h, l, c, v = row
                return all(math.isfinite(x) for x in [o,h,l,c,v]) and min(o,h,l,c)>0 and v>=0 and h>=max(o,c) and l<=min(o,c) and h>=l
            if not all(valid(r) for r in rows):
                continue
            notional = sum(r[4] * r[5] for r in rows[-cfg['liquidity_hours']:])
            if math.isfinite(notional) and notional > 0:
                candidates.append((symbol, notional))
        candidates.sort(key=lambda p: (-p[1], p[0]))
        assert [s for s, _ in candidates[:cfg['pool_size']]] == selection['selected']
        assert [s for s, _ in candidates] == [p['symbol'] for p in selection['ranking']]
        for (symbol, notional), stored in zip(candidates, selection['ranking']):
            close(notional, stored['notional_7d'])
        assert last + timedelta(hours=1) <= at
        sql_memberships[selection['asof']] = set(selection['selected'])
    conn.close()
    checked = 0
    for key, case in result['cases'].items():
        universe, cost, fund = key.split(':')
        costs = next(spec['costs'][leg] for leg in ['primary', 'stress'] if spec['costs'][leg]['name'] == cost)
        funding = float(fund.split('=')[1])
        for name in ['mr02', 'breakout_reference']:
            out = case[name]
            total, fees, funds, seen = 0., 0., 0., set()
            for trade in out['trades']:
                entry = datetime.fromisoformat(trade['entry_time'])
                signal = datetime.fromisoformat(trade['signal_bar'])
                exit_at = datetime.fromisoformat(trade['exit_time'])
                assert entry == signal + timedelta(hours=1)
                assert signal < seal and entry < seal and exit_at < seal
                member = sql_memberships[trade['pool_asof']] if universe == 'rotating' else set(cfg['control_symbols'])
                assert trade['symbol'] in member
                row = next(r for r in result['selections'] if r['asof'] == trade['pool_asof'])
                assert datetime.fromisoformat(row['asof']) <= entry < datetime.fromisoformat(row['end_exclusive'])
                assert datetime.fromisoformat(trade['mark_end']) <= datetime.fromisoformat(row['end_exclusive'])
                identity = trade['symbol'], entry.date()
                assert identity not in seen
                seen.add(identity)
                close(trade['fee_total'], 2 * costs['fee_taker'])
                close(trade['scenario_funding_per_8h'], funding)
                close(trade['normalized_return'], trade['price_return_before_slippage']
                      - trade['slippage_drag'] - trade['fee_total'] - trade['funding_paid'])
                assert trade['funding_paid'] >= 0
                total += trade['normalized_return'] * .2
                fees += trade['fee_total'] * .2
                funds += trade['funding_paid'] * .2
                checked += 1
            close(total * 100, out['summary']['total_return_pct'])
            close(fees * 100, out['summary']['fee_drag_pct'])
            close(funds * 100, out['summary']['funding_scenario_drag_pct'])
            close(sum(out['daily_pnl'].values()), total)
            close(sum(out['summary']['period_returns_pct'].values()), total * 100)
    return {'sql_selection_periods': len(result['selections']),
            'cases': len(result['cases']), 'trade_records_checked': checked,
            'pool_timing_and_identity': 'passed', 'costs_and_daily_reconciliation': 'passed'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--spec', type=Path, default=Path(__file__).with_name('SPEC.json'))
    p.add_argument('--results', type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(verify(args.spec, args.results), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
