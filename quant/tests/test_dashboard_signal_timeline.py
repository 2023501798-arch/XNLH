"""Real read API plus shared JS: retain signal transitions without inventing order state."""
import base64
import json
from pathlib import Path
import sqlite3
import subprocess

import pytest
import dashboard.app as dash
from test_go_config_evidence_regressions import NODE_HARNESS_JS, _get_node_runtime


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(dash,'DB_TRADING',str(tmp_path/'trading_log.db'))
    monkeypatch.setenv('DASHBOARD_USER','fixture')
    monkeypatch.setenv('DASHBOARD_PASS','fixture-pass')
    monkeypatch.setattr(dash,'_get_position_monitor_data',lambda:{'valid':False})
    monkeypatch.setattr(dash,'_get_factors_data',lambda:[])
    monkeypatch.setattr(dash,'_get_market_radar_data',lambda:[])
    dash._CACHE_STORE.clear()
    c=dash.app.test_client()
    c.environ_base['HTTP_AUTHORIZATION']='Basic '+base64.b64encode(b'fixture:fixture-pass').decode()
    return c


def seed(records):
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('CREATE TABLE signals(ts,symbol,direction,score,confidence,reason,alpha_name,status)')
        c.executemany('INSERT INTO signals VALUES (?,?,?,0,0.8,?,?,?)',records)


def test_same_day_transitions_are_not_overwritten(client):
    seed([(f'2026-10-25 10:0{i}:00','CRWV',direction,'dual_mode_1h bar=2026-10-25 09:00:00','dual_mode_1h',state)
          for i,(direction,state) in enumerate([('FLAT','FLAT'),('LONG','PENDING'),('LONG','EXECUTED'),('HOLDING','HOLDING')])])
    before=Path(dash.DB_TRADING).read_bytes()
    rows=client.get('/api/signals').json
    assert [r['status'] for r in rows]==['HOLDING','EXECUTED','PENDING','FLAT']
    assert len({r['record_id'] for r in rows})==4
    fast=client.get('/api/fast_poll').json
    assert fast['signals_valid'] is True and len(fast['signals'])==4
    assert Path(dash.DB_TRADING).read_bytes()==before


def test_equal_utc_times_keep_both_records_and_unknown_status(client):
    seed([('2026-10-25T10:00:00Z','CRWV','LONG','first','dual_mode_1h','PENDING'),
          ('2026-10-25T18:00:00+08:00','CRWV','LONG','second','dual_mode_1h','EXECUTED'),
          ('2026-10-25 09:00:00','GME','FLAT','','dual_mode_1h',None)])
    rows=client.get('/api/signals').json
    assert [r['reason'] for r in rows]==['second','first','']
    assert rows[-1]['status']==''


def test_missing_source_is_error_not_empty_success(client,tmp_path):
    r=client.get('/api/signals')
    assert r.status_code==503 and r.json['valid'] is False
    assert client.get('/api/fast_poll').json['signals_valid'] is False
    assert list(tmp_path.iterdir())==[]


@pytest.mark.parametrize('folder',['quant/dashboard','quant-go/pkg/serve/assets'])
def test_real_api_payload_state_render_and_more(client,folder):
    records=[]
    for i in range(60):
        state=['FLAT','PENDING','FAILED','EXECUTED','HOLDING','BLOCKED'][i%6]
        direction='HOLDING' if state=='HOLDING' else 'FLAT' if state=='FLAT' else 'LONG'
        records.append(('2026-10-25 10:00:00','CRWV',direction,'dual_mode_1h bar=2026-10-25 09:00:00 | Circuit breaker stopped' if state=='BLOCKED' else 'dual_mode_1h bar=2026-10-25 09:00:00','dual_mode_1h',state))
    seed(records)
    payload=client.get('/api/signals').json
    node=_get_node_runtime()
    if not node:pytest.skip('Node unavailable: frontend timeline not verified')
    target=str(Path(__file__).resolve().parents[2]/folder/'static/js/panel.js')
    if node.endswith('.exe'):target=subprocess.check_output(['wslpath','-w',target],text=True).strip()
    scenario=r"""
  if(scenario==='timeline') {
    const assert=require('assert');const ctx=await createDOMContext();const payload=__PAYLOAD__;
    ctx.fetch=async()=>({ok:true,json:async()=>payload});
    await ctx.evalInContext('fetchSignals()');ctx.evalInContext('renderSignals()');
    let html=ctx.getEl('siglog').innerHTML;
    assert(html.includes('订单待确认'));assert(html.includes('下单失败'));assert(html.includes('已成交'));assert(html.includes('持仓管理'));
    assert(html.includes('风控熔断'));assert(!html.includes('dual_mode_1h'));assert(!html.includes('score='));assert(!html.includes('conf='));
    assert(!html.includes('无入场信号</span> <span>持仓管理'));
    assert.equal((html.match(/class="log-line/g)||[]).length,25);
    ctx.evalInContext('showMoreSignals()');assert.equal((ctx.getEl('siglog').innerHTML.match(/class="log-line/g)||[]).length,50);
    ctx.fetch=async()=>({ok:false});await ctx.evalInContext('fetchSignals()');ctx.evalInContext('renderSignals()');
    assert(ctx.getEl('siglog').innerHTML.includes('读取失败'));assert(!ctx.getEl('siglog').innerHTML.includes('已成交'));
    ctx.fetch=async()=>({ok:true,json:async()=>({position_monitor:{valid:false},signals:payload,signals_valid:true,factors:[],market_radar:[]})});
    await ctx.evalInContext('pollFast()');assert(ctx.getEl('siglog').innerHTML.includes('读取失败'));
    ctx.fetch=async()=>({ok:true,json:async()=>payload});
    await ctx.evalInContext('fetchSignals()');ctx.evalInContext('renderSignals()');
    assert(ctx.getEl('siglog').innerHTML.includes('订单待确认'));
    ctx.fetch=async()=>({ok:true,json:async()=>({position_monitor:{valid:false},signals:[],signals_valid:false,factors:[],market_radar:[]})});
    await ctx.evalInContext('pollFast()');assert(ctx.getEl('siglog').innerHTML.includes('订单待确认'));
    ctx.evalInContext(`DATA.signals=[{record_id:'x',symbol:'<img src=x>',direction:'HOLDING',status:'HOLDING',reason:'<script>x</script>'}]; DATA.signalsStatus='ready';renderSignals();`);
    html=ctx.getEl('siglog').innerHTML;assert(!html.includes('<img'));assert(!html.includes('<script>'));assert(!html.includes('无入场信号'));
    console.log(JSON.stringify({timeline:'retained',states:'mapped',failure:'cleared'}));return;
  }
""".replace('__PAYLOAD__',json.dumps(payload,ensure_ascii=False))
    script=NODE_HARNESS_JS.replace("  if (scenario === 'codex_cases') {",scenario+"  if (scenario === 'codex_cases') {")
    r=subprocess.run([node,'-',target,'timeline'],input=script,text=True,capture_output=True,timeout=30)
    assert r.returncode==0,r.stderr
    assert json.loads(r.stdout)['timeline']=='retained'


