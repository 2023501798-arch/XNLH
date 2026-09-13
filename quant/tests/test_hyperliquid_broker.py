"""
Unit Tests for Hyperliquid Production Broker Layer
===================================================
全面验证 HyperliquidBroker 状态机与生产级交易契约:
  1. 钱包冷热私钥隔离 (Master Address vs Agent Signer)
  2. 资产与保证金状态机解析 (get_balance) 及其异常防御 (返回 None)
  3. 持仓状态机清洗与多 DEX 标的归一化 (get_positions)
  4. 市价开仓与确定性 128-bit Cloid 生成 (submit_order LONG/SHORT)
  5. 平仓单 (FLAT) 自动 reduce_only 与同源对账单生成 (trade_info)
  6. 网络超时与 Cloid 终态幂等反查恢复机制 (防止双重下单)
  7. 条件止损与止盈挂单快照防御 (submit_stop_loss / submit_take_profit)
  8. 标的 2x 全仓杠杆配置 (set_safe_leverage_and_margin_mode)
"""

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

_HERE = Path(__file__).resolve().parent
_QUANT_DIR = str(_HERE.parent)
_PROJECT_ROOT = str(_HERE.parent.parent)
for p in [_QUANT_DIR, _PROJECT_ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest
from eth_account import Account

from trading.models import Order, OrderStatus, OrderType, Direction, TradeIntent
try:
    from quant.hl.broker import HyperliquidBroker
except ModuleNotFoundError:
    from hl.broker import HyperliquidBroker
from hyperliquid.utils.types import Cloid


def _create_mock_order(symbol: str = "AAPL", direction: Direction = Direction.LONG, qty: float = 10.0, price: float = 150.0) -> Order:
    intent = TradeIntent(
        symbol=symbol,
        direction=direction,
        weight=0.2,
        score=0.85,
        confidence=0.9,
        alpha_name="dual_mode_1h",
        stop_loss=0.03,
        take_profit=0.06,
        trailing_sl=0.02,
        timeout_hours=24,
        reason="Breakout signal",
    )
    return Order(
        id=f"ord_test_{int(qty)}",
        symbol=symbol,
        direction=direction,
        order_type=OrderType.MARKET,
        quantity=qty,
        price=price,
        intent=intent,
    )


def test_broker_initialization_and_isolation():
    """验证主从私钥隔离: Agent 钱包持有签名私钥，Master 钱包仅暴露公钥地址"""
    agent_acc = Account.create()
    master_acc = Account.create()

    broker = HyperliquidBroker(
        agent_private_key=agent_acc.key.hex(),
        account_address=master_acc.address,
        testnet=True,
        info_client=MagicMock(),
        exchange_client=MagicMock(),
    )

    assert broker.agent_address.lower() == agent_acc.address.lower()
    assert broker.account_address.lower() == master_acc.address.lower()
    assert broker.agent_address.lower() != broker.account_address.lower()
    assert broker.is_testnet is True
    assert broker.signer.address.lower() == agent_acc.address.lower()
    assert broker.timeout == 10.0
    assert broker.fee_taker == 0.000086
    assert broker.fee_maker == 0.000029


def test_broker_get_balance_success():
    """验证账户资产状态解析: 必须精确匹配 Binance ExchangeAdapter 规范"""
    mock_info = MagicMock()
    mock_info.user_state.return_value = {
        "marginSummary": {
            "accountValue": "1050.75",
            "totalMarginUsed": "210.15",
            "totalNtlPos": "420.30",
            "totalRawUsd": "840.60",
        },
        "withdrawable": "840.60",
    }

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=MagicMock(),
    )

    balance = broker.get_balance()
    assert balance is not None
    assert pytest.approx(balance["total"]) == 1050.75
    assert pytest.approx(balance["margin"]) == 1050.75
    assert pytest.approx(balance["used"]) == 210.15
    assert pytest.approx(balance["free"]) == 840.60


def test_broker_get_balance_failure_returns_none():
    """验证查询异常时返回 None 而非 {}，防止引擎误判为空账户"""
    mock_info = MagicMock()
    mock_info.user_state.side_effect = RuntimeError("Network timeout to Hyperliquid L1")

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=MagicMock(),
    )

    balance = broker.get_balance()
    assert balance is None


