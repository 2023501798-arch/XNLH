#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
OKX 交易器（真实 API 版）

支持 OKX 模拟盘和实盘：
- use_demo=True: 发送 x-simulated-trading: '1' 头，访问模拟交易账户
- use_demo=False: 访问实盘账户

安全警告：
- API 密钥必须通过环境变量配置，禁止硬编码
- .env 文件已添加到 .gitignore，切勿提交
"""

from typing import Optional, Dict, List
from dataclasses import dataclass
import logging
import requests
import json
import hmac
import base64
import hashlib
from datetime import datetime, timezone
import os
import time
import math

from .base_trader import BaseTrader, Order, OrderResult

# 内联工具函数（utils 模块已移除）
def retry_on_failure(max_retries=3, delay=1.0, backoff=2.0, exceptions=(Exception,)):
    """重试装饰器"""
    import functools
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            _delay = delay
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    if attempt == max_retries - 1:
                        raise
                    logger.warning(f"重试 ({attempt+1}/{max_retries}): {e}")
                    time.sleep(_delay)
                    _delay *= backoff
        return wrapper
    return decorator


def _setup_proxy_for_trader() -> dict:
    """从环境变量设置代理"""
    http_proxy = os.getenv('HTTP_PROXY') or os.getenv('http_proxy')
    https_proxy = os.getenv('HTTPS_PROXY') or os.getenv('https_proxy')
    # 如果只设置了 HTTP_PROXY，HTTPS 也用同一个
    if http_proxy and not https_proxy:
        https_proxy = http_proxy
    return {'http': http_proxy, 'https': https_proxy} if http_proxy or https_proxy else {}


logger = logging.getLogger('okx_trader')


# 交易所精度配置 (默认值，实盘时从 API 动态获取)
# 注意：qty_precision 是合约张数的小数位数，不是标的资产精度
# BTC: 0.01 张合约起，所以 qty_precision=2 (2 位小数)
INSTRUMENT_INFO = {
    'BTC-USDT-SWAP': {
        'qty_precision': 2,
        'price_precision': 1,
        'min_qty': 0.01,
        'contract_size': 0.01,   # 1 张 = 0.01 BTC
    },
    'ETH-USDT-SWAP': {
        'qty_precision': 2,
        'price_precision': 2,
        'min_qty': 0.01,
        'contract_size': 0.1,    # 1 张 = 0.1 ETH
    },
}

# 缓存的合约信息 (启动时从 API 获取)
_CACHED_INSTRUMENT_INFO = {}


@retry_on_failure(max_retries=3, delay=1.0, backoff=2.0, exceptions=(requests.exceptions.RequestException,))
def fetch_instrument_info(inst_type: str = 'SWAP') -> Dict[str, Dict]:
    """
    从 OKX API 获取合约信息（精度、最小下单量等）

    Args:
        inst_type: 产品类型 ('SWAP' 永续合约，'FUTURES' 交割合约)

    Returns:
        合约信息字典 {symbol: {qty_precision, price_precision, min_qty, contract_size}}
    """
    global _CACHED_INSTRUMENT_INFO

    if _CACHED_INSTRUMENT_INFO:
        return _CACHED_INSTRUMENT_INFO

    try:
        url = f"https://www.okx.com/api/v5/public/instruments?instType={inst_type}"
        proxies = _setup_proxy_for_trader()
        response = requests.get(url, timeout=10, proxies=proxies if proxies else None)
        data = response.json()

        if data.get('code') == '0':
            for inst in data.get('data', []):
                inst_id = inst.get('instId')  # 如 'BTC-USDT-SWAP'

                # 获取精度信息
                ct_val = float(inst.get('ctVal') or 1)  # 合约面值
                ct_mult = inst.get('ctMult')  # 合约乘数
                lot_sz = float(inst.get('lotSz') or 0.01)  # 下单数量精度
                tick_sz = float(inst.get('tickSz') or 0.1)  # 价格精度

                # 计算精度小数位数
                qty_precision = max(0, -int(math.floor(math.log10(lot_sz))))
                price_precision = max(0, -int(math.floor(math.log10(tick_sz))))

                # 最小下单量
                min_qty = lot_sz

                _CACHED_INSTRUMENT_INFO[inst_id] = {
                    'qty_precision': qty_precision,
                    'price_precision': price_precision,
                    'min_qty': min_qty,
                    'contract_size': ct_val,
                }

            logger.info(f"已从 OKX API 获取 {len(_CACHED_INSTRUMENT_INFO)} 个合约信息")
            return _CACHED_INSTRUMENT_INFO

    except Exception as e:
        logger.warning(f"获取合约信息失败，使用默认配置：{e}")

    return _CACHED_INSTRUMENT_INFO


def get_instrument_info(symbol: str) -> Dict:
    """
    获取合约信息（优先使用缓存，没有则使用默认值）

    Args:
        symbol: 标的符号 (如 'BTC')

    Returns:
        合约信息字典
    """
    contract_name = f'{symbol}-USDT-SWAP'

    # 优先使用缓存的实时信息
    if _CACHED_INSTRUMENT_INFO:
        return _CACHED_INSTRUMENT_INFO.get(contract_name, INSTRUMENT_INFO.get(contract_name))

    # 使用默认配置
    return INSTRUMENT_INFO.get(contract_name, {'qty_precision': 4, 'min_qty': 0.01, 'contract_size': 0.01, 'price_precision': 2})


def truncate_qty(qty: float, symbol: str, exchange: str = 'okx') -> float:
    """
    截断数量到交易所允许的精度 (向下截断，确保安全)

    Args:
        qty: 原始数量
        symbol: 标的名称 (BTC/ETH/SOL)
        exchange: 交易所

    Returns:
        截断后的数量

    示例:
        >>> truncate_qty(0.1234567, 'BTC')
        0.123
        >>> truncate_qty(1.23456, 'ETH')
        1.2345
    """
    contract_name = f'{symbol}-USDT-SWAP' if '-USDT-SWAP' not in symbol else symbol
    info = _CACHED_INSTRUMENT_INFO.get(contract_name) or INSTRUMENT_INFO.get(contract_name, {'qty_precision': 4, 'min_qty': 0.01})

    precision = info['qty_precision']
    min_qty = info['min_qty']

    multiplier = 10 ** precision
    truncated = math.floor(qty * multiplier) / multiplier

    if truncated < min_qty:
        logger.warning(f"计算数量 {truncated} 小于最小值 {min_qty}, 使用最小值")
        return min_qty

    return truncated


def coins_to_contracts(coin_qty: float, symbol: str) -> float:
    """
    将币的数量转换为 OKX 合约张数

    OKX 永续合约的张数精度：
    - BTC/ETH: 0.01 张精度 (如 1.23 张)
    - SOL: 0.1 张精度 (如 10.5 张)

    Args:
        coin_qty: 币的数量（如 0.15 个 BTC）
        symbol: 标的名称 (BTC/ETH/SOL)

    Returns:
        合约张数（浮点数，保留交易所精度）

    示例:
        >>> coins_to_contracts(0.15, 'BTC')  # 0.15 BTC = 15 张
        15.0
        >>> coins_to_contracts(0.0001, 'BTC')  # 0.0001 BTC = 0.01 张 (最小)
        0.01
    """
    contract_name = f'{symbol}-USDT-SWAP'
    info = INSTRUMENT_INFO.get(contract_name, {'contract_size': 0.01, 'qty_precision': 2})
    contract_size = info['contract_size']
    qty_precision = info['qty_precision']

    raw_contracts = coin_qty / contract_size

    multiplier = 10 ** qty_precision
    safe_contracts = math.floor(raw_contracts * multiplier) / multiplier

    min_qty = info.get('min_qty', 0.01)
    if safe_contracts < min_qty:
        if safe_contracts > 0:
            logger.warning(f"计算张数 {raw_contracts:.4f} 小于最小值 {min_qty}, 使用最小值")
        return min_qty

    return safe_contracts


def truncate_price(price: float, symbol: str, exchange: str = 'okx') -> float:
    """
    截断价格到交易所允许的精度

    Args:
        price: 原始价格
        symbol: 标的名称

    Returns:
        截断后的价格
    """
    contract_name = f'{symbol}-USDT-SWAP'
    info = INSTRUMENT_INFO.get(contract_name, {'price_precision': 2})

    precision = info['price_precision']
    multiplier = 10 ** precision
    return math.floor(price * multiplier) / multiplier


class OKXTrader(BaseTrader):
    """OKX 交易器（真实 API 版）"""

    name = "okx"

    def __init__(self, api_key: str = '', api_secret: str = '', passphrase: str = '',
                 inst_family: str = 'SWAP', use_demo: bool = True):
        """初始化"""
        self.api_key = api_key
        self.api_secret = api_secret
        self.passphrase = passphrase
        self.inst_family = inst_family
        self.use_demo = use_demo
        self.orders: Dict[str, Order] = {}

        # 连接状态追踪
        self.api_connected = False
        self.last_success_time = 0
        self.consecutive_failures = 0

        # 时间戳偏移量（本地时间 vs OKX 服务器时间，单位秒）
        self._timestamp_offset = 0.0

        # HTTP 代理配置（解决中国大陆访问 OKX API 被墙问题）
        self._setup_proxy()

        # 复用连接（避免 Python 3.12 SSL GIL 崩溃）
        self._session = requests.Session()
        if self.proxies:
            self._session.proxies.update(self.proxies)

        # 断线重连配置
        self.max_retries = 3
        self.retry_delay = 2
        self.failure_threshold = 3

        # 限流配置（OKX API 速率限制）
        # 订单请求：10 次/2 秒 -> 最少间隔 200ms
        # 行情请求：20 次/2 秒 -> 最少间隔 100ms
        self._order_min_interval = 0.3  # 订单请求最少间隔 300ms（留余量）
        self._market_min_interval = 0.15  # 行情请求最少间隔 150ms（留余量）
        self._last_order_request_time = 0
        self._last_market_request_time = 0
        self._rate_limit_wait_count = 0  # 限流等待次数统计

        # 启动时自动获取合约信息（精度、最小下单量等）
        try:
            fetch_instrument_info()
        except Exception as e:
            logger.warning(f'Startup fetch_instrument_info failed (will use defaults): {e}')

        # 验证 API 密钥配置
        if not self._validate_credentials():
            logger.error("API 密钥配置验证失败")

        # 同步服务器时间（解决 50102 Timestamp 错误）
        self._sync_server_time()

        logger.info(f"OKXTrader 初始化完成 {'(模拟模式)' if use_demo else '(实盘模式)'}")

    def _validate_credentials(self) -> bool:
        """
        验证 API 密钥配置

        Returns:
            bool: 配置是否有效
        """
        # 模拟盘不需要验证密钥
        if self.use_demo:
            return True

        # 实盘模式必须配置所有密钥
        required = ['api_key', 'api_secret', 'passphrase']
        missing = [key for key in required if not getattr(self, key)]

        if missing:
            logger.error(f"实盘模式缺少必要配置：{missing}")
            return False

        # 检查密钥格式（OKX API Key 通常 36 字符）
        if len(self.api_key) < 32:
            logger.warning("API Key 格式可能不正确")
            return False

        return True

    def connect(self) -> bool:
        """
        连接交易所

        Returns:
            是否连接成功
        """
        try:
            # 验证密钥
            if not self._validate_credentials():
                return False

            # 同步服务器时间
            self._sync_server_time()

            # 测试连接（获取余额）
            balance = self.get_balance()
            if balance.get('USDT', {}).get('eq', 0) >= 0:
                self.api_connected = True
                logger.info("OKX 连接成功")
                return True
            else:
                logger.error("OKX 连接失败：无法获取余额")
                return False
        except Exception as e:
            logger.error(f"OKX 连接失败：{e}")
            return False

    def _setup_proxy(self):
        """设置 HTTP 代理"""
        self.proxies = _setup_proxy_for_trader()

    def _sync_server_time(self):
        """
        同步 OKX 服务器时间

        解决 50102 "Timestamp request expired" 错误
        原理：获取服务器时间，计算与本地时间的偏移量
        """
        try:
            url = "https://www.okx.com/api/v5/public/time"
            response = requests.get(url, timeout=10, proxies=self.proxies or None)
            data = response.json()

            if data.get('code') == '0' and data.get('data'):
                server_ts = int(data['data'][0]['ts']) / 1000  # 毫秒转秒
                local_ts = time.time()
                self._timestamp_offset = server_ts - local_ts
                logger.info(f"服务器时间同步成功: 偏移 {self._timestamp_offset:.3f}s")
            else:
                logger.warning(f"服务器时间同步失败: {data}")
        except Exception as e:
            logger.warning(f"服务器时间同步异常: {e}（使用本地时间）")

    def _on_request_success(self):
        """请求成功回调"""
        self.api_connected = True
        self.last_success_time = time.time()
        self.consecutive_failures = 0

    def _on_request_failure(self):
        """请求失败回调"""
        self.api_connected = False
        self.consecutive_failures += 1
        logger.warning(f"OKXTrader 连续第 {self.consecutive_failures} 次 API 请求失败")

    def _should_use_reduced_timeout(self) -> bool:
        """
        判断是否使用缩短的超时时间

        当连续失败次数超过阈值时，使用更短的超时以避免长时间阻塞

        Returns:
            bool: 是否使用缩短的超时
        """
        return self.consecutive_failures >= self.failure_threshold

    def _get_timeout(self, is_market_data: bool = False) -> int:
        """
        获取请求超时时间

        Args:
            is_market_data: 是否为行情数据请求

        Returns:
            超时秒数
        """
        if self._should_use_reduced_timeout():
            return 5

        # 市价单和行情数据使用较短超时
        return 5 if is_market_data else 10

    def _rate_limit(self, is_order_request: bool = False):
        """
        限流控制（遵守 OKX API 速率限制）

        OKX 速率限制：
        - 订单请求：10 次/2 秒
        - 行情请求：20 次/2 秒

        Args:
            is_order_request: 是否为订单请求
        """
        now = time.time()

        if is_order_request:
            elapsed = now - self._last_order_request_time
            if elapsed < self._order_min_interval:
                sleep_time = self._order_min_interval - elapsed
                self._rate_limit_wait_count += 1
                logger.debug(f"订单限流：等待 {sleep_time:.3f}s")
                time.sleep(sleep_time)
            self._last_order_request_time = time.time()
        else:
            elapsed = now - self._last_market_request_time
            if elapsed < self._market_min_interval:
                sleep_time = self._market_min_interval - elapsed
                self._rate_limit_wait_count += 1
                logger.debug(f"行情限流：等待 {sleep_time:.3f}s")
                time.sleep(sleep_time)
            self._last_market_request_time = time.time()

    def get_rate_limit_stats(self) -> Dict:
        """
        获取限流统计信息

        Returns:
            限流统计数据
        """
        return {
            'rate_limit_wait_count': self._rate_limit_wait_count,
            'order_min_interval': self._order_min_interval,
            'market_min_interval': self._market_min_interval,
        }

    def _sign(self, method: str, path: str, body: str = ''):
        """
        生成 OKX API 签名

        Args:
            method: HTTP 方法
            path: 请求路径
            body: 请求体

        Returns:
            (timestamp, signature) 元组
        """
        # 使用同步后的服务器时间（本地时间 + 偏移量）
        adjusted_ts = time.time() + self._timestamp_offset
        timestamp = datetime.fromtimestamp(adjusted_ts, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'
        message = timestamp + method + path + body
        sign = hmac.new(
            self.api_secret.encode('utf-8'),
            message.encode('utf-8'),
            hashlib.sha256
        ).digest()
        return timestamp, base64.b64encode(sign).decode('utf-8')

    def place_order(self, symbol: str, direction: str, size: float,
                    price: Optional[float] = None,
                    client_oid: Optional[str] = None,
                    reduce_only: bool = False,
                    pos_side: Optional[str] = None,
                    leverage: float = 1.0,
                    tgt_ccy: Optional[str] = None) -> Order:
        """
        下单（真实 API，支持模拟盘和实盘）

        Args:
            symbol: 标的（如 BTC-USDT-SWAP）
            direction: buy/sell
            size: 数量（张数 或 USDT 名义价值，取决于 tgt_ccy）
            price: 价格（None 为市价单）
            client_oid: 自定义订单 ID
            reduce_only: 是否为减仓单
            pos_side: 持仓方向 ('long' 或 'short')，双向持仓模式下需要，单向模式可省略
            leverage: 杠杆倍数（默认 1 倍杠杆）
            tgt_ccy: 订单币种 ('base_ccy'=按标的币, 'quote_ccy'=按USDT)，None=按张数

        Returns:
            订单结果
        """
        side = 'buy' if direction == 'buy' else 'sell'

        payload = {
            "instId": symbol,
            "tdMode": "cross",
            "side": side,
            "ordType": "limit" if price else "market",
            "sz": str(size),
            "lever": str(int(leverage)),
        }
        if tgt_ccy:
            payload["tgtCcy"] = tgt_ccy
        # posSide 仅在双向持仓模式下需要，单向模式不传
        if pos_side:
            payload["posSide"] = pos_side
        if price:
            payload["px"] = str(price)
        if client_oid:
            payload["clOrdId"] = client_oid
        if reduce_only:
            payload["reduceOnly"] = "true"

        url = "https://www.okx.com/api/v5/trade/order"
        body_str = json.dumps(payload)
        timestamp, sign = self._sign('POST', '/api/v5/trade/order', body_str)

        headers = {
            'OK-ACCESS-KEY': self.api_key,
            'OK-ACCESS-SIGN': sign,
            'OK-ACCESS-TIMESTAMP': timestamp,
            'OK-ACCESS-PASSPHRASE': self.passphrase,
            'Content-Type': 'application/json'
        }

        if self.use_demo:
            headers['x-simulated-trading'] = '1'
            log_prefix = "[OKX 模拟盘]"
        else:
            log_prefix = "[OKX 实盘]"

        log_msg = f"{log_prefix} 下单：{symbol} {direction} {int(size)}张 @ ${price or '市价'} (posSide={pos_side})"
        logger.info(log_msg)

        # 限流控制（订单请求）
        self._rate_limit(is_order_request=True)

        # Bug 修复 #1: 市价单使用更短超时，避免错过最佳价格
        timeout = self._get_timeout(is_market_data=(price is None))

        try:
            response = self._session.post(
                url,
                headers=headers,
                data=body_str,
                timeout=timeout
            )
            data = response.json()

            if data.get('code') == '0':
                order_id = client_oid or data.get('data', [{}])[0].get('ordId', '')

                # Phase 1.5: 确认订单实际成交状态（code='0' 只表示接受，不代表已成交）
                fill_price = 0.0
                fill_size = 0.0
                actual_status = 'live'
                for _attempt in range(3):
                    time.sleep(0.5)
                    status_info = self.get_order_status(symbol, order_id)
                    actual_status = status_info.get('status', 'unknown')
                    if actual_status == 'filled':
                        fill_price = status_info.get('avg_price', 0)
                        fill_size = status_info.get('filled_size', 0)
                        break
                    elif actual_status == 'partially_filled':
                        # C2: 部分成交 — 记录已成交部分，继续等待
                        fill_price = status_info.get('avg_price', 0)
                        fill_size = status_info.get('filled_size', 0)
                        logger.info(f"订单部分成交: {order_id}, 已成交={fill_size}")
                        # 继续轮询，不 break
                    elif actual_status in ('canceled', 'rejected'):
                        logger.error(f"订单被取消/拒绝: {order_id}, status={actual_status}")
                        break

                # Phase 1.6: 滑点检查（市价单 + 有预期价格时）
                if fill_price > 0 and price and price > 0:
                    slippage_pct = abs(fill_price - price) / price
                    if slippage_pct > 0.01:  # 超过 1% 滑点告警
                        logger.warning(f"⚠️ 大滑点: 预期={price:.2f}, 实际={fill_price:.2f}, "
                                       f"偏差={slippage_pct:.2%}")

                # C1: tgtCcy 模式下，未完全成交时 size 是 USDT 不是合约张数
                if tgt_ccy == 'quote_ccy' and actual_status != 'filled':
                    if fill_size > 0:
                        # 部分成交：用已成交张数
                        order_size = float(fill_size)
                    else:
                        # 未成交：标记失败，避免 USDT 金额被当作合约张数
                        logger.error(f"tgtCcy 市价单未成交: {order_id}, status={actual_status}")
                        order_size = 0
                        actual_status = 'failed'
                else:
                    order_size = float(fill_size or size)

                order = Order(
                    symbol=symbol,
                    direction=direction,
                    size=order_size,
                    price=fill_price if fill_price > 0 else price,
                    order_id=order_id,
                    status=actual_status,
                )
                self.orders[order_id] = order

                # 防止内存泄漏：限制本地缓存订单数为 1000
                if len(self.orders) > 1000:
                    oldest_key = next(iter(self.orders))
                    self.orders.pop(oldest_key)

                self._on_request_success()
                logger.info(f"下单成功：订单 ID={order_id}, 状态={actual_status}, "
                            f"成交价={fill_price}, 成交量={fill_size}")
                return order
            else:
                self._on_request_failure()
                logger.error(f"下单失败：{data}")
                raise Exception(f"OKX API 错误：{data.get('msg', 'unknown')}")

        except requests.exceptions.Timeout as e:
            self._on_request_failure()
            logger.error(f"下单超时 ({timeout}s): {e}")
            raise
        except requests.exceptions.ConnectionError as e:
            self._on_request_failure()
            logger.error(f"下单连接错误：{e}")
            raise
        except Exception as e:
            self._on_request_failure()
            logger.error(f"下单失败：{e}")
            raise

    def cancel_order(self, order_id: str) -> bool:
        """
        取消订单（模拟盘本地记录）

        Args:
            order_id: 订单 ID

        Returns:
            是否成功取消
        """
        if order_id in self.orders:
            self.orders[order_id].status = 'cancelled'
            logger.info(f"[模拟撤单] {order_id}")
            return True
        return False

    def cancel_order_real(self, symbol: str, order_id: str) -> bool:
        """
        取消订单（真实 API）

        Args:
            symbol: 标的（如 ETH-USDT-SWAP）
            order_id: OKX 订单 ID

        Returns:
            是否成功取消
        """
        try:
            # 限流控制
            self._rate_limit(is_order_request=True)

            url = "https://www.okx.com/api/v5/trade/cancel-order"
            payload = {
                "instId": symbol,
                "ordId": order_id
            }
            body_str = json.dumps(payload)
            timestamp, sign = self._sign('POST', '/api/v5/trade/cancel-order', body_str)

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }

            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            response = self._session.post(
                url,
                headers=headers,
                data=body_str,
                timeout=self._get_timeout()
            )
            data = response.json()

            if data.get('code') == '0':
                self._on_request_success()
                logger.info(f"[OKX撤单成功] {symbol} {order_id}")
                return True
            else:
                self._on_request_failure()
                logger.warning(f"[OKX撤单失败] {data.get('msg', '')}")
                return False

        except Exception as e:
            self._on_request_failure()
            logger.error(f"[OKX撤单异常] {e}")
            return False

    def get_order_status(self, symbol: str, order_id: str) -> Dict:
        """
        查询订单状态（真实 API）

        Args:
            symbol: 标的（如 ETH-USDT-SWAP）
            order_id: OKX 订单 ID

        Returns:
            订单状态字典 {'status': 'live/filled/canceled', 'filled_size': float}
        """
        try:
            # 限流控制（订单查询，归类为订单请求）
            self._rate_limit(is_order_request=True)

            url = "https://www.okx.com/api/v5/trade/order"
            params = {
                "instId": symbol,
                "ordId": order_id
            }
            query_string = f'?instId={symbol}&ordId={order_id}'
            timestamp, sign = self._sign('GET', '/api/v5/trade/order', query_string)

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }

            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            response = self._session.get(
                url,
                headers=headers,
                params=params,
                timeout=self._get_timeout(),
            )
            data = response.json()

            if data.get('code') == '0':
                self._on_request_success()
                order_data = data.get('data', [{}])[0]
                state = order_data.get('state', 'unknown')  # live=待成交, filled=完全成交, canceled=已撤销
                fill_size = float(order_data.get('fillSz', 0) or 0)
                avg_px = float(order_data.get('avgPx', 0) or 0)
                return {
                    'status': state,
                    'filled_size': fill_size,
                    'avg_price': avg_px,
                    'order_id': order_id
                }
            else:
                self._on_request_failure()
                logger.warning(f"[OKX订单查询失败] {data.get('msg', '')}")
                return {'status': 'unknown', 'filled_size': 0}

        except Exception as e:
            self._on_request_failure()
            logger.error(f"[OKX订单查询异常] {e}")
            return {'status': 'unknown', 'filled_size': 0}

    def get_open_orders(self, symbol: str = None) -> List[Dict]:
        """
        获取未成交订单列表（幽灵挂单检测）

        Args:
            symbol: 可选，指定交易对（如 ETH-USDT-SWAP），不传则获取所有

        Returns:
            未成交订单列表 [{'ordId': 'xxx', 'instId': 'ETH-USDT-SWAP', 'side': 'buy',
                           'sz': '1.0', 'px': '3000', 'state': 'live'}, ...]
        """
        try:
            self._rate_limit(is_order_request=True)

            url = "https://www.okx.com/api/v5/trade/orders-pending"
            params = {"instType": "SWAP"}
            if symbol:
                params["instId"] = symbol

            query_string = '?' + '&'.join([f"{k}={v}" for k, v in params.items()])
            timestamp, sign = self._sign('GET', '/api/v5/trade/orders-pending', query_string)

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }

            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            response = self._session.get(
                url,
                headers=headers,
                params=params,
                timeout=self._get_timeout()
            )
            data = response.json()

            if data.get('code') == '0':
                self._on_request_success()
                orders = data.get('data', [])
                return [
                    {
                        'ordId': o.get('ordId'),
                        'instId': o.get('instId'),
                        'side': o.get('side'),  # buy/sell
                        'sz': float(o.get('sz', 0)),
                        'px': float(o.get('px', 0)),
                        'state': o.get('state'),  # live=待成交
                        'ordType': o.get('ordType'),  # limit/market
                        'posSide': o.get('posSide'),  # long/short/net
                        'cTime': o.get('cTime'),  # 创建时间
                    }
                    for o in orders
                ]
            else:
                logger.error(f"[OKX获取未成交订单失败] {data.get('msg', 'unknown')}")
                return []

        except Exception as e:
            logger.error(f"[OKX获取未成交订单异常] {e}")
            return []

    def place_order_with_monitor(
        self,
        symbol: str,
        direction: str,
        size: float,
        price: float,
        timeout_seconds: int = 30,
        max_retries: int = 3,
        leverage: float = 1.0,
        is_closing: bool = False,
        pos_side: Optional[str] = None
    ) -> Optional[Order]:
        """
        限价单下单 + 超时监控 + 撤单重挂

        Args:
            symbol: 标的（如 ETH-USDT-SWAP）
            direction: buy/sell
            size: 张数
            price: 初始挂单价格
            timeout_seconds: 超时时间（秒）
            max_retries: 最大重试次数
            leverage: 杠杆倍数
            is_closing: 是否为平仓单（True=最后一次转为市价强制平仓）
            pos_side: 持仓方向（'long' 或 'short'），双向持仓模式必须传

        Returns:
            成交的 Order 或 None

        ⚠️ 关键逻辑：
            - 开仓：重试失败后可放弃（踏空无所谓）
            - 平仓：最后一次必须转为市价单（保命优先，不能吝啬手续费）
            - 价格微调：跨越买卖盘口（做多挂高，做空挂低）
        """
        contract_name = symbol
        retry_count = 0
        current_price = price

        while retry_count <= max_retries:
            # 🚨 平仓最后一次重试 → 强制市价单
            if is_closing and retry_count == max_retries:
                logger.warning(f"[紧急平仓] 最后一次重试，转为市价单强制平仓！")
                try:
                    order = self.place_order(
                        symbol=contract_name,
                        direction=direction,
                        size=size,
                        price=None,  # 市价单
                        leverage=leverage,
                        pos_side=pos_side
                    )
                except Exception as e:
                    logger.critical(f"[市价平仓异常] API调用失败: {e}")
                    order = None
                    
                if order:
                    logger.info(f"[市价平仓成功] {contract_name} {direction} {size}张")
                    order.status = 'filled'
                    return order
                else:
                    logger.critical(f"[市价平仓失败] ⚠️ 止损单未能执行，真实仓位仍在亏损！")
                    return None

            # 正常限价单挂单
            logger.info(f"[限价下单] 尝试 {retry_count+1}/{max_retries+1}: {symbol} {direction} {size}张 @ ${current_price}")
            try:
                order = self.place_order(
                    symbol=contract_name,
                    direction=direction,
                    size=size,
                    price=current_price,
                    leverage=leverage,
                    pos_side=pos_side
                )
            except Exception as e:
                logger.error(f"[限价下单异常] API调用失败: {e}")
                order = None

            if not order or not order.order_id:
                logger.error(f"[下单失败] 无法获取订单ID，准备重试")
                retry_count += 1
                time.sleep(2)
                continue

            order_id = order.order_id

            # 监控订单状态
            start_time = time.time()
            while time.time() - start_time < timeout_seconds:
                status_info = self.get_order_status(contract_name, order_id)
                status = status_info.get('status', 'unknown')

                if status == 'filled':
                    logger.info(f"[订单成交] {order_id} 成交 {status_info.get('filled_size')}张 @ ${status_info.get('avg_price')}")
                    order.status = 'filled'
                    order.price = status_info.get('avg_price', current_price)
                    return order

                elif status == 'canceled':
                    logger.warning(f"[订单已撤销] {order_id}")
                    break

                # 每5秒检查一次
                time.sleep(5)

            # 超时未成交，撤单重挂
            logger.warning(f"[订单超时] {order_id} {timeout_seconds}秒未成交，撤单重挂")

            cancel_success = self.cancel_order_real(contract_name, order_id)
            if not cancel_success:
                logger.warning(f"[撤单请求失败] 检查订单状态防止双重下单...")
                time.sleep(2)
                check_status = self.get_order_status(contract_name, order_id).get('status', 'unknown')
                
                if check_status != 'canceled' and check_status != 'filled':
                    logger.error(f"[防双重下单] 撤单失败且订单(ID:{order_id})仍存活，拒绝重挂！")
                    if is_closing:
                        logger.critical("⚠️ 平仓撤单彻底失败，请人工介入处理残留订单！")
                    return None
                    
                if is_closing:
                    logger.critical(f"[撤单最终确认] 订单已不在存活状态，下一轮将转为市价强制平仓！")
                else:
                    logger.error(f"[撤单最终确认] 订单已不在存活状态，等待重新挂单")
                retry_count += 1
                continue

            # 获取新价格重挂
            base_symbol = symbol.split('-')[0] if '-' in symbol else symbol
            new_price = self._get_market_price(base_symbol)

            if new_price <= 0:
                logger.error(f"[获取新价格失败] 无法重挂")
                retry_count += 1
                continue

            # ✅ 价格微调：跨越买卖盘口（主动吃单/砸盘）
            # 做多：挂高价去主动吃单（追涨）
            # 做空：挂低价去主动砸盘（追跌）
            if direction == 'buy':
                current_price = new_price * 1.0005  # 高0.05%，跨越盘口吃单
            else:
                current_price = new_price * 0.9995  # 低0.05%，跨越盘口砸盘

            logger.info(f"[重挂价格] 原价${price} → 市价${new_price:.2f} → 挂单${current_price:.2f} (跨越盘口)")
            retry_count += 1

        # 开仓失败可放弃，平仓失败已在上面的市价单逻辑处理
        if not is_closing:
            logger.warning(f"[开仓放弃] 重试{max_retries}次后仍未成交，等待下次信号")
        return None

    def place_order_by_usdt(self, symbol: str, direction: str, usdt_amount: float,
                             leverage: float = 1.0,
                             price: Optional[float] = None,
                             client_oid: Optional[str] = None,
                             pos_side: Optional[str] = None) -> Order:
        """
        按 USDT 金额下单（使用 OKX tgtCcy 直接传 USDT 名义价值）

        Args:
            symbol: 标的（如 BTC/ETH/SOL）
            direction: buy/sell
            usdt_amount: USDT 金额（保证金）
            leverage: 杠杆倍数（默认 1 倍）
            price: 未使用（保留兼容性）
            client_oid: 自定义订单 ID
            pos_side: 持仓方向 ('long' 或 'short')，双向持仓模式下需要

        Returns:
            订单结果（Order.size 为 OKX 返回的合约张数）
        """
        contract_name = f'{symbol}-USDT-SWAP'
        notional_value = usdt_amount * leverage

        if notional_value <= 0:
            error_msg = f"名义价值为 0 - usdt_amount={usdt_amount}, leverage={leverage}"
            logger.error(error_msg)
            raise ValueError(error_msg)

        logger.info(f"[USDT 下单] {symbol}: ${usdt_amount} × {leverage}x = ${notional_value:.2f} (tgtCcy=quote_ccy)")

        return self.place_order(
            symbol=contract_name, direction=direction,
            size=notional_value, price=None,
            client_oid=client_oid, pos_side=pos_side,
            leverage=leverage, tgt_ccy='quote_ccy'
        )

    def _get_market_price(self, symbol: str) -> float:
        """
        获取市场价格

        Args:
            symbol: 标的名称

        Returns:
            市场价格，失败返回 0.0
        """
        try:
            # 限流控制（行情请求）
            self._rate_limit(is_order_request=False)

            url = f"https://www.okx.com/api/v5/market/ticker?instId={symbol}-USDT-SWAP"
            response = self._session.get(url, timeout=self._get_timeout(is_market_data=True), )
            data = response.json()
            if data.get('code') == '0':
                return float(data['data'][0]['last'])
        except Exception as e:
            logger.debug(f"获取市场价格失败：{e}")
        return 0.0

    _position_mode_cache = None  # 'long_short_mode' 或 'net_mode'

    def get_position_mode(self) -> str:
        """获取持仓模式（缓存结果）
        Returns: 'long_short_mode' (双向) 或 'net_mode' (单向)
        """
        if self._position_mode_cache:
            return self._position_mode_cache
        try:
            url = "https://www.okx.com/api/v5/account/config"
            timestamp, sign = self._sign('GET', '/api/v5/account/config')
            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
            }
            if self.use_demo:
                headers['x-simulated-trading'] = '1'
            resp = self._session.get(url, headers=headers, timeout=10)
            data = resp.json()
            if data.get('code') == '0' and data.get('data'):
                mode = data['data'][0].get('posMode', 'net_mode')
                self._position_mode_cache = mode
                logger.info(f'Position mode: {mode}')
                return mode
        except Exception as e:
            logger.warning(f'get_position_mode failed: {e}')
        self._position_mode_cache = 'net_mode'
        return 'net_mode'

    def set_leverage(self, symbol: str, leverage: int = 1, pos_side: str = None) -> Dict:
        """
        设置合约杠杆倍数

        Args:
            symbol: 合约ID（如 ETH-USDT-SWAP）
            leverage: 杠杆倍数（默认 1）
            pos_side: 持仓方向（'long' 或 'short'），双向持仓模式需要

        Returns:
            {'success': bool, 'lever': int, 'msg': str}

        注意：OKX 账户级杠杆设置，下单时传 lever 参数可能不生效
        必须先调用此 API 设置账户级杠杆
        """
        url = "https://www.okx.com/api/v5/account/set-leverage"

        payload = {
            "instId": symbol,
            "lever": str(leverage),
            "mgnMode": "cross",  # 全仓模式
        }

        # 双向持仓模式需要指定 posSide
        if pos_side:
            payload["posSide"] = pos_side

        body_str = json.dumps(payload)
        timestamp, sign = self._sign('POST', '/api/v5/account/set-leverage', body_str)

        headers = {
            'OK-ACCESS-KEY': self.api_key,
            'OK-ACCESS-SIGN': sign,
            'OK-ACCESS-TIMESTAMP': timestamp,
            'OK-ACCESS-PASSPHRASE': self.passphrase,
            'Content-Type': 'application/json'
        }

        if self.use_demo:
            headers['x-simulated-trading'] = '1'
            log_prefix = "[OKX 模拟盘]"
        else:
            log_prefix = "[OKX 实盘]"

        try:
            self._rate_limit(is_order_request=True)

            response = self._session.post(
                url,
                headers=headers,
                data=body_str,
                timeout=self._get_timeout()
            )
            data = response.json()

            if data.get('code') == '0':
                result = data.get('data', [{}])[0]
                actual_lever = int(result.get('lever', leverage))
                logger.info(f"{log_prefix} 设置杠杆成功: {symbol} = {actual_lever}x")
                self._on_request_success()
                return {'success': True, 'lever': actual_lever, 'msg': ''}
            else:
                error_msg = data.get('msg', data.get('code'))
                logger.error(f"{log_prefix} 设置杠杆失败: {symbol} - {error_msg}")
                return {'success': False, 'lever': 0, 'msg': error_msg}

        except Exception as e:
            logger.error(f"{log_prefix} 设置杠杆异常: {symbol} - {e}")
            return {'success': False, 'lever': 0, 'msg': str(e)}

    def place_trailing_stop(
        self,
        symbol: str,
        size: float,
        side: str,  # 'sell' for long position, 'buy' for short position
        pos_side: str,  # 'long' or 'short'
        callback_ratio: float = 0.02,  # 回撤比例 2%
        active_price: Optional[float] = None,  # 激活价格（可选）
    ) -> Dict:
        """
        设置追踪止损条件单

        Args:
            symbol: 合约ID（如 ETH-USDT-SWAP）
            size: 张数
            side: 平仓方向（多头止损用 'sell'，空头止损用 'buy'）
            pos_side: 持仓方向（'long' 或 'short'）
            callback_ratio: 回撤比例（如 0.02 = 2%）
            active_price: 激活价格（价格超过这个值才开始追踪，可选）

        Returns:
            {'success': bool, 'algo_id': str, 'msg': str}

        OKX 追踪止损逻辑：
            • 价格上涨 → 止损线跟着涨（保持回撤比例）
            • 价格回撤触发止损线 → 自动市价平仓
            • 服务器执行，断网也能止损
        """
        url = "https://www.okx.com/api/v5/trade/order-algo"

        # OKX 移动止损参数（ordType = "move_order_stop")
        payload_base = {
            "instId": symbol,
            "tdMode": "cross",
            "ordType": "move_order_stop",  # 移动止盈止损
            "sz": str(size),
            "side": side,
            "callbackRatio": str(callback_ratio),
            "reduceOnly": "true",  # 只减仓（全仓平仓）
        }

        # 激活价格（可选）
        if active_price:
            payload_base["activePx"] = str(active_price)

        # 自适应：先尝试不传 posSide（单向持仓），失败后再传（双向持仓）
        payloads_to_try = [
            payload_base.copy(),  # 尝试 1：不传 posSide（单向持仓模式）
            {**payload_base, "posSide": pos_side}  # 尝试 2：传 posSide（双向持仓模式）
        ]

        log_prefix = "[OKX 模拟盘]" if self.use_demo else "[OKX 实盘]"
        logger.info(f"{log_prefix} 追踪止损：{symbol} {side} {size}张 回撤{callback_ratio*100}%")

        self._rate_limit(is_order_request=True)

        # 尝试两种模式
        for attempt_idx, payload in enumerate(payloads_to_try):
            mode_name = "单向持仓" if attempt_idx == 0 else "双向持仓"
            body_str = json.dumps(payload)
            timestamp, sign = self._sign('POST', '/api/v5/trade/order-algo', body_str)

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }
            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            try:
                response = self._session.post(
                    url,
                    headers=headers,
                    data=body_str,
                    timeout=self._get_timeout()
                )
                data = response.json()

                if data.get('code') == '0':
                    algo_id = data.get('data', [{}])[0].get('algoId', '')
                    logger.info(f"追踪止损成功 [{mode_name}]: algoId={algo_id}")
                    self._on_request_success()
                    return {'success': True, 'algo_id': algo_id, 'msg': 'OK', 'mode': mode_name}
                else:
                    error_msg = data.get('msg', data.get('code'))
                    logger.debug(f"追踪止损 [{mode_name}] 失败: {error_msg}")
                    if attempt_idx < len(payloads_to_try) - 1:
                        logger.info(f"尝试切换持仓模式...")
                        self._rate_limit(is_order_request=True)
                        continue
                    else:
                        logger.error(f"追踪止损最终失败: {error_msg}")
                        self._on_request_failure()
                        return {'success': False, 'algo_id': '', 'msg': error_msg}

            except requests.exceptions.Timeout:
                logger.warning(f"追踪止损 [{mode_name}] 超时")
                if attempt_idx < len(payloads_to_try) - 1:
                    continue
                else:
                    self._on_request_failure()
                    return {'success': False, 'algo_id': '', 'msg': 'timeout'}
            except Exception as e:
                logger.warning(f"追踪止损 [{mode_name}] 异常: {e}")
                if attempt_idx < len(payloads_to_try) - 1:
                    continue
                else:
                    self._on_request_failure()
                    return {'success': False, 'algo_id': '', 'msg': str(e)}

    def place_stop_loss(
        self,
        symbol: str,
        size: float,
        side: str,  # 'sell' for long position, 'buy' for short position
        pos_side: str,  # 'long' or 'short'
        trigger_price: float,  # 止损触发价
        order_price: Optional[float] = None,  # 止损委托价（可选，默认市价）
    ) -> Dict:
        """
        设置固定止损条件单

        Args:
            symbol: 合约ID（如 ETH-USDT-SWAP）
            size: 张数
            side: 平仓方向（多头止损用 'sell'，空头止损用 'buy'）
            pos_side: 持仓方向（'long' 或 'short'）
            trigger_price: 止损触发价格
            order_price: 止损委托价格（可选，默认市价即 -1）

        Returns:
            {'success': bool, 'algo_id': str, 'msg': str}

        OKX 固定止损逻辑：
            • 价格触达 trigger_price → 自动平仓
            • 服务器执行，断网也能止损
        """
        url = "https://www.okx.com/api/v5/trade/order-algo"

        # OKX 条件止损参数（ordType = "conditional"）
        # 使用 closeFraction="1" + reduceOnly=true 表示 100% 全仓平仓
        payload_base = {
            "instId": symbol,
            "tdMode": "cross",
            "ordType": "oco",  # 单向止盈止损
            "side": side,
            "closeFraction": "1",  # 100% 全仓平仓
            "reduceOnly": "true",  # 只减仓（必须配合 closeFraction）
            "slTriggerPx": str(trigger_price),
            "slTriggerPxType": "last",
            "slOrdPx": "-1",  # 市价止损
        }

        # 自适应：先尝试不传 posSide（单向持仓），失败后再传（双向持仓）
        payloads_to_try = [
            payload_base.copy(),  # 尝试 1：不传 posSide
            {**payload_base, "posSide": pos_side}  # 尝试 2：传 posSide
        ]

        log_prefix = "[OKX 模拟盘]" if self.use_demo else "[OKX 实盘]"
        logger.info(f"{log_prefix} 固定止损：{symbol} {side} {size}张 触发价={trigger_price}")

        self._rate_limit(is_order_request=True)

        for attempt_idx, payload in enumerate(payloads_to_try):
            mode_name = "单向持仓" if attempt_idx == 0 else "双向持仓"
            body_str = json.dumps(payload)
            timestamp, sign = self._sign('POST', '/api/v5/trade/order-algo', body_str)

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }
            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            try:
                response = self._session.post(
                    url,
                    headers=headers,
                    data=body_str,
                    timeout=self._get_timeout()
                )
                data = response.json()

                if data.get('code') == '0':
                    algo_id = data.get('data', [{}])[0].get('algoId', '')
                    logger.info(f"固定止损成功 [{mode_name}]: algoId={algo_id}")
                    self._on_request_success()
                    return {'success': True, 'algo_id': algo_id, 'msg': 'OK', 'mode': mode_name}
                else:
                    error_msg = data.get('msg', '') or data.get('code', 'unknown')
                    logger.warning(f"固定止损 [{mode_name}] 失败: code={data.get('code')}, msg={error_msg}, "
                                   f"http_status={response.status_code}")
                    if attempt_idx < len(payloads_to_try) - 1:
                        logger.info(f"尝试切换持仓模式...")
                        self._rate_limit(is_order_request=True)
                        continue
                    else:
                        logger.error(f"固定止损最终失败: {error_msg}")
                        self._on_request_failure()
                        return {'success': False, 'algo_id': '', 'msg': error_msg}

            except requests.exceptions.Timeout:
                logger.warning(f"固定止损 [{mode_name}] 超时")
                if attempt_idx < len(payloads_to_try) - 1:
                    continue
                else:
                    self._on_request_failure()
                    return {'success': False, 'algo_id': '', 'msg': 'timeout'}
            except Exception as e:
                logger.warning(f"固定止损 [{mode_name}] 异常: {e}")
                if attempt_idx < len(payloads_to_try) - 1:
                    continue
                else:
                    self._on_request_failure()
                    return {'success': False, 'algo_id': '', 'msg': str(e)}

    def place_take_profit(
        self,
        symbol: str,
        size: float,
        side: str,  # 'sell' for long position, 'buy' for short position
        pos_side: str,  # 'long' or 'short'
        trigger_price: float,
    ) -> Dict:
        """设置止盈条件单（结构同 place_stop_loss，用 tpTriggerPx）"""
        url = "https://www.okx.com/api/v5/trade/order-algo"

        # OKX 条件止盈参数（ordType = "conditional"）
        # 使用 closeFraction="1" + reduceOnly=true 表示 100% 全仓平仓
        payload_base = {
            "instId": symbol,
            "tdMode": "cross",
            "ordType": "oco",
            "side": side,
            "closeFraction": "1",
            "reduceOnly": "true",
            "tpTriggerPx": str(trigger_price),
            "tpTriggerPxType": "last",
            "tpOrdPx": "-1",  # 市价止盈
        }

        # 自适应：先尝试不传 posSide（单向持仓），失败后再传（双向持仓）
        payloads_to_try = [
            payload_base.copy(),  # 尝试 1：不传 posSide
            {**payload_base, "posSide": pos_side}  # 尝试 2：传 posSide
        ]

        log_prefix = "[OKX 模拟盘]" if self.use_demo else "[OKX 实盘]"
        logger.info(f"{log_prefix} 止盈：{symbol} {side} 触发价={trigger_price}")

        self._rate_limit(is_order_request=True)

        for attempt_idx, payload in enumerate(payloads_to_try):
            mode_name = "单向持仓" if attempt_idx == 0 else "双向持仓"
            body_str = json.dumps(payload)
            timestamp, sign = self._sign('POST', '/api/v5/trade/order-algo', body_str)

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }
            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            try:
                response = self._session.post(
                    url,
                    headers=headers,
                    data=body_str,
                    timeout=self._get_timeout()
                )
                data = response.json()

                if data.get('code') == '0':
                    algo_id = data.get('data', [{}])[0].get('algoId', '')
                    logger.info(f"止盈成功 [{mode_name}]: algoId={algo_id}")
                    self._on_request_success()
                    return {'success': True, 'algo_id': algo_id, 'msg': 'OK', 'mode': mode_name}
                else:
                    error_msg = data.get('msg', '') or data.get('code', 'unknown')
                    logger.warning(f"止盈 [{mode_name}] 失败: code={data.get('code')}, msg={error_msg}, "
                                   f"http_status={response.status_code}, payload_keys={list(payload.keys())}")
                    if attempt_idx < len(payloads_to_try) - 1:
                        logger.info(f"尝试切换持仓模式...")
                        self._rate_limit(is_order_request=True)
                        continue
                    else:
                        logger.error(f"止盈最终失败: {error_msg}")
                        self._on_request_failure()
                        return {'success': False, 'algo_id': '', 'msg': error_msg}

            except requests.exceptions.Timeout:
                logger.warning(f"止盈 [{mode_name}] 超时")
                if attempt_idx < len(payloads_to_try) - 1:
                    continue
                else:
                    self._on_request_failure()
                    return {'success': False, 'algo_id': '', 'msg': 'timeout'}
            except Exception as e:
                logger.warning(f"止盈 [{mode_name}] 异常: {e}")
                if attempt_idx < len(payloads_to_try) - 1:
                    continue
                else:
                    self._on_request_failure()
                    return {'success': False, 'algo_id': '', 'msg': str(e)}

    def place_sl_tp_combined(
        self,
        symbol: str,
        size: float,
        side: str,  # 'sell' for long position, 'buy' for short position
        pos_side: str,  # 'long' or 'short'
        stop_price: float,
        take_profit_price: float,
    ) -> Dict:
        """设置止损+止盈组合条件单（OKX 要求每个仓位只能有 1 个 TP/SL 单）

        OKX error 51088: "You can only place 1 TP/SL order to close an entire position"
        所以必须用一个 conditional order 同时包含 slTriggerPx 和 tpTriggerPx。
        """
        url = "https://www.okx.com/api/v5/trade/order-algo"

        payload_base = {
            "instId": symbol,
            "tdMode": "cross",
            "ordType": "oco",
            "side": side,
            "closeFraction": "1",  # 100% 全仓平仓（不能和 sz 同时传）
            "reduceOnly": "true",
            "slTriggerPx": str(stop_price),
            "slTriggerPxType": "last",
            "slOrdPx": "-1",  # 市价止损
            "tpTriggerPx": str(take_profit_price),
            "tpTriggerPxType": "last",
            "tpOrdPx": "-1",  # 市价止盈
        }

        payloads_to_try = [
            payload_base.copy(),
            {**payload_base, "posSide": pos_side}
        ]

        log_prefix = "[OKX 模拟盘]" if self.use_demo else "[OKX 实盘]"
        logger.info(f"{log_prefix} 止盈止损组合：{symbol} {side} SL={stop_price} TP={take_profit_price}")

        self._rate_limit(is_order_request=True)

        for attempt_idx, payload in enumerate(payloads_to_try):
            mode_name = "单向持仓" if attempt_idx == 0 else "双向持仓"
            body_str = json.dumps(payload)
            timestamp, sign = self._sign('POST', '/api/v5/trade/order-algo', body_str)

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }
            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            try:
                response = self._session.post(
                    url, headers=headers, data=body_str, timeout=self._get_timeout()
                )
                data = response.json()

                if data.get('code') == '0':
                    algo_id = data.get('data', [{}])[0].get('algoId', '')
                    logger.info(f"止盈止损组合成功 [{mode_name}]: algoId={algo_id}")
                    self._on_request_success()
                    return {'success': True, 'algo_id': algo_id, 'msg': 'OK', 'mode': mode_name}
                else:
                    s_code = data.get('data', [{}])[0].get('sCode', '') if data.get('data') else ''
                    s_msg = data.get('data', [{}])[0].get('sMsg', '') if data.get('data') else ''
                    error_msg = s_msg or data.get('msg', '') or data.get('code', 'unknown')
                    logger.warning(f"止盈止损组合 [{mode_name}] 失败: code={data.get('code')}, "
                                   f"sCode={s_code}, sMsg={s_msg}")
                    if attempt_idx < len(payloads_to_try) - 1:
                        logger.info(f"尝试切换持仓模式...")
                        self._rate_limit(is_order_request=True)
                        continue
                    else:
                        logger.error(f"止盈止损组合最终失败: {error_msg}")
                        self._on_request_failure()
                        return {'success': False, 'algo_id': '', 'msg': error_msg}

            except requests.exceptions.Timeout:
                logger.warning(f"止盈止损组合 [{mode_name}] 超时")
                if attempt_idx < len(payloads_to_try) - 1:
                    continue
                else:
                    self._on_request_failure()
                    return {'success': False, 'algo_id': '', 'msg': 'timeout'}
            except Exception as e:
                logger.warning(f"止盈止损组合 [{mode_name}] 异常: {e}")
                if attempt_idx < len(payloads_to_try) - 1:
                    continue
                else:
                    self._on_request_failure()
                    return {'success': False, 'algo_id': '', 'msg': str(e)}

    def close_position(self, symbol: str, side: str, size: float, pos_side: str = '') -> Dict:
        """
        市价平仓（reduce_only，自适应持仓模式）

        Args:
            symbol: 合约ID（如 BTC-USDT-SWAP）
            side: 平仓方向（多头平仓='sell'，空头平仓='buy'）
            size: 张数
            pos_side: 持仓方向（'long'/'short'，可选）

        Returns:
            {'success': bool, 'order_id': str, 'msg': str}
        """
        # 自适应：先尝试不传 posSide（单向持仓），失败后再传（双向持仓）
        try:
            result = self.place_order(
                symbol=symbol, direction=side, size=size,
                price=None, reduce_only=True, pos_side=None,
            )
            if result.order_id:
                return {'success': True, 'order_id': result.order_id, 'msg': 'OK'}
        except Exception as e:
            logger.warning(f"Close without posSide failed: {e}, trying with posSide...")

        if pos_side:
            try:
                result = self.place_order(
                    symbol=symbol, direction=side, size=size,
                    price=None, reduce_only=True, pos_side=pos_side,
                )
                if result.order_id:
                    return {'success': True, 'order_id': result.order_id, 'msg': 'OK'}
            except Exception as e:
                logger.error(f"Close with posSide failed: {e}")

        return {'success': False, 'order_id': '', 'msg': 'close failed'}

    def get_pending_algo_orders(self, symbol: str) -> list:
        """
        获取待执行的算法订单列表

        Args:
            symbol: 合约ID

        Returns:
            算法订单列表
        """
        url = "https://www.okx.com/api/v5/trade/orders-algo-pending"

        # OKX GET 签名需要包含查询字符串
        query_path = f'/api/v5/trade/orders-algo-pending?instType=SWAP&instId={symbol}&ordType=oco'
        timestamp, sign = self._sign('GET', query_path, '')

        headers = {
            'OK-ACCESS-KEY': self.api_key,
            'OK-ACCESS-SIGN': sign,
            'OK-ACCESS-TIMESTAMP': timestamp,
            'OK-ACCESS-PASSPHRASE': self.passphrase,
            'Content-Type': 'application/json'
        }

        if self.use_demo:
            headers['x-simulated-trading'] = '1'

        try:
            response = self._session.get(
                url,
                headers=headers,
                params={"instType": "SWAP", "instId": symbol, "ordType": "oco"},
                timeout=self._get_timeout()
            )
            data = response.json()

            if data.get('code') == '0':
                orders = data.get('data', [])
                logger.info(f"获取待执行算法订单: {symbol} {len(orders)}个")
                self._on_request_success()
                return orders
            else:
                error_msg = data.get('msg', data.get('code'))
                logger.error(f"获取算法订单失败: {error_msg}")
                self._on_request_failure()
                return []

        except Exception as e:
            logger.error(f"获取算法订单异常: {e}")
            self._on_request_failure()
            return []

    def cancel_algo_order(self, symbol: str, algo_id: str) -> bool:
        """
        取消条件单

        Args:
            symbol: 合约ID
            algo_id: 条件单ID

        Returns:
            是否成功
        """
        url = "https://www.okx.com/api/v5/trade/cancel-algos"

        payload = [{
            "instId": symbol,
            "algoId": algo_id,
        }]

        body_str = json.dumps(payload)
        timestamp, sign = self._sign('POST', '/api/v5/trade/cancel-algos', body_str)

        headers = {
            'OK-ACCESS-KEY': self.api_key,
            'OK-ACCESS-SIGN': sign,
            'OK-ACCESS-TIMESTAMP': timestamp,
            'OK-ACCESS-PASSPHRASE': self.passphrase,
            'Content-Type': 'application/json'
        }

        if self.use_demo:
            headers['x-simulated-trading'] = '1'

        logger.info(f"取消条件单：{symbol} algoId={algo_id}")

        try:
            response = self._session.post(
                url,
                headers=headers,
                data=body_str,
                timeout=self._get_timeout()
            )
            data = response.json()

            if data.get('code') == '0':
                logger.info(f"条件单取消成功")
                return True
            else:
                logger.error(f"条件单取消失败：{data.get('msg')}")
                return False

        except Exception as e:
            logger.error(f"取消条件单异常：{e}")
            return False

    def get_position(self, symbol: str) -> Dict:
        """
        获取持仓

        Args:
            symbol: 标的名称

        Returns:
            持仓数据字典
        """
        try:
            positions = self.get_all_positions()
            for pos in positions:
                if pos.get('symbol') == symbol or pos.get('inst_id', '').startswith(symbol):
                    return pos
            return {'symbol': symbol, 'size': 0, 'avg_price': 0, 'side': 'none', 'pos': 0}
        except Exception as e:
            logger.debug(f"获取持仓失败：{e}")
            return {'symbol': symbol, 'size': 0, 'avg_price': 0, 'side': 'none', 'pos': 0}

    def get_all_positions(self) -> list:
        """
        获取所有持仓

        Returns:
            持仓列表
        """
        try:
            # 限流控制（账户请求，归类为订单请求）
            self._rate_limit(is_order_request=True)

            url = "https://www.okx.com/api/v5/account/positions"
            params = {'instType': 'SWAP'}

            # 签名需要包含完整的 query 字符串
            query_string = '?instType=SWAP'
            timestamp, sign = self._sign('GET', '/api/v5/account/positions', query_string)
            logger.debug(f"签名消息：{timestamp}GET/api/v5/account/positions{query_string}")

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }

            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            response = self._session.get(
                url,
                headers=headers,
                params=params,
                timeout=self._get_timeout(),
            )
            data = response.json()

            if data.get('code') == '0':
                self._on_request_success()
                positions = []
                for pos in data.get('data', []):
                    pos_value = float(pos.get('pos', 0))
                    if pos_value != 0:
                        # OKX API 字段名是 camelCase: instId, avgPx, upl, liqPx, etc.
                        inst_id = pos.get('instId', '')  # 如 'SOL-USDT-SWAP'
                        base_symbol = inst_id.split('-')[0]  # 'SOL'

                        # 双向持仓模式：用 posSide 字段判断方向
                        # 单向持仓模式：pos 为正=long，为负=short
                        pos_side = pos.get('posSide', '')
                        if pos_side:
                            side = pos_side  # 'long' 或 'short'
                        else:
                            side = 'long' if pos_value > 0 else 'short'

                        positions.append({
                            'symbol': base_symbol,
                            'inst_id': inst_id,
                            'side': side,
                            'size': abs(pos_value),
                            'avg_price': float(pos.get('avgPx', 0) or 0),
                            'unrealized_pnl': float(pos.get('upl', 0) or 0),
                            'leverage': int(pos.get('lever', 1) or 1),
                            'margin': float(pos.get('margin', 0) or 0),
                            'liq_price': float(pos.get('liqPx', 0) or 0),
                        })
                logger.info(f"获取持仓成功：{len(positions)} 个")
                return positions
            else:
                self._on_request_failure()
                logger.warning(f"OKX API 返回错误：{data}")
                return []

        except requests.exceptions.Timeout as e:
            logger.debug(f"获取持仓超时：{e}")
            self._on_request_failure()
            return []
        except requests.exceptions.ConnectionError as e:
            logger.debug(f"获取持仓连接错误：{e}")
            self._on_request_failure()
            return []
        except Exception as e:
            logger.debug(f"获取持仓失败：{e}")
            self._on_request_failure()
            return []

    def get_balance(self) -> Dict:
        """
        获取余额

        Returns:
            USDT 余额字典
        """
        try:
            url = "https://www.okx.com/api/v5/account/balance"
            params = {}

            timestamp, sign = self._sign('GET', '/api/v5/account/balance', '')

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }

            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            response = self._session.get(
                url,
                headers=headers,
                params=params,
                timeout=self._get_timeout()
            )
            data = response.json()

            if data.get('code') == '0':
                self._on_request_success()
                details = data.get('data', [{}])[0].get('details', [])

                usdt_data = {'eq': 0, 'avail_eq': 0, 'frozen': 0}
                for d in details:
                    if d.get('ccy') == 'USDT':
                        eq = float(d.get('eq', 0))
                        avail_eq = d.get('avail_eq')
                        if avail_eq is None:
                            avail_eq = d.get('cashBal', 0)

                        usdt_data = {
                            'eq': eq,
                            'avail_eq': float(avail_eq) if avail_eq is not None else 0,
                            'frozen': float(d.get('frozenBal', 0)),
                        }
                        break
                return {'USDT': usdt_data}
            else:
                self._on_request_failure()
                return {'USDT': {'eq': 0, 'avail_eq': 0, 'frozen': 0}}

        except requests.exceptions.Timeout as e:
            logger.debug(f"获取余额超时：{e}")
            self._on_request_failure()
            return {'USDT': {'eq': 0, 'avail_eq': 0, 'frozen': 0}}
        except requests.exceptions.ConnectionError as e:
            logger.debug(f"获取余额连接错误：{e}")
            self._on_request_failure()
            return {'USDT': {'eq': 0, 'avail_eq': 0, 'frozen': 0}}
        except Exception as e:
            logger.debug(f"获取余额失败：{e}")
            self._on_request_failure()
            return {'USDT': {'eq': 0, 'avail_eq': 0, 'frozen': 0}}

    def get_fills(self, limit: int = 100) -> List[Dict]:
        """
        获取历史成交记录

        Args:
            limit: 返回数量限制（默认 100）

        Returns:
            成交记录列表
        """
        try:
            # 限流控制
            self._rate_limit(is_order_request=True)

            url = "https://www.okx.com/api/v5/trade/fills"
            params = {'instType': 'SWAP', 'limit': str(limit)}

            query_string = '?instType=SWAP&limit=' + str(limit)
            timestamp, sign = self._sign('GET', '/api/v5/trade/fills', query_string)

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }

            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            response = self._session.get(
                url,
                headers=headers,
                params=params,
                timeout=self._get_timeout()
            )
            data = response.json()

            if data.get('code') == '0':
                self._on_request_success()
                return data.get('data', [])
            else:
                logger.debug(f"获取成交记录失败：{data.get('msg', '')}")
                self._on_request_failure()
                return []

        except Exception as e:
            logger.debug(f"获取成交记录失败：{e}")
            self._on_request_failure()
            return []

    def get_last_fill_price(self, inst_id: str) -> float:
        """
        获取指定合约最近一笔成交的实际价格

        Args:
            inst_id: 合约标识（如 BTC-USDT-SWAP）

        Returns:
            最近成交价，失败返回 0
        """
        try:
            self._rate_limit(is_order_request=True)

            url = "https://www.okx.com/api/v5/trade/fills"
            params = {'instType': 'SWAP', 'instId': inst_id, 'limit': '1'}

            query_string = f'?instType=SWAP&instId={inst_id}&limit=1'
            timestamp, sign = self._sign('GET', '/api/v5/trade/fills', query_string)

            headers = {
                'OK-ACCESS-KEY': self.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.passphrase,
                'Content-Type': 'application/json'
            }

            if self.use_demo:
                headers['x-simulated-trading'] = '1'

            response = self._session.get(
                url,
                headers=headers,
                params=params,
                timeout=self._get_timeout()
            )
            data = response.json()

            if data.get('code') == '0':
                self._on_request_success()
                fills = data.get('data', [])
                if fills:
                    return float(fills[0].get('fillPx', 0) or 0)
            else:
                self._on_request_failure()
                logger.debug(f"获取成交价失败：{data.get('msg', '')}")

        except Exception as e:
            self._on_request_failure()
            logger.debug(f"获取成交价失败：{e}")

        return 0.0

    def get_funding_rate(self, symbol: str) -> float:
        """获取资金费率（模拟）"""
        return 0.0001

    # ══════════════════════════════════════════════════
    #   参考 DCA 添加的方法
    # ══════════════════════════════════════════════════

    def place_limit_maker(self, inst_id: str, side: str, usdt_amount: float,
                          price: float, tick_sz: float = 0.01, lot_sz: float = 0.001,
                          target_size: float = None) -> tuple:
        """
        限价 maker 单 (post_only) — 参考 DCA

        Args:
            inst_id: 合约ID (如 BTC-USDT-SWAP)
            side: 方向 ('buy' / 'sell')
            usdt_amount: USDT 金额
            price: 当前价格
            tick_sz: 价格精度
            lot_sz: 数量精度
            target_size: 指定合约张数（可选）

        Returns:
            (result_dict, limit_price, fill_size)
        """
        import math

        # 限价: 买入时挂在当前价下方，卖出时挂在上方
        offset = tick_sz * 3
        decimals = max(int(-math.log10(tick_sz)), 0)
        if side == 'buy':
            limit_price = round(price - offset, decimals)
        else:
            limit_price = round(price + offset, decimals)

        if target_size is not None:
            size = target_size
        else:
            # 合约张数 = USDT / 限价
            size = usdt_amount / limit_price
            lot_decimals = max(int(-math.log10(lot_sz)), 0)
            size = max(round(size, lot_decimals), lot_sz)

        # 确定 pos_side
        pos_side = 'long' if side == 'buy' else 'short'

        try:
            order = self.place_order(
                symbol=inst_id,
                direction=side,
                size=size,
                price=limit_price,
                pos_side=pos_side,
            )
            if order and order.order_id:
                return {'code': '0', 'data': [{'ordId': order.order_id}]}, limit_price, size
            else:
                return {'code': '1', 'msg': '下单失败'}, limit_price, size
        except Exception as e:
            return {'code': '1', 'msg': str(e)}, limit_price, size

    def wait_for_fill(self, inst_id: str, order_id: str, timeout: int = 300) -> dict:
        """
        轮询等成交 — 参考 DCA

        Args:
            inst_id: 合约ID
            order_id: 订单ID
            timeout: 超时秒数（默认 300 秒 = 5 分钟）

        Returns:
            订单状态字典，超时返回 None
        """
        for i in range(timeout // 30 + 1):
            if i > 0:
                time.sleep(30)

            status_info = self.get_order_status(inst_id, order_id)
            status = status_info.get('status', 'unknown')

            if status == 'filled':
                logger.info(f"订单 {order_id} 已成交")
                return status_info
            if status == 'partially_filled':
                logger.info(f"订单 {order_id} 部分成交: {status_info.get('filled_size', 0)}")
                # 继续等待
            if status in ('canceled', 'rejected'):
                logger.warning(f"订单 {order_id} 已取消/拒绝: {status}")
                return status_info

        logger.warning(f"订单 {order_id} 等待超时")
        return None

    def cancel_order_safe(self, inst_id: str, order_id: str) -> bool:
        """
        安全撤单 — 参考 DCA

        Args:
            inst_id: 合约ID
            order_id: 订单ID

        Returns:
            是否成功撤单
        """
        try:
            result = self.cancel_order_real(inst_id, order_id)
            if result:
                logger.info(f"订单 {order_id} 已撤单")
                return True
            else:
                logger.warning(f"订单 {order_id} 撤单失败")
                return False
        except Exception as e:
            logger.warning(f"撤单异常 (可能已成交): {e}")
            return False

    def close(self):
        """关闭连接"""
        pass
