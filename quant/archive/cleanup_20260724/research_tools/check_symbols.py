"""检查表中的symbol值"""
import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

# 检查ohlcv_1h表的symbol值
symbols = conn.execute("SELECT DISTINCT symbol FROM ohlcv_1h LIMIT 10").fetchall()
print('ohlcv_1h symbols:', [s[0] for s in symbols])

# 检查open_interest表的symbol值
oi_symbols = conn.execute("SELECT DISTINCT symbol FROM open_interest LIMIT 10").fetchall()
print('open_interest symbols:', [s[0] for s in oi_symbols])

conn.close()
