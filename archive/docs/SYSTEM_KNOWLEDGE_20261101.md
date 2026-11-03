# XNLH 阶段知识总览（2026-11-01）

维护者 codex。整理基点主干 9b38e65；本页把既有调查、修复、验收和发布串成模块知识，不新增验收或运行结论。
归档是减少工作上下文的存放方式，保留的是经验、契约和证据。先读本页确定模块，再沿来源查原报告、探针和收据。

## 1. 三种入口各管什么

| 入口 | 回答的问题 | 使用方法 |
|---|---|---|
| [任务面板](../../quant/docs/TASK_BOARD.md) | 现在做什么，哪些暂停、待批准或已经交付？ | 开工先读；本页不复制一份任务状态机 |
| [决定文档](../../quant/docs/DECISIONS.md) | 为什么这样设计，谁批准了什么？ | 先看主题汇总，再看编号对应的完整决定 |
| [归档主题与全文目录](INDEX.md) | 当时查到什么、如何复现、怎么修、如何发布？ | 按模块找原报告；同目录的 JSON、日志和输入材料一起保留 |
| [状态快照](../../quant/docs/STATUS.md) | 哪个时点记录了什么生产版本和运行事实？ | 核对记录时间；旧 PID、余额、摘要不是实时保证 |
| [根文档地图](../../README.md) | 哪些文档是当前工作入口？ | 归档标题出现 active 不自动改变现行入口 |

当前规则以仓库 AGENTS/CLAUDE/GEMINI 为准。部分归档契约仍被测试或规则引用，“文件在归档”不等于契约已作废；历史方案也不因收录本页就获准实施。

## 2. 系统怎么运转

~~~mermaid
flowchart LR
    X[Hyperliquid 行情与账户] --> R[Rust real 执行与风控]
    X --> S[Python 选股与历史数据]
    S --> P[pool_bridge 提交池配置]
    P --> R
    R --> L[交易账本与风险状态]
    R --> K[引擎K线]
    K --> O[Rust ops 广度与巡检]
    O --> G[门禁状态与巡检记录]
    G --> R
    X --> C[Python L2与逐笔采集]
    C --> F[小时采样文件]
    L --> D[Python 只读面板]
    K --> D
    X --> W[浏览器独立报价]
    W --> D
~~~

Go 外部运维另查服务/日志，获批本地副本才用于财务检查。它与云端 Rust ops 是两套职责。
浏览器报价、引擎 K 线、选股历史、L2/逐笔采样是不同用途的数据链，不能互相代证正常。
依据：[系统边界](SYSTEM_BOUNDARIES_20261027.md)、[调用与六条数据链调查](SYSTEM_SURVEY_20261027.md)、[独立系统示意图](SYSTEM_FLOW_20261028.md)。

## 3. 交易、订单与风控

| 已形成的能力 | 关键约定 | 原始依据 |
|---|---|---|
| Rust 是唯一生产交易执行端；订单、持仓和风控按强类型状态处理 | 缺字段、非法数量和降级响应不能解释成明确空仓；不靠缓存洗白一次失败 | [Rust 契约](RUST_ENGINE_CONTRACT.md)、[持仓输入审查](RS_POSITION_INPUT_AUDIT_20261017.md) |
| 开仓超时、未确认订单、部分成交和重启恢复有专项修复与反向回归 | 在途身份和结构止损不能因超时丢失；按实际成交数量入账与保护，未知订单继续追踪 | [开仓生命周期](T_FIX_20261018_OPEN01_REVIEW_REPORT.md)、[OPEN01 发布](T_DEP_20261018_OPEN01_PREFLIGHT.md) |
| 撤单、止损替换、外部减仓与残仓有独立处理 | 撤单未确认不当成功；减仓与全平区分，剩余实际仓位继续保护 | [STOP03](STOP03_CANCEL_LIFECYCLE_20261018.md)、[残仓修复](EXIT_RESIDUAL_FIX_CODEX_20261021.md)、[外部减仓](EXTERNAL_REDUCTION_FIX_CODEX_20261022.md) |
| 10-30 实战暴露的止损成交补账与 429 查询用途问题已有修复和发布收据 | 开仓准入和 ReduceOnly 保护查询分开；真实成交进入账本，重试不重复记账 | [事故、修复与部署](LIVE_TRADE_LOSS_LEDGER_INCIDENT_CODEX_20261030.md) |

