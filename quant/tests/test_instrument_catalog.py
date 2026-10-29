"""Exercise catalog discovery through the actual read-only HTTP client and file store."""
import copy
import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
T0 = '2026-10-29 09:00:00'
T1 = '2026-10-29 09:01:00'
T2 = '2026-10-29 09:02:00'


@pytest.fixture
def api(monkeypatch):
    module = importlib.import_module('quant.hl.instruments')
    monkeypatch.setattr(module.time, 'sleep', lambda _: None)
    return module


def transport(monkeypatch):
    from quant.hl import client as http
    monkeypatch.setattr(http, 'validate_url', lambda value: value)
    client = http.HyperliquidClient(max_retries=1)
    registry = [None, {'name': 'xyz'}, None, {'name': 'para'},
                {'name': 'mkts'}, {'name': 'io'}, {'name': 'future'}]
    state = {'registry': registry, 'payloads': {}, 'calls': [], 'registry_reads': 0}
    for dex in ['main', 'xyz', 'para', 'mkts', 'io', 'future']:
        coin = 'BTC' if dex == 'main' else dex + ':ACME'
        state['payloads'][dex] = [
            {'universe': [{'name': coin, 'szDecimals': 3, 'maxLeverage': 10}],
             'collateralToken': 0},
            [{'markPx': '123.45', 'funding': '-0.0001'}]]
    def post(url, json, timeout):
        state['calls'].append(copy.deepcopy(json))
        if json['type'] == 'perpDexs':
            state['registry_reads'] += 1
            result = state.get('registry_after', state['registry']) if state['registry_reads'] % 2 == 0 else state['registry']
        else:
            assert json['type'] == 'metaAndAssetCtxs', json
            result = state['payloads'][json.get('dex', 'main')]
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(status_code=200, json=lambda: copy.deepcopy(result))
    monkeypatch.setattr(client._session, 'post', post)
    return client, state


def scan(api, client, previous=None, at=T0, rules=None):
    return api.discover_catalog(client, previous=previous, observed_utc=at, rules=rules)


def find(catalog, dex):
    return next(item for item in catalog['instruments'].values() if item['dex'] == dex)


def test_discovery_keeps_namespace_null_indices_and_disables_admission(api, monkeypatch):
    client, state = transport(monkeypatch)
    catalog = scan(api, client)
    assert len(catalog['instruments']) == 6
    assert find(catalog, 'para')['asset_id'] == 130000
    assert find(catalog, 'mkts')['asset_id'] == 140000
    assert find(catalog, 'io')['native_coin'] == 'io:ACME'
    assert find(catalog, 'future')['classification'] == {'state': 'unreviewed'}
    assert all(not item['selection_enabled'] and not item['execution_enabled']
               for item in catalog['instruments'].values())
    assert state['calls'][0] == state['calls'][-1] == {'type': 'perpDexs'}
    assert all('user' not in call for call in state['calls'])
    assert [call.get('dex', 'main') for call in state['calls'][1:6]] == ['main', 'xyz', 'para', 'mkts', 'io']


def test_repeated_scan_is_not_repeated_listing_and_volatile_prices_are_not_rule_changes(api, monkeypatch):
    client, state = transport(monkeypatch)
    first = scan(api, client)
    state['payloads']['para'][1][0]['markPx'] = '124'
    second = scan(api, client, first, T1)
    assert len(second['events']) == len(first['events'])
    assert find(second, 'para')['first_seen_utc'] == T0
    assert api.diff_catalogs(first, second) == []


def test_actual_rule_change_produces_one_version_change(api, monkeypatch):
    client, state = transport(monkeypatch)
    first = scan(api, client)
    state['payloads']['para'][0]['universe'][0]['szDecimals'] = 2
    second = scan(api, client, first, T1)
    delta = api.diff_catalogs(first, second)
    assert [item['kind'] for item in delta] == ['rules_changed']
    assert find(second, 'para')['spec_digest'] != find(first, 'para')['spec_digest']


@pytest.mark.parametrize('bad', ['timeout', 'bad_namespace', 'duplicate', 'bad_precision',
                                 'bool_precision', 'nonfinite_price', 'short_context',
                                 'bad_delisted', 'missing_name', 'bad_leverage'])
