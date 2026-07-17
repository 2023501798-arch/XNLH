"""
Altcoin Rotation Strategy
==========================
Monitor multiple altcoins, rotate into the strongest signals.

Hypothesis: In altcoin seasons, money flows from coin to coin.
Early detection of volume spikes + price breakouts can capture
the move before it's fully priced in.

Signals (per coin):
  R1: Volume spike (>2x 20-bar avg) + price up >2%
  R2: 3 consecutive green bars + expanding volume
  R3: New 20-bar high + volume >1.5x
  R4: Price breaks above EMA20 + volume spike

Portfolio:
  - Score each coin by signal strength
  - Hold top N coins (equal weight)
  - Rebalance every 4-24 hours
  - Exit when signal fades or stop loss hits

Usage:
    python research/altcoin_rotation.py
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
import duckdb, pandas as pd, numpy as np
from backtest.engine import SLTPEngine

DB = 'D:/XNLH/data/market_data_server.duckdb'

# Altcoins with enough data and volume
ALTCOINS = [
    'PEPE-USDT-SWAP', 'SHIB-USDT-SWAP', 'DOGE-USDT-SWAP',
    'ADA-USDT-SWAP', 'XRP-USDT-SWAP', 'ARB-USDT-SWAP',
    'SUI-USDT-SWAP', 'WIF-USDT-SWAP', 'OP-USDT-SWAP',
    'TRX-USDT-SWAP', 'NEAR-USDT-SWAP', 'DOT-USDT-SWAP',
    'APT-USDT-SWAP', 'UNI-USDT-SWAP', 'SOL-USDT-SWAP',
]


def load_all():
    """Load 1H data for all altcoins."""
    con = duckdb.connect(DB, read_only=True)
    data = {}
    for inst in ALTCOINS:
        df = con.execute("""
            SELECT ts, open, high, low, close, vol
            FROM klines WHERE inst_id = '{}' AND bar = '1H'
            ORDER BY ts
        """.format(inst)).fetchdf()
        if len(df) > 100:
            df['ts'] = pd.to_datetime(df['ts'])
            df = df.set_index('ts')
            data[inst] = df
    con.close()
    return data


def compute_signals(df):
    """Compute rotation signals for a single coin."""
    close = df['close']; vol = df['vol']; ret = close.pct_change()
    vol_ma20 = vol.rolling(20).mean()
    vol_ratio = vol / vol_ma20
    ema20 = close.ewm(span=20).mean()
    N = len(df)

    # R1: Volume spike + price up
    r1 = pd.Series(0, index=df.index, dtype=int)
    for i in range(21, N):
        if vol_ratio.iloc[i] > 2.0 and ret.iloc[i] > 0.02:
            r1.iloc[i] = 1

    # R2: 3 consecutive green + expanding volume
    r2 = pd.Series(0, index=df.index, dtype=int)
    for i in range(4, N):
        if (ret.iloc[i] > 0 and ret.iloc[i-1] > 0 and ret.iloc[i-2] > 0 and
            vol_ratio.iloc[i] > 1.2 and vol_ratio.iloc[i] > vol_ratio.iloc[i-1]):
            r2.iloc[i] = 1

    # R3: New 20-bar high + volume
    r3 = pd.Series(0, index=df.index, dtype=int)
    for i in range(21, N):
        if close.iloc[i] > df['high'].iloc[i-21:i].max() and vol_ratio.iloc[i] > 1.5:
            r3.iloc[i] = 1

    # R4: Break above EMA20 + volume spike
    r4 = pd.Series(0, index=df.index, dtype=int)
    for i in range(21, N):
        if (close.iloc[i] > ema20.iloc[i] and close.iloc[i-1] <= ema20.iloc[i-1] and
            vol_ratio.iloc[i] > 1.5):
            r4.iloc[i] = 1

    # Score: sum of signals (0-4)
    score = r1 + r2 + r3 + r4
    return score, {'R1': r1, 'R2': r2, 'R3': r3, 'R4': r4}


def backtest_rotation(data, top_n=3, hold_hours=12, rebalance_hours=4,
                      stop_loss=0.05, take_profit=0.10):
    """
    Rotation backtest:
    - Every rebalance_hours, score all coins
    - Buy top_n coins with highest score
    - Hold for hold_hours or until SL/TP
    - Equal weight allocation
    """
    # Align all coins to common timeline
    all_times = set()
    for df in data.values():
        all_times.update(df.index)
    timeline = sorted(all_times)

    # Compute scores for all coins
    scores = {}
    signals = {}
    for inst, df in data.items():
        scores[inst], signals[inst] = compute_signals(df)

    # Simulation
    capital = 1.0
    positions = {}  # inst -> {entry_price, entry_time, size}
    trades = []
    equity_curve = []
    fee = 0.001  # 0.1% per trade (higher for altcoins)
    slippage = 0.001

    for t in timeline:
        # Check existing positions for exit
        to_close = []
        for inst, pos in positions.items():
            if inst not in data or t not in data[inst].index:
                continue
            price = data[inst].loc[t, 'close']
            ret = price / pos['entry_price'] - 1
            hours_held = (t - pos['entry_time']).total_seconds() / 3600

            # Exit conditions
            exit_reason = None
            if ret <= -stop_loss:
                exit_reason = 'stop_loss'
            elif ret >= take_profit:
                exit_reason = 'take_profit'
            elif hours_held >= hold_hours:
                exit_reason = 'time_exit'
            elif scores[inst].get(t, 0) == 0:
                exit_reason = 'signal_fade'

            if exit_reason:
                pnl = pos['size'] * ret * (1 - fee - slippage)
                capital += pos['size'] + pnl
                trades.append({
                    'inst': inst, 'entry_time': pos['entry_time'], 'exit_time': t,
                    'entry_price': pos['entry_price'], 'exit_price': price,
                    'return': ret, 'pnl': pnl, 'reason': exit_reason,
                    'hours_held': hours_held,
                })
                to_close.append(inst)

        for inst in to_close:
            del positions[inst]

        # Rebalance: find top scoring coins
        if t.minute == 0 and t.hour % rebalance_hours == 0:
            # Score all coins at this time
            current_scores = {}
            for inst in data:
                if t in scores[inst].index:
                    s = scores[inst].loc[t]
                    if s > 0 and inst not in positions:
                        current_scores[inst] = s

            # Sort by score, take top N
            ranked = sorted(current_scores.items(), key=lambda x: -x[1])
            to_buy = [inst for inst, _ in ranked[:top_n - len(positions)]]

            # Buy
            if to_buy and capital > 0:
                size_per = capital / (top_n - len(positions) + len(positions))
                size_per = min(size_per, capital / len(to_buy))
                for inst in to_buy:
                    if inst in data and t in data[inst].index:
                        price = data[inst].loc[t, 'close']
                        actual_size = size_per * (1 - fee - slippage)
                        positions[inst] = {
                            'entry_price': price, 'entry_time': t, 'size': actual_size
                        }
                        capital -= size_per

        # Record equity
        total_equity = capital
        for inst, pos in positions.items():
            if inst in data and t in data[inst].index:
                price = data[inst].loc[t, 'close']
                total_equity += pos['size'] * (price / pos['entry_price'])
        equity_curve.append({'time': t, 'equity': total_equity})

    # Close remaining positions
    for inst, pos in list(positions.items()):
        if inst in data:
            last_price = data[inst]['close'].iloc[-1]
            ret = last_price / pos['entry_price'] - 1
            pnl = pos['size'] * ret * (1 - fee - slippage)
            capital += pos['size'] + pnl
            trades.append({
                'inst': inst, 'entry_time': pos['entry_time'],
                'exit_time': data[inst].index[-1],
                'entry_price': pos['entry_price'], 'exit_price': last_price,
                'return': ret, 'pnl': pnl, 'reason': 'end_of_data',
                'hours_held': 0,
            })

    return trades, equity_curve, capital


def main():
    print('=' * 80)
    print('  Altcoin Rotation Strategy')
    print('=' * 80)

    data = load_all()
    print(f'\n  Loaded {len(data)} coins:')
    for inst, df in data.items():
        print(f'    {inst}: {len(df)} bars, {df.index[0]} -> {df.index[-1]}')

    # Run backtest with different parameters
    configs = [
        {'top_n': 2, 'hold_hours': 8, 'rebalance_hours': 4, 'stop_loss': 0.05, 'take_profit': 0.08},
        {'top_n': 3, 'hold_hours': 12, 'rebalance_hours': 4, 'stop_loss': 0.05, 'take_profit': 0.10},
        {'top_n': 3, 'hold_hours': 24, 'rebalance_hours': 6, 'stop_loss': 0.08, 'take_profit': 0.15},
        {'top_n': 5, 'hold_hours': 12, 'rebalance_hours': 4, 'stop_loss': 0.05, 'take_profit': 0.10},
    ]

    print('\n  ' + '-' * 75)
    hdr = '  {:<10} {:>5} {:>6} {:>4} {:>5} {:>6} {:>8} {:>8} {:>6} {:>7}'.format(
        'Config', 'TopN', 'Hold', 'RB', 'SL%', 'TP%', 'Return', 'MDD', 'Trades', 'WR%')
    print(hdr)
    print('  ' + '-' * 75)

    best_config = None
    best_return = -999

    for i, cfg in enumerate(configs):
        trades, eq, final = backtest_rotation(data, **cfg)
        if not trades:
            continue

        eq_df = pd.DataFrame(eq)
        eq_df['ret'] = eq_df['equity'].pct_change()
        peak = eq_df['equity'].expanding().max()
        dd = (eq_df['equity'] - peak) / peak
        mdd = dd.min() * 100

        total_ret = (final - 1) * 100
        wins = sum(1 for t in trades if t['pnl'] > 0)
        wr = wins / len(trades) * 100 if trades else 0

        label = f'C{i+1}'
        print('  {:<10} {:>5} {:>5}h {:>3}h {:>4.1f}% {:>5.1f}% {:>+7.1f}% {:>7.1f}% {:>6} {:>6.1f}%'.format(
            label, cfg['top_n'], cfg['hold_hours'], cfg['rebalance_hours'],
            cfg['stop_loss']*100, cfg['take_profit']*100,
            total_ret, mdd, len(trades), wr))

        if total_ret > best_return:
            best_return = total_ret
            best_config = cfg
            best_trades = trades
            best_eq = eq_df

    # Detailed analysis of best config
    if best_config:
        print(f'\n  Best Config: top_n={best_config["top_n"]}, hold={best_config["hold_hours"]}h, '
              f'rb={best_config["rebalance_hours"]}h, SL={best_config["stop_loss"]*100}%, '
              f'TP={best_config["take_profit"]*100}%')

        # Per-coin breakdown
        print('\n  Per-Coin Performance:')
        coin_stats = {}
        for t in best_trades:
            inst = t['inst']
            if inst not in coin_stats:
                coin_stats[inst] = {'trades': 0, 'wins': 0, 'total_ret': 0}
            coin_stats[inst]['trades'] += 1
            if t['pnl'] > 0:
                coin_stats[inst]['wins'] += 1
            coin_stats[inst]['total_ret'] += t['return']

        hdr_c = '  {:<25} {:>6} {:>6} {:>8} {:>10}'.format('Coin', 'Trades', 'WR%', 'AvgRet', 'TotalRet')
        print(hdr_c)
        print('  ' + '-' * 60)
        for inst, s in sorted(coin_stats.items(), key=lambda x: -x[1]['total_ret']):
            wr = s['wins'] / s['trades'] * 100 if s['trades'] else 0
            avg = s['total_ret'] / s['trades'] * 100 if s['trades'] else 0
            print('  {:<25} {:>6} {:>5.0f}% {:>+7.2f}% {:>+9.1f}%'.format(
                inst, s['trades'], wr, avg, s['total_ret']*100))

        # Exit reason breakdown
        print('\n  Exit Reasons:')
        reasons = {}
        for t in best_trades:
            r = t['reason']
            if r not in reasons:
                reasons[r] = {'count': 0, 'total_ret': 0}
            reasons[r]['count'] += 1
            reasons[r]['total_ret'] += t['return']
        for r, s in sorted(reasons.items(), key=lambda x: -x[1]['count']):
            avg = s['total_ret'] / s['count'] * 100
            print('  {:<15} {:>5} trades  avg_ret={:+.2f}%'.format(r, s['count'], avg))

        # Monthly returns
        print('\n  Monthly Returns:')
        best_eq['month'] = best_eq['time'].dt.to_period('M')
        monthly = best_eq.groupby('month')['equity'].last().pct_change().dropna()
        for m, r in monthly.items():
            bar = '+' * max(0, int(r*100/3)) if r > 0 else '-' * max(0, int(-r*100/3))
            print(f'    {m} {r*100:>+7.1f}%  {bar}')

        # Recent trades
        print('\n  Last 10 Trades:')
        for t in best_trades[-10:]:
            inst_short = t['inst'].replace('-USDT-SWAP', '')
            print('  {} {} {:<6} {:.6f} -> {:.6f} {:+.2f}%  {}  {}'.format(
                t['entry_time'].strftime('%m-%d %H:%M'),
                inst_short, 'LONG',
                t['entry_price'], t['exit_price'],
                t['return']*100, t['reason'],
                f'{t["hours_held"]:.0f}h'))

    print('\n' + '=' * 80)


if __name__ == '__main__':
    main()