主要入口：[engine.rs](../../quant-rs/bins/xnlh-real/src/engine.rs)、[breaker.rs](../../quant-rs/bins/xnlh-real/src/breaker.rs)、[hl-client](../../quant-rs/crates/hl-client/src/client.rs)。
这些修复提供已覆盖场景下的行为与证据，不是对市场损失上限或所有故障的保证。

## 4. 账户证据、手续费与风险记录

| 层次 | 已整理的能力与边界 | 原始依据 |
|---|---|---|
| 原始账户证据 | 保存响应、来源摘要和采集进度；遍历完成与财务最终性分开 | [证据接口](ACCOUNT_EVIDENCE_FIX_CODEX_20261023.md)、[后台采集](ACCOUNT_COLLECTOR_FIX_CODEX_20261023.md) |
| 手续费归属 | 核对订单/成交身份、数量、币种与生命周期后归属；保留未分配记录与修订链 | [侧账](COST_ATTRIBUTION_FIX_CODEX_20261023.md)、[旧归档兼容](COST_LEGACY_ARCHIVE_FIX_CODEX_20261024.md)、[可信性](COST_TRUST_FIX_CODEX_20261024.md) |
| 即时风险与后到费用 | 风险决定记录保留现场依据；后到费用修订进入审计，不反写历史连亏状态机 | [风险决定](RISK_DECISION_AUDIT_CODEX_20261024.md)、[净盈亏政策](PNL_LOSS_POLICY_SPEC_CODEX_20261025.md)、[成本比较](PNL_COST_COMPARISON_FIX_CODEX_20261025.md) |
| 资金费 | 已保存和核查来源；稳定子事件身份、生命周期归属与最终性尚未证明，不能拿 0 填空 | [闭环条件](FUNDING_IDENTITY_CLOSURE_CODEX_20261025.md)、[最终性范围](FUNDING_FINALITY_SCOPE_CODEX_20261024.md) |
| 本金与 NAV | 已有本金候选的只读语义；最终归属和资金流前估值未闭环，NAV 风控未启用 | [本金候选](PRINCIPAL_CANDIDATES_FIX_CODEX_20261025.md)、[资金流中性核查](CASHFLOW_NAV_AUDIT_CODEX_20261025.md) |

账户权益已包含交易所实际费用变化；审计侧账不能再从账户权益重复扣费。未启用政策不因本次整理自动成为新修复任务。
主要入口：[account_collector.rs](../../quant-rs/bins/xnlh-real/src/account_collector.rs)、[cost_attribution.rs](../../quant-rs/bins/xnlh-real/src/cost_attribution.rs)、[db.rs](../../quant-rs/bins/xnlh-real/src/db.rs)。

## 5. Python 选股、回测与研究

现役选股入口是 [run_daily.py](../../quant/universe/run_daily.py)，通过 [pool_bridge.py](../../quant/trading/pool_bridge.py) 提交池配置；历史 Rust 接管方案不能当作现役选股已换实现的证明。

- 回测与实盘共享信号函数，研究遵守无前视、明确截止日和固定输入来源。
- 历史 SQLite 与实际命中的 Parquet 内容分别识别；换目录不应改变同内容输入的身份，行情内容变化则不能误判可比。
- 10-29 定日回放是事件诊断；历史亏损形态研究是另一类样本分析，二者不等于完整逐笔实盘复刻，也不构成调参许可。
- 数据字典、规格、脚本、结果和输入指纹是一组材料；不能只留报告、丢掉产生数字的脚本。

依据：[数据源边界](T_OPS_32_BACKTEST_SOURCE_BOUNDARY_20261015.md)、[Parquet 输入身份](T_BT_20261015_PARQUET_INPUT_IDENTITY.md)、[历史接管方案](ROTATE_TAKEOVER_PARITY_20260929.md)、[历史亏损分析](../research/backtest-stop-review-20261030/REPORT.md)、[定日回放](../research/breakout-replay-20261029/REPORT.md)。
研究纪律入口：[quant/research/README](../../quant/research/README.md)。

## 6. 共同底座、资产身份与市场时间

