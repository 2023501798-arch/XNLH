---
doc_id: MOD-009
title: 独立量化策略与因子研发沙盒
type: module
status: active
owner: quant-team
created_utc: 2026-09-09T00:00:00Z
updated_utc: 2026-09-21T00:00:00Z
supersedes: null
related:
  - quant/README.md
  - quant/research/RESEARCH_TRIAGE_20260913.md
  - quant/research/lindongbao/README.md
  - quant/research/hanging_garden/README.md
---

# XNLH 独立量化策略与因子研发沙盒 (Research Sandbox)

> **核心铁律**: 严禁拍脑袋、严禁过拟合、必须跨期走步检验、必须真实数据实证
> **最后核验**: 2026-09-21 —— 本文档所有陈述已对代码与磁盘逐项实测（非引用旧文档）。
> 🟢 **当日已修的两处静默失效**（发现过程与判据见 §2.1 / §3.2 / §七）：
> ① 双库塌成同一文件 → 五关第 [5] 关曾恒通过，现为 **samefile 判定 + 自动降级为流动性域复现**；
> ② `universe_hl.db` 退役 → R08/R09 曾长红，现**改接现役 `quant/universe/universe.db`**，14/14 真绿（含反向测试）。
> ⚠ **仍然成立的结构性事实**：本机只有**一个** 1H 行情库（108 只、混有加密/商品/指数），
> 行情止于 2026-09-17 13:00 UTC；"跨库时代"的历史结论不可与新口径混比。
> 架构本身仍是双子项目：**凛冬堡 = 中低频**，**空中花园 = 高频**（2026-09-13 落地）。

---

## 🏛️ 一、定位与架构边界 (Decoupling & Boundaries)

为了防止任何未经验证的试验代码、假设逻辑或死循环破坏生产实盘稳定性，本项目确立严格的**单向依赖**架构边界：

```
      [quant.data] (只读) ──────┐
                                ▼
      [quant.backtest] ──► [quant.research] (独立研发沙盒)
                                │
                                ├──► lindongbao/      凛冬堡   (中低频)
                                └──► hanging_garden/  空中花园 (高频)
                                │
      [FactorRegistry] ◄────────┘ (通过四道门禁后，插件化交付)
            ▲
            │ (完全隔离，严禁反向引用)
      [quant.trading] (交易域: 冻结基准 + 选股/面板依赖)
```

1. **单向依赖规则**:
   - `quant/research/` 可以只读引用 `quant.data`、`quant.backtest`、`quant.trading.factor_base`。
   - **交易域 (`quant/trading/`) 绝对禁止反向 `import quant.research` 的任何模块**
     （生产执行核心现为 `quant-rs`；本规则对 Python 交易域继续生效）。
2. **纯粹离线环境**:
   - 沙盒内所有脚本默认只读连接 SQLite 数据库（`mode=ro`），禁止任何对生产数据库（如 `trading_log.db`）的写操作。
   - 所有网络行情拉取必须先落库本地离线数据库后再行回测，杜绝在计算过程中夹杂网络 I/O 导致未来函数穿越。

   > **2026-09-21 实测核验**：单向依赖成立（`quant/trading|core|hl|universe` 与 `quant-rs` 内
   > **零处**反向 import research）；生产账本访问为 `mode=ro`（如 `lindongbao/studies/live_ledger_probe.py:22`）。
   > 残留不严格处：4 个文件的 `sqlite3.connect` 未带 `mode=ro`
   > （`audit_probes.py` · `hanging_garden/fetch_hf.py` · `hanging_garden/sample_l2.py` · `lindongbao/tools/candidate_screener.py`），
   > **均为本地/临时库，非生产库** → 不违规，属可选硬化项。

---

## 🗂️ 二、目录地图（双子项目 · 2026-09-13 分类完成）

| 位置 | 代号 | 研究方向 | 状态 | 入口文档 |
|:---|:---|:---|:---|:---|
| `lindongbao/` | **凛冬堡** | **中低频** —— 1H 跨截面因子 / 现役失效画像 / 门禁与配比 | 择时方向全否 · **配比方向正面** | `lindongbao/README.md` |
| `hanging_garden/` | **空中花园** | **高频** —— HL 执行微观结构（≤$500 / ≤5 并发） | **L2 数据层 2026-09-21 全量重建完成**：3,980 片 / 3,035,114 行 / 20 分区 Parquet / 40 列；采到今天 10:00 UTC。⚠ 深档仅 2,655 行（20 档自 09-21 起才有）→ 深档因子暂无样本 | `hanging_garden/README.md` → `FINDINGS.md` · `L2_DATA_DICT.md` |
| 根目录 | **公共层** | 数据加载 + 标的池 / 面包度状态 | 稳定，双子只读共享 | 见下表 |

