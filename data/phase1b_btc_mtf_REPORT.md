# Phase 1-B BTC MTF Expansion Exam

- **Date**: 2026-08-14 22:01 UTC
- **Design**: paired, 60 fresh BTC points (zero overlap with 19 old ts), v1 prompt
- **Strata thresholds**: +/-1.5% trend, 0.6% chop (BTC-adapted)

| Metric | 1H Baseline | MTF (1H+4H+1D) |
| :--- | :--- | :--- |
| Paired valid | 60 | 60 |
| ACC 24H | 38.3% | 53.3% |
| Delta | — | **+15.0%** |
| McNemar p | — | 0.0636 (B-only=5, M-only=14) |

## Per-Stratum

| Stratum | n | Base | MTF | Delta |
| :--- | :--- | :--- | :--- | :--- |
| RANGE_CHOP | 20 | 40.0% | 55.0% | +15.0% |
| TREND_DOWN | 20 | 30.0% | 50.0% | +20.0% |
| TREND_UP | 20 | 45.0% | 55.0% | +10.0% |

## Verdict (pre-registered)

**BTC_ADOPTS_MTF: market structure adds edge on BTC**
