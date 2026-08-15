"""
技术指标库 — TA-Lib 封装

提供常用技术指标的简洁接口。
所有函数接受 pandas Series/DataFrame，返回 pandas Series。

用法:
    from strategies.indicators import sma, ema, atr, rsi, macd
    ma20 = sma(close, 20)
    atr14 = atr(df, 14)
"""

import pandas as pd
import numpy as np
import talib


# ============================================================
# 均线类
# ============================================================

def sma(series: pd.Series, period: int) -> pd.Series:
    """简单移动平均"""
    return pd.Series(talib.SMA(series.values, timeperiod=period), index=series.index)


def ema(series: pd.Series, period: int) -> pd.Series:
    """指数移动平均"""
    return pd.Series(talib.EMA(series.values, timeperiod=period), index=series.index)


def wma(series: pd.Series, period: int) -> pd.Series:
    """加权移动平均"""
    return pd.Series(talib.WMA(series.values, timeperiod=period), index=series.index)


def dema(series: pd.Series, period: int) -> pd.Series:
    """双重指数移动平均"""
    return pd.Series(talib.DEMA(series.values, timeperiod=period), index=series.index)


def tema(series: pd.Series, period: int) -> pd.Series:
    """三重指数移动平均"""
    return pd.Series(talib.TEMA(series.values, timeperiod=period), index=series.index)


# ============================================================
# 波动率类
# ============================================================

def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average True Range"""
    return pd.Series(
        talib.ATR(df['high'].values, df['low'].values, df['close'].values, timeperiod=period),
        index=df.index
    )


def natr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Normalized ATR (百分比)"""
    return pd.Series(
        talib.NATR(df['high'].values, df['low'].values, df['close'].values, timeperiod=period),
        index=df.index
    )


def trange(df: pd.DataFrame) -> pd.Series:
    """True Range"""
    return pd.Series(
        talib.TRANGE(df['high'].values, df['low'].values, df['close'].values),
        index=df.index
    )


# ============================================================
# 动量类
# ============================================================

def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """RSI"""
    return pd.Series(talib.RSI(series.values, timeperiod=period), index=series.index)


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    """MACD (返回 macd, signal, hist)"""
    m, s, h = talib.MACD(series.values, fastperiod=fast, slowperiod=slow, signalperiod=signal)
    return (
        pd.Series(m, index=series.index),
        pd.Series(s, index=series.index),
        pd.Series(h, index=series.index),
    )


def stoch(df: pd.DataFrame, k_period: int = 14, d_period: int = 3):
    """随机指标 (返回 k, d)"""
    k, d = talib.STOCH(
        df['high'].values, df['low'].values, df['close'].values,
        fastk_period=k_period, slowk_period=d_period, slowd_period=d_period
    )
    return pd.Series(k, index=df.index), pd.Series(d, index=df.index)


def cci(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """CCI"""
    return pd.Series(
        talib.CCI(df['high'].values, df['low'].values, df['close'].values, timeperiod=period),
        index=df.index
    )


def willr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Williams %R"""
    return pd.Series(
        talib.WILLR(df['high'].values, df['low'].values, df['close'].values, timeperiod=period),
        index=df.index
    )


def mfi(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Money Flow Index"""
    return pd.Series(
        talib.MFI(df['high'].values, df['low'].values, df['close'].values, df['vol'].values, timeperiod=period),
        index=df.index
    )


# ============================================================
# 趋势类
# ============================================================

def adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """ADX"""
    return pd.Series(
        talib.ADX(df['high'].values, df['low'].values, df['close'].values, timeperiod=period),
        index=df.index
    )


def plus_di(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """+DI"""
    return pd.Series(
        talib.PLUS_DI(df['high'].values, df['low'].values, df['close'].values, timeperiod=period),
        index=df.index
    )


def minus_di(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """-DI"""
    return pd.Series(
        talib.MINUS_DI(df['high'].values, df['low'].values, df['close'].values, timeperiod=period),
        index=df.index
    )


def aroon(df: pd.DataFrame, period: int = 14):
    """Aroon (返回 up, down)"""
    up, down = talib.AROON(df['high'].values, df['low'].values, timeperiod=period)
    return pd.Series(up, index=df.index), pd.Series(down, index=df.index)


# ============================================================
# 成交量类
# ============================================================

def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    """OBV"""
    return pd.Series(talib.OBV(close.values, volume.values), index=close.index)


def ad(df: pd.DataFrame) -> pd.Series:
    """Chaikin A/D Line"""
    return pd.Series(
        talib.AD(df['high'].values, df['low'].values, df['close'].values, df['vol'].values),
        index=df.index
    )


def adosc(df: pd.DataFrame, fast: int = 3, slow: int = 10) -> pd.Series:
    """Chaikin A/D Oscillator"""
    return pd.Series(
        talib.ADOSC(df['high'].values, df['low'].values, df['close'].values, df['vol'].values,
                    fastperiod=fast, slowperiod=slow),
        index=df.index
    )


# ============================================================
# 波动率通道
# ============================================================

def bbands(series: pd.Series, period: int = 20, nbdev: float = 2.0):
    """布林带 (返回 upper, middle, lower)"""
    upper, middle, lower = talib.BBANDS(series.values, timeperiod=period, nbdevup=nbdev, nbdevdn=nbdev)
    return (
        pd.Series(upper, index=series.index),
        pd.Series(middle, index=series.index),
        pd.Series(lower, index=series.index),
    )


def keltner(df: pd.DataFrame, period: int = 20, mult: float = 2.0):
    """Keltner Channel (返回 upper, middle, lower)"""
    middle = ema(df['close'], period)
    atr_val = atr(df, period)
    upper = middle + mult * atr_val
    lower = middle - mult * atr_val
    return upper, middle, lower


# ============================================================
# 形态识别
# ============================================================

def doji(df: pd.DataFrame) -> pd.Series:
    """Doji 形态"""
    return pd.Series(talib.CDLDOJI(df['open'].values, df['high'].values, df['low'].values, df['close'].values),
                     index=df.index)


def hammer(df: pd.DataFrame) -> pd.Series:
    """Hammer 形态"""
    return pd.Series(talib.CDLHAMMER(df['open'].values, df['high'].values, df['low'].values, df['close'].values),
                     index=df.index)


def engulfing(df: pd.DataFrame) -> pd.Series:
    """Engulfing 形态"""
    return pd.Series(
        talib.CDLENGULFING(df['open'].values, df['high'].values, df['low'].values, df['close'].values),
        index=df.index)


# ============================================================
# 工具函数
# ============================================================

def crossover(series1: pd.Series, series2: pd.Series) -> pd.Series:
    """检测上穿"""
    return (series1 > series2) & (series1.shift(1) <= series2.shift(1))


def crossunder(series1: pd.Series, series2: pd.Series) -> pd.Series:
    """检测下穿"""
    return (series1 < series2) & (series1.shift(1) >= series2.shift(1))


def highest(series: pd.Series, period: int) -> pd.Series:
    """滚动最高值"""
    return series.rolling(period).max()


def lowest(series: pd.Series, period: int) -> pd.Series:
    """滚动最低值"""
    return series.rolling(period).min()


def percentile(series: pd.Series, period: int) -> pd.Series:
    """滚动百分位 (0~1)"""
    return series.rolling(period).apply(lambda x: (x.iloc[-1] > x[:-1]).sum() / (len(x) - 1), raw=False)
