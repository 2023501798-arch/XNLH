#!/usr/bin/env python3
"""Frozen MR-01 exploratory study. No live APIs, credentials, orders or parameter search.

Run with --out scratch/mr01-run. The frozen specification lives beside this script.
Inputs must match the frozen file digest and contain no data at/after the research seal.
"""
import argparse
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
from functools import lru_cache

import numpy as np
import pandas as pd

ROOT = next(parent for parent in Path(__file__).resolve().parents
            if (parent / 'AGENTS.md').is_file() and (parent / 'quant/backtest/engine.py').is_file())
for directory in (ROOT, ROOT / 'quant'):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from quant.backtest.engine import SLTPEngine
from quant.backtest.strategy_profiles_generated import get_profile
from quant.config.market_calendar import session_schedule

HOUR = pd.Timedelta(hours=1)
DEFAULT_SPEC = Path(__file__).with_name('MR01_FROZEN_20261107.json')
PRICE_COLS = ['open', 'high', 'low', 'close', 'volume']


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def load_spec(path=DEFAULT_SPEC):
    spec = json.loads(Path(path).read_text())
    if spec.get('schema') != 1 or spec.get('candidate') != 'MR-01':
        raise ValueError('Unsupported frozen research specification')
    if len(set(spec['symbols'])) != len(spec['symbols']):
        raise ValueError('Research basket must contain unique identities')
    execution = spec['execution']
    if (len(spec['symbols']) > execution['max_positions']
            or len(spec['symbols']) * execution['slot_weight'] > 1. + 1e-12
            or execution['leverage'] != 1.):
        raise ValueError('Frozen independent initial-notional budget exceeded')
    return spec


def _validate_index(frame):
    if not isinstance(frame.index, pd.DatetimeIndex) or str(frame.index.tz) != 'UTC':
        raise ValueError('Input must have a timezone-aware UTC index')
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError('Input timestamps must be unique and sorted')
    if not (frame.index == frame.index.floor('h')).all():
        raise ValueError('Input timestamps must be hourly bar starts')


def _valid_prices(frame):
    values = frame[PRICE_COLS].apply(pd.to_numeric, errors='coerce')
    finite = pd.Series(np.isfinite(values.to_numpy()).all(axis=1), index=frame.index)
    return (finite & (values[['open', 'high', 'low', 'close']] > 0).all(axis=1)
            & (values.volume >= 0) & (values.high >= values[['open', 'close']].max(axis=1))
            & (values.low <= values[['open', 'close']].min(axis=1))
            & (values.high >= values.low))


def build_signal_frame(frame, spec):
    """Features at t use only closed bars through t; output is an entry pulse, not a holding state."""
    _validate_index(frame)
    n = spec['signal']['window']
    close = pd.to_numeric(frame.close, errors='coerce')
    mean = close.rolling(n, min_periods=n).mean()
    std = close.rolling(n, min_periods=n).std(ddof=spec['signal']['ddof'])
    z = (close - mean) / std.replace(0., np.nan)
    path = close.diff().abs().rolling(n, min_periods=n).sum()
    er = close.diff(n).abs() / path.replace(0., np.nan)
    contiguous = frame.index.to_series().diff().eq(HOUR).rolling(n).sum().eq(n)
    valid = _valid_prices(frame).rolling(n + 1).sum().eq(n + 1) & contiguous
    threshold = spec['signal']['z_threshold']
    quiet = er <= spec['signal']['er_max']
    long = valid & quiet & (z.shift(1) < -threshold) & (z >= -threshold) & (close < mean)
    short = valid & quiet & (z.shift(1) > threshold) & (z <= threshold) & (close > mean)
    return pd.DataFrame({'signal': long.astype(int) - short.astype(int),
                         'mean': mean, 'z': z, 'er': er, 'valid': valid}, index=frame.index)


def signal_operator(spec):
    # Production never imports this module. The existing research extension point is sufficient.
    from quant.backtest.pipeline.operators.signal import CustomSignalOperator
    return CustomSignalOperator(lambda _symbol, frame, _context: build_signal_frame(frame, spec),
                                name='MR-01-v1')


