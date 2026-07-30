import sqlite3, os
import pandas as pd
import numpy as np

os_db_path = 'd:/XNLH/data/alpha_os.db'
if not os.path.exists(os_db_path):
    os_db_path = '/opt/xnlh/data/alpha_os.db'

conn = sqlite3.connect(os_db_path)

price = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts", conn)
oi = pd.read_sql("SELECT ts, oi_value FROM open_interest WHERE symbol='BTC' ORDER BY ts", conn)
conn.close()

price['ts'] = pd.to_datetime(price['ts'], format='mixed')
oi['ts'] = pd.to_datetime(oi['ts'], format='mixed')
merged = price.set_index('ts').join(oi.set_index('ts'), how='inner').dropna()

df_july = merged[(merged.index >= '2026-07-01') & (merged.index <= '2026-07-29')]

p1 = df_july[(df_july.index >= '2026-07-01') & (df_july.index < '2026-07-16')]
p2 = df_july[(df_july.index >= '2026-07-16') & (df_july.index < '2026-07-23')]
p3 = df_july[(df_july.index >= '2026-07-23') & (df_july.index <= '2026-07-29')]

def calc_stats(df, name):
    ret = (df['close'].iloc[-1] - df['close'].iloc[0]) / df['close'].iloc[0] * 100
    atr = (df['high'] - df['low']).mean()
    vol = df['volume'].mean()
    oi_chg_std = df['oi_value'].pct_change().std() * 100
    print(f"=== {name} ===")
    print(f"  - 时间范围        : {str(df.index[0])[:10]} ~ {str(df.index[-1])[:10]}")
    print(f"  - 阶段净收益率    : {ret:+.2f}%")
    print(f"  - 平均单小时振幅 (ATR): {atr:.2f} USDT")
    print(f"  - 平均每小时成交量: {vol:.2f}")
    print(f"  - OI 持仓量变动标准差: {oi_chg_std:.2f}%")

print("==========================================================================")
print("           【BTC 2026年7月份分阶段市场 Regime 硬核数据分析】")
print("==========================================================================")
calc_stats(p1, "1. 7月上旬 (07-01 ~ 07-15 蓄势震荡期)")
calc_stats(p2, "2. 7月中旬 (07-16 ~ 07-22 主升浪突破期)")
calc_stats(p3, "3. 7月下旬 (07-23 ~ 07-29 无量阴跌洗盘期)")
