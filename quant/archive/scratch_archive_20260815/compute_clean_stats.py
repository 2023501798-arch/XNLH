import sqlite3, pandas as pd
from scipy import stats

conn_log = sqlite3.connect('d:/XNLH/data/trading_log.db')
df_dec = pd.read_sql("""
    SELECT id, ts, symbol, action, confidence, market_regime, reasoning, latency_s, created_at
    FROM llm_decisions 
    ORDER BY id DESC LIMIT 84
""", conn_log).iloc[::-1].reset_index(drop=True)
conn_log.close()

print("=" * 100)
print(f"  【Phase 0: 官方纯净集 (N = {len(df_dec)}) 终局统计与裁决】")
print("=" * 100)
print("标的分布:\n", df_dec['symbol'].value_counts())
print("\nAction 分布:\n", df_dec['action'].value_counts())
print("\nParse Failed 数量:", (df_dec['action'] == 'PARSE_FAILED').sum())

dir_signals = df_dec[df_dec['action'].isin(['LONG', 'SHORT'])]
n_dir = len(dir_signals)
n_total = len(df_dec)
hold_rate = ((df_dec['action'] == 'HOLD').sum() / n_total) * 100

print(f"\n有效方向信号 (LONG/SHORT): {n_dir} 笔")
print(f"观望率 (HOLD Rate): {hold_rate:.1f}%")
print(f"平均置信度: {df_dec['confidence'].mean():.2f}")
print(f"平均推理耗时: {df_dec['latency_s'].mean():.2f}s")
