"""
BTC Trend Strategy v1

基于 hardening.py 的加固版趋势策略。
从 Sprint Hardening 1 提取，保持参数和逻辑不变。

职责：输入 OHLCV -> 输出 Signal。
规则逻辑全部委托给 rules.py。
"""

import pandas as pd
from typing import Optional

from strategies.base import BaseStrategy, Signal, Direction
from .rules import TrendRules
from .config import (
    MA_FAST, MA_SLOW, DAILY_MA,
    ATR_PERIOD, ATR_MULT,
    SLOPE_LOOKBACK, SLOPE_MIN,
    USE_ATR_TRAILING,
)


class BTCTrendStrategy(BaseStrategy):
    """
    BTC 趋势策略 v1

    职责：输入 OHLCV，输出 Signal。
    不关心杠杆、仓位、下单、资金。

    信号逻辑委托给 TrendRules。
    """

    def __init__(
        self,
        ma_fast: int = MA_FAST,
        ma_slow: int = MA_SLOW,
        daily_ma: int = DAILY_MA,
        atr_period: int = ATR_PERIOD,
        atr_mult: float = ATR_MULT,
        slope_lookback: int = SLOPE_LOOKBACK,
        slope_min: float = SLOPE_MIN,
        use_atr_trailing: bool = USE_ATR_TRAILING,
    ):
        self._rules = TrendRules(
            ma_fast_period=ma_fast,
            ma_slow_period=ma_slow,
            daily_ma_period=daily_ma,
            atr_period=atr_period,
            atr_mult=atr_mult,
            slope_lookback=slope_lookback,
            slope_min=slope_min,
            use_atr_trailing=use_atr_trailing,
        )

    def name(self) -> str:
        return "BTC_Trend_v1"

    def warmup_bars(self) -> int:
        return max(self._rules.ma_slow_period, self._rules.daily_ma_period) + self._rules.slope_lookback

    @property
    def rules(self) -> TrendRules:
        """暴露 rules 供测试和批量扫描使用"""
        return self._rules

    def generate_all(self, df: pd.DataFrame) -> pd.Series:
        """
        批量生成信号（向量化，回测/优化用）

        指标只算一次，逐 bar 只做规则判断。
        比默认的逐 bar generate() 快 ~100x。
        """
        signal = pd.Series(0, index=df.index, dtype=int)
        warmup = self.warmup_bars()

        if len(df) < warmup:
            return signal

        # 指标只算一次
        indicators = self._rules.compute_indicators(df)

        for i in range(warmup, len(df)):
            state = self._rules.get_state(df, indicators, i)
            if state is None:
                continue
            direction = self._rules.check_entry(state)
            if direction is not None:
                signal.iloc[i] = direction

        return signal

    def generate(self, df: pd.DataFrame) -> Optional[Signal]:
        """
        生成信号

        Args:
            df: OHLCV DataFrame，index=时间戳，columns=[open, high, low, close, vol]
                最后一行是当前 K 线（已收盘）

        Returns:
            Signal 或 None（无信号）

        注意：
        - 信号基于当前 K 线收盘数据生成
        - 入场价由执行层决定（下一根 K 线开盘价）
        - 策略不计算入场价
        - 不设 take_profit（趋势策略不限制上涨）
        """
        if len(df) < self.warmup_bars():
            return None

        # 预计算指标
        indicators = self._rules.compute_indicators(df)
        idx = len(df) - 1

        # 获取当前状态
        state = self._rules.get_state(df, indicators, idx)
        if state is None:
            return None

        # 检查入场信号
        direction = self._rules.check_entry(state)
        if direction is None:
            return None

        # 构造 Signal
        if direction == 1:
            stop_loss = state.price - state.atr * self._rules.atr_mult
            reason = (f"MA{self._rules.ma_fast_period} cross MA{self._rules.ma_slow_period}, "
                      f"price > MA{self._rules.daily_ma_period}")
        else:
            stop_loss = state.price + state.atr * self._rules.atr_mult
            reason = (f"MA{self._rules.ma_fast_period} cross below MA{self._rules.ma_slow_period}, "
                      f"price < MA{self._rules.daily_ma_period}")

        return Signal(
            direction=Direction.LONG if direction == 1 else Direction.SHORT,
            reason=reason,
            confidence=0.0,
            stop_loss=stop_loss,
            take_profit=0.0,  # 趋势策略不限制上涨
        )
