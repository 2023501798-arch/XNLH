import sqlite3
import pandas as pd

conn = sqlite3.connect(r'd:\XNLH\data\semiconductor_data.db')
df = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='SPCX' ORDER BY ts", conn)
conn.close()
df['ts'] = pd.to_datetime(df['ts'])
df['month'] = df['ts'].dt.strftime('%Y-%m')
df['dvol'] = df['volume'] * df['close']
df['ret_abs'] = df['close'].pct_change().abs() * 100

g = df.groupby('month').agg(
    med_dvol_K=('dvol', lambda s: s.median() / 1000),
    med_hour_ret=('ret_abs', 'median'),
    bars=('ts', 'count'))
print(g.round(1).to_string())

# 美股时段 vs 夜间
df['hour'] = df['ts'].dt.hour
df['dow'] = df['ts'].dt.dayofweek
wd = df[df['dow'] < 5]
sess = wd.groupby(wd['hour'].between(13, 20)).agg(
    med_dvol_K=('dvol', lambda s: s.median() / 1000),
    med_ret=('ret_abs', 'median'), n=('ts', 'count'))
print('\n美股时段(13-20 UTC) vs 其他:')
print(sess.round(2).to_string())
print('\nBuy&Hold 全期: {:+.1%}'.format(df['close'].iloc[-1] / df['close'].iloc[0] - 1))
