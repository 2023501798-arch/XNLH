import sys, sqlite3, pandas as pd
sys.stdout.reconfigure(encoding='utf-8')
LOCAL_DB = 'd:/XNLH/data/alpha_os.db'
FRESH_DB = 'd:/XNLH/quant/scratch/_fresh_data2.db'
conn_l = sqlite3.connect(LOCAL_DB)
conn_f = sqlite3.connect(FRESH_DB)

df_l = pd.read_sql("SELECT ts, open, close FROM ohlcv_1h WHERE symbol='ETH' AND ts >= '2026-05-01' AND ts <= '2026-06-30' ORDER BY ts ASC", conn_l)
df_f = pd.read_sql("SELECT ts, open, close FROM ohlcv_1h WHERE symbol='ETH' AND ts >= '2026-05-01' AND ts <= '2026-07-01' ORDER BY ts ASC", conn_f)

df_l['day'] = df_l['ts'].str.slice(0, 10)
for d, grp in df_l.groupby('day'):
    diff_0_cnt = 0
    diff_8_cnt = 0
    for _, r_l in grp.iterrows():
        ts_l = r_l['ts']
        match_0 = df_f[df_f['ts'] == ts_l]
        ts_minus_8 = (pd.to_datetime(ts_l) - pd.Timedelta(hours=8)).strftime('%Y-%m-%dT%H:%M:%S')
        match_minus_8 = df_f[df_f['ts'] == ts_minus_8]
        if not match_0.empty and abs(match_0.iloc[0]['close'] - r_l['close']) < 1.0: diff_0_cnt += 1
        if not match_minus_8.empty and abs(match_minus_8.iloc[0]['close'] - r_l['close']) < 1.0: diff_8_cnt += 1
    
    status = "🚨 -8h (北京时间)" if diff_8_cnt > 15 else ("✅ 0h (UTC正常)" if diff_0_cnt > 15 else f"❓ 混合 (0h:{diff_0_cnt}, 8h:{diff_8_cnt})")
    print(f"  {d}: {status}")

conn_l.close()
conn_f.close()
