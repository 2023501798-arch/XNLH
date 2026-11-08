#!/usr/bin/env python3
"""MR-02 frozen historical rotation/cost experiment; never imported by production."""
import argparse
import copy
import importlib.util
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

import pandas as pd

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'AGENTS.md').is_file())
for path in (ROOT, ROOT / 'quant'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
DEPENDENCY = ROOT / 'archive/research/mr01-20261107/mean_reversion_mr01.py'
loader = importlib.util.spec_from_file_location('mr01_frozen_rotation_dependency', DEPENDENCY)
mr = importlib.util.module_from_spec(loader)
loader.loader.exec_module(mr)
DEFAULT_SPEC = Path(__file__).with_name('SPEC.json')
ORIGINAL_PROFILE = mr.get_profile


def load_spec(path=DEFAULT_SPEC):
    spec = json.loads(Path(path).read_text())
    if spec.get('schema') != 1 or spec.get('candidate') != 'MR-02':
        raise ValueError('Unknown research specification')
    symbols = spec['symbols']
    if not symbols or len(set(symbols)) != len(symbols):
        raise ValueError('Universe identities must be unique')
    u, e = spec['universe'], spec['execution']
    if (u['pool_size'] != 5 or e['slot_weight'] != .2 or e['leverage'] != 1.
            or u['history_hours'] < u['liquidity_hours'] or u['liquidity_hours'] <= 0):
        raise ValueError('Frozen capacity/history contract violated')
    for leg in ('primary', 'stress'):
        for field in ('fee_taker', 'fee_maker', 'slippage', 'stop_slippage_mult'):
            value = spec['costs'][leg][field]
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(f'Invalid cost {leg}:{field}')
    start, end, seal = (pd.Timestamp(spec['source'][k]) for k in ('start', 'end_exclusive', 'seal_exclusive'))
    if not start < end <= seal or any(t.tz is None for t in (start, end, seal)):
        raise ValueError('Invalid study seal or UTC window')
    if any(str(t.tz) != 'UTC' for t in (start, end, seal)):
        raise ValueError('Study timestamps must be UTC')
    return spec


def rotation_periods(spec):
    start, end = (pd.Timestamp(spec['source'][k]) for k in ('start', 'end_exclusive'))
    anchor = pd.Timestamp(spec['universe']['rotation_anchor'])
    step = pd.Timedelta(days=spec['universe']['rotation_days'])
    if step <= pd.Timedelta(0) or not start <= anchor < end:
        raise ValueError('Invalid rotation clock')
    periods = []
    at = anchor
    while at < end:
        periods.append((at, min(at + step, end)))
        at += step
    return periods


def select_pool(frames, asof, spec):
    """Only closed, contiguous past bars affect membership; no future end-date filter."""
    asof = pd.Timestamp(asof)
    if str(asof.tz) != 'UTC':
        raise ValueError('Selection clock must be UTC')
    cfg = spec['universe']
    last = (asof - mr.HOUR).floor('h')
    expected = pd.date_range(end=last, periods=cfg['history_hours'], freq='h', tz='UTC')
    candidates, excluded = [], {}
    for symbol, frame in sorted(frames.items()):
        mr._validate_index(frame)
        history = frame.loc[expected[0]:last]
        if not history.index.equals(expected):
            excluded[symbol] = 'insufficient_or_gapped_past_history'
            continue
        if not mr._valid_prices(history).all():
            excluded[symbol] = 'invalid_past_prices_or_volume'
            continue
        recent = history.iloc[-cfg['liquidity_hours']:]
        notional = float((recent.close * recent.volume).sum())
        if not math.isfinite(notional) or notional <= 0:
            excluded[symbol] = 'no_positive_past_notional'
            continue
        candidates.append({'symbol': symbol, 'notional_7d': notional,
                           'history_start': expected[0].isoformat(),
                           'last_closed_bar': last.isoformat()})
    candidates.sort(key=lambda r: (-r['notional_7d'], r['symbol']))
    selected = [r['symbol'] for r in candidates[:cfg['pool_size']]]
    return dict(asof=asof.isoformat(), selected=selected, ranking=candidates, excluded=excluded,
                last_closed_bar=last.isoformat(),
                idle_weight=1. - len(selected) * spec['execution']['slot_weight'])


def cost_profile(spec, name):
    matches = [spec['costs'][key] for key in ('primary', 'stress')
               if spec['costs'][key]['name'] == name]
    if len(matches) != 1:
        raise ValueError(f'Unknown frozen cost scenario: {name}')
    profile = copy.deepcopy(ORIGINAL_PROFILE('selection_hl'))
    profile['engine'].update({k: matches[0][k] for k in
                              ('fee_taker', 'fee_maker', 'slippage', 'stop_slippage_mult')})
    return profile


def simulate_event(frame, at, direction, spec, cost, funding, baseline=False, sl_price=None):
    with patch.object(mr, 'get_profile', lambda name: cost_profile(spec, name)):
        return mr.simulate_event(frame, at, direction, spec, cost, funding, baseline, sl_price)


def execute_events(symbol, frame, signals, spec, cost, funding, baseline=False):
    with patch.object(mr, 'get_profile', lambda name: cost_profile(spec, name)):
        return mr.execute_events(symbol, frame, signals, spec, cost, funding, baseline)


def validate_selected_period(symbol, frame, start, end):
    first = pd.Timestamp(start).floor('h')
    last = (pd.Timestamp(end) - mr.HOUR).floor('h')
    expected = pd.date_range(first, last, freq='h', tz='UTC')
    visible = frame.loc[first:last]
    if not visible.index.equals(expected) or not mr._valid_prices(visible).all():
        raise ValueError(f'{symbol}: selected period has gaps/invalid values; refusing future-aware reselection')


def read_inputs(spec):
    path = Path(spec['source']['path']).resolve()
    if not path.is_file():
        raise ValueError('Missing frozen input')
    wal = Path(str(path) + '-wal')
    if wal.exists() and wal.stat().st_size:
        raise ValueError('Nonempty WAL has no bound identity')
    before = mr.digest(path)
    if before != spec['source']['sha256']:
        raise ValueError('Frozen input digest mismatch')
    start, end, seal = (pd.Timestamp(spec['source'][k]) for k in ('start', 'end_exclusive', 'seal_exclusive'))
    if not start < end <= seal:
        raise ValueError('Requested window violates seal')
    frames = {}
    with sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True) as conn:
        conn.execute('PRAGMA query_only=ON')
        bad = conn.execute('SELECT count(*) FROM ohlcv_1h WHERE julianday(ts) IS NULL '
                           'OR julianday(ts)>=julianday(?)', (seal.isoformat(),)).fetchone()[0]
        if bad:
            raise ValueError('Input contains invalid/post-seal timestamps; prices not loaded')
        for symbol in spec['symbols']:
            frame = pd.read_sql_query(
                'SELECT ts,open,high,low,close,volume FROM ohlcv_1h WHERE symbol=? '
                'AND julianday(ts)>=julianday(?) AND julianday(ts)<julianday(?) ORDER BY ts',
                conn, params=(spec['source']['stored_symbols'][symbol],
                              (start - mr.HOUR * spec['source']['warmup_hours']).isoformat(), end.isoformat()))
            frame.index = pd.to_datetime(frame.pop('ts'), utc=True)
            frame = frame.apply(pd.to_numeric, errors='coerce')
            mr._validate_index(frame)
            frames[symbol] = frame
    if mr.digest(path) != before:
        raise ValueError('Frozen input changed during read')
    return frames, dict(path=str(path), sha256=before, rows={s: len(f) for s, f in frames.items()},
                        seal=seal.isoformat(), attribution=spec['source']['attribution'])