def test_broker_get_positions_parsing():
    """验证多 DEX 持仓归一化清洗: 自动映射 HIP-2 股票与原生 Crypto"""
    mock_info = MagicMock()
    mock_info.user_state.return_value = {
        "assetPositions": [
            {
                "position": {
                    "coin": "xyz:AAPL",
                    "szi": "5.0",
                    "entryPx": "180.50",
                    "unrealizedPnl": "25.0",
                    "liquidationPx": "90.0",
                    "leverage": {"type": "cross", "value": 2},
                }
            },
            {
                "position": {
                    "coin": "BTC",
                    "szi": "-0.05",
                    "entryPx": "80000.0",
                    "unrealizedPnl": "-15.0",
                    "liquidationPx": "120000.0",
                    "leverage": {"type": "cross", "value": 2},
                }
            },
            {
                # 零持仓条目应被忽略
                "position": {
                    "coin": "ETH",
                    "szi": "0.0",
                    "entryPx": "0.0",
                }
            }
        ]
    }

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=MagicMock(),
    )

    positions = broker.get_positions()
    assert positions is not None
    assert "AAPL" in positions
    assert "BTC" in positions
    assert "ETH" not in positions

    pos_aapl = positions["AAPL"]
    assert pos_aapl["side"] == "long"
    assert pytest.approx(pos_aapl["quantity"]) == 5.0
    assert pytest.approx(pos_aapl["entry_price"]) == 180.50
    assert pytest.approx(pos_aapl["unrealized_pnl"]) == 25.0
    assert pos_aapl["entry_time"] is None  # 强制要求消费方走事实源

    pos_btc = positions["BTC"]
    assert pos_btc["side"] == "short"
    assert pytest.approx(pos_btc["quantity"]) == 0.05


def test_broker_submit_order_market_open():
    """验证市价开多单: 必须带 128-bit Cloid，且订单成交后准确更新 Order 状态"""
    mock_exchange = MagicMock()
    mock_info = MagicMock()
    mock_info.all_mids.return_value = {"xyz:AAPL": "200.0"}

    mock_exchange.order.return_value = {
        "status": "ok",
        "response": {
            "type": "order",
            "data": {
                "statuses": [
                    {
                        "filled": {
                            "oid": 987654321,
                            "totalSz": "10.0",
                            "avgPx": "200.10",
                        }
                    }
                ]
            }
        }
    }

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=mock_exchange,
    )

    order = _create_mock_order(symbol="AAPL", direction=Direction.LONG, qty=10.0)
    res = broker.submit_order(order)

    assert res is None  # 开仓单返回 None
    assert order.status == OrderStatus.FILLED
    assert order.exchange_order_id == "987654321"
    assert pytest.approx(order.filled_price) == 200.10
    assert pytest.approx(order.filled_quantity) == 10.0
    assert order.client_order_id.startswith("0x")
    assert len(order.client_order_id) == 34

    # 验证底层 exchange.order 的调用参数
    mock_exchange.order.assert_called_once()
    kwargs = mock_exchange.order.call_args[1]
    assert kwargs["name"] == "xyz:AAPL"
    assert kwargs["is_buy"] is True
    assert kwargs["reduce_only"] is False
    assert kwargs["order_type"] == {"limit": {"tif": "Ioc"}}


def test_broker_submit_order_flat_exit():
    """验证平仓单 (FLAT): 必须为 reduce_only，方向相反，并返回完整的 trade_info 对账字典"""
    mock_exchange = MagicMock()
    mock_info = MagicMock()
    mock_info.all_mids.return_value = {"xyz:AAPL": "210.0"}

    # 模拟链上存在 10.0 股多头持仓，开仓价 200.0
    mock_info.user_state.return_value = {
        "assetPositions": [
            {
                "position": {
                    "coin": "xyz:AAPL",
                    "szi": "10.0",
                    "entryPx": "200.0",
                    "unrealizedPnl": "100.0",
                }
            }
        ]
    }

    mock_exchange.order.return_value = {
        "status": "ok",
        "response": {
            "type": "order",
            "data": {
                "statuses": [
                    {
                        "filled": {
                            "oid": 11223344,
                            "totalSz": "10.0",
                            "avgPx": "210.0",
                        }
                    }
                ]
            }
        }
    }

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=mock_exchange,
    )

    exit_order = _create_mock_order(symbol="AAPL", direction=Direction.FLAT, qty=10.0)
    trade_info = broker.submit_order(exit_order)

    assert trade_info is not None
    assert trade_info["symbol"] == "AAPL"
    assert trade_info["side"] == "long"
    assert pytest.approx(trade_info["quantity"]) == 10.0
    assert pytest.approx(trade_info["entry_price"]) == 200.0
    assert pytest.approx(trade_info["exit_price"]) == 210.0
    # 毛利 10 * (210 - 200) = 100.0, 扣除双边手续费 (2000*0.000086 + 2100*0.000086 = 0.172 + 0.1806 = 0.3526)
    assert pytest.approx(trade_info["pnl"], rel=1e-3) == (100.0 - (2000 * broker.fee_taker + 2100 * broker.fee_taker))

    # 检查调用参数: 多头平仓必须是卖出 (is_buy=False)，且 reduce_only=True
    kwargs = mock_exchange.order.call_args[1]
    assert kwargs["is_buy"] is False
    assert kwargs["reduce_only"] is True


