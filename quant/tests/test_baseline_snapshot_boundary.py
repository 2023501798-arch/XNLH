"""Reject changing or missing offline inputs before computing reference metrics."""
import hashlib
import sqlite3

import pytest
import baseline_snapshot as snap


def test_override_missing_never_falls_back(tmp_path, monkeypatch):
    monkeypatch.setenv('BASELINE_DATA_DIR', str(tmp_path))
    with pytest.raises(AssertionError, match='固定快照缺失'):
        snap.find_baseline_source('alpha_os.db')
    assert list(tmp_path.iterdir()) == []


def test_changed_snapshot_rejected_before_engine(tmp_path, monkeypatch):
    monkeypatch.setenv('BASELINE_DATA_DIR', str(tmp_path))
    (tmp_path / 'alpha_os.db').write_bytes(b'changed')
    with pytest.raises(AssertionError, match='固定快照内容变化'):
        snap.find_baseline_source('alpha_os.db')


def test_live_wal_not_accepted_as_frozen_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv('BASELINE_DATA_DIR', str(tmp_path))
    (tmp_path / 'alpha_os.db').write_bytes(b'fixture')
    (tmp_path / 'alpha_os.db-wal').write_bytes(b'pending')
    with pytest.raises(AssertionError, match='未合并 WAL'):
        snap.find_baseline_source('alpha_os.db')


def test_readonly_copy_and_concurrent_change_guard(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    target = tmp_path / 'target'
    source.mkdir()
    target.mkdir()
    original = source / 'alpha_os.db'
    with sqlite3.connect(original) as conn:
        conn.execute('CREATE TABLE sentinel(value)')
        conn.execute('INSERT INTO sentinel VALUES (7)')
    before = original.read_bytes()
    monkeypatch.setenv('BASELINE_DATA_DIR', str(source))
    monkeypatch.setattr(snap, 'MANIFEST', {'files': {'alpha_os.db': hashlib.sha256(before).hexdigest()}})
    copied = snap.copy_baseline_snapshot(target)
    assert original.read_bytes() == before
    with sqlite3.connect('file:' + copied['alpha_os.db'] + '?mode=ro', uri=True) as conn:
        assert conn.execute('SELECT value FROM sentinel').fetchone() == (7,)

    real_find = snap.find_baseline_source
    calls = 0

    def changed_between_checks(name):
        nonlocal calls
        calls += 1
        if calls == 2:
            original.write_bytes(before + b'changed')
        return real_find(name)

    monkeypatch.setattr(snap, 'find_baseline_source', changed_between_checks)
    with pytest.raises(AssertionError, match='固定快照内容变化'):
        snap.copy_baseline_snapshot(target)