### 2.2 分层布局（2026-09-21 结构层落地）

两个子项目内部按**可复用性**分三层（`git mv` 搬迁，38 个文件；跨层裸名 import 由
各文件头部的「research 结构层垫片」自动解析，无需改 import 语句）：

| 目录 | 含义 | 凛冬堡 | 空中花园 |
|:---|:---|--:|--:|
| `tools/` | **现役工具** —— 被其它脚本 import，或列在 §3.1 查表里 | 20 | 1 |
| `studies/` | **一次性结题研究** —— 各自对应一份报告 | 13 | 4 |
| 子项目根 | 入口 + 报告 md + **搬不动的**（见下） | 13 py + 10 md | 22 py + 4 md |

> **为什么还有 34 个 py 留在子项目根**：它们的源码里用 `__file__` 拼**自己的数据目录**
> （`_HERE / "data"` 或 `os.path.join(os.path.dirname(__file__), "data", ...)`），
> 下移一层即指向不存在的路径。花园尤甚 —— L2/ETL 全链路（`l2_etl` · `hf_infra` · `clean_l2` ·
> `maker_econ` · `sample_l2` · `ws_collector` …）都属此类。
> **正确的下一步**（先集中路径常量，再谈继续分层）：把这些散落各文件的
> "数据根"收口到一处（例如公共层一个 `paths.py`），此后目录才真正可移动。
> 本轮迁移曾把 12 个这类文件误搬，已由 git 索引 blob 还原并退回原位（无数据损失，已复验）。

### 公共层（根目录）

| 文件 | 提供 |
|:---|:---|
| `factor_lab.py` | `find_available_db` / `load_universe_data` / `extract_factor_series` / `calc_spearman_rank_corr` |
| `regime_profiler.py` | `load_symbols` / `load_breadth_state` / `label_regime` |
| `audit_probes.py` | **契约审计探针**（T-56 / R01~R10 回归护栏，**14 探针**；改动统计口径或时间戳解析后必跑） |
| `RESEARCH_TRIAGE_20260913.md` | **资产清点与归属台账**（全量清单 + 迁移执行记录 + 踩坑） |
| ~~`flat_period_scan.py`~~ | ✅ **已删（2026-09-14）** —— 一次性窄幅横盘扫描，结论已归档，无任何代码引用 |

### 跨子项目纪律

- 两个子项目**各自自管**：不互相 import、不互相改文件、不读对方结论（避免结论污染）。
- 唯一跨线依赖：`lindongbao/tools/standby_eval.py` → `hanging_garden/tools/maker_execution_sim.py`
  （执行微观结构工具归高频线；凛冬堡侧已加 `_GARDEN` 路径显式声明）。
- 归属判定、搬迁记录、死代码清单 → 见 `RESEARCH_TRIAGE_20260913.md`。
- **2026-09-16 并入**：临时的 `hft_l2/`（11 脚本 + 177MB 数据）已整体并入 `hanging_garden/`。
  数据**不是纯副本** —— 其中 20 个 `20260916_12` 分片比空中花园的更新（后者只是中途快照，
  仅前 237 行），另有 20 个 `20260916_13` 分片为新增；已合并入 `data/l2_market/`（**+11,008 条**），
  `l2_clean` Parquet 已重跑对齐至 1,646,904 行。
  *(⚠ 2026-09-21 实测：此条为**当时的合并记录**，所述产物现均已不在本机 —— `l2_clean/` 0 文件、
  `l2_market/` 17 目录 9 空。数字保留作口径基线，不代表现状；详见 `hanging_garden/L2_DATA_DICT.md` 现状块。)*

### 数据源现状（2026-09-21 实测，**取代旧「三库分工」表述**）

