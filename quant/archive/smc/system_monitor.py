"""
系统监控模块

功能:
1. 价格异常波动告警
2. 系统心跳检测
3. API 连接监控
4. 数据缺失检测
5. 数据延迟告警
"""

import time
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional

logger = logging.getLogger('quant.monitor')


class SystemMonitor:
    """系统监控器"""

    def __init__(self, trader=None, db=None, notifier=None):
        self.trader = trader
        self.db = db
        self.notifier = notifier

        # 心跳记录
        self._last_heartbeat = 0
        self._heartbeat_interval = 300  # 5分钟

        # 价格监控
        self._price_history = []
        self._price_window = 300  # 5分钟窗口
        self._price_threshold = 0.05  # 5%波动阈值

        # API 连接监控
        self._api_failures = 0
        self._api_failure_threshold = 3

        # 数据监控
        self._last_data_update = 0
        self._data_stale_threshold = 7200  # 2小时

    def check_price_volatility(self, current_price: float) -> Optional[Dict]:
        """
        检查价格异常波动

        Args:
            current_price: 当前价格

        Returns:
            波动信息或 None
        """
        now = time.time()
        self._price_history.append({'price': current_price, 'time': now})

        # 清理过期数据
        self._price_history = [p for p in self._price_history if now - p['time'] < self._price_window]

        if len(self._price_history) < 2:
            return None

        # 计算波动
        prices = [p['price'] for p in self._price_history]
        min_price = min(prices)
        max_price = max(prices)
        volatility = (max_price - min_price) / min_price

        if volatility > self._price_threshold:
            return {
                'volatility': volatility,
                'min_price': min_price,
                'max_price': max_price,
                'change_pct': (current_price - prices[0]) / prices[0] * 100,
            }

        return None

    def check_api_connection(self) -> bool:
        """
        检查 API 连接状态

        Returns:
            是否连接正常
        """
        if not self.trader:
            return False

        try:
            # 尝试获取余额
            balance = self.trader.get_balance()
            if balance.get('USDT', {}).get('eq', 0) >= 0:
                self._api_failures = 0
                return True
            else:
                self._api_failures += 1
                return False
        except Exception as e:
            self._api_failures += 1
            logger.warning(f'API 连接失败 ({self._api_failures}/{self._api_failure_threshold}): {e}')
            return False

    def check_data_freshness(self) -> Optional[Dict]:
        """
        检查数据新鲜度

        Returns:
            数据状态或 None
        """
        try:
            # 检查数据库中最新数据时间
            with self.db._get_conn() as conn:
                result = conn.execute(
                    "SELECT MAX(ts) FROM klines WHERE inst_id = 'BTC-USDT-SWAP' AND bar = '4H'"
                ).fetchone()

            if result and result[0]:
                latest_ts = result[0]
                if isinstance(latest_ts, str):
                    latest_ts = datetime.fromisoformat(latest_ts)

                now = datetime.now()
                age_hours = (now - latest_ts).total_seconds() / 3600

                if age_hours > 2:
                    return {
                        'latest': latest_ts.isoformat(),
                        'age_hours': age_hours,
                        'stale': True,
                    }
                else:
                    return {
                        'latest': latest_ts.isoformat(),
                        'age_hours': age_hours,
                        'stale': False,
                    }
        except Exception as e:
            logger.warning(f'数据新鲜度检查失败: {e}')

        return None

    def send_heartbeat(self):
        """发送心跳"""
        now = time.time()
        if now - self._last_heartbeat >= self._heartbeat_interval:
            self._last_heartbeat = now
            logger.info(f'心跳: {datetime.now().strftime("%H:%M:%S")}')

    def run_checks(self, current_price: float = 0) -> Dict:
        """
        运行所有检查

        Args:
            current_price: 当前价格

        Returns:
            检查结果
        """
        results = {
            'timestamp': datetime.now().isoformat(),
            'price_volatility': None,
            'api_connected': False,
            'data_freshness': None,
            'alerts': [],
        }

        # 1. 价格波动检查
        if current_price > 0:
            volatility = self.check_price_volatility(current_price)
            if volatility:
                results['price_volatility'] = volatility
                results['alerts'].append({
                    'type': 'price_volatility',
                    'message': f'价格波动 {volatility["volatility"]:.1%}，'
                               f'范围 ${volatility["min_price"]:.0f} - ${volatility["max_price"]:.0f}',
                })

        # 2. API 连接检查
        api_ok = self.check_api_connection()
        results['api_connected'] = api_ok
        if not api_ok and self._api_failures >= self._api_failure_threshold:
            results['alerts'].append({
                'type': 'api_failure',
                'message': f'API 连接失败 {self._api_failures} 次',
            })

        # 3. 数据新鲜度检查
        data_status = self.check_data_freshness()
        results['data_freshness'] = data_status
        if data_status and data_status.get('stale'):
            results['alerts'].append({
                'type': 'data_stale',
                'message': f'数据延迟 {data_status["age_hours"]:.1f} 小时',
            })

        # 4. 心跳
        self.send_heartbeat()

        return results


# 全局单例
_monitor = None


def get_monitor(trader=None, db=None, notifier=None) -> SystemMonitor:
    """获取监控器单例"""
    global _monitor
    if _monitor is None:
        if trader is None or db is None:
            raise ValueError("首次调用需要提供 trader 和 db 参数")
        _monitor = SystemMonitor(trader, db, notifier)
    return _monitor
