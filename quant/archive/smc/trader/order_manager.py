"""
订单管理器

功能:
1. 下单重试
2. 成交确认
3. 余额检查
4. 止损回滚
"""

import time
import logging
from typing import Dict, Optional
from .base_trader import BaseTrader, OrderResult

logger = logging.getLogger('quant.order_manager')


class OrderManager:
    """订单管理器"""

    def __init__(self, trader: BaseTrader, max_retries: int = 3, retry_delay: float = 2.0):
        self.trader = trader
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    def check_balance(self, required_usdt: float) -> bool:
        """
        检查余额是否足够

        Args:
            required_usdt: 需要的 USDT 金额

        Returns:
            是否足够
        """
        try:
            balance = self.trader.get_balance()
            equity = balance.get('USDT', {}).get('eq', 0)
            frozen = balance.get('USDT', {}).get('frozen', 0)
            available = equity - frozen
            if available < required_usdt:
                logger.error(f'余额不足: 需要 ${required_usdt:.2f}, 可用 ${available:.2f} (权益${equity:.2f} - 冻结${frozen:.2f})')
                return False
            return True
        except Exception as e:
            logger.error(f'检查余额失败: {e}')
            return False

    def _cancel_existing_algo_orders(self, symbol: str):
        """
        取消已有的 TP/SL 和移动止损单

        Args:
            symbol: 合约ID
        """
        try:
            # 取消 conditional 单（TP/SL）
            algo_orders = self.trader.get_pending_algo_orders(symbol)
            for order in algo_orders:
                algo_id = order.get('algoId')
                if algo_id:
                    self.trader.cancel_algo_order(symbol, algo_id)
                    logger.info(f'取消旧 TP/SL 单: {algo_id}')

            # 取消移动止损单
            import requests
            url = 'https://www.okx.com/api/v5/trade/orders-algo-pending'
            params = {'instType': 'SWAP', 'instId': symbol, 'ordType': 'move_order_stop'}
            timestamp, sign = self.trader._sign('GET', '/api/v5/trade/orders-algo-pending',
                                                 f'?instType=SWAP&instId={symbol}&ordType=move_order_stop')
            headers = {
                'OK-ACCESS-KEY': self.trader.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.trader.passphrase,
            }
            response = self.trader._session.get(url, params=params, headers=headers, timeout=10)
            data = response.json()

            for order in data.get('data', []):
                algo_id = order.get('algoId')
                if algo_id:
                    # 取消移动止损单
                    cancel_url = 'https://www.okx.com/api/v5/trade/cancel-algos'
                    cancel_body = [{'instId': symbol, 'algoId': algo_id}]
                    cancel_timestamp, cancel_sign = self.trader._sign('POST', '/api/v5/trade/cancel-algos',
                                                                       str(cancel_body).replace("'", '"'))
                    cancel_headers = {
                        'OK-ACCESS-KEY': self.trader.api_key,
                        'OK-ACCESS-SIGN': cancel_sign,
                        'OK-ACCESS-TIMESTAMP': cancel_timestamp,
                        'OK-ACCESS-PASSPHRASE': self.trader.passphrase,
                        'Content-Type': 'application/json'
                    }
                    cancel_response = self.trader._session.post(cancel_url, headers=cancel_headers,
                                                                 json=cancel_body, timeout=10)
                    if cancel_response.json().get('code') == '0':
                        logger.info(f'取消旧移动止损单: {algo_id}')

        except Exception as e:
            logger.warning(f'取消旧算法订单失败: {e}')

    def _has_existing_tp_sl(self, symbol: str) -> bool:
        """
        检查是否已有 TP/SL 单

        Args:
            symbol: 合约ID

        Returns:
            是否已有 TP/SL
        """
        try:
            # 直接调用 API 获取持仓详情
            import requests
            url = 'https://www.okx.com/api/v5/account/positions'
            params = {'instType': 'SWAP', 'instId': symbol}
            timestamp, sign = self.trader._sign('GET', '/api/v5/account/positions', f'?instType=SWAP&instId={symbol}')
            headers = {
                'OK-ACCESS-KEY': self.trader.api_key,
                'OK-ACCESS-SIGN': sign,
                'OK-ACCESS-TIMESTAMP': timestamp,
                'OK-ACCESS-PASSPHRASE': self.trader.passphrase,
            }
            response = self.trader._session.get(url, params=params, headers=headers, timeout=10)
            data = response.json()

            for pos in data.get('data', []):
                algo = pos.get('closeOrderAlgo', [])
                if algo:
                    return True
            return False
        except Exception as e:
            logger.warning(f'检查 TP/SL 失败: {e}')
            return False

    def open_with_retry(self, symbol: str, side: str, size: float,
                        pos_side: str = None, price: float = None) -> OrderResult:
        """
        带重试的开仓（限价单）

        Args:
            symbol: 合约ID
            side: 方向
            size: 数量
            pos_side: 持仓方向
            price: 限价（可选，不传则用市价单）

        Returns:
            OrderResult
        """
        for attempt in range(self.max_retries):
            try:
                if price:
                    # 限价单（挂在信号价附近）
                    result = self.trader.place_order(
                        symbol=symbol,
                        direction=side,
                        size=size,
                        price=price,
                        pos_side=pos_side,
                    )
                else:
                    # 市价单（备用）
                    result = self.trader.place_order(
                        symbol=symbol,
                        direction=side,
                        size=size,
                        price=None,
                        pos_side=pos_side,
                    )

                if result and result.order_id:
                    # 确认成交
                    if self._confirm_fill(symbol, result.order_id):
                        logger.info(f'开仓成功: {result.order_id}')
                        return OrderResult(
                            success=True,
                            order_id=result.order_id,
                            price=result.price,
                            size=result.size,
                            error='',
                        )
                    else:
                        logger.warning(f'开仓未成交: {result.order_id}')
                        return OrderResult(
                            success=False,
                            order_id=result.order_id,
                            price=0,
                            size=0,
                            error='未成交',
                        )
                else:
                    logger.warning(f'开仓失败 (尝试 {attempt+1}/{self.max_retries})')

            except Exception as e:
                logger.error(f'开仓异常 (尝试 {attempt+1}/{self.max_retries}): {e}')

            if attempt < self.max_retries - 1:
                time.sleep(self.retry_delay)

        return OrderResult(
            success=False,
            order_id='',
            price=0,
            size=0,
            error=f'开仓失败 (重试 {self.max_retries} 次)',
        )

    def close_with_retry(self, symbol: str, side: str, size: float,
                         pos_side: str = None) -> OrderResult:
        """
        带重试的平仓

        Args:
            symbol: 合约ID
            side: 方向
            size: 数量
            pos_side: 持仓方向

        Returns:
            OrderResult
        """
        for attempt in range(self.max_retries):
            try:
                result = self.trader.close_position(
                    symbol=symbol,
                    side=side,
                    size=size,
                    pos_side=pos_side,
                )

                if result and result.get('success'):
                    logger.info(f'平仓成功: {result.get("order_id")}')
                    return OrderResult(
                        success=True,
                        order_id=result.get('order_id', ''),
                        price=0,
                        size=size,
                        error='',
                    )
                else:
                    logger.warning(f'平仓失败 (尝试 {attempt+1}/{self.max_retries})')

            except Exception as e:
                logger.error(f'平仓异常 (尝试 {attempt+1}/{self.max_retries}): {e}')

            if attempt < self.max_retries - 1:
                time.sleep(self.retry_delay)

        return OrderResult(
            success=False,
            order_id='',
            price=0,
            size=0,
            error=f'平仓失败 (重试 {self.max_retries} 次)',
        )

    def set_stop_loss_with_retry(self, symbol: str, size: float, side: str,
                                  pos_side: str, trigger_price: float) -> Dict:
        """
        带重试的止损设置

        Args:
            symbol: 合约ID
            size: 数量
            side: 平仓方向
            pos_side: 持仓方向
            trigger_price: 触发价格

        Returns:
            {'success': bool, 'algo_id': str, 'msg': str}
        """
        for attempt in range(self.max_retries):
            try:
                result = self.trader.place_stop_loss(
                    symbol=symbol,
                    size=size,
                    side=side,
                    pos_side=pos_side,
                    trigger_price=trigger_price,
                )

                if result and result.get('success'):
                    logger.info(f'止损设置成功: {trigger_price:.2f}')
                    return result
                else:
                    logger.warning(f'止损设置失败 (尝试 {attempt+1}/{self.max_retries}): {result.get("msg")}')

            except Exception as e:
                logger.error(f'止损设置异常 (尝试 {attempt+1}/{self.max_retries}): {e}')

            if attempt < self.max_retries - 1:
                time.sleep(self.retry_delay)

        return {'success': False, 'algo_id': '', 'msg': f'止损设置失败 (重试 {self.max_retries} 次)'}

    def set_trailing_stop_with_retry(self, symbol: str, size: float, side: str,
                                      pos_side: str, callback_ratio: float,
                                      active_price: float = None) -> Dict:
        """
        带重试的移动止损设置

        Args:
            symbol: 合约ID
            size: 数量
            side: 平仓方向
            pos_side: 持仓方向
            callback_ratio: 回撤比例
            active_price: 激活价格

        Returns:
            {'success': bool, 'algo_id': str, 'msg': str}
        """
        for attempt in range(self.max_retries):
            try:
                result = self.trader.place_trailing_stop(
                    symbol=symbol,
                    size=size,
                    side=side,
                    pos_side=pos_side,
                    callback_ratio=callback_ratio,
                    active_price=active_price,
                )

                if result and result.get('success'):
                    logger.info(f'移动止损设置成功: 回撤{callback_ratio*100}%')
                    return result
                else:
                    logger.warning(f'移动止损设置失败 (尝试 {attempt+1}/{self.max_retries}): {result.get("msg")}')

            except Exception as e:
                logger.error(f'移动止损设置异常 (尝试 {attempt+1}/{self.max_retries}): {e}')

            if attempt < self.max_retries - 1:
                time.sleep(self.retry_delay)

        return {'success': False, 'algo_id': '', 'msg': f'移动止损设置失败 (重试 {self.max_retries} 次)'}

    def set_sl_tp_combined_with_retry(self, symbol: str, size: float, side: str,
                                       pos_side: str, stop_price: float,
                                       take_profit_price: float) -> Dict:
        """
        带重试的组合止损止盈设置

        Args:
            symbol: 合约ID
            size: 数量
            side: 平仓方向
            pos_side: 持仓方向
            stop_price: 止损价
            take_profit_price: 止盈价

        Returns:
            {'success': bool, 'algo_id': str, 'msg': str}
        """
        for attempt in range(self.max_retries):
            try:
                result = self.trader.place_sl_tp_combined(
                    symbol=symbol,
                    size=size,
                    side=side,
                    pos_side=pos_side,
                    stop_price=stop_price,
                    take_profit_price=take_profit_price,
                )

                if result and result.get('success'):
                    logger.info(f'组合止损止盈设置成功: SL={stop_price:.2f}, TP={take_profit_price:.2f}')
                    return result
                else:
                    logger.warning(f'组合止损止盈设置失败 (尝试 {attempt+1}/{self.max_retries}): {result.get("msg")}')

            except Exception as e:
                logger.error(f'组合止损止盈设置异常 (尝试 {attempt+1}/{self.max_retries}): {e}')

            if attempt < self.max_retries - 1:
                time.sleep(self.retry_delay)

        return {'success': False, 'algo_id': '', 'msg': f'组合止损止盈设置失败 (重试 {self.max_retries} 次)'}

    def set_take_profit_with_retry(self, symbol: str, size: float, side: str,
                                      pos_side: str, trigger_price: float) -> Dict:
        """
        带重试的止盈设置

        Args:
            symbol: 合约ID
            size: 数量
            side: 平仓方向
            pos_side: 持仓方向
            trigger_price: 触发价格

        Returns:
            {'success': bool, 'algo_id': str, 'msg': str}
        """
        for attempt in range(self.max_retries):
            try:
                result = self.trader.place_take_profit(
                    symbol=symbol,
                    size=size,
                    side=side,
                    pos_side=pos_side,
                    trigger_price=trigger_price,
                )

                if result and result.get('success'):
                    logger.info(f'止盈设置成功: {trigger_price:.2f}')
                    return result
                else:
                    logger.warning(f'止盈设置失败 (尝试 {attempt+1}/{self.max_retries}): {result.get("msg")}')

            except Exception as e:
                logger.error(f'止盈设置异常 (尝试 {attempt+1}/{self.max_retries}): {e}')

            if attempt < self.max_retries - 1:
                time.sleep(self.retry_delay)

        return {'success': False, 'algo_id': '', 'msg': f'止盈设置失败 (重试 {self.max_retries} 次)'}

    def _confirm_fill(self, symbol: str, order_id: str, timeout: int = 10) -> bool:
        """
        确认订单成交

        Args:
            symbol: 合约ID
            order_id: 订单ID
            timeout: 超时秒数

        Returns:
            是否成交
        """
        start_time = time.time()
        while time.time() - start_time < timeout:
            try:
                status = self.trader.get_order_status(symbol, order_id)
                if status.get('status') == 'filled':
                    return True
                elif status.get('status') in ('canceled', 'rejected'):
                    return False
            except Exception:
                pass
            time.sleep(1)

        logger.warning(f'订单确认超时: {order_id}')
        return False

    def execute_trade(self, symbol: str, direction: int, size: float,
                      stop_loss: float, trailing_stop: float,
                      trail_trigger: float, pos_mode: str,
                      take_profit_pct: float = 0.04, entry_price: float = 0) -> Dict:
        """
        执行完整交易流程

        Args:
            symbol: 合约ID
            direction: 方向 (1=做多, -1=做空)
            size: 数量
            stop_loss: 止损价
            trailing_stop: 移动止损比例
            trail_trigger: 移动止损触发比例
            pos_mode: 持仓模式
            take_profit_pct: 止盈比例 (默认 4%)
            entry_price: 入场价 (用于计算止盈价)

        Returns:
            {'success': bool, 'order_id': str, 'error': str}
        """
        is_hedge_mode = pos_mode == 'long_short_mode'
        side = 'buy' if direction == 1 else 'sell'
        pos_side = ('long' if direction == 1 else 'short') if is_hedge_mode else None

        # 1. 开仓（限价单，挂在信号价附近）
        logger.info(f'开仓: {symbol} {side} {size}张 @ ${entry_price:.2f}')
        result = self.open_with_retry(
            symbol=symbol,
            side=side,
            size=size,
            pos_side=pos_side,
            price=entry_price,
        )

        if not result.success:
            return {'success': False, 'order_id': '', 'error': result.error}

        # 等待仓位注册完成
        time.sleep(2)

        # 2. 检查是否已有 TP/SL 单
        if self._has_existing_tp_sl(symbol):
            logger.info('已有 TP/SL 单，跳过设置')
            return {
                'success': True,
                'order_id': result.order_id,
                'error': '',
                'stop_loss_ok': True,
                'take_profit_ok': True,
                'trailing_stop_ok': False,
            }

        # 3. 设置止损和止盈
        sl_tp_side = 'sell' if direction == 1 else 'buy'
        tp_price = entry_price * (1 + take_profit_pct) if direction == 1 else entry_price * (1 - take_profit_pct)

        # 先尝试组合止损止盈
        sl_tp_result = self.set_sl_tp_combined_with_retry(
            symbol=symbol,
            size=size,
            side=sl_tp_side,
            pos_side=pos_side,
            stop_price=stop_loss,
            take_profit_price=tp_price,
        )

        if not sl_tp_result['success']:
            logger.warning(f'组合止损止盈设置失败，尝试分开设置')

            # 分开设置止损
            sl_result = self.set_stop_loss_with_retry(
                symbol=symbol,
                size=size,
                side=sl_tp_side,
                pos_side=pos_side,
                trigger_price=stop_loss,
            )

            # 分开设置止盈
            tp_result = self.set_take_profit_with_retry(
                symbol=symbol,
                size=size,
                side=sl_tp_side,
                pos_side=pos_side,
                trigger_price=tp_price,
            )

            sl_msg = sl_result.get('msg', '')
            tp_msg = tp_result.get('msg', '')
            sl_tp_result = {
                'success': sl_result['success'] or tp_result['success'],
                'msg': f'SL: {sl_msg}, TP: {tp_msg}'
            }

        # 3. 设置移动止损（作为额外保护）
        trail_side = 'sell' if direction == 1 else 'buy'
        active_price = entry_price * (1 + trail_trigger) if direction == 1 else entry_price * (1 - trail_trigger)
        trail_result = self.set_trailing_stop_with_retry(
            symbol=symbol,
            size=size,
            side=trail_side,
            pos_side=pos_side,
            callback_ratio=trailing_stop,
            active_price=active_price,
        )

        if not trail_result['success']:
            logger.warning(f'移动止损设置失败: {trail_result["msg"]}')

        return {
            'success': True,
            'order_id': result.order_id,
            'error': '',
            'stop_loss_ok': sl_tp_result['success'],
            'take_profit_ok': sl_tp_result['success'],
            'trailing_stop_ok': trail_result['success'],
        }
