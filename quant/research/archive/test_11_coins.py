"""
Test imb>0.5 signal on all 11 orderbook coins.
Short hold (1h), tight TP/SL.
"""
import sqlite3, pandas as pd, numpy as np

DB = '/opt/xnlh/data/orderbook.db'
conn = sqlite3.connect(DB)

symbols = [
    'BTC/USDT:USDT', 'ETH/USDT:USDT', 'SOL/USDT:USDT',
    'SNDK/USDT:USDT', 'MU/USDT:USDT', 'HYPE/USDT:USDT',
    'SPCX/USDT:USDT', 'SKHYNIX/USDT:USDT', 'XAU/USDT:USDT',
    'ZEC/USDT:USDT', 'SOXL/USDT:USDT',
]

print('=' * 70)
print('  11币 imb>0.5  TP2% SL1% 1h hold')
print('=' * 70)

results = []
for sym in symbols:
    df = pd.read_sql(f"SELECT timestamp, last_price, imbalance FROM snapshots WHERE symbol='{sym}' ORDER BY timestamp", conn)
    df['timestamp'] = pd.to_datetime(df['timestamp'], format='ISO8601')
    df['gap'] = df['timestamp'].diff().dt.total_seconds()
    dense = df[df['gap'] < 30].copy().reset_index(drop=True)

    if len(dense) < 30:
        continue

    prices = dense['last_price'].values
    imb = dense['imbalance'].values
    cap = 1.0
    pos = None
    trades = []
    fee = 0.0007
    pos_size = 0.2

    for i in range(1, len(dense)):
        price = prices[i]
        t = dense['timestamp'].iloc[i]
        if pos:
            ret = price / pos['e'] - 1
            elapsed = (t - pos['t']).total_seconds() / 3600
            ex = None
            if ret >= 0.02:
                ex = 'tp'
            elif ret <= -0.01:
                ex = 'sl'
            elif elapsed >= 1:
                ex = 'time'
            if ex:
                pnl = ret * pos_size - fee * pos_size
                cap *= (1 + pnl)
                trades.append(ret)
                pos = None
        if pos is None and imb[i-1] > 0.5:
            pos = {'e': price, 't': t}

    short = sym.split('/')[0]
    if trades:
        wins = sum(1 for r in trades if r > 0)
        wr = wins / len(trades) * 100
        avg = np.mean(trades) * 100
        ret_pct = (cap - 1) * 100
        results.append((short, len(dense), len(trades), wr, avg, ret_pct))

conn.close()

print()
print(f'  {"Coin":<8} {"Bars":>5} {"Trades":>7} {"WR%":>6} {"Avg":>8} {"Return":>8}')
print(f'  {"-"*45}')
for r in sorted(results, key=lambda x: -x[5]):
    mark = ' ***' if r[5] > 0 else ''
    print(f'  {r[0]:<8} {r[1]:>5} {r[2]:>7} {r[3]:>5.1f}% {r[4]:>+7.3f}% {r[5]:>+7.1f}%{mark}')

total_ret = 1.0
for r in results:
    total_ret *= (1 + r[5] / 100)
print(f'\n  Combined: {(total_ret-1)*100:+.1f}%')

positive = sum(1 for r in results if r[5] > 0)
print(f'  Positive: {positive}/{len(results)} coins')
print('=' * 70)
