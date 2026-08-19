# Quant Research Protocol v1.0

所有新因子必须通过此协议才能进入 factor_library/。
不因数据量少而降低标准。

---

## 七层验证

```
Layer 1: Predictive     → Feature 有没有预测能力?
Layer 2: Statistical    → Alpha 会不会只是随机?
Layer 3: Probabilistic  → 如果继续交易，会发生什么?
Layer 4: Economic       → 统计显著 ≠ 赚钱，扣成本后呢?
Layer 5: Mechanism      → 为什么这个规律存在?
Layer 6: Robustness     → 有没有过拟合?
Layer 7: Production     → 实盘验证
```

---

## Layer 1: Predictive Validation（预测能力）

回答: Feature 有没有预测能力？

**Continuous Alpha (ret_6h, RSI, Momentum):**
- Spearman IC, p-value
- Rank IC
- Information Ratio
- Year Stability (跨年方向一致率 ≥ 70%)
- IC Decay (衰减窗口)
- Permutation Test (1000 次)
- Random Baseline
- Correlation Matrix (与已有因子 |r| < 0.7)
- PASS: IC p < 0.05 + 年度一致率 ≥ 70% + 置换检验通过

**Event/Conditional Alpha (FOMO, BTC Crash, Funding):**
- Conditional IC (只在触发条件下计算, 非全样本)
- Event Stability (触发后正收益率 ≥ 55%)
- Yearly Stability (年度正收益率 ≥ 70%)
- Permutation Test (打乱事件顺序)
- Event Count (每窗口 ≥ 15 事件)
- Correlation Matrix (与已有因子 |r| < 0.7)
- PASS: Conditional IC p < 0.05 或 年度一致率 ≥ 70% + 事件正收益率 > 52%

工具: `research/tests/run_pipeline.py`, `feature_scanner.py`, `stat_validation.py`

注意: Event Alpha 的 IC 测试必须用条件 IC (只算触发后的相关性), 不能用全样本 IC

---

## Layer 2: Statistical Validation（数理统计）

回答: Alpha 会不会只是随机？

测试项:
- Student t-test / Welch t-test
- Bootstrap 95% CI (10000 次重采样)
- KS Test
- Mann-Whitney U 检验
- Wilcoxon 符号秩检验
- 似然比检验 (Likelihood Ratio)
- 贝叶斯后验 (Beta-Binomial)

工具: `research/tests/stat_validation.py`

PASS: 5/7 检验通过 (p < 0.05)

---

## Layer 3: Probabilistic Validation（概率论）

回答: 如果继续交易，会发生什么？

测试项:
- 条件概率 P(涨|触发) vs 基准率
- 贝叶斯更新 (先验 → 后验)
- 期望值 E[收益]
- 盈亏比
- 蒙特卡洛模拟 (条件 > 随机 概率)
- Kelly 最优仓位

工具: `research/tests/stat_validation.py`

PASS: P(涨|触发) > 基准率 + 蒙特卡洛 > 95%

---

## Layer 4: Economic Validation（经济意义）

回答: 统计显著 ≠ 赚钱，扣成本后呢？

测试项:
- Expectancy > 0
- Profit Factor > 1.1
- Sharpe Ratio
- Sortino Ratio
- Max Drawdown
- Turnover (交易频率)
- Transaction Cost Impact
- Capacity (资金容量)

工具: `backtest/engine.py` (SLTPEngine)

PASS: E > 0 + PF > 1.1 + MDD < 30%

---

## Layer 5: Mechanism Validation（机制）

回答: 为什么这个规律存在？

要求:
- 写出 Hypothesis (不是 Truth，以后可改)
- 与 Alpha Card 分离 (Signal ≠ Mechanism)
- 机制推翻时改解释，不改信号

Mechanism Confidence 评分 (1-5★):
- ✓ 统计结果
- ✓ 经济直觉
- ✓ 长历史
- ✓ 多周期验证
- ✓ 跨市场确认

工具: `research/MECHANISM_LIBRARY.md`

---

## Layer 6: Robustness（稳健性）

回答: 有没有过拟合？

**Continuous Alpha (ret_6h, RSI, Momentum):**
- Walk-Forward (1yr IS + 1yr OOS)
- 参数敏感性 (阈值 ±0.2%, 持有 ±2h)
- Cross Validation
- Stable Plateau (邻近参数都盈利)
- PASS: Walk-Forward ≥ 60% OOS 正收益

**Event Alpha (BTC Crash, FOMC, ETF):**
- Event Bootstrap (10000 次重采样)
- Leave-One-Event-Out
- Event Density (最少 30 事件/窗口)
- Event-based Walk-Forward (非 time-based)
- PASS: Bootstrap 95% CI 不含 0 + LOO ≥ 60% 正

工具: `validators/event/event_bootstrap.py`, `validators/continuous/`

注意: Event Alpha 不适用 time-based Walk-Forward (事件稀疏导致窗口内信号不足)

---

## Layer 7: Production（生产）

步骤:
1. Shadow (服务器实时验证 7-30 天)
2. 小资金实盘 (1-3 个月)
3. 逐步加仓
4. Decay Monitor (持续监控)

PASS: Shadow 信号一致 + 小资金正收益

---

## 状态定义

```
Idea               → 提出假设
Research           → Feature 完成，进入 Layer 1
Research Candidate → Layer 1-3 全部通过
Candidate          → Layer 1-6 全部通过
Shadow             → Layer 7a 开始
Production         → Layer 7b-d
Monitoring         → 持续监控
Decayed            → Alpha 衰减
Archived           → 失败或退役
```

---

## 学习集成

每学一个数学知识点，写一个验证器:

| 知识点 | 验证器 |
|--------|--------|
| 条件概率 | `conditional_probability.py` (已集成) |
| 贝叶斯 | `bayesian_validation.py` (已集成) |
| Bootstrap | `bootstrap.py` (已集成) |
| 似然比 | `likelihood_ratio.py` (已集成) |
| Mann-Whitney | `mann_whitney.py` (已集成) |
| t-test | `t_test.py` (已集成) |
| KS 检验 | `ks_test.py` (待添加) |
| Kelly 公式 | `kelly.py` (待添加) |

工具: `research/tests/stat_validation.py`
