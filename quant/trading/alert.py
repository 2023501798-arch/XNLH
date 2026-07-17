"""
Telegram Alert Module
=====================
Sends trading alerts via Telegram bot.
"""
import os
import requests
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
        msg = (
            f'{emoji} <b>Signal</b>\n'
            f'Coin: {symbol}\n'
            f'Direction: {direction}\n'
            f'Score: {score:.4f}\n'
            f'Confidence: {confidence:.2f}\n'
            f'Reason: {reason}\n'
            f'Time: {datetime.now().strftime("%H:%M:%S")}'
        )
        return self.send(msg)

    def trade_open(self, symbol, direction, price, quantity):
        emoji = '🟢' if direction == 'LONG' else '🔴'
        msg = (
            f'{emoji} <b>Trade Open</b>\n'
            f'Coin: {symbol}\n'
            f'Direction: {direction}\n'
            f'Price: {price:.2f}\n'
            f'Qty: {quantity:.4f}\n'
            f'Time: {datetime.now().strftime("%H:%M:%S")}'
        )
        return self.send(msg)

    def trade_close(self, symbol, pnl, pnl_pct, reason):
        emoji = '💰' if pnl >= 0 else '💸'
        msg = (
            f'{emoji} <b>Trade Close</b>\n'
            f'Coin: {symbol}\n'
            f'PnL: {pnl:+.2f} USDT ({pnl_pct:+.2%})\n'
            f'Reason: {reason}\n'
            f'Time: {datetime.now().strftime("%H:%M:%S")}'
        )
        return self.send(msg)

    def daily_report(self, equity, pnl_pct, positions, trades_today):
        msg = (
            f'📊 <b>Daily Report</b>\n'
            f'Date: {datetime.now().strftime("%Y-%m-%d")}\n'
            f'Equity: {equity:.2f} USDT\n'
            f'Day PnL: {pnl_pct:+.2%}\n'
            f'Open Positions: {positions}\n'
            f'Trades Today: {trades_today}'
        )
        return self.send(msg)

    def error(self, message):
        msg = f'🚨 <b>Error</b>\n{message}\nTime: {datetime.now().strftime("%H:%M:%S")}'
        return self.send(msg)
