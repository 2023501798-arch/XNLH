"""
开仓信号阶段算子集合 (Signal Operators)
=======================================
提供生产同源的 Breakout 突破信号生成算子及自定义函数算子。
"""
from typing import Callable, Optional, Dict, Any
import pandas as pd

from quant.backtest.pipeline.base import BaseSignalOperator, BacktestContext
from quant.backtest.presets import BREAKOUT_V20_SIGNAL
from quant.trading.signal_builder import build_breakout_opening_signal


class BreakoutSignalOperator(BaseSignalOperator):
    """【生产同源】双模式突破开仓信号算子 (Mode B 纯突破，退役插针 Mode A)

    参数包含: hold_hours=3, wick_threshold=0.38, body_threshold=0.55, enable_sweep=False。
    输出包含 signal (-1/0/1) 及动态结构止损价格 sl_price。
    """

    def __init__(self, **params):
        self.params: Dict[str, Any] = {**BREAKOUT_V20_SIGNAL, **params}

    @property
    def name(self) -> str:
        h = self.params.get('hold_hours', 3)
        w = self.params.get('wick_threshold', 0.38)
        b = self.params.get('body_threshold', 0.55)
        sw = int(bool(self.params.get('enable_sweep', False)))
        return f"BreakoutSignal(h={h},w={w},b={b},sw={sw})"

    def generate(
        self,
        symbol: str,
        ohlcv_window: pd.DataFrame,
        context: BacktestContext,
    ) -> Optional[pd.DataFrame]:
        if ohlcv_window.empty or len(ohlcv_window) < 10:
            return None

        # 归一化标的名称 (去掉 USDT)
        base_s = symbol.replace('USDT', '').strip().upper()
        df = ohlcv_window.copy()
        df['symbol'] = base_s

        # 生产同源物理函数
        sig_df = build_breakout_opening_signal(base_s, df, **self.params)
        if sig_df is None or len(sig_df) < 10:
            return None

        return sig_df


class CustomSignalOperator(BaseSignalOperator):
    """自定义信号算子 (接收外部 Callable)"""

    def __init__(self, func: Callable[[str, pd.DataFrame, BacktestContext], Optional[pd.DataFrame]], name: str = "CustomSignal"):
        self._func = func
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def generate(
        self,
        symbol: str,
        ohlcv_window: pd.DataFrame,
        context: BacktestContext,
    ) -> Optional[pd.DataFrame]:
        return self._func(symbol, ohlcv_window, context)
