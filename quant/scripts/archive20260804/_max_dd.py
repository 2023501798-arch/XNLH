import sqlite3, sys, os
import pandas as pd
import numpy as np

sys.path.insert(0, '/opt/xnlh')
from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

symbols = ['BTC', 'HYPE', 'ZEC']
weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}
lookback = 24
threshold = 20
start_capital = 547.0

# Load data (30-day warmup)
warmup_start = (pd.Timestamp('2025-06-01') - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
end_str = (pd.Timestamp('2026-07-31') + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
sym_filter = ' OR '.join(f"symbol LIKE '%{s}%'" for s in symbols)

ohlcv = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{warmup_start}' AND ts < '{end_str}' AND ({sym_filter})", conn)
oi = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{warmup_start}' AND ts < '{end_str}' AND ({sym_filter})", conn)
conn.close()

# Build signals and run engine
engine = SLTPEngine(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee=0.0005, slippage=0.0001, pos_size=0.40,
    leverage=1.0, max_hold=4,
)

all_trades = []
for sym in symbols:
    d6 = build_signal(sym, ohlcv, oi, lookback, threshold)
    if d6 is None:
        continue
    _, trades, _ = engine.run(d6, d6['signal'])
    for t in trades:
        t['symbol'] = sym
        t['entry_time'] = str(d6.index[t['entry_idx']])
        t['exit_time'] = str(d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1])
    all_trades.extend(trades)

# Filter to date range
all_trades.sort(key=lambda x: x['exit_time'])
in_range = [t for t in all_trades if '2025-06-01' <= t['entry_time'][:10] <= '2026-07-31']

print(f"Total trades in range: {len(in_range)}")

# Build trade-by-trade equity curve
bal = start_capital
equity_curve = []  # (exit_time, balance, trade_pnl)
for t in in_range:
    w = weights.get(t['symbol'], 1/3)
    pnl = bal * w * t['net_return']
    bal += pnl
    equity_curve.append({
        'exit_time': t['exit_time'],
        'symbol': t['symbol'],
        'direction': 'LONG' if t['direction'] == 1 else 'SHORT',
        'net_return': t['net_return'],
        'pnl': pnl,
        'balance': bal,
        'exit_type': t['exit_type'],
    })

eq_df = pd.DataFrame(equity_curve)
eq_df['exit_time'] = pd.to_datetime(eq_df['exit_time'])

# Calculate drawdown
eq_df['peak'] = eq_df['balance'].cummax()
eq_df['drawdown'] = (eq_df['balance'] - eq_df['peak']) / eq_df['peak']
eq_df['drawdown_pct'] = eq_df['drawdown'] * 100

# Find max drawdown
max_dd_idx = eq_df['drawdown'].idxmin()
max_dd = eq_df.loc[max_dd_idx]

# Find the peak before max drawdown
peak_before = eq_df.loc[:max_dd_idx, 'balance'].idxmax()
peak_row = eq_df.loc[peak_before]

# Find recovery (if any)
after_dd = eq_df.loc[max_dd_idx:]
recovery = after_dd[after_dd['balance'] >= peak_row['balance']]

print("\n" + "=" * 70)
print("  MAXIMUM DRAWDOWN ANALYSIS (Trade-level)")
print("=" * 70)
print(f"\n  Max Drawdown: {max_dd['drawdown_pct']:.2f}%")
print(f"  Drawdown amount: ${max_dd['balance'] - peak_row['balance']:,.2f}")
print(f"  Peak balance: ${peak_row['balance']:,.2f} at {peak_row['exit_time']}")
print(f"  Trough balance: ${max_dd['balance']:,.2f} at {max_dd['exit_time']}")
print(f"  Peak trade #: {peak_before + 1}")
print(f"  Trough trade #: {max_dd_idx + 1}")

if len(recovery) > 0:
    rec_row = recovery.iloc[0]
    print(f"  Recovery: ${rec_row['balance']:,.2f} at {rec_row['exit_time']}")
    rec_duration = (rec_row['exit_time'] - peak_row['exit_time']).days
    dd_duration = (max_dd['exit_time'] - peak_row['exit_time']).days
    print(f"  Drawdown duration: {dd_duration} days")
    print(f"  Recovery duration: {rec_duration} days")
else:
    print(f"  Recovery: NOT YET RECOVERED (end of backtest still below peak)")

# Top 5 drawdowns
print("\n  Top 5 Drawdown Episodes:")
print(f"  {'#':>3}  {'Peak Date':<22} {'Trough Date':<22} {'Peak $':>12} {'Trough $':>12} {'DD%':>7}  {'Days':>5}")

# Find all drawdown episodes
episodes = []
in_dd = False
dd_start = None
dd_peak = None
dd_trough = None
dd_max = 0

for i, row in eq_df.iterrows():
    if row['drawdown'] < 0 and not in_dd:
        in_dd = True
        dd_start = i
        dd_peak = row['balance']
        dd_trough = row['balance']
        dd_max = row['drawdown']
        dd_peak_time = row['exit_time']
        dd_trough_time = row['exit_time']
    elif in_dd:
        if row['balance'] > dd_peak:
            dd_peak = row['balance']
            dd_peak_time = row['exit_time']
        if row['balance'] < dd_trough:
            dd_trough = row['balance']
            dd_trough_time = row['exit_time']
            dd_max = row['drawdown']
        if row['balance'] >= dd_peak:  # recovered
            episodes.append({
                'peak_time': dd_peak_time,
                'trough_time': dd_trough_time,
                'peak_bal': dd_peak,
                'trough_bal': dd_trough,
                'dd_pct': dd_max * 100,
                'days': (dd_trough_time - dd_peak_time).days,
            })
            in_dd = False

if in_dd:
    episodes.append({
        'peak_time': dd_peak_time,
        'trough_time': dd_trough_time,
        'peak_bal': dd_peak,
        'trough_bal': dd_trough,
        'dd_pct': dd_max * 100,
        'days': (dd_trough_time - dd_peak_time).days,
    })

episodes.sort(key=lambda x: x['dd_pct'])
for idx, ep in enumerate(episodes[:5], 1):
    print(f"  {idx:>3}  {str(ep['peak_time']):<22} {str(ep['trough_time']):<22} "
          f"${ep['peak_bal']:>11,.0f} ${ep['trough_bal']:>11,.0f} {ep['dd_pct']:>6.2f}%  {ep['days']:>5}")

# Monthly max drawdown (intra-month)
print("\n  Monthly Intra-Month Max Drawdown:")
eq_df['month'] = eq_df['exit_time'].dt.to_period('M')
monthly_stats = []
for month, group in eq_df.groupby('month'):
    peak = group['balance'].cummax()
    dd = (group['balance'] - peak) / peak * 100
    max_mdd = dd.min()
    monthly_stats.append({
        'month': str(month),
        'trades': len(group),
        'start_bal': group['balance'].iloc[0],
        'end_bal': group['balance'].iloc[-1],
        'monthly_ret': (group['balance'].iloc[-1] / group['balance'].iloc[0] - 1) * 100,
        'intra_month_mdd': max_mdd,
    })

print(f"  {'Month':<10} {'Start':>10} {'End':>10} {'Ret%':>8} {'MaxDD%':>8} {'Trades':>7}")
print(f"  {'-'*60}")
for m in monthly_stats:
    print(f"  {m['month']:<10} ${m['start_bal']:>9,.0f} ${m['end_bal']:>9,.0f} "
          f"{m['monthly_ret']:>+7.2f}% {m['intra_month_mdd']:>+7.2f}% {m['trades']:>7}")

# Overall stats
print(f"\n  Overall:")
print(f"  Start: ${start_capital:.2f}")
print(f"  End:   ${eq_df['balance'].iloc[-1]:,.2f}")
print(f"  Total Return: {(eq_df['balance'].iloc[-1]/start_capital - 1)*100:+.2f}%")
print(f"  Max Drawdown: {eq_df['drawdown_pct'].min():.2f}%")
print(f"  Avg Drawdown: {eq_df[eq_df['drawdown_pct']<0]['drawdown_pct'].mean():.2f}%")

# Save equity curve for reference
eq_df.to_csv('/tmp/equity_curve.csv', index=False)
print(f"\n  Equity curve saved to /tmp/equity_curve.csv ({len(eq_df)} trades)")
