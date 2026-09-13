"""
Hyperliquid 生产级 Broker 适配层 (Hyperliquid Production Broker)
===================================================================
直接对接 Hyperliquid L1 永续合约引擎，提供与交易引擎 (trading.engine)
及订单管理器 (trading.order_manager) 100% 兼容的标准交易所接口。

核心安全与工程准则:
  1. 最高等级冷热私钥隔离:
     - Master 钱包主私钥绝不上服务器、不联网。
     - 仅在环境变量 HL_AGENT_PRIVATE_KEY 注入授权后的 Agent 签名私钥。
     - 资产查询 (get_balance, get_positions, get_open_orders) 统一面向 Master 钱包。
     - Agent 钱包物理权限仅限开平仓，在协议层无提现权限。
  2. 幂等性与重试安全:
     - 每一笔订单由 HyperliquidSigner 分配确定性 128-bit Cloid (0x + 32-hex)。
     - 遇到网络超时或丢包重试时，先按 Cloid 反查终态，严禁未确认状态下盲目重开。
  3. 物理精度向下取整与门禁防护:
     - 严格遵循 SymbolResolver 与交易所元数据 szDecimals / price_decimals。
     - 严防未满足 10 USD 最小名义价值导致的交易所废单。
"""

import os
import sys
import time
import logging
from typing import Optional, Dict, Any, List, Union

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_ROOT = os.path.dirname(_QUANT_DIR)
for _p in [_QUANT_DIR, _PROJECT_ROOT]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(_PROJECT_ROOT, '.env'))
except ImportError:
    pass

from trading.models import Order, OrderStatus, OrderType, Direction
try:
    from quant.hl.symbols import SymbolResolver, get_symbol_resolver
    from quant.hl.signer import HyperliquidSigner
except ModuleNotFoundError:
    from hl.symbols import SymbolResolver, get_symbol_resolver
    from hl.signer import HyperliquidSigner

from hyperliquid.info import Info
from hyperliquid.exchange import Exchange
from hyperliquid.utils.types import Cloid
from hyperliquid.utils.constants import MAINNET_API_URL, TESTNET_API_URL

logger = logging.getLogger(__name__)

# 默认加载的 Perp DEX 创新区列表 (当前活跃池标的均在主区与 xyz 区)
_DEFAULT_PERP_DEXS = ["", "xyz"]


