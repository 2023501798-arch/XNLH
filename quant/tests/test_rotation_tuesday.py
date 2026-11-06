"""Tuesday job: every failure alerts, a frozen decision finishes first, the registry moves as one."""
import json
import os
import runpy
import sqlite3
import sys
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import trading.alert
import universe.config as ucfg
from universe import registry, run_daily
from universe.db import init_db


class FakeAlert:
    sent = []

    def error(self, message):
        FakeAlert.sent.append(message)

    def send(self, message):
        FakeAlert.sent.append(message)


@pytest.fixture
def alerts(monkeypatch, tmp_path):
    FakeAlert.sent = []
    monkeypatch.setattr(trading.alert, 'TelegramAlert', FakeAlert)
    monkeypatch.setattr(run_daily, '_PROJECT_DIR', str(tmp_path))
    return FakeAlert


def test_a_crash_alerts_and_exits_nonzero(alerts, monkeypatch):
    def crash():
        raise ValueError('bad bar')
    monkeypatch.setattr(run_daily, 'main', crash)
    with pytest.raises(SystemExit) as stopped:
        run_daily.run()
    assert stopped.value.code == 1
    assert len(alerts.sent) == 1 and 'ValueError: bad bar' in alerts.sent[0]


def test_a_nonzero_exit_alerts(alerts, monkeypatch):
    monkeypatch.setattr(run_daily, 'main', lambda: sys.exit(1))
    with pytest.raises(SystemExit) as stopped:
        run_daily.run()
    assert stopped.value.code == 1
    assert len(alerts.sent) == 1 and '退出码 1' in alerts.sent[0]


@pytest.mark.parametrize('body', [lambda: None, lambda: sys.exit(0)])
def test_a_clean_end_stays_quiet(alerts, monkeypatch, body):
    monkeypatch.setattr(run_daily, 'main', body)
    try:
        run_daily.run()
    except SystemExit as stopped:
        assert stopped.code == 0
    assert alerts.sent == []


def test_a_broken_alert_still_exits_nonzero(alerts, monkeypatch):
    def refuse(self, message):
        raise OSError('network down')
    monkeypatch.setattr(FakeAlert, 'error', refuse)
    def crash():
        raise ValueError('bad bar')
    monkeypatch.setattr(run_daily, 'main', crash)
    with pytest.raises(SystemExit) as stopped:
        run_daily.run()
    assert stopped.value.code == 1


def test_cron_environment_gets_telegram_settings_and_nothing_else(alerts, monkeypatch, tmp_path):
    for key in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID', 'SOME_PRIVATE_KEY'):
        monkeypatch.setenv(key, 'placeholder')
        monkeypatch.delenv(key)
    (tmp_path / '.env').write_text(
        '# comment\nSOME_PRIVATE_KEY=0xabc\nTELEGRAM_BOT_TOKEN=tok\nTELEGRAM_CHAT_ID=42\n', encoding='utf-8')
    seen = {}
    monkeypatch.setattr(run_daily, 'main', lambda: seen.update(os.environ))
    run_daily.run()
    assert seen['TELEGRAM_BOT_TOKEN'] == 'tok' and seen['TELEGRAM_CHAT_ID'] == '42'
    assert 'SOME_PRIVATE_KEY' not in seen


def test_the_cron_entry_reports_a_failure(alerts, monkeypatch, tmp_path):
    """The `python -m` entry the crontab uses. A held lock stops it before any database is opened."""
    fcntl = pytest.importorskip('fcntl')
    for key in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID'):
        monkeypatch.setenv(key, 'placeholder')
        monkeypatch.delenv(key)
    lock = tmp_path / 'daily.lock'
    monkeypatch.setenv('XNLH_RUN_DAILY_LOCK', str(lock))
    monkeypatch.setattr(sys, 'argv', ['run_daily'])
    with open(lock, 'w') as holder:
        fcntl.flock(holder.fileno(), fcntl.LOCK_EX)
        with pytest.raises(SystemExit) as stopped:
            runpy.run_module('universe.run_daily', run_name='__main__')
    assert stopped.value.code == 1
    assert len(alerts.sent) == 1 and '退出码 1' in alerts.sent[0]


