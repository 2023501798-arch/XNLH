"""
Per-symbol activity gate backtest.
Only trade a symbol when ITS OWN activity >= P30.
Skip symbols that don't pass (currently BTC).
Compare: all-always vs per-symbol-gate vs HYPE+ZEC-only.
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
print("PER-SYMBOL ACTIVITY GATE: Trade only symbols with sufficient activity")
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
    d6['ret'] = d6['close'].pct_change()
    d6['oi_activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    d6['pct_20'] = d6['oi_chg'].rolling(28).quantile(0.20)
    d6['pct_80'] = d6['oi_chg'].rolling(28).quantile(0.80)
    d6['signal'] = 0
    d6.loc[d6['oi_chg'] >= d6['pct_80'], 'signal'] = 1
    d6.loc[d6['oi_chg'] <= d6['pct_20'], 'signal'] = -1
    
    all_6h[sym] = d6

# Universal P30 threshold
combined_act = pd.concat([all_6h[s]['oi_activity'] for s in symbols]).dropna()
P30 = np.nanpercentile(combined_act, 30)
P20 = np.nanpercentile(combined_act, 20)

def run_backtest(symbols_to_trade, activity_threshold=0, per_symbol_gate=False):
    """
    Backtest with optional per-symbol activity gate.
    symbols_to_trade: list of symbols
    activity_threshold: if > 0, only enter when activity >= threshold
    per_symbol_gate: if True, gate is applied per-symbol
    """
    all_trades = []
    
    for sym in symbols_to_trade:
        df = all_6h[sym].copy()
        position = None
        
        for i in range(len(df)):
            row = df.iloc[i]
            
            # Check exits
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
                    
                    all_trades.append({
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
            
            # Check entry
            if position is None and i < len(df) - 6:
                signal = row['signal']
                if signal == 0:
                    continue
                
                # Per-symbol activity gate
                if per_symbol_gate and activity_threshold > 0:
                    if np.isnan(row['oi_activity']) or row['oi_activity'] < activity_threshold:
                        continue
                
                entry_price = row['close']
                size = 100.0
                if signal == 1:
                    tp = entry_price * 1.05; sl = entry_price * 0.95
                else:
                    tp = entry_price * 0.95; sl = entry_price * 1.05
                position = {'side': signal, 'entry': entry_price, 'entry_idx': i, 'tp': tp, 'sl': sl, 'size': size}
    
    return all_trades

def print_stats(label, trades):
    if not trades:
        print(f"  {label}: 无交易")
        return
    df = pd.DataFrame(trades)
    n = len(df)
    wins = df[df['pnl_usd'] > 0]
    losses = df[df['pnl_usd'] <= 0]
    wr = len(wins) / n * 100
    avg = df['pnl_pct'].mean() * 100
    total = df['pnl_usd'].sum()
    gp = wins['pnl_usd'].sum() if len(wins) > 0 else 0
    gl = abs(losses['pnl_usd'].sum()) if len(losses) > 0 else 0.001
    pf = gp / gl
    expectancy = df['pnl_usd'].mean()
    
    # Max drawdown
    df['cumulative'] = df['pnl_usd'].cumsum()
    df['peak'] = df['cumulative'].cummax()
    df['dd'] = df['peak'] - df['cumulative']
    max_dd = df['dd'].max()
    
    print(f"  {label}")
    print(f"    交易数: {n}  胜率: {wr:.1f}%  PF: {pf:.3f}  总PnL: {total:.2f}U  期望: {expectancy:.4f}U  最大回撤: {max_dd:.2f}U")
    
    # Per-symbol breakdown
    for sym in df['symbol'].unique():
        sym_df = df[df['symbol'] == sym]
        s_n = len(sym_df)
        s_wins = sym_df[sym_df['pnl_usd'] > 0]
        s_wr = len(s_wins) / s_n * 100
        s_pnl = sym_df['pnl_usd'].sum()
        s_gp = s_wins['pnl_usd'].sum() if len(s_wins) > 0 else 0
        s_gl = abs(sym_df[sym_df['pnl_usd'] <= 0]['pnl_usd'].sum()) if len(sym_df[sym_df['pnl_usd'] <= 0]) > 0 else 0.001
        s_pf = s_gp / s_gl
        print(f"      {sym}: N={s_n}  WR={s_wr:.1f}%  PF={s_pf:.3f}  PnL={s_pnl:.2f}U")
    
    return df

# ===== Test 1: Always trade all 3 =====
print(f"\n--- 方案A: 始终交易3个标的 (无门控) ---")
trades_a = run_backtest(symbols, 0, False)
df_a = print_stats("Always Trade BTC+HYPE+ZEC", trades_a)

# ===== Test 2: Per-symbol P30 gate on all 3 =====
print(f"\n--- 方案B: 逐标的P30门控 (BTC活跃度不足时跳过BTC) ---")
trades_b = run_backtest(symbols, P30, per_symbol_gate=True)
df_b = print_stats("Per-Symbol P30 Gate", trades_b)

# ===== Test 3: Only HYPE+ZEC (never trade BTC) =====
print(f"\n--- 方案C: 只交易HYPE+ZEC (完全不用BTC) ---")
trades_c = run_backtest(['HYPE', 'ZEC'], 0, False)
df_c = print_stats("HYPE+ZEC Only (no BTC)", trades_c)

# ===== Test 4: Only HYPE+ZEC with P30 gate =====
print(f"\n--- 方案D: 只交易HYPE+ZEC + P30门控 ---")
trades_d = run_backtest(['HYPE', 'ZEC'], P30, per_symbol_gate=True)
df_d = print_stats("HYPE+ZEC P30 Gated", trades_d)

# ===== Monthly comparison =====
print(f"\n\n{'='*90}")
print("月度对比: 方案A(全部) vs 方案B(逐标的门控) vs 方案C(仅HYPE+ZEC)")
print("=" * 90)

for label, trades in [("A: 全部", trades_a), ("B: 逐标的P30", trades_b), ("C: 仅HYPE+ZEC", trades_c), ("D: HYPE+ZEC+P30", trades_d)]:
    if not trades:
        continue
    df = pd.DataFrame(trades)
    df['month'] = pd.to_datetime(df['entry_time']).dt.to_period('M')
    monthly = df.groupby('month').agg(
        n=('pnl_usd', 'count'),
        pnl=('pnl_usd', 'sum'),
        wr=('pnl_usd', lambda x: (x > 0).mean() * 100)
    )
    
    print(f"\n  {label}:")
    print(f"  {'月份':<10} {'笔数':>5} {'PnL':>10} {'胜率':>7}")
    for m, row in monthly.iterrows():
        marker = " *" if row['pnl'] < 0 else ""
        print(f"  {str(m):<10} {row['n']:>5.0f} {row['pnl']:>10.2f} {row['wr']:>6.1f}%{marker}")
    print(f"  {'合计':<10} {len(df):>5} {df['pnl_usd'].sum():>10.2f}")

# ===== Recent months detail (June-Aug 2026) =====
print(f"\n\n{'='*90}")
print("近期详细 (2026-06 ~ 2026-08): 各标的贡献")
print("=" * 90)

for label, trades in [("A: 全部", trades_a), ("B: 逐标的P30", trades_b), ("C: 仅HYPE+ZEC", trades_c)]:
    df = pd.DataFrame(trades)
    df['month'] = pd.to_datetime(df['entry_time']).dt.to_period('M')
    recent = df[df['month'] >= '2026-06']
    
    if len(recent) == 0:
        continue
    
    print(f"\n  {label} (2026-06~08):")
    for sym in UNIVERSE:
        sym_recent = recent[recent['symbol'] == sym]
        if len(sym_recent) > 0:
            n = len(sym_recent)
            wr = (sym_recent['pnl_usd'] > 0).mean() * 100
            pnl = sym_recent['pnl_usd'].sum()
            print(f"    {sym}: N={n}  WR={wr:.1f}%  PnL={pnl:.2f}U")
        else:
            print(f"    {sym}: 无交易")
    print(f"    合计: N={len(recent)}  PnL={recent['pnl_usd'].sum():.2f}U")

# ===== What about BTC specifically? =====
print(f"\n\n{'='*90}")
print("BTC 单独分析: 有活跃度门控 vs 无门控")
print("=" * 90)

btc_trades_no_gate = run_backtest(['BTC'], 0, False)
btc_trades_p30 = run_backtest(['BTC'], P30, per_symbol_gate=True)
btc_trades_p20 = run_backtest(['BTC'], P20, per_symbol_gate=True)

for label, trades in [("BTC 无门控", btc_trades_no_gate), ("BTC P20门控", btc_trades_p20), ("BTC P30门控", btc_trades_p30)]:
    if not trades:
        print(f"  {label}: 无交易")
        continue
    df = pd.DataFrame(trades)
    n = len(df)
    wr = (df['pnl_usd'] > 0).mean() * 100
    pnl = df['pnl_usd'].sum()
    gp = df[df['pnl_usd'] > 0]['pnl_usd'].sum()
    gl = abs(df[df['pnl_usd'] <= 0]['pnl_usd'].sum())
    pf = gp / gl if gl > 0 else 0
    print(f"  {label}: N={n}  WR={wr:.1f}%  PF={pf:.3f}  PnL={pnl:.2f}U")

# ===== Current situation simulation =====
print(f"\n\n{'='*90}")
print("当前情况模拟: BTC活跃度=P5, HYPE=P42, ZEC=P50")
print("  -> 如果用逐标的P30门控: 只交易HYPE和ZEC, 跳过BTC")
print("=" * 90)

# Check recent 2 weeks performance for HYPE+ZEC only
for label, trades in [("方案C: 仅HYPE+ZEC", trades_c), ("方案D: HYPE+ZEC+P30", trades_d)]:
    df = pd.DataFrame(trades)
    if len(df) == 0:
        continue
    df['month'] = pd.to_datetime(df['entry_time']).dt.to_period('M')
    recent = df[df['month'] >= '2026-07']
    
    print(f"\n  {label} (2026-07~08):")
    if len(recent) > 0:
        n = len(recent)
        wr = (recent['pnl_usd'] > 0).mean() * 100
        pnl = recent['pnl_usd'].sum()
        gp = recent[recent['pnl_usd'] > 0]['pnl_usd'].sum()
        gl = abs(recent[recent['pnl_usd'] <= 0]['pnl_usd'].sum())
        pf = gp / gl if gl > 0 else 0
        print(f"    N={n}  WR={wr:.1f}%  PF={pf:.3f}  PnL={pnl:.2f}U")
    else:
        print(f"    无交易")
