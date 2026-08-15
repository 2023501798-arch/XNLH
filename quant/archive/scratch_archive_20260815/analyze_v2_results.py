import sqlite3, pandas as pd
from scipy import stats

conn = sqlite3.connect('d:/XNLH/data/trading_log.db')
df = pd.read_sql("SELECT * FROM llm_decisions ORDER BY id DESC LIMIT 84", conn).iloc[::-1].reset_index(drop=True)
conn.close()

print("=" * 80)
print(f"  【V2 盲测原始 84 样本全量结果总览】 (总记录: {len(df)})")
print("=" * 80)
print(df['symbol'].value_counts())
print("\nAction 分布:")
print(df['action'].value_counts())
print("\nParse Failed 数量:", (df['action'] == 'PARSE_FAILED').sum())
print("\n置信度描述统计:")
print(df['confidence'].describe())

# Check for ETH samples in contaminated window
eth_in_polluted = df[(df['symbol'] == 'ETH') & (df['ts'] >= '2026-07-12T05:00:00') & (df['ts'] < '2026-08-03T00:00:00')]
print(f"\nETH 落在污染窗口样本数: {len(eth_in_polluted)}")
