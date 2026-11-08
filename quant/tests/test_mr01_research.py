"""MR-01 research only: causal signals, actual SLTPEngine wiring and sealed input."""
import copy
import json
import sqlite3
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import importlib.util

_SCRIPT = Path(__file__).resolve().parents[2] / "archive/research/mr01-20261107/mean_reversion_mr01.py"
_MODULE_SPEC = importlib.util.spec_from_file_location("xnlh_mr01_study", _SCRIPT)
mr = importlib.util.module_from_spec(_MODULE_SPEC)
_MODULE_SPEC.loader.exec_module(mr)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def spec():
    return mr.load_spec()


def bars(index, closes=None):
    values = np.full(len(index), 100.0) if closes is None else np.asarray(closes, dtype=float)
    return pd.DataFrame({'open': values, 'high': values + .1, 'low': values - .1,
                         'close': values, 'volume': np.ones(len(index))}, index=index)


def execution_frame(start='2026-06-10 13:00', count=8):
    return bars(pd.date_range(start, periods=count, freq='h', tz='UTC'))


def zero_costs(monkeypatch):
    original = mr.get_profile
    def no_cost(name):
        profile = copy.deepcopy(original(name))
        profile['engine'].update(fee_taker=0., fee_maker=0., slippage=0.)
        return profile
    monkeypatch.setattr(mr, 'get_profile', no_cost)


@pytest.mark.parametrize('direction', [1, -1])
def test_reentry_signal_has_real_positive_and_mirror_control(spec, direction):
    closes = [100.] + [100. + (-1) ** i for i in range(1, 23)] + [95., 98.]
    if direction < 0:
        closes = [200. - x for x in closes]
    frame = bars(pd.date_range('2026-06-09 13:00', periods=25, freq='h', tz='UTC'), closes)
    result = mr.build_signal_frame(frame, spec)
    assert result.signal.iloc[-1] == direction
    assert result.er.iloc[-1] <= spec['signal']['er_max']
    assert not result.signal.iloc[:-1].any()


def test_future_mutation_never_changes_the_past_and_flat_has_no_signal(spec):
    closes = [100.] + [100. + (-1) ** i for i in range(1, 23)] + [95., 98.]
    frame = bars(pd.date_range('2026-06-09 13:00', periods=45, freq='h', tz='UTC'), closes + [100.] * 20)
    changed = frame.copy()
    changed.iloc[25:, :4] *= 3
    pd.testing.assert_frame_equal(mr.build_signal_frame(frame, spec).iloc[:25],
                                  mr.build_signal_frame(changed, spec).iloc[:25])
    assert not mr.build_signal_frame(execution_frame(count=50), spec).signal.any()


def test_bad_prices_or_missing_hour_disable_the_affected_window(spec):
    frame = execution_frame(count=60)
    frame.iloc[30, frame.columns.get_loc('close')] = np.nan
    output = mr.build_signal_frame(frame, spec)
    assert not output.valid.iloc[30:55].any()
    assert not output.signal.iloc[30:55].any()
    gap = execution_frame(count=60).drop(execution_frame(count=60).index[30])
    assert not mr.build_signal_frame(gap, spec).valid.iloc[30:54].any()
    duplicated = pd.concat([execution_frame(), execution_frame().iloc[-1:]])
    with pytest.raises(ValueError, match='unique'):
        mr.build_signal_frame(duplicated, spec)


@pytest.mark.parametrize('direction', [1, -1])
def test_next_bar_entry_and_deadline_never_see_deadline_high_low(spec, monkeypatch, direction):
    zero_costs(monkeypatch)
    frame = execution_frame()
    frame.loc[frame.index[0], ['high', 'low']] = [200., 1.]
    frame.loc[pd.Timestamp('2026-06-10 17:00', tz='UTC'), ['high', 'low']] = [200., 1.]
    trade = mr.simulate_event(frame, frame.index[0], direction, spec, 'research_default', 0.)
    assert trade['entry_time'] == '2026-06-10T14:00:00+00:00'
    assert trade['exit_time'] == '2026-06-10T17:00:00+00:00'
    assert trade['exit_type'] == 'timeout'
    assert trade['exit_price'] == 100.
    assert trade['net_return'] == 0.


@pytest.mark.parametrize('direction', [1, -1])
def test_same_bar_stop_wins_over_target_and_gap_is_not_a_magic_stop(spec, monkeypatch, direction):
    zero_costs(monkeypatch)
    frame = execution_frame()
    frame.loc[frame.index[1], ['high', 'low']] = [102., 98.]
    stopped = mr.simulate_event(frame, frame.index[0], direction, spec, 'research_default', 0.)
    assert stopped['exit_type'].startswith('fixed_sl')
    assert stopped['net_return'] == pytest.approx(-.015)
    gap = execution_frame()
    gap.loc[gap.index[2], ['open', 'high', 'low', 'close']] = (
        [95., 95.1, 94.9, 95.] if direction == 1 else [105., 105.1, 104.9, 105.])
    trade = mr.simulate_event(gap, gap.index[0], direction, spec, 'research_default', 0.)
    assert trade['exit_price'] == (95. if direction == 1 else 105.)
    assert trade['net_return'] == pytest.approx(-.05)


