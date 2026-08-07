"""
Detailed analysis of SHORT imb>0.5 TP2% 4h
"""
import sqlite3, pandas as pd, numpy as np

DB = '/opt/xnlh/data/orderbook.db'
conn = sqlite3.connect(DB)

symbols = ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'SNDK/USDT:USDT',
           'MU/USDT:USDT', 'HYPE/USDT:USDT', 'SKHYNIX/USDT:USDT',
           'XAU/USDT:USDT', 'ZEC/USDT:USDT', 'SOXL/USDT:USDT']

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
            ret = -(price / pos['e'] - 1)  # SHORT
            elapsed = (t - pos['t']).total_seconds() / 3600
            ex = None
            if ret >= 0.02:
                ex = 'tp'
            elif ret <= -0.01:
                ex = 'sl'
            elif elapsed >= 4:
                ex = 'time'
            if ex:
                pnl = ret * pos_size - fee * pos_size
                all_trades.append({
                    'sym': sym.split('/')[0],
                    'ret': ret,
                    'reason': ex,
                    'pnl': pnl,
                    'entry_t': str(pos['t'])[:19],
                    'exit_t': str(t)[:19],
                    'entry_p': pos['e'],
                    'exit_p': price,
                    'hrs': elapsed,
                    'imb': pos.get('imb', 0),
                })
                pos = None
        if pos is None and imb[i-1] > 0.5:
            pos = {'e': price, 't': t, 'imb': imb[i-1]}

conn.close()

print('=' * 70)
print('  SHORT imb>0.5 TP2% SL1% 4h — 详细分析')
print('=' * 70)
print(f'  总交易: {len(all_trades)}')

# Exit reasons
print(f'\n  退出原因:')
reasons = {}
for t in all_trades:
    r = t['reason']
    if r not in reasons: reasons[r] = []
    reasons[r].append(t)
for r, trades in sorted(reasons.items()):
    wins = sum(1 for t in trades if t['pnl'] > 0)
    avg = np.mean([t['ret'] for t in trades]) * 100
    print(f'    {r:<12} {len(trades):>3} trades  WR={wins/len(trades)*100:.0f}%  avg={avg:+.2f}%')

# Per-coin
print(f'\n  分币种:')
coins = {}
for t in all_trades:
    c = t['sym']
    if c not in coins: coins[c] = []
    coins[c].append(t)
for c, trades in sorted(coins.items(), key=lambda x: -sum(t['ret'] for t in x[1])):
    wins = sum(1 for t in trades if t['pnl'] > 0)
    avg = np.mean([t['ret'] for t in trades]) * 100
    total = sum(t['ret'] for t in trades) * 100
    print(f'    {c:<8} {len(trades):>3} trades  WR={wins/len(trades)*100:.0f}%  avg={avg:+.2f}%  total={total:+.1f}%')

# All trades detail
print(f'\n  所有交易:')
print(f'  {"Coin":<8} {"Entry":>19} {"Exit":>19} {"EntryP":>10} {"ExitP":>10} {"Ret%":>7} {"Hrs":>5} {"Reason":<10} {"Imb":>5}')
print(f'  {"-"*85}')
for t in sorted(all_trades, key=lambda x: -x['ret']):
    mark = ' ***' if t['ret'] > 0.01 else ''
    print(f'  {t["sym"]:<8} {t["entry_t"]:>19} {t["exit_t"]:>19} {t["entry_p"]:>10.4f} {t["exit_p"]:>10.4f} {t["ret"]*100:>+6.2f}% {t["hrs"]:>4.1f}h {t["reason"]:<10} {t["imb"]:>5.2f}{mark}')

print('=' * 70)
