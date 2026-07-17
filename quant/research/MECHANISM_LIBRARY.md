# Mechanism Library

找市场机制，不是找指标。指标只是机制的一个表达。

---

## 1. Mean Reversion (均值回归)

**机制:** 价格短期过度波动后回归均值

**已知表达:**
- BTC ret_6h → fwd 6h (IC=-0.043)
- SPCX ret_2h → fwd 2h (IC=-0.083)

**状态:** Candidate (BTC), Research (SPCX)

---

## 2. Trend Persistence (趋势持续)

**机制:** 强趋势短期内延续

**已知表达:**
- BTC ret_96h → fwd 96h (IC=+0.094)
- SPCX trend_20_100 → fwd 48h (IC=+0.208)

**状态:** Research (跨年不稳定)

---

## 3. Capital Rotation (资金轮动)

**机制:** 资金从一个资产流出，流入另一个资产

**已知表达:**

### 3a. SPCX 投机轮动
- BTC crash → SPCX rebound (BTC<-2%, SPCX+2h: +1.36%, p=0.018)
- 交易所内资金切换，同一群交易者
- **Mechanism Confidence:** ⭐⭐☆☆☆ (N=6, 30天)

### 3b. AAVE 超跌反弹
- BTC crash → AAVE recovery (BTC<-2%, AAVE+4h: +0.44%, p=0.052)
- DeFi 清算机制: BTC 暴跌 → 链上清算 → AAVE 协议收入增加 → 价格支撑
- 不是"不跌"，是"跌了但恢复最快" (4-8h 维度)
- 2022-2025 年 AAVE-BTC 相关性 ≈ 0
- 2026 年相关性上升到 0.16 (alpha 可能衰减)
- **Mechanism Confidence:** ⭐⭐⭐⭐☆ (N=236, 5年, PF=1.46)

**市场全景:** SPCX IPO 吸血 → 全加密市场跌 → AAVE 最先恢复 (DeFi 基本面)

**替代假设:**
- AAVE 恢复是因为整个市场反弹，不是 AAVE 特有
- 2026 年相关性上升说明机制在变

**状态:** Research Candidate (AAVE), Research (SPCX)
- ✗ 长历史 (只有 30 天)
- ✗ 多周期验证
- ✗ 跨市场确认

**状态:** Research Candidate

---

## 4. Volatility Expansion (波动率扩张)

**机制:** 低波动后爆发行情

**已知表达:**
- SPCX vol_48 → fwd 96h (IC=-0.272) — IC 高但不能交易

**状态:** Research (IC 高但 Prototype 失败)

---

## 5. Liquidity Shock (流动性冲击)

**机制:** 大额订单造成价格短暂偏离

**已知表达:** 无

**状态:** Idea

---

## 6. Funding Crowding (资金费率拥挤)

**机制:** 极端 funding rate → 多空拥挤 → 反转

**已知表达:** 无 (有 fr_8h 数据，待研究)

**状态:** Idea

---

## 7. Cross-Market Momentum (跨市场动量)

**机制:** 一个市场领先另一个市场

**已知表达:**
- SPCX 与 BTC/ETH/QQQ/TSLA 同步相关 (0.26-0.29)
- 但没有领先/滞后关系

**状态:** Research (同期相关，无可交易延迟)

---

## 研究方向

| 方向 | 下一步 |
|------|--------|
| Mean Reversion | BTC ret_6h Shadow 验证中 |
| Capital Rotation | SPCX 数据积累，N>50 后重跑 Pipeline |
| Funding Crowding | 用 fr_8h 数据研究 |
| Liquidity Shock | 需要订单簿数据 |
