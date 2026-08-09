"""
BTC Intraday 15m 执行层策略

定位：执行器，不是预测器
在 4H 方向允许的前提下，寻找更优入场点

用法:
    from strategies.btc_intraday import BTCIntradayStrategy
    from strategies.btc_trend import BTCTrendStrategy

    # 4H 方向
    trend_4h = BTCTrendStrategy()

    # 15m 执行
    intraday = BTCIntradayStrategy()
    intraday.set_trend_4h('LONG')  # 或从 4H 策略获取
    signal = intraday.generate(df_15m)
"""

import pandas as pd
from typing import Optional

from strategies.base import BaseStrategy, Signal, Direction
from .entry import EntryRules
from .filter import IntradayFilter
from .config import (
    EMA_FAST, EMA_SLOW, ATR_PERIOD, ATR_MULT_SL, ATR_MULT_TP,
    PULLBACK_THRESHOLD, PULLBACK_WICK_RATIO,
    BREAKOUT_LOOKBACK, RETEST_TOLERANCE,
    ATR_COMPRESSION_PERIOD, ATR_COMPRESSION_RATIO, ATR_EXPANSION_RATIO,
    ATR_MIN_THRESHOLD, EMA_CONVERGENCE_RATIO, WHIPSAW_COUNT_LIMIT,
)


def _calc_ema(series: pd.Series, period: int) -> pd.Series:
    """计算 EMA"""
    return series.ewm(span=period, adjust=False).mean()


def _calc_atr(df: pd.DataFrame, period: int) -> pd.Series:
    """计算 ATR"""
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


class BTCIntradayStrategy(BaseStrategy):
    """
    BTC 15m 执行层策略

    职责：在 4H 方向允许的前提下，寻找更优入场点
    不负责：趋势判断、资金管理、下单执行

    入场逻辑 (3选1):
    A. EMA20 回踩 (主策略)
    B. 突破回测 (breakout retest)
    C. ATR 压缩扩张 (vol expansion)

    禁止交易条件:
    - 4H = FLAT
    - 15m ATR 太低
    - EMA 收敛 (震荡)
    - 连续假突破
    """

    def __init__(
        self,
        trend_4h: str = 'FLAT',
        ema_fast: int = EMA_FAST,
        ema_slow: int = EMA_SLOW,
        atr_period: int = ATR_PERIOD,
        atr_mult_sl: float = ATR_MULT_SL,
        atr_mult_tp: float = ATR_MULT_TP,
    ):
        self._trend_4h = trend_4h
        self._ema_fast_period = ema_fast
        self._ema_slow_period = ema_slow
        self._atr_period = atr_period
        self._atr_mult_sl = atr_mult_sl
        self._atr_mult_tp = atr_mult_tp

        # 初始化子模块
        self._filter = IntradayFilter(
            atr_min_threshold=ATR_MIN_THRESHOLD,
            ema_convergence_ratio=EMA_CONVERGENCE_RATIO,
            whipsaw_limit=WHIPSAW_COUNT_LIMIT,
        )
        self._entry = EntryRules(
            pullback_threshold=PULLBACK_THRESHOLD,
            pullback_wick_ratio=PULLBACK_WICK_RATIO,
            breakout_lookback=BREAKOUT_LOOKBACK,
            retest_tolerance=RETEST_TOLERANCE,
            atr_compression_period=ATR_COMPRESSION_PERIOD,
            atr_compression_ratio=ATR_COMPRESSION_RATIO,
            atr_expansion_ratio=ATR_EXPANSION_RATIO,
            atr_mult_sl=ATR_MULT_SL,
        )

    def name(self) -> str:
        return "BTC_Intraday_15m"

    def warmup_bars(self) -> int:
        return max(self._ema_slow_period, BREAKOUT_LOOKBACK, ATR_COMPRESSION_PERIOD) + 10

    def set_trend_4h(self, trend: str):
        """设置 4H 方向 (LONG / SHORT / FLAT)"""
        self._trend_4h = trend

    def generate(self, df: pd.DataFrame) -> Optional[Signal]:
        """
        生成信号

        Args:
            df: 15m OHLCV DataFrame

        Returns:
            Signal 或 None (无信号)
        """
        if len(df) < self.warmup_bars():
            return None

        # 计算指标
        close = df['close']
        ema_fast = _calc_ema(close, self._ema_fast_period)
        ema_slow = _calc_ema(close, self._ema_slow_period)
        atr = _calc_atr(df, self._atr_period)

        idx = len(df) - 1

        # 1. 过滤器检查
        filter_state = self._filter.check(
            df, ema_fast, ema_slow, atr, self._trend_4h, idx
        )
        if not filter_state.allowed:
            return None

        # 2. 入场检查 (3种方式)
        # A. EMA20 回踩
        entry_signal = self._entry.check_pullback(
            df, ema_fast, atr, self._trend_4h, idx
        )
        if entry_signal.triggered:
            return self._make_signal(entry_signal, atr.iloc[idx])

        # B. 突破回测
        entry_signal = self._entry.check_breakout(
            df, atr, self._trend_4h, idx
        )
        if entry_signal.triggered:
            return self._make_signal(entry_signal, atr.iloc[idx])

        # C. ATR 压缩扩张
        entry_signal = self._entry.check_vol_expansion(
            df, atr, self._trend_4h, idx
        )
        if entry_signal.triggered:
            return self._make_signal(entry_signal, atr.iloc[idx])

        return None

    def _make_signal(self, entry_signal, atr_val) -> Signal:
        """构造 Signal 对象"""
        direction = Direction.LONG if entry_signal.direction == 1 else Direction.SHORT

        # 止盈: ATR 倍数
        if entry_signal.direction == 1:
            take_profit = entry_signal.stop_loss + atr_val * self._atr_mult_tp * 2
        else:
            take_profit = entry_signal.stop_loss - atr_val * self._atr_mult_tp * 2

        return Signal(
            direction=direction,
            reason=entry_signal.reason,
            confidence=0.0,
            stop_loss=entry_signal.stop_loss,
            take_profit=take_profit,
        )
