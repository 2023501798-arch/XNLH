"""
Feature: Volatility Regime (波动率状态)

假设: 波动率状态能预测趋势可交易性
- 低波 → 震荡，不适合趋势
- 高波扩张 → 趋势可能启动
- 高波收缩 → 趋势可能结束
"""

import pandas as pd
import numpy as np


def atr_percentile(df: pd.DataFrame, period: int = 14, lookback: int = 100) -> pd.Series:
    """
    ATR 的历史百分位 (0~1)

    高值 = 当前波动率在历史中偏高
    使用 rolling rank (向量化，比 apply 快 100x)
    """
    high = df['high']
    low = df['low']
    close = df['close']

    tr = pd.concat([
        high - low,
        (high - close.shift(1)).abs(),
        (low - close.shift(1)).abs(),
    ], axis=1).max(axis=1)

    atr = tr.rolling(period).mean()
    # rolling rank 给出当前值在窗口内的百分位 (向量化)
    percentile = atr.rolling(lookback).rank(pct=True)
    return percentile


def realized_volatility(close: pd.Series, period: int = 24) -> pd.Series:
    """
    已实现波动率 (对数收益标准差)

    period: 计算周期 (K 线数)
    """
    log_ret = np.log(close / close.shift(1))
    return log_ret.rolling(period).std() * np.sqrt(period)


def vol_zscore(close: pd.Series, period: int = 24, lookback: int = 100) -> pd.Series:
    """
    波动率 z-score

    高值 = 波动率异常高
    低值 = 波动率异常低
    """
    vol = realized_volatility(close, period)
    mean = vol.rolling(lookback).mean()
    std = vol.rolling(lookback).std()
    return (vol - mean) / (std + 1e-10)


def vol_expansion(close: pd.Series, short: int = 6, long: int = 24) -> pd.Series:
    """
    波动率扩张比

    值 > 1 = 短期波动率 > 长期波动率 (扩张)
    值 < 1 = 短期波动率 < 长期波动率 (收缩)
    """
    vol_short = realized_volatility(close, short)
    vol_long = realized_volatility(close, long)
    return vol_short / (vol_long + 1e-10)


def vol_regime(close: pd.Series, period: int = 24, lookback: int = 100) -> pd.Series:
    """
    波动率状态分类

    1 = 低波 (z < -1)
    2 = 正常 (-1 < z < 1)
    3 = 高波 (z > 1)
    """
    z = vol_zscore(close, period, lookback)
    regime = pd.Series(2, index=close.index, dtype=int)
    regime[z < -1] = 1
    regime[z > 1] = 3
    return regime


def compute_all(df: pd.DataFrame) -> pd.DataFrame:
    """计算所有 volatility 特征"""
    close = df['close']
    features = pd.DataFrame(index=df.index)

    # ATR 百分位
    for period in [14, 24]:
        for lookback in [100, 200]:
            features[f'atr_pct_{period}_{lookback}'] = atr_percentile(df, period, lookback)

    # 已实现波动率
    for period in [6, 12, 24, 48]:
        features[f'realized_vol_{period}'] = realized_volatility(close, period)

    # 波动率 z-score
    for period in [24, 48]:
        for lookback in [50, 100]:
            features[f'vol_zscore_{period}_{lookback}'] = vol_zscore(close, period, lookback)

    # 波动率扩张
    features['vol_expansion_6_24'] = vol_expansion(close, 6, 24)
    features['vol_expansion_12_48'] = vol_expansion(close, 12, 48)

    # 波动率状态
    features['vol_regime_24_100'] = vol_regime(close, 24, 100)

    return features
