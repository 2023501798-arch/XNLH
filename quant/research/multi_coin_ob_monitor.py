"""
Multi-Coin Orderbook Imbalance Monitor
========================================
Monitors 11 coins for imbalance>0.5 signals.
Logs signals and simulated P&L.

Coins: BTC, ETH, SOL, SNDK, MU, HYPE, SPCX, SKHYNIX, XAU, ZEC, SOXL
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from datetime import datetime
from pathlib import Path

DB_PATH = '/opt/xnlh/data/orderbook.db'
LOG_PATH = '/opt/xnlh/data/ob_signals.log'
PNL_PATH = '/opt/xnlh/data/ob_pnl.log'

TARGETS = [
    'BTC/USDT:USDT', 'ETH/USDT:USDT', 'SOL/USDT:USDT',
    'SNDK/USDT:USDT', 'MU/USDT:USDT', 'HYPE/USDT:USDT',
    'SPCX/USDT:USDT', 'SKHYNIX/USDT:USDT', 'XAU/USDT:USDT',
    'ZEC/USDT:USDT', 'SOXL/USDT:USDT',
]


def load_data(symbol, min_rows=30):
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql(
        "SELECT timestamp, last_price, imbalance, spread, buy_ratio "
        "FROM snapshots WHERE symbol='" + symbol + "' ORDER BY timestamp",
        conn
    )
    conn.close()
    if len(df) < min_rows:
        return None
    df['timestamp'] = pd.to_datetime(df['timestamp'], format='ISO8601')
    df['gap'] = df['timestamp'].diff().dt.total_seconds()
    dense = df[df['gap'] < 30].copy().reset_index(drop=True)
    if len(dense) < min_rows:
        return None
    # Compute dynamics
    imb = dense['imbalance']
    dense['imb_mom'] = imb.ewm(span=3).mean() - imb.ewm(span=6).mean()
    dense['imb_speed'] = imb.diff(3) / 3
    return dense


def check_signals(df, threshold=0.5):
    """Check if latest bar has imbalance > threshold."""
    latest = df.iloc[-1]
    imb = latest['imbalance']
    mom = latest.get('imb_mom', 0)
    speed = latest.get('imb_speed', 0)
    price = latest['last_price']
    ts = latest['timestamp']

    signals = []
    if imb > threshold:
        signals.append({
            'type': 'IMBALANCE_LONG',
            'strength': imb,
            'imbalance': imb,
            'momentum': mom,
            'speed': speed,
            'price': price,
            'timestamp': ts,
        })
    if imb < -threshold:
        signals.append({
            'type': 'IMBALANCE_SHORT',
            'strength': abs(imb),
            'imbalance': imb,
            'momentum': mom,
            'speed': speed,
            'price': price,
            'timestamp': ts,
        })
    return signals


def run_scan():
    now = datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')
    all_signals = []

    for symbol in TARGETS:
        df = load_data(symbol)
        if df is None:
            continue
        signals = check_signals(df)
        for sig in signals:
            sig['symbol'] = symbol
            all_signals.append(sig)

    # Log signals
    with open(LOG_PATH, 'a') as f:
        f.write(f'\n[{now}] Scanned {len(TARGETS)} coins\n')
        if all_signals:
            for sig in sorted(all_signals, key=lambda x: -x['strength']):
                sym = sig['symbol'].split('/')[0]
                f.write(f'  SIGNAL: {sym} {sig["type"]} imb={sig["imbalance"]:+.3f} '
                        f'mom={sig["momentum"]:+.3f} price={sig["price"]:.6f}\n')
        else:
            f.write('  No signals\n')

    # P&L tracking (simple)
    # ... (future: track open positions and P&L)

    return all_signals


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--loop', action='store_true')
    parser.add_argument('--interval', type=int, default=60)
    args = parser.parse_args()

    if args.loop:
        import time
        print(f'Monitoring {len(TARGETS)} coins, interval={args.interval}s')
        while True:
            try:
                signals = run_scan()
                if signals:
                    for sig in signals:
                        sym = sig['symbol'].split('/')[0]
                        print(f'  {sym}: {sig["type"]} imb={sig["imbalance"]:+.3f}')
            except Exception as e:
                print(f'Error: {e}')
            time.sleep(args.interval)
    else:
        signals = run_scan()
        print(f'Scanned {len(TARGETS)} coins, {len(signals)} signals found')
        for sig in signals:
            sym = sig['symbol'].split('/')[0]
            print(f'  {sym}: {sig["type"]} imb={sig["imbalance"]:+.3f} mom={sig["momentum"]:+.3f}')


if __name__ == '__main__':
    main()
