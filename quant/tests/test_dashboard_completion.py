"""Existing dashboard: real read paths must distinguish unavailable from zero."""
import base64
import hashlib
import sqlite3
import json
from pathlib import Path
from datetime import datetime, timezone

import pytest
import dashboard.app as dash


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('DASHBOARD_USER', 'fixture')
    monkeypatch.setenv('DASHBOARD_PASS', 'fixture-pass')
    monkeypatch.setattr(dash, 'DB_TRADING', str(tmp_path / 'trading_log.db'))
    monkeypatch.setattr(dash, 'DB_ALPHA', str(tmp_path / 'alpha_os.db'))
    dash._CACHE_STORE.clear()
    dash._POOL_CACHE.update(ts=0, rows=None)
    c = dash.app.test_client()
    c.environ_base['HTTP_AUTHORIZATION'] = 'Basic ' + base64.b64encode(b'fixture:fixture-pass').decode()
    return c


def test_current_timestamps_are_utc():
    for raw in ('2026-10-25 09:37:00', '2026-10-25T09:37:00Z', '2026-10-25T17:37:00+08:00'):
        assert dash._normalize_ts_to_utc(raw) == datetime(2026, 10, 25, 9, 37, tzinfo=timezone.utc)


def test_missing_health_and_stats_never_create_or_report_zero(client, tmp_path):
    for route in ('health', 'trade_stats', 'account_evidence'):
        r = client.get('/api/' + route)
        assert r.status_code == 503
        assert r.json['valid'] is False
    assert list(tmp_path.iterdir()) == []


