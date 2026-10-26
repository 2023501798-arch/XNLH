"""Pinned offline regression inputs; live/research databases are never fallback fixtures."""
import hashlib
import json
import os
from pathlib import Path
import shutil

MANIFEST = json.loads((Path(__file__).parent / 'fixtures/backtest_baseline_20261026.json').read_text())


def _sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def find_baseline_source(db_name):
    """An explicit override is authoritative, even when missing or damaged."""
    root = Path(os.environ['BASELINE_DATA_DIR']) if 'BASELINE_DATA_DIR' in os.environ else Path(__file__).resolve().parents[2] / 'data/baseline'
    source = root / db_name
    if not source.is_file():
        raise AssertionError(f"固定快照缺失: {source}; 请设置 BASELINE_DATA_DIR，禁止回退动态行情库")
    expected = MANIFEST['files'][db_name]
    wal = Path(str(source) + '-wal')
    if wal.exists() and wal.stat().st_size:
        raise AssertionError(f"固定快照含未合并 WAL: {source}")
    actual = _sha256(source)
    if actual != expected:
        raise AssertionError(f"固定快照内容变化: {source}; expected={expected}, actual={actual}; 不调整收益断言适配新数据")
    return source.resolve(strict=True)


def copy_baseline_snapshot(directory):
    """Copy only a sealed, WAL-free snapshot and verify the exact bytes consumed."""
    paths = {}
    for name in MANIFEST['files']:
        source = find_baseline_source(name)
        target = directory / name
        shutil.copyfile(source, target)
        if _sha256(target) != MANIFEST['files'][name]:
            raise AssertionError(f"固定快照复制期间内容变化: {source}")
        # The target and every source must match the registered snapshot.
        assert find_baseline_source(name) == source
        paths[name] = str(target)
    return paths
