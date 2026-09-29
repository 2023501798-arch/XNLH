---
doc_id: IDX-001
title: XNLH 全局文档与索引总表
type: standard
status: active
owner: quant-team
created_utc: 2026-09-11T06:46:00Z
updated_utc: 2026-09-29T15:30:00Z
supersedes: null
related:
  - quant/docs/STD-001-docs-spec.md
---

# XNLH 全局文档索引总表 (Documentation Index)

> 本索引表为 XNLH 平台全部有效文档的单一索引源。所有文档严格遵守 [STD-001-docs-spec.md](STD-001-docs-spec.md)。
> `type` 取值仅限 STD-001 §3 类型表：`constitution` / `standard` / `decision` / `runbook` / `method` / `status` / `task` / `module` / `log`。

| doc_id | 标题 (title) | 路径 (path) | 类型 (type) | 状态 (status) | 最后核验 (UTC) |
|:---|:---|:---|:---:|:---:|:---:|
| **`STD-001`** | [XNLH 文档规格与元数据标准 v1](STD-001-docs-spec.md) | `quant/docs/STD-001-docs-spec.md` | `standard` | `active` | `2026-09-20` |
| **`IDX-001`** | [XNLH 全局文档与索引总表](INDEX.md) | `quant/docs/INDEX.md` | `standard` | `active` | `2026-09-20` |
| **`CON-001`** | [XNLH 平台全局宪法与架构总则](../../CLAUDE.md) | `CLAUDE.md` | `constitution` | `active` | `2026-09-20` |
| **`CON-002`** | [XNLH Agent 运行环境与执行基线铁律](../../AGENTS.md) | `AGENTS.md` | `constitution` | `active` | `2026-09-20` |
| **`CON-003`** | [XNLH 协作准则与沟通铁律](../../GEMINI.md) | `GEMINI.md` | `constitution` | `active` | `2026-09-11` |
| **`STA-001`** | [XNLH 生产基线现行状态快照](STATUS.md) | `quant/docs/STATUS.md` | `status` | `active` | `2026-09-29` |
| **`TSK-001`** | [XNLH 项目任务总看板与模型交接港](TASK_BOARD.md) | `quant/docs/TASK_BOARD.md` | `task` | `active` | `2026-09-29` |
| **`ROA-001`** | [XNLH 长期演进规划与需求池](ROADMAP.md) | `quant/docs/ROADMAP.md` | `task` | `active` | `2026-09-21` |
| **`DEC-001`** | [XNLH 架构决策集中记录台账 (ADR)](DECISIONS.md) | `quant/docs/DECISIONS.md` | `decision` | `active` | `2026-09-29` |
| **`RUN-001`** | [XNLH 生产环境基础设施、服务运维与应急手册](SYSTEM_MANUAL.md) | `quant/docs/SYSTEM_MANUAL.md` | `runbook` | `active` | `2026-09-21` |
| **`RUN-003`** | [做空恢复 (T-72) 观察期 SOP (归档)](../../archive/docs/RUNBOOK_SHORT_ROLLOUT.md) | `archive/docs/RUNBOOK_SHORT_ROLLOUT.md` | `runbook` | `archived` | `2026-09-20` |
| **`MET-001`** | [XNLH 量化方法论、验证体系与工程卫生准则](METHODOLOGY.md) | `quant/docs/METHODOLOGY.md` | `method` | `active` | `2026-09-11` |
| **`ARC-001`** | [XNLH 回测系统架构与无前视防线地图](BACKTEST_ARCHITECTURE.md) | `quant/docs/BACKTEST_ARCHITECTURE.md` | `method` | `active` | `2026-09-21` |
| **`RUST-CONTRACT-001`** | [XNLH Rust 实盘引擎 · 架构设计契约](RUST_ENGINE_CONTRACT.md) | `quant/docs/RUST_ENGINE_CONTRACT.md` | `standard` | `active` | `2026-09-20` |
| **`GO-CONTRACT-001`** | [XNLH Go 外测运维工具 · 架构设计与红线契约](GO_OPS_CONTRACT.md) | `quant/docs/GO_OPS_CONTRACT.md` | `standard` | `active` | `2026-09-23` |
| **`DAT-001`** | [HL WS trades 数据字典（采集合约）](TRADES_DATA_DICT.md) | `quant/docs/TRADES_DATA_DICT.md` | `standard` | `active` | `2026-09-21` |
| **`ARC-002`** | [XNLH 历史生产代码与过程报告归档](../../archive/README.md) | `archive/README.md` | `standard` | `active` | `2026-09-18` |
| **`MOD-001`** | [quant 顶层模块与子系统导航](../../quant/README.md) | `quant/README.md` | `module` | `active` | `2026-09-21` |
| **`MOD-002`** | [交易域模块 — 冻结基准 (Python) 与选股/面板在役依赖](../../quant/trading/README.md) | `quant/trading/README.md` | `module` | `active` | `2026-09-21` |
| **`MOD-003`** | [即插即用量化因子开发指南](../../quant/trading/factors/README.md) | `quant/trading/factors/README.md` | `module` | `active` | `2026-09-21` |
| **`MOD-004`** | [策略—资产适配选股与自适应池轮换](../../quant/universe/README.md) | `quant/universe/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-005`** | [高保真永续合约回测引擎与对账体系](../../quant/backtest/README.md) | `quant/backtest/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-006`** | [实时作战监控面板 (terminal_v6)](../../quant/dashboard/README.md) | `quant/dashboard/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-007`** | [数据管理与时序存储子系统](../../quant/data/README.md) | `quant/data/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-008`** | [Hyperliquid 去中心化 L1 子系统架构手册](../../quant/hl/README.md) | `quant/hl/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-009`** | [独立量化策略与因子研发沙盒](../../quant/research/README.md) | `quant/research/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-010`** | [Rust 生产核心 — 实盘引擎、运维工具链与高性能计算层](../../quant-rs/README.md) | `quant-rs/README.md` | `module` | `active` | `2026-09-20` |
| **`MOD-013`** | [Go 外测机动运维与统一管控工具集](../../quant-go/README.md) | `quant-go/README.md` | `module` | `active` | `2026-09-23` |
| **`MOD-014`** | [XNLH 脚本资产架构与职责分类图谱](../../quant/scripts/README.md) | `quant/scripts/README.md` | `module` | `active` | `2026-09-24` |
| **`MOD-011`** | [欧式期权量化子项目手册 (归档)](../../archive/legacy_options/README.md) | `archive/legacy_options/README.md` | `module` | `archived` | `2026-09-18` |
| **`MOD-012`** | [OKX 永续合约定投系统手册 (归档)](../../archive/legacy_dca/README.md) | `archive/legacy_dca/README.md` | `module` | `archived` | `2026-09-18` |
| **`REP-001`** | [历史阶段报告与交接底稿归档](../../archive/reports/) | `archive/reports/` | `log` | `archived` | `2026-09-18` |
| **`AUD-001`** | [对账脚本覆盖完整性扫描 (归档)](../../archive/docs/AUDIT_RECONCILE_COVERAGE.md) | `archive/docs/AUDIT_RECONCILE_COVERAGE.md` | `log` | `archived` | `2026-09-22` |
| **`LOG-001`** | [平台历史版本发布日志与战报归档](../../archive/docs/CHANGELOG_HISTORY.md) | `archive/docs/CHANGELOG_HISTORY.md` | `log` | `archived` | `2026-09-26` |
| **`LOG-002`** | [选股轮换 Rust 接管前三缺口补齐与双轨对账报告](ROTATE_TAKEOVER_PARITY_20260929.md) | `quant/docs/ROTATE_TAKEOVER_PARITY_20260929.md` | `log` | `active` | `2026-09-29` |
| **`LOG-003`** | [2026-09-29 轮换日全程工作台账 (从交办到收口)](SESSION_LOG_20260929.md) | `quant/docs/SESSION_LOG_20260929.md` | `log` | `active` | `2026-09-29` |

