# Panic Reversal v1

**Status:** ✅ REAL (validated)
**Category:** Panic
**Question:** 暴跌以后会不会反弹？

## Definition

```yaml
name: panic_reversal_v1
trigger: 过去6h收益 < -8%
holding: 24h (最优: 72h)
universe: Crypto + Stocks
sample: 1317 events
cost: 20bps still +1.89% (t=7.25)
```

## Results

| Parameter | Optimal | Notes |
|-----------|---------|-------|
| Threshold | -8% | 平衡收益(+2.09%)和样本量(1317) |
| Lookback | 6h | 最强信号，但24h样本量大7倍 |
| Holding | 72h | +3.13%，但24h后边际递减 |
| Regime | Bear only | 牛市/震荡不显著 |
| Assets | BTC, ETH, AAVE, TSLA | INTC反向(-1.61%) |

## Yearly Stability

| Year | Return | WR | t-stat | Significant |
|------|--------|-----|--------|-------------|
| 2020 | +4.17% | 71.0% | 2.57 | ✅ |
| 2021 | +5.22% | 76.5% | 5.70 | ✅ |
| 2022 | +1.04% | 53.8% | 1.57 | ❌ |
| 2023 | -0.29% | 41.2% | -1.36 | ❌ |
| 2024 | +2.22% | 60.9% | 2.64 | ✅ |
| 2025 | +3.29% | 62.3% | 6.24 | ✅ |
| 2026 | +0.06% | 55.9% | 0.26 | ❌ |

## Mechanism

**Panic Reversal = 市场恐慌后的均值回归**

1. 暴跌触发止损/清算 cascade
2. 短期超卖，买盘恢复
3. 空头回补加速反弹
4. **只在熊市有效** — 牛市暴跌是买入机会，不是恐慌

## Conditions

- **Best:** RSI<30 + High Vol (>1.5x) → +2.62%
- **Worst:** RSI>=40 → +1.19% (not significant)

## Next Questions

1. ~~到底跌多少最好？~~ → -8%
2. ~~多久最好？~~ → 6h
3. ~~反弹多久？~~ → 72h
4. ~~哪些市场？~~ → Bear only
5. 哪些资产类型？ → Crypto + Tech stocks
6. 能否用 Funding/OI 增强？ → 待研究
7. 2023/2026为什么不显著？ → 待研究
