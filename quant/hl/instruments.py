"""Discovery-only instrument catalog. Never publishes hl_meta or a trading pool."""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlparse
import uuid

RULES_PATH = Path(__file__).resolve().parents[2] / 'contracts/instrument-universe.rules.json'
UTC_FORMAT = '%Y-%m-%d %H:%M:%S'
DEX_NAME = re.compile(r'^[a-z][a-z0-9_-]{0,31}$')
EVENT_KINDS = {'discovered', 'rules_changed', 'delisted', 'relisted',
               'unobserved', 'reappeared', 'classification_changed'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integer(value, minimum=0, maximum=2**32 - 1):
    return type(value) is int and minimum <= value <= maximum


def utc(value):
    require(isinstance(value, str), 'UTC timestamp must be text')
    try:
        parsed = datetime.strptime(value, UTC_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError as error:
        raise ValueError(f'invalid UTC timestamp: {value!r}') from error
    require(parsed.strftime(UTC_FORMAT) == value, 'UTC timestamp must use full canonical format')
    return parsed


def now_utc():
    return datetime.now(timezone.utc).strftime(UTC_FORMAT)


def canonical(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError('catalog contains non-JSON or non-finite data') from error


def checksum(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f'duplicate JSON key: {key}')
        result[key] = value
    return result


def read_json(path):
    def invalid(value):
        raise ValueError(f'non-finite JSON constant: {value}')
    with Path(path).open(encoding='utf-8') as file:
        return json.load(file, object_pairs_hook=_pairs, parse_constant=invalid)


def native_key(dex, coin):
    require(isinstance(dex, str) and (dex == 'main' or DEX_NAME.fullmatch(dex)), 'invalid DEX name')
    require(isinstance(coin, str) and 0 < len(coin) <= 128
            and all(not c.isspace() and ord(c) >= 33 and c not in '/\\' for c in coin),
            f'invalid native coin: {coin!r}')
    if dex == 'main':
        require(':' not in coin, 'main coin must not have a builder namespace')
    else:
        require(coin.startswith(dex + ':') and coin.count(':') == 1
                and len(coin) > len(dex) + 1, f'coin namespace disagrees with DEX {dex}: {coin}')
    return f'hyperliquid/{dex}/{coin}'


def validate_rules(rules):
    require(isinstance(rules, dict), 'rules must be an object')
    require(set(rules) == {'schema', 'venue', 'mode', 'priority_dexes', 'max_registered_dexes',
                           'request_gap_seconds', 'max_age_seconds', 'reviewed_instruments'}, 'unknown/missing policy fields')
    require(type(rules['schema']) is int and rules['schema'] == 1
            and rules['venue'] == 'hyperliquid' and rules['mode'] == 'discovery_only',
            'only discovery-only schema 1 is supported')
    names = rules['priority_dexes']
    require(isinstance(names, list) and names and all(isinstance(n, str) and n != 'main'
            and DEX_NAME.fullmatch(n) for n in names) and len(set(names)) == len(names),
            'priority DEXs must be distinct builder names')
    require(integer(rules['max_registered_dexes'], 1, 256), 'invalid discovery request budget')
    gap = rules['request_gap_seconds']
    require(type(gap) in (int, float) and .25 <= gap <= 60, 'request gap must be finite and >=0.25s')
    require(integer(rules['max_age_seconds'], 1, 86400), 'invalid snapshot freshness policy')
    reviewed = rules['reviewed_instruments']
    require(isinstance(reviewed, dict), 'reviewed instruments must be an object')
    for key, item in reviewed.items():
        require(isinstance(key, str) and len(key.split('/')) == 3, 'review requires a full instrument key')
        venue, dex, coin = key.split('/')
        require(venue == 'hyperliquid' and native_key(dex, coin) == key, 'invalid reviewed identity')
        require(isinstance(item, dict) and set(item) == {'asset_class', 'market', 'underlying_id', 'source'},
                'review requires class, market, underlying and source')
        require(item['asset_class'] in ('equity', 'etf', 'index', 'commodity', 'crypto')
                and item['market'] in ('US', 'KR', 'continuous'), 'unsupported reviewed classification')
        require(all(isinstance(item[k], str) and item[k].strip() for k in ('underlying_id', 'source')),
                'review provenance is required')
    canonical(rules)
    return copy.deepcopy(rules)


def load_rules(path=None):
    return validate_rules(read_json(RULES_PATH if path is None else path))


def registry_entries(raw, limit):
    require(isinstance(raw, list) and raw and raw[0] is None, 'registry must retain null main index')
    result = []
    seen = set()
    for index, item in enumerate(raw):
        if item is None:
            if index == 0:
                result.append({'dex': 'main', 'dex_index': 0})
            continue
        require(isinstance(item, dict), 'registry entry must be object or null')
        name = item.get('name')
        require(isinstance(name, str) and name != 'main' and DEX_NAME.fullmatch(name), 'invalid registered DEX')
        require(name not in seen, f'duplicate registered DEX: {name}')
        seen.add(name)
        require(100000 + index * 10000 + 9999 <= 2**32 - 1, 'DEX asset ID exceeds protocol range')
        result.append({'dex': name, 'dex_index': index})
    require(len(result) <= limit, 'registry exceeds configured discovery request budget')
    return result


def _number(value, field, *, positive=False):
    require(type(value) in (str, int, float), f'{field} must be numeric')
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f'{field} has invalid numeric text') from error
    require(number.is_finite() and (not positive or number > 0), f'{field} must be finite/positive')


def _asset_id(dex, index, position):
    require(integer(index) and integer(position, 0, 9999), 'invalid native asset index')
    require((dex == 'main') == (index == 0), 'DEX index must match main/builder identity')
    result = position if dex == 'main' else 100000 + index * 10000 + position
    require(integer(result), 'asset ID overflow')
    return result


def _spec_digest(metadata, asset_id):
    return checksum({'metadata': metadata, 'asset_id': asset_id})


def parse_dex_payload(dex, index, raw):
    require(isinstance(raw, list) and len(raw) == 2 and isinstance(raw[0], dict)
            and isinstance(raw[1], list), f'{dex}: invalid metadata/context envelope')
    meta, contexts = raw
    assets = meta.get('universe')
    require(isinstance(assets, list) and len(assets) == len(contexts) and len(assets) <= 10000,
            f'{dex}: universe/context length mismatch or overflow')
    canonical(raw)
    if 'collateralToken' in meta:
        require(integer(meta['collateralToken']), f'{dex}: invalid collateral token')
    margin_tables = {}
    for pair in meta.get('marginTables', []):
        require(isinstance(pair, list) and len(pair) == 2 and integer(pair[0])
                and isinstance(pair[1], dict) and pair[0] not in margin_tables,
                f'{dex}: invalid/duplicate margin table')
        margin_tables[pair[0]] = pair[1]
    result = {}
    for position, (asset, context) in enumerate(zip(assets, contexts)):
        require(isinstance(asset, dict) and isinstance(context, dict), f'{dex}: invalid asset/context')
        coin = asset.get('name')
        key = native_key(dex, coin)
        require(key not in result, f'{dex}: duplicate native coin {coin}')
        decimals, leverage = asset.get('szDecimals'), asset.get('maxLeverage')
        require(integer(decimals, 0, 6) and integer(leverage, 1, 1000), f'{coin}: invalid precision/leverage')
        require(type(asset.get('isDelisted', False)) is bool, f'{coin}: invalid delisted flag')
        if 'onlyIsolated' in asset:
            require(type(asset['onlyIsolated']) is bool, f'{coin}: invalid isolated flag')
        if 'marginMode' in asset:
            require(isinstance(asset['marginMode'], str) and asset['marginMode'], f'{coin}: invalid margin mode')
        table_id = asset.get('marginTableId')
        if table_id is not None:
            require(integer(table_id), f'{coin}: invalid margin table ID')
            if table_id >= 50:
                require(table_id in margin_tables, f'{coin}: missing referenced margin table')
            else:
                require(table_id >= 1, f'{coin}: invalid implicit margin table ID')
        for field in ('markPx', 'oraclePx', 'midPx', 'funding', 'openInterest', 'dayNtlVlm'):
            if context.get(field) is not None:
                _number(context[field], f'{coin}/{field}', positive=not asset.get('isDelisted', False) and field in ('markPx', 'oraclePx', 'midPx'))
        metadata = {'sz_decimals': decimals, 'max_leverage': leverage,
                    'is_delisted': asset.get('isDelisted', False), 'asset_fields': copy.deepcopy(asset),
                    'collateral': {'state': 'reported', 'token_index': meta['collateralToken']}
                    if 'collateralToken' in meta else {'state': 'unreported'},
                    # HL defines IDs 1..49 as built-in single tiers, omitted from marginTables.
                    'margin_table': copy.deepcopy(margin_tables[table_id]) if table_id in margin_tables
                    else {'marginTiers': [{'lowerBound': '0.0', 'maxLeverage': table_id}]}
                    if table_id is not None else None,
                    'margin_table_source': 'reported' if table_id in margin_tables
                    else 'protocol_single_tier' if table_id is not None else 'unreported'}
        asset_id = _asset_id(dex, index, position)
        result[key] = {'key': key, 'venue': 'hyperliquid', 'dex': dex, 'native_coin': coin,
                       'dex_index': index, 'index_in_meta': position, 'asset_id': asset_id,
                       'metadata': metadata, 'spec_digest': _spec_digest(metadata, asset_id)}
    return result


def _classification(rules, key):
    item = rules['reviewed_instruments'].get(key)
    return {'state': 'reviewed', **copy.deepcopy(item)} if item else {'state': 'unreviewed'}


def _event_id(catalog_id, event):
    return checksum({'catalog_id': catalog_id, 'event': {k: v for k, v in event.items() if k != 'id'}})


def _event(catalog, kind, key, before, after, at):
    event = {'sequence': len(catalog['events']) + 1, 'kind': kind, 'key': key,
             'observed_utc': at, 'before': copy.deepcopy(before), 'after': copy.deepcopy(after)}
    event['id'] = _event_id(catalog['catalog_id'], event)
    catalog['events'].append(event)


def catalog_digest(catalog):
    return checksum({k: v for k, v in catalog.items() if k != 'digest'})


def validate_catalog(catalog):
    try:
        return _validate_catalog(catalog)
    except (KeyError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError(f'incomplete or malformed catalog structure: {error}') from error


def _validate_source(source):
    require(isinstance(source, str), 'invalid catalog source')
    parsed = urlparse(source)
    require(parsed.scheme == 'https' and parsed.hostname in ('api.hyperliquid.xyz', 'api.hyperliquid-testnet.xyz')
            and parsed.path == '/info' and not parsed.username and not parsed.password
            and not parsed.query and not parsed.fragment and parsed.port in (None, 443),
            'invalid catalog source')


def _validate_catalog(catalog):
    require(isinstance(catalog, dict) and type(catalog.get('schema')) is int
            and catalog['schema'] == 1 and catalog.get('venue') == 'hyperliquid', 'invalid catalog schema')
    require(catalog.get('digest') == catalog_digest(catalog), 'catalog digest mismatch')
    try:
        uuid.UUID(catalog['catalog_id'])
    except (KeyError, ValueError, TypeError, AttributeError) as error:
        raise ValueError('invalid catalog lineage identity') from error
    require(integer(catalog.get('revision'), 1), 'invalid catalog revision')
    at = utc(catalog.get('observed_utc'))
    policy = validate_rules(catalog.get('policy'))
    require(catalog.get('policy_digest') == checksum(policy), 'policy digest mismatch')
    _validate_source(catalog.get('source'))
    registry = catalog.get('registry')
    require(isinstance(registry, dict) and registry.get('status') in ('ok', 'error'), 'invalid registry status')
    entries = registry_entries(registry['raw'], policy['max_registered_dexes']) if registry.get('raw') else []
    require(registry.get('entries') == entries, 'registry identity mismatch')
    if registry['status'] == 'ok':
        require(entries and registry.get('last_success_utc') == catalog['observed_utc'], 'registry success is incomplete')
    if registry.get('last_success_utc') is not None:
        require(utc(registry['last_success_utc']) <= at, 'future registry timestamp')
    dexes = catalog.get('dexes')
    require(isinstance(dexes, dict), 'missing DEX outcomes')
    for dex, item in dexes.items():
        require(dex == 'main' or isinstance(dex, str) and DEX_NAME.fullmatch(dex), 'invalid DEX outcome key')
        require(isinstance(item, dict) and item.get('status') in ('ok', 'error', 'unobserved'), 'invalid DEX outcome')
        require(utc(item['observed_utc']) <= at, 'future DEX observation')
        if item.get('last_success_utc') is not None:
            require(utc(item['last_success_utc']) <= at, 'future DEX success')
    if registry['status'] == 'ok':
        registered = {entry['dex'] for entry in entries}
        for entry in entries:
            outcome = dexes[entry['dex']]
            require(integer(outcome.get('dex_index'))
                    and outcome['dex_index'] == entry['dex_index']
                    and outcome['observed_utc'] == catalog['observed_utc'],
                    'DEX outcome disagrees with current registry observation')
            if outcome['status'] == 'ok':
                require(outcome['last_success_utc'] == catalog['observed_utc'],
                        'successful DEX has no current success timestamp')
        require(all(item['status'] == 'unobserved' for dex, item in dexes.items()
                    if dex not in registered), 'unregistered DEX cannot be current')
    instruments = catalog.get('instruments')
    require(isinstance(instruments, dict), 'missing instrument map')
    for key, item in instruments.items():
        require(isinstance(item, dict) and native_key(item.get('dex'), item.get('native_coin')) == key
                and item.get('key') == key and item.get('venue') == 'hyperliquid', 'instrument identity mismatch')
        require(item['dex'] in dexes, 'instrument has no DEX outcome')
        require(integer(item.get('asset_id'))
                and item['asset_id'] == _asset_id(item['dex'], item['dex_index'], item['index_in_meta']),
                'instrument asset ID mismatch')
        require(integer(item.get('generation'), 1), 'invalid listing generation')
        require(utc(item['first_seen_utc']) <= utc(item['generation_first_seen_utc'])
                <= utc(item['last_seen_utc']) <= at, 'future or unordered instrument timestamps')
        metadata = item.get('metadata')
        require(isinstance(metadata, dict) and integer(metadata.get('sz_decimals'), 0, 6)
                and integer(metadata.get('max_leverage'), 1, 1000)
                and type(metadata.get('is_delisted')) is bool, 'invalid stored metadata')
        asset = metadata.get('asset_fields')
        require(isinstance(asset, dict) and asset.get('name') == item['native_coin']
                and type(asset.get('szDecimals')) is int
                and asset['szDecimals'] == metadata['sz_decimals']
                and type(asset.get('maxLeverage')) is int
                and asset['maxLeverage'] == metadata['max_leverage']
                and type(asset.get('isDelisted', False)) is bool
                and asset.get('isDelisted', False) == metadata['is_delisted'],
                'normalized metadata disagrees with source asset')
        collateral = metadata.get('collateral')
        require(isinstance(collateral, dict)
                and ((set(collateral) == {'state'} and collateral['state'] == 'unreported')
                     or (set(collateral) == {'state', 'token_index'} and collateral['state'] == 'reported'
                         and integer(collateral['token_index']))), 'invalid collateral metadata')
        require(metadata.get('margin_table') is None or isinstance(metadata['margin_table'], dict),
                'invalid stored margin table')
        table_id = asset.get('marginTableId')
        table_source = metadata.get('margin_table_source')
        if table_source == 'protocol_single_tier':
            require(integer(table_id, 1, 49) and metadata['margin_table'] == {
                'marginTiers': [{'lowerBound': '0.0', 'maxLeverage': table_id}]},
                'invalid protocol-derived margin table')
        elif table_source == 'reported':
            require(integer(table_id, 1) and isinstance(metadata['margin_table'], dict),
                    'reported margin table is incomplete')
        else:
            require(table_source == 'unreported' and table_id is None and metadata['margin_table'] is None,
                    'margin table provenance is missing')
        require(item.get('spec_digest') == _spec_digest(metadata, item['asset_id']), 'stored specification mismatch')
        outcome = dexes[item['dex']]
        if outcome['status'] == 'ok' and item.get('state') == 'active':
            require(item['dex_index'] == outcome['dex_index']
                    and item['last_seen_utc'] == catalog['observed_utc'],
                    'active record is not from current DEX metadata')
        require(item.get('state') in ('active', 'delisted', 'unobserved'), 'invalid listing state')
        if item['state'] != 'unobserved':
            require((item['state'] == 'delisted') == metadata['is_delisted'], 'listing state contradicts source')
        require(item.get('classification') == _classification(policy, key), 'classification lacks policy provenance')
        require(item.get('selection_enabled') is False and item.get('execution_enabled') is False,
                'M1 catalog must never enable trading or selection')
    events = catalog.get('events')
    require(isinstance(events, list), 'missing catalog event history')
    event_time = None
    for index, event in enumerate(events, 1):
        require(isinstance(event, dict) and set(event) == {'sequence', 'kind', 'key', 'observed_utc', 'before', 'after', 'id'},
                'invalid event fields')
        require(isinstance(event['after'], dict) and event['after'].get('key') == event['key']
                and ((event['kind'] == 'discovered' and event['before'] is None)
                     or (event['kind'] != 'discovered' and isinstance(event['before'], dict)
                         and event['before'].get('key') == event['key'])), 'invalid event identity/history')
        timestamp = utc(event['observed_utc'])
        require(event_time is None or timestamp >= event_time, 'event time moved backwards')
        event_time = timestamp
        require(isinstance(event, dict) and event.get('sequence') == index
                and type(event.get('sequence')) is int and event.get('kind') in EVENT_KINDS
                and event.get('key') in instruments and utc(event.get('observed_utc')) <= at
                and event.get('id') == _event_id(catalog['catalog_id'], event), 'invalid catalog event')
    require(catalog.get('priority_coverage') == _coverage(catalog), 'priority coverage mismatch')
    canonical(catalog)
    return catalog


def _coverage(catalog):
    registered = {entry['dex'] for entry in catalog['registry']['entries']}
    return {dex: ('unknown' if catalog['registry']['status'] != 'ok'
                  else catalog['dexes'][dex]['status'] if dex in registered else 'not_registered')
            for dex in catalog['policy']['priority_dexes']}


def discover_catalog(client, *, previous=None, observed_utc=None, rules=None):
    """Read public metadata only; partial failures preserve last confirmed instrument facts."""
    at = now_utc() if observed_utc is None else observed_utc
    utc(at)
    policy = load_rules() if rules is None else validate_rules(rules)
    if previous is not None:
        validate_catalog(previous)
        require(utc(at) >= utc(previous['observed_utc']), 'observation time moved backwards')
        catalog = copy.deepcopy(previous)
    else:
        catalog = {'schema': 1, 'venue': 'hyperliquid', 'catalog_id': str(uuid.uuid4()), 'revision': 0,
                   'registry': {'status': 'error', 'raw': [], 'entries': [], 'last_success_utc': None},
                   'dexes': {}, 'instruments': {}, 'events': []}
    source = client.base_url + '/info'
    _validate_source(source)
    require(previous is None or source == previous['source'], 'catalog source/network cannot change')
    catalog.update(revision=catalog['revision'] + 1, observed_utc=at,
                   source=source, policy=policy, policy_digest=checksum(policy))
    # Policy reviews change classification only; admission flags remain false.
    for key, item in catalog['instruments'].items():
        classified = _classification(policy, key)
        if item['classification'] != classified:
            before = copy.deepcopy(item)
            item['classification'] = classified
            _event(catalog, 'classification_changed', key, before, item, at)
    try:
        raw_registry = client.get_perp_dexs()
        entries = registry_entries(raw_registry, policy['max_registered_dexes'])
        outcomes = {}
        priority = {dex: index for index, dex in enumerate(policy['priority_dexes'])}
        # Request priority never changes the original registry index used for asset IDs.
        ordered = sorted(entries, key=lambda entry: (
            -1 if entry['dex'] == 'main' else priority.get(entry['dex'], len(priority)),
            entry['dex_index']))
        for entry in ordered:
            dex = entry['dex']
            time.sleep(policy['request_gap_seconds'])
            try:
                raw = client.get_meta_context_snapshot(None if dex == 'main' else dex)
                outcomes[dex] = {'status': 'ok', 'records': parse_dex_payload(dex, entry['dex_index'], raw)}
            except Exception as error:
                outcomes[dex] = {'status': 'error', 'error': f'{type(error).__name__}: {error}'[:1000]}
        time.sleep(policy['request_gap_seconds'])
        require(registry_entries(client.get_perp_dexs(), policy['max_registered_dexes']) == entries,
                'registry indices changed during discovery')
    except Exception as error:
        catalog['registry'].update(status='error', error=f'{type(error).__name__}: {error}'[:1000])
        for item in catalog['dexes'].values():
            item.update(status='error', observed_utc=at, error='registry query failed or changed')
        catalog['priority_coverage'] = _coverage(catalog)
        catalog['digest'] = catalog_digest(catalog)
        return validate_catalog(catalog)
    catalog['registry'] = {'status': 'ok', 'raw': copy.deepcopy(raw_registry), 'entries': entries,
                           'last_success_utc': at}
    registered = {entry['dex'] for entry in entries}
    for dex in set(catalog['dexes']) - registered:
        catalog['dexes'][dex].update(status='unobserved', observed_utc=at)
    for entry in entries:
        dex, outcome = entry['dex'], outcomes[entry['dex']]
        prior = catalog['dexes'].get(dex, {})
        catalog['dexes'][dex] = {'status': outcome['status'], 'dex_index': entry['dex_index'],
                                'observed_utc': at, 'last_success_utc': at if outcome['status'] == 'ok'
                                else prior.get('last_success_utc')}
        if outcome['status'] != 'ok':
            catalog['dexes'][dex]['error'] = outcome['error']
            continue
        for key, fresh in outcome['records'].items():
            old = catalog['instruments'].get(key)
            state = 'delisted' if fresh['metadata']['is_delisted'] else 'active'
            generation = old['generation'] if old else 1
            kind = None
            if old is None:
                kind = 'discovered'
            elif state == 'active' and old['state'] in ('delisted', 'unobserved'):
                generation += 1
                kind = 'relisted' if old['state'] == 'delisted' else 'reappeared'
            elif state == 'delisted' and old['state'] != 'delisted':
                kind = 'delisted'
            elif fresh['spec_digest'] != old['spec_digest']:
                kind = 'rules_changed'
            record = {**fresh, 'state': state, 'generation': generation,
                      'first_seen_utc': old['first_seen_utc'] if old else at,
                      'generation_first_seen_utc': at if old is None or generation != old['generation']
                      else old['generation_first_seen_utc'], 'last_seen_utc': at,
                      'classification': _classification(policy, key),
                      'selection_enabled': False, 'execution_enabled': False}
            catalog['instruments'][key] = record
            if kind:
                _event(catalog, kind, key, old, record, at)
    for key, item in catalog['instruments'].items():
        dex = item['dex']
        absent = dex not in registered or (outcomes[dex]['status'] == 'ok' and key not in outcomes[dex]['records'])
        if absent and item['state'] != 'unobserved':
            before = copy.deepcopy(item)
            item['state'] = 'unobserved'
            _event(catalog, 'unobserved', key, before, item, at)
    catalog['priority_coverage'] = _coverage(catalog)
    catalog['digest'] = catalog_digest(catalog)
    return validate_catalog(catalog)


def read_catalog(path):
    return validate_catalog(read_json(path))


def resolve_instrument(catalog, dex, native_coin, *, as_of=None):
    validate_catalog(catalog)
    key = native_key(dex, native_coin)
    require(key in catalog['instruments'], f'instrument not discovered: {key}')
    age = (utc(now_utc() if as_of is None else as_of) - utc(catalog['observed_utc'])).total_seconds()
    item = catalog['instruments'][key]
    require(0 <= age <= catalog['policy']['max_age_seconds']
            and catalog['registry']['status'] == 'ok' and catalog['dexes'][dex]['status'] == 'ok'
            and item['state'] == 'active' and item['last_seen_utc'] == catalog['observed_utc'],
            f'instrument metadata is stale, failed or not current: {key}')
    return copy.deepcopy(item)


def diff_catalogs(previous, current):
    validate_catalog(previous)
    validate_catalog(current)
    require(previous['catalog_id'] == current['catalog_id'], 'cannot compare independent catalog lineages')
    require(previous['revision'] <= current['revision'], 'catalog revision moved backwards')
    require(current['events'][:len(previous['events'])] == previous['events'], 'catalog history is not an append-only continuation')
    return copy.deepcopy(current['events'][len(previous['events']):])


def _output_path(path):
    path = Path(path).absolute()
    require(path.suffix == '.json' and path.name != 'hl_meta.json', 'use a separate catalog .json; legacy hl_meta is forbidden')
    for parent in (path, *path.parents):
        require(not parent.is_symlink(), f'catalog path contains symlink: {parent}')
    return path


def refresh_catalog(client, output, *, observed_utc=None, rules=None):
    """Single writer + atomic publication; return the persisted snapshot."""
    return _refresh_with_diff(client, output, observed_utc=observed_utc, rules=rules)[0]


def _refresh_with_diff(client, output, *, observed_utc=None, rules=None):
    """Compute this writer's delta under the same lock, not from a racy outside read."""
    output = _output_path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    lock_path = output.with_name(output.name + '.lock')
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = read_catalog(output) if output.exists() else None
        catalog = discover_catalog(client, previous=previous, observed_utc=observed_utc, rules=rules)
        changes = diff_catalogs(previous, catalog) if previous is not None else copy.deepcopy(catalog['events'])
        payload = (canonical(catalog) + '\n').encode()
        temporary = None
        try:
            fd, temporary = tempfile.mkstemp(prefix='.' + output.name + '-', suffix='.tmp', dir=output.parent)
            with os.fdopen(fd, 'wb') as file:
                file.write(payload)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, output)
            descriptor = os.open(output.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            if temporary is not None and os.path.exists(temporary):
                os.unlink(temporary)
        return catalog, changes


def catalog_summary(catalog, as_of=None):
    validate_catalog(catalog)
    age = (utc(now_utc() if as_of is None else as_of) - utc(catalog['observed_utc'])).total_seconds()
    healthy = (0 <= age <= catalog['policy']['max_age_seconds']
               and catalog['registry']['status'] == 'ok'
               and all(item['status'] == 'ok' for item in catalog['dexes'].values()))
    by_dex = {}
    for dex, outcome in sorted(catalog['dexes'].items()):
        rows = [item for item in catalog['instruments'].values() if item['dex'] == dex]
        by_dex[dex] = {'status': outcome['status'], 'instruments': len(rows),
                       'active': sum(item['state'] == 'active' for item in rows),
                       'delisted': sum(item['state'] == 'delisted' for item in rows),
                       'unobserved': sum(item['state'] == 'unobserved' for item in rows),
                       'last_success_utc': outcome.get('last_success_utc')}
        if outcome.get('error'):
            by_dex[dex]['error'] = outcome['error']
    return {'catalog_id': catalog['catalog_id'], 'revision': catalog['revision'],
            'observed_utc': catalog['observed_utc'], 'age_seconds': age,
            'registry_status': catalog['registry']['status'], 'healthy': healthy, 'by_dex': by_dex,
            'instruments': len(catalog['instruments']), 'events': len(catalog['events']),
            'priority_coverage': catalog['priority_coverage'], 'selection_enabled': False, 'execution_enabled': False}


def run_cli(argv, client_factory):
    parser = argparse.ArgumentParser(description='Discovery-only public instrument catalog; never updates hl_meta or a pool.')
    commands = parser.add_subparsers(dest='command', required=True)
    discover = commands.add_parser('catalog-discover')
    discover.add_argument('--output', required=True)
    discover.add_argument('--rules')
    discover.add_argument('--at')
    discover.add_argument('--timeout', type=float, default=5)
    check = commands.add_parser('catalog-check')
    check.add_argument('--catalog', required=True)
    check.add_argument('--at')
    diff = commands.add_parser('catalog-diff')
    diff.add_argument('--previous', required=True)
    diff.add_argument('--current', required=True)
    args = parser.parse_args(argv)
    if args.command == 'catalog-diff':
        print(json.dumps(diff_catalogs(read_catalog(args.previous), read_catalog(args.current)), ensure_ascii=False))
        return 0
    if args.command == 'catalog-check':
        summary = catalog_summary(read_catalog(args.catalog), args.at)
    else:
        require(0 < args.timeout <= 30, 'catalog timeout must be in (0,30]')
        policy = load_rules(args.rules)
        catalog, changes = _refresh_with_diff(client_factory(timeout_s=args.timeout, max_retries=1),
                                             args.output, observed_utc=args.at, rules=policy)
        summary = catalog_summary(catalog, args.at)
        summary['changes_this_run'] = len(changes)
        summary['initial_inventory'] = bool(changes) and len(changes) == len(catalog['events'])
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary['healthy'] else 1
