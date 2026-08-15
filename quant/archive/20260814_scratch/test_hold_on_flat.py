"""
Experiment: What happens if FLAT means HOLD (only exit via TP/SL/Trail/Timeout/Reversal)?
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import numpy as np

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

DB_PATH = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB_PATH)

ohlcv = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h ORDER BY ts", conn)
oi = pd.read_sql("SELECT ts, symbol, oi_value FROM open_interest ORDER BY ts", conn)
conn.close()

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33, fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24,
    bar_hours=6, bars_per_year=1460, leverage=1.0
)

print("=" * 90)
print("  对比实验: FLAT平仓 (当前逻辑) vs FLAT持仓 (由 TP/SL/Trail/24h超时 出场)")
print("=" * 90)

class HoldOnFlatEngine(SLTPEngine):
    """Modified engine where signal == 0 means HOLD, not exit."""
    def run(self, df, signal, **kwargs):
        # In this engine, only new_sig == -pos (reversal) closes, new_sig == 0 keeps holding
        # Let's run custom loop
        signal = signal.reindex(df.index).fillna(0).astype(int)
        n = len(df)
        equity = np.ones(n)
        cost_events = np.zeros(n)
        cost_sizes = np.zeros(n)
        
        pos = 0
        entry_idx = 0
        entry_price = 0.0
        stop_price = 0.0
        initial_stop = 0.0
        tp_price = 0.0
        bars_held = 0
        peak_price = 0.0
        current_mae = 0.0
        current_mfe = 0.0
        current_funding = 0.0
        stop_slip = self.slippage * self.stop_slippage_mult
        trades = []
        
        for i in range(1, n):
            o = df['open'].iloc[i]
            h = df['high'].iloc[i]
            l = df['low'].iloc[i]
            c = df['close'].iloc[i]
            new_sig = signal.iloc[i - 1]
            action_taken = False
            
            if pos != 0:
                bars_held += 1
                if pos == 1:
                    current_mae = min(current_mae, (l / entry_price - 1.0))
                    current_mfe = max(current_mfe, (h / entry_price - 1.0))
                else:
                    current_mae = min(current_mae, (1.0 - h / entry_price))
                    current_mfe = max(current_mfe, (1.0 - l / entry_price))
                    
                # Trailing stop
                if self.trailing_sl > 0 and i >= 2:
                    prev_h = df['high'].iloc[i - 1]
                    prev_l = df['low'].iloc[i - 1]
                    if pos == 1:
                        peak_price = max(peak_price, prev_h)
                        stop_price = max(stop_price, peak_price * (1 - self.trailing_sl))
                    else:
                        peak_price = min(peak_price, prev_l)
                        stop_price = min(stop_price, peak_price * (1 + self.trailing_sl))
                        
                # SL check
                if not action_taken and ((pos == 1 and l <= stop_price) or (pos == -1 and h >= stop_price)):
                    exit_p = stop_price * (1.0 - stop_slip) if pos == 1 else stop_price * (1.0 + stop_slip)
                    trades.append(self._make_trade_dict(entry_idx, i, pos, entry_price, exit_p, 'sl', bars_held, self.pos_size, current_mae, current_mfe, initial_stop, current_funding))
                    pos = 0; bars_held = 0; action_taken = True
                    
                # TP check
                if not action_taken and ((pos == 1 and h >= tp_price) or (pos == -1 and l <= tp_price)):
                    exit_p = tp_price * (1.0 - self.slippage) if pos == 1 else tp_price * (1.0 + self.slippage)
                    trades.append(self._make_trade_dict(entry_idx, i, pos, entry_price, exit_p, 'tp', bars_held, self.pos_size, current_mae, current_mfe, initial_stop, current_funding))
                    pos = 0; bars_held = 0; action_taken = True
                    
                # Timeout check (24 hours = 4 bars)
                if not action_taken and self.max_hold > 0 and bars_held >= self.max_hold:
                    exit_p = o * (1.0 - self.slippage) if pos == 1 else o * (1.0 + self.slippage)
                    trades.append(self._make_trade_dict(entry_idx, i, pos, entry_price, exit_p, 'timeout_24h', bars_held, self.pos_size, current_mae, current_mfe, initial_stop, current_funding))
                    pos = 0; bars_held = 0; action_taken = True
                    
                # Reversal check (ONLY when new_sig == -pos, NOT new_sig == 0!)
                if not action_taken and new_sig == -pos:
                    exit_p = o * (1.0 - self.slippage) if pos == 1 else o * (1.0 + self.slippage)
                    trades.append(self._make_trade_dict(entry_idx, i, pos, entry_price, exit_p, 'reversal', bars_held, self.pos_size, current_mae, current_mfe, initial_stop, current_funding))
                    pos = 0; bars_held = 0
                    # open reverse
                    pos = new_sig
                    entry_idx = i
                    entry_price = o * (1.0 + self.slippage) if pos == 1 else o * (1.0 - self.slippage)
                    stop_price = entry_price * (1 - self.fixed_sl) if pos == 1 else entry_price * (1 + self.fixed_sl)
                    initial_stop = stop_price
                    tp_price = entry_price * (1 + self.take_profit) if pos == 1 else entry_price * (1 - self.take_profit)
                    peak_price = entry_price
                    current_mae = 0.0; current_mfe = 0.0; current_funding = 0.0
                    
            elif new_sig != 0:
                pos = new_sig
                entry_idx = i
                entry_price = o * (1.0 + self.slippage) if pos == 1 else o * (1.0 - self.slippage)
                stop_price = entry_price * (1 - self.fixed_sl) if pos == 1 else entry_price * (1 + self.fixed_sl)
                initial_stop = stop_price
                tp_price = entry_price * (1 + self.take_profit) if pos == 1 else entry_price * (1 - self.take_profit)
                peak_price = entry_price
                bars_held = 0
                current_mae = 0.0; current_mfe = 0.0; current_funding = 0.0
                
        # Calculate stats
        st = self._calc_stats(df, trades, equity, cost_events, cost_sizes)
        return st, trades, equity

for sym in ['ETH', 'BTC', 'ZEC', 'HYPE']:
    d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
    if d6 is None: continue
    d6 = d6.dropna(subset=['chg'])
    
    eng_cur = SLTPEngine(**ENGINE_PARAMS)
    s_cur, t_cur, _ = eng_cur.run(d6[['open', 'high', 'low', 'close']], d6['signal'])
    
    eng_hold = HoldOnFlatEngine(**ENGINE_PARAMS)
    s_hold, t_hold, _ = eng_hold.run(d6[['open', 'high', 'low', 'close']], d6['signal'])
    
    print(f"\n【标的: {sym} 全周期对比】")
    print(f"  当前逻辑 (FLAT即平仓 6h离场) : 交易 {len(t_cur):>4} 笔 | 胜率: {s_cur.get('WR%',0):>5.1f}% | PF: {s_cur.get('PF',0):>4.2f} | 收益: {s_cur.get('TotalRet%',0):>+7.1f}% | 出场: {s_cur.get('ExitTypes',{})}")
    print(f"  完整持仓 (FLAT保持 24h超时)  : 交易 {len(t_hold):>4} 笔 | 胜率: {s_hold.get('WR%',0):>5.1f}% | PF: {s_hold.get('PF',0):>4.2f} | 收益: {s_hold.get('TotalRet%',0):>+7.1f}% | 出场: {s_hold.get('ExitTypes',{})}")

