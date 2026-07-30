"""
Orderbook Backtesting Engine v2
================================
Clean rewrite. Tested and verified.

核心逻辑:
- Entry: signal fires → buy next bar with slippage
- Exit: trailing stop / hard stop / time limit
- PnL: (exit_price/entry_price - 1) * margin * leverage - fees
"""
import pandas as pd
import numpy as np


class OBEngine:
    def __init__(self, fee_taker=0.0005, fee_maker=0.0002,
                 slippage_bps=1.0, latency_bars=1,
                 max_hold_hours=4, trailing_stop_pct=5.0,
                 hard_stop_pct=5.0, pos_pct=0.1, leverage=2.0):
        self.fee_taker = fee_taker
        self.fee_maker = fee_maker
        self.slippage_bps = slippage_bps
        self.latency_bars = latency_bars
        self.max_hold_hours = max_hold_hours
        self.trailing_stop_pct = trailing_stop_pct / 100.0
        self.hard_stop_pct = hard_stop_pct / 100.0
        self.pos_pct = pos_pct
        self.leverage = leverage

    def run(self, data, signals):
        """
        data: DataFrame with 'timestamp', 'last_price' columns
        signals: Series, 1=enter long, 0=nothing
        """
        prices = data['last_price'].values
        times = pd.to_datetime(data['timestamp']).values  # ensure pandas datetime
        N = len(data)

        capital = 1.0
        position = None  # {'entry_price', 'entry_time', 'margin', 'peak'}
        trades = []
        equity = []

        for i in range(N):
            price = prices[i]
            t = times[i]

            # === CHECK EXIT ===
            if position is not None:
                # Update peak
                if price > position['peak']:
                    position['peak'] = price

                ret_from_entry = price / position['entry_price'] - 1
                ret_from_peak = price / position['peak'] - 1
                td = pd.Timestamp(t) - pd.Timestamp(position['entry_time'])
                hours_held = td.total_seconds() / 3600
                exit_reason = None
                if ret_from_entry <= -self.hard_stop_pct:
                    exit_reason = 'hard_stop'
                elif ret_from_entry > 0 and ret_from_peak <= -self.trailing_stop_pct:
                    exit_reason = 'trailing_stop'
                elif hours_held >= self.max_hold_hours:
                    exit_reason = 'time_exit'

                if exit_reason:
                    # Apply exit slippage
                    exit_slip = price * self.slippage_bps / 10000
                    exit_price = price - exit_slip  # sell lower

                    actual_ret = exit_price / position['entry_price'] - 1

                    # Fee
                    is_taker = exit_reason == 'hard_stop'
                    fee_rate = self.fee_taker if is_taker else self.fee_maker
                    fee = position['margin'] * fee_rate

                    # PnL = margin * return * leverage - fee
                    pnl = position['margin'] * actual_ret * self.leverage - fee
                    capital += position['margin'] + pnl

                    trades.append({
                        'entry_time': position['entry_time'],
                        'exit_time': t,
                        'entry_price': position['entry_price'],
                        'exit_price': exit_price,
                        'return': actual_ret,
                        'pnl_on_capital': pnl,
                        'reason': exit_reason,
                        'hours': hours_held,
                        'peak_ret': position['peak'] / position['entry_price'] - 1,
                    })
                    position = None

            # === CHECK ENTRY ===
            if position is None and i >= self.latency_bars:
                sig_idx = i - self.latency_bars
                if sig_idx >= 0 and signals.iloc[sig_idx] == 1:
                    # Apply entry slippage
                    entry_slip = price * self.slippage_bps / 10000
                    entry_price = price + entry_slip  # buy higher

                    margin = capital * self.pos_pct
                    if margin > 0.01:
                        position = {
                            'entry_price': entry_price,
                            'entry_time': t,
                            'margin': margin,
                            'peak': entry_price,
                        }
                        capital -= margin

            # Track equity
            eq = capital
            if position:
                eq += position['margin'] * (price / position['entry_price'])
            equity.append({'timestamp': t, 'equity': eq})

        # Close any remaining position
        if position:
            price = prices[-1]
            exit_slip = price * self.slippage_bps / 10000
            exit_price = price - exit_slip
            actual_ret = exit_price / position['entry_price'] - 1
            fee = position['margin'] * self.fee_taker
            pnl = position['margin'] * actual_ret * self.leverage - fee
            capital += position['margin'] + pnl
            trades.append({
                'entry_time': position['entry_time'],
                'exit_time': times[-1],
                'entry_price': position['entry_price'],
                'exit_price': exit_price,
                'return': actual_ret,
                'pnl_on_capital': pnl,
                'reason': 'end_of_data',
                'hours': 0,
                'peak_ret': position['peak'] / position['entry_price'] - 1,
            })

        return trades, pd.DataFrame(equity)

    def summary(self, trades, equity_df):
        if not trades:
            return {'trades': 0, 'return': 0, 'mdd': 0, 'win_rate': 0,
                    'avg_return': 0, 'profit_factor': 0, 'sharpe': 0,
                    'avg_win': 0, 'avg_loss': 0}

        wins = [t for t in trades if t['pnl_on_capital'] > 0]
        losses = [t for t in trades if t['pnl_on_capital'] <= 0]

        eq = equity_df['equity'].values
        peak = np.maximum.accumulate(eq)
        dd = (eq - peak) / peak

        win_rets = [t['return'] for t in wins]
        loss_rets = [t['return'] for t in losses]

        return {
            'trades': len(trades),
            'wins': len(wins),
            'losses': len(losses),
            'win_rate': len(wins) / len(trades) * 100 if trades else 0,
            'avg_return': np.mean([t['return'] for t in trades]) * 100,
            'avg_win': np.mean(win_rets) * 100 if win_rets else 0,
            'avg_loss': np.mean(loss_rets) * 100 if loss_rets else 0,
            'total_return': (eq[-1] / eq[0] - 1) * 100,
            'max_drawdown': dd.min() * 100,
            'profit_factor': abs(sum(t['pnl_on_capital'] for t in wins)) / abs(sum(t['pnl_on_capital'] for t in losses)) if losses and sum(t['pnl_on_capital'] for t in losses) != 0 else float('inf'),
        }