## 已清理文档去向（2026-09-20 合并后删除，全文见 git 历史）

> 2026-09-20 文档治理：内容已并入现行文档的过渡性文档按下表清理（不保留 deprecated 副本）。
> 任何一份都可用 `git show <sha>:quant/docs/<file>` 取回全文。

| 已删 doc_id | 文件 | 内容去向 |
|:---|:---|:---|
| `HND-001` | `HANDOVER-20260920.md` | 状态 → `STATUS.md`；决策 → `DECISIONS.md`（DEC-20260920-01..05）；待办 → `TASK_BOARD.md`；回滚/观察 → `RUN-003` |
| `PLAN-RUST-CONV-001` | `RUST_CONVERGENCE_EXECUTION_PLAN.md` | 工作已于 2026-09-18 完成 → `CLAUDE.md` V26.4.24 + `DECISIONS.md` [DEC-20260916-01] |
| `MAP-001` | `PY_MODULE_MAP.md` | 未决项 → `TASK_BOARD.md`（T-OBS-1..3 / T-AUDIT-1）；移植对照已完成 |
| `PLAN-001` | `PLAN-001-RUST-UNIVERSE.md` | 选股归属定案 → `DECISIONS.md` [DEC-20260919-03]（Python 承担，Rust 保留地基） |
| `RUN-002` | `CUTOVER_SOP_HL.md` | 割接已于 2026-09-12 完成；执行步骤保留在 `TASK_BOARD.md` 割接章节 |
| `RFC-001` | `RESEARCH_ROADMAP_HL.md` | 研究边界原则 → `quant/research/README.md`；课题登记在 `TASK_BOARD.md` |

