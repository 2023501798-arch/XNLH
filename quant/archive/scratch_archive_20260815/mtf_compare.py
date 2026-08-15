"""Quick MTF A/B comparison."""
import json, sys, os
from collections import defaultdict
import numpy as np
from scipy import stats

sys.stdout.reconfigure(encoding='utf-8')

mtf = [json.loads(l) for l in open('d:/XNLH/data/phase1_mtf_results.jsonl', encoding='utf-8') if l.strip()]
base = [json.loads(l) for l in open('d:/XNLH/data/phase0r2_results.jsonl', encoding='utf-8') if l.strip()]

base_map = {(r['symbol'], r['ts']): r for r in base}
mtf_map = {(r['symbol'], r['ts']): r for r in mtf}

paired = []
for key in base_map:
    if key in mtf_map:
        b, m = base_map[key], mtf_map[key]
        if b.get('correct_24h') is not None and m.get('correct_24h') is not None:
            paired.append((b, m))

n = len(paired)
b_c = sum(1 for b, m in paired if b['correct_24h'])
m_c = sum(1 for b, m in paired if m['correct_24h'])
acc_b = b_c / n if n else 0
acc_m = m_c / n if n else 0
delta = acc_m - acc_b

b_only = sum(1 for b, m in paired if b['correct_24h'] and not m['correct_24h'])
m_only = sum(1 for b, m in paired if not b['correct_24h'] and m['correct_24h'])

if b_only + m_only > 0:
    if b_only + m_only >= 25:
        stat = (abs(b_only - m_only) - 1) ** 2 / (b_only + m_only)
        p = 1 - stats.chi2.cdf(stat, 1)
    else:
        p = stats.binomtest(min(b_only, m_only), b_only + m_only, 0.5).pvalue
else:
    p = 1.0

# Per-stratum
strata = defaultdict(lambda: {'b': [], 'm': []})
for b, m in paired:
    s = b.get('stratum', '?')
    strata[s]['b'].append(b['correct_24h'])
    strata[s]['m'].append(m['correct_24h'])

# Per-symbol
syms = defaultdict(lambda: {'b': [], 'm': []})
for b, m in paired:
    syms[b['symbol']]['b'].append(b['correct_24h'])
    syms[b['symbol']]['m'].append(m['correct_24h'])

# Token comparison
mtf_tok = [r.get('prompt_tokens', 0) for r in mtf if r.get('prompt_tokens', 0) > 0]
base_tok = [r.get('prompt_tokens', 0) for r in base if r.get('prompt_tokens', 0) > 0]

print("=" * 70)
print("  MTF A/B Result: Multi-Timeframe vs Baseline")
print("=" * 70)
print(f"  Paired: {n}")
print(f"  Baseline (1H only):     {acc_b:.1%} ({b_c}/{n})")
print(f"  MTF (1H + 4H + 1D):    {acc_m:.1%} ({m_c}/{n})")
print(f"  Delta:                  {delta:+.1%}")
print(f"  McNemar p:              {p:.4f} (B-only={b_only}, M-only={m_only})")
print(f"  Tokens: base={np.mean(base_tok):.0f}  mtf={np.mean(mtf_tok):.0f}  (+{np.mean(mtf_tok)-np.mean(base_tok):.0f})")
print()

print("  Per-Stratum:")
for s in sorted(strata):
    d = strata[s]
    ab = sum(d['b'])/len(d['b']) if d['b'] else 0
    am = sum(d['m'])/len(d['m']) if d['m'] else 0
    print(f"    {s:15s}  n={len(d['b']):2d}  base={ab:.1%}  mtf={am:.1%}  delta={am-ab:+.1%}")
print()

print("  Per-Symbol:")
for s in sorted(syms):
    d = syms[s]
    ab = sum(d['b'])/len(d['b']) if d['b'] else 0
    am = sum(d['m'])/len(d['m']) if d['m'] else 0
    print(f"    {s:5s}  n={len(d['b']):2d}  base={ab:.1%}  mtf={am:.1%}  delta={am-ab:+.1%}")
print()

if delta > 0.03 and p < 0.10:
    verdict = "MTF WINS: multi-timeframe improves accuracy"
elif delta < -0.03 and p < 0.10:
    verdict = "MTF HURTS: multi-timeframe degrades accuracy"
else:
    verdict = "NEUTRAL: no significant difference"
print(f"  VERDICT: {verdict}")
