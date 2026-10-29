"""Shared profiles: real consumers retain frozen values and reject ambiguous input."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / 'contracts/strategy-profiles.rules.json'
REAL_HASH = 'bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85'
RESEARCH_HASH = 'mb1h_h3_w38_b55_sl3_ts15_tp8_2x_rb1_sw0_84510e020169'
EXPECTED_RESEARCH = dict(
    fixed_sl=0.03, trailing_sl=0.015, be_threshold=0.015, be_buffer=0.002,
    take_profit=0.08, pos_size=1.0, leverage=2.0, fee_taker=0.0005,
    fee_maker=0.0002, slippage=0.0003, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold=3, bar_hours=1.0,
    bars_per_year=8760, reentry_block=True,
)


def test_profiles_keep_frozen_values_hashes_and_isolation():
    from quant.backtest import presets
    assert presets.BREAKOUT_V20 == EXPECTED_RESEARCH
    assert presets.PARAM_HASH == RESEARCH_HASH
    assert presets.REAL_PARAM_HASH == REAL_HASH == presets.EXPECTED_REAL_PARAM_HASH
    get = presets.get_profile
    research = get('research_default')
    selection = get('selection_hl')
    assert research['engine'] == EXPECTED_RESEARCH
    assert selection['engine'] == dict(EXPECTED_RESEARCH, fee_taker=.000086,
                                      fee_maker=.000029, slippage=.0002)
    research['engine']['fixed_sl'] = 99
    selection['signal']['enable_sweep'] = True
    assert get('research_default')['engine']['fixed_sl'] == .03
    assert get('selection_hl')['signal']['enable_sweep'] is False
    with pytest.raises(ValueError):
        get('unrecognized_profile')


def test_actual_selection_constructor_gets_effective_profile(monkeypatch):
    import pandas as pd
    from quant.universe import rolling_engine
    import quant.backtest.engine as module
    captured = {}
    class Captured(Exception):
        pass
    class Engine:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            raise Captured()
    monkeypatch.setattr(module, 'SLTPEngine', Engine)
    with pytest.raises(Captured):
        rolling_engine._run_backtest(pd.DataFrame({'signal': [1] * 12}))
    assert captured == dict(EXPECTED_RESEARCH, fee_taker=.000086,
                            fee_maker=.000029, slippage=.0002)


def test_generator_checks_native_outputs_without_writes():
    assert RULES.is_file()
    paths = ['quant/backtest/strategy_profiles_generated.py',
             'quant-rs/bins/xnlh-real/src/strategy_profiles_generated.rs',
             'quant-go/pkg/serve/strategy_profiles_generated.go']
    before = {p: (ROOT / p).read_bytes() for p in paths}
    result = subprocess.run([sys.executable, '-B',
        str(ROOT / 'quant/scripts/generate_strategy_profiles.py'), '--check'],
        cwd=ROOT, capture_output=True, text=True, timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    digest = hashlib.sha256(RULES.read_bytes()).hexdigest()
    for p in paths:
        assert (ROOT / p).read_bytes() == before[p]
        assert digest in before[p].decode()


@pytest.mark.parametrize('case', [
    'nan', 'boolean_number', 'negative_fee', 'bad_count', 'unknown_profile',
    'mixed_profile', 'cycle', 'unknown_field', 'clock_change',
])
def test_bad_rules_cannot_generate_a_valid_profile(case):
    generator = runpy.run_path(str(ROOT / 'quant/scripts/generate_strategy_profiles.py'))
    rules = json.loads(RULES.read_bytes())
    if case == 'nan':
        rules['costs']['hyperliquid']['fee_taker'] = float('nan')
    elif case == 'boolean_number':
        rules['allocation']['leverage'] = True
    elif case == 'negative_fee':
        rules['costs']['research']['fee_taker'] = -.5
    elif case == 'bad_count':
        rules['allocation']['max_positions'] = 5.5
    elif case == 'unknown_profile':
        rules['profiles']['unrecognized'] = rules['profiles']['live_hl']
    elif case == 'mixed_profile':
        rules['profiles']['live_hl']['costs'] = 'research'
    elif case == 'cycle':
        rules['profiles']['research_default']['extends'] = 'selection_hl'
    elif case == 'unknown_field':
        rules['allocation']['secret'] = 'not-permitted'
    else:
        rules['model']['clock_policy'] = 'new_york'
    with pytest.raises(ValueError):
        generator['validate_rules'](rules)


def test_generator_rejects_duplicate_json_keys():
    generator = runpy.run_path(str(ROOT / 'quant/scripts/generate_strategy_profiles.py'))
    with pytest.raises(ValueError):
        generator['load_rules'](b'{"schema":1,"schema":1}')


def test_private_generated_import_needs_no_runtime_io(tmp_path):
    target = tmp_path / 'backtest'
    target.mkdir()
    for name in ['__init__.py', 'presets.py', 'strategy_profiles_generated.py']:
        (target / name).write_bytes((ROOT / 'quant/backtest' / name).read_bytes())
    child = """
