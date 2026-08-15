"""
策略基类和信号数据结构

两种接口模式:
1. Signal 接口 (旧): generate(df) → Signal — 一个方法管所有
2. Lifecycle 接口 (新): should_long/should_short/go_long/go_short/should_exit_position/update_position

引擎自动检测策略用了哪套接口。
旧策略（如 BTCTrendStrategy）不受影响。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional
import numpy as np
import pandas as pd


class Direction(Enum):
    """交易方向"""
    LONG = 1
    SHORT = -1
    FLAT = 0


@dataclass
class Signal:
    """
    策略输出的信号 (旧接口)

    策略只负责生成 Signal，不关心：
    - 杠杆（Risk 管）
    - 下单（Execution 管）
    - 资金（Account 管）
    """
    direction: Direction       # 方向
    reason: str                # 入场理由（人类可读）
    confidence: float = 0.0    # 置信度 0-1（可选）
    stop_loss: float = 0.0     # 止损价（策略建议，Risk 可覆盖）
    take_profit: float = 0.0   # 止盈价（策略建议，Risk 可覆盖）

    @property
    def is_long(self) -> bool:
        return self.direction == Direction.LONG

    @property
    def is_short(self) -> bool:
        return self.direction == Direction.SHORT

    @property
    def is_flat(self) -> bool:
        return self.direction == Direction.FLAT

    def __repr__(self):
        return (f"Signal({self.direction.name}, reason='{self.reason}', "
                f"conf={self.confidence:.2f}, sl={self.stop_loss:.2f}, "
                f"tp={self.take_profit:.2f})")


@dataclass
class EntryOrder:
    """
    入场订单 (新接口)

    策略通过 go_long()/go_short() 返回 EntryOrder，
    告诉引擎怎么入场、止损在哪、仓位多大。
    """
    stop_loss: float           # 止损价 (必填)
    take_profit: float = 0.0   # 止盈价 (0=不止盈)
    pos_size: float = 0.4      # 仓位比例 (0.4=40%)
    reason: str = ""           # 入场理由


@dataclass
class PositionUpdate:
    """
    持仓更新 (新接口)

    策略通过 update_position() 返回 PositionUpdate，
    告诉引擎如何调整持仓。
    """
    stop_loss: Optional[float] = None   # 新止损价 (None=不改)
    take_profit: Optional[float] = None # 新止盈价 (None=不改)
    reduce_pct: float = 0.0            # 减仓比例 (0.5=减一半)
    add_pct: float = 0.0               # 加仓比例 (0.2=加20%)
    reason: str = ""


class BaseStrategy(ABC):
    """
    策略基类

    两种接口模式:

    模式1 — Signal 接口 (旧, 兼容):
        generate(df) → Signal
        一个方法同时决定入场/出场/止损。

    模式2 — Lifecycle 接口 (新, 推荐):
        should_long(df) / should_short(df)   → 是否入场
        go_long(df) / go_short(df)           → 怎么入场 (返回 EntryOrder)
        should_exit_position(df, direction)  → 是否出场
        update_position(df, direction, entry_price, pnl_pct)
                                             → 持仓时每根 bar 调用
        on_open_position(direction, entry_price)   → 开仓事件
        on_close_position(direction, pnl_pct)      → 平仓事件

    引擎自动检测策略实现的是哪套接口。
    未覆盖的方法使用默认实现 (返回 None/False/空操作)。
    """

    @abstractmethod
    def name(self) -> str:
        """策略名称"""
        ...

    # ============================================================
    # Signal 接口 (旧, 兼容)
    # ============================================================

    @abstractmethod
    def generate(self, df: pd.DataFrame) -> Optional[Signal]:
        """
        生成信号 (旧接口)

        如果策略实现了 Lifecycle 接口，此方法可返回 None。

        Args:
            df: OHLCV DataFrame，index=时间戳，columns=[open, high, low, close, vol]

        Returns:
            Signal 或 None（无信号）
        """
        ...

    # ============================================================
    # Lifecycle 接口 (新, 可选覆盖)
    # ============================================================

    def should_long(self, df: pd.DataFrame) -> bool:
        """是否应该做多。默认不入场。"""
        return False

    def should_short(self, df: pd.DataFrame) -> bool:
        """是否应该做空。默认不入场。"""
        return False

    def go_long(self, df: pd.DataFrame) -> Optional[EntryOrder]:
        """
        做多入场参数。返回 EntryOrder (止损/仓位)。

        默认实现: ATR 3x 止损, 40% 仓位。
        子类可覆盖以自定义。
        """
        atr_val = self._default_atr(df)
        price = df['close'].iloc[-1]
        return EntryOrder(
            stop_loss=price - 3 * atr_val,
            take_profit=0.0,
            pos_size=0.4,
            reason=f"Long entry, ATR={atr_val:.1f}",
        )

    def go_short(self, df: pd.DataFrame) -> Optional[EntryOrder]:
        """
        做空入场参数。返回 EntryOrder (止损/仓位)。

        默认实现: ATR 3x 止损, 40% 仓位。
        子类可覆盖以自定义。
        """
        atr_val = self._default_atr(df)
        price = df['close'].iloc[-1]
        return EntryOrder(
            stop_loss=price + 3 * atr_val,
            take_profit=0.0,
            pos_size=0.4,
            reason=f"Short entry, ATR={atr_val:.1f}",
        )

    def should_exit_position(
        self,
        df: pd.DataFrame,
        direction: Direction,
    ) -> bool:
        """
        持仓中判断是否出场。

        Args:
            df: OHLCV DataFrame (到当前 bar)
            direction: 当前持仓方向

        Returns:
            True = 出场
        """
        return False

    def update_position(
        self,
        df: pd.DataFrame,
        direction: Direction,
        entry_price: float,
        pnl_pct: float,
    ) -> Optional[PositionUpdate]:
        """
        持仓时每根 bar 调用。

        策略可以:
        - 调整止损 (返回 PositionUpdate(stop_loss=新价格))
        - 部分平仓 (返回 PositionUpdate(reduce_pct=0.5))
        - 加仓 (返回 PositionUpdate(add_pct=0.2))
        - 什么都不做 (返回 None)

        Args:
            df: OHLCV DataFrame (到当前 bar)
            direction: 持仓方向
            entry_price: 入场价
            pnl_pct: 当前盈亏百分比

        Returns:
            PositionUpdate 或 None
        """
        return None

    def on_open_position(self, direction: Direction, entry_price: float) -> None:
        """开仓事件钩子。默认空操作。"""
        pass

    def on_close_position(self, direction: Direction, pnl_pct: float) -> None:
        """平仓事件钩子。默认空操作。"""
        pass

    # ============================================================
    # 检测接口类型
    # ============================================================

    def uses_lifecycle_interface(self) -> bool:
        """
        检测策略是否实现了 Lifecycle 接口。

        如果子类覆盖了 should_long/should_short 中的任何一个，
        就认为使用 Lifecycle 接口。
        """
        for method_name in ('should_long', 'should_short', 'should_exit_position'):
            method = getattr(self.__class__, method_name, None)
            if method is not None:
                base_method = getattr(BaseStrategy, method_name, None)
                if method is not base_method:
                    return True
        return False

    # ============================================================
    # 工具方法
    # ============================================================

    def warmup_bars(self) -> int:
        """
        策略需要的预热 K 线数

        如果 df 长度不足 warmup_bars()，generate() 应返回 None。
        默认 200（足够计算 EMA200）。
        """
        return 200

    def generate_all(self, df: pd.DataFrame) -> pd.Series:
        """
        批量生成信号（回测/优化用）

        默认实现逐 bar 调用 generate()，子类可覆盖为向量化版本。

        Args:
            df: OHLCV DataFrame

        Returns:
            pd.Series，值为 Direction.value (-1/0/1)，index 与 df 对齐
        """
        signal = pd.Series(0, index=df.index, dtype=int)
        warmup = self.warmup_bars()

        for i in range(warmup, len(df)):
            window = df.iloc[max(0, i - warmup + 1):i + 1]
            sig = self.generate(window)
            if sig is not None:
                signal.iloc[i] = sig.direction.value

        return signal

    def _default_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        """计算 ATR (用于默认 go_long/go_short 止损)"""
        high = df['high'].values
        low = df['low'].values
        close = df['close'].values
        tr = np.maximum(
            high[1:] - low[1:],
            np.maximum(
                np.abs(high[1:] - close[:-1]),
                np.abs(low[1:] - close[:-1])
            )
        )
        if len(tr) < period:
            return float(np.mean(tr)) if len(tr) > 0 else 0.0
        return float(np.mean(tr[-period:]))

    def __repr__(self):
        return f"<{self.__class__.__name__}('{self.name}')>"