def test_nonfinite_snapshot_rejected(client):
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('CREATE TABLE position_snapshots(ts,symbol,size,entry_price,mark_price)')
        c.execute('INSERT INTO position_snapshots VALUES (?,?,?,?,?)',
                  (datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'), 'CRWV', float('inf'), 100, 101))
        c.execute('CREATE TABLE shadow_state(key,value)')
    with pytest.raises(ValueError):
        dash.engine_positions()


def test_health_reads_only_existing_database(client):
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('CREATE TABLE equity(ts,equity)')
        c.execute('INSERT INTO equity VALUES (?,?)', (datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'), 785.76))
    before = hashlib.sha256(open(dash.DB_TRADING, 'rb').read()).digest()
    assert client.get('/api/health').status_code == 200
    assert hashlib.sha256(open(dash.DB_TRADING, 'rb').read()).digest() == before


def test_system_gate_does_not_use_writable_state_getter(client, monkeypatch):
    import trading.state as state
    monkeypatch.setattr(state, 'get_breadth_gate', lambda: pytest.fail('writable getter reached'))
    monkeypatch.setattr(dash, 'get_service_status', lambda _: 'inactive')
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('CREATE TABLE shadow_state(key,value)')
        c.execute('INSERT INTO shadow_state VALUES (?,?)', ('breadth_gate_state', json.dumps(dict(
            state='ON', b_now=.1143, asof=datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')))))
    before = Path(dash.DB_TRADING).read_bytes()
    r = client.get('/api/system_status')
    assert r.status_code == 200
    assert next(s for s in r.json['services'] if s['name'] == 'breadth-gate')['status'] == 'on'
    assert Path(dash.DB_TRADING).read_bytes() == before


def test_preset_is_not_running_configuration(client):
    r = client.get('/api/engine_config')
    assert r.json['configuration_source'] == 'repository_profile'
    assert r.json['definition']['profile_id'] == 'live_hl'
    assert r.json['runtime']['status'] == 'unverified'
    assert r.json['runtime_verified'] is False


def test_retired_stream_does_not_occupy_worker(client):
    assert client.get('/api/stream').status_code == 410


def test_wsgi_factory_runs_same_credential_guard(client, monkeypatch):
    assert dash.create_production_app() is dash.app
    monkeypatch.setenv('HL_AGENT_PRIVATE_KEY', 'fixture-not-a-key')
    with pytest.raises(RuntimeError, match='trading credentials'):
        dash.create_production_app()


def test_lazy_public_price_worker_is_single_under_concurrent_requests(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    ready = threading.Event()
    calls = []
    def worker():
        calls.append(1)
        ready.set()
    monkeypatch.setattr(dash, '_bg_price_fetcher', worker)
    monkeypatch.setattr(dash, '_price_thread_started', False)
    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(lambda _: dash._ensure_price_thread(), range(32)))
    assert ready.wait(2)
    assert calls == [1]


def evidence_schema():
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.executescript('''
        CREATE TABLE account_evidence_collection_state(scope,source,payload);
        CREATE TABLE account_evidence_batches(scope,source,collected_at);
        CREATE TABLE account_evidence_events(scope,source);
        CREATE TABLE account_cost_heads(scope,lifecycle_id,revision,input_digest,payload,last_attempt_ms);
        CREATE TABLE account_cost_revisions(scope,lifecycle_id,revision,input_digest,payload);
        CREATE TABLE risk_decision_audit(trade_id,payload,sha256);
        ''')


def test_evidence_empty_and_missing_tables_distinct(client):
    sqlite3.connect(dash.DB_TRADING).close()
    result = client.get('/api/account_evidence').json
    assert result['valid'] is True
    assert all(not s['available'] for s in result['sections'])
    evidence_schema()
    before = Path(dash.DB_TRADING).read_bytes()
    result = client.get('/api/account_evidence').json
    assert all(s['available'] and not s['records'] for s in result['sections'])
    assert result['risk_eligible'] is False and result['nav_active'] is False
    assert Path(dash.DB_TRADING).read_bytes() == before


@pytest.mark.parametrize('payload', [
    '{"version":1,"trade":[]}',
    '{"version":1,"trade":{"trade_id":"other"}}',
    '{"version":1,"version":1,"trade":{"trade_id":"t"}}',
    '{"version":1,"trade":{"trade_id":"t"},"gross_pnl":1e999}',
    'x' * (1024 * 1024 + 1),
])
def test_corrupt_risk_section_is_unknown_without_hiding_others(client, payload):
    evidence_schema()
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('INSERT INTO risk_decision_audit VALUES (?,?,?)', ('t', payload, hashlib.sha256(payload.encode()).hexdigest()))
    r = client.get('/api/account_evidence')
    assert r.status_code == 200
    assert [s['available'] for s in r.json['sections']] == [True, True, False]


def test_collection_scope_and_cost_revision_binding(client):
    evidence_schema()
    scope = dict(network='mainnet', origin='https://api.hyperliquid.xyz', account='0x' + 'a'*40, abstraction='unifiedAccount')
    raw_scope = json.dumps(scope)
    now = int(datetime.now(timezone.utc).timestamp()*1000)
    payload = dict(scope=scope, source='FillFees', revision=1, anchor_ms=now-10000,
                   observed_through_ms=now-5000, next_start_ms=now-5000, last_attempt_ms=now-1000)
    cost = json.dumps(dict(status='Unallocated', reason='no lifecycle evidence'))
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('INSERT INTO account_evidence_collection_state VALUES (?,?,?)', (raw_scope, 'userFillsByTime', json.dumps(payload)))
        c.execute('INSERT INTO account_cost_heads VALUES (?,?,?,?,?,?)', (raw_scope,'life',1,'a'*64,cost,now))
        c.execute('INSERT INTO account_cost_revisions VALUES (?,?,?,?,?)', (raw_scope,'life',1,'a'*64,cost))
    r = client.get('/api/account_evidence')
    assert r.json['sections'][0]['records'][0]['source'] == 'userFillsByTime'
    assert '0x'+'a'*40 not in r.get_data(as_text=True)
    assert r.json['sections'][1]['records'][0]['stored_status'] == 'Unallocated'
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('UPDATE account_cost_revisions SET payload=?', ('{}',))
    assert client.get('/api/account_evidence').json['sections'][1]['available'] is False