import sys,sqlite3,socket,os
sys.path.insert(0,sys.argv[1])
def blocked(*a,**k):raise AssertionError('unexpected runtime IO')
sqlite3.connect=blocked
socket.socket.connect=blocked
os.makedirs=blocked
from backtest.presets import get_profile,REAL_PARAM_HASH
assert get_profile('live_hl')['leverage']==2.0
assert REAL_PARAM_HASH=='bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85'
"""
    result = subprocess.run([sys.executable, '-B', '-', str(tmp_path)],
        input=child, cwd=tmp_path, text=True, capture_output=True, timeout=20,
        env={'PATH': os.environ['PATH'], 'PYTHONDONTWRITEBYTECODE': '1'})
    assert result.returncode == 0, result.stdout + result.stderr


def test_python_release_includes_profile_data_and_generated_module():
    entries = runpy.run_path(str(ROOT / 'quant/scripts/deploy.py'))['FILES']
    for item in [('contracts/strategy-profiles.rules.json', 'contracts/'),
                 ('contracts/strategy-profiles.cases.json', 'contracts/'),
                 ('quant/backtest/strategy_profiles_generated.py', 'quant/backtest/')]:
        assert entries.count(item) == 1


def test_declared_api_is_copied_and_never_claims_running_state():
    from quant.backtest.strategy_profiles_generated import get_engine_config
    a = get_engine_config()
    assert a['schema_version'] == 1 and a['configuration_source'] == 'repository_profile'
    assert a['definition']['profile_id'] == 'live_hl'
    assert a['definition']['production_param_hash'] == REAL_HASH
    assert a['runtime'] == dict(status='unverified', asof=None, process_build_id=None)
    assert a['runtime_verified'] is False
    a['risk_params']['fixed_sl'] = 99
    assert get_engine_config()['risk_params']['fixed_sl'] == .03


@pytest.mark.parametrize('relative', ['quant/dashboard/static/js/panel.js',
                                     'quant-go/pkg/serve/assets/static/js/panel.js'])
def test_actual_shared_js_obeys_profile_source_contract(relative):
    from quant.backtest.strategy_profiles_generated import get_engine_config
    helper = runpy.run_path(str(ROOT / 'quant/tests/test_go_config_evidence_regressions.py'))
    node = helper['_get_node_runtime']()
    assert node, 'Node runtime required to execute the actual consumer'
    cases = json.loads((ROOT / 'contracts/strategy-profiles.cases.json').read_bytes())['configuration']
    payloads = {}
    for case in cases:
        payload = get_engine_config()
        for mutation in case['mutations']:
            target = payload
            for key in mutation['path'][:-1]:
                target = target[key]
            key = mutation['path'][-1]
            if mutation.get('remove'):
                target.pop(key)
            else:
                target[key] = mutation['value']
        payloads[case['name']] = payload
    scenario = """
  if (scenario === 'u3_profile_cases') {
    const output = {};
    for (const [name,payload] of Object.entries(PAYLOADS)) {
      const ctx = await createDOMContext(async () => ({ok:true,json:async () => payload}));
      const parsed = ctx.evalInContext('parseTrustedConfig(DATA.config)');
      output[name] = parsed ? {
        source:parsed.configuration_source, runtime_verified:parsed.runtime_verified
      } : null;
    }
    console.log(JSON.stringify(output));
    return;
  }
