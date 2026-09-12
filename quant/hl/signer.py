"""
Hyperliquid EIP-712 链下签名器 (Offline EIP-712 Signer)
=========================================================
负责 XNLH 系统向 Hyperliquid L1 发送所有写操作 (Order / Cancel / UpdateLeverage 等)
的 EIP-712 结构化哈希计算与 ECDSA 离线签名。

安全铁律 (最高等级冷热隔离):
  1. 冷钱包主私钥 (Master Private Key) 绝不上服务器、绝不联网。
  2. 服务器仅持有已获得链上授权的 Agent 钱包私钥 (HL_AGENT_PRIVATE_KEY)。
  3. Agent 钱包在协议层仅具备开平仓权限，物理上无法发起资产提现。
  4. 支持 Client Order ID (cloid 128-bit 16 进制)，防网络重发导致重复开仓。
"""

import os
import uuid
import time
from typing import Dict, Any, List, Optional, Tuple, Union

from eth_account import Account
from eth_account.signers.local import LocalAccount
from hexbytes import HexBytes

from hyperliquid.utils.signing import (
    sign_l1_action,
    order_request_to_order_wire,
    order_wires_to_order_action,
    get_timestamp_ms,
    recover_agent_or_user_from_l1_action,
    OrderType as HLOrderType,
)
from hyperliquid.utils.types import Cloid
from hyperliquid.utils.constants import MAINNET_API_URL, TESTNET_API_URL

try:
    from dotenv import load_dotenv
    _QUANT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _PROJECT_ROOT = os.path.dirname(_QUANT_DIR)
    load_dotenv(os.path.join(_PROJECT_ROOT, '.env'))
except ImportError:
    pass

try:
    from quant.hl.symbols import get_symbol_resolver
except ModuleNotFoundError:
    from hl.symbols import get_symbol_resolver


