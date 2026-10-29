"""Generate native static profiles from one reviewed contract, without runtime IO."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import pprint
import subprocess

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / 'contracts/strategy-profiles.rules.json'
OUTPUTS = (
    'quant/backtest/strategy_profiles_generated.py',
    'quant-rs/bins/xnlh-real/src/strategy_profiles_generated.rs',
    'quant-go/pkg/serve/strategy_profiles_generated.go',
)


def keys(obj, expected, path):
    if type(obj) is not dict or set(obj) != set(expected.split()):
        raise ValueError(f'{path}: expected fields {expected}')


def number(value, path, *, integer=False, low=0, high=None, zero=False):
    if type(value) not in (int, float) or (type(value) is int and abs(value) > 2**53) or not math.isfinite(value):
        raise ValueError(f'{path}: finite numeric value required')
    if integer and (type(value) is not int or value > 2**31 - 1):
        raise ValueError(f'{path}: integer required')
    if value < low or (value == low and not zero) or (high is not None and value >= high):
        raise ValueError(f'{path}: numeric value outside permitted range')


def validate_rules(r):
    keys(r, 'schema model signal exit allocation breaker costs research_engine profiles sl_slippage_rate engine_config_schema', 'rules')
    if type(r['schema']) is not int or r['schema'] != 1:
        raise ValueError('rules.schema: unsupported schema')
    if type(r['engine_config_schema']) is not int or r['engine_config_schema'] != 1:
        raise ValueError('engine_config_schema: unsupported schema')
    keys(r['model'], 'id display version preset_version clock_policy', 'model')
    for key, value in r['model'].items():
        if type(value) is not str or not value.strip() or any(ord(c) < 32 for c in value):
            raise ValueError(f'model.{key}: nonempty text required')
    if r['model']['clock_policy'] != 'fixed_utc':
        raise ValueError('model.clock_policy: changing strategy timing requires separate approval')
    keys(r['signal'], 'hold_hours wick_threshold body_threshold enable_sweep', 'signal')
    number(r['signal']['hold_hours'], 'signal.hold_hours', integer=True)
    for k in ('wick_threshold', 'body_threshold'):
        number(r['signal'][k], 'signal.' + k, high=1)
    if type(r['signal']['enable_sweep']) is not bool:
        raise ValueError('signal.enable_sweep: boolean required')
    keys(r['exit'], 'fixed_sl trailing_sl be_threshold be_buffer take_profit max_hold_hours', 'exit')
    for k, v in r['exit'].items():
        number(v, 'exit.' + k, integer=k == 'max_hold_hours',
               high=None if k == 'max_hold_hours' else 1)
    if r['exit']['max_hold_hours'] != r['signal']['hold_hours']:
        raise ValueError('hold_hours: signal and exit differ')
    keys(r['allocation'], 'leverage weight_per_asset max_positions', 'allocation')
    for k, v in r['allocation'].items():
        number(v, 'allocation.' + k, integer=k == 'max_positions')
    if not math.isclose(r['allocation']['weight_per_asset'] * r['allocation']['max_positions'], 1, abs_tol=1e-12):
        raise ValueError('allocation: fixed weights must sum to one')
    keys(r['breaker'], 'max_drawdown_limit daily_loss_limit consecutive_loss_limit cooldown_hours', 'breaker')
    for k, v in r['breaker'].items():
        number(v, 'breaker.' + k, integer=k in ('consecutive_loss_limit', 'cooldown_hours'),
               high=1 if k.endswith('_limit') and k != 'consecutive_loss_limit' else None)
    keys(r['costs'], 'research hyperliquid', 'costs')
    for name, cost in r['costs'].items():
        keys(cost, 'fee_taker fee_maker slippage', 'costs.' + name)
        for k, v in cost.items():
            number(v, f'costs.{name}.{k}', high=1, zero=True)
    keys(r['research_engine'], 'pos_size stop_slippage_mult funding_rate_per_8h bar_hours bars_per_year reentry_block', 'research_engine')
    for k, v in r['research_engine'].items():
        if k == 'reentry_block':
            if type(v) is not bool:
                raise ValueError('research_engine.reentry_block: boolean required')
        else:
            number(v, 'research_engine.' + k, integer=k == 'bars_per_year',
                   high=1 if k == 'funding_rate_per_8h' else None, zero=k == 'funding_rate_per_8h')
    expected = {
        'live_hl': {'purpose': 'production', 'costs': 'hyperliquid'},
        'research_default': {'purpose': 'research', 'costs': 'research'},
        'selection_hl': {'purpose': 'selection', 'costs': 'hyperliquid', 'extends': 'research_default'},
    }
    if r['profiles'] != expected:
        raise ValueError('profiles: unknown identity, mixed costs or unsupported inheritance')
    number(r['sl_slippage_rate'], 'sl_slippage_rate', high=1)
    return r


def load_rules(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'duplicate JSON key: {key}')
            result[key] = value
        return result
    def reject(value):
        raise ValueError(f'non-finite JSON number: {value}')
    return validate_rules(json.loads(raw, object_pairs_hook=unique, parse_constant=reject))


def profiles(r):
    e, a = r['exit'], r['allocation']
    research = {
        'fixed_sl': e['fixed_sl'], 'trailing_sl': e['trailing_sl'],
        'be_threshold': e['be_threshold'], 'be_buffer': e['be_buffer'],
        'take_profit': e['take_profit'], 'pos_size': r['research_engine']['pos_size'],
        'leverage': a['leverage'], **r['costs']['research'],
        'stop_slippage_mult': r['research_engine']['stop_slippage_mult'],
        'funding_rate_per_8h': r['research_engine']['funding_rate_per_8h'],
        'max_hold': e['max_hold_hours'], 'bar_hours': r['research_engine']['bar_hours'],
        'bars_per_year': r['research_engine']['bars_per_year'],
        'reentry_block': r['research_engine']['reentry_block'],
    }
    common = {'model_id': r['model']['id'], 'model_version': r['model']['version'],
              'clock_policy': r['model']['clock_policy'], 'signal': r['signal']}
    live = {**common, **e, **a, **r['breaker'], **r['signal'],
            'fee_taker': r['costs']['hyperliquid']['fee_taker'],
            'fee_maker': r['costs']['hyperliquid']['fee_maker'],
            'sl_slippage_rate': r['sl_slippage_rate']}
    return copy.deepcopy({
        'live_hl': live,
        'research_default': {**common, 'engine': research},
        'selection_hl': {**common, 'engine': {**research, **r['costs']['hyperliquid']}},
    })


def production_signature(p):
    text = (
        f"lev={p['leverage']:.2f};w={p['weight_per_asset']:.2f};max_p={p['max_positions']};"
        f"sl={p['fixed_sl']:.4f};be_th={p['be_threshold']:.4f};be_buf={p['be_buffer']:.4f};"
        f"trail={p['trailing_sl']:.4f};tp={p['take_profit']:.4f};hold={p['max_hold_hours']};"
        f"sweep={str(p['enable_sweep']).lower()};fee={p['fee_taker']:.6f};"
        f"mdd={p['max_drawdown_limit']:.2f};daily={p['daily_loss_limit']:.2f};"
        f"consec={p['consecutive_loss_limit']};cooldown={p['cooldown_hours']}"
    )
    return hashlib.sha256(text.encode()).hexdigest()


def engine_config(r, ps, digest):
    p = ps['live_hl']
    risk = {**r['exit'], 'max_positions': p['max_positions']}
    breaker = {'max_consecutive_losses': p['consecutive_loss_limit'],
               'cooldown_hours': p['cooldown_hours'],
               'max_drawdown_pct': p['max_drawdown_limit'] * 100,
               'max_daily_loss_pct': p['daily_loss_limit'] * 100}
    definition = {
        'profile_id': 'live_hl', 'model_id': r['model']['id'],
        'model_version': r['model']['version'], 'clock_policy': r['model']['clock_policy'],
        'definition_sha256': digest, 'production_param_hash': production_signature(p),
        'version': r['model']['preset_version'], 'factor': r['model']['id'],
        'factor_display': r['model']['display'], 'factor_params': r['signal'],
        'risk_params': risk, 'leverage': p['leverage'], 'breaker': breaker,
    }
    return copy.deepcopy({
        'schema_version': 1, 'valid': True, 'status': 'available',
        'configuration_source': 'repository_profile', 'runtime_verified': False,
        'definition': definition,
        'runtime': {'status': 'unverified', 'asof': None, 'process_build_id': None},
        'version': definition['version'], 'factor': definition['factor'],
        'factor_display': definition['factor_display'], 'factor_params': definition['factor_params'],
        'risk_params': risk, 'leverage': p['leverage'], 'breaker': breaker,
        'max_positions': p['max_positions'], 'symbols': [],
        'exchange': 'hyperliquid', 'exchange_badge': 'Hyperliquid L1',
        'account_address': '',
    })


def format_native(argv, text):
    p = subprocess.run(argv, input=text, text=True, capture_output=True, timeout=30)
    if p.returncode:
        raise ValueError(f'formatter {argv}: {p.stderr}')
    return p.stdout


def render_outputs(raw):
    r = load_rules(raw)
    ps = profiles(r)
    digest = hashlib.sha256(raw).hexdigest()
    config = engine_config(r, ps, digest)
    py = (
        '"""Generated from contracts/strategy-profiles.rules.json; do not edit."""\n'
        f'# Source SHA256: {digest}\n'
        'from copy import deepcopy\n\n'
        f'_PROFILES = {pprint.pformat(ps, sort_dicts=False, width=100)}\n\n'
        f'_ENGINE_CONFIG = {pprint.pformat(config, sort_dicts=False, width=100)}\n\n'
        'def get_profile(profile_id):\n'
        '    if type(profile_id) is not str or profile_id not in _PROFILES:\n'
        '        raise ValueError(f"unknown strategy profile: {profile_id!r}")\n'
        '    return deepcopy(_PROFILES[profile_id])\n\n'
        'def get_engine_config(account_address=""):\n'
        '    if type(account_address) is not str:\n'
        '        raise ValueError("account_address must be text")\n'
        '    value = deepcopy(_ENGINE_CONFIG)\n'
        '    value["account_address"] = account_address\n'
        '    return value\n'
    )
    types = {
        'LEVERAGE': 'f64', 'WEIGHT_PER_ASSET': 'f64', 'MAX_POSITIONS': 'usize',
        'FIXED_SL': 'f64', 'BE_THRESHOLD': 'f64', 'BE_BUFFER': 'f64',
        'TRAILING_SL': 'f64', 'TAKE_PROFIT': 'f64', 'MAX_HOLD_HOURS': 'usize',
        'SL_SLIPPAGE_RATE': 'f64', 'WICK_THRESHOLD': 'f64', 'BODY_THRESHOLD': 'f64',
        'ENABLE_SWEEP': 'bool', 'FEE_TAKER': 'f64', 'FEE_MAKER': 'f64',
        'MAX_DRAWDOWN_LIMIT': 'f64', 'DAILY_LOSS_LIMIT': 'f64',
        'CONSECUTIVE_LOSS_LIMIT': 'u32', 'COOLDOWN_HOURS': 'i64',
    }
    rust = f'// Generated; do not edit. Source SHA256: {digest}\n'
    for name, ty in types.items():
        value = ps['live_hl'][name.lower()]
        literal = str(value).lower() if ty == 'bool' else (repr(float(value)) if ty == 'f64' else str(value))
        rust += f'pub const {name}: {ty} = {literal};\n'
    rust = format_native(['rustfmt', '--edition', '2021'], rust)
    payload = json.dumps(config, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    go = (
        f'// Code generated; DO NOT EDIT. Source SHA256: {digest}\n'
        'package serve\n\nimport "encoding/json"\n\n'
        f'const repositoryProfileJSON = {json.dumps(payload)}\n\n'
        f"const profileMaxDrawdownPct = {ps['live_hl']['max_drawdown_limit'] * 100!r}\n"
        f"const profileConsecutiveLosses = {ps['live_hl']['consecutive_loss_limit']}\n"
        f"const profileDailyLossPct = {ps['live_hl']['daily_loss_limit'] * 100!r}\n\n"
        'func repositoryEngineConfig(account string) (map[string]interface{}, error) {\n'
        ' var value map[string]interface{}\n'
        ' if err := json.Unmarshal([]byte(repositoryProfileJSON), &value); err != nil { return nil, err }\n'
        ' value["account_address"] = account\n'
        ' return value, nil\n}\n'
    )
    go = format_native(['gofmt'], go)
    return dict(zip(OUTPUTS, (py, rust, go)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--write', action='store_true')
    group.add_argument('--check', action='store_true')
    args = parser.parse_args()
    outputs = render_outputs(RULES.read_bytes())
    changed = [p for p, value in outputs.items()
               if not (ROOT / p).is_file() or (ROOT / p).read_text() != value]
    if args.check and changed:
        raise SystemExit('strategy profile generated drift: ' + ', '.join(changed))
    if args.write:
        for p, value in outputs.items():
            (ROOT / p).write_text(value)
    print('strategy profile native tables match source rules')


if __name__ == '__main__':
    main()
