"""
Validation: Use OI Activity + Volatility as the regime trigger.
Instead of OI absolute level, use OI activity percentile.
Backtest: only trade when activity >= threshold, compare with always-trade.
"""
import sys
sys.path.insert(0, '/opt/xnlh')
import os
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

from trading.strategy_config import UNIVERSE as symbols

print("=" * 90)
print("REGIME-GATED BACKTEST: Trade only when OI activity is sufficient")
print("=" * 90)

# Build 6h data for all symbols
all_6h = {}
for sym in symbols:
    df = ohlcv[ohlcv['symbol'] == sym].copy()
    io = oi[oi['symbol'] == sym].copy()
    
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
    io = io.set_index('ts').sort_index()
    
    if df.index.has_duplicates:
        df = df[~df.index.duplicated(keep='last')]
    if io.index.has_duplicates:
        io = io[~io.index.duplicated(keep='last')]
    
    d6 = df.resample('6h').agg({
        'open': 'first', 'high': 'max', 'low': 'min',
        'close': 'last', 'volume': 'sum'
    }).dropna()
    
    oi_col = 'oi_value' if 'oi_value' in io.columns else 'oi'
    o6 = io[oi_col].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    
    d6 = d6.join(o6.rename('oiv'), how='inner').dropna(subset=['oiv'])
    d6['oi_chg'] = d6['oiv'].pct_change()
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['ret'] = d6['close'].pct_change()
    d6['oi_activity'] = d6['oi_chg'].abs().rolling(28).mean()
    d6['vol'] = d6['ret'].rolling(28).std() * np.sqrt(4)
    
    # Signal: 20th percentile of oi_chg (same as production)
    # Use rolling 28-bar window for percentile
    d6['pct_20'] = d6['oi_chg'].rolling(28).quantile(0.20)
    d6['pct_80'] = d6['oi_chg'].rolling(28).quantile(0.80)
    d6['signal'] = 0
    d6.loc[d6['oi_chg'] >= d6['pct_80'], 'signal'] = 1   # LONG
    d6.loc[d6['oi_chg'] <= d6['pct_20'], 'signal'] = -1   # SHORT
    
    all_6h[sym] = d6

# Calculate universal activity percentiles from combined history
combined_act = pd.concat([all_6h[s]['oi_activity'] for s in symbols]).dropna()

# Different activity threshold percentiles to test
threshold_pcts = [0, 10, 20, 30, 40, 50]

print(f"\nStrategy: Enter at 6H bar close if signal active, exit after 6 bars (36h)")
print(f"  TP=5%, SL=5%, Trail=4%, Fee=0.05% per side, Slippage=0.01%")
print(f"  Activity = 7-day rolling mean of |oi_chg|")
print(f"  Threshold = percentile of ALL historical activity across all symbols")
print()

