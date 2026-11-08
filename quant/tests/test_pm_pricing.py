"""Outcome pricing agrees with closed forms, with simulation, and behaves at the edges."""
import importlib.util
from pathlib import Path

import numpy as np
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('pm_pricing', ROOT / 'quant/research/pm_pricing.py')
pp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pp)


def paths(S, sigma, tau, n=20000, steps=2000, seed=7):
    rng = np.random.default_rng(seed)
    dt = tau / steps
    x = np.cumsum((-0.5 * sigma ** 2) * dt + sigma * np.sqrt(dt) * rng.standard_normal((n, steps)), axis=1)
    return S * np.exp(x)


def test_zero_drift_limit_is_the_reflection_formula():
    b, sigma, tau = np.log(90000 / 76000), 0.5, 23 / 365
    got = pp._first_passage(b, 0.0, sigma, tau)
    assert abs(got - 2 * (1 - norm.cdf(b / (sigma * np.sqrt(tau))))) < 1e-12
    assert abs(got - 0.177) < 0.002


def test_touch_matches_simulation_both_ways():
    S, sigma, tau = 100.0, 0.6, 10 / 365
    p = paths(S, sigma, tau)
    up_mc = (p.max(axis=1) >= 108).mean()
    down_mc = (p.min(axis=1) <= 93).mean()
    # discrete monitoring misses a few touches, so the simulation sits slightly below
    assert -0.005 < pp.touch_up(S, 108, sigma, tau) - up_mc < 0.02
    assert -0.005 < pp.touch_down(S, 93, sigma, tau) - down_mc < 0.02


def test_binary_matches_simulation():
    S, sigma, tau = 100.0, 0.6, 10 / 365
    end = paths(S, sigma, tau, steps=10)[:, -1]
    assert abs(pp.binary_above(S, 103, sigma, tau) - (end > 103).mean()) < 0.01


def test_touching_is_at_least_as_likely_as_ending_beyond():
    for K in (101, 110, 130):
        assert pp.touch_up(100, K, 0.5, 0.05) >= pp.binary_above(100, K, 0.5, 0.05)


def test_more_volatility_or_more_time_makes_a_touch_more_likely():
    vols = [pp.touch_up(100, 115, s, 0.05) for s in (0.2, 0.4, 0.8)]
    times = [pp.touch_up(100, 115, 0.5, t) for t in (0.01, 0.05, 0.2)]
    assert vols == sorted(vols) and times == sorted(times)


def test_edges():
    assert pp.touch_up(100, 100, 0.5, 0.1) == 1.0 and pp.touch_down(100, 101, 0.5, 0.1) == 1.0
    assert pp.touch_up(100, 120, 0.5, 0) == 0.0
    assert pp.binary_above(101, 100, 0.5, 0) == 1.0 and pp.binary_above(99, 100, 0.5, 0) == 0.0


def test_volatility_estimates():
    assert pp.realized_vol(np.full(200, 50.0), 60) == 0.0
    rng = np.random.default_rng(3)
    sigma = 0.8
    r = sigma / np.sqrt(pp.MINUTES_PER_YEAR) * rng.standard_normal(5000)
    close = 100 * np.exp(np.concatenate([[0], np.cumsum(r)]))
    assert abs(pp.realized_vol(close, 4000) / sigma - 1) < 0.1
    assert abs(pp.ewma_vol(close, 1000) / sigma - 1) < 0.1
