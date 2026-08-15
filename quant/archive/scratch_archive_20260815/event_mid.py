import json

with open('d:/XNLH/data/phase0e_results.jsonl', encoding='utf-8') as f:
    lines = [json.loads(x) for x in f if x.strip()]

pairs = {}
for r in lines:
    pairs.setdefault(r['point_id'], {})[r['condition']] = r
both = {k: v for k, v in pairs.items() if 'CHART' in v and 'NEWS' in v}

c = sum(1 for v in both.values() if v['CHART']['correct_24h'])
n = sum(1 for v in both.values() if v['NEWS']['correct_24h'])
print(f'{len(lines)}/78 calls | paired {len(both)} pts | CHART {c} ({c/len(both):.0%}) | NEWS {n} ({n/len(both):.0%})')

flips = [(k, v) for k, v in both.items() if v['CHART']['direction'] != v['NEWS']['direction']]
print(f'flips: {len(flips)}')
for k, v in flips:
    ch, nw = v['CHART'], v['NEWS']
    mark = lambda r: 'O' if r['correct_24h'] else 'X'
    cite = (str(nw.get('cited_headline'))[:50]) if nw.get('cited_headline') else '-'
    print(f"  {k}: {ch['direction']}({mark(ch)}) -> {nw['direction']}({mark(nw)}) ret24={ch['ret_24h_pct']:+.1f}% | {cite}")
