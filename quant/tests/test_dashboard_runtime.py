"""B batch: observable runtime facts must never reuse stale success or create data."""
import base64
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import dashboard.app as dash

NOW = datetime(2026, 10, 27, 12, 15, tzinfo=timezone.utc)

@pytest.fixture
def runtime_client(tmp_path, monkeypatch):
    monkeypatch.setenv('DASHBOARD_USER', 'runtime-fixture')
    monkeypatch.setenv('DASHBOARD_PASS', 'fixture-pass')
    monkeypatch.setattr(dash, '_DATA_DIR', str(tmp_path))
    monkeypatch.setattr(dash, 'DB_TRADING', str(tmp_path/'trading_log.db'))
    monkeypatch.setattr(dash, 'DB_ALPHA', str(tmp_path/'alpha_os.db'))
    monkeypatch.setattr(dash, 'UNIVERSE_DB', str(tmp_path/'universe.db'))
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        if args[0] == 'crontab':
            return SimpleNamespace(returncode=0, stdout="*/5 * * * * /opt/xnlh/bin/xnlh-ops heartbeat\n15 12 * * 2 python3 -m quant.universe.run_daily\n", stderr="")
        if args[0] == 'systemctl' and 'show' in args and any(str(a).startswith('--property=') for a in args):
            chunks = ['Id='+unit+'\nLoadState=loaded\nActiveState=active\nSubState=running\nMemoryCurrent=1048576' for unit in ('xnlh-real.service','xnlh-dashboard.service','xnlh-market-collector.service')]
            return SimpleNamespace(returncode=0, stdout='\n\n'.join(chunks), stderr='')
        return SimpleNamespace(returncode=0, stdout='active', stderr='')
    monkeypatch.setattr(dash.subprocess, 'run', run)
    dash._CACHE_STORE.clear()
    dash._POOL_CACHE.update(ts=0, rows=None)
    client = dash.app.test_client()
    client.environ_base['HTTP_AUTHORIZATION']='Basic '+base64.b64encode(b'runtime-fixture:fixture-pass').decode()
    return client, tmp_path, calls

def check(payload, name):
    return next(row for row in payload['runtime']['checks'] if row['id']==name)

def private_runtime(root, now=NOW):
    stamp=lambda dt:dt.strftime('%Y-%m-%d %H:%M:%S')
    with sqlite3.connect(root/'trading_log.db') as c:
        c.executescript("CREATE TABLE equity(ts,equity,positions); CREATE TABLE pool_symbols(symbol,config,updated_at); CREATE TABLE shadow_state(key,value);")
        c.execute("INSERT INTO equity VALUES (?,785,0)",(stamp(now-timedelta(seconds=20)),))
        c.execute("INSERT INTO pool_symbols VALUES ('GME','{}',?)",(stamp(now-timedelta(days=1)),))
        c.execute("INSERT INTO shadow_state VALUES ('breadth_gate_state',?)",(json.dumps(dict(state='ON',b_now=.1,asof=stamp(now-timedelta(hours=5)))),))
    with sqlite3.connect(root/'alpha_os.db') as c:
        c.execute("CREATE TABLE ohlcv_1h(symbol,ts,close)")
        c.execute("INSERT INTO ohlcv_1h VALUES ('GME',?,100)",(stamp(now.replace(minute=0,second=0,microsecond=0)-timedelta(hours=1)),))
    with sqlite3.connect(root/'universe.db') as c:
        c.execute("CREATE TABLE kv(k,v)")
        c.execute("INSERT INTO kv VALUES ('last_rotation_date',?)",
                  ((now - timedelta(days=1)).date().isoformat(),))
    logs=root/'logs'; logs.mkdir()
    (logs/'heartbeat.log').write_text('[heartbeat] checking\n[OK] '+stamp(now-timedelta(minutes=1))+'\n')
    os.utime(logs/'heartbeat.log',(now.timestamp(),now.timestamp()))
    (root/'real_heartbeat_state.json').write_text(json.dumps(dict(fail_count=0,last_ok=now.timestamp()-60,last_alert=0)))
    for name in ('market_data','trades'):
        part=root/name/'GME';part.mkdir(parents=True)
        p=part/'20261027_12.jsonl.gz';p.write_bytes(b'file-metadata-only')
        os.utime(p,(now.timestamp()-20,now.timestamp()-20))

def test_system_runtime_missing_sources_are_explicit_without_creating(runtime_client):
    client,root,calls=runtime_client
    result=client.get('/api/system_status')
    assert result.status_code==200
    data=result.json
    assert 'dca' not in [s['name'] for s in data['services']]
    assert data['runtime']['scope']=='dashboard_host'
    assert data['runtime']['observed_at']
    assert data['runtime']['checks']
    assert all(c['status']!='ok' for c in data['runtime']['checks'])
    assert list(root.iterdir())==[]
    assert all('sudo' not in cmd and not any('.env' in str(x) for x in cmd) for cmd in calls)

