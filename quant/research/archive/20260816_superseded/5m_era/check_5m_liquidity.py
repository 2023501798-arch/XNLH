"""
5m 数据质检 — 美股高波动股票池流动性画像
目的: 确定每个标的的干净起始日 (排除新上市低流动性段), 验证美股时段 bar 完整性
"""
import sqlite3
import pandas as pd
import numpy as np

DB = r'd:\XNLH\data\semiconductor_5m_data.db'
SYMBOLS = ['SNDK', 'MU', 'NVDA', 'SOXL', 'SPCX']

conn = sqlite3.connect(DB)

for sym in SYMBOLS:
    df = pd.read_sql(
        "SELECT ts, open, high, low, close, volume FROM ohlcv_5m WHERE symbol=? ORDER BY ts",
        conn, params=(sym,))
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.drop_duplicates(subset='ts', keep='last').reset_index(drop=True)
    df['month'] = df['ts'].dt.strftime('%Y-%m')
    df['hour'] = df['ts'].dt.hour
    df['dow'] = df['ts'].dt.dayofweek
    df['dollar_vol'] = df['volume'] * df['close']
    df['ret_abs'] = df['close'].pct_change().abs()

    us = df[(df['hour'] >= 13) | (df['hour'] < 21)]
    us_reg = df[(df['hour'] >= 14) & (df['hour'] < 20)]  # 13:30 开盘, 从 14 点起算完整小时

    print('=' * 80)
    print(f'{sym}  bars={len(df)}  span={df.ts.min()} .. {df.ts.max()}')
    g = df.groupby('month').agg(
        med_vol=('volume', 'median'),
        med_dvol=('dollar_vol', 'median'),
        med_ret5m=('ret_abs', lambda s: s.median() * 100),
        bars=('ts', 'count'))
    g['med_vol'] = g['med_vol'].round(0)
    g['med_dvol'] = (g['med_dvol'] / 1000).round(0)
    g['med_ret5m'] = g['med_ret5m'].round(3)
    print(g.to_string())

    # 美股时段 vs 夜间: 波动与量对比 (只看工作日)
    wd = df[df['dow'] < 5].copy()
    wd['session'] = np.where((wd['hour'] >= 13) & (wd['hour'] < 21), 'US', 'OFF')
    sess = wd.groupby('session').agg(
        med_dvol=('dollar_vol', 'median'),
        med_ret=('ret_abs', lambda s: s.median() * 100),
        n=('ts', 'count'))
    print(sess.round(3).to_string())

    # 每个 UTC 小时的中位成交额 (看活跃时段分布)
    hr = wd.groupby('hour')['dollar_vol'].median() / 1000
    print('hourly med dollar-vol (K):', {int(k): round(v, 1) for k, v in hr.items()})

conn.close()
