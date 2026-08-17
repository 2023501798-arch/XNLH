# Phase 1 Market Hours Filter Exam

- **Date**: 2026-08-14 20:44 UTC
- **Model**: MiMo-V2.5-Pro (temperature=0)
- **Prompt**: forced_choice_v1.md (same as baseline)
- **Change**: SNDK/MU bars filtered to UTC 13:00-20:00 (US market hours only)
- **BTC**: unchanged (24/7 market)
- **Note**: Unpaired comparison (different sample points due to filtering)

## Overall

| Metric | Baseline (24/7) | Market Hours |
| :--- | :--- | :--- |
| Valid | 82 | 84 |
| ACC | 61.0% (50/82) | 42.9% (36/84) |
| Delta | — | **-18.1%** |
| Binomial p (vs 50%) | — | 0.2299 |

## Per-Symbol

| Symbol | n_base | Base ACC | n_mh | MH ACC | Delta |
| :--- | :--- | :--- | :--- | :--- | :--- |
| BTC | 18 | 44.4% | 37 | 32.4% | -12.0% |
| MU | 30 | 56.7% | 26 | 46.2% | -10.5% |
| SNDK | 34 | 73.5% | 21 | 57.1% | -16.4% |

## Per-Stratum

| Stratum | n_base | Base ACC | n_mh | MH ACC | Delta |
| :--- | :--- | :--- | :--- | :--- | :--- |
| RANGE_CHOP | 27 | 66.7% | 28 | 46.4% | -20.2% |
| TREND_DOWN | 27 | 59.3% | 28 | 46.4% | -12.8% |
| TREND_UP | 28 | 57.1% | 28 | 35.7% | -21.4% |

## Verdict

**MARKET HOURS HURTS: filtering degrades accuracy**