| 路径 | 实测状态 |
|:---|:---|
| `data/alpha_os.db` | **本机唯一行情库**，82 MB / 单表 `ohlcv_1h` / **108 标的** / 271,749 根 1H bar / `2026-01-28 14:00 → 2026-09-17 13:00` UTC |
| `quant/data/alpha_os.db` | 软链 → `../../data/alpha_os.db` |
| `quant/data/hyperliquid_1h.db` | 软链 → `../../data/hyperliquid_1h.db` → **同一 inode、md5 与上表完全一致** |
| `universe_hl.db` | ❌ **不存在** —— 已随 Python 时代退役（登记见 `quant/data/README.md:74`「历史退役·勿复活」） |
| `quant/data/universe_rolling_v2.json` | ✅ 存在（生产池历史） |

1. **「双库投研」这个前提已经没了**。09-20 22:25 的旧库路径收口（`99d6184`）用软链把
   `hyperliquid_1h.db` 桥接到了 `alpha_os.db`，从此 `factor_five_gate.py:181-182` 的
   `--db` 与 `--alt-db` 指向**同一个物理文件**。
   → 五关第 [5] 关一度退化为同库自比；**2026-09-21 已修**：该关改为
   「samefile 判定 → 有真第二库走跨库，否则自动降级为库内流动性域复现」（详见 §3.2）。
   历史结论中依赖该关的判定仍属**旧双库架构**产物，不可与新口径混比。
2. **单库标的池不纯净**：108 只里混有加密 / 商品 / 指数永续
   （实测在库：`BTC` `ADA` `BRENTOIL` `COPPER` `JP225` `NATGAS` `PALLADIUM` `PLATINUM` 等），
   且标的名**已无 `XYZ-` 前缀**（HL 股票永续现用裸码，如 `GOOGL` `SAMSUNG` `SNDK`）。
   → 跨截面研究若要"纯股票池"，**必须自带白名单**；现行代码里已无可用的生产白名单来源（R09 根因）。
3. **行情新鲜度**：库内最新 bar = 2026-09-17 13:00 UTC。任何"当日/本周"研究结论前须先确认已 `refresh`。

> 旧「口径踩坑」（费率歧义、ts 格式、选股模块缺失等）仍见各子项目 README 的「口径踩坑记录」章节。

---

## 🔬 三、因子研究参考表 (Factor Research Reference)

> **本模块只做因子研究** —— 挖掘 / 验证 / 评估 / 组合 / 状态分层。
>
> **不属本模块**：容量扫描、配比网格、执行摩擦、挂单形态、现货底仓、门禁填空、择时状态预测、消融实验。
>
> 建立于 2026-09-16，作为**方法选择与工具查表的唯一入口**。

### 3.1 环节 → 工具对照

> **路径注（2026-09-21 实测补齐）**：下表除末三行「公共层」（在 `quant/research/` 根）外，
> **其余工具全部实际位于 `quant/research/lindongbao/`** —— 09-13 双子项目迁移把它们从根目录搬走了，
> 本表 09-16 建立时漏标路径，照表在根目录找文件会全部落空。
> 另：`backtest_top3_1h.py` / `flat_period_scan.py` 已不在仓库（`RESEARCH_TRIAGE` 第二·七节的"留"已过期）。

| 环节 | 方法 | 工具 | 说明 |
|:---|:---|:---|:---|
| **挖掘** | 因子库枚举 | `factor_miner.py` | `FACTOR_REGISTRY` 因子注册表 |
| | 全量扫描 | `factor_sweep.py` | 跑全部因子，按每笔 bp / 日 Sharpe / MDD 排序 |
| **体检** | 单体诊断 | `factor_diagnostics.py` | |
| **验证** | **五关框架** ⭐ | `factor_five_gate.py` | 见 §3.2 |
| | OOS 一致性 | `oos_factor_check.py` | |
| **评估** | 因子 × hold × cap × 门槛 | `candidate_scan.py` | 生产容量约束下筛候选 |
| | 硬约束筛选 | `candidate_screener.py` | |
| | 生产池验证 | `pool_factor_eval.py` | 用真实选股历史（`universe_rolling_v2.json`） |
| | 费率敏感性 | `fee_sensitivity.py` | 找"被成本吃光 / 低费率下复活"的因子 |
| **组合** | 低相关叠加 | `factor_combo.py` | |
| **分层** | regime 条件因子 | `regime_factor_lab.py` | |
| **统计** | 分块 bootstrap 95% CI | `bootstrap_ci.py` | 给所有点估计加区间 |
| | 统一数据加载 | `thresh_scan.load_data_auto` | 含池子过滤 + 跨库兼容 |
| **数据** | 库探测 / 资产清单 / 能力盘点 | `db_probe.py` · `data_inventory.py` · `data_capability_probe.py` | 开题前先跑 |
| **基建** | 沙盒自检 | `selfcheck.py` | 搬迁 / 环境变更后跑 |
| **公共层** | IC / RankIC / 分层 / 秩相关 | `factor_lab.py` | 父目录 |
| | regime / 池子 / 面包度 | `regime_profiler.py` | 父目录 |
| | 契约审计护栏 | `audit_probes.py` | 14 探针 |

