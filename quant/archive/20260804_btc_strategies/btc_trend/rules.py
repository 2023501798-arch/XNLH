"""
BTC Trend 信号规则

从 hardening.py 提取的纯决策逻辑。
只负责：给定指标状态 -> 判断是否触发信号。
不关心：资金、仓位、下单、回测循环。

规则来源：Sprint Hardening 1 (strategy_trend_hardened)
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass
from typing import Optional


def calc_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """计算 ATR（与 hardening.py 完全一致）"""
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


@dataclass
class IndicatorState:
    """当前 K 线的指标状态（预计算，避免重复计算）"""
    price: float            # 当前收盘价
    ma_fast: float          # MA20 当前值
    ma_slow: float          # MA100 当前值
    ma_slow_prev: float     # MA100 上一根值（用于检测交叉）
    ma_fast_prev: float     # MA20 上一根值（用于检测交叉）
    daily_ma: float         # MA200 当前值
    atr: float              # ATR 当前值
    ma_slope: float         # MA100 斜率


@dataclass
class TrendRules:
    """
    趋势规则引擎

    纯规则判断，不持有状态。
    每次调用 evaluate() 独立判断，不记忆上一次的信号。
    """

    # 均线参数
    ma_fast_period: int = 20
    ma_slow_period: int = 100
    daily_ma_period: int = 200

    # ATR 参数
    atr_period: int = 14
    atr_mult: float = 3.0

    # 斜率过滤
    slope_lookback: int = 10
    slope_min: float = 0.0

    # 是否使用 ATR trailing exit（可选，默认关闭以匹配 hardening.py）
    use_atr_trailing: bool = False

    def compute_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        预计算所有指标

        返回 DataFrame，包含：
        - ma_fast, ma_slow, daily_ma, atr, ma_slope
        """
        close = df['close']
        ma_fast = close.rolling(self.ma_fast_period).mean()
        ma_slow = close.rolling(self.ma_slow_period).mean()
        daily_ma = close.rolling(self.daily_ma_period).mean()
        atr = calc_atr(df, self.atr_period)

        # MA 斜率：当前值 vs lookback 根前的值
        ma_slow_shifted = ma_slow.shift(self.slope_lookback)
        ma_slope = (ma_slow - ma_slow_shifted) / ma_slow_shifted

        indicators = pd.DataFrame({
            'ma_fast': ma_fast,
            'ma_slow': ma_slow,
            'daily_ma': daily_ma,
            'atr': atr,
            'ma_slope': ma_slope,
        }, index=df.index)

        return indicators

    def get_state(self, df: pd.DataFrame, indicators: pd.DataFrame, idx: int) -> Optional[IndicatorState]:
        """
        获取指定 K 线的指标状态

        Args:
            df: OHLCV DataFrame
            indicators: compute_indicators() 的输出
            idx: K 线索引

        Returns:
            IndicatorState 或 None（数据不足时）
        """
        if idx < 1 or idx >= len(df):
            return None

        # 检查指标是否有效
        required = ['ma_fast', 'ma_slow', 'daily_ma', 'atr', 'ma_slope']
        for col in required:
            if pd.isna(indicators[col].iloc[idx]):
                return None
            if idx < 1:
                return None
            if pd.isna(indicators[col].iloc[idx - 1]):
                return None

        return IndicatorState(
            price=df['close'].iloc[idx],
            ma_fast=indicators['ma_fast'].iloc[idx],
            ma_slow=indicators['ma_slow'].iloc[idx],
            ma_slow_prev=indicators['ma_slow'].iloc[idx - 1],
            ma_fast_prev=indicators['ma_fast'].iloc[idx - 1],
            daily_ma=indicators['daily_ma'].iloc[idx],
            atr=indicators['atr'].iloc[idx],
            ma_slope=indicators['ma_slope'].iloc[idx],
        )

    def check_entry(self, state: IndicatorState) -> Optional[int]:
        """
        检查入场信号

        Args:
            state: 当前 K 线的指标状态

        Returns:
            1 (做多), -1 (做空), None (无信号)

        规则（与 hardening.py 完全一致）：
        1. MA 斜率 > 0（上升趋势）
        2. MA20 上穿 MA100（金叉）或 MA20 下穿 MA100（死叉）
        3. 价格在 MA200 上方（做多）或下方（做空）
        """
        # 斜率过滤
        if state.ma_slope <= self.slope_min:
            return None

        # 做多：MA20 上穿 MA100 + 价格在 MA200 上方
        if (state.ma_fast > state.ma_slow and
            state.ma_fast_prev <= state.ma_slow_prev and
            state.price > state.daily_ma):
            return 1

        # 做空：MA20 下穿 MA100 + 价格在 MA200 下方
        if (state.ma_fast < state.ma_slow and
            state.ma_fast_prev >= state.ma_slow_prev and
            state.price < state.daily_ma):
            return -1

        return None

    def check_exit(self, state: IndicatorState, position: int, entry_price: float,
                   stop_loss: float) -> Optional[str]:
        """
        检查出场信号

        Args:
            state: 当前 K 线的指标状态
            position: 当前持仓方向 (1=多, -1=空)
            entry_price: 入场价
            stop_loss: 当前止损价

        Returns:
            出场原因字符串 或 None（继续持有）

        规则：
        1. MA100 出场（趋势反转）— hardening.py 的原始逻辑
        2. ATR trailing stop — 可选（use_atr_trailing=True 时启用）
        """
        # MA100 出场（与 hardening.py 完全一致）
        if position == 1 and state.price < state.ma_slow:
            return 'ma_cross'
        if position == -1 and state.price > state.ma_slow:
            return 'ma_cross'

        # ATR trailing stop（可选）
        if self.use_atr_trailing:
            if position == 1 and state.price <= stop_loss:
                return 'atr_trailing'
            if position == -1 and state.price >= stop_loss:
                return 'atr_trailing'

        return None

    def update_stop_loss(self, state: IndicatorState, position: int,
                         current_stop: float, entry_price: float) -> float:
        """
        更新跟踪止损

        Args:
            state: 当前 K 线的指标状态
            position: 持仓方向
            current_stop: 当前止损价
            entry_price: 入场价

        Returns:
            新的止损价（只往上移，不往下移）

        规则：
        - 多头：新止损 = price - ATR * mult，只能上移
        - 空头：新止损 = price + ATR * mult，只能下移
        """
        if not self.use_atr_trailing:
            return current_stop

        if state.atr <= 0:
            return current_stop

        if position == 1:
            new_stop = state.price - state.atr * self.atr_mult
            return max(current_stop, new_stop)
        elif position == -1:
            new_stop = state.price + state.atr * self.atr_mult
            return min(current_stop, new_stop)

        return current_stop
