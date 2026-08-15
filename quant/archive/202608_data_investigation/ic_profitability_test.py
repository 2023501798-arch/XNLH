"""
Direct test: Does high IC actually translate to profitable trades?
Split history into high-IC vs low-IC periods, compare trade outcomes.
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
from scipy.stats import spearmanr

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

from trading.strategy_config import UNIVERSE as symbols

print("=" * 90)
print("IC -> PROFITABILITY: Does high IC actually make money?")
print("=" * 90)

all_trades = []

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
    
    d6['pct_20'] = d6['oi_chg'].rolling(28).quantile(0.20)
    d6['pct_80'] = d6['oi_chg'].rolling(28).quantile(0.80)
    d6['signal'] = 0
    d6.loc[d6['oi_chg'] >= d6['pct_80'], 'signal'] = 1
    d6.loc[d6['oi_chg'] <= d6['pct_20'], 'signal'] = -1
    
    # Calculate rolling IC at each signal bar
    window = 28
    d6['rolling_ic'] = np.nan
    for i in range(window, len(d6)):
        chunk = d6.iloc[i-window:i]
        valid = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(valid) >= 15:
            ic, p = spearmanr(valid['oi_chg'], valid['fwd_ret'])
            d6.iloc[i, d6.columns.get_loc('rolling_ic')] = ic
    
    # Backtest
    position = None
    for i in range(len(d6)):
        row = d6.iloc[i]
        
        if position is not None:
            entry = position['entry']
            side = position['side']
            bars_held = i - position['entry_idx']
            
            hit_tp = hit_sl = max_hold = False
            exit_price = row['close']
            
            if side == 1:
                if row['high'] >= position['tp']:
                    exit_price = position['tp']; hit_tp = True
                elif row['low'] <= position['sl']:
                    exit_price = position['sl']; hit_sl = True
            else:
                if row['low'] <= position['tp']:
                    exit_price = position['tp']; hit_tp = True
                elif row['high'] >= position['sl']:
                    exit_price = position['sl']; hit_sl = True
            
            if bars_held >= 4 and not hit_tp and not hit_sl:
                exit_price = row['close']; max_hold = True
            
            if hit_tp or hit_sl or max_hold:
                if side == 1:
                    raw_pnl = (exit_price / entry - 1)
                else:
                    raw_pnl = (entry / exit_price - 1)
                fees = 0.001
                slippage = 0.0002
                pnl_pct = raw_pnl - fees - slippage
                
                all_trades.append({
                    'symbol': sym,
                    'entry_time': d6.index[position['entry_idx']],
                    'ic_at_entry': position['ic'],
                    'pnl_pct': pnl_pct * 100,
                    'win': 1 if pnl_pct > 0 else 0,
                    'exit': 'TP' if hit_tp else ('SL' if hit_sl else 'MAXHOLD'),
                })
                position = None
        
        if position is None and i < len(d6) - 6:
            signal = row['signal']
            if signal == 0:
                continue
            
            entry_price = row['close']
            if signal == 1:
                tp = entry_price * 1.05; sl = entry_price * 0.95
            else:
                tp = entry_price * 0.95; sl = entry_price * 1.05
            position = {'side': signal, 'entry': entry_price, 'entry_idx': i, 'tp': tp, 'sl': sl, 'ic': row['rolling_ic']}

df = pd.DataFrame(all_trades)
df = df.dropna(subset=['ic_at_entry'])

print(f"\n  Total trades with IC data: {len(df)}")

# ===== Test 1: IC bucket vs profitability =====
print(f"\n  --- IC at entry vs trade outcome ---")
print(f"  {'IC Range':>16} {'N':>5} {'Win%':>7} {'AvgPnL%':>8} {'PF':>7} {'TP%':>6} {'SL%':>6}")
print(f"  {'-'*56}")

buckets = [(-1.0, -0.1), (-0.1, 0.0), (0.0, 0.05), (0.05, 0.10), (0.10, 0.20), (0.20, 0.40), (0.40, 1.0)]
for lo, hi in buckets:
    bucket = df[(df['ic_at_entry'] >= lo) & (df['ic_at_entry'] < hi)]
    if len(bucket) < 10:
        continue
    n = len(bucket)
    wr = bucket['win'].mean() * 100
    avg = bucket['pnl_pct'].mean()
    wins = bucket[bucket['pnl_pct'] > 0]
    losses = bucket[bucket['pnl_pct'] <= 0]
    gp = wins['pnl_pct'].sum() if len(wins) > 0 else 0
    gl = abs(losses['pnl_pct'].sum()) if len(losses) > 0 else 0.001
    pf = gp / gl
    tp_pct = (bucket['exit'] == 'TP').mean() * 100
    sl_pct = (bucket['exit'] == 'SL').mean() * 100
    print(f"  {lo:>7.2f} ~ {hi:<7.2f} {n:>5} {wr:>6.1f}% {avg:>7.3f}% {pf:>6.3f} {tp_pct:>5.1f}% {sl_pct:>5.1f}%")

# ===== Test 2: IC > 0.10 vs IC < 0.10 =====
print(f"\n  --- IC > 0.10 vs IC < 0.10 ---")
for label, mask in [("IC > 0.10", df['ic_at_entry'] > 0.10), ("IC 0.05~0.10", (df['ic_at_entry'] >= 0.05) & (df['ic_at_entry'] < 0.10)), ("IC < 0.05", df['ic_at_entry'] < 0.05)]:
    bucket = df[mask]
    if len(bucket) < 5:
        continue
    n = len(bucket)
    wr = bucket['win'].mean() * 100
    avg = bucket['pnl_pct'].mean()
    wins = bucket[bucket['pnl_pct'] > 0]
    losses = bucket[bucket['pnl_pct'] <= 0]
    gp = wins['pnl_pct'].sum() if len(wins) > 0 else 0
    gl = abs(losses['pnl_pct'].sum()) if len(losses) > 0 else 0.001
    pf = gp / gl
    total_pnl = bucket['pnl_pct'].sum()
    print(f"  {label:>15}: N={n:>4}  WR={wr:.1f}%  AvgPnL={avg:+.3f}%  PF={pf:.3f}  TotalPnL={total_pnl:+.1f}%")

# ===== Test 3: Monthly IC vs Monthly trade PnL =====
print(f"\n  --- Monthly: Avg IC vs Trade PnL ---")
print(f"  {'Month':<10} {'AvgIC':>8} {'N':>5} {'WR%':>7} {'PnL%':>8} {'PF':>7}")
print(f"  {'-'*48}")

df['month'] = pd.to_datetime(df['entry_time']).dt.to_period('M')
monthly = df.groupby('month').agg(
    avg_ic=('ic_at_entry', 'mean'),
    n=('pnl_pct', 'count'),
    wr=('win', 'mean'),
    pnl=('pnl_pct', 'sum'),
    gp=('pnl_pct', lambda x: x[x > 0].sum()),
    gl=('pnl_pct', lambda x: abs(x[x <= 0].sum())),
)
monthly['pf'] = monthly['gp'] / monthly['gl'].replace(0, 0.001)

for m, row in monthly.iterrows():
    print(f"  {str(m):<10} {row['avg_ic']:>8.4f} {row['n']:>5} {row['wr']*100:>6.1f}% {row['pnl']:>7.2f}% {row['pf']:>6.3f}")

# Correlation between monthly IC and monthly PnL
corr_ic_pnl, p_ic_pnl = spearmanr(monthly['avg_ic'], monthly['pnl'])
corr_ic_wr, p_ic_wr = spearmanr(monthly['avg_ic'], monthly['wr'])
corr_ic_pf, p_ic_pf = spearmanr(monthly['avg_ic'], monthly['pf'])

print(f"\n  Monthly IC vs PnL correlation: {corr_ic_pnl:.4f} (p={p_ic_pnl:.4f})")
print(f"  Monthly IC vs WR correlation:  {corr_ic_wr:.4f} (p={p_ic_wr:.4f})")
print(f"  Monthly IC vs PF correlation:  {corr_ic_pf:.4f} (p={p_ic_pf:.4f})")

# ===== Test 4: Per-symbol IC vs PnL =====
print(f"\n  --- Per-symbol: IC vs PnL ---")
for sym in symbols:
    sym_df = df[df['symbol'] == sym]
    if len(sym_df) < 20:
        continue
    corr, p = spearmanr(sym_df['ic_at_entry'], sym_df['pnl_pct'])
    print(f"  {sym}: IC vs PnL corr = {corr:.4f} (p={p:.4f})  N={len(sym_df)}")
