# Alpha Research Pipeline

所有新因子必须通过完整流程才能进入 factor_library/。
**不因数据量少而降低标准。**

---

## 两阶段流程

### Phase 1: Discovery Pipeline (探索)

新因子刚发现时走这个。

```
Idea → Feature → IC → Random Baseline → Correlation → Prototype
```

全部 PASS → 状态: **Research Candidate** (值得继续收集证据)

### Phase 2: Validation Pipeline (验证)

数据够了以后再跑。

```
Research Candidate → Year Stability → Walk Forward → Sensitivity → Shadow → Production
```

---

## 状态定义

```
Idea              → 提出假设，尚未编码
Research          → Feature 编码完成，进入 Discovery Pipeline
Research Candidate → Discovery Pipeline 全部通过
Candidate         → Validation Pipeline 通过 (N>50, 多周期)
Shadow            → 服务器实时验证 7-30 天
Production        → 实盘运行
Monitoring        → 持续监控
Decayed           → Alpha 衰减
Archived          → 失败或退役
```

---

## Discovery Pipeline 详细

### Layer 1: Idea
输出: `research/ideas/{factor_name}.md`
- 市场假设 (一句话)
- 为什么可能存在
- 预期方向

### Layer 2: Feature
输出: `research/features/{factor_name}.py`
- 一个 Feature = 一个明确可解释的市场现象
- 必须有 `compute_all(df) → DataFrame` 接口

### Layer 3: IC Test
- Spearman IC, p-value
- PASS: p < 0.05

### Layer 4: Random Baseline
- 1000 次置换检验
- PASS: 真实 IC 在随机 95% CI 之外

### Layer 5: Correlation
- 与已有因子的相关性
- PASS: 与核心因子 |r| < 0.7

### Layer 6: Prototype
- 极简策略: entry + hold + exit
- 不加 ATR/EMA/RSI/止损/止盈
- 加 fee + slippage + funding
- PASS: Expectancy > 0, PF > 1.1, N > 10

### Layer 7: 数理统计验证 (Stat Validation)
工具: `research/tests/stat_validation.py`
- 条件概率 P(涨|触发) > 50% (95% CI 下界 > 50%)
- 贝叶斯后验 > 50%
- 似然比检验 p < 0.05
- Wilcoxon 非参数检验 p < 0.05
- Mann-Whitney U 检验 p < 0.05
- 效应量 Cohen's d
- 蒙特卡洛模拟 (条件 > 随机 概率 > 95%)
- 统计功效 (样本量是否充足)
- PASS: 5/7 检验通过 + 功效充足

---

## Validation Pipeline 详细

### Year Stability
- 跨年方向一致率 ≥ 70%
- 数据不足时跳过，标记 "待验证"

### Walk-Forward
- 1yr IS + 1yr OOS, 滑动 6mo
- ≥60% OOS 窗口正收益

### Sensitivity
- 阈值 ±0.2%, 持有 ±2h
- 邻近参数全部正期望

### Shadow
- 服务器实时验证 7-30 天
- 信号频率与回测一致 (±20%)

### Production
- 小资金实盘
- 逐步加仓

---

## 条件 Alpha 特殊处理

条件 alpha (如资金轮动) 不适用标准 IC 测试。

验证方式:
1. 条件触发的统计显著性 (t-test)
2. 样本量要求: N > 30 次触发
3. 跨周期验证

---

## 文件结构

```
factor_library/
├── {factor_name}/
│   ├── alpha_card.yaml    # Alpha 卡 (含 Mechanism Confidence)
│   ├── report.md          # 验证报告
│   └── prototype.py       # 原型策略

research/
├── ideas/                 # 假设
├── features/              # Feature 计算
├── tests/                 # 验证脚本
├── prototype/             # 原型策略
├── MECHANISM_LIBRARY.md   # 市场机制库
├── RESEARCH_LOG.md        # 研究日志
├── ALPHA_REGISTRY.md      # 因子总表
└── PIPELINE.md            # 本文件
```
