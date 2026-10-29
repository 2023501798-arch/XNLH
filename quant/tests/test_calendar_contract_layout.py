"""The shared contract payload is complete, portable and has no legacy fallback."""
import importlib.util
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from datetime import date

import pytest
import quant.config.market_calendar as calendar

ROOT = Path(__file__).resolve().parents[2]
CONTRACT_FILES = {
    'rules': 'contracts/market-calendar.rules.json',
    'sessions': 'contracts/market-calendar.sessions.json',
}
LEGACY_FILES = (
    'quant/config/market_calendar.rules.json',
    'quant/config/market_calendar.sessions.json',
)


def payload(root, *, legacy=False):
    """Only pure source and JSON; no config package, environment file or database."""
    for relative in ('quant/config/market_calendar.py', 'quant/scripts/generate_market_calendar.py'):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    raw = (calendar.RULES_PATH.read_bytes(), calendar.SESSIONS_PATH.read_bytes())
    for name, data in zip(CONTRACT_FILES.values(), raw):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    if legacy:
        for name, data in zip(LEGACY_FILES, raw):
            (root / name).write_bytes(data)
    return raw


def load_reader(root):
    spec = importlib.util.spec_from_file_location('private_calendar', root / 'quant/config/market_calendar.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_manifest_is_a_single_discovery_index():
    manifest = json.loads((ROOT / 'contracts/manifest.json').read_bytes())
    assert manifest['schema'] == 1
    assert set(manifest['contracts']) == {'market-calendar', 'asset-identity', 'strategy-profiles', 'instrument-universe', 'instrument-execution'}
    entry = manifest['contracts']['market-calendar']
    assert entry['schema'] == 1 and entry['files'] == CONTRACT_FILES
    assert set(entry['readers']) == {'python', 'rust', 'go'}
    assert entry['generator'] == 'quant/scripts/generate_market_calendar.py'
    for relative in (*entry['files'].values(), entry['generator']):
        target = ROOT / relative
        assert target.resolve().is_relative_to(ROOT.resolve()) and target.is_file()
    indexed = [reader['source'] for reader in entry['readers'].values()]
    indexed.extend(path for group in entry['consumers'].values() for path in group)
    indexed.extend(entry['tests'])
    indexed.extend(entry['release_manifests'])
    for relative in indexed:
        target = ROOT / relative
        assert target.resolve().is_relative_to(ROOT.resolve()) and target.is_file()
    assert calendar.RULES_PATH == ROOT / CONTRACT_FILES['rules']
    assert calendar.SESSIONS_PATH == ROOT / CONTRACT_FILES['sessions']
    assert all(not (ROOT / name).exists() for name in LEGACY_FILES)


def test_python_release_manifest_carries_the_whole_contract():
    entries = runpy.run_path(str(ROOT / 'quant/scripts/deploy.py'))['FILES']
    for relative in ('contracts/manifest.json', *CONTRACT_FILES.values()):
        assert entries.count((relative, 'contracts/')) == 1
    assert not any(relative in LEGACY_FILES for relative, _ in entries)


def test_reader_uses_root_payload_independently_of_working_directory(tmp_path, monkeypatch):
    payload(tmp_path, legacy=True)
    # A corrupt old copy must be irrelevant when the current contract is present.
    for name in LEGACY_FILES:
        (tmp_path / name).write_text('retired and invalid')
    elsewhere = tmp_path / 'unrelated'
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    module = load_reader(tmp_path)
    row = module.session_schedule('US', date(2026, 11, 2))
    assert row['open_utc'] == '2026-11-02 14:30:00'
    assert row['engine_eod_utc'] == '2026-11-02 21:00:00'


@pytest.mark.parametrize('missing', ('rules', 'sessions'))
def test_missing_contract_never_falls_back_to_valid_legacy_files(tmp_path, missing):
    payload(tmp_path, legacy=True)
    (tmp_path / CONTRACT_FILES[missing]).unlink()
    with pytest.raises(FileNotFoundError):
        load_reader(tmp_path).session_schedule('US', date(2026, 11, 2))


def test_corrupt_contract_is_not_masked_by_legacy_copy(tmp_path):
    payload(tmp_path, legacy=True)
    (tmp_path / CONTRACT_FILES['sessions']).write_text('{}')
    with pytest.raises(ValueError):
        load_reader(tmp_path).session_schedule('US', date(2026, 11, 2))


def test_generator_checks_root_payload_without_writing_or_using_legacy(tmp_path):
    payload(tmp_path, legacy=True)
    for name in LEGACY_FILES:
        (tmp_path / name).write_text('retired and invalid')
    before = {str(p.relative_to(tmp_path)): p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHON_DOTENV_DISABLED='1')
    result = subprocess.run(
        [sys.executable, '-B', str(tmp_path / 'quant/scripts/generate_market_calendar.py'), '--check'],
        cwd=tmp_path.parent, env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert before == {str(p.relative_to(tmp_path)): p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
