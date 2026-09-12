"""成交路径执行测试 (2026-08-22 验收)
=================================================
背景: C-1 (幽灵属性) 与 V24.2 (F821 参数改名漏改) 两次漏网都发生在
_finalize_filled_entry 成交后处理段 — pytest 纯导入不执行它,
py_compile 查不出 NameError。本测试用 __new__ 跳过 __init__(无网络依赖),
stub 全部外部交互, 真实调用 _finalize_filled_entry, 断言:

  1. 不抛任何异常 (F821/AttributeError 类漏网直接现形)
  2. on_order_filled 恰好一次
  3. 交易所 SL 与 TP 条件单各提交一次 (mode=real 分支)
  4. 动态止损持久化落库 (state.get_stop)
  5. 日桶去重键落库 (state.get_last_signal_period)
"""
from unittest.mock import MagicMock

import pytest

from trading.engine import TradingEngine
from trading.models import Direction, OrderStatus
from trading import state as _st


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    """验收复核 note (2026-08-22): 测试写入重定向到 tmp 库, 不污染真实 trading_log.db
    (event/snapshot 行此前会残留)。get_db_path 在 trading.db 与 trading.state 各有
    一份引用, 两处都要打桩; 其余模块经 get_connection 调用时会查本模块全局, 自动生效。"""
    import trading.db as _tdb
    tmp_db = tmp_path / 'trading_log.db'
    fake = lambda db_name='trading_log.db': str(tmp_db)
    monkeypatch.setattr(_tdb, 'get_db_path', fake)
    monkeypatch.setattr(_st, 'get_db_path', fake)
    return tmp_db


def _make_engine():
    eng = TradingEngine.__new__(TradingEngine)
    eng.mode = 'real'
    eng.monitor = MagicMock()
    eng.order_mgr = MagicMock()
    eng.alert = MagicMock()
    eng.exchange = MagicMock()
    eng.exchange.positions = {}
    eng.risk = MagicMock(default_sl=0.03, default_tp=0.08)

    return eng


def _make_order():
    order = MagicMock()
    order.symbol = 'TESTF'
    order.direction = Direction.LONG
    order.status = OrderStatus.FILLED
    order.filled_price = 100.0
    order.filled_quantity = 1.0
    order.fee = 0.05
    order.trade_id = 'TFILL-1'
    order.id = 'oid-TFILL-1'
    order.intent = None
    return order


def test_finalize_filled_entry_happy_path(isolated_db):
    eng = _make_engine()
    order = _make_order()
    sig = MagicMock(sl_price=97.0)
    pending = {'TESTF'}
    sig_map = {'TESTF': sig}

    # F821 类漏网在此直接 NameError — 本测试存在即为此把关
    eng._finalize_filled_entry(order, None, '2026-08-22-d', pending, sig_map)

    eng.order_mgr.on_order_filled.assert_called_once_with(order)
    eng.exchange.submit_stop_loss.assert_called_once()
    eng.exchange.submit_take_profit.assert_called_once()
    assert pending == set(), 'pending 未清理'


def test_finalize_filled_entry_persists_state(isolated_db):
    eng = _make_engine()
    order = _make_order()
    sig = MagicMock(sl_price=97.0)

    eng._finalize_filled_entry(
        order, None, '2026-08-22-d', {'TESTF'}, {'TESTF': sig})

    assert _st.get_stop('TESTF') == pytest.approx(97.0)
    assert _st.get_last_signal_period('TESTF') == '2026-08-22-d'

    # 清理, 不给其他测试留残留键
    _st.delete_stop('TESTF')
    _st.delete_last_signal_period('TESTF')