"""
    script = helper['NODE_HARNESS_JS'].replace(
        'async function runScenario() {',
        'const PAYLOADS = ' + json.dumps(payloads) + ';\nasync function runScenario() {\n' + scenario, 1)
    path = str(ROOT / relative)
    if node.endswith('.exe'):
        path = subprocess.check_output(['wslpath', '-w', path], text=True).strip()
    p = subprocess.run([node, '-', path, 'u3_profile_cases'], input=script,
                       capture_output=True, text=True, timeout=40)
    assert p.returncode == 0, p.stderr
    outputs = json.loads(p.stdout)
    for case in cases:
        actual = outputs[case['name']]
        if case['expected'] is None:
            assert actual is None, (case['name'], actual)
        else:
            assert actual == dict(source=case['expected'], runtime_verified=False), (case['name'], actual)


@pytest.mark.parametrize('target', [
    'quant/backtest/strategy_profiles_generated.py',
    'quant-rs/bins/xnlh-real/src/strategy_profiles_generated.rs',
    'quant-go/pkg/serve/strategy_profiles_generated.go',
])
def test_check_detects_private_generated_drift_without_overwriting(tmp_path, target):
    module_path = ROOT / 'quant/scripts/generate_strategy_profiles.py'
    spec = importlib.util.spec_from_file_location('private_profile_generator', module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    outputs = module.render_outputs(RULES.read_bytes())
    for relative, content in outputs.items():
        p = tmp_path / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    rules_path = tmp_path / 'contracts/strategy-profiles.rules.json'
    rules_path.parent.mkdir(exist_ok=True)
    rules_path.write_bytes(RULES.read_bytes())
    (tmp_path / target).write_text('tampered generated file')
    before = {str(p): p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    module.ROOT = tmp_path
    module.RULES = rules_path
    original = sys.argv[:]
    try:
        sys.argv = ['generate_strategy_profiles.py', '--check']
        with pytest.raises(SystemExit, match='generated drift'):
            module.main()
    finally:
        sys.argv = original
    assert before == {str(p): p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}


def test_generation_never_updates_independent_c09_approval(tmp_path):
    generator = runpy.run_path(str(ROOT / 'quant/scripts/generate_strategy_profiles.py'))
    rules = json.loads(RULES.read_bytes())
    rules['exit']['fixed_sl'] = .031
    outputs = generator['render_outputs'](json.dumps(rules).encode())
    assert set(outputs) == {
        'quant/backtest/strategy_profiles_generated.py',
        'quant-rs/bins/xnlh-real/src/strategy_profiles_generated.rs',
        'quant-go/pkg/serve/strategy_profiles_generated.go',
    }
    target = tmp_path / 'backtest'
    target.mkdir()
    for name in ['__init__.py', 'presets.py']:
        (target / name).write_bytes((ROOT / 'quant/backtest' / name).read_bytes())
    (target / 'strategy_profiles_generated.py').write_text(
        outputs['quant/backtest/strategy_profiles_generated.py'])
    child = """
import sys
sys.path.insert(0,sys.argv[1])
from backtest.presets import REAL_PARAM_HASH,EXPECTED_REAL_PARAM_HASH,assert_real_params_hash
assert EXPECTED_REAL_PARAM_HASH=='bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85'
assert REAL_PARAM_HASH!=EXPECTED_REAL_PARAM_HASH
try: assert_real_params_hash()
except ValueError: pass
else: raise AssertionError('changed generated values silently approved')
"""
    p = subprocess.run([sys.executable, '-B', '-', str(tmp_path)], input=child,
                       cwd=tmp_path, capture_output=True, text=True, timeout=20,
                       env={'PATH': os.environ['PATH'], 'PYTHONDONTWRITEBYTECODE': '1'})
    assert p.returncode == 0, p.stdout + p.stderr
