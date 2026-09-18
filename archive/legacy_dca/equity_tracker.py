"""
资金曲线记录器 — 后台线程

每 15 分钟记录一次持仓市值，用于 Dashboard 展示
"""

import json
import time
import threading
import logging
from datetime import datetime, timezone
from pathlib import Path

from config import EQUITY_LOG_FILE, EQUITY_LOG_INTERVAL, EQUITY_LOG_MAX_POINTS, STATE_DIR

logger = logging.getLogger('dca.equity')


class EquityTracker:
    """资金曲线后台记录器"""

    def __init__(self, engine):
        self.engine = engine
        self.log_file = Path(EQUITY_LOG_FILE)
        self._stop_event = threading.Event()
        self._thread = None
        self._data = self._load()

    def _load(self) -> list:
        """加载历史数据"""
        if self.log_file.exists():
            try:
                with open(self.log_file, 'r') as f:
                    return json.load(f)
            except Exception:
                return []
        return []

    def _save(self):
        """保存数据 (原子写入)"""
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.log_file.with_suffix('.tmp')
        with open(tmp, 'w') as f:
            json.dump(self._data[-EQUITY_LOG_MAX_POINTS:], f)
        tmp.replace(self.log_file)

    def _record(self):
        """记录一次"""
        paused_flag = STATE_DIR / 'paused'
        if paused_flag.exists():
            logger.debug("系统暂停中，跳过记录")
            return
        try:
            summary = self.engine.get_summary()

            total_value = 0
            asset_data = {}
            for asset, s in summary.items():
                total_value += s['market_value']
                asset_data[asset] = {
                    'price': s['current_price'],
                    'size': s['total_size'],
                    'value': s['market_value'],
                    'pnl': s['pnl_usdt'],
                }

            entry = {
                'time': datetime.now(timezone.utc).isoformat(),
                'equity': total_value,
                'assets': asset_data,
            }
            self._data.append(entry)
            self._save()

            logger.debug(f"资金曲线记录: equity=${total_value:.2f}")
        except Exception as e:
            logger.error(f"资金曲线记录失败: {e}")

    def _run(self):
        """后台线程主循环"""
        while not self._stop_event.is_set():
            self._record()
            self._stop_event.wait(EQUITY_LOG_INTERVAL)

    def start(self):
        """启动后台线程"""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name='equity-tracker')
        self._thread.start()
        logger.info("资金曲线记录器已启动")

    def stop(self):
        """停止后台线程"""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("资金曲线记录器已停止")

    def get_data(self, limit: int = 2000) -> list:
        """获取历史数据"""
        return self._data[-limit:]

    def record_now(self):
        """立即记录一次"""
        self._record()
