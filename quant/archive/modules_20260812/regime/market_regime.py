"""
Market Regime Detector v2 — 正交特征系统

设计原则:
- regime_features ∩ strategy_features ≈ ∅
- 使用派生特征 (斜率/曲率/百分位/z-score)
- 不使用 MA20/MA100 (策略已用)
- 不使用 ATR 绝对值 (策略已用)

四个正交维度:
1. Trend Structure: MA50/200 斜率、分歧、曲率
2. Volatility State: ATR 百分位、vol z-score、vol-of-vol
3. Market Efficiency: Hurst 代理、自相关、翻转频率
4. Flow/Participation: 成交量 z-score、区间扩张、突破频率

用法:
    detector = RegimeDetectorV2()
    regime = detector.detect(df, i)
    print(regime.state, regime.trend_score, regime.vol_score)
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass


@dataclass
class MarketRegime:
    """
    市场状态 v2 (正交特征)

    四个独立维度得分 (0~1):
    - trend_score:      结构趋势强度
    - vol_score:        波动率状态
    - efficiency_score: 市场效率 (trend vs mean-revert)
    - flow_score:       资金行为

    组合得出 state:
    - trend_up:    trend > 0.5, efficiency > 0.4, vol < 0.8
    - trend_down:  trend < -0.5, efficiency > 0.4, vol < 0.8
    - chop:        |trend| < 0.3 or efficiency < 0.3
    - high_vol:    vol > 0.9
    """
    state: str

    # 四个正交维度 (-1~1 或 0~1)
    trend_score: float        # -1~1 (负=下降, 正=上升)
    vol_score: float          # 0~1 (高=高波动)
    efficiency_score: float   # 0~1 (高=趋势性, 低=均值回归)
    flow_score: float         # 0~1 (高=活跃参与)

    confidence: float         # 0~1

    @property
    def is_trend(self) -> bool:
        return self.state in ('trend_up', 'trend_down')

    @property
    def is_chop(self) -> bool:
        return self.state == 'chop'

    @property
    def is_high_vol(self) -> bool:
        return self.state == 'high_vol'

    @property
    def allow_long(self) -> bool:
        return self.state == 'trend_up'

    @property
    def allow_short(self) -> bool:
        return self.state == 'trend_down'

    @property
    def position_scale(self) -> float:
        """仓位缩放系数 (0~1)"""
        if self.state == 'chop':
            return 0.0
        if self.state == 'high_vol':
            return 0.3
        # trend: 根据 efficiency 缩放
        return 0.5 + self.efficiency_score * 0.5

    @property
    def stop_loss_scale(self) -> float:
        """止损缩放系数 (1.0 = 正常)"""
        if self.state == 'high_vol':
            return 1.5  # 放宽止损
        if self.state == 'chop':
            return 0.8  # 收紧止损
        return 1.0

    @property
    def entry_threshold_scale(self) -> float:
        """入场门槛缩放 (1.0 = 正常)"""
        if self.state == 'chop':
            return 2.0  # 提高入场门槛
        if self.state == 'high_vol':
            return 1.5
        return 1.0


class RegimeDetectorV2:
    """
    Regime 检测器 v2 (正交特征)

    四个维度独立计算，组合得出状态。
    不使用策略已用的特征 (MA20/100, ATR绝对值)。
    """

    def __init__(
        self,
        # Trend Structure
        ma50_period: int = 50,
        ma200_period: int = 200,
        slope_lookback: int = 20,
        # Volatility
        atr_period: int = 14,
        vol_lookback: int = 252,  # 1年百分位
        # Efficiency
        efficiency_lookback: int = 20,
        # Flow
        vol_ma_period: int = 20,
    ):
        self.ma50_period = ma50_period
        self.ma200_period = ma200_period
        self.slope_lookback = slope_lookback
        self.atr_period = atr_period
        self.vol_lookback = vol_lookback
        self.efficiency_lookback = efficiency_lookback
        self.vol_ma_period = vol_ma_period

    def detect(self, df: pd.DataFrame, idx: int) -> MarketRegime:
        """
        检测市场状态

        Args:
            df:  OHLCV DataFrame
            idx: 当前 K 线索引

        Returns:
            MarketRegime
        """
        warmup = max(self.ma200_period, self.vol_lookback, 50) + 10
        if idx < warmup:
            return MarketRegime('chop', 0.0, 0.0, 0.5, 0.0, 0.0)

        # 计算四个维度
        trend_score = self._calc_trend_score(df, idx)
        vol_score = self._calc_vol_score(df, idx)
        efficiency_score = self._calc_efficiency_score(df, idx)
        flow_score = self._calc_flow_score(df, idx)

        # 组合得出状态
        state = self._derive_state(trend_score, vol_score, efficiency_score, flow_score)

        # 置信度
        confidence = self._calc_confidence(trend_score, vol_score, efficiency_score)

        return MarketRegime(
            state=state,
            trend_score=trend_score,
            vol_score=vol_score,
            efficiency_score=efficiency_score,
            flow_score=flow_score,
            confidence=confidence,
        )

    def _calc_trend_score(self, df: pd.DataFrame, idx: int) -> float:
        """
        维度 1: Trend Structure

        使用 MA50/200 (非 MA20/100)
        计算斜率、分歧、曲率 (非交叉)
        """
        close = df['close'].iloc[:idx + 1]

        ma50 = close.rolling(self.ma50_period).mean()
        ma200 = close.rolling(self.ma200_period).mean()

        # MA50 斜率
        ma50_curr = ma50.iloc[idx]
        ma50_prev = ma50.iloc[max(0, idx - self.slope_lookback)]
        slope50 = (ma50_curr - ma50_prev) / ma50_prev if ma50_prev != 0 else 0

        # MA200 斜率
        ma200_curr = ma200.iloc[idx]
        ma200_prev = ma200.iloc[max(0, idx - self.slope_lookback)]
        slope200 = (ma200_curr - ma200_prev) / ma200_prev if ma200_prev != 0 else 0

        # 斜率分歧
        divergence = slope50 - slope200

        # 曲率 (二阶导数)
        ma50_prev2 = ma50.iloc[max(0, idx - self.slope_lookback * 2)]
        slope50_prev = (ma50_prev - ma50_prev2) / ma50_prev2 if ma50_prev2 != 0 else 0
        curvature = slope50 - slope50_prev

        # 综合: 斜率 + 分歧 + 曲率
        score = slope50 * 0.4 + divergence * 0.3 + curvature * 0.3

        # 归一化到 -1~1
        return max(-1.0, min(1.0, score * 50))

    def _calc_vol_score(self, df: pd.DataFrame, idx: int) -> float:
        """
        维度 2: Volatility State

        使用 ATR 百分位 (非绝对值)
        加入 vol-of-vol
        """
        close = df['close'].iloc[:idx + 1]
        atr = self._calc_atr(df.iloc[:idx + 1], self.atr_period)

        price = close.iloc[idx]
        atr_val = atr.iloc[idx]

        if pd.isna(atr_val) or price == 0:
            return 0.5

        # ATR 百分位
        atr_pct = atr.iloc[max(0, idx - self.vol_lookback):idx + 1]
        atr_percentile = (atr_pct < atr_val).sum() / len(atr_pct) if len(atr_pct) > 0 else 0.5

        # 实现波动率 z-score
        ret = close.pct_change()
        vol_recent = ret.iloc[-20:].std()
        vol_mean = ret.iloc[-self.vol_lookback:].std()
        vol_std = ret.iloc[-self.vol_lookback:].std()
        vol_zscore = (vol_recent - vol_mean) / vol_std if vol_std > 0 else 0

        # vol-of-vol
        vol_series = ret.rolling(20).std()
        vol_of_vol = vol_series.iloc[-20:].std()
        vol_of_vol_mean = vol_series.iloc[-self.vol_lookback:].std()
        vol_of_vol_zscore = (vol_of_vol - vol_of_vol_mean) / vol_of_vol_mean if vol_of_vol_mean > 0 else 0

        # 综合
        score = atr_percentile * 0.5 + max(0, vol_zscore) * 0.3 + max(0, vol_of_vol_zscore) * 0.2

        return max(0.0, min(1.0, score))

    def _calc_efficiency_score(self, df: pd.DataFrame, idx: int) -> float:
        """
        维度 3: Market Efficiency

        Hurst 代理 + 自相关衰减 + 符号翻转频率
        """
        close = df['close'].iloc[:idx + 1]
        ret = close.pct_change().dropna()

        if len(ret) < self.efficiency_lookback + 5:
            return 0.5

        recent_ret = ret.iloc[-self.efficiency_lookback:]

        # 1. Hurst 代理 (简化 R/S 分析)
        hurst = self._calc_hurst_proxy(recent_ret.values)

        # 2. 自相关衰减
        if len(recent_ret) >= 10:
            autocorr_1 = recent_ret.autocorr(lag=1)
            autocorr_5 = recent_ret.autocorr(lag=5)
            if pd.notna(autocorr_1) and pd.notna(autocorr_5):
                autocorr_decay = autocorr_1 - autocorr_5
            else:
                autocorr_decay = 0
        else:
            autocorr_decay = 0

        # 3. 符号翻转频率
        signs = np.sign(recent_ret.values)
        flips = np.sum(np.diff(signs) != 0)
        flip_freq = flips / len(signs) if len(signs) > 0 else 0.5

        # 综合: Hurst 高 = 趋势, 翻转低 = 趋势
        score = hurst * 0.5 + max(0, autocorr_decay) * 10 * 0.3 + (1 - flip_freq) * 0.2

        return max(0.0, min(1.0, score))

    def _calc_flow_score(self, df: pd.DataFrame, idx: int) -> float:
        """
        维度 4: Flow / Participation

        成交量 z-score + 区间扩张 + 突破频率
        """
        if 'vol' not in df.columns:
            return 0.5

        volume = df['vol'].iloc[:idx + 1]
        close = df['close'].iloc[:idx + 1]
        high = df['high'].iloc[:idx + 1]
        low = df['low'].iloc[:idx + 1]

        # 1. 成交量 z-score
        vol_ma = volume.rolling(self.vol_ma_period).mean()
        vol_std = volume.rolling(self.vol_ma_period).std()
        vol_curr = volume.iloc[idx]
        vol_ma_curr = vol_ma.iloc[idx]
        vol_std_curr = vol_std.iloc[idx]

        if pd.notna(vol_ma_curr) and pd.notna(vol_std_curr) and vol_std_curr > 0:
            vol_zscore = (vol_curr - vol_ma_curr) / vol_std_curr
        else:
            vol_zscore = 0

        # 2. 区间扩张
        recent_range = high.iloc[-20:].max() - low.iloc[-20:].min()
        avg_range = (high - low).rolling(20).mean().iloc[idx]
        range_expansion = recent_range / avg_range if avg_range > 0 else 1

        # 3. 突破频率
        lookback = min(20, idx)
        highs = high.iloc[-lookback:]
        lows = low.iloc[-lookback:]
        breakouts = 0
        for i in range(1, len(highs)):
            if highs.iloc[i] > highs.iloc[i-1]:
                breakouts += 1
            if lows.iloc[i] < lows.iloc[i-1]:
                breakouts += 1
        breakout_freq = breakouts / (len(highs) * 2) if len(highs) > 0 else 0.5

        # 综合
        score = max(0, vol_zscore) * 0.4 + min(range_expansion, 2) * 0.3 + breakout_freq * 0.3

        return max(0.0, min(1.0, score / 2))

    def _derive_state(
        self,
        trend: float,
        vol: float,
        efficiency: float,
        flow: float,
    ) -> str:
        """组合四个维度得出状态"""
        # 高波动优先
        if vol > 0.9:
            return 'high_vol'

        # 趋势判断
        if trend > 0.5 and efficiency > 0.4 and vol < 0.8:
            return 'trend_up'

        if trend < -0.5 and efficiency > 0.4 and vol < 0.8:
            return 'trend_down'

        # 震荡
        if abs(trend) < 0.3 or efficiency < 0.3:
            return 'chop'

        # 弱趋势
        if trend > 0.3:
            return 'trend_up'
        if trend < -0.3:
            return 'trend_down'

        return 'chop'

    def _calc_confidence(
        self,
        trend: float,
        vol: float,
        efficiency: float,
    ) -> float:
        """计算置信度"""
        # 趋势强 + 效率高 = 高置信
        trend_conf = abs(trend)
        eff_conf = efficiency

        return (trend_conf * 0.6 + eff_conf * 0.4)

    def _calc_hurst_proxy(self, returns: np.ndarray) -> float:
        """
        简化 Hurst 指数代理

        H > 0.5: 趋势性
        H = 0.5: 随机
        H < 0.5: 均值回归
        """
        n = len(returns)
        if n < 10:
            return 0.5

        # 累积收益
        cumret = np.cumsum(returns)

        # R/S 分析简化版
        mean_ret = np.mean(returns)
        deviations = cumret - mean_ret * np.arange(1, n + 1)
        R = np.max(deviations) - np.min(deviations)
        S = np.std(returns)

        if S == 0:
            return 0.5

        RS = R / S
        hurst = np.log(RS) / np.log(n) if RS > 0 else 0.5

        return max(0.0, min(1.0, hurst))

    def _calc_atr(self, df: pd.DataFrame, period: int) -> pd.Series:
        """计算 ATR"""
        high_low = df['high'] - df['low']
        high_close = abs(df['high'] - df['close'].shift())
        low_close = abs(df['low'] - df['close'].shift())
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        return tr.rolling(period).mean()


def detect_regime_series(df: pd.DataFrame, detector: RegimeDetectorV2 = None) -> pd.DataFrame:
    """
    批量检测市场状态 (用于回测)

    Args:
        df:       OHLCV DataFrame
        detector: RegimeDetectorV2 实例 (可选)

    Returns:
        DataFrame with columns: state, trend_score, vol_score, efficiency_score, flow_score, confidence
    """
    if detector is None:
        detector = RegimeDetectorV2()

    n = len(df)
    states = []
    trends = []
    vols = []
    effs = []
    flows = []
    confs = []

    for i in range(n):
        r = detector.detect(df, i)
        states.append(r.state)
        trends.append(r.trend_score)
        vols.append(r.vol_score)
        effs.append(r.efficiency_score)
        flows.append(r.flow_score)
        confs.append(r.confidence)

    return pd.DataFrame({
        'state': states,
        'trend_score': trends,
        'vol_score': vols,
        'efficiency_score': effs,
        'flow_score': flows,
        'confidence': confs,
    }, index=df.index)