def test_two_names_for_one_hour_count_once(tmp_path, monkeypatch):
    path = tmp_path / 'bars.db'
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE ohlcv_1h (symbol TEXT, ts TEXT)')
        for ts in range(400):
            conn.execute('INSERT INTO ohlcv_1h VALUES (?, ?)', ('XYZ-AMD', str(ts)))
            conn.execute('INSERT INTO ohlcv_1h VALUES (?, ?)', ('AMD', str(ts)))
    monkeypatch.setattr(ucfg, '_STOCK_PERP_DB_PATH', str(path))
    assert registry._count_1h_bars('XYZ-AMD') == 400


@pytest.fixture
def universe_db(tmp_path, monkeypatch):
    path = str(tmp_path / 'universe.db')
    monkeypatch.setattr(ucfg, '_DB_PATH', path)
    monkeypatch.setattr('universe.db._DB_PATH', path)
    init_db(path)
    return path


def states(path):
    with sqlite3.connect(path) as conn:
        return dict(conn.execute('SELECT symbol, state FROM symbols'))


def test_interrupted_rotation_leaves_the_whole_old_pool(universe_db):
    with sqlite3.connect(universe_db) as conn:
        conn.executemany('INSERT INTO symbols (symbol, state) VALUES (?, ?)',
                         [('A', 'PRODUCTION'), ('B', 'PRODUCTION'), ('C', 'SHADOW')])
        conn.execute("""CREATE TRIGGER stop_at_c BEFORE INSERT ON state_log WHEN NEW.symbol='C'
                        BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
    before = states(universe_db)
    with patch('universe.asset_score_v2.compute_asset_scores',
               return_value=[{'symbol': 'C', 'L_score': 1}]):
        with pytest.raises(sqlite3.IntegrityError):
            registry._check_rotation()
    assert states(universe_db) == before
    with sqlite3.connect(universe_db) as conn:
        assert conn.execute('SELECT COUNT(*) FROM state_log').fetchone()[0] == 0


def test_rotation_applies_all_changes(universe_db):
    with sqlite3.connect(universe_db) as conn:
        conn.executemany('INSERT INTO symbols (symbol, state) VALUES (?, ?)',
                         [('A', 'PRODUCTION'), ('C', 'SHADOW')])
    with patch('universe.asset_score_v2.compute_asset_scores',
               return_value=[{'symbol': 'C', 'L_score': 1}]):
        assert len(registry._check_rotation()) == 2
    assert states(universe_db) == {'A': 'SHADOW', 'C': 'PRODUCTION'}


@pytest.fixture
def pipeline(universe_db, alerts, monkeypatch, tmp_path):
    """The real main() and rotation code around stubbed data steps, recording the order."""
    calls = []
    for name in ('step1_scan', 'step2_evaluate', 'step3_score', 'step35_v2_pipeline',
                 'step46_breadth_gate', 'step5_report'):
        monkeypatch.setattr(run_daily, name, lambda name=name: calls.append(name))
    monkeypatch.setattr(run_daily, 'init_db', lambda: None)
    monkeypatch.setattr(run_daily, 'evaluate_transitions', lambda **kw: [])
    monkeypatch.setattr(run_daily, 'step45_bridge', lambda: calls.append('bridge'))
    monkeypatch.setattr(run_daily, 'get_all_symbols',
                        lambda: [{'symbol': 'XYZ-A', 'state': 'PRODUCTION'}])
    monkeypatch.setattr(sys, 'argv', ['run_daily', '--skip-refresh'])
    monkeypatch.setenv('XNLH_RUN_DAILY_LOCK', str(tmp_path / 'daily.lock'))
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    with sqlite3.connect(universe_db) as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)')
        conn.execute("INSERT INTO kv VALUES ('rotation_bridge_pending', ?)",
                     (json.dumps({'date': today, 'pool': ['XYZ-A']}),))
    return calls, today


def kv(path, key):
    with sqlite3.connect(path) as conn:
        row = conn.execute('SELECT v FROM kv WHERE k=?', (key,)).fetchone()
    return row[0] if row else None


def test_pending_decision_finishes_before_anything_can_fail(pipeline, universe_db):
    calls, today = pipeline
    run_daily.main()
    assert calls[0] == 'bridge' and calls.index('bridge') < calls.index('step1_scan')
    assert calls.count('bridge') == 1, 'a finished decision must not bridge again'
    assert kv(universe_db, 'last_rotation_date') == today
    assert kv(universe_db, 'rotation_bridge_pending') is None
    assert len(FakeAlert.sent) == 1
    assert 'XYZ-A' in FakeAlert.sent[0] and '(1/5)' in FakeAlert.sent[0] and '少于 5 个' in FakeAlert.sent[0]


def test_a_full_pool_reports_without_a_warning(alerts):
    pool = ['A', 'B', 'C', 'D', 'E']
    run_daily._report_rotation({'date': '2026-11-10', 'pool': pool})
    assert '(5/5)' in alerts.sent[0] and '少于' not in alerts.sent[0]


def test_a_failed_report_does_not_undo_the_rotation(alerts, monkeypatch):
    def refuse(self, message):
        raise OSError('network down')
    monkeypatch.setattr(FakeAlert, 'send', refuse)
    run_daily._report_rotation({'date': '2026-11-10', 'pool': ['A']})


def test_failed_pending_bridge_stops_before_the_scan_can_move_the_registry(pipeline, universe_db, monkeypatch):
    calls, _ = pipeline
    def refuse():
        raise RuntimeError('ledger locked')
    monkeypatch.setattr(run_daily, 'step45_bridge', refuse)
    with pytest.raises(RuntimeError, match='ledger locked'):
        run_daily.main()
    assert calls == []
    assert kv(universe_db, 'rotation_bridge_pending') is not None
    assert kv(universe_db, 'last_rotation_date') is None


def test_changed_registry_is_refused_before_the_scan(pipeline, universe_db, monkeypatch):
    calls, _ = pipeline
    monkeypatch.setattr(run_daily, 'get_all_symbols',
                        lambda: [{'symbol': 'XYZ-Z', 'state': 'PRODUCTION'}])
    with pytest.raises(RuntimeError, match='Pending rotation pool changed'):
        run_daily.main()
    assert calls == []


def test_data_only_leaves_a_pending_decision_alone(pipeline, universe_db, monkeypatch):
    calls, _ = pipeline
    monkeypatch.setattr(sys, 'argv', ['run_daily', '--skip-refresh', '--data-only'])
    run_daily.main()
    assert 'bridge' not in calls
    assert kv(universe_db, 'rotation_bridge_pending') is not None


def refresh_with_failure(monkeypatch):
    import universe.data_refresh as refresh
    monkeypatch.setattr(refresh, '_fetch_listed_symbols', lambda: [])
    monkeypatch.setattr(refresh, 'refresh_stock_perp', lambda listed=None: (0, [('XYZ-Q', 'HTTPError')]))
    monkeypatch.setattr(refresh, 'assert_fresh', lambda listed=None: None)
    monkeypatch.setattr(refresh, 'refresh_alpha_os', lambda: (0, []))
    monkeypatch.setattr('universe.db.get_symbols_by_state', lambda state: [])


def test_failed_fetch_with_unreadable_ledger_stops_selection(monkeypatch):
    refresh_with_failure(monkeypatch)
    def unreadable(_name):
        raise sqlite3.OperationalError('disk I/O error')
    monkeypatch.setattr('trading.db.get_connection', unreadable)
    with pytest.raises(RuntimeError, match='账本'):
        run_daily.step15_refresh_data()


def test_failed_fetch_outside_a_readable_ledger_continues(monkeypatch, tmp_path):
    refresh_with_failure(monkeypatch)
    path = tmp_path / 'trading.db'
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE pool_symbols (symbol TEXT)')
        conn.execute("INSERT INTO pool_symbols VALUES ('AMD')")
    monkeypatch.setattr('trading.db.get_connection', lambda _name: sqlite3.connect(path))
    run_daily.step15_refresh_data()
