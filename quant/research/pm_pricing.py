"""Fair probabilities for Hyperliquid price outcomes, and the volatility that feeds them.

Zero rates, zero drift in price (the log price drifts by -sigma^2/2). Time is in years.
"""
import numpy as np
from scipy.stats import norm

MINUTES_PER_YEAR = 525600


def binary_above(S, K, sigma, tau):
    """Probability that the price is above K at expiry."""
    if tau <= 0 or sigma <= 0:
        return float(S > K)
    d2 = (np.log(S / K) - 0.5 * sigma ** 2 * tau) / (sigma * np.sqrt(tau))
    return float(norm.cdf(d2))


def _first_passage(b, nu, sigma, tau):
    """Probability that a Brownian motion with drift nu and volatility sigma reaches b > 0 by tau."""
    s = sigma * np.sqrt(tau)
    return float(norm.cdf((-b + nu * tau) / s) + np.exp(2 * nu * b / sigma ** 2) * norm.cdf((-b - nu * tau) / s))


def touch_up(S, H, sigma, tau):
    """Probability that the price trades at or above H (H above the price) before expiry, monitored continuously."""
    if S >= H:
        return 1.0
    if tau <= 0 or sigma <= 0:
        return 0.0
    return _first_passage(np.log(H / S), -0.5 * sigma ** 2, sigma, tau)


def touch_down(S, H, sigma, tau):
    """Probability that the price trades at or below H (H below the price) before expiry.

    Reaching H below means the negated log price, which drifts by +sigma^2/2, reaches ln(S/H).
    """
    if S <= H:
        return 1.0
    if tau <= 0 or sigma <= 0:
        return 0.0
    return _first_passage(np.log(S / H), 0.5 * sigma ** 2, sigma, tau)


def realized_vol(close_1m, window_minutes):
    """Annualized volatility of the last window_minutes one-minute log returns."""
    c = np.asarray(close_1m, float)[-(window_minutes + 1):]
    r = np.diff(np.log(c))
    if len(r) < 2:
        return float('nan')
    return float(np.std(r, ddof=1) * np.sqrt(MINUTES_PER_YEAR))


def ewma_vol(close_1m, halflife_minutes):
    """Annualized exponentially weighted volatility of one-minute log returns, newest weighted most."""
    r = np.diff(np.log(np.asarray(close_1m, float)))
    if len(r) < 2:
        return float('nan')
    w = 0.5 ** (np.arange(len(r))[::-1] / halflife_minutes)
    return float(np.sqrt(np.sum(w * r ** 2) / np.sum(w)) * np.sqrt(MINUTES_PER_YEAR))
