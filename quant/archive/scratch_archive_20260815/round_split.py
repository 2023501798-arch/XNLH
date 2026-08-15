import sqlite3
conn = sqlite3.connect(r'd:\XNLH\data\trading_log.db')
recs = conn.execute("""
    SELECT id, ts, symbol, action, confidence FROM llm_decisions
    WHERE symbol IN ('HYPE','ZEC','ETH') ORDER BY id ASC
""").fetchall()
conn.close()

# detect gaps > 10 min between consecutive calls => new round
rounds = []
cur = [recs[0]]
for prev, r in zip(recs, recs[1:]):
    from datetime import datetime
    t1 = datetime.fromisoformat(prev[1])
    t2 = datetime.fromisoformat(r[1])
    if (t2 - t1).total_seconds() > 600:
        rounds.append(cur)
        cur = [r]
    else:
        cur.append(r)
rounds.append(cur)

print(f'{len(rounds)} rounds detected:')
for i, rd in enumerate(rounds):
    acts = {}
    for r in rd:
        acts[r[3]] = acts.get(r[3], 0) + 1
    print(f'  round {i+1}: n={len(rd):3d} id {rd[0][0]}~{rd[-1][0]} {rd[0][1][11:16]}~{rd[-1][1][11:16]} {acts}')
