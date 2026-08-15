# Phase 0-R: Forced-Choice Direction Retest (Pre-Registered)

- **Date**: 2026-08-14 17:11:03 UTC
- **Model**: MiMo-V2.5-Pro (temperature=0)
- **Prompt**: `forced_choice_v1.md` (SHA256: `a1e81bed817bb835`)
- **Sample**: seed=20260815, 28x3 strata, excludes seed-100 official set (84 pts) and ETH poison window
- **Design**: HOLD/FLAT forbidden; direction forced LONG/SHORT; single call carries regime classification

## 1. Scorecard

| Metric | Value | Pre-registered line | Status |
| :--- | :--- | :--- | :--- |
| n_valid | 82 | >= 80 | OK |
| Parse failure | 2/84 | - | - |
| Direction split (L/S) | 55/27 | - | - |
| **ACC 24H** | **45.1%** (37/82) | >=58 H2 / <=53 H1 | see verdict |
| Binomial p (one-tail) | 0.8399 | - | - |
| ACC 6H | 57.3% | secondary | - |
| Regime discrimination | p=0.4630 | p<0.05 => Gate value | - |
| Calibration hi/lo conf | 41.5% / 48.8% | hi>lo preferred | - |

## 2. Per-Stratum Accuracy (24H)

            count sum
stratum              
RANGE_CHOP     26   9
TREND_DOWN     28   8
TREND_UP       28  20

## 3. Regime x True-Stratum Confusion

stratum               RANGE_CHOP  TREND_DOWN  TREND_UP
regime                                                
RANGE_CHOP                    15          11        13
TRENDING_BEAR                  5           4         4
TRENDING_BULL                  4          12        11
VOLATILITY_EXPANSION           2           1         0

## 4. Verdict (pre-registered lines, fixed 2026-08-15)

**H1_CONFIRMED: direction perception absent with no regime edge. Direction line closed permanently; LLM restricted to Guardian/research.**

---
- Cost: $0.221 | Mean latency: 30.6s
- Artifacts: `data/phase0r_samples.csv` (self-contained per-sample records), `data/phase0r_results.jsonl` (checkpoint)
