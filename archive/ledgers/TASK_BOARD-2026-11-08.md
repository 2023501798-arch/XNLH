# TASK_BOARD.md 2026-11-08 整理前全文

> 原样移来，原文未改。

# XNLH 任务面板

> 更新：2026-11-05；维护者 codex（系统执行与可见性综合核查）。本页管理工作队列；运行事实与版本时点见 [STATUS](../STATUS.md)。
> 项目入口见 [README](../../../README.md#工作入口)，模块与证据见 [阶段知识总览](../../../archive/docs/SYSTEM_KNOWLEDGE_20261101.md)；操作规则仍以 [AGENTS](../../../AGENTS.md) 为准。

## 当前工作

- T-RESTRUCTURE-20261108 · claude · in_progress（DEC-20261108-03）：阶段 0、6、1 完成；接着做 4（文档）、2 和 3（突破代码归档、门禁重做）、5 和 7。
- T-DATA-20261108-ONCHAIN-RECORDER · claude · deployed（DEC-20261108-02）：只读链上录制器上线，本机每天拉回；结果市场研究按蓝图进入阶段 0，2 到 3 周后看数据。
- T-OPS-20261108-ENGINE-STOP · claude · done：突破策略结题，引擎停并禁用，4 条推送暂停（DEC-20261108-01）。重启见记录里的回退。
- T-UI-20261107-PANEL-NOTEBOOK · claude · deployed b0b3b047（DEC-20261107-09）：用户选定的手账版面板。保留全部元素 ID 和数据逻辑，换页面、样式和中文文案，字体改为自带。请求丢失时保留上次答复最多 90 秒并统一提示，服务器明确拒绝或回复损坏仍立刻显示未知。指标轮询 2 秒改 10 秒。加 3D 图钉、UTC 和北京双时钟、夜间模式、状态说明、今日时间轴；倒计时改为只算真正能入场的时刻；手机端细节改标签页。
- T-FIX-20261107-CANDLES-COMPLETE · claude · deployed_merged_main_d999f643（DEC-20261107-08）：Codex 复审 R1。1m 不再以文件存在判定完成，不足 1440 根或文件损坏都会在 3 天窗口内重抓，只有更多才覆盖；本机按文件大小同步；打包失败也清服务器临时文件。真实数据 11-04 有 14 只开头缺 2 至 51 分钟，交易所已不提供，补不回。
- T-DATA-20261107-CANDLES-1M · claude · deployed_merged_main_c5bda515（DEC-20261107-07）：交易所 1m K 线只留约 3.5 天。每天 08:00 UTC（两个市场都收盘、引擎空仓）用 REST 保存 xyz 全部在线标的已收完的 1m，每 15 秒一个请求，遇限流当天停止，下一次补上。pull_backups 拉回本机并检查是否漏跑。WebSocket 不用：实测订阅不存在的标的会断掉整条连接，无成交的分钟也不推。
- T-OPS-20261107-RESTORE-DRILL · claude · offline_done_new_machine_pending：本机隔离环境按手册恢复。文件、依赖、回填、面包度、面板、周二任务和引擎启动都跑通，手册已补目录、软链、回填和钱包核对。未验证 systemd、cron 和真实钱包。
- T-FIX-20261107-EXTERNAL-CLOSE · claude · deployed_20261107（217c727e，DEC-20261107-06）：外部平仓通知显示实际成交时间和数量，晚补记时另列补记时间。xnlh-ops fills 改按 exit_time 匹配，晚补记的平仓不再误报漏记。
- T-FIX-20261107-ZERO-EQUITY · claude · deployed_20261107（217c727e，DEC-20261107-06）：主 DEX 有钱而现货是零判不可信；零权益须 3 周期且持续 90 秒才重置，重置发告警；10% 复盘节点不被重置清除；R2 恢复失败时整体撤销并重试，审计不丢。改 hl-client、breaker.rs。
- T-OPS-20261107-BACKUP-SCHEDULE · claude · deployed_merged_main_9eb8f089（[DEC-20261107-05](../DECISIONS.md#decision-dec-20261107-05-backup-schedule)）：Windows 任务 XNLH-PullBackups 已装（用户明确“定时备份”），每天 11:30 北京时间。失败经 xnlh-ops notify 告警，成功写 last_local_pull，盘前自检 3 天黄、6 天红。ops 需部署，不动引擎。
- T-OPS-20261107-KR-CALENDAR · claude · open：KRX 2026 表和 rules 比，rules 缺 05-01、06-03、07-17、08-17、10-05，多一个周六 09-26，都已过去。还没有 2027 官方表，日历编译进二进制。
- T-AUD-20261107-CODEX-REVIEW · claude · merged_main_959268a4：整合 Codex 复审结果。R1 release_files 恢复失败现在退出 3；R3 pull_backups 按引擎规则校验风控值并拒绝未来时间的权益，真实备份 2026-11-06 仍通过。R2 breaker.rs 恢复审计丢失已确认未修，需用户单独确认。09-14 五笔来自已停用的 Sweep 模式（61d4f0e0）。韩国 2027 假期未能从 KRX 核对，仍待办。
- T-OPS-20261107-ONE-TELEGRAM · claude · deployed_merged_main_fd73a30b（[DEC-20261107-04](../DECISIONS.md#decision-dec-20261107-04-one-telegram)）：三份 Telegram 发送合成 telegram 库，Python 走 xnlh-ops notify。real cabb5c1b、ops e06b3792，06:18 UTC。门禁 13 道，新增 RUST_TESTS。
- T-CLEAN-20261107-UNUSED-RUST · codex · merged_main：固定 a5017718，删除 rolling-cli / portfolio-cli；portfolio-engine仍被quant-pyo3研究入口调用，保留。real bc4709d0 / ops fd8ac7b1哈希不变；独立ext4完整12/12，747通过/2跳过。未连生产、未合入，见archive/docs/UNUSED_RUST_CLI_CODEX_20261107.md。
- T-FIX-20261107-HISTORICAL-COMPARISON · codex · merged_main：固定a5017718；UTC历史区间/共用逐笔匹配，默认120s匹配13/20，显式研究3600s复现14/20；旧Sweep五笔与KORU未匹配如实报出。61定向通过，完整12/12、761通过/2跳过；未连生产、未改模型，见archive/docs/HISTORICAL_COMPARISON_CODEX_20261107.md。

- T-RES-20261107-LIVE-VS-BT · claude · done_readonly：封存前 20 笔实盘对同标的同期回放，14 笔对上，其中 12 笔价格差不超过 0.09%，执行不是主因。同标的同期回测同样亏（35 笔价格变动合计 -13.32%，实盘 20 笔 -4.53%）。09-14 五笔 -12.31 USD 回测没有，原因未查。回放用研究口径成本，滑点高于实盘。引擎约定：保本和跟踪只从下一根 K 线生效，同根先判止损。实盘在同一小时内就能触发保本，ARM 09-22 因此差 1.65%，这部分的大小未知。DualResolutionExitOperator 和 quant_rs 已可用，缺的是分钟级数据。脚本 quant/research/quick_check_20261107.py。
- T-RES-20261107-QUICK-CHECK · claude · done_readonly：只用封存前数据。回测仅 109 天（06-09 至 09-26），收益几乎全在 8 月前；8 月起三种口径 +0.85%、-0.65%、+3.29%，每笔均值的区间跨零。实盘 09-12 起 -6.13%，比回测任何 39 笔窗口都差。前 10 笔占净利 84-94%。回测门禁 align_universe=False 造成 GATE_NO_DATA，已修：回放时标的连续 7 天无 bar 就退出合格范围（1160b73c，门禁 12/12，默认参数和生产面包度不变）。修后封存前回测 +35.94%、113 笔，8 月前 +31.55%，8 月起 +3.29%。
- T-SUB-20261107-OLD-DEPLOY · claude · merged_main_ed26c980：删除 deploy.py、deploy_rust_binary.py、healthcheck.py，文件清单留成 release_manifest.py，手动回退写进 quant/scripts/README.md。门禁 12/12，两个二进制哈希不变。服务器 contracts/manifest.json 的 release_manifests 字段随下次文件发布更新，生产不读这个字段。
- T-SUB-20261107-REMOVE-GO · claude · deployed_merged_main_69760ef1（[DEC-20261107-03](../DECISIONS.md#decision-dec-20261107-03-remove-go)）：real bc4709d0，03:16 UTC。删除 quant-go 和面板静态文件同步，门禁 13 道变 12 道。
- T-SUB-20261107-RUST-SELECTION · claude · deployed_merged_main_2199c7d8（[DEC-20261107-02](../DECISIONS.md#decision-dec-20261107-02-subtraction)）：精简第 2、3 步。删 Rust universe-engine、xnlh-ops 的 rotate/universe-report/features/score/evaluate/signal-parity/sltp-parity、run_daily --data-only；删 quant/reference 退役引擎及只测它的用例，门禁去掉对它的参数审计和冒烟。xnlh-real 哈希不变，xnlh-ops 变为 fd8ac7b1。根 README 目录树待改。
- T-FIX-20261107-ROTATION · claude · deployed_merged_main_c400db74（[DEC-20261107-01](../DECISIONS.md#decision-dec-20261107-01-rotation-recovery)，11-10 首次真实运行）：周二流程。定时任务环境原本读不到 Telegram 配置，失败告警发不出；现在所有异常走同一入口告警，换池完成也发消息，少于 5 个标明。冻结的换池决定最先补完，注册表换池改单事务，别名不重复计根数，账本名单不可读时中止。C3-03 留到减法删除 Python 门禁判定，C3-05 未修。
- T-FIX-20261107-RECOVERY · claude · merged_main_c400db74：`pull_backups.py` 把备份拉到本机并校验（已真实跑通一次，未排定时）；恢复手册在 scripts README，换服务器未演练；`release_files.sh` 发布 ops 和文件；门禁数据移到 D:\XNLH-gate-input；生产 crontab 收入仓库；修采集器偶发测试；删 hl-sync、audit_hl_account、export_to_parquet。精简清单待做：Go 工具、universe-engine、reference、旧发布脚本、行情采集器、费用证据链。
- T-FIX-20261106-BACKEND-ALL · claude · deployed_verified_merged_main_8441365e（[DEC-20261106-03](../DECISIONS.md#decision-dec-20261106-03-backend-all)，部署后待 user 轮换 Telegram Token）：全面扫描修复第 2、3、4 批。分支 claude/T-FIX-20261106-backend-all。止损和出场（挂单只查可交易和有仓的 DEX、main 和 xyz 分开判新鲜度、平仓失败退避告警）；统一日历；门禁只认当日 OFF；无法入账的平仓 12 小时后隔离并恢复开仓，用户决定隔离的平仓不计入连亏；无关 DEX 故障不拦全账户；10% 回撤改复盘节点，resume-review 带原因恢复；Token 不进日志；采集线程重启；钱包到期；假绿改未知；面板失败保留数据。上线顺序：引擎先于 resume-review 命令
- T-FIX-20261106-MARKET-CALENDAR · claude · deployed_verified_merged_main_8441365e：全面扫描修复第 2 批的日历部分。引擎美股和韩股改读共享日历，删掉重复的假日表；11-27、12-24 和 2027-11-26 半日市 18:00 UTC 强平；日历覆盖范围外不开新仓，强平退回常规时段。日股尚未进入共享日历，暂留本地表
- T-FIX-20261106-RELEASE-SAFETY · claude · merged_692f8b3d_binary_unchanged：全面扫描修复第 1 批。Codex G 复现的发布工具缺陷：停服后读库失败、启动后检查异常跳过回滚、摘要错误仍启动、状态未知仍换件、回滚只查磁盘、无新心跳算成功、门禁只看文字、无 DONE 仍清理。只改 release_cutover.py、release_real.sh 与测试，不碰引擎，未上生产。

- T-AUD-20261106-DEEP-CLEAN · claude · audit_started：用户要求全面审查与深度清理（更快、更稳、更鲁棒、面板更好看更清晰、性能更好）。先只读审查、出分级报告，再逐项批准实施。

- T-FIX-20261106-STUCK-EVIDENCE · claude · deployed_verified_merged_main_10e3abb（[DEC-20261106-02](../DECISIONS.md#decision-dec-20261106-02-stuck-evidence)）：KORU止损成交比detected_at晚53毫秒，校验永久失败；分笔开仓均价超百万分之一容差也会卡账（AMD数据复现）。发现时间宽限60秒、价格容差十万分之一，平仓与减仓共用。real 389通过，新增用例改前失败；固定业务da781b1完整13/13（Python806/6跳过，WSL ext4）。03:31生产副本+KORU真实返回本地重放：入账-9.057235，39笔，连亏4，重启不重复，零下单。未合main、未部署。

- T-FIX-20261106-REJECT-STATUS · claude · deployed_verified_merged_main_561f422（[DEC-20261106-01](../DECISIONS.md#decision-dec-20261106-01-entry-scope)；CRWV/AMD已由引擎补记）：11-05 16:12 UTC NBIS止损成交前1秒补挂的新止损单返回reduceOnlyRejected，解析器不认识，external_close_pending_NBIS无法结案，线上旧版自此冻结全账户开仓。hl-client按文档列全16种拒单状态为无成交终态，未列明状态仍Unknown。hl-client 72、real 386通过（新增2例改前失败）；固定业务5906760完整13/13（Python806/6跳过，WSL ext4、输入与原门禁逐文件sha256一致；/mnt/d上多次12/13为IO慢导致采集器用例超时）。生产副本+真实成交本地重放：启动无恢复错误，NBIS入账35→36，连亏1，重启不重复，零下单。副本另见CRWV(-0.09)、AMD(-9.64)已被交易所止损成交但未进trades，且键已清；对照2d190a6源码，推断走了reduce-only拒单后清键不记账的路径（未读日志证实）；新代码该路径已不清键，历史两笔待用户决定。未合main、未部署。

- T-FIX-20261105-ENTRY-SCOPE · claude · merged_main_abff756_not_deployed：清洗第一阶段，用户交由 claude 接手，codex 第四批应用户要求停在 f3d0729。D01 改为单标的范围：外部平仓待核/减仓隔离/孤立 entry_time/内部回执只暂停所属标的；连亏按"已入账+未结案平仓数"保守判断达 6 才拦全账户（只判断不落库）；无法归属标的的记录、风控状态损坏、在途记录损坏仍拦全账户。新增 NBIS 隔离重放等 3 个场景用例（改前 2 个失败），4 个旧用例由"冻结 AMD"改为"只拦所属标的且锚点保留"。real 385 通过、clippy -D warnings 与契约 ERROR 0；固定业务 26b5b2d 完整 13/13（Python 806 通过/6 跳过，父子退出 0，受测前后干净）。此前同环境 3 次 12/13 为计时类用例超时，同环境跑基线 f3d0729 亦为 12/13（采集器 SIGINT 用例）。基于 f3d0729 而非 main（main 含被判不予验收的 ac1f0c0）；2026-11-06 经用户"合"快进至 main abff756，未部署。

- T-FIX-20261105-DATA-CLOCK-REWORK · codex · full_gate_passed_pending_user_core_merge：第三批行情入口、闭合/信号/落库统一、数值时间防御与Rust人工换池提交恢复已修；生产Python选股及1460个美/韩日期一致性已核查。real382、client71及相关ops/集成与Python89通过/2跳过；固定业务7e3aeea完整13/13、Python806通过/6跳过、父子退出0且受测前后干净。agy5e3ab7f未整批采用，缺anchor不删；模型/时窗/未知风险政策不变，未合main/部署。[实现与范围](../../../archive/docs/DATA_CLOCK_REWORK_CODEX_20261105.md)。

- T-FIX-20261105-LIFECYCLE-REWORK · codex · full_gate_passed_pending_user_core_merge：用户要求接手；隔离候选23eb816反向撤销ac1f0c0并按PL01–06重做：退出回执与风险只记一次、真实SL状态、坏风险保留持仓管理、只读历史单任务隔离。real376通过，client/ops及clippy/契约通过；固定业务46919ce完整13/13，Python806通过/6跳过、父子退出0、受测前后干净。保留agy第三批、D01/D03/D04与行情边界；未合main、未连接生产。[实现与边界](../../../archive/docs/LIFECYCLE_REWORK_CODEX_20261105.md)。

- T-FIX-20261105-EXIT-PROTECTION · agy · review_blocked_requires_rework：第二批持仓保护、退出、对账与风控加载防御已完成候选（ac1f0c0）：PL07 行情缺失解耦 EOD 与超时强平兜底、PL01 平仓落库失败保留 entry_time 锚点、PL02 reduce-only 确认空仓保留锚点供对账扫描、PL03 平仓成交回报数量防膨胀裁剪、PL05 风控关键状态损坏 Fail-Closed 阻止静默洗白。全量门禁 13/13 通过（806 通过 / 6 跳过），Rust 369 项全过；已推 origin/agy/T-AUD-20261105-edgecases，后已进入主干cd59c13；codex复核不予整批验收，准备隔离回退重做。[复核记录](../../../archive/docs/AGY_EXIT_ACCEPTANCE_CODEX_20261105.md)。

- T-AUD-20261105-POSITION-LIFECYCLE · codex · audit_complete_fixed_in_codex_candidate_46919ce：9个真实入口离线探针/16条观测，复现平仓落库失败丢恢复锚点、reduce-only空仓清理漏补账、异常成交回包、SL假武装、坏风险状态重启默认正常、历史对账阻塞退出6项；另保留1条挂单缺席政策边界不升级事故。私有快照364+9回归373通过；业务源码零改动，原审计不改业务；六项后由本页LIFECYCLE-REWORK候选修复并完整门禁，未合入/生产/部署。[证据与集中修复范围](../../../archive/docs/POSITION_LIFECYCLE_AUDIT_CODEX_20261105.md)。

- T-FIX-20261105-ENTRY-RECOVERY · codex · merged_main_cd59c13_not_deployed：第一批B01–B09已实现候选：元数据/SDK同源恢复、有限时窗重试、未发出与发送未知区分、精确意图清理及逐标的阻断留痕；D01/D03保持。Rust整包与恢复/HTTP用例通过；业务dc8b7de完整13/13、806通过/6跳过、父子退出码0，受测前后干净；已随cd59c13合入，未连接生产、未部署。[本批修复与边界](../../../archive/docs/ENTRY_RECOVERY_FIX_CODEX_20261105.md)。

- T-AUD-20261105-SYSTEM · codex · inventory_started_plan_recorded：保留ENTRY-BLOCKERS九项与原始证据，建立14域源码入口/数据/状态核查清单；入口清点后按6个工作包处理开仓、保护对账、行情选股、存储后台、面板告警、联合演练。已核实服务/权益心跳不表达完整开仓就绪的跨层缺口；不重复新增缺陷数。尚未完成全系统行为验证，未改业务、未连生产。[总计划与批次](../../../archive/docs/SYSTEM_AUDIT_PLAN_CODEX_20261105.md)。

- T-AUD-20261105-ENTRY-BLOCKERS · codex · audit_completed_first_batch_candidate_not_deployed：已部署2d190a6的开仓全链路清单已查；原9项已作为第一批实现候选，尚未部署（原证据8项入口探针、1项SDK静态链路）；3项政策/输入边界分开。隔离副本真实引擎13个审计函数（含16项守卫场景）通过，正常突破正例可下单；未改业务、未连生产、未放宽门禁。[问题与完整拦截清单](../../../archive/docs/ENTRY_BLOCKERS_AUDIT_CODEX_20261105.md)。

- T-FIX-20261105-REDUCTION-SNAPSHOT · codex · deployed_verified_pending_merge：来源2d190a6完整13/13，06:09:28 UTC real96fd3793/PID3112810上线，06:09:40自动解除NBIS隔离。后检权益780.995996/FLAT0/成交35且全表摘要一致；KORU启动评估被EOD拦截，无补开。06:21:29远端暂存CLEAN，旧件备份保留。[修复与发布收据](../../../archive/docs/NBIS_REDUCTION_SNAPSHOT_CODEX_20261105.md)。

- T-DEP-20261103-DASHBOARD-DATA · codex · deployed_verified_merged_main：user“部署吧”授权仅发布候选4a18c3c的app.py/panel.js；17:56:11 UTC新dashboard PID3075214/worker3075216上线，2026-11-02 17:58:27 UTC独立后检active/running/NRestarts0、两件SHA匹配、其他静态件未变、未认证401。real3070170/collector2976573及启动时间保持，暂存清理/旧件备份保留。[发布与收据](../../../archive/docs/DASHBOARD_DATA_RELEASE_CODEX_20261103.md)。首次SSH握手超时在写入前中断，换代理复核后完成；未读生产库/凭据、未回滚、无子代理。user随后明确“合入吧”，源码及发布收据随本次快进合入main。

- T-FIX-20261103-DASHBOARD-DATA · codex · deployed_and_merged_main：user明确“修复”，仅修账户重复历史查询、交易池重型统计、聚合等待与初始化刷新门闩；背景/视频/落雪/样式不动。已实现账户独立刷新、轻量池和WAL感知历史复用；定向与浏览器已验证，最终受测b1c39bd完整13/13（805通过/7跳过，直接退出0）；既有采集器SIGINT测试波动按报告保留，未冒称已修复，[交付与边界](../../../archive/docs/DASHBOARD_DATA_FIX_CODEX_20261103.md)。实现/验证阶段使用既有本地副本与离线夹具，先写反例再实现；后续仅面板发布见上方T-DEP，本次未读生产库/凭据、未动real/collector，无子代理。候选分支codex/T-FIX-20261103-dashboard-data，基于origin/main@e1feecd并保留本人的前序调查材料。

- T-AUD-20261102-DASHBOARD-STARTUP · codex · completed_followup_in_T_FIX_20261103_DASHBOARD_DATA：user明确问题在数据，背景/视频/落雪/样式均不动。已用既有本地副本调用真实Flask/SQLite并核对有效账户路径：权益历史重复扫描、交易池全市场重复统计、fast聚合顺序等待和初始化门闩已定位；受控延迟证明账户已好仍被指标拖住。单轮本地耗时不当作线上时延；默认页数据中心已有隐藏跳过，未误判。下一批只优化数据查询复用/首屏优先级/持续刷新。[完整调查与数据修复计划](../../../archive/docs/DASHBOARD_STARTUP_AUDIT_CODEX_20261102.md)。本轮业务源码零改动，无读生产库/凭据/下单/停启/部署，无子代理。

- T-FIX-20261102-MANUAL-CLOSE · codex · production_deployed_verified_records_closed：业务198e444已合main；11:35:16 UTC新real0f095a4a/PID3070170上线，原子替换/运行磁盘双SHA、前后副本与后续心跳核验通过。KORU真实人工平仓由引擎自动补记，trades28→29、pending清除、账户762.743071/FLAT0/风控保持，不重复扣款；配置净额0.610670634与实际费后0.488601分列。[修复](../../../archive/docs/MANUAL_CLOSE_CODEX_20261102.md) / [实际发布收据](../../../archive/docs/MANUAL_CLOSE_RELEASE_CODEX_20261102.md#实际发布完成收据)。本批只发布real，面板/采集器未动，暂存CLEAN/旧件保留；发布记录由user本轮明确“合入”批准归集主干；本批收尾，未启用子代理。

- T-REL-20261102-NONCE-ENTRY-CLOCK · codex · real_deployed_frontend_now_published：业务已合24dcfbc，联合13/13、Rust430通过；用户最终“执行 real 部署”，08:25:59 UTC新real 6cfdbae3/PID3068210上线，前后资金762.743071/FLAT0/风控与KORU未决1项保持、运行磁盘双SHA一致，08:35:12远端CLEAN、旧real回退保留。[实际收据](../../../archive/docs/NONCE_ENTRY_CLOCK_RELEASE_CODEX_20261102.md#real-only实际部署完成收据)。原待发面板时窗说明已随本次共享脚本发布补齐；本条real发布当时dashboard/collector未动，当前面板版本见本批发布；该批发布记录已随198e444合入；real后续由本页手动平仓修复替代，面板当前发布见本批记录。

- T-FIX-20261102-SDK-NONCE · codex · production_real_deployed_verified：CAS nonce修复已随real 6cfdbae3/PID3068210上线；联合测试与发布证据见上方，不手动补单或重放信号。

- T-FIX-20261102-ENTRY-CLOCK · codex · runtime_and_frontend_deployed：防延续信号跨小时追单与刚闭合bar守卫已随real上线；面板日期时窗/闭合评估说明源码已合，本次panel.js发布后前端补齐（HTML此前已是当前主干版本）。已有持仓与未知订单保护保留；KORU后续已由本页手动平仓修复发布恢复入账；此处原时窗模型逻辑未再修改。

- T-FIX-20261101-FRONTEND-PERFORMANCE · codex · full_gate_passed_pending_user_merge：请求共享/分组轮询、内容绘制、连接代次/报价范围、隐藏页与字体动效、WSGI 缓存并发已修；[交付与证据](../../../archive/docs/FRONTEND_PERFORMANCE_FIX_CODEX_20261101.md)。受测 9f6b882，定向118通过、完整13/13（795通过/6跳过，直接退出0）；保留布局/壁纸与真实失败语义，未合入/部署/操作生产/启用子代理。

以下成果已归集到一个候选分支 `codex/T-CLOSE-20261101-maintenance`，本轮收尾不再拆成四批合入。联合验收结果见[收尾记录](../../../archive/docs/MAINTENANCE_CLOSEOUT_CODEX_20261101.md)。

| 工作 | 进度 | 成果入口 |
|---|---|---|
| 文档、决定与归档导航 | 联合验收通过，待用户合入 · codex | [首页](../../../README.md#工作入口) · [归档总览](../../../archive/docs/SYSTEM_KNOWLEDGE_20261101.md) |
| 本地环境检查 | 联合验收通过，待用户合入 · codex | [workspace check](../../../archive/docs/WORKSPACE_CHECK_CODEX_20261101.md) |
| 独立运行概览 | 联合验收通过，待用户合入 · codex | [overview](../../../archive/docs/RUNTIME_OVERVIEW_CODEX_20261101.md) |
| 门禁自动收据 | 联合验收通过，待用户合入 · codex | [使用说明](../../../archive/docs/GATE_RECEIPTS_CODEX_20261101.md) |

<details>
<summary>展开本批任务编号与验收边界</summary>

| 任务 | 状态 | 本批交付 | 完成边界 |
|---|---|---|---|
| T-OPS-20261101-GATE-RECEIPTS | combined_full_gate_passed_pending_user_merge；codex 独立 | 门禁自动保存日志、版本、逐项结果、耗时与直接退出码 | 基于origin/main@9b38e65；[用法与验证](../../../archive/docs/GATE_RECEIPTS_CODEX_20261101.md)；44项定向回归/F821、20原定义AST保持及真实受控失败记录通过；独立阶段未跑完整门禁；本轮联合13/13见收尾记录，尚未合main；现已与前两项归集验证，不连接生产 |
| T-OPS-20261101-RUNTIME-OVERVIEW | combined_full_gate_passed_pending_user_merge；codex 独立 | Go运行总览：服务、巡检引用行情、L2/逐笔采样、选股日志与任务登记分列 | 基于origin/main@9b38e65；[用法与验证](../../../archive/docs/RUNTIME_OVERVIEW_CODEX_20261101.md)；Go定向/全包race/vet、真实探针fixture及4场景二进制离线输出通过；不读库、不改面板、不连接生产；独立阶段未跑完整门禁；本轮联合13/13见收尾记录，尚未合main |
| T-OPS-20261101-WORKSPACE-CHECK | combined_full_gate_passed_pending_user_merge；codex 独立 | Go workspace check：纯本地工作区环境/依赖/数据路径/产物准备检查 | 基于origin/main@9b38e65；[使用与验证](../../../archive/docs/WORKSPACE_CHECK_CODEX_20261101.md)；Go定向/全包race/vet及真实本地检查通过，独立阶段未跑完整门禁；本轮联合13/13见收尾记录；不读.env/库内容、不联网/安装/建链；已归集到本批候选，尚未合main |
| T-DOC-20261101-ENTRY-NAVIGATION | docs_checked_pending_user_merge；codex 独立 | 首页直达入口、任务板当前队列、版本分层与历史折叠 | 原9段任务/11段状态正文与48个任务编号保留；470条导航核对、20篇台账/规则原文及版本祖先检查通过；不连接生产；README完整差分见归档，待用户批准合入 |
| T-DOC-20261101-ARCHIVE-KNOWLEDGE | docs_checked_pending_user_merge；codex 独立 | [阶段知识总览](../../../archive/docs/SYSTEM_KNOWLEDGE_20261101.md)、[全部归档主题目录](../../../archive/docs/INDEX.md)与机器目录 | 205篇原归档与本批新增材料按8主题登记；数量以最新机器目录为准；349条导航链接/原索引全文/原材料不变/目录摘要核对通过；不搬目录、不改业务、不连接生产；待用户批准合入 |
| T-DOC-20261101-DECISIONS-SUMMARY | docs_checked_pending_user_merge；codex 独立 | DECISIONS单文档主题汇总、118条原始编号索引与同号区分 | 基于origin/main@9b38e65；12主题/118主干记录/4候选决定单列，原文SHA保持、链接与差分检查通过；仅文档，不跑代码门禁、不操作生产，待用户批准合入 |

</details>

## 待验候选与暂停项

| 条目 | 目前位置 | 下一步条件 |
|---|---|---|
| 多供应商 / 新标的 M1–M3 | agy 整合候选 5139141；本地主工作树分支 agy/T-FEAT-20261031-multi-dex-rebase；未合入当前 main | 针对整合尖端核对差分与联合验收，再由用户批准合入/发布；旧 ba8fde5 的门禁不代替本次验收 |

资金费/NAV 等未启用政策、可选资产清理与冻结项目在下方保留，不因文档整理自动恢复执行。
[已交付与背景资料](#board-background) · [决定与批准依据](../DECISIONS.md) · [归档完整目录](../../../archive/docs/INDEX.md)

<a id="board-background"></a>

## 已交付与背景资料

各块保留整理前的原始记录和证据链接；展开后可追溯。旧“当前”“待合”均按原写作时点理解，上方队列和后续执行记录用于校准。

<details>
<summary>展开近期阶段交付与原队列明细（原“当前工作”完整内容）</summary>

| 任务 | 状态 | 本批交付 | 完成边界 |
|---|---|---|---|
| T-DOC-20261101-ARCHIVE-KNOWLEDGE | docs_checked_pending_user_merge；codex 独立 | [阶段知识总览](../../../archive/docs/SYSTEM_KNOWLEDGE_20261101.md)、[全部归档主题目录](../../../archive/docs/INDEX.md)与机器目录 | 205篇原归档与本批新增材料按8主题登记；数量以最新机器目录为准；349条导航链接/原索引全文/原材料不变/目录摘要核对通过；不搬目录、不改业务、不连接生产；待用户批准合入 |
| T-DOC-20261101-DECISIONS-SUMMARY | docs_checked_pending_user_merge；codex 独立 | DECISIONS单文档主题汇总、118条原始编号索引与同号区分 | 基于origin/main@9b38e65；12主题/118主干记录/4候选决定单列，原文SHA保持、链接与差分检查通过；仅文档，不跑代码门禁、不操作生产，待用户批准合入 |
| T-DOC-20261031-OBS-CLOSEOUT | merged_main_9b38e65；agy 独立 | 观察项实战核验归档：T-OBS-16（真实成交/SL/保本换挂闭环）与 T-OBS-19/24（429限频防御性降级与自愈）经 10-30 实战核验正式结项，看板明面待办清零 | 纯文档归档；9b38e65已为本分支主干基点，本轮校准旧“待合”状态；交易与429结论按原取证窗口，本轮未重新核查逐笔数据或操作生产 |
| T-DOC-20261030-EVIDENCE-CLOSEOUT | merged_main；codex 独立 | 两项研究、共享底座发布档案与当前任务状态归集；[本批核对](../../../archive/docs/EVIDENCE_CLOSEOUT_CODEX_20261030.md) | 基于origin/main@4172372；不带入M1–M3源码，不操作生产；最终13/13、直接退出0，原始材料137件同源；user本轮明确“合入”，获准快进合main |
| T-DEP-20261029-SHARED-FOUNDATION | production_deployed_records_merged_main；codex 独立 | [17件发布与四副本收据](../../../archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md#9-生产部署执行收据)从b32c1c0原样归集 | 源码已合02defae、10-29已部署；本轮仅整理独立分支记录，不重复发布或删除回退 |
| T-FEAT-20261029-MULTI-DEX-LISTINGS | M1_M2_M3_candidate_paused_not_merged；codex 独立 | 候选codex/T-FEAT-20261029-multi-dex-execution-m3@ba8fde5包含发现/独立历史/执行准备，旧候选完整门禁通过 | 尚未合入/部署；恢复前须整合已上线止损查询与DST修复并联合验证。本轮不实施或放行 |
| T-AUD-20261030-NIGHT-REPLAY | analysis_completed_archived_merged_main；codex 独立 | [昨晚实际池回放](../../../archive/research/breakout-replay-20261029/REPORT.md)：独立门禁ACTIVE，3笔多头16:00入场/17:00 bar止损，模拟-21.05U/实盘账户-20.92U | 授权alpha副本两层SHA通过，远端暂存清理；记录与复现脚本本批获准合main；未改模型/部署；宇宙采样和成交差异保留 |
| T-AUD-20261030-BACKTEST-STOP-REVIEW | analysis_completed_archived_merged_main；codex 独立 | [只读历史核查](../../../archive/research/backtest-stop-review-20261030/REPORT.md)：固定实验截止日前76笔；最长6连亏、15固定止损/7当根、同刻双止损、两期门禁零交易；没有完全相同的同刻三笔全亏 | user要求核对回测；独立SQL/Python计数与只读SHA保持；参数相同但旧门禁/费用/1H成交粒度不等于昨晚精确重放；无后续盲测/生产/模型改动/子代理 |
| T-FIX-20261030-DST-SIGNAL-WINDOW | merged_main_and_production_deployed_verified；agy 独立 | 美股突破信号时窗与EOD自适应夏冬令时（冬令时平移至UTC 15-17与21点EOD）；三端对齐并同步Go静态资源；real f288a940/PID2994416与dashboard已发布上线并核验 | user明确“合并执行”；22b0b02快进合入main；旧二进制备份留存、新二进制sha256/PID/节拍验证通过；13/13 PASS、Cargo测试全过、compare_rust_py 0差异 |
| T-FIX-20261030-LIVE-TRADE-LOSS-LEDGER | merged_main_and_production_deployed_verified；codex 独立 | [事故与发布收据](../../../archive/docs/LIVE_TRADE_LOSS_LEDGER_INCIDENT_CODEX_20261030.md)：real a12c54b2/PID2989310已发布；00:44:53三笔真实止损自动补账，四副本核验20→23、连亏0→3、pending3→0，两次后检不重复 | user明确“部署”后本轮再确认“合入吧”；原完整13/13/Rust593通过；只停启real、资金764.841172/FLAT0/熔断与Gate保持；旧件回退留存、远端暂存已清；本批快进合入main；模型保持，未启用子代理 |
| T-AUD-20261029-PROFILES-U3 | merged_main_and_production_deployed；codex 独立 | [U3调查与计划](../../../archive/docs/STRATEGY_PROFILES_U3_PLAN_CODEX_20261029.md)：三种profile/实际构造入参、Flask/Go真实路由与共享JS来源传递已核；[U3实施](../../../archive/docs/STRATEGY_PROFILES_U3_IMPLEMENTATION_CODEX_20261029.md)：18件按计划接入；79项Python、Go全包/race/vet、Rust334项及参数审计通过 | profile、配置接口与参数来源已随02defae合入，10-29共享底座17件已发布；不是待实施/待发布。 [10-29执行收据](../../../archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md#9-生产部署执行收据)。 |
| T-REF-20261028-ASSET-IDENTITY-U2 | merged_main_and_production_deployed；codex 独立 | [U2实施与验证](../../../archive/docs/ASSET_IDENTITY_U2_CODEX_20261028.md)：单源别名、三端对照、Go完整instrument键和四DEX同名对账；Python92通过，Go全包/race/vet，Rust客户端/引擎/运维通过 | 三端身份已合02defae并随共享底座发布；不等于多DEX新标的已获实盘准入。 [10-29执行收据](../../../archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md#9-生产部署执行收据)。 |
| T-REF-20261028-CALENDAR-CONTRACTS-U1 | merged_main_and_production_deployed；codex 独立 | [U1实施](../../../archive/docs/CALENDAR_CONTRACTS_U1_CODEX_20261028.md)：日历两份JSON归位contracts，三端读者/生成器/两套发布清单已接新位置；U1旧完整门禁13/13；本次联合门禁13/13、747通过/5跳过、直接退出0 | contracts来源已合02defae并配套发布；常规冬夏时窗另已随22b0b02/4172372合入发布。 [10-29执行收据](../../../archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md#9-生产部署执行收据)。 |
| T-AUD-20261028-SHARED-INTERFACES | U1_U2_U3_merged_and_deployed；codex 独立 | [统一接口调查](../../../archive/docs/SHARED_INTERFACES_SURVEY_CODEX_20261028.md)：八类边界、56份源码指纹、插件真实装配已调查；U1/U2已本地实施并验证见上两行 | U1/U2/U3已经交付；本轮仅整理记录，不重复部署、不新增修复工单。 [10-29执行收据](../../../archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md#9-生产部署执行收据)。 |
| T-FIX-20261028-MARKET-CLOCK-A | merged_main_and_python_deployed；codex 独立 | [A批底座](../../../archive/docs/MARKET_CLOCK_FOUNDATION_CODEX_20261028.md)、[发布记录](../../../archive/docs/T_DEP_20261028_CALENDAR_A_CODEX.md)：三端源码已合9513ef0；Python日历/面板五件已发布，临时目录已清理、回退保留 | 9513ef0源码与五件Python发布记录已在主干；旧“B尚未实施”为当时快照，常规DST已由22b0b02交付。 |
| T-AUD-20261028-MARKET-CLOCK-DESIGN | regular_DST_delivered_remaining_design_not_accepted；codex 独立 | [调查与实施建议](../../../archive/docs/MARKET_CLOCK_INVESTIGATION_CODEX_20261028.md)、[原计划](../../../archive/docs/MARKET_CLOCK_INVESTIGATION_PLAN_CODEX_20261028.md)：用户要求先执行已查明时钟整改，全项目统一契约目录后置 | 常规冬夏切换22b0b02已合入发布，不再列未修；原设计更广的半日市统一、故障降级与策略时钟身份不由该补丁自动验收，也不自动另派任务。 |
| T-FIX-20261028-MARKET-CALENDAR | deployed_with_clock_A_verified；codex 独立 | [市场日历与时钟修复](../../../archive/docs/MARKET_CALENDAR_FIX_CODEX_20261028.md)：a45cfab与A底座一起合入并发布；现有面板使用共享日历，布局不增运行区 | 日历与A底座已合并发布；旧fixed_utc是当时状态，现役常规冬夏时窗以22b0b02/4172372为准。 |
| T-DEP-20261027-DASHBOARD-BACKEND | merged_main_and_deployed；codex 独立 | [执行记录](../../../archive/docs/T_DEP_20261028_DASHBOARD_BACKEND_CODEX.md)、[独立示意图](../../../archive/docs/SYSTEM_FLOW_20261028.md)；c9e818c已合，Go本地已采用，两个Python后端文件已发布 | 执行记录与系统示意图已在主干、后端已发布；保留动态ExecStart误报及独立后检，本轮不重复停启。 |
| T-OPS-20261027-ASSET-RETENTION | merged_main_c9e818c_cleanup_not_executed；codex 独立 | [C批处置清单](../../../archive/docs/ASSET_RETENTION_CODEX_20261027.md)：P01–P06已逐项裁定保留；仅3件云端同摘要副本列删除候选 | 原观察时点130项本地历史、23项bin、47项发布备份、18项数据备份有记录；6个0700目录保留未读；没有执行候选删除，本次面板发布另增回退留底 |
| T-FIX-20261027-DASHBOARD-RUNTIME | merged_main_c9e818c_backend_deployed；codex 独立 | [成果保留与面板恢复](../../../archive/docs/DASHBOARD_BACKEND_ONLY_CODEX_20261027.md)：B后端接口/检查保留并发布，原面板不加运行区；原展示源在Git历史 | 沿用3c74b63最终完整验证；app085bd52e/runtime274bae7f已发布，仅停启dashboard；主机元数据与认证边界已核，认证财务API/数据库未核 |
| T-FIX-20261027-GO-INSPECTION | merged_main_c9e818c_local_cli_adopted；codex 独立 | [Go 修复](../../../archive/docs/GO_INSPECTION_FIX_CODEX_20261027.md)：服务/日志与本地副本分离，读错不转正常，diff不自动备份；现用CLI为ea914351 | 构建与既有门禁产物摘要相同，version/help通过；旧25f20fdc留本地bin备份；没有替换云端Rust ops或部署Go serve |
| T-AUD-20261027-SYSTEM-SURVEY | merged_main_c9e818c；codex 独立执行 | [正式报告](../../../archive/docs/SYSTEM_SURVEY_20261027.md)、六条数据链、八类防护与A/B/C有限交付已合；A本地采用/B后端发布/C清单保留 | B前端不新增展示；C三件可选清理尚未批准执行；自然成交、未启用政策与未读备份不升级为已验收 |

用户已确认《现役系统调用、数据与安全边界调查计划》并要求执行；现役深查，其余按调用关系定身份。本次不启用子代理。
阶段一整理文档，阶段二核对实物，本次正式调查沿现役调用追踪并校准前两阶段结论。
调查阶段未读生产数据库/凭据、未改业务；后续A/B代码候选见上表。目录、策略风控和生产服务未改；索引不是全仓逐行安全证明。
候选合入仍需用户批准。原文恢复、206任务索引、未完成项/十三准则、链接和主干祖先检查通过；[文档历史检查](../../../archive/docs/system-boundaries-20261027/verification.json)；[本次调查检查](../../../archive/docs/system-survey-20261027/verification.json)。

</details>

<details>
<summary>展开后续处置与候选</summary>

## 后续处置与候选

A/B/C源与准备记录已按用户批准合入c9e818c；A本地工具已采用，B两个后端文件已发布，原面板不新增展示。C三件删除提案未执行，其余按清单保留。本次发布回执/示意图在独立记录分支待文档合入，旧候选不再另合。
具体证据、范围及停止条件见[调查报告第7节](../../../archive/docs/SYSTEM_SURVEY_20261027.md#7-有限后续计划与验收)。

| 顺序 / 范围 | 已有事实 | 完成边界 |
|---|---|---|
| A 运维取证与失败语义 | Go check/status/doctor 存在主库读取；读错默认值可能显示正常；diff 有远端备份写入 | 限定调用/文件范围后修真实入口：服务/日志独立检查，财务检查只读获批副本；缺失/失败不显示正常 |
| B 现有面板运行说明补齐 | 三条行情链独立，dca 身份残留；Python/Rust 完结 bar 的拦截层不同 | 逐链显示来源/时间/结果；定向裁决截断差异，不凭静态差异改策略；不新建平台或重做样式 |
| C 本地/云端资产保留与处置 | P01–P06 已点名；03:00/03:10 现已辨明是两种备份 | 逐项保留/归档/可移除清单；有效回退和引用不受损；生产清理另批，受保护目录保留未查即可 |

调查已结束；A的Go整改、B的后端接口和原面板恢复、C的保留与去重清单均已合入，A采用/B后端发布已完成。C仅3件同内容文件可提议去重，其他明确保留，不将历史材料自动变成新待办。B展示待用户新方案。F4只确认默认选股入口收到未闭合bar，尚未证明结果影响，未改模型或自动追加修复。没有新证据时不追加理论缺陷队列。
本轮不支持“全系统需重写”，也不以条目清晰宣称代码质量已全面证明。

</details>

<details>
<summary>展开已交付的近期工程</summary>

## 已交付的近期工程

已合、已发布、真实事件验收分列；旧报告的“待合”是当时快照。

| 部分 / 原任务 | 仓内状态 | 运行或验证范围 | 证据 |
|---|---|---|---|
| 门禁镜像 / T-FIX-20261026-GATE-SHM-EQUIVALENCE、T-OPS-20261026-GATE-SHM-ACCEL | 964c7ad 初版、b92e684 补足均已合，不再待合 | 本地工具，无生产部署步骤 | [终验](../../../archive/docs/GATE_SHM_EQUIVALENCE_FIX_CODEX_20261026.md) |
| 测试拆分 / T-OPS-20261026-PYO3-TEST-DECOUPLE | 已合 8d55918 | 原断言保留，最终组合门禁见上行；不再列提速项目 | [核对](../../../archive/docs/ENGINEERING_CLOSEOUT_REVIEW_CODEX_20261026.md) |
| 十六模块职责归位 / T-OPS-20261026-DIRECTORY-CLARITY | c10077f 已合，发布记录 1b08ae8 已合 | 冻结参考/旧导入兼容及有限发布，不是云端全盘清理 | [整理](../../../archive/docs/DIRECTORY_CLARITY_CODEX_20261026.md) |
| 采集器停止 / T-OPS-20261026-COLLECTOR-SHUTDOWN | 代码 6860c98、发布记录 37f5504 均已合 | 单件已发布，正常停启与排空已有验收 | [发布](../../../archive/docs/T_DEP_20261026_COLLECTOR_SHUTDOWN_CODEX.md) |
| 面板一致性 / T-FIX-20261026-DASHBOARD-DATA-CONSISTENCY | f70b9b4 已合并定点发布 | 五项显示/数据问题已修，非完整运行可见性验收 | [说明](../../../archive/docs/DASHBOARD_DATA_CONSISTENCY_FIX_CODEX_20261026.md) |
| 账户证据、费用侧账、退出审计、本金候选 | 多批已合并发布，版本见 STATUS | 采集/修订/候选已有；资金费归属和 NAV 未启用 | [费用](../../../archive/docs/PNL_COST_COMPARISON_FIX_CODEX_20261025.md) / [本金](../../../archive/docs/CASHFLOW_NAV_AUDIT_CODEX_20261025.md) |
| 三端符号与路径 / T-OPS-32 | 源边界已修，现有物理布局按原决定保留 | SD-01 已合，不存在默认待执行的全仓搬库任务 | [路径](../../../archive/docs/T_OPS_32_NON_BACKTEST_PATHS_20261016.md) |

</details>

<details>
<summary>展开长期工程方向（按需求启动）</summary>

## 长期工程方向（按需求启动）

- 后续需求（user，2026-10-28）：完善xyz/para/mkts/io新增标的发现、元数据/历史行情准备和候选池接入；先调查再实施，不把当前四家写死为永久上限。U2已交付但不扩池；后续M1–M3仍为未合入候选，详见[工程蓝图](../../../archive/docs/ENGINEERING_ROADMAP_CODEX_20261028.md)。

用户2026-10-28要求[保留工程蓝图](../../../archive/docs/ENGINEERING_ROADMAP_CODEX_20261028.md)，日后慢慢推进：共同底座→完整策略模块→互补研究/Shadow→单账户互斥多策略→多账户→按账户/策略追溯与发布。后续阶段不是当前漏洞，不自动拆出新工单或授予实施权限。当前底座U1/U2/U3已合入02defae并于10-29配套发布；常规冬夏时窗22b0b02已合入发布。原时钟设计更广范围不由常规DST补丁自动验收。原有模型、风控及生产审批保持。

</details>

<details>
<summary>展开尚未启用的能力与政策（不计入当前修复）</summary>

## 尚未启用的能力与政策（不计入当前修复）

| 原条目 | 实际状态 | 启动条件 / 依赖 |
|---|---|---|
| T-AUD-20261025-FUNDING-IDENTITY | 核查材料已形成；资金费唯一身份、生命周期归属、最终性未放行 | 协议依据、非空样本与明确规则；[范围](../../../archive/docs/FUNDING_FINALITY_SCOPE_CODEX_20261024.md) |
| T-DESIGN-20261021-CASHFLOW-POLICY：净盈亏/连亏 | 继续现行即时风险净额；迟到费用已有只读差异，未追溯改写连亏 | 新政策单独确认；[规格](../../../archive/docs/PNL_LOSS_POLICY_SPEC_CODEX_20261025.md) |
| T-DESIGN-20261021-CASHFLOW-POLICY：本金/NAV | 本金候选已上线；资金流中性 NAV 风控未启用 | 身份、估值、迁移政策齐备后实施；[核查](../../../archive/docs/CASHFLOW_NAV_AUDIT_CODEX_20261025.md) |
| 第二模型接口准备 | 地图保留，未接第二策略或新增平台 | 真实研究需求与独立验收；[地图](../../../archive/docs/MODEL_INTERFACE_REVIEW_20261015.md) |

</details>

<details>
<summary>展开真实事件观察项（已结项 / 转入长期背景）</summary>

## 真实事件观察项（已结项 / 转入长期背景）

> 2026-10-31 结项记录（agy 经用户批准执行，见 [DEC-20261031-01](../DECISIONS.md)）：经 2026-10-30 实盘交易日多笔真实事件核验，核心实盘机制（开仓、结构止损、浮盈 1.5% 保本上链换挂、触发退出、连亏账本自动累计）以及网络异常处理（429 限流 fail-closed 防御降级与全自动恢复）均已在链上闭环验证，正式结项归档；大样本统计与被动门禁转入长期背景运行，明面待办清零。

| 条目 | 核实范围 | 10-30 实战核验事实与结项结论 | 状态 |
|---|---|---|---|
| T-OBS-16 | 自然新成交 / 交易所 SL / 保本换挂 | 10-30 产生 8 笔实盘成交（3多/5空），NET/CRWV/NBIS/AMD 4 笔达标 1.5% 浮盈并成功完成“先挂新保本单、再撤旧单”原子换挂，退出后资金与连亏账本（20→23）准确落盘 | **已结项** (closed_verified) |
| T-OBS-19 / T-OBS-24 | 真实 429 限流 / 降级与自愈 | 10-30 19:16–19:25 Hyperliquid 查询多 DEX 触发 429，引擎正确触发 fail-closed 防御降级（跳过撤销止损单保护挂单），并在 19:25:58 全量自动恢复 (recovered) | **已结项** (closed_verified) |
| T-OBS-18 / L4 | 现役版本真实成交样本 | 10-30 新增 8 笔真实样本，现役版本样本达 11 笔；进入长期背景统计积累，不占明面待办 | **转入长期背景** (background_tracking) |
| T-OBS-17 | 广度门禁自然翻转 | 10-30 B_now=26%（OFF 放行），规则正常生效；待未来极端行情自然翻转，后台守护静默运行 | **转入长期背景** (background_tracking) |
| 费用/外部成交相关观察 | 非空费用、外部平仓 | 10-30 真实费用已正常扣减计入已实现损益 (-$23.58)，侧账与账本已对齐 | **已结项** (closed_verified) |

观察不因时间过去自动完成，也不要求每天开分支。

</details>

<details>
<summary>展开历史阻塞与冻结</summary>

## 历史阻塞与冻结

| 原条目 | 状态 | 原因 |
|---|---|---|
| T-BT-02 | 历史证据阻塞 | 缺当时完整成员/刷新快照，不能证明精确重放 |
| T-SEC-01 / T-SEC-02 | frozen | 原决定暂不修改生产权限/删除公钥 |
| T-OPS-06 / T-OPS-07 | suspended | Rust 换池接管挂起，继续现役 Python 选股 |
| T-OPS-14 | suspended | 面板文件权限隔离按原决定挂起 |
| T-TEST-04 | suspended | 原边界测试项目挂起 |
| T-RES-04 / T-RES-05 / T-RES-06 / T-RES-07 | 远期投研 | [研究规范](../../research/README.md)维护，不是当前开发队列 |

</details>

<details>
<summary>展开原十三项准则：证据索引</summary>

## 原十三项准则：证据索引

保留 Q1–Q4 / E1–E5 / L1–L4 的原含义与阈值；本表不替代原准则，也不要求本批重做。
历史定义与逐项材料见 [整理前看板](../../../archive/docs/system-boundaries-20261027/TASK_BOARD.before.md)，
10-24 集中解释见 [阶段收尾](../../../archive/docs/PHASE_CLOSEOUT_CODEX_20261024.md)。

| 项 | 证据范围 |
|---|---|
| Q1 | 10-24 原连续标准已补证，耗时/缓存/私有元数据写入边界保留；本轮不重复计时 |
| Q2 | 各批定向测试与完整门禁，不是全 workspace 最新无跳过保证 |
| Q3 | 五条风控及订单生命周期等反例已验，不是所有组合的完整证明 |
| Q4 | 符号、合法 DEX namespace、源路径已有核查，不为形式统一合并市场 |
| E1 | 带时间窗的服务/日志观察，最近时点见 STATUS |
| E2 | 异常/降级离线证据保留，真实事件按观察项核实 |
| E3 | 告警处理证据保留，本批未验证发送/收件 |
| E4 | 已有发布来源、前后基线、回退留底；本批无发布或回滚演练 |
| E5 | 既有换池收据加后续节点观察，不从空仓推断有仓换池 |
| L1 | 各批 Rust/Python 对账，沿用原容差，不推及全部未来市场 |
| L2 | 参数对账和带时间的发布身份，仓内版本/运行版本分列 |
| L3 | 10-24 独立干净用户空间 release 行为对照已补证，非独立物理机或字节可复现 |
| L4 | 等真实样本，不以测试成交或历史 20 笔冒充现役 30 笔 |

</details>

<details>
<summary>展开历史与维护入口</summary>

## 历史与维护入口

- [整理前任务面板](../../../archive/docs/system-boundaries-20261027/TASK_BOARD.before.md)：原条目/过程文字保留，相对链接已校准。
- [全部原任务编号](../../../archive/docs/system-boundaries-20261027/task-history-index.json)：原 206 个编号与原文行号，未在首页展示不等于删除或完成。
- [整理前 STATUS](../../../archive/docs/system-boundaries-20261027/STATUS.before.md)：旧资金、池、版本均按原时点保存。
- [DECISIONS](../DECISIONS.md)：设计与发布原因；本页不再充当第二份发布流水。
- 本页只留当前状态和证据入口，过程长文进入归档；合入、发布、事件验收分别按事实更新。

</details>

