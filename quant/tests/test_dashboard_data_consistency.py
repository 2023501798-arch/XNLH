"""Five boundaries through real APIs and the real shared JS/init listener."""
import base64
import json
from pathlib import Path
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
import dashboard.app as dash
from test_go_config_evidence_regressions import NODE_HARNESS_JS, _get_node_runtime


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('DASHBOARD_USER', 'fixture')
    monkeypatch.setenv('DASHBOARD_PASS', 'fixture-pass')
    monkeypatch.setattr(dash, 'DB_TRADING', str(tmp_path/'trading.db'))
    monkeypatch.setattr(dash, 'DB_ALPHA', str(tmp_path/'alpha.db'))
    monkeypatch.setattr(dash, '_ensure_price_thread', lambda: None)
    monkeypatch.setattr(dash, 'PRICE_CACHE', {'data': {}, 'last_updated': 0})
    dash._POOL_CACHE.update(ts=0, rows=None)
    dash._CACHE_STORE.clear()
    now = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.executescript('CREATE TABLE equity(ts,equity); CREATE TABLE position_snapshots(ts,symbol,size,entry_price,mark_price); CREATE TABLE shadow_state(key,value); CREATE TABLE pool_symbols(symbol,config); CREATE TABLE signals(id INTEGER PRIMARY KEY,ts,symbol,direction,score,confidence,reason,alpha_name,status);')
        c.execute('INSERT INTO equity VALUES (?,1000)', (now,))
        c.execute('INSERT INTO position_snapshots VALUES (?,?,1,100,110)', (now,'CRWV'))
        c.execute('INSERT INTO shadow_state VALUES (?,?)', ('base_capital','1000'))
        c.execute('INSERT INTO pool_symbols VALUES (?,?)', ('CRWV','{"weight":1}'))
    with sqlite3.connect(dash.DB_ALPHA) as c:
        c.execute('CREATE TABLE ohlcv_1h(ts,symbol,close)')
        c.execute('INSERT INTO ohlcv_1h VALUES (?,?,80)',
                  ((datetime.now(timezone.utc)-timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S'),'CRWV'))
    c=dash.app.test_client()
    c.environ_base['HTTP_AUTHORIZATION']='Basic '+base64.b64encode(b'fixture:fixture-pass').decode()
    return c


def test_stale_candle_never_changes_fresh_ledger(client):
    before=Path(dash.DB_TRADING).read_bytes()
    pm=client.get('/api/position_monitor').json
    assert pm['valid'] is True and pm['prices']['CRWV']['stale'] is True
    assert pm['equity']==pm['ledger_equity']==1000
    assert pm['details']['CRWV']['current_price']==110
    assert Path(dash.DB_TRADING).read_bytes()==before


def _with_equity_positions(equity_ts, count):
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('DROP TABLE equity')
        c.execute('CREATE TABLE equity(ts,equity,positions)')
        c.execute('INSERT INTO equity VALUES (?,1000,?)', (equity_ts, count))
    dash._CACHE_STORE.clear()


def test_newer_equity_is_not_paired_with_an_older_position_batch(client):
    now = datetime.now(timezone.utc)
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('UPDATE position_snapshots SET ts=?', ((now-timedelta(seconds=30)).strftime('%Y-%m-%d %H:%M:%S'),))
    _with_equity_positions(now.strftime('%Y-%m-%d %H:%M:%S'), 0)
    pm = client.get('/api/position_monitor').json
    assert pm['valid'] is False and pm['status'] == 'syncing'
    _with_equity_positions(now.strftime('%Y-%m-%d %H:%M:%S'), 1)
    assert client.get('/api/position_monitor').json['valid'] is True


def test_newer_snapshot_wins_over_an_older_equity_count(client):
    now = datetime.now(timezone.utc)
    _with_equity_positions((now-timedelta(seconds=20)).strftime('%Y-%m-%d %H:%M:%S'), 0)
    pm = client.get('/api/position_monitor').json
    assert pm['valid'] is True and pm['position_count'] == 1


@pytest.mark.parametrize('kind', ['fresh','expired','future','no_clock','bad_clock','bad_event','stale_flag','bad_number','event_expired','event_future','string_clock','string_recv','missing_recv','missing_event'])
def test_quote_freshness_is_per_symbol_and_numeric(client, monkeypatch, kind):
    now=datetime.now(timezone.utc);recv=now.timestamp()
    quote={'last':120,'source':'live_ws','recv_time':recv,'event_time':now.isoformat()}
    if kind=='expired':quote['recv_time']=recv-120
    if kind=='future':quote['recv_time']=recv+120
    if kind=='bad_event':quote['event_time']='broken'
    if kind=='event_expired':quote['event_time']=(now-timedelta(minutes=2)).isoformat()
    if kind=='event_future':quote['event_time']=(now+timedelta(minutes=2)).isoformat()
    if kind=='string_recv':quote['recv_time']='bad'
    if kind=='missing_recv':quote.pop('recv_time')
    if kind=='missing_event':quote.pop('event_time')
    if kind=='stale_flag':quote['stale']=True
    if kind=='bad_number':quote['last']=float('inf')
    timestamp=recv if kind not in ('no_clock','bad_clock') else 0 if kind=='no_clock' else float('nan')
    if kind=='string_clock':timestamp='bad'
    monkeypatch.setattr(dash,'PRICE_CACHE',{'data':{'CRWV':quote},'last_updated':timestamp})
    response=client.get('/api/position_monitor')
    pm=response.json
    if kind=='bad_number':
        assert response.status_code==503 and pm['valid'] is False
        return
    assert pm['valid'] is True
    assert pm['equity']==(1010 if kind=='fresh' else 1000)


def test_fresh_short_quote_adjusts_only_the_pnl_delta(client, monkeypatch):
    with sqlite3.connect(dash.DB_TRADING) as c:c.execute('UPDATE position_snapshots SET size=-1,mark_price=90')
    now=datetime.now(timezone.utc)
    monkeypatch.setattr(dash,'PRICE_CACHE',{'data':{'CRWV':{'last':80,'source':'live_ws','recv_time':now.timestamp(),'event_time':now.isoformat()}},'last_updated':now.timestamp()})
    assert client.get('/api/position_monitor').json['equity']==1010


@pytest.mark.parametrize('kind',['missing_table','broken','negative','nan','inf','blank'])
def test_unreadable_baseline_never_becomes_zero_profit(client,kind):
    with sqlite3.connect(dash.DB_TRADING) as c:
        if kind=='missing_table':c.execute('DROP TABLE shadow_state')
        else:c.execute('UPDATE shadow_state SET value=?',({'broken':'bad','negative':'-1','nan':'NaN','inf':'inf','blank':''}[kind],))
    response=client.get('/api/position_monitor')
    assert response.status_code==503 and response.json['valid'] is False
    assert response.json['equity'] is None


def test_missing_override_uses_first_equity_and_real_zero_stays_zero(client):
    with sqlite3.connect(dash.DB_TRADING) as c:c.execute('DELETE FROM shadow_state')
    assert client.get('/api/position_monitor').json['base_capital']==1000
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('UPDATE equity SET equity=0')
        c.execute("UPDATE position_snapshots SET symbol='__FLAT__',size=0,entry_price=0,mark_price=0")
    dash._CACHE_STORE.clear()
    pm=client.get('/api/position_monitor').json
    assert pm['valid'] is True and pm['base_capital']==0 and pm['total_pnl']==0


@pytest.mark.parametrize('ts', ['invalid-time',None,float('inf')])
def test_damaged_signal_times_stay_visible_without_invented_timestamps(client,ts):
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute("INSERT INTO signals(ts,symbol,direction,status) VALUES (?,?,?,?)",(ts,'CRWV','LONG','EXECUTED'))
        c.execute("INSERT INTO signals(ts,symbol,direction,status) VALUES ('2026-10-26 00:00:00','CRWV','LONG','PENDING')")
    before=Path(dash.DB_TRADING).read_bytes()
    response=client.get('/api/signals')
    assert response.status_code==200
    rows=response.json
    assert len(rows)==2 and rows[0]['time_valid'] is True
    assert rows[1]['time_valid'] is False and rows[1]['utc_ts'] is None
    assert len({row['record_id'] for row in rows})==2
    assert Path(dash.DB_TRADING).read_bytes()==before


@pytest.mark.parametrize('relative',['quant/dashboard','quant-go/pkg/serve/assets'])
def test_real_init_navigation_and_open_state_failure_recovery(relative,client):
    node=_get_node_runtime()
    if not node:pytest.skip('Node unavailable: actual JS interactions not verified')
    root=Path(__file__).resolve().parents[2]
    target=str(root/relative/'static/js/panel.js')
    if node.endswith('.exe'):target=subprocess.check_output(['wslpath','-w',target],text=True).strip()
    # Both listeners must execute; a single callback slot hides the original bug.
    harness=NODE_HARNESS_JS.replace(
        '      addEventListener: () => {},',
        "      handlers:{}, addEventListener:function(e,f){(this.handlers[e] ||= []).push(f)}, click:function(){for(const f of (this.handlers.click||[]))f({target:this})},",1)
    harness=harness.replace('      dataset: {},',"      dataset:id==='nav-signals'?{auditTab:'siglog'}:id==='nav-specs'?{auditTab:'specs'}:{},",1)
    harness=harness.replace('      children: [],',"      children:[],appendChild:function(c){this.children.push(c)},remove:()=>{},",1)
    harness=harness.replace("        add: () => {},\n        remove: () => {},\n        contains: () => false,","        values:new Set(),add:function(x){this.values.add(x)},remove:function(x){this.values.delete(x)},contains:function(x){return this.values.has(x)},toggle:function(x,on){if(on)this.values.add(x);else this.values.delete(x)},",1)
    harness=harness.replace("    getElementById: (id) => getEl(id),\n    querySelectorAll: () => [],",
        """    createElement:()=>getEl('toast'),
    getElementById: (id) => getEl(id),
    querySelectorAll: (selector) => {
      if(selector==='.audit-tab-btn')return [getEl('nav-signals'),getEl('nav-specs'),getEl('signal-more')];
      if(selector==='.audit-tab-btn[data-audit-tab]')return [getEl('nav-signals'),getEl('nav-specs')];
      if(selector==='.audit-tab-content')return [getEl('audit-tab-siglog'),getEl('audit-tab-specs')];
      return [];
    },""",1)
    pm=client.get('/api/position_monitor').json
    missing_trades=client.get('/api/trades')
    assert missing_trades.status_code==503 and missing_trades.json['valid'] is False
    scenario=r"""
  if(scenario==='data_consistency') {
    const assert=require('assert');const ctx=await createDOMContext();
    ctx.evalInContext("DATA.signals=Array.from({length:60},(_,i)=>({record_id:String(i),symbol:'CRWV',direction:'LONG',status:'PENDING'}));DATA.signalsStatus='ready';renderSignals();");
    ctx.getEl('nav-signals').click();
    assert(ctx.getEl('audit-tab-siglog').classList.contains('active'));
    ctx.getEl('signal-more').click();
    assert.equal((ctx.getEl('siglog').innerHTML.match(/class="log-line/g)||[]).length,50);
    assert(ctx.getEl('audit-tab-siglog').classList.contains('active'),'More must not close the tab');
    const fromBackend=__BACKEND_PM__;
    ctx.fetch=async()=>({ok:true,json:async()=>fromBackend});
    await ctx.evalInContext('fetchPositionMonitor()');ctx.evalInContext('renderPositions();renderEquity();');
    assert(ctx.getEl('pos-body').innerHTML.includes('110.000'));
    assert(!ctx.getEl('pos-body').innerHTML.includes('80.000'));
    assert(ctx.getEl('eq-val').textContent.includes('1000'));
    const failedTrades=__BACKEND_TRADES__;
    ctx.fetch=async()=>({ok:false,json:async()=>failedTrades});
    await ctx.evalInContext('fetchTrades()');ctx.evalInContext('renderTrades()');
    assert(ctx.getEl('trades-body').innerHTML.includes('成交记录读取失败'));
    ctx.fetch=async()=>({ok:true,json:async()=>[{error:'legacy SQL error'}]});
    await ctx.evalInContext('fetchTrades()');ctx.evalInContext('renderTrades()');
    assert(ctx.getEl('trades-body').innerHTML.includes('成交记录读取失败'));
    const open={valid:true,equity:1000,base_capital:1000,position_count:1,prices:{},details:{CRWV:{side:'long',quantity:1,entry_price:100,current_price:110,pnl:10,pnl_pct:10}}};
    const flat={valid:true,equity:1000,base_capital:1000,position_count:0,details:{},prices:{}};
    ctx.fetch=async url=>({ok:true,json:async()=>url==='/api/position_monitor'?open:url==='/api/positions'?[{symbol:'CRWV',side:'long',quantity:1,entry_price:100}]:[]});
    await ctx.evalInContext('fetchPositionMonitor()');await ctx.evalInContext('fetchTrades()');ctx.evalInContext('renderTrades()');
    assert(ctx.getEl('trades-sub').textContent.includes('1 OPEN'));
    ctx.fetch=async()=>({ok:true,json:async()=>({position_monitor:flat,signals:[],signals_valid:true,factors:[],market_radar:[]})});
    await ctx.evalInContext('pollFast()');
    assert(!ctx.getEl('trades-body').innerHTML.includes('tag-open'),'Fast flat proof clears OPEN before next medium poll');
    ctx.fetch=async()=>({ok:false});await ctx.evalInContext('fetchTrades()');ctx.evalInContext('renderTrades()');
    assert(!ctx.getEl('trades-body').innerHTML.includes('tag-open'));
    assert(ctx.getEl('trades-body').innerHTML.includes('成交记录读取失败'));
    ctx.fetch=async()=>({ok:true,json:async()=>open});await ctx.evalInContext('fetchPositionMonitor()');ctx.evalInContext('renderTrades()');
    assert(ctx.getEl('trades-body').innerHTML.includes('tag-open'));
    assert(ctx.getEl('trades-body').innerHTML.includes('成交记录读取失败'));
    ctx.evalInContext('lastOkTs=Date.now()-91000;tickUpdatedAgo();');
    assert(!ctx.getEl('trades-body').innerHTML.includes('tag-open'),'Account expiry clears every OPEN display');
    ctx.fetch=async url=>({ok:true,json:async()=>url==='/api/position_monitor'?{valid:false}:[{symbol:'CRWV',ts:'2026-10-26 00:00:00',direction:'LONG',entry_price:100,exit_price:101,pnl:1,fee_total:.05,exit_type:'timeout'}]});
    await ctx.evalInContext('fetchPositionMonitor()');await ctx.evalInContext('fetchTrades()');ctx.evalInContext('renderTrades()');
    assert(!ctx.getEl('trades-body').innerHTML.includes('tag-open'));
    assert(ctx.getEl('trades-body').innerHTML.includes('$0.05'));
    ctx.evalInContext("DATA.signals=[{record_id:'bad',symbol:'CRWV',status:'EXECUTED',time_valid:false,ts:'<img src=x>',utc_ts:null}];DATA.signalsStatus='ready';renderSignals();");
    assert(ctx.getEl('siglog').innerHTML.includes('时间异常'));
    assert(ctx.getEl('siglog-count').textContent.includes('1 条时间异常'));
    assert(!ctx.getEl('siglog').innerHTML.includes('<img'));
    console.log(JSON.stringify({tabs:'preserved',open:'consistent',bad_time:'visible'}));return;
  }
"""
    scenario=scenario.replace('__BACKEND_PM__',json.dumps(pm)).replace('__BACKEND_TRADES__',json.dumps(missing_trades.json))
    script=harness.replace("  if (scenario === 'codex_cases') {",scenario+"  if (scenario === 'codex_cases') {")
    proc=subprocess.run([node,'-',target,'data_consistency'],input=script,text=True,capture_output=True,timeout=30)
    assert proc.returncode==0,proc.stderr


@pytest.mark.parametrize('bad', [None,-1])
def test_incomplete_zero_history_is_not_a_known_zero_baseline(client,bad):
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('DELETE FROM shadow_state')
        c.execute('UPDATE equity SET equity=0')
        c.execute('INSERT INTO equity VALUES (?,?)',('2000-01-01 00:00:00',bad))
        c.execute("UPDATE position_snapshots SET symbol='__FLAT__',size=0,entry_price=0,mark_price=0")
    response=client.get('/api/position_monitor')
    assert response.status_code==503 and response.json['valid'] is False
