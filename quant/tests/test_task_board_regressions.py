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
from trading.monitor import Monitor


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    resolve = lambda name='trading_log.db': str(tmp_path / name)
    monkeypatch.setattr(db, 'get_db_path', resolve)
    monkeypatch.setattr(state, 'get_db_path', resolve)
    from trading.event_log import event_log
    event_log._init_db()
    monitor = Monitor(resolve())
    return monitor


def record(trade_id='roundtrip'):
    now = datetime.now(timezone.utc)
    trade = TradeRecord(
        id=trade_id, symbol='SNDK', direction=Direction.LONG,
        alpha_name='dual_mode_1h', entry_price=100, exit_price=101,
        quantity=1, entry_time=now - timedelta(hours=1), exit_time=now,
        exit_type=ExitType.SIGNAL, pnl=0.9, pnl_pct=0.009,
        fee_total=0.1, score=0, confidence=0, reason='signal')
    trade.trade_id = trade_id
    return trade


@pytest.fixture
def engine(ledger, monkeypatch):
    import trading.engine as module
    from trading.event_log import event_log
    eng = module.TradingEngine.__new__(module.TradingEngine)
    eng.mode = 'real'
    eng.exchange = MagicMock()
    eng.exchange.fee_taker = 0.0005
    eng.exchange.fee_maker = 0.0002
    eng.exchange.get_price.return_value = 101.0
    eng.exchange.fetch_funding_rate_history.return_value = []
    eng.alpha = SimpleNamespace(factor_name='dual_mode_1h')
    eng.risk = SimpleNamespace(default_sl=0.03, default_be_threshold=0.015,
                               default_be_buffer=0.002, default_trailing=0.015)
    eng.monitor = ledger
    eng.order_mgr = MagicMock()
    eng.alert = MagicMock()
    eng.drawdown_monitor = MagicMock()
    eng.peak_prices = {'SNDK': 102.0}
    monkeypatch.setattr(module, 'snapshot', MagicMock())
    entry = datetime.now(timezone.utc) - timedelta(hours=1)
    with db.get_connection() as conn:
        conn.execute(
            'INSERT INTO event_log (timestamp,event_type,trade_id,symbol,data,created_at) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (entry.isoformat(), 'position_opened', 'roundtrip', 'SNDK',
             json.dumps({'direction': 'LONG', 'entry_price': 100, 'quantity': 1}), entry.isoformat()))
    event_log.order_filled('roundtrip', 'SNDK', 'entry', 100, 1, 0.02)

    def fill(order):
        order.status = OrderStatus.FILLED
        order.filled_price = 101.0
        order.filled_quantity = 1.0
        order.fee = 0.03
        order.exchange_order_id = '900'
        return None

    eng.exchange.submit_order.side_effect = fill
    eng.exchange.fetch_my_trades.return_value = [{
        'id': 'fill-900', 'order': '900', 'side': 'sell', 'price': 101,
        'amount': 1, 'timestamp': int(datetime.now(timezone.utc).timestamp() * 1000),
        'fee': {'cost': 0.03}}]
    return eng


def positions():
    return {'SNDK': {'side': 'long', 'entry_price': 100.0, 'quantity': 1.0,
                     'entry_time': datetime.now(timezone.utc) - timedelta(hours=1)}}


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


def test_t39_exit_net_pnl_includes_actual_funding_and_entry_fee(engine):
    engine.exchange.fetch_funding_rate_history.return_value = [{'fundingPaid': 0.12, 'fundingRate': 0.8}]
    assert engine._execute_exit('SNDK', 'signal', positions())
    with db.get_connection() as conn:
        row = conn.execute('SELECT pnl, pnl_pct, fee_total, funding_paid FROM trades').fetchone()
    assert row == pytest.approx((0.83, 0.0083, 0.05, 0.12))


def test_t40_monitor_is_idempotent_without_event_log(ledger):
    assert ledger.log_trade(record()) is True
    assert ledger.log_trade(record()) is False
    with db.get_connection() as conn:
        assert conn.execute('SELECT count(*) FROM trades').fetchone()[0] == 1