class HyperliquidBroker:
    """
    Hyperliquid 生产级 Broker / ExchangeAdapter。
    接口签名完全对齐 trading/exchange.py:ExchangeAdapter。
    """

    def __init__(
        self,
        agent_private_key: Optional[str] = None,
        account_address: Optional[str] = None,
        testnet: bool = False,
        base_url: Optional[str] = None,
        vault_address: Optional[str] = None,
        perp_dexs: Optional[List[str]] = None,
        timeout: float = 10.0,
        skip_ws: bool = True,
        info_client: Optional[Any] = None,
        exchange_client: Optional[Any] = None,
    ):
        """
        初始化 Broker 实例。
        
        :param agent_private_key: Agent 钱包私钥 (未传则自动读取 HL_AGENT_PRIVATE_KEY)
        :param account_address: Master 主钱包以太坊地址 (未传则读取 HL_ACCOUNT_ADDRESS)
        :param testnet: 是否连接 Hyperliquid 测试网
        :param base_url: 显式 API URL (默认根据 testnet 自动选择)
        :param vault_address: 金库/Subaccount 地址 (若有)
        :param perp_dexs: 注册的 Perp DEX 列表 (默认覆盖 TradFi / HIP-2 创新区)
        :param timeout: HTTP 请求超时秒数
        :param info_client: 可选显式注入 Info 客户端 (用于测试 Mock)
        :param exchange_client: 可选显式注入 Exchange 客户端 (用于测试 Mock)
        """
        self.is_testnet = testnet or bool(os.getenv("HL_TESTNET", ""))
        self.base_url = base_url or (TESTNET_API_URL if self.is_testnet else MAINNET_API_URL)
        self.vault_address = vault_address
        self.timeout = timeout
        self.fee_taker = 0.000086  # Hyperliquid VIP0 taker fee (0.0086%, 4% referral discount)
        self.fee_maker = 0.000029  # Hyperliquid VIP0 maker fee (0.0029%, 4% referral discount)

        # 1. 标的映射器与签名器
        self.resolver: SymbolResolver = get_symbol_resolver()
        self.signer = HyperliquidSigner(
            agent_private_key=agent_private_key,
            master_address=account_address,
            is_testnet=self.is_testnet,
        )

        # 2. 主钱包与 Agent 钱包地址
        self.agent_address: str = self.signer.agent_address
        self.account_address: str = self.signer.master_address

        # 3. 初始化 SDK Info 与 Exchange 客户端
        if perp_dexs is not None:
            self.perp_dexs = perp_dexs
        elif self.is_testnet:
            self.perp_dexs = [""]
        else:
            self.perp_dexs = list(_DEFAULT_PERP_DEXS)

        if info_client is not None:
            self.info = info_client
        else:
            try:
                self.info = Info(
                    base_url=self.base_url,
                    skip_ws=skip_ws,
                    perp_dexs=self.perp_dexs,
                    timeout=self.timeout,
                )
            except Exception as e:
                # 若指定的 perp_dexs 在当前网络 (如 Testnet) 不存在，降级到默认 DEX
                logger.warning(f"[HL Broker] Info initialization warning with {self.perp_dexs}: {e}, falling back to default")
                try:
                    self.perp_dexs = [""]
                    self.info = Info(
                        base_url=self.base_url,
                        skip_ws=skip_ws,
                        timeout=self.timeout,
                    )
                except Exception as _e2:
                    logger.error(f"[HL Broker] Info initialization failed completely: {_e2}")
                    self.info = None

        if exchange_client is not None:
            self.exchange = exchange_client
        else:
            try:
                effective_account = (
                    self.account_address if self.account_address.lower() != self.agent_address.lower() else None
                )
                self.exchange = Exchange(
                    wallet=self.signer.account,
                    base_url=self.base_url,
                    vault_address=self.vault_address,
                    account_address=effective_account,
                    perp_dexs=self.perp_dexs,
                    timeout=self.timeout,
                )
                if self.info is None:
                    self.info = self.exchange.info
            except Exception as e:
                logger.warning(f"[HL Broker] Exchange initialization warning with {self.perp_dexs}: {e}, falling back to default")
                try:
                    self.perp_dexs = [""]
                    self.exchange = Exchange(
                        wallet=self.signer.account,
                        base_url=self.base_url,
                        vault_address=self.vault_address,
                        account_address=effective_account,
                        timeout=self.timeout,
                    )
                    if self.info is None:
                        self.info = self.exchange.info
                except Exception as _e2:
                    logger.error(f"[HL Broker] Exchange initialization failed completely: {_e2}")
                    self.exchange = None

        logger.info(
            f"[HL Broker] Initialized. Agent={self.agent_address}, Master={self.account_address}, "
            f"Testnet={self.is_testnet}, BaseURL={self.base_url}"
        )

    # -------------------------------------------------------------------------
    # 标的与精度转换辅助
    # -------------------------------------------------------------------------
    def _to_api_name(self, symbol: str) -> str:
        """内部符号 -> Hyperliquid API 识别名称 (如 AAPL -> xyz:AAPL, BTC -> BTC)"""
        return self.resolver.to_api_name(symbol)

    def _from_api_name(self, coin: str) -> str:
        """Hyperliquid API 名称 -> 内部符号 (如 xyz:AAPL -> AAPL, XYZ-AAPL -> AAPL)"""
        clean = coin.split(":")[-1] if ":" in coin else coin
        return self.resolver.from_hl_symbol(clean)

    # -------------------------------------------------------------------------
    # 核心查询: 余额与保证金状态机 (含 3s 轻量缓存，避免单周期内多模块重复打爆 API)
    # -------------------------------------------------------------------------
    def _get_user_state(self, dex: str = "") -> Optional[Dict[str, Any]]:
        now = time.time()
        if not hasattr(self, '_user_state_cache'):
            self._user_state_cache = {}
        if dex in self._user_state_cache:
            ts, cached = self._user_state_cache[dex]
            if now - ts < 3.0:
                return cached
        try:
            state = self.info.user_state(self.account_address, dex=dex) if dex else self.info.user_state(self.account_address)
            if state and isinstance(state, dict):
                self._user_state_cache[dex] = (now, state)
                return state
        except Exception as perp_err:
            logger.warning(f"[HL Broker] Query user_state error (dex='{dex}'): {perp_err}")
        return None

    def _get_spot_user_state(self) -> Optional[Dict[str, Any]]:
        now = time.time()
        if hasattr(self, '_spot_state_cache') and self._spot_state_cache:
            ts, cached = self._spot_state_cache
            if now - ts < 3.0:
                return cached
        try:
            spot_state = self.info.spot_user_state(self.account_address)
            if spot_state and isinstance(spot_state, dict):
                self._spot_state_cache = (now, spot_state)
                return spot_state
        except Exception as spot_err:
            logger.warning(f"[HL Broker] Query spotClearinghouseState fallback warning: {spot_err}")
        return None

    def _clear_cache(self):
        if hasattr(self, '_user_state_cache'):
            self._user_state_cache.clear()
        self._spot_state_cache = None

    def get_balance(self) -> Optional[Dict[str, float]]:
        """
        获取主账户资产与保证金状态。
        返回格式与 Binance ExchangeAdapter 保持 100% 相同:
          {
             'total': 账户总价值 (不含浮动盈亏的参考基准或纯本金),
             'margin': 实时总权益 (包含未实现盈亏的 Margin Balance / accountValue),
             'free': 可提取 / 可用下单资金 (withdrawable),
             'used': 当前持仓已占用保证金 (totalMarginUsed)
          }
        失败返回 None (触发引擎的防御保护，禁止空字典误判)。
        """
        if self.info is None:
            logger.error("[HL Broker] Info client not available for get_balance")
            return None

        try:
            state = self._get_user_state("")

            account_val = 0.0
            margin_used = 0.0
            withdrawable = 0.0

            if state and isinstance(state, dict):
                margin_summary = state.get("marginSummary", {})
                account_val = float(margin_summary.get("accountValue", 0.0))
                margin_used = float(margin_summary.get("totalMarginUsed", 0.0))
                withdrawable = float(state.get("withdrawable", 0.0))

            # 针对 Unified Account (统一账户) 或初始注资在现货清算所的自动兜底:
            # 官方文档明示: "Under unified account or portfolio margin, spotClearinghouseState is the source of truth for trading account balance across spot and perps."
            # 当主永续 accountValue 无法反映资金 (<= 0) 时，自动从 spotClearinghouseState 读取 USDC 现货/统一余额
            if account_val <= 0.0:
                spot_state = self._get_spot_user_state()
                if spot_state and isinstance(spot_state, dict):
                    balances = spot_state.get("balances", [])
                    for b in balances:
                        if b.get("coin") == "USDC":
                            total_usdc = float(b.get("total", 0.0))
                            hold_usdc = float(b.get("hold", 0.0))
                            free_usdc = max(0.0, total_usdc - hold_usdc)
                            if total_usdc > 0.0:
                                logger.info(
                                    f"[HL Broker] Unified Account balance detected: total={total_usdc}, free={free_usdc}"
                                )
                                account_val = total_usdc
                                withdrawable = free_usdc
                            break

            if not state and account_val <= 0.0:
                logger.error(f"[HL Broker] Failed to retrieve account state for {self.account_address}")
                return None

            return {
                "total": account_val,
                "margin": account_val,
                "free": withdrawable,
                "used": margin_used,
            }
        except Exception as e:
            logger.error(f"[HL Broker] get_balance failed: {e}", exc_info=True)
            return None

    # -------------------------------------------------------------------------
    # 核心查询: 持仓状态机
    # -------------------------------------------------------------------------
    def get_positions(self) -> Optional[Dict[str, Dict[str, Any]]]:
        """
        获取当前主账户所有活跃头寸，按内部统一标准符号 (如 AAPL, TSLA, BTC) 归一化。
        支持多 DEX (HIP-3 创新区如 xyz 美股 + 主 DEX 币圈) 自动全域聚合。
        返回格式:
          {
             'AAPL': {
                 'side': 'long' | 'short',
                 'quantity': 10.0,
                 'entry_price': 150.25,
                 'unrealized_pnl': 12.50,
                 'leverage': 2.0,
                 'liquidation_px': 75.0,
                 'entry_time': None   # 强制消费方走 event_log / SQLite 事实源
             }
          }
        失败返回 None (保护引擎不误删止损单)。
        """
        if self.info is None:
            logger.error("[HL Broker] Info client not available for get_positions")
            return None

        result: Dict[str, Dict[str, Any]] = {}
        dex_list = list(self.perp_dexs) if self.perp_dexs else [""]

        has_successful_query = False
        for dex in dex_list:
            try:
                state = self._get_user_state(dex)
                if not state or not isinstance(state, dict):
                    continue
                has_successful_query = True

                raw_positions = state.get("assetPositions", [])
                for item in raw_positions:
                    try:
                        pos = item.get("position", {})
                        coin = pos.get("coin", "")
                        szi_str = pos.get("szi", "0")
                        szi = float(szi_str)
                        if abs(szi) < 1e-8:
                            continue

                        base_symbol = self._from_api_name(coin)
                        entry_px = float(pos.get("entryPx") or 0.0)
                        upnl = float(pos.get("unrealizedPnl") or 0.0)
                        liq_px = float(pos.get("liquidationPx") or 0.0)

                        lev_info = pos.get("leverage", {})
                        lev_val = float(lev_info.get("value", 2.0)) if isinstance(lev_info, dict) else 2.0

                        result[base_symbol] = {
                            "side": "long" if szi > 0 else "short",
                            "quantity": abs(szi),
                            "entry_price": entry_px,
                            "unrealized_pnl": upnl,
                            "leverage": lev_val,
                            "liquidation_px": liq_px,
                            "entry_time": None,
                        }
                    except (ValueError, TypeError, KeyError) as parse_err:
                        logger.warning(f"[HL Broker] Skipped malformed position entry on dex='{dex}': {parse_err}")
                        continue
            except Exception as dex_err:
                logger.warning(f"[HL Broker] user_state query failed for dex='{dex}': {dex_err}")

        if not has_successful_query:
            logger.error(f"[HL Broker] All dex user_state queries failed for {self.account_address}")
            return None

        return result

    # -------------------------------------------------------------------------
    # 行情与杠杆设置
    # -------------------------------------------------------------------------
    def get_price(self, symbol: str) -> float:
        """获取标的当前中间价或标记价"""
        if self.info is None:
            raise RuntimeError("Info client not available")

        api_name = self._to_api_name(symbol)
        dex = api_name.split(":")[0] if ":" in api_name else ""
        mids = self.info.all_mids(dex=dex)
        if api_name in mids:
            return float(mids[api_name])
        # 若直接找不到，尝试去前后缀匹配
        for k, v in mids.items():
            if self._from_api_name(k) == self.resolver.from_hl_symbol(symbol):
                return float(v)
        raise ValueError(f"Price for {symbol} ({api_name}) not found on Hyperliquid")

    def set_safe_leverage_and_margin_mode(self, symbols: List[str], leverage: int = 2) -> bool:
        """将标的杠杆统一设置为 2x 全仓模式 (Cross 2x，若不支持 Cross 则自动设为 Isolated 2x)"""
        if self.exchange is None:
            logger.error("[HL Broker] Exchange client not available for set_leverage")
            return False

        success = True
        for sym in symbols:
            api_name = self._to_api_name(sym)
            try:
                res = self.exchange.update_leverage(int(leverage), api_name, is_cross=True)
                status = res.get("status", "")
                if status == "ok":
                    logger.info(f"  [HL Broker] {sym} ({api_name}) leverage set to {leverage}x Cross successfully.")
                else:
                    err_resp = str(res.get("response", ""))
                    if "Cross margin is not allowed" in err_resp:
                        res_iso = self.exchange.update_leverage(int(leverage), api_name, is_cross=False)
                        if res_iso.get("status") == "ok":
                            logger.info(f"  [HL Broker] {sym} ({api_name}) leverage set to {leverage}x Isolated successfully (Cross not allowed).")
                            continue
                    logger.warning(f"  [HL Broker] {sym} ({api_name}) leverage update returned: {res}")
                    success = False
            except Exception as e:
                err_str = str(e)
                if "Cross margin is not allowed" in err_str:
                    try:
                        res_iso = self.exchange.update_leverage(int(leverage), api_name, is_cross=False)
                        if res_iso.get("status") == "ok":
                            logger.info(f"  [HL Broker] {sym} ({api_name}) leverage set to {leverage}x Isolated successfully (Cross not allowed).")
                            continue
                    except Exception as e2:
                        logger.error(f"  [HL Broker] Failed to set isolated leverage for {sym}: {e2}")
                        success = False
                        continue
                logger.error(f"  [HL Broker] Failed to set leverage for {sym}: {e}")
                success = False
        return success

    # -------------------------------------------------------------------------
    # 核心交易执行: 订单提交 (submit_order)
    # -------------------------------------------------------------------------
    def submit_order(self, order: Order, max_retries: int = 3) -> Optional[Dict[str, Any]]:
        """
        提交订单至 Hyperliquid L1。
        包含:
          1. 幂等 Cloid 分配与网络重试前终态防重查。
          2. 平仓单 (FLAT) 自动转 reduce_only 及真实持仓量对齐。
          3. 订单成交后自动更新 Order 状态 (FILLED / SUBMITTED / REJECTED)。
          4. 若为 FLAT 平仓单，返回与 ExchangeAdapter 一致的 trade_info 字典。
        """
        if self.exchange is None:
            logger.error("[HL Broker] Exchange client not available for submit_order")
            order.status = OrderStatus.REJECTED
            return None

        self._clear_cache()
        # 1. 确定方向与平仓属性
        pos_side = "long"
        entry_price = 0.0
        entry_time = ""
        is_reduce_only = False

        if order.direction == Direction.FLAT:
            is_reduce_only = True
            # 平仓时先核对真实持仓方向与实际数量，防止空头反向开单
            try:
                positions = self.get_positions()
                if positions and order.symbol in positions:
                    actual_pos = positions[order.symbol]
                    pos_side = actual_pos.get("side", "long")
                    entry_price = actual_pos.get("entry_price", 0.0)
                    actual_qty = actual_pos.get("quantity", 0.0)
                    if actual_qty > 0:
                        order.quantity = actual_qty
                else:
                    logger.warning(
                        f"  [HL Broker] No open position for {order.symbol} on exchange, FLAT order set to reduce-only"
                    )
            except Exception as pos_err:
                logger.warning(f"  [HL Broker] Warning fetching position for FLAT: {pos_err}")

            is_buy = False if pos_side == "long" else True
        else:
            is_buy = True if order.direction.value == 1 else False

        # 2. 生成确定性 128-bit Cloid (0x + 32-hex)
        raw_cloid = order.client_order_id or self.signer.generate_cloid()
        if not raw_cloid.startswith("0x"):
            raw_cloid = f"0x{raw_cloid}"
        cloid_obj = Cloid(raw_cloid)
        order.client_order_id = raw_cloid

        # 3. 标的精度与下单量向下取整
        api_name = self._to_api_name(order.symbol)
        rounded_qty = self.resolver.round_sz(order.symbol, order.quantity)
        if rounded_qty <= 0:
            logger.error(f"  [HL Broker] Order quantity rounded to 0 for {order.symbol}. Order rejected.")
            order.status = OrderStatus.REJECTED
            return None
        order.quantity = rounded_qty

        # 3b. 协议层最小名义价值硬门禁 ($10.0 USD min_cost 防废单; FLAT 平仓单受持仓归拢保护不受此限)
        if order.direction != Direction.FLAT:
            est_px = order.price if (order.price and order.price > 0) else None
            if not est_px:
                try:
                    est_px = self.get_price(order.symbol)
                except Exception:
                    est_px = None
            if est_px and est_px > 0:
                notional = rounded_qty * est_px
                if notional < 10.0:
                    logger.error(
                        f"  [HL Broker] REJECT {order.symbol}: notional ${notional:.2f} < $10.00 min_cost threshold"
                    )
                    order.status = OrderStatus.REJECTED
                    return None

        # 4. 重试循环 (含幂等反查)
        for attempt in range(1, max_retries + 1):
            try:
                # 针对市价单或平仓单: 走 IOC 激进滑点单
                if order.order_type.value == "market" or order.direction == Direction.FLAT:
                    # 计算可成交滑点限价 (默认 5% 激进滑点，保证 IOC 立即吃单)
                    try:
                        cur_px = self.get_price(order.symbol)
                    except Exception:
                        cur_px = order.price or 100.0

                    slippage_rate = 0.05
                    limit_px = cur_px * (1.0 + slippage_rate) if is_buy else cur_px * (1.0 - slippage_rate)
                    limit_px = self.resolver.round_px(order.symbol, limit_px)

                    res = self.exchange.order(
                        name=api_name,
                        is_buy=is_buy,
                        sz=rounded_qty,
                        limit_px=limit_px,
                        order_type={"limit": {"tif": "Ioc"}},
                        reduce_only=is_reduce_only,
                        cloid=cloid_obj,
                    )
                else:
                    # 普通限价单
                    px = self.resolver.round_px(order.symbol, order.price or 0.0)
                    res = self.exchange.order(
                        name=api_name,
                        is_buy=is_buy,
                        sz=rounded_qty,
                        limit_px=px,
                        order_type={"limit": {"tif": "Gtc"}},
                        reduce_only=is_reduce_only,
                        cloid=cloid_obj,
                    )

                # 解析 L1 响应
                status = res.get("status", "")
                if status == "ok":
                    data = res.get("response", {}).get("data", {})
                    statuses = data.get("statuses", [])
                    if not statuses:
                        order.status = OrderStatus.SUBMITTED
                        return None

                    st = statuses[0]
                    if "filled" in st:
                        fill_info = st["filled"]
                        order.status = OrderStatus.FILLED
                        order.exchange_order_id = str(fill_info.get("oid", ""))
                        order.filled_price = float(fill_info.get("avgPx") or cur_px)
                        order.filled_quantity = float(fill_info.get("totalSz") or rounded_qty)
                        # Hyperliquid 永续吃单手续费率 (0.0086%, 见 T-26 与 DEC-20260912-03)
                        order.fee = order.filled_price * order.filled_quantity * self.fee_taker

                        # 若为 FLAT 平仓单，返回与 ShadowExchange/Binance 一致的对账字典
                        if order.direction == Direction.FLAT:
                            exit_price = order.filled_price
                            qty = order.filled_quantity
                            fee_exit = order.fee
                            fee_entry = entry_price * qty * self.fee_taker
                            fee_total = fee_entry + fee_exit

                            if entry_price > 0:
                                if pos_side == "long":
                                    pnl = (exit_price - entry_price) * qty
                                else:
                                    pnl = (entry_price - exit_price) * qty
                                pnl_pct = pnl / (entry_price * qty)
                            else:
                                pnl = 0.0
                                pnl_pct = 0.0

                            pnl -= fee_total

                            return {
                                "symbol": order.symbol,
                                "side": pos_side,
                                "quantity": qty,
                                "entry_price": entry_price if entry_price > 0 else exit_price,
                                "exit_price": exit_price,
                                "pnl": pnl,
                                "pnl_pct": pnl_pct,
                                "entry_time": entry_time,
                                "fee": fee_total,
                            }
                        return None

                    elif "resting" in st:
                        resting_info = st["resting"]
                        order.status = OrderStatus.SUBMITTED
                        order.exchange_order_id = str(resting_info.get("oid", ""))
                        return None

                    elif "error" in st:
                        err_msg = st.get("error", "")
                        logger.error(f"  [HL Broker] Order error from L1 for {order.symbol}: {err_msg}")
                        # 若为 reduceOnly 触发错误 (比如仓位已被平)，直接标记取消
                        if "reduce" in err_msg.lower():
                            order.status = OrderStatus.CANCELLED
                            return None
                        order.status = OrderStatus.REJECTED
                        return None

                else:
                    logger.warning(f"  [HL Broker] Submit order non-ok status: {res}")

            except Exception as e:
                err_str = str(e)
                logger.warning(f"  [HL Broker] Order attempt {attempt}/{max_retries} failed for {order.symbol}: {e}")

                # 遇到异常或超时，先按 Cloid 反查交易所终态，防止重复扣款与双重下单
                try:
                    query_res = self.fetch_order_by_client_id(order.symbol, raw_cloid)
                    if query_res and isinstance(query_res, dict):
                        q_status = query_res.get("status", "")
                        if q_status == "closed":
                            order.status = OrderStatus.FILLED
                            order.exchange_order_id = query_res.get("id") or order.exchange_order_id
                            order.filled_price = query_res.get("average") or order.price
                            order.filled_quantity = query_res.get("filled", order.quantity)
                            if isinstance(query_res.get('fee'), dict) and query_res['fee'].get('cost') is not None:
                                order.fee = float(query_res['fee']['cost'])
                            logger.info(
                                f"  [HL Broker] Duplicate/Timeout resolved via Cloid query: FILLED @ {order.filled_price}"
                            )
                            return None
                        elif q_status in ('open', 'fill_pending'):
                            order.status = OrderStatus.SUBMITTED
                            order.exchange_order_id = query_res.get("id") or order.exchange_order_id
                            logger.info(f"  [HL Broker] Order confirmed open on exchange (OID={order.exchange_order_id})")
                            return None
                except Exception as check_err:
                    logger.warning(f"  [HL Broker] Cloid recovery query error: {check_err}")

                if attempt < max_retries:
                    time.sleep(1.0)
                else:
                    logger.error(f"  [HL Broker] Exhausted retries for {order.symbol}: {e}")
                    order.status = OrderStatus.REJECTED
                    return None

        order.status = OrderStatus.REJECTED
        return None

    # -------------------------------------------------------------------------
    # 条件单: 止损单与止盈单
    # -------------------------------------------------------------------------
    def submit_stop_loss(self, symbol: str, side: str, amount: float, stop_price: float) -> Optional[str]:
        """
        提交 Reduce-Only 条件止损市价单 (STOP_MARKET)。
        执行策略:
          1. 快照并取消当前标的已存在的旧止损条件单 (防重复止损或仓位裸奔)。
          2. 向 Hyperliquid 挂入 Trigger Market Order (tpsl='sl')。
        """
        if self.exchange is None:
            return None

        try:
            api_name = self._to_api_name(symbol)
            is_buy = True if side.lower() == "buy" else False
            rounded_amount = self.resolver.round_sz(symbol, amount)
            rounded_stop = self.resolver.round_px(symbol, stop_price)

            # 1. 撤销旧条件单快照
            self._cancel_existing_trigger_orders(symbol, is_tp=False)

            # 2. 挂入全新止损单 (Trigger Market Order)
            order_type = {
                "trigger": {
                    "isMarket": True,
                    "triggerPx": rounded_stop,
                    "tpsl": "sl",
                }
            }

            # T-23: HL 触发市价单的 limit_px 是成交滑点上限而非委托价 —
            # 零缓冲会在跳空急杀时无法成交被 IOC 杀单, 仓位裸奔至巡检重挂。
            # 按平仓方向放宽 2% (买平空 ×(1+buf) / 卖平多 ×(1-buf)), triggerPx 保持精确。
            slippage_rate = 0.02
            trigger_limit_px = (
                rounded_stop * (1.0 + slippage_rate) if is_buy else rounded_stop * (1.0 - slippage_rate)
            )
            rounded_limit_px = self.resolver.round_px(symbol, trigger_limit_px)

            res = self.exchange.order(
                name=api_name,
                is_buy=is_buy,
                sz=rounded_amount,
                limit_px=rounded_limit_px,
                order_type=order_type,
                reduce_only=True,
            )

            if res.get("status") == "ok":
                statuses = res.get("response", {}).get("data", {}).get("statuses", [])
                if statuses and "resting" in statuses[0]:
                    oid = str(statuses[0]["resting"].get("oid", ""))
                    logger.info(f"  [HL Broker] Stop Loss submitted for {symbol}: OID={oid} @ {rounded_stop}")
                    return oid
            logger.warning(f"  [HL Broker] Stop Loss submission returned non-resting status: {res}")
            return None
        except Exception as e:
            logger.error(f"  [HL Broker] STOP LOSS SUBMISSION FAILED for {symbol}: {e}")
            return None

    def submit_take_profit(self, symbol: str, side: str, amount: float, target_price: float) -> Optional[str]:
        """
        提交 Reduce-Only 限价止盈单 (LIMIT)。
        执行策略:
          1. 取消旧止盈单。
          2. 挂入全新 Reduce-Only 限价挂单 (Gtc Maker 费率)。
        """
        if self.exchange is None:
            return None

        try:
            api_name = self._to_api_name(symbol)
            is_buy = True if side.lower() == "buy" else False
            rounded_amount = self.resolver.round_sz(symbol, amount)
            rounded_tp = self.resolver.round_px(symbol, target_price)

            # 1. 撤销旧止盈单
            self._cancel_existing_trigger_orders(symbol, is_tp=True)

            # 2. 提交 Reduce-Only Limit 订单
            res = self.exchange.order(
                name=api_name,
                is_buy=is_buy,
                sz=rounded_amount,
                limit_px=rounded_tp,
                order_type={"limit": {"tif": "Gtc"}},
                reduce_only=True,
            )

            if res.get("status") == "ok":
                statuses = res.get("response", {}).get("data", {}).get("statuses", [])
                if statuses and "resting" in statuses[0]:
                    oid = str(statuses[0]["resting"].get("oid", ""))
                    logger.info(f"  [HL Broker] Take Profit submitted for {symbol}: OID={oid} @ {rounded_tp}")
                    return oid
            return None
        except Exception as e:
            logger.error(f"  [HL Broker] TAKE PROFIT SUBMISSION FAILED for {symbol}: {e}")
            return None

    def _cancel_existing_trigger_orders(self, symbol: str, is_tp: bool = False) -> None:
        """撤销当前标的对应的旧条件单 (SL 或 TP)"""
        try:
            # T-27 实证闭环: 必须通过 params={'stop': True} 检索 trigger/stop 条件单通道
            trigger_orders = self.fetch_open_orders(symbol, params={"stop": True})
            limit_orders = self.fetch_open_orders(symbol) if is_tp else []
            seen_oids = set()
            for o in (trigger_orders + limit_orders):
                oid = o.get("oid")
                if not oid or oid in seen_oids:
                    continue
                seen_oids.add(oid)
                ot = str(o.get("orderType", "")).lower()
                is_trig = bool(o.get("isTrigger", False))
                if is_tp and ("tp" in ot or "limit" in ot):
                    self.cancel_order_by_id(symbol, str(oid))
                elif not is_tp and ("sl" in ot or "stop" in ot or "trigger" in ot or is_trig):
                    self.cancel_order_by_id(symbol, str(oid))
        except Exception as e:
            logger.warning(f"  [HL Broker] Failed to clean existing trigger orders for {symbol}: {e}")

    # -------------------------------------------------------------------------
    # 撤单与查询接口
    # -------------------------------------------------------------------------
    def cancel_order(self, order: Order) -> bool:
        """按 Order 实例撤单"""
        if not order.exchange_order_id and not order.client_order_id:
            return False

        if order.exchange_order_id:
            return self.cancel_order_by_id(order.symbol, str(order.exchange_order_id))
        elif order.client_order_id:
            return self.cancel_by_client_id(order.symbol, order.client_order_id)
        return False

    def cancel_order_by_id(self, symbol: str, order_id: str) -> bool:
        """按数字 order_id 撤单"""
        if self.exchange is None:
            return False

        try:
            self._clear_cache()
            api_name = self._to_api_name(symbol)
            res = self.exchange.cancel(name=api_name, oid=int(order_id))
            if res.get("status") == "ok":
                logger.info(f"  [HL Broker] Cancelled order {order_id} for {symbol}")
                return True
            return False
        except Exception as e:
            logger.error(f"  [HL Broker] Cancel order {order_id} failed: {e}")
            return False

    def cancel_by_client_id(self, symbol: str, client_oid: str) -> bool:
        """按 128-bit Cloid 撤单"""
        if self.exchange is None:
            return False

        try:
            self._clear_cache()
            api_name = self._to_api_name(symbol)
            raw = client_oid if client_oid.startswith("0x") else f"0x{client_oid}"
            res = self.exchange.cancel_by_cloid(name=api_name, cloid=Cloid(raw))
            if res.get("status") == "ok":
                logger.info(f"  [HL Broker] Cancelled by cloid {client_oid} for {symbol}")
                return True
            return False
        except Exception as e:
            logger.error(f"  [HL Broker] Cancel by cloid {client_oid} failed: {e}")
            return False

    def cancel_all_orders(self, symbol: str) -> bool:
        """撤销指定标的的所有挂单 (含条件单)"""
        try:
            limit_orders = self.fetch_open_orders(symbol)
            trigger_orders = self.fetch_open_orders(symbol, params={"stop": True})
            all_ok = True
            seen_oids = set()
            for o in (limit_orders + trigger_orders):
                oid = o.get("oid")
                if oid and oid not in seen_oids:
                    seen_oids.add(oid)
                    ok = self.cancel_order_by_id(symbol, str(oid))
                    if not ok:
                        all_ok = False
            return all_ok
        except Exception as e:
            logger.error(f"  [HL Broker] cancel_all_orders failed for {symbol}: {e}")
            return False

    def fetch_open_orders(self, symbol: Optional[str] = None, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """获取主账户当前所有挂单，跨所有配置的 DEX 全域聚合，可选过滤 symbol 与 params"""
        if self.info is None:
            return []

        dex_list = list(self.perp_dexs) if self.perp_dexs else [""]
        target_api = self._to_api_name(symbol) if symbol else None
        if target_api and ":" in target_api:
            target_dex = target_api.split(":")[0]
            if target_dex in dex_list:
                dex_list = [target_dex]

        filtered = []
        for dex in dex_list:
            try:
                # 若需要 stop/trigger 条件单，优先使用 frontend_open_orders 获取 trigger 属性
                if params and params.get("stop"):
                    raw_orders = None
                    if hasattr(self.info, "frontend_open_orders"):
                        res = self.info.frontend_open_orders(self.account_address, dex=dex)
                        if isinstance(res, list):
                            raw_orders = res
                    if raw_orders is None:
                        raw_orders = self.info.open_orders(self.account_address, dex=dex)
                else:
                    raw_orders = self.info.open_orders(self.account_address, dex=dex)

                if not isinstance(raw_orders, list):
                    continue

                for o in raw_orders:
                    coin = o.get("coin", "")
                    if target_api and coin != target_api and self._from_api_name(coin) != symbol:
                        continue
                    # 兼容 CCXT 字典访问规范
                    if "oid" in o and "id" not in o:
                        o["id"] = str(o["oid"])
                    # 若请求条件单过滤
                    if params and params.get("stop"):
                        ot = str(o.get("orderType", "")).lower()
                        is_trig = bool(o.get("isTrigger", False))
                        if not (is_trig or "stop" in ot or "trigger" in ot or "sl" in ot):
                            continue
                    filtered.append(o)
            except Exception as e:
                logger.warning(f"  [HL Broker] fetch_open_orders warning for dex='{dex}': {e}")

        return filtered

    def fetch_order_by_client_id(self, symbol: str, client_oid: str) -> Optional[Dict[str, Any]]:
        """按 128-bit Cloid 查询订单终态 (T-48: 优先从 user_fills 取加权均价与实际量，杜绝 limitPx 5% 缓冲污染)"""
        if self.info is None:
            return None

        try:
            raw = client_oid if client_oid.startswith("0x") else f"0x{client_oid}"
            res = self.info.query_order_by_cloid(self.account_address, Cloid(raw))
            if not res or not isinstance(res, dict):
                return None

            envelope = res.get('order', {})
            order_data = envelope.get('order', {})
            status_str = str(envelope.get('status') or res.get('status', '')).lower()

            # 状态映射归一化: closed (filled) | open | canceled
            normalized_status = (
                "closed"
                if status_str in ("filled", "closed")
                else ("canceled" if status_str in ("canceled", "cancelled", "rejected") else "open")
            )

            oid = order_data.get("oid")
            avg_px = None
            filled_sz = 0.0
            fill_fee = None
            expected_sz = float(order_data.get('origSz') or 0.0)
            if normalized_status == 'canceled':
                expected_sz = max(0.0, expected_sz - float(order_data.get('sz') or 0.0))
            elif normalized_status == 'open':
                expected_sz = 0.0

            if oid and (normalized_status == 'closed' or expected_sz > 0):
                try:
                    raw_fills = self.info.user_fills(self.account_address)
                    if isinstance(raw_fills, list):
                        matching = []
                        seen = set()
                        for f in raw_fills:
                            if str(f.get('oid', '')) != str(oid):
                                continue
                            identity = f.get('tid') or (f.get('hash'), f.get('time'), f.get('sz'), f.get('px'))
                            if identity in seen:
                                continue
                            seen.add(identity)
                            matching.append(f)
                        if matching:
                            total_cost = sum(float(f.get("px", 0.0)) * float(f.get("sz", 0.0)) for f in matching)
                            total_sz = sum(float(f.get("sz", 0.0)) for f in matching)
                            if total_sz > 0:
                                avg_px = total_cost / total_sz
                                filled_sz = total_sz
                                fill_fee = (sum(float(f['fee']) for f in matching)
                                            if all(f.get('fee') is not None for f in matching) else None)
                except Exception as fill_err:
                    logger.warning(f"  [HL Broker] query user_fills for oid {oid} failed: {fill_err}")

            import math
            fill_confirmed = (avg_px is not None and math.isfinite(avg_px) and avg_px > 0
                              and math.isfinite(filled_sz) and filled_sz > 0
                              and expected_sz > 0 and math.isclose(filled_sz, expected_sz, rel_tol=1e-8, abs_tol=1e-9))
            if normalized_status == 'closed' or (normalized_status == 'canceled' and expected_sz > 0):
                normalized_status = 'closed' if fill_confirmed else 'fill_pending'
            return {
                'id': str(oid or ''), 'status': normalized_status,
                'exchange_status': status_str, 'fill_confirmed': fill_confirmed,
                'price_source': 'user_fills' if fill_confirmed else 'unconfirmed',
                'average': avg_px if fill_confirmed else None,
                'filled': filled_sz, 'fee': {'cost': fill_fee} if fill_fee is not None else None,
            }
        except Exception as e:
            logger.warning(f"  [HL Broker] fetch_order_by_client_id failed for {client_oid}: {e}")
            return None

    # -------------------------------------------------------------------------
    # 成交回报查询 (T-22 对账兼容层): CCXT 风格 fetch_my_trades, 底层 HL userFills
    # -------------------------------------------------------------------------
    def _ccxt_symbol(self, symbol: str) -> str:
        """内部符号 -> CCXT 风格 API 名称 (如 SAMSUNG -> xyz:SMSN), 供引擎对账路径调用"""
        return self._to_api_name(symbol)

    def fetch_my_trades(
        self,
        symbol: str,
        since: Optional[int] = None,
        limit: int = 50,
        params: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """CCXT 风格成交回报查询 (T-22): 引擎外部平仓对账的消费字段契约:
          id (幂等键) / timestamp (ms) / price / amount / fee:{cost} / side。
        symbol 接受内部名 (SAMSUNG) 或已映射 API 名 (xyz:SMSN, 含 ':' 直接透传);
        since>0 时走 userFillsByTime (入场时间戳过滤), 否则取最近 fills。
        返回按时间倒序, 最多 limit 笔; 单笔解析失败跳过不阻塞整批。
        """
        if self.info is None:
            return []

        api_name = str(symbol)
        if ":" not in api_name:
            api_name = self._to_api_name(symbol)

        try:
            if since is not None and int(since) > 0:
                raw_fills = self.info.user_fills_by_time(self.account_address, int(since))
            else:
                raw_fills = self.info.user_fills(self.account_address)
        except Exception as query_err:
            logger.warning(f"  [HL Broker] fetch_my_trades query failed for {symbol}: {query_err}")
            return []

        if not isinstance(raw_fills, list):
            return []

        trades: List[Dict[str, Any]] = []
        for fill in raw_fills:
            try:
                coin = fill.get("coin", "")
                if coin != api_name and self._from_api_name(coin) != self._from_api_name(api_name):
                    continue
                fee_raw = fill.get("fee", 0)
                if isinstance(fee_raw, dict):
                    fee_cost = float(fee_raw.get("cost") or fee_raw.get("fee") or 0.0)
                else:
                    fee_cost = float(fee_raw or 0.0)
                trades.append({
                    "id": str(fill.get("tid") or fill.get("hash") or ""),
                    "order": str(fill['oid']) if fill.get('oid') is not None else None,
                    "info": dict(fill),
                    "timestamp": int(fill.get("time") or 0),
                    "price": float(fill.get("px") or 0.0),
                    "amount": float(fill.get("sz") or 0.0),
                    "fee": {"cost": fee_cost, "currency": "USDC"},
                    "side": "buy" if str(fill.get("side", "")).upper().startswith("B") else "sell",
                })
            except Exception as parse_err:
                logger.warning(f"  [HL Broker] Skipped malformed fill entry for {symbol}: {parse_err}")
                continue

        trades.sort(key=lambda t: t["timestamp"], reverse=True)
        if limit and len(trades) > int(limit):
            trades = trades[: int(limit)]
        return trades

    def fetch_funding_rate_history(self, symbol: str, start_ms: int, end_ms: int) -> List[Dict[str, Any]]:
        """Return actual account funding settlements in (entry, exit].

        fundingPaid is a cost: positive means paid, negative means received.
        Never reconstruct account cashflow from rate * entry notional.
        """
        import math

        if self.info is None:
            raise RuntimeError('Info client not available for funding history')
        start_ms, end_ms = int(start_ms), int(end_ms)
        if end_ms <= start_ms:
            return []
        coin = symbol if ':' in symbol else self._to_api_name(symbol)
        cursor = start_ms
        seen = set()
        settlements = []
        for _ in range(100):
            page = self.info.user_funding_history(self.account_address, cursor, end_ms)
            if not isinstance(page, list):
                raise ValueError('Invalid userFunding response (expected list)')
            max_ts = cursor - 1
            for item in page:
                ts = int(item['time'])
                max_ts = max(max_ts, ts)
                delta = item['delta']
                if delta.get('coin') != coin or not start_ms < ts <= end_ms:
                    continue
                paid = -float(delta['usdc'])
                rate = float(delta.get('fundingRate', 0))
                if not math.isfinite(paid) or not math.isfinite(rate):
                    raise ValueError('Non-finite funding settlement')
                identity = (str(item.get('hash', '')), ts, coin, paid)
                if identity in seen:
                    continue
                seen.add(identity)
                settlements.append({'timestamp': ts, 'symbol': symbol,
                                    'fundingRate': rate, 'fundingPaid': paid})
            if len(page) < 500 or max_ts >= end_ms:
                return sorted(settlements, key=lambda row: row['timestamp'])
            # Keep the boundary timestamp in the next page; dedup above avoids
            # double charging settlements returned on both pages.
            if max_ts <= cursor:
                raise RuntimeError('Funding pagination did not advance; refusing partial history')
            cursor = max_ts
        raise RuntimeError('Funding history pagination limit exceeded')

    def fetch_order_metadata(self, symbol: str, order_id: str) -> Dict[str, Any]:
        """Read the actual order type for exit attribution; unknown stays unknown."""
        if self.info is None:
            return {}
        result = self.info.query_order_by_oid(self.account_address, int(order_id))
        data = result.get('order', {}).get('order', {}) if isinstance(result, dict) else {}
        coin = data.get('coin')
        if coin and coin != self._to_api_name(symbol):
            return {}
        return data

    def update_order(self, order: Order) -> bool:
        """同步并更新本地 Order 状态"""
        if not order.exchange_order_id and not order.client_order_id:
            return False

        try:
            info = None
            if order.client_order_id:
                info = self.fetch_order_by_client_id(order.symbol, order.client_order_id)

            if info:
                st = info.get("status")
                if st == "closed":
                    order.status = OrderStatus.FILLED
                    order.filled_price = info.get("average") or order.filled_price
                    order.filled_quantity = info.get("filled") or order.quantity
                    if isinstance(info.get('fee'), dict) and info['fee'].get('cost') is not None:
                        order.fee = float(info['fee']['cost'])
                elif st in ('open', 'fill_pending'):
                    order.status = OrderStatus.SUBMITTED
                elif st == "canceled":
                    order.status = OrderStatus.CANCELLED
                return True

            return False
        except Exception as e:
            logger.error(f"  [HL Broker] update_order failed: {e}")
            return False


# 导出别名，以与现有架构完全兼容
HyperliquidExchangeAdapter = HyperliquidBroker
