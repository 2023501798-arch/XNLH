"""
Test reverse signals:
- SHORT when imbalance > 0.5 (buy pressure exhausted → price drops)
- LONG when imbalance < -0.5 (sell pressure exhausted → price rises)
"""
import sqlite3, pandas as pd, numpy as np

DB = '/opt/xnlh/data/orderbook.db'
conn = sqlite3.connect(DB)

symbols = ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'SNDK/USDT:USDT',
           'MU/USDT:USDT', 'HYPE/USDT:USDT', 'SKHYNIX/USDT:USDT',
           'XAU/USDT:USDT', 'ZEC/USDT:USDT', 'SOXL/USDT:USDT']

configs = [
    # LONG signals (buy when sell pressure exhausted)
    {'sig': 'imb<-0.5', 'dir': 'long', 'tp': 0.01, 'sl': 0.01, 'hold': 1, 'label': 'LONG imb<-0.5 TP1% 1h'},
    {'sig': 'imb<-0.3', 'dir': 'long', 'tp': 0.01, 'sl': 0.01, 'hold': 1, 'label': 'LONG imb<-0.3 TP1% 1h'},
    {'sig': 'imb<-0.5', 'dir': 'long', 'tp': 0.02, 'sl': 0.01, 'hold': 4, 'label': 'LONG imb<-0.5 TP2% 4h'},
    # SHORT signals (sell when buy pressure exhausted)
    {'sig': 'imb>0.5', 'dir': 'short', 'tp': 0.01, 'sl': 0.01, 'hold': 1, 'label': 'SHORT imb>0.5 TP1% 1h'},
    {'sig': 'imb>0.3', 'dir': 'short', 'tp': 0.01, 'sl': 0.01, 'hold': 1, 'label': 'SHORT imb>0.3 TP1% 1h'},
    {'sig': 'imb>0.5', 'dir': 'short', 'tp': 0.02, 'sl': 0.01, 'hold': 4, 'label': 'SHORT imb>0.5 TP2% 4h'},
    # Combined
    {'sig': 'imb<-0.5', 'dir': 'long', 'tp': 0.005, 'sl': 0.005, 'hold': 0.5, 'label': 'LONG imb<-0.5 TP0.5% 30m'},
    {'sig': 'imb>0.5', 'dir': 'short', 'tp': 0.005, 'sl': 0.005, 'hold': 0.5, 'label': 'SHORT imb>0.5 TP0.5% 30m'},
]

print('=' * 70)
print('  反向信号测试 (9币)')
print('=' * 70)

for cfg in configs:
    all_trades = []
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
                ret = price / pos['e'] - 1
                if pos['dir'] == 'short':
                    ret = -ret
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
            if pos is None:
                enter = False
                if cfg['sig'].startswith('imb<'):
                    thresh = float(cfg['sig'].replace('imb<', ''))
                    if imb[i-1] < thresh:
                        enter = True
                elif cfg['sig'].startswith('imb>'):
                    thresh = float(cfg['sig'].replace('imb>', ''))
                    if imb[i-1] > thresh:
                        enter = True
                if enter:
                    pos = {'e': price, 't': t, 'dir': cfg['dir']}

    if all_trades:
        wins = sum(1 for t in all_trades if t['pnl'] > 0)
        wr = wins / len(all_trades) * 100
        avg = np.mean([t['ret'] for t in all_trades]) * 100
        cap = 1.0
        for t in all_trades:
            cap *= (1 + t['pnl'])
        ret_pct = (cap - 1) * 100
        print(f'  {cfg["label"]:<30} {len(all_trades):>4} trades  WR={wr:.0f}%  avg={avg:+.3f}%  ret={ret_pct:+.1f}%')
    else:
        print(f'  {cfg["label"]:<30} 0 trades')

conn.close()
print('=' * 70)
