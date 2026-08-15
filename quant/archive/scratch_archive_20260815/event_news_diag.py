import json, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

recs = [json.loads(l) for l in open('d:/XNLH/data/phase0e_results.jsonl', encoding='utf-8')]
news = [r for r in recs if r.get('condition') == 'NEWS']
chart = [r for r in recs if r.get('condition') == 'CHART']

print('fields:', sorted(news[0].keys()))
print()
hdr = '%-16s %-14s %6s %6s %6s %6s %7s  %s' % ('point', 'dir', 'ptok', 'ctok', 'lat', 'rawlen', 'reaslen', 'err')
print(hdr)
print('-' * len(hdr))
for r in news:
    raw = r.get('raw_response') or r.get('raw_content') or ''
    reas = r.get('reasoning_content') or r.get('reasoning') or ''
    err = r.get('error') or ''
    print('%-16s %-14s %6s %6s %6s %6s %7s  %s' % (
        r.get('point_id', '?'), str(r.get('direction'))[:14],
        r.get('prompt_tokens', -1), r.get('completion_tokens', -1),
        r.get('latency_s', -1), len(raw), len(reas), err[:40]))

cf = sum(1 for r in chart if str(r.get('direction')) == 'PARSE_FAILED')
print()
print('CHART parse_failed: %d/%d | NEWS parse_failed: %d/%d' % (
    cf, len(chart), sum(1 for r in news if str(r.get('direction')) == 'PARSE_FAILED'), len(news)))
