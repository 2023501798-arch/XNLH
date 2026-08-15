"""Backup checkpoint and strip PARSE_FAILED rows so the idempotent rerun re-calls them."""
import json, shutil, io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

CKPT = 'd:/XNLH/data/phase0e_results.jsonl'
BAK = 'd:/XNLH/data/phase0e_results_pre_repair_backup.jsonl'

shutil.copyfile(CKPT, BAK)

kept, dropped, torn = [], [], 0
for line in open(CKPT, encoding='utf-8'):
    line = line.strip()
    if not line:
        continue
    try:
        r = json.loads(line)
    except Exception:
        torn += 1
        continue
    if str(r.get('direction')) == 'PARSE_FAILED':
        dropped.append((r.get('point_id'), r.get('condition')))
    else:
        kept.append(r)

with open(CKPT, 'w', encoding='utf-8') as f:
    for r in kept:
        f.write(json.dumps(r, ensure_ascii=False) + '\n')

print(f'kept={len(kept)} dropped={len(dropped)} torn={torn}')
for pid, cond in dropped:
    print(f'  re-queue: {pid} {cond}')
print(f'backup -> {BAK}')
