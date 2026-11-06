"""Actual dashboard routes and shared JS: show stored costs without charging twice."""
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
    monkeypatch.setenv('DASHBOARD_USER', 'fixture')
    monkeypatch.setenv('DASHBOARD_PASS', 'fixture-pass')
    monkeypatch.setattr(dash, 'DB_TRADING', str(tmp_path/'trading_log.db'))
    monkeypatch.setattr(dash, 'trade_symbols', lambda: ['CRWV'])
    dash._CACHE_STORE.clear()
    c=dash.app.test_client()
    c.environ_base['HTTP_AUTHORIZATION']='Basic '+base64.b64encode(b'fixture:fixture-pass').decode()
    return c


def test_cost_total_covers_full_history_and_pnl_is_not_charged_again(client):
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('CREATE TABLE trades(symbol,ts,exit_time,exit_price,pnl,pnl_pct,fee_total,funding_paid)')
        c.executemany('INSERT INTO trades VALUES (?,?,?,?,?,?,?,?)',
            [('CRWV','2026-10-25 01:00:00','2026-10-25 01:00:00',101.,-.1234,-.001234,.0535,0.)]*105)
    before=Path(dash.DB_TRADING).read_bytes()
    rows=client.get('/api/trades').json
    assert len(rows)==100 and rows[0]['pnl']==-.1234
    stats=client.get('/api/trade_stats').json
    assert stats['ledger_costs']['fees']['total']=='5.6175'
    assert stats['ledger_costs']['fees']['records']==105
    assert stats['ledger_costs']['exchange_reconciled'] is False
    assert stats['ledger_costs']['total']=='5.6175'
    assert Path(dash.DB_TRADING).read_bytes()==before


def test_absent_cost_column_does_not_become_zero_or_hide_other_stats(client):
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('CREATE TABLE trades(symbol,exit_time,exit_price,pnl)')
        c.execute("INSERT INTO trades VALUES ('CRWV','2026-10-25 01:00:00',101,1)")
    stats=client.get('/api/trade_stats').json
    assert stats['valid'] is True
    assert stats['ledger_costs']['fees']['valid'] is False
    assert stats['ledger_costs']['fees']['total'] is None


def test_costs_with_missing_pnl_are_still_visible_and_funding_is_incomplete(client):
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('CREATE TABLE trades(symbol,ts,exit_time,exit_price,pnl,pnl_pct,fee_total,funding_paid)')
        c.execute("INSERT INTO trades VALUES ('CRWV','2026-10-25 01:00:00','2026-10-25 01:00:00',100,NULL,NULL,12.5,NULL)")
    assert client.get('/api/trades').json[0]['fee_total']==12.5
    stats=client.get('/api/trade_stats').json
    assert stats['ledger_costs']['fees']['total']=='12.5'
    assert stats['ledger_costs']['funding']['valid'] is False
    assert stats['ledger_costs']['funding']['missing']==1
    assert stats['ledger_costs']['total'] is None