def test_failed_dex_retains_prior_good_snapshot_without_delisting(api, monkeypatch, bad):
    import requests
    client, state = transport(monkeypatch)
    first = scan(api, client)
    meta, contexts = state['payloads']['para']
    if bad == 'timeout':
        state['payloads']['para'] = requests.Timeout('fixture timeout')
    elif bad == 'bad_namespace':
        meta['universe'][0]['name'] = 'xyz:ACME'
    elif bad == 'duplicate':
        meta['universe'].append(copy.deepcopy(meta['universe'][0]))
        contexts.append(copy.deepcopy(contexts[0]))
    elif bad == 'bad_precision':
        meta['universe'][0]['szDecimals'] = -1
    elif bad == 'bool_precision':
        meta['universe'][0]['szDecimals'] = True
    elif bad == 'nonfinite_price':
        contexts[0]['markPx'] = 'NaN'
    elif bad == 'short_context':
        contexts.clear()
    elif bad == 'bad_delisted':
        meta['universe'][0]['isDelisted'] = 'false'
    elif bad == 'missing_name':
        del meta['universe'][0]['name']
    else:
        meta['universe'][0]['maxLeverage'] = 0
    second = scan(api, client, first, T1)
    assert second['dexes']['para']['status'] == 'error'
    assert find(second, 'para') == find(first, 'para')
    assert not api.diff_catalogs(first, second)
    with pytest.raises(ValueError, match='current|stale|failed'):
        api.resolve_instrument(second, 'para', 'para:ACME', as_of=T1)
    assert api.resolve_instrument(second, 'xyz', 'xyz:ACME', as_of=T1)['native_coin'] == 'xyz:ACME'


def test_absence_is_not_delisting_and_reappearance_gets_new_generation(api, monkeypatch):
    client, state = transport(monkeypatch)
    first = scan(api, client)
    state['payloads']['para'] = [{'universe': [], 'collateralToken': 0}, []]
    second = scan(api, client, first, T1)
    assert find(second, 'para')['state'] == 'unobserved'
    assert not find(second, 'para')['metadata']['is_delisted']
    state['payloads']['para'] = copy.deepcopy(state['payloads']['xyz'])
    state['payloads']['para'][0]['universe'][0]['name'] = 'para:ACME'
    third = scan(api, client, second, T2)
    assert find(third, 'para')['generation'] == 2
    assert find(third, 'para')['first_seen_utc'] == T0
    assert find(third, 'para')['generation_first_seen_utc'] == T2
    assert [e['kind'] for e in api.diff_catalogs(second, third)] == ['reappeared']


def test_explicit_delisting_and_relisting_are_distinct_from_fetch_failure(api, monkeypatch):
    client, state = transport(monkeypatch)
    first = scan(api, client)
    state['payloads']['para'][0]['universe'][0]['isDelisted'] = True
    second = scan(api, client, first, T1)
    assert find(second, 'para')['state'] == 'delisted'
    state['payloads']['para'][0]['universe'][0]['isDelisted'] = False
    third = scan(api, client, second, T2)
    assert find(third, 'para')['generation'] == 2
    assert [e['kind'] for e in api.diff_catalogs(second, third)] == ['relisted']


@pytest.mark.parametrize('bad', ['duplicate_dex', 'missing_main', 'index_race', 'registry_failure'])
def test_registry_failure_does_not_publish_mixed_asset_ids(api, monkeypatch, bad):
    import requests
    client, state = transport(monkeypatch)
    first = scan(api, client)
    if bad == 'duplicate_dex':
        state['registry'].append({'name': 'para'})
    elif bad == 'missing_main':
        state['registry'][0] = {'name': 'oops'}
    elif bad == 'index_race':
        state['registry_after'] = list(reversed(state['registry']))
    else:
        state['registry'] = requests.Timeout('fixture registry timeout')
    second = scan(api, client, first, T1)
    assert second['registry']['status'] == 'error'
    assert second['instruments'] == first['instruments']
    assert second['events'] == first['events']


def test_missing_dex_preserves_history_and_missing_priority_is_visible(api, monkeypatch):
    client, state = transport(monkeypatch)
    first = scan(api, client)
    state['registry'][3] = None
    second = scan(api, client, first, T1)
    assert second['dexes']['para']['status'] == 'unobserved'
    assert second['priority_coverage']['para'] == 'not_registered'
    assert find(second, 'para')['state'] == 'unobserved'


