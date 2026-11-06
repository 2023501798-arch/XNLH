"""Frontend scheduling and backend cache regressions, entirely offline."""
import ast
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import threading
import time

import pytest
from test_go_config_evidence_regressions import NODE_HARNESS_JS, _get_node_runtime

ROOT = Path(__file__).resolve().parents[2]


def cache_namespace():
    tree = ast.parse((ROOT / 'quant/dashboard/app.py').read_text())
    definition = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'get_cached')
    scope = {'time': time, 'threading': threading, '_CACHE_STORE': {},
             '_CACHE_LOCKS': {}, '_CACHE_LOCKS_GUARD': threading.Lock()}
    exec(compile(ast.Module(body=[definition], type_ignores=[]), 'real_cache', 'exec'), scope)
    return scope


def test_cache_single_flight_independent_keys_and_error_recovery():
    ns = cache_namespace()
    entered, release = threading.Event(), threading.Event()
    calls = []
    def fetcher():
        calls.append(True)
        entered.set()
        assert release.wait(2)
        return {'value': 7}
    with ThreadPoolExecutor(max_workers=5) as pool:
        owner = pool.submit(ns['get_cached'], 'same', 10, fetcher)
        assert entered.wait(1)
        waiters = [pool.submit(ns['get_cached'], 'same', 10, fetcher) for _ in range(3)]
        # An expensive key must never hold the whole cache registry lock.
        assert pool.submit(ns['get_cached'], 'other', 10, lambda: 9).result(1) == 9
        time.sleep(.05)
        release.set()
        assert owner.result(1) == {'value': 7}
        assert all(f.result(1) == {'value': 7} for f in waiters)
    assert len(calls) == 1
    def failure():
        raise ValueError('private fixture failure')
    with pytest.raises(ValueError):
        ns['get_cached']('error', 1, failure)
    assert ns['get_cached']('error', 1, lambda: 11) == 11


def test_cache_ttl_begins_after_fetch_and_uses_monotonic_clock():
    class Clock:
        now = 10
        def monotonic(self): return self.now
        def time(self): return -100000  # wall clock is not a TTL clock
    ns = cache_namespace()
    clock = Clock()
    ns['time'] = clock
    def slow():
        clock.now += 20
        return 1
    assert ns['get_cached']('slow', 5, slow) == 1
    assert ns['get_cached']('slow', 5, lambda: 2) == 1
    clock.now += 6
    assert ns['get_cached']('slow', 5, lambda: 2) == 2


