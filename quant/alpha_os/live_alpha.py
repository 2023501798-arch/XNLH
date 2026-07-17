"""
Live Alpha Engine — Alpha Operating System
===========================================
Generates trading signals from live features.
Factor: oi_val_chg_24h
Signal: Pulse 20% threshold (168h rolling percentile)

Usage:
    python alpha_os/live_alpha.py              # Single run
    python alpha_os/live_alpha.py --live       # Continuous mode
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

DB_PATH = 'D:/XNLH/data/alpha_os.db'
SYMBOLS = ['BTC', 'ETH', 'HYPE', 'ZEC']

# Signal parameters (frozen from backtest)
LOOKBACK = 168      # 7 days rolling percentile
THRESHOLD = 20      # Top/bottom 20%
MAX_HOLD = 24       # Max hold 24 hours


class LiveAlpha:
    """
    Live Alpha Engine.
    Generates signals from OI factor.
    """

    def __init__(self):
        self.positions = {s: 0 for s in SYMBOLS}
        self.entry_times = {s: None for s in SYMBOLS}
        self.signal_history = []

    def get_signal(self, conn, symbol):
        """
        Get current signal for a symbol.

        Returns: dict with signal info
        """
        # Load recent OI data
        oi = pd.read_sql(f'''
            SELECT ts, oi_value FROM open_interest
            WHERE symbol="{symbol}" ORDER BY ts DESC LIMIT {LOOKBACK + 48}
        ''', conn)

        if len(oi) < LOOKBACK + 24:
            return None

        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts').sort_index()

        # Compute factor
        factor = oi['oi_value'].pct_change(24).dropna()

        if len(factor) < LOOKBACK:
            return None

        # Current value and percentiles
        current = factor.iloc[-1]
        window = factor.iloc[-LOOKBACK-1:-1]
        p_high = np.percentile(window, 100 - THRESHOLD)
        p_low = np.percentile(window, THRESHOLD)

        # Current position
        pos = self.positions[symbol]
        entry_time = self.entry_times[symbol]

        # Check max hold
        if pos != 0 and entry_time:
            hours_held = (datetime.now() - entry_time).total_seconds() / 3600
            if hours_held >= MAX_HOLD:
                # Timeout exit
                self.positions[symbol] = 0
                self.entry_times[symbol] = None
                return {
                    'symbol': symbol,
                    'signal': 0,
                    'action': 'TIMEOUT_EXIT',
                    'factor': current,
                    'p_high': p_high,
                    'p_low': p_low,
                    'hours_held': hours_held,
                }

        # Generate signal
        new_signal = pos
        action = 'HOLD'

        if pos == 0:
            if current >= p_high:
                new_signal = 1
                action = 'OPEN_LONG'
            elif current <= p_low:
                new_signal = -1
                action = 'OPEN_SHORT'
        elif pos == 1:
            if current < np.percentile(window, 50):
                new_signal = 0
                action = 'CLOSE_LONG'
        elif pos == -1:
            if current > np.percentile(window, 50):
                new_signal = 0
                action = 'CLOSE_SHORT'

        # Update state
        if new_signal != pos:
            self.positions[symbol] = new_signal
            if new_signal != 0:
                self.entry_times[symbol] = datetime.now()
            else:
                self.entry_times[symbol] = None

        return {
            'symbol': symbol,
            'signal': new_signal,
            'action': action,
            'factor': current,
            'p_high': p_high,
            'p_low': p_low,
            'percentile': (window < current).mean(),
        }

    def get_all_signals(self, conn):
        """Get signals for all symbols."""
        signals = {}
        for symbol in SYMBOLS:
            sig = self.get_signal(conn, symbol)
            if sig:
                signals[symbol] = sig
                self.signal_history.append({
                    'ts': datetime.now().isoformat(),
                    'symbol': symbol,
                    **sig,
                })
        return signals


def print_signals(signals):
    """Print signal summary."""
    print(f'\n{"="*70}')
    print(f'  Live Alpha Signals — {datetime.now().strftime("%Y-%m-%d %H:%M")}')
    print(f'{"="*70}')

    print(f'\n  {"Symbol":<6} {"Signal":<8} {"Action":<15} {"Factor":>10} {"P_High":>10} {"P_Low":>10} {"Pctile":>8}')
    print(f'  {"-"*70}')

    for symbol in SYMBOLS:
        if symbol in signals:
            s = signals[symbol]
            signal_str = {1: 'LONG', -1: 'SHORT', 0: 'FLAT'}[s['signal']]
            print(f'  {symbol:<6} {signal_str:<8} {s["action"]:<15} {s["factor"]:>+10.4f} {s["p_high"]:>10.4f} {s["p_low"]:>10.4f} {s.get("percentile", 0):>7.1%}')


def save_signals(conn, signals):
    """Save signal snapshot to database."""
    conn.execute('''
        CREATE TABLE IF NOT EXISTS signal_snapshots (
            ts TEXT, symbol TEXT,
            signal INTEGER, action TEXT,
            factor REAL, p_high REAL, p_low REAL,
            percentile REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')

    ts = datetime.now().isoformat()
    for symbol, sig in signals.items():
        conn.execute('''
            INSERT OR REPLACE INTO signal_snapshots VALUES (?,?,?,?,?,?,?,?)
        ''', (
            ts, symbol,
            sig['signal'], sig['action'],
            sig['factor'], sig['p_high'], sig['p_low'],
            sig.get('percentile', 0),
        ))
    conn.commit()


# ============================================================
#  CLI
# ============================================================

if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Alpha OS - Live Alpha')
    parser.add_argument('--live', action='store_true', help='Continuous mode')
    parser.add_argument('--interval', type=int, default=3600, help='Update interval (seconds)')
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)
    alpha = LiveAlpha()

    if args.live:
        print(f'Starting live alpha engine (interval={args.interval}s)')
        print('Press Ctrl+C to stop\n')

        import time
        while True:
            try:
                signals = alpha.get_all_signals(conn)
                save_signals(conn, signals)
                print_signals(signals)
                time.sleep(args.interval)
            except KeyboardInterrupt:
                print('\nStopped.')
                break
    else:
        signals = alpha.get_all_signals(conn)
        save_signals(conn, signals)
        print_signals(signals)

    conn.close()
