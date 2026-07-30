"""
Walk-Forward Backtest: SHORT Imbalance > 0.5
=============================================
Frozen parameters:
  - Signal: imbalance > 0.5
  - Direction: SHORT
  - TP: 0.5%, SL: 1%, Hold: 4h
  - Position: 20% × 2x leverage
  - Targets: SNDK, MU, SKHYNIX, HYPE, ZEC, SPCX, XAU, SOXL, SOL

Train: 2026-07-06 (before US market)
Test:  2026-07-06 21:30+ (US market open Beijing time)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np

DB_PATH = '/opt/xnlh/data/orderbook.db'

TARGET_COINS = ['SNDK', 'MU', 'SKHYNIX', 'HYPE', 'ZEC', 'SPCX', 'XAU', 'SOXL', 'SOL']

# Frozen parameters
IMB_THRESHOLD = 0.5
TP_PCT = 0.005       # 0.5%
SL_PCT = 0.01        # 1%
MAX_HOLD_HOURS = 4
POS_PCT = 0.2        # 20% of capital
LEVERAGE = 2.0
FEE_TAKER = 0.0005   # 0.05%
FEE_MAKER = 0.0002   # 0.02%
SLIPPAGE_BPS = 1.0


def load_data():
    """Load orderbook data for target coins."""
    conn = sqlite3.connect(DB_PATH)
    syms = [f'{c}/USDT:USDT' for c in TARGET_COINS]
    placeholders = ','.join(['?'] * len(syms))
    df = pd.read_sql(f'''
        SELECT timestamp, symbol, last_price, imbalance
        FROM snapshots
        WHERE symbol IN ({placeholders})
        ORDER BY symbol, timestamp
    ''', conn, params=syms)
    conn.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'], format='mixed')
    return df


def run_backtest_for_symbol(df_sym, capital_start=1000.0):
    """Run SHORT imbalance backtest for a single symbol.

    Returns trades list and equity series.
    """
    prices = df_sym['last_price'].values
    imbs = df_sym['imbalance'].values
    times = df_sym['timestamp'].values
    N = len(prices)

    capital = capital_start
    position = None
    trades = []
    equity = []

    for i in range(N):
        price = prices[i]
        imb = imbs[i]
        t = times[i]

        # === CHECK EXIT ===
        if position is not None:
            ret = (position['entry_price'] - price) / position['entry_price']
            hours = (t - position['entry_time']) / np.timedelta64(1, 'h')
            exit_reason = None

            if ret >= TP_PCT:
                exit_reason = 'tp'
            elif ret <= -SL_PCT:
                exit_reason = 'sl'
            elif hours >= MAX_HOLD_HOURS:
                exit_reason = 'timeout'

            if exit_reason:
                exit_price = price * (1 + SLIPPAGE_BPS / 10000)
                actual_ret = (position['entry_price'] - exit_price) / position['entry_price']
                fee = position['margin'] * FEE_MAKER
                pnl = position['margin'] * actual_ret * LEVERAGE - fee
                capital += position['margin'] + pnl

                trades.append({
                    'entry_time': position['entry_time'],
                    'exit_time': t,
                    'entry_price': position['entry_price'],
                    'exit_price': exit_price,
                    'return': actual_ret,
                    'pnl': pnl,
                    'reason': exit_reason,
                    'hours': hours,
                })
                position = None

        # === CHECK ENTRY ===
        if position is None and imb > IMB_THRESHOLD:
            margin = capital * POS_PCT
            if margin > 1.0:
                entry_price = price * (1 - SLIPPAGE_BPS / 10000)
                position = {
                    'entry_price': entry_price,
                    'entry_time': t,
                    'margin': margin,
                }
                capital -= margin

        # Track equity
        eq = capital
        if position:
            unrealized = position['margin'] * ((position['entry_price'] - price) / position['entry_price']) * LEVERAGE
            eq += position['margin'] + unrealized
        equity.append({'timestamp': t, 'equity': eq})

    # Close remaining position
    if position:
        price = prices[-1]
        exit_price = price * (1 + SLIPPAGE_BPS / 10000)
        actual_ret = (position['entry_price'] - exit_price) / position['entry_price']
        fee = position['margin'] * FEE_MAKER
        pnl = position['margin'] * actual_ret * LEVERAGE - fee
        capital += position['margin'] + pnl
        trades.append({
            'entry_time': position['entry_time'],
            'exit_time': times[-1],
            'entry_price': position['entry_price'],
            'exit_price': exit_price,
            'return': actual_ret,
            'pnl': pnl,
            'reason': 'end_of_data',
            'hours': 0,
        })

    return trades, pd.DataFrame(equity)


def run_backtest(data, label='Test'):
    """Run SHORT imbalance backtest across all symbols."""
    all_trades = []
    all_equity = []

    for sym in data['symbol'].unique():
        df_sym = data[data['symbol'] == sym].sort_values('timestamp').reset_index(drop=True)
        trades, eq = run_backtest_for_symbol(df_sym)
        for t in trades:
            t['symbol'] = sym
        all_trades.extend(trades)
        all_equity.append(eq)

    # Merge equity curves (sum across symbols)
    if all_equity:
        combined = pd.concat(all_equity).groupby('timestamp')['equity'].sum().reset_index()
        combined = combined.sort_values('timestamp').reset_index(drop=True)
    else:
        combined = pd.DataFrame(columns=['timestamp', 'equity'])

    return all_trades, combined


def print_summary(trades, equity_df, label):
    """Print backtest summary."""
    print(f'\n{"="*60}')
    print(f'  {label}')
    print(f'{"="*60}')

    if not trades:
        print('  No trades executed.')
        return

    wins = [t for t in trades if t['pnl'] > 0]
    losses = [t for t in trades if t['pnl'] <= 0]

    total_pnl = sum(t['pnl'] for t in trades)
    win_rate = len(wins) / len(trades) * 100

    avg_win = np.mean([t['return'] for t in wins]) * 100 if wins else 0
    avg_loss = np.mean([t['return'] for t in losses]) * 100 if losses else 0

    eq = equity_df['equity'].values
    peak = np.maximum.accumulate(eq)
    dd = (eq - peak) / peak
    max_dd = dd.min() * 100

    pf = abs(sum(t['pnl'] for t in wins)) / abs(sum(t['pnl'] for t in losses)) if losses and sum(t['pnl'] for t in losses) != 0 else float('inf')

    print(f'  Trades:      {len(trades)}')
    print(f'  Wins/Losses: {len(wins)}/{len(losses)}')
    print(f'  Win Rate:    {win_rate:.1f}%')
    print(f'  Avg Win:     {avg_win:+.3f}%')
    print(f'  Avg Loss:    {avg_loss:+.3f}%')
    print(f'  Total PnL:   {total_pnl:+.2f} USDT')
    print(f'  Return:      {(eq[-1]/eq[0]-1)*100:+.2f}%')
    print(f'  Max DD:      {max_dd:.2f}%')
    print(f'  Profit Factor: {pf:.2f}')

    # Per-symbol breakdown
    print(f'\n  Per-Symbol:')
    print(f'  {"Symbol":<12} {"Trades":>7} {"WR%":>6} {"AvgRet%":>9} {"PnL":>10}')
    print(f'  {"-"*44}')
    for sym in sorted(set(t['symbol'] for t in trades)):
        st = [t for t in trades if t['symbol'] == sym]
        sw = [t for t in st if t['pnl'] > 0]
        wr = len(sw) / len(st) * 100 if st else 0
        avg_r = np.mean([t['return'] for t in st]) * 100
        pnl = sum(t['pnl'] for t in st)
        print(f'  {sym:<12} {len(st):>7} {wr:>5.0f}% {avg_r:>+8.3f}% {pnl:>+9.2f}')

    # Exit reason breakdown
    print(f'\n  Exit Reasons:')
    reasons = {}
    for t in trades:
        r = t['reason']
        if r not in reasons:
            reasons[r] = {'count': 0, 'pnl': 0}
        reasons[r]['count'] += 1
        reasons[r]['pnl'] += t['pnl']
    for r, d in sorted(reasons.items()):
        print(f'    {r:<12} {d["count"]:>4} trades  PnL: {d["pnl"]:>+.2f}')

    # Trade list
    print(f'\n  Trade List:')
    print(f'  {"#":>3} {"Symbol":<10} {"Entry":>14} {"Exit":>14} {"Ret%":>7} {"PnL":>8} {"Reason":<10}')
    print(f'  {"-"*70}')
    for i, t in enumerate(trades):
        print(f'  {i+1:>3} {t["symbol"]:<10} {t["entry_price"]:>14.4f} {t["exit_price"]:>14.4f} '
              f'{t["return"]*100:>+6.2f}% {t["pnl"]:>+7.2f} {t["reason"]:<10}')


def main():
    print('Loading data...')
    df = load_data()
    print(f'Total rows: {len(df)}')

    cutoff = pd.Timestamp('2026-07-06 21:30:00')
    train = df[df['timestamp'] < cutoff].copy()
    test = df[df['timestamp'] >= cutoff].copy()
    print(f'Train: {len(train)} rows ({train["timestamp"].min()} ~ {train["timestamp"].max()})')
    print(f'Test:  {len(test)} rows ({test["timestamp"].min()} ~ {test["timestamp"].max()})')

    print('\nRunning train backtest...')
    train_trades, train_eq = run_backtest(train, 'Train')
    print_summary(train_trades, train_eq, 'TRAIN SET (July 6 before 21:30)')

    print('\nRunning test backtest...')
    test_trades, test_eq = run_backtest(test, 'Test')
    print_summary(test_trades, test_eq, 'TEST SET (July 6 21:30+ ~ July 7)')

    # Walk-forward comparison
    print(f'\n{"="*60}')
    print(f'  WALK-FORWARD COMPARISON')
    print(f'{"="*60}')
    if train_trades and test_trades:
        train_wr = len([t for t in train_trades if t['pnl'] > 0]) / len(train_trades) * 100
        test_wr = len([t for t in test_trades if t['pnl'] > 0]) / len(test_trades) * 100
        train_pf = abs(sum(t['pnl'] for t in train_trades if t['pnl'] > 0)) / abs(sum(t['pnl'] for t in train_trades if t['pnl'] <= 0)) if any(t['pnl'] <= 0 for t in train_trades) else float('inf')
        test_pf = abs(sum(t['pnl'] for t in test_trades if t['pnl'] > 0)) / abs(sum(t['pnl'] for t in test_trades if t['pnl'] <= 0)) if any(t['pnl'] <= 0 for t in test_trades) else float('inf')
        print(f'  Train WR: {train_wr:.1f}%  |  Test WR: {test_wr:.1f}%')
        print(f'  Train PF: {train_pf:.2f}   |  Test PF: {test_pf:.2f}')
        print(f'  Train Trades: {len(train_trades)}  |  Test Trades: {len(test_trades)}')
    else:
        print('  Insufficient trades for comparison.')


if __name__ == '__main__':
    main()