@lru_cache(maxsize=512)
def _session(day):
    row = session_schedule('US', day)
    if not row['valid']:
        raise ValueError(f'Calendar unavailable for {day}')
    if not row['trading_day']:
        return None
    return (pd.Timestamp(row['open_utc'], tz='UTC'), pd.Timestamp(row['close_utc'], tz='UTC'))


def _entry_reason(entry, frame, start, end):
    if entry < start or entry >= end:
        return 'outside_study'
    bounds = _session(entry.date())
    if bounds is None:
        return 'holiday'
    if not bounds[0] <= entry < bounds[1]:
        return 'outside_session'
    if entry not in frame.index:
        return 'missing_next_bar'
    return None


def _engine_parameters(spec, profile_name, funding_rate, baseline):
    profile = get_profile(profile_name)['engine']
    params = copy.deepcopy(profile)
    if not baseline:
        params.update({key: spec['execution'][key] for key in
                       ['fixed_sl', 'take_profit', 'trailing_sl', 'be_threshold', 'leverage']})
    params.update(pos_size=1., max_hold_hours=spec['execution']['max_hold_hours'],
                  bar_hours=1., reentry_block=True, funding_rate_per_8h=funding_rate)
    # Both legs are conservative taker executions, including the target.
    params['fee_maker'] = params['fee_taker']
    return params


def simulate_event(frame, signal_at, direction, spec, profile_name, funding_rate,
                   baseline=False, sl_price=None):
    """Adapt one accepted event to the unchanged SLTPEngine; never inspect deadline OHLC first."""
    signal_at = pd.Timestamp(signal_at)
    entry = signal_at + HOUR
    bounds = _session(entry.date())
    if direction not in (-1, 1) or bounds is None or not bounds[0] <= entry < bounds[1]:
        raise ValueError('Entry outside a valid cash session')
    deadline = min(entry + HOUR * spec['execution']['max_hold_hours'], bounds[1])
    if signal_at not in frame.index or entry not in frame.index or deadline not in frame.index:
        raise ValueError('Missing actual entry/deadline boundary bar')
    window = frame.loc[signal_at:deadline]
    if not window.index.equals(pd.date_range(signal_at, deadline, freq='h', tz='UTC')):
        raise ValueError('Missing actual bar inside the holding boundary')
    if not _valid_prices(window).all():
        raise ValueError('Invalid price inside the execution boundary')
    holding = pd.Series(direction, index=window.index, dtype=int)
    # Zero at the preceding close means execution at the next actual open.
    # In particular, SLTPEngine must not inspect the deadline bar's high/low before its timeout.
    holding.iloc[-2] = 0
    permission = pd.Series(False, index=window.index)
    permission.loc[entry] = True
    params = _engine_parameters(spec, profile_name, funding_rate, baseline)
    stops = None
    if sl_price is not None and math.isfinite(sl_price):
        stops = pd.Series(float(sl_price), index=window.index)
    engine = SLTPEngine(**params)
    _stats, trades, _curve = engine.run(window, holding, sl_prices=stops, entry_allowed=permission)
    if not trades:
        return None  # e.g. a baseline structural stop was already crossed by the entry gap
    if len(trades) != 1:
        raise ValueError('Single accepted event produced multiple trades')
    trade = {key: value.item() if isinstance(value, np.generic) else value
             for key, value in trades[0].items()}
    exit_at = window.index[trade['exit_idx']]
    clock_exit = trade['exit_type'] == 'signal_exit' and exit_at == deadline
    if clock_exit:
        trade['exit_type'] = 'market_close' if deadline == bounds[1] else 'timeout'
    raw_entry = float(window.loc[entry, 'open'])
    exit_slip = params['slippage']
    if trade['exit_type'].startswith(('fixed_sl', 'trailing_sl')):
        exit_slip *= params['stop_slippage_mult']
    raw_exit = trade['exit_price'] / (1. - direction * exit_slip)
    pure_return = direction * (raw_exit / raw_entry - 1.)
    trade.update(entry_time=entry.isoformat(), exit_time=exit_at.isoformat(),
                 signal_bar=signal_at.isoformat(), mark_end=(exit_at if clock_exit else exit_at + HOUR).isoformat(),
                 exit_time_precision='exact_open' if clock_exit else 'fill_within_hour_bar',
                 price_return_before_slippage=pure_return,
                 slippage_drag=pure_return - trade['gross_return'],
                 entry_fee=params['fee_taker'], exit_fee=params['fee_taker'],
                 scenario_funding_per_8h=funding_rate,
                 # Report normalized budget, while preserving the original engine leverage field.
                 normalized_return=trade['net_return'])
    return trade


