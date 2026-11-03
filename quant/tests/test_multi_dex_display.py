"""Existing dashboard quote plumbing: explicit namespaces, no layout or trading changes."""
import ast
from pathlib import Path
import runpy

import pytest
from quant.hl.symbols import _canonical_symbol

ROOT = Path(__file__).resolve().parents[2]


def actual_helpers():
    tree = ast.parse((ROOT / 'quant/dashboard/app.py').read_text())
    selected = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                and node.name in ('_hl_quote_keys', '_hl_quote_dexes')]
    assert len(selected) == 2
    namespace = {'_hl_canonical_symbol': _canonical_symbol}
    exec(compile(ast.Module(body=selected, type_ignores=[]), 'app.py:quote_helpers', 'exec'), namespace)
    return namespace


def test_backend_quote_keys_keep_provider_and_legacy_identity():
    helpers = actual_helpers()
    keys = helpers['_hl_quote_keys']
    assert 'ACME' in keys('xyz:ACME')
    assert 'SAMSUNG' in keys('xyz:SMSN')
    assert 'SKHYNIX' in keys('xyz:SKHX')
    for dex in ['para', 'mkts', 'io']:
        aliases = keys(f'{dex}:ACME')
        assert f'{dex}:ACME' in aliases and f'{dex.upper()}:ACME' in aliases
        assert 'ACME' not in aliases and 'XYZ-ACME' not in aliases
    assert keys('') == [] and keys(None) == []


def test_backend_subscribes_pool_and_rotated_out_holdings():
    h = actual_helpers()
    h.update(pool_symbols=lambda: ['ACME', 'PARA:ACME'],
             engine_positions=lambda: [{'symbol': 'IO:ACME'}, {'symbol': 'MKTS:ACME'}],
             get_cached=lambda key, ttl, fetch: fetch())
    assert h['_hl_quote_dexes']() == ['', 'io', 'mkts', 'para', 'xyz']


@pytest.mark.parametrize('target', ['quant/dashboard/static/js/panel.js',
                                    'quant-go/pkg/serve/assets/static/js/panel.js'])
def test_actual_browser_websocket_subscriptions_and_four_same_names(target):
    helper = runpy.run_path(str(ROOT / 'quant/tests/test_go_config_evidence_regressions.py'))
    run = helper['_run_node_scenario']
    harness = helper['NODE_HARNESS_JS']
    scenario = r"""
  if (scenario === 'm3_quotes') {
    const ctx = await createDOMContext();
    ctx.evalInContext(`
      DATA.config={exchange:'hyperliquid'};
      DATA.pool={pool:[{symbol:'ACME'},{symbol:'PARA:ACME'}]};
      DATA.positions={'IO:ACME':{}};
      _liveWsStarted=false; _liveWsObj=null;
      startLiveWS(); _liveWsObj.onopen();
      _liveWsObj.onmessage({data:JSON.stringify({channel:'allMids',data:{mids:{
        'xyz:ACME':'100','para:ACME':'200','mkts:ACME':'300','io:ACME':'400'
      }}})});
      if (LIVE_WS_PRICES['MKTS:ACME']) throw new Error('unscoped quote cached');
      DATA.pool.pool.push({symbol:'MKTS:ACME'});
      startLiveWS();
      _liveWsObj.onmessage({data:JSON.stringify({channel:'allMids',data:{mids:{
        'mkts:ACME':'300','para:OTHER':'999'
      }}})});
      if (LIVE_WS_PRICES['PARA:OTHER']) throw new Error('unscoped quote cached');
    `);
    const prices=ctx.evalInContext('JSON.parse(JSON.stringify(LIVE_WS_PRICES))');
    ctx.evalInContext(`
      DATA.pool.pool = DATA.pool.pool.filter(item => item.symbol !== 'PARA:ACME');
      startLiveWS();
      freshLivePriceKeys();
      _liveWsObj.onmessage({data:JSON.stringify({channel:'allMids',data:{mids:{
        'para:ACME':'900','io:ACME':'450','mkts:ACME':'301'
      }}})});
    `);
    const afterRotation=ctx.evalInContext('JSON.parse(JSON.stringify(LIVE_WS_PRICES))');
    console.log(JSON.stringify({messages:ctx.getWsMessages(),prices,afterRotation}));
    return;
  }
"""
    run.__globals__['NODE_HARNESS_JS'] = harness.replace('async function runScenario() {',
                                                        'async function runScenario() {' + scenario, 1)
    result = run('m3_quotes', target_js=str(ROOT / target))
    subs = [m['subscription'].get('dex', '') for m in result['messages']
            if m.get('method') == 'subscribe' and m['subscription']['type'] == 'allMids']
    assert len(subs) == len(set(subs)) == 5
    assert set(subs) == {'', 'xyz', 'para', 'mkts', 'io'}
    for symbol, price in [('ACME',100),('PARA:ACME',200),('MKTS:ACME',300),('IO:ACME',400)]:
        assert result['prices'][symbol]['last'] == price
    assert 'XYZ-para:ACME' not in result['prices']
    assert 'PARA:ACME' not in result['afterRotation']
    assert result['afterRotation']['IO:ACME']['last'] == 450
    assert result['afterRotation']['MKTS:ACME']['last'] == 301
    assert [m['subscription']['dex'] for m in result['messages']
            if m.get('method') == 'unsubscribe'] == ['para']