# Backtest function (simplified SLTP)
def backtest_regime(d6, activity_threshold, vol_threshold=0):
    """
    Simple backtest: enter at signal, check TP/SL/exit.
    Only enter if activity >= threshold.
    """
    trades = []
    capital = 1000.0  # start with 1000 USDT for comparability
    
    for sym in symbols:
        df = all_6h[sym].copy()
        
        position = None  # {'side': 1/-1, 'entry': price, 'entry_idx': i, 'tp': price, 'sl': price}
        
        for i in range(len(df)):
            row = df.iloc[i]
            
            # Check exits first
            if position is not None:
                entry = position['entry']
                side = position['side']
                bars_held = i - position['entry_idx']
                
                # Check TP/SL
                hit_tp = False
                hit_sl = False
                
                if side == 1:  # LONG
                    if row['high'] >= position['tp']:
                        exit_price = position['tp']
                        hit_tp = True
                    elif row['low'] <= position['sl']:
                        exit_price = position['sl']
                        hit_sl = True
                else:  # SHORT
                    if row['low'] <= position['tp']:
                        exit_price = position['tp']
                        hit_tp = True
                    elif row['high'] >= position['sl']:
                        exit_price = position['sl']
                        hit_sl = True
                
                # Max hold = 24h = 4 bars
                max_hold = False
                if bars_held >= 4 and not hit_tp and not hit_sl:
                    exit_price = row['close']
                    max_hold = True
                
                if hit_tp or hit_sl or max_hold:
                    # Calculate PnL
                    if side == 1:
                        raw_pnl = (exit_price / entry - 1) * position['size']
                    else:
                        raw_pnl = (entry / exit_price - 1) * position['size']
                    
                    # Fees and slippage
                    fees = position['size'] * 0.001  # 0.05% * 2 sides
                    slippage = position['size'] * 0.0002  # 0.01% * 2 sides
                    pnl = raw_pnl - fees - slippage
                    
                    trades.append({
                        'symbol': sym,
                        'side': 'LONG' if side == 1 else 'SHORT',
                        'entry_time': df.index[position['entry_idx']],
                        'exit_time': df.index[i],
                        'entry': entry,
                        'exit': exit_price,
                        'pnl_pct': pnl / position['size'],
                        'pnl_usd': pnl,
                        'exit_reason': 'TP' if hit_tp else ('SL' if hit_sl else 'MAXHOLD'),
                        'bars_held': bars_held,
                    })
                    
                    position = None
            
            # Check for new entry
            if position is None and i < len(df) - 1:
                # Regime gate: only trade if activity >= threshold
                if np.isnan(row['oi_activity']):
                    continue
                if row['oi_activity'] < activity_threshold:
                    continue
                if vol_threshold > 0 and (np.isnan(row['vol']) or row['vol'] < vol_threshold):
                    continue
                
                signal = row['signal']
                if signal == 0:
                    continue
                
                # Forward-looking check: don't enter on the last bar
                if i + 6 >= len(df):
                    continue
                
                entry_price = row['close']
                side = signal
                
                # Position sizing: fixed fraction (10% of capital per trade)
                size = capital * 0.10
                
                if side == 1:  # LONG
                    tp = entry_price * 1.05
                    sl = entry_price * 0.95
                else:  # SHORT
                    tp = entry_price * 0.95
                    sl = entry_price * 1.05
                
                position = {
                    'side': side,
                    'entry': entry_price,
                    'entry_idx': i,
                    'tp': tp,
                    'sl': sl,
                    'size': size,
                }
    
    return trades

# Run backtests at different activity thresholds
print(f"{'Act Pct':>8} {'Act Thresh':>12} {'Trades':>7} {'Win%':>7} {'AvgPnL%':>8} {'PF':>7} {'Total PnL':>12} {'Expectancy':>11}")
print(f"{'-'*75}")

for pct in threshold_pcts:
    if pct == 0:
        thresh = 0
    else:
        thresh = np.nanpercentile(combined_act, pct)
    
    trades = backtest_regime(all_6h, thresh)
    
    if len(trades) == 0:
        print(f"  P{pct:>2}    {thresh*100:>10.4f}%    0 trades")
        continue
    
    df_trades = pd.DataFrame(trades)
    n = len(df_trades)
    wins = df_trades[df_trades['pnl_usd'] > 0]
    losses = df_trades[df_trades['pnl_usd'] <= 0]
    win_rate = len(wins) / n * 100
    avg_pnl = df_trades['pnl_pct'].mean() * 100
    total_pnl = df_trades['pnl_usd'].sum()
    
    gross_profit = wins['pnl_usd'].sum() if len(wins) > 0 else 0
    gross_loss = abs(losses['pnl_usd'].sum()) if len(losses) > 0 else 0.001
    pf = gross_profit / gross_loss
    
    expectancy = df_trades['pnl_usd'].mean()
    
    print(f"  P{pct:>2}    {thresh*100:>10.4f}%   {n:>5}   {win_rate:>5.1f}%  {avg_pnl:>7.3f}%  {pf:>6.3f}  {total_pnl:>10.2f}U  {expectancy:>9.4f}U")

# Now test: activity + vol combined
print(f"\n\n{'='*90}")
print("COMBINED: Activity + Volatility threshold")
print("=" * 90)