### 3.2 五关框架（沙盒内硬标准）

子项目可在四道门禁之上叠加的更严框架，**任何新因子先过五关**：

| 关 | 内容 | 判据 | 否掉什么 |
|:---:|:---|:---|:---|
| **[1]** | 参数矩阵 | 参数扫描不得是孤立格子 | 过拟合单点 |
| **[2]** | 随机信号对照 | 置换检验须显著优于随机 | 排序无信息 |
| **[3]** | OOS 分段 | 前 / 后段同号 | 时段依赖 |
| **[4]** | 标的分半 | 随机切两半方向一致 | 标的依赖 |
| **[5]** | **复现域检验** | 两库确为不同文件 → 跨库复现；两库塌陷为同一文件 → **自动降级为库内流动性域复现**（高/低成交量域必须同向为正） | 数据源偶合 / 流动性域专属 |

> **本关于 2026-09-21 修复**（修复前状态：`--db` 与 `--alt-db` 经软链指向同一物理文件 → 同库自比、恒打勾）。
> 现实现见 `lindongbao/tools/factor_five_gate.py` 的 `[5]` 段：先 `os.path.samefile` 判定两库是否真是两个文件 ——
> 是则走跨库；否则**自动降级**为按成交量中位数切高/低两域的域内复现，并在总结里把该关标为
> `流动性域复现 [降级]`。**不再存在同库自比的恒真判定。**
> 降级轴与 [3] 时间分段、[4] 随机分半不重叠（流动性域是系统性分层，不是随机切）。
> 实测（`ret_z_24_var`，`--hold 3 --iters 30`）：低流动域 +2.70 bp / 高流动域 +3.71 bp → 两域同向 ✅。
>
> 旧表述"跨库是最强的筛子 —— 7 个候选走完五关只剩 1 个"属**旧双库架构（09-20 之前）**；
> 等效筛选力由上述降级机制恢复，而非回到两个库。

### 3.3 方法缺口（未建，可扩展）

| 方法 | 解决什么 | 优先 |
|:---|:---|:---:|
| **多重检验校正**（Deflated Sharpe / White Reality Check） | 试了 N 组参数挑最优 → 夏普被选择偏差污染 | 高 |
| **Purged K-Fold + Embargo** | 标签重叠导致 CV 泄漏 | 高 |
| **Meta-Labeling** | 一级定方向后，二级定"做不做 / 做多大" | 高 |
| **CPCV** | 出指标分布而非点估计 | 中 |
| **事件研究（CAR）** | 特定事件窗口的收益分布 | 中 |
| **符号回归 / 遗传规划** | 自动生成可读因子公式（Alpha101 式） | 中 |
| **信息论**（传递熵 / 互信息） | 非线性关系（IC 只测线性） | 低 |

### 3.4 三条硬纪律

1. **跨库不复现的结论不得写进"结论"段** —— 只能进"观察 / 待查"
   *(2026-09-21 注：本条纪律的**执行手段已随双库退役而悬空**，见 §3.2 [5]；在恢复等效检验前，跨库项一律标"无法验证")*
2. **任何收益数字必须带口径**（池子 / hold / 费率 / 数据源）
3. **先算摩擦，再谈策略** —— 毛收益过不了真实摩擦线，后面所有工作都是白做

---

## 🚦 四、量化因子准入四道硬门禁 (The Four Hard Gates)

任何新策略或候选因子在晋升为实盘因子（接入生产调度）前，必须依次跑通以下四道准入门禁：