def test_system_runtime_keeps_independent_facts_and_is_readonly(runtime_client,monkeypatch):
    client,root,calls=runtime_client
    now=datetime.now(timezone.utc)
    private_runtime(root,now)
    before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob('*.db')}
    result=client.get('/api/system_status')
    assert result.status_code==200
    data=result.json
    assert check(data,'engine_heartbeat')['status']=='ok'
    assert check(data,'engine_candles')['status']=='ok'
    assert check(data,'l2_samples')['status']=='ok'
    assert check(data,'trade_samples')['status']=='ok'
    assert check(data,'gate')['status']=='blocked'
    assert check(data,'alerts')['status']=='unknown'
    assert check(data,'pool_bridge')['status']=='ok'
    assert check(data,'heartbeat_job')['status']=='ok'
    assert data['runtime']['jobs']
    assert before=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob('*.db')}
    assert all('dca.service' not in cmd for cmd in calls)
    assert sum(cmd[0]=='systemctl' for cmd in calls)==1

def test_runtime_latest_failure_is_not_hidden_by_old_ok(runtime_client):
    client,root,_=runtime_client
    private_runtime(root,datetime.now(timezone.utc))
    log=root/'logs/heartbeat.log'
    log.write_text('[OK] '+datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')+'\n[FAIL 3] secret-token-never-export\n')
    data=client.get('/api/system_status').json
    assert check(data,'heartbeat_job')['status']=='error'
    assert 'secret-token-never-export' not in json.dumps(data)

def test_runtime_fetch_failure_does_not_reuse_old_success(runtime_client,monkeypatch):
    client,root,_=runtime_client
    private_runtime(root,datetime.now(timezone.utc))
    assert check(client.get('/api/system_status').json,'engine_heartbeat')['status']=='ok'
    (root/'trading_log.db').unlink()
    current=client.get('/api/system_status').json
    assert check(current,'engine_heartbeat')['status']!='ok'
    assert check(current,'gate')['status']!='ok'
    assert check(current,'l2_samples')['status']=='ok'

@pytest.mark.parametrize('kind', ['future_equity','bad_equity_time','missing_pool_member','forming_only','future_bar','future_gate','stale_gate','bad_gate','pending_bridge','old_heartbeat','unfinished_heartbeat','future_sample','old_samples','broken_alert'])
def test_runtime_edge_cases_are_not_green(runtime_client,kind):
    from quant.dashboard.runtime_status import build_runtime_status
    _,root,_=runtime_client
    private_runtime(root)
    targets={'future_equity':'engine_heartbeat','bad_equity_time':'engine_heartbeat','missing_pool_member':'engine_candles',
             'forming_only':'engine_candles','future_bar':'engine_candles','future_gate':'gate','stale_gate':'gate','bad_gate':'gate',
             'pending_bridge':'pool_bridge','old_heartbeat':'heartbeat_job','unfinished_heartbeat':'heartbeat_job',
             'future_sample':'l2_samples','old_samples':'l2_samples','broken_alert':'alerts'}
    with sqlite3.connect(root/'trading_log.db') as c:
        if kind in ('future_equity','bad_equity_time'):
            c.execute('UPDATE equity SET ts=?',('2099-01-01 00:00:00' if kind=='future_equity' else '2026-10-27',))
        if kind=='missing_pool_member':
            c.execute("INSERT INTO pool_symbols VALUES ('MISSING','{}','2026-10-26 00:00:00')")
        if kind in ('future_gate','stale_gate','bad_gate'):
            raw='{"state":"OFF","state":"ON","b_now":0.1,"asof":"2026-10-27 06:00:00"}' if kind=='bad_gate' else json.dumps(dict(state='OFF',b_now=.1,asof='2099-01-01 00:00:00' if kind=='future_gate' else '2026-10-20 00:00:00'))
            c.execute("UPDATE shadow_state SET value=?",(raw,))
    if kind in ('forming_only','future_bar'):
        with sqlite3.connect(root/'alpha_os.db') as c:
            if kind=='forming_only':c.execute('DELETE FROM ohlcv_1h')
            c.execute("INSERT INTO ohlcv_1h VALUES ('GME',?,100)",('2026-10-27 12:00:00' if kind=='forming_only' else '2099-01-01 00:00:00',))
    if kind=='pending_bridge':
        with sqlite3.connect(root/'universe.db') as c:c.execute("INSERT INTO kv VALUES ('rotation_bridge_pending','{}')")
    if kind in ('old_heartbeat','unfinished_heartbeat'):
        log=root/'logs/heartbeat.log'
        log.write_text('[OK] 2026-10-20 12:00:00\n' if kind=='old_heartbeat' else '[OK] 2026-10-27 12:14:00\n[heartbeat] new run')
        os.utime(log,(NOW.timestamp(),NOW.timestamp()))
    if kind in ('future_sample','old_samples'):
        t=NOW.timestamp()+3600 if kind=='future_sample' else NOW.timestamp()-3600
        for directory in ('market_data','trades'):
            p=root/directory/'GME/20261027_12.jsonl.gz';os.utime(p,(t,t))
    if kind=='broken_alert':(root/'real_heartbeat_state.json').write_text('{"fail_count":true,"last_alert":NaN}')
    payload={'runtime':build_runtime_status(root,root/'trading_log.db',root/'alpha_os.db',root/'universe.db',now=NOW)}
    assert check(payload,targets[kind])['status']!='ok'
    if kind=='old_samples':assert check(payload,'trade_samples')['status']=='idle'

def test_runtime_alert_receipt_is_recorded_without_claiming_delivery(runtime_client):
    from quant.dashboard.runtime_status import build_runtime_status
    _,root,_=runtime_client
    private_runtime(root)
    (root/'real_heartbeat_state.json').write_text(json.dumps(dict(fail_count=3,last_ok=0,last_alert=NOW.timestamp()-10)))
    data={'runtime':build_runtime_status(root,root/'trading_log.db',root/'alpha_os.db',root/'universe.db',now=NOW)}
    assert check(data,'alerts')['status']=='recorded'
    assert 'last_alert' in check(data,'alerts')['source']

def test_runtime_cron_never_exports_commands_or_environment(runtime_client,monkeypatch):
    from quant.dashboard import runtime_status as runtime
    def run(args,**kwargs):
        return SimpleNamespace(returncode=0,stdout='SECRET_TOKEN=private-value\n*/5 * * * * /opt/xnlh/bin/xnlh-ops heartbeat --secret=private-value\n',stderr='')
    monkeypatch.setattr(runtime.subprocess,'run',run)
    jobs=runtime.scheduled_jobs()
    assert next(row for row in jobs if row['id']=='heartbeat')['status']=='configured'
    assert 'private-value' not in json.dumps(jobs)
    monkeypatch.setattr(runtime.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=1,stdout='SVC_REAL:active',stderr='private-value'))
    assert all(row['status']=='unknown' for row in runtime.collect_services())

