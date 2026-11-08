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
from quant.hl.symbols import SymbolResolver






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