| 门禁代号 | 门禁名称 | 核心指标与量化阈值 | 检验方法与工具 | 失败惩罚 |
|:---:|:---|:---|:---|:---|
| **Gate 1** | **信息系数门禁 (IC Gate)** | 1. 真实时序 Rank IC 均值 $\ge 0.03$<br>2. 时序 $IC\_IR = \frac{\text{Mean}(IC_t)}{\text{Std}(IC_t)} \ge 0.50$<br>3. 分组单调性 ($Q_5 - Q_1 > 0$)<br>*(注: 已按 DEC-20260910-01 废除 5 标的截面伪 t 统计量)* | `python quant/research/factor_lab.py --factor <name>` | 因子预测力不足，直接淘汰 |
| **Gate 2** | **滚动走步回测门禁 (OOS Gate)** | 1. 14 天滚动盲测年化 Sharpe $\ge 1.50$<br>2. 历史全期最大回撤 $\text{MDD} \le 12.0\%$<br>3. 样本外收益保留率 $\ge 70\%$<br>*(注: 需依赖 T-19 选股插件化解耦后支持独立驱动池)* | `python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14` | 过拟合历史行情，直接淘汰 |
| **Gate 3** | **低相关性对冲门禁 (Orthogonality)** | 与现有主力动量策略 (`dual_mode_1h`) 净值收益序列相关系数 $r < 0.30$ | `python quant/research/factor_lab.py --benchmark dual_mode_1h` | 属于同质化暴露，不予作为独立新因子引入 |
| **Gate 4** | **云端两周影子运行门禁 (Shadow Gate)** | 1. 零资金融资影子运行持续 14 天<br>2. 信号触发时间戳与 Bar 闭合对齐误差 $= 0$<br>3. 执行延迟 $< 500\text{ms}$，零崩溃/异常 | 云端 `AlphaEngine` 影子模式 (`SHADOW_MODE=true`) | 执行逻辑与实盘环境不兼容，打回修正 |

> 子项目可在四道门禁之上叠加**更严的沙盒内框架**（例：凛冬堡的「五关」= 参数矩阵 / 随机信号对照 / OOS 分段 / 标的分半 / 跨库复现）。
> 沙盒内通过 ≠ 准入门禁通过；两者都要过。

---

## 📋 五、从研发到生产标准流程 (Research to Live SOP)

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
2. **因子分析**: 在所属子项目沙盒内跑 IC 分析与分层测试，验证不同前向预测周期 ($h=1, 3, 6, 12, 24$) 的 IC 衰减特征，必须跑通 **Gate 1** 与 **Gate 3**。
   - 凛冬堡入口：`lindongbao/tools/factor_five_gate.py`（五关框架）；公共层用根目录 `factor_lab.py`。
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

---

## 📌 六、跨项目方法论纪律（血泪，开题前必读）

两个子项目**独立踩出来、重复验证过**的教训，任何新课题先过一遍：

1. **前视是第一杀手** —— 事后分类再干净也没用，入场时点不可得就是不可交易。
   （凛冬堡：门禁填空 / 震荡反抽窗口 / 滞后状态预测 全部因此被否。）
2. **单库结论不算数** —— 原要求是跨库复现（`alpha_os` ↔ `hyperliquid_1h`）。
   2026-09-20 起两库已是同一物理文件（§2.1），该轴一度失效；
   **现由五关 [5] 的自动降级接管** —— 无真第二库时改做库内**流动性域复现**（见 §3.2）。
   引用 09-20 之前的"跨库已验证"结论仍须标注架构前提，不得与新口径混比。
3. **标的分半是照妖镜** —— 随机切两半跑同一规则，方向相反即噪声。
4. **容量不是细节是前提** —— "策略有效但需要并发 42"等于无效（生产上限 5）。
5. **置换检验 / 随机对照是标配** —— 观测值必须证明超出"随机抽同样天数"的分布。
6. **多 agent 并行时小步快提交** —— 工作区未提交改动可能被兄弟会话 sweep 入库
   （未跟踪文件有被 `git clean` 清掉的风险）。

---

## 🛡️ 七、模块治理（2026-09-14 起）

**Owner**：本模块（`quant/research/`）由研究线全权负责；对生产仍是**严格单向**（`quant/trading/` 不得反向引用）。

### 常驻门禁（改动本模块前后各跑一次）

