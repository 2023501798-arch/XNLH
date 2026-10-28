"""The real native readers consume one static identity source."""
import hashlib
import importlib.util
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

import pytest
from quant.hl.symbols import SymbolResolver, KNOWN_CROSS_ALIASES

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / 'contracts/asset-identity.rules.json'
CASES = json.loads((ROOT / 'contracts/asset-identity.cases.json').read_text())['normalization']


@pytest.mark.parametrize('case', CASES, ids=lambda c: repr(c['input']))
def test_actual_python_reader(case, tmp_path):
    resolver = SymbolResolver(meta_path=str(tmp_path / 'absent-meta.json'))
    assert resolver.from_hl_symbol(case['input']) == case['canonical']


def test_native_generated_tables_match_single_source():
    result = subprocess.run([sys.executable, '-B', str(ROOT / 'quant/scripts/generate_asset_identity.py'), '--check'],
                            cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    digest = hashlib.sha256(RULES.read_bytes()).hexdigest()
    for relative in ('quant-go/pkg/hyperliquid/asset_identity_generated.go',
                     'quant-rs/crates/hl-client/src/asset_identity_generated.rs'):
        assert digest in (ROOT / relative).read_text()


def test_alias_compatibility_and_release_payload():
    assert KNOWN_CROSS_ALIASES == {
        'SAMSUNG': 'XYZ-SMSN', 'SAMSUNGUSDT': 'XYZ-SMSN',
        'SMSN': 'XYZ-SMSN', 'SMSNUSDT': 'XYZ-SMSN',
        'SKHYNIX': 'XYZ-SKHX', 'SKHYNIXUSDT': 'XYZ-SKHX', 'SKHX': 'XYZ-SKHX',
    }
    manifest = json.loads((ROOT / 'contracts/manifest.json').read_text())
    entry = manifest['contracts']['asset-identity']
    entries = runpy.run_path(str(ROOT / 'quant/scripts/deploy.py'))['FILES']
    for relative in entry['files'].values():
        assert (ROOT / relative).is_file()
        assert entries.count((relative, 'contracts/')) == 1
    for relative in [entry['generator'], *entry['generated'], *entry['tests']]:
        assert (ROOT / relative).is_file()
    assert set(entry['readers']) == {'python', 'rust', 'go'}


@pytest.mark.parametrize('kind', ['missing', 'invalid_json', 'duplicate_keys', 'wrong_schema', 'bad_alias_target', 'bad_main_routes', 'duplicate_native'])
def test_private_python_payload_cannot_silently_fall_back(tmp_path, kind):
    source = tmp_path / 'quant/hl/symbols.py'
    source.parent.mkdir(parents=True)
    shutil.copy2(ROOT / 'quant/hl/symbols.py', source)
    rules = tmp_path / 'contracts/asset-identity.rules.json'
    rules.parent.mkdir()
    if kind == 'invalid_json':
        rules.write_text('not json')
    elif kind == 'duplicate_keys':
        rules.write_text('{"schema":1,"schema":1}')
    elif kind == 'wrong_schema':
        data = json.loads(RULES.read_text())
        data['schema'] = True
        rules.write_text(json.dumps(data))
    elif kind in ('bad_alias_target', 'bad_main_routes', 'duplicate_native'):
        data = json.loads(RULES.read_text())
        if kind == 'bad_alias_target':
            data['alias_groups'][0]['canonical'] = True
        elif kind == 'bad_main_routes':
            data['main_route_symbols'] = [False]
        else:
            data['alias_groups'][1]['native'] = data['alias_groups'][0]['native']
        rules.write_text(json.dumps(data))
    spec = importlib.util.spec_from_file_location('isolated_symbols', source)
    module = importlib.util.module_from_spec(spec)
    with pytest.raises((ValueError, FileNotFoundError)):
        spec.loader.exec_module(module)


@pytest.mark.parametrize('kind', ['duplicate_alias', 'ambiguous_native', 'wrong_dex', 'bad_schema'])
def test_generator_rejects_ambiguous_identity_rules(kind):
    generator = runpy.run_path(str(ROOT / 'quant/scripts/generate_asset_identity.py'))
    rules = json.loads(RULES.read_bytes())
    if kind == 'duplicate_alias':
        rules['alias_groups'][1]['aliases'].append('SMSN')
    elif kind == 'ambiguous_native':
        rules['alias_groups'][1]['native'] = 'SMSN'
        rules['alias_groups'][1]['aliases'].append('SMSN')
    elif kind == 'wrong_dex':
        rules['alias_groups'][0]['dex'] = 'para'
    else:
        rules['schema'] = True
    with pytest.raises(ValueError):
        generator['validate_rules'](json.dumps(rules).encode())
