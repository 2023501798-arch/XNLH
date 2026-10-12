# quant/backtest/ — 高保真永续合约回测引擎

> **版本定位**: 永续合约高保真仿真回测引擎，负责策略与因子的历史推演、无前视走步检验、滑点与动态费率核算及同源对账。
> **核心铁律**: 回测逻辑必须与实盘执行逻辑在数学上完全等价；信号生成必须与实盘完全同源；严禁未来函数。

---

## 🚀 一、主入口（跑一次回测只需要这一条）

```bash
wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && python quant/scripts/run_modular_backtest.py"
```

这一个命令完成：选池 → 门禁 → 信号 → 出场撮合 → 打印富看板报告 → 落库 `experiments.db`。
**不需要另写回测脚本。** 所有常用变化都通过命令行参数完成（见 §3）。

其他入口的分工：

| 入口 | 用途 | 何时用 |
|:---|:---|:---|
| **`quant/scripts/run_modular_backtest.py`** | **主入口**。四阶段算子管道回测 + 实验台账 + 报告 | 默认选择；消融对照、固定窗口复现、实验留痕都走它 |
| `quant/scripts/backtest_hl_baseline.py` | 单体基准脚本（+28.58% 正式基线的来源） | 复现正式基线锚点；日常已被主入口覆盖 |
| `quant/scripts/compare_trades.py` | 实盘 vs 回测逐笔同源对账 | 验证回测数字不是"纸上富贵" |
| `quant/scripts/compare_rust_py.py` | Python vs Rust 双引擎对账 | 验证两套实现逐笔一致 |
| Python API（`PipelineBacktestEngine`） | 自定义算子组合、嵌入研究流程 | CLI 参数覆盖不到的场景（见 §6） |

> **已失效、不要再用**：`quant/backtest/backtest_cli.py --symbol SNDK`。该文件不存在，
> 全仓无任何代码引用。单标的回测请用主入口 + `--universe static --symbols <CODE> --pool 1`。

---

## 🏛️ 二、设计哲学与零前视防线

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

## 📦 三、核心模块清单

| 模块文件 | 核心职责与设计说明 |
|:---|:---|
| **`pipeline/`** | **四阶段模块化管道回测引擎**：解耦抽象 `Universe`（选池）/ `Gate`（门禁）/ `Signal`（信号）/ `Exit`（出场）四阶段标准算子，提供实验台账持久化（`ExperimentStore` 至 `experiments.db`）。 |
| `engine.py` | `SLTPEngine` 核心仿真引擎：实现完整的持仓状态机、动态止损、跟踪止损、时间止损与账户收益曲线计算。 |
| `presets.py` | 策略参数唯一事实源：固化各版本策略的冻结超参数字典（如 `BREAKOUT_V20`）与 `PARAM_HASH` 指纹校验。 |
| `portfolio_engine.py` | 投资组合级回测器：模拟多资产在共享保证金池下的资金竞争、仓位配比与并发限制。 |

---

## ⚙️ 四、主入口参数全表

`python quant/scripts/run_modular_backtest.py --help` 可随时查。以下按用途分组。

### 算子选择（乐高式插拔）

| 参数 | 取值 | 默认 | 说明 |
|:---|:---|:---|:---|
| `--universe` | `momentum` / `random` / `atr` / `static` | `momentum` | 选池算子。`random` 需配 `--seed`；`static` 需配 `--symbols` |
| `--gate` | `breadth` / `passthrough` | `breadth` | 门禁算子。`passthrough` = 关门禁（消融对照） |
| `--signal` | `breakout` | `breakout` | 开仓信号算子（当前仅一种，见 §6） |
| `--exit` | `planc` | `planc` | 出场状态机算子（当前仅一种，见 §6） |
| `--backend` | `python` / `rust` | `python` | 出场撮合后端 |

### 回测设定

| 参数 | 类型 | 默认 | 说明 |
|:---|:---|:---|:---|
| `--start` / `--end` | 日期 `YYYY-MM-DD` | 不限 | **轮换日期筛选**（评估日上下限，含端点）。注意：实际回放区间比它长——每个评估日还会向前推进 `--forward-days` 天 |
| `--forward-days` | 天数 | `14` | 每个轮换期的前向窗口 |
| `--rotation-days` | 天数 | `14` | 轮换周期（与 `forward-days` 取较大值做防重叠过滤） |
| `--warmup-bars` | 根数 | `200` | 每期预热 K 线数（不足 50 根该标的跳过） |
| `--pool` | 个数 | `5` | 资产池大小 |
| `--capital` | 金额 | `500.0` | 初始本金 |
| `--seed` | 整数 | `42` | 随机选股种子（`--universe random` 用） |
| `--symbols` | 逗号分隔 | 空 | `--universe static` 时的标的列表，数量须等于 `--pool` 且不重复 |

