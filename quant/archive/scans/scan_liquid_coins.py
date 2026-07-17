"""
Scan liquid altcoins for pump potential.
Focus on high-volume, established coins that can absorb larger capital.
"""
import sqlite3, pandas as pd, numpy as np

DB = '/opt/xnlh/data/full_market.db'

targets = [
    'BTC-USDT-USDT', 'ETH-USDT-USDT', 'SOL-USDT-USDT', 'DOGE-USDT-USDT',
    'XRP-USDT-USDT', 'ADA-USDT-USDT', 'AVAX-USDT-USDT', 'LINK-USDT-USDT',
    'DOT-USDT-USDT', 'NEAR-USDT-USDT', 'UNI-USDT-USDT', 'APT-USDT-USDT',
    'OP-USDT-USDT', 'ARB-USDT-USDT', 'SUI-USDT-USDT', 'PEPE-USDT-USDT',
    'SHIB-USDT-USDT', 'WIF-USDT-USDT', 'AAVE-USDT-USDT', 'ATOM-USDT-USDT',
    'LTC-USDT-USDT', 'FIL-USDT-USDT', 'TRX-USDT-USDT', 'ETC-USDT-USDT',
    'BCH-USDT-USDT', 'ALGO-USDT-USDT', 'MANA-USDT-USDT', 'SAND-USDT-USDT',
    'GALA-USDT-USDT', 'AXS-USDT-USDT',
]

conn = sqlite3.connect(DB)
df = pd.read_sql("SELECT inst_id, ts, close, vol FROM klines WHERE bar='1H' AND ts > '2026-06-01'", conn)
conn.close()
df['ts'] = pd.to_datetime(df['ts'])

rows = []
for inst in targets:
    g = df[df['inst_id'] == inst]
    if len(g) < 200:
        continue
    ret = g['close'].pct_change().dropna()
    avg_vol = g['vol'].mean()
    vol_pct = ret.std() * 100
    max_move = ret.abs().max() * 100
    big = (ret.abs() > 0.03).sum()
    huge = (ret.abs() > 0.05).sum()
    price = g['close'].iloc[-1]
    rows.append((inst, len(g), avg_vol, price, vol_pct, max_move, big, huge))

rows.sort(key=lambda x: -x[2])  # Sort by avg volume

print('=' * 65)
print('  流动性山寨币筛选 (近30天, 按成交量排序)')
print('=' * 65)
print()
print('{:<18} {:>5} {:>12} {:>10} {:>6} {:>7} {:>5} {:>5}'.format(
    'Coin', 'Bars', 'AvgVol', 'Price', 'Vol%', 'Max%', '3%+', '5%+'))
print('-' * 70)
for r in rows:
    inst = r[0].replace('-USDT-SWAP', '')
    print('{:<18} {:>5} {:>12.0f} {:>10.4f} {:>5.1f}% {:>6.1f}% {:>5} {:>5}'.format(
        inst, r[1], r[2], r[3], r[4], r[5], r[6], r[7]))
