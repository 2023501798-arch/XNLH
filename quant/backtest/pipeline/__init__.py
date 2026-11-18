"""
标准化可插拔回测管道 (Modular Backtest Pipeline)
==============================================
四阶段算子管道架构:
  1. UniverseOperator (选池)
  2. GateOperator (宏观环境与波动门禁)
  3. SignalOperator (开仓信号生成)
  4. ExitOperator (出场管理状态机)
"""
from quant.backtest.pipeline.types import (
    UniverseAsset,
    GateDecision,
    BacktestTrade,
    SignalEvent,
    PeriodResult,
    BacktestResult,
)
from quant.backtest.pipeline.base import (
    BacktestContext,
    BaseUniverseOperator,
    BaseGateOperator,
    BaseSignalOperator,
    BaseExitOperator,
)
from quant.backtest.pipeline.engine import PipelineBacktestEngine
from quant.backtest.pipeline.storage import ExperimentStore
from quant.backtest.pipeline.reporter import BacktestReporter, OFFICIAL_BASELINE
from quant.backtest.pipeline.operators import (
    MomentumV2UniverseOperator,
    RandomUniverseOperator,
    StaticUniverseOperator,
    AtrUniverseOperator,
    BreadthGateOperator,
    PassThroughGateOperator,
    BreakoutSignalOperator,
    CustomSignalOperator,
    PlanCExitOperator,
    GenericSLTPExitOperator,
    DualResolutionExitOperator,
    simulate_dual_resolution_rust,
)

__all__ = [
    'UniverseAsset',
    'GateDecision',
    'BacktestTrade',
    'SignalEvent',
    'PeriodResult',
    'BacktestResult',
    'BacktestContext',
    'BaseUniverseOperator',
    'BaseGateOperator',
    'BaseSignalOperator',
    'BaseExitOperator',
    'PipelineBacktestEngine',
    'ExperimentStore',
    'BacktestReporter',
    'OFFICIAL_BASELINE',
    'MomentumV2UniverseOperator',
    'RandomUniverseOperator',
    'StaticUniverseOperator',
    'AtrUniverseOperator',
    'BreadthGateOperator',
    'PassThroughGateOperator',
    'BreakoutSignalOperator',
    'CustomSignalOperator',
    'PlanCExitOperator',
    'GenericSLTPExitOperator',
    'DualResolutionExitOperator',
    'simulate_dual_resolution_rust',
]