def test_broker_cloid_recovery_on_timeout():
    """验证极端行情网络超时防重发机制: 发生异常后，先按 Cloid 反查终态避免重复扣款"""
    mock_exchange = MagicMock()
    mock_info = MagicMock()
    mock_info.all_mids.return_value = {"xyz:AAPL": "200.0"}

    # 首次提交触发网络超时异常
    mock_exchange.order.side_effect = TimeoutError("HTTP 504 Gateway Timeout")

    # 查询 Cloid 发现订单其实已在 L1 落地并成交
    mock_info.query_order_by_cloid.return_value = {
        "status": "filled",
        "order": {
            "order": {
                "oid": 777888999,
                "origSz": "10.0",
                "limitPx": "200.0",
            }
        }
    }

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=mock_exchange,
    )

    order = _create_mock_order(symbol="AAPL", direction=Direction.LONG, qty=10.0)
    broker.submit_order(order, max_retries=1)

    # Filled status without fills is not a confirmed execution price.
    assert order.status == OrderStatus.SUBMITTED
    assert order.exchange_order_id == "777888999"
    assert not order.filled_price
    mock_exchange.order.assert_called_once()
    mock_info.user_fills.return_value = [
        {'oid': 777888999, 'tid': 1, 'px': '200.0', 'sz': '10.0', 'fee': '0.172'}]
    assert broker.update_order(order)
    assert order.status == OrderStatus.FILLED
    assert order.filled_price == pytest.approx(200.0)
    assert order.fee == pytest.approx(0.172)


def test_broker_stop_loss_trigger_submission():
    """验证条件止损单提交: 使用 trigger market 订单，且自动清理旧止损单"""
    mock_exchange = MagicMock()
    mock_info = MagicMock()
    # 模拟存在旧挂单 (兼容 open_orders 与 frontend_open_orders)
    old_sl_order = [{"coin": "xyz:AAPL", "oid": 555111, "orderType": "Stop Market"}]
    mock_info.open_orders.return_value = old_sl_order
    mock_info.frontend_open_orders.return_value = old_sl_order
    mock_exchange.cancel.return_value = {"status": "ok"}
    mock_exchange.order.return_value = {
        "status": "ok",
        "response": {
            "type": "order",
            "data": {
                "statuses": [
                    {"resting": {"oid": 999222}}
                ]
            }
        }
    }

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=mock_exchange,
    )

    oid = broker.submit_stop_loss(symbol="AAPL", side="sell", amount=10.0, stop_price=190.0)
    assert oid == "999222"

    # 检查旧止损单被撤销
    mock_exchange.cancel.assert_called_once_with(name="xyz:AAPL", oid=555111)

    # 检查新止损单参数
    kwargs = mock_exchange.order.call_args[1]
    assert kwargs["reduce_only"] is True
    assert kwargs["order_type"]["trigger"]["isMarket"] is True
    assert kwargs["order_type"]["trigger"]["tpsl"] == "sl"
    assert pytest.approx(kwargs["order_type"]["trigger"]["triggerPx"]) == 190.0
    # T-23: 卖出平多方向 limit_px 放宽 2% 滑点缓冲 (触发价本身保持精确)
    assert pytest.approx(kwargs["limit_px"]) == 190.0 * 0.98


def test_broker_stop_loss_trigger_slippage_buffer_short_side():
    """T-23: 买入平空方向止损单 limit_px 应上浮 2%, triggerPx 不变"""
    mock_exchange = MagicMock()
    mock_info = MagicMock()
    mock_info.open_orders.return_value = []
    mock_exchange.order.return_value = {
        "status": "ok",
        "response": {"type": "order", "data": {"statuses": [{"resting": {"oid": 777888}}]}},
    }

    broker = HyperliquidBroker(testnet=True, info_client=mock_info, exchange_client=mock_exchange)
    broker.submit_stop_loss(symbol="AAPL", side="buy", amount=10.0, stop_price=50.0)

    kwargs = mock_exchange.order.call_args[1]
    assert kwargs["is_buy"] is True
    assert pytest.approx(kwargs["order_type"]["trigger"]["triggerPx"]) == 50.0
    assert pytest.approx(kwargs["limit_px"]) == 50.0 * 1.02


