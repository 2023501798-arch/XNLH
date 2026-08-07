# Alpha Factory Report — 2026-07-03

## 数据状态
- BTC_1H: 56421 bars, 2020-01-01 ~ 2026-07-02
- BTC_4H: 14198 bars, 2020-01-01 ~ 2026-06-24
- ETH_1H: 56987 bars, 2020-01-01 ~ 2026-07-02
- AAVE_1H: 39451 bars, 2021-12-31 ~ 2026-07-02
- SPCX_1h: 703 bars, 2026-06-03 ~ 2026-07-02
- SPCX_15m: 2811 bars, 2026-06-03 ~ 2026-07-02

## 假设驱动扫描结果

### vol_regime (高波动后均值回归)
显著/符合方向: 2/6

- vol_12 (SPCX_1h, fwd=24): IC=-0.2825, p=0.0000
- vol_24 (SPCX_15m, fwd=48): IC=-0.1977, p=0.0000

### trend_strength (趋势强度预测未来收益)
显著/符合方向: 2/6

- trend_20_100 (SPCX_15m, fwd=48): IC=+0.1839, p=0.0000
- trend_20_100 (BTC_4H, fwd=12): IC=+0.0240, p=0.0043

### money_flow (资金流入/流出预测价格)
显著/符合方向: 3/6

- mfi (SPCX_1h, fwd=12): IC=+0.2168, p=0.0000
- obv_chg_12 (SPCX_15m, fwd=48): IC=+0.1165, p=0.0000
- obv_chg_12 (BTC_1H, fwd=24): IC=+0.0159, p=0.0002

### bb_position (价格触及布林带边界后回归)
显著/符合方向: 5/6

- bb_pos (SPCX_15m, fwd=12): IC=-0.0748, p=0.0001
- bb_pos (AAVE_1H, fwd=24): IC=-0.0378, p=0.0000
- bb_pos (BTC_1H, fwd=24): IC=-0.0319, p=0.0000

### momentum_medium (中期动量延续)
显著/符合方向: 1/6

- ret_48 (SPCX_15m, fwd=48): IC=+0.1443, p=0.0000

### ret_short (短期过度波动后回归均值)
显著/符合方向: 5/6

- ret_12 (SPCX_15m, fwd=12): IC=-0.0949, p=0.0000
- ret_6 (BTC_4H, fwd=6): IC=-0.0429, p=0.0000
- ret_12 (AAVE_1H, fwd=24): IC=-0.0383, p=0.0000

## 汇总
- 总测试: 36
- 显著且方向正确: 18

### Top 10

| # | Hypothesis | Feature | Market | Fwd | IC | p |
|---|-----------|---------|--------|-----|-----|---|
| 1 | vol_regime | vol_12 | SPCX_1h | 24 | -0.2825 | 0.0000 |
| 2 | money_flow | mfi | SPCX_1h | 12 | +0.2168 | 0.0000 |
| 3 | vol_regime | vol_24 | SPCX_15m | 48 | -0.1977 | 0.0000 |
| 4 | trend_strength | trend_20_100 | SPCX_15m | 48 | +0.1839 | 0.0000 |
| 5 | momentum_medium | ret_48 | SPCX_15m | 48 | +0.1443 | 0.0000 |
| 6 | money_flow | obv_chg_12 | SPCX_15m | 48 | +0.1165 | 0.0000 |
| 7 | ret_short | ret_12 | SPCX_15m | 12 | -0.0949 | 0.0000 |
| 8 | bb_position | bb_pos | SPCX_15m | 12 | -0.0748 | 0.0001 |
| 9 | ret_short | ret_6 | BTC_4H | 6 | -0.0429 | 0.0000 |
| 10 | ret_short | ret_12 | AAVE_1H | 24 | -0.0383 | 0.0000 |

*Generated: 2026-07-03 23:22*