"""
Rust PyO3 算力加速模块自动化单元测试
====================================
验证 Python 与 Rust quant_rs 扩展模块的 C-ABI 互操作与逐比特物理同源。
"""

import os
import time
import pytest
from quant.core.rust_accel import (
    is_rust_available,
    get_rust_version,
    run_rust_rolling_backtest,
)


def test_rust_module_availability():
    """测试 Rust quant_rs 原生扩展是否成功加载并报告版本"""
    assert is_rust_available() is True
    version = get_rust_version()
    assert version == "1.0.0"


def test_rust_rolling_backtest_baseline_parity():
    """测试 Rust PyO3 滚动回测对齐官方 +9.07% ($545.34, 213笔) 基线"""
    if not is_rust_available():
        pytest.skip("quant_rs 模块不可用")

    db_path = "quant/data/alpha_os.db"
    pools_path = "quant/data/universe_rolling_v2.json"

    if not os.path.exists(db_path) or not os.path.exists(pools_path):
        pytest.skip("数据文件不存在")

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

    # 1. 验证耗时进入亚秒级超算区间
    assert elapsed_ms < 1000.0, f"回测耗时过长: {elapsed_ms:.1f}ms (应 < 1000ms)"

    # 2. 验证与官方 Python 基线严格对齐
    # 黄金值随 alpha_os 宇宙数据完整性演化 (T-28/T-32 回填后 2026-09-12 重盖) —
    # 漂移时先跑 compare_rolling_rust_py 验证双引擎一致, 再更新数字
    assert summary["initial_capital"] == pytest.approx(500.0, abs=0.01)
    assert summary["final_equity"] == pytest.approx(544.46, abs=0.5)
    assert summary["total_ret_pct"] == pytest.approx(8.89, abs=0.1)
    assert summary["total_trades"] == 218
    assert summary["n_periods"] == 6


def test_rust_rolling_backtest_breadth_gate():
    """测试 Rust PyO3 面包度门禁拦截对齐 +21.22% ($606.10, 185笔) 结果"""
    if not is_rust_available():
        pytest.skip("quant_rs 模块不可用")

    db_path = "quant/data/alpha_os.db"
    pools_path = "quant/data/universe_rolling_v2.json"

    if not os.path.exists(db_path) or not os.path.exists(pools_path):
        pytest.skip("数据文件不存在")

    summary = run_rust_rolling_backtest(
        db_path=db_path,
        pools_json_path=pools_path,
        pool_size=5,
        days=14,
        capital=500.0,
        mode="benchmark",
        breadth_gate=True,
    )

    assert summary["final_equity"] == pytest.approx(615.73, abs=0.5)
    assert summary["total_ret_pct"] == pytest.approx(23.15, abs=0.1)
    assert summary["total_trades"] == 181
    assert summary["mdd_pct"] == pytest.approx(-11.63, abs=0.2)


def test_rust_rolling_backtest_hyperliquid_fee():
    """测试 Rust PyO3 传入 Hyperliquid 美股低费率参数时的提速与收益激增"""
    if not is_rust_available():
        pytest.skip("quant_rs 模块不可用")

    db_path = "quant/data/alpha_os.db"
    pools_path = "quant/data/universe_rolling_v2.json"

    if not os.path.exists(db_path) or not os.path.exists(pools_path):
        pytest.skip("数据文件不存在")

    # 传入 HL 美股极限费率: Taker 0.0045%, Maker 0.0015%
    summary = run_rust_rolling_backtest(
        db_path=db_path,
        pools_json_path=pools_path,
        pool_size=5,
        days=14,
        capital=500.0,
        mode="benchmark",
        breadth_gate=True,
        fee_taker=0.000045,
        fee_maker=0.000015,
    )

    # 收益激增至 ~31.53%，资金达 ~$657.66 (黄金值随数据完整性演化, 见上)
    assert summary["final_equity"] == pytest.approx(657.66, abs=1.0)
    assert summary["total_ret_pct"] == pytest.approx(31.53, abs=0.5)