### 门禁刷新（默认只按轮换日起点判定）

| 参数 | 类型 | 默认 | 说明 |
|:---|:---|:---|:---|
| `--gate-refresh-hours` | 小时 | 不设 | 期内门禁刷新间隔。**不设 = 仅轮换日起点判定一次** |
| `--gate-refresh-offset-hours` | 小时 | `0.0` | 相对 UTC 零点的刷新偏移，`7.25` = 07:15 |

### 数据路径（显式指定，避免误用默认路径）

| 参数 | 默认 | 说明 |
|:---|:---|:---|
| `--db-ohlcv` | `data/hyperliquid_1h.db` | 行情 SQLite（本地是指向 `alpha_os.db` 的软链） |
| `--db-alpha` | `data/alpha_os.db` | 门禁/选股行情 SQLite |
| `--db-universe` | `quant/universe/universe.db` | 选股评估记录 SQLite |
| `--experiment-db` | `data/experiments.db` | 实验台账 SQLite |

> **新 worktree 必须显式传这三个 `--db-*`**：`data/` 与 `quant/universe/universe.db` 都被 gitignore，
> 新 worktree 里不存在，用默认路径会静默指向空库或报"评估日为空"。补齐软链的步骤见
> `quant/scripts/README.md` §5。

### 输出与台账

| 参数 | 说明 |
|:---|:---|
| `--name` | 实验名称备注（缺省自动拼算子名） |
| `--tags` | 逗号分隔标签，如 `baseline,rust`。`--backend` 非 python 时自动追加 backend 标签 |
| `--export-md <path>` | 导出 Markdown 报告到指定文件 |
| `--no-save` | 不落库（`--experiment-db` 也不会被创建） |

### 查询模式（**只读**，不会创建或修改台账）

| 参数 | 说明 |
|:---|:---|
| `--list` | 列举历史实验（收益/MDD/交易数/胜率/PF/标签/名称） |
| `--tag-filter <tag>` | 配合 `--list` 按标签过滤 |
| `--compare <EXP1> <EXP2>` | 两实验指标差分 + 可比性判定 |
| `--compare-baseline <EXP_ID>` | 与官方 Plan C 基线穿透对比 |

> 查询模式以只读方式打开台账；**台账不存在时明确报错并退出（退出码 2）**，不会凭空建库。

---

## 📁 五、数据路径与输出

### 输入（全部只读）

```
data/alpha_os.db            # 行情总库 (ohlcv_1h); 本地可能是云端快照, 见 data/README.mirror
data/hyperliquid_1h.db      # -> alpha_os.db 软链
quant/universe/universe.db  # 选股评估记录 (asset_scores / rolling_eval)
```

### 输出

```
data/experiments.db         # 实验台账, 三张表:
                            #   experiments        汇总指标 + 算子拓扑 + config_json
                            #   experiment_curves  净值曲线 (ts/equity/drawdown_pct)
                            #   experiment_trades  逐笔成交 (时间/价格/出场原因/止损/资金费)
<--export-md 指定路径>      # Markdown 报告 (可选)
```

`config_json` 内存放 `run_config`（版本/调度/算子参数）、`data_manifest`（输入文件与代码
sha256 指纹）、`periods`（逐期门禁决策/数据覆盖/标的贡献）——这是实验可追溯、可比较的依据。

---

## 🔍 六、实验查询与比较

```bash
# 列举全部实验
wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && python quant/scripts/run_modular_backtest.py --list"

# 按标签过滤
wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && python quant/scripts/run_modular_backtest.py --list --tag-filter baseline"

# 两条实验差分 (会给出 comparable 判定与原因)
wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && python quant/scripts/run_modular_backtest.py --compare <EXP1> <EXP2>"

# 与官方 Plan C 基线对比
wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && python quant/scripts/run_modular_backtest.py --compare-baseline <EXP_ID>"
```

