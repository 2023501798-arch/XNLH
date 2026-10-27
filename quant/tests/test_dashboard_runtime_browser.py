"""Execute actual shared frontend runtime fetch/render/expiry through Node DOM harness."""
import json
from pathlib import Path
import subprocess
import pytest
from test_go_config_evidence_regressions import NODE_HARNESS_JS, _get_node_runtime

@pytest.mark.parametrize('relative',['quant/dashboard','quant-go/pkg/serve/assets'])
def test_runtime_scope_expiry_failure_and_independent_browser(relative):
    node=_get_node_runtime()
    if not node:pytest.skip('Node unavailable: runtime frontend not verified')
    target=str(Path(__file__).resolve().parents[2]/relative/'static/js/panel.js')
    if node.endswith('.exe'):target=subprocess.check_output(['wslpath','-w',target],text=True).strip()
    branch=r"""
  if (scenario === 'runtime') {
    const assert=require('assert');
    const ctx=await createDOMContext();
    const stamp=new Date().toISOString().slice(0,19).replace('T',' ');
    const result={services:[{name:'xnlh-real',status:'active',memory_mb:1}],cpu_pct:1,mem_pct:2,disk_pct:3,
      runtime:{valid:true,scope:'dashboard_host',observed_at:stamp,host:'fixture-host',data_root:'/private/runtime',
        checks:[{id:'engine_heartbeat',title:'引擎落盘',status:'ok',source:'equity.ts',at:stamp,detail:'<script>unsafe</script>'},
                {id:'gate',title:'广度门禁',status:'blocked',source:'breadth_gate_state',at:stamp,detail:'拦截新开仓'}],
        jobs:[{title:'巡检',status:'configured',source:'crontab',schedules:['*/5 * * * *']}] }};
    ctx.fetch=async()=>({ok:true,json:async()=>result});
    await ctx.evalInContext('fetchSystemStatus()');
    ctx.evalInContext('renderSystemInfo(); updateTopbar();');
    let html=ctx.getEl('runtime-body').innerHTML;
    assert(html.includes('runtime-state ok'));
    assert(html.includes('&lt;script&gt;unsafe&lt;/script&gt;'));
    assert(!html.includes('<script>unsafe'));
    assert(html.includes('拦截新开仓'));
    assert(ctx.getEl('runtime-host').textContent.includes('/private/runtime'));
    assert(ctx.getEl('runtime-jobs').innerHTML.includes('已登记'));
    // A browser stream cannot establish the engine feed or keep failed server results green.
    ctx.evalInContext("_liveWsObj={readyState:WebSocket.OPEN}; LIVE_WS_PRICES.GME={last:100,recv_time:Date.now()-10000};");
    ctx.fetch=async()=>({ok:false});
    await ctx.evalInContext('fetchSystemStatus()');
    ctx.evalInContext('tickRuntime();');
    html=ctx.getEl('runtime-body').innerHTML;
    assert(!ctx.getEl('sysinfo-body').innerHTML.includes('ACTIVE'));
    assert(html.includes('服务器运行链'));
    assert(!html.includes('引擎落盘'));
    assert(html.includes('浏览器正在接收报价'));
    const quoteAt=ctx.evalInContext("new Date(LIVE_WS_PRICES.GME.recv_time).toISOString().slice(0,19).replace('T',' ')");
    assert(html.includes(quoteAt+' UTC'));
    assert.equal(ctx.getEl('svc-real').className,'svc-dot off');
    for (const change of [
      x=>{x.runtime.valid='true'},
      x=>{x.runtime.observed_at='2026-02-31 00:00:00'},
      x=>{x.runtime.observed_at='2099-01-01 00:00:00'},
      x=>{x.runtime.observed_at='2020-01-01 00:00:00'},
      x=>{x.runtime.scope='other-host'},
    ]) {
      const bad=JSON.parse(JSON.stringify(result));change(bad);
      ctx.fetch=async()=>({ok:true,json:async()=>bad});
      await ctx.evalInContext('fetchSystemStatus()');
      ctx.evalInContext('_liveWsObj=null; LIVE_WS_PRICES={}; renderSystemInfo();');
      assert(!ctx.getEl('runtime-body').innerHTML.includes('runtime-state ok'));
    }
    ctx.fetch=async()=>({ok:true,json:async()=>result});
    await ctx.evalInContext('fetchSystemStatus()');
    ctx.evalInContext('DATA.systemReceivedAt=Date.now()-91000; renderSystemInfo(); updateTopbar();');
    assert(!ctx.getEl('runtime-body').innerHTML.includes('runtime-state ok'));
    assert.equal(ctx.getEl('svc-real').className,'svc-dot off');
    ctx.evalInContext("DATA.freshness=[{symbol:'GME',cnt:1,last_ts:'2099-01-01 00:00:00'}];renderFreshness();updateTopbar();");
    assert(ctx.getEl('fresh-body').innerHTML.includes('未闭合或时间在未来'));
    assert.equal(ctx.getEl('svc-data').className,'svc-dot off');
    console.log(JSON.stringify({scope:'independent',expired:'unknown',fetch_failure:'cleared',xss:'escaped'}));
    return;
  }
"""
    harness=NODE_HARNESS_JS.replace("  if (scenario === 'codex_cases') {",branch+"  if (scenario === 'codex_cases') {")
    proc=subprocess.run([node,'-',target,'runtime'],input=harness,capture_output=True,text=True,timeout=30)
    assert proc.returncode==0,proc.stderr
    assert json.loads(proc.stdout)['fetch_failure']=='cleared'