def _trade_marks(frame, trade, offset):
    entry, exit_at = pd.Timestamp(trade['entry_time']), pd.Timestamp(trade['exit_time'])
    direction, entry_px = trade['direction'], trade['entry_price']
    points = {entry: offset + direction * (float(frame.loc[entry, 'open']) / entry_px - 1.) - trade['entry_fee']}
    exposure = {entry: float(frame.loc[entry, 'open']) / entry_px}
    funding = 0.
    counter = SLTPEngine(funding_rate_per_8h=trade['scenario_funding_per_8h'], bar_hours=1.)
    for at in frame.loc[entry:exit_at].index:
        if at >= exit_at:
            break
        funding += counter._funding_count(at) * trade['scenario_funding_per_8h']
        close = float(frame.loc[at, 'close'])
        points[at + HOUR] = offset + direction * (close / entry_px - 1.) - trade['entry_fee'] - funding
        exposure[at + HOUR] = close / entry_px
    mark_end = pd.Timestamp(trade['mark_end'])
    points[mark_end] = offset + trade['normalized_return']
    exposure[mark_end] = 0.
    return points, exposure


def execute_events(symbol, frame, signals, spec, profile_name, funding_rate, baseline=False):
    start, end = pd.Timestamp(spec['source']['start']), pd.Timestamp(spec['source']['end_exclusive'])
    used_days, decisions, trades = set(), [], []
    for at, value in signals['signal'].items():
        if not value:
            continue
        entry = at + HOUR
        reason = _entry_reason(entry, frame, start, end)
        if reason is None and entry.date() in used_days:
            reason = 'daily_limit'
        if reason is not None:
            decisions.append(dict(symbol=symbol, signal_bar=at.isoformat(), direction=int(value), reason=reason))
            continue
        used_days.add(entry.date())
        sl_price = float(signals.loc[at, 'sl_price']) if baseline and 'sl_price' in signals else None
        trade = simulate_event(frame, at, int(value), spec, profile_name, funding_rate, baseline, sl_price)
        decisions.append(dict(symbol=symbol, signal_bar=at.isoformat(), direction=int(value),
                              reason='filled' if trade is not None else 'structural_stop_crossed'))
        if trade is not None:
            trade['symbol'] = symbol
            trades.append(trade)
    nodes = frame.index.union(pd.DatetimeIndex([frame.index[-1] + HOUR]))
    marks, exposures, offset = {}, {}, 0.
    for trade in trades:
        points, held = _trade_marks(frame, trade, offset)
        marks.update(points)
        exposures.update(held)
        offset += trade['normalized_return']
    mark_series = pd.Series(marks, dtype=float).reindex(nodes).ffill().fillna(0.)
    exposure_series = pd.Series(exposures, dtype=float).reindex(nodes).ffill().fillna(0.)
    return dict(trades=trades, decisions=decisions, marks=mark_series, exposure=exposure_series)


def portfolio(results, index, spec):
    if len(results) > spec['execution']['max_positions'] or not set(results).issubset(spec['symbols']):
        raise ValueError('Portfolio capacity/identity mismatch')
    nodes = index.union(pd.DatetimeIndex([index[-1] + HOUR]))
    pnl = pd.Series(0., index=nodes)
    exposure = pnl.copy()
    weight = spec['execution']['slot_weight']
    for result in results.values():
        pnl += result['marks'].reindex(nodes).ffill().fillna(0.) * weight
        exposure += result['exposure'].reindex(nodes).ffill().fillna(0.) * weight
    return 1. + pnl, exposure


