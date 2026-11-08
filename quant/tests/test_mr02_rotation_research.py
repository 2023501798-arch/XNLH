"""Offline research: causal membership, observed fee units and actual engine wiring."""
import copy
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'archive/research/mr02-rotation-20261108/research.py'
LOADER = importlib.util.spec_from_file_location('mr02_study_tests', SCRIPT)
m = importlib.util.module_from_spec(LOADER)
LOADER.loader.exec_module(m)


@pytest.fixture
def spec():
    return m.load_spec()


def bars(start='2026-05-01', count=1000, volume=1.):
    index = pd.date_range(start, periods=count, freq='h', tz='UTC')
    return pd.DataFrame({'open': 100., 'high': 100.1, 'low': 99.9,
                         'close': 100., 'volume': volume}, index=index)


def test_selection_cannot_see_unclosed_or_future_bars(spec):
    a, b = bars(volume=1.), bars(volume=2.)
    at = a.index[800] + pd.Timedelta(minutes=15)
    before = m.select_pool({'AAA': a, 'BBB': b}, at, spec)
    changed = a.copy()
    changed.loc[changed.index >= at.floor('h'), 'volume'] = 1e12
    after = m.select_pool({'AAA': changed, 'BBB': b}, at, spec)
    assert before == after
    assert before['selected'] == ['BBB', 'AAA']
    assert pd.Timestamp(before['last_closed_bar']) + m.mr.HOUR <= at


@pytest.mark.parametrize('broken', ['short', 'gap', 'nan', 'inf', 'negative_volume', 'zero_volume'])
def test_invalid_past_never_enters_or_gets_silently_filled(spec, broken):
    frame = bars()
    at = frame.index[800] + pd.Timedelta(minutes=15)
    if broken == 'short':
        frame = frame.iloc[100:]
    elif broken == 'gap':
        frame = frame.drop(frame.index[400])
    elif broken == 'nan':
        frame.loc[frame.index[400], 'close'] = np.nan
    elif broken == 'inf':
        frame.loc[frame.index[400], 'volume'] = np.inf
    elif broken == 'negative_volume':
        frame.loc[frame.index[400], 'volume'] = -1.
    else:
        frame.loc[:, 'volume'] = 0.
    result = m.select_pool({'AAA': frame}, at, spec)
    assert result['selected'] == []
    assert result['excluded']['AAA']


def test_future_delisting_is_not_used_to_drop_asset_early(spec):
    a, b = bars(volume=2.), bars(volume=1.)
    at = a.index[800] + pd.Timedelta(minutes=15)
    truncated_future = a.loc[a.index <= at.floor('h')]
    assert m.select_pool({'AAA': truncated_future, 'BBB': b}, at, spec)['selected'] == ['AAA', 'BBB']


def test_top_five_and_stable_alphabetical_tie_break(spec):
    frames = {s: bars() for s in ['ZZZ', 'EEE', 'DDD', 'CCC', 'BBB', 'AAA']}
    out = m.select_pool(frames, frames['AAA'].index[800], spec)
    assert out['selected'] == ['AAA', 'BBB', 'CCC', 'DDD', 'EEE']
    assert out['idle_weight'] == 0.


def test_short_pool_stays_in_cash_not_reweighted(spec):
    out = m.select_pool({'AAA': bars()}, bars().index[800], spec)
    assert out['selected'] == ['AAA']
    assert out['idle_weight'] == pytest.approx(.8)


def test_new_listing_becomes_eligible_only_after_history_is_available(spec):
    frame = bars()
    assert not m.select_pool({'AAA': frame}, frame.index[719], spec)['selected']
    assert m.select_pool({'AAA': frame}, frame.index[720], spec)['selected'] == ['AAA']


def test_rotation_dates_are_nonoverlapping_tuesdays_and_clipped_at_seal(spec):
    periods = m.rotation_periods(spec)
    assert len(periods) == 8
    for n, (a, b) in enumerate(periods):
        assert a.weekday() == 1 and (a.hour, a.minute) == (12, 15)
        assert b > a
        if n:
            assert periods[n - 1][1] == a
    assert periods[-1][1] == pd.Timestamp(spec['source']['seal_exclusive'])


def test_real_fee_is_0864_bps_each_side_and_stress_separate(spec):
    p = m.cost_profile(spec, 'xyz_observed')
    assert p['engine']['fee_taker'] == .0000864
    assert p['engine']['fee_maker'] == .0000864
    assert p['engine']['slippage'] == .0002
    assert m.cost_profile(spec, 'research_stress')['engine']['fee_taker'] == .0005


def test_actual_engine_receives_fee_on_both_legs(spec):
    frame = bars('2026-06-10 13:00', 8)
    trade = m.simulate_event(frame, frame.index[0], 1, spec, 'xyz_observed', 0.)
    assert trade['fee_total'] == pytest.approx(.0001728)
    assert trade['funding_paid'] == 0.
    assert trade['net_return'] == pytest.approx(trade['gross_return'] - .0001728)