def test_broker_fetch_my_trades_mapping_and_filter():
    """T-22: userFills -> CCXT 风格字段映射、coin 过滤与时间倒序"""
    mock_exchange = MagicMock()
    mock_info = MagicMock()
    mock_info.user_fills.return_value = [
        {"coin": "xyz:AAPL", "px": "100.5", "sz": "2.0", "time": 1760000000000,
         "tid": 111, "hash": "0xaaa", "fee": "0.09", "side": "A", "dir": "Close Long"},
        {"coin": "xyz:MRVL", "px": "50.0", "sz": "1.0", "time": 1759990000000,
         "tid": 222, "hash": "0xbbb", "fee": "0.02", "side": "B", "dir": "Open Long"},
        {"coin": "xyz:AAPL", "px": "99.0", "sz": "1.0", "time": 1759980000000,
         "tid": 333, "hash": "0xccc", "fee": "0.03", "side": "B", "dir": "Open Long"},
    ]
    broker = HyperliquidBroker(testnet=True, info_client=mock_info, exchange_client=mock_exchange)

    # 内部符号进 -> API 名映射, 只留 AAPL 成交且按时间倒序
    trades = broker.fetch_my_trades("AAPL", limit=10)
    assert [t["id"] for t in trades] == ["111", "333"]
    t = trades[0]
    assert t["timestamp"] == 1760000000000
    assert t["price"] == 100.5
    assert t["amount"] == 2.0
    assert t["fee"] == {"cost": 0.09, "currency": "USDC"}
    assert t["side"] == "sell"  # HL side A = Ask = 卖

    # 已映射 API 名 (含 ':') 直接透传; since>0 走 userFillsByTime 分流
    mock_info.reset_mock()
    mock_info.user_fills_by_time.return_value = []
    out = broker.fetch_my_trades("xyz:AAPL", since=1759999999000)
    assert mock_info.user_fills_by_time.called
    assert not mock_info.user_fills.called
    assert out == []


def test_broker_ccxt_symbol_mapping():
    """T-22: _ccxt_symbol 归一化内部符号 (对账兼容层入口)"""
    broker = HyperliquidBroker(testnet=True, info_client=MagicMock(), exchange_client=MagicMock())
    assert broker._ccxt_symbol("AAPL") == "xyz:AAPL"


def test_broker_set_safe_leverage():
    """验证一键设置 2x 全仓杠杆"""
    mock_exchange = MagicMock()
    mock_exchange.update_leverage.return_value = {"status": "ok"}

    broker = HyperliquidBroker(
        testnet=True,
        info_client=MagicMock(),
        exchange_client=mock_exchange,
    )

    ok = broker.set_safe_leverage_and_margin_mode(["AAPL", "TSLA"], leverage=2)
    assert ok is True
    assert mock_exchange.update_leverage.call_count == 2
    mock_exchange.update_leverage.assert_any_call(2, "xyz:AAPL", is_cross=True)
    mock_exchange.update_leverage.assert_any_call(2, "xyz:TSLA", is_cross=True)


def test_broker_take_profit_submission():
    """验证止盈限价单提交与旧止盈单清理"""
    mock_exchange = MagicMock()
    mock_info = MagicMock()
    mock_info.open_orders.return_value = [
        {"coin": "xyz:AAPL", "oid": 333444, "orderType": "Limit"}
    ]
    mock_exchange.cancel.return_value = {"status": "ok"}
    mock_exchange.order.return_value = {
        "status": "ok",
        "response": {
            "type": "order",
            "data": {
                "statuses": [
                    {"resting": {"oid": 666777}}
                ]
            }
        }
    }

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=mock_exchange,
    )

    oid = broker.submit_take_profit(symbol="AAPL", side="sell", amount=10.0, target_price=220.0)
    assert oid == "666777"
    mock_exchange.cancel.assert_called_once_with(name="xyz:AAPL", oid=333444)

    kwargs = mock_exchange.order.call_args[1]
    assert kwargs["reduce_only"] is True
    assert kwargs["order_type"] == {"limit": {"tif": "Gtc"}}
    assert pytest.approx(kwargs["limit_px"]) == 220.0