def test_snapshot_store_restart_is_atomic_and_does_not_write_legacy_meta(api, monkeypatch, tmp_path):
    client, state = transport(monkeypatch)
    output = tmp_path / 'catalog.json'
    legacy = tmp_path / 'hl_meta.json'
    legacy.write_text('legacy sentinel')
    first = api.refresh_catalog(client, output, observed_utc=T0)
    second = api.refresh_catalog(client, output, observed_utc=T1)
    assert api.read_catalog(output) == second
    assert len(second['events']) == len(first['events'])
    assert legacy.read_text() == 'legacy sentinel'
    assert not list(tmp_path.glob('*.tmp'))
    with pytest.raises(ValueError):
        api.refresh_catalog(client, legacy, observed_utc=T2)
    assert legacy.read_text() == 'legacy sentinel'


def test_atomic_replace_failure_retains_previous_file(api, monkeypatch, tmp_path):
    client, _ = transport(monkeypatch)
    path = tmp_path / 'catalog.json'
    api.refresh_catalog(client, path, observed_utc=T0)
    before = path.read_bytes()
    def fail(*args):
        raise OSError('fixture replace failure')
    monkeypatch.setattr(api.os, 'replace', fail)
    with pytest.raises(OSError):
        api.refresh_catalog(client, path, observed_utc=T1)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob('*.tmp'))