def test_fees_are_taker_on_both_legs_and_funding_is_separate(spec, monkeypatch):
    zero_costs(monkeypatch)
    no_cost = mr.get_profile
    def fee_only(name):
        p = no_cost(name)
        p['engine'].update(fee_taker=.0005, fee_maker=.00001)
        return p
    monkeypatch.setattr(mr, 'get_profile', fee_only)
    frame = execution_frame()
    frame.loc[frame.index[1], 'high'] = 102.
    trade = mr.simulate_event(frame, frame.index[0], 1, spec, 'research_default', 0.)
    assert trade['exit_type'].startswith('take_profit')
    assert trade['fee_total'] == .001
    assert trade['funding_paid'] == 0.
    funded = mr.simulate_event(execution_frame(), frame.index[0], 1, spec, 'research_default', .0001)
    assert funded['funding_paid'] == .0001
    assert funded['net_return'] == pytest.approx(-.0011)


@pytest.mark.parametrize('start,exit_at', [
    ('2026-06-10 18:00', '2026-06-10T20:00:00+00:00'),
    ('2026-11-27 16:00', '2026-11-27T18:00:00+00:00'),
])
def test_cash_close_and_half_day_are_real_open_boundary_exits(spec, monkeypatch, start, exit_at):
    zero_costs(monkeypatch)
    frame = execution_frame(start)
    trade = mr.simulate_event(frame, frame.index[0], 1, spec, 'research_default', 0.)
    assert trade['exit_time'] == exit_at and trade['exit_type'] == 'market_close'


def test_holiday_or_preopen_and_missing_boundary_never_invent_a_fill(spec):
    for stamp in ['2026-07-03 13:00', '2026-11-09 13:00']:
        frame = execution_frame(stamp)
        with pytest.raises(ValueError, match='session'):
            mr.simulate_event(frame, frame.index[0], 1, spec, 'research_default', 0.)
    frame = execution_frame(count=3)
    with pytest.raises(ValueError, match='boundary'):
        mr.simulate_event(frame, frame.index[0], 1, spec, 'research_default', 0.)


def test_first_daily_event_only_and_five_initial_slots(spec, monkeypatch):
    zero_costs(monkeypatch)
    frame = execution_frame()
    signals = pd.DataFrame({'signal': [1, 0, -1, 0, 0, 0, 0, 0]}, index=frame.index)
    results = {}
    for symbol in spec['symbols']:
        results[symbol] = mr.execute_events(symbol, frame, signals, spec, 'research_default', 0.)
        assert len(results[symbol]['trades']) == 1
        assert any(x['reason'] == 'daily_limit' for x in results[symbol]['decisions'])
    equity, exposure = mr.portfolio(results, frame.index, spec)
    assert equity.iloc[-1] == pytest.approx(1.)
    assert exposure.max() <= 1. + 1e-12
    assert (exposure >= 0.).all()


def test_mutating_post_deadline_candles_cannot_change_booked_trade(spec, monkeypatch):
    zero_costs(monkeypatch)
    frame = execution_frame()
    first = mr.simulate_event(frame, frame.index[0], 1, spec, 'research_default', 0.)
    frame.loc[frame.index >= pd.Timestamp(first['exit_time']), ['high', 'low']] = [400., .1]
    assert mr.simulate_event(frame, frame.index[0], 1, spec, 'research_default', 0.) == first


def test_pair_bootstrap_keeps_pairs_and_constant_correlation_is_not_nan():
    a = pd.Series(np.arange(40, dtype=float))
    interval = mr.block_interval(a, draws=100, block=5, seed=7, other=a)
    assert interval == pytest.approx([1., 1.])
    assert mr.block_interval(a * 0, draws=100, block=5, seed=7, other=a) is None


