# Alpha Registry

所有研究过的 alpha 记录。失败的永久保留，不再重复研究。

| Alpha | Type | Status | PF | Trades | Years | Notes |
|-------|------|--------|-----|--------|-------|-------|
| BTC ret_6h | Mean Reversion | **Candidate** | 1.45 | 156 | 2020-2026 | cooldown=5bars, MDD -45.9% |
| BTC Funding Rate Long | Sentiment + Squeeze | **Candidate** | 2.86 | 45 | 2020-2023 | FR<-0.03%, 4H 通过审计 |
| NVDA Crash Lead | Cross-Asset Lead-Lag | **Candidate** | 3.38 | 19 | 2023-2026 | NVDA< -2% lag4h → BTC long |
| XAU Surge Short | Cross-Asset Risk-Off | **Candidate** | 1.88 | 30 | 2023-2026 | Gold >+1% → BTC short |
| SPCX Short + SL | Volatility + Trend | **Candidate** | 1.88 | 26 | 2026(30d) | 3% SL, 待更多数据 |
| ETH crash 4% lag1h | Cross-Asset Lead-Lag | **Candidate** | 3.18 | 29 | 2020-2026 | ETH暴跌→BTC反弹, Sharpe 0.83 |
| ETH crash 3% lag1h | Cross-Asset Lead-Lag | **Candidate** | 1.81 | 66 | 2020-2026 | 同上, 更宽阈值 |
| AMD crash 2% lag8h | Cross-Asset Lead-Lag | **Candidate** | 1.96 | 91 | 2023-2026 | AMD领跌→BTC跟跌后反弹 |
| BTC1H drop 3% lag8h | Internal Momentum | **Candidate** | 1.97 | 45 | 2020-2026 | BTC1H跌→4H反弹 |
| 4 consec red +5% | Price Pattern | **Candidate** | 1.70 | 80 | 2020-2026 | 连续4根阴线+跌5%→反弹 |
| AMD crash 3% lag8h | Cross-Asset Lead-Lag | **Candidate** | 2.10 | 43 | 2023-2026 | 同上, 更严阈值 |
| AAPL crash 2% lag2h | Cross-Asset Lead-Lag | **Candidate** | 2.60 | 24 | 2023-2026 | AAPL领跌→BTC跟跌 |
| BTC Panic Reversal (OI/FR) | Mean Reversion (Event) | **Candidate** | 2.30 | 23 | 2022-2026 | 6h跌<5% & 24h OI降>8% 爆仓出清狙击 |
| SPCX BTC Flow | Flow + Event | Research | - | - | - | N=6, 待更多数据 |
| FNG Momentum | Sentiment | **REJECTED** | 0.79 | 154 | 2020-2026 | Look-ahead bias, shift(1)=-78.7% |
| ret_6h+FNG Combo | Multi-Factor | **REJECTED** | 1.00 | 22 | 2026 | FNG 拉低 ret_6h 表现 |
| AAVE BTC Recovery | Event + Cross Asset | **REJECTED** | 0.42 | 33 | 2026 | -44.0%, 审计失败 |
| BTCTrend MA20/100 | Trend | Archived | - | - | - | 无 alpha |
| Regime Layer v1/v2 | Volatility | Archived | - | - | - | 信息重复 |
| ETH/SOL/OP Rotation | Flow | Archived | - | - | - | 同步跌后小反弹, 不可交易 |
| Vol_48 SPCX | Volatility | Archived | - | - | - | IC 高但 Prototype FAIL |

---

## BTC ret_6h — Mean Reversion

**Signal:** ret_6h < -3% → 做多, 持有 5 bars (20h)
**Cooldown:** 5 bars (避免重入)
**Mechanism:** 短期过度下跌后均值回归
**Status:** Candidate

**Year-by-Year (cooldown=5):**
| Year | Ret% | MDD | PF | WR | Trades |
|------|------|-----|-----|-----|--------|
| 2020 | -52.4% | -72.7% | 0.73 | 64% | 28 |
| 2021 | +14.1% | -40.2% | 1.33 | 61% | 51 |
| 2022 | +12.1% | -30.8% | 1.35 | 59% | 34 |
| 2023 | +23.3% | -13.6% | 2.30 | 64% | 11 |
| 2024 | +35.9% | -18.5% | 2.45 | 61% | 18 |
| 2025 | +30.0% | -15.1% | 2.82 | 65% | 17 |
| 2026 | -2.0% | -21.8% | 1.10 | 38% | 8 |

**Audit:** 四项审计通过。2020 年亏损严重（-52.4%），2021-2025 连续五年正收益。

---

## BTC Funding Rate Long — Sentiment + Squeeze

**Signal:** FR < -0.03% → 做多 BTC, 持有 48h
**Mechanism:** 负费率 = 空头付费 → 被迫平仓 → 买压增加
**Status:** Candidate

