"""
Post-Aug3 clean trades only — this is the real strategy performance.
"""
import sqlite3
import pandas as pd

conn = sqlite3.connect('data/trading_log.db')
trades = pd.read_sql("SELECT * FROM trades ORDER BY entry_time", conn)
conn.close()

trades['entry_time'] = pd.to_datetime(trades['entry_time'], format='mixed', utc=True)
trades['exit_time'] = pd.to_datetime(trades['exit_time'], format='mixed', utc=True)

# Only post Aug3
post = trades[trades['entry_time'].dt.date >= pd.Timestamp('2026-08-03', tz='UTC').date()].copy()
post['hold_hours'] = (post['exit_time'] - post['entry_time']).dt.total_seconds() / 3600

print("=" * 80)
print("POST-Aug3 CLEAN TRADES (OI bug fixed)")
print("=" * 80)

print(f"\nTrades: {len(post)}")
print(f"Period: {post['entry_time'].min()} → {post['exit_time'].max()}")
print(f"Total PnL: {post['pnl'].sum():+.2f} USDT")
print(f"Win rate: {(post['pnl'] > 0).mean() * 100:.1f}%")

# Trade by trade detail
print(f"\n{'#':>3} {'Entry':>20} {'Exit':>20} {'Sym':>5} {'Dir':>5} {'Entry':>10} {'Exit':>10} {'Hold':>6} {'PnL':>8} {'PnL%':>7} {'Exit Type':>15}")
print("-" * 115)

for i, (_, r) in enumerate(post.iterrows(), 1):
    entry_str = r['entry_time'].strftime('%m/%d %H:%M')
    exit_str = r['exit_time'].strftime('%m/%d %H:%M') if pd.notna(r['exit_time']) else 'N/A'
    direction = r.get('direction', '')
    if not direction:
        direction = r.get('side', '') or ''
    
    print(f"{i:>3} {entry_str:>20} {exit_str:>20} {r['symbol']:>5} {str(direction):>5} {r['entry_price']:>10,.2f} {r['exit_price']:>10,.2f} {r['hold_hours']:>5.1f}h {r['pnl']:>+7.2f}U {r['pnl_pct']*100:>+6.2f}% {str(r['exit_type']):>15}")

# Summary by symbol
print(f"\n\nBY SYMBOL:")
print("-" * 50)
for sym in sorted(post['symbol'].unique()):
    s = post[post['symbol'] == sym]
    wins = (s['pnl'] > 0).sum()
    print(f"  {sym}: {len(s)} trades, {wins}W/{len(s)-wins}L, PnL={s['pnl'].sum():+.2f}U, avg={s['pnl'].mean():+.2f}U, avg_hold={s['hold_hours'].mean():.1f}h")

# By exit type
print(f"\nBY EXIT TYPE:")
print("-" * 50)
for et in sorted(post['exit_type'].dropna().unique()):
    s = post[post['exit_type'] == et]
    wins = (s['pnl'] > 0).sum()
    print(f"  {et}: {len(s)} trades, {wins}W/{len(s)-wins}L, PnL={s['pnl'].sum():+.2f}U, avg={s['pnl'].mean():+.2f}U")

# Consecutive wins/losses
print(f"\nSTREAK ANALYSIS:")
print("-" * 50)
post_sorted = post.sort_values('entry_time').reset_index(drop=True)
post_sorted['is_win'] = post_sorted['pnl'] > 0

current_streak = 0
streak_type = None
max_win_streak = 0
max_loss_streak = 0

for _, r in post_sorted.iterrows():
    if r['is_win']:
        if streak_type == 'win':
            current_streak += 1
        else:
            streak_type = 'win'
            current_streak = 1
        max_win_streak = max(max_win_streak, current_streak)
    else:
        if streak_type == 'loss':
            current_streak += 1
        else:
            streak_type = 'loss'
            current_streak = 1
        max_loss_streak = max(max_loss_streak, current_streak)

print(f"  Max win streak: {max_win_streak}")
print(f"  Max loss streak: {max_loss_streak}")

# Avg win vs avg loss
wins = post[post['pnl'] > 0]
losses = post[post['pnl'] <= 0]
print(f"\n  Avg win: {wins['pnl'].mean():+.2f}U ({wins['pnl_pct'].mean()*100:+.2f}%)")
print(f"  Avg loss: {losses['pnl'].mean():+.2f}U ({losses['pnl_pct'].mean()*100:+.2f}%)")
print(f"  Win/Loss ratio: {abs(wins['pnl'].mean() / losses['pnl'].mean()):.2f}")
print(f"  Expectancy/trade: {post['pnl'].mean():+.2f}U ({post['pnl_pct'].mean()*100:+.2f}%)")

# Daily
print(f"\nDAILY:")
print("-" * 40)
post['date'] = post['entry_time'].dt.date
for d, g in post.groupby('date'):
    print(f"  {d}: {len(g)} trades, PnL={g['pnl'].sum():+.2f}U, WR={((g['pnl']>0).mean()*100):.0f}%")
