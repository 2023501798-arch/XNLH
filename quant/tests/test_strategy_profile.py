"""
Unit tests for Strategy Behavior Protocol (StrategyProfile)
===========================================================
Ensures decoupling of execution behavior from TradingEngine:
- DEFAULT_BEHAVIOR_PARAMS integrity and frozen defaults
- StrategyVersion serialization and backward compatibility
- Dual-source parity for EOD / session schedules
- Custom behavior overriding without engine modification
"""
import sys
from pathlib import Path
import pytest
from datetime import datetime, timezone

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from trading.strategy_config import (
    DEFAULT_BEHAVIOR_PARAMS,
    StrategyVersion,
    CURRENT_VERSION,
)
from trading.signal_builder import _is_korean_symbol


def test_default_behavior_params_integrity():
    """Verify all 7 behavior protocol keys exist with expected types and frozen values."""
    expected_keys = {
        'dedup_bucket',
        'reversal_mode',
        'late_entry_max_min',
        'eod',
        'session_start',
        'holiday_guard',
        'min_history_bars',
    }
    assert set(DEFAULT_BEHAVIOR_PARAMS.keys()) == expected_keys

    # Frozen default values
    assert DEFAULT_BEHAVIOR_PARAMS['dedup_bucket'] == 'day'
    assert DEFAULT_BEHAVIOR_PARAMS['reversal_mode'] == 'close_only'
    assert DEFAULT_BEHAVIOR_PARAMS['late_entry_max_min'] == 65
    assert DEFAULT_BEHAVIOR_PARAMS['eod'] == {'US': 20, 'KR': 6}
    assert DEFAULT_BEHAVIOR_PARAMS['session_start'] == {'US': 13, 'KR': 0}
    assert DEFAULT_BEHAVIOR_PARAMS['holiday_guard'] is True
    assert DEFAULT_BEHAVIOR_PARAMS['min_history_bars'] == 72


def test_strategy_version_default_behavior():
    """Verify StrategyVersion automatically populates default behavior params."""
    sv = StrategyVersion(
        version='test_v1',
        factor='test_factor',
        factor_params={'hold_hours': 3},
        risk_params={'fixed_sl': 0.03},
        allocation_params={'mode': 'equal'},
        universe=['DRAM', 'SAMSUNG'],
    )
    assert sv.behavior_params == DEFAULT_BEHAVIOR_PARAMS
    d = sv.to_dict()
    assert 'behavior_params' in d
    assert d['behavior_params']['dedup_bucket'] == 'day'


def test_strategy_version_backward_compatibility():
    """Verify StrategyVersion works seamlessly when behavior_params is not provided."""
    sv = StrategyVersion(
        version='legacy_v1',
        factor='legacy_factor',
        factor_params={},
        risk_params={},
        allocation_params={},
        universe=[],
    )
    assert sv.behavior_params is not None
    assert sv.behavior_params.get('reversal_mode') == 'close_only'


def test_current_version_matches_defaults():
    """Verify CURRENT_VERSION matches DEFAULT_BEHAVIOR_PARAMS."""
    assert CURRENT_VERSION.behavior_params == DEFAULT_BEHAVIOR_PARAMS


def test_custom_behavior_override():
    """Verify custom behavior params can override individual or all keys."""
    custom = {
        'dedup_bucket': 'hour',
        'reversal_mode': 'full_reverse',
        'late_entry_max_min': None,
        'eod': {'US': 21, 'KR': 7},
        'session_start': {'US': 12, 'KR': 23},
        'holiday_guard': False,
        'min_history_bars': 48,
    }
    sv = StrategyVersion(
        version='custom_v1',
        factor='custom_factor',
        factor_params={},
        risk_params={},
        allocation_params={},
        universe=['DRAM'],
        behavior_params=custom,
    )
    assert sv.behavior_params['dedup_bucket'] == 'hour'
    assert sv.behavior_params['reversal_mode'] == 'full_reverse'
    assert sv.behavior_params['late_entry_max_min'] is None
    assert sv.behavior_params['holiday_guard'] is False
    assert sv.behavior_params['min_history_bars'] == 48


def test_eod_schedule_parity():
    """Verify EOD hours match Korean and US dual_mode session specifications."""
    eod = DEFAULT_BEHAVIOR_PARAMS['eod']
    assert eod['US'] == 20
    assert eod['KR'] == 6


def test_session_start_parity():
    """Verify session_start hours match Korean and US dual_mode specifications."""
    start = DEFAULT_BEHAVIOR_PARAMS['session_start']
    assert start['US'] == 13
    assert start['KR'] == 0


def test_engine_behavior_helper():
    """Test engine._behavior() reading priority and fallback mechanism."""
    from trading.engine import TradingEngine

    engine = TradingEngine(mode='shadow')
    
    # 1. Default fallback
    assert engine._behavior('dedup_bucket') == 'day'
    assert engine._behavior('reversal_mode') == 'close_only'
    assert engine._behavior('non_existent_key', 'fallback_val') == 'fallback_val'

    # 2. Custom override
    engine.behavior_params = {'dedup_bucket': 'hour', 'reversal_mode': 'full_reverse'}
    assert engine._behavior('dedup_bucket') == 'hour'
    assert engine._behavior('reversal_mode') == 'full_reverse'
    assert engine._behavior('late_entry_max_min') == 65  # falls back to DEFAULT_BEHAVIOR_PARAMS
