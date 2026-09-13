"""
Black-Scholes 期权定价模型
=========================
用于:
1. 独立计算理论价格 (与交易所 markPrice 对比)
2. 计算隐含波动率 (从市场价反推)
3. 计算全链 Greeks

公式参考: Black-Scholes (1973) 欧式期权
"""
import math
from functools import wraps
import numpy as np
from scipy.stats import norm
from scipy.optimize import brentq
from typing import Optional


def _validate_inputs(s, k, t, r, sigma):
    if not all(math.isfinite(x) for x in (s, k, t, r, sigma)):
        raise ValueError('Pricing inputs must be finite')
    if s <= 0 or k <= 0 or t < 0 or sigma < 0:
        raise ValueError('Invalid spot, strike, maturity or volatility')


def _validated(fn):
    @wraps(fn)
    def checked(s, k, t, r, sigma, *args, **kwargs):
        _validate_inputs(s, k, t, r, sigma)
        value = fn(s, k, t, r, sigma, *args, **kwargs)
        if not math.isfinite(value):
            raise ValueError('Pricing result outside finite numeric range')
        return value
    return checked


def _d1(s: float, k: float, t: float, r: float, sigma: float) -> float:
    """计算 d1"""
    if t <= 0 or sigma <= 0:
        return 0.0
    return (np.log(s / k) + (r + 0.5 * sigma ** 2) * t) / (sigma * np.sqrt(t))


def _d2(s: float, k: float, t: float, r: float, sigma: float) -> float:
    """计算 d2"""
    return _d1(s, k, t, r, sigma) - sigma * np.sqrt(t)


@_validated
def call_price(s: float, k: float, t: float, r: float, sigma: float) -> float:
    """欧式看涨期权价格

    Args:
        s: 标的现价
        k: 行权价
        t: 到期时间 (年)
        r: 无风险利率
        sigma: 波动率
    """
    if t <= 0:
        return max(s - k, 0)
    if sigma <= 0:
        return max(s - k * np.exp(-r * t), 0)
    d1 = _d1(s, k, t, r, sigma)
    d2 = _d2(s, k, t, r, sigma)
    return s * norm.cdf(d1) - k * np.exp(-r * t) * norm.cdf(d2)


@_validated
def put_price(s: float, k: float, t: float, r: float, sigma: float) -> float:
    """欧式看跌期权价格"""
    if t <= 0:
        return max(k - s, 0)
    if sigma <= 0:
        return max(k * np.exp(-r * t) - s, 0)
    d1 = _d1(s, k, t, r, sigma)
    d2 = _d2(s, k, t, r, sigma)
    return k * np.exp(-r * t) * norm.cdf(-d2) - s * norm.cdf(-d1)


def option_price(s: float, k: float, t: float, r: float, sigma: float,
                 is_call: bool = True) -> float:
    """通用期权定价"""
    if is_call:
        return call_price(s, k, t, r, sigma)
    return put_price(s, k, t, r, sigma)


# === Greeks ===

@_validated
def delta(s: float, k: float, t: float, r: float, sigma: float,
          is_call: bool = True) -> float:
    """Delta: 期权价格对标的价格的敏感度"""
    if t <= 0 or sigma <= 0:
        boundary = k * np.exp(-r * t) if t > 0 else k
        return 1.0 if (is_call and s > boundary) else (0.0 if is_call else (-1.0 if s < boundary else 0.0))
    d1 = _d1(s, k, t, r, sigma)
    return norm.cdf(d1) if is_call else (norm.cdf(d1) - 1)


@_validated
def gamma(s: float, k: float, t: float, r: float, sigma: float) -> float:
    """Gamma: Delta 对标的价格的二阶导"""
    if t <= 0 or sigma <= 0:
        return 0.0
    d1 = _d1(s, k, t, r, sigma)
    return norm.pdf(d1) / (s * sigma * np.sqrt(t))


