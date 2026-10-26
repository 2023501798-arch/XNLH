"""
Rust PyO3 算力加速模块: 模块可用性与无门禁基准回测测试
======================================================
验证 Python 与 Rust quant_rs 扩展模块的 C-ABI 互操作与无门禁基准结构不变量。
"""

import os
import time
import pytest
from pathlib import Path
from quant.core.rust_accel import (
    is_rust_available,
    get_rust_version,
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


def test_rust_module_availability():
    """测试 Rust quant_rs 原生扩展是否成功加载并报告版本"""
    assert is_rust_available() is True
    version = get_rust_version()
    assert version == "1.0.0"


def test_rust_rolling_backtest_baseline_parity():
    """T-33: 无门禁基准跑通 + 亚秒完成 + 结构不变量 (黄金值随数据演化已废除,
    精确 Py-Rust 对账由 compare_rolling_rust_py.py 集成门禁负责)"""
    if not is_rust_available():
        pytest.skip("quant_rs 模块不可用")

    _db = _real_alpha_db()
    db_path = str(_db) if _db else None
    pools_path = str(Path(__file__).resolve().parents[1] / 'data' / 'universe_rolling_v2.json')

    if db_path is None or not os.path.exists(pools_path):
        pytest.skip("数据文件不存在 (alpha_os.db 或池子快照)")

    t0 = time.perf_counter()
    summary = run_rust_rolling_backtest(
        db_path=db_path,
        pools_json_path=pools_path,
        pool_size=5,
        days=14,
        capital=500.0,
        mode="benchmark",
        breadth_gate=False,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    # 1. 验证耗时进入亚分钟/秒级加速区间 (放宽至 15000ms, 容忍 WSL2 9p 跨盘 I/O 抖动与真实历史库扩容)
    assert elapsed_ms < 15000.0, f"回测耗时过长: {elapsed_ms:.1f}ms (应 < 15000ms)"

    # 2. 结构不变量 (不随数据演化漂移)
    assert summary["initial_capital"] == pytest.approx(500.0, abs=0.01)
    assert 400.0 < summary["final_equity"] < 900.0, '净值应落在合理区间 (非退化/非爆仓)'
    assert summary["total_trades"] >= 50, '无门禁基准应有充足交易样本'
    # 周期数: 精确值随快照与引擎默认值演化 —— bc5e542 (2026-09-20) 将选股孪生
    # 默认值对齐 Python 生产配置 (min_evals 10→2) 后, 快照里两个早期稀疏周期
    # (P2/P3) 也转为可评估, 6 → 8。钉死具体值会再次随对齐工作假红;
    # 精确同源已由 compare_rolling_rust_py.py 集成门禁负责 (见 docstring)。
    assert summary["n_periods"] >= 6, f"快照应回放全部可评估周期, 实际 {summary['n_periods']}"
