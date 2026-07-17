"""
Scan all coins for pump potential.
Rank by volatility and big-move frequency.
"""
import sqlite3, pandas as pd, numpy as np

DB = '/opt/xnlh/data/full_market.db'

conn = sqlite3.connect(DB)
df = pd.read_sql("SELECT inst_id, ts, close, vol FROM klines WHERE bar='1H' AND ts > '2026-06-01' ORDER BY inst_id, ts", conn)
conn.close()
df['ts'] = pd.to_datetime(df['ts'])

stats = []
for inst, g in df.groupby('inst_id'):
    if len(g) < 500:
        continue
    ret = g['close'].pct_change().dropna()
    vol_avg = g['vol'].mean()
    vol_std = ret.std()
    max_move = ret.abs().max()
    avg_move = ret.abs().mean()
    big_moves = (ret.abs() > 0.03).sum()
    huge_moves = (ret.abs() > 0.05).sum()
    stats.append({
        'inst': inst, 'bars': len(g), 'avg_vol': vol_avg,
        'volatility': vol_std * 100, 'max_move': max_move * 100,
        'avg_move': avg_move * 100, 'big_moves': big_moves,
        'huge_moves': huge_moves, 'price': g['close'].iloc[-1],
    })

stats_df = pd.DataFrame(stats).sort_values('big_moves', ascending=False)

print('=' * 70)
print('  全市场山寨币筛选 (近30天, 按大波动次数排序)')
print('=' * 70)
print()
print('{:<18} {:>6} {:>10} {:>6} {:>7} {:>6} {:>5} {:>5}'.format(
    'Coin', 'Bars', 'Price', 'Vol%', 'Max%', 'Avg%', '3%+', '5%+'))
print('-' * 65)
for _, r in stats_df.head(50).iterrows():
    inst = r['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
    print('{:<18} {:>6} {:>10.4f} {:>5.1f}% {:>6.1f}% {:>5.2f}% {:>5} {:>5}'.format(
        inst, r['bars'], r['price'], r['volatility'], r['max_move'],
        r['avg_move'], int(r['big_moves']), int(r['huge_moves'])))