def test_t40_exit_tail_failure_cannot_skip_cleanup(engine, monkeypatch):
    import trading.engine as module
    monkeypatch.setattr(module.event_log, 'position_closed', MagicMock(side_effect=RuntimeError('locked')))
    engine.alert.trade_close.side_effect = RuntimeError('notification down')
    pos = positions()
    assert engine._execute_exit('SNDK', 'signal', pos)
    assert 'SNDK' not in pos
    assert 'SNDK' not in engine.peak_prices
    engine._reconcile_external_exit('SNDK')
    with db.get_connection() as conn:
        assert conn.execute('SELECT count(*) FROM trades').fetchone()[0] == 1
    assert engine.drawdown_monitor.record_trade_result.call_count == 1


def test_t41_positive_stop_fill_is_not_take_profit(engine):
    engine._save_active_stop_order('SNDK', 'sl', '900', 100.2)
    engine._reconcile_external_exit('SNDK')
    with db.get_connection() as conn:
        row = conn.execute('SELECT exit_type, fee_total FROM trades').fetchone()
    assert row[0] == 'breakeven_sl'
    assert row[1] == pytest.approx(0.05)


def test_t41_unidentified_external_fill_is_not_guessed_from_pnl(engine):
    engine._reconcile_external_exit('SNDK')
    with db.get_connection() as conn:
        assert conn.execute('SELECT exit_type FROM trades').fetchone()[0] == 'external'


def test_t44_persistence_failure_keeps_tight_stop_and_alerts(engine, monkeypatch):
    state.set_stop('SNDK', 97.0)
    engine.exchange.submit_stop_loss.return_value = '900'
    monkeypatch.setattr(state, 'set_stop', MagicMock(side_effect=sqlite3.OperationalError('locked')))
    engine._arm_exchange_breakeven_stops({'SNDK': {
        'side': 'long', 'entry_price': 100, 'quantity': 1, 'peak_price': 102}})
    assert engine._get_dynamic_sl_price('SNDK', 100, 'long') >= 100.2
    assert any('CRITICAL' in str(c) for c in engine.alert.error.call_args_list)


@pytest.mark.parametrize('raw, expected', [(1.13, 1.13), (1.139, 1.13), (0.3, 0.3)])
def test_t43_order_size_preserves_exact_step(raw, expected):
    from trading.order_manager import OrderManager
    intent = TradeIntent(symbol='SNDK', direction=Direction.LONG, weight=1,
                         score=1, confidence=1, alpha_name='dual_mode_1h', stop_loss=0.03,
                         take_profit=0.08, trailing_sl=0.015, timeout_hours=3, reason='test')
    order = OrderManager().process_intent(intent, 100, raw * 100 / 2, {})
    assert order.quantity == pytest.approx(expected)


def test_t43_zero_free_margin_must_not_fall_back_to_full_budget():
    from trading.order_manager import OrderManager
    intent = TradeIntent(symbol='SNDK', direction=Direction.LONG, weight=1,
                         score=1, confidence=1, alpha_name='dual_mode_1h', stop_loss=0.03,
                         take_profit=0.08, trailing_sl=0.015, timeout_hours=3, reason='test')
    assert OrderManager().process_intent(intent, 100, 500, {}, available_free_margin=0) is None


def test_t45_report_uses_requested_day_not_latest_equity(ledger):
    from trading.daily_report import DailyReportGenerator
    with db.get_connection() as conn:
        conn.executemany('INSERT INTO equity VALUES (?, ?, ?, ?)', [
            ('2026-09-09T23:59:00+00:00', 100, 100, 0),
            ('2026-09-10T00:00:00+00:00', 100, 100, 0),
            ('2026-09-10T12:00:00+00:00', 80, 80, 0),
            ('2026-09-11T12:00:00+00:00', 200, 200, 0)])
    metrics = DailyReportGenerator().generate_report('2026-09-10')
    assert metrics.equity == 80
    assert metrics.max_drawdown == pytest.approx(0.2)
    assert metrics.exposure_pct is None  # no historical notional snapshot