@pytest.mark.parametrize('folder', ['quant/dashboard', 'quant-go/pkg/serve/assets'])
def test_request_coalescing_group_serialization_and_real_failures(folder):
    node = _get_node_runtime()
    if not node:
        pytest.skip('Node unavailable')
    target = str(ROOT / folder / 'static/js/panel.js')
    if node.endswith('.exe'):
        target = subprocess.check_output(['wslpath', '-w', target], text=True).strip()
    scenario = r"""
  if(scenario==='performance') {
    const assert=require('assert');const ctx=await createDOMContext();
    const pm={valid:true,equity:1000,base_capital:1000,position_count:0,details:{},prices:{}};
    let release, calls=0;
    ctx.evalInContext('DATA.positionValid=true;DATA.equity=1000;DATA.baseCapital=1000;');
    ctx.fetch=()=>{calls++;return new Promise(r=>release=r)};
    const a=ctx.evalInContext('fetchPositionMonitor()');
    const b=ctx.evalInContext('fetchPositionMonitor()');
    await new Promise(r=>setImmediate(r));
    assert.equal(ctx.evalInContext('DATA.positionValid'),true,'Pending is not failed');
    assert.equal(calls,1,'Same URL shares one in-flight response');
    release({ok:true,json:async()=>pm});await Promise.all([a,b]);
    assert.equal(ctx.evalInContext('DATA.equity'),1000);
    ctx.fetch=async()=>({ok:false,status:503});
    await ctx.evalInContext('fetchPositionMonitor()');
    assert.equal(ctx.evalInContext('DATA.positionValid'),false,'Real failure still invalidates');
    calls=0;
    ctx.fetch=()=>{calls++;return new Promise(r=>release=r)};
    const x=ctx.evalInContext('pollFast()'), y=ctx.evalInContext('pollFast()');
    await new Promise(r=>setImmediate(r));assert.equal(calls,1);
    release({ok:true,json:async()=>({position_monitor:pm,factors:[],market_radar:[]})});
    await Promise.all([x,y]);
    ctx.fetch=async()=>{calls++;return {ok:false,status:500}};
    calls=0;await ctx.evalInContext('pollFast()');
    assert.equal(calls,1,'Server failure must not fan out to four fallback calls');
    assert.equal(ctx.evalInContext('DATA.positionValid'),true,'One failed request keeps the last account view');
    assert.equal(ctx.evalInContext('DATA.accountPollFailed'),true,'The kept view is marked as stale');
    assert.equal(ctx.evalInContext('DATA.equity'),1000);
    ctx.evalInContext('lastOkTs=Date.now()-91000;');
    await ctx.evalInContext('pollFast()');
    assert.equal(ctx.evalInContext('DATA.positionValid'),false,'Too old to trust becomes unknown');
    assert.equal(ctx.evalInContext('DATA.equity'),null);
    ctx.fetch=async()=>({ok:true,json:async()=>({position_monitor:pm,factors:[],market_radar:[]})});
    await ctx.evalInContext('pollFast()');
    assert.equal(ctx.evalInContext('DATA.positionValid'),true,'A real answer recovers');
    assert.equal(ctx.evalInContext('DATA.accountPollFailed'),false);
    const okAt=ctx.evalInContext('lastOkTs=Date.now()-5000');
    ctx.fetch=async()=>({ok:true,json:async()=>({position_monitor:{valid:false,status:'syncing',equity:null},factors:[],market_radar:[]})});
    await ctx.evalInContext('pollFast()');
    assert.equal(ctx.evalInContext('DATA.positionValid'),true,'A half-written batch keeps the last view');
    assert.equal(ctx.evalInContext('lastOkTs'),okAt,'A half-written batch is not a fresh answer');
    ctx.fetch=async()=>({ok:true,json:async()=>({position_monitor:{valid:false,status:'unavailable',equity:null},factors:[],market_radar:[]})});
    await ctx.evalInContext('pollFast()');
    assert.equal(ctx.evalInContext('DATA.positionValid'),false,'The server saying the account is unavailable still clears it');
    ctx.fetch=async()=>({ok:true,json:async()=>({position_monitor:pm,factors:[],market_radar:[]})});
    await ctx.evalInContext('pollFast()');
    ctx.fetch=async()=>{calls++;return {ok:false,status:500}};
    await ctx.evalInContext('pollFast()');
    ctx.getEl('eq-chart').querySelector=()=>ctx.getEl('eq-hover-zone');
    ctx.evalInContext('DATA.equityHistory=[1000,1001,999];DATA.equity=1000;DATA.baseCapital=1000;renderEquityChart();');
    const chart=ctx.getEl('eq-chart');chart.innerHTML='retained-chart-marker';
    ctx.evalInContext('renderEquityChart()');assert.equal(chart.innerHTML,'retained-chart-marker');
    ctx.evalInContext("DATA.signals=[];DATA.signalsStatus='error';renderSignals();");
    const sig=ctx.getEl('siglog');sig.innerHTML='retained-signal-marker';
    ctx.evalInContext('renderSignals()');assert.equal(sig.innerHTML,'retained-signal-marker');
    let timeoutCallback;
    ctx.setTimeout=(fn,ms)=>{if(ms===8000)timeoutCallback=fn;};
    ctx.fetch=()=>new Promise(r=>release=r);
    const timeoutRequest=ctx.evalInContext('api("/api/private-timeout")');
    await new Promise(r=>setImmediate(r));timeoutCallback();
    assert.equal(await timeoutRequest,null);
    assert.equal(ctx.evalInContext('_activeRequests'),0);
    release({ok:true,status:200,json:async()=>({late:true})});
    await new Promise(r=>setImmediate(r));
    ctx.fetch=async()=>({ok:true,json:async()=>({recovered:true})});
    assert.equal((await ctx.evalInContext('api("/api/private-timeout")')).recovered,true);
    console.log(JSON.stringify({coalesced:true,failures:true,unchanged:true}));return;
  }
"""
    harness = NODE_HARNESS_JS.replace("  if (scenario === 'codex_cases') {", scenario + "  if (scenario === 'codex_cases') {")
    result = subprocess.run([node, '-', target, 'performance'], input=harness, text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['coalesced'] is True


def test_compact_fast_poll_preserves_legacy_contract_and_avoids_signal_query(tmp_path, monkeypatch):
    import base64
    import dashboard.app as dash
    monkeypatch.setenv('DASHBOARD_USER', 'fixture')
    monkeypatch.setenv('DASHBOARD_PASS', 'fixture-pass')
    monkeypatch.setattr(dash, '_get_position_monitor_data', lambda: {'valid': False})
    monkeypatch.setattr(dash, '_get_factors_data', lambda: [])
    monkeypatch.setattr(dash, '_get_market_radar_data', lambda: [])
    calls = []
    def signals():
        calls.append(True)
        return [{'record_id': 'private'}], True
    monkeypatch.setattr(dash, '_get_signals_data', signals)
    dash._CACHE_STORE.clear()
    client = dash.app.test_client()
    client.environ_base['HTTP_AUTHORIZATION'] = 'Basic ' + base64.b64encode(b'fixture:fixture-pass').decode()
    compact = client.get('/api/fast_poll?signals=0')
    assert compact.status_code == 200
    assert 'signals' not in compact.json and 'signals_valid' not in compact.json
    assert calls == []
    legacy = client.get('/api/fast_poll').json
    assert legacy['signals_valid'] is True and legacy['signals'][0]['record_id'] == 'private'
    assert calls == [True]
    assert client.get('/api/fast_poll?signals=0').json == compact.json


def test_position_monitor_filters_display_quotes_after_valuation(tmp_path, monkeypatch):
    import dashboard.app as dash
    from datetime import datetime, timezone
    import sqlite3
    trading = tmp_path / 'trading.db'
    monkeypatch.setattr(dash, 'DB_TRADING', str(trading))
    monkeypatch.setattr(dash, '_ensure_price_thread', lambda: None)
    monkeypatch.setattr(dash, 'pool_symbols', lambda: ['AMD'])
    now = datetime.now(timezone.utc)
    ts = now.strftime('%Y-%m-%d %H:%M:%S')
    with sqlite3.connect(trading) as db:
        db.executescript('CREATE TABLE equity(ts,equity); CREATE TABLE position_snapshots(ts,symbol,size,entry_price,mark_price); CREATE TABLE shadow_state(key,value);')
        db.execute('INSERT INTO equity VALUES (?,1000)', (ts,))
        # A holding outside the current pool must still get valuation and a quote.
        db.execute('INSERT INTO position_snapshots VALUES (?,?,1,100,110)', (ts, 'CRWV'))
        db.execute('INSERT INTO shadow_state VALUES (?,?)', ('base_capital', '1000'))
    quote = {'last': 120, 'source': 'live_ws', 'recv_time': now.timestamp(), 'event_time': now.isoformat()}
    prices = {symbol: dict(quote) for symbol in ['AMD', 'CRWV', 'UNRELATED']}
    monkeypatch.setattr(dash, 'PRICE_CACHE', {'data': prices, 'last_updated': now.timestamp()})
    before = trading.read_bytes()
    pm = dash._get_position_monitor_data()
    assert pm['valid'] is True and pm['equity'] == 1010
    assert set(pm['prices']) == {'AMD', 'CRWV'}
    assert 'UNRELATED' in prices  # No mutation of the global valuation cache.
    assert trading.read_bytes() == before


def test_real_browser_performance_boundaries():
    """Use an existing browser installation only; never install or reach real APIs."""
    import os
    import tempfile
    node = _get_node_runtime()
    if not node:
        pytest.skip('Node unavailable: actual browser performance not verified')
    package = os.environ.get('XNLH_PLAYWRIGHT_PACKAGE', '')
    if not package:
        probe = r"""const fs=require('node:fs'),path=require('node:path');
let result='';
try{result=path.dirname(require.resolve('playwright/package.json'));}catch{}
if(!result && process.platform==='win32'){
 const base=path.join(require('node:os').homedir(),'AppData/Local/Programs/Python');
 if(fs.existsSync(base))for(const entry of fs.readdirSync(base).sort().reverse()){
  const candidate=path.join(base,entry,'Lib/site-packages/playwright/driver/package');
  if(fs.existsSync(path.join(candidate,'package.json'))){result=candidate;break;}
 }
}
process.stdout.write(result);"""
        found = subprocess.run([node, '-e', probe], text=True, capture_output=True, timeout=10)
        if found.returncode == 0:
            package = found.stdout.strip()
    if not package:
        pytest.skip('Existing Playwright unavailable: actual browser performance not verified')
    def target(path):
        if node.endswith('.exe'):
            return subprocess.check_output(['wslpath', '-w', str(path)], text=True).strip()
        return str(path)
    scratch = ROOT / 'scratch'
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='frontend-browser-', dir=scratch) as temp:
        output = Path(temp) / 'results.json'
        result = subprocess.run([node, target(ROOT / 'quant/tests/frontend_performance_browser.cjs'), target(ROOT), package, target(output)],
                                text=True, capture_output=True, timeout=45)
        assert result.returncode == 0, result.stdout + result.stderr
        evidence = json.loads(output.read_text())
        assert evidence['status'] == 'completed' and evidence['cases']['browser_errors'] == []