class HyperliquidSigner:
    """Hyperliquid 工业级 EIP-712 链下离线签名器"""

    def __init__(
        self,
        agent_private_key: Optional[str] = None,
        master_address: Optional[str] = None,
        is_testnet: bool = False,
    ):
        """
        :param agent_private_key: Agent 钱包 64 位 16 进制私钥 (带或不带 0x)
        :param master_address: 资产主钱包公钥地址 (0x...)
        :param is_testnet: 是否连接 Testnet (影响 EIP-712 签名链参数)
        """
        self.is_testnet = is_testnet
        self.resolver = get_symbol_resolver()

        # 1. 解析 Agent 私钥 (优先从传参, 其次环境变量, 兜底生成临时演练钱包)
        raw_key = agent_private_key or os.getenv('HL_AGENT_PRIVATE_KEY')
        if raw_key:
            clean_key = raw_key.strip()
            if not clean_key.startswith('0x'):
                clean_key = f"0x{clean_key}"
            self._account: LocalAccount = Account.from_key(clean_key)
            self.is_ephemeral = False
        else:
            # 沙盒演练模式: 自动创建随机临时钱包 (绝不携带任何真实资产)
            self._account = Account.create()
            self.is_ephemeral = True
            # T-31: 主网路径严禁静默降级为随机钱包 — systemd 环境变量丢失等配置故障
            # 若不在此 fail-fast, 会以"持续拒单 (User does not exist)"的远因表象出现
            if not is_testnet:
                raise RuntimeError(
                    'HL_AGENT_PRIVATE_KEY missing: mainnet signer refuses to run '
                    'with an ephemeral random wallet (check .env / systemd EnvironmentFile)'
                )

        self.agent_address: str = self._account.address

        # 2. 解析主钱包地址 (若未提供则默认与 Agent 地址一致)
        raw_master = master_address or os.getenv('HL_MASTER_ADDRESS') or os.getenv('HL_ACCOUNT_ADDRESS')
        if raw_master:
            self.master_address: str = raw_master.strip()
        else:
            self.master_address = self.agent_address

    @property
    def account(self) -> LocalAccount:
        """返回当前签名者账户实例"""
        return self._account

    @property
    def address(self) -> str:
        """返回当前签名者 (Agent) 的以太坊地址"""
        return self.agent_address

    @staticmethod
    def generate_cloid() -> str:
        """生成符合 Hyperliquid 规范的 128-bit 16 进制 Client Order ID (0x + 32 字符)"""
        return f"0x{uuid.uuid4().hex}"

    def build_order_wire(
        self,
        symbol: str,
        is_buy: bool,
        price: float,
        quantity: float,
        reduce_only: bool = False,
        order_type: Optional[Dict[str, Any]] = None,
        cloid: Optional[Union[str, Cloid]] = None,
    ) -> Dict[str, Any]:
        """构造单笔订单 Wire 格式字典"""
        info = self.resolver.get_info(symbol)
        hl_sym = info['name']

        # 精度格式化
        px_str = self.resolver.format_px(hl_sym, price)
        sz_str = self.resolver.format_sz(hl_sym, quantity)

        # 订单类型: 默认 Gtc 限价单
        ot: HLOrderType = order_type if order_type is not None else {"limit": {"tif": "Gtc"}}

        # 组装 OrderRequest
        req = {
            "coin": hl_sym,
            "is_buy": is_buy,
            "sz": float(sz_str),
            "limit_px": float(px_str),
            "order_type": ot,
            "reduce_only": reduce_only,
        }
        if cloid:
            if isinstance(cloid, str):
                raw = cloid if cloid.startswith("0x") else f"0x{cloid}"
                req["cloid"] = Cloid(raw)
            else:
                req["cloid"] = cloid

        return req

    def sign_l1_action_payload(
        self,
        action: Dict[str, Any],
        nonce: Optional[int] = None,
        vault_address: Optional[str] = None,
        expires_after: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        核心方法: 对任意 L1 action 执行 EIP-712 签名，生成发往 POST /exchange 的完整 payload
        """
        cur_nonce = nonce if nonce is not None else get_timestamp_ms()
        sig = sign_l1_action(
            wallet=self._account,
            action=action,
            active_pool=vault_address,
            nonce=cur_nonce,
            expires_after=expires_after,
            is_mainnet=not self.is_testnet,
        )

        payload = {
            "action": action,
            "nonce": cur_nonce,
            "signature": sig,
            "vaultAddress": vault_address,
        }
        if expires_after is not None:
            payload["expiresAfter"] = expires_after
        return payload

    def sign_order(
        self,
        symbol: str,
        is_buy: bool,
        price: float,
        quantity: float,
        reduce_only: bool = False,
        order_type: Optional[Dict[str, Any]] = None,
        cloid: Optional[str] = None,
        asset_id: int = 0,
        nonce: Optional[int] = None,
        vault_address: Optional[str] = None,
        expires_after: Optional[int] = None,
    ) -> Tuple[Dict[str, Any], str]:
        """对单笔订单签名，返回 (出站 Payload, cloid)"""
        req_cloid = cloid or self.generate_cloid()
        order_wire = self.build_order_wire(
            symbol=symbol,
            is_buy=is_buy,
            price=price,
            quantity=quantity,
            reduce_only=reduce_only,
            order_type=order_type,
            cloid=req_cloid,
        )

        # 调用 SDK 转换器将 OrderRequest 转为 OrderAction
        wire = order_request_to_order_wire(order_wire, asset=asset_id)
        action = order_wires_to_order_action([wire])

        payload = self.sign_l1_action_payload(
            action, nonce=nonce, vault_address=vault_address, expires_after=expires_after
        )
        return payload, req_cloid

    def sign_cancel(
        self,
        symbol: str,
        order_id: int,
        asset_id: int = 0,
        nonce: Optional[int] = None,
        vault_address: Optional[str] = None,
        expires_after: Optional[int] = None,
    ) -> Dict[str, Any]:
        """对单笔撤单动作签名"""
        action = {
            "type": "cancel",
            "cancels": [
                {
                    "a": int(asset_id),
                    "o": int(order_id),
                }
            ],
        }
        return self.sign_l1_action_payload(
            action, nonce=nonce, vault_address=vault_address, expires_after=expires_after
        )

    def sign_cancel_by_cloid(
        self,
        symbol: str,
        cloid: str,
        nonce: Optional[int] = None,
        vault_address: Optional[str] = None,
        expires_after: Optional[int] = None,
    ) -> Dict[str, Any]:
        """根据 Client Order ID 撤单动作签名"""
        api_name = self.resolver.to_api_name(symbol)

        action = {
            "type": "cancelByCloid",
            "cancels": [
                {
                    "coin": api_name,
                    "cloid": cloid,
                }
            ],
        }
        return self.sign_l1_action_payload(
            action, nonce=nonce, vault_address=vault_address, expires_after=expires_after
        )

    def verify_action_signature(
        self,
        action: Dict[str, Any],
        signature: Dict[str, Any],
        nonce: int,
        vault_address: Optional[str] = None,
        expires_after: Optional[int] = None,
    ) -> bool:
        """
        验证 EIP-712 签名是否能够准确还原出 Agent 的地址 (100% 确定性校验)
        """
        try:
            recovered = recover_agent_or_user_from_l1_action(
                action=action,
                signature=signature,
                active_pool=vault_address,
                nonce=nonce,
                expires_after=expires_after,
                is_mainnet=not self.is_testnet,
            )
            return recovered.lower() == self.agent_address.lower()
        except Exception:
            return False