def aggregate(executions, frames, index, spec):
    """20% initial notional per concurrent member; idle slots are retained in cash."""
    pnl, exposure = pd.Series(0., index=index), pd.Series(0., index=index)
    for symbol, result in executions.items():
        offset, points, held = 0., {}, {}
        trades = sorted(result['trades'], key=lambda t: t['entry_time'])
        for previous, current in zip(trades, trades[1:]):
            if pd.Timestamp(previous['mark_end']) > pd.Timestamp(current['entry_time']):
                raise ValueError('Overlapping same-symbol positions')
        for trade in trades:
            marks, sizes = mr._trade_marks(frames[symbol], trade, offset)
            points.update(marks)
            held.update(sizes)
            offset += trade['normalized_return']
        pnl += pd.Series(points, dtype=float).reindex(index).ffill().fillna(0.) * spec['execution']['slot_weight']
        exposure += pd.Series(held, dtype=float).reindex(index).ffill().fillna(0.) * spec['execution']['slot_weight']
    return 1. + pnl, exposure


def _comparison(a, b, curves, spec):
    if not a.index.equals(b.index):
        raise ValueError('Unpaired session calendars')
    boot = spec['evaluation']['bootstrap']
    combo = (curves['mr02'] + curves['breakout_reference']) / 2.
    return dict(daily_correlation=float(a.corr(b)) if a.std() > 0 and b.std() > 0 else None,
                correlation_ci=mr.block_interval(a, draws=boot['draws'], block=boot['block_sessions'],
                                                 seed=boot['seed'], other=b),
                common_losing_sessions=int(((a < 0) & (b < 0)).sum()),
                combination_50_50_return_pct=float((combo.iloc[-1] - 1.) * 100.),
                combination_drawdown_pct=float((1. - combo / combo.cummax()).max() * 100.),
                reference_50_cash_50_return_pct=float((curves['breakout_reference'].iloc[-1] - 1.) * 50.))


