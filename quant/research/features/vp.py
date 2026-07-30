"""
Volume Profile (VP) 因子
========================
成交量在价格上的分布，提取关键特征。

核心概念:
- POC (Point of Control): 成交量最大的价格水平
- VAH (Value Area High): 价值区间上沿 (85%成交量)
- VAL (Value Area Low): 价值区间下沿 (15%成交量)
"""

import pandas as pd
import numpy as np
from typing import Tuple


def compute_vp_distribution(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    window: int = 48,
    n_bins: int = 20,
    step: int = 6,
) -> pd.DataFrame:
    """
    计算Volume Profile分布（优化版本）。

    在固定窗口内，统计成交量在价格上的分布。

    Args:
        high, low, close, volume: OHLCV数据
        window: 计算窗口（K线数）
        n_bins: 价格分箱数（减少以提高速度）
        step: 计算步长（每隔step个时间点计算一次）

    Returns:
        DataFrame，每行是一个时间点的VP特征
    """
    results = []

    # 预计算数组
    h_arr = high.values
    l_arr = low.values
    c_arr = close.values
    v_arr = volume.values
    idx = high.index

    for i in range(window, len(close), step):
        # 窗口内的数据
        h_window = h_arr[i-window:i]
        l_window = l_arr[i-window:i]
        c_window = c_arr[i-window:i]
        v_window = v_arr[i-window:i]

        # 价格范围
        price_min = l_window.min()
        price_max = h_window.max()

        if price_max == price_min or v_window.sum() == 0:
            continue

        # 价格分箱
        bins = np.linspace(price_min, price_max, n_bins + 1)
        bin_centers = (bins[:-1] + bins[1:]) / 2

        # 向量化计算成交量分布
        vol_per_bin = np.zeros(n_bins)

        for j in range(window):
            h, l, v = h_window[j], l_window[j], v_window[j]
            if v == 0:
                continue
            if h == l:
                # 成交量集中在该价格
                bin_idx = np.clip(np.searchsorted(bins, c_window[j]) - 1, 0, n_bins - 1)
                vol_per_bin[bin_idx] += v
            else:
                # 向量化计算重叠
                overlap_low = np.maximum(bins[:-1], l)
                overlap_high = np.minimum(bins[1:], h)
                overlap = np.maximum(0, overlap_high - overlap_low)
                ratio = overlap / (h - l)
                vol_per_bin += v * ratio

        # 归一化
        total_vol = vol_per_bin.sum()
        if total_vol == 0:
            continue
        vol_profile = vol_per_bin / total_vol

        # 提取VP特征
        current_price = c_arr[i]

        # POC (成交量最大的价格水平)
        poc_idx = np.argmax(vol_profile)
        poc_price = bin_centers[poc_idx]

        # 价值区间 (包含70%成交量的价格范围)
        cumulative = np.cumsum(vol_profile)

        # 从POC向两边扩展
        poc_cum = cumulative[poc_idx]

        # 向左找VAL (包含35%成交量)
        val_idx = poc_idx
        for k in range(poc_idx, -1, -1):
            if poc_cum - (cumulative[k] - vol_profile[k]) >= 0.35:
                val_idx = k
                break

        # 向右找VAH (包含35%成交量)
        vah_idx = poc_idx
        for k in range(poc_idx, n_bins):
            if cumulative[k] - poc_cum >= 0.35:
                vah_idx = k
                break

        val_price = bin_centers[val_idx]
        vah_price = bin_centers[vah_idx]

        # POC距离因子
        poc_distance = (current_price - poc_price) / poc_price

        # 价值区间位置因子 (0=VAL, 1=VAH)
        if vah_price == val_price:
            va_position = 0.5
        else:
            va_position = (current_price - val_price) / (vah_price - val_price)

        # 成交量分布偏度
        mean_price = np.sum(bin_centers * vol_profile)
        std_price = np.sqrt(np.sum((bin_centers - mean_price)**2 * vol_profile))
        if std_price > 0:
            skew = np.sum(((bin_centers - mean_price) / std_price)**3 * vol_profile)
        else:
            skew = 0

        # 成交量集中度 (POC附近20%价格区间内的成交量占比)
        poc_range = (price_max - price_min) * 0.2
        concentration = np.sum(vol_profile[np.abs(bin_centers - poc_price) <= poc_range])

        results.append({
            'ts': idx[i],
            'current_price': current_price,
            'poc_price': poc_price,
            'val_price': val_price,
            'vah_price': vah_price,
            'poc_distance': poc_distance,
            'va_position': va_position,
            'vp_skew': skew,
            'vp_concentration': concentration,
        })

    return pd.DataFrame(results).set_index('ts')


def compute_all(
    df: pd.DataFrame,
    window: int = 48,
    n_bins: int = 20,
    step: int = 6,
) -> pd.DataFrame:
    """
    计算所有VP因子。

    Args:
        df: DataFrame，包含 high, low, close, volume 列
        window: 计算窗口
        n_bins: 价格分箱数
        step: 计算步长

    Returns:
        DataFrame，包含所有VP因子
    """
    return compute_vp_distribution(
        high=df['high'],
        low=df['low'],
        close=df['close'],
        volume=df['volume'],
        window=window,
        n_bins=n_bins,
        step=step,
    )
