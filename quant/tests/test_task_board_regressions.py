"""Offline regressions for TASK_BOARD T-16 and T-39..T-53.

All database writes use tmp_path; exchange operations are injected mocks.
"""
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest

from trading import db, state
from trading.models import Direction, ExitType, OrderStatus, TradeIntent, TradeRecord


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    resolve = lambda name='trading_log.db': str(tmp_path / name)
    monkeypatch.setattr(db, 'get_db_path', resolve)
    monkeypatch.setattr(state, 'get_db_path', resolve)
    return resolve


def test_t39_broker_uses_actual_cashflow_and_exact_coin():
    from quant.hl.broker import HyperliquidBroker
    broker = HyperliquidBroker.__new__(HyperliquidBroker)
    broker.account_address = 'test-account'
    broker._to_api_name = lambda symbol: 'xyz:SMSN'
    broker.info = MagicMock()
    broker.info.user_funding_history.return_value = [
        {'time': 20, 'hash': 'a', 'delta': {'coin': 'xyz:SMSN', 'usdc': '-0.12', 'fundingRate': '0.001'}},
        {'time': 20, 'hash': 'a', 'delta': {'coin': 'xyz:SMSN', 'usdc': '-0.12', 'fundingRate': '0.001'}},
        {'time': 30, 'hash': 'b', 'delta': {'coin': 'xyz:SMSN', 'usdc': '0.04', 'fundingRate': '-0.001'}},
        {'time': 30, 'hash': 'c', 'delta': {'coin': 'SMSN', 'usdc': '-9', 'fundingRate': '1'}},
        {'time': 10, 'hash': 'd', 'delta': {'coin': 'xyz:SMSN', 'usdc': '-5', 'fundingRate': '1'}},
        {'time': 41, 'hash': 'e', 'delta': {'coin': 'xyz:SMSN', 'usdc': '-5', 'fundingRate': '1'}},
    ]
    rows = broker.fetch_funding_rate_history('SAMSUNG', 10, 40)
    assert [r['timestamp'] for r in rows] == [20, 30]
    assert sum(r['fundingPaid'] for r in rows) == pytest.approx(0.08)
    broker.info.user_funding_history.assert_called_once_with('test-account', 10, 40)


def test_t49_auditor_excludes_forming_bar(tmp_path):
    from quant.hl.signal_auditor import SignalAuditor
    candle_db = str(tmp_path / 'candles.db')
    now_hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    with sqlite3.connect(candle_db) as conn:
        conn.execute('CREATE TABLE ohlcv_1h (ts TEXT,symbol TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL)')
        conn.executemany('INSERT INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', [
            ((now_hour - timedelta(hours=i)).strftime('%Y-%m-%d %H:%M:%S'), 'SNDK', 100, 101, 99, 100, 10)
            for i in range(30)])
    auditor = SignalAuditor(candle_db, str(tmp_path / 'audit.db'))
    candles = auditor.load_candles('SNDK')
    assert pd.to_datetime(candles.ts, utc=True).max() < now_hour


def test_t49_feed_rejects_invalid_bars_without_losing_valid_ones(monkeypatch):
    import quant.hl.feed_watch as module
    watcher = module.FeedWatcher()
    response = SimpleNamespace(status_code=200, json=lambda: [
        {'t': 3600000, 'o': '100', 'h': '101', 'l': '99', 'c': '100', 'v': '0'},
        {'t': 7200000, 'o': '100', 'h': '101', 'l': '99', 'v': '1'},
        {'t': 10800000, 'o': '100', 'h': '101', 'l': '99', 'c': 'NaN', 'v': '1'},
        {'t': 14400000, 'o': '100', 'h': '90', 'l': '99', 'c': '100', 'v': '1'}])
    monkeypatch.setattr(module.requests, 'post', lambda *a, **k: response)
    monkeypatch.setattr(module.socket, 'gethostbyname', lambda host: '8.8.8.8')
    candles = watcher.fetch_candles('SNDK')
    assert len(candles) == 1
    assert candles[0]['volume'] == 0


def test_t51_kr_list_has_one_authority():
    from trading.signal_builder import KR_STOCK_CODES
    from universe import config
    assert config.KR_STOCK_CODES is KR_STOCK_CODES


def test_t52_param_hash_changes_when_tp_changes():
    from backtest import presets
    assert 'tp8' in presets.PARAM_HASH
    changed = dict(presets.BREAKOUT_V20, take_profit=0.15)
    assert presets.build_param_hash(changed) != presets.PARAM_HASH


def test_t52_unknown_symbol_metadata_is_not_crypto():
    from config.symbol_pool import get_symbol_info
    assert get_symbol_info('UNCONFIGURED').get('sessions') != '24_7'


def test_t16_load_peaks_never_deletes_peak_bar_state(ledger):
    state.set_peak('SNDK', 102)
    state.set_peak_bar('SNDK', '2026-09-10 14:00:00')
    state.set_float(state.K_PEAK_EQUITY, 500)
    assert state.load_peaks() == [('peak_SNDK', '102.0')]
    assert state.get_peak_bar('SNDK') == '2026-09-10 14:00:00'


def test_t39_funding_pagination_and_overlap():
    from quant.hl.broker import HyperliquidBroker
    broker = HyperliquidBroker.__new__(HyperliquidBroker)
    broker.info = MagicMock()
    broker.account_address = 'test'
    broker._to_api_name = lambda symbol: 'xyz:SMSN'
    def entry(ts):
        return {'time': ts, 'hash': str(ts), 'delta': {'coin': 'xyz:SMSN', 'usdc': '-0.01'}}
    broker.info.user_funding_history.side_effect = [[entry(t) for t in range(1, 501)], [entry(500), entry(501)]]
    rows = broker.fetch_funding_rate_history('SAMSUNG', 0, 600)
    assert len(rows) == 501
    assert sum(r['fundingPaid'] for r in rows) == pytest.approx(5.01)
    assert broker.info.user_funding_history.call_args_list[1].args == ('test', 500, 600)


def test_t44_lifecycle_cleanup_clears_stop_intent(ledger):
    state.set_stop('SNDK', 100.2)
    state.set_float('desired_stop_SNDK', 100.2)
    state.delete_stop('SNDK')
    assert state.get_stop('SNDK') is None
    assert state.get_float('desired_stop_SNDK') is None