def test_selected_future_gap_aborts_not_reselects(spec):
    frame = bars()
    at = frame.index[800] + pd.Timedelta(minutes=15)
    gap = frame.drop(frame.index[805])
    assert m.select_pool({'AAA': gap}, at, spec)['selected'] == ['AAA']
    with pytest.raises(ValueError, match='selected period'):
        m.validate_selected_period('AAA', gap, at, frame.index[820])


def test_signals_outside_membership_cannot_execute_and_daily_cap_preserved(spec):
    frame = bars('2026-06-10 13:00', 8)
    signals = pd.DataFrame({'signal': [1, -1, 0, 0, 0, 0, 0, 0]}, index=frame.index)
    local = copy.deepcopy(spec)
    local['source'].update(start='2026-06-10 15:00:00+00:00',
                           end_exclusive='2026-06-10 20:00:00+00:00')
    out = m.execute_events('ARM', frame, signals, local, 'xyz_observed', 0.)
    assert len(out['trades']) == 1
    assert pd.Timestamp(out['trades'][0]['entry_time']).hour == 15
    assert out['trades'][0]['direction'] == -1


def test_reference_uses_known_us_identity_not_later_volume_fingerprint(spec, monkeypatch):
    from quant.trading import signal_builder
    monkeypatch.setattr(signal_builder, 'classify_session',
                        lambda sym: 'US' if sym in signal_builder.US_SESSION_OVERRIDE else pytest.fail('fingerprint'))
    out = m.mr.baseline_signals('CRCL', bars('2026-06-10 00:00', 48), spec)
    assert out.index.tz is not None


def test_source_with_postseal_rows_rejected_before_prices(spec, tmp_path):
    import sqlite3
    p = tmp_path / 'input.db'
    with sqlite3.connect(p) as conn:
        conn.execute('CREATE TABLE ohlcv_1h (symbol TEXT,ts TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL)')
        conn.execute("INSERT INTO ohlcv_1h VALUES ('ARM','2026-09-29 12:00:00',1,1,1,1,1)")
    spec['source'].update(path=str(p), sha256=m.mr.digest(p))
    with pytest.raises(ValueError, match='seal'):
        m.read_inputs(spec)


def test_frozen_digest_and_nonempty_wal_rejected(spec, tmp_path):
    p = tmp_path / 'input.db'
    p.write_bytes(b'not a database')
    spec['source']['path'] = str(p)
    with pytest.raises(ValueError, match='digest'):
        m.read_inputs(spec)
    Path(str(p) + '-wal').write_bytes(b'unbound wal')
    with pytest.raises(ValueError, match='WAL'):
        m.read_inputs(spec)


@pytest.mark.parametrize('field,value', [('fee_taker', -1.), ('slippage', float('nan')), ('fee_taker', True)])
def test_invalid_cost_config_cannot_run(spec, tmp_path, field, value):
    spec['costs']['primary'][field] = value
    p = tmp_path / 'spec.json'; p.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match='cost'):
        m.load_spec(p)


def test_empty_universe_is_recorded_as_cash(spec):
    index = pd.date_range('2026-06-09', '2026-06-10', freq='h', tz='UTC')
    curve, exposure = m.aggregate({}, {}, index, spec)
    assert (curve == 1.).all() and (exposure == 0.).all()


def test_full_pipeline_empty_signals_has_eight_cases_and_keeps_cash(spec, monkeypatch):
    """Actual selector, signal and engine adapter orchestration; no real data reads."""
    frame = bars('2026-05-01', 41 * 24 + 21)
    local = copy.deepcopy(spec)
    local['symbols'] = ['ARM']
    local['universe']['control_symbols'] = ['ARM']
    local['source']['end_exclusive'] = '2026-06-10 20:00:00+00:00'
    monkeypatch.setattr(m, 'read_inputs', lambda _: ({'ARM': frame}, {'synthetic': True}))
    out = m.run_study(local)
    assert len(out['cases']) == 8
    assert out['selections'][0]['selected'] == ['ARM']
    assert out['selections'][0]['idle_weight'] == pytest.approx(.8)
    for case in out['cases'].values():
        for name in ['mr02', 'breakout_reference']:
            assert case[name]['summary']['trades'] == 0
            assert case[name]['summary']['total_return_pct'] == 0.
            assert not case[name]['summary']['exploration_pass']


def test_duplicate_clock_and_timezone_are_rejected(spec):
    frame = bars()
    with pytest.raises(ValueError, match='unique'):
        m.select_pool({'AAA': pd.concat([frame, frame.iloc[-1:]])}, frame.index[800], spec)
    with pytest.raises(ValueError, match='UTC'):
        m.select_pool({'AAA': frame}, '2026-06-01 00:00:00', spec)