def test_runtime_freshness_endpoint_excludes_forming_bars(runtime_client):
    client,root,_=runtime_client
    now=datetime.now(timezone.utc)
    private_runtime(root,now)
    current=now.replace(minute=0,second=0,microsecond=0).strftime('%Y-%m-%d %H:%M:%S')
    with sqlite3.connect(root/'alpha_os.db') as c:c.execute("INSERT INTO ohlcv_1h VALUES ('GME',?,110)",(current,))
    rows=client.get('/api/data_status').json['ohlcv_1h']
    assert rows and rows[0]['last_ts']<current

def test_runtime_authentication_precedes_all_probes(runtime_client,monkeypatch):
    client,root,calls=runtime_client
    client.environ_base.pop('HTTP_AUTHORIZATION')
    assert client.get('/api/system_status').status_code==401
    assert not calls and not list(root.iterdir())


def test_compact_status_preserves_gate_and_skips_runtime_probes(runtime_client, monkeypatch):
    client, root, calls = runtime_client
    private_runtime(root, datetime.now(timezone.utc))
    expected = client.get('/api/system_status').json
    calls.clear()

    def forbidden(*args, **kwargs):
        pytest.fail('compact system status invoked full diagnostics')

    monkeypatch.setattr(dash, 'build_runtime_status', forbidden)
    response = client.get('/api/system_status?details=0')
    assert response.status_code == 200
    assert response.headers['Cache-Control'] == 'no-store'
    assert response.headers['X-Content-Type-Options'] == 'nosniff'
    assert 'runtime' not in response.json
    assert response.json['services'] == expected['services']
    assert any(s['name'] == 'breadth-gate' and s['status'] == 'on' for s in response.json['services'])
    assert len(calls) == 1 and calls[0][0] == 'systemctl'
    with sqlite3.connect(root/'trading_log.db') as db:
        db.execute("UPDATE shadow_state SET value='invalid'")
    current = client.get('/api/system_status?details=0').json
    assert next(s for s in current['services'] if s['name'] == 'breadth-gate')['status'] == 'none'
    unauth = dash.app.test_client().get('/api/system_status?details=0')
    assert unauth.status_code == 401
    assert unauth.headers['Cache-Control'] == 'no-store'
