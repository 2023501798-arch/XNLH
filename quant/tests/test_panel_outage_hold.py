"""A lost request must not blank numbers that were right a moment ago, and old numbers must not stay forever."""
import json
from pathlib import Path
import subprocess

import pytest
from test_panel_config_evidence_regressions import NODE_HARNESS_JS, _get_node_runtime


def run_scenario(branch, name):
    node = _get_node_runtime()
    if not node:
        pytest.skip('Node unavailable: shared frontend behaviour not verified')
    target = str(Path(__file__).resolve().parents[2] / 'quant/dashboard/static/js/panel.js')
    if node.endswith('.exe'):
        target = subprocess.check_output(['wslpath', '-w', target], text=True).strip()
    script = NODE_HARNESS_JS.replace("  if (scenario === 'codex_cases') {", branch + "  if (scenario === 'codex_cases') {", 1)
    result = subprocess.run([node, '-', target, name], input=script, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


BRANCH = r'''
  if (scenario === 'outage_hold') {
    const ctx = await createDOMContext();
    const up = {
      '/api/trade_stats': {total_trades: 39, wins: 18, losses: 21, gross_win: 41, gross_loss: 80, avg_win: 2.27, avg_loss: -3.82, today_pnl: 0},
      '/api/risk_status': {valid: true, drawdown_pct: 6.57, max_drawdown_pct: 10, consecutive_losses: 4, max_consecutive_losses: 6, daily_loss_pct: 0, max_daily_loss_pct: 5, is_stopped: false},
      '/api/trades': [{symbol: 'KORU', pnl: 1, ts: '2026-11-06 06:00:00'}],
      '/api/factors': [{symbol: 'KORU', signal: 'FLAT'}],
      '/api/market_radar': [{symbol: 'KORU', price: 7}],
      '/api/system_status': {cpu_pct: 3},
      '/api/data_status': {ohlcv_1h: [{symbol: 'KORU'}]},
    };
    ctx.fetch = async url => ({ok: true, status: 200, json: async () => up[url.split('?')[0]] || {}});
    const load = 'Promise.all([fetchStats(), fetchRisk(), fetchTrades(), fetchFactors(), fetchMarketRadar(), fetchSystemStatus(), fetchFreshness()])';
    await ctx.evalInContext(load);
    const read = () => ctx.evalInContext(`({stats: DATA.stats.total_trades, risk: DATA.risk.valid === true, trades: DATA.trades.length, tradesStatus: DATA.tradesStatus,
      factors: DATA.factors.length, radar: marketRadarData.length, system: DATA.system.cpu_pct, fresh: DATA.freshness.length})`);
    const before = read();
    ctx.fetch = async () => { throw new Error('connection reset'); };
    await ctx.evalInContext(load);
    const held = read();
    ctx.evalInContext('for (const key of Object.keys(_answeredAt)) _answeredAt[key] = 1');
    await ctx.evalInContext(load);
    const expired = read();
    await ctx.evalInContext('renderStats(); renderRisk();');
    const shown = {stat: ctx.getEl('stat-trades').textContent, risk: ctx.getEl('risk-body').innerHTML.includes('未确认')};
    ctx.fetch = async url => ({ok: true, status: 200, json: async () => up[url.split('?')[0]] || {}});
    await ctx.evalInContext(load);
    const recovered = read();
    ctx.fetch = async () => ({ok: false, status: 503, json: async () => ({valid: false})});
    await ctx.evalInContext(load);
    const refused = read();
    console.log(JSON.stringify({before, held, expired, shown, recovered, refused}));
    return;
  }
'''


def test_a_lost_request_keeps_the_last_answer_until_it_is_too_old():
    r = run_scenario(BRANCH, 'outage_hold')
    assert r['before']['stats'] == 39 and r['before']['risk'] is True
    assert r['held'] == r['before'], 'a lost request changes nothing'
    assert r['expired']['risk'] is False and r['expired']['trades'] == 0 and r['expired']['factors'] == 0
    assert r['shown'] == {'stat': '未知', 'risk': True}, 'too old to trust is shown as unknown'
    assert r['recovered'] == r['before'], 'the next answer restores everything'


def test_a_server_that_refuses_is_believed_at_once():
    r = run_scenario(BRANCH, 'outage_hold')
    assert r['refused']['risk'] is False
    assert r['refused']['tradesStatus'] == 'error'
    assert r['refused']['factors'] == 0
