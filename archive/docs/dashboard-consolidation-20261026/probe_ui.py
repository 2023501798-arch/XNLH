from pathlib import Path
import sys,json,runpy,subprocess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'quant/tests'))
m=runpy.run_path(str(ROOT/'quant/tests/test_go_config_evidence_regressions.py'))
node=m['_get_node_runtime']()
assert node, 'Node needed for actual shared JS probe'
pm=json.loads((ROOT/'scratch/probes.json').read_text())['stale_quote_payload_for_browser']
snippet=''' 
  if(scenario==='audit_ui') {
    const assert=require('assert'); const ctx=await createDOMContext(); const pm=__PM__;
    ctx.fetch=async()=>({ok:true,json:async()=>pm});
    await ctx.evalInContext('fetchPositionMonitor()');ctx.evalInContext('renderEquity()');
    const staleEquity=ctx.getEl('eq-val').textContent;
    assert(staleEquity.includes('970'));
    const oldOpen={symbol:'CRWV',side:'long',quantity:1,entry_price:100,entry_time:'2026-10-26 01:00:00'};
    ctx.fetch=async url=>({ok:true,json:async()=>url==='/api/positions'?[oldOpen]:[]});
    await ctx.evalInContext('fetchTrades()');ctx.evalInContext('renderTrades()');
    const before=ctx.getEl('trades-sub').textContent;
    const flat={valid:true,equity:1000,base_capital:1000,position_count:0,details:{},prices:{}};
    ctx.fetch=async()=>({ok:true,json:async()=>flat});
    await ctx.evalInContext('fetchPositionMonitor()');ctx.evalInContext('renderEquity()');
    ctx.fetch=async()=>({ok:false});await ctx.evalInContext('fetchTrades()');ctx.evalInContext('renderTrades()');
    const after=ctx.getEl('trades-sub').textContent;
    assert(before.includes('1 OPEN') && after.includes('1 OPEN'));
    assert(ctx.getEl('trades-body').innerHTML.includes('OPEN'));
    console.log(JSON.stringify({stale_quote_equity:staleEquity,stale_quote_valid:ctx.evalInContext('DATA.positionValid'),trades_before:before,trades_after_failed_refresh:after,account_positions:ctx.evalInContext('Object.keys(DATA.positions).length')}));return;
  }
'''.replace('__PM__',json.dumps(pm))
h=m['NODE_HARNESS_JS'].replace("    getElementById:", "    createElement: () => getEl('audit-toast'), getElementById:").replace("      children: [],", "      children: [], appendChild: function(child){this.children.push(child);return child;}, remove:()=>{},").replace("  if (scenario === 'codex_cases') {",snippet+"  if (scenario === 'codex_cases') {")
results={}
for folder in ['quant/dashboard','quant-go/pkg/serve/assets']:
    target=str(ROOT/folder/'static/js/panel.js')
    if node.endswith('.exe'):target=subprocess.check_output(['wslpath','-w',target],text=True).strip()
    p=subprocess.run([node,'-',target,'audit_ui'],input=h,text=True,capture_output=True,timeout=30)
    assert p.returncode==0,p.stderr
    results[folder]=json.loads(p.stdout)
(ROOT/'scratch/ui-probes.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
print(json.dumps(results,ensure_ascii=False,indent=2))
