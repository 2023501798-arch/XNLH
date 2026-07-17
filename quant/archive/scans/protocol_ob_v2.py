"""
Protocol v2 — Orderbook Signal Backtest
========================================
Based on IC findings:
- imbalance > 0.3 → LONG (1-5min hold, IC peaks at 30s)
- spread_bps > median → LONG (15min hold)

Uses 2-second orderbook data, simulates realistic execution.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from datetime import datetime

DB_PATH = 'D:/XNLH/data/market_data_server.duckdb'


def load_orderbook(symbol='BTC/USDT:USDT'):
    import duckdb
    con = duckdb.connect(DB_PATH, read_only=True)
    df = con.execute(
        "SELECT timestamp, last_price, imbalance, spread, bid_wall_20, ask_wall_20, buy_ratio "
        "FROM ob_snapshots WHERE symbol='" + symbol + "' ORDER BY timestamp"
    ).fetchdf()
    con.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df


def backtest_signal(df, signal_col, threshold, direction='above',
                    hold_seconds=180, trailing_stop=0.005, hard_stop=0.01,
                    pos_pct=0.1, leverage=2.0):
    """
    Backtest a signal on 2-second orderbook data.
    """
    cap = 1.0
    positions = {}
    trades = []
    fee = 0.001

    prices = df['last_price'].values
    signals = (df[signal_col].values > threshold) if direction == 'above' else (df[signal_col].values < threshold)
    timestamps = df['timestamp'].values

    for i in range(len(df)):
        t = timestamps[i]
        price = prices[i]

        # Check exits
        to_close = []
        for inst, pos in positions.items():
            ret = price / pos['entry'] - 1
            elapsed = (t - pos['time']).astype('timedelta64[s]').astype(int)
            peak = max(pos.get('peak', pos['entry']), price)
            pos['peak'] = peak
            dd = price / peak - 1

            ex = None
            if ret <= -hard_stop:
                ex = 'hard_stop'
            elif ret > 0 and dd <= -trailing_stop:
                ex = 'trailing_stop'
            elif elapsed >= hold_seconds:
                ex = 'time_exit'

            if ex:
                pnl = pos['size'] * ret * (1 - fee)
                cap += pos['size'] + pnl
                trades.append({
                    'ret': ret, 'reason': ex, 'elapsed': elapsed,
                    'peak': pos['peak'] / pos['entry'] - 1,
                })
                to_close.append(inst)

        for inst in to_close:
            del positions[inst]

        # Entry
        if signals[i] and len(positions) == 0:
            size = cap * pos_pct * leverage
            if size > 0.01:
                positions['BTC'] = {'entry': price, 'time': t, 'size': size, 'peak': price}
                cap -= size

    # Close remaining
    for inst, pos in list(positions.items()):
        price = prices[-1]
        ret = price / pos['entry'] - 1
        cap += pos['size'] + pos['size'] * ret * (1 - fee)
        trades.append({'ret': ret, 'reason': 'end', 'elapsed': 0, 'peak': pos['peak'] / pos['entry'] - 1})

    return trades, cap


def run():
    print('=' * 70)
    print('  Protocol v2 — Orderbook Signal Backtest (2s data)')
    print('=' * 70)

    df = load_orderbook()
    print(f'  Rows: {len(df)}, Range: {df["timestamp"].min()} -> {df["timestamp"].max()}')

    # Compute features
    df['spread_bps'] = df['spread'] / (df['last_price'] + 1e-10) * 10000
    df['imb_z'] = (df['imbalance'] - df['imbalance'].rolling(100).mean()) / (df['imbalance'].rolling(100).std() + 1e-10)

    median_spread = df['spread_bps'].median()

    # Define signals
    signals = {
        'IMB>0.3 (30s hold)': {
            'col': 'imbalance', 'threshold': 0.3, 'direction': 'above',
            'hold': 30, 'ts': 0.003, 'hs': 0.005,
        },
        'IMB>0.3 (1min hold)': {
            'col': 'imbalance', 'threshold': 0.3, 'direction': 'above',
            'hold': 60, 'ts': 0.005, 'hs': 0.01,
        },
        'IMB>0.3 (5min hold)': {
            'col': 'imbalance', 'threshold': 0.3, 'direction': 'above',
            'hold': 300, 'ts': 0.008, 'hs': 0.015,
        },
        'IMB>0.5 (1min hold)': {
            'col': 'imbalance', 'threshold': 0.5, 'direction': 'above',
            'hold': 60, 'ts': 0.005, 'hs': 0.01,
        },
        'SPREAD>med (5min)': {
            'col': 'spread_bps', 'threshold': median_spread, 'direction': 'above',
            'hold': 300, 'ts': 0.008, 'hs': 0.015,
        },
        'SPREAD>med (15min)': {
            'col': 'spread_bps', 'threshold': median_spread, 'direction': 'above',
            'hold': 900, 'ts': 0.01, 'hs': 0.02,
        },
        'IMB_Z>2 (1min)': {
            'col': 'imb_z', 'threshold': 2.0, 'direction': 'above',
            'hold': 60, 'ts': 0.005, 'hs': 0.01,
        },
    }

    print(f'\n  {"Signal":<25} {"Hold":>5} {"Trades":>7} {"WR%":>6} {"AvgRet":>8} {"PF":>6} {"Return":>8} {"MaxDD":>8}')
    print(f'  {"-"*75}')

    best_ret = -999
    best_name = ''
    best_trades = None

    for name, cfg in signals.items():
        trades, final = backtest_signal(
            df, cfg['col'], cfg['threshold'], cfg['direction'],
            hold_seconds=cfg['hold'], trailing_stop=cfg['ts'], hard_stop=cfg['hs'],
        )

        if not trades:
            print(f'  {name:<25} {cfg["hold"]:>4}s {"0":>7} -       -       -       -       -')
            continue

        wins = sum(1 for t in trades if t['ret'] > 0)
        wr = wins / len(trades) * 100
        avg = np.mean([t['ret'] for t in trades]) * 100
        pf_num = sum(t['ret'] for t in trades if t['ret'] > 0)
        pf_den = abs(sum(t['ret'] for t in trades if t['ret'] < 0))
        pf = pf_num / pf_den if pf_den > 0 else float('inf')
        ret = (final - 1) * 100

        # Simple MDD calculation
        eq = [1.0]
        for t in trades:
            eq.append(eq[-1] * (1 + t['ret'] - 0.001))
        peak = max(eq)
        mdd = (min(eq) / peak - 1) * 100

        print(f'  {name:<25} {cfg["hold"]:>4}s {len(trades):>7} {wr:>5.1f}% {avg:>+7.3f}% {pf:>5.2f} {ret:>+7.1f}% {mdd:>7.1f}%')

        if ret > best_ret:
            best_ret = ret
            best_name = name
            best_trades = trades

    # Best signal detail
    if best_trades:
        print(f'\n  Best: {best_name}')
        wins = [t for t in best_trades if t['ret'] > 0]
        losses = [t for t in best_trades if t['ret'] <= 0]
        print(f'  Wins: {len(wins)}, avg={np.mean([t["ret"] for t in wins])*100:+.3f}%')
        print(f'  Losses: {len(losses)}, avg={np.mean([t["ret"] for t in losses])*100:+.3f}%')
        print(f'  W/L ratio: {abs(np.mean([t["ret"] for t in wins]) / np.mean([t["ret"] for t in losses])) if losses and np.mean([t["ret"] for t in losses]) != 0 else 0:.2f}')

        # Exit reasons
        reasons = {}
        for t in best_trades:
            r = t['reason']
            if r not in reasons:
                reasons[r] = []
            reasons[r].append(t['ret'])
        print(f'  Exit reasons:')
        for r, rets in sorted(reasons.items()):
            print(f'    {r}: {len(rets)} trades, avg={np.mean(rets)*100:+.3f}%')

    print('\n' + '=' * 70)


if __name__ == '__main__':
    run()
