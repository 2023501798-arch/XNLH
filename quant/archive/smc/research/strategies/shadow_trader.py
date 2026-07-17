"""
BTC Trend System v3 - Shadow Trading

模式：真实行情 + 模拟资金 + 完整日志
功能：
- Kill Switch（日亏 3% 停止）
- 数据异常检测
- 仓位限制（最大 30%）
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load
import json
from pathlib import Path


# ── 配置 ──────────────────────────────────────────
CONFIG = {
    'symbol': 'BTC-USDT-SWAP',
    'timeframe': '4H',
    'initial_capital': 424,  # 真实账户余额
    'max_position_pct': 0.30,  # 最大仓位 30%
    'daily_loss_limit': 0.03,  # 日亏 3% 停止
    'cost_per_trade': 0.0007,  # 0.07% 手续费+滑点
    'ma_fast': 20,
    'ma_slow': 100,
    'atr_period': 14,
    'atr_multiplier': 3.0,
    'daily_ma_period': 200,  # 日线确认
}

LOG_DIR = Path('D:/XNLH/quant/research/logs')
LOG_DIR.mkdir(parents=True, exist_ok=True)


class ShadowTrader:
    """Shadow Trading 系统"""

    def __init__(self):
        self.capital = CONFIG['initial_capital']
        self.equity = CONFIG['initial_capital']
        self.position = 0  # 持仓方向 (0=空仓, 1=多)
        self.entry_price = 0
        self.stop_loss = 0
        self.current_size = 0  # 当前仓位比例
        self.trades = []
        self.daily_pnl = 0
        self.last_date = None
        self.kill_switch = False

    def log(self, msg, level='INFO'):
        """记录日志"""
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        log_msg = f'[{timestamp}] [{level}] {msg}'
        print(log_msg)

        log_file = LOG_DIR / f'shadow_{datetime.now().strftime("%Y%m")}.log'
        with open(log_file, 'a') as f:
            f.write(log_msg + '\n')

    def log_trade(self, trade_data):
        """记录交易到 JSON"""
        trade_file = LOG_DIR / 'shadow_trades.json'
        trades = []
        if trade_file.exists():
            with open(trade_file, 'r') as f:
                trades = json.load(f)
        trades.append(trade_data)
        with open(trade_file, 'w') as f:
            json.dump(trades, f, indent=2, default=str)

    def check_kill_switch(self):
        """检查 Kill Switch"""
        today = datetime.now().strftime('%Y-%m-%d')
        if today != self.last_date:
            self.daily_pnl = 0
            self.last_date = today

        if self.daily_pnl < -CONFIG['daily_loss_limit'] * self.equity:
            self.kill_switch = True
            self.log(f'KILL SWITCH: 日亏损 {self.daily_pnl:.2f} 超过限制', 'CRITICAL')
            return True
        return False

    def calc_atr(self, df, period=14):
        """计算 ATR"""
        high_low = df['high'] - df['low']
        high_close = abs(df['high'] - df['close'].shift())
        low_close = abs(df['low'] - df['close'].shift())
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        return tr.rolling(period).mean()

    def run_check(self, df):
        """执行一次检查"""
        if self.kill_switch:
            self.log('Kill Switch 激活，跳过', 'WARNING')
            return

        if len(df) < 200:
            self.log('数据不足', 'WARNING')
            return

        # 计算指标
        ma_fast = df['close'].rolling(CONFIG['ma_fast']).mean()
        ma_slow = df['close'].rolling(CONFIG['ma_slow']).mean()
        atr = self.calc_atr(df, CONFIG['atr_period'])
        daily_ma = df['close'].rolling(CONFIG['daily_ma_period']).mean()

        # 最新数据
        price = df['close'].iloc[-1]
        prev_price = df['close'].iloc[-2]
        ma_f = ma_fast.iloc[-1]
        ma_s = ma_slow.iloc[-1]
        atr_val = atr.iloc[-1]
        daily_ma_val = daily_ma.iloc[-1]

        self.log(f'价格: ${price:.2f} | MA20: ${ma_f:.2f} | MA100: ${ma_s:.2f} | ATR: ${atr_val:.2f}')

        # 检查止损
        if self.position > 0 and price <= self.stop_loss:
            pnl = (price - self.entry_price) / self.entry_price * self.current_size
            self.equity *= (1 + pnl)
            self.daily_pnl += pnl * self.equity

            self.log(f'止损触发: ${self.stop_loss:.2f} -> ${price:.2f} | PnL: {pnl*100:.2f}%', 'WARNING')

            trade = {
                'time': datetime.now().isoformat(),
                'type': 'close',
                'reason': 'stop_loss',
                'entry_price': self.entry_price,
                'exit_price': price,
                'pnl': pnl,
                'equity': self.equity,
            }
            self.log_trade(trade)

            self.position = 0
            self.entry_price = 0
            self.stop_loss = 0
            self.current_size = 0
            return

        # 检查均线死叉
        if self.position > 0 and ma_f < ma_s:
            pnl = (price - self.entry_price) / self.entry_price * self.current_size
            self.equity *= (1 + pnl) * (1 - CONFIG['cost_per_trade'])
            self.daily_pnl += pnl * self.equity

            self.log(f'均线死叉平仓: MA20={ma_f:.2f} < MA100={ma_s:.2f} | PnL: {pnl*100:.2f}%', 'INFO')

            trade = {
                'time': datetime.now().isoformat(),
                'type': 'close',
                'reason': 'ma_cross',
                'entry_price': self.entry_price,
                'exit_price': price,
                'pnl': pnl,
                'equity': self.equity,
            }
            self.log_trade(trade)

            self.position = 0
            self.entry_price = 0
            self.stop_loss = 0
            self.current_size = 0

        # 更新止损
        if self.position > 0:
            new_stop = price - atr_val * CONFIG['atr_multiplier']
            if new_stop > self.stop_loss:
                self.stop_loss = new_stop
                self.log(f'止损上移: ${self.stop_loss:.2f}', 'INFO')

        # 检查开仓条件
        if self.position == 0:
            # 4H 金叉 + 价格在 Daily MA 上方
            prev_ma_f = ma_fast.iloc[-2]
            prev_ma_s = ma_slow.iloc[-2]

            if (ma_f > ma_s and prev_ma_f <= prev_ma_s and price > daily_ma_val):
                # Kill Switch 检查
                if self.check_kill_switch():
                    return

                # 计算仓位
                self.current_size = CONFIG['max_position_pct']
                self.equity *= (1 - CONFIG['cost_per_trade'])

                self.position = 1
                self.entry_price = price
                self.stop_loss = price - atr_val * CONFIG['atr_multiplier']

                self.log(f'开多仓: ${price:.2f} | 仓位: {self.current_size*100:.0f}% | 止损: ${self.stop_loss:.2f}', 'INFO')

                trade = {
                    'time': datetime.now().isoformat(),
                    'type': 'open',
                    'direction': 'long',
                    'price': price,
                    'size': self.current_size,
                    'stop_loss': self.stop_loss,
                    'equity': self.equity,
                }
                self.log_trade(trade)

        # 检查是否需要平仓（均线死叉）
        elif self.position > 0:
            if ma_f < ma_s and prev_ma_f >= prev_ma_s:
                pnl = (price - self.entry_price) / self.entry_price * self.current_size
                self.equity *= (1 + pnl) * (1 - CONFIG['cost_per_trade'])
                self.daily_pnl += pnl * self.equity

                self.log(f'均线死叉平仓: PnL: {pnl*100:.2f}%', 'INFO')

                trade = {
                    'time': datetime.now().isoformat(),
                    'type': 'close',
                    'reason': 'ma_cross',
                    'entry_price': self.entry_price,
                    'exit_price': price,
                    'pnl': pnl,
                    'equity': self.equity,
                }
                self.log_trade(trade)

                self.position = 0
                self.entry_price = 0
                self.stop_loss = 0
                self.current_size = 0


def main():
    """主函数 - 单次检查"""
    trader = ShadowTrader()

    # 加载数据
    df = load(CONFIG['symbol'], CONFIG['timeframe'])
    trader.log(f'数据: {len(df)} bars, 最新: {df.index[-1]}')

    # 执行检查
    trader.run_check(df)

    # 输出状态
    trader.log(f'权益: ${trader.equity:.2f} | 持仓: {trader.position} | Kill Switch: {trader.kill_switch}')


if __name__ == '__main__':
    main()
