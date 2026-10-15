"""
Unit Tests: Hyperliquid Infrastructure Hardening (Option 2)
============================================================
测试范围:
  1. Unified Account (统一账户) 模式下的现货清算所 (spotClearinghouseState) 余额自动兜底。
  2. 多 DEX (主 DEX + HIP-3 xyz 美股创新区) 持仓与挂单跨域全景聚合。
  3. SymbolResolver 股票 (stock) 与加密代币 (crypto) 强物理隔离与过滤。
"""

import pytest
from unittest.mock import MagicMock
from quant.hl.broker import HyperliquidBroker
from quant.hl.symbols import SymbolResolver


def test_unified_account_balance_fallback():
    """测试统一账户下主永续为 0 时自动从现货清算所读取 USDC 余额"""
    mock_info = MagicMock()
    # 主永续返回 0.0
    mock_info.user_state.return_value = {
        "marginSummary": {
            "accountValue": "0.0",
            "totalMarginUsed": "0.0",
        },
        "withdrawable": "0.0",
        "assetPositions": [],
    }
    # 现货清算所持有 1000 USDC，其中 100 被占用
    mock_info.spot_user_state.return_value = {
        "balances": [
            {
                "coin": "USDC",
                "token": 0,
                "total": "1000.0",
                "hold": "100.0",
                "entryNtl": "0.0",
            },
            {
                "coin": "PURR",
                "token": 1,
                "total": "5000.0",
                "hold": "0.0",
                "entryNtl": "250.0",
            }
        ]
    }

    broker = HyperliquidBroker(
        agent_private_key="0x" + "1" * 64,
        account_address="0x" + "2" * 40,
        testnet=True,
        info_client=mock_info,
        exchange_client=MagicMock(),
    )

    bal = broker.get_balance()
    assert bal is not None
    assert bal["total"] == 1000.0
    assert bal["margin"] == 1000.0
    assert bal["free"] == 900.0
    assert bal["used"] == 0.0
    mock_info.spot_user_state.assert_called_once_with("0x" + "2" * 40)


def test_standard_account_balance_precedence():
    """测试标准永续账户余额 > 0 时优先使用永续清算所数据"""
    mock_info = MagicMock()
    mock_info.user_state.return_value = {
        "marginSummary": {
            "accountValue": "850.50",
            "totalMarginUsed": "200.0",
        },
        "withdrawable": "650.50",
        "assetPositions": [],
    }

    broker = HyperliquidBroker(
        agent_private_key="0x" + "1" * 64,
        account_address="0x" + "2" * 40,
        testnet=True,
        info_client=mock_info,
        exchange_client=MagicMock(),
    )

    bal = broker.get_balance()
    assert bal is not None
    assert bal["total"] == 850.50
    assert bal["margin"] == 850.50
    assert bal["free"] == 650.50
    assert bal["used"] == 200.0
    # 未触发现货兜底
    mock_info.spot_user_state.assert_not_called()


def test_multi_dex_positions_aggregation():
    """测试多 DEX 创新区 (如主 DEX 空，xyz 存在持仓) 的持仓全景聚合"""
    mock_info = MagicMock()

    def mock_user_state(address, dex=""):
        if dex == "":
            return {
                "marginSummary": {"accountValue": "100.0"},
                "assetPositions": [],
            }
        elif dex == "xyz":
            return {
                "marginSummary": {"accountValue": "500.0"},
                "assetPositions": [
                    {
                        "position": {
                            "coin": "xyz:AAPL",
                            "entryPx": "180.5",
                            "liquidationPx": "90.0",
                            "leverage": {"type": "isolated", "value": 2},
                            "szi": "10.0",
                            "unrealizedPnl": "25.0",
                        }
                    },
                    {
                        "position": {
                            "coin": "xyz:TSLA",
                            "entryPx": "220.0",
                            "liquidationPx": "330.0",
                            "leverage": {"type": "isolated", "value": 2},
                            "szi": "-5.0",
                            "unrealizedPnl": "-10.0",
                        }
                    }
                ],
            }
        return {}

    mock_info.user_state.side_effect = mock_user_state

    broker = HyperliquidBroker(
        agent_private_key="0x" + "1" * 64,
        account_address="0x" + "2" * 40,
        testnet=True,
        perp_dexs=["", "xyz"],
        info_client=mock_info,
        exchange_client=MagicMock(),
    )

    positions = broker.get_positions()
    assert positions is not None
    assert len(positions) == 2
    assert "AAPL" in positions
    assert positions["AAPL"]["side"] == "long"
    assert positions["AAPL"]["quantity"] == 10.0
    assert positions["AAPL"]["entry_price"] == 180.5
    assert positions["AAPL"]["unrealized_pnl"] == 25.0

    assert "TSLA" in positions
    assert positions["TSLA"]["side"] == "short"
    assert positions["TSLA"]["quantity"] == 5.0
    assert positions["TSLA"]["entry_price"] == 220.0
    assert positions["TSLA"]["unrealized_pnl"] == -10.0


