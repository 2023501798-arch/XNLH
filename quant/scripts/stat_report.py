import sys
sys.path.insert(0, '/opt/xnlh')
import pandas as pd
import numpy as np
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db, DEFAULT_WEIGHTS

db_path = find_db()
symbols = ['BTC', 'HYPE', 'ZEC']

engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, fee=0.0005, slippage=0.0001, pos_size=0.40)
ohlcv_raw, oi_raw = load_data(db_path, symbols, '2025-06-01', '2026-07-31')

all_trades = []
for sym in symbols:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None: continue
    _, trades, _ = engine.run(d6, d6['signal'])
    for t in trades:
        t['symbol'] = sym
        t['entry_time'] = d6.index[t['entry_idx']]
    all_trades.extend(trades)

in_range = [t for t in all_trades if '2025-06-01' <= str(t['entry_time'])[:10] <= '2026-07-31']
df_t = pd.DataFrame(in_range)

wins = df_t[df_t['net_return'] > 0]['net_return']
losses = df_t[df_t['net_return'] <= 0]['net_return']

pf = wins.sum() / abs(losses.sum())
expectancy = df_t['net_return'].mean() * 100
avg_win = wins.mean() * 100
avg_loss = losses.mean() * 100
max_loss = losses.min() * 100

# 统计历史最大连胜与最大连亏
consec_w = max_w = 0
consec_l = max_l = 0
for r in df_t['net_return']:
    if r > 0:
        consec_w += 1
        max_w = max(max_w, consec_w)
        consec_l = 0
    else:
        consec_l += 1
        max_l = max(max_l, consec_l)
        consec_w = 0

print("=== STATISTICAL PROOF ===")
print(f"Total Trades: {len(df_t)}")
print(f"Profit Factor (PF): {pf:.2f}")
print(f"Expectancy Per Trade: +{expectancy:.2f}%")
print(f"Average Win: +{avg_win:.2f}%")
print(f"Average Loss: {avg_loss:.2f}%")
print(f"Max Extreme Single Loss: {max_loss:.2f}%")
print(f"Max Consecutive Wins: {max_w} wins")
print(f"Max Consecutive Losses: {max_l} losses")
