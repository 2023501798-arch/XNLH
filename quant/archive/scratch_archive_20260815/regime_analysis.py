"""Analyze regime-accuracy distribution from v2 baseline results."""
import json, sys
from collections import defaultdict

sys.stdout.reconfigure(encoding='utf-8')

recs = [json.loads(l) for l in open('d:/XNLH/data/phase0r2_results.jsonl', encoding='utf-8') if l.strip()]

# Filter valid
valid = [r for r in recs if r.get('correct_24h') is not None and r.get('market_regime')]

# Group by regime
regime_stats = defaultdict(lambda: {'correct': 0, 'total': 0, 'long': 0, 'short': 0, 'long_correct': 0, 'short_correct': 0})
for r in valid:
    regime = r['market_regime']
    regime_stats[regime]['total'] += 1
    if r['correct_24h']:
        regime_stats[regime]['correct'] += 1
    if r['direction'] == 'LONG':
        regime_stats[regime]['long'] += 1
        if r['correct_24h']:
            regime_stats[regime]['long_correct'] += 1
    elif r['direction'] == 'SHORT':
        regime_stats[regime]['short'] += 1
        if r['correct_24h']:
            regime_stats[regime]['short_correct'] += 1

# Also cross with actual stratum (ground truth regime)
stratum_stats = defaultdict(lambda: {'correct': 0, 'total': 0})
for r in valid:
    s = r.get('stratum', '?')
    stratum_stats[s]['total'] += 1
    if r['correct_24h']:
        stratum_stats[s]['correct'] += 1

# Model regime vs actual stratum confusion
confusion = defaultdict(lambda: defaultdict(int))
stratum_to_regime = {'TREND_UP': 'TRENDING_BULL', 'TREND_DOWN': 'TRENDING_BEAR', 'RANGE_CHOP': 'RANGE_CHOP'}
for r in valid:
    actual = stratum_to_regime.get(r.get('stratum', '?'), '?')
    predicted = r.get('market_regime', '?')
    confusion[actual][predicted] += 1

print("=" * 80)
print("  Regime-Accuracy Analysis (v2 baseline, 84 points)")
print("=" * 80)
print()
print(f"  Total valid: {len(valid)}")
print()

print("  Model's Regime Label vs Accuracy:")
print("  " + "-" * 70)
print(f"  {'Regime':25s} {'n':>4s} {'ACC':>8s} {'LONG':>5s} {'LONG_ACC':>10s} {'SHORT':>6s} {'SHORT_ACC':>11s}")
print("  " + "-" * 70)
for regime in sorted(regime_stats):
    s = regime_stats[regime]
    acc = s['correct'] / s['total'] if s['total'] else 0
    long_acc = s['long_correct'] / s['long'] if s['long'] else 0
    short_acc = s['short_correct'] / s['short'] if s['short'] else 0
    print(f"  {regime:25s} {s['total']:4d} {acc:8.1%} {s['long']:5d} {long_acc:10.1%} {s['short']:6d} {short_acc:11.1%}")
print()

print("  Actual Stratum (ground truth) vs Accuracy:")
print("  " + "-" * 50)
print(f"  {'Stratum':20s} {'n':>4s} {'ACC':>8s}")
print("  " + "-" * 50)
for s in sorted(stratum_stats):
    d = stratum_stats[s]
    acc = d['correct'] / d['total'] if d['total'] else 0
    print(f"  {s:20s} {d['total']:4d} {acc:8.1%}")
print()

print("  Confusion Matrix: Actual Regime (rows) vs Model Prediction (cols):")
print("  " + "-" * 70)
regimes = sorted(set(r.get('market_regime', '?') for r in valid))
header = f"  {'Actual \\\\ Predicted':20s} " + " ".join(f"{r[:12]:>12s}" for r in regimes)
print(header)
print("  " + "-" * 70)
for actual in ['TRENDING_BULL', 'TRENDING_BEAR', 'RANGE_CHOP']:
    row = f"  {actual:20s} "
    for pred in regimes:
        count = confusion[actual].get(pred, 0)
        row += f" {count:12d}"
    total = sum(confusion[actual].values())
    row += f"  | {total:3d}"
    print(row)
print()

# Key insight
best_regime = max(regime_stats, key=lambda r: regime_stats[r]['correct'] / regime_stats[r]['total'] if regime_stats[r]['total'] else 0)
worst_regime = min(regime_stats, key=lambda r: regime_stats[r]['correct'] / regime_stats[r]['total'] if regime_stats[r]['total'] else 0)
best_acc = regime_stats[best_regime]['correct'] / regime_stats[best_regime]['total']
worst_acc = regime_stats[worst_regime]['correct'] / regime_stats[worst_regime]['total']
print(f"  >> Best regime:  {best_regime} ({best_acc:.1%})")
print(f"  >> Worst regime: {worst_regime} ({worst_acc:.1%})")
print(f"  >> Gap: {best_acc - worst_acc:.1%} — {'BOTTLENECK: regime classification matters' if best_acc - worst_acc > 0.15 else 'regime classification not the main bottleneck'}")