**可比性规则**（`ExperimentStore.compare` 实现，页面与 CLI 共用）：
- `comparable=True`：两侧的输入文件 sha256、WAL 指纹、代码指纹、回放调度、门禁调度与聚合方式完全一致。
- `comparable=False`：任一侧缺失签名，或上述任一项不同。此时差值**只能查看，不能归因于策略改进**。
- `compare_to_baseline` 恒为 `comparable=False`——历史基线用旧回测时序，仅供追溯。

**旧记录的已知局限**：`581ad42`（2026-10-11）之前写入的实验没有 `run_config`/`data_manifest`/`periods`，
净值曲线坍缩成单点、交易无 UTC 时间。它们仍会被列举和比较，但会明确标注"缺少签名"，
**不要据此判断策略优劣，也不要补造字段**。

---

## 🐍 七、需要 Python API 的能力

以下能力 CLI 未暴露，需写 Python 调用（导入路径见示例）：

| 能力 | 入口 | 说明 |
|:---|:---|:---|
| 自定义信号算子 | `quant.backtest.pipeline.operators.signal.CustomSignalOperator` | CLI `--signal` 只有 `breakout` |
| 通用 SLTP 出场 | `quant.backtest.pipeline.operators.exit.GenericSLTPExitOperator` | CLI `--exit` 只有 `planc` |
| 双分辨率出场 | `quant.backtest.pipeline.operators.exit.DualResolutionExitOperator` | 粗调 + 细两档分辨率 |
| Rust 双分辨率仿真 | `quant.backtest.pipeline.operators.exit.simulate_dual_resolution_rust` | 需 `quant_rs` 可用 |
| 自选 Universe 算子 | `quant.backtest.pipeline.operators.universe.*` | `AtrUniverseOperator` 等 CLI 已覆盖；自定义选池逻辑需子类化 `BaseUniverseOperator` |
| 只读消费实验台账 | `ExperimentStore(path, read_only=True)` | 看板/审计用；跳过建表迁移且连接强制 `mode=ro`，库不存在时 `available=False` |
| 以编程方式跑管道 | `quant.backtest.pipeline.engine.PipelineBacktestEngine` | 嵌入研究流程、批量参数扫描 |

```python
import sys
sys.path.insert(0, '.')      # 仓库根 (import quant.* 需要)
sys.path.insert(0, 'quant')  # quant/ 自身 (quant/config/__init__.py 里
                             #   `from config.settings import *` 需要; 只加仓库根会报
                             #   ModuleNotFoundError: No module named 'config')

from quant.backtest.pipeline import (
    PipelineBacktestEngine, ExperimentStore,
    MomentumV2UniverseOperator, BreadthGateOperator,
    BreakoutSignalOperator, GenericSLTPExitOperator,
)

engine = PipelineBacktestEngine(
    universe=MomentumV2UniverseOperator(min_evals=2),
    gate=BreadthGateOperator(),
    signal=BreakoutSignalOperator(),
    exit=GenericSLTPExitOperator(backend='rust'),   # CLI 选不到的算子
)
result = engine.run()
exp_id = ExperimentStore('data/experiments.db').save(result, name='custom exit')
print(exp_id, result.total_ret_pct)
```

### 自定义因子接入契约 (`CustomSignalOperator`)

`CustomSignalOperator(func, name=...)` 接收 `func(symbol, ohlcv_window, context) -> DataFrame`，
让你不改引擎就能换信号逻辑。**三个必须遵守的契约**（实测踩出，违反直接抛错）：

| # | 契约 | 违反后果 |
|:--|:--|:--|
| 1 | **`ts` 列必须转回 tz-aware datetime**。引擎调用你之前已把 ts 转成字符串（`pipeline/engine.py:224`），之后会 `set_index('ts')` 与 `pd.Timestamp` 比较 | `TypeError: '>=' not supported between instances of 'str' and 'Timestamp'` |
| 2 | **不要用 `.values` 取 ts**（丢时区变 naive）| `TypeError: Invalid comparison between dtype=datetime64[ns] and Timestamp` |
| 3 | **必须保留原始 OHLC 列**（`open`/`high`/`low`/`close`）。出场算子要读它们撮合 | `KeyError: 'open'` |

即：`out = df.copy()`，再 `out['ts'] = pd.to_datetime(df['ts'], utc=True)`、
`out['signal'] = ...`、`out['sl_price'] = ...`，整体返回。