@_validated
def theta(s: float, k: float, t: float, r: float, sigma: float,
          is_call: bool = True) -> float:
    """Theta: 时间衰减 (每天)"""
    if t <= 0:
        return 0.0
    if sigma == 0:
        discounted = k * np.exp(-r * t)
        if is_call and s > discounted:
            return -r * discounted / 365
        if not is_call and s < discounted:
            return r * discounted / 365
        return 0.0
    d1 = _d1(s, k, t, r, sigma)
    d2 = _d2(s, k, t, r, sigma)
    # BS theta 是年化的; 转为每天
    if is_call:
        theta_annual = (-s * norm.pdf(d1) * sigma / (2 * np.sqrt(t))
                        - r * k * np.exp(-r * t) * norm.cdf(d2))
    else:
        theta_annual = (-s * norm.pdf(d1) * sigma / (2 * np.sqrt(t))
                        + r * k * np.exp(-r * t) * norm.cdf(-d2))
    return theta_annual / 365.0


@_validated
def vega(s: float, k: float, t: float, r: float, sigma: float) -> float:
    """Vega: IV 变化 1% 对期权价格的影响"""
    if t <= 0 or sigma <= 0:
        return 0.0
    d1 = _d1(s, k, t, r, sigma)
    return s * norm.pdf(d1) * np.sqrt(t) / 100.0


# === 隐含波动率反推 ===

def implied_vol(market_price: float, s: float, k: float, t: float,
                r: float, is_call: bool = True,
                tol: float = 1e-6, max_iter: int = 100) -> Optional[float]:
    """从市场价格反推隐含波动率

    使用 Brent 求根法。

    Returns:
        隐含波动率 (年化), 或 None (无法求解)
    """
    if not all(math.isfinite(x) for x in (market_price, s, k, t, r, tol)):
        return None
    if market_price < 0 or t <= 0 or s <= 0 or k <= 0 or tol <= 0 or max_iter <= 0:
        return None

    # 检查价格是否在无套利边界内
    if is_call:
        intrinsic = max(s - k * np.exp(-r * t), 0)
        if market_price < intrinsic or market_price > s:
            return None
    else:
        intrinsic = max(k * np.exp(-r * t) - s, 0)
        if market_price < intrinsic or market_price > k * np.exp(-r * t):
            return None

    if market_price == intrinsic:
        return 0.0

    def _diff(sigma):
        return option_price(s, k, t, r, sigma, is_call) - market_price

    try:
        return brentq(_diff, 1e-6, 10.0, xtol=tol, maxiter=max_iter)
    except (ValueError, RuntimeError):
        return None


# === 批量计算 ===

def compute_greeks_batch(df, spot: float, r: float = 0.045,
                         dte_col: str = 'dte', strike_col: str = 'strike',
                         side_col: str = 'side'):
    """为 DataFrame 批量计算 BS Greeks

    Args:
        df: 含 dte, strike, side 列的 DataFrame
        spot: 标的现价
        r: 无风险利率

    Returns:
        DataFrame 增加 bs_price, bs_delta, bs_gamma, bs_theta, bs_vega 列
    """
    df = df.copy()
    df['bs_price'] = 0.0
    df['bs_delta'] = 0.0
    df['bs_gamma'] = 0.0
    df['bs_theta'] = 0.0
    df['bs_vega'] = 0.0

    for idx, row in df.iterrows():
        t = max(row[dte_col] / 365.0, 0.0)
        k = row[strike_col]
        is_call = row[side_col] == 'CALL'

        sigma = row.get('mark_iv', float('nan'))
        if not math.isfinite(sigma) or sigma < 0:
            for col in ['bs_price', 'bs_delta', 'bs_gamma', 'bs_theta', 'bs_vega']:
                df.at[idx, col] = float('nan')
            continue
        if row[side_col] not in {'CALL', 'PUT'}:
            raise ValueError('Invalid option type in chain')
        if sigma >= 0:
            df.at[idx, 'bs_price'] = option_price(spot, k, t, r, sigma, is_call)
            df.at[idx, 'bs_delta'] = delta(spot, k, t, r, sigma, is_call)
            df.at[idx, 'bs_gamma'] = gamma(spot, k, t, r, sigma)
            df.at[idx, 'bs_theta'] = theta(spot, k, t, r, sigma, is_call)
            df.at[idx, 'bs_vega'] = vega(spot, k, t, r, sigma)

    return df
