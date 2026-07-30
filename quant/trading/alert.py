"""
Telegram Alert Module
=====================
Sends trading alerts via Telegram bot.
"""
import os
import requests
import html
from datetime import datetime


class TelegramAlert:
    def __init__(self):
        self.token = os.environ.get('TELEGRAM_BOT_TOKEN', '')
        self.chat_id = os.environ.get('TELEGRAM_CHAT_ID', '')
        self.enabled = bool(self.token and self.chat_id)

    def send(self, message):
        if not self.enabled:
            return False
        try:
            url = f'https://api.telegram.org/bot{self.token}/sendMessage'
            r = requests.post(url, json={
                'chat_id': self.chat_id,
                'text': message,
                'parse_mode': 'HTML',
            }, timeout=10)
            return r.status_code == 200
        except Exception as e:
            print(f'  ALERT FAIL: {e}')
            return False

    def signal(self, symbol, direction, score, confidence, reason):
        emoji = '🟢' if direction == 'LONG' else '🔴' if direction == 'SHORT' else '⚪'
        dir_cn = '做多 (LONG)' if direction == 'LONG' else '做空 (SHORT)' if direction == 'SHORT' else '观望 (FLAT)'
        msg = (
            f'{emoji} <b>策略信号生成</b>\n'
            f'标的: {html.escape(str(symbol))}\n'
            f'方向: {dir_cn}\n'
            f'因子值: {score:.4f}\n'
            f'置信度: {confidence:.2f}\n'
            f'原因: {html.escape(str(reason))}\n'
            f'时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}'
        )
        return self.send(msg)

    def trade_open(self, symbol, direction, price, quantity):
        emoji = '🟢' if direction == 'LONG' else '🔴'
        dir_cn = '做多 (LONG)' if direction == 'LONG' else '做空 (SHORT)'
        msg = (
            f'{emoji} <b>实盘开仓提醒</b>\n'
            f'标的: {html.escape(str(symbol))}\n'
            f'方向: {dir_cn}\n'
            f'均价: {price:.4f}\n'
            f'数量: {quantity:.4f}\n'
            f'时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}'
        )
        return self.send(msg)

    def trade_close(self, symbol, pnl, pnl_pct, reason):
        emoji = '💰' if pnl >= 0 else '💸'
        # Translate reason if possible, or keep it
        reason_cn = {
            'fixed_sl': '固定止损 (Stop Loss)',
            'Exchange Stop Loss Triggered': '交易所止损触发 (Exchange SL)',
            'trailing_sl': '移动止损 (Trailing SL)',
            'take_profit': '止盈出场 (Take Profit)',
            'timeout': '24H超时强平 (Timeout)',
            'FLAT signal': '策略信号出场 (Signal Exit)',
            'signal': '策略信号出场 (Signal Exit)'
        }.get(reason, reason)

        msg = (
            f'{emoji} <b>实盘平仓提醒</b>\n'
            f'标的: {html.escape(str(symbol))}\n'
            f'盈亏: {pnl:+.2f} USDT ({pnl_pct:+.2%})\n'
            f'原因: {html.escape(str(reason_cn))}\n'
            f'时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}'
        )
        return self.send(msg)

    def daily_report(self, equity, pnl_pct, positions, trades_today):
        msg = (
            f'📊 <b>每日交易简报</b>\n'
            f'日期: {datetime.now().strftime("%Y-%m-%d")}\n'
            f'当前净值: {equity:.2f} USDT\n'
            f'今日盈亏: {pnl_pct:+.2%}\n'
            f'当前持仓数: {positions}\n'
            f'今日交易笔数: {trades_today}'
        )
        return self.send(msg)

    def error(self, message):
        msg = f'🚨 <b>系统异常报警</b>\n内容: {html.escape(str(message))}\n时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}'
        return self.send(msg)
