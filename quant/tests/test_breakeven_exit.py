"""
Unit tests for Three-Tier Breakeven Stop Loss Mechanism (Plan C: 1.5% BE + 1.5% Trailing).
"""
import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timezone, timedelta

from trading.exit_rules import evaluate_exit
from trading.risk import RiskController
from trading.models import ExitType
from backtest.engine import SLTPEngine


def test_evaluate_exit_long_breathing_phase():
    """Phase 1: peak_pnl < 1.5% -> Breakeven and Trailing remain dormant; only structural SL applies."""
    entry_price = 100.0
    stop_price = 97.0  # 3% stop
    peak_price = 100.8  # +0.8% peak (< 1.5%)
    price = 99.5  # Pulled back to -0.5%
    
    # In breathing phase, pullback from 100.8 to 99.5 (1.3% drop from peak) must NOT trigger trailing or BE
    result = evaluate_exit(
        direction=1,
        price=price,
        entry_price=entry_price,
        peak_price=peak_price,
        stop_price=stop_price,
        trailing_pct=0.015,
        take_profit_pct=0.15,
        be_threshold=0.015,
        be_buffer=0.002,
    )
    assert result is None, f"Should remain holding in breathing phase, got {result}"

    # Hits structural SL
    hit_sl = evaluate_exit(
        direction=1,
        price=96.9,
        entry_price=entry_price,
        peak_price=peak_price,
        stop_price=stop_price,
        trailing_pct=0.015,
        take_profit_pct=0.15,
        be_threshold=0.015,
        be_buffer=0.002,
    )
    assert hit_sl is not None
    assert hit_sl[0] == 'fixed_sl'


def test_evaluate_exit_long_breakeven_guard():
    """Phase 2: peak_pnl >= 1.5% -> Breakeven lock active at entry * 1.002."""
    entry_price = 100.0
    stop_price = 97.0
    peak_price = 101.8  # +1.8% peak (>= 1.5%)
    
    # Price still above floor -> hold
    assert evaluate_exit(
        direction=1,
        price=100.5,
        entry_price=entry_price,
        peak_price=peak_price,
        stop_price=stop_price,
        trailing_pct=0.015,
        be_threshold=0.015,
        be_buffer=0.002,
    ) is None

    # Price drops to entry level 100.1 (< 100.273)
    res = evaluate_exit(
        direction=1,
        price=100.1,
        entry_price=entry_price,
        peak_price=peak_price,
        stop_price=stop_price,
        trailing_pct=0.015,
        be_threshold=0.015,
        be_buffer=0.002,
    )
    assert res is not None
    assert res[0] in ('breakeven_sl', 'trailing_sl')
    assert res[1] > 0  # Protected in profit!

    # Test exact BE case: trail_pct disabled or wide (e.g. 0.05), so effective_sl = be_price (100.2)
    res_be = evaluate_exit(
        direction=1,
        price=100.15,
        entry_price=entry_price,
        peak_price=peak_price,
        stop_price=stop_price,
        trailing_pct=0.05,
        be_threshold=0.015,
        be_buffer=0.002,
    )
    assert res_be is not None
    assert res_be[0] == 'breakeven_sl'


def test_evaluate_exit_long_trending_trailing():
    """Phase 3: peak_pnl = +5.0% -> Trail price well above BE floor."""
    entry_price = 100.0
    stop_price = 97.0
    peak_price = 105.0  # +5.0% peak

    # Price 104.0 -> hold
    assert evaluate_exit(
        direction=1,
        price=104.0,
        entry_price=entry_price,
        peak_price=peak_price,
        stop_price=stop_price,
        trailing_pct=0.015,
        be_threshold=0.015,
        be_buffer=0.002,
    ) is None

    # Price drops to 103.0 (< 103.425)
    res = evaluate_exit(
        direction=1,
        price=103.0,
        entry_price=entry_price,
        peak_price=peak_price,
        stop_price=stop_price,
        trailing_pct=0.015,
        be_threshold=0.015,
        be_buffer=0.002,
    )
    assert res is not None
    assert res[0] == 'trailing_sl'
    assert abs(res[1] - 0.03) < 1e-4


def test_evaluate_exit_short_symmetry():
    """Verify short side symmetry for breathing, breakeven, and trailing phases."""
    entry_price = 100.0
    stop_price = 103.0
    
    # 1. Breathing phase: peak 99.3 (-0.7% gain for short, < 1.5%)
    assert evaluate_exit(
        direction=-1,
        price=100.5,
        entry_price=entry_price,
        peak_price=99.3,
        stop_price=stop_price,
        trailing_pct=0.015,
        be_threshold=0.015,
        be_buffer=0.002,
    ) is None

    # 2. Breakeven phase: peak 98.2 (+1.8% gain for short >= 1.5%)
    # be_price = 100 * (1 - 0.002) = 99.8
    res = evaluate_exit(
        direction=-1,
        price=99.9,
        entry_price=entry_price,
        peak_price=98.2,
        stop_price=stop_price,
        trailing_pct=0.05,
        be_threshold=0.015,
        be_buffer=0.002,
    )
    assert res is not None
    assert res[0] == 'breakeven_sl'
    assert res[1] > 0  # +0.1% profit for short

    # 3. Trending trailing phase: peak 95.0 (+5.0% gain for short)
    res_trail = evaluate_exit(
        direction=-1,
        price=96.5,
        entry_price=entry_price,
        peak_price=95.0,
        stop_price=stop_price,
        trailing_pct=0.015,
        be_threshold=0.015,
        be_buffer=0.002,
    )
    assert res_trail is not None
    assert res_trail[0] == 'trailing_sl'


def test_risk_controller_breakeven_integration():
    """Verify RiskController passes BE parameters and evaluates exits correctly."""
    rc = RiskController(be_threshold=0.015, be_buffer=0.002)
    assert rc.default_be_threshold == 0.015
    assert rc.default_be_buffer == 0.002

    positions = {
        'TESTUSDT': {
            'side': 'long',
            'entry_price': 100.0,
            'peak_price': 101.8,
            'stop_price': 97.0,
            'entry_time': datetime.now(timezone.utc).isoformat(),
        }
    }
    current_prices = {'TESTUSDT': 100.1}
    exits = rc.check_position_exits(positions, current_prices, mode='real')
    assert len(exits) == 1
    assert exits[0]['symbol'] == 'TESTUSDT'
    assert exits[0]['reason'] in ('breakeven_sl', 'trailing_sl')
    assert exits[0]['pnl_pct'] > 0
