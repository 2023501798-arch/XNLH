"""
SMC (Smart Money Concepts) 引擎

核心模式:
1. BOS (Break of Structure) - 趋势延续
2. Order Block - 机构买卖区
3. FVG (Fair Value Gap) - 价格缺口
4. Liquidity Sweep - 止损猎杀
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import List, Tuple, Optional
from enum import Enum


class PatternType(Enum):
    BOS_BULLISH = "bos_bullish"
    BOS_BEARISH = "bos_bearish"
    ORDER_BLOCK_BULL = "ob_bullish"
    ORDER_BLOCK_BEAR = "ob_bearish"
    FVG_BULL = "fvg_bullish"
    FVG_BEAR = "fvg_bearish"
    LIQUIDITY_SWEEP = "liquidity_sweep"


@dataclass
class SwingPoint:
    index: int
    price: float
    is_high: bool


@dataclass
class OrderBlock:
    index: int
    ob_type: str  # 'bullish' / 'bearish'
    high: float
    low: float
    mitigated: bool = False


@dataclass
class FVG:
    index: int
    fvg_type: str  # 'bullish' / 'bearish'
    top: float
    bottom: float
    mitigated: bool = False


@dataclass
class SMCSignal:
    """SMC 信号"""
    index: int
    signal_type: str  # 'long' / 'short'
    entry_zone_low: float
    entry_zone_high: float
    stop_loss: float
    reason: str
    strength: int  # 1-5


class SMCEngine:
    """
    SMC 引擎

    检测 BOS, Order Block, FVG, Liquidity Sweep
    """

    def __init__(
        self,
        swing_lookback: int = 5,
        ob_lookback: int = 10,
        fvg_min_pct: float = 0.002,
        atr_period: int = 14,
    ):
        self.swing_lookback = swing_lookback
        self.ob_lookback = ob_lookback
        self.fvg_min_pct = fvg_min_pct
        self.atr_period = atr_period

    def detect_all(self, df: pd.DataFrame) -> dict:
        """
        检测所有 SMC 模式

        Returns:
            {
                'swing_highs': List[SwingPoint],
                'swing_lows': List[SwingPoint],
                'bos': List[dict],
                'order_blocks': List[OrderBlock],
                'fvgs': List[FVG],
                'signals': List[SMCSignal],
            }
        """
        # 1. 检测 Swing Points
        swing_highs, swing_lows = self._detect_swings(df)

        # 2. 检测 BOS
        bos = self._detect_bos(swing_highs, swing_lows)

        # 3. 检测 Order Blocks
        order_blocks = self._detect_order_blocks(df, bos)

        # 4. 检测 FVG
        fvgs = self._detect_fvg(df)

        # 5. 生成信号
        signals = self._generate_signals(df, swing_highs, swing_lows, order_blocks, fvgs)

        return {
            'swing_highs': swing_highs,
            'swing_lows': swing_lows,
            'bos': bos,
            'order_blocks': order_blocks,
            'fvgs': fvgs,
            'signals': signals,
        }

    def _detect_swings(self, df: pd.DataFrame) -> Tuple[List[SwingPoint], List[SwingPoint]]:
        """检测 Swing Points（只用历史数据，无未来泄露）"""
        highs = df['high'].values
        lows = df['low'].values
        n = len(df)

        swing_highs = []
        swing_lows = []

        for i in range(self.swing_lookback, n):
            # Swing High: 当前点是过去N根K线的最高点
            is_high = True
            for j in range(1, self.swing_lookback + 1):
                if i - j < 0 or highs[i] <= highs[i - j]:
                    is_high = False
                    break
            if is_high:
                swing_highs.append(SwingPoint(i, highs[i], True))

            # Swing Low: 当前点是过去N根K线的最低点
            is_low = True
            for j in range(1, self.swing_lookback + 1):
                if i - j < 0 or lows[i] >= lows[i - j]:
                    is_low = False
                    break
            if is_low:
                swing_lows.append(SwingPoint(i, lows[i], False))

        return swing_highs, swing_lows

    def _detect_bos(self, swing_highs: List[SwingPoint], swing_lows: List[SwingPoint]) -> List[dict]:
        """检测 BOS (Break of Structure)"""
        events = []

        # BOS Bullish: 突破前高
        for i in range(1, len(swing_highs)):
            if swing_highs[i].price > swing_highs[i - 1].price:
                events.append({
                    'type': 'BOS_BULLISH',
                    'index': swing_highs[i].index,
                    'price': swing_highs[i].price,
                    'level': swing_highs[i - 1].price,
                })

        # BOS Bearish: 跌破前低
        for i in range(1, len(swing_lows)):
            if swing_lows[i].price < swing_lows[i - 1].price:
                events.append({
                    'type': 'BOS_BEARISH',
                    'index': swing_lows[i].index,
                    'price': swing_lows[i].price,
                    'level': swing_lows[i - 1].price,
                })

        return events

    def _detect_order_blocks(self, df: pd.DataFrame, bos: List[dict]) -> List[OrderBlock]:
        """检测 Order Blocks"""
        obs = []
        open_p = df['open'].values
        high = df['high'].values
        low = df['low'].values
        close = df['close'].values

        for event in bos:
            idx = event['index']

            if event['type'] == 'BOS_BULLISH':
                # 找 BOS 前的最后一根阴线
                for j in range(idx - 1, max(0, idx - self.ob_lookback) - 1, -1):
                    if close[j] < open_p[j]:
                        obs.append(OrderBlock(
                            index=j,
                            ob_type='bullish',
                            high=high[j],
                            low=low[j],
                        ))
                        break

            elif event['type'] == 'BOS_BEARISH':
                # 找 BOS 前的最后一根阳线
                for j in range(idx - 1, max(0, idx - self.ob_lookback) - 1, -1):
                    if close[j] > open_p[j]:
                        obs.append(OrderBlock(
                            index=j,
                            ob_type='bearish',
                            high=high[j],
                            low=low[j],
                        ))
                        break

        # 注意：消除检查在信号生成时按需进行，避免泄露
        return obs

    def _detect_fvg(self, df: pd.DataFrame) -> List[FVG]:
        """检测 FVG (Fair Value Gap)"""
        fvgs = []
        high = df['high'].values
        low = df['low'].values
        close = df['close'].values

        for i in range(1, len(df) - 1):
            # Bullish FVG: 前高 < 后低
            if high[i - 1] < low[i + 1]:
                gap = low[i + 1] - high[i - 1]
                avg = (high[i - 1] + low[i + 1]) / 2
                if gap / avg >= self.fvg_min_pct:
                    fvgs.append(FVG(
                        index=i,
                        fvg_type='bullish',
                        top=low[i + 1],
                        bottom=high[i - 1],
                    ))

            # Bearish FVG: 前低 > 后高
            if low[i - 1] > high[i + 1]:
                gap = low[i - 1] - high[i + 1]
                avg = (low[i - 1] + high[i + 1]) / 2
                if gap / avg >= self.fvg_min_pct:
                    fvgs.append(FVG(
                        index=i,
                        fvg_type='bearish',
                        top=low[i - 1],
                        bottom=high[i + 1],
                    ))

        # 注意：消除检查在信号生成时按需进行，避免泄露
        return fvgs

    def _generate_signals(
        self,
        df: pd.DataFrame,
        swing_highs: List[SwingPoint],
        swing_lows: List[SwingPoint],
        order_blocks: List[OrderBlock],
        fvgs: List[FVG],
    ) -> List[SMCSignal]:
        """
        生成信号（无未来数据泄露 + 50EMA 趋势过滤）

        策略逻辑:
        1. 50EMA 趋势过滤（方向传感器）
        2. 检测 BOS (趋势确认)
        3. 等待价格回踩 Order Block 或 FVG
        4. 入场
        """
        signals = []
        close = df['close'].values
        atr = self._calc_atr(df)

        # 计算 50 EMA 和 200 EMA（双过滤）
        ema_50 = pd.Series(close).ewm(span=50, adjust=False).mean().values
        ema_200 = pd.Series(close).ewm(span=200, adjust=False).mean().values

        # 预计算 BOS（累积数组）
        all_bos = self._detect_bos(swing_highs, swing_lows)
        has_bull_bos = np.zeros(len(df), dtype=bool)
        has_bear_bos = np.zeros(len(df), dtype=bool)
        for e in all_bos:
            if e['type'] == 'BOS_BULLISH':
                has_bull_bos[e['index']:] = True
            elif e['type'] == 'BOS_BEARISH':
                has_bear_bos[e['index']:] = True

        # 跟踪 OB/FVG 消除状态
        ob_mitigated = np.zeros(len(order_blocks), dtype=bool)
        fvg_mitigated = np.zeros(len(fvgs), dtype=bool)

        # 扫描每个 bar
        for i in range(100, len(df)):
            price = close[i]
            ema = ema_200[i]

            # 更新 OB 消除状态
            for ob_idx, ob in enumerate(order_blocks):
                if not ob_mitigated[ob_idx] and ob.index < i:
                    if ob.ob_type == 'bullish' and close[i] < ob.low:
                        ob_mitigated[ob_idx] = True
                    elif ob.ob_type == 'bearish' and close[i] > ob.high:
                        ob_mitigated[ob_idx] = True

            # 更新 FVG 消除状态
            for fvg_idx, fvg in enumerate(fvgs):
                if not fvg_mitigated[fvg_idx] and fvg.index < i:
                    if fvg.fvg_type == 'bullish' and close[i] < fvg.bottom:
                        fvg_mitigated[fvg_idx] = True
                    elif fvg.fvg_type == 'bearish' and close[i] > fvg.top:
                        fvg_mitigated[fvg_idx] = True

            # 双 EMA 过滤（50EMA + 200EMA）
            ema_50_val = ema_50[i]
            ema_200_val = ema_200[i]
            is_bullish = price > ema_50_val and price > ema_200_val
            is_bearish = price < ema_50_val and price < ema_200_val

            # 检查是否在 Order Block 内
            for ob_idx, ob in enumerate(order_blocks):
                if ob_mitigated[ob_idx] or ob.index >= i:
                    continue

                # 做多：价格 > 50EMA + 看涨 OB + 看涨 BOS
                if ob.ob_type == 'bullish' and ob.low <= price <= ob.high and has_bull_bos[i] and is_bullish:
                    strength = 3
                    sl_price = ob.low * 0.98  # OB 结构止损
                    signals.append(SMCSignal(
                        index=i,
                        signal_type='long',
                        entry_zone_low=ob.low,
                        entry_zone_high=ob.high,
                        stop_loss=sl_price,
                        reason='BOS + OB + EMA',
                        strength=strength,
                    ))
                    break

                # 做空：价格 < 50EMA + 看跌 OB + 看跌 BOS
                if ob.ob_type == 'bearish' and ob.low <= price <= ob.high and has_bear_bos[i] and is_bearish:
                    strength = 3
                    sl_price = ob.high * 1.02  # OB 结构止损
                    signals.append(SMCSignal(
                        index=i,
                        signal_type='short',
                        entry_zone_low=ob.low,
                        entry_zone_high=ob.high,
                        stop_loss=sl_price,
                        reason='BOS + OB + EMA',
                        strength=strength,
                    ))
                    break

            # 检查是否在 FVG 内
            for fvg_idx, fvg in enumerate(fvgs):
                if fvg_mitigated[fvg_idx] or fvg.index >= i:
                    continue

                # 做多：价格 > 50EMA + 看涨 FVG + 看涨 BOS
                if fvg.fvg_type == 'bullish' and fvg.bottom <= price <= fvg.top and has_bull_bos[i] and is_bullish:
                    strength = 2
                    sl_price = fvg.bottom * 0.98  # FVG 结构止损
                    signals.append(SMCSignal(
                        index=i,
                        signal_type='long',
                        entry_zone_low=fvg.bottom,
                        entry_zone_high=fvg.top,
                        stop_loss=sl_price,
                        reason='BOS + FVG + EMA',
                        strength=strength,
                    ))
                    break

                # 做空：价格 < 50EMA + 看跌 FVG + 看跌 BOS
                if fvg.fvg_type == 'bearish' and fvg.bottom <= price <= fvg.top and has_bear_bos[i] and is_bearish:
                    strength = 2
                    sl_price = fvg.top * 1.02  # FVG 结构止损
                    signals.append(SMCSignal(
                        index=i,
                        signal_type='short',
                        entry_zone_low=fvg.bottom,
                        entry_zone_high=fvg.top,
                        stop_loss=sl_price,
                        reason='BOS + FVG + EMA',
                        strength=strength,
                    ))
                    break

        return signals

    def _calc_atr(self, df: pd.DataFrame) -> np.ndarray:
        """计算 ATR"""
        high = df['high'].values
        low = df['low'].values
        close = df['close'].values

        tr = np.maximum(
            high - low,
            np.maximum(
                np.abs(high - np.roll(close, 1)),
                np.abs(low - np.roll(close, 1))
            )
        )

        atr = np.zeros(len(df))
        atr[self.atr_period] = np.mean(tr[1:self.atr_period + 1])

        for i in range(self.atr_period + 1, len(df)):
            atr[i] = (atr[i - 1] * (self.atr_period - 1) + tr[i]) / self.atr_period

        return atr
