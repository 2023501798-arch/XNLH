"""
环境门禁阶段算子集合 (Gate Operators)
=====================================
提供按历史行情重建的面包度急坠门禁与全通消融对照门禁。
"""
import os
from typing import List, Optional
import pandas as pd

from quant.backtest.pipeline.base import BaseGateOperator, BacktestContext
from quant.backtest.pipeline.types import UniverseAsset, GateDecision


# Delisted symbols would otherwise stay in the coverage denominator and block the gate for good.
DEAD_AFTER_DAYS = 7


class BreadthGateOperator(BaseGateOperator):
    """按决策前已收盘行情重建的全市场面包度门禁。

    基于全市场站上 20 日均线标的比例与急坠周期扫描，
    不使用今天的标的快照追判过去；不能据此声称复现了历史生产状态。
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

        from quant.scripts.check_breadth import load_breadth, scan_cycles, state_asof
        ed = pd.to_datetime(eval_date, utc=True)
        ed_naive = ed.tz_localize(None).normalize()
        alpha_db = self._db_path_alpha or context.db_path_alpha
        if not alpha_db:
            target = os.path.join(context.data_dir, 'alpha_os.db') if context.data_dir else 'alpha_os.db'
            raise RuntimeError(f'门禁输入无效: source={target}, asof={ed.isoformat()}: alpha 数据库未配置或不存在')
        # 按决策时刻缓存截断后的序列，不能从全历史扫描结果判断过去。
        cache = context.extra.setdefault('breadth_asof', {})
        key = (str(alpha_db), ed.isoformat())
        if key not in cache:
            try:
                # Reconstructed daily closes are available from the following UTC day.
                b_seq, ref_seq, n_elig, data_end = load_breadth(alpha_db, asof=ed.normalize(), align_universe=False,
                                                                dead_after_days=DEAD_AFTER_DAYS)
                expected_day = ed_naive - pd.Timedelta(days=1)
                if b_seq.empty or b_seq.index[-1] != expected_day:
                    return GateDecision(False, 'GATE_NO_DATA', {'asof': ed.isoformat(), 'data_end': data_end})
                metrics = {'asof': ed.isoformat(), 'data_end': data_end,
                           'source_policy': 'historical-bars-universe', 'sampling': 'previous-complete-utc-day',
                           'breadth': float(b_seq.iloc[-1]), 'eligible_symbols': int(n_elig.iloc[-1]),
                           'reference': None if pd.isna(ref_seq.iloc[-1]) else float(ref_seq.iloc[-1])}
                cache[key] = (scan_cycles(b_seq, ref_seq), bool(pd.isna(ref_seq.iloc[-1])), metrics)
            except Exception as exc:
                raise RuntimeError(f'门禁输入无效: source={alpha_db}, asof={ed.isoformat()}: {exc}') from exc
        cycles, ref_insufficient, metrics = cache[key]
        st = state_asof(cycles, ed_naive)

        if st is not None:
            trig_date = st['trigger'].strftime('%Y-%m-%d') if hasattr(st['trigger'], 'strftime') else str(st['trigger'])
            return GateDecision(
                passed=False,
                reason="BREADTH_CRASH_INTERCEPTED",
                metadata={**metrics, "trigger_date": trig_date, "state": st},
            )

        metadata = {'warmup_lookback': 'insufficient'} if ref_insufficient else {}
        metadata.update(metrics)
        return GateDecision(passed=True, reason="ACTIVE", metadata=metadata)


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
