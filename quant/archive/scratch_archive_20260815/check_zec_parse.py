import sqlite3, pandas as pd

conn = sqlite3.connect('d:/XNLH/data/trading_log.db')
row = conn.execute("SELECT symbol, raw_response, reasoning FROM llm_decisions WHERE symbol='ZEC' AND action='PARSE_FAILED' ORDER BY id DESC LIMIT 1").fetchone()
if row:
    print("SYMBOL:", row[0])
    print("REASON:", row[2])
    print("RAW RESPONSE:\n", repr(row[1]))
conn.close()