def test_multi_dex_open_orders_aggregation():
    """测试跨 DEX 挂单聚合与条件单过滤"""
    mock_info = MagicMock()

    def mock_frontend_open_orders(address, dex=""):
        if dex == "":
            return [
                {"coin": "BTC", "oid": 1001, "orderType": "Limit", "isTrigger": False}
            ]
        elif dex == "xyz":
            return [
                {"coin": "xyz:AAPL", "oid": 2001, "orderType": "Stop Market", "isTrigger": True}
            ]
        return []

    mock_info.frontend_open_orders.side_effect = mock_frontend_open_orders

    broker = HyperliquidBroker(
        agent_private_key="0x" + "1" * 64,
        account_address="0x" + "2" * 40,
        testnet=True,
        perp_dexs=["", "xyz"],
        info_client=mock_info,
        exchange_client=MagicMock(),
    )

    # 查所有 stop/trigger 条件单
    sl_orders = broker.fetch_open_orders(params={"stop": True})
    assert len(sl_orders) == 1
    assert sl_orders[0]["coin"] == "xyz:AAPL"
    assert sl_orders[0]["id"] == "2001"
    assert sl_orders[0]["isTrigger"] is True


def test_symbol_resolver_category_isolation():
    """测试标的分类识别与强物理隔离过滤"""
    resolver = SymbolResolver()

    # 验证分类断言
    assert resolver.is_stock("AAPL") is True
    assert resolver.is_stock("XYZ-TSLA") is True
    assert resolver.is_stock("NVDA") is True
    assert resolver.is_crypto("BTC") is True
    assert resolver.is_crypto("ETH") is True

    # 验证强隔离过滤
    mixed = ["AAPL", "BTC", "XYZ-TSLA", "ETH", "SOL", "NVDA"]
    stocks = resolver.filter_symbols(mixed, category="stock")
    assert stocks == ["AAPL", "XYZ-TSLA", "NVDA"]

    cryptos = resolver.filter_symbols(mixed, category="crypto")
    assert cryptos == ["BTC", "ETH", "SOL"]


def test_client_validate_url_and_fake_ip():
    """测试出站 URL 校验: 放行 Clash TUN Fake-IP 网段 (198.18.0.0/15), 拦截内网与环回"""
    import ipaddress
    from quant.hl.client import validate_url, _is_forbidden_ip, HyperliquidConfigError

    # 允许代理 Fake-IP (RFC 2544)
    fake_ip = ipaddress.ip_address("198.18.0.116")
    assert _is_forbidden_ip(fake_ip) is False

    # 拦截真实内网与环回
    assert _is_forbidden_ip(ipaddress.ip_address("127.0.0.1")) is True
    assert _is_forbidden_ip(ipaddress.ip_address("10.0.0.1")) is True
    assert _is_forbidden_ip(ipaddress.ip_address("192.168.1.1")) is True
    assert _is_forbidden_ip(ipaddress.ip_address("172.16.0.1")) is True

    # 正常公网 URL 允许
    assert validate_url("https://api.hyperliquid.xyz/info") == "https://api.hyperliquid.xyz/info"

    # localhost / 非法 scheme 拦截
    with pytest.raises(HyperliquidConfigError):
        validate_url("http://localhost:8080")
    with pytest.raises(HyperliquidConfigError):
        validate_url("ftp://api.hyperliquid.xyz")


def test_from_hl_symbol_xyz_wire_and_namespace_isolation():
    """T-OPS-32: 验证 from_hl_symbol 规范化解析 wire 名、保留非 xyz 命名空间及别名兼容"""
    resolver = SymbolResolver()

    # 1. 在役 5 标的及主流币反向转换
    for sym in ["CRWV", "GME", "HIMS", "SOXL"]:
        assert resolver.from_hl_symbol(sym) == sym
        assert resolver.from_hl_symbol(f"XYZ-{sym}") == sym
        assert resolver.from_hl_symbol(f"xyz:{sym}") == sym
        assert resolver.from_hl_symbol(f"XYZ:{sym}") == sym
        assert resolver.from_hl_symbol(f"  xyz:{sym.lower()}  ") == sym

    for crypto in ["BTC", "ETH", "SOL"]:
        assert resolver.from_hl_symbol(crypto) == crypto
        assert resolver.from_hl_symbol(f"  {crypto.lower()}  ") == crypto

    # 2. 韩国股票别名权威反向映射保持
    for samsung_variant in ["SAMSUNG", "SMSN", "XYZ-SMSN", "xyz:SMSN", "xyz:smsn", "  xyz:SMSN  ", "XYZ:SMSN"]:
        assert resolver.from_hl_symbol(samsung_variant) == "SAMSUNG"

    for skhynix_variant in ["SKHYNIX", "SKHX", "XYZ-SKHX", "xyz:SKHX", "xyz:skhx", "  xyz:SKHX  ", "XYZ:SKHX"]:
        assert resolver.from_hl_symbol(skhynix_variant) == "SKHYNIX"

    # 3. 非 xyz DEX 命名空间严格保留 (不剥离冒号，防跨 DEX 同名资产混淆)
    assert resolver.from_hl_symbol("flx:TSLA") == "FLX:TSLA"
    assert resolver.from_hl_symbol("io:CRCL") == "IO:CRCL"
    assert resolver.from_hl_symbol("vntl:PURR") == "VNTL:PURR"
    assert resolver.from_hl_symbol("FLX-TSLA") == "FLX-TSLA"

    # 4. 非 xyz 命名空间下级形态严格保留 (防过度替换非前导 xyz-)
    assert resolver.from_hl_symbol("flx:xyz-TSLA") == "FLX:XYZ-TSLA"
    assert resolver.from_hl_symbol("io:xyz-CRCL") == "IO:XYZ-CRCL"

    # 5. 历史 USDT 后缀兼容与防御
    assert resolver.from_hl_symbol("BTCUSDT") == "BTC"
    assert resolver.from_hl_symbol("AAPLUSDT") == "AAPL"
    assert resolver.from_hl_symbol("XYZ-AAPLUSDT") == "AAPL"
    assert resolver.from_hl_symbol("") == ""
