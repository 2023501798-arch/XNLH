# XNLH 平台历史归档与架构演进总索引 (Archive Index)

> **归档法定定位**：
> 本目录（`archive/`）为 XNLH 平台**唯一法定归档根目录**。
> 全仓所有历史退役代码、重大架构契约原案、系统演进台账与量化实证底稿在此统一定点封存。
> 历史整理记录曾记载：分散的外部临时备份（`backup/`、`data/archive/`、`data/backup/`、`quant/data/backup/`、`archive/data_backup/` 等）已全部物理清退与收拢。该句是既有整理记录，本次未重新盘点这些目录或生产现场。
>
> **设计改动历史保护原则**：
> 本目录文档虽不在日常上下文及活跃工作区中频繁加载，但作为**不可替代的系统设计改动历史、架构决策依据与数学实证底稿**永久保留，严禁随意作为无用废稿清理。

---

## 先从这里查

归档不是没有价值，而是把不必每天加载的设计、调查、验收和研究材料分层保留。入口按问题分工：

| 你想查什么 | 入口 |
|---|---|
| 这一阶段形成了什么能力、模块边界在哪 | [阶段知识总览](docs/SYSTEM_KNOWLEDGE_20261101.md) |
| 全部归档文档按模块查找 | [主题与全文目录](docs/INDEX.md) |
| Agent 按路径、材料类型和摘要定位原件 | [机器可读目录](docs/ARCHIVE_CATALOG_20261101.json) |
| 现在做什么、哪些已经合入或仍是候选 | [任务面板](../quant/docs/TASK_BOARD.md) |
| 为什么这样设计、原批准依据是什么 | [决定文档](../quant/docs/DECISIONS.md) |
| 某个时点的生产版本与运行事实 | [状态快照](../quant/docs/STATUS.md) |

目录覆盖归档文档；报告同目录的日志、JSON 收据、源码指纹和研究输入一起保留。旧待合/待部署按写作时点理解，后续决定和执行记录见阶段总览，不回写历史原文。
本次基于 main@9b38e65；只改导航、补知识摘要，不搬目录、不删除原材料、不核验新的生产事实。下面保留原专题导览和维护纪律。

## 一、核心架构契约与设计原案 (`archive/docs/`)

记录系统各核心模块在重大演进节点上的设计原案、技术契约与无前视/同源防线设计：

| 文档 | 历史标识 | 核心设计主题与历史背景 | 架构价值与保留意义 |
|---|---|---|---|
| [`RUST_ENGINE_CONTRACT.md`](docs/RUST_ENGINE_CONTRACT.md) | `RUST-CONTRACT-001` | 纯 Rust 实盘引擎单一裁决官与出场状态机设计契约 | 确立 Rust 接管实盘生产的架构底座，涵盖全链路内存模型、WS 毫秒级出场状态机与零 Python 生产依赖设计规范。 |
| [`BACKTEST_ARCHITECTURE.md`](docs/BACKTEST_ARCHITECTURE.md) | `ARC-001` | 双引擎物理同源回测系统架构与无前视防线地图 | 详细定义特征无前视截断、信号物理同源、撮合机制镜像与滑点模型的架构设计方案。 |
| [`GO_OPS_CONTRACT.md`](docs/GO_OPS_CONTRACT.md) | `GO-CONTRACT-001` | Go 外测运维工具架构设计与红线契约 | 规范外测监控、机动运维与只读探针的边界隔离设计，防止外部运维侵入核心实盘状态。 |
| [`ROTATE_TAKEOVER_PARITY_20260929.md`](docs/ROTATE_TAKEOVER_PARITY_20260929.md) | `LOG-002` | 自适应选股池双端接管与三缺口补齐对账设计 | 记录 2026-09-29 选股引擎从 Python 切换至 Rust 前的同源验证、缺口补齐与双轨对账方案。 |
| [`SYSTEM_MANUAL.md`](docs/SYSTEM_MANUAL.md) | `RUN-001` | 生产环境基础设施、服务运维与应急全案手册 | 历史生产部署、阿里云配置、systemd 服务、网络代理与故障应急排查 SOP 的完整底稿。 |
| [`STD-001-docs-spec.md`](docs/STD-001-docs-spec.md) | `STD-001` | 平台文档规格与元数据标准规范 (v1) | 历史文档编号（doc_id）、分类分级与防腐纪律的制度标准原案。 |
| [`TRADES_DATA_DICT.md`](docs/TRADES_DATA_DICT.md) | `DAT-001` | Hyperliquid WS trades 逐笔成交数据字典 | 记录 HL WebSocket 行情 trades 频道的字段定义、精度要求与采集合约设计。 |

