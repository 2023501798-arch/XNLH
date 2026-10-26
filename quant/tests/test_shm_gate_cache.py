"""
门禁内存镜像等价性与环境恢复回归测试 (T-FIX-20261026-GATE-SHM-EQUIVALENCE)
======================================================================
反向攻击回归测试：
1. G1: 角色库隔离断言 (alpha 与 hyperliquid 为独立实体时绝不混淆软链)
2. G1: 显式固定 BASELINE_DATA_DIR 尊重断言 (优先于 live 库与仓内硬编码)
3. G2: SQLite WAL 一致性快照断言 (已提交未 checkpoint 的 WAL 记录 100% 留存)
4. G3: enabled=False 及异常中断时的环境恢复断言 (绝不误删调用者已有环境变量)
5. paths 防腐: paths.get_db_path() 绝不被隐式劫持为临时镜像路径
"""

import os
import sqlite3
import tempfile
from pathlib import Path
import pytest

from quant.scripts.code_check import ShmGateCache, _resolve_db
from quant.config.paths import get_db_path, DATA_DIR


def _create_sqlite(path: Path, value: str, wal: bool = False):
    """创建包含特定值的测试 SQLite 数据库"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(path)) as conn:
        conn.execute("CREATE TABLE test_items(value TEXT)")
        conn.execute("INSERT INTO test_items VALUES (?)", (value,))
        conn.commit()
        if wal:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.commit()


def _read_sqlite_rows(path: Path):
    """以只读 URI 读取数据库中的记录"""
    uri = f"file:{path.resolve()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        return [r[0] for r in conn.execute("SELECT value FROM test_items").fetchall()]


def test_distinct_role_sources_not_aliased(tmp_path, monkeypatch):
    """G1: 当 alpha 与 hyperliquid 为不同实体时，镜像必须分别复制，严禁盲目软链导致角色污染"""
    source_dir = tmp_path / "source_data"
    alpha_src = source_dir / "alpha_os.db"
    hl_src = source_dir / "hyperliquid_1h.db"
    _create_sqlite(alpha_src, "LIVE_ALPHA")
    _create_sqlite(hl_src, "HISTORY_HL")

    def mock_resolve(name):
        if name == 'alpha_os.db':
            return str(alpha_src)
        if name == 'hyperliquid_1h.db':
            return str(hl_src)
        return None

    monkeypatch.setattr('quant.scripts.code_check._resolve_db', mock_resolve)
    shm_target = tmp_path / "shm_dir"
    shm_target.mkdir()

    with ShmGateCache(enabled=True, base_dir=shm_target) as cache:
        assert cache.temp_dir is not None
        mirror_dir = Path(cache.temp_dir)
        mirror_alpha = mirror_dir / "alpha_os.db"
        mirror_hl = mirror_dir / "hyperliquid_1h.db"

        assert mirror_alpha.exists()
        assert mirror_hl.exists()
        assert _read_sqlite_rows(mirror_alpha) == ["LIVE_ALPHA"]
        assert _read_sqlite_rows(mirror_hl) == ["HISTORY_HL"], \
            "hyperliquid_1h.db 被错误覆盖为 alpha_os.db 的内容，两独立实体被盲目混用！"


def test_explicit_baseline_data_dir_respected(tmp_path, monkeypatch):
    """G1: 当调用者显式指定 BASELINE_DATA_DIR 时，镜像必须镜像显式基线，绝不能用 live 库替代"""
    explicit_base = tmp_path / "explicit_baseline"
    _create_sqlite(explicit_base / "alpha_os.db", "PINNED_ALPHA")
    _create_sqlite(explicit_base / "hyperliquid_1h.db", "PINNED_HL")
    _create_sqlite(explicit_base / "universe.db", "PINNED_UNIV")

    live_dir = tmp_path / "live_data"
    _create_sqlite(live_dir / "alpha_os.db", "LIVE_ALPHA")
    _create_sqlite(live_dir / "hyperliquid_1h.db", "LIVE_HL")

    monkeypatch.setenv("BASELINE_DATA_DIR", str(explicit_base))
    monkeypatch.setattr('quant.scripts.code_check._resolve_db', lambda n: str(live_dir / n))
    shm_target = tmp_path / "shm_dir"
    shm_target.mkdir()

    with ShmGateCache(enabled=True, base_dir=shm_target) as cache:
        mirrored_base = Path(os.environ["BASELINE_DATA_DIR"])
        assert _read_sqlite_rows(mirrored_base / "alpha_os.db") == ["PINNED_ALPHA"], \
            "显式 BASELINE_DATA_DIR 中的 alpha_os.db 被 live 库错误替代！"
        assert _read_sqlite_rows(mirrored_base / "hyperliquid_1h.db") == ["PINNED_HL"]
        assert _read_sqlite_rows(mirrored_base / "universe.db") == ["PINNED_UNIV"], \
            "显式 BASELINE_DATA_DIR 中的 universe.db 被硬编码路径替代！"


def test_committed_wal_data_retained(tmp_path, monkeypatch):
    """G2: 处于 WAL 模式且含有未 checkpoint 提交的数据库，镜像必须通过一致性备份完整保留 WAL 数据"""
    source_dir = tmp_path / "wal_source"
    src_db = source_dir / "alpha_os.db"
    _create_sqlite(src_db, "COMMITTED_IN_MAIN", wal=True)

    # 往 WAL 中追加提交记录，禁止自动 checkpoint
    conn = sqlite3.connect(str(src_db))
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute("INSERT INTO test_items VALUES ('COMMITTED_IN_WAL')")
    conn.commit()

    wal_file = Path(str(src_db) + "-wal")
    assert wal_file.exists() and wal_file.stat().st_size > 0, "WAL 文件应非空"

    monkeypatch.setattr('quant.scripts.code_check._resolve_db', lambda n: str(src_db) if n == 'alpha_os.db' else None)
    shm_target = tmp_path / "shm_dir"
    shm_target.mkdir()

    with ShmGateCache(enabled=True, base_dir=shm_target) as cache:
        mirror_db = Path(cache.temp_dir) / "alpha_os.db"
        mirrored_rows = _read_sqlite_rows(mirror_db)
        assert "COMMITTED_IN_WAL" in mirrored_rows, \
            f"镜像库丢失了源库 WAL 中的已提交数据: {mirrored_rows}"
    conn.close()


def test_disabled_or_failed_cache_preserves_environment(tmp_path, monkeypatch):
    """G3: enabled=False 或初始化未就绪时，退出绝对禁止误删调用者已有的环境变量"""
    monkeypatch.setenv("BASELINE_DATA_DIR", "/caller/custom/baseline")
    monkeypatch.setenv("XNLH_SHM_DATA_DIR", "/caller/custom/shm")

    # 1. enabled=False 走查
    with ShmGateCache(enabled=False):
        pass

    assert os.environ.get("BASELINE_DATA_DIR") == "/caller/custom/baseline", \
        "enabled=False 时 exit 误删了调用者的 BASELINE_DATA_DIR！"
    assert os.environ.get("XNLH_SHM_DATA_DIR") == "/caller/custom/shm", \
        "enabled=False 时 exit 误删了调用者的 XNLH_SHM_DATA_DIR！"

    # 2. 不可用/不存在源 走查
    monkeypatch.setattr('quant.scripts.code_check._resolve_db', lambda n: None)
    with ShmGateCache(enabled=True, base_dir=tmp_path / "nonexistent"):
        pass

    assert os.environ.get("BASELINE_DATA_DIR") == "/caller/custom/baseline"
    assert os.environ.get("XNLH_SHM_DATA_DIR") == "/caller/custom/shm"


def test_paths_get_db_path_not_hijacked_by_shm(tmp_path, monkeypatch):
    """paths 防腐: paths.get_db_path() 必须纯净返回 DATA_DIR 路径，绝不被临时内存镜像隐式劫持"""
    source_dir = tmp_path / "source_data"
    alpha_src = source_dir / "alpha_os.db"
    _create_sqlite(alpha_src, "LIVE_ALPHA")

    monkeypatch.setattr('quant.scripts.code_check._resolve_db', lambda n: str(alpha_src) if n == 'alpha_os.db' else None)
    shm_target = tmp_path / "shm_dir"
    shm_target.mkdir()

    with ShmGateCache(enabled=True, base_dir=shm_target) as cache:
        resolved = Path(get_db_path('alpha_os.db'))
        # 必须是 DATA_DIR 下的常规路径，绝对不能被重定向到 cache.temp_dir
        assert resolved == DATA_DIR / 'alpha_os.db', \
            f"paths.get_db_path 被隐式劫持为临时镜像路径: {resolved}"
        if cache.temp_dir:
            assert resolved != Path(cache.temp_dir) / 'alpha_os.db'
