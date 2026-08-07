"""
Detailed live trade analysis: overall P&L, post-Aug3 performance, 
bleed rate vs recovery signals.
"""
import sqlite3
import pandas as pd
import numpy as np

conn = sqlite3.connect('data/trading_log.db')

# All trades
trades = pd.read_sql("SELECT * FROM trades ORDER BY entry_time", conn)
trades['entry_time'] = pd.to_datetime(trades['entry_time'], format='mixed', utc=True)
trades['exit_time'] = pd.to_datetime(trades['exit_time'], format='mixed', utc=True)
conn.close()

print("=" * 80)
print("LIVE TRADE DETAIL — Full breakdown")
print("=" * 80)

print(f"\nTotal trades: {len(trades)}")
print(f"First trade: {trades['entry_time'].min()}")
print(f"Last trade: {trades['entry_time'].max()}")
print(f"Total PnL: {trades['pnl'].sum():.2f} USDT")
print(f"Starting capital: 547.4 USDT")
print(f"Current equity: ~532 USDT")
print(f"Total drawdown: {(trades['pnl'].sum() - 547.4 + 547.4) / 547.4 * 100:.1f}%")

# Overall stats
wins = trades[trades['pnl'] > 0]
losses = trades[trades['pnl'] <= 0]
print(f"\nWins: {len(wins)}  Losses: {len(losses)}  Win rate: {len(wins)/len(trades)*100:.1f}%")
print(f"Avg win: {wins['pnl'].mean():.2f} USDT" if len(wins) > 0 else "")
print(f"Avg loss: {losses['pnl'].mean():.2f} USDT" if len(losses) > 0 else "")
print(f"Avg win%: {wins['pnl_pct'].mean()*100:.2f}%" if len(wins) > 0 else "")
print(f"Avg loss%: {losses['pnl_pct'].mean()*100:.2f}%" if len(losses) > 0 else "")

# ============================================================
# DAILY BREAKDOWN
# ============================================================
print(f"\n\nDAILY BREAKDOWN:")
print("-" * 80)

trades['date'] = trades['entry_time'].dt.date
daily = trades.groupby('date').agg(
    trades=('pnl', 'count'),
    pnl=('pnl', 'sum'),
    wins=('pnl', lambda x: (x > 0).sum()),
    losses=('pnl', lambda x: (x <= 0).sum()),
    symbols=('symbol', lambda x: ', '.join(sorted(x.unique()))),
).reset_index()

daily['cum_pnl'] = daily['pnl'].cumsum()
daily['win_rate'] = daily['wins'] / daily['trades'] * 100

print(f"{'Date':<12} {'Trades':>7} {'W':>4} {'L':>4} {'WR':>6} {'Day PnL':>10} {'Cum PnL':>10} {'Symbols':>15}")
print("-" * 75)
for _, r in daily.iterrows():
    aug3_marker = " <-- Aug3 OI fix" if str(r['date']) == '2026-08-03' else ""
    print(f"{str(r['date']):<12} {r['trades']:>7} {r['wins']:>4} {r['losses']:>4} {r['win_rate']:>5.0f}% {r['pnl']:>+9.2f}U {r['cum_pnl']:>+9.2f}U {r['symbols']:>15}{aug3_marker}")

# ============================================================
# PRE vs POST Aug 3
# ============================================================
print(f"\n\nPRE vs POST Aug 3 (OI data fix):")
print("-" * 60)

aug3 = pd.Timestamp('2026-08-03', tz='UTC').date()
pre = trades[trades['entry_time'].dt.date < aug3]
post = trades[trades['entry_time'].dt.date >= aug3]

print(f"\n  PRE-Aug3 ({len(pre)} trades):")
if len(pre) > 0:
    print(f"    PnL: {pre['pnl'].sum():.2f} USDT")
    print(f"    Win rate: {(pre['pnl'] > 0).mean() * 100:.1f}%")
    print(f"    Avg PnL/trade: {pre['pnl'].mean():.2f} USDT")
    print(f"    Avg PnL%: {pre['pnl_pct'].mean() * 100:.2f}%")

print(f"\n  POST-Aug3 ({len(post)} trades):")
if len(post) > 0:
    print(f"    PnL: {post['pnl'].sum():.2f} USDT")
    print(f"    Win rate: {(post['pnl'] > 0).mean() * 100:.1f}%")
    print(f"    Avg PnL/trade: {post['pnl'].mean():.2f} USDT")
    print(f"    Avg PnL%: {post['pnl_pct'].mean() * 100:.2f}%")
    
    # By symbol
    print(f"\n  POST-Aug3 by symbol:")
    for sym in post['symbol'].unique():
        s = post[post['symbol'] == sym]
        print(f"    {sym}: {len(s)} trades, PnL={s['pnl'].sum():+.2f}U, WR={((s['pnl']>0).mean()*100):.0f}%")

# ============================================================
# BLEED RATE
# ============================================================
print(f"\n\nBLEED RATE ANALYSIS:")
print("-" * 60)

# Daily bleed
total_days = (trades['entry_time'].max() - trades['entry_time'].min()).days
total_pnl = trades['pnl'].sum()
daily_bleed = total_pnl / total_days if total_days > 0 else 0

print(f"  Total days: {total_days}")
print(f"  Total PnL: {total_pnl:.2f} USDT")
print(f"  Daily bleed: {daily_bleed:.2f} USDT/day")
print(f"  Starting capital: 547.4 USDT")
print(f"  Bleed rate: {daily_bleed / 547.4 * 100:.3f}%/day")

# Post-Aug3 daily rate
if len(post) > 0:
    post_days = (post['entry_time'].max() - post['entry_time'].min()).days
    post_daily = post['pnl'].sum() / post_days if post_days > 0 else 0
    print(f"\n  POST-Aug3:")
    print(f"    Days: {post_days}")
    print(f"    PnL: {post['pnl'].sum():.2f} USDT")
    print(f"    Daily rate: {post_daily:.2f} USDT/day")
    print(f"    Bleed rate: {post_daily / 532 * 100:.3f}%/day")

# ============================================================
# HOLD TIME & EXIT TYPE ANALYSIS
# ============================================================
print(f"\n\nEXIT TYPE ANALYSIS:")
print("-" * 60)

trades['hold_hours'] = (trades['exit_time'] - trades['entry_time']).dt.total_seconds() / 3600

for et in trades['exit_type'].unique():
    subset = trades[trades['exit_type'] == et]
    print(f"\n  {et} ({len(subset)} trades):")
    print(f"    PnL: {subset['pnl'].sum():.2f} USDT")
    print(f"    Win rate: {(subset['pnl'] > 0).mean() * 100:.1f}%")
    print(f"    Avg hold: {subset['hold_hours'].mean():.1f}h" if subset['hold_hours'].notna().any() else "")
    print(f"    Avg PnL%: {subset['pnl_pct'].mean() * 100:.2f}%")
