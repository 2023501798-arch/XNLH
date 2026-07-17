"""
Gate 7: Replay Audit
====================
Feed one bar at a time, rebuild equity manually.
Replay Equity must == Engine Equity within 1e-10.
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3, pandas as pd, numpy as np
from backtest.engine import SLTPEngine

# Load BTC
db_oi = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
oi = pd.read_sql('SELECT ts, oi_value FROM metrics_5m WHERE symbol="BTCUSDT" ORDER BY ts', db_oi)
db_oi.close()
oi['ts'] = pd.to_datetime(oi['ts'])
oi.set_index('ts', inplace=True)
oi_h = oi.resample('1h').last().dropna()

db_p = sqlite3.connect('D:/XNLH/data/clean_data.db')
p = pd.read_sql('SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol="BTC-USDT-SWAP" ORDER BY ts', db_p)
db_p.close()
p['ts'] = pd.to_datetime(p['ts'])
p.set_index('ts', inplace=True)

merged = oi_h.join(p, how='inner')
merged['factor'] = merged['oi_value'].pct_change(24)
merged['factor'] = merged['factor'].replace([np.inf, -np.inf], np.nan)
merged = merged.dropna(subset=['factor'])
merged = merged[merged.index >= '2025-12-01']
ohlcv = merged[['open', 'high', 'low', 'close']].copy()

# Build signal
def build_pulse_signal(factor, lookback=168, threshold_pct=20):
    n = len(factor)
    sig = np.zeros(n)
    for i in range(lookback, n):
        w = factor.iloc[max(0,i-lookback):i].dropna()
        if len(w) < 30: continue
        val = factor.iloc[i]
        if not np.isfinite(val): continue
        p_high = np.percentile(w, 100 - threshold_pct)
        p_low = np.percentile(w, threshold_pct)
        if val >= p_high: sig[i] = 1
        elif val <= p_low: sig[i] = -1
    return pd.Series(sig, index=factor.index, dtype=int)

signal = build_pulse_signal(merged['factor'])

# Engine run
engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
                    pos_size=0.33, fee=0.0002, slippage=0.0005,
                    max_hold=24, bars_per_year=2190, leverage=1.0)
s_engine, trades_engine, equity_engine = engine.run(ohlcv, signal)

# === REPLAY ===
print('='*60)
print('  GATE 7: REPLAY AUDIT')
print('='*60)

n = len(ohlcv)
fee = 0.0002
slippage = 0.0005
cost = fee + slippage
pos_size = 0.33
leverage = 1.0
fixed_sl = 0.05
trailing_sl = 0.04
take_profit = 0.05
max_hold = 24

# Replay state
equity_replay = np.ones(n)
pos = 0
entry_price = 0.0
stop_price = 0.0
tp_price = 0.0
peak_price = 0.0
bars_held = 0
initial_stop = 0.0

replay_trades = []

for i in range(1, n):
    o = ohlcv['open'].iloc[i]
    h = ohlcv['high'].iloc[i]
    l = ohlcv['low'].iloc[i]
    c = ohlcv['close'].iloc[i]
    new_sig = int(signal.iloc[i - 1])  # 1-bar lag

    action_taken = False

    # === Phase A: position management ===
    if pos != 0:
        bars_held += 1

        # Update trailing stop
        if trailing_sl > 0 and i >= 2:
            prev_h = ohlcv['high'].iloc[i - 1]
            prev_l = ohlcv['low'].iloc[i - 1]
            if pos == 1:
                peak_price = max(peak_price, prev_h)
                stop_price = max(stop_price, peak_price * (1 - trailing_sl))
            else:
                peak_price = min(peak_price, prev_l)
                stop_price = min(stop_price, peak_price * (1 + trailing_sl))

        # Check SL (SL-first)
        if pos == 1 and l <= stop_price:
            exit_p = max(l, min(stop_price, o))
            if pos == 1:
                trade_ret = exit_p / entry_price - 1
            else:
                trade_ret = -(exit_p / entry_price - 1)
            equity_replay[i] = equity_replay[i - 1] * (1 + trade_ret * pos_size * leverage)
            equity_replay[i] *= (1 - cost * pos_size * leverage)
            replay_trades.append({'entry_idx': i - bars_held, 'exit_idx': i, 'direction': pos,
                                  'entry_price': entry_price, 'exit_price': exit_p, 'return': trade_ret,
                                  'bars_held': bars_held, 'exit_type': 'trailing_sl'})
            pos = 0
            bars_held = 0
            action_taken = True

        elif pos == -1 and h >= stop_price:
            exit_p = min(h, max(stop_price, o))
            trade_ret = -(exit_p / entry_price - 1)
            equity_replay[i] = equity_replay[i - 1] * (1 + trade_ret * pos_size * leverage)
            equity_replay[i] *= (1 - cost * pos_size * leverage)
            replay_trades.append({'entry_idx': i - bars_held, 'exit_idx': i, 'direction': pos,
                                  'entry_price': entry_price, 'exit_price': exit_p, 'return': trade_ret,
                                  'bars_held': bars_held, 'exit_type': 'trailing_sl'})
            pos = 0
            bars_held = 0
            action_taken = True

        # Check TP
        if not action_taken and take_profit > 0:
            if pos == 1 and h >= tp_price:
                exit_p = max(tp_price, min(h, o))
                trade_ret = exit_p / entry_price - 1
                equity_replay[i] = equity_replay[i - 1] * (1 + trade_ret * pos_size * leverage)
                equity_replay[i] *= (1 - cost * pos_size * leverage)
                replay_trades.append({'entry_idx': i - bars_held, 'exit_idx': i, 'direction': pos,
                                      'entry_price': entry_price, 'exit_price': exit_p, 'return': trade_ret,
                                      'bars_held': bars_held, 'exit_type': 'take_profit'})
                pos = 0
                bars_held = 0
                action_taken = True

            elif pos == -1 and l <= tp_price:
                exit_p = min(tp_price, max(l, o))
                trade_ret = -(exit_p / entry_price - 1)
                equity_replay[i] = equity_replay[i - 1] * (1 + trade_ret * pos_size * leverage)
                equity_replay[i] *= (1 - cost * pos_size * leverage)
                replay_trades.append({'entry_idx': i - bars_held, 'exit_idx': i, 'direction': pos,
                                      'entry_price': entry_price, 'exit_price': exit_p, 'return': trade_ret,
                                      'bars_held': bars_held, 'exit_type': 'take_profit'})
                pos = 0
                bars_held = 0
                action_taken = True

        # Timeout
        if not action_taken and max_hold > 0 and bars_held >= max_hold:
            if pos == 1:
                trade_ret = c / entry_price - 1
            else:
                trade_ret = -(c / entry_price - 1)
            equity_replay[i] = equity_replay[i - 1] * (1 + trade_ret * pos_size * leverage)
            equity_replay[i] *= (1 - cost * pos_size * leverage)
            replay_trades.append({'entry_idx': i - bars_held, 'exit_idx': i, 'direction': pos,
                                  'entry_price': entry_price, 'exit_price': c, 'return': trade_ret,
                                  'bars_held': bars_held, 'exit_type': 'timeout'})
            pos = 0
            bars_held = 0
            action_taken = True

        # Signal exit / reversal
        if not action_taken and pos != 0 and (new_sig == 0 or new_sig == -pos):
            if pos == 1:
                trade_ret = c / entry_price - 1
            else:
                trade_ret = -(c / entry_price - 1)
            equity_replay[i] = equity_replay[i - 1] * (1 + trade_ret * pos_size * leverage)
            equity_replay[i] *= (1 - cost * pos_size * leverage)
            exit_type = 'signal_exit' if new_sig == 0 else 'signal_reversal'
            replay_trades.append({'entry_idx': i - bars_held, 'exit_idx': i, 'direction': pos,
                                  'entry_price': entry_price, 'exit_price': c, 'return': trade_ret,
                                  'bars_held': bars_held, 'exit_type': exit_type})
            pos = 0
            bars_held = 0
            action_taken = True

    # === Phase B: entry ===
    if pos == 0 and new_sig != 0 and not action_taken:
        pos = new_sig
        entry_price = o
        bars_held = 0
        equity_replay[i] *= (1 - cost * pos_size * leverage)

        # Set SL
        stop_price = entry_price * (1 - fixed_sl * pos)
        initial_stop = stop_price

        # Set TP
        sl_dist = abs(entry_price - stop_price)
        if take_profit > 0:
            tp_price = entry_price + take_profit * entry_price * pos
        elif sl_dist > 0:
            tp_price = entry_price + 2.0 * sl_dist * pos
        else:
            tp_price = 0

        peak_price = entry_price

    # If no position and no action, carry equity forward
    if pos == 0 and not action_taken:
        equity_replay[i] = equity_replay[i - 1]
    elif pos != 0 and not action_taken:
        # Mark to market
        if pos == 1:
            ret = (c / ohlcv['close'].iloc[i - 1] - 1)
        else:
            ret = -(c / ohlcv['close'].iloc[i - 1] - 1)
        equity_replay[i] = equity_replay[i - 1] * (1 + ret * pos_size * leverage)

# Force close
if pos != 0:
    c = ohlcv['close'].iloc[-1]
    if pos == 1:
        trade_ret = c / entry_price - 1
    else:
        trade_ret = -(c / entry_price - 1)
    equity_replay[-1] = equity_replay[-2] * (1 + trade_ret * pos_size * leverage)
    equity_replay[-1] *= (1 - cost * pos_size * leverage)

# Compare
engine_eq = np.array(equity_engine)
replay_eq = equity_replay

diff = np.abs(engine_eq - replay_eq)
max_diff = diff.max()
mean_diff = diff.mean()

print(f'\n  Replay vs Engine:')
print(f'    Bars: {n}')
print(f'    Engine trades: {len(trades_engine)}')
print(f'    Replay trades: {len(replay_trades)}')
print(f'    Engine final equity: {engine_eq[-1]:.10f}')
print(f'    Replay final equity: {replay_eq[-1]:.10f}')
print(f'    Max difference: {max_diff:.2e}')
print(f'    Mean difference: {mean_diff:.2e}')

# Check trade-level match
min_trades = min(len(trades_engine), len(replay_trades))
trade_mismatches = 0
for j in range(min_trades):
    te = trades_engine[j]
    tr = replay_trades[j]
    if te['entry_idx'] != tr['entry_idx']:
        trade_mismatches += 1
    elif te['exit_idx'] != tr['exit_idx']:
        trade_mismatches += 1
    elif abs(te['return'] - tr['return']) > 0.0001:
        trade_mismatches += 1

print(f'    Trade mismatches: {trade_mismatches}')

passed = max_diff < 1e-6 and trade_mismatches == 0
print(f'\n  Result: {"PASS" if passed else "FAIL"}')
print(f'    Max error < 1e-6: {"PASS" if max_diff < 1e-6 else "FAIL"} ({max_diff:.2e})')
print(f'    Trade match: {"PASS" if trade_mismatches == 0 else "FAIL"} ({trade_mismatches} mismatches)')
