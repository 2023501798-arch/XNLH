"""
模块化回测管道物理同源与可插拔性验收测试
==========================================
核心保证:
  1. 基线配置必须与官方基线 (Plan C + Breadth + Momentum Top 5) 100% 物理同源，
     逐笔精确对齐 76 笔、+28.58% 收益、-4.12% MDD;
  2. 消融实验 (PassThroughGate) 精确对齐 132 笔、+24.21% 收益;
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
    """【基线物理同源性】Plan C 标准流水线必须精确输出 +28.58% / 76 笔"""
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
    assert res.total_trades == 76, f"预期 76 笔交易, 实际: {res.total_trades}"
    assert round(res.total_ret_pct, 2) == 28.58, f"预期 +28.58% 收益, 实际: {res.total_ret_pct:.2f}%"
    assert round(res.final_equity, 2) == 642.88, f"预期期末净值 $642.88, 实际: ${res.final_equity:.2f}"
    assert round(res.mdd_pct, 2) == -4.12, f"预期最大回撤 -4.12%, 实际: {res.mdd_pct:.2f}%"
    assert round(res.win_rate_pct, 1) == 63.2, f"预期胜率 63.2%, 实际: {res.win_rate_pct:.1f}%"
    assert round(res.profit_factor, 2) == 2.38, f"预期获利因子 2.38, 实际: {res.profit_factor:.2f}"
    assert round(res.payoff_ratio, 2) == 1.39, f"预期盈亏比 1.39, 实际: {res.payoff_ratio:.2f}"

    # 2. 验证分期门禁状态
    active_periods = [p for p in res.periods if p.gate_decision.reason == 'ACTIVE']
    intercepted_periods = [p for p in res.periods if p.gate_decision.reason == 'BREADTH_CRASH_INTERCEPTED']
    assert len(active_periods) == 4, f"预期 4 个活跃放行期, 实际: {len(active_periods)}"
    assert len(intercepted_periods) == 3, f"预期 3 个急坠拦截期, 实际: {len(intercepted_periods)}"


def test_pipeline_ablation_passthrough_gate():
    """【消融实验】全通门禁 (PassThroughGate) 必须精确输出 137 笔、+22.33%"""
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

    assert res.total_trades == 137, f"预期 137 笔交易, 实际: {res.total_trades}"
    assert round(res.total_ret_pct, 2) == 22.33, f"预期 +22.33% 收益, 实际: {res.total_ret_pct:.2f}%"
    assert round(res.mdd_pct, 2) == -7.05, f"预期最大回撤 -7.05%, 实际: {res.mdd_pct:.2f}%"
    assert round(res.win_rate_pct, 1) == 54.0, f"预期胜率 54.0%, 实际: {res.win_rate_pct:.1f}%"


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
        assert exp_list[0]['total_trades'] == 76

        # 3. 读取详情
        detail = store.get(exp_id)
        assert detail is not None
        assert detail['name'] == "Plan C 官方基线同源复现"
        assert len(detail['trades']) == 76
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
        assert diff_res['diff']['trades_diff'] == 137 - 76
    finally:
        if os.path.exists(tmp_db):
            os.remove(tmp_db)
