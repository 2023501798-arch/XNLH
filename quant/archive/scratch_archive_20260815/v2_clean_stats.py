import sqlite3
conn = sqlite3.connect(r'd:\XNLH\data\trading_log.db')
rows = conn.execute("""
    SELECT symbol, action, COUNT(*) FROM llm_decisions
    WHERE symbol IN ('HYPE','ZEC','ETH')
    GROUP BY symbol, action ORDER BY symbol
""").fetchall()
print('V2-only (HYPE/ZEC/ETH) breakdown:')
tot = {}
for sym, act, n in rows:
    print(f'  {sym:5s} {act:14s} {n}')
    tot[act] = tot.get(act, 0) + n
print('  --')
for k, v in sorted(tot.items()):
    print(f'  TOTAL {k:14s} {v}')
print(f'  GRAND TOTAL: {sum(tot.values())}')

other = conn.execute("""
    SELECT symbol, COUNT(*) FROM llm_decisions
    WHERE symbol NOT IN ('HYPE','ZEC','ETH') GROUP BY symbol
""").fetchall()
print('\nnon-V2 records in this DB (V1 leftovers):', other)
conn.close()
