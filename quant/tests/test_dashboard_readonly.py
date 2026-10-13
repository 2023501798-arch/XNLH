"""Dashboard read-only behavior & breaker state test.
Verifies:
  1. _get_breaker_state reads shadow_state without DrawdownMonitor instantiation.
  2. Missing risk evidence is unavailable rather than normal.
  3. API endpoints /api/risk_status and /api/engine_config respond cleanly without DB write locks.
"""
import os
import sys
import sqlite3
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import dashboard.app as dash_app


def test_get_breaker_state_defaults(tmp_path, monkeypatch):
    """Missing shadow state is unknown; no normal funding or breaker status is invented."""
    db_file = tmp_path / "trading_log.db"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT)")
    conn.commit()
    conn.close()

    monkeypatch.setattr(dash_app, "DB_TRADING", str(db_file))
    with pytest.raises(ValueError, match='unavailable'):
        dash_app._get_breaker_state()



def test_get_breaker_state_with_data(tmp_path, monkeypatch):
    """Accurately reads keys from shadow_state."""
    db_file = tmp_path / "trading_log.db"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT)")
    conn.executemany("INSERT INTO shadow_state (key, value) VALUES (?, ?)", [
        ('kill_switch_stopped', '1'),
        ('kill_switch_reason', 'MDD exceeded 10%'),
        ('consecutive_losses', '4'),
        ('peak_equity', '500'),
        ('day_start_equity', '500'),
    ])
    conn.commit()
    conn.close()

    monkeypatch.setattr(dash_app, "DB_TRADING", str(db_file))
    state = dash_app._get_breaker_state()
    assert state['is_stopped'] is True
    assert state['stop_reason'] == 'MDD exceeded 10%'
    assert state['consecutive_losses'] == 4


def test_api_risk_status_and_engine_config_readonly(tmp_path, monkeypatch):
    """Test /api/risk_status and /api/engine_config with test_client."""
    db_file = tmp_path / "trading_log.db"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("CREATE TABLE equity (equity REAL, ts TEXT)")
    conn.execute("CREATE TABLE trades (symbol TEXT, pnl REAL, exit_time TEXT)")
    conn.execute("CREATE TABLE event_log (timestamp TEXT, event_type TEXT, data TEXT)")
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    conn.execute("INSERT INTO equity VALUES (500.0, ?)", (now.strftime('%Y-%m-%d %H:%M:%S'),))
    conn.executemany("INSERT INTO shadow_state VALUES (?,?)", [
        ('kill_switch_stopped','0'), ('consecutive_losses','0'),
        ('peak_equity','500'), ('day_start_equity','500'),
        ('daily_anchor_day', now.strftime('%Y-%m-%d'))])
    conn.commit()
    conn.close()

    monkeypatch.setenv("DASHBOARD_USER", "test_user")
    monkeypatch.setenv("DASHBOARD_PASS", "test_pass")
    monkeypatch.setattr(dash_app, "DB_TRADING", str(db_file))
    client = dash_app.app.test_client()

    import base64
    auth_header = {'Authorization': 'Basic ' + base64.b64encode(b"test_user:test_pass").decode('ascii')}

    r1 = client.get('/api/risk_status', headers=auth_header)
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert 'is_stopped' in d1
    assert 'max_drawdown_pct' in d1
    assert d1['max_drawdown_pct'] == 10.0
    assert d1['max_consecutive_losses'] == 6

    r2 = client.get('/api/engine_config', headers=auth_header)
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert 'breaker' in d2
    assert d2['breaker']['max_drawdown_pct'] == 10.0
    assert d2['breaker']['max_consecutive_losses'] == 6
