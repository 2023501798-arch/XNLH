"""Persist effective parameters and the actual offline inputs of an experiment."""
import copy
import hashlib
import inspect
import json
import marshal
import os
from pathlib import Path

import pandas as pd


def fingerprint(payload):
    encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def operator_config(operator):
    parameters = {key: value for key, value in vars(operator).items()
                  if not key.startswith('_') and key != 'last_backend'}
    # Custom functions are code inputs too; an identical display name is insufficient.
    func = getattr(operator, '_func', None)
    if func is not None:
        parameters['function'] = f'{func.__module__}.{func.__qualname__}'
        try:
            code = inspect.getsource(func).encode()
        except (OSError, TypeError):
            code = marshal.dumps(func.__code__)
        parameters['function_sha256'] = hashlib.sha256(code).hexdigest()
    source = getattr(operator, '_db_path_alpha', None)
    if source is not None:
        parameters['db_path_alpha'] = os.fspath(source)
    return {'class': f'{type(operator).__module__}.{type(operator).__qualname__}',
            'name': operator.name, 'parameters': copy.deepcopy(parameters)}


def frame_manifest(frame):
    values = pd.util.hash_pandas_object(frame, index=True).values.tobytes()
    return {'rows': len(frame), 'columns': list(frame.columns),
            'sha256': hashlib.sha256(values).hexdigest()}


def file_manifest(path):
    path = os.path.realpath(os.fspath(path))
    if not os.path.isfile(path):
        return {'path': path, 'exists': False}
    before = os.stat(path)
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    after = os.stat(path)
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise RuntimeError(f'回测输入在签名过程中变化: {path}')
    return {'path': path, 'size': after.st_size, 'sha256': digest.hexdigest()}


def source_versions(paths):
    versions = {}
    for source in paths:
        if source is None:
            continue
        path = os.path.realpath(os.fspath(source))
        for candidate in (path, path + '-wal'):
            try:
                stat = os.stat(candidate)
            except OSError:
                stat = None
            versions[candidate] = (stat.st_size, stat.st_mtime_ns) if stat and (candidate == path or stat.st_size > 0) else None
    return versions


def code_manifest():
    root = Path(__file__).resolve().parents[3]
    paths = list((root / 'quant/backtest/pipeline').rglob('*.py'))
    candidates = (
        'quant/backtest/engine.py', 'quant/backtest/portfolio_engine.py', 'quant/backtest/presets.py',
        'quant/trading/signal_builder.py', 'quant/trading/strategy_config.py',
        'quant/universe/asset_score_v2.py', 'quant/universe/rolling_backtest.py',
        'quant/scripts/check_breadth.py', 'quant/core/rust_accel.py',
        'quant-rs/crates/portfolio-engine/src/rolling.rs',
        'quant-rs/crates/sltp-engine/src/lib.rs', 'quant-rs/crates/sltp-engine/src/multi_res.rs',
        'quant-rs/crates/sltp-engine/src/guards.rs', 'quant-rs/crates/quant-pyo3/src/lib.rs',
    )
    paths += [root / name for name in candidates if (root / name).is_file()]
    # Normalize POSIX keys so hashes and manifest lookups stay consistent across OS path separators.
    result = {path.relative_to(root).as_posix(): file_manifest(path)['sha256'] for path in sorted(set(paths))}
    try:
        import quant_rs
        result['installed_quant_rs'] = file_manifest(quant_rs.quant_rs.__file__)
    except ImportError:
        result['installed_quant_rs'] = None
    return result


def input_manifest(paths):
    """Sign actual files, including SQLite WAL content when present."""
    result = {}
    for name, path in paths.items():
        if path is None:
            continue
        entry = file_manifest(path)
        wal = os.path.realpath(os.fspath(path)) + '-wal'
        if os.path.isfile(wal) and os.path.getsize(wal):
            entry['wal'] = file_manifest(wal)
        result[name] = entry
    return result


def verify_input_manifest(paths, recorded):
    if input_manifest(paths) != recorded:
        raise RuntimeError(f'回测输入在运行期间变化: {list(paths.values())}；请使用固定离线快照重跑。')
