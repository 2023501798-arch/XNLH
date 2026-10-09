"""
环境门禁阶段算子集合 (Gate Operators)
=====================================
提供生产同源的面包度急坠门禁、全通消融对照门禁及自定义阈值门禁。
"""
from typing import List, Optional
import pandas as pd

from quant.backtest.pipeline.base import BaseGateOperator, BacktestContext
from quant.backtest.pipeline.types import UniverseAsset, GateDecision


class BreadthGateOperator(BaseGateOperator):
    """【生产同源】全市场面包度急坠门禁算子

    基于全市场站上 20 日均线标的比例与急坠周期扫描，
    若轮换日处于见顶急坠态，立即执行强制空仓拦截，规避系统性下行贝塔。
    """

    def __init__(self, db_path_alpha: Optional[str] = None):
        self._db_path_alpha = db_path_alpha

    @property
    def name(self) -> str:
        return "BreadthGate(0.50_DropGuard)"

    def evaluate(
        self,
        eval_date: pd.Timestamp,
        universe: List[UniverseAsset],
        context: BacktestContext,
    ) -> GateDecision:
        # 1. 资产池为空时直接不通过
        if not universe:
            return GateDecision(
                passed=False,
                reason="NO_DATA",
                metadata={"detail": "资产池为空"},
            )

        # 2. 上下文懒加载面包度扫描周期
        if context.breadth_cycles is None:
            from quant.scripts.check_breadth import load_breadth, scan_cycles
            alpha_db = self._db_path_alpha or context.db_path_alpha or context.db_path_ohlcv
            try:
                b_seq, ref_seq, _, _ = load_breadth(alpha_db)
                if not b_seq.empty:
                    context.breadth_cycles = scan_cycles(b_seq, ref_seq)
                else:
                    context.breadth_cycles = []
            except Exception as e:
                # 无法加载时降级放行并记录告警
                return GateDecision(
                    passed=True,
                    reason="GATE_ERROR_FALLTHROUGH",
                    metadata={"error": str(e)},
                )

        # 3. 若无有效扫描周期，放行
        if not context.breadth_cycles:
            return GateDecision(passed=True, reason="ACTIVE", metadata={"detail": "无活跃周期"})

        # 4. 判定 eval_date 当日所处状态
        from quant.scripts.check_breadth import state_asof
        ed_naive = pd.Timestamp(eval_date).tz_localize(None).normalize()
        st = state_asof(context.breadth_cycles, ed_naive)

        if st is not None:
            trig_date = st['trigger'].strftime('%Y-%m-%d') if hasattr(st['trigger'], 'strftime') else str(st['trigger'])
            return GateDecision(
                passed=False,
                reason="BREADTH_CRASH_INTERCEPTED",
                metadata={"trigger_date": trig_date, "state": st},
            )

        return GateDecision(passed=True, reason="ACTIVE")


class PassThroughGateOperator(BaseGateOperator):
    """【消融对照组】全通门禁算子

    无论外部宏观环境如何，恒定放行所有交易，用于消融实验衡量风控门禁贡献的超额净收益与回撤保护度。
    """

    @property
    def name(self) -> str:
        return "PassThroughGate"

    def evaluate(
        self,
        eval_date: pd.Timestamp,
        universe: List[UniverseAsset],
        context: BacktestContext,
    ) -> GateDecision:
        if not universe:
            return GateDecision(passed=False, reason="NO_DATA", metadata={"detail": "资产池为空"})
        return GateDecision(passed=True, reason="PASSTHROUGH")
