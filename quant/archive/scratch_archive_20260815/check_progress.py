import sqlite3
conn = sqlite3.connect(r'd:\XNLH\quant\data\trading_log.db')
rows = conn.execute("""
    SELECT action, COUNT(*), ROUND(AVG(confidence),3)
    FROM llm_decisions
    WHERE prompt_hash IS NOT NULL AND created_at >= '2026-08-14T14:50'
    GROUP BY action
""").fetchall()
print('actions since benchmark start:', rows)

total = conn.execute("""
    SELECT COUNT(*) FROM llm_decisions
    WHERE created_at >= '2026-08-14T14:50' AND action IN ('LONG','SHORT','HOLD','FLAT','PARSE_FAILED')
""").fetchone()[0]
print('total benchmark records:', total)

latest = conn.execute("""
    SELECT ts, symbol, action, confidence, substr(reasoning,1,80)
    FROM llm_decisions
    WHERE created_at >= '2026-08-14T14:50'
    ORDER BY id DESC LIMIT 8
""").fetchall()
print('\nlatest 8:')
for r in latest:
    print(f'  {r[0][-14:]} {r[1]:5s} {r[2]:14s} conf={r[3]:.2f} | {r[4]}')
conn.close()
