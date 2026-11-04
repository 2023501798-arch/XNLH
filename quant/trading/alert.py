"""
Telegram Alert Module
=====================
Sends trading alerts via Telegram bot.
"""
import os
import requests
import html
from datetime import datetime, timedelta, timezone


class TelegramAlert:
    def __init__(self):
        self.token = os.environ.get('TELEGRAM_BOT_TOKEN', '')
        self.chat_id = os.environ.get('TELEGRAM_CHAT_ID', '')
        self.base_url = f'https://api.telegram.org/bot{self.token}'

    def send(self, message: str, parse_mode: str = 'HTML') -> bool:
        if not self.token or not self.chat_id:
            return False
        try:
            payload = {'chat_id': self.chat_id, 'text': message}
            if parse_mode:
                payload['parse_mode'] = parse_mode
            r = requests.post(f'{self.base_url}/sendMessage', json=payload, timeout=10)
            if r.status_code == 200:
                return True
            # P3: 若 HTML 解析失败，自动降级为无格式纯文本重试发送，确保消息必达
            if parse_mode and r.status_code == 400:
                payload.pop('parse_mode', None)
                r2 = requests.post(f'{self.base_url}/sendMessage', json=payload, timeout=10)
                return r2.status_code == 200
            return False
        except Exception as e:
            print(f'  ALERT FAIL: {type(e).__name__}')
            return False

    def signal(self, symbol, direction, score, confidence, reason):
        emoji = '🟢' if direction == 'LONG' else '🔴' if direction == 'SHORT' else '⚪'
        dir_cn = '做多 (LONG)' if direction == 'LONG' else '做空 (SHORT)' if direction == 'SHORT' else '观望 (FLAT)'
        now_utc = datetime.now(timezone.utc)
        msg = (
            f'{emoji} <b>策略信号生成</b>\n'
            f'标的: {html.escape(str(symbol))}\n'
            f'方向: {dir_cn}\n'
            f'因子值: {score:.4f}\n'
            f'置信度: {confidence:.2f}\n'
            f'原因: {html.escape(str(reason))}\n'
            f'时间: {now_utc.strftime("%Y-%m-%d %H:%M:%S UTC")}'
        )
        return self.send(msg)

    def trade_open(self, symbol, direction, price, quantity):
        emoji = '🟢' if direction == 'LONG' else '🔴'
        dir_cn = '做多 (LONG)' if direction == 'LONG' else '做空 (SHORT)'
        now_utc = datetime.now(timezone.utc)
        msg = (
            f'{emoji} <b>实盘开仓提醒</b>\n'
            f'标的: {html.escape(str(symbol))}\n'
            f'方向: {dir_cn}\n'
            f'均价: {price:.4f}\n'
            f'数量: {quantity:.4f}\n'
            f'时间: {now_utc.strftime("%Y-%m-%d %H:%M:%S UTC")}'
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
            'timeout': '3H超时强平 (Timeout)',
            'eod': '日内硬清仓 (EOD 20:00 UTC)',
            'reversal_signal': '反转信号平仓 (Reversal)',
            'FLAT signal': '策略信号出场 (Signal Exit)',
            'signal': '策略信号出场 (Signal Exit)'
        }.get(reason, reason)

        now_utc = datetime.now(timezone.utc)
        msg = (
            f'{emoji} <b>实盘平仓提醒</b>\n'
            f'标的: {html.escape(str(symbol))}\n'
            f'盈亏: {pnl:+.2f} USDT ({pnl_pct:+.2%})\n'
            f'原因: {html.escape(str(reason_cn))}\n'
            f'时间: {now_utc.strftime("%Y-%m-%d %H:%M:%S UTC")}'
        )
        return self.send(msg)

    def daily_report(self, equity, pnl_pct, positions, trades_today):
        now_utc = datetime.now(timezone.utc)
        msg = (
            f'📊 <b>每日交易简报</b>\n'
            f'日期: {now_utc.strftime("%Y-%m-%d UTC")}\n'
            f'当前净值: {equity:.2f} USDT\n'
            f'今日盈亏: {pnl_pct:+.2%}\n'
            f'当前持仓数: {positions}\n'
            f'今日交易笔数: {trades_today}'
        )
        return self.send(msg)

    def error(self, message):
        now_utc = datetime.now(timezone.utc)
        # Translate exchange error codes to human-readable messages
        translated = translate_exchange_error(message)
        local_time = now_utc.astimezone(timezone(timedelta(hours=8)))
        msg = f'<b>【需处理】系统异常</b>\n{html.escape(str(translated))}\n{local_time.strftime("%m-%d %H:%M:%S")} 北京时间'
        return self.send(msg)


# ─── 交易所错误码翻译表 ───
EXCHANGE_ERROR_TABLE = {
    '-4411': ('TradFi-Perps 协议未签', '在 Binance 网页端签署 TradFi-Perps 用户协议后重试'),
    '-1001': ('API Key 无效或已过期', '检查 .env 中 BINANCE_API_KEY/SECRET 是否正确'),
    '-1021': ('时间戳偏差过大', '检查服务器 NTP 同步: sudo ntpdate ntp.ubuntu.com'),
    '-2010': ('新订单被拒绝 (余额不足或精度问题)', '检查账户余额和合约精度设置'),
    '-2011': ('未知订单 ID', '订单可能已被处理或取消，检查交易所订单历史'),
    '-2013': ('订单不存在', '订单已被交易所清理或 ID 错误'),
    '-2015': ('无效 API Key 权限', '确认 API Key 开启了合约交易权限'),
    '-2019': ('保证金不足', '降低杠杆或增加保证金'),
    '-2020': ('无法平仓 (仓位不足)', '检查是否有反向持仓或已被手动平仓'),
    '-2021': ('订单方向冲突', '当前已有同方向持仓，检查持仓状态'),
    '-5021': ('合约不存在', '检查交易对符号是否正确'),
    '-5022': ('合约状态异常', '合约可能处于结算中或已下架'),
    'HTTP 451': ('IP 受限 (中国大陆无法访问 Binance API)', '通过境外服务器执行 API 调用'),
    'HTTP 429': ('API 限频', '降低请求频率，检查是否有其他程序占用 API'),
    'HTTP 418': ('API 被 Ban (IP 被标记)', '更换 IP 或联系 Binance 客服'),
    'ETIMEDOUT': ('连接超时', '检查服务器网络状况，可能是 Binance API 延迟'),
    'ECONNREFUSED': ('连接被拒', 'Binance API 可能正在维护'),
    'ECONNRESET': ('连接被重置', '网络不稳定，检查防火墙设置'),
}


def translate_exchange_error(message):
    """将交易所错误码翻译成人话 + 处置建议"""
    msg_str = str(message)
    for code, (desc, action) in EXCHANGE_ERROR_TABLE.items():
        if code in msg_str:
            return f'{msg_str}\n→ 错误: {desc}\n→ 处置: {action}'
    return msg_str

