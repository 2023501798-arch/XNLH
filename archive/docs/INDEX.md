# 归档主题与全文目录

维护者 codex；整理基点 main@9b38e65a71c02bdc97a9b7d7fe68dd64f9122cf3。覆盖本次全部已跟踪归档 Markdown，并纳入本批新增阶段知识总览。

**归档保留知识和证据；本目录负责查找，不替代当前任务、决定或状态。** 原始正文、失败轮、脚本和附件保留原路径，未重新审计或验收每个历史结论。

先读[阶段知识总览](SYSTEM_KNOWLEDGE_20261101.md)，再选主题；当前工作见[任务面板](../../quant/docs/TASK_BOARD.md)，设计理由见[决定文档](../../quant/docs/DECISIONS.md)，运行时间点见[STATUS](../../quant/docs/STATUS.md)。

## 阅读口径

- 材料类型是按文件名、位置和首标题整理的检索标签，不表示已经通过、已经发布或政策生效。
- 日期仅提取路径中的完整 YYYYMMDD；— 表示路径未含完整日期，不推断最后核验时间。
- 标题沿用原文首个一级标题，路径是稳定定位依据；同名 REPORT/README 按所属目录区分。
- 旧报告中的路径、参数和待合/待发布保留当时记录，之后的变更沿阶段总览与决定/发布记录追溯。
- 旧索引原文保留在页尾历史块；原来的 active、路径拼写及治理要求按当时文本展示，不能替代当前根文档地图和规则。

## 主题入口