> **实测记录 2026-09-21**（下表的"期望"列此前是照抄旧文档，现已换成真实跑出来的数字）：

| 门禁 | 命令 | 期望 / **实测现状** |
|:---|:---|:---|
| **契约审计探针** | `python quant/research/audit_probes.py` | **14/14 ✅ 全绿**（2026-09-21 修复后）。<br>历史：09-21 上午曾 **12/14**，红在 R08/R09 —— 根因**不是数据污染**，而是 ①`XYZ-` 前缀判据撞上已合并单库 ②白名单源 `universe_hl.db` 已退役。<br>现改接**现役真源 `quant/universe/universe.db`**（`symbols.base_asset`，119 只，零加密/meme）并重写判据：R08 = 装载结果 ⊆ 白名单，R09 = 白名单源本身可读∧覆盖≥100∧干净。<br>**已过反向测试**（三条回归场景均会红）：退回全库装载 → 抓到 `BTC/ADA/BNB/ACE` 4 只；白名单源失效 → 红；白名单混入主流币 → 红 |
| 凛冬堡自检 | `python quant/research/lindongbao/selfcheck.py` | **实测 41/41 · 3/3 · 6/6 · 契约 2/2 ✅**（rc=0）。<br>新增 **⑤ 数据契约真判定**：③ 只验路径存在性、查不出"两个库其实是一个文件"，故 ⑤ 用 `samefile` 判塌陷 + 白名单可读性 + 现役池 ⊆ 白名单 + L2 clean 层就绪。<br>塌陷本身记 ⚠ 不阻断（因五关 [5] 已实现自动降级）；**若塌陷且 [5] 无降级实现 → ❌ 阻断** |
| 生产全链 | `python quant/scripts/code_check.py` | **实测 11/11 PASS**（旧文档写 8/8，已扩项）。<br>⚠ 该门禁**不包含** `audit_probes.py` / `selfcheck.py` —— 研究侧红不会拦生产（本轮 research 改动后复跑仍 11/11，确认未牵连生产） |

### 变更纪律（血泪换来的）

0. **先算摩擦，再谈策略** —— 任何候选先把毛收益拉到 **2.65 bp/笔**（真实费率 1.15 + 市价价差 1.5）
   这条线以上，再进五关/容量/配比；不过线一律淘汰（工具：`lindongbao/tools/friction_eval.py`）。
1. **改口径必须同批重算并标注旧值作废** —— 例：T-56/R05 一夜之间让所有组合收益腰斩；
   文档不同步 = 主动误导。
2. **任何收益数字必须带口径**（`cap` / `hold` / 费率 / 数据源），否则视为不可引用。
3. **跨库不复现的结论不得写进"结论"段**，只能进"观察/待查"。
4. **新脚本必须带 `if __name__ == "__main__"` 保护**，否则无法被 `selfcheck` 自动纳入。
5. **临时脚本用完即删**；一次性研究在子项目 README 的「已清理」表留痕。

---

## 🧪 八、沙盒自检

搬迁、改路径、环境变更后，跑各自子项目的自检：

```bash
# 以下两条均须在 WSL 内跑（命令形式见 AGENTS.md；注意 `wsl --cd` 变体当前会报 PATH_NOT_FOUND）

# 凛冬堡（自动扫描全目录：模块导入 + 顶层脚本编译 + 跨目录依赖 + 数据契约真判定）
python quant/research/lindongbao/selfcheck.py      # 实测: 41/41 | 3/3 | 6/6 | 契约 2/2 → ✅

# 投研契约审计护栏（R01~R10 + 输出契约 + 模块冒烟）
python quant/research/audit_probes.py              # 实测: 14/14 ✅ 全绿（2026-09-21 修复 R08/R09 判据后）
```

> 基线口径：**14/14 与 契约 2/2 是 2026-09-21 起的现行基线**。
> 改动本模块后任何一项转红都算本轮引入；**不得为了让它变绿而放宽判据** ——
> R08/R09 的历史教训正是"判据挂在已退役的前提上"（`XYZ-` 前缀 / `universe_hl.db`），
> 修法是**改接现役真源**（`quant/universe/universe.db`），不是注释掉断言。
> 新写判据时须做**反向测试**（人为制造回归场景，确认探针会红），方法见 §七 表格注脚。
