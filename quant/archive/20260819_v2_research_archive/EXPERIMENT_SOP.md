# XNLH Quantitative Research Experiment Standard Operating Procedure (SOP)

> Purpose: Institutional Experiment Tracking & Parameter Change Control Protocol

---

## 策略修改四步法 (Rule A ~ D)

在对任何策略代码、参数（如止盈、止损、阈值、Lookback 窗口、因子权重）进行变动之前，必须严格遵循以下标准研发流程：

### Rule A: 提出假说 (Hypothesis.md)
在 `research/experiments/EXP_XXX/Hypothesis.md` 中记录：
1. **背景与动机**：基于什么市场观察或数据证据提出变动？
2. **待检验假设**：例如：“将 ZEC 的止盈从 5% 调整至 4%，能够将震荡期 Profit Factor 从 2.1 提升至 2.5”。
3. **预期失败判定**：如果 Expectancy 降幅 > 0.1% 或最大回撤增加 > 1%，直接判定实验失败。

### Rule B: 实施变动
- 在独立的 git 分支或受控测试代码中修改参数。

### Rule C: 自动化回测与对账
- 运行 `backtest/engine.py` 及全量期望对比工具 `analysis/generate_research_tearsheet.py`。

### Rule D: 归档实验结果 (Result.md)
在 `research/experiments/EXP_XXX/Result.md` 中记录：
1. **实验数据对比**：变动前后的 WR, Expectancy $E(X)$, PF, MDD 核心指标矩阵。
2. **最终结论**：`PASSED (采纳改动)` 或 `FAILED (废弃假设，恢复原代码)`。

---

> **无 Hypothesis.md 归档，严禁任何代码参数改动。**
