"""Data-path regressions through actual Flask routes, SQLite WAL and shared panel JS."""
import base64
import json
from pathlib import Path
import sqlite3
import subprocess
from datetime import datetime, timezone

import pytest
import dashboard.app as dash
from test_go_config_evidence_regressions import NODE_HARNESS_JS, _get_node_runtime

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def data_client(tmp_path, monkeypatch):
    for name, filename in [('DB_TRADING', 'trading.db'), ('DB_ALPHA', 'alpha.db'),
                           ('STOCK_PERP_DB', 'alpha.db'), ('UNIVERSE_DB', 'universe.db')]:
        monkeypatch.setattr(dash, name, str(tmp_path / filename))
    monkeypatch.setenv('DASHBOARD_USER', 'fixture')
    monkeypatch.setenv('DASHBOARD_PASS', 'fixture-pass')
    monkeypatch.setattr(dash, '_ensure_price_thread', lambda: None)
    monkeypatch.setattr(dash, 'PRICE_CACHE', {'data': {}, 'last_updated': 0})
    dash._CACHE_STORE.clear()
    dash._POOL_CACHE.update(ts=0, rows=None)
    now = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.executescript("""
            CREATE TABLE equity(ts,equity);
            CREATE TABLE shadow_state(key,value);
            CREATE TABLE position_snapshots(ts,symbol,size,entry_price,mark_price);
            CREATE TABLE pool_symbols(symbol,config,updated_at);
        """)
        c.execute('INSERT INTO equity VALUES (?,1000)', (now,))
        c.execute("INSERT INTO position_snapshots VALUES (?,'__FLAT__',0,0,0)", (now,))
        c.execute("INSERT INTO pool_symbols VALUES ('CRWV',?,?)", ('{"weight":1}', now))
    with sqlite3.connect(dash.DB_ALPHA) as c:
        c.execute('CREATE TABLE ohlcv_1h(ts,symbol,close)')
        c.execute("INSERT INTO ohlcv_1h VALUES (?,'CRWV',100)", (now,))
    with sqlite3.connect(dash.UNIVERSE_DB) as c:
        c.executescript('CREATE TABLE kv(k,v); CREATE TABLE symbols(symbol,base_asset,state);')
    client = dash.app.test_client()
    client.environ_base['HTTP_AUTHORIZATION'] = 'Basic ' + base64.b64encode(b'fixture:fixture-pass').decode()
    return client


def count_history_reads(monkeypatch):
    calls = []
    original = dash._open_readonly_db
    def traced(*args, **kwargs):
        c = original(*args, **kwargs)
        c.set_trace_callback(lambda sql: calls.append(sql))
        return c
    monkeypatch.setattr(dash, '_open_readonly_db', traced)
    return calls


def test_price_history_shares_reader_and_reloads_after_wal_commit(data_client, monkeypatch):
    monkeypatch.setattr(dash, 'pool_symbols', lambda: ['CRWV', 'AMD'])
    opens = []
    open_db = dash._open_readonly_db

    def traced(path, **kwargs):
        opens.append(path)
        return open_db(path, **kwargs)

    monkeypatch.setattr(dash, '_open_readonly_db', traced)
    with sqlite3.connect(dash.DB_ALPHA) as writer:
        writer.execute('PRAGMA journal_mode=WAL')
        writer.execute('PRAGMA wal_autocheckpoint=0')
        writer.execute("INSERT INTO ohlcv_1h VALUES ('2000-01-01 00:00:00','CRWV',90)")
        writer.commit()
        expected = {'CRWV': [90, 100], 'AMD': []}
        assert data_client.get('/api/price_history').json == expected
        assert data_client.get('/api/price_history').json == expected
        assert opens == [dash.DB_ALPHA]
        writer.execute("INSERT INTO ohlcv_1h VALUES ('2000-01-01 00:00:00','AMD',50)")
        writer.commit()
        assert data_client.get('/api/price_history').json == {'CRWV': [90, 100], 'AMD': [50]}
        assert opens == [dash.DB_ALPHA, dash.DB_ALPHA]


def test_price_history_missing_db_is_unavailable_and_not_created(data_client, monkeypatch):
    monkeypatch.setattr(dash, 'pool_symbols', lambda: ['CRWV'])
    missing = Path(dash.DB_ALPHA).with_name('missing.db')
    monkeypatch.setattr(dash, 'DB_ALPHA', str(missing))
    assert data_client.get('/api/price_history').status_code == 503
    assert not missing.exists()


