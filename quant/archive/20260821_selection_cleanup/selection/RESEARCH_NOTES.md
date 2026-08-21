# Selection 研究笔记

> 2026-08-21 | MomentumSelector 发现 + 事前验证 + 工程化 + 滚动盲测回测

## 核心发现

### FinalScore 单期排序 = 无效

单期 FinalScore 排序选 Top 5, 16 个评估日:
- 总 PnL = **-23.07%** (亏损)
- 交易笔数 = 489
- 每笔均值 = -0.047%
- Selection 命中率 = 8/16 = 50% (跟抛硬币一样)
- 16 期涉及 40 个不同标的 — 排名极不稳定

### 动量选股 (正期望次数 × 平均Exp) = 有效

用截至 T 日的历史正期望次数排序选 Top 5, 16 个评估日:
- 总 PnL = **+563.49%** (盈利)
- 交易笔数 = 441
- 每笔均值 = **+1.278%**
- 盈利评估日 = **14/16 (88%)**
- Alpha = +1.385% per trade (vs 全部等权 -0.107%)

### 标的收敛过程

系统从分散逐渐收敛到最强标的:
```
5/05: PAYP/AVGO/CRCL/HOOD/TSLA  → +25% (第一代)
5/19: USAR/COIN/HOOD/EWY/PAYP   → +51%
5/26: SOXL 首次入选              → +46%
6/09: NBIS 首次入选              → +64%
6/23: WDC 首次入选               → +93% (最佳期)
7/28: SNDK+MRVL 首次同时入选     → +40%
8/11: SOXL/NBIS/WDC/USAR/SNDK   → -15% (唯一亏损, 市场突变)
```

## 完整对比表

| 策略 | 总 PnL | 交易笔数 | 每笔均值 | 说明 |
|------|--------|---------|---------|------|
| **MomentumSelector (事前选)** | **+563%** | 441 | **+1.278%** | 正期望次数选 Top 5 |
| SOXL 组合 (事后选) | +449% | 374 | +1.202% | 事后已知最强 5 个 |
| Bottom 5 (最差) | +0.86% | 459 | +0.002% | WEAK 标的几乎零 |
| 动态 Top 1 (每周换) | -14.50% | 99 | -0.146% | 单期最强 |
| 动态 Top 5 by FinalScore | -23.07% | 489 | -0.047% | 单期分数排序 |
| 4/28 Top 5 固定不换 | -123.50% | 508 | -0.243% | 首期选的太差 |
| 全部标的 (基准) | -864.69% | 8056 | -0.107% | v2.0 整体亏 |

## 滚动盲测回测 (Top 10, SLTPEngine 标准, 复利)

### 方法

- 数据源: `prediction_validation_expanded.csv` (16 评估日, 4/28~8/11, 每周一次)
- 每期用 T 日前所有评估数据, 按"正期望次数 × 平均 Exp"排序选 Top 10
- 回测窗口: T~T+7 天, SLTPEngine v2.0 (SL 3%, Trail 1.5%, TP 15%, max_hold 3h)
- 账户: 500U 起始, 10 标的等权 (10% each), 2x 杠杆
- 复利拼接: 每周权益 = 上周终值 × (1 + 本周组合收益率)

### 结果

| 指标 | 数值 |
|------|------|
| 起始本金 | 500.00U |
| **终值** | **757.72U** |
| **总盈亏** | **+257.72U** |
| **总收益率** | **+51.54%** |
| 年化收益 | +324.21% |
| **MDD** | **-5.24%** |
| Sharpe | 11.210 |
| Calmar | 61.86 |
| 盈利/亏损周 | **13/2** |
| 平均周收益 | +2.86% |
| 最佳周 | +9.65% (6/30) |
| 最差周 | -2.20% (8/11) |
| 总交易 | 565 笔 |
| 涉及标的 | 38 个 |

### 标的更换轨迹

```
期 2 (5/05): AAPL/AVGO/BABA/CRCL/HOOD/META/MSFT/MU/PAYP/TSLA     → +0.98%
期 3 (5/12): AAPL/AVGO/BABA/COIN/HOOD/MU/PAYP/TSLA +新进3       → +1.11%
期 4 (5/19): AMD/AVGO/BABA/EWY/HOOD/NVDA/PAYP/USAR/QCOM +新进3  → -0.61%
期 5 (5/26): AMD/COIN/EWJ/EWY/FLNC/HD/HOOD/USAR/QCOM/SOXL +新进3 → +4.11%
期 6 (6/02): AMD/COIN/EWY/HOOD/ORCL/PAYP/USAR +新进2             → +4.70%
期 7 (6/09): ARM/BE/COHR/EWY/MRVL/NBIS/SOXL/USAR/COIN +新进3     → +7.93%
期 8 (6/16): AMD/COHR/EWY/PAYP/SOXL/USAR/WDC +新进2              → +0.39%
期 9 (6/23): BE/COIN/EWY/HOOD/ORCL/RIVN/SNDK/SOXL/USAR/WDC +新进3 → +4.23%
期10 (6/30): AXTI/BE/COIN/EWY/HOOD/KORU/ORCL/PAYP/SOXL/USAR +新进3 → +9.65%
期11 (7/07): EWY/MVLL/ORCL/RIVN/SNDK/SOXL/USAR/WDC +新进3        → +0.02%
期12 (7/14): EWY/MRVL/MVLL/NBIS/ORCL/SOXL/USAR/WDC (无变更)       → +6.09%
期13 (7/21): AXTI/EWY/MRVL/MVLL/NBIS/ORCL/SNDK/SNXX/SOXL/USAR +新进2 → +2.14%
期14 (7/28): BE/EWY/MRVL/MUU/MVLL/NBIS/SNDK/SNXX/SOXL/USAR +新进1 → +2.49%
期15 (8/04): EWY/MRVL/MVLL/NBIS/SNDK/SNXX/SOXL/SOXS/USAR/WDC +新进1 → +1.84%
期16 (8/11): ARM/EWY/MRVL/MVLL/NBIS/SNDK/SNXX/SOXL/USAR/WDC +新进2 → -2.20%
```