def run_study(spec):
    frames, inputs = read_inputs(spec)
    periods = rotation_periods(spec)
    selections = [dict(select_pool(frames, start, spec), end_exclusive=end.isoformat())
                  for start, end in periods]
    selected_names = {s for row in selections for s in row['selected']} | set(spec['universe']['control_symbols'])
    for row in selections:
        for symbol in row['selected']:
            validate_selected_period(symbol, frames[symbol], row['asof'], row['end_exclusive'])
    for start, end in periods:
        for symbol in spec['universe']['control_symbols']:
            validate_selected_period(symbol, frames[symbol], start, end)
    signals = {s: mr.build_signal_frame(frames[s], spec) for s in selected_names}
    reference = {s: mr.baseline_signals(s, frames[s], spec) for s in selected_names}
    start, end = (pd.Timestamp(spec['source'][k]) for k in ('start', 'end_exclusive'))
    index = pd.date_range(start, end, freq='h', tz='UTC')
    result = dict(candidate='MR-02', inputs=inputs, selections=selections,
                  limitations=spec['limitations'], cases={})
    for universe in ('rotating', 'fixed_control'):
        for cost in (spec['costs']['primary']['name'], spec['costs']['stress']['name']):
            for funding in spec['costs']['funding_scenarios']:
                key = f'{universe}:{cost}:funding={funding:g}'
                case, daily, curves = {}, {}, {}
                for name, series, baseline in [('mr02', signals, False), ('breakout_reference', reference, True)]:
                    executions = {}
                    for (a, b), selection in zip(periods, selections):
                        members = selection['selected'] if universe == 'rotating' else spec['universe']['control_symbols']
                        local = copy.deepcopy(spec)
                        local['source'].update(start=a.isoformat(), end_exclusive=b.isoformat())
                        for symbol in members:
                            event_signals = series[symbol].loc[(series[symbol].index + mr.HOUR >= a)
                                                               & (series[symbol].index + mr.HOUR < b)]
                            out = execute_events(symbol, frames[symbol], event_signals, local, cost, funding, baseline)
                            stored = executions.setdefault(symbol, {'trades': [], 'decisions': []})
                            for trade in out['trades']:
                                if not (a <= pd.Timestamp(trade['entry_time']) < b
                                        and pd.Timestamp(trade['mark_end']) <= b):
                                    raise ValueError('Trade escaped its rotation boundary')
                                trade['pool_asof'] = a.isoformat()
                            stored['trades'].extend(out['trades'])
                            stored['decisions'].extend(out['decisions'])
                    curve, exposure = aggregate(executions, frames, index, spec)
                    summary, sessions = mr._summary(executions, curve, exposure, spec)
                    trades = [t for r in executions.values() for t in r['trades']]
                    if not math.isclose(sum(t['normalized_return'] for t in trades) * .2,
                                        float(curve.iloc[-1] - 1.), abs_tol=1e-10):
                        raise ValueError('Trade/curve accounting differs')
                    case[name] = dict(summary=summary, trades=trades,
                                      daily_pnl={d.isoformat(): float(v) for d, v in sessions.items()})
                    daily[name], curves[name] = sessions, curve
                case['comparison'] = _comparison(daily['mr02'], daily['breakout_reference'], curves, spec)
                result['cases'][key] = case
                print(key, json.dumps(case['mr02']['summary'], ensure_ascii=False, allow_nan=False), flush=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--spec', type=Path, default=DEFAULT_SPEC)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    spec = load_spec(args.spec)
    for rel, expected in spec['source_code_sha256'].items():
        if mr.digest(ROOT / rel) != expected:
            raise ValueError(f'Frozen dependency changed: {rel}')
    out = args.out.resolve()
    if out == ROOT / 'scratch' or not out.is_relative_to(ROOT / 'scratch') or out.exists():
        raise ValueError('Use a new dedicated scratch output directory')
    os.environ['PYTHON_DOTENV_DISABLED'] = '1'
    os.environ['XNLH_DATA_DIR'] = str(Path(spec['source']['path']).parent)
    result = run_study(spec)
    result['provenance'] = dict(spec_sha256=mr.digest(args.spec), script_sha256=mr.digest(Path(__file__)),
                                engine_sha256=mr.digest(ROOT / 'quant/backtest/engine.py'))
    out.mkdir(parents=True, exist_ok=False)
    (out / 'results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
