"""Real SQLite and environment contracts for the optional gate mirror."""
import hashlib
import importlib.util
import os
from pathlib import Path
import sqlite3
import stat

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/code_check.py"
spec = importlib.util.spec_from_file_location("gate_cache_under_test", SCRIPT)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def db(path, marker):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as con:
        con.execute("create table marker(value text)")
        con.execute("insert into marker values (?)", (marker,))
    return path


def value(path):
    with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as con:
        return con.execute("select value from marker").fetchall()


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    live = tmp_path / "live"
    baseline = tmp_path / "sealed"
    for root, prefix in ((live, "LIVE"), (baseline, "PINNED")):
        for name in ("alpha_os.db", "hyperliquid_1h.db", "universe.db"):
            db(root / name, prefix + ":" + name)
    base = tmp_path / "mirror"
    base.mkdir()
    monkeypatch.setenv("BASELINE_DATA_DIR", str(baseline))
    monkeypatch.setattr(gate, "_resolve_db", lambda name: str(live / name) if (live / name).is_file() else None)
    return live, baseline, base


def test_role_identity_and_sealed_baseline_bytes(inputs):
    live, baseline, base = inputs
    hashes = {p.name: digest(p) for p in baseline.iterdir()}
    with gate.ShmGateCache(base_dir=base) as cache:
        mirror = Path(os.environ["XNLH_SHM_DATA_DIR"])
        sealed = Path(os.environ["BASELINE_DATA_DIR"])
        assert value(mirror / "alpha_os.db") == [("LIVE:alpha_os.db",)]
        assert value(mirror / "hyperliquid_1h.db") == [("LIVE:hyperliquid_1h.db",)]
        for name, expected in hashes.items():
            assert digest(sealed / name) == expected
            assert value(sealed / name) == [("PINNED:" + name,)]
            assert not (sealed / name).stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
        assert cache.temp_dir == str(mirror)
    assert not mirror.exists()
    assert os.environ["BASELINE_DATA_DIR"] == str(baseline)


def test_committed_wal_included_without_replacing_source(inputs):
    live, baseline, base = inputs
    source = live / "alpha_os.db"
    with sqlite3.connect(source) as writer:
        writer.execute("pragma journal_mode=wal")
        writer.execute("pragma wal_autocheckpoint=0")
        writer.execute("insert into marker values ('COMMITTED-WAL')")
        writer.commit()
        assert Path(str(source) + "-wal").stat().st_size > 0
        before = (digest(source), digest(str(source) + "-wal"))
        with gate.ShmGateCache(base_dir=base):
            target = Path(os.environ["XNLH_SHM_DATA_DIR"]) / source.name
            assert value(target) == value(source)
            assert not target.stat().st_mode & 0o222
        assert (digest(source), digest(str(source) + "-wal")) == before


@pytest.mark.parametrize("enabled,missing_base", [(False, False), (True, True)])
def test_noop_preserves_existing_environment(tmp_path, monkeypatch, enabled, missing_base):
    monkeypatch.setenv("BASELINE_DATA_DIR", "")
    monkeypatch.setenv("XNLH_SHM_DATA_DIR", "callers-cache")
    with gate.ShmGateCache(enabled=enabled, base_dir=tmp_path / "absent" if missing_base else tmp_path):
        pass
    assert os.environ["BASELINE_DATA_DIR"] == ""
    assert os.environ["XNLH_SHM_DATA_DIR"] == "callers-cache"


def test_failed_snapshot_preserves_environment_and_cleans(inputs, monkeypatch, capsys):
    live, baseline, base = inputs
    monkeypatch.setenv("XNLH_SHM_DATA_DIR", "outer")
    def fail(*args):
        raise sqlite3.DatabaseError("broken database")
    monkeypatch.setattr(gate, "_snapshot_sqlite", fail)
    with gate.ShmGateCache(base_dir=base):
        assert os.environ["XNLH_SHM_DATA_DIR"] == "outer"
        assert os.environ["BASELINE_DATA_DIR"] == str(baseline)
    assert list(base.iterdir()) == []
    assert "broken database" in capsys.readouterr().err


def test_body_exception_and_nested_context_restore_exactly(inputs, monkeypatch):
    live, baseline, base = inputs
    monkeypatch.delenv("XNLH_SHM_DATA_DIR", raising=False)
    with pytest.raises(RuntimeError, match="body"):
        with gate.ShmGateCache(base_dir=base):
            outer = os.environ["XNLH_SHM_DATA_DIR"]
            outer_baseline = os.environ["BASELINE_DATA_DIR"]
            with gate.ShmGateCache(base_dir=base):
                assert os.environ["XNLH_SHM_DATA_DIR"] != outer
            assert os.environ["XNLH_SHM_DATA_DIR"] == outer
            assert os.environ["BASELINE_DATA_DIR"] == outer_baseline
            raise RuntimeError("body")
    assert "XNLH_SHM_DATA_DIR" not in os.environ
    assert os.environ["BASELINE_DATA_DIR"] == str(baseline)
    assert not list(base.iterdir())


def test_baseline_symlink_is_private_and_byte_identical(inputs):
    live, baseline, base = inputs
    (baseline / "hyperliquid_1h.db").unlink()
    (baseline / "hyperliquid_1h.db").symlink_to(baseline / "alpha_os.db")
    with gate.ShmGateCache(base_dir=base):
        mirror = Path(os.environ["BASELINE_DATA_DIR"])
        assert digest(mirror / "hyperliquid_1h.db") == digest(baseline / "alpha_os.db")
        assert (mirror / "hyperliquid_1h.db").resolve().is_relative_to(mirror)