---

## 二、重大架构决策与历史演进台账 (`archive/docs/`)

记录项目演进各阶段的技术路线决断、方法论与工程里程碑：

| 文档 | 历史标识 | 核心内容 | 保留价值 |
|---|---|---|---|
| [`DECISIONS_ARCHIVE_20260920.md`](docs/DECISIONS_ARCHIVE_20260920.md) | `DEC-001 (历史)` | 2026-09-20 之前全量 60+ 条历史架构决策底稿 (~131 KB) | 完整记录系统从早期开发、币安割接至 Hyperliquid、Python 实盘全面收敛至 Rust 等全部重大 ADR 决策链条。 |
| [`METHODOLOGY.md`](docs/METHODOLOGY.md) | `MET-001` | 量化方法论、验证体系与工程卫生守则 | 奠定全系统零前视截断、UTC 时区唯一、样本内外隔离与严谨实证的量化研究哲学基石。 |
| [`RUNBOOK_SHORT_ROLLOUT.md`](docs/RUNBOOK_SHORT_ROLLOUT.md) | `RUN-003` | 做空恢复 (T-72) 灰度上线与回滚 SOP | 记录做空能力从风险封禁到定向灰度恢复的完整上线检查与回滚方案。 |
| [`AUDIT_RECONCILE_COVERAGE.md`](docs/AUDIT_RECONCILE_COVERAGE.md) | `AUD-001` | 对账脚本覆盖完整性扫描与审计记录 | 全链路对账工具覆盖范围与验证机制的系统性审计结果。 |
| [`CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md) | `LOG-001` | 早期 25 轮系统版本演进与发布战报历史 | 记录从系统初建到纯 Rust 实盘全面就绪的早期发布里程碑。 |
| [`TASK_BOARD_20260920.md`](docs/TASK_BOARD_20260920.md) | `TSK-001 (历史)` | 2026-09-20 历史工单集中归档台账 (~135 KB) | 早期工单全量执行流水与交付验收底稿。 |
| [`TASK_BOARD_20260923.md`](docs/TASK_BOARD_20260923.md) | - | 2026-09-23 阶段性任务看板快照 | 割接中期任务推进快照。 |
| [`TASK_BOARD_20261006.md`](docs/TASK_BOARD_20261006.md) | - | 2026-10-06 阶段性任务看板快照 | Rust 引擎深化与研究闭环阶段快照。 |
| [`ROADMAP.md`](docs/ROADMAP.md) | `ROA-001` | 长期演进规划与早期需求池底稿 | 早期架构设计规划与技术演进蓝图。 |
| [`INDEX.md`](docs/INDEX.md) | `IDX-001` | 归档主题与全文目录 | 分类覆盖全部归档 Markdown；旧索引全文作为历史原文保留，继续追溯前三轮文档治理去向。 |

---

## 三、量化实证、基线检验与模型研究底稿 (`archive/reports/`)

记录回测防线实证、因子有效性验证、参数网格扫描与极端行情风险分析：

| 领域 | 报告文档 | 核心实证内容与检验结论 |
|---|---|---|
| **门禁与过滤实证** | [`BREADTH_GATE_20260903.md`](reports/BREADTH_GATE_20260903.md) | Breadth Gate 市场宽度门禁早期算法与极端行情回测实证 |
| | [`BREADTH_GATE_STOCK_PURITY_20260906.md`](reports/BREADTH_GATE_STOCK_PURITY_20260906.md) | 股票纯度与数据源过滤实证，剔除非标的噪声影响 |
| | [`regime_profile_dual_mode.md`](reports/regime_profile_dual_mode.md) | 动量双模策略市场状态分布特征实证 |
| **因子挖掘与认证** | [`factor_mining_hl_20260911.md`](reports/factor_mining_hl_20260911.md) | 早期 Hyperliquid 因子离线挖掘与 IC/IR 统计底稿 |
| | [`factor_auth_scan_hl_20260911.md`](reports/factor_auth_scan_hl_20260911.md) | 158 因子全量认证扫描与有效性筛选底稿 |
| **参数网格与敏度** | [`T-RES-02_result_N57_20261004.md`](reports/T-RES-02_result_N57_20261004.md) | N=57 突破窗口参数网格离线检验报告 |
| | [`T-RES-03_result_20261004.md`](reports/T-RES-03_result_20261004.md) | 止盈离场策略参数敏度与回撤比检验报告 |
| **风控与缺陷审计** | [`RISK_ENVELOPE_REPORT.md`](reports/RISK_ENVELOPE_REPORT.md) | 风控包络线与极端行情敞口压力测试报告 |
| | [`BUG_AUDIT_20260823.md`](reports/BUG_AUDIT_20260823.md) | 8月系统性缺陷清账、根因剖析与防范设计 |
| | [`HL_EXEC_AUDIT_FIX_20260912.md`](reports/HL_EXEC_AUDIT_FIX_20260912.md) | Hyperliquid L1 割接执行审计与关键修复复盘 |
| **基线快照与环境迁移** | [`PRODUCTION_BASELINE_SNAPSHOT_20260912.md`](reports/PRODUCTION_BASELINE_SNAPSHOT_20260912.md) | 割接 Hyperliquid 前旧币安生产基线快照 |
| | [`HANDOVER_SUMMARY_20260910.md`](reports/HANDOVER_SUMMARY_20260910.md) | 2026-09-10 阶段交接与架构梳理 |
| | [`WSL_SWITCHOVER_20260824.md`](reports/WSL_SWITCHOVER_20260824.md) | WSL 环境割接与跨系统兼容性复盘 |
| | [`MIGRATION_MANUAL_20260829.md`](reports/MIGRATION_MANUAL_20260829.md) | 早期环境迁移指南与踩坑实录 |
| | [`MARKET_TAGS_202608.md`](reports/MARKET_TAGS_202608.md) | 2026年8月阶段性市场行情标签快照 |
| | [`HL_MIGRATION_BACKLOG_20260908.md`](reports/HL_MIGRATION_BACKLOG_20260908.md) | Hyperliquid 早期迁移积压清单与技术债台账 |

---

## 四、历史退役独立子系统封存说明 (`archive/legacy*`)

封存已退役或中止研发的独立系统代码与原型：

| 目录 / 文件 | 状态 | 职责与封存说明 |
|---|---|---|
| [`archive/legacy/run_real.py`](legacy/run_real.py) | **已退役实盘入口** | Python 旧实盘引擎入口，线上服务已由 Rust `xnlh-real` 完全替代。<br>受门禁 `code_check.py` (T-OPS-18) 强校验保护：必须保留归档副本以证明退役，同时全仓禁止 import，严禁复活。 |
| [`archive/legacy/trading/`](legacy/trading/README.md) | **已退役交易模块** | 早期 Python 实盘时代的 12 个执行层、订单流与仓位管理代码（`T-OPS-28`）。线上实盘已彻底由纯 Rust 接管，打包封存保留。 |
| [`archive/legacy_dca/`](legacy_dca/README.md) | **已停用独立子系统** | 早期针对 OKX 平台的合约定投系统（包含定投引擎、回测对比与简易看板，2026-08 停用）。 |
| [`archive/legacy_options/`](legacy_options/README.md) | **已封存研发原型** | 欧式期权量化子系统 Python 原型（因缺乏真实历史数据源未完成验收，封存归档）。旧表曾列 legacy_options_rs/，本基点未跟踪该目录，不再给出失效链接；其历史位置由 Git 追溯。 |

---

## 五、归档维护与整洁纪律

1. **唯一入口**：根目录仅允许 `archive/` 作为官方归档入口，严禁在项目根目录或业务子目录下创建 `backup/`、`archive/` 等分散目录。
2. **纯粹性与去杂**：归档保留的是“架构演进设计原案、重大决策依据、数学实证报告与退役代码封存”，严禁将临时排查脚本、Agent 单日派活/草稿、sqlite 临时数据库堆入归档。
3. **临时排查唯一定点**：临时排查一律进 `scratch/` 并随用随清；产生可复现实证数字的长期研究移入 `quant/research/`。
