"""
SHORT imb>0.5 — 分类统计
"""
import sqlite3, pandas as pd, numpy as np

DB = '/opt/xnlh/data/orderbook.db'
conn = sqlite3.connect(DB)

symbols = ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'SOL/USDT:USDT',
           'SNDK/USDT:USDT', 'MU/USDT:USDT', 'HYPE/USDT:USDT',
           'SPCX/USDT:USDT', 'SKHYNIX/USDT:USDT', 'XAU/USDT:USDT',
           'ZEC/USDT:USDT', 'SOXL/USDT:USDT']

categories = {
    'BTC': '主流币', 'ETH': '主流币', 'SOL': '主流币',
    'SNDK': '半导体', 'MU': '半导体', 'SKHYNIX': '半导体', 'SOXL': '半导体ETF',
    'HYPE': '新币', 'SPCX': 'SpaceX',
    'XAU': '商品', 'ZEC': '隐私币',
}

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
    pos = None
    fee = 0.0007
    pos_size = 0.2

    for i in range(1, len(dense)):
        price = prices[i]
        t = dense['timestamp'].iloc[i]
        if pos:
            ret = -(price / pos['e'] - 1)
            elapsed = (t - pos['t']).total_seconds() / 3600
            ex = None
            if ret >= 0.005:
                ex = 'tp'
            elif ret <= -0.01:
                ex = 'sl'
            elif elapsed >= 4:
                ex = 'time'
            if ex:
                pnl = ret * pos_size - fee * pos_size
                results.append({'sym': sym.split('/')[0], 'cat': categories.get(sym.split('/')[0], '?'),
                                'ret': ret, 'reason': ex, 'pnl': pnl})
                pos = None
        if pos is None and imb[i-1] > 0.5:
            pos = {'e': price, 't': t}

    if pos:
        ret = -(prices[-1] / pos['e'] - 1)
        pnl = ret * pos_size - fee * pos_size
        results.append({'sym': sym.split('/')[0], 'cat': categories.get(sym.split('/')[0], '?'),
                        'ret': ret, 'reason': 'end', 'pnl': pnl})

conn.close()

# By category
cats = {}
for r in results:
    c = r['cat']
    if c not in cats:
        cats[c] = []
    cats[c].append(r)

print('SHORT imb>0.5 TP0.5% SL1% 4h — 分类统计')
print('=' * 60)
for cat, trades in sorted(cats.items(), key=lambda x: -np.mean([t['ret'] for t in x[1]])):
    wins = sum(1 for t in trades if t['pnl'] > 0)
    wr = wins / len(trades) * 100
    avg = np.mean([t['ret'] for t in trades]) * 100
    cap = 1.0
    for t in trades:
        cap *= (1 + t['pnl'])
    ret_pct = (cap - 1) * 100
    coins = sorted(set(t['sym'] for t in trades))
    print(f'  {cat:<12} {len(trades):>3} trades  WR={wr:.0f}%  avg={avg:+.3f}%  ret={ret_pct:+.1f}%  coins={",".join(coins)}')

print()
print('分币种:')
coins_data = {}
for r in results:
    s = r['sym']
    if s not in coins_data:
        coins_data[s] = []
    coins_data[s].append(r)

for sym, trades in sorted(coins_data.items(), key=lambda x: -np.mean([t['ret'] for t in x[1]])):
    wins = sum(1 for t in trades if t['pnl'] > 0)
    wr = wins / len(trades) * 100
    avg = np.mean([t['ret'] for t in trades]) * 100
    cat = categories.get(sym, '?')
    print(f'  {sym:<10} {cat:<10} {len(trades):>3} trades  WR={wr:.0f}%  avg={avg:+.3f}%')