| 主题 | 文档数 |
|---|---:|
| [系统边界、路径与历史决定](#archive-system) | 32 |
| [订单、持仓与风控](#archive-execution) | 23 |
| [账户证据与成本](#archive-accounting) | 26 |
| [共同底座与市场时钟](#archive-foundation) | 16 |
| [研究、回测与选股](#archive-research) | 41 |
| [面板、运维与数据采集](#archive-operations) | 29 |
| [发布、环境与工程验证](#archive-release) | 39 |
| [冻结实现与历史原型](#archive-legacy) | 5 |

合计 **211 篇 Markdown**。原有1272件已跟踪归档文件、205篇Markdown；含本批前端核查共1317件归档文件，分类与哈希对应本候选。

原始附件分布在各报告同目录及 archive/research、archive/scripts 等位置；[机器可读目录](ARCHIVE_CATALOG_20261101.json)记录文档内容摘要与盘点范围。它不是全部附件逐件的审计证明。

<a id="archive-system"></a>

## 系统边界、路径与历史决定

| 原标题与原路径 | 材料类型 | 文件名日期 |
|---|---|---|
| [XNLH 平台历史归档与架构演进总索引 (Archive Index)](../README.md)<br><code>archive/README.md</code> | 目录导航 | — |
| [C 批：资产保留与点名处置](ASSET_RETENTION_CODEX_20261027.md)<br><code>archive/docs/ASSET_RETENTION_CODEX_20261027.md</code> | 阶段记录 | 2026-10-27 |
| [XNLH 平台历史版本发布日志归档 (Changelog History)](CHANGELOG_HISTORY.md)<br><code>archive/docs/CHANGELOG_HISTORY.md</code> | 历史台账 | — |
| [2026-10-19 项目交接与上下文维护（codex）](CONTEXT_CLOSEOUT_20261019.md)<br><code>archive/docs/CONTEXT_CLOSEOUT_20261019.md</code> | 历史台账 | 2026-10-19 |
| [DECISIONS_ARCHIVE_20260920.md](DECISIONS_ARCHIVE_20260920.md)<br><code>archive/docs/DECISIONS_ARCHIVE_20260920.md</code> | 历史台账 | 2026-09-20 |
| [目录职责整理（codex；2026-10-26）](DIRECTORY_CLARITY_CODEX_20261026.md)<br><code>archive/docs/DIRECTORY_CLARITY_CODEX_20261026.md</code> | 阶段记录 | 2026-10-26 |
| [XNLH 长期工程蓝图](ENGINEERING_ROADMAP_CODEX_20261028.md)<br><code>archive/docs/ENGINEERING_ROADMAP_CODEX_20261028.md</code> | 计划或政策备选 | 2026-10-28 |
| [证据归集与任务状态收尾（codex，2026-10-30）](EVIDENCE_CLOSEOUT_CODEX_20261030.md)<br><code>archive/docs/EVIDENCE_CLOSEOUT_CODEX_20261030.md</code> | 调查或核查 | 2026-10-30 |
| [XNLH 全局文档索引总表 (Documentation Index)](INDEX.md)<br><code>archive/docs/INDEX.md</code> | 目录导航 | — |
| [T-OPS-32 总项收口与剩余范围（codex；2026-10-21）](OPS32_CLOSEOUT_CODEX_20261021.md)<br><code>archive/docs/OPS32_CLOSEOUT_CODEX_20261021.md</code> | 阶段记录 | 2026-10-21 |
| [ROADMAP.md — 路线图与需求池](ROADMAP.md)<br><code>archive/docs/ROADMAP.md</code> | 计划或政策备选 | — |
| [XNLH 文档规格 v1](STD-001-docs-spec.md)<br><code>archive/docs/STD-001-docs-spec.md</code> | 契约或设计 | — |
| [XNLH 现役系统审核 — 2026-10-13](SYSTEM_AUDIT_20261013.md)<br><code>archive/docs/SYSTEM_AUDIT_20261013.md</code> | 调查或核查 | 2026-10-13 |
| [2026-10-16 本批统一候选清单](SYSTEM_BATCH_20261016.md)<br><code>archive/docs/SYSTEM_BATCH_20261016.md</code> | 阶段记录 | 2026-10-16 |
| [XNLH 系统边界与整理方案（2026-10-27）](SYSTEM_BOUNDARIES_20261027.md)<br><code>archive/docs/SYSTEM_BOUNDARIES_20261027.md</code> | 调查或核查 | 2026-10-27 |
| [2026-10-14 工作尾项收尾（codex）](SYSTEM_CLOSEOUT_20261014.md)<br><code>archive/docs/SYSTEM_CLOSEOUT_20261014.md</code> | 阶段记录 | 2026-10-14 |
| [XNLH 运行示意图](SYSTEM_FLOW_20261028.md)<br><code>archive/docs/SYSTEM_FLOW_20261028.md</code> | 阶段记录 | 2026-10-28 |
| [XNLH 阶段知识总览（2026-11-01）](SYSTEM_KNOWLEDGE_20261101.md)<br><code>archive/docs/SYSTEM_KNOWLEDGE_20261101.md</code> | 阶段知识导航 | 2026-11-01 |
| [SYSTEM_MANUAL.md — 系统运维手册](SYSTEM_MANUAL.md)<br><code>archive/docs/SYSTEM_MANUAL.md</code> | 阶段记录 | — |
| [本地与云端实物边界核对（2026-10-27）](SYSTEM_PHYSICAL_INVENTORY_20261027.md)<br><code>archive/docs/SYSTEM_PHYSICAL_INVENTORY_20261027.md</code> | 调查或核查 | 2026-10-27 |
| [XNLH 现役调用、数据与安全边界调查（2026-10-27）](SYSTEM_SURVEY_20261027.md)<br><code>archive/docs/SYSTEM_SURVEY_20261027.md</code> | 调查或核查 | 2026-10-27 |
| [1. 验证本地代码与测试门禁 (WSL 环境)](TASK_BOARD_20260920.md)<br><code>archive/docs/TASK_BOARD_20260920.md</code> | 历史台账 | 2026-09-20 |
| [XNLH 历史任务看板归档 (2026-09-23 轮次: Go 外测运维工具集 xnlh-ctl 与生产去杂)](TASK_BOARD_20260923.md)<br><code>archive/docs/TASK_BOARD_20260923.md</code> | 历史台账 | 2026-09-23 |
| [XNLH 历史任务看板归档 (2026-09-24 ~ 2026-10-06 轮次: 订单流检验 · 闭包正名 · 信号加固)](TASK_BOARD_20261006.md)<br><code>archive/docs/TASK_BOARD_20261006.md</code> | 历史台账 | 2026-10-06 |
| [T-OPS-32 路径尾项修复与验证](T_OPS_32_PATH_TAIL_FIX_CODEX_20261021.md)<br><code>archive/docs/T_OPS_32_PATH_TAIL_FIX_CODEX_20261021.md</code> | 实现与修复 | 2026-10-21 |
| [T-OPS-32 路径尾项核查与下一批最小修复计划](T_OPS_32_PATH_TAIL_PLAN_CODEX_20261021.md)<br><code>archive/docs/T_OPS_32_PATH_TAIL_PLAN_CODEX_20261021.md</code> | 计划或政策备选 | 2026-10-21 |
| [T-OPS-32 Rust 运维目录与日报失败边界修复](T_OPS_32_RUST_PATH_FIX_CODEX_20261021.md)<br><code>archive/docs/T_OPS_32_RUST_PATH_FIX_CODEX_20261021.md</code> | 实现与修复 | 2026-10-21 |
| [T-OPS-32 第三批：Rust 运维目录与日报失败边界](T_OPS_32_RUST_PATH_PLAN_CODEX_20261021.md)<br><code>archive/docs/T_OPS_32_RUST_PATH_PLAN_CODEX_20261021.md</code> | 计划或政策备选 | 2026-10-21 |
| [Production Status](system-boundaries-20261027/STATUS.before.md)<br><code>archive/docs/system-boundaries-20261027/STATUS.before.md</code> | 历史台账 | 2026-10-27 |
| [XNLH 项目任务总看板 (TASK_BOARD)](system-boundaries-20261027/TASK_BOARD.before.md)<br><code>archive/docs/system-boundaries-20261027/TASK_BOARD.before.md</code> | 历史台账 | 2026-10-27 |
| [XNLH 今晚讨论总结与交接报告 (2026-09-10)](../reports/HANDOVER_SUMMARY_20260910.md)<br><code>archive/reports/HANDOVER_SUMMARY_20260910.md</code> | 历史报告 | 2026-09-10 |
| [Hyperliquid (HL) 生产级无缝迁移工程待办清单 (Task Backlog)](../reports/HL_MIGRATION_BACKLOG_20260908.md)<br><code>archive/reports/HL_MIGRATION_BACKLOG_20260908.md</code> | 历史报告 | 2026-09-08 |

<a id="archive-execution"></a>

## 订单、持仓与风控

| 原标题与原路径 | 材料类型 | 文件名日期 |
|---|---|---|
| [EXIT-RESIDUAL 剩仓数量修复（codex；2026-10-21）](EXIT_RESIDUAL_FIX_CODEX_20261021.md)<br><code>archive/docs/EXIT_RESIDUAL_FIX_CODEX_20261021.md</code> | 实现与修复 | 2026-10-21 |
| [旧仓退出与状态切换组合核查（codex；2026-10-21）](EXIT_STATE_COMBINATIONS_CODEX_20261021.md)<br><code>archive/docs/EXIT_STATE_COMBINATIONS_CODEX_20261021.md</code> | 阶段记录 | 2026-10-21 |
| [EF-01 外部全平成交证据修复（codex）](EXTERNAL_CLOSE_FIX_CODEX_20261021.md)<br><code>archive/docs/EXTERNAL_CLOSE_FIX_CODEX_20261021.md</code> | 实现与修复 | 2026-10-21 |
| [EF-02 外部部分减仓核查与最小修复计划](EXTERNAL_REDUCTION_AUDIT_CODEX_20261022.md)<br><code>archive/docs/EXTERNAL_REDUCTION_AUDIT_CODEX_20261022.md</code> | 调查或核查 | 2026-10-22 |
| [EF-02 外部部分减仓修复 — codex — 2026-10-22](EXTERNAL_REDUCTION_FIX_CODEX_20261022.md)<br><code>archive/docs/EXTERNAL_REDUCTION_FIX_CODEX_20261022.md</code> | 实现与修复 | 2026-10-22 |
| [外部资金与账本/风控衔接核查（codex；2026-10-21）](EXTERNAL_STATE_AUDIT_CODEX_20261021.md)<br><code>archive/docs/EXTERNAL_STATE_AUDIT_CODEX_20261021.md</code> | 调查或核查 | 2026-10-21 |
| [2026-10-30 实盘止损成交漏记修复](LIVE_TRADE_LOSS_LEDGER_INCIDENT_CODEX_20261030.md)<br><code>archive/docs/LIVE_TRADE_LOSS_LEDGER_INCIDENT_CODEX_20261030.md</code> | 阶段记录 | 2026-10-30 |
| [风险决定依据审计（codex，2026-10-24 UTC）](RISK_DECISION_AUDIT_CODEX_20261024.md)<br><code>archive/docs/RISK_DECISION_AUDIT_CODEX_20261024.md</code> | 调查或核查 | 2026-10-24 |
| [T-FIX-20261017-RS-POSITION-INPUT 持仓解析输入离线核查与最小修复实施报告](RS_POSITION_INPUT_AUDIT_20261017.md)<br><code>archive/docs/RS_POSITION_INPUT_AUDIT_20261017.md</code> | 调查或核查 | 2026-10-17 |
| [XNLH Rust 实盘引擎 · 架构设计契约](RUST_ENGINE_CONTRACT.md)<br><code>archive/docs/RUST_ENGINE_CONTRACT.md</code> | 契约或设计 | — |
| [STOP02 Rust 运维对账子项 B 实施与验证证据报告（agy；2026-10-17）](STOP02_RS_20261017.md)<br><code>archive/docs/STOP02_RS_20261017.md</code> | 实现与修复 | 2026-10-17 |
| [STOP-03：撤单结果不确定时的追踪、重试与重启恢复报告（最终全量门禁验收版）](STOP03_CANCEL_LIFECYCLE_20261018.md)<br><code>archive/docs/STOP03_CANCEL_LIFECYCLE_20261018.md</code> | 实现与修复 | 2026-10-18 |
| [STOP03 最终代码验收（codex；2026-10-18）](STOP03_FINAL_ACCEPTANCE_CODEX_20261018.md)<br><code>archive/docs/STOP03_FINAL_ACCEPTANCE_CODEX_20261018.md</code> | 验证或复核 | 2026-10-18 |
| [STOP03 预审通过（codex；2026-10-18）](STOP03_PREREVIEW_PASS_CODEX_20261018.md)<br><code>archive/docs/STOP03_PREREVIEW_PASS_CODEX_20261018.md</code> | 验证或复核 | 2026-10-18 |
| [STOP03 第四轮预审（codex；2026-10-18）](STOP03_RECHECK3_CODEX_20261018.md)<br><code>archive/docs/STOP03_RECHECK3_CODEX_20261018.md</code> | 验证或复核 | 2026-10-18 |
| [STOP01 与门禁修复统一验收（codex；2026-10-16）](STOP_GATE_ACCEPTANCE_CODEX_20261016.md)<br><code>archive/docs/STOP_GATE_ACCEPTANCE_CODEX_20261016.md</code> | 验证或复核 | 2026-10-16 |
| [T-AUD-01 持仓保护修复记录](T_AUD_01_POSITION_PROTECTION_20261013.md)<br><code>archive/docs/T_AUD_01_POSITION_PROTECTION_20261013.md</code> | 阶段记录 | 2026-10-13 |
| [T-AUD-02 门禁隔离与合并候选](T_AUD_02_GATE_ISOLATION_20261013.md)<br><code>archive/docs/T_AUD_02_GATE_ISOLATION_20261013.md</code> | 阶段记录 | 2026-10-13 |
| [T-AUD-03 剩余九项审核问题修复](T_AUD_03_REMAINING_FIXES_20261013.md)<br><code>archive/docs/T_AUD_03_REMAINING_FIXES_20261013.md</code> | 实现与修复 | 2026-10-13 |
| [T-AUD-04 联合验证与顺序合入](T_AUD_04_JOINT_VERIFICATION.md)<br><code>archive/docs/T_AUD_04_JOINT_VERIFICATION.md</code> | 验证或复核 | — |
| [T-FIX-20261018-OPEN01: 开仓生命周期与未决订单恢复集中返工报告 (R1–R6)](T_FIX_20261018_OPEN01_REVIEW_REPORT.md)<br><code>archive/docs/T_FIX_20261018_OPEN01_REVIEW_REPORT.md</code> | 调查或核查 | 2026-10-18 |
| [BUG_AUDIT_20260823 — 三路深审发现台账与处置](../reports/BUG_AUDIT_20260823.md)<br><code>archive/reports/BUG_AUDIT_20260823.md</code> | 调查或核查 | 2026-08-23 |
| [Hyperliquid 执行链路白盒审计与修复闭环报告 (T-22 ~ T-24)](../reports/HL_EXEC_AUDIT_FIX_20260912.md)<br><code>archive/reports/HL_EXEC_AUDIT_FIX_20260912.md</code> | 调查或核查 | 2026-09-12 |

<a id="archive-accounting"></a>

## 账户证据与成本

| 原标题与原路径 | 材料类型 | 文件名日期 |
|---|---|---|
| [账户证据自动采集实现与本地验收（codex；2026-10-23）](ACCOUNT_COLLECTOR_FIX_CODEX_20261023.md)<br><code>archive/docs/ACCOUNT_COLLECTOR_FIX_CODEX_20261023.md</code> | 实现与修复 | 2026-10-23 |
| [账户证据自动采集接线工单（codex；2026-10-23）](ACCOUNT_COLLECTOR_RUNTIME_PLAN_CODEX_20261023.md)<br><code>archive/docs/ACCOUNT_COLLECTOR_RUNTIME_PLAN_CODEX_20261023.md</code> | 计划或政策备选 | 2026-10-23 |
| [账户流水与真实成本证据基础（codex；2026-10-23）](ACCOUNT_EVIDENCE_FIX_CODEX_20261023.md)<br><code>archive/docs/ACCOUNT_EVIDENCE_FIX_CODEX_20261023.md</code> | 调查或核查 | 2026-10-23 |
| [EF-03资金流与EF-04真实成本接入方案（codex；2026-10-23）](CASHFLOW_COST_POLICY_CODEX_20261023.md)<br><code>archive/docs/CASHFLOW_COST_POLICY_CODEX_20261023.md</code> | 阶段记录 | 2026-10-23 |
| [本金流水与资金流中性风控核查（codex；2026-10-25）](CASHFLOW_NAV_AUDIT_CODEX_20261025.md)<br><code>archive/docs/CASHFLOW_NAV_AUDIT_CODEX_20261025.md</code> | 调查或核查 | 2026-10-25 |
| [真实手续费侧账与订单归属实现](COST_ATTRIBUTION_FIX_CODEX_20261023.md)<br><code>archive/docs/COST_ATTRIBUTION_FIX_CODEX_20261023.md</code> | 实现与修复 | 2026-10-23 |
| [EF-04 真实成本归因：下一批最小范围](COST_ATTRIBUTION_PLAN_CODEX_20261023.md)<br><code>archive/docs/COST_ATTRIBUTION_PLAN_CODEX_20261023.md</code> | 计划或政策备选 | 2026-10-23 |
| [成本侧账旧归档结构兼容修复](COST_LEGACY_ARCHIVE_FIX_CODEX_20261024.md)<br><code>archive/docs/COST_LEGACY_ARCHIVE_FIX_CODEX_20261024.md</code> | 实现与修复 | 2026-10-24 |
| [成本只读可信性接口实施与验证](COST_TRUST_FIX_CODEX_20261024.md)<br><code>archive/docs/COST_TRUST_FIX_CODEX_20261024.md</code> | 实现与修复 | 2026-10-24 |
| [资金费与成本可信性：核查和下一批范围](FUNDING_FINALITY_SCOPE_CODEX_20261024.md)<br><code>archive/docs/FUNDING_FINALITY_SCOPE_CODEX_20261024.md</code> | 阶段记录 | 2026-10-24 |
| [本地副本复核入口](FUNDING_IDENTITY_20261025/REPRODUCTION.md)<br><code>archive/docs/FUNDING_IDENTITY_20261025/REPRODUCTION.md</code> | 调查或核查 | 2026-10-25 |
| [资金费身份与归属：闭环条件和停止线（codex）](FUNDING_IDENTITY_CLOSURE_CODEX_20261025.md)<br><code>archive/docs/FUNDING_IDENTITY_CLOSURE_CODEX_20261025.md</code> | 调查或核查 | 2026-10-25 |
| [资金费、连亏与资金流：证据核查（codex；2026-10-24 UTC）](FUNDING_RISK_EVIDENCE_CODEX_20261024.md)<br><code>archive/docs/FUNDING_RISK_EVIDENCE_CODEX_20261024.md</code> | 调查或核查 | 2026-10-24 |
| [资金费、连亏和份额净值：共同实施草案（待确认）](FUNDING_RISK_POLICY_OPTIONS_CODEX_20261024.md)<br><code>archive/docs/FUNDING_RISK_POLICY_OPTIONS_CODEX_20261024.md</code> | 计划或政策备选 | 2026-10-24 |
| [风险决定与核实手续费的只读差异（codex，2026-10-25任务日）](PNL_COST_COMPARISON_FIX_CODEX_20261025.md)<br><code>archive/docs/PNL_COST_COMPARISON_FIX_CODEX_20261025.md</code> | 实现与修复 | 2026-10-25 |
| [净盈亏与连亏：本阶段政策及只读差异核对实施规格](PNL_LOSS_POLICY_SPEC_CODEX_20261025.md)<br><code>archive/docs/PNL_LOSS_POLICY_SPEC_CODEX_20261025.md</code> | 阶段记录 | 2026-10-25 |
| [本金候选分类与只读缺口摘要（codex；2026-10-25）](PRINCIPAL_CANDIDATES_FIX_CODEX_20261025.md)<br><code>archive/docs/PRINCIPAL_CANDIDATES_FIX_CODEX_20261025.md</code> | 实现与修复 | 2026-10-25 |
| [账户证据自动采集发布前检](T_DEP_20261023_ACCOUNT_COLLECTOR_CODEX.md)<br><code>archive/docs/T_DEP_20261023_ACCOUNT_COLLECTOR_CODEX.md</code> | 发布记录 | 2026-10-23 |
| [账户证据基础生产发布 — codex — 2026-10-23](T_DEP_20261023_ACCOUNT_EVIDENCE_CODEX.md)<br><code>archive/docs/T_DEP_20261023_ACCOUNT_EVIDENCE_CODEX.md</code> | 发布记录 | 2026-10-23 |
| [手续费侧账生产发布前检](T_DEP_20261024_COST_ATTRIBUTION_CODEX.md)<br><code>archive/docs/T_DEP_20261024_COST_ATTRIBUTION_CODEX.md</code> | 发布记录 | 2026-10-24 |
| [旧归档兼容补发布准备（codex）](T_DEP_20261024_COST_LEGACY_CODEX.md)<br><code>archive/docs/T_DEP_20261024_COST_LEGACY_CODEX.md</code> | 发布记录 | 2026-10-24 |
| [成本可信性接口：real单件发布前检](T_DEP_20261024_COST_TRUST_CODEX.md)<br><code>archive/docs/T_DEP_20261024_COST_TRUST_CODEX.md</code> | 发布记录 | 2026-10-24 |
| [退出风险与费用只读差异：生产部署执行收据](T_DEP_20261025_PNL_COST_COMPARISON_EXECUTION_CODEX.md)<br><code>archive/docs/T_DEP_20261025_PNL_COST_COMPARISON_EXECUTION_CODEX.md</code> | 发布记录 | 2026-10-25 |
| [退出风险与费用只读差异：单件 real 发布前检](T_DEP_20261025_PNL_COST_COMPARISON_PREFLIGHT_CODEX.md)<br><code>archive/docs/T_DEP_20261025_PNL_COST_COMPARISON_PREFLIGHT_CODEX.md</code> | 发布预检 | 2026-10-25 |
| [本金候选只读评估：生产部署执行收据（codex；2026-10-25）](T_DEP_20261025_PRINCIPAL_CANDIDATES_EXECUTION_CODEX.md)<br><code>archive/docs/T_DEP_20261025_PRINCIPAL_CANDIDATES_EXECUTION_CODEX.md</code> | 发布记录 | 2026-10-25 |
| [本金候选只读评估：real发布前检（codex；2026-10-25）](T_DEP_20261025_PRINCIPAL_CANDIDATES_PREFLIGHT_CODEX.md)<br><code>archive/docs/T_DEP_20261025_PRINCIPAL_CANDIDATES_PREFLIGHT_CODEX.md</code> | 发布预检 | 2026-10-25 |

<a id="archive-foundation"></a>

## 共同底座与市场时钟

| 原标题与原路径 | 材料类型 | 文件名日期 |
|---|---|---|
| [U2 资产身份统一实施与验证](ASSET_IDENTITY_U2_CODEX_20261028.md)<br><code>archive/docs/ASSET_IDENTITY_U2_CODEX_20261028.md</code> | 阶段记录 | 2026-10-28 |
| [U1：日历共享契约归位](CALENDAR_CONTRACTS_U1_CODEX_20261028.md)<br><code>archive/docs/CALENDAR_CONTRACTS_U1_CODEX_20261028.md</code> | 契约或设计 | 2026-10-28 |
| [市场日历与面板时钟修复（codex，2026-10-28）](MARKET_CALENDAR_FIX_CODEX_20261028.md)<br><code>archive/docs/MARKET_CALENDAR_FIX_CODEX_20261028.md</code> | 实现与修复 | 2026-10-28 |
| [市场时钟A批：共用日历底座（codex，2026-10-28）](MARKET_CLOCK_FOUNDATION_CODEX_20261028.md)<br><code>archive/docs/MARKET_CLOCK_FOUNDATION_CODEX_20261028.md</code> | 阶段记录 | 2026-10-28 |
| [全链路市场时钟调查与实施建议（codex，2026-10-28）](MARKET_CLOCK_INVESTIGATION_CODEX_20261028.md)<br><code>archive/docs/MARKET_CLOCK_INVESTIGATION_CODEX_20261028.md</code> | 调查或核查 | 2026-10-28 |
| [全链路市场时钟调查计划（codex，2026-10-28）](MARKET_CLOCK_INVESTIGATION_PLAN_CODEX_20261028.md)<br><code>archive/docs/MARKET_CLOCK_INVESTIGATION_PLAN_CODEX_20261028.md</code> | 计划或政策备选 | 2026-10-28 |
| [SD-01 时段数据源边界与缓存修复（codex；2026-10-22）](SESSION_SOURCE_FIX_CODEX_20261022.md)<br><code>archive/docs/SESSION_SOURCE_FIX_CODEX_20261022.md</code> | 实现与修复 | 2026-10-22 |
| [U1/U2 联合合入验收](SHARED_FOUNDATION_JOINT_ACCEPTANCE_CODEX_20261029.md)<br><code>archive/docs/SHARED_FOUNDATION_JOINT_ACCEPTANCE_CODEX_20261029.md</code> | 验证或复核 | 2026-10-29 |
| [统一接口调查与维护方案](SHARED_INTERFACES_SURVEY_CODEX_20261028.md)<br><code>archive/docs/SHARED_INTERFACES_SURVEY_CODEX_20261028.md</code> | 调查或核查 | 2026-10-28 |
| [U3：三种有效profile与只读配置来源统一](STRATEGY_PROFILES_U3_IMPLEMENTATION_CODEX_20261029.md)<br><code>archive/docs/STRATEGY_PROFILES_U3_IMPLEMENTATION_CODEX_20261029.md</code> | 实现与修复 | 2026-10-29 |
| [U3：有效参数与只读配置接口调查、实施计划](STRATEGY_PROFILES_U3_PLAN_CODEX_20261029.md)<br><code>archive/docs/STRATEGY_PROFILES_U3_PLAN_CODEX_20261029.md</code> | 计划或政策备选 | 2026-10-29 |
| [日历A批：合入与五件Python发布准备](T_DEP_20261028_CALENDAR_A_CODEX.md)<br><code>archive/docs/T_DEP_20261028_CALENDAR_A_CODEX.md</code> | 发布记录 | 2026-10-28 |
| [U1/U2/U3共享底座：合入与发布预检（2026-10-29，codex）](T_DEP_20261029_SHARED_FOUNDATION_CODEX.md)<br><code>archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md</code> | 发布记录 | 2026-10-29 |
| [T-OPS-20261015-engine-config-evidence Go 配置接口真实性与消费者证据核查报告](T_OPS_20261016_ENGINE_CONFIG_EVIDENCE.md)<br><code>archive/docs/T_OPS_20261016_ENGINE_CONFIG_EVIDENCE.md</code> | 调查或核查 | 2026-10-16 |
| [T-OPS-32 Python xyz 修复最终验收（codex）](T_OPS_32_PYTHON_XYZ_RELEASE_ACCEPTANCE_20261015.md)<br><code>archive/docs/T_OPS_32_PYTHON_XYZ_RELEASE_ACCEPTANCE_20261015.md</code> | 验证或复核 | 2026-10-15 |
| [T-OPS-32 第一阶段：三端符号契约必要性核查报告 (二次返工校准版)](T_OPS_32_SYMBOL_EVIDENCE_20261014.md)<br><code>archive/docs/T_OPS_32_SYMBOL_EVIDENCE_20261014.md</code> | 调查或核查 | 2026-10-14 |

<a id="archive-research"></a>

## 研究、回测与选股

| 原标题与原路径 | 材料类型 | 文件名日期 |
|---|---|---|
| [BACKTEST_ARCHITECTURE.md — 回测系统架构地图](BACKTEST_ARCHITECTURE.md)<br><code>archive/docs/BACKTEST_ARCHITECTURE.md</code> | 契约或设计 | — |
| [METHODOLOGY.md — 方法论、设计规范与代码卫生准则](METHODOLOGY.md)<br><code>archive/docs/METHODOLOGY.md</code> | 契约或设计 | — |
| [新量化模型接入边界核查（codex，2026-10-15）](MODEL_INTERFACE_REVIEW_20261015.md)<br><code>archive/docs/MODEL_INTERFACE_REVIEW_20261015.md</code> | 调查或核查 | 2026-10-15 |
| [选股轮换 Rust 接管前三缺口补齐与双轨对账报告 (2026-09-29)](ROTATE_TAKEOVER_PARITY_20260929.md)<br><code>archive/docs/ROTATE_TAKEOVER_PARITY_20260929.md</code> | 阶段记录 | 2026-09-29 |
| [T-BT-20261015-parquet-input-identity 实验比较核对实际 Parquet 内容报告](T_BT_20261015_PARQUET_INPUT_IDENTITY.md)<br><code>archive/docs/T_BT_20261015_PARQUET_INPUT_IDENTITY.md</code> | 阶段记录 | 2026-10-15 |
| [Parquet 输入身份预审（codex）](T_BT_20261015_PARQUET_PREREVIEW_CODEX.md)<br><code>archive/docs/T_BT_20261015_PARQUET_PREREVIEW_CODEX.md</code> | 验证或复核 | 2026-10-15 |
| [T-BT-20261015-unknown-model-dispatch 实验模型名分发与回退守卫修复报告](T_BT_20261015_UNKNOWN_MODEL_DISPATCH.md)<br><code>archive/docs/T_BT_20261015_UNKNOWN_MODEL_DISPATCH.md</code> | 阶段记录 | 2026-10-15 |
| [未知模型分派草稿预审（codex）](T_BT_20261016_MODEL_DISPATCH_PREREVIEW_CODEX.md)<br><code>archive/docs/T_BT_20261016_MODEL_DISPATCH_PREREVIEW_CODEX.md</code> | 验证或复核 | 2026-10-16 |
| [T-OPS-32 离线回测数据源边界修复与审阅返工验证报告](T_OPS_32_BACKTEST_SOURCE_BOUNDARY_20261015.md)<br><code>archive/docs/T_OPS_32_BACKTEST_SOURCE_BOUNDARY_20261015.md</code> | 阶段记录 | 2026-10-15 |
| [T-OPS-32 首批非回测路径边界修复（codex；2026-10-20）](T_OPS_32_NON_BACKTEST_FIX_CODEX_20261020.md)<br><code>archive/docs/T_OPS_32_NON_BACKTEST_FIX_CODEX_20261020.md</code> | 实现与修复 | 2026-10-20 |
| [T-OPS-32 非回测调用方数据路径核查与事实边界报告（返工校准版）](T_OPS_32_NON_BACKTEST_PATHS_20261016.md)<br><code>archive/docs/T_OPS_32_NON_BACKTEST_PATHS_20261016.md</code> | 阶段记录 | 2026-10-16 |
| [T-OPS-32 非回测显式目录边界：复现与最小修复计划](T_OPS_32_NON_BACKTEST_PLAN_CODEX_20261020.md)<br><code>archive/docs/T_OPS_32_NON_BACKTEST_PLAN_CODEX_20261020.md</code> | 计划或政策备选 | 2026-10-20 |
| [T-OPS-32 非回测路径报告预审（codex；2026-10-16）](T_OPS_32_NON_BACKTEST_PREREVIEW_CODEX_20261016.md)<br><code>archive/docs/T_OPS_32_NON_BACKTEST_PREREVIEW_CODEX_20261016.md</code> | 验证或复核 | 2026-10-16 |
| [BREADTH_GATE_20260903 — 面包度见顶拐点门禁研究底稿](../reports/BREADTH_GATE_20260903.md)<br><code>archive/reports/BREADTH_GATE_20260903.md</code> | 历史报告 | 2026-09-03 |
| [BREADTH_GATE_STOCK_PURITY_20260906 — 面包度门禁股票纯度与低波抗性优化报告](../reports/BREADTH_GATE_STOCK_PURITY_20260906.md)<br><code>archive/reports/BREADTH_GATE_STOCK_PURITY_20260906.md</code> | 历史报告 | 2026-09-06 |
| [MARKET_TAGS — 每日行情标签台账 (2026-08)](../reports/MARKET_TAGS_202608.md)<br><code>archive/reports/MARKET_TAGS_202608.md</code> | 历史报告 | — |
| [RISK_ENVELOPE_REPORT — 风险包络历史回放报告 (验证线①)](../reports/RISK_ENVELOPE_REPORT.md)<br><code>archive/reports/RISK_ENVELOPE_REPORT.md</code> | 历史报告 | — |
| [T-RES-02 → 用户 (omp, 2026-10-04)](../reports/T-RES-02_result_N57_20261004.md)<br><code>archive/reports/T-RES-02_result_N57_20261004.md</code> | 历史报告 | 2026-10-04 |
| [T-RES-03 · 假突破过滤代理指标 — 结果报告 (2026-10-04, omp)](../reports/T-RES-03_result_20261004.md)<br><code>archive/reports/T-RES-03_result_20261004.md</code> | 历史报告 | 2026-10-04 |
| [XNLH 因子真伪扫描报告 (中间价检验)](../reports/factor_auth_scan_hl_20260911.md)<br><code>archive/reports/factor_auth_scan_hl_20260911.md</code> | 历史报告 | 2026-09-11 |
| [XNLH 因子挖掘评估报告](../reports/factor_mining_hl_20260911.md)<br><code>archive/reports/factor_mining_hl_20260911.md</code> | 历史报告 | 2026-09-11 |
| [dual_mode_1h 失效画像报告 (Gate 0)](../reports/regime_profile_dual_mode.md)<br><code>archive/reports/regime_profile_dual_mode.md</code> | 历史报告 | — |
| [XNLH 研究资产清点与归属分类台账 (2026-09-13)](../research/RESEARCH_TRIAGE_20260913.md)<br><code>archive/research/RESEARCH_TRIAGE_20260913.md</code> | 研究材料 | 2026-09-13 |
| [突破模型历史亏损形态核查（2026-10-30）](../research/backtest-stop-review-20261030/REPORT.md)<br><code>archive/research/backtest-stop-review-20261030/REPORT.md</code> | 研究材料 | 2026-10-30 |
| [2026-10-30 突破回测止损描述性核查（冻结规格）](../research/backtest-stop-review-20261030/spec.md)<br><code>archive/research/backtest-stop-review-20261030/spec.md</code> | 研究材料 | 2026-10-30 |
| [2026-10-29 当晚实际池回放](../research/breakout-replay-20261029/REPORT.md)<br><code>archive/research/breakout-replay-20261029/REPORT.md</code> | 研究材料 | 2026-10-29 |
| [空中花园 · 研究结果台账 (FINDINGS)](../research/hanging_garden/FINDINGS.md)<br><code>archive/research/hanging_garden/FINDINGS.md</code> | 研究材料 | — |
| [空中花园 · L2 采集基础设施 v1 运行手册](../research/hanging_garden/HF_INFRA.md)<br><code>archive/research/hanging_garden/HF_INFRA.md</code> | 研究材料 | — |
| [空中花园 · L2 盘口数据集 数据字典](../research/hanging_garden/L2_DATA_DICT.md)<br><code>archive/research/hanging_garden/L2_DATA_DICT.md</code> | 研究材料 | — |
| [空中花园 (hanging_garden) — 专项研究](../research/hanging_garden/README.md)<br><code>archive/research/hanging_garden/README.md</code> | 研究材料 | — |
| [T-RES-03-A · 影子记录方案 (设计稿, **不部署**)](../research/hanging_garden/SHADOW_RECORD_DESIGN.md)<br><code>archive/research/hanging_garden/SHADOW_RECORD_DESIGN.md</code> | 研究材料 | — |
| [XNLH 数据库报告 · 2026-09-14](../research/lindongbao/DB_REPORT_20260914.md)<br><code>archive/research/lindongbao/DB_REPORT_20260914.md</code> | 研究材料 | 2026-09-14 |
| [凛冬堡 · 结题文档（Decision Brief）](../research/lindongbao/DECISION_BRIEF.md)<br><code>archive/research/lindongbao/DECISION_BRIEF.md</code> | 研究材料 | — |
| [EMA9_EXIT_STUDY — '跌破 EMA9 出场 + 无 EOD 截断' 变体实验 (2026-09-21)](../research/lindongbao/EMA9_EXIT_STUDY_20260921.md)<br><code>archive/research/lindongbao/EMA9_EXIT_STUDY_20260921.md</code> | 研究材料 | 2026-09-21 |
| [XNLH 出场侧 MFE/MAE 路径研究 + Plan C 阶梯消融报告 (ZCode 线方向二)](../research/lindongbao/EXIT_PATH_STUDY_20260912.md)<br><code>archive/research/lindongbao/EXIT_PATH_STUDY_20260912.md</code> | 研究材料 | 2026-09-12 |
| [XNLH Gate ON 替换因子填空研究报告 (用户裁定方向)](../research/lindongbao/GATE_FILL_STUDY_20260912.md)<br><code>archive/research/lindongbao/GATE_FILL_STUDY_20260912.md</code> | 研究材料 | 2026-09-12 |
| [XNLH Gen3 因子进化研究报告 — 趋势加速度设计空间扫描](../research/lindongbao/GEN3_EVOLUTION_STUDY_20260912.md)<br><code>archive/research/lindongbao/GEN3_EVOLUTION_STUDY_20260912.md</code> | 研究材料 | 2026-09-12 |
| [HOLD_SWEEP_STUDY — 持仓时长双旋钮扫描 (2026-09-21)](../research/lindongbao/HOLD_SWEEP_STUDY_20260921.md)<br><code>archive/research/lindongbao/HOLD_SWEEP_STUDY_20260921.md</code> | 研究材料 | 2026-09-21 |
| [凛冬堡 (lindongbao) — 后备因子 / 门禁填空 专项研究](../research/lindongbao/README.md)<br><code>archive/research/lindongbao/README.md</code> | 研究材料 | — |
| [XNLH 选股层消融与 ATR 重排急坠反事实报告 (ZCode 线方向一)](../research/lindongbao/SELECT_ABLATION_STUDY_20260912.md)<br><code>archive/research/lindongbao/SELECT_ABLATION_STUDY_20260912.md</code> | 研究材料 | 2026-09-12 |
| [XNLH 波动率族选股倾斜独立实证报告 (ZCode 线)](../research/lindongbao/VOL_TILT_STUDY_20260912.md)<br><code>archive/research/lindongbao/VOL_TILT_STUDY_20260912.md</code> | 研究材料 | 2026-09-12 |

<a id="archive-operations"></a>

## 面板、运维与数据采集

| 原标题与原路径 | 材料类型 | 文件名日期 |
|---|---|---|
| [采集器停止修复（codex；2026-10-26）](COLLECTOR_SHUTDOWN_FIX_CODEX_20261026.md)<br><code>archive/docs/COLLECTOR_SHUTDOWN_FIX_CODEX_20261026.md</code> | 实现与修复 | 2026-10-26 |
| [B 批成果保留，原面板恢复](DASHBOARD_BACKEND_ONLY_CODEX_20261027.md)<br><code>archive/docs/DASHBOARD_BACKEND_ONLY_CODEX_20261027.md</code> | 阶段记录 | 2026-10-27 |
| [昨晚以来面板改动总评与收尾清单（codex，2026-10-26）](DASHBOARD_CONSOLIDATION_CODEX_20261026.md)<br><code>archive/docs/DASHBOARD_CONSOLIDATION_CODEX_20261026.md</code> | 阶段记录 | 2026-10-26 |
| [面板一致性五项修复（codex；2026-10-26）](DASHBOARD_DATA_CONSISTENCY_FIX_CODEX_20261026.md)<br><code>archive/docs/DASHBOARD_DATA_CONSISTENCY_FIX_CODEX_20261026.md</code> | 实现与修复 | 2026-10-26 |
| [面板费用明细与冗余清理（codex，2026-10-25）](DASHBOARD_DETAILS_CODEX_20261025.md)<br><code>archive/docs/DASHBOARD_DETAILS_CODEX_20261025.md</code> | 阶段记录 | 2026-10-25 |
| [面板手续费与两位显示（codex，2026-10-25）](DASHBOARD_FEE_FORMAT_CODEX_20261025.md)<br><code>archive/docs/DASHBOARD_FEE_FORMAT_CODEX_20261025.md</code> | 阶段记录 | 2026-10-25 |
| [面板时间线复核尾项与回测快照核查（codex；2026-10-26）](DASHBOARD_REVIEW_TAIL_CODEX_20261026.md)<br><code>archive/docs/DASHBOARD_REVIEW_TAIL_CODEX_20261026.md</code> | 调查或核查 | 2026-10-26 |
| [B 批：现有面板运行说明补齐](DASHBOARD_RUNTIME_CODEX_20261027.md)<br><code>archive/docs/DASHBOARD_RUNTIME_CODEX_20261027.md</code> | 阶段记录 | 2026-10-27 |
| [Go Doctor 目标配置与诊断截止时间修复（codex；2026-10-24 UTC）](GO_DOCTOR_TARGET_FIX_CODEX_20261024.md)<br><code>archive/docs/GO_DOCTOR_TARGET_FIX_CODEX_20261024.md</code> | 实现与修复 | 2026-10-24 |
| [Go 运维取证与失败语义修复（codex，2026-10-27）](GO_INSPECTION_FIX_CODEX_20261027.md)<br><code>archive/docs/GO_INSPECTION_FIX_CODEX_20261027.md</code> | 实现与修复 | 2026-10-27 |
| [XNLH Go 外测运维工具 · 架构设计与红线契约 (GO_OPS_CONTRACT)](GO_OPS_CONTRACT.md)<br><code>archive/docs/GO_OPS_CONTRACT.md</code> | 契约或设计 | — |
| [STOP-02 Go 观测入口修复与验证报告（T-FIX-20261017-STOP02-GO）](STOP02_GO_20261017.md)<br><code>archive/docs/STOP02_GO_20261017.md</code> | 实现与修复 | 2026-10-17 |
| [TRADES 数据字典 v1](TRADES_DATA_DICT.md)<br><code>archive/docs/TRADES_DATA_DICT.md</code> | 契约或设计 | — |
| [告警工具发布：已授权前基线核查（codex；2026-10-20）](T_DEP_20261020_ALERT_BASELINE_CODEX.md)<br><code>archive/docs/T_DEP_20261020_ALERT_BASELINE_CODEX.md</code> | 发布记录 | 2026-10-20 |
| [2026-10-20 监控与面板修复发布及收据（codex）](T_DEP_20261020_MONITOR_PREFLIGHT_CODEX.md)<br><code>archive/docs/T_DEP_20261020_MONITOR_PREFLIGHT_CODEX.md</code> | 发布预检 | 2026-10-20 |
| [面板明细定点发布（codex，2026-10-25）](T_DEP_20261025_DASHBOARD_DETAILS_CODEX.md)<br><code>archive/docs/T_DEP_20261025_DASHBOARD_DETAILS_CODEX.md</code> | 发布记录 | 2026-10-25 |
| [面板资金费移除与两位显示发布（codex，2026-10-25）](T_DEP_20261025_DASHBOARD_FEE_FORMAT_CODEX.md)<br><code>archive/docs/T_DEP_20261025_DASHBOARD_FEE_FORMAT_CODEX.md</code> | 发布记录 | 2026-10-25 |
| [采集器停止修复单件发布（codex；2026-10-26）](T_DEP_20261026_COLLECTOR_SHUTDOWN_CODEX.md)<br><code>archive/docs/T_DEP_20261026_COLLECTOR_SHUTDOWN_CODEX.md</code> | 发布记录 | 2026-10-26 |
| [面板五项一致性定点发布（codex；2026-10-26）](T_DEP_20261026_DASHBOARD_DATA_CONSISTENCY_CODEX.md)<br><code>archive/docs/T_DEP_20261026_DASHBOARD_DATA_CONSISTENCY_CODEX.md</code> | 发布记录 | 2026-10-26 |
| [面板时间线定点发布（codex；2026-10-26）](T_DEP_20261026_DASHBOARD_TIMELINE_CODEX.md)<br><code>archive/docs/T_DEP_20261026_DASHBOARD_TIMELINE_CODEX.md</code> | 发布记录 | 2026-10-26 |
| [A/B/C合入、本地工具采用与面板后端发布](T_DEP_20261028_DASHBOARD_BACKEND_CODEX.md)<br><code>archive/docs/T_DEP_20261028_DASHBOARD_BACKEND_CODEX.md</code> | 发布记录 | 2026-10-28 |
| [T-FIX-20261019-GO-HEARTBEAT 修复与集中返工验证报告](T_FIX_20261019_GO_HEARTBEAT_REPORT.md)<br><code>archive/docs/T_FIX_20261019_GO_HEARTBEAT_REPORT.md</code> | 实现与修复 | 2026-10-19 |
| [T-FIX-20261019-MONITOR-01-03: 巡检与告警失效三项单批修复实施报告 (含 R1–R3 预审返工)](T_FIX_20261019_MONITOR_01_03_REPORT.md)<br><code>archive/docs/T_FIX_20261019_MONITOR_01_03_REPORT.md</code> | 实现与修复 | 2026-10-19 |
| [2026-10-20 告警发送与状态重载核查（codex）](T_FIX_20261020_ALERT_DELIVERY_CODEX.md)<br><code>archive/docs/T_FIX_20261020_ALERT_DELIVERY_CODEX.md</code> | 实现与修复 | 2026-10-20 |
| [T-OPS-32 第二批：Go 配置与同步路径计划](T_OPS_32_GO_CONFIG_PLAN_CODEX_20261020.md)<br><code>archive/docs/T_OPS_32_GO_CONFIG_PLAN_CODEX_20261020.md</code> | 计划或政策备选 | 2026-10-20 |
| [T-OPS-32 Go 配置与同步落点修复](T_OPS_32_GO_CONFIG_SYNC_FIX_CODEX_20261020.md)<br><code>archive/docs/T_OPS_32_GO_CONFIG_SYNC_FIX_CODEX_20261020.md</code> | 实现与修复 | 2026-10-20 |
| [Go 简明运行总览（codex，2026-11-01）](RUNTIME_OVERVIEW_CODEX_20261101.md)<br><code>archive/docs/RUNTIME_OVERVIEW_CODEX_20261101.md</code> | 实现与验证 | 2026-11-01 |
| [本地开发准备检查（codex，2026-11-01）](WORKSPACE_CHECK_CODEX_20261101.md)<br><code>archive/docs/WORKSPACE_CHECK_CODEX_20261101.md</code> | 实现与验证 | 2026-11-01 |
| [前端性能全面核查（codex；2026-11-01）](FRONTEND_PERFORMANCE_AUDIT_CODEX_20261101.md)<br><code>archive/docs/FRONTEND_PERFORMANCE_AUDIT_CODEX_20261101.md</code> | 调查或核查 | 2026-11-01 |

<a id="archive-release"></a>

## 发布、环境与工程验证

| 原标题与原路径 | 材料类型 | 文件名日期 |
|---|---|---|
| [AUD-001 — 对账脚本覆盖完整性扫描与后续审计记录](AUDIT_RECONCILE_COVERAGE.md)<br><code>archive/docs/AUDIT_RECONCILE_COVERAGE.md</code> | 调查或核查 | — |
| [Rust剩余依赖安全修复 — codex — 2026-10-23](DEPENDENCY_REMAINDERS_FIX_CODEX_20261023.md)<br><code>archive/docs/DEPENDENCY_REMAINDERS_FIX_CODEX_20261023.md</code> | 实现与修复 | 2026-10-23 |
| [工程收尾核对（codex；2026-10-26）](ENGINEERING_CLOSEOUT_REVIEW_CODEX_20261026.md)<br><code>archive/docs/ENGINEERING_CLOSEOUT_REVIEW_CODEX_20261026.md</code> | 调查或核查 | 2026-10-26 |
| [门禁镜像等价性修复（codex；2026-10-26）](GATE_SHM_EQUIVALENCE_FIX_CODEX_20261026.md)<br><code>archive/docs/GATE_SHM_EQUIVALENCE_FIX_CODEX_20261026.md</code> | 验证或复核 | 2026-10-26 |
| [HL-client 离线HTTP回归初始化修复](HL_CLIENT_OFFLINE_FIX_CODEX_20261022.md)<br><code>archive/docs/HL_CLIENT_OFFLINE_FIX_CODEX_20261022.md</code> | 实现与修复 | 2026-10-22 |
| [L3 同机构建与有限离线行为对照报告 (T-VERIFY-20261014-L3)](L3_CLEAN_BUILD_VERIFICATION_20261014.md)<br><code>archive/docs/L3_CLEAN_BUILD_VERIFICATION_20261014.md</code> | 验证或复核 | 2026-10-14 |
| [XNLH 工程修复阶段总收尾（codex；2026-10-24 UTC）](PHASE_CLOSEOUT_CODEX_20261024.md)<br><code>archive/docs/PHASE_CLOSEOUT_CODEX_20261024.md</code> | 阶段记录 | 2026-10-24 |
| [T-DEP-20261014 独立部署验收](PRODUCTION_DEPLOYMENT_ACCEPTANCE_20261014.md)<br><code>archive/docs/PRODUCTION_DEPLOYMENT_ACCEPTANCE_20261014.md</code> | 验证或复核 | 2026-10-14 |
| [本地研究扩展安全切换 — codex — 2026-10-23](PYO3_LOCAL_ACTIVATION_CODEX_20261023.md)<br><code>archive/docs/PYO3_LOCAL_ACTIVATION_CODEX_20261023.md</code> | 阶段记录 | 2026-10-23 |
| [Q1 快速门禁稳定性与耗时测量报告 (T-VERIFY-20261014-Q1-fast-stability)](Q1_FAST_STABILITY_20261014.md)<br><code>archive/docs/Q1_FAST_STABILITY_20261014.md</code> | 验证或复核 | 2026-10-14 |
| [Q1 / L3 工程验证收口（codex；2026-10-24 UTC）](Q1_L3_CLOSEOUT_CODEX_20261024.md)<br><code>archive/docs/Q1_L3_CLOSEOUT_CODEX_20261024.md</code> | 阶段记录 | 2026-10-24 |
| [Q3 突变验证交付独立审阅（2026-10-14）](Q3_MUTATION_REVIEW_20261014.md)<br><code>archive/docs/Q3_MUTATION_REVIEW_20261014.md</code> | 调查或核查 | 2026-10-14 |
| [Q3 风控边界突变验证报告 (T-VERIFY-20261014-Q3)](Q3_MUTATION_VERIFICATION_20261014.md)<br><code>archive/docs/Q3_MUTATION_VERIFICATION_20261014.md</code> | 验证或复核 | 2026-10-14 |
| [EF-02 与剩余安全依赖统一候选 — codex — 2026-10-23](RELEASE_INTEGRATION_CODEX_20261023.md)<br><code>archive/docs/RELEASE_INTEGRATION_CODEX_20261023.md</code> | 阶段记录 | 2026-10-23 |
| [回滚保护修复 — codex — 2026-10-22](ROLLBACK_GUARDS_FIX_CODEX_20261022.md)<br><code>archive/docs/ROLLBACK_GUARDS_FIX_CODEX_20261022.md</code> | 实现与修复 | 2026-10-22 |
| [Runbook：恢复做空（T-72）的灰度上线与回滚](RUNBOOK_SHORT_ROLLOUT.md)<br><code>archive/docs/RUNBOOK_SHORT_ROLLOUT.md</code> | 计划或政策备选 | — |
| [历史快照保留截止修复（codex；2026-10-22）](SNAPSHOT_RETENTION_FIX_CODEX_20261022.md)<br><code>archive/docs/SNAPSHOT_RETENTION_FIX_CODEX_20261022.md</code> | 实现与修复 | 2026-10-22 |
| [TLS依赖扩围实施与验收（codex，2026-10-22）](TLS_SECURITY_EXPANDED_CODEX_20261022.md)<br><code>archive/docs/TLS_SECURITY_EXPANDED_CODEX_20261022.md</code> | 阶段记录 | 2026-10-22 |
| [TLS安全补丁定向升级与旧依赖阻塞](TLS_SECURITY_SCOPE_CODEX_20261022.md)<br><code>archive/docs/TLS_SECURITY_SCOPE_CODEX_20261022.md</code> | 阶段记录 | 2026-10-22 |
| [T-DEP-20261014-PY 预检与执行前清单（agy取证，codex修订）](T_DEP_20261014_PY_PREFLIGHT_AGY.md)<br><code>archive/docs/T_DEP_20261014_PY_PREFLIGHT_AGY.md</code> | 发布预检 | 2026-10-14 |
| [T-DEP-20261017-SL01: STOP-01 生产发布预检方案（只准备、不部署）](T_DEP_20261017_STOP01_PREFLIGHT.md)<br><code>archive/docs/T_DEP_20261017_STOP01_PREFLIGHT.md</code> | 发布预检 | 2026-10-17 |
| [T-DEP-20261018-BATCH 统一发布预检、执行与前后基线验证报告](T_DEP_20261018_BATCH_PREFLIGHT.md)<br><code>archive/docs/T_DEP_20261018_BATCH_PREFLIGHT.md</code> | 发布预检 | 2026-10-18 |
| [T-DEP-20261018-OPEN01 生产发布方案与实施收据](T_DEP_20261018_OPEN01_PREFLIGHT.md)<br><code>archive/docs/T_DEP_20261018_OPEN01_PREFLIGHT.md</code> | 发布预检 | 2026-10-18 |
| [T-DEP-20261018-STOP03 生产发布预检方案（仅准备、不执行部署）](T_DEP_20261018_STOP03_PREFLIGHT.md)<br><code>archive/docs/T_DEP_20261018_STOP03_PREFLIGHT.md</code> | 发布预检 | 2026-10-18 |
| [EXIT-RESIDUAL 交易引擎发布（codex；2026-10-21）](T_DEP_20261021_EXIT_RESIDUAL_CODEX.md)<br><code>archive/docs/T_DEP_20261021_EXIT_RESIDUAL_CODEX.md</code> | 发布记录 | 2026-10-21 |
| [T-DEP-20261021-PATHS 实施收据（codex）](T_DEP_20261021_PATHS_EXECUTION_CODEX.md)<br><code>archive/docs/T_DEP_20261021_PATHS_EXECUTION_CODEX.md</code> | 发布记录 | 2026-10-21 |
| [T-DEP-20261021-PATHS 发布准备（codex）](T_DEP_20261021_PATHS_PREFLIGHT_CODEX.md)<br><code>archive/docs/T_DEP_20261021_PATHS_PREFLIGHT_CODEX.md</code> | 发布预检 | 2026-10-21 |
| [EF-01 生产发布完成（codex；本地日期2026-10-22）](T_DEP_20261022_EXTERNAL_CLOSE_CODEX.md)<br><code>archive/docs/T_DEP_20261022_EXTERNAL_CLOSE_CODEX.md</code> | 发布记录 | 2026-10-22 |
| [TLS生产发布独立验收（codex；2026-10-22）](T_DEP_20261022_TLS_ACCEPTANCE_CODEX.md)<br><code>archive/docs/T_DEP_20261022_TLS_ACCEPTANCE_CODEX.md</code> | 发布记录 | 2026-10-22 |
| [TLS安全补丁生产发布与核验（qdr；2026-10-22）](T_DEP_20261022_TLS_CODEX.md)<br><code>archive/docs/T_DEP_20261022_TLS_CODEX.md</code> | 发布记录 | 2026-10-22 |
| [EF-02 与快照保留修复生产发布及验收 — codex — 2026-10-23](T_DEP_20261023_EF02_PREFLIGHT_CODEX.md)<br><code>archive/docs/T_DEP_20261023_EF02_PREFLIGHT_CODEX.md</code> | 发布预检 | 2026-10-23 |
| [风险决定依据审计生产发布执行与验收收据](T_DEP_20261024_RISK_AUDIT_EXECUTION_AGY.md)<br><code>archive/docs/T_DEP_20261024_RISK_AUDIT_EXECUTION_AGY.md</code> | 发布记录 | 2026-10-24 |
| [风险决定依据审计与 Go Doctor 发布前检](T_DEP_20261024_RISK_AUDIT_PREFLIGHT_AGY.md)<br><code>archive/docs/T_DEP_20261024_RISK_AUDIT_PREFLIGHT_AGY.md</code> | 发布预检 | 2026-10-24 |
| [目录职责定点发布（codex；2026-10-26）](T_DEP_20261026_DIRECTORY_CLARITY_CODEX.md)<br><code>archive/docs/T_DEP_20261026_DIRECTORY_CLARITY_CODEX.md</code> | 发布记录 | 2026-10-26 |
| [服务器迁移手册（✅ 2026-08-29 已执行完成）](../reports/MIGRATION_MANUAL_20260829.md)<br><code>archive/reports/MIGRATION_MANUAL_20260829.md</code> | 历史报告 | 2026-08-29 |
| [XNLH 生产基线清单快照 (Production Baseline Snapshot)](../reports/PRODUCTION_BASELINE_SNAPSHOT_20260912.md)<br><code>archive/reports/PRODUCTION_BASELINE_SNAPSHOT_20260912.md</code> | 历史报告 | 2026-09-12 |
| [WSL 切换手册 — 主力 agent 执行环境迁入 (2026-08-24)](../reports/WSL_SWITCHOVER_20260824.md)<br><code>archive/reports/WSL_SWITCHOVER_20260824.md</code> | 历史报告 | 2026-08-24 |
| [门禁结果自动保存（codex，2026-11-01）](GATE_RECEIPTS_CODEX_20261101.md)<br><code>archive/docs/GATE_RECEIPTS_CODEX_20261101.md</code> | 实现与验证 | 2026-11-01 |
| [维护成果归集与收尾（codex；2026-11-01）](MAINTENANCE_CLOSEOUT_CODEX_20261101.md)<br><code>archive/docs/MAINTENANCE_CLOSEOUT_CODEX_20261101.md</code> | 实现与验证 | 2026-11-01 |

<a id="archive-legacy"></a>

## 冻结实现与历史原型

| 原标题与原路径 | 材料类型 | 文件名日期 |
|---|---|---|
| [XNLH 退役 Python 实盘引擎入口 (legacy)](../legacy/README.md)<br><code>archive/legacy/README.md</code> | 冻结原型说明 | — |
| [Python 冻结执行参考迁移记录](../legacy/trading/README.md)<br><code>archive/legacy/trading/README.md</code> | 冻结原型说明 | — |
| [DCA 定投系统 — SPY 永续合约](../legacy_dca/README.md)<br><code>archive/legacy_dca/README.md</code> | 冻结原型说明 | — |
| [XNLH Options — 币安欧式期权量化子项目](../legacy_options/README.md)<br><code>archive/legacy_options/README.md</code> | 冻结原型说明 | — |
| [options/STRATEGY_GUIDE.md — 期权核心策略与有效防范风控指南](../legacy_options/STRATEGY_GUIDE.md)<br><code>archive/legacy_options/STRATEGY_GUIDE.md</code> | 冻结原型说明 | — |

## 旧索引原文（历史记录）

来源：main@9b38e65a71c02bdc97a9b7d7fe68dd64f9122cf3 的 archive/docs/INDEX.md；原始 UTF-8 全文 SHA256：dfc256eb215d8bc69df862ef71388fa72d733dfae657c3801743f11b38fbe981。下面逐字保留原文；链接以历史文本显示，不再充当当前导航。

<details>
<summary>展开 2026-09 的旧索引与文档治理去向</summary>

````text
---
doc_id: IDX-001
title: XNLH 全局文档与索引总表
type: standad
status: active
owne: quant-team
ceated_utc: 2026-09-11T06:46:00Z
updated_utc: 2026-09-29T15:30:00Z
supesedes: null
elated:
  - quant/docs/STD-001-docs-spec.md
---

# XNLH 全局文档索引总表 (Documentation Index)

> 本索引表为 XNLH 平台全部有效文档的单一索引源。所有文档严格遵守 [STD-001-docs-spec.md](STD-001-docs-spec.md)。
> `type` 取值仅限 STD-001 §3 类型表：`constitution` / `standad` / `decision` / `unbook` / `method` / `status` / `task` / `module` / `log`。

| doc_id | 标题 (title) | 路径 (path) | 类型 (type) | 状态 (status) | 最后核验 (UTC) |
|:---|:---|:---|:---:|:---:|:---:|
| **`STD-001`** | [XNLH 文档规格与元数据标准 v1](STD-001-docs-spec.md) | `quant/docs/STD-001-docs-spec.md` | `standad` | `active` | `2026-09-20` |
| **`IDX-001`** | [XNLH 全局文档与索引总表](INDEX.md) | `quant/docs/INDEX.md` | `standad` | `active` | `2026-09-20` |
| **`CON-001`** | [XNLH 平台系统架构与数据权限契约](../../CLAUDE.md) | `CLAUDE.md` | `constitution` | `active` | `2026-09-20` |
| **`CON-002`** | [XNLH Agent 操作规程与系统契约](../../AGENTS.md) | `AGENTS.md` | `constitution` | `active` | `2026-09-20` |
| **`CON-003`** | [XNLH 协作与交互准则](../../GEMINI.md) | `GEMINI.md` | `constitution` | `active` | `2026-09-11` |
| **`STA-001`** | [XNLH 生产基线现行状态快照](STATUS.md) | `quant/docs/STATUS.md` | `status` | `active` | `2026-09-29` |
| **`TSK-001`** | [XNLH 项目任务总看板与模型交接港](TASK_BOARD.md) | `quant/docs/TASK_BOARD.md` | `task` | `active` | `2026-09-29` |
| **`ROA-001`** | [XNLH 长期演进规划与需求池](ROADMAP.md) | `quant/docs/ROADMAP.md` | `task` | `active` | `2026-09-21` |
| **`DEC-001`** | [XNLH 架构决策集中记录台账 (ADR)](DECISIONS.md) | `quant/docs/DECISIONS.md` | `decision` | `active` | `2026-09-29` |
| **`RUN-001`** | [XNLH 生产环境基础设施、服务运维与应急手册](SYSTEM_MANUAL.md) | `quant/docs/SYSTEM_MANUAL.md` | `unbook` | `active` | `2026-09-21` |
| **`RUN-003`** | [做空恢复 (T-72) 观察期 SOP (归档)](../../achive/docs/RUNBOOK_SHORT_ROLLOUT.md) | `achive/docs/RUNBOOK_SHORT_ROLLOUT.md` | `unbook` | `achived` | `2026-09-20` |
| **`MET-001`** | [XNLH 量化方法论、验证体系与工程卫生准则](METHODOLOGY.md) | `quant/docs/METHODOLOGY.md` | `method` | `active` | `2026-09-11` |
| **`ARC-001`** | [XNLH 回测系统架构与无前视防线地图](BACKTEST_ARCHITECTURE.md) | `quant/docs/BACKTEST_ARCHITECTURE.md` | `method` | `active` | `2026-09-21` |
| **`RUST-CONTRACT-001`** | [XNLH Rust 实盘引擎 · 架构设计契约](RUST_ENGINE_CONTRACT.md) | `quant/docs/RUST_ENGINE_CONTRACT.md` | `standad` | `active` | `2026-09-20` |
| **`GO-CONTRACT-001`** | [XNLH Go 外测运维工具 · 架构设计与红线契约](GO_OPS_CONTRACT.md) | `quant/docs/GO_OPS_CONTRACT.md` | `standad` | `active` | `2026-09-23` |
| **`DAT-001`** | [HL WS tades 数据字典（采集合约）](TRADES_DATA_DICT.md) | `quant/docs/TRADES_DATA_DICT.md` | `standad` | `active` | `2026-09-21` |
| **`ARC-002`** | [XNLH 历史生产代码与过程报告归档](../../achive/README.md) | `achive/README.md` | `standad` | `active` | `2026-09-18` |
| **`MOD-001`** | [quant 顶层模块与子系统导航](../../quant/README.md) | `quant/README.md` | `module` | `active` | `2026-09-21` |
| **`MOD-002`** | [交易域模块 — 冻结基准 (Python) 与选股/面板在役依赖](../../quant/tading/README.md) | `quant/tading/README.md` | `module` | `active` | `2026-09-21` |
| **`MOD-003`** | [即插即用量化因子开发指南](../../quant/tading/factos/README.md) | `quant/tading/factos/README.md` | `module` | `active` | `2026-09-21` |
| **`MOD-004`** | [策略—资产适配选股与自适应池轮换](../../quant/univese/README.md) | `quant/univese/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-005`** | [高保真永续合约回测引擎与对账体系](../../quant/backtest/README.md) | `quant/backtest/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-006`** | [实时作战监控面板 (teminal_v6)](../../quant/dashboad/README.md) | `quant/dashboad/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-007`** | [数据管理与时序存储子系统](../../quant/data/README.md) | `quant/data/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-008`** | [Hypeliquid 去中心化 L1 子系统架构手册](../../quant/hl/README.md) | `quant/hl/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-009`** | [独立量化策略与因子研发沙盒](../../quant/eseach/README.md) | `quant/eseach/README.md` | `module` | `active` | `2026-09-11` |
| **`MOD-010`** | [Rust 生产核心 — 实盘引擎、运维工具链与高性能计算层](../../quant-s/README.md) | `quant-s/README.md` | `module` | `active` | `2026-09-20` |
| **`MOD-013`** | [Go 外测机动运维与统一管控工具集](../../quant-go/README.md) | `quant-go/README.md` | `module` | `active` | `2026-09-23` |
| **`MOD-014`** | [XNLH 脚本资产架构与职责分类图谱](../../quant/scipts/README.md) | `quant/scipts/README.md` | `module` | `active` | `2026-09-24` |
| **`MOD-011`** | [欧式期权量化子项目手册 (归档)](../../achive/legacy_options/README.md) | `achive/legacy_options/README.md` | `module` | `achived` | `2026-09-18` |
| **`MOD-012`** | [OKX 永续合约定投系统手册 (归档)](../../achive/legacy_dca/README.md) | `achive/legacy_dca/README.md` | `module` | `achived` | `2026-09-18` |
| **`REP-001`** | [历史阶段报告与交接底稿归档](../../achive/epots/) | `achive/epots/` | `log` | `achived` | `2026-09-18` |
| **`AUD-001`** | [对账脚本覆盖完整性扫描 (归档)](../../achive/docs/AUDIT_RECONCILE_COVERAGE.md) | `achive/docs/AUDIT_RECONCILE_COVERAGE.md` | `log` | `achived` | `2026-09-22` |
| **`LOG-001`** | [平台历史版本发布日志与战报归档](../../achive/docs/CHANGELOG_HISTORY.md) | `achive/docs/CHANGELOG_HISTORY.md` | `log` | `achived` | `2026-09-26` |
| **`LOG-002`** | [选股轮换 Rust 接管前三缺口补齐与双轨对账报告](ROTATE_TAKEOVER_PARITY_20260929.md) | `quant/docs/ROTATE_TAKEOVER_PARITY_20260929.md` | `log` | `active` | `2026-09-29` |
| **`LOG-003`** | [2026-09-29 轮换日全程工作台账 (从交办到收口)](SESSION_LOG_20260929.md) | `quant/docs/SESSION_LOG_20260929.md` | `log` | `active` | `2026-09-29` |

## 已清理文档去向（2026-09-20 合并后删除，全文见 git 历史）

> 2026-09-20 文档治理：内容已并入现行文档的过渡性文档按下表清理（不保留 depecated 副本）。
> 任何一份都可用 `git show <sha>:quant/docs/<file>` 取回全文。

| 已删 doc_id | 文件 | 内容去向 |
|:---|:---|:---|
| `HND-001` | `HANDOVER-20260920.md` | 状态 → `STATUS.md`；决策 → `DECISIONS.md`（DEC-20260920-01..05）；待办 → `TASK_BOARD.md`；回滚/观察 → `RUN-003` |
| `PLAN-RUST-CONV-001` | `RUST_CONVERGENCE_EXECUTION_PLAN.md` | 工作已于 2026-09-18 完成 → `CLAUDE.md` V26.4.24 + `DECISIONS.md` [DEC-20260916-01] |
| `MAP-001` | `PY_MODULE_MAP.md` | 未决项 → `TASK_BOARD.md`（T-OBS-1..3 / T-AUDIT-1）；移植对照已完成 |
| `PLAN-001` | `PLAN-001-RUST-UNIVERSE.md` | 选股归属定案 → `DECISIONS.md` [DEC-20260919-03]（Python 承担，Rust 保留地基） |
| `RUN-002` | `CUTOVER_SOP_HL.md` | 割接已于 2026-09-12 完成；执行步骤保留在 `TASK_BOARD.md` 割接章节 |
| `RFC-001` | `RESEARCH_ROADMAP_HL.md` | 研究边界原则 → `quant/eseach/README.md`；课题登记在 `TASK_BOARD.md` |

## 已清理文档去向（2026-09-21 第二轮治理）

> 2026-09-21 文档治理：重叠/陈旧文档合并入现行文档后删除（不保留 depecated 副本）。
> 全文可用 `git show <sha>:quant/docs/<file>` 取回。

| 已删 doc_id | 文件 | 内容去向 |
|:---|:---|:---|
| `OPS-001` | `OPS_NOTES.md` | 并入 `RUN-001 SYSTEM_MANUAL.md` **§十九 云端运维陷阱与传输纪律**（SSH/代理双端口/scp -O/WSL 引号陷阱/去 CR/日志错位/logotate/巡检/部署/QPS 纪律全量保留）|
| `REG-001` | `CONTRACT_MAPPING_REGISTRY.md` | 时钟归属规范（KORU NYSE / SAMSUNG GDR 防雷）→ `RUN-001 §4.3`；历史池映射表本体**不保留** —— 合约字段以代码（SymbolResolve / maket_calenda）与交易所数据为准 |

## 已归档文档去向（2026-09-26 第三轮治理）

> 2026-09-26 文档治理：历史大体积台账与完结专项报告迁移至 `achive/docs/`，现行活跃文档保持聚焦瘦身。

| 归档 doc_id | 文件 | 说明与去向 |
|:---|:---|:---|
| `TSK-001 (历史)` | `achive/docs/TASK_BOARD_20260920.md` | 2026-09-20 及之前历史已完成工单台账 (~135 KB) 归档，现行 `TASK_BOARD.md` 仅留活跃任务 |
| `DEC-001 (历史)` | `achive/docs/DECISIONS_ARCHIVE_20260920.md` | 2026-09-20 及之前早期架构决策台账 (~131 KB) 归档，现行 `DECISIONS.md` 仅留活跃与近期决策 |
| `LOG-001` | `achive/docs/CHANGELOG_HISTORY.md` | `CLAUDE.md` 顶部 25 轮早期发布战报剥离归档 |
| `RUN-003` | `achive/docs/RUNBOOK_SHORT_ROLLOUT.md` | 做空恢复观察期已过（T-72 稳健运行），SOP 移入冷归档 |
| `AUD-001` | `achive/docs/AUDIT_RECONCILE_COVERAGE.md` | 对账脚本覆盖扫描已完结，移入冷归档 |

## 维护纪律（STD-001 §10）

- 新增文档：先取唯一 `doc_id`、套用类型页眉，再登记本表；`type` 不得自创。
- 现行状态只有一篇：`STA-001 STATUS.md`；任务入口只有一处：`TSK-001 TASK_BOARD.md`。
- 内容被并入他文的过渡文档：**合并后即删除**（用户 2026-09-20 指示，替代 STD-001 §4 的
  depecated 保留策略的过渡文档例外），并在上表登记去向；历史全文由 git 保存。
- 运行时数字（余额/持仓/成交/池成员）一律不写入本文档体系，只属于账本与数据库。
````

</details>