**Year-by-Year:**
| Year | Ret% | MDD | PF | WR | Trades |
|------|------|-----|-----|-----|--------|
| 2020 | +77.0% | -15.2% | 5.72 | 75% | 12 |
| 2021 | +63.9% | -38.8% | 1.96 | 59% | 17 |
| 2022 | +14.8% | -23.8% | 2.26 | 50% | 14 |
| 2023 | +41.9% | -4.8% | inf | 100% | 2 |

**Look-ahead:** shift(0)=+389.6%, shift(1)=+372.0%. 差异小，FR 更新频率高，bias 不严重。
**Threshold:** FR<-0.03% 最优 (PF 2.86), FR<-0.15% 反向 (极端恐慌失效)
**Re-entries:** 45 trades vs 38 groups = 7 re-entries (需 cooldown)

---

## NVDA Crash Lead — Cross-Asset Lead-Lag

**Signal:** NVDA 1H < -2% → 做多 BTC 4H, 持有 5 bars
**Lag:** 4 小时 (NVDA 先跌，BTC 后跟)
**Mechanism:** NVDA 作为科技股龙头，其暴跌预示风险偏好下降，BTC 跟跌。但 BTC 跌后会反弹。
**Status:** Candidate

**Year-by-Year:**
| Year | Ret% | MDD | PF | WR | Trades |
|------|------|-----|-----|-----|--------|
| 2023 | -0.2% | -4.1% | 2.70 | 67% | 3 |
| 2024 | +17.8% | -4.9% | 6.66 | 88% | 8 |
| 2025 | +22.1% | -16.4% | 2.46 | 71% | 7 |
| 2026 | +4.3% | -4.1% | inf | 100% | 1 |

**Caveat:** 数据仅从 2023 开始 (NVDA 上线 OKX 后)。19 trades 样本偏小。
**优势:** PF 3.38 非常高, WR 79%。NVDA 交易时段 (US market hours) 与 BTC 有时间差。

---

## XAU Surge Short — Cross-Asset Risk-Off

**Signal:** XAU 1H > +1% → 做空 BTC 4H, 持有 5 bars
**Mechanism:** 黄金急涨 = 避险情绪升温 → 风险资产 (BTC) 承压
**Status:** Candidate

**Year-by-Year:**
| Year | Ret% | MDD | PF | WR | Trades |
|------|------|-----|-----|-----|--------|
| 2023 | -2.9% | -6.3% | 0.00 | 0% | 1 |
| 2024 | +2.2% | -4.5% | 4.12 | 75% | 4 |
| 2025 | +9.2% | -13.1% | 2.23 | 75% | 12 |
| 2026 | +20.7% | -27.8% | 1.80 | 46% | 13 |

**Caveat:** 2023 年仅 1 笔交易。2024-2026 稳定正收益。

---

## BTC Panic Reversal (OI/FR) — Mean Reversion (Event)

**Signal:** 6h return < -5% & 24h OI Change < -8% (or Funding < 0.0001) → 做多, 持有 72h
**Mechanism:** 暴跌触发杠杆多头强制平仓踩踏，持仓量（OI）骤降释放抛压，带来高胜率真空反弹。
**Status:** **Candidate (Sniper)**

**Year-by-Year (OI Change < -8%, holding=72h, no SL, TP=8%):**
| Year | Ret% | MDD | PF | WR | Trades |
|------|------|-----|-----|-----|--------|
| 2022 | -5.0% | -10.0% | 0.40 | 29% | 7 |
| 2023 | +4.8% | -2.1% | inf | 86% | 7 |
| 2024 | +5.4% | -4.4% | 5.30 | 81% | 16 |
| 2025 | +2.9% | -1.5% | inf | 100% | 4 |
| 2026 | +5.6% | -2.7% | inf | 100% | 6 |

**Audit:** 独立性高，与现有因子无相关性。爆仓去杠杆提供极高爆破胜率（WR 77.5%，PF 3.68）。因低频而单币 Sharpe 偏低，适合作为风控增益滤网或多币种池联合运行。

---

## 已归档

| Alpha | Type | 原因 |
|-------|------|------|
| FNG Momentum | Sentiment | Look-ahead bias, shift(1) 后 -78.7% |
| ret_6h+FNG Combo | Multi-Factor | FNG 拉低 ret_6h, 2021 年 -80% |
| AAVE BTC Recovery | Cross Asset | 审计失败, -44%, PF=0.42 |
| BTCTrend MA20/100 | Trend | Signal Test FAIL |
| Regime v1/v2 | Volatility | ANOVA 不显著 |
| ETH/SOL/OP Rotation | Flow | 同步跌, 反弹不可交易 |
| Vol_48 SPCX | Volatility | IC 高但 Prototype FAIL |
