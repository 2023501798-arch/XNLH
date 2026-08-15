import sqlite3
conn = sqlite3.connect(r'd:\XNLH\data\trading_log.db')
rows = conn.execute("""
    SELECT id, symbol, latency_s, length(raw_response), substr(raw_response, 1, 300)
    FROM llm_decisions WHERE action='PARSE_FAILED' ORDER BY id DESC LIMIT 4
""").fetchall()
for r in rows:
    print(f'--- id={r[0]} {r[1]} latency={r[2]}s raw_len={r[3]}')
    print(repr(r[4]))
    print()
conn.close()