def test_broker_cancel_and_update_methods():
    """验证按 ID 撤单、按 Cloid 撤单与本地 Order 状态同步更新"""
    mock_exchange = MagicMock()
    mock_info = MagicMock()
    mock_exchange.cancel.return_value = {"status": "ok"}
    mock_exchange.cancel_by_cloid.return_value = {"status": "ok"}

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=mock_exchange,
    )

    # 1. Cancel by ID
    assert broker.cancel_order_by_id("AAPL", "123456") is True
    mock_exchange.cancel.assert_called_with(name="xyz:AAPL", oid=123456)

    # 2. Cancel by Cloid
    test_cloid = "0x" + "a" * 32
    assert broker.cancel_by_client_id("AAPL", test_cloid) is True
    mock_exchange.cancel_by_cloid.assert_called_once()

    # 3. Update Order state from exchange query
    mock_info.query_order_by_cloid.return_value = {
        "status": "closed",
        "order": {
            "order": {
                "oid": 888999,
                "origSz": "10.0",
                "limitPx": "199.5",
            }
        }
    }

    order = _create_mock_order(symbol="AAPL", direction=Direction.LONG, qty=10.0)
    order.client_order_id = test_cloid
    order.status = OrderStatus.SUBMITTED
    mock_info.user_fills.return_value = [
        {'oid': 888999, 'tid': 2, 'px': '199.5', 'sz': '10.0', 'fee': '0.17'}]

    success = broker.update_order(order)
    assert success is True
    assert order.status == OrderStatus.FILLED
    assert pytest.approx(order.filled_price) == 199.5


def test_broker_submit_order_min_notional_rejection():
    """验证 T-04: 订单名义价值低于 $10 USD 时，在发送前被硬门禁拦截并置为 REJECTED"""
    mock_exchange = MagicMock()
    mock_info = MagicMock()
    broker = HyperliquidBroker(testnet=True, info_client=mock_info, exchange_client=mock_exchange)

    # 1. 价格 100, 数量 0.05 -> 名义 $5 < $10 -> 必须直接 REJECTED
    order_small = _create_mock_order(symbol="AAPL", direction=Direction.LONG, qty=0.05, price=100.0)
    res = broker.submit_order(order_small)
    assert res is None
    assert order_small.status == OrderStatus.REJECTED
    mock_exchange.order.assert_not_called()

    # 2. 数量向下截断后为 0 -> 必须直接 REJECTED
    order_zero = _create_mock_order(symbol="AAPL", direction=Direction.LONG, qty=0.0001, price=100.0)
    res = broker.submit_order(order_zero)
    assert res is None
    assert order_zero.status == OrderStatus.REJECTED
    mock_exchange.order.assert_not_called()


def test_broker_fetch_order_by_client_id_real_fill_price():
    """验证 T-48: fetch_order_by_client_id 终态查询均价必须反映 user_fills 真实加权均价，杜绝 limitPx 5% 缓冲"""
    mock_exchange = MagicMock()
    mock_info = MagicMock()

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=mock_exchange,
    )

    test_oid = 999888
    test_cloid = "0x" + "b" * 32

    mock_info.query_order_by_cloid.return_value = {
        "status": "filled",
        "order": {
            "order": {
                "oid": test_oid,
                "origSz": "10.0",
                "limitPx": "210.0",  # 模拟 IOC 5% 缓冲价
            }
        }
    }

    # 1. user_fills 存在两笔部分成交: 4.0 @ 199.0, 6.0 @ 201.0 -> 加权均价 200.2
    mock_info.user_fills.return_value = [
        {"oid": test_oid, "px": "199.0", "sz": "4.0"},
        {"oid": test_oid, "px": "201.0", "sz": "6.0"},
        {"oid": 111222, "px": "500.0", "sz": "1.0"},  # 干扰项: 其他订单
    ]

    res = broker.fetch_order_by_client_id("AAPL", test_cloid)
    assert res is not None
    assert res["status"] == "closed"
    assert pytest.approx(res["average"]) == 200.2
    assert res["average"] != 210.0
    assert pytest.approx(res["filled"]) == 10.0

    # 2. user_fills 为空时，兜底采用实时市价 (200.0)，仍不采用 210.0 的 limitPx
    mock_info.user_fills.return_value = []
    mock_info.all_mids.return_value = {"xyz:AAPL": "200.0"}
    res_fallback = broker.fetch_order_by_client_id("AAPL", test_cloid)
    assert res_fallback is not None
    assert res_fallback['average'] is None
    assert res_fallback['status'] == 'fill_pending'
    assert res_fallback['fill_confirmed'] is False
    mock_info.all_mids.assert_not_called()



