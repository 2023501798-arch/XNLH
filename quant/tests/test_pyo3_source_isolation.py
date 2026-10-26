"""
Rust PyO3 算力加速模块: 门禁上下文数据源物理隔离测试
====================================================
验证 breadth_gate=True 时严格使用显式 db_path 输入，绝不回退或受外部假库干扰。
"""

import os
import pytest
from pathlib import Path
from quant.core.rust_accel import (
    is_rust_available,
    run_rust_rolling_backtest,
)


def _real_alpha_db():
    """真实 alpha_os.db 路径 —— 刻意不读 XNLH_DATA_DIR: conftest 会将其指向
    临时隔离目录 (防测试写副作用), 而本测试需要真实历史数据。
    若配置了 XNLH_SHM_DATA_DIR 内存镜像，优先使用内存镜像以避免磁盘 I/O 争用。
    按仓库布局探测 (根 data/ 优先), 0 字节桩库不视为有效; 全无返回 None。"""
    shm_dir = os.environ.get('XNLH_SHM_DATA_DIR')
    if shm_dir:
        p = Path(shm_dir) / 'alpha_os.db'
        try:
            if p.exists() and p.stat().st_size > 1024:
                return p
        except OSError:
            pass
    root = Path(__file__).resolve().parents[2]
    for p in (root / 'data' / 'alpha_os.db', root / 'quant' / 'data' / 'alpha_os.db'):
        if p.exists() and p.stat().st_size > 1024:
            return p
    return None


def test_rust_rolling_backtest_gate_context_source_isolation(tmp_path, monkeypatch):
    """T-BT-20261016-rust-gate-context-source:
    验证 breadth_gate=True 时 gate 上下文严格使用显式 db_path 输入：
    1. 错误显式源必须抛出 FileNotFoundError，绝不跨目录回退；
    2. 独立空 XNLH_DATA_DIR 下，breadth_gate=True 正常执行，不误查不存在的 hyperliquid_1h.db；
    3. 环境内存在冲突假行情库时，breadth_gate=True 依然严格使用显式输入，不受外部库干扰。
    """
    if not is_rust_available():
        pytest.skip("quant_rs 模块不可用")

    _db = _real_alpha_db()
    db_path = str(_db) if _db else None
    pools_path = str(Path(__file__).resolve().parents[1] / 'data' / 'universe_rolling_v2.json')
    if db_path is None or not os.path.exists(pools_path):
        pytest.skip("数据文件不存在 (alpha_os.db 或池子快照)")

    common = dict(pools_json_path=pools_path, pool_size=5,
                  days=14, capital=500.0, mode="benchmark", breadth_gate=True)

    # 1. 错误显式源必须报错且不回退
    bad_db = str(tmp_path / "nonexistent.db")
    with pytest.raises(FileNotFoundError, match="显式回测数据源不存在"):
        run_rust_rolling_backtest(db_path=bad_db, **common)

    # 2. 独立空 XNLH_DATA_DIR: 验证不误查 hyperliquid_1h.db 且 Rust 后端产出有效回测结果
    empty_dir = tmp_path / "empty_data"
    empty_dir.mkdir()
    monkeypatch.setenv("XNLH_DATA_DIR", str(empty_dir))
    res_isolated = run_rust_rolling_backtest(db_path=db_path, **common)
    assert res_isolated["total_trades"] > 0
    assert "data_manifest" in res_isolated
    assert res_isolated["data_manifest"]["sources"]["ohlcv"]["path"] == os.path.realpath(db_path)

    # 3. 环境内存在冲突假行情库: 构造损坏的假库，验证依然使用显式 db_path，不崩溃且结果一致
    conflict_dir = tmp_path / "conflict_data"
    conflict_dir.mkdir()
    fake_db = conflict_dir / "hyperliquid_1h.db"
    fake_db.write_bytes(b"corrupted_sqlite_header_mock")
    monkeypatch.setenv("XNLH_DATA_DIR", str(conflict_dir))
    res_conflict = run_rust_rolling_backtest(db_path=db_path, **common)
    assert res_conflict["total_trades"] == res_isolated["total_trades"]
    assert res_conflict["final_equity"] == res_isolated["final_equity"]