def test_base_history_reused_beyond_fast_ttl_but_current_equity_remains_fresh(data_client, monkeypatch):
    calls = count_history_reads(monkeypatch)
    now = [100.0]
    monkeypatch.setattr(dash.time, 'monotonic', lambda: now[0])
    first = data_client.get('/api/position_monitor')
    assert first.status_code == 200 and first.json['valid']
    now[0] += 2.1  # Actual client interval is longer than the old 1.5s route cache.
    again = data_client.get('/api/position_monitor')
    assert again.json['equity'] == 1000
    assert sum('SELECT COUNT(*), MAX(equity)' in s for s in calls) == 1
    assert sum('SELECT ts, equity FROM equity ORDER BY' in s for s in calls) == 2
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('UPDATE equity SET equity=1001')
    now[0] += 2.1
    changed = data_client.get('/api/position_monitor')
    assert changed.json['equity'] == 1001 and changed.json['base_capital'] == 1001
    assert sum('SELECT COUNT(*), MAX(equity)' in s for s in calls) == 2


def test_baseline_cache_invalidates_on_wal_commit_without_main_file_change(data_client):
    writer = sqlite3.connect(dash.DB_TRADING)
    try:
        writer.execute('PRAGMA journal_mode=WAL')
        writer.execute('PRAGMA wal_autocheckpoint=0')
        writer.commit()
        assert dash._get_ledger_base_and_peak() == (1000, 1000)
        main_before = Path(dash.DB_TRADING).read_bytes()
        writer.execute("INSERT INTO shadow_state VALUES ('base_capital','900')")
        writer.execute("INSERT INTO equity VALUES ('2000-01-01 00:00:00',1200)")
        writer.commit()
        assert Path(dash.DB_TRADING).read_bytes() == main_before
        assert dash._get_ledger_base_and_peak() == (900, 1200)
        writer.execute("UPDATE shadow_state SET value='not-numeric'")
        writer.commit()
        with pytest.raises(ValueError, match='Capital baseline'):
            dash._get_ledger_base_and_peak()
        writer.execute("UPDATE shadow_state SET value='950'")
        writer.commit()
        assert dash._get_ledger_base_and_peak() == (950, 1200)
    finally:
        writer.close()


def test_baseline_cache_does_not_survive_database_replacement_or_missing_source(data_client, tmp_path):
    assert dash._get_ledger_base_and_peak() == (1000, 1000)
    source = Path(dash.DB_TRADING)
    replacement = tmp_path / 'replacement.db'
    with sqlite3.connect(replacement) as c:
        c.executescript('CREATE TABLE equity(ts,equity);CREATE TABLE shadow_state(key,value);')
        c.execute("INSERT INTO equity VALUES ('2000-01-01 00:00:00',700)")
    replacement.replace(source)
    assert dash._get_ledger_base_and_peak() == (700, 700)
    source.unlink()
    with pytest.raises(ValueError):
        dash._get_ledger_base_and_peak()
    assert not source.exists()


def test_account_only_poll_never_invokes_slow_market_helpers(data_client, monkeypatch):
    pm = {'valid': True, 'equity': 1000, 'position_count': 0}
    monkeypatch.setattr(dash, '_get_position_monitor_data', lambda: pm)
    def forbidden():
        raise AssertionError('Account response must not invoke market or signal computation')
    for name in ['_get_factors_data', '_get_market_radar_data', '_get_signals_data']:
        monkeypatch.setattr(dash, name, forbidden)
    response = data_client.get('/api/fast_poll?account=1')
    assert response.status_code == 200
    assert response.json['position_monitor'] == pm
    assert not {'factors', 'market_radar', 'signals'} & response.json.keys()



def test_account_poll_failure_and_recovery_keep_readonly_source_semantics(data_client):
    source = Path(dash.DB_TRADING)
    before = source.read_bytes()
    assert data_client.get('/api/fast_poll?account=1').json['position_monitor']['valid']
    assert source.read_bytes() == before
    with sqlite3.connect(source) as c:
        c.execute('UPDATE equity SET ts=?', ('2000-01-01 00:00:00',))
    # Bypass only the route's pre-existing 1.5s cache; the historical cache remains.
    dash._CACHE_STORE.pop('position_monitor', None)
    failed = data_client.get('/api/fast_poll?account=1')
    assert failed.status_code == 503
    assert failed.json['position_monitor']['equity'] is None
    assert failed.json['position_monitor']['valid'] is False
    with sqlite3.connect(source) as c:
        c.execute('UPDATE equity SET ts=(SELECT MAX(ts) FROM position_snapshots)')
    dash._CACHE_STORE.pop('position_monitor', None)
    assert data_client.get('/api/fast_poll?account=1').json['position_monitor']['valid']


