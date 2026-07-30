"""
Signal Generator
================
Generates trading signals from OI data.
Factor: oiv_chg_6h (OI value 24h change)
Signal: Pulse 20% threshold (168h rolling percentile)

Usage:
    python execution/signal_generator.py
    python execution/signal_generator.py --live  # Real-time mode
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

DB_PATH = 'D:/XNLH/data/binance_realtime.db'
SYMBOLS = ['BTC', 'ETH', 'HYPE', 'ZEC']


class SignalGenerator:
    """
    Generates trading signals from OI data.

    Signal logic:
    - Factor: oiv_chg_6h = (OI_value[t] - OI_value[t-24h]) / OI_value[t-24h]
    - Entry: factor >= 80th percentile → LONG, factor <= 20th percentile → SHORT
    - Exit: factor returns to middle (20-80%) → flat
    - Lookback: 168h (7 days rolling percentile)
    """

    def __init__(self, lookback=168, threshold_pct=20):
        self.lookback = lookback
        self.threshold_pct = threshold_pct
        self.positions = {s: 0 for s in SYMBOLS}  # Current positions

        # 从数据库同步持仓状态
        self._sync_positions_from_db()

    def compute_factor(self, oi_value_series):
        """Compute oiv_chg_6h factor."""
        return oi_value_series.pct_change(24)

    def generate_signal(self, factor_series):
        """
        Generate pulse signal from factor series.

        Returns: Series of -1, 0, 1 (short, flat, long)
        """
        n = len(factor_series)
        sig = np.zeros(n)

        for i in range(self.lookback, n):
            window = factor_series.iloc[max(0, i-self.lookback):i].dropna()
            if len(window) < 30:
                continue

            val = factor_series.iloc[i]
            if not np.isfinite(val):
                continue

            p_high = np.percentile(window, 100 - self.threshold_pct)
            p_low = np.percentile(window, self.threshold_pct)

            if val >= p_high:
                sig[i] = 1
            elif val <= p_low:
                sig[i] = -1
            # else stays 0 (flat)

        return pd.Series(sig, index=factor_series.index, dtype=int)

    def get_current_signal(self, symbol, conn=None):
        """
        Get current signal for a symbol.

        Returns: dict with signal info, or None if insufficient data
        """
        if conn is None:
            conn = sqlite3.connect(DB_PATH)
            close_conn = True
        else:
            close_conn = False

        # Get recent OI data
        oi = pd.read_sql(f'''
            SELECT ts, oi_value FROM open_interest
            WHERE symbol="{symbol}" ORDER BY ts DESC LIMIT {self.lookback + 48}
        ''', conn)

        if len(oi) < self.lookback + 24:
            if close_conn:
                conn.close()
            return None

        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts').sort_index()

        # Compute factor
        factor = self.compute_factor(oi['oi_value'])
        factor = factor.dropna()

        if len(factor) < self.lookback:
            if close_conn:
                conn.close()
            return None

        # Get current value and percentiles
        current_val = factor.iloc[-1]
        window = factor.iloc[-self.lookback-1:-1]
        p_high = np.percentile(window, 100 - self.threshold_pct)
        p_low = np.percentile(window, self.threshold_pct)
        p_mid_high = np.percentile(window, 50)
        p_mid_low = np.percentile(window, 50)

        # Determine signal
        current_pos = self.positions.get(symbol, 0)

        if current_pos == 0:
            if current_val >= p_high:
                new_signal = 1  # LONG
            elif current_val <= p_low:
                new_signal = -1  # SHORT
            else:
                new_signal = 0  # FLAT
        elif current_pos == 1:
            if current_val < p_mid_high:
                new_signal = 0  # EXIT
            else:
                new_signal = 1  # HOLD
        elif current_pos == -1:
            if current_val > p_mid_low:
                new_signal = 0  # EXIT
            else:
                new_signal = -1  # HOLD

        # Update position
        self.positions[symbol] = new_signal

        if close_conn:
            conn.close()

        return {
            'symbol': symbol,
            'timestamp': factor.index[-1],
            'factor_value': current_val,
            'p_high': p_high,
            'p_low': p_low,
            'signal': new_signal,
            'position': self.positions[symbol],
            'action': self._get_action(current_pos, new_signal),
        }

    def _get_action(self, old_pos, new_pos):
        """Determine trading action."""
        if old_pos == new_pos:
            return 'HOLD'
        if old_pos == 0 and new_pos == 1:
            return 'OPEN_LONG'
        if old_pos == 0 and new_pos == -1:
            return 'OPEN_SHORT'
        if old_pos == 1 and new_pos == 0:
            return 'CLOSE_LONG'
        if old_pos == -1 and new_pos == 0:
            return 'CLOSE_SHORT'
        if old_pos == 1 and new_pos == -1:
            return 'REVERSE_TO_SHORT'
        if old_pos == -1 and new_pos == 1:
            return 'REVERSE_TO_LONG'
        return 'NONE'

    def _sync_positions_from_db(self):
        """
        从数据库同步持仓状态。
        进程重启后调用，防止 positions 字典丢失导致信号状态不准确。
        """
        try:
            # 尝试从 trading_log.db 读取最近的交易记录
            trading_db = 'D:/XNLH/data/trading_log.db'
            import os
            if not os.path.exists(trading_db):
                return

            conn = sqlite3.connect(trading_db)
            try:
                # 检查表是否存在
                tables = [r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()]

                if 'trades' not in tables:
                    return

                # 读取最近的交易记录
                for symbol in SYMBOLS:
                    # 查找最近的未平仓交易
                    rows = conn.execute(f"""
                        SELECT direction, entry_time FROM trades
                        WHERE symbol LIKE '%{symbol}%'
                        AND exit_time IS NULL
                        ORDER BY entry_time DESC LIMIT 1
                    """).fetchall()

                    if rows:
                        direction = rows[0][0]
                        if direction == 'LONG':
                            self.positions[symbol] = 1
                            logger.info(f"Synced position from DB: {symbol} LONG")
                        elif direction == 'SHORT':
                            self.positions[symbol] = -1
                            logger.info(f"Synced position from DB: {symbol} SHORT")
            except Exception as e:
                logger.warning(f"Failed to read trading_log.db: {e}")
            finally:
                conn.close()

        except Exception as e:
            logger.error(f"Failed to sync positions from DB: {e}")

    def get_all_signals(self, conn=None):
        """Get current signals for all symbols."""
        if conn is None:
            conn = sqlite3.connect(DB_PATH)
            close_conn = True
        else:
            close_conn = False

        signals = {}
        for symbol in SYMBOLS:
            sig = self.get_current_signal(symbol, conn)
            if sig:
                signals[symbol] = sig

        if close_conn:
            conn.close()

        return signals


class ICWeightCalculator:
    """
    Calculates IC-weighted position sizes.
    """

    def __init__(self, lookback=168):
        self.lookback = lookback

    def get_weights(self, conn=None):
        """
        Get IC-weighted position allocations.

        Returns: dict of {symbol: weight} where weights sum to 1.0
        """
        if conn is None:
            conn = sqlite3.connect(DB_PATH)
            close_conn = True
        else:
            close_conn = False

        ic_values = {}

        for symbol in SYMBOLS:
            # Get OI and price data
            data = pd.read_sql(f'''
                SELECT oi.ts, oi.oi_value, p.close
                FROM open_interest oi
                JOIN ohlcv_1h p ON oi.ts = p.ts AND oi.symbol = p.symbol
                WHERE oi.symbol="{symbol}"
                ORDER BY oi.ts DESC
                LIMIT {self.lookback + 48}
            ''', conn)

            if len(data) < self.lookback + 24:
                ic_values[symbol] = 0.01
                continue

            data['ts'] = pd.to_datetime(data['ts'])
            data = data.set_index('ts').sort_index()

            # Compute factor and past returns
            data['oi_chg'] = data['oi_value'].pct_change(24)
            data['past_ret'] = data['close'].pct_change(6)
            data = data.dropna()

            if len(data) < self.lookback:
                ic_values[symbol] = 0.01
                continue

            # Rolling IC
            ic = data['oi_chg'].rolling(self.lookback).corr(data['past_ret'])
            ic_values[symbol] = max(abs(ic.iloc[-1]), 0.01)

        if close_conn:
            conn.close()

        # Normalize weights
        total = sum(ic_values.values())
        weights = {s: v / total for s, v in ic_values.items()}

        return weights


# ============================================================
#  CLI
# ============================================================

if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Signal Generator')
    parser.add_argument('--live', action='store_true', help='Real-time mode')
    parser.add_argument('--interval', type=int, default=60, help='Update interval (seconds)')
    args = parser.parse_args()

    gen = SignalGenerator()
    ic_calc = ICWeightCalculator()

    if args.live:
        print(f'Starting live signal monitoring (interval={args.interval}s)')
        print('Press Ctrl+C to stop\n')

        import time
        while True:
            try:
                conn = sqlite3.connect(DB_PATH)

                # Get signals
                signals = gen.get_all_signals(conn)
                weights = ic_calc.get_weights(conn)

                # Print status
                print(f'\n[{datetime.now().strftime("%H:%M:%S")}]')
                print(f'  {"Symbol":<6} {"Signal":<8} {"Factor":>10} {"Weight":>8} {"Action":<15}')
                print(f'  {"-"*50}')

                for symbol in SYMBOLS:
                    if symbol in signals:
                        sig = signals[symbol]
                        weight = weights.get(symbol, 0)
                        signal_str = {1: 'LONG', -1: 'SHORT', 0: 'FLAT'}[sig['signal']]
                        print(f'  {symbol:<6} {signal_str:<8} {sig["factor_value"]:>+10.4f} {weight:>8.1%} {sig["action"]:<15}')

                conn.close()
                time.sleep(args.interval)

            except KeyboardInterrupt:
                print('\nStopped.')
                break
    else:
        # Single run
        conn = sqlite3.connect(DB_PATH)

        print('='*60)
        print('  Current Signals')
        print('='*60)

        signals = gen.get_all_signals(conn)
        weights = ic_calc.get_weights(conn)

        print(f'\n  {"Symbol":<6} {"Signal":<8} {"Factor":>10} {"P_High":>10} {"P_Low":>10} {"Weight":>8} {"Action":<15}')
        print(f'  {"-"*70}')

        for symbol in SYMBOLS:
            if symbol in signals:
                sig = signals[symbol]
                weight = weights.get(symbol, 0)
                signal_str = {1: 'LONG', -1: 'SHORT', 0: 'FLAT'}[sig['signal']]
                print(f'  {symbol:<6} {signal_str:<8} {sig["factor_value"]:>+10.4f} {sig["p_high"]:>10.4f} {sig["p_low"]:>10.4f} {weight:>8.1%} {sig["action"]}')

        conn.close()
