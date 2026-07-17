"""
SHORT imb>0.5 — 低止盈测试
止盈越低，触发率越高，信号越多，复利越快。
"""
import sqlite3, pandas as pd, numpy as np

DB = '/opt/xnlh/data/orderbook.db'
conn = sqlite3.connect(DB)

symbols = ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'SNDK/USDT:USDT',
           'MU/USDT:USDT', 'HYPE/USDT:USDT', 'SKHYNIX/USDT:USDT',
           'XAU/USDT:USDT', 'ZEC/USDT:USDT', 'SOXL/USDT:USDT']

# Pre-load all data
all_data = {}
for sym in symbols:
    df = pd.read_sql(f"SELECT timestamp, last_price, imbalance FROM snapshots WHERE symbol='{sym}' ORDER BY timestamp", conn)
    df['timestamp'] = pd.to_datetime(df['timestamp'], format='ISO8601')
    df['gap'] = df['timestamp'].diff().dt.total_seconds()
    dense = df[df['gap'] < 30].copy().reset_index(drop=True)
    if len(dense) >= 30:
        all_data[sym] = dense
conn.close()

configs = [
    {'tp': 0.003, 'sl': 0.005, 'hold': 2, 'pos': 0.2, 'lev': 2, 'label': 'TP0.3% SL0.5% 2h'},
    {'tp': 0.003, 'sl': 0.005, 'hold': 4, 'pos': 0.2, 'lev': 2, 'label': 'TP0.3% SL0.5% 4h'},
    {'tp': 0.005, 'sl': 0.005, 'hold': 2, 'pos': 0.2, 'lev': 2, 'label': 'TP0.5% SL0.5% 2h'},
    {'tp': 0.005, 'sl': 0.005, 'hold': 4, 'pos': 0.2, 'lev': 2, 'label': 'TP0.5% SL0.5% 4h'},
    {'tp': 0.005, 'sl': 0.01,  'hold': 4, 'pos': 0.2, 'lev': 2, 'label': 'TP0.5% SL1% 4h'},
    {'tp': 0.01,  'sl': 0.01,  'hold': 4, 'pos': 0.2, 'lev': 2, 'label': 'TP1% SL1% 4h'},
    {'tp': 0.003, 'sl': 0.003, 'hold': 1, 'pos': 0.2, 'lev': 2, 'label': 'TP0.3% SL0.3% 1h'},
    {'tp': 0.005, 'sl': 0.003, 'hold': 2, 'pos': 0.2, 'lev': 2, 'label': 'TP0.5% SL0.3% 2h'},
    # Higher position
    {'tp': 0.003, 'sl': 0.005, 'hold': 2, 'pos': 0.5, 'lev': 2, 'label': 'TP0.3% SL0.5% 2h 50%'},
    {'tp': 0.005, 'sl': 0.005, 'hold': 4, 'pos': 0.5, 'lev': 2, 'label': 'TP0.5% SL0.5% 4h 50%'},
]

print('=' * 75)
print('  SHORT imb>0.5 — 低止盈高频率')
print('=' * 75)
print()

for cfg in configs:
    all_trades = []
    for sym, dense in all_data.items():
        prices = dense['last_price'].values
        imb = dense['imbalance'].values
        pos = None
        fee = 0.0007
        pos_size = cfg['pos'] * cfg['lev']

        for i in range(1, len(dense)):
            price = prices[i]
            t = dense['timestamp'].iloc[i]
            if pos:
                ret = -(price / pos['e'] - 1)
                elapsed = (t - pos['t']).total_seconds() / 3600
                ex = None
                if ret >= cfg['tp']:
                    ex = 'tp'
                elif ret <= -cfg['sl']:
                    ex = 'sl'
                elif elapsed >= cfg['hold']:
                    ex = 'time'
                if ex:
                    pnl = ret * pos_size - fee * pos_size
                    all_trades.append({'ret': ret, 'reason': ex, 'pnl': pnl})
                    pos = None
            if pos is None and imb[i-1] > 0.5:
                pos = {'e': price, 't': t}

    if all_trades:
        wins = sum(1 for t in all_trades if t['pnl'] > 0)
        wr = wins / len(all_trades) * 100
        avg = np.mean([t['ret'] for t in all_trades]) * 100
        cap = 1.0
        for t in all_trades:
            cap *= (1 + t['pnl'])
        ret_pct = (cap - 1) * 100

        reasons = {}
        for t in all_trades:
            r = t['reason']
            if r not in reasons: reasons[r] = 0
            reasons[r] += 1
        exit_str = ' '.join([f'{r}:{c}' for r, c in sorted(reasons.items())])

        daily = ret_pct / 30  # ~30 days of data
        print(f'  {cfg["label"]:<28} {len(all_trades):>4} trades  WR={wr:.0f}%  avg={avg:+.3f}%  ret={ret_pct:+.1f}%  daily={daily:+.2f}%  [{exit_str}]')

print()
print('=' * 75)
