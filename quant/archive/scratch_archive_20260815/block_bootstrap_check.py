"""Block bootstrap: re-estimate SNDK/MU accuracy treating adjacent sample points
as one correlated event block, not independent observations."""
import sys, os, json, random
from datetime import datetime
import numpy as np
sys.stdout.reconfigure(encoding='utf-8')
DATA_DIR = r'd:/XNLH/data'

recs = []
for line in open(os.path.join(DATA_DIR, 'phase0r2_results.jsonl'), encoding='utf-8'):
    try:
        r = json.loads(line)
    except Exception:
        continue
    if r.get('symbol') in ('SNDK', 'MU') and r.get('correct_24h') is not None:
        recs.append(r)

def to_dt(ts):
    return datetime.strptime(ts[:16], '%Y-%m-%d %H:%M')

random.seed(42)
GAP_HOURS = 6  # points within 6h belong to the same market episode

for sym in ('SNDK', 'MU'):
    pts = sorted([r for r in recs if r['symbol'] == sym], key=lambda r: r['ts'])
    blocks, cur = [], [pts[0]]
    for p in pts[1:]:
        if (to_dt(p['ts']) - to_dt(cur[-1]['ts'])).total_seconds() / 3600 <= GAP_HOURS:
            cur.append(p)
        else:
            blocks.append(cur); cur = [p]
    blocks.append(cur)

    all_correct = [r['correct_24h'] for r in pts]
    n = len(pts)
    naive_acc = np.mean(all_correct)
    block_accs = [np.mean([r['correct_24h'] for r in b]) for b in blocks]
    bs = []
    for _ in range(10000):
        sample_blocks = [blocks[i] for i in np.random.randint(0, len(blocks), len(blocks))]
        flat = [r['correct_24h'] for b in sample_blocks for r in b]
        bs.append(np.mean(flat))
    lo, hi = np.percentile(bs, [2.5, 97.5])

    print(f"{sym}: points={n} naive_acc={naive_acc:.1%} | blocks={len(blocks)} "
          f"(sizes {[len(b) for b in blocks]})")
    print(f"  block-level bootstrap 95% CI: [{lo:.1%}, {hi:.1%}]")
    print(f"  random=50% {'INSIDE' if lo <= 0.5 <= hi else 'OUTSIDE'} CI -> "
          f"{'edge NOT robust vs luck' if lo <= 0.5 else 'edge survives clustering'}")
    print()
