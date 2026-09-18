"""
IV 分析工具
===========
- Volatility Smile/Skew (波动率微笑/偏斜)
- IV Term Structure (波动率期限结构)
- IV Rank / IV Percentile (历史百分位)
- Put/Call IV Skew (看跌看涨 IV 偏差)
"""
import pandas as pd
import numpy as np
from datetime import datetime, timezone
from typing import Optional


def volatility_smile(df: pd.DataFrame, expiry: Optional[str] = None) -> pd.DataFrame:
    """计算波动率微笑 (同到期日, 不同行权价的 IV)

    Args:
        df: 含 strike, mark_iv, side, expiry_date 列的期权链 DataFrame
        expiry: 指定到期日 (YYMMDD), 不指定则取最近到期日

    Returns:
        DataFrame with strike, call_iv, put_iv, midpoint_iv
    """
    df = df[df['mark_iv'] > 0].copy()

    if expiry is None:
        # 取最近的有效到期日
        expiries = sorted(df['expiry_date'].unique())
        if not expiries:
            return pd.DataFrame()
        expiry = expiries[0]

    subset = df[df['expiry_date'] == expiry]
    calls = subset[subset['side'] == 'CALL'][['strike', 'mark_iv']].rename(
        columns={'mark_iv': 'call_iv'}
    )
    puts = subset[subset['side'] == 'PUT'][['strike', 'mark_iv']].rename(
        columns={'mark_iv': 'put_iv'}
    )

    merged = calls.merge(puts, on='strike', how='outer')
    merged['midpoint_iv'] = merged[['call_iv', 'put_iv']].mean(axis=1)
    merged['expiry'] = expiry
    merged = merged.sort_values('strike').reset_index(drop=True)

    return merged


def iv_term_structure(df: pd.DataFrame, spot: float,
                      moneyness: float = 1.0) -> pd.DataFrame:
    """计算 IV 期限结构 (同行权价, 不同到期日的 IV)

    Args:
        df: 期权链 DataFrame
        spot: 标的现价
        moneyness: 行权价/现价 比率 (1.0 = ATM, 0.9 = 10% OTM call)

    Returns:
        DataFrame with expiry_date, dte, atm_iv
    """
    target_strike = spot * moneyness
    df = df[df['mark_iv'] > 0].copy()

    # 找最接近目标行权价的合约
    results = []
    for exp in sorted(df['expiry_date'].unique()):
        subset = df[df['expiry_date'] == exp]
        if subset.empty:
            continue

        # 找最接近 target_strike 的 call
        calls = subset[subset['side'] == 'CALL']
        if calls.empty:
            continue

        nearest = calls.iloc[(calls['strike'] - target_strike).abs().argmin()]
        dte = nearest.get('dte', 0)

        results.append({
            'expiry_date': exp,
            'dte': dte,
            'strike': nearest['strike'],
            'atm_iv': nearest['mark_iv'],
            'symbol': nearest['symbol'],
        })

    return pd.DataFrame(results)


def put_call_skew(df: pd.DataFrame, expiry: str,
                  spot: float, delta_target: float = 0.25) -> dict:
    """计算 Put/Call IV Skew (25-delta skew)

    Skew = IV(25Δ Put) - IV(25Δ Call)
    正值 = 保护性看跌需求高 (市场偏空)

    Args:
        df: 期权链 DataFrame
        expiry: 到期日
        spot: 标的现价
        delta_target: 目标 delta (通常 0.25 或 0.10)

    Returns:
        {'skew': float, 'put_iv': float, 'call_iv': float, 'put_strike': ..., 'call_strike': ...}
    """
    subset = df[(df['expiry_date'] == expiry) & (df['mark_iv'] > 0)]
    calls = subset[subset['side'] == 'CALL'].sort_values('strike')
    puts = subset[subset['side'] == 'PUT'].sort_values('strike')

    if calls.empty or puts.empty:
        return {}

    # 找 delta 最接近 delta_target 的 call 和 put
    # Call delta 范围: 0 → 1 (strike 低到高)
    # Put delta 范围: -1 → 0 (strike 低到高)
    # 25Δ OTM Call: delta ≈ 0.25 (高行权价)
    # 25Δ OTM Put: delta ≈ -0.25 (低行权价)

    call_25 = calls.iloc[(calls['delta'].abs() - delta_target).abs().argmin()]
    put_25 = puts.iloc[(puts['delta'].abs() - delta_target).abs().argmin()]

    skew = put_25['mark_iv'] - call_25['mark_iv']

    return {
        'expiry': expiry,
        'delta_target': delta_target,
        'put_iv': put_25['mark_iv'],
        'call_iv': call_25['mark_iv'],
        'put_strike': put_25['strike'],
        'call_strike': call_25['strike'],
        'skew': skew,
        'spot': spot,
    }


def iv_rank(current_iv: float, historical_ivs: pd.Series) -> float:
    """计算 IV Rank

    IVRank = (current - min) / (max - min) * 100

    Args:
        current_iv: 当前 ATM IV
        historical_ivs: 历史 ATM IV 序列

    Returns:
        0-100 的百分位
    """
    if not np.isfinite(current_iv) or current_iv < 0:
        raise ValueError('Invalid current IV')
    historical_ivs = historical_ivs[np.isfinite(historical_ivs) & (historical_ivs >= 0)]
    if historical_ivs.empty or len(historical_ivs) < 2:
        return 50.0
    iv_min = historical_ivs.min()
    iv_max = historical_ivs.max()
    if iv_max == iv_min:
        return 50.0
    return float(np.clip((current_iv - iv_min) / (iv_max - iv_min) * 100, 0, 100))


def iv_percentile(current_iv: float, historical_ivs: pd.Series) -> float:
    """计算 IV Percentile

    当前 IV 在历史中的百分位排名。

    Returns:
        0-100
    """
    if not np.isfinite(current_iv) or current_iv < 0:
        raise ValueError('Invalid current IV')
    historical_ivs = historical_ivs[np.isfinite(historical_ivs) & (historical_ivs >= 0)]
    if historical_ivs.empty:
        return 50.0
    return (historical_ivs < current_iv).mean() * 100


def summarize_chain(df: pd.DataFrame, spot: float) -> dict:
    """期权链快速摘要

    Returns:
        {'atm_iv': ..., 'skew_25d': ..., 'term_slope': ..., 'iv_rank': ...}
    """
    df = df[df['mark_iv'] > 0].copy()
    if df.empty:
        return {}

    expiries = sorted(df['expiry_date'].unique())
    nearest_exp = expiries[0]

    # ATM IV (最近到期日)
    calls = df[(df['expiry_date'] == nearest_exp) & (df['side'] == 'CALL')]
    if calls.empty:
        return {}
    atm_call = calls.iloc[(calls['strike'] - spot).abs().argmin()]
    atm_iv = atm_call['mark_iv']

    # 25-delta skew
    skew_data = put_call_skew(df, nearest_exp, spot, 0.25)

    # 期限结构斜率 (近月 vs 远月 ATM IV)
    term = iv_term_structure(df, spot, moneyness=1.0)
    term_slope = 0
    if len(term) >= 2:
        term_slope = term.iloc[-1]['atm_iv'] - term.iloc[0]['atm_iv']

    return {
        'spot': spot,
        'nearest_expiry': nearest_exp,
        'atm_iv': atm_iv,
        'atm_strike': atm_call['strike'],
        'skew_25d': skew_data.get('skew', 0) if skew_data else 0,
        'term_slope': term_slope,
        'total_contracts': len(df),
        'expiries_count': len(expiries),
        'expiries': expiries,
    }