@pytest.mark.parametrize('folder', ['quant/dashboard', 'quant-go/pkg/serve/assets'])
def test_signal_timeline_real_button_and_reason_edges(folder):
    root = Path(__file__).resolve().parents[2]
    template = (root / folder / 'templates/terminal_v6.html').read_text()
    assert 'id="signal-more"' in template, 'Show-more must be reachable from the page'
    node = _get_node_runtime()
    if not node:
        pytest.skip('Node unavailable: timeline button not verified')
    target = str(root / folder / 'static/js/panel.js')
    if node.endswith('.exe'):
        target = subprocess.check_output(['wslpath', '-w', target], text=True).strip()
    # Exercise the registered click handler; calling showMoreSignals directly misses missing wiring.
    harness = NODE_HARNESS_JS.replace(
        "addEventListener: () => {},",
        "addEventListener: function(event, fn) { this.handlers = this.handlers || {}; this.handlers[event] = fn; },",
        1,
    )
    scenario = r"""
  if(scenario==='timeline_edges') {
    const assert = require('assert');
    const ctx = await createDOMContext();
    ctx.evalInContext("DATA.signals=Array.from({length:60},(_,i)=>({record_id:String(i),symbol:'CRWV',direction:'LONG',status:'PENDING',display_date:'10-26',display_ts:'01:00:00'}));DATA.signalsStatus='ready';renderSignals();");
    const button=ctx.getEl('signal-more');
    assert.equal(button.hidden,false);
    assert.equal((ctx.getEl('siglog').innerHTML.match(/class="log-line/g)||[]).length,25);
    assert.equal(typeof button.handlers.click,'function');
    button.handlers.click();
    assert.equal((ctx.getEl('siglog').innerHTML.match(/class="log-line/g)||[]).length,50);
    button.handlers.click();
    assert.equal((ctx.getEl('siglog').innerHTML.match(/class="log-line/g)||[]).length,60);
    assert.equal(button.hidden,true);
    assert(ctx.getEl('siglog-count').textContent.includes('60'));
    for(const reason of [
      'dual_mode_1h bar=2026-10-25 09:00:00 | Circuit breaker stopped',
      'dual_mode_1h bar=2026-10-25T09:00:00Z | Circuit breaker stopped'
    ]) {
      ctx.evalInContext("DATA.signals=[{record_id:'hold',symbol:'CRWV',direction:'LONG',status:'HOLDING',reason:"+JSON.stringify(reason)+"}];renderSignals();");
      const html=ctx.getEl('siglog').innerHTML;
      assert(html.includes('持仓管理'));
      assert(html.includes('风控熔断'));
      assert(!html.includes('09:00:00'));
      assert(!html.includes('做多'));
      assert(!html.includes('dual_mode_1h'));
    }
    ctx.evalInContext("DATA.signals=[{record_id:'blocked',symbol:'CRWV',direction:'LONG',status:'BLOCKED',reason:'dual_mode_1h bar=2026-10-25 09:00:00 | Daily dedup block'}];renderSignals();");
    assert(ctx.getEl('siglog').innerHTML.includes('已拦截'));
    assert(ctx.getEl('siglog').innerHTML.includes('当日已开过仓'));
    ctx.evalInContext("DATA.signals=[{record_id:'plain',symbol:'CRWV',direction:'FLAT',status:'FLAT',reason:'dual_mode_1h bar=2026-10-25 09:00:00'}];renderSignals();");
    assert(!ctx.getEl('siglog').innerHTML.includes('09:00:00'));
    ctx.evalInContext("DATA.signals=[{record_id:'hostile',symbol:'CRWV',direction:'LONG',status:'FAILED',reason:'dual_mode_1h bar=2026-10-25 09:00:00 | <img src=x onerror=alert(1)>'}];renderSignals();");
    assert(ctx.getEl('siglog').innerHTML.includes('下单失败'));
    assert(!ctx.getEl('siglog').innerHTML.includes('<img'));
    ctx.evalInContext("DATA.signals=[];DATA.signalsStatus='error';renderSignals();");
    assert.equal(button.hidden,true);
    console.log(JSON.stringify({button:'wired',reason:'separate'}));return;
  }
"""
    script=harness.replace("  if (scenario === 'codex_cases') {",scenario+"  if (scenario === 'codex_cases') {")
    result=subprocess.run([node,'-',target,'timeline_edges'],input=script,text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)['button']=='wired'
