# Phase 1 Prompt v2 A/B Exam: Knowledge-Enhanced vs Baseline

- **Date**: 2026-08-14 20:08 UTC
- **Model**: MiMo-V2.5-Pro (temperature=0)
- **Prompt A (baseline)**: forced_choice_v1.md (24 lines, bare)
- **Prompt B (v2)**: forced_choice_v2.md (80 lines, with knowledge base)
- **Features**: identical (30-bar 1H, no MTF) — only prompt differs
- **Seed**: 20260816 (identical sample points as Phase 0-R v2)

## Scorecard

| Metric | Baseline (v1 prompt) | v2 prompt |
| :--- | :--- | :--- |
| Paired valid | 82 | 82 |
| ACC 24H | 61.0% (50/82) | 48.8% (40/82) |
| **Delta** | — | **-12.2%** |
| McNemar p | — | 0.0639 (B-only=17, V2-only=7) |
| Avg prompt tokens | 0 | 1672 (+1672) |

## Per-Stratum

| Stratum | n | Baseline ACC | v2 ACC | Delta |
| :--- | :--- | :--- | :--- | :--- |
| RANGE_CHOP | 27 | 66.7% | 59.3% | -7.4% |
| TREND_DOWN | 27 | 59.3% | 70.4% | +11.1% |
| TREND_UP | 28 | 57.1% | 17.9% | -39.3% |

## Per-Symbol

| Symbol | n | Baseline ACC | v2 ACC | Delta |
| :--- | :--- | :--- | :--- | :--- |
| BTC | 18 | 44.4% | 55.6% | +11.1% |
| MU | 30 | 56.7% | 56.7% | +0.0% |
| SNDK | 34 | 73.5% | 38.2% | -35.3% |

## Confidence Calibration

| Prompt | High-conf (>0.6) ACC | Low-conf (<0.4) ACC | Spread |
| :--- | :--- | :--- | :--- |
| v1 baseline | 63.9% (36) | 50.0% (28) | +13.9% |
| v2 knowledge | 50.0% (24) | 51.7% (29) | -1.7% |

## Verdict (pre-registered)

**PROMPT_V2_HURTS: knowledge-enhanced prompt degrades accuracy**
