"""
BTC Intraday 15m 禁止交易条件

过滤器职责：判断当前市场状态是否允许交易
不负责：入场时机、止损计算

设计原则：
- 宁可错过，不可做错
- 过滤器必须基于已确认的 K 线数据
- 不使用未来数据
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass
from typing import Optional


@dataclass
class FilterState:
    """过滤器状态"""
    allowed: bool           # 是否允许交易
    reason: str             # 禁止原因 (如果 allowed=False)
    atr_ratio: float        # ATR 相对水平
    ema_convergence: bool   # EMA 是否收敛
    whipsaw_count: int      # 连续假突破次数


class IntradayFilter:
    """
    15m 交易过滤器

    检查条件：
    1. 4H 方向是否允许
    2. 15m ATR 是否足够
    3. EMA 是否收敛 (震荡)
    4. 是否有连续假突破
    """

    def __init__(
        self,
        atr_min_threshold: float = 0.005,
        ema_convergence_ratio: float = 0.002,
        whipsaw_limit: int = 3,
    ):
        self.atr_min_threshold = atr_min_threshold
        self.ema_convergence_ratio = ema_convergence_ratio
        self.whipsaw_limit = whipsaw_limit

    def check(
        self,
        df: pd.DataFrame,
        ema_fast: pd.Series,
        ema_slow: pd.Series,
        atr: pd.Series,
        trend_4h: str,
        idx: int,
    ) -> FilterState:
        """
        检查是否允许交易

        Args:
            df: 15m OHLCV DataFrame
            ema_fast: EMA20 Series
            ema_slow: EMA60 Series
            atr: ATR Series
            trend_4h: 4H 方向 ('LONG', 'SHORT', 'FLAT')
            idx: 当前 K 线索引

        Returns:
            FilterState
        """
        if idx < 1:
            return FilterState(False, "insufficient_data", 0, False, 0)

        price = df['close'].iloc[idx]

        # 1. 4H 方向过滤
        if trend_4h == 'FLAT':
            return FilterState(False, "4h_flat", 0, False, 0)

        # 2. ATR 过滤
        atr_val = atr.iloc[idx]
        if pd.isna(atr_val) or atr_val <= 0:
            return FilterState(False, "atr_invalid", 0, False, 0)

        atr_ratio = atr_val / price
        if atr_ratio < self.atr_min_threshold:
            return FilterState(False, "atr_too_low", atr_ratio, False, 0)

        # 3. EMA 收敛过滤 (震荡)
        ema_f = ema_fast.iloc[idx]
        ema_s = ema_slow.iloc[idx]
        if pd.isna(ema_f) or pd.isna(ema_s) or ema_s == 0:
            return FilterState(False, "ema_invalid", atr_ratio, False, 0)

        ema_diff = abs(ema_f - ema_s) / ema_s
        ema_converged = ema_diff < self.ema_convergence_ratio
        if ema_converged:
            return FilterState(False, "ema_convergence", atr_ratio, True, 0)

        # 4. 连续假突破检测
        whipsaw_count = self._count_whipsaws(df, ema_fast, ema_slow, idx)
        if whipsaw_count >= self.whipsaw_limit:
            return FilterState(False, "whipsaw_exceeded", atr_ratio, False, whipsaw_count)

        # 所有条件通过
        return FilterState(True, "", atr_ratio, False, whipsaw_count)

    def _count_whipsaws(
        self,
        df: pd.DataFrame,
        ema_fast: pd.Series,
        ema_slow: pd.Series,
        idx: int,
    ) -> int:
        """
        计算连续假突破次数

        假突破定义：
        - EMA20 穿越 EMA60
        - 下一根 K 线又穿越回来
        """
        count = 0
        lookback = min(10, idx)

        for i in range(idx - lookback + 1, idx + 1):
            if i < 1:
                continue

            curr_fast = ema_fast.iloc[i]
            prev_fast = ema_fast.iloc[i - 1]
            curr_slow = ema_slow.iloc[i]
            prev_slow = ema_slow.iloc[i - 1]

            if pd.isna(curr_fast) or pd.isna(prev_fast):
                continue
            if pd.isna(curr_slow) or pd.isna(prev_slow):
                continue

            # 检测穿越
            crossed_up = prev_fast <= prev_slow and curr_fast > curr_slow
            crossed_down = prev_fast >= prev_slow and curr_fast < curr_slow

            if crossed_up or crossed_down:
                # 检查下一根是否又穿越回来
                if i + 1 <= idx:
                    next_fast = ema_fast.iloc[i + 1]
                    next_slow = ema_slow.iloc[i + 1]
                    if pd.isna(next_fast) or pd.isna(next_slow):
                        continue

                    if crossed_up and next_fast < next_slow:
                        count += 1
                    elif crossed_down and next_fast > next_slow:
                        count += 1

        return count
