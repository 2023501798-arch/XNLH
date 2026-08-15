# Phase 1 Kitchen Sink Exam Report

- **Date**: 2026-08-14 20:46 UTC
- **Model**: MiMo-V2.5-Pro (temperature=0)
- **Kitchen Sink**: v2 prompt + MTF (4H+1D) + code regime

## Part 1: SNDK/MU/BTC — Kitchen Sink vs Baseline

### Baseline (v1+1H) vs Kitchen Sink (v2+MTF+regime)

| Metric | Baseline (v1+1H) | Kitchen Sink (v2+MTF+regime) |
| :--- | :--- | :--- |
| Paired | 82 | 82 |
| ACC 24H | 61.0% (50/82) | 43.9% (36/82) |
| Delta | — | **-17.1%** |
| McNemar p | — | 0.0176 (A-only=22, B-only=8) |
| Verdict | — | **Kitchen Sink (v2+MTF+regime) HURTS** |

#### Code Regime Breakdown (Kitchen Sink (v2+MTF+regime))

| Code Regime | n | ACC |
| :--- | :--- | :--- |
| RANGE_CHOP | 40 | 40.0% |
| TRENDING_BEAR | 23 | 52.2% |
| TRENDING_BULL | 19 | 42.1% |

## Part 2: ETH — Baseline vs Kitchen Sink

### ETH Baseline (v1+1H) vs ETH Kitchen Sink (v2+MTF+regime)

| Metric | ETH Baseline (v1+1H) | ETH Kitchen Sink (v2+MTF+regime) |
| :--- | :--- | :--- |
| Paired | 30 | 30 |
| ACC 24H | 43.3% (13/30) | 33.3% (10/30) |
| Delta | — | **-10.0%** |
| McNemar p | — | 0.3750 (A-only=4, B-only=1) |
| Verdict | — | **NEUTRAL** |

#### Code Regime Breakdown (ETH Kitchen Sink (v2+MTF+regime))

| Code Regime | n | ACC |
| :--- | :--- | :--- |
| RANGE_CHOP | 14 | 35.7% |
| TRENDING_BEAR | 5 | 20.0% |
| TRENDING_BULL | 11 | 36.4% |
