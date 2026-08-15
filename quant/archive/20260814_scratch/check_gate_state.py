import sqlite3, pandas as pd

conn = sqlite3.connect('d:/XNLH/quant/data/trading_log.db')
print("=== strategy_config ===")
try:
    print(pd.read_sql("SELECT * FROM strategy_config", conn).to_string())
except Exception as e:
    print(e)

print("\n=== regime_gate_state ===")
try:
    print(pd.read_sql("SELECT * FROM regime_gate_state ORDER BY ts DESC LIMIT 20", conn).to_string())
except Exception as e:
    print(e)

print("\n=== signals ===")
try:
    print(pd.read_sql("SELECT * FROM signals WHERE ts >= '2026-08-05' ORDER BY ts ASC", conn).to_string())
except Exception as e:
    print(e)
conn.close()
