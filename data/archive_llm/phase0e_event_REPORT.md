# Phase 0-E: Event Narrative Reading Exam (paired CHART vs NEWS)

- **Date**: 2026-08-14 19:04 UTC
- **Model**: MiMo-V2.5-Pro (temperature=0)
- **Prompts**: `forced_choice_v1.md` (sha ``) vs `event_forced_choice_v1.md`
- **Design**: same 39 points graded twice; headlines strictly point-in-time

## Scorecard

| Metric | Value |
| :--- | :--- |
| Paired points (valid) | 39 |
| ACC CHART-only | 41.0% |
| ACC +NEWS | 35.9% |
| **Delta (NEWS - CHART)** | **-5.1%** (boot95 CI [-23.1%, +12.8%]) |
| ACC event-window only (T0/T+1) | chart 45.5% vs news 45.5% |
| ACC placebo controls | chart 33.3% vs news 33.3% |

## Verdict (pre-registered)

**NEUTRAL: news adds nothing measurable; chart-only skill stands**

## Per-Event (NEWS condition)

| Event | n | ACC |
| :--- | :--- | :--- |
| E02 | 3 | 67% |
| E03 | 3 | 67% |
| E04 | 3 | 33% |
| E05 | 3 | 100% |
| E06 | 3 | 33% |
| E07 | 3 | 67% |
| E08 | 3 | 33% |
| E09 | 3 | 0% |
| E10 | 3 | 0% |
| E11 | 3 | 0% |
| E12 | 3 | 0% |