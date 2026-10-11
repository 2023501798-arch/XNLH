"""
模块化回测管道物理同源与可插拔性验收测试
==========================================
核心保证:
  1. 修正因果时序后的固定本地快照回归，不把历史 +28.58% 强行作为新口径目标;
  2. 消融实验使用相同快照、信号和资金聚合口径;
  3. 算子自由插拔 (RandomUniverse 等) 零报错驱动;
  4. 实验持久化台账 (ExperimentStore) 完整落库与比对。
"""
import os
import tempfile
import pytest
import numpy as np

from quant.backtest.pipeline import (
    PipelineBacktestEngine,
    ExperimentStore,
    MomentumV2UniverseOperator,
    RandomUniverseOperator,
    BreadthGateOperator,
    PassThroughGateOperator,
    BreakoutSignalOperator,
    PlanCExitOperator,
)


def test_pipeline_baseline_parity():
    """T-BT-01 当前快照的保守因果回放；正式历史基线不在此重新定档。"""
    engine = PipelineBacktestEngine(
        universe=MomentumV2UniverseOperator(min_evals=2),
        gate=BreadthGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(),
        initial_capital=500.0,
        pool_size=5,
        forward_days=14,
        rotation_days=14,
    )
    res = engine.run()

    # 1. 验证总账核心指标
    assert res.data_manifest['sources']['alpha']['sha256'] == '439a49b6321c80db8941c794b66cba00e0146dc0c840fd797c511b056e3f37c5'
    assert res.data_manifest['sources']['universe']['sha256'] == '647a2185233dbd36694c80d2047e142ff4c6687764d3a00b2584f31f05d0a168'
    assert res.total_trades == 96
    assert round(res.total_ret_pct, 2) == 26.95
    assert round(res.final_equity, 2) == 634.75
    assert round(res.mdd_pct, 2) == -4.26
    assert round(res.win_rate_pct, 1) == 57.3
    assert round(res.profit_factor, 2) == 2.10
    assert round(res.payoff_ratio, 2) == 1.57

    # 2. 验证分期门禁状态
    active_periods = [p for p in res.periods if p.gate_decision.reason == 'ACTIVE']
    intercepted_periods = [p for p in res.periods if p.gate_decision.reason == 'BREADTH_CRASH_INTERCEPTED']
    assert len(active_periods) == 5, f"预期 5 个活跃放行期, 实际: {len(active_periods)}"
    assert len(intercepted_periods) == 2
    assert len([p for p in res.periods if p.gate_decision.reason == 'GATE_NO_DATA']) == 0


def test_pipeline_ablation_passthrough_gate():
    """同一快照的新口径全通消融：135 笔、+22.03%。"""
    engine = PipelineBacktestEngine(
        universe=MomentumV2UniverseOperator(min_evals=2),
        gate=PassThroughGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(),
        initial_capital=500.0,
        pool_size=5,
        forward_days=14,
        rotation_days=14,
    )
    res = engine.run()

    assert res.total_trades == 135
    assert round(res.total_ret_pct, 2) == 22.03
    assert round(res.mdd_pct, 2) == -7.67
    assert round(res.win_rate_pct, 1) == 53.3


def test_pipeline_pluggable_random_universe():
    """【乐高式插拔测试】随机选股对照组可顺畅运行产出结果"""
    engine = PipelineBacktestEngine(
        universe=RandomUniverseOperator(seed=42),
        gate=BreadthGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(),
        initial_capital=500.0,
        pool_size=5,
        forward_days=14,
        rotation_days=14,
    )
    res = engine.run()
    assert res.initial_capital == 500.0
    assert isinstance(res.final_equity, float)
    assert res.total_trades >= 0
    assert not res.equity_curve.empty


def test_experiment_store_persistence():
    """【实验台账入库测试】结果落库、列表查询、详情读取及差分对比"""
    with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
        tmp_db = f.name

    try:
        store = ExperimentStore(db_path=tmp_db)

        # 构造一份回测结果
        engine = PipelineBacktestEngine(
            universe=MomentumV2UniverseOperator(min_evals=2),
            gate=BreadthGateOperator(),
            signal=BreakoutSignalOperator(),
            exit=PlanCExitOperator(),
            initial_capital=500.0,
            pool_size=5,
        )
        res = engine.run()

        # 1. 保存实验
        exp_id = store.save(res, name="Plan C 官方基线同源复现", description="标准四阶段算子管道测试")
        assert exp_id.startswith("EXP-")

        # 2. 查询列表
        exp_list = store.list_experiments()
        assert len(exp_list) == 1
        assert exp_list[0]['id'] == exp_id
        assert exp_list[0]['total_trades'] == 96

        # 3. 读取详情
        detail = store.get(exp_id)
        assert detail is not None
        assert detail['name'] == "Plan C 官方基线同源复现"
        assert len(detail['trades']) == 96
        assert len(detail['equity_curve']) > 0

        # 4. 对比功能
        comp_engine = PipelineBacktestEngine(
            universe=MomentumV2UniverseOperator(min_evals=2),
            gate=PassThroughGateOperator(),
            signal=BreakoutSignalOperator(),
            exit=PlanCExitOperator(),
            initial_capital=500.0,
            pool_size=5,
        )
        comp_res = comp_engine.run()
        exp_id_comp = store.save(comp_res, name="消融对照组 (无门禁)")

        diff_res = store.compare(exp_id, exp_id_comp)
        assert 'diff' in diff_res
        assert diff_res['diff']['trades_diff'] == comp_res.total_trades - res.total_trades
    finally:
        if os.path.exists(tmp_db):
            os.remove(tmp_db)
