import sys, sqlite3
sys.path.insert(0, r'd:\XNLH\quant')
sys.path.insert(0, r'd:\XNLH\quant\research')
from eval_clean_benchmark import collect_clean_stratified_points

conn = sqlite3.connect(r'd:\XNLH\data\alpha_os.db')
pts = collect_clean_stratified_points(conn, target_per_bucket=28)
conn.close()

conn2 = sqlite3.connect(r'd:\XNLH\data\trading_log.db')
recs = conn2.execute("""
    SELECT id, symbol, action, confidence FROM llm_decisions
    WHERE symbol IN ('HYPE','ZEC','ETH') ORDER BY id ASC
""").fetchall()
conn2.close()

last84 = recs[-84:]
print(f'last-84 window: id {last84[0][0]} ~ {last84[-1][0]}')

# alignment check: symbol sequence must match
mismatch = sum(1 for rec, p in zip(last84, pts) if rec[1] != p['symbol'])
print(f'symbol alignment mismatches: {mismatch}/84')

if mismatch <= 2:
    n_hold = n_flat = n_parse = 0
    dir_calls = []
    for rec, p in zip(last84, pts):
        rid, sym, act, conf = rec
        if act in ('LONG', 'SHORT'):
            ret24 = p['ret_24h_pct']
            correct = (ret24 > 0) if act == 'LONG' else (ret24 < 0)
            dir_calls.append((rid, sym, act, conf, ret24, correct, p['stratum']))
        elif act == 'HOLD':
            n_hold += 1
        elif act == 'FLAT':
            n_flat += 1
        elif act == 'PARSE_FAILED':
            n_parse += 1

    print(f'\nEVAL-ROUND RECOUNT: HOLD={n_hold} FLAT={n_flat} PARSE_FAILED={n_parse} DIR={len(dir_calls)}')
    hold_rate_incl = (n_hold + n_parse) / 84 * 100
    print(f'HOLD rate incl parse-fallbacks: {hold_rate_incl:.1f}%  (pure HOLD only: {n_hold/84*100:.1f}%)')
    print(f'\ndirectional calls ({len(dir_calls)}):')
    wins = 0
    for rid, sym, act, conf, ret24, correct, stratum in dir_calls:
        wins += correct
        print(f'  id={rid} {sym:5s} {act:5s} conf={conf:.2f} [{stratum:10s}] ret24h={ret24:+7.2f}% -> {"WIN" if correct else "LOSS"}')
    print(f'\nindependent accuracy: {wins}/{len(dir_calls)} = {wins/len(dir_calls)*100 if dir_calls else 0:.1f}%')
