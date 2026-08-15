"""
Walk-Forward validation of OI activity as regime gate.
Test: Does P30 activity gate improve performance consistently across time?
Also: test different activity window lengths (3d, 7d, 14d).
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

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

from trading.strategy_config import UNIVERSE as symbols

print("=" * 90)
print("WALK-FORWARD: Activity gate robustness")
print("=" * 90)

# Build 6h data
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
    
    # Different activity windows
    for w in [12, 28, 56]:  # 3d, 7d, 14d
        d6[f'act_{w}'] = d6['oi_chg'].abs().rolling(w).mean()
    
    # Signal
    d6['pct_20'] = d6['oi_chg'].rolling(28).quantile(0.20)
    d6['pct_80'] = d6['oi_chg'].rolling(28).quantile(0.80)
    d6['signal'] = 0
    d6.loc[d6['oi_chg'] >= d6['pct_80'], 'signal'] = 1
    d6.loc[d6['oi_chg'] <= d6['pct_20'], 'signal'] = -1
    
    all_6h[sym] = d6

# Test 1: Different activity window lengths
print(f"\n--- Activity window comparison (P30 gate) ---")
print(f"{'Window':>10} {'Trades':>7} {'Win%':>7} {'AvgPnL%':>8} {'PF':>7} {'Total':>10}")
print(f"{'-'*52}")

for w_name, w_col in [("3-day", "act_12"), ("7-day", "act_28"), ("14-day", "act_56")]:
    combined_act = pd.concat([all_6h[s][w_col] for s in symbols]).dropna()
    thresh = np.nanpercentile(combined_act, 30)
    
    trades = []
    for sym in symbols:
        df = all_6h[sym].copy()
        position = None
        
        for i in range(len(df)):
            row = df.iloc[i]
            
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
                        raw_pnl = (exit_price / entry - 1) * position['size']
                    else:
                        raw_pnl = (entry / exit_price - 1) * position['size']
                    fees = position['size'] * 0.001
                    slippage = position['size'] * 0.0002
                    pnl = raw_pnl - fees - slippage
                    
                    trades.append({
                        'pnl_pct': pnl / position['size'],
                        'pnl_usd': pnl,
                        'entry_time': df.index[position['entry_idx']],
                    })
                    position = None
            
            if position is None and i < len(df) - 6:
                if np.isnan(row[w_col]) or row[w_col] < thresh:
                    continue
                signal = row['signal']
                if signal == 0:
                    continue
                
                entry_price = row['close']
                size = 100.0  # fixed size for comparison
                if signal == 1:
                    tp = entry_price * 1.05; sl = entry_price * 0.95
                else:
                    tp = entry_price * 0.95; sl = entry_price * 1.05
                position = {'side': signal, 'entry': entry_price, 'entry_idx': i, 'tp': tp, 'sl': sl, 'size': size}
    
    if len(trades) == 0:
        continue
    df_t = pd.DataFrame(trades)
    n = len(df_t)
    wins = df_t[df_t['pnl_usd'] > 0]
    losses = df_t[df_t['pnl_usd'] <= 0]
    wr = len(wins) / n * 100
    avg = df_t['pnl_pct'].mean() * 100
    gp = wins['pnl_usd'].sum() if len(wins) > 0 else 0
    gl = abs(losses['pnl_usd'].sum()) if len(losses) > 0 else 0.001
    pf = gp / gl
    total = df_t['pnl_usd'].sum()
    print(f"  {w_name:>8}   {n:>5}   {wr:>5.1f}%  {avg:>7.3f}%  {pf:>6.3f}  {total:>8.2f}U")

# Test 2: Walk-forward (train on first half, test on second half)
print(f"\n\n--- Walk-Forward: P30 threshold from 1st half, applied to 2nd half ---")
print(f"{'Period':>20} {'Always Trades':>30} {'P30 Gated':>30}")
print(f"{'':>20} {'N  WR%  PnL':>30} {'N  WR%  PnL':>30}")
print(f"{'-'*82}")

# Split data: first half = train, second half = test
for sym in symbols:
    df = all_6h[sym]
    split = len(df) // 2
    
    combined_act_train = pd.concat([all_6h[s][w_col] for s in symbols]).dropna()
    
    # Actually, let's do per-period walk-forward
    # Split into 4 quarters
    quarters = [
        ("2025-06 to 2025-09", "2025-06-01", "2025-09-30"),
        ("2025-10 to 2025-12", "2025-10-01", "2025-12-31"),
        ("2026-01 to 2026-04", "2026-01-01", "2026-04-30"),
        ("2026-05 to 2026-08", "2026-05-01", "2026-08-31"),
    ]
    
    # For each quarter, use PRIOR data to calculate P30 threshold, then apply
    for q_label, q_start, q_end in quarters:
        q_start_ts = pd.Timestamp(q_start, tz='UTC')
        q_end_ts = pd.Timestamp(q_end, tz='UTC')
        
        # Prior data for threshold calculation
        prior_act = []
        for s in symbols:
            df_s = all_6h[s]
            prior = df_s[df_s.index < q_start_ts][w_col].dropna()
            prior_act.append(prior)
        
        prior_combined = pd.concat(prior_act)
        if len(prior_combined) < 50:
            continue
        thresh = np.nanpercentile(prior_combined, 30)
        
        # Run backtest for this quarter
        always_trades = []
        gated_trades = []
        
        for s in symbols:
            df_s = all_6h[s]
            mask = (df_s.index >= q_start_ts) & (df_s.index <= q_end_ts)
            df_q = df_s[mask]
            
            position = None
            for i in range(len(df_q)):
                row = df_q.iloc[i]
                idx_global = df_s.index.get_loc(row.name)
                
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
                            raw_pnl = (exit_price / entry - 1) * position['size']
                        else:
                            raw_pnl = (entry / exit_price - 1) * position['size']
                        fees = position['size'] * 0.001
                        slippage = position['size'] * 0.0002
                        pnl = raw_pnl - fees - slippage
                        
                        always_trades.append(pnl)
                        if position['gated']:
                            gated_trades.append(pnl)
                        position = None
                
                if position is None and i < len(df_q) - 6:
                    signal = row['signal']
                    if signal == 0:
                        continue
                    
                    entry_price = row['close']
                    size = 100.0
                    if signal == 1:
                        tp = entry_price * 1.05; sl = entry_price * 0.95
                    else:
                        tp = entry_price * 0.95; sl = entry_price * 1.05
                    
                    act_val = row[w_col]
                    gated = not (np.isnan(act_val) or act_val < thresh)
                    position = {'side': signal, 'entry': entry_price, 'entry_idx': i, 'tp': tp, 'sl': sl, 'size': size, 'gated': gated}
        
        # Calculate stats
        if len(always_trades) > 0:
            a_n = len(always_trades)
            a_wr = sum(1 for p in always_trades if p > 0) / a_n * 100
            a_pnl = sum(always_trades)
        else:
            a_n = 0; a_wr = 0; a_pnl = 0
        
        if len(gated_trades) > 0:
            g_n = len(gated_trades)
            g_wr = sum(1 for p in gated_trades if p > 0) / g_n * 100
            g_pnl = sum(gated_trades)
        else:
            g_n = 0; g_wr = 0; g_pnl = 0
        
        a_str = f"{a_n:>3}  {a_wr:>5.1f}%  {a_pnl:>8.2f}U"
        g_str = f"{g_n:>3}  {g_wr:>5.1f}%  {g_pnl:>8.2f}U"
        print(f"  {q_label:>18}   {a_str:>30}   {g_str:>30}")

# Test 3: What happens if we ONLY trade when ALL symbols have activity >= P30?
print(f"\n\n--- Portfolio-level gate: ALL symbols must pass P30 ---")
print(f"  (Instead of per-symbol gate, require ALL to be active)")

combined_act_7d = pd.concat([all_6h[s]['act_28'] for s in symbols]).dropna()
thresh_30 = np.nanpercentile(combined_act_7d, 30)

# For each timestamp, check if ALL symbols have activity >= threshold
all_active = {}
for ts in all_6h['BTC'].index:
    all_pass = True
    for s in symbols:
        if ts in all_6h[s].index:
            act = all_6h[s].loc[ts, 'act_28']
            if np.isnan(act) or act < thresh_30:
                all_pass = False
                break
        else:
            all_pass = False
            break
    all_active[ts] = all_pass

# Count how often all are active
active_pct = sum(all_active.values()) / len(all_active) * 100
print(f"  All-active fraction: {active_pct:.1f}% of timestamps")
print(f"  P30 threshold: {thresh_30*100:.4f}%")

# Current status for each symbol
print(f"\n--- Current activity by window ---")
print(f"{'Symbol':>8} {'3d':>10} {'7d':>10} {'14d':>10} {'P(7d)':>8}")
print(f"{'-'*48}")
for s in symbols:
    df = all_6h[s]
    latest = df.iloc[-1]
    a3 = latest['act_12']
    a7 = latest['act_28']
    a14 = latest['act_56']
    pct = (combined_act_7d < a7).mean() * 100
    print(f"  {s:>6} {a3*100:>9.3f}% {a7*100:>9.3f}% {a14*100:>9.3f}% {pct:>7.0f}th")