def test_seal_check_precedes_ohlc_reads_and_database_is_unchanged(spec, tmp_path):
    path = tmp_path / 'alpha_os.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE ohlcv_1h(ts TEXT,symbol TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL)')
        db.execute("INSERT INTO ohlcv_1h VALUES('2026-09-29 12:00:00','ARM',1,1,1,1,1)")
    cfg = copy.deepcopy(spec)
    cfg['source'].update(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    before = path.read_bytes()
    with pytest.raises(ValueError, match='seal'):
        mr.read_inputs(cfg)
    assert path.read_bytes() == before


def test_operator_uses_actual_pure_function(spec):
    frame = execution_frame(count=30)
    output = mr.signal_operator(spec).generate('ARM', frame, None)
    pd.testing.assert_frame_equal(output, mr.build_signal_frame(frame, spec))


def test_non_utc_index_is_rejected(spec):
    frame = execution_frame()
    frame.index = frame.index.tz_convert('America/New_York')
    with pytest.raises(ValueError, match='UTC'):
        mr.build_signal_frame(frame, spec)


def test_trade_and_hourly_marks_reconcile_all_costs(spec):
    frame = execution_frame()
    signals = pd.DataFrame({'signal': [1, 0, 0, 0, 0, 0, 0, 0]}, index=frame.index)
    result = mr.execute_events('ARM', frame, signals, spec, 'research_default', .0001)
    trade = result['trades'][0]
    reconciled = (trade['price_return_before_slippage'] - trade['slippage_drag']
                  - trade['fee_total'] - trade['funding_paid'])
    assert trade['normalized_return'] == pytest.approx(reconciled)
    assert result['marks'].iloc[-1] == pytest.approx(trade['normalized_return'])
    assert result['marks'].loc[pd.Timestamp(trade['mark_end'])] == pytest.approx(trade['normalized_return'])
    assert result['exposure'].iloc[-1] == 0.


def test_reference_uses_known_us_identity_without_reading_a_volume_fingerprint(spec, monkeypatch):
    from quant.config import session_detect
    def forbidden(*args, **kwargs):
        raise AssertionError('A historical reference must not query a latest-volume classifier')
    monkeypatch.setattr(session_detect, 'detect_by_volume', forbidden)
    frame = execution_frame(count=72)
    result = mr.baseline_signals('ARM', frame, spec)
    assert result.index.equals(frame.index)
    assert set(result['signal']).issubset({-1, 0, 1})


def test_real_local_readonly_loader_checks_continuity_and_digest(spec, tmp_path):
    path = tmp_path / 'alpha_os.db'
    cfg = copy.deepcopy(spec)
    start = pd.Timestamp('2026-06-10 12:00', tz='UTC')
    end = start + pd.Timedelta(hours=12)
    cfg['source'].update(path=str(path), start=start.isoformat(), end_exclusive=end.isoformat())
    frame = bars(pd.date_range(start, end - pd.Timedelta(hours=1), freq='h', tz='UTC'))
    with sqlite3.connect(path) as db:
        for symbol in cfg['symbols']:
            rows = frame.reset_index(names='ts')
            rows['ts'] = rows['ts'].astype(str)
            rows['symbol'] = symbol
            rows.to_sql('ohlcv_1h', db, if_exists='append', index=False)
    cfg['source']['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    before = path.read_bytes()
    data, manifest = mr.read_inputs(cfg)
    assert set(data) == set(cfg['symbols']) and manifest['sha256'] == cfg['source']['sha256']
    assert path.read_bytes() == before
    with sqlite3.connect(tmp_path / 'universe.db') as db:
        db.execute('CREATE TABLE symbols(symbol TEXT)')
    study = mr.run_study(cfg)
    json.dumps(study, allow_nan=False)
    assert len(study['cases']) == 4
    for case in study['cases'].values():
        assert case['mr01']['summary']['trades'] == 0
        assert case['mr01']['summary']['exploration_pass'] is False
    assert path.read_bytes() == before
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM ohlcv_1h WHERE symbol='ARM' AND ts=(SELECT MIN(ts) FROM ohlcv_1h)")
    cfg['source']['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match='noncontinuous'):
        mr.read_inputs(cfg)


def test_nonempty_wal_cannot_be_ignored_by_immutable_input(spec, tmp_path):
    source = tmp_path / 'alpha_os.db'
    source.write_bytes(b'fixture')
    Path(str(source) + '-wal').write_bytes(b'pending input')
    cfg = copy.deepcopy(spec)
    cfg['source'].update(path=str(source), sha256=hashlib.sha256(source.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match='WAL'):
        mr.read_inputs(cfg)


def test_execution_record_is_portable_json_without_numpy_scalars(spec):
    frame = execution_frame()
    trade = mr.simulate_event(frame, frame.index[0], 1, spec, 'research_default', .0001)
    encoded = json.dumps(trade, allow_nan=False)
    assert json.loads(encoded)['direction'] == 1


def test_script_boots_without_an_inherited_pythonpath():
    import os
    import subprocess
    import sys
    env = dict(os.environ, PYTHON_DOTENV_DISABLED='1', PYTHONDONTWRITEBYTECODE='1')
    env.pop('PYTHONPATH', None)
    result = subprocess.run([sys.executable, str(mr.__file__), '--help'],
                            cwd=ROOT / 'scratch', env=env, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert '--spec' in result.stdout and '--out' in result.stdout


def test_stop_on_the_first_event_does_not_reopen_on_later_daily_signal(spec, monkeypatch):
    zero_costs(monkeypatch)
    frame = execution_frame()
    frame.loc[frame.index[1], ['high', 'low']] = [102., 98.]
    signals = pd.DataFrame({'signal': [1, 0, -1, 0, 0, 0, 0, 0]}, index=frame.index)
    result = mr.execute_events('ARM', frame, signals, spec, 'research_default', 0.)
    assert len(result['trades']) == 1
    assert result['trades'][0]['exit_type'].startswith('fixed_sl_same_bar')
    assert result['decisions'][-1]['reason'] == 'daily_limit'
