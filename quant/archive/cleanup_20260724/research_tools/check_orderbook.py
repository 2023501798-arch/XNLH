"""检查orderbook数据结构"""
import sqlite3

con = sqlite3.connect('D:/XNLH/data/orderbook_local.db')

# 查看snapshots表结构
cols = con.execute("PRAGMA table_info(snapshots)").fetchall()
print('snapshots columns:')
for c in cols:
    print(f'  {c[1]}: {c[2]}')

# 查看样本数据
print('\nSample data:')
sample = con.execute("SELECT * FROM snapshots LIMIT 3").fetchall()
for row in sample:
    print(f'  {row[:5]}...')

# 查看BTC数据量
print('\n--- BTC data ---')
btc_count = con.execute("SELECT COUNT(*) FROM snapshots WHERE symbol='BTC/USDT:USDT'").fetchone()[0]
print(f'BTC snapshots: {btc_count}')

# 查看时间范围
btc_time = con.execute("SELECT MIN(ts), MAX(ts) FROM snapshots WHERE symbol='BTC/USDT:USDT'").fetchone()
print(f'Time range: {btc_time[0]} to {btc_time[1]}')

# 查看样本数据详情
print('\nSample BTC snapshot:')
btc_sample = con.execute("SELECT * FROM snapshots WHERE symbol='BTC/USDT:USDT' LIMIT 1").fetchone()
print(f'  ts: {btc_sample[0]}')
print(f'  symbol: {btc_sample[1]}')
print(f'  bids: {str(btc_sample[2])[:100]}...')
print(f'  asks: {str(btc_sample[3])[:100]}...')

con.close()
