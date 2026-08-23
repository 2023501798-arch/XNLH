'''SUBMITTED→成交确认链路 + 对账口径修复测试 (2026-08-24 P0/P1 验收)
=====================================================
P0 背景: -4116 恢复分支留下的无 exchange_order_id 的 SUBMITTED 单,
engine 的 update_order 前置校验永不通过 → SL/TP 条件单与 stop 键持久化全跳过。
本测试用 __new__ 跳过 __init__ (无网络依赖) + MagicMock stub (参考
tests/test_fill_path_finalize.py), 断言:

  1. 复查按 clientOrderId 查到 FILLED → _finalize_filled_entry 被调
  2. 连续 5 个复查周期无终态 → cancel_pending + 告警 (第 5 周期才触发)
  3. fallback 对账用本地 entry_price 与标记价估算净额 pnl 并调用
     record_trade_result (喂连亏熔断, 带 estimated 标记)
'''
import json
from unittest.mock import MagicMock

import pytest

from trading.engine import TradingEngine
from trading.models import Direction, OrderStatus
from trading.db import get_connection


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    '''测试写入重定向到 tmp 库, 不污染真实 trading_log.db (同 test_fill_path_finalize)。
    event_log 单例在 import 时已对旧路径建表, 此处按需补建 (schema 与 event_log 一致)。'''
    import trading.db as _tdb
    from trading import state as _st
    tmp_db = tmp_path / 'trading_log.db'
    fake = lambda db_name='trading_log.db': str(tmp_db)
    monkeypatch.setattr(_tdb, 'get_db_path', fake)
    monkeypatch.setattr(_st, 'get_db_path', fake)
    with get_connection('trading_log.db') as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS event_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            event_type TEXT NOT NULL,
            trade_id TEXT,
            symbol TEXT,
            data TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )''')
    return tmp_db


def _make_engine():
    eng = TradingEngine.__new__(TradingEngine)
    eng.mode = 'real'
    eng.monitor = MagicMock()
    eng.order_mgr = MagicMock()
    eng.alert = MagicMock()
    eng.exchange = MagicMock()
    eng.alpha = MagicMock(factor_name='test_alpha')  # TradeRecord 构造引用 alpha.factor_name
    eng.risk = MagicMock(default_sl=0.03, default_tp=0.15)
    eng.drawdown_monitor = MagicMock()
    eng.submitted_tracker = {}
    eng._recheck_misses = {}
    return eng


def _make_pending_order():
    order = MagicMock()
    order.symbol = 'TESTC'
    order.direction = Direction.LONG
    order.status = OrderStatus.SUBMITTED
    order.exchange_order_id = None  # 对齐真实 Order 默认 (-4116 恢复分支无交易所单号场景)
    order.id = 'oid-TESTC'
    order.client_order_id = 'xnlh_TESTC_LONG_1727000000_oid-TESTC'
    order.trade_id = 'TC-1'
    order.price = 100.0
    order.quantity = 1.0
    order.intent = None
    return order


def test_recheck_filled_by_client_id_finalizes_entry(isolated_db):
    eng = _make_engine()
    order = _make_pending_order()
    eng.order_mgr.pending_orders = {'TESTC': order}
    eng.submitted_tracker['TESTC'] = 2
    eng.exchange.fetch_order_by_client_id.return_value = {
        'status': 'closed',
        'id': 'exch-123',
        'average': 101.0,
        'filled': 1.0,
        'fee': {'cost': 0.05},
    }
    finalize = MagicMock()
    eng._finalize_filled_entry = finalize

    eng._recheck_submitted_entries('2026-08-24-d', {'TESTC'}, {'TESTC': None})

    finalize.assert_called_once()
    finalized_order = finalize.call_args[0][0]
    assert finalized_order is order
    assert order.status == OrderStatus.FILLED
    assert order.exchange_order_id == 'exch-123'
    assert order.filled_price == pytest.approx(101.0)
    assert order.fee == pytest.approx(0.05)
    assert 'TESTC' not in eng.submitted_tracker
    # 复查必须按 clientOrderId 发起查询
    eng.exchange.fetch_order_by_client_id.assert_called_once_with(
        'TESTC', 'xnlh_TESTC_LONG_1727000000_oid-TESTC')


def test_recheck_timeout_after_5_cycles_cancels_and_alerts(isolated_db):
    eng = _make_engine()
    order = _make_pending_order()
    eng.order_mgr.pending_orders = {'TESTC': order}
    eng.exchange.fetch_order_by_client_id.return_value = None

    for cycle in range(1, 6):
        eng.submitted_tracker['TESTC'] = cycle
        eng._recheck_submitted_entries('2026-08-24-d', set(), {})
        if cycle < 5:
            eng.order_mgr.cancel_pending.assert_not_called()

    eng.order_mgr.cancel_pending.assert_called_once_with('TESTC')
    assert eng.alert.error.called, '超时未发 CRITICAL 告警'
    assert 'TESTC' not in eng.submitted_tracker, '超时后未清 submitted_tracker'


def test_fallback_reconcile_estimates_pnl_and_records_result(isolated_db):
    eng = _make_engine()
    eng._get_active_trade_id = lambda s: 'TC-ACTIVE'
    eng.exchange.get_price.return_value = 90.0  # 标记价
    with get_connection('trading_log.db') as conn:
        conn.execute(
            'INSERT INTO event_log (timestamp, event_type, trade_id, symbol, data) VALUES (?, ?, ?, ?, ?)',
            ('2026-08-24T00:00:00+00:00', 'position_opened', 'TC-ACTIVE', 'TESTC',
             json.dumps({'entry_price': 100.0, 'direction': 'LONG', 'quantity': 2.0})),
        )

    eng._reconcile_fallback_exit('TESTC')

    # 净额估算: gross=(90-100)*2=-20; 双边费=(200+180)*0.0005=0.19 → pnl=-20.19
    expected_fee = (100.0 * 2.0 + 90.0 * 2.0) * 0.0005
    expected_pnl = (90.0 - 100.0) * 2.0 - expected_fee
    expected_pct = expected_pnl / (100.0 * 2.0)
    eng.drawdown_monitor.record_trade_result.assert_called_once_with(pytest.approx(expected_pct))
    trade_record = eng.monitor.log_trade.call_args[0][0]
    assert getattr(trade_record, 'estimated', None) is True
    assert trade_record.pnl == pytest.approx(expected_pnl)
    assert trade_record.pnl_pct == pytest.approx(expected_pct)
    assert trade_record.quantity == pytest.approx(2.0)
    assert 'estimated' in trade_record.reason