combined_vol = pd.concat([all_6h[s]['vol'] for s in symbols]).dropna()

print(f"\n{'Act Pct':>8} {'Vol Pct':>8} {'Trades':>7} {'Win%':>7} {'AvgPnL%':>8} {'PF':>7} {'Total PnL':>12}")
print(f"{'-'*65}")

for act_pct in [0, 20, 30, 40, 50]:
    for vol_pct in [0, 20, 30, 40]:
        act_thresh = np.nanpercentile(combined_act, act_pct) if act_pct > 0 else 0
        vol_thresh = np.nanpercentile(combined_vol, vol_pct) if vol_pct > 0 else 0
        
        trades = backtest_regime(all_6h, act_thresh, vol_thresh)
        
        if len(trades) == 0:
            continue
        
        df_trades = pd.DataFrame(trades)
        n = len(df_trades)
        wins = df_trades[df_trades['pnl_usd'] > 0]
        losses = df_trades[df_trades['pnl_usd'] <= 0]
        win_rate = len(wins) / n * 100
        avg_pnl = df_trades['pnl_pct'].mean() * 100
        total_pnl = df_trades['pnl_usd'].sum()
        
        gross_profit = wins['pnl_usd'].sum() if len(wins) > 0 else 0
        gross_loss = abs(losses['pnl_usd'].sum()) if len(losses) > 0 else 0.001
        pf = gross_profit / gross_loss
        
        print(f"  P{act_pct:>2}     P{vol_pct:>2}    {n:>5}   {win_rate:>5.1f}%  {avg_pnl:>7.3f}%  {pf:>6.3f}  {total_pnl:>10.2f}U")

# Monthly breakdown for best threshold
print(f"\n\n{'='*90}")
print("MONTHLY BREAKDOWN: Always-trade vs P30 activity-gated")
print("=" * 90)

for label, pct in [("Always Trade", 0), ("P20 Activity", 20), ("P30 Activity", 30), ("P40 Activity", 40)]:
    thresh = np.nanpercentile(combined_act, pct) if pct > 0 else 0
    trades = backtest_regime(all_6h, thresh)
    df_trades = pd.DataFrame(trades)
    
    if len(df_trades) == 0:
        continue
    
    df_trades['month'] = pd.to_datetime(df_trades['entry_time']).dt.to_period('M')
    monthly = df_trades.groupby('month').agg(
        n=('pnl_usd', 'count'),
        pnl=('pnl_usd', 'sum'),
        wr=('pnl_usd', lambda x: (x > 0).mean() * 100)
    )
    
    print(f"\n  {label} (threshold={thresh*100:.4f}%):")
    print(f"  {'Month':<10} {'N':>5} {'PnL':>10} {'WR%':>7}")
    for m, row in monthly.iterrows():
        print(f"  {str(m):<10} {row['n']:>5} {row['pnl']:>10.2f} {row['wr']:>6.1f}%")
    print(f"  {'TOTAL':<10} {len(df_trades):>5} {df_trades['pnl_usd'].sum():>10.2f}")

# Current status
print(f"\n\n{'='*90}")
print("CURRENT STATUS")
print("=" * 90)

for sym in symbols:
    df = all_6h[sym]
    latest = df.iloc[-1]
    act = latest['oi_activity']
    vol = latest['vol']
    
    act_pct = (combined_act < act).mean() * 100
    vol_pct = (combined_vol < vol).mean() * 100
    
    print(f"\n  {sym}:")
    print(f"    OI Activity: {act*100:.3f}%  (P{act_pct:.0f} universal)")
    print(f"    Volatility:  {vol*100:.1f}%  (P{vol_pct:.0f} universal)")
    
    # What threshold would allow trading?
    for p in [20, 30, 40, 50]:
        thresh = np.nanpercentile(combined_act, p)
        status = "PASS" if act >= thresh else "FAIL"
        print(f"    P{p} gate ({thresh*100:.3f}%): {status}")
