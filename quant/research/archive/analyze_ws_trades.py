"""研究 WebSocket trades 数据 — 成交流向分析"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np

WS_DB = '/opt/xnlh/data/ws_realtime.db'
OB_DB = '/opt/xnlh/data/orderbook.db'
TARGETS = ['SNDK-USDT-SWAP', 'MU-USDT-SWAP', 'SKHYNIX-USDT-SWAP']
OB_MAP = {
    'SNDK-USDT-SWAP': 'SNDK/USDT:USDT',
    'MU-USDT-SWAP': 'MU/USDT:USDT',
    'SKHYNIX-USDT-SWAP': 'SKHYNIX/USDT:USDT',
}

# 1. 加载 trades
conn = sqlite3.connect(WS_DB)
trades = pd.read_sql('''
    SELECT ts, symbol, price, size, side FROM trades
    WHERE symbol IN (?,?,?) AND ts != ''
    ORDER BY symbol, ts
''', conn, params=TARGETS)
conn.close()

trades['ts'] = pd.to_datetime(trades['ts'])
trades['size_usd'] = trades['price'] * trades['size']
trades['buy_usd'] = np.where(trades['side'] == 'buy', trades['size_usd'], 0)
trades['sell_usd'] = np.where(trades['side'] == 'sell', trades['size_usd'], 0)

print('=== Trades Summary ===')
for sym in TARGETS:
    s = trades[trades['symbol'] == sym]
    buy = s['buy_usd'].sum()
    sell = s['sell_usd'].sum()
    ratio = buy / sell if sell > 0 else float('inf')
    print(f'  {sym:<20} {len(s):>8} trades  buy=${buy:>12,.0f}  sell=${sell:>12,.0f}  ratio={ratio:.3f}')

# 2. 计算 Flow Imbalance
print('\n=== Flow Imbalance (10s bars) ===')
for sym in TARGETS:
    coin = trades[trades['symbol'] == sym].set_index('ts')
    agg = coin.resample('10s').agg(
        buy_vol=('buy_usd', 'sum'),
        sell_vol=('sell_usd', 'sum'),
        last_price=('price', 'last'),
    ).dropna()

    agg['total'] = agg['buy_vol'] + agg['sell_vol']
    agg['flow_imb'] = np.where(agg['total'] > 0,
        (agg['buy_vol'] - agg['sell_vol']) / agg['total'], 0)
    agg['fwd_ret_30s'] = agg['last_price'].pct_change(3).shift(-3)
    agg['fwd_ret_1m'] = agg['last_price'].pct_change(6).shift(-6)
    agg['fwd_ret_5m'] = agg['last_price'].pct_change(30).shift(-30)

    # IC
    for col in ['fwd_ret_30s', 'fwd_ret_1m', 'fwd_ret_5m']:
        valid = agg[['flow_imb', col]].dropna()
        if len(valid) > 50:
            ic = np.corrcoef(valid['flow_imb'].values, valid[col].values)[0,1]
            print(f'  {sym} flow_imb vs {col}: IC={ic:.4f} (n={len(valid)})')

# 3. Flow Imb 分组收益
print('\n=== Flow Imb Groups vs Forward Return (SNDK) ===')
sndk = trades[trades['symbol'] == 'SNDK-USDT-SWAP'].set_index('ts')
agg = sndk.resample('10s').agg(
    buy_vol=('buy_usd', 'sum'),
    sell_vol=('sell_usd', 'sum'),
    last_price=('price', 'last'),
).dropna()
agg['total'] = agg['buy_vol'] + agg['sell_vol']
agg['flow_imb'] = np.where(agg['total'] > 0,
    (agg['buy_vol'] - agg['sell_vol']) / agg['total'], 0)
agg['fwd_ret_1m'] = agg['last_price'].pct_change(6).shift(-6)

for lo, hi, label in [(-1, -0.6, 'strong_sell'), (-0.6, -0.2, 'sell'), (-0.2, 0.2, 'neutral'), (0.2, 0.6, 'buy'), (0.6, 1, 'strong_buy')]:
    mask = (agg['flow_imb'] > lo) & (agg['flow_imb'] <= hi)
    grp = agg[mask]['fwd_ret_1m'].dropna()
    if len(grp) > 10:
        wr = (grp > 0).sum() / len(grp) * 100
        print(f'  {label:<15} n={len(grp):>5}  avg={grp.mean()*100:>+6.3f}%  win={wr:.0f}%')

# 4. 大单流向
print('\n=== Large Trade Flow (> $5000) ===')
large = trades[trades['size_usd'] > 5000]
for sym in TARGETS:
    s = large[large['symbol'] == sym]
    if len(s) > 0:
        buy_cnt = (s['side'] == 'buy').sum()
        sell_cnt = (s['side'] == 'sell').sum()
        buy_vol = s[s['side'] == 'buy']['size_usd'].sum()
        sell_vol = s[s['side'] == 'sell']['size_usd'].sum()
        print(f'  {sym:<20} buys={buy_cnt:>4} (${buy_vol:>10,.0f})  sells={sell_cnt:>4} (${sell_vol:>10,.0f})')
PYEOF