"""Local-copy comparisons: UTC windows, unchanged defaults and shared matching."""
import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from quant.scripts import compare_trades as compare


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / 'copy.db'
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE trades (trade_id TEXT, symbol TEXT, direction TEXT, entry_time TEXT, exit_time TEXT, entry_price REAL, exit_price REAL, pnl REAL)')
        conn.executemany('INSERT INTO trades VALUES (?, ?, ?, ?, ?, ?, ?, ?)', [
            ('before', 'ARM', 'LONG', '2026-09-11T13:00:00+00:00', '2026-09-11T14:00:00+00:00', 100, 101, 1),
            ('inside', 'ARM', 'LONG', '2026-09-14T15:00:07+00:00', '2026-09-14T18:00:00+00:00', 100, 101, 1),
            ('at-end', 'ARM', 'SHORT', '2026-09-29 10:00:00', '2026-09-29T12:00:00+00:00', 100, 101, -1),
            ('after', 'ARM', 'SHORT', '2026-09-30 13:00:00', '2026-09-30 14:00:00', 100, 101, -1),
        ])
    return path


def test_historical_interval_is_utc_half_open_and_readonly(ledger):
    before = hashlib.sha256(ledger.read_bytes()).hexdigest()
    rows = compare.load_closed_trades(ledger, start=datetime(2026, 9, 12, tzinfo=timezone.utc),
                                     end=datetime(2026, 9, 29, 12, tzinfo=timezone.utc))
    assert [r['trade_id'] for r in rows] == ['inside']
    assert hashlib.sha256(ledger.read_bytes()).hexdigest() == before


def test_missing_ledger_is_never_created(tmp_path):
    absent = tmp_path / 'absent.db'
    with pytest.raises(sqlite3.OperationalError):
        compare.load_closed_trades(absent)
    assert not absent.exists()


def test_explicit_window_is_not_silently_capped_at_fifteen(ledger, monkeypatch, capsys):
    with sqlite3.connect(ledger) as conn:
        for i in range(20):
            conn.execute("INSERT INTO trades VALUES (?, 'ARM', 'LONG', '2026-09-15 15:00:00', '2026-09-15 16:00:00', 100, 101, 1)", (f't{i}',))
    assert compare.main(['--live-db', str(ledger), '--start', '2026-09-12',
                         '--end', '2026-09-29 12:00', '--live-only']) == 0
    assert '21' in capsys.readouterr().out


@pytest.mark.parametrize('extra', [
    ['--start', '2026-09-12'],
    ['--end', '2026-09-29'],
    ['--start', 'bad', '--end', '2026-09-29'],
    ['--start', '2026-09-30', '--end', '2026-09-29'],
])
def test_bad_windows_fail_before_opening_a_ledger(extra, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('opened before argument validation')
    monkeypatch.setattr(compare, 'load_closed_trades', forbidden)
    with pytest.raises(SystemExit) as error:
        compare.main(['--live-db', 'unused', *extra])
    assert error.value.code == 2


def test_default_still_loads_recent_fifteen_and_seven_day_backtest(monkeypatch):
    seen = {}
    live = dict(trade_id='t', symbol='ARM', direction='LONG', entry_time='2026-09-14 15:00:00',
                exit_time='2026-09-14 16:00:00', entry_price=100, exit_price=101, pnl=1)
    def load(path, **kwargs):
        seen.update(kwargs)
        return [live]
    def run(symbols, start, end):
        assert (end - start).total_seconds() == 7 * 86400
        return [live]
    monkeypatch.setattr(compare, 'load_closed_trades', load)
    monkeypatch.setattr(compare, 'run_matching_backtest', run)
    assert compare.main(['--live-db', 'unused']) == 0
    assert seen == dict(limit=15, start=None, end=None)


def test_shared_matching_rejects_duplicate_ambiguous_and_invalid_direction():
    live = dict(trade_id='t', symbol='ARM', direction='LONG', entry_time='2026-09-14 15:00:07')
    model = dict(symbol='XYZ-ARM', direction=1, entry_time='2026-09-14 15:00:00')
    pairs, failures = compare.match_trade_entries([live], [model])
    assert pairs == [(live, model)] and not failures
    assert compare.match_trade_entries([live], [model, model])[1]
    assert compare.match_trade_entries([live, live], [model])[1]
    assert compare.match_trade_entries([dict(live, direction='unknown')], [dict(model, direction='unknown')])[1]


def test_history_main_uses_same_interval_for_replay_and_states_costs(ledger, monkeypatch, capsys):
    def run(symbols, start, end):
        assert symbols == ['ARM']
        assert start.isoformat() == '2026-09-12T00:00:00+00:00'
        assert end.isoformat() == '2026-09-29T12:00:00+00:00'
        return [dict(symbol='ARM', direction=1, entry_time='2026-09-14 15:00:00', entry_price=100, exit_price=101)]
    monkeypatch.setattr(compare, 'run_matching_backtest', run)
    assert compare.main(['--live-db', str(ledger), '--start', '2026-09-12', '--end', '2026-09-29T12:00:00Z']) == 0
    output = capsys.readouterr().out
    assert '研究口径成本' in output and '1/1' in output


@pytest.mark.parametrize('value', ['-1', 'nan', 'inf'])
def test_invalid_matching_tolerance_fails_before_data(value, monkeypatch):
    monkeypatch.setattr(compare, 'load_closed_trades', lambda *a, **kw: pytest.fail('read before validation'))
    with pytest.raises(SystemExit) as error:
        compare.main(['--live-db', 'unused', '--max-entry-delay-s', value])
    assert error.value.code == 2


def test_research_hour_tolerance_is_opt_in():
    live = dict(trade_id='t', symbol='SNDK', direction='SHORT', entry_time='2026-09-18 15:40:37')
    model = dict(symbol='SNDK', direction=-1, entry_time='2026-09-18 15:00:00')
    assert compare.match_trade_entries([live], [model])[1]
    pairs, failures = compare.match_trade_entries([live], [model], max_entry_delay_s=3600)
    assert len(pairs) == 1 and not failures
