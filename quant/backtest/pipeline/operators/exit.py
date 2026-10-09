"""
出场管理阶段算子集合 (Exit Operators)
=====================================
提供生产同源的 Plan C (1.5% BE + 1.5% Trailing) 状态机及通用 SL/TP 状态机包装。
"""
import copy
from typing import Dict, List, Optional, Tuple, Any
import pandas as pd

from quant.backtest.pipeline.base import BaseExitOperator
from quant.backtest.engine import SLTPEngine
from quant.backtest.presets import BREAKOUT_V20


class PlanCExitOperator(BaseExitOperator):
    """【生产同源】Plan C 三段式保本与移动止损出场状态机

    机制:
      - 启动门槛: 最高浮盈 >= 1.5% 启动保本锁 (be_threshold=0.015, be_buffer=0.002)
      - 移动止损: trailing_sl = 1.5%
      - 动态硬止损: 结构极值止损 (兜底 3%)
      - 保险止盈: take_profit = 8%
      - 超时离场: 3 根 1H K 线 (3 小时)
      - 分腿真实费率: Taker 0.000086, Maker 0.000029, 滑点 0.0002, 止损劣价 3x 放大
    """

    def __init__(
        self,
        be_threshold: float = 0.015,
        be_buffer: float = 0.002,
        trailing_sl: float = 0.015,
        take_profit: float = 0.08,
        fee_taker: float = 0.000086,
        fee_maker: float = 0.000029,
        slippage: float = 0.0002,
        stop_slippage_mult: float = 3.0,
        max_hold: int = 3,
    ):
        self.params: Dict[str, Any] = copy.deepcopy(BREAKOUT_V20)
        self.params.update({
            'be_threshold': be_threshold,
            'be_buffer': be_buffer,
            'trailing_sl': trailing_sl,
            'take_profit': take_profit,
            'fee_taker': fee_taker,
            'fee_maker': fee_maker,
            'slippage': slippage,
            'stop_slippage_mult': stop_slippage_mult,
            'max_hold': max_hold,
        })
        self._be_th = be_threshold
        self._ts = trailing_sl

    @property
    def name(self) -> str:
        return f"PlanCExit(BE={self._be_th*100:.1f}%,TS={self._ts*100:.1f}%)"

    def simulate(
        self,
        df_window: pd.DataFrame,
        signal_series: pd.Series,
        sl_prices: Optional[pd.Series] = None,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], pd.Series]:
        engine = SLTPEngine(**self.params)
        stats, trades, eq = engine.run(
            df=df_window,
            signal=signal_series,
            sl_prices=sl_prices,
        )
        return stats, trades, eq


class GenericSLTPExitOperator(BaseExitOperator):
    """通用 SLTPEngine 参数化出场算子"""

    def __init__(self, **engine_kwargs):
        self.params: Dict[str, Any] = {**BREAKOUT_V20, **engine_kwargs}

    @property
    def name(self) -> str:
        sl = self.params.get('fixed_sl', 0.03)
        tp = self.params.get('take_profit', 0.08)
        return f"GenericSLTP(SL={sl*100:.1f}%,TP={tp*100:.1f}%)"

    def simulate(
        self,
        df_window: pd.DataFrame,
        signal_series: pd.Series,
        sl_prices: Optional[pd.Series] = None,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], pd.Series]:
        engine = SLTPEngine(**self.params)
        return engine.run(
            df=df_window,
            signal=signal_series,
            sl_prices=sl_prices,
        )
