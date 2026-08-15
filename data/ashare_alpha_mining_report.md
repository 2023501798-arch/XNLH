# A-Share Alpha Factor Mining Report (A股多因子挖掘报告)

- **生成时间**: 2026-08-15 01:28:36 UTC
- **股票池**: CSI300 (47 只标的，DuckDB 本地存储)
- **数据区间**: 2023-01-03 至 2026-08-14 (前复权日线，包含价格、成交量、金额、换手率)
- **评估标准**: |Rank IC| $\ge 0.03$, |Rank ICIR| $\ge 0.50$, IC 胜率 $\ge 55\%$

---

## 1. 因子评估排行榜 (Factor Scorecard)

| 因子名称 | 类别 | Rank IC | Rank ICIR | IC 胜率 | 多空年化利差 | 单调性 | 状态 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `A_Reversal_5D` | Classical Benchmark | **+0.0319** | **+2.16** | 58.1% |  +8.9% | +0.60 | ✅ **CANDIDATE** |
| `A_Turnover_ZScore_20` | Classical Benchmark | **-0.0158** | **-1.31** | 55.3% | +20.7% | +0.40 | ❌ REJECT |
| `A_Amihud_Illiquidity` | Classical Benchmark | **+0.0172** | **+1.39** | 52.1% | +14.1% | +0.50 | ❌ REJECT |
| `A_Price_Vol_Divergence_20` | Classical Benchmark | **+0.0005** | **+0.04** | 48.5% | +20.6% | +0.20 | ❌ REJECT |

---

## 2. 因子详细定义与金融逻辑

### A_Reversal_5D (Classical Benchmark)
- **公式**: `sub(open, close)`
- **金融假设**: Short-term 5-day price reversal due to retail overreaction in A-shares.
- **截面 Rank IC**: +0.0319 | **Rank ICIR**: +2.16 | **IC 胜率**: 58.1%
- **多空年化收益差**:  +8.9% | **单调性相关系数**: +0.60
- **分层收益 (Q1~Q5 年化)**: `{"Q1": 0.18, "Q2": 0.15, "Q3": 0.12, "Q4": 0.2, "Q5": 0.21}`

### A_Turnover_ZScore_20 (Classical Benchmark)
- **公式**: `zscore(turnover, 20)`
- **金融假设**: Unusually high turnover indicates retail chasing and impending exhaustion.
- **截面 Rank IC**: -0.0158 | **Rank ICIR**: -1.31 | **IC 胜率**: 55.3%
- **多空年化收益差**: +20.7% | **单调性相关系数**: +0.40
- **分层收益 (Q1~Q5 年化)**: `{"Q1": 0.13, "Q2": 0.16, "Q3": 0.18, "Q4": 0.12, "Q5": 0.22}`

### A_Amihud_Illiquidity (Classical Benchmark)
- **公式**: `div(abs(ret_1d), turnover)`
- **金融假设**: Stocks with higher price impact per unit volume exhibit liquidity premium.
- **截面 Rank IC**: +0.0172 | **Rank ICIR**: +1.39 | **IC 胜率**: 52.1%
- **多空年化收益差**: +14.1% | **单调性相关系数**: +0.50
- **分层收益 (Q1~Q5 年化)**: `{"Q1": 0.14, "Q2": 0.17, "Q3": 0.22, "Q4": 0.15, "Q5": 0.19}`

### A_Price_Vol_Divergence_20 (Classical Benchmark)
- **公式**: `sub(ts_rank(close, 20), ts_rank(volume, 20))`
- **金融假设**: Price momentum not confirmed by volume indicates weak trend.
- **截面 Rank IC**: +0.0005 | **Rank ICIR**: +0.04 | **IC 胜率**: 48.5%
- **多空年化收益差**: +20.6% | **单调性相关系数**: +0.20
- **分层收益 (Q1~Q5 年化)**: `{"Q1": 0.09, "Q2": 0.2, "Q3": 0.2, "Q4": 0.15, "Q5": 0.18}`


---

## 3. 架构与实盘对接路径
1. **因子入库**: 达标的 Candidate 因子自动记录至 `quant/research/ALPHA_REGISTRY.md`；
2. **多因子合成**: 通过 `correlation_cluster.py` 筛选低相关性因子，加权合成综合选股评分；
3. **实盘挂单**: 每日收盘后生成 Top 10% 目标持仓清单，对接 MiniQMT 自动化执行。
