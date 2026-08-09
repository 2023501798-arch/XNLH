"""
BTC Intraday 15m 入场逻辑

三种入场方式：
A. EMA20 回踩 (主策略)
B. 突破回测 (breakout retest)
C. ATR 压缩扩张 (vol expansion)

设计原则：
- 每种入场独立判断
- 返回标准化的入场信号
- 不持有状态，每次调用独立判断
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass
from typing import Optional


@dataclass
class EntrySignal:
    """入场信号"""
    triggered: bool         # 是否触发
    entry_type: str         # 入场类型: 'pullback', 'breakout', 'vol_expansion'
    direction: int          # 方向: 1 (多), -1 (空), 0 (无)
    stop_loss: float        # 止损价
    reason: str             # 入场原因


class EntryRules:
    """
    15m 入场规则引擎

    三种入场方式独立判断，互不干扰
    """

    def __init__(
        self,
        pullback_threshold: float = 0.002,
        pullback_wick_ratio: float = 0.6,
        breakout_lookback: int = 20,
        retest_tolerance: float = 0.001,
        atr_compression_period: int = 20,
        atr_compression_ratio: float = 0.7,
        atr_expansion_ratio: float = 1.2,
        atr_mult_sl: float = 2.0,
    ):
        self.pullback_threshold = pullback_threshold
        self.pullback_wick_ratio = pullback_wick_ratio
        self.breakout_lookback = breakout_lookback
        self.retest_tolerance = retest_tolerance
        self.atr_compression_period = atr_compression_period
        self.atr_compression_ratio = atr_compression_ratio
        self.atr_expansion_ratio = atr_expansion_ratio
        self.atr_mult_sl = atr_mult_sl

    def check_pullback(
        self,
        df: pd.DataFrame,
        ema_fast: pd.Series,
        atr: pd.Series,
        trend_4h: str,
        idx: int,
    ) -> EntrySignal:
        """
        A. EMA20 回踩入场

        条件：
        1. 价格接近 EMA20 (within threshold)
        2. 出现止跌 K (lower wick for long, upper wick for short)
        3. 方向与 4H 一致
        """
        if idx < 1:
            return EntrySignal(False, 'pullback', 0, 0, '')

        price = df['close'].iloc[idx]
        low = df['low'].iloc[idx]
        high = df['high'].iloc[idx]
        open_p = df['open'].iloc[idx]

        ema = ema_fast.iloc[idx]
        atr_val = atr.iloc[idx]

        if pd.isna(ema) or pd.isna(atr_val) or atr_val <= 0:
            return EntrySignal(False, 'pullback', 0, 0, '')

        # 计算价格与 EMA 的距离
        distance = (price - ema) / ema

        if trend_4h == 'LONG':
            # 做多：价格回踩到 EMA20 附近
            if abs(distance) > self.pullback_threshold:
                return EntrySignal(False, 'pullback', 0, 0, '')

            # 检查止跌 K (下影线)
            candle_range = high - low
            if candle_range == 0:
                return EntrySignal(False, 'pullback', 0, 0, '')

            lower_wick = min(open_p, price) - low
            wick_ratio = lower_wick / candle_range

            if wick_ratio < self.pullback_wick_ratio:
                return EntrySignal(False, 'pullback', 0, 0, '')

            stop_loss = price - atr_val * self.atr_mult_sl
            return EntrySignal(True, 'pullback', 1, stop_loss,
                             f"EMA20 pullback LONG, wick={wick_ratio:.2f}")

        elif trend_4h == 'SHORT':
            # 做空：价格反弹到 EMA20 附近
            if abs(distance) > self.pullback_threshold:
                return EntrySignal(False, 'pullback', 0, 0, '')

            # 检查止跌 K (上影线)
            candle_range = high - low
            if candle_range == 0:
                return EntrySignal(False, 'pullback', 0, 0, '')

            upper_wick = high - max(open_p, price)
            wick_ratio = upper_wick / candle_range

            if wick_ratio < self.pullback_wick_ratio:
                return EntrySignal(False, 'pullback', 0, 0, '')

            stop_loss = price + atr_val * self.atr_mult_sl
            return EntrySignal(True, 'breakout', -1, stop_loss,
                             f"EMA20 pullback SHORT, wick={wick_ratio:.2f}")

        return EntrySignal(False, 'pullback', 0, 0, '')

    def check_breakout(
        self,
        df: pd.DataFrame,
        atr: pd.Series,
        trend_4h: str,
        idx: int,
    ) -> EntrySignal:
        """
        B. 突破回测入场

        条件：
        1. 突破前高/前低
        2. 回踩确认不破
        3. 方向与 4H 一致
        """
        if idx < self.breakout_lookback + 1:
            return EntrySignal(False, 'breakout', 0, 0, '')

        price = df['close'].iloc[idx]
        prev_price = df['close'].iloc[idx - 1]
        atr_val = atr.iloc[idx]

        if pd.isna(atr_val) or atr_val <= 0:
            return EntrySignal(False, 'breakout', 0, 0, '')

        # 计算前高/前低
        lookback_start = max(0, idx - self.breakout_lookback)
        recent_high = df['high'].iloc[lookback_start:idx].max()
        recent_low = df['low'].iloc[lookback_start:idx].min()

        tolerance = price * self.retest_tolerance

        if trend_4h == 'LONG':
            # 做多：突破前高后回踩确认
            if prev_price > recent_high and price >= recent_high - tolerance:
                stop_loss = price - atr_val * self.atr_mult_sl
                return EntrySignal(True, 'breakout', 1, stop_loss,
                                 f"Breakout retest LONG, prev_high={recent_high:.2f}")

        elif trend_4h == 'SHORT':
            # 做空：突破前低后回踩确认
            if prev_price < recent_low and price <= recent_low + tolerance:
                stop_loss = price + atr_val * self.atr_mult_sl
                return EntrySignal(True, 'breakout', -1, stop_loss,
                                 f"Breakout retest SHORT, prev_low={recent_low:.2f}")

        return EntrySignal(False, 'breakout', 0, 0, '')

    def check_vol_expansion(
        self,
        df: pd.DataFrame,
        atr: pd.Series,
        trend_4h: str,
        idx: int,
    ) -> EntrySignal:
        """
        C. ATR 压缩扩张入场

        条件：
        1. ATR 低于均值 (压缩)
        2. 突然放量突破 (扩张)
        3. 方向与 4H 一致
        """
        if idx < self.atr_compression_period + 1:
            return EntrySignal(False, 'vol_expansion', 0, 0, '')

        price = df['close'].iloc[idx]
        prev_price = df['close'].iloc[idx - 1]
        atr_val = atr.iloc[idx]

        if pd.isna(atr_val) or atr_val <= 0:
            return EntrySignal(False, 'vol_expansion', 0, 0, '')

        # 计算 ATR 均值
        atr_mean = atr.iloc[idx - self.atr_compression_period:idx].mean()
        if pd.isna(atr_mean) or atr_mean == 0:
            return EntrySignal(False, 'vol_expansion', 0, 0, '')

        # 检查是否从压缩状态扩张
        prev_atr = atr.iloc[idx - 1]
        if pd.isna(prev_atr):
            return EntrySignal(False, 'vol_expansion', 0, 0, '')

        was_compressed = prev_atr < atr_mean * self.atr_compression_ratio
        is_expanding = atr_val > atr_mean * self.atr_expansion_ratio

        if not (was_compressed and is_expanding):
            return EntrySignal(False, 'vol_expansion', 0, 0, '')

        # 检查价格方向
        price_change = (price - prev_price) / prev_price

        if trend_4h == 'LONG' and price_change > 0:
            stop_loss = price - atr_val * self.atr_mult_sl
            return EntrySignal(True, 'vol_expansion', 1, stop_loss,
                             f"Vol expansion LONG, ATR ratio={atr_val/atr_mean:.2f}")

        elif trend_4h == 'SHORT' and price_change < 0:
            stop_loss = price + atr_val * self.atr_mult_sl
            return EntrySignal(True, 'vol_expansion', -1, stop_loss,
                             f"Vol expansion SHORT, ATR ratio={atr_val/atr_mean:.2f}")

        return EntrySignal(False, 'vol_expansion', 0, 0, '')