| 底座 | 维护位置与作用 | 不能混同 |
|---|---|---|
| U1 日历 | [日历规则](../../contracts/market-calendar.rules.json)与派生会话表，三端共用来源 | 历史 A 批报告中的旧路径和 B 未实施是当时状态 |
| U2 身份 | [资产规则](../../contracts/asset-identity.rules.json)区分规范名、wire 名、DEX 命名空间，三端对照 | 名称可解析不等于 SDK、精度、行情或准入已经支持该供应商 |
| U3 参数 | [profile 规则](../../contracts/strategy-profiles.rules.json)区分生产、研究和选股有效配置 | 仓库配置声明不等于已经核实运行进程参数 |
| 常规 DST | 共享底座之后，已有夏冬时信号窗口与 EOD 修复及部署记录；时间存储始终 UTC | 冬令时 14 点参考 K 线不等于 14:30 正股开盘；更广半日市/故障策略不由常规 DST 自动验收 |

依据：[U1](CALENDAR_CONTRACTS_U1_CODEX_20261028.md)、[U2](ASSET_IDENTITY_U2_CODEX_20261028.md)、[U3](STRATEGY_PROFILES_U3_IMPLEMENTATION_CODEX_20261029.md)、[共享底座部署](T_DEP_20261029_SHARED_FOUNDATION_CODEX.md)、[后续 DST 状态归集](EVIDENCE_CLOSEOUT_CODEX_20261030.md)。
统一接口先沿既有 [contracts 清单](../../contracts/manifest.json)维护，不为整理新增平台或插件框架。

## 7. 面板、采样与运维

| 部分 | 这一阶段保留的成果 | 入口与证据 |
|---|---|---|
| Python 面板 | 只读数据接口、服务入口完善、费用格式、信号到执行时间线和数据一致性修补 | [app.py](../../quant/dashboard/app.py)、[面板汇总](DASHBOARD_CONSOLIDATION_CODEX_20261026.md)、[费用格式](DASHBOARD_FEE_FORMAT_CODEX_20261025.md)、[一致性](DASHBOARD_DATA_CONSISTENCY_FIX_CODEX_20261026.md) |
| 运行信息后端 | B 批后端保留，用户要求不放进原面板；没有恢复黑色运行区或扩大视觉重做 | [后端保留](DASHBOARD_BACKEND_ONLY_CODEX_20261027.md)、[后端发布](T_DEP_20261028_DASHBOARD_BACKEND_CODEX.md) |
| 采集器 | L2 与逐笔小时采样；停止唤醒、缓冲落盘和等待窗口已有修复及实际停启收据 | [market_collector.py](../../quant/scripts/market_collector.py)、[停止修复](COLLECTOR_SHUTDOWN_FIX_CODEX_20261026.md)、[发布与停启](T_DEP_20261026_COLLECTOR_SHUTDOWN_CODEX.md) |
| Go 外部运维 | 远程服务/日志与本地财务副本检查分开；读错不转成正常默认值 | [Go 巡检修复](GO_INSPECTION_FIX_CODEX_20261027.md)、[Go 契约](GO_OPS_CONTRACT.md) |
| Rust ops 与告警 | 检查失败传播非零退出；未来时间戳、损坏状态、告警发送和回执分别处理 | [MON01–03](T_FIX_20261019_MONITOR_01_03_REPORT.md)、[告警投递](T_FIX_20261020_ALERT_DELIVERY_CODEX.md)、[Go 消费心跳](T_FIX_20261019_GO_HEARTBEAT_REPORT.md) |

告警渠道也有自己的失败边界；没收到告警不能单独证明服务或资金链正常。只读巡检不等于有权读生产数据库或修改生产。

## 8. 路径、构建和发布经验

- [目录整理](DIRECTORY_CLARITY_CODEX_20261026.md)区分现役与冻结参考实现，保留旧导入兼容；冻结 Python 交易模块不能复活为生产引擎。
- [路径收口](OPS32_CLOSEOUT_CODEX_20261021.md)与[系统实物清单](SYSTEM_PHYSICAL_INVENTORY_20261027.md)解释逻辑入口和物理数据位置；目录名相似不说明数据相同。
- [TLS 依赖整改](TLS_SECURITY_EXPANDED_CODEX_20261022.md)与[部署验收](T_DEP_20261022_TLS_ACCEPTANCE_CODEX.md)按当时公告、锁文件和产物留底，本页不复述为最新外部安全状态。
- [PyO3 本地采用](PYO3_LOCAL_ACTIVATION_CODEX_20261023.md)、[镜像等价整改](GATE_SHM_EQUIVALENCE_FIX_CODEX_20261026.md)保留源码/产物身份、WAL 快照和环境恢复经验；旧缓存不能代替新候选验证。
- 发布证据链是来源 commit → 干净候选 → 构建摘要 → 原件/基线 → 获批替换 → 运行与磁盘摘要 → 后检。只合源码不等于已经发布。
- Q1/L3 部分证据和独立环境缺口按[阶段裁决](Q1_L3_CLOSEOUT_CODEX_20261024.md)阅读；不为凑全历史理论考卷重开开发。

