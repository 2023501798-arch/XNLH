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
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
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
from quant.backtest.pipeline.base import BacktestContext
from quant.backtest.pipeline.provenance import fingerprint


@pytest.fixture(scope='module')
def baseline_inputs(tmp_path_factory):
    """Private snapshots prevent other tests or local tools from changing an input mid-run."""
    source = BacktestContext()
    directory = tmp_path_factory.mktemp('pipeline-baseline')
    paths = {}
    copied = {}
    for role, original in [('ohlcv', source.db_path_ohlcv), ('alpha', source.db_path_alpha),
                           ('universe', source.db_path_universe)]:
        original = Path(original).resolve(strict=True)
        if original not in copied:
            target = directory / f'{role}.db'
            with closing(sqlite3.connect(original.as_uri() + '?mode=ro', uri=True)) as reader:
                with closing(sqlite3.connect(target)) as writer:
                    reader.backup(writer)
            copied[original] = str(target)
        paths[f'db_path_{role}'] = copied[original]
    return paths


def baseline_input_fingerprint(result):
    """Sign evaluated rows and consumed bars; SQLite page layout is not strategy input."""
    return fingerprint({
        'evaluation': result.data_manifest['evaluation'],
        'ohlcv': {symbol: {key: entry[key] for key in ('rows', 'columns', 'sha256')}
                  for symbol, entry in result.data_manifest['ohlcv'].items()},
    })


def test_baseline_signature_tracks_inputs_not_sqlite_layout():
    manifest = {'evaluation': {'rows': 2, 'columns': ['symbol', 'eval_date'], 'sha256': 'eval'},
                'ohlcv': {'XYZ-ARM': {'rows': 200, 'columns': ['close'], 'sha256': 'bars', 'source': '/old.db'}},
                'sources': {'alpha': {'sha256': 'old-sqlite-layout'}}}
    result = SimpleNamespace(data_manifest=manifest)
    original = baseline_input_fingerprint(result)
    changed = deepcopy(manifest)
    changed['sources']['alpha']['sha256'] = 'vacuumed-sqlite-layout'
    changed['ohlcv']['XYZ-ARM']['source'] = '/private-copy.db'
    assert baseline_input_fingerprint(SimpleNamespace(data_manifest=changed)) == original
    changed['ohlcv']['XYZ-ARM']['sha256'] = 'different-bars'
    assert baseline_input_fingerprint(SimpleNamespace(data_manifest=changed)) != original
    changed = deepcopy(manifest)
    changed['evaluation']['sha256'] = 'different-evaluations'
    assert baseline_input_fingerprint(SimpleNamespace(data_manifest=changed)) != original


def test_pipeline_baseline_parity(baseline_inputs):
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
        **baseline_inputs,
    )
    res = engine.run()

    # 1. 验证总账核心指标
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
    # Register a logical input identity only after all unchanged result guards pass.
    assert baseline_input_fingerprint(res) == '02940db659549ad1b56ede812bcae2dd552594c2cb529d2d1ecb785cb35e9fcc', (
        '固定回归快照的实际输入已变化；恢复指定离线快照，不调整收益断言适配新数据。'
    )


def test_pipeline_ablation_passthrough_gate(baseline_inputs):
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
        **baseline_inputs,
    )
    res = engine.run()

    assert res.total_trades == 135
    assert round(res.total_ret_pct, 2) == 22.03
    assert round(res.mdd_pct, 2) == -7.67
    assert round(res.win_rate_pct, 1) == 53.3


def test_pipeline_pluggable_random_universe(baseline_inputs):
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
        **baseline_inputs,
    )
    res = engine.run()
    assert res.initial_capital == 500.0
    assert isinstance(res.final_equity, float)
    assert res.total_trades >= 0
    assert not res.equity_curve.empty


def test_experiment_store_persistence(baseline_inputs):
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
            **baseline_inputs,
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
