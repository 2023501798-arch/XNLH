import json, sys
from collections import Counter
sys.stdout.reconfigure(encoding='utf-8')
PATH = r'd:/XNLH/data/phase1c_oot_results.jsonl'
recs = [json.loads(l) for l in open(PATH, encoding='utf-8') if l.strip()]

for sym in ('SNDK', 'MU'):
    rs = [r for r in recs if r['symbol'] == sym]
    print(f"--- {sym} OOT (n={len(rs)}) ---")
    for s in ('TREND_UP', 'TREND_DOWN', 'RANGE_CHOP'):
        ss = [r for r in rs if r['stratum'] == s and r.get('correct_24h') is not None]
        if ss:
            acc = sum(r['correct_24h'] for r in ss) / len(ss)
            dirs = Counter(r['direction'] for r in ss)
            print(f"  {s:11s}: {acc:.1%} ({sum(r['correct_24h'] for r in ss)}/{len(ss)}) dirs={dict(dirs)}")
    alldirs = Counter(r['direction'] for r in rs)
    print(f"  all dirs: {dict(alldirs)}")