验证和生产授权仍按 [AGENTS](../../AGENTS.md)；纯文档整理只检查内容、链接和原文保留，不运行代码全量门禁。

## 9. 历史方案、候选和已变更结论

| 看到的旧说法 | 查阅时如何校准 | 后续依据 |
|---|---|---|
| U1/U2/U3 待合、待发布 | 原报告停在写作时点；三项已有合入与部署，不能重复计任务 | [共享底座收据](T_DEP_20261029_SHARED_FOUNDATION_CODEX.md)、[归集](EVIDENCE_CLOSEOUT_CODEX_20261030.md) |
| 模型永远 fixed_utc、不跟 DST | 旧调查和 A 批范围不是最终常规 DST 状态 | [任务板 DST 行](../../quant/docs/TASK_BOARD.md)、[状态快照](../../quant/docs/STATUS.md) |
| Rust 已接管选股、研究原型可直接启用 | 历史接管方案和原型不替代现役调用与准入流程 | [系统调用调查](SYSTEM_SURVEY_20261027.md)、[研究纪律](../../quant/research/README.md) |
| 手续费完成意味着 Funding/NAV 都完成 | 三类身份和政策不同；不能填零或自动启用 | [资金费条件](FUNDING_IDENTITY_CLOSURE_CODEX_20261025.md)、[NAV 核查](CASHFLOW_NAV_AUDIT_CODEX_20261025.md) |
| 旧全绿门禁验证了后续整合 | 门禁绑定当时源码、输入与产物；后来合并有自己的验证 | [工程收尾核查](ENGINEERING_CLOSEOUT_REVIEW_CODEX_20261026.md) |
| 历史手册、余额、PID 就是今天现场 | 按记录时间和当前获批取证确认 | [实物清单](SYSTEM_PHYSICAL_INVENTORY_20261027.md)、[当前 STATUS](../../quant/docs/STATUS.md) |

截至本次本地盘点：agy 的 M1/M2/M3 整合候选为 513914128b55e2d7be78bf9a327336ccc7a1a174（分支 agy/T-FEAT-20261031-multi-dex-rebase），不在整理基点 main 中；本轮未找到该尖端的新联合门禁收据，不据旧候选门禁宣布可发布。
本批决定汇总、归档导航与三项维护工具已归集到 codex/T-CLOSE-20261101-maintenance，已随3a52faf合入，Go入口已本地采用；详见[收尾记录](MAINTENANCE_CLOSEOUT_CODEX_20261101.md)。这次采用未替换云端业务文件。

## 10. 查证与维护方法

| 想解决的问题 | 先读哪层 | 下一步 |
|---|---|---|
| 模块是谁调用、数据从哪来 | 本页第 2–8 节 | 调查中的调用闭包，再定位当前源码 |
| 某项为什么这样定 | DECISIONS 主题汇总 | 完整决定标题与编号，再查关联原报告 |
| 有没有验证、是否发布 | 目录相应主题 | 按计划/复核/发布预检/执行收据串联，不按文件名猜状态 |
| 原报告的数字怎么来的 | 报告链接的同目录附件 | 输入来源、脚本、结果及限制；私有输入不因报告入库就公开可得 |
| 后续 Agent 从哪恢复 | TASK_BOARD 与 STATUS | 先确认基点和候选，再加载必要主题，避免一次读完整归档 |

[完整主题目录](INDEX.md)覆盖本次全部已跟踪归档 Markdown；[机器可读目录](ARCHIVE_CATALOG_20261101.json)保存分类、材料类型、标题、文件名日期与内容摘要。分类是查找线索，不是新的审批状态或风险评级。
原报告、失败轮收据和已退役原型保持原路径；归档整理没有删除原报告或搬目录；本轮同时归集的工具改动另见收尾记录，没有改变交易策略或扩大后续路线图。
