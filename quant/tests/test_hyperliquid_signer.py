"""
Unit Tests for Hyperliquid EIP-712 Offline Signer
=================================================
验证项:
  1. 随机 Agent 钱包创建与私钥初始化
  2. EIP-712 签名生成与结构格式校验 (r, s, v)
  3. 签名公钥恢复对齐 (recover_agent_or_user_from_l1_action)
  4. Cloid (Client Order ID) 格式与唯一性
  5. 标的精度转换与向后兼容性
"""

import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_QUANT_DIR = _HERE.parent
_PROJECT_ROOT = str(_QUANT_DIR.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)
if str(_QUANT_DIR) in sys.path:
    sys.path.remove(str(_QUANT_DIR))

import pytest
from eth_account import Account
from hyperliquid.utils.types import Cloid

try:
    from quant.hl.signer import HyperliquidSigner
    from quant.hl.symbols import SymbolResolver
except ModuleNotFoundError:
    from hl.signer import HyperliquidSigner
    from hl.symbols import SymbolResolver


def test_signer_ephemeral_creation():
    signer = HyperliquidSigner(is_testnet=True)
    assert signer.is_ephemeral is True
    assert signer.address.startswith('0x')
    assert len(signer.address) == 42
    assert signer.master_address == signer.address


def test_signer_explicit_key():
    # 测试已知私钥
    test_key = "0x4c0883a69102937d6231471b5dbb6204fe5129617082792ae468d01a3f360873"
    signer = HyperliquidSigner(agent_private_key=test_key, master_address="0x1234567890123456789012345678901234567890")
    assert signer.is_ephemeral is False
    assert signer.master_address == "0x1234567890123456789012345678901234567890"
    assert signer.address == Account.from_key(test_key).address


def test_cloid_generation():
    cloids = [HyperliquidSigner.generate_cloid() for _ in range(100)]
    assert len(set(cloids)) == 100
    for c in cloids:
        assert len(c) == 34
        assert c.startswith('0x')
        int(c, 16)  # 必须是合法 16 进制
        # 必须能够通过 Hyperliquid 官方 Cloid 校验
        cloid_obj = Cloid(c)
        assert cloid_obj.to_raw() == c


def test_eip712_sign_and_verify():
    test_key = "0x4c0883a69102937d6231471b5dbb6204fe5129617082792ae468d01a3f360873"
    signer = HyperliquidSigner(agent_private_key=test_key, is_testnet=True)

    action = {
        "type": "cancel",
        "cancels": [
            {
                "a": 0,
                "o": 12345678,
            }
        ],
    }
    nonce = 1725710000000

    payload = signer.sign_l1_action_payload(action, nonce=nonce)
    assert payload["action"] == action
    assert payload["nonce"] == nonce
    sig = payload["signature"]
    assert "r" in sig and "s" in sig and "v" in sig
    assert sig["r"].startswith("0x")
    assert sig["s"].startswith("0x")
    assert sig["v"] in (27, 28)

    # 验证公钥恢复
    is_valid = signer.verify_action_signature(action, sig, nonce=nonce)
    assert is_valid is True

    # 篡改 action 验证应失败
    tampered_action = {
        "type": "cancel",
        "cancels": [
            {
                "a": 0,
                "o": 88888888,
            }
        ],
    }
    is_tampered_valid = signer.verify_action_signature(tampered_action, sig, nonce=nonce)
    assert is_tampered_valid is False


def test_symbol_resolver_rules():
    resolver = SymbolResolver()
    # 测试未收录的兜底规则
    info = resolver.get_info("UNKNOWN")
    assert info["min_cost"] == 10.0
    assert info["szDecimals"] == 2
    assert resolver.round_sz("UNKNOWN", 1.239) == 1.23
    assert resolver.format_sz("UNKNOWN", 1.239) == "1.23"
