"""
盘口特征工程

从 orderbook_snapshots 表提取可交易特征。
每个特征对应一个市场微观结构现象。

特征分类:
1. 不平衡类 — 买卖压力不对称
2. 挂单类   — 大单挂撤行为
3. 成交类   — 主动买卖力量
4. 突破类   — 真假突破判断
"""

import pandas as pd
import numpy as np


def imbalance_ratio(df: pd.DataFrame) -> pd.Series:
    """
    盘口不平衡度

    正值 = 买压大 (bid > ask)
    负值 = 卖压大 (ask > bid)

    原始数据已有 imbalance 列，直接用。
    """
    return df['imbalance']


def imbalance_change(df: pd.DataFrame, periods: int = 1) -> pd.Series:
    """
    盘口不平衡变化

    短时间内不平衡度的变化量。
    正值 = 买压在增加 (买盘挂入/卖盘撤走)
    负值 = 卖压在增加 (卖盘挂入/买盘撤走)
    """
    return df['imbalance'].diff(periods)


def spread_ratio(df: pd.DataFrame) -> pd.Series:
    """
    价差比率

    spread / mid_price
    值越小 = 流动性越好
    值越大 = 流动性越差
    """
    return df['spread'] / (df['mid_price'] + 1e-10)


def bid_wall_strength(df: pd.DataFrame) -> pd.Series:
    """
    买盘墙强度

    bid_total / (bid_total + ask_total)
    > 0.5 = 买盘挂单多
    < 0.5 = 卖盘挂单多
    """
    return df['bid_total'] / (df['bid_total'] + df['ask_total'] + 1e-10)


def wall_change(df: pd.DataFrame, periods: int = 1) -> pd.Series:
    """
    挂单量变化

    检测大单挂撤:
    正值 = 挂单增加 (可能在防守)
    负值 = 挂单撤走 (可能要突破)
    """
    bid_chg = df['bid_total'].diff(periods)
    ask_chg = df['ask_total'].diff(periods)
    return bid_chg - ask_chg  # 正=买盘增加更多, 负=卖盘增加更多


def trade_pressure(df: pd.DataFrame) -> pd.Series:
    """
    成交压力

    buy_ratio: 买盘成交占比
    > 0.5 = 主动买多 (看涨)
    < 0.5 = 主动卖多 (看跌)
    """
    return df['buy_ratio']


def trade_pressure_change(df: pd.DataFrame, periods: int = 1) -> pd.Series:
    """
    成交压力变化

    检测主动买卖力量的转变。
    正值 = 买方力量在增强
    负值 = 卖方力量在增强
    """
    return df['buy_ratio'].diff(periods)


def price_wall_ratio(df: pd.DataFrame) -> pd.Series:
    """
    价格 vs 挂单比率

    当前价格附近挂单量 / 总挂单量
    用于判断突破后的支撑/阻力强度
    """
    # 买一附近挂单 / 总买盘
    bid1_ratio = df['bid1_vol'] / (df['bid_total'] + 1e-10)
    ask1_ratio = df['ask1_vol'] / (df['ask_total'] + 1e-10)
    return bid1_ratio - ask1_ratio  # 正=买一更厚, 负=卖一更厚


def iceberg_signal(df: pd.DataFrame, periods: int = 3) -> pd.Series:
    """
    冰山单信号

    检测: 挂单量不变但成交量大 → 可能有冰山单在吃
    条件: bid_total 稳定 + 买盘成交大 → 卖方隐藏大单
    """
    wall_stable = df['bid_total'].rolling(periods).std() < df['bid_total'].rolling(periods).mean() * 0.1
    high_buy = df['buy_ratio'] > 0.6
    return (wall_stable & high_buy).astype(int)


def breakout_quality(df: pd.DataFrame, lookback: int = 12) -> pd.Series:
    """
    突破质量评分

    综合多个盘口指标判断突破是否真实:
    - 买压增加 (imbalance_change > 0)
    - 主动买增加 (buy_ratio > 0.55)
    - 卖墙被吃 (ask_total 下降)

    返回: 0-1 评分, 越高越可能是真突破
    """
    imb_chg = imbalance_change(df, lookback)
    trade_pres = trade_pressure(df).rolling(lookback).mean()
    wall_chg = df['ask_total'].diff(lookback)

    # 归一化到 0-1
    imb_score = (imb_chg > 0).astype(float)
    trade_score = (trade_pres > 0.55).astype(float)
    wall_score = (wall_chg < 0).astype(float)  # 卖墙减少

    return (imb_score + trade_score + wall_score) / 3


def liquidity_grab_signal(df: pd.DataFrame, lookback: int = 6) -> pd.Series:
    """
    流动性扫盘信号 (Liquidity Grab)

    检测: 价格突破 → 挂单撤走 → 成交减少 → 可能是假突破
    条件:
    - 价格在高位 (相对 lookback 内)
    - 买盘挂单减少
    - 主动买减少
    """
    price_high = df['last_price'] > df['last_price'].rolling(lookback).quantile(0.9)
    wall_decreasing = df['bid_total'].diff(lookback) < 0
    buy_decreasing = df['buy_ratio'].rolling(lookback).mean() < 0.45

    return (price_high & wall_decreasing & buy_decreasing).astype(int)


def compute_all(df: pd.DataFrame) -> pd.DataFrame:
    """计算所有盘口特征"""
    features = pd.DataFrame(index=df.index)

    # 不平衡类
    features['imbalance'] = imbalance_ratio(df)
    features['imbalance_chg_1'] = imbalance_change(df, 1)
    features['imbalance_chg_3'] = imbalance_change(df, 3)

    # 挂单类
    features['bid_wall_str'] = bid_wall_strength(df)
    features['wall_chg_1'] = wall_change(df, 1)
    features['wall_chg_3'] = wall_change(df, 3)
    features['price_wall_ratio'] = price_wall_ratio(df)

    # 成交类
    features['trade_pressure'] = trade_pressure(df)
    features['trade_pres_chg_1'] = trade_pressure_change(df, 1)
    features['trade_pres_chg_3'] = trade_pressure_change(df, 3)

    # 综合类
    features['spread_ratio'] = spread_ratio(df)
    features['iceberg'] = iceberg_signal(df)
    features['breakout_quality'] = breakout_quality(df)
    features['liquidity_grab'] = liquidity_grab_signal(df)

    return features
