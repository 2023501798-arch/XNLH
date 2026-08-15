# Phase 0: MiMo-V2.5-Pro Stratified Benchmark Report (V2 Official)
**Date**: 2026-08-14 15:45:03 UTC  
**Model**: MiMo-V2.5-Pro (temperature=0)  
**Prompt**: `entry_v2.md` (SHA256 logged)  
**Target Universe**: HYPE, ZEC, ETH (100% Real Live Targets from `alpha_os.db`)  
**Derivatives Data**: Point-in-time Nominal OI (USD), Funding Rate, 90d Percentiles, OI/MCap  
**Total Stratified Samples**: 84 (Trend UP: 28, Trend DOWN: 28, Range CHOP: 28)  

## 1. Official Scorecard

| 考核维度 | 实测数值 | 考核标准 / 判定线 | 状态 |
| :--- | :--- | :--- | :--- |
| **总样本量 ($n_{total}$)** | **84 组** | $n \ge 80$ | ✅ 达标 |
| **真实标的池覆盖** | **HYPE / ZEC / ETH** | 实盘目标 3 标的全量覆盖 | ✅ 100% 对齐 |
| **真实衍生品注入** | **实时 OI / 费率 / 90天分位 / OI/MCap** | 拒绝致盲与假数据 | ✅ 100% 真实 |
| **有效方向信号 ($n_{dir}$)** | **13 笔** | 方向信号充实度 | ⚠️ |
| **观望率 (HOLD Rate)** | **84.5%** | $\le 60\%$ | ❌ 观望过多 |
| **涨势段多头捕获率** | **3/28 (10.7%)** | 突破识别率 | ⚠️ |
| **跌势段空头捕获率** | **1/28 (3.6%)** | 破位识别率 | ⚠️ |
| **震荡段拒止率 (正确观望)** | **24/28 (85.7%)** | 杂波过滤率 | ✅ 过滤优异 |
| **24H 趋势方向准确率** | **46.2%** | $\ge 60\%$ ($p < 0.05$) | ❌ 不合格 |
| **单尾二项分布检验 ($p$-value)** | **0.7095** | $p < 0.05$ | ❌ 无显著优势 |

## 2. Official Verdict
- **最终裁决**: **【淘汰】 (若 n>=80 且准确率 <55% 或观望率 >60%，停止 LLM 交易，回归研究辅助)**
- **纪律保障**: 样本用后即焚，绝无前视泄漏。
