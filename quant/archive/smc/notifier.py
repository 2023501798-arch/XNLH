"""
SMC 量化系统通知模块 — Telegram

功能:
  - 开仓/平仓通知
  - 止损/止盈通知
  - 每日汇报
  - 系统启停
  - 错误告警
  - 风控警告
"""

import os
import time
import hashlib
import logging
import requests
from datetime import datetime
from enum import Enum

logger = logging.getLogger('quant.notifier')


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
        # 尝试从父目录加载 .env
        try:
            from dotenv import load_dotenv
            from pathlib import Path
            env_path = Path(__file__).parent.parent / '.env'
            if env_path.exists():
                load_dotenv(env_path)
        except ImportError:
            pass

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
            logger.error(f"Telegram 发送异常: {e}")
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

    # ── SMC 专用通知方法 ──────────────────────────

    def notify_open_position(self, symbol: str, side: str, size: float,
                             price: float, leverage: int, stop_loss: float, take_profit: float):
        """开仓通知"""
        emoji = '🟢' if side == 'long' else '🔴'
        direction = '做多' if side == 'long' else '做空'
        details = (
            f"标的: {symbol}\n"
            f"方向: {emoji} {direction}\n"
            f"价格: ${price:.2f}\n"
            f"张数: {size:.2f}\n"
            f"杠杆: {leverage}x\n"
            f"止损: ${stop_loss:.2f}\n"
            f"止盈: ${take_profit:.2f}"
        )
        self.send(AlertLevel.INFO, f"{symbol} 开仓", details)

    def notify_close_position(self, symbol: str, side: str, size: float,
                              entry_price: float, exit_price: float, pnl: float, pnl_pct: float):
        """平仓通知"""
        if pnl >= 0:
            level = AlertLevel.PROFIT
            emoji = '💰'
        else:
            level = AlertLevel.LOSS
            emoji = '📉'

        direction = '多' if side == 'long' else '空'
        details = (
            f"标的: {symbol}\n"
            f"方向: {direction}\n"
            f"张数: {size:.2f}\n"
            f"入场: ${entry_price:.2f}\n"
            f"出场: ${exit_price:.2f}\n"
            f"盈亏: {emoji} ${pnl:.2f} ({pnl_pct:+.2%})"
        )
        self.send(level, f"{symbol} 平仓", details)

    def notify_stop_loss(self, symbol: str, side: str, size: float,
                         entry_price: float, stop_price: float, pnl: float):
        """止损通知"""
        details = (
            f"标的: {symbol}\n"
            f"方向: {'多' if side == 'long' else '空'}\n"
            f"张数: {size:.2f}\n"
            f"入场: ${entry_price:.2f}\n"
            f"止损: ${stop_price:.2f}\n"
            f"亏损: 📉 ${pnl:.2f}"
        )
        self.send(AlertLevel.LOSS, f"{symbol} 触发止损", details)

    def notify_take_profit(self, symbol: str, side: str, size: float,
                           entry_price: float, tp_price: float, pnl: float):
        """止盈通知"""
        details = (
            f"标的: {symbol}\n"
            f"方向: {'多' if side == 'long' else '空'}\n"
            f"张数: {size:.2f}\n"
            f"入场: ${entry_price:.2f}\n"
            f"止盈: ${tp_price:.2f}\n"
            f"盈利: 💰 ${pnl:.2f}"
        )
        self.send(AlertLevel.PROFIT, f"{symbol} 触发止盈", details)

    def notify_daily_report(self, balance: dict, positions: list, signals_today: int, risk_status: dict):
        """每日汇报"""
        lines = [
            f"余额: ${balance.get('equity', 0):.2f}",
            f"可用: ${balance.get('available', 0):.2f}",
            "",
            "<b>当前持仓:</b>",
        ]

        if positions:
            for p in positions:
                emoji = '🟢' if p['side'] == 'long' else '🔴'
                lines.append(f"  {emoji} {p['symbol']}: {p['side']} {p['size']:.2f}张 @ ${p['avg_price']:.2f}")
                lines.append(f"     盈亏: ${p['unrealized_pnl']:.2f}")
        else:
            lines.append("  无持仓")

        lines.append("")
        lines.append(f"<b>今日信号:</b> {signals_today} 个")
        lines.append("")
        lines.append("<b>风控状态:</b>")
        lines.append(f"  最大回撤限制: {risk_status.get('max_drawdown', 0)*100:.0f}%")
        lines.append(f"  连败限制: {risk_status.get('consecutive_loss_limit', 0)} 次")
        lines.append(f"  允许交易: {'✅' if risk_status.get('can_trade', True) else '❌'}")

        self.send(AlertLevel.INFO, "SMC 每日汇报", '\n'.join(lines))

    def notify_system_start(self, symbol: str, leverage: int):
        """系统启动通知"""
        details = (
            f"标的: {symbol}\n"
            f"杠杆: {leverage}x\n"
            f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        )
        self.send(AlertLevel.INFO, "SMC 系统启动", details)

    def notify_system_stop(self):
        """系统停止通知"""
        self.send(AlertLevel.WARNING, "SMC 系统停止",
                  f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")

    def notify_error(self, error: str):
        """错误通知"""
        self.send(AlertLevel.CRITICAL, "SMC 系统错误", f"<pre>{error[:500]}</pre>")

    def notify_risk_warning(self, risk_type: str, details: str):
        """风控警告"""
        self.send(AlertLevel.WARNING, f"风控警告: {risk_type}", details)

    def notify_drawdown(self, current_drawdown: float, max_drawdown: float):
        """回撤告警"""
        level = AlertLevel.CRITICAL if current_drawdown > max_drawdown else AlertLevel.WARNING
        details = (
            f"当前回撤: {current_drawdown:.1%}\n"
            f"最大限制: {max_drawdown:.1%}\n"
            f"状态: {'⚠️ 接近限制' if current_drawdown > max_drawdown * 0.8 else '正常'}"
        )
        self.send(level, "回撤告警", details)


# 全局单例
_notifier = None


def get_notifier() -> Notifier:
    """获取通知器单例"""
    global _notifier
    if _notifier is None:
        _notifier = Notifier()
    return _notifier
