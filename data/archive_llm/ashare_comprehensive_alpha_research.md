# A-Share Quantitative Alpha Research Report (A股多因子研究与挖掘终审报告)

- **评估日期**: 2026-08-15 01:39:14 UTC
- **标的池**: 沪深 300 样本池 (47 只标的，DuckDB 本地持久化)
- **数据周期**: 2023-01-03 至 2026-08-14 (前复权日线，包含开高低收、成交量、成交额、换手率)
- **准入门槛**: |Rank IC| $\ge 0.03$ 且 |Rank ICIR| $\ge 0.50$ 且 IC 胜率 $\ge 55\%$

---

## 1. 全量因子评估排行榜 (Scorecard)

| 因子名称 | 类别 | Rank IC | Rank ICIR | IC 胜率 | 多空年化利差 | 单调性 | 状态 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `A_Reversal_5D` | Classical Benchmark | **+0.0319** | **+2.16** | 58.1% |  +8.9% | +0.60 | ✅ **CANDIDATE** |
| `A_Turnover_ZScore_20` | Classical Benchmark | **-0.0158** | **-1.31** | 55.3% | +20.7% | +0.40 | ❌ REJECT |
| `A_Amihud_Illiquidity` | Classical Benchmark | **+0.0172** | **+1.39** | 52.1% | +14.1% | +0.50 | ❌ REJECT |
| `A_Price_Vol_Divergence_20` | Classical Benchmark | **+0.0005** | **+0.04** | 48.5% | +20.6% | +0.20 | ❌ REJECT |
| `A_Volatility_Squeeze_20` | Classical Benchmark | **+0.0125** | **+0.80** | 52.3% | -10.3% | -0.70 | ❌ REJECT |
| `A_Momentum_Acceleration_20` | Classical Benchmark | **-0.0158** | **-1.06** | 52.9% |  -1.1% | -0.30 | ❌ REJECT |

---

## 2. 因子详细定义与经济学假设

### A_Reversal_5D (Classical Benchmark)
- **数学表达式**: `sub(open, close)`
- **金融假设与经济学逻辑**: Short-term 5-day price reversal due to retail overreaction in A-shares.
- **截面指标**: Rank IC = **+0.0319** | Rank ICIR = **+2.16** | IC 胜率 = **58.1%**
- **分层多空收益 (Q1~Q5 年化)**: 多空年化利差 = ** +8.9%** | 单调性 = **+0.60**
- **五分位收益分布**: `{"Q1": 0.18, "Q2": 0.15, "Q3": 0.12, "Q4": 0.2, "Q5": 0.21}`

### A_Turnover_ZScore_20 (Classical Benchmark)
- **数学表达式**: `zscore(turnover, 20)`
- **金融假设与经济学逻辑**: Unusually high turnover indicates retail chasing and impending exhaustion.
- **截面指标**: Rank IC = **-0.0158** | Rank ICIR = **-1.31** | IC 胜率 = **55.3%**
- **分层多空收益 (Q1~Q5 年化)**: 多空年化利差 = **+20.7%** | 单调性 = **+0.40**
- **五分位收益分布**: `{"Q1": 0.13, "Q2": 0.16, "Q3": 0.18, "Q4": 0.12, "Q5": 0.22}`

### A_Amihud_Illiquidity (Classical Benchmark)
- **数学表达式**: `div(abs(ret_1d), turnover)`
- **金融假设与经济学逻辑**: Stocks with higher price impact per unit volume exhibit liquidity premium.
- **截面指标**: Rank IC = **+0.0172** | Rank ICIR = **+1.39** | IC 胜率 = **52.1%**
- **分层多空收益 (Q1~Q5 年化)**: 多空年化利差 = **+14.1%** | 单调性 = **+0.50**
- **五分位收益分布**: `{"Q1": 0.14, "Q2": 0.17, "Q3": 0.22, "Q4": 0.15, "Q5": 0.19}`

### A_Price_Vol_Divergence_20 (Classical Benchmark)
- **数学表达式**: `sub(ts_rank(close, 20), ts_rank(volume, 20))`
- **金融假设与经济学逻辑**: Price momentum not confirmed by volume indicates weak trend.
- **截面指标**: Rank IC = **+0.0005** | Rank ICIR = **+0.04** | IC 胜率 = **48.5%**
- **分层多空收益 (Q1~Q5 年化)**: 多空年化利差 = **+20.6%** | 单调性 = **+0.20**
- **五分位收益分布**: `{"Q1": 0.09, "Q2": 0.2, "Q3": 0.2, "Q4": 0.15, "Q5": 0.18}`

### A_Volatility_Squeeze_20 (Classical Benchmark)
- **数学表达式**: `sub(rstd(close, 5), rstd(close, 20))`
- **金融假设与经济学逻辑**: Narrowing historical volatility bands precede directional expansion.
- **截面指标**: Rank IC = **+0.0125** | Rank ICIR = **+0.80** | IC 胜率 = **52.3%**
- **分层多空收益 (Q1~Q5 年化)**: 多空年化利差 = **-10.3%** | 单调性 = **-0.70**
- **五分位收益分布**: `{"Q1": 0.2, "Q2": 0.17, "Q3": 0.16, "Q4": 0.12, "Q5": 0.16}`

### A_Momentum_Acceleration_20 (Classical Benchmark)
- **数学表达式**: `delta(delta(close, 5), 5)`
- **金融假设与经济学逻辑**: Second derivative of price momentum filters out mature/exhausting trends.
- **截面指标**: Rank IC = **-0.0158** | Rank ICIR = **-1.06** | IC 胜率 = **52.9%**
- **分层多空收益 (Q1~Q5 年化)**: 多空年化利差 = ** -1.1%** | 单调性 = **-0.30**
- **五分位收益分布**: `{"Q1": 0.19, "Q2": 0.16, "Q3": 0.17, "Q4": 0.13, "Q5": 0.19}`


---



---

## 4. A 股实盘落地与执行指南
1. **交易制度合规**:
   - 因子信号为**日频（1D）截面打分**，完全避开 T+1 无法日内回转的限制；
   - 投资组合采取 **Long-Only（纯多头）指数增强** 模式，买入综合评分最高的 Top 10% 股票（每日等权或市值加权持有）。
2. **摩擦成本控制**:
   - 设置最低调仓阈值（如当前持仓仍在 Top 15% 则不换仓），将单边年化换手率控制在 5~8 倍以内，印花税（0.05%）年化摩擦成本 $<0.4\%$。
3. **实盘接口对接**:
   - 每日 15:00 收盘后由 `ashare_deep_research.py` 自动计算次日调仓列表；
   - 次日 09:25 集合竞价通过 **MiniQMT** 自动化下单。
