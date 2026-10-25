"""Execute the shared production JS through actual api/fetch/render functions."""
import json
from pathlib import Path
import subprocess

import pytest
from test_go_config_evidence_regressions import NODE_HARNESS_JS, _get_node_runtime


@pytest.mark.parametrize('relative', ['quant/dashboard/static/js/panel.js', 'quant-go/pkg/serve/assets/static/js/panel.js'])
def test_aggregate_failure_clears_only_unproven_state_and_preserves_sl(relative):
    node = _get_node_runtime()
    if not node:
        pytest.skip('Node unavailable: shared frontend behaviour not verified')
    root = Path(__file__).resolve().parents[2]
    target = str(root/relative)
    if node.endswith('.exe'):
        target = subprocess.check_output(['wslpath', '-w', target], text=True).strip()
    branch = r'''
  if (scenario === 'completion') {
    const assert = require('assert');
    const ctx = await createDOMContext();
    const pm = { valid: true, equity: 785.76, base_capital: 800, position_count: 1,
      price_age_s: 1, prices: {}, details: {CRWV: {side:'long',quantity:1,entry_price:100,current_price:101,pnl:1,pnl_pct:1,hold_str:'2h 0m',sl_price:98}} };
    ctx.fetch = async () => ({ok:true,json:async()=>pm});
    assert.equal(await ctx.evalInContext('fetchPositionMonitor()'),true);
    ctx.evalInContext('renderPositions(); renderEquity();');
    assert(ctx.getEl('pos-body').innerHTML.includes('SL: 98'));
    assert(ctx.getEl('pos-body').innerHTML.includes('引擎规则'));
    const baseline = ctx.evalInContext('DATA.positions.CRWV.pnl');
    ctx.evalInContext('DATA.prices.CRWV={last:110}; renderPositions();');
    assert.equal(ctx.evalInContext('DATA.positions.CRWV.pnl'),baseline);
    ctx.evalInContext("DATA.positions.CRWV.current_price=110; DATA.config={exchange:'hyperliquid'}; startLiveWS();");
    const beforeWS = ctx.evalInContext('computeLiveDynamicEquity()');
    ctx.evalInContext("_liveWsObj.onmessage({data:JSON.stringify({channel:'webData2',data:{clearinghouseState:{marginSummary:{accountValue:'794.76'}}}})});");
    assert.equal(ctx.evalInContext('computeLiveDynamicEquity()'), beforeWS);
    assert.equal(ctx.evalInContext('DATA.exchangeEquity.value'),794.76);
    ctx.getEl('eq-base-pill').textContent = '+$999';
    ctx.evalInContext("DATA.system={}; DATA.freshness=[]; DATA.price_age_s=1;");
    for (const id of ['svc-real','svc-data','svc-ws']) ctx.getEl(id).className='svc-dot on';
    ctx.fetch = async () => ({ok:true,json:async()=>({position_monitor:{valid:false},factors:[],signals:[],market_radar:[]})});
    await ctx.evalInContext('pollFast()');
    ctx.evalInContext('updateTopbar(); tickUpdatedAgo();');
    assert.equal(ctx.evalInContext('DATA.equity'),null);
    assert.equal(ctx.evalInContext('DATA.positionValid'),false);
    assert.equal(ctx.evalInContext('DATA.price_age_s'),null);
    assert(ctx.getEl('pos-body').innerHTML.includes('未知'));
    assert.equal(ctx.getEl('eq-base-pill').textContent,'未知');
    for (const id of ['svc-real','svc-data','svc-ws']) assert.equal(ctx.getEl(id).className,'svc-dot off');
    assert(ctx.getEl('updated-ago').textContent.includes('未知'));
    ctx.evalInContext('DATA.stats={total_trades:20,today_pnl:99}; DATA.pool={pool:[{symbol:"OLD"}]};');
    ctx.fetch = async () => ({ok:false});
    await ctx.evalInContext('fetchStats();');
    await ctx.evalInContext('fetchPool();');
    ctx.evalInContext('renderStats(); updateTodayPnl(); renderPool();');
    assert.equal(ctx.getEl('stat-trades').textContent,'未知');
    assert.equal(ctx.getEl('today-pnl').textContent,'TODAY: 未知');
    assert.equal(ctx.evalInContext('poolSyms().length'),0);
    console.log(JSON.stringify({aggregate_failure:'unknown',sl_without_tp:'visible',stale_lights:'off',baseline:'unchanged'}));
    return;
  }
'''
    script = NODE_HARNESS_JS.replace("  if (scenario === 'codex_cases') {", branch + "  if (scenario === 'codex_cases') {")
    p = subprocess.run([node, '-', target, 'completion'], input=script, capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)['aggregate_failure'] == 'unknown'