@pytest.mark.parametrize("bad", ["missing", "wal", "broken-link"])
def test_bad_sealed_baseline_never_hidden_by_cache(inputs, monkeypatch, bad, capsys):
    live, baseline, base = inputs
    if bad == "missing":
        baseline = baseline / "absent"
        monkeypatch.setenv("BASELINE_DATA_DIR", str(baseline))
    elif bad == "wal":
        Path(str(baseline / "alpha_os.db") + "-wal").write_bytes(b"unmerged")
    else:
        (baseline / "bad.db").symlink_to(baseline / "absent.db")
    monkeypatch.delenv("XNLH_SHM_DATA_DIR", raising=False)
    with gate.ShmGateCache(base_dir=base):
        assert os.environ["BASELINE_DATA_DIR"] == str(baseline)
        assert "XNLH_SHM_DATA_DIR" not in os.environ
    assert not list(base.iterdir())
    assert "mirror" in capsys.readouterr().err.lower()


def test_corrupt_runtime_db_is_not_copied_as_fallback(inputs, monkeypatch, capsys):
    live, baseline, base = inputs
    (live / "hyperliquid_1h.db").write_bytes(b"not sqlite" * 200)
    monkeypatch.delenv("XNLH_SHM_DATA_DIR", raising=False)
    with gate.ShmGateCache(base_dir=base):
        assert "XNLH_SHM_DATA_DIR" not in os.environ
    assert not list(base.iterdir())
    assert "mirror" in capsys.readouterr().err.lower()


def test_generic_resolver_ignores_gate_only_mirror(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / "config/paths.py"
    live = tmp_path / "canonical"
    mirror = tmp_path / "mirror"
    for root in (live, mirror):
        db(root / "alpha_os.db", str(root))
        db(root / "trading_log.db", str(root))
    monkeypatch.setenv("XNLH_DATA_DIR", str(live))
    monkeypatch.setenv("XNLH_SHM_DATA_DIR", str(mirror))
    monkeypatch.delenv("XNLH_TEST_ISOLATION", raising=False)
    spec = importlib.util.spec_from_file_location("private_path_resolver", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.DB_ALPHA_OS == str(live / "alpha_os.db")
    assert module.get_db_path("trading_log.db") == str(live / "trading_log.db")


def test_actual_runtime_alias_stays_inside_mirror(inputs):
    live, baseline, base = inputs
    (live / "hyperliquid_1h.db").unlink()
    (live / "hyperliquid_1h.db").symlink_to(live / "alpha_os.db")
    with gate.ShmGateCache(base_dir=base):
        root = Path(os.environ["XNLH_SHM_DATA_DIR"])
        assert (root / "alpha_os.db").samefile(root / "hyperliquid_1h.db")
        assert (root / "hyperliquid_1h.db").resolve().is_relative_to(root)


def test_unprivileged_sqlite_write_is_denied(inputs):
    live, baseline, base = inputs
    with gate.ShmGateCache(base_dir=base):
        root = Path(os.environ["XNLH_SHM_DATA_DIR"])
        with sqlite3.connect(root / "alpha_os.db") as con:
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                con.execute("insert into marker values ('MUTATION')")
        assert value(live / "alpha_os.db") == [("LIVE:alpha_os.db",)]


def test_snapshot_deadline_does_not_copy_incomplete_file(tmp_path, monkeypatch):
    source = db(tmp_path / "source.db", "real")
    clock = iter((0.0, 31.0))
    monkeypatch.setattr(gate.time, "monotonic", lambda: next(clock))
    with pytest.raises(TimeoutError, match="timed out"):
        gate._snapshot_sqlite(source, tmp_path / "target.db")


def test_no_default_baseline_is_not_replaced_by_live(inputs, monkeypatch):
    live, baseline, base = inputs
    monkeypatch.delenv("BASELINE_DATA_DIR", raising=False)
    monkeypatch.setattr(gate, "ROOT", str(base / "no-repository"))
    with gate.ShmGateCache(base_dir=base):
        assert "BASELINE_DATA_DIR" not in os.environ
        assert "XNLH_SHM_DATA_DIR" in os.environ
    assert "BASELINE_DATA_DIR" not in os.environ


def test_sealed_source_changed_during_copy_aborts(inputs, monkeypatch, capsys):
    live, baseline, base = inputs
    original = gate.shutil.copyfile
    def changing_copy(source, target):
        original(source, target)
        with open(source, "ab") as stream:
            stream.write(b"CHANGED")
    monkeypatch.setattr(gate.shutil, "copyfile", changing_copy)
    monkeypatch.delenv("XNLH_SHM_DATA_DIR", raising=False)
    with gate.ShmGateCache(base_dir=base):
        assert "XNLH_SHM_DATA_DIR" not in os.environ
        assert os.environ["BASELINE_DATA_DIR"] == str(baseline)
    assert "changed during copy" in capsys.readouterr().err
    assert not list(base.iterdir())


def test_explicit_missing_live_role_never_reads_legacy_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("XNLH_DATA_DIR", str(tmp_path / "explicit-missing"))
    monkeypatch.setattr(gate, "QUANT", str(tmp_path / "legacy"))
    db(tmp_path / "legacy/data/alpha_os.db", "WRONG LEGACY SOURCE")
    assert gate._resolve_db("alpha_os.db") is None
