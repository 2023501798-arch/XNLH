"""
DCA 通知模块 — Telegram

功能:
  - 买入通知
  - 每日摘要
  - 系统启停
  - 错误告警
"""

import os
import time
import hashlib
import logging
import requests
from datetime import datetime, timezone
from enum import Enum

logger = logging.getLogger('dca.notifier')


class AlertLevel(Enum):
    INFO = 'info'
    WARNING = 'warning'
    CRITICAL = 'critical'
    PROFIT = 'profit'
    LOSS = 'loss'


LEVEL_EMOJI = {
    AlertLevel.INFO: 'ℹ️',
    AlertLevel.WARNING: '⚠️',
    AlertLevel.CRITICAL: '🚨',
    AlertLevel.PROFIT: '💰',
    AlertLevel.LOSS: '📉',
}


class Notifier:
    """Telegram 通知器"""

    def __init__(self, bot_token: str = None, chat_id: str = None, proxy: str = None):
        self.bot_token = bot_token or os.getenv('TELEGRAM_BOT_TOKEN', '')
        self.chat_id = chat_id or os.getenv('TELEGRAM_CHAT_ID', '')
        self.proxy = proxy or os.getenv('HTTP_PROXY')

        self._session = requests.Session()
        if self.proxy:
            self._session.proxies = {'http': self.proxy, 'https': self.proxy}

        self._last_send = 0
        self._dedup_cache = {}
        self._dedup_window = 300  # 5 分钟去重

        self.enabled = bool(self.bot_token and self.chat_id)
        if not self.enabled:
            logger.warning("Telegram 未配置 (缺少 TELEGRAM_BOT_TOKEN 或 TELEGRAM_CHAT_ID)")

    def _is_duplicate(self, text: str) -> bool:
        """检查是否重复消息"""
        now = time.time()
        h = hashlib.md5(text.encode()).hexdigest()

        # 清理过期缓存
        expired = [k for k, v in self._dedup_cache.items() if now - v > self._dedup_window]
        for k in expired:
            del self._dedup_cache[k]

        if h in self._dedup_cache:
            return True
        self._dedup_cache[h] = now
        return False

    def _send_telegram(self, text: str) -> bool:
        """发送 Telegram 消息"""
        if not self.enabled:
            return False

        # 限速
        elapsed = time.time() - self._last_send
        if elapsed < 1:
            time.sleep(1 - elapsed)

        url = f'https://api.telegram.org/bot{self.bot_token}/sendMessage'
        try:
            resp = self._session.post(url, json={
                'chat_id': self.chat_id,
                'text': text,
                'parse_mode': 'HTML',
            }, timeout=10)
            self._last_send = time.time()

            if resp.status_code == 200:
                return True
            else:
                logger.error(f"Telegram 发送失败: {resp.status_code} {resp.text[:200]}")
                return False
        except Exception as e:
            # P2 修复 (2026-08-22): requests 异常文本可能携带含 bot token 的完整 URL,
            # 该日志会经 /api/logs 对外暴露。只记异常类型, 不记原始消息。
            logger.error(f"Telegram 发送异常: {type(e).__name__}")
            return False

    def send(self, level: AlertLevel, title: str, details: str = '') -> bool:
        """发送通知"""
        emoji = LEVEL_EMOJI.get(level, '📢')
        text = f"{emoji} <b>{title}</b>"
        if details:
            text += f"\n{details}"

        if self._is_duplicate(text):
            logger.debug(f"跳过重复消息: {title}")
            return False

        success = self._send_telegram(text)
        if success:
            logger.info(f"通知已发送: {title}")
        return success

    # ── DCA 专用通知方法 ──────────────────────────

    def notify_buy(self, asset: str, price: float, size: float,
                   cost_rmb: float, buy_count: int, reason: str):
        """买入通知"""
        details = (
            f"标的: {asset}\n"
            f"价格: ${price:.2f}\n"
            f"数量: {size:.4f}\n"
            f"成本: {cost_rmb:.0f} RMB\n"
            f"第{buy_count}次买入\n"
            f"触发: {reason}"
        )
        self.send(AlertLevel.INFO, f"{asset} DCA 买入", details)

    def notify_buy_failed(self, asset: str, error: str):
        """买入失败通知"""
        self.send(AlertLevel.CRITICAL, f"{asset} 买入失败", f"错误: {error}")

    def notify_daily_summary(self, summary: dict):
        """每日摘要"""
        lines = []
        total_cost = 0
        total_value = 0

        for asset, s in summary.items():
            ann = s.get('annualized_pct', 0)
            days = s.get('days_held', 0)
            lines.append(
                f"<b>{asset}</b>: ${s['current_price']:.2f}\n"
                f"  持仓: {s['total_size']:.4f} | 均价: ${s['avg_price']:.2f}\n"
                f"  盈亏: ${s['pnl_usdt']:.2f} ({s['pnl_pct']:+.1%})\n"
                f"  年化: {ann:+.1%} | 持仓 {days} 天 | 第{s['buy_count']}次买入"
            )
            total_cost += s['total_cost_usdt']
            total_value += s['market_value']

        total_pnl = total_value - total_cost
        total_pnl_pct = total_pnl / total_cost if total_cost > 0 else 0

        lines.append(f"\n总成本: ${total_cost:.2f} USDT")
        lines.append(f"总盈亏: ${total_pnl:.2f} ({total_pnl_pct:+.1%})")

        self.send(AlertLevel.INFO, "DCA 每日摘要", '\n'.join(lines))

    def notify_system_start(self):
        """系统启动通知"""
        from config import ASSETS
        self.send(AlertLevel.INFO, "DCA 系统启动",
                  f"监控: {', '.join(ASSETS.keys())}\n时间: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")

    def notify_system_stop(self):
        """系统停止通知"""
        self.send(AlertLevel.WARNING, "DCA 系统停止",
                  f"时间: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")

    def notify_error(self, error: str):
        """错误通知"""
        # P2 修复 (2026-08-22 回炉): parse_mode=HTML 下异常文本含 < > 会 400 解析失败,
        # 最关键的 CRITICAL 通道恰在出错时失联 — 动态文本必须转义。
        import html as _html
        self.send(AlertLevel.CRITICAL, "DCA 系统错误", f"<pre>{_html.escape(error[:500])}</pre>")


# 全局单例
_notifier = None

def get_notifier() -> Notifier:
    """获取通知器单例"""
    global _notifier
    if _notifier is None:
        _notifier = Notifier()
    return _notifier
