# quant/backtest/ — 高保真永续合约回测引擎

> **版本定位**: 永续合约高保真仿真回测引擎，负责策略与因子的历史推演、无前视走步检验、滑点与动态费率核算及同源对账。  
> **核心铁律**: 回测逻辑必须与实盘执行逻辑在数学上完全等价；信号生成必须与实盘完全同源；严禁未来函数。

---

## 🏛️ 一、设计哲学与零前视防线

```
  K线历史数据 (t-1 根收盘) ──────► 信号生成器 (build_breakout_opening_signal / FactorRegistry)
                                              │
                                              ▼ (信号产生在 t-1 收盘)
                                ┌───────────────────────────┐
                                │   SLTPEngine (回测状态机)   │
                                └─────────────┬─────────────┘
                                              │
                      ┌───────────────────────┴───────────────────────┐
                      ▼                                               ▼
              开仓撮合 (t 开盘执行)                           生命周期管理 (出场状态机)
              - 检查前根信号 direction                         - 动态保本止损 (Plan C 1.5%)
              - 计入 Taker 手续费 + 滑点                      - 极值/固定硬止损 (3%)
              - 记录入场成本价 entry_price                     - 3h 超时平仓 / EOD 强制平仓
```

### 1. 严格无前视时钟对齐
- **信号计算**: $t$ 时刻的 Bar 开盘时，只能使用 $t-1$ 根及更早的历史 K 线。
- **开仓执行**: 策略在 $t-1$ Bar 收线时刻判定信号，回测引擎在 $t$ Bar 的 `open` 价格撮合成交。
- **出场判定**: 在持仓期间的每个 Bar，根据最高价 `high` 与最低价 `low` 判定是否触及止损价；若同一根 Bar 内同时触及止损与止盈，**强制按最不利原则（优先判止损）** 执行。

### 2. 全生命周期摩擦成本模型
- **手续费**: 区分 Maker / Taker 费率（**现役基准：Hyperliquid VIP0 Taker 0.0086% / Maker 0.0029%**；币安万 4 为历史口径），每笔开平仓全额扣除。
- **滑点模拟**: 支持固定 bps 滑点模型或点差模型。
- **资金费率**: 支持历史多空资金费率扣除，杜绝纸上收益失真。

---

## 📦 二、核心模块清单

| 模块文件 | 核心职责与设计说明 |
|:---|:---|
| **`pipeline/`** | **四阶段模块化管道回测引擎**：解耦抽象 `Universe`（选池）/ `Gate`（门禁）/ `Signal`（信号）/ `Exit`（出场）四阶段标准算子，提供实验台账持久化（`ExperimentStore` 至 `experiments.db`）。 |
| **`engine.py`** | `SLTPEngine` 核心仿真引擎：实现完整的持仓状态机、动态止损、跟踪止损、时间止损与账户收益曲线计算。 |
| **`presets.py`** | 策略参数唯一事实源：固化各版本策略的冻结超参数字典（如 `BREAKOUT_V20`）与 `PARAM_HASH` 指纹校验。 |
| **`portfolio_engine.py`** | 投资组合级回测器：模拟多资产在共享保证金池下的资金竞争、仓位配比与并发限制。 |

---

## 🔍 三、双端物理同源对账体系

为了确保回测数字不是“纸上富贵”，XNLH 建立了严格的三方对账工具链：

1. **实盘 vs 回测逐笔同源对账 (`compare_trades.py`)**:
   将实盘 `trading_log.db` 中的真实开平仓记录与回测引擎在相同 K 线下的推演结果按时间逐笔对齐，断言信号方向、入场点位与出场原因 100% 同源。
2. **Python vs Rust 双引擎对账 (`compare_rust_py.py`)**:
   对账 Python `SLTPEngine` 与纯 Rust 编写的 `sltp-engine`，验证两套实现的逐笔浮盈浮亏与净值曲线精确至小数点后第 4 位。

---

## 💻 四、标准操作命令

```bash
# 1. 运行模块化管道标准回测与消融对照
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/run_modular_backtest.py"
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/run_modular_backtest.py --gate passthrough"
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/run_modular_backtest.py --universe random"

# 2. 对指定标的执行单标的标准回测
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/backtest/backtest_cli.py --symbol SNDK"

# 3. 执行实盘与回测同源对账
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/compare_trades.py --limit 15"

# 4. 执行 Python 与 Rust 双引擎对账
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/compare_rust_py.py"
```

---

## 🚫 五、核心开发约束与禁止事项

1. **严禁在回测中复制或魔改信号逻辑**：回测计算信号必须严格调用 `signal_builder.py: build_breakout_opening_signal` 或标准 `BaseFactor` 插件，确保与生产绝对同源。
2. **严禁使用旧版本口径参数**：必须从 `presets.py` 导入冻结的 `BREAKOUT_V20` 参数事实源，严禁在回测脚本中自行声明临时参数字典。
3. **严禁单标的绩效直接外推为组合结论**：资产之间存在资金竞争与并发上限，组合级评估必须由 `portfolio_engine.py` 或 `rolling_backtest.py` 进行多资产联合模拟。

