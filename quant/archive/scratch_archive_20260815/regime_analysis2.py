"""Analyze regime-accuracy distribution from v2 baseline results."""
import json, sys
from collections import defaultdict

sys.stdout.reconfigure(encoding='utf-8')

recs = [json.loads(l) for l in open('d:/XNLH/data/phase0r2_results.jsonl', encoding='utf-8') if l.strip()]
print(f"Total records: {len(recs)}")

has_regime = [r for r in recs if r.get('regime', '').strip()]
print(f"With regime label: {len(has_regime)}")
print(f"Without: {len(recs) - len(has_regime)}")
regimes_found = set(r.get('regime', '') for r in recs if r.get('regime', '').strip())
print(f"Unique regimes: {regimes_found}")
print()

valid = [r for r in recs if r.get('correct_24h') is not None]
print(f"Valid (has correct_24h): {len(valid)}")
valid_regime = [r for r in valid if r.get('regime', '').strip()]
print(f"Valid with regime: {len(valid_regime)}")
print()

# By model's regime label
if valid_regime:
    stats = defaultdict(lambda: {'correct': 0, 'total': 0, 'long': 0, 'short': 0, 'long_c': 0, 'short_c': 0})
    for r in valid_regime:
        reg = r['regime']
        stats[reg]['total'] += 1
        if r['correct_24h']:
            stats[reg]['correct'] += 1
        if r['direction'] == 'LONG':
            stats[reg]['long'] += 1
            if r['correct_24h']:
                stats[reg]['long_c'] += 1
        elif r['direction'] == 'SHORT':
            stats[reg]['short'] += 1
            if r['correct_24h']:
                stats[reg]['short_c'] += 1

    print("=" * 70)
    print("  Model Regime Label vs Accuracy")
    print("=" * 70)
    print(f"  {'Regime':25s} {'n':>4s} {'ACC':>7s} {'LONG':>5s} {'L_ACC':>7s} {'SHORT':>6s} {'S_ACC':>7s}")
    print("  " + "-" * 65)
    for reg in sorted(stats):
        s = stats[reg]
        acc = s['correct'] / s['total'] if s['total'] else 0
        la = s['long_c'] / s['long'] if s['long'] else 0
        sa = s['short_c'] / s['short'] if s['short'] else 0
        print(f"  {reg:25s} {s['total']:4d} {acc:7.1%} {s['long']:5d} {la:7.1%} {s['short']:6d} {sa:7.1%}")
    print()

# By actual stratum (ground truth)
stratum_stats = defaultdict(lambda: {'correct': 0, 'total': 0})
for r in valid:
    s = r.get('stratum', '?')
    stratum_stats[s]['total'] += 1
    if r['correct_24h']:
        stratum_stats[s]['correct'] += 1

print("=" * 50)
print("  Actual Stratum (ground truth) vs Accuracy")
print("=" * 50)
print(f"  {'Stratum':20s} {'n':>4s} {'ACC':>7s}")
print("  " + "-" * 35)
for s in sorted(stratum_stats):
    d = stratum_stats[s]
    acc = d['correct'] / d['total'] if d['total'] else 0
    print(f"  {s:20s} {d['total']:4d} {acc:7.1%}")
print()

# Confusion matrix: actual stratum vs model regime
stratum_map = {'TREND_UP': 'TRENDING_BULL', 'TREND_DOWN': 'TRENDING_BEAR', 'RANGE_CHOP': 'RANGE_CHOP'}
all_model_regimes = sorted(set(r.get('regime', 'MISSING') for r in valid))

print("=" * 70)
print("  Confusion: Actual (row) vs Model Regime (col)")
print("=" * 70)
header = f"  {'Actual':20s} " + " ".join(f"{r[:14]:>14s}" for r in all_model_regimes) + "  | Total"
print(header)
print("  " + "-" * 70)
for actual_s in ['TREND_UP', 'TREND_DOWN', 'RANGE_CHOP']:
    row = f"  {actual_s:20s} "
    for pred in all_model_regimes:
        count = sum(1 for r in valid if r.get('stratum') == actual_s and r.get('regime', 'MISSING') == pred)
        row += f" {count:14d}"
    total = sum(1 for r in valid if r.get('stratum') == actual_s)
    row += f"  | {total:3d}"
    print(row)
print()

# Direction bias by regime
print("=" * 50)
print("  Direction Bias Check")
print("=" * 50)
long_count = sum(1 for r in valid if r['direction'] == 'LONG')
short_count = sum(1 for r in valid if r['direction'] == 'SHORT')
print(f"  LONG:  {long_count} ({long_count/len(valid):.1%})")
print(f"  SHORT: {short_count} ({short_count/len(valid):.1%})")
print(f"  Balanced: {'YES' if abs(long_count - short_count) <= 10 else 'NO'}")
print()

# Key insights
if valid_regime and stats:
    best = max(stats, key=lambda r: stats[r]['correct'] / stats[r]['total'] if stats[r]['total'] else 0)
    worst = min(stats, key=lambda r: stats[r]['correct'] / stats[r]['total'] if stats[r]['total'] else 0)
    best_acc = stats[best]['correct'] / stats[best]['total']
    worst_acc = stats[worst]['correct'] / stats[worst]['total']
    gap = best_acc - worst_acc
    print("=" * 70)
    print("  KEY INSIGHTS")
    print("=" * 70)
    print(f"  Best regime:  {best} = {best_acc:.1%}")
    print(f"  Worst regime: {worst} = {worst_acc:.1%}")
    print(f"  Gap: {gap:.1%}")
    if gap > 0.15:
        print(f"  >> BOTTLENECK: regime classification significantly affects accuracy")
        print(f"  >> Fix regime detection first, then direction prediction improves")
    else:
        print(f"  >> NOT the bottleneck: model performs similarly across regimes")
        print(f"  >> Direction prediction itself is the limitation")
