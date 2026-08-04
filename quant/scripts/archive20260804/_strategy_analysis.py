#!/usr/bin/env python3
"""
Deep analysis: Is the strategy permanently failing or temporarily drawing down?
Compare profitable period vs drawdown period across multiple dimensions.
"""
import sys
sys.path.insert(0, r'D:\XNLH\quant')

import pandas as pd
import numpy as np
import sqlite3
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal
from collections import defaultdict

DB = r"D:\XNLH\quant\data\alpha_os.db"
SYMBOLS = ['BTC', 'HYPE', 'ZEC']
WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}
INITIAL_CAPITAL = 547.0

# Load data
warmup_start = (pd.Timestamp('2025-06-01') - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
end_str = (pd.Timestamp('2026-07-31') + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
conn = sqlite3.connect(DB)
sym_filter = ' OR '.join(f"symbol LIKE '%{s}%'" for s in SYMBOLS)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{warmup_start}' AND ts < '{end_str}' AND ({sym_filter})", conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{warmup_start}' AND ts < '{end_str}' AND ({sym_filter})", conn)
conn.close()

# Run backtest
engine = SLTPEngine(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee=0.0005, slippage=0.0001, pos_size=0.40, leverage=1.0, max_hold=4,
)

all_trades = []
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None:
        continue
    _, trades, _ = engine.run(d6, d6['signal'])
    for t in trades:
        t['symbol'] = sym
        ei = min(t['entry_idx'], len(d6)-1)
        xi = min(t['exit_idx'], len(d6)-1)
        t['entry_time'] = str(d6.index[ei])
        t['exit_time'] = str(d6.index[xi])
    all_trades.extend(trades)

all_trades.sort(key=lambda x: x['exit_time'])
in_range = [t for t in all_trades if '2025-06-01' <= t['entry_time'][:10] <= '2026-07-31']

# ============================================================
# 1. Split into periods: Profitable vs Drawdown
# ============================================================
print("=" * 80)
print("  1. PERIOD COMPARISON: Profitable vs Drawdown")
print("=" * 80)

# Define periods
periods = {
    '2025-06 ~ 2025-12 (H1 2025)': [t for t in in_range if t['entry_time'][:7] <= '2025-12'],
    '2026-01 ~ 2026-06.21 (H1 2026 profitable)': [t for t in in_range if '2026-01' <= t['entry_time'][:7] <= '2026-06' and t['entry_time'][:10] <= '2026-06-21'],
    '2026-06.22 ~ 2026-07.31 (Drawdown period)': [t for t in in_range if t['entry_time'][:10] >= '2026-06-22'],
}

for label, trades in periods.items():
    if not trades:
        continue
    wins = [t for t in trades if t['net_return'] > 0]
    losses = [t for t in trades if t['net_return'] <= 0]
    win_rate = len(wins) / len(trades) * 100
    avg_win = np.mean([t['net_return'] for t in wins]) if wins else 0
    avg_loss = np.mean([t['net_return'] for t in losses]) if losses else 0
    avg_pnl = np.mean([t['net_return'] for t in trades])
    # Exit type distribution
    exit_types = defaultdict(int)
    for t in trades:
        exit_types[t['exit_type']] += 1
    # Hold time
    avg_hold = np.mean([t['bars_held'] for t in trades])
    
    print(f"\n  {label}")
    print(f"    Trades: {len(trades)}  WR: {win_rate:.1f}%  AvgPnL: {avg_pnl*100:+.3f}%")
    print(f"    AvgWin: {avg_win*100:+.3f}%  AvgLoss: {avg_loss*100:+.3f}%  PF: {abs(avg_win*wins.__len__()/ (avg_loss*len(losses))) if losses and avg_loss != 0 else 0:.2f}")
    print(f"    AvgHold: {avg_hold:.1f} bars ({avg_hold*6:.0f}h)")
    print(f"    Exit types:")
    for et, cnt in sorted(exit_types.items(), key=lambda x: -x[1]):
        print(f"      {et:>25}: {cnt:>4} ({cnt/len(trades)*100:.1f}%)")

# ============================================================
# 2. Monthly trend analysis
# ============================================================
print("\n" + "=" * 80)
print("  2. MONTHLY TREND ANALYSIS")
print("=" * 80)
print(f"  {'Month':<10} {'Trades':>7} {'WR':>6} {'AvgPnL':>9} {'AvgWin':>9} {'AvgLoss':>9} {'PF':>6} {'TP%':>5} {'SL%':>5} {'Trail%':>6} {'TO%':>5}")
print("  " + "-" * 95)

for month in sorted(set(t['entry_time'][:7] for t in in_range)):
    mt = [t for t in in_range if t['entry_time'][:7] == month]
    wins = [t for t in mt if t['net_return'] > 0]
    losses = [t for t in mt if t['net_return'] <= 0]
    wr = len(wins) / len(mt) * 100
    avg_win = np.mean([t['net_return'] for t in wins]) if wins else 0
    avg_loss = np.mean([t['net_return'] for t in losses]) if losses else 0
    avg_pnl = np.mean([t['net_return'] for t in mt])
    
    gross_win = sum(t['net_return'] for t in wins) if wins else 0
    gross_loss = abs(sum(t['net_return'] for t in losses)) if losses else 0
    pf = gross_win / gross_loss if gross_loss > 0 else 0
    
    tp_pct = sum(1 for t in mt if 'take_profit' in t['exit_type']) / len(mt) * 100
    sl_pct = sum(1 for t in mt if 'fixed_sl' in t['exit_type']) / len(mt) * 100
    trail_pct = sum(1 for t in mt if 'trailing' in t['exit_type']) / len(mt) * 100
    to_pct = sum(1 for t in mt if 'timeout' in t['exit_type'] or 'signal' in t['exit_type']) / len(mt) * 100
    
    print(f"  {month:<10} {len(mt):>7} {wr:>5.1f}% {avg_pnl*100:>+8.3f}% {avg_win*100:>+8.3f}% {avg_loss*100:>+8.3f}% {pf:>5.2f} {tp_pct:>4.1f}% {sl_pct:>4.1f}% {trail_pct:>5.1f}% {to_pct:>4.1f}%")

# ============================================================
# 3. Per-symbol analysis during drawdown
# ============================================================
print("\n" + "=" * 80)
print("  3. PER-SYMBOL ANALYSIS: Profitable vs Drawdown")
print("=" * 80)

for sym in SYMBOLS:
    print(f"\n  --- {sym} ---")
    sym_trades = [t for t in in_range if t['symbol'] == sym]
    
    for label, start, end in [('Profitable (before 6/22)', '2025-06-01', '2026-06-21'),
                               ('Drawdown (6/22 ~ 7/31)', '2026-06-22', '2026-07-31')]:
        period_trades = [t for t in sym_trades if start <= t['entry_time'][:10] <= end]
        if not period_trades:
            continue
        wins = [t for t in period_trades if t['net_return'] > 0]
        losses = [t for t in period_trades if t['net_return'] <= 0]
        wr = len(wins) / len(period_trades) * 100
        avg_pnl = np.mean([t['net_return'] for t in period_trades])
        avg_win = np.mean([t['net_return'] for t in wins]) if wins else 0
        avg_loss = np.mean([t['net_return'] for t in losses]) if losses else 0
        
        # Long vs Short
        longs = [t for t in period_trades if t['direction'] == 1]
        shorts = [t for t in period_trades if t['direction'] == -1]
        long_wr = len([t for t in longs if t['net_return'] > 0]) / len(longs) * 100 if longs else 0
        short_wr = len([t for t in shorts if t['net_return'] > 0]) / len(shorts) * 100 if shorts else 0
        
        print(f"    {label}:")
        print(f"      Trades={len(period_trades)}  WR={wr:.1f}%  AvgPnL={avg_pnl*100:+.3f}%  AvgWin={avg_win*100:+.3f}%  AvgLoss={avg_loss*100:+.3f}%")
        print(f"      Longs={len(longs)} (WR={long_wr:.1f}%)  Shorts={len(shorts)} (WR={short_wr:.1f}%)")

# ============================================================
# 4. Rolling win rate (30-trade window)
# ============================================================
print("\n" + "=" * 80)
print("  4. ROLLING WIN RATE (30-trade window)")
print("=" * 80)

window = 30
rolling_wr = []
for i in range(len(in_range) - window):
    chunk = in_range[i:i+window]
    wr = sum(1 for t in chunk if t['net_return'] > 0) / window * 100
    rolling_wr.append({
        'start_time': chunk[0]['exit_time'],
        'end_time': chunk[-1]['exit_time'],
        'wr': wr,
        'avg_pnl': np.mean([t['net_return'] for t in chunk]),
    })

# Print every 50th entry
print(f"  {'Period':<45} {'WR':>6} {'AvgPnL':>9}")
print("  " + "-" * 65)
for i in range(0, len(rolling_wr), 50):
    r = rolling_wr[i]
    print(f"  {r['start_time'][:10]} ~ {r['end_time'][:10]}                    {r['wr']:>5.1f}% {r['avg_pnl']*100:>+8.3f}%")

if rolling_wr:
    last = rolling_wr[-1]
    print(f"  {last['start_time'][:10]} ~ {last['end_time'][:10]}                    {last['wr']:>5.1f}% {last['avg_pnl']*100:>+8.3f}%")

# ============================================================
# 5. Factor IC analysis (monthly)
# ============================================================
print("\n" + "=" * 80)
print("  5. FACTOR IC ANALYSIS (Monthly)")
print("=" * 80)

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None:
        continue
    
    print(f"\n  --- {sym} ---")
    print(f"  {'Month':<10} {'IC':>8} {'ICIR':>8} {'Longs':>6} {'Shorts':>7} {'FLAT':>5}")
    print("  " + "-" * 50)
    
    for month in sorted(set(str(idx)[:7] for idx in d6.index)):
        month_data = d6[d6.index.strftime('%Y-%m') == month]
        if len(month_data) < 10:
            continue
        
        # IC: correlation between factor value and forward return
        factor = month_data['oiv_chg_6h'] if 'oiv_chg_6h' in month_data.columns else month_data.iloc[:, 0]
        # Use 6h forward return
        fwd_ret = month_data['close'].pct_change(1).shift(-1)
        valid = ~(factor.isna() | fwd_ret.isna())
        if valid.sum() < 5:
            continue
        
        ic = factor[valid].corr(fwd_ret[valid])
        
        # ICIR: mean(IC) / std(IC) per bar
        ics = []
        for i in range(len(month_data) - 1):
            f = month_data.iloc[i]
            r = month_data['close'].iloc[i+1] / month_data['close'].iloc[i] - 1
            if not np.isnan(f['oiv_chg_6h']) if 'oiv_chg_6h' in f else True:
                ics.append(0)  # placeholder
        
        longs = (month_data['signal'] == 1).sum()
        shorts = (month_data['signal'] == -1).sum()
        flats = (month_data['signal'] == 0).sum()
        
        print(f"  {month:<10} {ic:>+8.4f} {'N/A':>8} {longs:>6} {shorts:>7} {flats:>5}")

# ============================================================
# 6. Market regime analysis
# ============================================================
print("\n" + "=" * 80)
print("  6. MARKET REGIME ANALYSIS")
print("=" * 80)

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None:
        continue
    
    print(f"\n  --- {sym} ---")
    print(f"  {'Month':<10} {'Volatility':>12} {'Trend':>10} {'Range':>12} {'AvgVolume':>12}")
    print("  " + "-" * 60)
    
    for month in sorted(set(str(idx)[:7] for idx in d6.index)):
        month_data = d6[d6.index.strftime('%Y-%m') == month]
        if len(month_data) < 5:
            continue
        
        # Annualized volatility from 6H returns
        rets = month_data['close'].pct_change().dropna()
        vol = rets.std() * np.sqrt(1460) * 100  # 6H bars, annualized
        
        # Trend: linear regression slope
        x = np.arange(len(month_data))
        y = month_data['close'].values
        if len(x) == len(y) and len(x) > 1:
            slope = np.polyfit(x, y, 1)[0]
            trend_pct = slope / np.mean(y) * 100
        else:
            trend_pct = 0
        
        # Range: (high - low) / mean
        price_range = (month_data['high'].max() - month_data['low'].min()) / month_data['close'].mean() * 100
        
        avg_vol = month_data['volume'].mean()
        
        print(f"  {month:<10} {vol:>11.1f}% {trend_pct:>+9.2f}% {price_range:>11.1f}% {avg_vol:>12,.0f}")

# ============================================================
# 7. Conclusion
# ============================================================
print("\n" + "=" * 80)
print("  7. SUMMARY")
print("=" * 80)

# Calculate key metrics for the 3 periods
for label, start, end in [('Before drawdown (2025.06~2026.06.21)', '2025-06-01', '2026-06-21'),
                           ('Drawdown (2026.06.22~2026.07.31)', '2026-06-22', '2026-07-31')]:
    period_trades = [t for t in in_range if start <= t['entry_time'][:10] <= end]
    if not period_trades:
        continue
    wins = [t for t in period_trades if t['net_return'] > 0]
    losses = [t for t in period_trades if t['net_return'] <= 0]
    wr = len(wins) / len(period_trades) * 100
    avg_pnl = np.mean([t['net_return'] for t in period_trades])
    tp_rate = sum(1 for t in period_trades if 'take_profit' in t['exit_type']) / len(period_trades) * 100
    sl_rate = sum(1 for t in period_trades if 'fixed_sl' in t['exit_type']) / len(period_trades) * 100
    
    print(f"\n  {label}:")
    print(f"    Trades: {len(period_trades)}")
    print(f"    Win Rate: {wr:.1f}%")
    print(f"    Avg PnL per trade: {avg_pnl*100:+.3f}%")
    print(f"    TP rate: {tp_rate:.1f}%  SL rate: {sl_rate:.1f}%")
