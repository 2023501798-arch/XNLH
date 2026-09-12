---
doc_id: MOD-009
title: 独立量化策略与因子研发沙盒
type: module
status: active
owner: quant-team
created_utc: 2026-09-09T00:00:00Z
updated_utc: 2026-09-11T06:42:00Z
supersedes: null
related:
  - quant/README.md
---

# XNLH 独立量化策略与因子研发沙盒 (Research Sandbox)

> **核心铁律**: 严禁拍脑袋、严禁过拟合、必须跨期走步检验、必须真实数据实证  
> **最后核验**: 2026-09-11 (已纠正 DEC-20260910-01 截面伪显著性问题)

---

## 🏛️ 一、定位与架构边界 (Decoupling & Boundaries)

为了防止任何未经验证的试验代码、假设逻辑或死循环破坏生产实盘稳定性，本项目确立严格的**单向依赖**架构边界：

```
      [quant.data] (只读) ──────┐
                                ▼
      [quant.backtest] ──► [quant.research] (独立研发沙盒)
                                │
      [FactorRegistry] ◄────────┘ (通过四道门禁后，插件化交付)
            ▲
            │ (完全隔离，严禁反向引用)
      [quant.trading] (生产实盘核心撮合与风控)
```

1. **单向依赖规则**:
   - `quant/research/` 可以只读引用 `quant.data`、`quant.backtest`、`quant.trading.factor_base`。
   - **生产实盘 (`quant/trading/`) 绝对禁止反向 `import quant.research` 的任何模块**。
2. **纯粹离线环境**:
   - 沙盒内所有脚本默认只读连接 SQLite 数据库（`mode=ro`），禁止任何对生产数据库（如 `trading_log.db`）的写操作。
   - 所有网络行情拉取必须先落库本地离线数据库后再行回测，杜绝在计算过程中夹杂网络 I/O 导致未来函数穿越。

---

## 🚦 二、量化因子准入四道硬门禁 (The Four Hard Gates)

任何新策略或候选因子在晋升为实盘因子（接入生产调度）前，必须依次跑通以下四道准入门禁：

| 门禁代号 | 门禁名称 | 核心指标与量化阈值 | 检验方法与工具 | 失败惩罚 |
|:---:|:---|:---|:---|:---|
| **Gate 1** | **信息系数门禁 (IC Gate)** | 1. 真实时序 Rank IC 均值 $\ge 0.03$<br>2. 时序 $IC\_IR = \frac{\text{Mean}(IC_t)}{\text{Std}(IC_t)} \ge 0.50$<br>3. 分组单调性 ($Q_5 - Q_1 > 0$)<br>*(注: 已按 DEC-20260910-01 废除 5 标的截面伪 t 统计量)* | `python quant/research/factor_lab.py --factor <name>` | 因子预测力不足，直接淘汰 |
| **Gate 2** | **滚动走步回测门禁 (OOS Gate)** | 1. 14 天滚动盲测年化 Sharpe $\ge 1.50$<br>2. 历史全期最大回撤 $\text{MDD} \le 12.0\%$<br>3. 样本外收益保留率 $\ge 70\%$<br>*(注: 需依赖 T-19 选股插件化解耦后支持独立驱动池)* | `python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14` | 过拟合历史行情，直接淘汰 |
| **Gate 3** | **低相关性对冲门禁 (Orthogonality)** | 与现有主力动量策略 (`dual_mode_1h`) 净值收益序列相关系数 $r < 0.30$ | `python quant/research/factor_lab.py --benchmark dual_mode_1h` | 属于同质化暴露，不予作为独立新因子引入 |
| **Gate 4** | **云端两周影子运行门禁 (Shadow Gate)** | 1. 零资金融资影子运行持续 14 天<br>2. 信号触发时间戳与 Bar 闭合对齐误差 $= 0$<br>3. 执行延迟 $< 500\text{ms}$，零崩溃/异常 | 云端 `AlphaEngine` 影子模式 (`SHADOW_MODE=true`) | 执行逻辑与实盘环境不兼容，打回修正 |

---

## 🔬 三、沙盒工具链说明 (Toolchain)

沙盒目录下提供标准化的研发工具，替代过去零散的临时脚本：

### 1. 标准因子分析实验室: `factor_lab.py`
量化研究员的第一站。提供纯粹的因子预测力、分层收益、换手率衰减及相关性检验。
```bash
# 评估某个注册因子的 IC、IR、分层单调性与基准相关性
python quant/research/factor_lab.py --factor template_momentum --symbols ARM,MRVL,NBIS,SAMSUNG,SNDK

# 评估内置经典因子 (如 RSI 反转、波动率突破等)
python quant/research/factor_lab.py --factor rsi_14 --horizons 1,3,6,12 --quantiles 5

# 生成详细的因子研究 Markdown 报告
python quant/research/factor_lab.py --factor dual_mode_1h --report quant/reports/factor_dual_mode.md
```

### 2. 候选标的招募筛选器: `candidate_screener.py`
当需要对新币种/新股票进行美股相关性与策略适配性评估时使用（替代拍脑袋）。
```bash
python quant/research/candidate_screener.py NVDA --db quant/data/semiconductor_data.db
```

### 3. 三标的基准对照回测: `backtest_top3_1h.py`
用于快速验证 1H 动量机制在经典核心标的上的表现。
```bash
python quant/research/backtest_top3_1h.py
```

---

## 📋 四、从研发到生产标准流程 (Research to Live SOP)

```mermaid
graph TD
    A[1. 灵感与假设构建] --> B[2. Factor Lab 因子初筛]
    B -->|Gate 1: IC > 0.03 & IR > 0.5| C[3. 滚动盲测检验]
    B -->|未通过| X[放弃 / 重构假设]
    C -->|Gate 2: Sharpe > 1.5 & MDD < 12%| D[4. 低相关性对冲检验]
    C -->|未通过| X
    D -->|Gate 3: 与 dual_mode_1h 相关性 < 0.3| E[5. 插件化注册]
    D -->|未通过| X
    E --> F[6. 云端 14 天影子运行 Gate 4]
    F -->|零异常| G[7. 正式接入实盘轮换配置]
```

### 步骤详解:
1. **灵感与假设构建**: 明确 Alpha 的经济学逻辑（如：均值回归、订单薄失衡、高低频波动率溢价、资金费率套利）。严禁无逻辑的纯暴力数据挖掘。
2. **因子分析 (`factor_lab.py`)**: 运行 IC 分析与分层测试，验证不同前向预测周期 ($h=1, 3, 6, 12, 24$) 的 IC 衰减特征，必须跑通 **Gate 1** 与 **Gate 3**。
3. **走步回测 (`rolling_backtest.py`)**: 挂入 `rolling_backtest` 模拟历史滚动池切换与滑点手续费摩擦，必须跑通 **Gate 2**。
4. **插件化封装**:
   在 `quant/trading/factors/` 目录下新建 `my_new_factor.py`：
   ```python
   from trading.factor_base import BaseFactor, FactorRegistry
   from trading.models import AlphaSignal

   @FactorRegistry.register
   class MyNewFactor(BaseFactor):
       @property
       def name(self) -> str:
           return "my_new_factor"
       
       def compute_signal(self, symbol, ohlcv_df, params=None) -> AlphaSignal:
           # 纯函数计算，零 I/O
           ...
   ```
5. **影子运行 (Shadow Run)**: 在云端 `.env` 中添加影子监听，验证两个周期的真实执行表现，无误后方可正式切换。