def block_interval(series, *, draws, block, seed, other=None):
    a = np.asarray(series, dtype=float)
    if len(a) < 2 or not np.isfinite(a).all():
        return None
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, len(a), size=(draws, math.ceil(len(a) / block)))
    idx = ((starts[..., None] + np.arange(block)) % len(a)).reshape(draws, -1)[:, :len(a)]
    sampled = a[idx]
    if other is None:
        estimates = sampled.mean(axis=1)
    else:
        b = np.asarray(other, dtype=float)
        if len(b) != len(a) or not np.isfinite(b).all() or np.std(a) == 0 or np.std(b) == 0:
            return None
        second = b[idx]
        x = sampled - sampled.mean(axis=1, keepdims=True)
        y = second - second.mean(axis=1, keepdims=True)
        denominator = np.sqrt((x * x).sum(axis=1) * (y * y).sum(axis=1))
        good = denominator > 0
        if good.sum() < draws * .9:
            return None
        estimates = (x[good] * y[good]).sum(axis=1) / denominator[good]
    return [float(v) for v in np.quantile(estimates, [.025, .975])]


def read_inputs(spec):
    path = Path(spec['source']['path']).resolve()
    if not path.is_file():
        raise ValueError('Frozen input is missing')
    wal = Path(str(path) + '-wal')
    if wal.exists() and wal.stat().st_size:
        raise ValueError('Nonempty WAL has no frozen input identity')
    before = digest(path)
    if before != spec['source']['sha256']:
        raise ValueError('Frozen input digest mismatch')
    end, start = pd.Timestamp(spec['source']['end_exclusive']), pd.Timestamp(spec['source']['start'])
    seal = pd.Timestamp(spec['source']['seal_exclusive'])
    if end > seal:
        raise ValueError('Requested research window crosses the seal')
    frames = {}
    with sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True) as conn:
        conn.execute('PRAGMA query_only=ON')
        invalid = conn.execute(
            'SELECT COUNT(*) FROM ohlcv_1h WHERE julianday(ts) IS NULL OR julianday(ts)>=julianday(?)',
            (seal.isoformat(),)).fetchone()[0]
        if invalid:
            raise ValueError('Input violates the research seal; prices not loaded')
        for symbol in spec['symbols']:
            stored = spec['source']['stored_symbols'][symbol]
            data = pd.read_sql_query(
                'SELECT ts,open,high,low,close,volume FROM ohlcv_1h WHERE symbol=? '
                'AND julianday(ts)>=julianday(?) AND julianday(ts)<julianday(?) ORDER BY ts',
                conn, params=(stored, (start - HOUR * spec['source']['warmup_hours']).isoformat(), end.isoformat()))
            data.index = pd.to_datetime(data.pop('ts'), utc=True)
            data = data[PRICE_COLS].apply(pd.to_numeric, errors='coerce')
            _validate_index(data)
            expected = pd.date_range(start, end - HOUR, freq='h', tz='UTC')
            if not data.loc[start:end - HOUR].index.equals(expected) or not _valid_prices(data).all():
                raise ValueError(f'{symbol}: noncontinuous or invalid frozen input; no selective trade removal')
            frames[symbol] = data
    if digest(path) != before:
        raise ValueError('Input changed while it was being read')
    return frames, dict(source=str(path), sha256=before, source_attribution=spec['source']['attribution'],
                        rows={s: len(f) for s, f in frames.items()}, seal=seal.isoformat())


def baseline_signals(symbol, frame, spec):
    from unittest.mock import patch
    from quant.trading import signal_builder
    raw = frame.reset_index(names='ts')
    raw['symbol'] = symbol
    # Fixed instrument geography is known before the study. Do not infer June's
    # session using a volume fingerprint calculated from the latest database.
    with patch.object(signal_builder, 'US_SESSION_OVERRIDE',
                      signal_builder.US_SESSION_OVERRIDE | set(spec['symbols'])):
        result = signal_builder.build_breakout_opening_signal(
            symbol, raw, **get_profile('research_default')['signal'])
    if result is None:
        return pd.DataFrame({'signal': 0}, index=frame.index)
    result.index = pd.DatetimeIndex(result['ts'])
    return result[['signal', 'sl_price']].reindex(frame.index).fillna({'signal': 0})