def test_concurrent_writer_fails_before_network_or_overwrite(api, monkeypatch, tmp_path):
    import fcntl
    client, state = transport(monkeypatch)
    path = tmp_path / 'catalog.json'
    with (tmp_path / 'catalog.json.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            api.refresh_catalog(client, path, observed_utc=T0)
    assert state['calls'] == [] and not path.exists()


@pytest.mark.parametrize('bad', ['digest', 'bool_revision', 'identity', 'asset_id', 'future_record',
                                 'precision', 'admission', 'missing_events', 'event_id'])
def test_corrupt_catalog_cannot_be_reset_or_accepted(api, monkeypatch, tmp_path, bad):
    client, _ = transport(monkeypatch)
    catalog = scan(api, client)
    item = find(catalog, 'para')
    if bad == 'digest':
        catalog['digest'] = '0' * 64
    else:
        if bad == 'bool_revision':
            catalog['revision'] = True
        elif bad == 'identity':
            item['native_coin'] = 'xyz:ACME'
        elif bad == 'asset_id':
            item['asset_id'] += 1
        elif bad == 'future_record':
            item['last_seen_utc'] = T2
        elif bad == 'precision':
            item['metadata']['sz_decimals'] = -1
        elif bad == 'admission':
            item['execution_enabled'] = True
        elif bad == 'missing_events':
            del catalog['events']
        else:
            catalog['events'][0]['id'] = '0' * 64
        catalog['digest'] = api.catalog_digest(catalog)
    path = tmp_path / 'catalog.json'
    path.write_text(json.dumps(catalog))
    before = path.read_bytes()
    with pytest.raises(ValueError):
        api.refresh_catalog(client, path, observed_utc=T1)
    assert path.read_bytes() == before


@pytest.mark.parametrize('bad', ['schema', 'enable', 'duplicate_dex', 'unsafe_review'])
def test_policy_cannot_enable_trading_or_add_ambiguous_aliases(api, bad):
    rules = api.load_rules()
    if bad == 'schema':
        rules['schema'] = True
    elif bad == 'enable':
        rules['mode'] = 'live'
    elif bad == 'duplicate_dex':
        rules['priority_dexes'].append('xyz')
    else:
        rules['reviewed_instruments']['para:ACME'] = {'asset_class': 'equity'}
    with pytest.raises(ValueError):
        api.validate_rules(rules)


def test_cli_discover_check_diff_use_actual_store_without_demo(api, monkeypatch, tmp_path, capsys):
    from quant.hl import client as http
    client, state = transport(monkeypatch)
    monkeypatch.setattr(http, 'HyperliquidClient', lambda **kwargs: client)
    monkeypatch.setattr(http, '_demo', lambda: pytest.fail('legacy account/demo path invoked'))
    path = tmp_path / 'catalog.json'
    assert http.main(['catalog-discover', '--output', str(path), '--at', T0]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first['instruments'] == first['changes_this_run'] == 6
    assert first['initial_inventory'] is True
    before = path.read_bytes()
    assert http.main(['catalog-check', '--catalog', str(path), '--at', T1]) == 0
    assert json.loads(capsys.readouterr().out)['registry_status'] == 'ok'
    assert http.main(['catalog-diff', '--previous', str(path), '--current', str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert path.read_bytes() == before
    assert http.main(['catalog-discover', '--output', str(path), '--at', T1]) == 0
    repeat = json.loads(capsys.readouterr().out)
    assert repeat['changes_this_run'] == 0
    assert repeat['initial_inventory'] is False
    assert repeat['by_dex']['para']['instruments'] == 1
    assert len([call for call in state['calls'] if call['type'] == 'perpDexs']) == 4


def test_checked_in_cases_and_manifest_are_real_discovery_cases(api, monkeypatch):
    cases = json.loads((ROOT / 'contracts/instrument-universe.cases.json').read_text())
    client, _ = transport(monkeypatch)
    catalog = scan(api, client)
    for case in cases['identities']:
        item = api.resolve_instrument(catalog, case['dex'], case['native_coin'], as_of=T0)
        assert item['asset_id'] == case['asset_id']
    entry = json.loads((ROOT / 'contracts/manifest.json').read_text())['contracts']['instrument-universe']
    import runpy
    entries = runpy.run_path(str(ROOT / 'quant/scripts/deploy.py'))['FILES']
    for path in entry['files'].values():
        assert (ROOT / path).is_file()
        assert entries.count((path, 'contracts/')) == 1
    assert entries.count(('quant/hl/instruments.py', 'quant/hl/')) == 1


@pytest.mark.parametrize('bad', ['outcome_missing', 'outcome_index', 'success_time', 'asset_id_bool',
                                 'raw_name', 'raw_precision', 'collateral', 'missing_record_field',
                                 'unknown_outcome', 'events_missing_after'])
def test_deep_stored_structure_cannot_wash_incomplete_evidence(api, monkeypatch, bad):
    client, _ = transport(monkeypatch)
    catalog = scan(api, client)
    item = find(catalog, 'main')
    if bad == 'outcome_missing':
        del catalog['dexes']['para']
    elif bad == 'outcome_index':
        catalog['dexes']['para']['dex_index'] = 9
    elif bad == 'success_time':
        catalog['dexes']['para']['last_success_utc'] = None
    elif bad == 'asset_id_bool':
        item['asset_id'] = False
    elif bad == 'raw_name':
        item['metadata']['asset_fields']['name'] = 'ETH'
    elif bad == 'raw_precision':
        item['metadata']['asset_fields']['szDecimals'] = 1
    elif bad == 'collateral':
        item['metadata']['collateral'] = {'state': 'reported', 'token_index': True}
    elif bad == 'missing_record_field':
        del item['generation_first_seen_utc']
    elif bad == 'unknown_outcome':
        catalog['dexes']['para']['status'] = 'whatever'
    else:
        del catalog['events'][0]['after']
    if 'metadata' in item:
        item['spec_digest'] = api._spec_digest(item['metadata'], item['asset_id'])
    catalog['digest'] = api.catalog_digest(catalog)
    with pytest.raises(ValueError):
        api.validate_catalog(catalog)


def test_source_network_and_time_cannot_silently_change(api, monkeypatch):
    client, state = transport(monkeypatch)
    first = scan(api, client)
    state['calls'].clear()
    client.base_url = 'https://untrusted.example'
    with pytest.raises(ValueError, match='source'):
        scan(api, client)
    assert not state['calls']
    client.base_url = 'https://api.hyperliquid-testnet.xyz'
    with pytest.raises(ValueError, match='network'):
        scan(api, client, first, T1)
    assert not state['calls']
    client.base_url = 'https://api.hyperliquid.xyz'
    with pytest.raises(ValueError, match='backwards'):
        scan(api, client, first, '2026-10-29 08:59:59')


def test_expired_lookup_rejects_and_returns_no_mutable_state(api, monkeypatch):
    client, _ = transport(monkeypatch)
    catalog = scan(api, client)
    with pytest.raises(ValueError, match='stale'):
        api.resolve_instrument(catalog, 'para', 'para:ACME', as_of='2026-10-29 11:00:00')
    result = api.resolve_instrument(catalog, 'para', 'para:ACME', as_of=T0)
    result['metadata']['sz_decimals'] = 0
    assert find(catalog, 'para')['metadata']['sz_decimals'] == 3


def test_symlink_output_and_duplicate_json_are_rejected(api, monkeypatch, tmp_path):
    client, state = transport(monkeypatch)
    sentinel = tmp_path / 'sentinel.json'
    sentinel.write_text('unchanged')
    link = tmp_path / 'catalog.json'
    link.symlink_to(sentinel)
    with pytest.raises(ValueError, match='symlink'):
        api.refresh_catalog(client, link, observed_utc=T0)
    assert sentinel.read_text() == 'unchanged' and not state['calls']
    corrupt = tmp_path / 'corrupt.json'
    corrupt.write_text('{"schema":1,"schema":1}')
    with pytest.raises(ValueError, match='duplicate'):
        api.refresh_catalog(client, corrupt, observed_utc=T0)
    assert not state['calls']


@pytest.mark.parametrize('table_id,reported,accepted', [(10, False, True), (50, False, False),
                                                       (50, True, True), (0, False, False)])
def test_official_implicit_margin_table_ids_are_not_missing_evidence(api, monkeypatch, table_id, reported, accepted):
    client, state = transport(monkeypatch)
    meta = state['payloads']['para'][0]
    meta['universe'][0]['marginTableId'] = table_id
    meta['marginTables'] = [[table_id, {'marginTiers': [{'lowerBound': '0', 'maxLeverage': 10}]}]] if reported else []
    catalog = scan(api, client)
    assert (catalog['dexes']['para']['status'] == 'ok') is accepted
    if accepted:
        item = find(catalog, 'para')
        assert item['metadata']['margin_table_source'] == ('reported' if reported else 'protocol_single_tier')
        assert item['execution_enabled'] is False

def test_private_catalog_module_closure_needs_no_database_or_account(api, monkeypatch, tmp_path):
    import importlib.util
    import shutil
    source = tmp_path / 'quant/hl/instruments.py'
    source.parent.mkdir(parents=True)
    shutil.copy2(ROOT / 'quant/hl/instruments.py', source)
    contracts = tmp_path / 'contracts'
    contracts.mkdir()
    shutil.copy2(ROOT / 'contracts/instrument-universe.rules.json', contracts / 'instrument-universe.rules.json')
    spec = importlib.util.spec_from_file_location('private_catalog_module', source)
    private = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(private)
    assert private.load_rules()['mode'] == 'discovery_only'
    (contracts / 'instrument-universe.rules.json').unlink()
    with pytest.raises(FileNotFoundError):
        private.load_rules()

@pytest.mark.parametrize('timestamp', ['', True, '2026-10-29T09:00:00Z', '2026-10-29 9:00:00'])
def test_explicit_bad_clock_cannot_fall_back_to_current_time(api, monkeypatch, timestamp):
    client, state = transport(monkeypatch)
    with pytest.raises(ValueError):
        scan(api, client, at=timestamp)
    assert not state['calls']


def test_reviewed_classification_never_enables_selection_or_execution(api, monkeypatch):
    client, _ = transport(monkeypatch)
    first = scan(api, client)
    rules = api.load_rules()
    key = find(first, 'para')['key']
    rules['reviewed_instruments'][key] = {
        'asset_class': 'equity', 'market': 'US', 'underlying_id': 'fixture-security',
        'source': 'explicit test fixture, not a real security claim'}
    second = scan(api, client, first, T1, rules=rules)
    item = find(second, 'para')
    assert item['classification']['state'] == 'reviewed'
    assert not item['selection_enabled'] and not item['execution_enabled']
    assert [event['kind'] for event in api.diff_catalogs(first, second)] == ['classification_changed']


def test_failed_bootstrap_then_recovery_is_first_inventory_not_claimed_new_listings(api, monkeypatch, tmp_path, capsys):
    import requests
    from quant.hl import client as http
    client, state = transport(monkeypatch)
    registry = state['registry']
    state['registry'] = requests.Timeout('first registry unavailable')
    monkeypatch.setattr(http, 'HyperliquidClient', lambda **kwargs: client)
    output = tmp_path / 'catalog.json'
    assert http.main(['catalog-discover', '--output', str(output), '--at', T0]) == 1
    failed = json.loads(capsys.readouterr().out)
    assert failed['instruments'] == 0 and failed['initial_inventory'] is False
    state['registry'] = registry
    assert http.main(['catalog-discover', '--output', str(output), '--at', T1]) == 0
    recovered = json.loads(capsys.readouterr().out)
    assert recovered['initial_inventory'] is True
    assert recovered['changes_this_run'] == 6
