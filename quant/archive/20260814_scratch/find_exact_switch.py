import sys, sqlite3, pandas as pd
sys.stdout.reconfigure(encoding='utf-8')
LOCAL_DB = 'd:/XNLH/data/alpha_os.db'
FRESH_DB = 'd:/XNLH/quant/scratch/_fresh_data2.db'
conn_l = sqlite3.connect(LOCAL_DB)
conn_f = sqlite3.connect(FRESH_DB)

df_l = pd.read_sql("SELECT ts, open, close FROM ohlcv_1h WHERE symbol='ETH' AND ts >= '2025-05-31T12:00:00' AND ts <= '2025-06-02T00:00:00' ORDER BY ts ASC", conn_l)
df_f = pd.read_sql("SELECT ts, open, close FROM ohlcv_1h WHERE symbol='ETH' AND ts >= '2025-05-31T00:00:00' AND ts <= '2025-06-03T00:00:00' ORDER BY ts ASC", conn_f)

print("=== Exact Hour when the shift happened in alpha_os.db (ETH) ===")
for _, r_l in df_l.iterrows():
    ts_l = r_l['ts']
    match_0 = df_f[df_f['ts'] == ts_l]
    ts_minus_8 = (pd.to_datetime(ts_l) - pd.Timedelta(hours=8)).strftime('%Y-%m-%dT%H:%M:%S')
    match_minus_8 = df_f[df_f['ts'] == ts_minus_8]
    
    diff_0 = abs(match_0.iloc[0]['close'] - r_l['close']) if not match_0.empty else 9999
    diff_8 = abs(match_minus_8.iloc[0]['close'] - r_l['close']) if not match_minus_8.empty else 9999
    
    status = "✅ 0h UTC (正常)" if diff_0 < 1.0 else ("🚨 -8h (已跳变为北京时间!)" if diff_8 < 1.0 else "❓ 不明")
    print(f"  {ts_l} | local_close={r_l['close']:>8.2f} | diff(0h)={diff_0:>7.2f} | diff(-8h)={diff_8:>7.2f} | {status}")

conn_l.close()
conn_f.close()