def _summary(results, curve, exposure, spec):
    trades = [t for result in results.values() for t in result['trades']]
    weight = spec['execution']['slot_weight']
    pnl = {s: sum(t['normalized_return'] for t in r['trades']) * weight for s, r in results.items()}
    start, end = pd.Timestamp(spec['source']['start']), pd.Timestamp(spec['source']['end_exclusive'])
    # Completed cash sessions retain genuine zero-trade sessions; the cutoff's
    # unfinished last US day cannot be counted as a completed observation.
    days = pd.date_range(start.normalize(), (end - pd.Timedelta(nanoseconds=1)).normalize(), freq='D')
    sessions = [d for d in days if (bounds := _session(d.date())) is not None and start <= bounds[0] and bounds[1] <= end]
    curve = curve.loc[start:end]
    session_pnl = pd.Series({d: float(curve.loc[d:d + pd.Timedelta(days=1)].iloc[-1]
                                     - (curve.loc[:d].iloc[-1] if d >= curve.index[0] else curve.iloc[0])) for d in sessions}, dtype=float)
    boot = spec['evaluation']['bootstrap']
    interval = block_interval(session_pnl, draws=boot['draws'], block=boot['block_sessions'], seed=boot['seed'])
    period_pnl = {}
    edges = [pd.Timestamp(x, tz='UTC') if pd.Timestamp(x).tz is None else pd.Timestamp(x)
             for x in spec['evaluation']['period_boundaries']]
    for a, b in zip(edges, edges[1:]):
        held = [t for t in trades if a <= pd.Timestamp(t['entry_time']) < b]
        period_pnl[f'{a.date()}..{b.isoformat()}'] = sum(t['normalized_return'] for t in held) * weight
    best = max(pnl, key=pnl.get) if pnl else None
    count_days = len({t['entry_time'][:10] for t in trades})
    total = sum(pnl.values())
    criteria = dict(net_positive=total > 0, ci_positive=interval is not None and interval[0] > 0,
                    sample_trades=len(trades) >= spec['evaluation']['minimum_historical_trades'],
                    sample_sessions=count_days >= spec['evaluation']['minimum_historical_entry_sessions'],
                    periods_positive=sum(v > 0 for v in period_pnl.values()) >= 2,
                    without_best_symbol_positive=best is not None and total - pnl[best] > 0)
    return dict(trades=len(trades), entry_sessions=count_days, total_return_pct=total * 100,
                hourly_mark_drawdown_pct=float((1. - curve / curve.cummax()).max() * 100),
                max_mark_exposure_pct=float(exposure.max() * 100),
                nominal_turnover=sum(2 * weight for _ in trades),
                price_return_pct=sum(t['price_return_before_slippage'] for t in trades) * weight * 100,
                slippage_drag_pct=sum(t['slippage_drag'] for t in trades) * weight * 100,
                fee_drag_pct=sum(t['fee_total'] for t in trades) * weight * 100,
                funding_scenario_drag_pct=sum(t['funding_paid'] for t in trades) * weight * 100,
                per_symbol_return_pct={k: v * 100 for k, v in pnl.items()},
                period_returns_pct={k: v * 100 for k, v in period_pnl.items()},
                mean_session_pnl_ci=interval, best_symbol=best,
                without_best_return_pct=(total - pnl[best]) * 100 if best else None,
                criteria=criteria, exploration_pass=all(criteria.values()),
                unnormalized_reference_leverage=trades[0]['leverage'] if trades else None,
                funding_break_even_total_bps_per_trade=(
                    sum(t['gross_return'] - t['fee_total'] for t in trades) / len(trades) * 10000 if trades else None)
                ), session_pnl


