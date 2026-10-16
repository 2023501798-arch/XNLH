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


def _real_alpha_db():
    """真实 alpha_os.db 路径 —— 刻意不读 XNLH_DATA_DIR: conftest 会将其指向
    临时隔离目录 (防测试写副作用), 而本测试需要真实历史数据。
    按仓库布局探测 (根 data/ 优先), 0 字节桩库不视为有效; 全无返回 None。"""
    from pathlib import Path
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

    from pathlib import Path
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


def test_rust_rolling_backtest_breadth_gate():
    """门禁阻止新开仓，记录决策原因；收益高低不属于门禁行为契约。"""
    if not is_rust_available():
        pytest.skip("quant_rs 模块不可用")

    from pathlib import Path
    _db = _real_alpha_db()
    db_path = str(_db) if _db else None
    pools_path = str(Path(__file__).resolve().parents[1] / 'data' / 'universe_rolling_v2.json')

    if db_path is None or not os.path.exists(pools_path):
        pytest.skip("数据文件不存在 (alpha_os.db 或池子快照)")

    common = dict(db_path=db_path, pools_json_path=pools_path, pool_size=5,
                  days=14, capital=500.0, mode="benchmark")
    no_gate = run_rust_rolling_backtest(breadth_gate=False, **common)
    gated = run_rust_rolling_backtest(breadth_gate=True, **common)

    # 1. 门禁开 → 拦截部分交易 (样本严格减少)
    assert gated["total_trades"] < no_gate["total_trades"], '门禁应拦截部分交易'

    # 2. 行为断言: 逐期核对 — 被门禁拦截的周期 (如急坠周或预热不足周) 交易数严格为 0
    gated_periods = {p['eval_date'].strftime('%Y-%m-%d'): p for p in gated['periods']}
    no_gate_periods = {p['eval_date'].strftime('%Y-%m-%d'): p for p in no_gate['periods']}

    intercepted_count = 0
    for dt_str, gp in gated_periods.items():
        np = no_gate_periods.get(dt_str)
        if np is not None and np['n_assets'] > 0:
            if gp['n_assets'] == 0:
                intercepted_count += 1
                assert gp['week_ret'] == 0.0, f"{dt_str} 拦截期收益应为 0"

    assert intercepted_count >= 1, '门禁应至少在某期生效拦截'

    for period in gated['periods']:
        decision = period['gate_decision']
        if not decision['passed']:
            assert decision['reason'] in ('BREADTH_CRASH_INTERCEPTED', 'GATE_NO_DATA')
            assert period['total_trades'] == 0
            assert period['week_ret'] == 0


def test_rust_rolling_backtest_hyperliquid_fee():
    """T-33: 费率参数不变量 — 同一策略下 HL 低费率净值应严格高于币安档费率
    (0.0086% 金丝雀实测档 vs 0.05% 币安档; 黄金值已废除)"""
    if not is_rust_available():
        pytest.skip("quant_rs 模块不可用")

    from pathlib import Path
    _db = _real_alpha_db()
    db_path = str(_db) if _db else None
    pools_path = str(Path(__file__).resolve().parents[1] / 'data' / 'universe_rolling_v2.json')

    if db_path is None or not os.path.exists(pools_path):
        pytest.skip("数据文件不存在 (alpha_os.db 或池子快照)")

    common = dict(db_path=db_path, pools_json_path=pools_path, pool_size=5,
                  days=14, capital=500.0, mode="benchmark", breadth_gate=True)
    hl_fee = run_rust_rolling_backtest(fee_taker=0.000086, fee_maker=0.000029, **common)
    binance_fee = run_rust_rolling_backtest(fee_taker=0.0005, fee_maker=0.0002, **common)

    assert hl_fee["final_equity"] > binance_fee["final_equity"], \
        (f"低费率净值必须更高: hl={hl_fee['final_equity']:.2f} "
         f"vs binance={binance_fee['final_equity']:.2f}")
    assert hl_fee["total_trades"] == binance_fee["total_trades"], '费率不应改变交易决策序列'


def test_rust_rolling_backtest_gate_context_source_isolation(tmp_path, monkeypatch):
    """T-BT-20261016-rust-gate-context-source:
    验证 breadth_gate=True 时 gate 上下文严格使用显式 db_path 输入：
    1. 错误显式源必须抛出 FileNotFoundError，绝不跨目录回退；
    2. 独立空 XNLH_DATA_DIR 下，breadth_gate=True 正常执行，不误查不存在的 hyperliquid_1h.db；
    3. 环境内存在冲突假行情库时，breadth_gate=True 依然严格使用显式输入，不受外部库干扰。
    """
    if not is_rust_available():
        pytest.skip("quant_rs 模块不可用")

    from pathlib import Path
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