参照实现：`quant/tests/test_custom_factor_acceptance.py` 的 `_ma_factor`
（N 根收盘价均值交叉 + 固定 2% 止损，刻意简单以便手工核算），同时示范了
真实成交、前视免疫、费用净值核算、落库、同配置复跑一致的完整验收写法。

> 在仓库根执行；若从别处运行，把前两行换成对应的绝对路径。
> `PYTHONPATH` 未被预设时上述两行就是必需的——已实测：只加仓库根会报
> `ModuleNotFoundError: No module named 'config'`。

---

## 🚨 八、常见错误

| 现象 | 原因 | 处理 |
|:---|:---|:---|
| `ValueError: 回测评估日为空: source=...` | `--db-universe` 指向空库/错库；新 worktree 缺 gitignored 数据 | 显式传 `--db-universe quant/universe/universe.db`，或按 `quant/scripts/README.md` §5 补软链 |
| `ValueError: 指定日期范围内没有可用评估日` | `--start`/`--end` 把评估日全滤掉了 | 放宽日期范围；评估日来自 `universe.db` 的 `asset_scores`，不是任意日期 |
| `[错误] 实验台账不存在: ...`（退出码 2） | `--list`/`--compare` 指向尚未生成实验的库 | 先跑一次回测生成实验，或修正 `--experiment-db` |
| `ValueError: 实验对比失败: X 或 Y 不存在` | 比较的实验编号打错/已被删 | 用 `--list` 取正确编号 |
| `PermissionError: ExperimentStore 处于只读模式, 拒绝执行 save()` | 只读实例调了写入方法 | 去掉 `read_only=True`，或改用运行模式（会建表） |
| `sqlite3.OperationalError: unable to open database file` | 只读模式下库文件不存在 | 只读模式不建库；确认路径或先跑一次回测 |
| `RuntimeError: 回测输入数据库在运行期间变化` | 运行期间源库被改写（含 WAL） | 用固定离线快照重跑；别在回测跑的时候写源库 |
| 报告里出现"未完整覆盖" | 该期某些标的的数据在实际窗口结束前就断了 | 正常提示，不是错误；但结论要按实际覆盖区间解读 |
| `ModuleNotFoundError: No module named 'quant'` | 少了仓库根 | `sys.path.insert(0, '.')`（在仓库根执行时可省） |
| `ModuleNotFoundError: No module named 'config'` | 只加了仓库根，没加 `quant/` | 再补 `sys.path.insert(0, 'quant')`；`quant/config/__init__.py` 有 `from config.settings import *` |
| `sqlite3.OperationalError: no such column: tags` | 实验台账是旧格式（缺 `tags` 列） | 该库由旧版本写入；查询走只读路径不会补列。用当前代码跑一次回测生成新台账，或对旧库单独做只读兼容查询 |

---

## 🔍 九、双端物理同源对账体系

为了确保回测数字不是"纸上富贵"，XNLH 建立了严格的三方对账工具链：

1. **实盘 vs 回测逐笔同源对账 (`compare_trades.py`)**:
   将实盘 `trading_log.db` 中的真实开平仓记录与回测引擎在相同 K 线下的推演结果按时间逐笔对齐，断言信号方向、入场点位与出场原因 100% 同源。
2. **Python vs Rust 双引擎对账 (`compare_rust_py.py`)**:
   对账 Python `SLTPEngine` 与纯 Rust 编写的 `sltp-engine`，验证两套实现的逐笔浮盈浮亏与净值曲线精确至小数点后第 4 位。

---

## 🚫 十、核心开发约束与禁止事项

1. **严禁在回测中复制或魔改信号逻辑**：回测计算信号必须严格调用 `signal_builder.py: build_breakout_opening_signal` 或标准 `BaseFactor` 插件，确保与生产绝对同源。
2. **严禁使用旧版本口径参数**：必须从 `presets.py` 导入冻结的 `BREAKOUT_V20` 参数事实源，严禁在回测脚本中自行声明临时参数字典。
3. **严禁单标的绩效直接外推为组合结论**：资产之间存在资金竞争与并发上限，组合级评估必须由 `portfolio_engine.py` 或 `rolling_backtest.py` 进行多资产联合模拟。
4. **严禁凭收益变化重锁历史正式基线**：正式基线 `+28.58% / 76 笔` 的锚点与口径见 `quant/docs/TASK_BOARD.md`；不同快照/口径得出的数字不可互称复现。
5. **严禁让查询动作产生写入**：列举/比较/基线对比一律走只读路径；发现查询建库属于回归。