## 已清理文档去向（2026-09-21 第二轮治理）

> 2026-09-21 文档治理：重叠/陈旧文档合并入现行文档后删除（不保留 deprecated 副本）。
> 全文可用 `git show <sha>:quant/docs/<file>` 取回。

| 已删 doc_id | 文件 | 内容去向 |
|:---|:---|:---|
| `OPS-001` | `OPS_NOTES.md` | 并入 `RUN-001 SYSTEM_MANUAL.md` **§十九 云端运维陷阱与传输纪律**（SSH/代理双端口/scp -O/WSL 引号陷阱/去 CR/日志错位/logrotate/巡检/部署/QPS 纪律全量保留）|
| `REG-001` | `CONTRACT_MAPPING_REGISTRY.md` | 时钟归属规范（KORU NYSE / SAMSUNG GDR 防雷）→ `RUN-001 §4.3`；历史池映射表本体**不保留** —— 合约字段以代码（SymbolResolver / market_calendar）与交易所数据为准 |

## 已归档文档去向（2026-09-26 第三轮治理）

> 2026-09-26 文档治理：历史大体积台账与完结专项报告迁移至 `archive/docs/`，现行活跃文档保持聚焦瘦身。

| 归档 doc_id | 文件 | 说明与去向 |
|:---|:---|:---|
| `TSK-001 (历史)` | `archive/docs/TASK_BOARD_20260920.md` | 2026-09-20 及之前历史已完成工单台账 (~135 KB) 归档，现行 `TASK_BOARD.md` 仅留活跃任务 |
| `DEC-001 (历史)` | `archive/docs/DECISIONS_ARCHIVE_20260920.md` | 2026-09-20 及之前早期架构决策台账 (~131 KB) 归档，现行 `DECISIONS.md` 仅留活跃与近期决策 |
| `LOG-001` | `archive/docs/CHANGELOG_HISTORY.md` | `CLAUDE.md` 顶部 25 轮早期发布战报剥离归档 |
| `RUN-003` | `archive/docs/RUNBOOK_SHORT_ROLLOUT.md` | 做空恢复观察期已过（T-72 稳健运行），SOP 移入冷归档 |
| `AUD-001` | `archive/docs/AUDIT_RECONCILE_COVERAGE.md` | 对账脚本覆盖扫描已完结，移入冷归档 |

## 维护纪律（STD-001 §10）

- 新增文档：先取唯一 `doc_id`、套用类型页眉，再登记本表；`type` 不得自创。
- 现行状态只有一篇：`STA-001 STATUS.md`；任务入口只有一处：`TSK-001 TASK_BOARD.md`。
- 内容被并入他文的过渡文档：**合并后即删除**（用户 2026-09-20 指示，替代 STD-001 §4 的
  deprecated 保留策略的过渡文档例外），并在上表登记去向；历史全文由 git 保存。
- 运行时数字（余额/持仓/成交/池成员）一律不写入本文档体系，只属于账本与数据库。
