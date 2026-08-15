# Phase 0-R v2: Forced-Choice Retest on HOT POOL (SNDK + MU + BTC)

- **Date**: 2026-08-14 17:56:00 UTC
- **Model**: MiMo-V2.5-Pro (temperature=0)
- **Prompt**: `forced_choice_v1.md` (SHA256: `a1e81bed817bb835`)
- **Pool**: SNDK + MU (US stock tokens, semiconductor_data.db, no derivatives) + BTC (alpha_os.db, full derivatives)
- **Window**: 2026-07-04 ~ 2026-08-13 | Seed=20260816 | n=84

## 1. Scorecard

| Metric | Value | Pre-registered line | Status |
| :--- | :--- | :--- | :--- |
| n_valid | 82 | >= 80 | OK |
| Parse failure | 2/84 | - | - |
| Direction split (L/S) | 41/41 | - | - |
| **ACC 24H** | **61.0%** (50/82) | >=58 H2 / <=53 H1 | see verdict |
| Binomial p (one-tail) | 0.0299 | - | - |
| ACC 6H | 50.0% | secondary | - |
| Regime discrimination | p=0.1167 | p<0.05 => Gate value | - |
| Calibration hi/lo conf | 61.9% / 60.0% | hi>lo preferred | - |

## 2. Per-Symbol Accuracy (24H)

        count sum      mean
symbol                     
BTC        18   8  0.444444
MU         30  17  0.566667
SNDK       34  25  0.735294

## 3. Per-Stratum Accuracy (24H)

            count sum
stratum              
RANGE_CHOP     27  18
TREND_DOWN     27  16
TREND_UP       28  16

## 4. Verdict (pre-registered lines, fixed 2026-08-15)

**H2_CONFIRMED: architecture suppressed commitment. Direction line lives -> Phase 1 rebuild on hot pool (SNDK/MU + BTC).**

---
- Cost: $0.221 | Mean latency: 30.0s
- Artifacts: `data/phase0r2_samples.csv`, `data/phase0r2_results.jsonl`
- Relation to Phase 0-R v1 (crypto pool HYPE/ZEC/ETH): v1 = baseline reference; v2 = final adjudication.
