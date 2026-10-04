---
doc_id: MOD-015
title: XNLH 量化投研模块说明
type: module
status: active
owner: quant-team
created_utc: 2026-09-14T00:00:00Z
updated_utc: 2026-10-05T01:30:00Z
supersedes: null
related:
  - quant/docs/DECISIONS.md
  - quant/research/REGISTRY.md
---

# 量化投研模块 (`quant/research/`)

负责离线因子挖掘、IC 分析与市场状态画像。
所有历史子课题研报、探索工具与数据已收拢至 `archive/research/`。

---

## 1. 现役文件清单

| 文件 | 职责说明 | 运行与测试 |
| :--- | :--- | :--- |
| `factor_lab.py` | 因子计算、IC/IR 分析、前向收益衰减检验 | `python quant/research/factor_lab.py` |
| `regime_profiler.py` | 市场波动率与截面离散度画像分析 | `python quant/research/regime_profiler.py` |
| `REGISTRY.md` | 因子候选与淘汰登记册 | 只读台账 |

---

## 2. 研发纪律

1. **零前视偏置**：特征与信号计算严禁引用当前 bar 之后的数据。
2. **摩擦优先**：任何策略必须在扣除真实手续费 (1.15 bp) 与滑点 (1.5 bp) 后评估净收益。
3. **单向引用**：生产交易链路 (`quant/trading/`) 严禁反向依赖投研代码。
4. **临时排查唯一定点**：临时实验与验证脚本一律进 `scratch/`，随用随清，严禁在此目录散落未跟踪文件。