def run_study(spec):
    frames, inputs = read_inputs(spec)
    from quant.backtest.pipeline.base import BacktestContext
    source = Path(spec['source']['path'])
    context = BacktestContext(db_path_ohlcv=str(source), db_path_alpha=str(source),
                              db_path_universe=str(source.parent / 'universe.db'), data_dir=str(source.parent))
    operator = signal_operator(spec)
    signals = {s: operator.generate(s, frame, context) for s, frame in frames.items()}
    reference = {s: baseline_signals(s, frame, spec) for s, frame in frames.items()}
    result = dict(inputs=inputs, cases={}, candidate='MR-01', limitations=[
        'Exploration on previously used history, not an out-of-sample test.',
        'Snapshot row-level venue provenance not independently validated.',
        'Ungated fixed-basket breakout reference; not complete production replay.',
        '1h conservative ordering and funding scenarios are not actual exchange fills/funding.',
        'Fixed initial notional; hourly-close drawdown, not tick-level maximum drawdown.',
    ])
    for profile in [spec['costs']['primary_profile'], spec['costs']['sensitivity_profile']]:
        for funding in spec['costs']['funding_scenarios']:
            summaries, daily, curves = {}, {}, {}
            for name, series, baseline in [('mr01', signals, False), ('breakout_reference', reference, True)]:
                executions = {s: execute_events(s, frame, series[s], spec, profile, funding, baseline)
                              for s, frame in frames.items()}
                index = next(iter(frames.values())).index
                curve, exposure = portfolio(executions, index, spec)
                summary, sessions = _summary(executions, curve, exposure, spec)
                summaries[name] = dict(summary=summary, trades=[t for r in executions.values() for t in r['trades']],
                                       decisions=[d for r in executions.values() for d in r['decisions']])
                daily[name], curves[name] = sessions, curve
            a, b = daily['mr01'], daily['breakout_reference']
            if not a.index.equals(b.index):
                raise ValueError('Paired daily series calendars differ')
            corr = float(a.corr(b)) if a.std() > 0 and b.std() > 0 else None
            boot = spec['evaluation']['bootstrap']
            combined = (curves['mr01'] + curves['breakout_reference']) / 2
            summaries['comparison'] = dict(
                normalized_daily_correlation=corr,
                correlation_ci=block_interval(a, draws=boot['draws'], block=boot['block_sessions'],
                                              seed=boot['seed'], other=b),
                common_losing_sessions=int(((a < 0) & (b < 0)).sum()),
                mr_only_sessions=int(((a != 0) & (b == 0)).sum()),
                breakout_only_sessions=int(((a == 0) & (b != 0)).sum()),
                combo_50_50_return_pct=float((combined.iloc[-1] - 1.) * 100),
                combo_50_50_hourly_drawdown_pct=float((1. - combined / combined.cummax()).max() * 100))
            summaries['daily_initial_notional_pnl'] = {day.isoformat(): {'mr01': float(a.loc[day]),
                                                                        'breakout_reference': float(b.loc[day])}
                                                       for day in a.index}
            result['cases'][f'{profile}:funding={funding:g}'] = summaries
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--spec', type=Path, default=DEFAULT_SPEC)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    spec = load_spec(args.spec)
    for relative, expected in spec['source_code_sha256'].items():
        if digest(ROOT / relative) != expected:
            raise ValueError(f'Frozen dependency changed: {relative}')
    out = args.out.resolve()
    if not out.is_relative_to(ROOT / 'scratch') or out == ROOT / 'scratch':
        raise ValueError('Research output must have its own directory under scratch/')
    if out.exists():
        raise ValueError('Refusing to overwrite a previous research run')
    os.environ['PYTHON_DOTENV_DISABLED'] = '1'
    os.environ['XNLH_DATA_DIR'] = str(Path(spec['source']['path']).parent)
    result = run_study(spec)
    result['provenance'] = dict(spec_sha256=digest(args.spec), script_sha256=digest(Path(__file__)),
                                engine_sha256=digest(ROOT / 'quant/backtest/engine.py'))
    out.mkdir(parents=True, exist_ok=False)
    (out / 'results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    print(json.dumps({k: v['mr01']['summary'] for k, v in result['cases'].items()},
                     ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