@pytest.mark.parametrize('relative',['quant/dashboard','quant-go/pkg/serve/assets'])
def test_real_js_costs_logs_and_escaping(relative):
    node=_get_node_runtime()
    if not node: pytest.skip('Node unavailable: frontend not verified')
    root=Path(__file__).resolve().parents[2]
    target=str(root/relative/'static/js/panel.js')
    if node.endswith('.exe'):
        target=subprocess.check_output(['wslpath','-w',target],text=True).strip()
    branch=r'''
  if (scenario === 'trade_details') {
    const assert=require('assert'); const ctx=await createDOMContext();
    assert.equal(ctx.evalInContext("ledgerMoney('0x10')"),'记录异常');
    assert.equal(ctx.evalInContext("ledgerTotalMoney('0x10')"),'记录不全');
    ctx.evalInContext(`DATA.tradesStatus='ready';DATA.trades=[{symbol:'CRWV',direction:'LONG',entry_price:100,exit_price:101,pnl:-0.1234,pnl_pct:-0.001234,fee_total:0.0535,funding_paid:0,exit_type:'timeout'}]; renderTrades();`);
    let html=ctx.getEl('trades-body').innerHTML;
    assert(html.includes('$0.05')); assert(html.includes('-$0.12'));
    assert(!html.includes('FUNDING'));
    assert(!ctx.getEl('trades-cards').innerHTML.includes('FUNDING'));
    assert.equal((html.match(/<td[ >]/g)||[]).length,9);
    for(const id of ['stat-trades','stat-winrate','stat-pf','stat-avgwin','stat-avgloss','stat-fees']) ctx.getEl(id).nextElementSibling={textContent:''};
    ctx.document.querySelector=(selector)=>selector.startsWith('#stat-') ? ctx.getEl(selector.slice(1)) : null;
    ctx.evalInContext(`DATA.stats={total_trades:1,wins:1,losses:0,avg_win:1,avg_loss:0,ledger_costs:{total:'99.999',fees:{valid:true,total:'0.0535',records:1}}};renderStats();`);
    assert.equal(ctx.getEl('stat-fees').textContent,'$0.05');
    assert(!ctx.getEl('stat-fees-coverage').textContent.includes('资金费'));
    assert.equal(ctx.evalInContext('DATA.trades[0].pnl'),-0.1234);
    assert.equal(ctx.evalInContext("ledgerMoney(2.52645984)"),'$2.53');
    assert.equal(ctx.evalInContext("ledgerTotalMoney('9007199254740993.105')"),'$9,007,199,254,740,993.11');
    assert(!html.includes('0.1769')); assert(ctx.getEl('trades-cards').innerHTML.includes('FEE'));
    ctx.evalInContext(`DATA.signals=[{symbol:'<img src=x>',direction:'FLAT',confidence:.8,score:0,status:'FLAT',display_date:'10-25',display_ts:'13:00:03',reason:'dual_mode_1h'}]; renderSignals();`);
    html=ctx.getEl('siglog').innerHTML;
    assert(!html.includes('score=')); assert(!html.includes('conf=')); assert(!html.includes('dual_mode_1h'));
    assert(!html.includes('<img')); assert(html.includes('无入场信号'));
    ctx.evalInContext(`DATA.trades=[{symbol:'CRWV',direction:'LONG',pnl:1,fee_total:null,exit_type:'timeout'}]; renderTrades();`);
    assert(ctx.getEl('trades-body').innerHTML.includes('—'));
    assert(!ctx.getEl('trades-body').innerHTML.includes('+1.00%'));
    console.log(JSON.stringify({fees:'visible',pnl:'unchanged',logs:'clean'}));return;
  }
'''
    p=subprocess.run([node,'-',target,'trade_details'],input=NODE_HARNESS_JS.replace("  if (scenario === 'codex_cases') {",branch+"  if (scenario === 'codex_cases') {"),capture_output=True,text=True,timeout=30)
    assert p.returncode==0,p.stderr
    assert json.loads(p.stdout)['pnl']=='unchanged'


def test_existing_opacity_is_preserved_and_mobile_cost_cards_are_mounted():
    root=Path(__file__).resolve().parents[2]
    for folder in ('quant/dashboard','quant-go/pkg/serve/assets'):
        css=(root/folder/'static/css/panel.css').read_text()
        assert '--glass: rgba(10, 16, 28, 0.10);' in css
        assert '--glass-strong: rgba(8, 14, 24, 0.22);' in css
        html=(root/folder/'templates/terminal_v6.html').read_text()
        assert 'id="trades-cards"' in html
        assert 'audit-tab-evidence' not in html
        assert 'audit-tab-declog' not in html
        assert '<th>FUNDING</th>' not in html


def test_trade_stats_report_unrounded_totals_and_first_exit(client):
    with sqlite3.connect(dash.DB_TRADING) as c:
        c.execute('CREATE TABLE trades(symbol,ts,exit_time,exit_price,pnl,pnl_pct,fee_total,funding_paid)')
        c.executemany('INSERT INTO trades VALUES (?,?,?,?,?,?,?,?)', [
            ('CRWV', '2026-07-03 09:00:00', '2026-07-03 10:00:00', 101., 5.0, .05, 0., 0.),
            ('CRWV', '2026-07-01 09:00:00', '2026-07-01 10:00:00', 99., -.004, -.001, 0., 0.),
        ])
    stats = client.get('/api/trade_stats').json
    assert stats['avg_loss'] == 0
    assert stats['gross_win'] == 5.0 and stats['gross_loss'] == 0.004
    assert stats['since_date'] == '07-01'