def test_legacy_aggregate_reuses_individual_component_cache(data_client, monkeypatch):
    calls = []
    monkeypatch.setattr(dash, '_get_position_monitor_data', lambda: calls.append('account') or {'valid': True})
    monkeypatch.setattr(dash, '_get_factors_data', lambda: calls.append('factors') or [])
    monkeypatch.setattr(dash, '_get_market_radar_data', lambda: calls.append('radar') or [])
    for url in ['/api/position_monitor', '/api/factors', '/api/market_radar',
                '/api/fast_poll?signals=0', '/api/fast_poll?account=1']:
        assert data_client.get(url).status_code == 200
    assert calls == ['account', 'factors', 'radar']


def test_compact_pool_skips_metadata_and_does_not_write(data_client, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Compact pool must not launch systemctl')
    monkeypatch.setattr(dash.subprocess, 'run', forbidden)
    calls = count_history_reads(monkeypatch)
    source = Path(dash.DB_TRADING).read_bytes()
    response = data_client.get('/api/pool?details=0')
    assert response.status_code == 200 and response.json['pool'][0]['symbol'] == 'CRWV'
    assert response.json['details_loaded'] is False
    assert not any('COUNT(' in s or 'MAX(' in s for s in calls)
    assert Path(dash.DB_TRADING).read_bytes() == source


@pytest.mark.parametrize('folder', ['quant/dashboard', 'quant-go/pkg/serve/assets'])
def test_slow_metadata_and_market_cannot_hold_account_polling(folder):
    node = _get_node_runtime()
    if not node:
        pytest.skip('Node unavailable: actual shared panel script not verified')
    target = str(ROOT / folder / 'static/js/panel.js')
    if node.endswith('.exe'):
        target = subprocess.check_output(['wslpath', '-w', target], text=True).strip()
    harness = NODE_HARNESS_JS.replace(
        '  const elements = {};', '  const elements = {};const recorded=[];const scheduled=[];', 1)
    harness = harness.replace('  const mockFetch = async (url, opts) => {',
                              '  const mockFetch = async (url, opts) => {recorded.push(String(url));', 1)
    harness = harness.replace('    getEl,\n', '    getEl,recorded,scheduled,getComputedStyle:()=>({display:"none"}),\n', 1)
    harness = harness.replace('    setTimeout: (fn, ms) => {},',
                              '    setTimeout: (fn, ms) => {scheduled.push({fn,ms});},', 1)
    scenario = r"""
  if(scenario==='data_loading') {
    const assert=require('assert');
    let releaseConfig;
    const ctx=await createDOMContext(()=>new Promise(r=>releaseConfig=r));
    assert(!ctx.recorded.includes('/api/signals'),'Hidden full signal log is not initial data');
    assert.equal(ctx.getEl('siglog-count').textContent,'待加载','Unloaded log must not claim zero records');
    assert(ctx.recorded.includes('/api/pool?details=0'),'Initial pool must use lightweight member response');
    assert(ctx.scheduled.some(x=>x.ms===2000),'Account timer must start while engine_config is still pending');
    const pm={valid:true,equity:1234,base_capital:1000,position_count:0,details:{},prices:{}};
    let releaseFactors;let marketDone=false;let calls=[];
    ctx.fetch=async url=>{
      calls.push(String(url));
      if(String(url).startsWith('/api/fast_poll'))return {ok:true,json:async()=>({position_monitor:pm})};
      if(url==='/api/factors')return new Promise(r=>releaseFactors=r);
      return {ok:true,json:async()=>[]};
    };
    const market=ctx.evalInContext('pollMarket()').then(()=>marketDone=true);
    await new Promise(r=>setImmediate(r));
    await ctx.evalInContext('pollFast()');
    assert.equal(marketDone,false,'Fixture market request remains pending');
    assert.equal(ctx.evalInContext('DATA.equity'),1234,'Account paints without waiting for market indicators');
    assert(calls.includes('/api/fast_poll?account=1'));
    releaseFactors({ok:true,json:async()=>[]});await market;
    calls=[];
    ctx.fetch=async url=>{calls.push(String(url));return {ok:false,status:503};};
    await ctx.evalInContext('pollFast()');
    assert.equal(calls.length,1,'Real failure does not fan out to unrelated work');
    assert.equal(ctx.evalInContext('DATA.positionValid'),false);
    assert.equal(ctx.evalInContext('DATA.equity'),null);
    ctx.fetch=async()=>({ok:true,json:async()=>({position_monitor:pm})});
    await ctx.evalInContext('pollFast()');
    assert.equal(ctx.evalInContext('DATA.equity'),1234,'Next successful account poll recovers');
    ctx.evalInContext("DATA.factors=[{symbol:'OLD'}];marketRadarData=[{symbol:'OLD'}];");
    ctx.fetch=async()=>({ok:false,status:503});
    await ctx.evalInContext('pollMarket()');
    assert.equal(ctx.evalInContext('DATA.positionValid'),true,'Market failure must not invalidate account');
    assert.equal(ctx.evalInContext('DATA.factors.length'),0);
    assert.equal(ctx.evalInContext('marketRadarData.length'),0);
    let releaseCompact;
    ctx.getComputedStyle=()=>({display:'none'});
    ctx.fetch=async url=>String(url).includes('details=0')?new Promise(r=>releaseCompact=r):{ok:true,json:async()=>({pool:[{symbol:'NEW',weight:1}],production:[{sym:'NEW',q:1}]})};
    const compact=ctx.evalInContext('fetchPool()');
    await new Promise(r=>setImmediate(r));
    ctx.getComputedStyle=()=>({display:'block'});
    await ctx.evalInContext('fetchPool()');
    releaseCompact({ok:true,json:async()=>({pool:[{symbol:'OLD',weight:1}],details_loaded:false})});
    await compact;
    assert.equal(ctx.evalInContext('DATA.pool.pool[0].symbol'),'NEW','Late compact response must not revert current pool');
    assert.equal(ctx.evalInContext('DATA.pool.production[0].q'),1);
    releaseConfig({ok:true,json:async()=>({status:'unavailable'})});
    console.log(JSON.stringify({account_independent:true,hidden_signals_deferred:true}));return;
  }
"""
    harness = harness.replace("  if (scenario === 'codex_cases') {", scenario + "  if (scenario === 'codex_cases') {")
    proc = subprocess.run([node, '-', target, 'data_loading'], input=harness,
                          text=True, capture_output=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)['account_independent']


def test_account_waits_for_matching_latest_position_batch(data_client):
    from datetime import timedelta

    with sqlite3.connect(dash.DB_TRADING) as conn:
        now = conn.execute('SELECT MAX(ts) FROM equity').fetchone()[0]
        timestamp = datetime.strptime(now, '%Y-%m-%d %H:%M:%S')
        stale = (timestamp - timedelta(minutes=4)).strftime('%Y-%m-%d %H:%M:%S')
        conn.execute('UPDATE position_snapshots SET ts=?', (stale,))
    assert data_client.get('/api/position_monitor').status_code == 503
    assert data_client.get('/api/fast_poll?account=1').status_code == 503

    with sqlite3.connect(dash.DB_TRADING) as conn:
        conn.execute('UPDATE position_snapshots SET ts=?', (now,))
    dash._CACHE_STORE.pop('position_monitor', None)
    good = data_client.get('/api/position_monitor')
    assert good.status_code == 200
    assert good.json['asof'] == now and good.json['position_count'] == 0

    with sqlite3.connect(dash.DB_TRADING) as conn:
        future = (timestamp + timedelta(minutes=3)).strftime('%Y-%m-%d %H:%M:%S')
        conn.execute('INSERT INTO position_snapshots VALUES (?, ?, 1, 100, 101)', (future, 'CRWV'))
    dash._CACHE_STORE.pop('position_monitor', None)
    assert data_client.get('/api/position_monitor').status_code == 503


def test_profit_factor_uses_unrounded_totals(data_client):
    with sqlite3.connect(dash.DB_TRADING) as conn:
        conn.execute('CREATE TABLE trades(symbol,exit_price,pnl,exit_time,fee_total,funding_paid)')
        conn.executemany(
            "INSERT INTO trades VALUES ('CRWV',100,?,datetime('now'),0.05,0)",
            [(1.0,), (-0.004,)],
        )
    response = data_client.get('/api/trade_stats')
    assert response.status_code == 200
    assert response.json['avg_loss'] == 0
    assert response.json['gross_loss'] == 0.004
    assert response.json['profit_factor_status'] == 'finite'
    assert response.json['profit_factor'] == 250