def test_t45_trade_not_counted_again_on_late_ingestion_day(ledger):
    from trading.daily_report import DailyReportGenerator
    trade = record()
    trade.entry_time = datetime(2026, 9, 10, tzinfo=timezone.utc)
    trade.exit_time = datetime(2026, 9, 10, 2, tzinfo=timezone.utc)
    ledger.log_trade(trade)
    with db.get_connection() as conn:
        conn.execute("UPDATE trades SET ts='2026-09-11T01:00:00+00:00'")
    assert DailyReportGenerator().generate_report('2026-09-11').trades == 0


def test_t47_barwatch_preserves_callback():
    from trading.bar_watch import BarWatch
    callback = MagicMock()
    watch = BarWatch('SNDK', exchange_type='binance', on_new_bar=callback)
    assert watch.on_new_bar is callback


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
    changed = dict(presets.DUAL_MODE_V20, take_profit=0.15)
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


@pytest.mark.parametrize('side,rate,expected', [('long', 0.001, 0.1), ('short', 0.001, -0.1),
                                               ('long', -0.001, -0.1), ('short', -0.001, 0.1)])
def test_t39_legacy_rate_direction(engine, side, rate, expected):
    engine.exchange.fetch_funding_rate_history.return_value = [{'fundingRate': rate}]
    now = datetime.now(timezone.utc)
    assert engine._calculate_funding_paid('SNDK', now - timedelta(hours=2), now, 100, side) == pytest.approx(expected)


def test_t39_funding_query_failure_is_not_zero(engine):
    engine.exchange.fetch_funding_rate_history.side_effect = RuntimeError('unavailable')
    now = datetime.now(timezone.utc)
    assert engine._calculate_funding_paid('SNDK', now - timedelta(hours=2), now, 100, 'long') is None
    engine.alert.error.assert_called_once()


def test_t40_fallback_repeated_close_does_not_double_count(engine):
    engine._reconcile_fallback_exit('SNDK')
    engine._reconcile_fallback_exit('SNDK')
    with db.get_connection() as conn:
        assert conn.execute('SELECT count(*) FROM trades').fetchone()[0] == 1
    assert engine.drawdown_monitor.record_trade_result.call_count == 1


def test_r04_pending_fill_blocks_duplicate_after_restart(engine):
    state.set_value('trading_log.db', 'pending_fill_SNDK', '{"status":"fill_pending"}')
    assert engine._is_dedup_blocked('SNDK', '2026-09-10-d')


def test_t44_desired_stop_survives_post_acceptance_write_failure(engine, monkeypatch):
    state.set_stop('SNDK', 97)
    engine.exchange.submit_stop_loss.return_value = 'accepted-900'
    monkeypatch.setattr(state, 'set_stop', MagicMock(side_effect=sqlite3.OperationalError('locked')))
    engine._save_active_stop_order = MagicMock(side_effect=sqlite3.OperationalError('locked'))
    engine._arm_exchange_breakeven_stops({'SNDK': {
        'side': 'long', 'entry_price': 100, 'quantity': 1, 'peak_price': 102}})
    engine._armed_stop_prices = {}  # simulate loss of process memory
    assert engine._get_dynamic_sl_price('SNDK', 100, 'long') == pytest.approx(100.2)


def test_t44_no_remote_replacement_if_recovery_intent_cannot_commit(engine, monkeypatch):
    monkeypatch.setattr(state, 'set_float', MagicMock(side_effect=sqlite3.OperationalError('disk full')))
    engine._arm_exchange_breakeven_stops({'SNDK': {
        'side': 'short', 'entry_price': 100, 'quantity': 1, 'peak_price': 98}})
    engine.exchange.submit_stop_loss.assert_not_called()
    engine.alert.error.assert_called()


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


def test_r04_pending_read_failure_blocks_entry_instead_of_crashing(engine, monkeypatch):
    monkeypatch.setattr(state, 'get_value', MagicMock(side_effect=sqlite3.OperationalError('locked')))
    assert engine._is_dedup_blocked('SNDK', '2026-09-10-d') is True
