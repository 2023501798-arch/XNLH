"""
币安交易接口

API 文档: https://binance-docs.github.io/apidocs/futures/en/
"""

import os
import time
import hmac
import hashlib
import logging
import requests
from typing import Dict, List, Optional
from urllib.parse import urlencode

from .base_trader import BaseTrader, Order, OrderResult

logger = logging.getLogger('quant.binance')


class BinanceTrader(BaseTrader):
    """币安合约交易器"""

    name = "binance"

    # 币安合约 API
    BASE_URL = 'https://fapi.binance.com'
    TESTNET_URL = 'https://testnet.binancefuture.com'

    def __init__(self, api_key: str = '', api_secret: str = '',
                 testnet: bool = True, proxy: str = None):
        """
        初始化

        Args:
            api_key: API Key
            api_secret: API Secret
            testnet: 是否使用测试网
            proxy: HTTP 代理
        """
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        self.base_url = self.TESTNET_URL if testnet else self.BASE_URL

        # 连接状态
        self.api_connected = False
        self.consecutive_failures = 0

        # HTTP 会话
        self._session = requests.Session()
        if proxy:
            self._session.proxies = {'http': proxy, 'https': proxy}

        # 限流
        self._last_request_time = 0
        self._min_interval = 0.1  # 100ms

        logger.info(f"BinanceTrader 初始化 ({'测试网' if testnet else '实盘'})")

    def _sign(self, params: Dict) -> str:
        """生成签名"""
        query_string = urlencode(params)
        signature = hmac.new(
            self.api_secret.encode('utf-8'),
            query_string.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        return signature

    def _request(self, method: str, path: str, params: Dict = None,
                 signed: bool = False) -> Dict:
        """
        发送请求

        Args:
            method: HTTP 方法
            path: 路径
            params: 参数
            signed: 是否需要签名

        Returns:
            响应数据
        """
        # 限流
        now = time.time()
        elapsed = now - self._last_request_time
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)

        url = self.base_url + path
        headers = {'X-MBX-APIKEY': self.api_key}

        if params is None:
            params = {}

        if signed:
            params['timestamp'] = int(time.time() * 1000)
            params['signature'] = self._sign(params)

        try:
            if method == 'GET':
                response = self._session.get(url, params=params, headers=headers, timeout=10)
            elif method == 'POST':
                response = self._session.post(url, params=params, headers=headers, timeout=10)
            elif method == 'DELETE':
                response = self._session.delete(url, params=params, headers=headers, timeout=10)
            else:
                raise ValueError(f"Unsupported method: {method}")

            self._last_request_time = time.time()
            data = response.json()

            if response.status_code == 200:
                self.consecutive_failures = 0
                return {'code': 0, 'data': data}
            else:
                self.consecutive_failures += 1
                return {'code': data.get('code', -1), 'msg': data.get('msg', 'Unknown error')}

        except Exception as e:
            self.consecutive_failures += 1
            logger.error(f"Request failed: {e}")
            return {'code': -1, 'msg': str(e)}

    def connect(self) -> bool:
        """连接交易所"""
        try:
            result = self._request('GET', '/fapi/v2/account', signed=True)
            if result.get('code') == 0:
                self.api_connected = True
                logger.info("Binance 连接成功")
                return True
            else:
                logger.error(f"Binance 连接失败: {result.get('msg')}")
                return False
        except Exception as e:
            logger.error(f"Binance 连接失败: {e}")
            return False

    def get_balance(self) -> Dict:
        """获取余额"""
        result = self._request('GET', '/fapi/v2/balance', signed=True)
        if result.get('code') == 0:
            usdt_balance = None
            for item in result['data']:
                if item['asset'] == 'USDT':
                    usdt_balance = {
                        'eq': float(item.get('balance', 0)),
                        'avail_eq': float(item.get('availableBalance', 0)),
                        'frozen': float(item.get('crossUnPnl', 0)),
                    }
                    break
            return {'USDT': usdt_balance or {'eq': 0, 'avail_eq': 0, 'frozen': 0}}
        return {'USDT': {'eq': 0, 'avail_eq': 0, 'frozen': 0}}

    def get_position(self, symbol: str) -> Dict:
        """获取持仓"""
        positions = self.get_all_positions()
        for pos in positions:
            if pos.get('symbol') == symbol or pos.get('inst_id', '').startswith(symbol):
                return pos
        return {'symbol': symbol, 'size': 0, 'avg_price': 0, 'side': 'none'}

    def get_all_positions(self) -> List[Dict]:
        """获取所有持仓"""
        result = self._request('GET', '/fapi/v2/positionRisk', signed=True)
        if result.get('code') == 0:
            positions = []
            for pos in result['data']:
                size = float(pos.get('positionAmt', 0))
                if size != 0:
                    positions.append({
                        'symbol': pos.get('symbol', '').replace('USDT', ''),
                        'inst_id': pos.get('symbol', ''),
                        'side': 'long' if size > 0 else 'short',
                        'size': abs(size),
                        'avg_price': float(pos.get('entryPrice', 0)),
                        'unrealized_pnl': float(pos.get('unRealizedProfit', 0)),
                        'leverage': int(pos.get('leverage', 1)),
                        'margin': float(pos.get('initialMargin', 0)),
                        'liq_price': float(pos.get('liquidationPrice', 0)),
                    })
            return positions
        return []

    def place_order(self, symbol: str, direction: str, size: float,
                    price: Optional[float] = None,
                    pos_side: Optional[str] = None) -> Order:
        """
        下单

        Args:
            symbol: 合约ID（如 BTCUSDT）
            direction: buy/sell
            size: 数量
            price: 价格（None 为市价单）
            pos_side: 持仓方向（long/short）

        Returns:
            Order
        """
        # 转换 symbol 格式
        binance_symbol = symbol.replace('-', '').replace('SWAP', '')

        params = {
            'symbol': binance_symbol,
            'side': direction.upper(),
            'type': 'LIMIT' if price else 'MARKET',
            'quantity': str(size),
        }

        if price:
            params['price'] = str(price)
            params['timeInForce'] = 'GTC'

        # 双向持仓模式
        if pos_side:
            params['positionSide'] = pos_side.upper()

        result = self._request('POST', '/fapi/v1/order', params, signed=True)

        if result.get('code') == 0:
            data = result['data']
            return Order(
                symbol=symbol,
                direction=direction,
                size=size,
                price=price,
                order_id=str(data.get('orderId', '')),
                status='live',
            )
        else:
            logger.error(f"下单失败: {result.get('msg')}")
            return Order(symbol=symbol, direction=direction, size=size, price=price,
                        order_id='', status='failed')

    def cancel_order(self, symbol: str, order_id: str) -> bool:
        """撤单"""
        binance_symbol = symbol.replace('-', '').replace('SWAP', '')
        params = {
            'symbol': binance_symbol,
            'orderId': int(order_id),
        }
        result = self._request('DELETE', '/fapi/v1/order', params, signed=True)
        return result.get('code') == 0

    def set_leverage(self, symbol: str, leverage: int,
                     pos_side: Optional[str] = None) -> Dict:
        """设置杠杆"""
        binance_symbol = symbol.replace('-', '').replace('SWAP', '')
        params = {
            'symbol': binance_symbol,
            'leverage': leverage,
        }
        result = self._request('POST', '/fapi/v1/leverage', params, signed=True)
        if result.get('code') == 0:
            return {'success': True, 'lever': leverage, 'msg': ''}
        return {'success': False, 'lever': 0, 'msg': result.get('msg', '')}

    def place_stop_loss(self, symbol: str, size: float, side: str,
                        pos_side: str, trigger_price: float) -> Dict:
        """设置固定止损"""
        binance_symbol = symbol.replace('-', '').replace('SWAP', '')
        params = {
            'symbol': binance_symbol,
            'side': side.upper(),
            'type': 'STOP_MARKET',
            'stopPrice': str(trigger_price),
            'closePosition': 'true',
            'positionSide': pos_side.upper(),
        }
        result = self._request('POST', '/fapi/v1/order', params, signed=True)
        if result.get('code') == 0:
            return {'success': True, 'algo_id': str(result['data'].get('orderId', '')), 'msg': 'OK'}
        return {'success': False, 'algo_id': '', 'msg': result.get('msg', '')}

    def place_trailing_stop(self, symbol: str, size: float, side: str,
                            pos_side: str, callback_ratio: float,
                            active_price: Optional[float] = None) -> Dict:
        """设置移动止损"""
        binance_symbol = symbol.replace('-', '').replace('SWAP', '')
        params = {
            'symbol': binance_symbol,
            'side': side.upper(),
            'type': 'TRAILING_STOP_MARKET',
            'callbackRate': str(callback_ratio * 100),  # 币安用百分比
            'closePosition': 'true',
            'positionSide': pos_side.upper(),
        }
        if active_price:
            params['activationPrice'] = str(active_price)

        result = self._request('POST', '/fapi/v1/order', params, signed=True)
        if result.get('code') == 0:
            return {'success': True, 'algo_id': str(result['data'].get('orderId', '')), 'msg': 'OK'}
        return {'success': False, 'algo_id': '', 'msg': result.get('msg', '')}

    def get_position_mode(self) -> str:
        """获取持仓模式"""
        result = self._request('GET', '/fapi/v1/positionSide/dual', signed=True)
        if result.get('code') == 0:
            dual = result['data'].get('dualSidePosition', False)
            return 'long_short_mode' if dual else 'net_mode'
        return 'net_mode'

    def close_position(self, symbol: str, side: str, size: float,
                       pos_side: Optional[str] = None) -> Dict:
        """平仓"""
        order = self.place_order(
            symbol=symbol,
            direction=side,
            size=size,
            price=None,
            pos_side=pos_side,
        )
        if order.order_id:
            return {'success': True, 'order_id': order.order_id, 'msg': 'OK'}
        return {'success': False, 'order_id': '', 'msg': '下单失败'}

    def get_open_orders(self, symbol: str = None) -> List[Dict]:
        """获取未成交订单"""
        params = {}
        if symbol:
            binance_symbol = symbol.replace('-', '').replace('SWAP', '')
            params['symbol'] = binance_symbol

        result = self._request('GET', '/fapi/v1/openOrders', params, signed=True)
        if result.get('code') == 0:
            return result['data']
        return []

    def cancel_algo_order(self, symbol: str, algo_id: str) -> bool:
        """取消条件单"""
        binance_symbol = symbol.replace('-', '').replace('SWAP', '')
        params = {
            'symbol': binance_symbol,
            'orderId': int(algo_id),
        }
        result = self._request('DELETE', '/fapi/v1/order', params, signed=True)
        return result.get('code') == 0

    def close(self):
        """关闭连接"""
        self._session.close()