### 标的使用频率 (收敛性)

| 标的 | 使用次数 | 平均收益% |
|------|---------|----------|
| **USAR** | 13 | +2.27% |
| **EWY** | 12 | +2.43% |
| **SOXL** | 12 | +4.52% |
| **NBIS** | 10 | +4.28% |
| **WDC** | 9 | +4.44% |
| **SNDK** | 7 | +4.75% |
| PAYP | 6 | +5.58% |
| HOOD | 6 | +3.50% |
| MRVL | 6 | +1.42% |
| BE | 6 | +4.81% |
| MVLL | 6 | +1.90% |

## 关键洞察

1. **+449% 不是因为"不换", 是因为"选对了标的"**
   - 4/28 选的 Top 5 固定不换 = -123%
   - SOXL 组合固定不换 = +449%
   - 差异完全来自选了什么标的

2. **不是"事后选股"** — MomentumSelector 每期只用 T 日及之前的数据
   - 16 期 14 期盈利
   - 标的自动从分散收敛到最强
   - 不需要事先告诉系统哪些标的好

3. **SOXL/NBIS/WDC/SNDK/MRVL 有结构性正期望**
   - SOXL: 11/13 次正期望, 平均 +1.72%
   - NBIS: 7/11 次正期望, 平均 +2.04%
   - WDC: 10/11 次正期望, 平均 +1.28%
   - 这些不是运气, 是 v2.0 策略在这些标的上确实有 Edge

4. **去掉 Cluster Exposure 约束**
   - 用户决策: 市场资金集中某方向 = 信号, 不应人为压制
   - SOXL/NBIS/WDC/SNDK/MRVL 中 4 个是 AI_SEMI 簇
   - 如果限制 max_per_cluster=2, 就选不出这个组合
   - config.py 已改: max_per_cluster=99, cluster_strict=False

5. **滚动盲测确认: Top 10 复利组合 MDD 仅 -5.24%**
   - 15 周连续复利, 13 周盈利, 最大亏损周 -2.20%
   - 38 个标的上过池子, 但核心 5 个 (USAR/EWY/SOXL/NBIS/WDC) 逐渐稳定
   - 第一期 (4/28) 无足够评估数据, 从第二期 (5/05) 开始
   - 标的更换频率: 平均每期换 2~3 个, 逐渐收敛

## 工程化

### 核心模块
- `quant/universe/momentum_selector.py` — 动量选股引擎
  - `compute_momentum_score(symbol, eval_date)` → 正期望次数 × 平均 Exp
  - `select_production_pool(eval_date, pool_size)` → Top N 生产池
  - `select_shadow_pool(eval_date)` → Shadow 池 (新标的积累数据)
  - `run_momentum_selection(eval_date)` → 完整选股流程

### 配置 (config.py)
- `production_pool_size`: 10 (Top 10)
- `max_per_cluster`: 99 (不限制)
- `cluster_strict`: False (不强制)
- `momentum_min_evals`: 2 (至少 2 次评估才能入选)
- `momentum_pool_size`: 5

### 选股逻辑 (已确认有效, 保留)

```
每期 T 日:
  1. 读取 asset_scores 表, 取 eval_date <= T 的所有历史评估
  2. 按标的分组, 统计:
     - n_evals = 总评估次数
     - n_positive = 正期望次数 (expectancy > 0)
     - avg_exp = 平均期望值
     - momentum_score = n_positive × avg_exp
  3. 过滤: n_evals >= momentum_min_evals (2)
  4. 按 momentum_score 降序排序
  5. 取 Top N (production_pool_size) 作为生产池
  6. 在 T~T+N 天窗口用 v2.0 SLTPEngine 回测
  7. 下一期 T+7 重新选股, 标的可能更换
  8. 复利拼接所有期 = 总账户曲线
```

### 验证脚本
- `quant/universe/_rolling_blind_test.py` — 滚动盲测回测 (15 期, 复利拼接)
- `quant/universe/_single_backtest.py` — 单标的回测 (50U, 不复利)
- `quant/universe/_compound_backtest.py` — 固定组合复利回测 (10 标的等权)

## 验证结果

```
MomentumSelector 16 期事前验证 (Top 5):
  PnL = +563.49% | Trades = 441 | Avg = +1.278% | WIN = 14/16
  Alpha vs 全部等权 = +1.385% per trade
  ✅ 可复现, ✅ 无数据泄露, ✅ 事前可用

滚动盲测回测 (Top 10, SLTPEngine, 复利):
  500U → 757.72U (+51.54%) | MDD = -5.24% | Sharpe = 11.21
  13/15 周盈利 | 565 笔交易 | 38 个标的上过池子
  ✅ 标的自动更换, ✅ 核心标的收敛, ✅ 风险极低
```

## 下一步

- [ ] 用 universe.db 真实数据跑 `run_momentum_selection()` 确认生产环境输出
- [ ] 补全 `rolling_eval` 表的历史评估数据 (目前只有 3 个评估日, 需要补到 16 个)
- [ ] 观察 SOXL/NBIS/WDC/SNDK/MRVL 在实盘 v2.0 引擎中的表现
- [ ] 积累更多评估日数据, 确认 +1.278% per trade 的稳定性
- [ ] 考虑: 何时替换当前实盘 SNDK+SPCX 为 MomentumSelector 选出的 Top 10
- [ ] 考虑: 每周评估 + 标的更换的自动化 pipeline
