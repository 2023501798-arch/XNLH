"""
双方向回测引擎: 多空独立持仓，共享资金池。
每个标的可以同时持有 long 和 short 仓位，互不干扰。
"""
import sys
sys.path.insert(0, '/opt/xnlh/quant/backtest')
import ob_signals
ob_signals.DB_PATH = '/opt/xnlh/data/orderbook.db'

from ob_signals import SignalFactory, load_orderbook, split_by_symbol
import pandas as pd
import numpy as np

df = load_orderbook(start='2026-07-07 21:30:00')

factory = SignalFactory()

# Short signal: ask_pressure<-0.3 (动量做空: 卖压大→继续跌)
short_fn = factory.get('ask_pressure')
# Long signal: imb_short>0.3 (动量做多: 买压大→继续涨)
long_fn = factory.get('imb_short')

coins = split_by_symbol(df)

all_rows = []
for sym, df_sym in coins.items():
    df_sym = df_sym.copy()
    df_sym['sig_short'] = short_fn(df_sym, threshold=0.3).values
    df_sym['sig_long'] = long_fn(df_sym, threshold=0.7).values
    all_rows.append(df_sym)

merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)

# Direction-specific TP/SL
short_tp = 0.005  # 0.5%
short_sl = 0.01   # 1.0%
long_tp = 0.01    # 1.0%
long_sl = 0.005   # 0.5%
max_hold = 4.0
pos_pct = 0.10
leverage = 1.0
fee_maker = 0.0002
fee_taker = 0.0005
slip = 2.0 / 10000

capital = 1000.0
positions = {}
trades = []

for _, row in merged.iterrows():
    sym = row['symbol']
    price = row['last_price']
    t = row['timestamp']

    # EXIT CHECK
    for key in list(positions.keys()):
        if key[0] != sym:
            continue
        pos = positions[key]
        direction = key[1]

        if direction == 'short':
            ret = (pos['entry_price'] - price) / pos['entry_price']
            tp_val = short_tp
            sl_val = short_sl
        else:
            ret = (price - pos['entry_price']) / pos['entry_price']
            tp_val = long_tp
            sl_val = long_sl

        hours = (t - pos['entry_time']) / pd.Timedelta(hours=1)
        exit_reason = None
        if ret >= tp_val:
            exit_reason = 'tp'
        elif ret <= -sl_val:
            exit_reason = 'sl'
        elif hours >= max_hold:
            exit_reason = 'timeout'

        if exit_reason:
            if direction == 'short':
                exit_price = price * (1 + slip)
                actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
            else:
                exit_price = price * (1 - slip)
                actual_ret = (exit_price - pos['entry_price']) / pos['entry_price']

            fee = pos['margin'] * fee_maker
            pnl = pos['margin'] * actual_ret * leverage - fee
            capital += pos['margin'] + pnl
            trades.append({
                'symbol': sym, 'direction': direction, 'pnl': pnl,
                'return_pct': actual_ret * 100, 'reason': exit_reason,
                'entry_time': str(pos['entry_time'])[:19],
                'exit_time': str(t)[:19],
            })
            del positions[key]

    # ENTRY CHECK
    hour = t.hour + t.minute / 60.0
    is_us_hours = (hour >= 22.0 or hour < 4.0)

    for direction, sig_col in [('short', 'sig_short'), ('long', 'sig_long')]:
        key = (sym, direction)
        if key in positions:
            continue
        if row[sig_col] != 1:
            continue
        if not is_us_hours:
            continue

        total_margin = sum(p['margin'] for p in positions.values())
        available = capital - total_margin
        needed = capital * pos_pct

        if available >= needed and needed > 1.0:
            if direction == 'short':
                entry_price = price * (1 - slip)
            else:
                entry_price = price * (1 + slip)

            positions[key] = {
                'entry_price': entry_price,
                'entry_time': t,
                'margin': needed,
            }
            capital -= needed

# Close remaining
for key in list(positions.keys()):
    pos = positions[key]
    sym, direction = key
    last_price = merged[merged['symbol'] == sym].iloc[-1]['last_price']
    if direction == 'short':
        exit_price = last_price * (1 + slip)
        actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
    else:
        exit_price = last_price * (1 - slip)
        actual_ret = (exit_price - pos['entry_price']) / pos['entry_price']
    fee = pos['margin'] * fee_taker
    pnl = pos['margin'] * actual_ret * leverage - fee
    capital += pos['margin'] + pnl
    trades.append({
        'symbol': sym, 'direction': direction, 'pnl': pnl,
        'return_pct': actual_ret * 100, 'reason': 'end_of_data',
    })

# RESULTS
print("=" * 65)
print("  Dual: ask_pressure<-0.3 (SHORT TP0.5/SL1) + imb_short>0.3 (LONG TP1/SL0.5)")
print("=" * 65)

total_pnl = sum(t['pnl'] for t in trades)
print(f"\nTotal trades: {len(trades)} | Total PnL: {total_pnl:+.2f} USDT\n")

for direction in ['short', 'long']:
    dt = [t for t in trades if t['direction'] == direction]
    if not dt:
        continue
    wins = [t for t in dt if t['pnl'] > 0]
    losses = [t for t in dt if t['pnl'] <= 0]
    wr = len(wins) / len(dt) * 100
    pf = abs(sum(t['pnl'] for t in wins)) / abs(sum(t['pnl'] for t in losses)) if losses and sum(t['pnl'] for t in losses) != 0 else 999
    pnl = sum(t['pnl'] for t in dt)
    label = "SHORT" if direction == "short" else "LONG "
    print(f"  {label}: {len(dt):3d} trades | WR={wr:.1f}% | PF={pf:.2f} | PnL={pnl:+.2f}")

print(f"\n{'Symbol':12s} {'Dir':5s} {'#':>4} {'WR%':>6} {'PF':>6} {'PnL':>8}")
print("-" * 48)
for sym in sorted(set(t['symbol'] for t in trades)):
    for direction in ['short', 'long']:
        dt = [t for t in trades if t['symbol'] == sym and t['direction'] == direction]
        if not dt:
            continue
        wins = [t for t in dt if t['pnl'] > 0]
        losses = [t for t in dt if t['pnl'] <= 0]
        wr = len(wins) / len(dt) * 100
        pf = abs(sum(t['pnl'] for t in wins)) / abs(sum(t['pnl'] for t in losses)) if losses and sum(t['pnl'] for t in losses) != 0 else 999
        pnl = sum(t['pnl'] for t in dt)
        label = "S" if direction == "short" else "L"
        print(f"  {sym:12s} {label:5s} {len(dt):>4} {wr:>5.0f}% {pf:>5.2f} {pnl:>+7.2f}")
