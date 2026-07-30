"""检查OI数据中的symbol值"""
import sqlite3

conn = sqlite3.connect('D:/XNLH/data/alpha_os.db')
symbols = conn.execute("SELECT DISTINCT symbol FROM open_interest").fetchall()
print('OI symbols:', [s[0] for s in symbols])
conn.close()
