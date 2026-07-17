"""
信号管理器

功能:
1. 调用 SMC 引擎生成信号
2. EMA 趋势过滤
3. 信号缓存
4. 信号记录
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Optional
from datetime import datetime
from dataclasses import dataclass

from .smc_engine import SMCEngine, SMCSignal
from .risk_manager import RiskManager, RiskCheck


@dataclass
class TradeSignal:
    """交易信号"""
    timestamp: datetime
    direction: int          # 1=做多, -1=做空, 0=无信号
    entry_price: float
    stop_loss: float
    take_profit: float
    reason: str
    position_size: float    # 建议仓位


class SignalManager:
    """
    信号管理器

    功能:
    1. 调用 SMC 引擎生成信号
    2. EMA 趋势过滤
    3. 信号缓存
    4. 信号记录
    """

    def __init__(
        self,
        # SMC 参数
        swing_lookback: int = 5,
        ob_lookback: int = 10,
        fvg_min_pct: float = 0.002,
        atr_period: int = 14,
        ema_fast: int = 50,
        ema_slow: int = 200,

        # 信号过滤
        cooldown_bars: int = 15,
    ):
        # SMC 引擎
        self.engine = SMCEngine(
            swing_lookback=swing_lookback,
            ob_lookback=ob_lookback,
            fvg_min_pct=fvg_min_pct,
            atr_period=atr_period,
        )

        # EMA 参数
        self.ema_fast = ema_fast
        self.ema_slow = ema_slow

        # 信号过滤
        self.cooldown_bars = cooldown_bars

        # 状态
        self.last_signal_idx = -cooldown_bars
        self.last_signal_direction = 0

    def generate_signal(
        self,
        df: pd.DataFrame,
        current_idx: int,
        risk_manager: RiskManager = None,
    ) -> Optional[TradeSignal]:
        """
        生成交易信号

        Args:
            df: DataFrame with columns: open, high, low, close, vol
            current_idx: 当前K线索引
            risk_manager: 风控管理器

        Returns:
            TradeSignal or None
        """
        # 获取数据切片
        slice_df = df.iloc[:current_idx + 1]
        if len(slice_df) < 200:  # 需要足够数据计算 EMA
            return None

        # SMC 分析
        result = self.engine.detect_all(slice_df)

        # 检查是否有信号
        signals = result.get('signals', [])
        if not signals:
            return None

        # 获取最新信号
        latest_signal = signals[-1]
        if latest_signal.index < current_idx - 5:  # 信号太旧
            return None

        # EMA 过滤（50 + 200 双均线）
        close = df['close'].values
        ema_fast = pd.Series(close[:current_idx+1]).ewm(span=self.ema_fast, adjust=False).mean().values
        ema_slow = pd.Series(close[:current_idx+1]).ewm(span=self.ema_slow, adjust=False).mean().values

        price = close[current_idx]
        is_bullish = price > ema_fast[-1] and price > ema_slow[-1]
        is_bearish = price < ema_fast[-1] and price < ema_slow[-1]

        # 方向确认
        if latest_signal.signal_type == 'long' and not is_bullish:
            return None
        if latest_signal.signal_type == 'short' and not is_bearish:
            return None

        # 风控检查
        if risk_manager:
            risk_check = risk_manager.check_can_trade()
            if not risk_check.allowed:
                return None
            position_size = risk_manager.calc_position_size(price, latest_signal.stop_loss)
        else:
            position_size = 0.5

        # 计算止盈
        direction = 1 if latest_signal.signal_type == 'long' else -1
        if direction == 1:
            take_profit = price * 1.04  # 4% 止盈
        else:
            take_profit = price * 0.96

        # 更新状态
        self.last_signal_idx = current_idx
        self.last_signal_direction = direction

        # 用当前价格重新计算止损（避免旧信号止损与当前价格脱节）
        if direction == 1:
            stop_loss = price * (1 - 0.02)  # 做多：入场价下方 2%
        else:
            stop_loss = price * (1 + 0.02)  # 做空：入场价上方 2%

        return TradeSignal(
            timestamp=df.index[current_idx],
            direction=direction,
            entry_price=price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            reason=latest_signal.reason,
            position_size=position_size,
        )

    def generate_signals_batch(
        self,
        df: pd.DataFrame,
        start_idx: int = 200,
        end_idx: int = None,
    ) -> List[TradeSignal]:
        """
        批量生成信号

        Args:
            df: DataFrame
            start_idx: 起始索引
            end_idx: 结束索引

        Returns:
            List[TradeSignal]
        """
        if end_idx is None:
            end_idx = len(df)

        signals = []
        self.last_signal_idx = -self.cooldown_bars

        for i in range(start_idx, end_idx):
            signal = self.generate_signal(df, i)
            if signal:
                signals.append(signal)

        return signals

    def get_stats(self, signals: List[TradeSignal]) -> Dict:
        """获取信号统计"""
        if not signals:
            return {
                'total': 0,
                'long': 0,
                'short': 0,
            }

        long_signals = [s for s in signals if s.direction == 1]
        short_signals = [s for s in signals if s.direction == -1]

        return {
            'total': len(signals),
            'long': len(long_signals),
            'short': len(short_signals),
        }
