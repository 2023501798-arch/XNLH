import sqlite3
conn = sqlite3.connect(r'd:\XNLH\data\trading_log.db')
rows = conn.execute("SELECT id, symbol, length(raw_response), raw_response FROM llm_decisions WHERE action='PARSE_FAILED'").fetchall()
empty, trunc, other = [], [], []
for rid, sym, ln, raw in rows:
    if ln == 0:
        empty.append((rid, sym))
    elif raw and raw.strip().startswith('{'):
        trunc.append((rid, sym, ln))
    else:
        other.append((rid, sym, ln, (raw or '')[:60]))
print(f'EMPTY response: {len(empty)} -> {empty}')
print(f'TRUNCATED json: {len(trunc)} -> {[(a,b,c) for a,b,c in trunc]}')
print(f'OTHER: {len(other)} -> {other}')
conn.close()
