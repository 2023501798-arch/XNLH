"""
Shadow Portfolio Engine — Alpha Operating System
=================================================
Tracks theoretical trades without executing.
Records: entry, exit, PnL, drawdown.
Used to validate alpha before live trading.

Usage:
    python alpha_os/shadow_portfolio.py              # Single run
    python alpha_os/shadow_portfolio.py --live       # Continuous mode
    python alpha_os/shadow_portfolio.py --report     # Show performance
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

DB_PATH = 'D:/XNLH/data/alpha_os.db'
SYMBOLS = ['BTC', 'ETH', 'HYPE', 'ZEC']

# Portfolio parameters
INITIAL_CAPITAL = 500  # USDT
POSITION_SIZE = 0.33   # 33% per coin
FEE_BUY = 0.0005       # Taker 0.05%
FEE_SELL = 0.0002       # Maker 0.02%
SLIPPAGE = 0.0002       # 0.02%
STOP_LOSS = 0.05        # 5%
TAKE_PROFIT = 0.05      # 5%
TRAILING_SL = 0.04      # 4%
MAX_HOLD = 24           # hours


class ShadowPortfolio:
    """
    Shadow Portfolio - tracks theoretical trades.
    """

    def __init__(self):
        self.capital = INITIAL_CAPITAL
        self.positions = {}  # {symbol: {side, entry_price, entry_time, size}}
        self.trades = []
        self.equity_curve = []
        self.peak_capital = INITIAL_CAPITAL

    def open_position(self, symbol, side, price, timestamp):
        """Open a new position."""
        if symbol in self.positions:
            return  # Already have position

        size = self.capital * POSITION_SIZE
        cost = size * (FEE_BUY + SLIPPAGE)
        self.capital -= cost

        self.positions[symbol] = {
            'side': side,  # 1 = long, -1 = short
            'entry_price': price,
            'entry_time': timestamp,
            'size': size,
            'peak_price': price,
        }

        self.trades.append({
            'symbol': symbol,
            'side': 'LONG' if side == 1 else 'SHORT',
            'entry_price': price,
            'entry_time': timestamp,
            'exit_price': None,
            'exit_time': None,
            'exit_type': None,
            'pnl': None,
            'return_pct': None,
        })

    def close_position(self, symbol, price, timestamp, exit_type='signal'):
        """Close an existing position."""
        if symbol not in self.positions:
            return

        pos = self.positions[symbol]
        side = pos['side']
        entry_price = pos['entry_price']
        size = pos['size']

        # Calculate PnL
        if side == 1:
            ret = price / entry_price - 1
        else:
            ret = -(price / entry_price - 1)

        pnl = ret * size
        cost = size * (FEE_SELL + SLIPPAGE)
        self.capital += pnl - cost

        # Update trade record
        for trade in reversed(self.trades):
            if trade['symbol'] == symbol and trade['exit_price'] is None:
                trade['exit_price'] = price
                trade['exit_time'] = timestamp
                trade['exit_type'] = exit_type
                trade['pnl'] = pnl - cost
                trade['return_pct'] = ret * 100
                break

        del self.positions[symbol]

    def check_exits(self, prices, timestamp):
        """Check all positions for exit conditions."""
        for symbol in list(self.positions.keys()):
            if symbol not in prices:
                continue

            pos = self.positions[symbol]
            price = prices[symbol]
            side = pos['side']
            entry_price = pos['entry_price']

            # Update peak price
            if side == 1:
                pos['peak_price'] = max(pos['peak_price'], price)
            else:
                pos['peak_price'] = min(pos['peak_price'], price)

            # Check stop loss
            if side == 1:
                sl_price = entry_price * (1 - STOP_LOSS)
                if price <= sl_price:
                    self.close_position(symbol, price, timestamp, 'stop_loss')
                    continue
            else:
                sl_price = entry_price * (1 + STOP_LOSS)
                if price >= sl_price:
                    self.close_position(symbol, price, timestamp, 'stop_loss')
                    continue

            # Check trailing stop
            if side == 1:
                trail_price = pos['peak_price'] * (1 - TRAILING_SL)
                if price <= trail_price:
                    self.close_position(symbol, price, timestamp, 'trailing_sl')
                    continue
            else:
                trail_price = pos['peak_price'] * (1 + TRAILING_SL)
                if price >= trail_price:
                    self.close_position(symbol, price, timestamp, 'trailing_sl')
                    continue

            # Check take profit
            if side == 1:
                tp_price = entry_price * (1 + TAKE_PROFIT)
                if price >= tp_price:
                    self.close_position(symbol, price, timestamp, 'take_profit')
                    continue
            else:
                tp_price = entry_price * (1 - TAKE_PROFIT)
                if price <= tp_price:
                    self.close_position(symbol, price, timestamp, 'take_profit')
                    continue

            # Check max hold
            hours_held = (timestamp - pos['entry_time']).total_seconds() / 3600
            if hours_held >= MAX_HOLD:
                self.close_position(symbol, price, timestamp, 'timeout')
                continue

    def update_equity(self, prices, timestamp):
        """Update equity curve."""
        equity = self.capital
        for symbol, pos in self.positions.items():
            if symbol in prices:
                price = prices[symbol]
                side = pos['side']
                entry_price = pos['entry_price']
                size = pos['size']

                if side == 1:
                    ret = price / entry_price - 1
                else:
                    ret = -(price / entry_price - 1)

                equity += ret * size

        self.equity_curve.append({
            'timestamp': timestamp,
            'equity': equity,
            'capital': self.capital,
            'positions': len(self.positions),
        })

        self.peak_capital = max(self.peak_capital, equity)

    def get_performance(self):
        """Calculate performance metrics."""
        if not self.equity_curve:
            return None

        eq = pd.DataFrame(self.equity_curve)
        eq['timestamp'] = pd.to_datetime(eq['timestamp'])
        eq = eq.set_index('timestamp')

        total_return = (eq['equity'].iloc[-1] / INITIAL_CAPITAL - 1) * 100
        mdd = ((eq['equity'] / eq['equity'].cummax()) - 1).min() * 100

        # Trade stats
        completed = [t for t in self.trades if t['exit_price'] is not None]
        wins = [t for t in completed if t['pnl'] and t['pnl'] > 0]
        wr = len(wins) / len(completed) * 100 if completed else 0

        return {
            'initial_capital': INITIAL_CAPITAL,
            'current_equity': eq['equity'].iloc[-1],
            'total_return_pct': total_return,
            'mdd_pct': mdd,
            'total_trades': len(completed),
            'win_rate': wr,
            'open_positions': len(self.positions),
        }


def save_snapshot(conn, portfolio):
    """Save portfolio snapshot to database."""
    conn.execute('''
        CREATE TABLE IF NOT EXISTS shadow_equity (
            ts TEXT, equity REAL, capital REAL, positions INTEGER,
            PRIMARY KEY (ts)
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS shadow_trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT, side TEXT,
            entry_price REAL, entry_time TEXT,
            exit_price REAL, exit_time TEXT,
            exit_type TEXT, pnl REAL, return_pct REAL
        )
    ''')

    # Save equity
    if portfolio.equity_curve:
        latest = portfolio.equity_curve[-1]
        conn.execute('INSERT OR REPLACE INTO shadow_equity VALUES (?,?,?,?)',
                     (latest['timestamp'], latest['equity'], latest['capital'], latest['positions']))

    # Save trades
    conn.execute('DELETE FROM shadow_trades')
    for t in portfolio.trades:
        conn.execute('''
            INSERT INTO shadow_trades (symbol, side, entry_price, entry_time,
                exit_price, exit_time, exit_type, pnl, return_pct)
            VALUES (?,?,?,?,?,?,?,?,?)
        ''', (
            t['symbol'], t['side'], t['entry_price'], str(t['entry_time']),
            t['exit_price'], str(t['exit_time']) if t['exit_time'] else None,
            t['exit_type'], t['pnl'], t['return_pct'],
        ))
    conn.commit()


def print_performance(perf):
    """Print performance summary."""
    print(f'\n{"="*60}')
    print(f'  Shadow Portfolio Performance')
    print(f'{"="*60}')
    print(f'  Initial:    {perf["initial_capital"]:.2f} U')
    print(f'  Current:    {perf["current_equity"]:.2f} U')
    print(f'  Return:     {perf["total_return_pct"]:+.2f}%')
    print(f'  MDD:        {perf["mdd_pct"]:.2f}%')
    print(f'  Trades:     {perf["total_trades"]}')
    print(f'  Win Rate:   {perf["win_rate"]:.1f}%')
    print(f'  Open Pos:   {perf["open_positions"]}')


# ============================================================
#  CLI
# ============================================================

if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Alpha OS - Shadow Portfolio')
    parser.add_argument('--live', action='store_true', help='Continuous mode')
    parser.add_argument('--report', action='store_true', help='Show performance report')
    parser.add_argument('--interval', type=int, default=3600, help='Update interval (seconds)')
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)

    if args.report:
        # Load from database
        trades = pd.read_sql('SELECT * FROM shadow_trades ORDER BY entry_time', conn)
        equity = pd.read_sql('SELECT * FROM shadow_equity ORDER BY ts', conn)
        print(f'\nShadow Trades: {len(trades)}')
        print(f'Equity Points: {len(equity)}')
        if len(trades) > 0:
            print(f'\nRecent Trades:')
            for _, t in trades.tail(10).iterrows():
                print(f'  {t["symbol"]} {t["side"]} {t["entry_price"]:.2f} -> {t["exit_price"]:.2f} {t["pnl"]:+.2f} ({t["exit_type"]})')
    else:
        print('Shadow Portfolio module ready.')
        print('Use --live for continuous mode, --report for performance.')

    conn.close()
