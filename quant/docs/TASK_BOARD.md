> **门禁镜像边界补足开工（codex；2026-10-26）**：user明确“开始吧”并允许一个只读Python审阅；agy同题964c7ad并行合入后，本分支改基于最新origin/main，保留其5项测试与conftest清理，只补镜像只读、sealed基线字节/软链/WAL、失败显式回退与调用环境边界。此前6f428c7单独门禁作为过程证据，组合结果重新验证，不重复合旧候选。不操作生产。

> **门禁内存镜像等价性与环境恢复返修完工（agy；2026-10-26）**：user明确“开修”；基于origin/main@6cf8458，集中返修G1角色与基线混用、G2漏WAL一致性、G3环境误删与paths隐式穿透；反向攻击测试5/5 PASS，全量门禁13/13 PASS；不改业务/策略/风控，不连接生产。

- [x] **T-FIX-20261026-GATE-SHM-EQUIVALENCE**（agy/codex）：`merged_main_964c7ad_boundary_verified_pending_merge`；agy初版已合964c7ad；codex边界补足83009fe经46定向、独立审阅、最终13/13/直接0/634通过5既有跳过，待合本分支。只改本地门禁，不部署；详见[终验](../../archive/docs/GATE_SHM_EQUIVALENCE_FIX_CODEX_20261026.md)。原初版说明：P1本地门禁输入返修完工：独立解析角色库软链、尊重显式BASELINE_DATA_DIR并保留原字节SHA256、SQLite backup捕获WAL未checkpoint记录、对称恢复环境变量、paths防腐撤销全局劫持；定向测试5/5 PASS，全量门禁13/13 PASS。

- [x] **T-OPS-20261026-GATE-SHM-ACCEL**（agy）：`merged_main_6cf8458_independent_review_requires_rework`；落地 Phase 1 门禁内存镜像加速：通过 WSL `/dev/shm` 内存镜像消除 9P/drvfs 跨盘高延迟 I/O 争用，自动映射只读数据库与 baseline 快照；全量门禁 13/13 PASS，总耗时从 147.25s 暴降至 67.93s（BLIND: 71s→12.8s，INTEGRATION: 37s→9.5s，TESTS: 135s→51.3s）；零测试降级、断言与用例 100% 留存。

- [x] **T-OPS-20261026-PYO3-TEST-DECOUPLE**（agy/codex）：`merged_main_8d55918_split_assertions_retained`；解耦 PyO3 回测长尾单测为 4 个独立模块（baseline / breadth_gate / hyperliquid_fee / source_isolation），消除单 worker 串行 113s 瓶颈；修复 `provenance.py` 中 SQLite WAL 文件瞬消的 TOCTOU 竞争；物理清理 7 个历史僵尸 worktree；全量门禁 13/13 PASS，全量单测用时从 149s 降至 115s，全量门禁总耗时从 196s 压至 147s。

- [x] **T-DEP-20261026-COLLECTOR-SHUTDOWN**（codex）：`merged_main_37f5504_deployed_verified`。来源6860c98，仅collector源aff6→5e07，备份留底/暂存已清；按具体授权完成旧timeout状态续行及新版本正常停启。最终PID2903448、0.173秒正常退出/757笔排空、两类文件持续增长；real2855416/dashboard2900248未重启，无读库/凭据/回滚。[收据](../../archive/docs/T_DEP_20261026_COLLECTOR_SHUTDOWN_CODEX.md)。

> **采集器单件发布开工（codex；2026-10-26）**：user明确“合入 部署”，main已快进6860c98；具体清单后明确“执行本批采集器部署及停启验收”。仅collector源文件、旧版本既有限时停止、限定timeout状态经PID0/空cgroup与双SHA守卫后前向切换，再验新版本正常停启。无手动kill/自动回滚，不改Rust/面板/配置，不读生产DB/凭据。

> **采集器停止修复开工（codex；2026-10-26）**：user明确“可以 修复”；基于origin/main@1b08ae8，仅采集器停止/flush/锁释放与发布等待预算及正式回归；先核线上版本并离线复现，不停止生产、不读库、不发布。

- [x] **T-OPS-20261026-COLLECTOR-SHUTDOWN**（codex，P2）：`merged_main_6860c98_deployed_collector_5e0768b2`。两业务文件停止/缓冲/本地SSH预算已修；20退出回归与独立审阅、完整13/13通过。12:16:07线上新版本正常停止0.173秒、Resultsuccess/status0、757笔接收/写出一致；最终PID2903448恢复20标的与两类持续采集。首次旧版本90秒超时原样留档，不当成正常停止；无手动kill/自动回滚/读生产DB。real与面板未重启；[修复记录](../../archive/docs/COLLECTOR_SHUTDOWN_FIX_CODEX_20261026.md)｜[实际发布](../../archive/docs/T_DEP_20261026_COLLECTOR_SHUTDOWN_CODEX.md)。

> **目录职责定点发布开工（codex；2026-10-26）**：user明确“合入 部署”；已快进c10077f。实际仅替换trading/__init__.py并停启dashboard/collector，使公共包初始化生效；不上传reference、不删除旧模块、不改Rust/ops/数据库/配置。momentum_selector现场与仓内仅CRLF/LF差异，保持原件。Go清单候选已在隔离环境构建和dry-run验证，主工作树由agy占用，不覆盖其本地bin。

- [x] **T-DEP-20261026-DIRECTORY-CLARITY**（codex）：`merged_main_1b08ae8_deployed_verified`；已发布init102dff08；10:04:36 UTC dashboard2900248/collector2900249启动，10:09:53稳定active/NRestarts0、采样文件增长、real2855416不变；临时目录清理。停服超时后先核旧源未替换，再按原授权前向续行；未回滚/未读库。Go05d9d340已在主仓回到干净main后原子安装，旧件留底。见[清单](../../archive/docs/T_DEP_20261026_DIRECTORY_CLARITY_CODEX.md)。

> **目录职责整理开工（codex；2026-10-26）**：user明确“Implement the proposed plan.”；基于origin/main@0b43c76，迁移四个冻结引擎模块及十二个归档兼容模块到quant/reference/trading，保留trading.*兼容接口、现役路径与生产边界；先反向测试，之后原样迁移、发布包导入验证与全量门禁。不自动合入、部署或搬库，不触动agy工作树。

- [x] **T-OPS-20261026-DIRECTORY-CLARITY**（codex）：`merged_main_c10077f`；十六模块原样迁移、5布局/闭包与99相关通过、52/52参数及Go清单race通过；补齐原清单缺失的momentum_selector依赖。固定94ab8b0最终13/13、直接退出0、578通过/5既有跳过；一个已授权只读审阅通过。两次完整失败为静态测试硬编码旧源路径，修寻址后原九条assert保留。已合main c10077f并完成init单件及双Python服务发布；Go05d9d340已在主仓回到干净main后原子安装，旧件留底。见[记录](../../archive/docs/DIRECTORY_CLARITY_CODEX_20261026.md)。

> **面板五项一致性发布开工（codex；2026-10-26）**：user明确“合入 部署”；候选已快进f70b9b4，仅准备app.py与共享panel.js、dashboard单服务；本批只读线上文件/服务/日志，无读库/凭据访问。来源干净、旧件与758f8f9一致，备份/原子替换/重启/只读后检及精确清理按本批授权执行，不含交易二进制或其他服务。

- [x] **T-DEP-20261026-DASHBOARD-DATA-CONSISTENCY**（codex）：`deployed_verified_pending_docs_merge`；f70b9b4已合main并发布Python app.py/共享JS两件。05:57:58 UTC master2895539/worker2895541，05:58:27独立后检SHA/401/旁路不变，05:58:25 real心跳785.76/0仓；05:59:06专属暂存清理。未读生产DB/凭据、未操作real/采集器、未回滚。见[发布记录](../../archive/docs/T_DEP_20261026_DASHBOARD_DATA_CONSISTENCY_CODEX.md)。

> **面板一致性五项修复开工（codex；2026-10-26）**：仅app.py与两端panel.js及测试；承接003c023文档，原分支不重复合。先反向测试，不改样式/模型/风控，不连接生产。

> **面板改动全面评估开工（codex；2026-10-26）**：user要求梳理昨晚以来的功能、接口、验证与发布。固定主干758f8f9，核对99e7e0b之后面板差分及独立部署记录。仅本地只读代码/私有夹具，不修改业务、不连接生产，不运行无差别全量门禁。

- [x] **T-AUD-20261026-DASHBOARD-CONSOLIDATION**（codex）：`assessment_complete_pending_docs_merge`；功能/服务/发布与源码逐项梳理；59定向通过，真实桌面/390手机及私有反例确认5项面板问题，未修复。承接cff5b107/dc2ae07部署记录，原分支不重复合。见[总评](../../archive/docs/DASHBOARD_CONSOLIDATION_CODEX_20261026.md)。分支codex/T-AUD-20261026-dashboard-consolidation。

- [x] **T-FIX-20261026-DASHBOARD-DATA-CONSISTENCY**（codex）：`merged_main_f70b9b4_deployed_dashboard_20261026`；五项及消费链边界已修：更多按钮误关Tab、陈旧价参与估值、基线失败填零、OPEN缓存未失效、坏时间信号遗漏。三个业务文件app.py与两端panel.js，不改Rust/策略/样式/生产。89定向通过、只读审阅通过、真实桌面及390手机交互通过。候选codex/T-FIX-20261026-dashboard-data-consistency-sync基于最新主干1fa9d63，保留其并行门禁与同步工具原样；组合源d3d73c6最终13/13、直接退出0、573通过/5既有跳过。首次组合两项旧exchange测试间歇失败未复现，原因未确认，原始失败及诊断保留。原2241f41候选由本sync分支替代。已合入并完成dashboard两件定点发布；记录见T-DEP-20261026-DASHBOARD-DATA-CONSISTENCY。见[修复记录](../../archive/docs/DASHBOARD_DATA_CONSISTENCY_FIX_CODEX_20261026.md)。

> **面板时间线定点发布开工（codex；2026-10-26）**：user明确“合入，并且部署”；已快进758f8f9。00:23:26 UTC只读基线核对现役app/CSS已与来源一致，仅替换HTML/JS并停启dashboard，real/collector不动；不读数据库或凭据，固定旧件备份与回滚守卫。

- [x] **T-DEP-20261026-DASHBOARD-TIMELINE**（codex）：`deployed_verified_pending_docs_merge`；两件资源与来源758f8f9一致，dashboard2889378/2889380、401，real/collector未重启；00:31:45 UTC暂存清理。见[收据](../../archive/docs/T_DEP_20261026_DASHBOARD_TIMELINE_CODEX.md)。独立分支codex/T-DEP-20261026-dashboard-timeline。

> **资金费列移除与两位显示发布完成（codex；2026-10-25 15:44:10 UTC）**：user明确合入部署；main7d8a6ad，仅HTML/JS两件，15:42:24 dashboard master2877280/worker2877282运行/401，新旧摘要校验通过，原透明度及app/CSS/unit/config不变。real2855416/collector1755712持续运行，15:43:51心跳正常。无读库/凭据/回滚，备份保留/临时CLEAN。见[收据](../../archive/docs/T_DEP_20261025_DASHBOARD_FEE_FORMAT_CODEX.md)。

> **两位手续费发布开工（codex；2026-10-25）**：user明确“合入 部署 发布”，已快进7d8a6ad。线上15:38:52旧HTML/JS与f458756一致；仅备份并替换两件、停启dashboard，原app/CSS/config/unit/依赖和交易服务不改。不读库或凭据，不自动回滚。

- [x] **T-DEP-20261025-DASHBOARD-FEE-FORMAT**（codex）：`deployed_verified_pending_docs_merge`；来源7d8a6ad，独立分支 codex/T-DEP-20261025-dashboard-fee-format。

> **面板复核尾项开工（codex；2026-10-26）**：user明确“开始吧”。补实际“显示更多”按钮、清理完整旧前缀、保持状态与拦截原因分开；核查96→105回测快照依据，不改策略/风控，不连接生产。基点010e8e1。

- [x] **T-FIX-20261026-DASHBOARD-REVIEW-TAIL**（codex）：`merged_main_758f8f9_deployed_dashboard_20261026`；真实按钮/原因/状态修复与固定快照边界已验，完整13/13、直接退出0；旧96快照未重验明确保留。见[说明与收据](../../archive/docs/DASHBOARD_REVIEW_TAIL_CODEX_20261026.md)。原分支codex/T-FIX-20261026-dashboard-review-tail已合，现役资源已发布。

> **信号执行时间线与移动端背景统一（agy；2026-10-26）**：user明确开始。解除后端每日单条去重，保留同一天状态演变；补齐订单待确认/下单失败/持仓管理/风控熔断映射，消除无入场信号与持仓管理冲突；移动端成交详情剔除黑底色块，统一为通透面板细线；单测与Go端静态对齐。独立分支 `agy/T-FIX-20261026-timeline-and-card-style` 基于 7d8a6ad。

- [x] **T-FIX-20261026-TIMELINE-AND-CARDS**（agy）：`merged_main_6cf81ee`。现有信号记录保留、状态映射与手机成交背景已合；后续codex复核补按钮/原因/状态尾项见T-FIX-20261026-DASHBOARD-REVIEW-TAIL，不冒称未落盘订单生命周期也已完整。

> **费用格式收口开工（codex；2026-10-25）**：user明确去掉资金费、只保留手续费并显示两位小数。仅改双端共享JS/模板：FUNDING列和手机资金费行移除，FEE/NET PNL/顶部手续费两位显示；顶部只取手续费合计，不混入资金费。原记录、后台金额精度、Rust和原透明度不改。

- [x] **T-FIX-20261025-DASHBOARD-FEE-FORMAT**（codex）：`merged_main_7d8a6ad`；六项定向/29相关、源审、完整13/13/直接0通过；已合入且现役页面包含两位费用展示。承接8d122d9旧部署记录，原分支不重复合。见[收据](../../archive/docs/DASHBOARD_FEE_FORMAT_CODEX_20261025.md)。分支 codex/T-FIX-20261025-dashboard-fee-format，基点f458756。


> **面板明细发布完成（codex；2026-10-25 15:13:39 UTC）**：user明确“部署”，仅四件源码/资源定点替换并停启dashboard；MainPID2875893/Worker2875895、四SHA一致/401，unit/config/Gunicorn版本不变。real2855416及collector1755712持续运行，15:13:23心跳785.76/0仓。未读生产DB/凭据，未回滚；旧备份保留、临时目录已清。执行文档待合。

> **面板明细定点发布开工（codex；2026-10-25）**：user明确“部署”，只准备四文件及dashboard单服务；只读线上旧SHA与e70匹配，Gunicorn26.2.0现役，real/collector持续运行。无读库/凭据访问，无业务或服务配置扩改。

- [x] **T-DEP-20261025-DASHBOARD-DETAILS**（codex）：`deployed_verified_pending_docs_merge`；来源f458756，执行收据见[清单](../../archive/docs/T_DEP_20261025_DASHBOARD_DETAILS_CODEX.md)。

> **交易明细与可读性开工（codex；2026-10-25）**：user明确“开始吧”。基点e70beec；补账本费用明细和全历史汇总、信号视图去评分/置信度和重复日志、移除证据Tab、保留现有壁纸与原透明度。账本pnl不再次扣费，资金费及交易所归属不伪装已结清；不改Rust/策略/风控，不操作生产。

- [x] **T-FIX-20261025-DASHBOARD-DETAILS**（codex）：`merged_main_f458756_deployed_dashboard_20261025`；业务源22ac5e5，最终13/13/直接0，六项定向及桌面/390手机验收通过；原透明度不变，已发布面板。见[收据](../../archive/docs/DASHBOARD_DETAILS_CODEX_20261025.md)。独立分支 codex/T-FIX-20261025-dashboard-details。

> **面板现役补齐收尾验证（agy 接替 codex；2026-10-25）**：user 明确由 agy 接手跑完收尾。补齐 deploy 清单 Go/Python 同源、修复 ast 动态提取下的 math 缺失、编译 release xnlh-ops 并跑通全量门禁（13/13 PASS）；现役面板真实性、可见证据和生产 WSGI 候选完成；不改交易/风控政策，不操作生产。独立分支 `agy/T-FIX-20261025-dashboard-completion` 基于 99e7e0b。

- [x] **T-FIX-20261025-DASHBOARD-COMPLETION**（agy/codex）：`source_merged_cloud_files_and_service_verified_20261026`。e70beec及后续补齐已合；13:41/13:46 UTC只读核对app/JS/CSS/HTML/Gunicorn配置与当前主干对应文件同SHA、dashboard active/PID2900248。本次不读生产DB，不宣称所有认证后财务API已重新验收。

> **本金候选real发布完成（codex；2026-10-25 05:17:19 UTC最终核验）**：用户最终明确执行，单件real旧5b25d037→新ad5ec661，05:09:37启动PID2855416/运行磁盘同SHA/NRestarts0。多份只读副本equity/capital785.76031、空仓、peak805.651642、连亏0/kill0/Gate ON、20笔成交不变；旧267条费用revision完整保留，后台自然追加268。05:15:06首轮NonFunding真实输出principal observations0/no financial coverage/risk_eligible=false/NAV inactive，batch与已存副本一致；不冒称非空本金或资金流风控验收。ops/其他服务未动，旧件留底/专属暂存CLEAN，未回滚；执行文档待合。[收据](../../archive/docs/T_DEP_20261025_PRINCIPAL_CANDIDATES_EXECUTION_CODEX.md)。

> **本金候选发布基线已核（codex；2026-10-25 05:01:36 UTC）**：user明确授权本批前后副本核查清理；双层SHA/完整性/本地只读不变性通过。05:01:27 equity/capital785.76031、完整__FLAT__、peak805.651642、连亏0/kill0/Gate ON；交易20、在途键0，151页非资金费raw空保持未知历史边界。运行磁盘旧real5b25d037、其他服务/ops未变；05:03:01本批专属副本目录已清理。新real ad5ec661及单件守卫/回滚清单固定，等待最终执行，未上传二进制/替换/停启。

> **本金候选发布开工/本地前检（codex；2026-10-25）**：user明确“合入 部署”，候选已快进4ec4fa3；仅准备单件real。干净已合源/业务4839c14同源，release ad5ec661及两层摘要固定，隔离启动0。线上只读04:55:34原real5b25d037/PID2852486/运行磁盘一致、三服务与心跳正常；本批尚未读库或写服务器。本批副本授权及完整基线后的执行待确认，不复用上一批授权。[发布前检](../../archive/docs/T_DEP_20261025_PRINCIPAL_CANDIDATES_PREFLIGHT_CODEX.md)。

- [x] **T-DEP-20261025-PRINCIPAL-CANDIDATES**（codex）：`deployed_verified_pending_docs_merge`。仅real，无NAV或实际本金消费；ops/其他服务不动。

> **本金候选只读评估终验（codex；2026-10-25）**：业务固定4839c14，仅models/db/account_collector三业务文件；实际worker经非空HTTP夹具入库后重读并显示本金候选/方向/资产标签及缺口，恒risk_eligible=false/NAV inactive；不求和、不消费本金，不用旧成功掩盖新失败。13新增/584全Rust、check/clippy/fmt通过；首轮DNS夹具失败保留，修本地夹具后最终13/13/直接0，Python507/5跳过明确保留。只读snapshot/WAL/重启/损坏/范围/重复/提现fee未知已覆盖。统一候选承接待合本金审计文档，待用户核心证据路径合入批准；无生产操作，EF-03/NAV未完成。[完整说明与收据](../../archive/docs/PRINCIPAL_CANDIDATES_FIX_CODEX_20261025.md)。

> **本金候选只读评估实施开工（codex；2026-10-25）**：user明确“继续吧”，按已报备models.rs/db.rs/account_collector.rs三业务文件实施；基点95f3985，承接本人的核查文档e49f6f7，旧分支不重复合。先真实worker反例；不改NAV/旧风控/下单，不新增HTTP，不连接生产。

- [x] **T-FIX-20261025-PRINCIPAL-CANDIDATES**（codex）：`merged_main_4ec4fa3_deployed_real_ad5ec661`。只做候选分类与证据缺口，不授予本金可消费资格。

> **本金流水/NAV核查收口（codex；2026-10-25）**：基线95f3985，前批部署记录已合。本地既有副本147页NonFunding均raw空/无本金事件，现役原始权益风控尚不中性化；账户范围/本金fee/稳定身份/流前估值仍缺证据，旧零权益FRESH-START与未来资本撤出政策须显式区分。已有真实解析/本地HTTP/私有SQLite/风控定向13项通过；初始0测试筛选未计覆盖。给出三文件只读候选评估范围待确认，不启用NAV/不改业务、不新连生产；EF-03总项保持未完成。[核查、阻断与验收](../../archive/docs/CASHFLOW_NAV_AUDIT_CODEX_20261025.md)。

> **本金流水/资金流中性风控核查开工（codex；北京时间2026-10-25）**：user明确“合入部署记录 → 本金流水与资金流中性风控核查，开始”；前批记录已快进95f3985。仅本地现役源码、既有副本与官方协议，核对本金分类/身份/时点、旧风控与净值迁移边界；不修改业务或启用NAV，不新连生产、不真实转账。

- [x] **T-AUD-20261025-CASHFLOW-NAV**（codex）：`scope_confirmed_candidates_implemented_nav_evidence_and_policy_open`。核查与范围材料完成；本金风险政策与NAV功能未实现，EF-03总项仍未完成，实施另需确认。

> **退出风险/费用只读差异发布完成（codex；2026-10-25 04:05:42 UTC核验）**：user明确执行单件real部署；旧065c31b3→新5b25d037，03:58:10启动PID2852486/双SHA一致/NRestarts0。多份只读副本权益资金785.76031、空仓、峰值805.651642、连亏0/kill0/Gate ON/20笔成交保持；ops与其他服务未动。04:00自然整点、持续心跳及04:03首轮采集正常，真实摘要保留risk comparison unavailable；无真实退出不冒称成交差异验收。旧备份留底、专属暂存已清，执行文档待合。[完整收据](../../archive/docs/T_DEP_20261025_PNL_COST_COMPARISON_EXECUTION_CODEX.md)。

> **只读差异发布基线已验（codex；2026-10-25 03:48:58 UTC）**：user明确授权本批前后副本核查清理。两级SHA吻合/完整性ok；03:48:52权益资金785.76031、同批__FLAT__、峰值805.651642、连亏0/kill0、Gate ON（实际asof10-24 06:00）；成交20/在途键0。real运行磁盘同065c31b3，原服务未重启；远端专属副本目录已清理。固化新real5b25d037、单件切换与守卫回滚，等待最终“执行本批 real 部署”；无本批二进制上传/替换。副本账面不替代交易所实时挂单证明。

> **退出风险/费用只读差异发布开工（codex；北京时间2026-10-25）**：user明确“部署”；基点origin/main@156e2fa。固化real 5b25d037及两层摘要，隔离启动直接0；线上只读20:29:25 UTC real active/PID2835204/运行磁盘同065c31b3，心跳正常。仅单件real，尚未本批生产读库/上传/停服；精确财务基线及最终执行待授权。见[发布前检](../../archive/docs/T_DEP_20261025_PNL_COST_COMPARISON_PREFLIGHT_CODEX.md)。

- [x] **T-DEP-20261025-PNL-COST-COMPARISON**（codex）：`merged_main_95f3985_deployed_verified`。只发布real，不动ops/服务配置/策略；真实退出差异仍待自然事件。

> **退出风险/费用只读差异终验（codex；北京时间任务日2026-10-25）**：固定6d0b06a，仅db.rs/cost_attribution.rs；既有后台实际显示原决定与版本化手续费后的损益、差异和未知边界。14定向、571全Rust通过；最终13/13/直接0，Python507/5跳过边界留档。多空/部分/返佣、WAL/重启、撤回/重复损坏与旧缺审计覆盖；旧连亏/阈值/历史决定不改。承接前序待合文档，候选待用户合入，无本批生产动作。见[收据](../../archive/docs/PNL_COST_COMPARISON_FIX_CODEX_20261025.md)。

- [x] **T-FIX-20261025-PNL-COST-COMPARISON**（codex）：`merged_main_156e2fa_deployed_real_5b25d037`。仅db.rs/cost_attribution.rs，现有摘要只读对比原决定与核实手续费后的损益；真实资金费/最终性/风险消费仍不启用。见[实现与收据](../../archive/docs/PNL_COST_COMPARISON_FIX_CODEX_20261025.md)。

> **退出风险/费用只读差异实施开工（codex；北京时间2026-10-25）**：user明确“就按这个范围修”；基点699001f，承接待合文档a2a388a。仅db.rs/cost_attribution.rs及文件内正式测试，先真实入口反例；保持计数/阈值/旧决定/资金费未分配，接既有后台摘要，无生产动作。

> **净盈亏/连亏政策规格准备（codex；北京时间任务日2026-10-25）**：user明确“继续”；静态核对普通/部分退出、外部成交有限尾重放及成本修订/可信读取。建议本阶段保留现行计数与即时风险净额，迟到费用先做只读差异，不改历史/连亏/kill；真实净PnL仍未放行。下一候选限db.rs/cost_attribution.rs接现有后台摘要，政策与实施范围待用户明确确认；本轮只文档，无生产动作。见[具体规格和反向验收](../../archive/docs/PNL_LOSS_POLICY_SPEC_CODEX_20261025.md)。

- [x] **T-DESIGN-20261025-PNL-LOSS-POLICY**（codex）：`phase_scope_confirmed_two_file_comparison_implemented`。user明确按两文件范围修，已实施只读摘要消费者；不切换真实净PnL/连亏规则，资金费与NAV仍另项。

> **资金费身份/归属核查收口（codex；任务日2026-10-25）**：基点699001f；本地既有post副本98个Funding响应均raw空，不能验非空身份。官方REST/SDK未在本轮证明子事件唯一性、更正终止及同毫秒归属；节点带区块上下文是补证路线，未搭平台。原19项证据源码/日志校核复用，不重跑全量门禁。当前任务保持未完成/待外部契约及非空样本；不改业务、不连生产、不请求真实账户。见[闭环条件与验收规范](../../archive/docs/FUNDING_IDENTITY_CLOSURE_CODEX_20261025.md)。

- [ ] **T-AUD-20261025-FUNDING-IDENTITY**（codex）：`evidence_packet_complete_attribution_waiting_contract_and_nonempty_sample`。身份/支付次序/唯一持仓归属/修订三组补证与验收已列清；功能不打勾，缺证据保留Unallocated，首笔真实平仓审计另待观察。

> **资金费身份与归属闭环核查开工（codex；2026-10-25 北京时间）**：user明确“开始吧”；基点origin/main@699001f。仅本地既有证据、真实解析与官方契约核查；不请求真实账户、不连接生产、不改净PnL/连亏/资金流政策。先校准前批已合/已部署状态，资金费可靠身份/支付时点归属/最终性不足仍保留未知。

> **风险决定依据审计生产部署完成（agy；2026-10-24 15:35 UTC）**：按用户明确授权执行单件 real 部署（d50485aa -> 065c31b3），新 PID 2835204，运行磁盘双 SHA 065c31b35b5b3da773379c6df943caa048f345d7ec7a5a3bbec166f06b1a4558 完全一致。三份只读副本核验权益 785.76031、空仓、连亏 0、Gate ON、成交 20 笔零漂移；WS/REST/心跳正常，三源采集轮转启动；旧件备份留底，远端临时目录清理，未执行回滚。见[部署执行收据](../../archive/docs/T_DEP_20261024_RISK_AUDIT_EXECUTION_AGY.md)。

- [x] **T-DEP-20261024-RISK-AUDIT**（agy）：`merged_main_699001f_deployed_real_065c31b3`。来源 b5afa4e，单文件 real 替换完成；三份副本核验通过，守卫回滚留底，未回滚；执行记录已合699001f，首笔自然平仓审计待观察。

> **风险决定依据审计发布前检（agy；2026-10-24 15:20 UTC）**：基于已合主干b5afa4e与业务源fd8d67e（零业务代码差分）构建干净release real（SHA256 065c31b35b5b3da773379c6df943caa048f345d7ec7a5a3bbec166f06b1a4558，7,558,424字节，gzip 3,570,096字节/f1f29497296ea3ec272a2c5a97391d135321642c4bf313ed398525b2350a3201）。复用全量13/13与557 Rust用例通过证据。Go Doctor工具经本地单测与构建验证，不扩大云端发布范围。只读核查生产real active/PID2827129/运行磁盘同d50485aa、心跳正常、采集三源轮转。单件real发布物与回滚脚本已准备；尚未取得数据库只读副本与部署执行授权，见[发布前检](../../archive/docs/T_DEP_20261024_RISK_AUDIT_PREFLIGHT_AGY.md)。

> **风险决定依据审计终验（codex；2026-10-24 UTC）**：固定fd8d67e，三Rust业务文件+10项回归，全Rust工作区557通过/0忽略，最终13/13/直接0，Python507通过/5跳过保留。分步观测不冒称原子事实，既有PnL/费用/计数单位及阈值不变；统一候选承接Doctor及资金费材料，待核心路径合入确认，无生产操作。

- [x] **T-FIX-20261024-RISK-DECISION-AUDIT**（codex）：`merged_main_b5afa4e_deployed_real_065c31b3`。三业务文件及正式测试，分步写入如实观测/外部原事务绑定，PnL/费用/连亏政策不改；见[审计说明](../../archive/docs/RISK_DECISION_AUDIT_CODEX_20261024.md)。已合并发布，真实平仓触发待观察。

> **风险决定依据审计开工（codex；2026-10-24 UTC）**：user明确“开始吧”；最新远程基点2ee12b5，承接本人Doctor与证据方案f448b01，不重复合旧候选。限定engine.rs/breaker.rs/db.rs及正式测试，先反向用例；不改现有PnL公式/阈值/连亏计数单位、Gate或资金流政策。普通分步落盘按真实结果审计，外部路径随既有事务提交；失败显式告警、旧记录不补造依据。无生产连接或发布。

> **任务2/3/4证据与政策草案（codex；2026-10-24 UTC）**：核对官方支付时点/接口契约及实际三层状态，定向9+1+1+8通过/0忽略/数字0；首轮私有lo未启动导致HTTP夹具失败101保留。资金费身份/最终性与本金分类尚缺外部证明，原三项不勾完成；连亏还需确认部分退出计数粒度。给出迟到成本处理、风险决定依据审计、NAV时点/迁移/全额出金的具体选项，均未批准切换。统一候选承接已验Doctor@9b63885，旧分支不重复合；本轮新增仅文档/收据，不改业务或连生产。[核查与阻塞清单](../../archive/docs/FUNDING_RISK_EVIDENCE_CODEX_20261024.md)｜[政策及最小后继范围](../../archive/docs/FUNDING_RISK_POLICY_OPTIONS_CODEX_20261024.md)。

- [x] **T-DESIGN-20261024-FUNDING-RISK-EVIDENCE**（codex）：`evidence_reviewed_policy_options_ready_no_runtime_switch`。只是本轮证据/方案完成；Funding分配、净PnL连亏政策与资金流风险切换仍未完成。建议下一批先报engine.rs/breaker.rs/db.rs的风险决定依据审计闭包，须确认核心实施范围，不直接切换旧公式/阈值。

> **资金费与后续风险口径证据开工（codex；2026-10-24 UTC）**：user明确“开始吧”，先核查任务2身份/覆盖/持仓时点，并给出任务3/4政策选项。基点origin/main@2ee12b5，统一候选承接本人已验Doctor@9b63885（不重复合旧分支）；本轮不改业务源码、不连生产或查询真实账户。只复核已有定向真实模块与私有SQLite测试，保持资金费未分配、旧连亏/权益口径；方案批准不等于实施/发布。

> **Go Doctor目标配置修复终验（codex；2026-10-24 UTC）**：固定204cdf5，显式cfg/端口优先级、非法目标不回退、同ctx贯通SSH探测/查询、严格成功回执与取消原因已修；禁网真实入口成功/预取消/两阶段超时、假SSH边界及竞态通过，最终全量13/13/直接0。候选待合main，无生产连接或发布；手续费/资金费及风险政策不随此完成。[证据与限制](../../archive/docs/GO_DOCTOR_TARGET_FIX_CODEX_20261024.md)。

> **Go Doctor目标配置修复开工（codex；2026-10-24 UTC）**：user明确“开始吧”；基于最新origin/main@2ee12b5隔离分支，限定doctor.go/deploy.go及对应测试。先禁网真实入口反例，再目标/端口/密钥优先级与取消/超时传播；不连接生产、不操作数据库或服务。前批Q1/L3收尾已合2ee12b5，下面“未合”文字为当时快照。

> **Q1/L3阶段收口（codex；2026-10-24 UTC）**：原Q1 20全量/20快速标准与L3独立用户空间release行为对照已完成；源码98a1a8e最终全量13/13/直接0。全量包装器额外只读断言失败/私有配置生成时刻变化与5跳过明确留档，未改原收据。新发现doctor cfg SSH目标/端口未生效，测试已禁网，运行端单独待修；不承诺无任何遗留。见[工程收据](../../archive/docs/Q1_L3_CLOSEOUT_CODEX_20261024.md)与[阶段总收尾](../../archive/docs/PHASE_CLOSEOUT_CODEX_20261024.md)。未合main、未部署。

- [x] **T-FIX-20261024-GO-DOCTOR-TARGET**（codex）：`merged_main_b5afa4e_local_build_verified`。固定204cdf5；doctor.go/deploy.go遵循显式目标/端口/密钥，贯通ctx并拒绝非法目标与模糊回执；真实入口及假SSH、竞态、最终13/13/直接0通过。已合b5afa4e；agy本地构建验证见发布前检，云端ops不属本批发布范围。见[收据](../../archive/docs/GO_DOCTOR_TARGET_FIX_CODEX_20261024.md)。

> **Q1诊断测试隔离缺陷（codex；2026-10-24 UTC）**：首轮35.945s（GO27.56s）未达≤25s，原20轮保留；定位TestRunDoctor_LocalOnly仍调用默认真实REST/SSH，旧测试是否连通生产未知，不冒称无连接。现仅测试改为独立禁网namespace/空HOME/SSH桩/合成地址；真实入口0.05s通过，整包1.978s。RunDoctor忽略cfg SSH目标的运行时问题另记待核实，不趁验证改生产行为。

> **Q1/L3验证开工（codex；2026-10-24 UTC）**：user明确要求完成两项后做阶段收尾；固定远程基线88f069c，保留原Q1连续20全量13/13与快速≤25s、L3独立干净环境release重建行为标准。仅本地受控数据/环境验证，不开展生产操作；后续资金费/风险政策、观察/历史/冻结不自动完成。

> **成本可信性接口生产验收（codex；2026-10-24T09:26:43.627502+00:00）**：user明确执行，仅real新d50485aa/PID2827129/2026-10-24 09:18:06 UTC启动，双通道SHA及自然新摘要绑定head版本/输入摘要通过，历史审计和schema保持。资金785.76031/空仓、全shadow/池/成交不变；末次2026-10-24 09:25:15 UTC active/NRestarts0，其他服务/ops不变。temp/stage清理、旧件守卫回滚留底，未回滚；空账户接口验收不当成非空成交或资金费/风险政策完成。[收据](../../archive/docs/T_DEP_20261024_COST_TRUST_CODEX.md)。

- [x] **T-DEP-20261024-COST-TRUST**（codex）：`merged_main_88f069c_deployed_real_d50485aa`。

> **成本可信性接口生产执行开工（codex；2026-10-24 UTC）**：user在完整报备后明确“执行本批 real 部署”；仅real旧8e07f7e9→d50485aa，固定源21b7a7d；本批副本授权已取得。先刷新旧PID/双SHA/财务副本，异常中止、不自行回滚。

> **成本可信性接口发布前检（codex；2026-10-24 UTC）**：user批准合入部署及本批副本，main21b7a7d；09:09副本资金785.76031/账面0仓/风险Gate ON未漂移，旧real8e07f7e9/PID2822659。新reald50485aa来源一致/两层SHA/禁网冒烟通过，固定清单与回滚锚点齐；实际上传/切换待报备后执行。无本批停启/替换。[前检](../../archive/docs/T_DEP_20261024_COST_TRUST_CODEX.md)。

> **成本可信性接口发布准备（codex；2026-10-24 UTC）**：user明确“合入 部署”，main已快进21b7a7d；本批前后副本/下载/核查/清理已获明确回复。新real d50485aa，准备干净源/禁网冒烟及最新前基线；尚未上传/停启/替换，报备后待执行确认。

> **成本可信性接口终验（codex；2026-10-24 UTC）**：两业务文件/固定02168c9；只读版本绑定与审计匹配、缺损/歧义/超限拒绝、WAL快照和原文件不变及旧零费/返佣兼容通过，原后台摘要实际消费。354 Rust通过/0跳过、最终13/13/数字0；历史授权副本真实模块只读验证通过。资金费/结算未证明，风险仍不可消费；无生产连接，候选待合。[实现与收据](../../archive/docs/COST_TRUST_FIX_CODEX_20261024.md)。

> **成本可信性接口实施开工（codex；2026-10-24 UTC）**：user明确“开始”，按已报备cost_attribution.rs/db.rs两业务文件推进。先反向用例，再强类型只读投影/真实摘要消费；不新增表或HTTP、不改旧盈亏/风控/策略；无生产连接。

- [x] **T-FIX-20261024-COST-TRUST**（codex）：`merged_main_21b7a7d_deployed_real_d50485aa`。自然后台实际消费AsRecorded只读投影，版本与审计一致；资金费/最终性/风险消费不放行。

> **资金费/成本可信性核查结论（codex；2026-10-24 UTC）**：真实models禁网探针确认非空资金费身份仍未知、重复原样保留/缺失不变零；同源正式日志复用证实迟到手续费revision/撤回/重启已覆盖，不重复修。下一批建议cost_attribution.rs与db.rs两文件只读可信性投影，资金费归属/最终性证据与净PnL/资金流风险政策不自动放行；本轮未改业务或连生产。[范围和证据](../../archive/docs/FUNDING_FINALITY_SCOPE_CODEX_20261024.md)。

> **资金费与成本最终性核查开工（codex；2026-10-24 UTC）**：user批准合入发布记录并开启下一项，main已快进b361abe。现按本地真实解析/侧账/覆盖与官方接口核查稳定身份、归属和迟到结算边界；只读设计，不切换旧PnL/连亏/回撤/本金政策，不连接生产。

- [x] **T-DESIGN-20261024-FUNDING-FINALITY**（codex）：`cost_trust_implemented_funding_finality_evidence_still_open`。

> **旧归档兼容补发布验收（codex；2026-10-24T06:55:03.381583+00:00）**：user明确执行，新real8e07f7e9/PID2822659/2026-10-24 06:47:25 UTC启动；双SHA/自然后台费用head及revision落库/无旧SQL错误、原schema与财务风控全表不变。末次2026-10-24 06:54:23 UTC active/NRestarts0，其他服务/ops不变，temp/stage清理、旧安全版与守卫回滚留底；未回滚。仅空账户Unallocated验收，非空成交/资金费/净PnL消费政策仍后续；发布记录分支待合。

> **旧归档补发布执行开工（codex；2026-10-24 UTC）**：user明确“执行本批 real 部署”；按固定源4cfc2ba/real8e07f7e9，仅real替换停启，旧a172ce8f备份/守卫回滚留底；副本授权已取得。先即时身份和副本复核，再分段执行，异常不自行回滚。

> **旧归档补发布前基线已核（codex；2026-10-24 UTC）**：本批副本已获文字授权；06:37资金785.76031/空仓/风控与Gate ON未漂移，旧real a172ce8f/PID2815171；双层SHA/integrity与远端清理通过。新real8e07f7e9/源4cfc2ba/固定回滚清单齐备，等待最终执行；未上传/停启/替换。[本批证据](../../archive/docs/T_DEP_20261024_COST_LEGACY_CODEX.md)。

> **旧归档兼容补发布准备（codex；2026-10-24 UTC）**：用户明确批准合入与发布，main已快进4cfc2ba；本批real新8e07f7e9，当前线上a172ce8f仍有费用查询缺列错误。干净源、双层产物SHA、禁网启动验证通过；06:33服务日志复核正常但费用仍阻塞，生产读库单独授权待回复，尚未上传/停启/替换。

> **旧归档兼容修复终验（codex；2026-10-24 UTC）**：仅db.rs业务06c8080；旧DDL三项反例28通过/3失败，修后费用32、整包Rust346通过/0跳过；生产副本私有拷贝真实Rust侧账可落明确未知，原源/业务表/旧schema不变。最终13/13、直接0、191.149s；不迁表/造时间/改风控。待明确合入和新部署，当前线上a172ce8f费用仍受旧结构阻塞。[修复与证据](../../archive/docs/COST_LEGACY_ARCHIVE_FIX_CODEX_20261024.md)。

> **旧归档兼容修复开工（codex；2026-10-24 UTC）**：按既定db.rs单业务文件范围继续；先真实旧DDL反例，再只读兼容。缺原事件时间保持未知，保留旧head失证据撤回/claims与重启幂等；不修改生产、schema或旧盈亏政策。

> **手续费侧账生产执行结果（codex；2026-10-24 03:10:49 UTC）**：user明确执行，real a172ce8f/PID2815171/02:58:01 UTC启动；截至03:08 active/NRestarts0，其他服务/ops不变，资金785.76031/空仓及全shadow、池、成交一致，暂存/stage已清。核心运行通过，但首个自然后台周期证实旧archive无timestamp致费用SQL失败，三张cost表空；费用侧账验收未通过，另立P1，不标总项完成。未回滚。[执行证据与后继范围](../../archive/docs/T_DEP_20261024_COST_ATTRIBUTION_CODEX.md)。

- [x] **T-FIX-20261024-COST-LEGACY-ARCHIVE**（codex）：`merged_main_4cfc2ba_deployed_real_8e07f7e9`。旧归档缺列阻塞已修并上线；自然空账户head/revision落库，原schema/财务/风控不变；真实非空费用归因仍待事件观察。

> **手续费侧账生产执行开工（codex；2026-10-24 UTC）**：user明确“执行本批 real 部署”；仅real按已报备固定清单替换停启，前后backup授权沿用本批。执行前即时基线刷新与旧SHA守卫，异常停止报告，不自行回滚。

> **手续费侧账发布前检（codex；2026-10-24 02:44:51 UTC）**：来源b8e366e/new real a172ce8f；固定来源无差分、13/13复用、禁网冒烟0。授权只读副本已核785.76031/账面空仓/peak805.651642/kill0/连亏0/Gate ON，旧运行6a128e35/PID2706248未漂移；前检暂存已清。固定real单件切换、原件/守卫回滚留底与后验清单待user明确执行，尚未上传/停启/替换。[清单与基线](../../archive/docs/T_DEP_20261024_COST_ATTRIBUTION_CODEX.md)。

- [x] **T-DEP-20261024-COST-ATTRIBUTION**（codex）：`deployed_real_8e07f7e9_empty_sidecar_verified`。后继补发布解除旧archive缺列阻塞，空账户侧账自然落库；资金费/旧PnL与风险消费保持后续。

> **手续费侧账已合入（codex；2026-10-24 02:08:37 UTC）**：user明确“合入”；已报备候选b8e366e纯快进进入origin/main，本地main同步。五业务文件与71cd09d最终受测源码逐文件一致，13/13/直接0收据及日志摘要已复核，未因合入重复门禁。手续费侧账代码已合但未部署，资金费/旧盈亏与风险消费仍是后续；无生产连接。本条状态回写独立分支，随下批报批。

> **手续费侧账终验（codex；2026-10-24 UTC）**：五业务文件/最终源码71cd09d；无cloid订单归属、迟到身份、部分消费与同毫秒矛盾边界已固化。Rust342通过/0跳过，最终全量13/13、直接0、156.8s，Python504通过/5跳过。只归因可证手续费，不改原盈亏/风控，资金费及未知归属未分配；待用户批准核心合入，无生产连接或部署。[证据与限制](../../archive/docs/COST_ATTRIBUTION_FIX_CODEX_20261023.md)。

> **手续费侧账五文件终检（codex；2026-10-24 UTC）**：af5fd31已补订单归属，真实无cloid与五恢复路径/多空退出通过，整包Rust342通过/0跳过及构建/静态/契约通过。进入干净候选最终全量；不包含资金费、旧盈亏/风险政策切换，无生产操作。

> **订单归属扩项已批准（codex；2026-10-24 UTC）**：user明确允许追加engine.rs归属落盘。现于既有成交事务/事件保存scope/oid/trade_id/cloid，不新增HTTP；已完成无cloid及真实开仓/查询恢复/多空平仓定向验证，继续检查迟到身份与最终门禁。未合入、未连接生产。

> **真实成本归因草稿/范围缺口（codex；2026-10-23 16:46:30 UTC）**：四业务文件实现及337项Rust整包、check/clippy/fmt/契约/构建通过；无cloid真实形态正式反例已固化。官方未保证fill带cloid，当前缺oid→本地持仓归属持久化，四文件方案因此不能算实际归因全覆盖。已请求追加engine及main只读scope绑定，尚未动该扩项；最终全量未跑、不请求合main/部署。见[草稿、证据与待批范围](../../archive/docs/COST_ATTRIBUTION_FIX_CODEX_20261023.md)。

- [x] **T-FIX-20261023-COST-ATTRIBUTION**（codex）：`deployed_real_8e07f7e9_empty_sidecar_verified`；用户已明确批准追加engine.rs与main账户scope；五业务文件，真实手续费侧账；资金费/旧PnL消费/资金流风险政策不在本批。

> **真实成本归因实现待终验（codex）**：user“继续”批准四文件范围；已实现有界后台手续费侧账/部分退出守恒/版本修订/原子恢复，旧trade/风控/信号不变。价格数量使用领域类型、UTC边界收紧；测试与静态审查后已冻结业务候选，正式最终门禁待执行。未连接生产、未合main或部署。

> **真实成本归因范围核查（codex；2026-10-23 15:20:47 UTC）**：user“下一步工作继续吧”；开仓已有trade_id原子落盘，不重做。下一批建议main注册/new cost_attribution/db/account_collector四业务文件，在既有后台建独立侧账：只归唯一可证手续费，部分平仓消费守恒/修订幂等，资金费身份未知继续未分配，不改旧trades/连亏/权益/模型。当前只完成静态闭包与计划，尚未实施。[最小范围与真实入口验收](../../archive/docs/COST_ATTRIBUTION_PLAN_CODEX_20261023.md)。

- [x] **T-DESIGN-20261023-COST-ATTRIBUTION**（codex）：`implemented_approved_five_file_fee_only_scope`。不将未分配资金费或净PnL消费政策计为完成。

> **采集三源日志补记（codex；2026-10-23 15:18:12 UTC）**：real active/PID2706248/NRestarts0；成交流水/资金费/非资金费三源日志均已有query traversal报告，心跳785.76/0仓，自然巡检15:15 OK。只读服务/日志，无新副本；第二/三源数据库逐行核验仍未做，不扩大为财务完整。

> **账户采集生产发布验收（codex；2026-10-23 15:09:02 UTC）**：user明确执行，sourceb9a2ba8/real6a128e35/PID2706248；运行磁盘同SHA、NRestarts0，其他服务不变。六份副本资金785.76031/账面0仓/风控Gate及全部shadow/池/成交无漂移；15:05自然巡检OK。首个userFillsByTime空窗QueryComplete落库，三源观察中另两源尚待自然调度，不冒称三源全验。暂存/stage清理、旧件守卫回滚保留，未回滚；实现及本次发布均已上线，费用政策未启用。发布记录分支待用户批准合入。

> **账户采集切换已执行（codex；2026-10-23 15:01:39 UTC）**：user明确“执行本批 real 部署”；新PID2706248/运行磁盘6a128e35一致，其他服务及ops不变；资金785.76031/空仓/风控Gate未漂移。五表创建，真实首轮任务尚待观察，未标采集验收完成。

> **账户采集发布前检（codex；2026-10-23 14:57:28 UTC）**：已授权本批副本核查清理；14:53资金785.76031/账面0仓/peak805.651642/kill0/连亏0/Gate ON，real395f09b0/PID2699039未漂移。新6a128e35/来源b9a2ba8同源与禁网冒烟通过；最终切换待执行，未上传/停启。[前检](../../archive/docs/T_DEP_20261023_ACCOUNT_COLLECTOR_CODEX.md)。

- [x] **T-DEP-20261023-ACCOUNT-COLLECTOR**（codex）：`deployed_verified_first_source_only`，首路成交流水空窗采集落库通过；Funding/NonFunding尚待自然轮转，非空流水与费用归账不在本批验收。

> **自动采集接线已合入（codex；2026-10-23 14:42:36 UTC）**：用户明确“合入”，已报备候选b9a2ba8纯快进进入origin/main，本地main同步。四业务文件与最终受测a515078逐文件SHA一致，原全量13/13/直接0收据已复核；未因合入重跑门禁。本次未连接或修改生产，运行期采集尚未上线，成本分配/本金风控政策保持后续；主仓原有两项删除保留。本条纯文档回写独立分支，随下批报批，不直接追加main。

> **自动采集接线终验（codex；2026-10-23 14:25:25 UTC）**：四业务文件完成，只读worker/逐HTTP共享冷却及预算、原始批次与双进度原子恢复；业务a515078禁网Rust315通过，正式全量13/13、直接0、188.871秒。后台1MiB/页，不抬高手动限制。费用分配/资金流风险政策未启用，EF-03/04未完成；无生产连接、未合main或部署。见[实现与边界](../../archive/docs/ACCOUNT_COLLECTOR_FIX_CODEX_20261023.md)。

> **自动采集接线实施开工（codex；2026-10-23）**：用户“继续”后按四文件范围实施。正式反向测试先行；不改盈亏/资金流政策，不连接生产。


> **账户证据自动采集接线核查（codex；2026-10-23 10:26:52 UTC）**：用户“开始”；真实main/Broker/client/db闭包核对完成。待实施四业务文件main/new account_collector/client/db：独立只读worker与连接、逐HTTP共享冷却/预算、观察调度和证据游标分离、缺口/迟到/重启原子恢复。不改engine/策略/盈亏或本金风控；本轮仅文档，无生产连接或测试执行。承接上一发布收据，旧分支不重复合。

- [x] **T-FIX-20261023-ACCOUNT-COLLECTOR**（codex）：`deployed_real_6a128e35_first_source_verified`。仅运行采集接线，不含真实成本分配/资金流净值政策。四文件责任、调度候选数值、两类进度与真实入口反向验收见[接线工单](../../archive/docs/ACCOUNT_COLLECTOR_RUNTIME_PLAN_CODEX_20261023.md)。

> **账户证据基础生产发布完成（codex；2026-10-23 10:08:43 UTC登记）**：用户报备后明确执行；source0c52aa9，仅real395f09b0/PID2699039，10:01:05 UTC启动；10:05:55仍active/NRestarts0/运行磁盘同SHA，10:05自然巡检OK。五份副本资金785.76031/账面0仓/全shadow、池、成交一致，235条清理均过30天，新证据表仍未创建；ops/其他服务不变，临时目录与stage清理，旧安全版及守卫回滚留底，未实际回滚。见[实施与验收](../../archive/docs/T_DEP_20261023_ACCOUNT_EVIDENCE_CODEX.md)。

> **账户证据基础已合/发布前检（codex；2026-10-23 09:56:03 UTC）**：用户“合 并且部署”，main=origin/main=0c52aa9；独立批准本批前后只读副本与清理。09:52前基线785.76031/账面0仓/peak805.651642/连亏0/kill0/Gate ON/未决0，原real939351e7未漂移；新395f09b0身份及禁网冒烟通过。实际替换前最终报备待执行确认，未上传/停服/替换/重启。见[清单](../../archive/docs/T_DEP_20261023_ACCOUNT_EVIDENCE_CODEX.md)。

- [x] **T-DEP-20261023-ACCOUNT-EVIDENCE**（codex）：`deployed_real_395f09b0_verified_receipt_pending_merge`。real新PID2699039/NRestarts0，运行磁盘双SHA、五份副本、启动与自然巡检核验通过，临时目录清理；ops/其他服务不变，旧安全备份及守卫回滚已安装，未执行回滚。新接口未接运行，不改风险与盈亏。

> **账户证据基础终验（codex；2026-10-23 09:42:27 UTC）**：四业务文件已实现并完成本地自审/全量；核心合入待用户明确批准。当前仍只提供证据接口和原子入库，真实成本分配与资金流风险政策尚未启用。承接此前自有文档，旧候选不重复合。

- [x] **T-FIX-20261023-ACCOUNT-EVIDENCE**（codex）：`merged_main_0c52aa9_deployed_real_395f09b0`。业务dcdf5fd，仅models/client/broker/db：只读三类流水/费用证据、缺失不变零、原始响应/覆盖分级，SQLite事务/CAS/重启及迟到冲突再核查。Rust301项回归通过（客户端45+类型3+引擎253，含16项新增test）；生产clippy/workspace check/契约通过；固定候选最终13/13、直捕0、155.285s，504 Python通过/5跳过。初轮数据过期12/13原样保留，仅公开刷新私有行情副本后复核；原源库不变。不接运行循环、不改盈亏/本金风控，EF-03/04总项未完成，已按本批部署real395f09b0；首次真实成本/资金流事件未验收。见[实现及完整证据](../../archive/docs/ACCOUNT_EVIDENCE_FIX_CODEX_20261023.md)。

> **账户证据基础开工（codex；2026-10-23）**：用户对四文件方案回复“可以！”，开始models/client/broker/db只读流水、真实费用证据与原子入库；不接运行循环、不改熔断/资金预算/盈亏。正式测试置现有模块，不连接生产、不合main、不部署；上一设计及发布文档由本候选统一承接。

> **EF-03/04设计收口（codex；2026-10-23 08:32:17 UTC）**：用户“下一个”，仅本地源码/官方协议核对及方案；首批建议models/client/broker/db四文件证据基础，真实成本与资金流风控分阶段接入，核心实施/政策尚待确认。无业务修改或生产连接；承接上一发布收据候选，旧文档分支不重复合。

> **EF-02与快照修复已部署（codex；2026-10-23）**：用户“执行部署”；来源eaf3031（已合abbc64b），仅real原子替换并停启，新939351e7/PID2694862/07:59:06 UTC启动；08:03:02仍active/NRestarts0/运行磁盘同SHA，08:00自然巡检OK。五份下载副本证据，执行期前后资金785.76031/账面0仓/全部shadow、池、成交全表一致；923条删除均过30天、其余快照不变。ops/其他服务未变，新TLS安全回滚入口留底；临时目录/stage清理，未回滚或手动下单。见[实施与验收](../../archive/docs/T_DEP_20261023_EF02_PREFLIGHT_CODEX.md)。

> **EF-02发布执行开工（codex；2026-10-23）**：用户明确“执行部署”；执行已报备九步清单，仅real替换/停启，留存当前TLS安全版及守卫回滚入口。前后.backup/下载/核查/清理沿用本批授权；不改ops/unit/配置/Gate，不自动回滚。

> **EF-02生产前检完成（codex；2026-10-23 07:32:03 UTC取证）**：用户“允许 全部允许”授权本批前后只读.backup/下载核查/目录清理；17MB前副本双层摘要匹配/integrity ok，785.76031/账面0仓/peak805.651642/连亏0/kill0/Gate ON/未决键0；原运行/磁盘85c39680一致、三服务active。新real939351e7与gzip身份/干净源eaf3031/禁网单轮冒烟已核，回滚锚点保留TLS安全版。未上传产物/stage/停服/替换/重启，基线报备后具体部署待批准；见[发布清单](../../archive/docs/T_DEP_20261023_EF02_PREFLIGHT_CODEX.md)。

- [x] **T-DEP-20261023-EF02-SNAPSHOT**（codex）：deployed_real_939351e7_verified。已按用户“执行部署”仅发布real，新PID2694862/NRestarts0，双SHA、前后只读副本、启动/08:00自然周期及巡检通过；新守卫回滚入口已留底，未执行回滚；本分支执行收据待后续批准合入。

> **本地安全扩展已生效（codex；2026-10-23T06:42:57.502047+00:00）**：主干abbc64b已合，旧quant_rs及distribution元数据完整备份；精确wheel已安装到日常venv，新进程实际.so为cbcfffb1，13项定向通过/0跳过，原行情SHA不变。生产未连接/部署/读库，发布前基线待授权；本分支仅文档，承接上一状态回写，见[安装与验证](../../archive/docs/PYO3_LOCAL_ACTIVATION_CODEX_20261023.md)。

> **本地安全扩展切换开工（codex；2026-10-23）**：用户“好 开始下一部分”；基于已合主干abbc64b并承接上一合入状态回写。先留存旧quant_rs及完整distribution元数据，再安装已验精确wheel，验证新进程实际.so与13项定向回归；无业务源码修改，不跑文档全量门禁，不连接生产或读库/部署。

> **统一候选已合入（codex；2026-10-23 06:30:36 UTC）**：用户明确“合入”，已批准的核心EF-02及剩余安全依赖统一候选abbc64b快进合入；本地main=origin/main=abbc64b，受测业务eaf3031差分为空，原组合13/13、数字退出0及日志摘要已复核。主工作区原有两项删除保留。生产未部署，日常研究扩展未切换，回滚模板未安装；本条状态回写独立分支随下批报批，不自行追加main。

> **统一候选终验（codex；2026-10-23 06:20:09 UTC）**：EF-02与剩余安全依赖统一后继，业务eaf3031组合13/13、直接退出0，504通过/5跳过；引擎246、客户端36、取消DAC绕过后ops94通过。新release939351e7与隔离新扩展cbcfffb1同轮验证；旧扩展未替换。只读云端运行85c39680/三服务active，未读库或写入。仅本分支待核心合入批准，旧候选不重复合；见[组合验收及发布准备](../../archive/docs/RELEASE_INTEGRATION_CODEX_20261023.md)。

> **统一候选整合开工（codex；2026-10-23）**：用户“可以 做吧”；从最新origin/main4139887整合EF-02 dc39f8a与剩余安全依赖a363706，只处理记录冲突，业务逐字保持。执行最终组合构建/隔离扩展/门禁并准备发布材料；不据泛泛同意推断核心合入、生产读库或写入授权。

> **EF-02终验（codex；2026-10-22 13:48:07 UTC）**：最新TLS主干上修复外部部分减仓实际成交记账/幂等/重启，补齐同轮全平共用风险边界及合法游标变动保护；Rust18测试产物478通过，引擎246（含21减仓回归），check/clippy/fmt/契约通过。固定33c3fd2全量13/13、数字退出0；业务只改原两文件，未合/未连生产/未部署。旧暂停材料由本后继候选承接。

> **EF-02恢复（codex；2026-10-22）**：用户“来”恢复外部部分减仓修复；从最新origin/main4139887建独立后继工作树，仅移入原已批准engine.rs及external_close_evidence_tests.rs实现，旧工作树/补丁保留。重新构建与核对生命周期，不沿用旧测试二进制或旧TLS锁；不合main、不连生产、不部署。

> **剩余依赖修复终验（codex；2026-10-23 04:49:07 UTC）**：PyO3五包0.29.3、quinn-proto0.11.18，固定公告库漏洞5→0/审计退出0；新扩展实际加载、13定向通过/10组新旧JSON相同，当前实盘图不变。固定6ff4c0b全量13/13、504通过/5跳过、直接退出0；现用研究扩展未替换，wheel留存。EF-02独立候选未混入，未合main/未连生产/未部署。

> **剩余依赖修复开工（codex；2026-10-23）**：用户“继续下一个修复”；独立于EF-02候选dc39f8a，从最新origin/main创建本分支。先核对PyO3两公告及可选QUIC三公告，最小升级/实际扩展重建与行为兼容验证；不改策略/风控，不修改已安装研究扩展，不连生产，不合main/部署。

> **回滚保护终验（codex；2026-10-22 13:04:29 UTC）**：固定faacf54全量13/13、数字退出0、496通过/5跳过；原库和暂停EF02保持不变。TLS验收/快照修复/回滚保护统一后继候选，旧分支不重复合；未合main/未部署/未安装远端模板，实际回滚仍需单独审批。

> **回滚保护开工（codex；2026-10-22）**：用户“再来”承接下一项回滚模板保护；本地现有deploy_rust_binary.py与正式隔离测试，复用生成器产出本批TLS安全替换模板。先反例后修，不连接生产、不执行回滚、不安装远端脚本；快照修复daf0fdb及TLS文档纳入本后继候选。

> **历史快照保留修复终验（codex；2026-10-22 12:34:01 UTC）**：仅db.rs业务/同文件5回归，旧SQL4失败→修后全通过，引擎225通过，fmt/clippy/契约通过；c4f9ede全量13/13、直接退出0，468pass/5skip。原库未动；私有行情212标的真实公开刷新并排除195条未收盘数据。TLS文档统一承接，旧文档分支不重复合；未合main/未部署/未恢复历史。

> **历史快照保留修复开工（codex；2026-10-22）**：用户明确“开始吧”；只改db.rs保留边界及同文件回归，保留30天政策，不恢复生产数据、不连接生产。先在旧SQL上固化反例，再统一可比较时间口径；TLS验收文档0b9a000已纳入本后继候选，旧文档候选不重复合。

> **TLS部署独立验收（codex；2026-10-22 11:55:30 UTC）**：新real运行/磁盘85c39680、opsd8df08e5、PID2666345/NRestarts0；连续约4小时REST/WS/巡检正常，三份已有副本资金/全shadow/成交/池一致。P2快照截止格式及回滚模板缺口另单，生产未写入。后继候选承接qdr交付3ccaab9，旧部署分支不再单独合。见[验收与修正](../../archive/docs/T_DEP_20261022_TLS_ACCEPTANCE_CODEX.md)。

- [x] **T-FIX-20261022-SNAPSHOT-RETENTION**（codex）：merged_main_4139887_deployed_real_939351e7。原db.rs时间比较修复已合；本次生产923条删除逐id对账均过30天，其余共同快照字段未变。旧误删历史未恢复，不扩大部署范围；见[修复](../../archive/docs/SNAPSHOT_RETENTION_FIX_CODEX_20261022.md)及[发布验收](../../archive/docs/T_DEP_20261023_EF02_PREFLIGHT_CODEX.md)。
- [x] **T-OPS-20261022-TLS-ROLLBACK-GUARDS**（codex）：current_release_guarded_template_installed_historical_tls_script_unmodified。本地守卫已合4139887；本批新入口/opt/xnlh/backup/ef02-20261023-abbc64b/rollback.sh已安装校验，回滚目标为当前TLS安全85c39680/d8df08e5。旧历史TLS脚本未修改、不作为现役本批入口；未执行回滚，执行仍需单独批准。

> **TLS生产发布完成（qdr；2026-10-22 07:50:15 UTC）**：用户本会话明确授权real/ops部署、前后trading_log.db .backup、停启real与本批临时目录清理。旧real37570f0c/PID2645180、ops2105c084已留底；新real85c39680/PID2666345、opsd8df08e5，三服务active、NRestarts0、参数签名bd92ed9d、5标的/WS/REST/360bars正常；前/停服/后三份副本资金785.76031、空仓、连亏0、kill0、Gate未变，20笔成交不变。07:50:01自然巡检由新ops完成；未回滚/未改配置/cron/Gate/未合main。见[发布接收据](../../archive/docs/T_DEP_20261022_TLS_CODEX.md)。

- [x] **T-DEP-20261022-TLS**（qdr）：deployed_receipt_merged_main_4139887。real85c39680/opsd8df08e5已原子替换并启动，新旧SHA/备份/前后副本/自然巡检均核验；回滚未执行，文档分支待合。

> **TLS主干合入（codex；2026-10-22 07:26:42 UTC）**：用户明确“合”，已报备候选95fb875快进合入；本地main=origin/main=95fb875。原全量13/13，完整audit五项另单保留。未操作生产；本条纯文档回写独立分支保存，随后续批次报批。

> **TLS候选终验（codex；2026-10-22 06:53:30 UTC）**：261ed07全量13/13、138.422s/数字退出0；新release后端参与对账，六目标公告0命中。完整cargo audit仍5项退出1，未合main/未部署；见[最终证据](../../archive/docs/TLS_SECURITY_EXPANDED_CODEX_20261022.md)。

> **TLS扩围阶段（codex；2026-10-22 06:50:42 UTC）**：依赖迁移及必要兼容完成，六目标公告0命中；准备最终全量验证。完整audit剩余PyO3两项和可选QUIC三项保留，不改审计门禁、不声称全仓清零。

> **TLS扩围实施（codex；2026-10-22）**：用户明确“允许扩大”，实施依赖声明与必要SDK网络兼容；保留原签名算法/类型，不切换上游Alloy架构，不使用系统CA替代编译根存储，不合入或部署。EF02继续暂停。

> **TLS依赖核查结果（codex；2026-10-22 06:31:10 UTC）**：精确三包更新已保存，但旧TLS树令安全验收不通过；不忽略公告、不擅改Cargo.toml/业务。EF02按用户要求继续暂停，独立修复工作树及18项定向结果保留，未终验或合入。

> **TLS安全升级开工（codex；2026-10-22）**：用户紧急工单CVE-2026-111943，基线c9b7c7f。EF02实现暂停并保留原工作树，不并入本批。仅定向升级Cargo.lock，核实旧0.21/0.101/0.25链路残留；有额外范围先明确原因，不擅改业务/生产或系统证书。

- [x] **T-SEC-20261022-EMUDHRA-TLS**（codex）：merged_main_95fb875_deployed_verified。用户允许扩围后已移除旧TLS/旧HTTP链，保留同版签名体系并追溯SDK补丁；六目标公告0命中，完整audit仍5项退出1。禁网267项通过、release已重建；固定261ed07全量13/13、468pass/5skip、数字退出0，源库不变；已按用户“合”快进合入main95fb875；2026-10-22 07:45:39 UTC 已部署real85c39680/opsd8df08e5，前/停服/后副本与自然巡检通过，未回滚。见[扩围证据](../../archive/docs/TLS_SECURITY_EXPANDED_CODEX_20261022.md)。

- [x] **T-SEC-20261022-DEPENDENCY-REMAINDERS**（codex）：merged_main_abbc64b_local_extension_activated。PyO3五包0.29.3与quinn-proto0.11.18修复原五告警，固定库审计0；隔离新扩展cbcfffb1通过边界及旧新兼容。现与EF-02共同13/13、504通过/5跳过，统一候选已合main abbc64b；本地研究venv已安装cbcfffb1并通过13项定向，生产不依赖PyO3。见[组合验收](../../archive/docs/RELEASE_INTEGRATION_CODEX_20261023.md)。

> **批次终验（codex；2026-10-22 05:07:46 UTC）**：SD-01与客户端离线测试初始化修复统一候选；固定2230979全量13/13、数字退出0，客户端禁网36通过。包含前次已授权EF-01部署收据，旧候选不重复合；本轮未连生产，待用户批准合main。

> **客户端离线测试修复开工（codex；2026-10-22）**：用户明确“开始吧”；仅测试初始化与回归，先禁网复现再修，不改生产成交解析/策略/风控。SD-01及前次发布收据已纳入本统一后继候选，旧分支不重复合；未合main/未连生产。

> **SD-01修复验收（codex；2026-10-22 04:41:24 UTC）**：业务ded414c，两文件修复显式目录越界/跨源与主库WAL缓存/只读URI；旧源码23项10失败/13通过，修后23通过，关联81通过；固定全量13/13、467passed/6skipped、数字退出0。策略种子/窗口/阈值与signal_builder未动。EF-01发布收据已纳入统一候选，旧分支不重复合；本轮未合main/未连生产。见[修复与证据](../../archive/docs/SESSION_SOURCE_FIX_CODEX_20261022.md)。

> **SD-01修复开工（codex；2026-10-22 04:26:39 UTC）**：用户“继续工作吧”，承接现有P1时段默认源工单；本地两文件session_detect.py/test_session_detect.py，先真实消费者/缺源/缓存反例，再最小修复。不改种子/窗口/阈值或生产；上次EF-01发布收据4610b08/dd20c52已快进纳入本统一候选，旧分支不重复合。

> **EF-01部署完成（codex；2026-10-21 16:59:07 UTC）**：main111b761；real16:52:33 UTC启动/PID2645180，运行/磁盘37570f0c一致/NRestarts0；四副本785.76031/0仓及风险/Gate/池/成交一致，16:55:01自然巡检OK；其他服务/ops未动，16:55:51临时目录/stage清理。收据待合，不升级真实成交观察。见[实施收据](../../archive/docs/T_DEP_20261022_EXTERNAL_CLOSE_CODEX.md)。

> **EF-01合入与发布准备（codex；2026-10-21 16:45:15 UTC）**：用户“合入，部署”；main=origin/main=111b761，已构建release37570f0c/离线smoke退出0。只读现场real2641443/736f77fa、三服务active；目前未读生产库、未上传/停服/部署，待本批独立读库授权。部署授权已收到，不等于回滚授权。见[准备清单](../../archive/docs/T_DEP_20261022_EXTERNAL_CLOSE_CODEX.md)。

- [x] **T-DEP-20261022-EXTERNAL-CLOSE**（codex）：deployed_verified_receipt_pending_merge。来源111b761、real37570f0c/PID2645180；四副本关键业务一致/自然巡检/心跳正常；仅real停启，旧件/回滚留底，临时目录清理；未回滚。详见[收据](../../archive/docs/T_DEP_20261022_EXTERNAL_CLOSE_CODEX.md)。

> **EF-01修复终验（codex；2026-10-21 16:26:03 UTC）**：业务b78cb7f；未知全平不估值改连亏，持久化待核并拦新入场、继续存量退出保护。16项新增/engine220通过，生产fmt/clippy/契约通过；最终全量13/13、450passed/6skipped、退出0。首轮私有行情别名遗漏12/13与client 8项testnet初始化失败留档。未合main/未连生产；含前批待合发布与核查文档，旧分支不重复合。

> **EF-01修复开工（codex；2026-10-21 15:39:16 UTC）**：用户明确“开始修复”；本批仅engine.rs、Broker只读成交转发与正式Rust测试；利用现有cloid终态与userFills，不改模型/风险阈值、Python/Go、资金流口径或生产。未知成交持久化并拦新开仓，继续保护退出。先旧引擎反例，再最小实现；合main/部署另批。

> **总项收口与外部资金核查（codex；2026-10-21 15:19:08 UTC）**：用户“按顺序开始吧”，本轮仅本地文档/隔离探针；main仍4bcdebe，无新的生产连接或业务修改。前次发布文档已纳入本统一后继候选，旧分支不重复合。T-OPS-32已有修复不重做，但SD-01时段默认源越界仍待修；EF-01外部平仓估值污染连亏另立P1，不与能力缺口混记。

- [x] **T-FIX-20261021-SESSION-SOURCE**（codex）：verified_pending_merge。业务ded414c；显式A缺库不取B，真实classify_session沿原未知/US回退；缓存按解析路径/lookback/主库与WAL版本隔离，只读URI编码真实文件名。17新增场景/23通过、关联81通过、全量13/13（467pass/6skip）；不改策略/目录/生产。见[修复终验](../../archive/docs/SESSION_SOURCE_FIX_CODEX_20261022.md)。
- [x] **T-VERIFY-20261021-HL-CLIENT-OFFLINE**（codex）：verified_pending_batch_merge。仅cfg(test)初始化；旧禁网27通过/8失败，修后36通过/0跳过；新增零初始化请求与真实SDK本地路由断言，生产前缀与Cargo.lock未变。固定2230979最终全量13/13、数字退出0；与SD-01及EF-01发布收据统一候选，未合main/未部署。见[修复与收据](../../archive/docs/HL_CLIENT_OFFLINE_FIX_CODEX_20261022.md)。
- [x] **T-FIX-20261021-EXTERNAL-CLOSE-EVIDENCE**（codex）：`merged_main_111b761_deployed_37570f0c`。业务b78cb7f；真实SL/完整手工成交取证，未知持久化拦新入场不阻存量退出；原子记账/连亏、重启与乱序边界；16新增/engine220通过、全量13/13。手续费配置/funding未归集，不回写历史估值或自动解熔断。已合111b761并部署real37570f0c；真实外部成交自然观察保留。见[修复终验](../../archive/docs/EXTERNAL_CLOSE_FIX_CODEX_20261021.md)。
- [x] **T-FIX-20261021-EXTERNAL-REDUCTION**（codex）：merged_main_abbc64b_deployed_real_939351e7。两业务文件修复实际减仓切片/幂等/重启及共用风险边界，原21回归/引擎246、组合13/13；2026-10-23按本批部署，账本/运行验收通过。真实自然减仓成交未发生，不标为真实事件验收。见[修复](../../archive/docs/EXTERNAL_REDUCTION_FIX_CODEX_20261022.md)与[部署](../../archive/docs/T_DEP_20261023_EF02_PREFLIGHT_CODEX.md)。
- [ ] **T-DESIGN-20261021-CASHFLOW-POLICY**（codex）：`design_ready_core_scope_and_policy_pending_approval`。EF-03/04共同设计已完成：先四文件只读真实流水/成本证据与原子入库，再运行采集/成本分配，最后独立批准资金流净值政策。原始权益/配置费率口径不变；四文件证据基础已合0c52aa9并部署395f09b0，运行采集与手续费侧账已上线并完成空账户验证，真实非空费用事件仍待观察；资金费分配/最终性及资金流风险切换尚未启用；不以余额差洗亏、不重复扣费或自动解熔断。见[范围、未知边界与验收](../../archive/docs/CASHFLOW_COST_POLICY_CODEX_20261023.md)。

> **EXIT-RESIDUAL部署完成（codex；2026-10-21 14:57:42 UTC）**：用户已批准合入与部署及前后backup。main=origin/main=4bcdebe；real新PID2641443/启动14:50:22 UTC，运行与磁盘736f77fa一致、NRestarts0；三副本关键业务一致785.76031/账面空仓/Gate ON，14:55:57心跳与14:55自然cron正常；其他服务/ops未动，14:56清理临时目录。发布收据在独立文档分支待合，不把真实部分成交观察项升级。

- [x] **T-DEP-20261021-EXIT-RESIDUAL**（codex）：`deployed_verified_receipt_pending_merge`。只发布real，禁网release冒烟与源绑定通过，旧版/回滚脚本留底；三份下载backup两层SHA/integrity/关键业务对照一致。见[发布记录](../../archive/docs/T_DEP_20261021_EXIT_RESIDUAL_CODEX.md)。

# XNLH 项目任务总看板 (TASK_BOARD)

- [x] **T-AUD-20261021-EXIT-STATE**（codex）：`audit_complete_one_p1_confirmed`。本地真实引擎/SQLite与禁网Broker夹具：原126项通过；24换池/门禁/熔断退出变体、两侧429重试及重启超时通过；部分减仓完整风险周期4个数量边界反例证实P1。业务未改、生产未连接。见[组合核查与最小修复工单](../../archive/docs/EXIT_STATE_COMBINATIONS_CODEX_20261021.md)。部署收据已纳入本后继候选，旧分支不重复合。

- [x] **T-FIX-20261021-EXIT-RESIDUAL**（codex）：`merged_main_4bcdebe_deployed_real_736f77fa`。用户明确“修复”，两文件候选业务87427ac；engine仅13行插入将确认剩仓传给补SL/快照/敞口，正式12回归旧引擎8失败/4通过，修复后xnlh-real204通过；生产clippy/fmt通过，额外all-targets14条旧lint与基线相同/新增0。最终全量13/13、450pass/6skip、数字退出0/148.774s，原3输入主文件SHA不变；用户明确不启用子Agent，本轮自审。已获批准合main4bcdebe并于本批部署real736f77fa；资金/风控无漂移，见[修复与完整收据](../../archive/docs/EXIT_RESIDUAL_FIX_CODEX_20261021.md)。本候选同时承接部署/核查文档，旧分支不重复合。


> **历史路径部署快照（codex；2026-10-21 10:59:03 UTC）**：统一候选cc8e36f已按用户批准合main；本批云端9 Python+ops及本地Go已部署核验，面板PID2637525，real2581079/collector1755712未重启。本条为当时快照，现状以上方EXIT-RESIDUAL部署完成记录为准。

- [x] **T-DEP-20261021-PATHS**（codex）：`deployed_verified_docs_merged_4bcdebe`。云端10文件SHA与准备清单一致，仅dashboard停启；本地Go1c9b4e33已安装，旧件备份保留。四份只读backup两层SHA/integrity核对，资金785.76031/0仓、风险/Gate/池/未决键/成交无漂移；10:55新权益与自然巡检OK，10:57远端临时目录/stage清理。认证API/交易所实时/真实通知送达未验证。见[实施收据](../../archive/docs/T_DEP_20261021_PATHS_EXECUTION_CODEX.md)。

> **路径尾项修复验收（codex；2026-10-21 09:37:48 UTC）**：基线main1635bf9，用户“开始吧”；本轮仅私有源码/夹具核对Python导入副作用、Universe/池回退与本地物理路径，不改业务/目录/生产。

- [x] **T-OPS-32-PATH-TAIL**（codex）：`merged_main_cc8e36f_deployed_paths_20261021`。17项基线+6项补充记录确认监控池假正常(P1)、导入建目录及桥接查库造空库(P2)；写入冷启动依赖已反证，用户明确“开始修复吧”，批准原6业务文件及正式回归；后明确允许追加state.py目录准备，共7业务文件；先反例后修复，生产操作/合入另批。七业务文件修复、Python60通过/Rust94+19CLI通过、两位独立复核通过，固定7561796全量13/13、数字退出0（450passed/6skip、145.706秒）；新ops2105c084；已合main并随本批部署；Universe角色与本地物理映射已核，不搬库拔链；见[修复及验证](../../archive/docs/T_OPS_32_PATH_TAIL_FIX_CODEX_20261021.md)及[证据与最小计划](../../archive/docs/T_OPS_32_PATH_TAIL_PLAN_CODEX_20261021.md)。

> **Rust第三批合入回写（codex；2026-10-21 05:31:25 UTC）**：用户明确“合入”，main=origin/main=1635bf9；RP-01已实测显式缺目录时report读旧库、heartbeat写旧目录状态；RP-02已实测0字节/损坏日报仍报正常零值。用户已明确“开始修复吧”，确认main.rs/heartbeat.rs及测试；先固化旧实现反例再修复，不操作生产。

- [x] **T-OPS-32-RUST-PATH-BATCH3**（codex）：`deployed_ops_2105c084`。用户明确“开始修复吧”；两个业务文件及真实CLI回归已修，93单测+14CLI、clippy/fmt/契约审计和独立复核通过，固定4533c22全量13/13、数字退出0（436passed/6skipped、210.150秒），新ops82b92561同源绑定；已快进合main1635bf9，随本批ops2105c084部署；用户原有两项规则文件删除保留。12个私有场景、真实旧发布物CLI与当前源码函数探针交叉核对；目录边界与日报失败问题分别留证，用户明确批准同批修；详见[实施与验证](../../archive/docs/T_OPS_32_RUST_PATH_FIX_CODEX_20261021.md)。见[调用闭包与最小计划](../../archive/docs/T_OPS_32_RUST_PATH_PLAN_CODEX_20261021.md)。

> **合入回写（codex；2026-10-21 04:19:34 UTC）**：用户明确批准Go第二批合入，main=origin/main=1533765，主工作区干净；原始门禁收据SHA已核对，业务与受测33d2dd0一致。未部署。本条仅状态回写，独立文档分支供下一批纳入，不自行追加main提交。

> **当前接力（codex；2026-10-20 14:21:42 UTC）**：用户已批准首批合入，main=c2c7fd3；本批Python/Go未部署。Go第二批已获“按这两文件范围修”授权并完成paths.go/sync.go修复及真实配置→同步→读回；全量13/13，用户已批准并合入main1533765，未部署；不改universe职责，不运行真实同步。

- [x] **T-OPS-32-GO-CONFIG-BATCH2**（codex）：`local_go_installed_1c9b4e33`。用户明确“合入”，codex快进并核对main/origin/main均1533765；旧实现反例、新实现定向与独立审查完成；含真实配置→同步→诊断读回；用户明确“按这两文件范围修”；实际LoadConfigWithOptions→RunDBDiag四场景复现及同步读写闭包核对完成，含隔离失误记录；拟修paths.go/sync.go与测试，两业务文件已修；固定业务33d2dd0全量13/13、数字退出0、436passed/6skip，独立审查及读回race通过；已合入且本批本地Go已安装；见[修复及验证](../../archive/docs/T_OPS_32_GO_CONFIG_SYNC_FIX_CODEX_20261020.md)。见[第二批计划及原始输出](../../archive/docs/T_OPS_32_GO_CONFIG_PLAN_CODEX_20261020.md)。

> **首批修复验收（历史）**: codex；业务9240897已修五文件路径边界、45项定向/Go race/vet/独立审查通过，最终全量13/13、数字退出0、436passed/6skip；初次11/13因额外网络namespace，源码不变修正验证环境后通过，日志保留。合并上一告警部署文档32eec64，原文档分支不再单独合。候选待用户批准，未部署本批Python/Go。

> **历史首批进度**: codex；用户已明确“按这个范围修”；5业务文件修改完成，旧实现反向用例7失败/3通过、Go三场景旧库误读已复现；最终45项Python定向、Go ops race/vet通过；真实dotenv入口漏洞已修并获独立复查，全量待运行。未合main、未部署。

> **T-OPS-32计划阶段（历史）**: codex完成私有反例与五文件计划，用户随后明确“按这个范围修”，首批候选验证通过，详见当前进度；上一告警已部署，文档已纳入本候选。

> **版本定位**: 全项目统一任务调度中心、跨模型/跨会话无损交接港
> **历史告警准备**: codex；2026-10-20 09:15 UTC：ops新产物38756e4a与gzip两层核验，现场旧ops d6141b1f及三服务身份/09:15自然巡检正常；仅更新ops、无需重启服务的计划与回滚命令已归档。尚缺本批合入批准、账本backup许可与随后部署批准；未读生产库、未写生产。

> **历史告警离线**: 2026-10-20 09:04:04 UTC codex：ALERT-DELIVERY离线修复与验证结束；两个确证问题已修，ops92项/20次真实进程重载及全量13/13通过；保留6skip/20deselected和真实送达/崩溃窗口边界，不连接生产或发送真实消息，候选待后续批准合入。

- [x] **T-FIX-20261020-NONBACKTEST-BOUNDARY**（codex）：`deployed_paths_20261021`。用户明确“合入”，codex快进合主干；五业务文件按已批准计划修复；最终源码9240897、45项Python定向、Go ops race/vet、独立审查和最终全量13/13（436pass/6skip）通过。本批Python/Go路径修复已随20261021限定发布；T-OPS-32总项按剩余具体子项判断，不自动全勾。详见[实施与原始收据](../../archive/docs/T_OPS_32_NON_BACKTEST_FIX_CODEX_20261020.md)。
- [x] **T-DEP-20261020-ALERT-DELIVERY**（codex）：`deployed_verified_docs_merged_c2c7fd3`。09:28单文件ops38756e4a已上线，前后副本业务一致、三服务未重启、09:30自然cron成功；该部署收据纳入本候选，非本批代码上线。见[部署记录](../../archive/docs/T_DEP_20261020_ALERT_BASELINE_CODEX.md)。

- [x] **T-FIX-20261020-ALERT-DELIVERY**（codex）：`merged_main_2a0ac36_deployed_ops_38756e4a`。基线0193871，业务69b66a1：网络错误诊断去除带token的URL；heartbeat告警/日报动态文本HTML转义；私有共用HTTP实现覆盖200/错误回执/坏JSON/429/500/连接错误/10s超时，真实状态机核验失败不推进冷却、磁盘重载继续重试与成功后冷却。Rust ops整包92通过、相关用例两轮各5通过、20个真实CLI进程计数1→20；clippy/fmt通过；私有数据/固定ops与旧回测后端下全量13/13、直接数字退出0、424passed/6skipped，20deselected保留；无新豁免、不改阈值或恢复通知策略、不连接生产/真实外发。初期夹具不一致与证据边界如实留档。详见[核查、最小修复与原始收据](../../archive/docs/T_FIX_20261020_ALERT_DELIVERY_CODEX.md)。
> **最后刷新**: 2026-10-21 10:59:03 UTC（codex：路径批次限定发布、四组副本及自然巡检核对完成；实施收据待后续批准合main。）
> **历史刷新**: 2026-10-19 13:55:00 UTC（agy：落实 T-FIX-20261019-GO-HEARTBEAT 集中复核 B1/B2 意见并固化反例；B1 生产入口 runRemoteCheck 改传零值时钟，在 SSH 返回后即时采样当前 UTC 时钟，消除因网络延时导致的新心跳误判未来假告警，增加生产包装器回归用例；B2a 按 map 键存在性判断识别新协议，严格 switch 校验状态一致性，拦截 UNKNOWN_STATUS、EMPTY 带载荷、全空键新协议回退，绝不降级至旧 HEARTBEAT 洗白；B2b 生产采集脚本抽取 HeartbeatRemoteScriptSnippet 公共函数与测试同源共用，临时文件安全捕获 base64 stderr 与退出码，失败置 ENCODE_FAILED、记录错误并清空 HB_TAIL_B64，测试补齐受控 base64 失败清空载荷断言；覆盖真实缺陷复现、13 项真实入口场景、R1–R3/B1/B2 预审反例套件、5 项 Bash 同源 fixture 测试及生产 wrapper 回归全 PASS，通过 race 竞争检测（0 race）与 go vet；提交推送交付 codex 复核；不跑全量门禁、不合 main、不操作生产。）
> **历史刷新**: 2026-10-19 13:30:00 UTC（agy：落实 T-FIX-20261019-GO-HEARTBEAT 集中预审返工 R1–R3 并固化反例；R1 严格独立终态解析 parseOkLine，感知分块状态，未完成新轮与未知后续文本不报 HEALTHY，支持新成功覆盖旧失败自然恢复；R2 远端采集脚本增强 HB_STATUS/HB_READ_ERR 管道错误检测，新协议解码/载荷损坏判定 CRIT 绝不回退至旧 HEARTBEAT 洗白，真正旧协议双向兼容，补本地受控 fixture 真实 bash 片段回归；R3 移除 60s 未来容差及非法后缀截断，时钟在 SSH 响应后即时采样；覆盖 4 组旧实现真实可执行对照、13 项真实入口场景、R1–R3 预审反例套件及 4 项 Bash fixture 测试全 PASS，通过 race 竞争检测与 go vet；提交推送交付 codex 复核；不跑全量门禁、不合 main、不操作生产。）
> **历史刷新**: 2026-10-19 11:51:00 UTC（agy：完成 T-FIX-20261019-MONITOR-01-03 集中复核处置与全量发布门禁验证；补齐坏状态备份失败明确诊断并附加到错误上下文，单测 86/86 PASS；清理行尾空白；固定业务候选 ec90225，在独立 worktree 下一次性跑通全量门禁 code_check.py --full 13/13 PASS，数字退出码 0，耗时 207.32s；保留初始失败收据与完整日志；提交推送交 codex 终验；不合 main、不操作生产。）
> **历史刷新**: 2026-10-18 17:03:07 UTC（codex：OPEN01 限定生产发布独立验收通过；统一文档候选 codex/T-DEP-20261018-OPEN01-acceptance 待用户批准合入；运行/磁盘版本、旧备份及三份已有副本已核对，详见部署报告第十节。）
> **历史刷新**: 2026-10-18（agy：在用户明确授权后，从服务器 /tmp/xnlh-deploy-open01-99cd4a6/ 导出只读 .backup 副本并下载核验；两级摘要 62bfc6f4... 与 3b1b0821... 严格吻合；本地核验 ts=16:08:21 权益 $785.76031、最新持仓批次严格为 __FLAT__ 0 仓、连亏 0、熔断 0、Gate ON、在途与未决订单键为 0；远端专属临时目录已精确物理清理返回 CLEAN；两份发布物及前基线全部就绪）

---

## 协作约定与短上下文接力（codex；2026-10-14 08:59:46 UTC）

- **2026-10-20发布准备历史（codex）**：业务ab3693a不变。本地Go二进制已更新并留旧备份；服务器只读核查三服务active、real PID2581079/运行80fb4cf1，app.py一致、CSS仅换行差异。发布包仅xnlh-ops+Python面板JS/HTML，不建Go服务、不替换/重启交易引擎。Rust9/Go心跳/前端只读24项通过；该时点尚缺账本/发布授权，随后已完成发布及文档合入0193871；以T-DEP-20261020-MONITOR及DEC-20261020-01为准。详见[发布准备](../../archive/docs/T_DEP_20261020_MONITOR_PREFLIGHT_CODEX.md)。

- **最新接力（codex；2026-10-19）**：主干ab3693a；GO-CONFIG、MON01–03与GO-HEARTBEAT已验收合入，未部署。下一步先准备实际运行端/受影响文件/版本差分及回滚清单，不新增代码批次。今晚云上状态仅有用户转述的15:25:01心跳等报告，本轮未独立连云或读库。旧OPEN01接力及下方阶段记录按历史快照看。详见[当日交接](../../archive/docs/CONTEXT_CLOSEOUT_20261019.md)。

- **OPEN01 当前接力（codex；2026-10-18 17:03:07 UTC）**：源码99cd4a6已部署；real PID2581079、运行/磁盘80fb4cf1、ops03370ad0、备份及清理独立核实。三份已有副本资金785.76031/账面空仓、风控与选池一致，重启后52次心跳最大间隔34秒。限定验收通过，统一文档候选待批准；交易所实时账户及自然成交未验证，原观察项保留。本批不追加代码任务。下方较早“当前接力”按历史快照阅读。


- [x] **T-DEP-20261018-STOP03**（agy；2026-10-18）：`deployed_production_verified`。用户在会话中明确回复“执行部署”，授权本次部署 real（未授权二进制回滚）；停服前硬断言旧 SHA（`fdac59eb...`，PID 2565941）；独立创建备份目录 `/opt/xnlh/backup/deploy-stop03-20261018-426eaa7/` 保存旧版 `xnlh-real.bak-fdac59eb` 并通过 `manifest.sha256` 校验；同目录 755 stage 经 `mv -T` 原子替换 real；服务启动正常，新 MainPID 2572245，运行 `/proc/2572245/exe` 与磁盘 SHA 均为 `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60`；参数签名 `bd92ed9d...` 零漂移，独占锁与 10 HIP-3 DEX 汇聚正常，连续产生新鲜心跳；停服瞬间与部署后两份只读 backup 校验通过，账面持仓 `__FLAT__`、权益 $785.76031、连亏 0、Gate ON、0 影子单零漂移；临时目录已清理，远端备份与本地三份副本完好留存。详见 [DEC-20261018-02](DECISIONS.md#dec-20261018-02-生产发布-426eaa7-核心引擎-xnlh-real-stop-03-撤单结果不确定追踪重试与重启恢复-部署与前后基线验证登记-执行人-agy) 与 [T_DEP_20261018_STOP03_PREFLIGHT.md](../../archive/docs/T_DEP_20261018_STOP03_PREFLIGHT.md)。

- **codex验收补记（2026-10-18 04:34:43 UTC）**：T-DEP-20261018-BATCH 限定发布验收通过；real新PID2565941、运行/磁盘fdac59eb、ops磁盘ff912e77、旧备份摘要与清理均只读独立核实，三份本地副本关键资金/风控/Gate逐字段一致。最新所见心跳04:34:30，NRestarts=0。未验证交易所实时挂单、自然成交或ops真实缺保护事件，不升级原观察项。统一文档候选 `codex/T-DEP-20261018-BATCH-acceptance` 待用户批准，代替本批此前预检/基线/agy文档候选分别合入；当前main未改变。详见部署报告第9节。

- [x] **T-DEP-20261018-BATCH**（agy；2026-10-18）：`deployed_production_verified`。用户明确回复“是”授权部署（未授权二进制回滚）；停服前硬断言旧 SHA；独立创建备份目录保存旧二进制与 manifest；同目录 755 stage 经 `mv -T` 依次原子替换 ops 与 real；服务启动正常，新 MainPID 2565941，运行 `/proc/2565941/exe` 与磁盘 SHA 为 `fdac59eb...`，ops 为 `ff912e77...`；独占锁获取成功，10 HIP-3 DEX 与 5 标的载入正常；停服瞬间与部署后两份只读 backup 校验通过，账面持仓 `__FLAT__`、权益 $785.76031、连亏 0、Gate ON 零漂移；临时目录已清理，远端备份与本地三份副本已完好保留。详见 [DEC-20261018-01](DECISIONS.md#dec-20261018-01-生产发布-17dd3c4-核心引擎-xnlh-real-与运维工具-xnlh-ops-部署与前后基线验证登记-执行人-agy) 与 [T_DEP_20261018_BATCH_PREFLIGHT.md](../../archive/docs/T_DEP_20261018_BATCH_PREFLIGHT.md)。

- **分工**：codex 主审与规划，优先委派执行给 agy，step 留给小任务；用户复制转发工单并批准具体合入/生产动作。codex 保留关键路径独立验收与必要定向复现，轻量文档自行完成；默认不操作 agy 桌面或代发消息。
- **取舍**：每单先写为什么现在做、解决什么、证据要求和停止条件；优先资金/执行风险与正确性，区分缺陷、缺证据、等待事件和可选工程，控制复杂度与用户精力，不把每次讨论都变成整改。评价看方向、返工及用户负担。
- **工单经验（2026-10-15）**：codex在分发前写出能区分对错的反向用例、真实入口/消费者与完成边界；涉及跨模块数据/状态的修改，检查入参、环境变量、默认值、缺失角色及缓存/回退的组合，不只列函数名单。漏写验收场景属于主审工单需要改进，不能把返工全部归给执行者。
- **执行与审阅顺序**：agy先复现旧实现失败→最小修复→定向单测及真实入口验证→提交/推送草稿交codex审关键差分→问题处理后再跑最终全量门禁→codex最终验收。过程中用提交SHA、实际输入/后端和原始日志交接；预审不是用户批准或最终验收，也不替代AGENTS要求的含代码主干候选全量门禁13/13。
- **减少无效往返**：定向阶段尽早发现调用链遗漏；失败按证据定位，有新增改动/失败或未解决疑点再追加验证，避免多轮完整门禁后才发现同类问题。关键用例实际执行与skip原因分开核对；主审发现问题时区分补丁回归与主干继承缺陷，后者单列工单，不自动塞入当前任务（紧迫资金/执行风险优先处置）。目标是减少返工及用户转发负担，同时保留独立核查深度；审批边界仍按AGENTS执行。
- **交流**：温和、直接、理性；用户情绪表达时先听，不用赚钱或系统安全的保证安慰。协作约定不改变 AGENTS 的任何审批边界。
- **当前接力**：主干4244367；本批统一候选codex/T-CLOSE-20261016-batch已汇总模型分派修复、两项限定核查与此前方向/经验文档，待用户明确批准合main，旧候选不再分别合入。Go显示缺陷延期、路径例外及总项T-OPS-32未完成；Q1/L3与观察/冻结项保留。用户确认突破模型冻结，接下来只检查执行与异常发现，不改信号/参数。合入后下一场景是仓位止损保护离线核查，目前未开工。
- **持久化状态**：详见 [DEC-20261014-04](DECISIONS.md#dec-20261014-04-固定-codex-主审外部-agent-执行及任务停止条件)。本约定已按用户批准合入main@2e94b09；新会话先读本节、DECISIONS与任务实际证据。

---

## 后续运行正确性检查方向（codex；2026-10-15）

- **用户意图**：最担心“出了问题却不知道”。Rust编译通过、进程存活、没有ERROR及模块自报正常，都不足以证明业务正确。后续重点发现没有异常日志却已违反业务约束的情况；本节是检查方向，不是已确认缺陷清单，也不是所有项目立即开工。
- **目标**：能发现异常 → 核实事实 → 限制影响 → 可靠恢复 → 留下可追溯证据。优先复用现有Go/Rust运维、对账和告警入口；先查实际能力与缺口，有缺陷再做最小修改，不预设新监控平台或面板。
- **顺序**：完成当前修复与验收后，先查“有仓位但止损保护失效能否发现”，再查请求结果不确定及重启恢复，然后按实际风险推进状态交界、独立观测与其他边界。确认的紧迫资金/执行风险随时优先；不以短期盈亏决定工程是否正确，不启动新因子研究。

| 检查方向 | 要回答的具体问题 |
|---|---|
| 业务事实与保护 | 本地与交易所持仓/成交是否一致？有仓位时，止损的标的、方向、数量及有效状态是否匹配？达到退出条件后是否有结果或明确失败状态？Gate/熔断与入场记录是否一致？ |
| 监控自身失效 | 检查任务是否真的执行、证据是否过期、告警是否送达？“没有告警”能否与“检查未运行/通知失败”区分？ |
| 多个模块一起判断错 | 引擎、对账和测试是否共用同一个错误转换、缓存或源库？证据能否来自独立业务事实，而非重复引擎自述？不为独立性复制整套交易逻辑。 |
| 操作结果不确定 | 下单超时但实际成交、部分成交、撤单尚未完成、429/网络断续时，如何确认最终状态并避免重复操作？ |
| 中断与恢复 | 下单/成交/落盘之间退出后，重启能否识别已有订单与仓位、恢复保护及风控状态，避免漏记、重复下单或状态重置？ |
| 状态切换与并发 | 换池时有旧持仓、Gate关闭后的退出、跨UTC日期、冷却结束与并发事件，组合起来是否仍满足约束？ |
| 数据与数值语义 | 最新时间正常时，是否仍可能中间缺bar、读错库/Parquet、混入未收盘数据，或混淆UTC、符号、单位、数量/价格精度？ |
| 实际运行身份与版本 | 账户、市场、库路径、参数、源码、PyO3/二进制及内存运行版本是否对应？是否检查了错误账户或旧配置？ |
| 系统外部变化 | 人工交易、充值提现、交易所强平、费用/资金费及外部平仓后，本地账本与风控状态能否正确吸收变化？ |
| 资源退化与人工处置 | 磁盘满、锁等待、时钟漂移、日志/请求积压是否会静默影响业务？告警是否带版本、时点、未知项和现场证据，人工能否判断影响及恢复步骤，避免过早恢复？ |
| 后续模型接入与维护准备 | 现有数据、选池、信号、回测、执行、风控、归属恢复和运维接口分别在哪？哪些可以直接复用、哪些绑定突破模型？后续接入需要改哪里、验证什么？模型身份/版本、预算及持仓/止损归属是否清楚？当前只保存接口地图与约束。 |

- **与Claude原13项的关系**：Q/E/L仍有参考价值，作为质量、执行与同源性的基线和证据索引；本节补充“出错是否能发现、核实和恢复”的场景维度，不替代原13项，不据此把部分证据改为完成。20次门禁或无ERROR不能证明全部业务正确；传输SHA一致不等于独立环境可重建；30笔成交只是滑点统计的起点，不证明长期可靠或盈利。Q4须区分内部规范名与合法外部namespace，不为“一种表示”合并不同市场。指标需结合版本、时间窗及语义解释，粗糙口径另按具体证据澄清，不在本次悄改原阈值、放弃缺口或立即开十三张整改单。
- **扩展目标（用户补充，2026-10-15）**：稳定运行的同时，为以后在突破模型之外接入其他模型保留边界，例如研究震荡环境的候选模型。优先核查和复用已有回测算子/信号接口及数据、执行、记账、运维底座；保留明确输入输出、strategy_id/版本、资金预算、持仓与订单归属、独立启停和对账能力。当前只登记要求，不实施多策略平台或增加新模型，不宣称现有系统已经具备完整多模型实盘能力。
- **多模型资金与门禁边界**：账户级日损/回撤/总敞口等保护统一约束各模型；策略适用条件按模型明确。未来接入前先核定现有广度Gate的作用范围，不能因为突破策略不能开仓就自行绕过Gate。跨模型同标的净仓、资金占用和止损/退出所有权先定义与验证，避免互相撤保护单或平掉对方仓位。新增模型仍须独立回测→Shadow→实盘验证及既有审批；“突破不适用时由震荡模型获利”仅是待验证研究假设，不保证互补收益。
- **准备工作的范围与停止条件（用户本轮明确）**：现在只整理接口、输入输出、调用位置、突破绑定及以后接入/维护所需的最小验证清单。已有底座继续复用，真实新模型有需求时才补对应适配；不研究或接入第二模型、不预设新平台、不提前大规模重构。本轮准备已形成[八部分接口核查](../../archive/docs/MODEL_INTERFACE_REVIEW_20261015.md)（源码36d59e9；沿用codex此前合成验证记录，当前未重复运行）；不是宣称现有系统已具备完整多模型生产能力。未知模型回退等已证实问题保留独立工单，扩展限制与已确认缺陷分开；当前任务之后仍先按资金/执行风险推进止损保护、结果不确定和恢复检查。
- **观察与验证**：交易所持仓/挂单/成交事实与本地意图/账本分别核实；查不到、检查未运行或证据过期，记录“未知/核查失败”，不显示为零仓位或正常。反向场景先在隔离环境或模拟故障中验证，不为测试制造实盘交易或擅自改变生产状态。
- **每单收口**：codex先选一个具体故障场景，写明触发条件、实际入口、预期业务关系、证据版本/UTC时间窗、异常如何被发现与处理；结论区分“已确认缺陷”“证据不足”“等待真实事件”“限定范围验证通过”。已有能力足够就结束；缺口只开可执行最小工单，未验证不记通过，不无限翻修或重复测到绿。
- **登记与边界**：方向已登记，运行检查尚未执行；见DEC-20261015-01。保留既有13项Q/E/L准则与未完成证据，不另立替代标准。本记录不批准main合入、路径改造、核心风控变更、生产数据库读取、部署/回滚或自动处置；具体动作按AGENTS分别审批。

---

## 🧭 当前生产与基准状态锚点 (System State Anchors)

### 1. 线上生产实盘 (`xnlh-aliyun`)

> **最新文件/服务锚点（codex；2026-10-26 13:41:04 UTC）**：real ad5ec661/PID2855416、ops d8df08e5、dashboard PID2900248、collector5e0768b2/PID2903448；三服务active/Resultsuccess/NRestarts0。13:46:43面板共享资源与配置同主干SHA。仅只读文件与服务，不读生产DB；金融字段不得据此更新。新SHM门禁代码未部署到所查现役路径。完整[收尾核对](../../archive/docs/ENGINEERING_CLOSEOUT_REVIEW_CODEX_20261026.md)。

**以下10-18 OPEN01为历史部署锚点，不代表当前运行版本、池或账户状态。**

- **证据时点**：生产文件/服务由 agy 于 2026-10-18 16:38:00 UTC 部署验证完毕，运行日志至 16:38:46 UTC；账本副本截至 16:35:30 UTC。两类证据分别记录。
- **来源 / SHA**：生产业务来源 99cd4a6f41bf0718b912aa6b79e1d4cbd75f3e9c；运行与磁盘 xnlh-real 均 80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471（大小 8,140,760 字节）；xnlh-ops 为 03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d（8,211,032 字节）；本次发布 xnlh-real 与 xnlh-ops 双产物。
- **服务**：xnlh-real active/MainPID2581079/NRestarts0，启动 2026-10-18 16:35:21 UTC；xnlh-dashboard active；collector active。
- **资金 / 风控**：16:35:30 副本权益/capital 785.76031、peak 805.651642、连亏 0、kill 0、day_start_equity 785.76031、空仓 __FLAT__；20 笔历史成交（最新 2026-09-28 KORU），副本范围无新成交。
- **运行窗口**：本次所读心跳 2026-10-18 16:38:46 UTC（$785.76 / 0 仓 / 0.0% 敞口），五标的 360 bars 同步，广度门禁 CLOSED (ON)，未见 panic/ERROR。
- **换池 / Gate**：CRWV/GME/HIMS/SAMSUNG/SOXL 各 20%；广度门禁 ON/CLOSED（day 2026-10-18、asof 06:00:00 UTC、b_now 11.43%、drop -11.4pp），拦截新入场。交易所实时挂单/持仓未核查（记为未知）。
- **回滚资产**：/opt/xnlh/backup/deploy-open01-20261018-99cd4a6/xnlh-real.bak-20b9bf18（SHA: 20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60，大小 7,972,888 字节）与 xnlh-ops.bak-ff912e77（SHA: ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14，大小 8,209,048 字节，manifest 校验通过）。回滚须用户另行明确授权，同目录 stage 原子恢复，不触碰数据库。
- **历史锚点**：原 10-18 批次部署 20b9bf18/PID2572245 记录保留在 DEC-20261018-02 与 Git 历史；本节采用上述 10-18 OPEN-01 新时点与新 MainPID 2581079。

### 2. 回测基准状态: 正式基线 (已锁定)
- **正式基准**: `+28.58%` (76 笔 / MDD -4.12% / 胜率 63.2% / 获利因子 2.38 / 期末 $642.88)
  - 脚本与命令: `PYTHONPATH=. python quant/scripts/backtest_hl_baseline.py`
  - 参数口径: **Plan C** 策略参数 (3% 硬止损 + 1.5% BE + 0.2% 缓冲 + 1.5% 移动止损 + 8% 止盈 + 3h 超时 + HL VIP0 费率 0.86bps)，策略层入参与实盘 `config.rs` 一致。当前 `presets.calculate_real_params_hash()` 与 Rust `config.calculate_params_hash()` 使用同一 15 字段 SHA256 口径；基准脚本启动时执行 `assert_real_params_hash()` 并输出 `bd92ed9d…`（T-OPS-44）。`presets.build_param_hash` 是另一个回测配置指纹，不能用它代替生产参数签名。上述收益保留为历史正式锚点，当前快照回归结果见 T-BT-04 / T-BT-07，未重新定档；本轮未核对生产启动日志。
  - 对应一致快照锚点 (2026-10-07 05:48 UTC 拉取, 本地 integrity_check 全 OK):
    - `data/alpha_os.db`: `d6d9dc8f9c490c0685e660b2130495199a52c6642d5ad2cb3671659df2176a0c`
    - `data/trading_log.db`: `21b2e5c20f62296310b3bf72ed95429abc0f1ac83589a48009609a114596d2f1`
    - `quant/universe/universe.db`: `e441d3b371748dc778dfc3c0ee34feff5b7eeafa2902856ff3a30083292a2bbf`
  - 对照组实测 (同一快照关门禁 `breadth_gate=False`):
    - 收益回落至 `+24.21%`，MDD 恶化至 `-6.36%` (+2.24pp)，交易数暴增至 `132 笔` (多 56 笔)，胜率降至 56.1% (-7.1pp)，PF 降至 1.76，期末 `$621.07` (净值低 -3.39%，多亏 $21.81)；
    - 分期明细实测: P5~P8 两侧逐笔完全一致 (+15.51%, +4.68%, +1.45%, +4.83%)；多出的 56 笔全落入 P9~P11，三期收益分别为 -2.78% (22笔)、-0.30% (21笔)、-0.33% (13笔)。实证门禁避开的是连续三期阴跌磨损，而非断崖式急跌。
  - 状态: **正式基线，已锁定定档** (2026-10-08 用户确认定档)。
  - 历史旧基线归档: `+21.21% / 138 笔` (含 Mode A 插针洗盘，已退役); `+20.09% / 76 笔` (旧通用费率压制，已纠正); `+23.05% / 102 笔` (旧分库 7 周期产物，不可比已归档)。

### 3. 生产运维查验硬指标
- **日志标记查验**: 出现 `[T-DB-01]`, `[E01 Warning]`, `[SL-Guard] Warning`, `[Equity] WARN` 必须留痕归因。
- **数据连续性判据**: `trading_log.db` 的 `equity` 表相邻时间戳间隔 > 90 秒即为丢点。

---

## 🎯 任务全景与聚焦调度


### 2026-10-16 当前收尾清单（codex）

- [x] `T-CLOSE-20261016-batch` **本批修复与核查统一候选**：`merged_main_0d83c21`（codex汇总，用户批准合入 main@0d83c21；2026-10-16）。汇总efeb5cb模型分派、e212538 Go核查、47b5138路径核查、c50028c方向与经验；统一看板，旧候选无需重复合。模型信号/参数/风控冻结，不修改生产。详见[批次清单与验证](../../archive/docs/SYSTEM_BATCH_20261016.md)。
- [x] `T-CLOSE-20261016-stop-and-gate-combined` **STOP-01与门禁修复统一汇总候选**：`merged_main_e23f5db`（用户已明确批准合入，主干已核实 main@e23f5db；详见[统一验收](../../archive/docs/STOP_GATE_ACCEPTANCE_CODEX_20261016.md)）。按序选入STOP-01（1ef9860/f07a69b/ec38b1d/3a3f2b5/4495734）与门禁修复（07e43e1/a6b3962）；全量门禁 code_check.py --full 实测 13/13 PASS（耗时292.66s，REAL_EXIT_CODE=0），TESTS 403 passed, 6 skipped。
- [x] `T-FIX-20261016-SL-01` **修复订单查询失败后旧SL存活缓存仍压制本地止损**：`deployed_production_verified`（已合入主干 `e23f5db`；于 2026-10-17 04:55:06 UTC **已成功部署生产**并完成前后基线双 SQLite backup 核验，新 MainPID 2548010，运行/磁盘双 SHA 吻合）。
- [x] `T-TEST-20261016-db-date-fixture` **修复快照与归档测试固定日期随时间失效问题**：`merged_main_e23f5db`（提交ec38b1d；2026-10-16）。针对主干继承的测试日期依赖，改用相对当前 UTC 的新/旧时间，远离30天边界；单测 1/1 PASS，xnlh-real 122/122 PASS。
- [x] `T-TEST-20261016-source-fixture-isolation` **隔离源边界测试发现根**：`merged_main_e23f5db`（提交07e43e1；2026-10-16）。增加isolated_discovery_env fixture隔离自动发现环境，消除对本地既有行情库的隐式依赖并保留原断言；定向19/19 PASS，全量门禁 TESTS 403 passed / 6 skipped。
- [x] `T-BT-20261016-rust-gate-context-source` **修复rust_accel门禁上下文遗漏显式行情源**：`merged_main_e23f5db`（提交a6b3962；2026-10-16）。修复run_rust_rolling_backtest显式绑定调用方db_path作为行情与alpha角色；补齐回归用例覆盖三种边界情况；pyo3测试5/5 PASS。
- [x] `T-DEP-20261017-SL01` **STOP-01 生产发布执行与前后基线验证**：`deployed_and_verified`（agy；基线main@e23f5db；2026-10-17 04:55:06 UTC）。用户于 04:48:30 UTC 明确授权“执行部署”：1) 停服前硬断言当前运行/磁盘旧 SHA（`f69dc785...`，PID 2349429）零漂移；2) 远端解压两级哈希核验、同目录 stage、备份旧版、停服 MainPID=0 验证、`mv -T` 原子替换、启动服务；3) 启动后交叉核验服务 active、新 MainPID 2548010、双通道运行/磁盘双 SHA（`123815cb...`）；4) 部署前后各取一次只读 SQLite backup，严格核对账面持仓（`__FLAT__`）、资金/权益（$785.76031）、连亏（0）、熔断（0）、Gate（ON），确认无异常漂移；首周期日志正常，专属临时目录已彻底清理。详见 [DEC-20261017-01](DECISIONS.md#dec-20261017-01-生产发布-e23f5db-核心引擎-xnlh-real-stop-01-部署与前后基线验证登记-执行人-agy)。
- [x] `T-FIX-20261017-STOP02-GO` **修复 Go 对账入口有仓缺止损仍全部匹配的观测缺陷**：`merged_main_8c1aaca`（用户已明确批准“合”，已快进合入 main@8c1aaca；2026-10-17）。落实工单 A 反向核查与全量门禁收据（13/13 PASS，proc_returncode: 0）。
- [x] `T-FIX-20261017-STOP02-RS` **修复 Rust 运维对账入口有仓缺止损仍全部匹配的观测缺陷**：`merged_main_7d5c76f`（用户已明确批准“合入”，已快进合入 main@7d5c76f；2026-10-17）。落实工单 B 反向核查、隔离 CLI 失败保护契约与全量门禁收据（13/13 PASS，proc_returncode: 0，耗时 338.57s vs 日志 338.47s）。
- [x] `T-FIX-20261017-RS-POSITION-INPUT` **源端继承风险：hl-client 持仓解析失败吞错与降级缺失**：`merged_main_0473e81`（用户已明确批准“确认核心变更，合入”，已快进合入 main@0473e81；2026-10-17）。落实输入解析校验、跨轮 DEX 状态机与全量门禁收据（13/13 PASS，proc_returncode: 0，外部耗时 243.90s vs 日志 243.79s）。详见 [RS_POSITION_INPUT_AUDIT_20261017.md](../../archive/docs/RS_POSITION_INPUT_AUDIT_20261017.md)。
- [x] `T-DEP-20261018-BATCH` **已合入修复（Go对账、Rust运维对账、hl-client输入校验）统一发布生产部署与前后基线验证**：`deployed_production_verified`（agy；基于 origin/main@17dd3c4；分支 `agy/T-DEP-20261018-BATCH`；2026-10-18 04:30 UTC）。用户明确回复“是”授权部署（未授权二进制回滚）：1) 停服前硬断言旧运行/磁盘 SHA（real `123815cb...`，PID 2548010；ops `4b13d19b...`）零漂移；2) 远端解压硬核验两级哈希、独立创建备份目录保存旧版与 manifest、准备同目录 755 stage 并验新 SHA；3) 停服确认 inactive 与 MainPID=0，无残留进程；停服瞬间导出第二份只读 backup 本地核验账面持仓 `__FLAT__` 且 0 仓；4) `mv -T` 先替换 ops 后替换 real，每步硬断言新 SHA（ops `ff912e77...`，real `fdac59eb...`）；5) 启动服务，确认 active，新 MainPID 2565941，`/proc/2565941/exe` 与磁盘新 SHA 吻合；参数签名 `bd92ed9d...` 零漂移，独占锁与 10 HIP-3 DEX 汇聚正常，连续产生新鲜心跳；6) 部署后导出第三份只读 backup 下载对比，全量金融基线（$785.76031 / 0 仓 / 连亏 0 / Gate ON）零漂移；7) 专属临时目录彻底清理，备份与本地三份副本完好留存。详见 [DEC-20261018-01](DECISIONS.md#dec-20261018-01-生产发布-17dd3c4-核心引擎-xnlh-real-与运维工具-xnlh-ops-部署与前后基线验证登记-执行人-agy) 与 [T_DEP_20261018_BATCH_PREFLIGHT.md](../../archive/docs/T_DEP_20261018_BATCH_PREFLIGHT.md)。提交独立分支交 codex 集中验收。
- [x] `T-FIX-20261018-STOP03` **撤单结果不确定时的追踪、重试与重启恢复**：`merged_main_426eaa7_deployed_verified`（代码已快进合入 main@426eaa7；于 2026-10-18 09:13:00 UTC 部署上线验证完毕，新 MainPID 2572245，运行/磁盘双 SHA `20b9bf18...` 吻合）。落实 C1 剥离恢复函数节拍、C2 转存原子事务化与失败保护、C3 严格保护约束公共收口与降级隔离，全量发布门禁 13/13 PASS（耗时 378.54s，proc_returncode: 0，TESTS 404 passed / 5 skipped 0 fail）。详见 [STOP03_CANCEL_LIFECYCLE_20261018.md](../../archive/docs/STOP03_CANCEL_LIFECYCLE_20261018.md)、[STOP03_FINAL_ACCEPTANCE_CODEX_20261018.md](../../archive/docs/STOP03_FINAL_ACCEPTANCE_CODEX_20261018.md) 与 [DEC-20261018-02](DECISIONS.md#dec-20261018-02-生产发布-426eaa7-核心引擎-xnlh-real-stop-03-撤单结果不确定追踪重试与重启恢复-部署与前后基线验证登记-执行人-agy)。
- [x] `T-DEP-20261018-STOP03` **STOP-03 生产发布执行与前后基线验证**：`deployed_production_verified`（agy；基于 origin/main@426eaa7；分支 `agy/T-DEP-20261018-STOP03-preflight`；2026-10-18 09:13 UTC）。用户明确回复“执行部署”授权（未授权二进制回滚）：1) 停服前硬断言旧运行/磁盘 SHA（`fdac59eb...`，PID 2565941）零漂移；2) 远端解压硬核验两级哈希、独立创建备份目录保存旧版与 manifest、准备同目录 755 stage 并验新 SHA；3) 停服确认 inactive 与 MainPID=0，无残留进程；停服瞬间导出第二份只读 backup 本地核验账面持仓 `__FLAT__` 且 0 仓；4) `mv -T` 原子替换 real，硬断言新 SHA（`20b9bf18...`）；5) 启动服务，确认 active，新 MainPID 2572245，`/proc/2572245/exe` 与磁盘新 SHA 吻合；参数签名 `bd92ed9d...` 零漂移，独占锁与 10 HIP-3 DEX 汇聚正常，连续产生新鲜心跳；6) 部署后导出第三份只读 backup 下载对比，全量金融基线（$785.76031 / 0 仓 / 连亏 0 / Gate ON / 0 影子单）零漂移；7) 专属临时目录彻底清理，备份与本地三份副本完好留存。详见 [DEC-20261018-02](DECISIONS.md#dec-20261018-02-生产发布-426eaa7-核心引擎-xnlh-real-stop-03-撤单结果不确定追踪重试与重启恢复-部署与前后基线验证登记-执行人-agy) 与 [T_DEP_20261018_STOP03_PREFLIGHT.md](../../archive/docs/T_DEP_20261018_STOP03_PREFLIGHT.md)。
- [x] **T-FIX-20261018-OPEN01**（agy；2026-10-18）：`merged_main_99cd4a6_deployed_accepted`。用户已明确回复“合入”批准，开仓生命周期与未决订单恢复修复已快进合入 main@99cd4a6（全量门禁 13/13 PASS，proc_returncode: 0，耗时 357.84s）；保留 12/13 与 13/13 完整收据；已部署并经 codex 限定验收，部署文档待批准合入。详见 [T_FIX_20261018_OPEN01_REVIEW_REPORT.md](../../archive/docs/T_FIX_20261018_OPEN01_REVIEW_REPORT.md)。
- [x] **T-DEP-20261018-OPEN01**（agy；2026-10-18）：`deployed_production_verified`。用户明确回复“执行部署”授权（未授权二进制回滚）：1) 停服前硬断言旧运行/磁盘 SHA（real `20b9bf18...`，PID 2572245；ops `ff912e77...`）零漂移；2) 远端独立创建备份目录保存旧版与 manifest，同目录 755 stage 并验新 SHA；3) 停服确认 inactive 与 MainPID=0，无残留进程；停服瞬间导出第二份只读 backup 本地核验账面持仓 `__FLAT__` 且 0 仓；4) `mv -T` 依次原子替换 ops 与 real，硬断言新 SHA（ops `03370ad0...`，real `80fb4cf1...`）；5) 启动服务，确认 active，新 MainPID 2581079，`/proc/2581079/exe` 与磁盘新 SHA 吻合；参数签名 `bd92ed9d...` 零漂移，独占锁与 10 HIP-3 DEX 汇聚正常，连续产生新鲜心跳；6) 部署后导出第三份只读 backup 下载对比，全量金融基线（$785.76031 / 0 仓 / 连亏 0 / Gate ON / 0 影子单）零漂移；7) 专属临时目录彻底清理返回 CLEAN，远端备份与本地三份副本完好留存。详见 [DEC-20261018-03](DECISIONS.md#dec-20261018-03-生产发布-99cd4a6-核心引擎-xnlh-real-与运维工具-xnlh-ops-open-01-开仓生命周期与未决订单恢复-部署与前后基线验证登记-执行人-agy) 与 [T_DEP_20261018_OPEN01_PREFLIGHT.md](../../archive/docs/T_DEP_20261018_OPEN01_PREFLIGHT.md)。
- [x] **T-FIX-20261019-MONITOR-01-03**（agy实现/codex验收）：`merged_main_83a74d6_deployed_production_d6141b1f`。业务ec90225已通过全量13/13、数字退出0；独立9项心跳验证，坏状态/异常链接保留现场、原子保存及失败诊断已验。终验Git提交3a3c494；11项skip证据边界保留。详见[实施报告](../../archive/docs/T_FIX_20261019_MONITOR_01_03_REPORT.md)及[当日交接](../../archive/docs/CONTEXT_CLOSEOUT_20261019.md)。
- [x] **T-FIX-20261019-GO-CONFIG-EVIDENCE**（agy实现/codex验收）：`merged_main_bca404a_local_go_and_cloud_assets_updated`。业务cfb3ee9的配置未知状态、缓存失效、双端共用资源与真实Flask兼容已验；全量13/13、数字退出0，独立双端21项。终验Git提交9d6cbf2；2026-10-20已完成本地Go与现役云端Python共享资源发布，详见T-DEP-20261020-MONITOR。详见[当日交接与证据索引](../../archive/docs/CONTEXT_CLOSEOUT_20261019.md)。 2026-10-20：本地Go产物已更新；云端Python共用资源已按本批三文件清单发布，后端app.py未变。
- [x] **T-FIX-20261019-GO-HEARTBEAT**（agy实现/codex验收）：`merged_main_ab3693a_local_binary_installed`。严格日志终态/分块、新旧协议分型、未来时间、响应后时钟及纯内存采集错误传播已验；全量13/13、数字退出0，424passed/6skipped，独立定向通过。终验Git提交2a2c905；6项skip/20项deselected保持未验证。用户批准后已快进合入，实施worktree已移除。详见[实施报告](../../archive/docs/T_FIX_20261019_GO_HEARTBEAT_REPORT.md)及[当日交接](../../archive/docs/CONTEXT_CLOSEOUT_20261019.md)。 2026-10-20：本地Go CLI已原子更新，SHA8f8b96f7、旧版备份已留；不需要向当前云端新装Go服务。
- [x] **T-DEP-20261020-MONITOR**（codex）：`deployed_verified_merged_main_0193871`。来源ab3693a，用户针对三文件发布及前后backup再次回复“允许”后分段执行；ops新SHAd6141b1f、JS95e7296f、HTML5bdc9b9a已上线，旧3件及manifest留/opt/xnlh/backup/monitor-20261020-ab3693a/。仅dashboard重启，新PID2613783；real PID2581079/运行磁盘SHA80fb4cf1、collector PID1755712与NRestarts均未变。08:06/08:09源库mode=ro backup下载后两层摘要/完整性/只读不变性/业务字段比较通过：785.76031/空仓/连亏0/熔断0/Gate ON/未决键0、成交与池不变；08:10自然heartbeat OK，未认证三路HTTP401，零stage残留及远端临时目录精确清理。认证后页面与交易所实时挂单未核、未手动告警/试单/回滚。DEC-20261020-01及[完整清单、时序与收据](../../archive/docs/T_DEP_20261020_MONITOR_PREFLIGHT_CODEX.md)已登记，业务/规则源码不变；该批文档已由用户批准合main@0193871；当前新告警修复候选仍未合入。


- **核对基线**：main=origin/main=4244367，工作区干净，昨晚Parquet身份修复已合；本次未查询生产。仅分类已知事项，后续发现的新风险另立项，不不断追加到旧任务的完成条件中。
- **本批三项处理结果**：未知模型分派已修并验收、待本候选合入；Go配置来源核查已结束，已知手动面板显示缺陷延期；非回测路径限定核查结束，回退/硬编码例外及T-OPS-32总项保留。后两项是有边界的处置结论，不称业务缺陷已修或全系统无风险。本批没有新增待实施的模型/目录重构工单。
- **文档收尾1批**：此前未合方向与经验c50028c已纳入本统一候选，原文档来源可追溯，不再分开合。用户批准后才合main；并非已经合入。
- **证据保留2项**：Q1完整20轮每轮≤25s及全量20次未满足；L3独立环境/release重建未验证。原标准不删，当前不自动开长耗时重跑或安装环境任务。
- **运行观察4组（5个编号）**：OBS16首笔保护、OBS17自然Gate翻转、OBS18成交执行质量、OBS19/24健康降级。不是4个等待修复的bug，按新事件取证；数据库另获授权后仅取backup。
- **历史阻塞1项**：BT02缺历史快照，不拼造证据。**冻结/挂起5组（7个编号）**：SEC01、SEC02、OPS07/06、OPS14、TEST04；不重新启动。
- **后续方向**：本批批准合入后，以仓位止损保护能否发现/处理异常作为下一单，仅离线复用现有测试与模拟交易所；其后才查订单结果不确定及重启恢复。先核查，发现问题另给最小方案，不自动扩成新平台。上方11项是方向库，不是11个已知bug；13项准则继续保留。
- **部署区别**：昨晚离线回测路径/身份修复无本轮部署需要。此前Python xyz适配修复已进仓，尚无本次生产更新证据；是否为现役依赖、何时需要发布，待限定闭包核实后单独报备，不自动部署，也不把未部署等同于线上故障。

- [x] `T-DOC-20261015-review-focus` **统一后续检查焦点与模型接入准备**：`included_in_batch_pending_merge`（codex）。原d05fb4a/c50028c内容已纳入本批：运行检查方向、接口地图与原13项定位；当前只做准备，不启动新模型或平台。旧文档候选不再分别合。
- [x] `T-ARCH-20261015-model-interfaces` **新模型接入边界核查**：`included_in_batch_pending_merge`（codex；原基线36d59e9）。历史接口核查、7项既有用例及未知模型反例保留，非本次新增测试；本批补充未知模型已修待合及Go显示缺陷延期状态。详见[接口地图与历史复现](../../archive/docs/MODEL_INTERFACE_REVIEW_20261015.md)。当前模型冻结，只保存未来维护边界。
- [x] `T-BT-20261015-unknown-model-dispatch` **未知模型分派与同名歧义修复**：`accepted_pending_merge`（codex；agy@a40bb9c，2026-10-16）。独立24项通过与query异常0模型调用探针已验；业务/测试同07f223d，原始全量13/13、399pass/9skip、203.07s、NUMERIC_EXIT_CODE=0及日志SHA核对。缓存二进制/skip范围保留，不升格干净构建证明。模型修复纳入codex/T-CLOSE-20261016-batch统一候选待批准合入；未部署。详见[最终验收及原始日志](../../archive/docs/T_BT_20261015_UNKNOWN_MODEL_DISPATCH.md)、[两轮独立审阅](../../archive/docs/T_BT_20261016_MODEL_DISPATCH_PREREVIEW_CODEX.md)。
- [x] `T-OPS-20261015-engine-config-evidence` **Go配置接口来源与消费者核查**：`review_complete_known_display_defect_deferred`（codex审阅agy@6035f14；2026-10-16；后续主动修复已由 T-FIX-20261019-GO-CONFIG-EVIDENCE 落实）。独立真实Go路由HTTP200复现旧参数，仓内Go内嵌页面确有消费；service模板指向Python，未查实时生产、不能声称零暴露。限定核查结束、当前不改业务，显示缺陷保留；任何正式/手动启用Go面板作运行依据前须接可信来源或显示未知。不新建平台。详见[限定验收与完整探针](../../archive/docs/T_OPS_20261016_ENGINE_CONFIG_EVIDENCE.md)。
- [x] `T-DOC-20261015-review-workflow` **记录工单与审阅经验**：`included_in_batch_pending_merge`（codex）。原816cda1/c50028c协作经验已纳入现有约定及DEC-20261015-02；保留定向→预审→最终门禁→验收，不沿用旧87383bc返工状态，不改变审批边界。
- [x] `T-DOC-20261016-work-queue` **剩余分类与前期记录恢复**：`included_in_batch_pending_merge`（codex；原c50028c）。恢复此前方向/经验并按本批修复/核查结果统一状态；证据保留、真实事件观察、历史阻塞、冻结项各自保留，不把看板空勾都变成工程。


- [x] `T-OPS-32-backtest-source-acceptance` **离线回测指定目录边界限定验收**：`merged_main_0a35148`（codex验收，用户明确批准“合入”并快进合入 main@0a35148）。独立19边界+3关键SQL/Parquet/Rust对账22 passed/37.76s、0skip；另用旧触发条件私有A/B库核查真实Context/Engine/Momentum/Breadth，明确报A/alpha缺失，仅尝试A只读连接，未读B/历史库。code-reviewer静态复核无新增阻塞；直接核对task-86131全量13/13、381pass/10skip、208.93s，保留10项未验证范围。业务源码逐字节同12729fb，测试仅末尾空行规范化且AST一致，另补文档。总体T-OPS-32仍不自动完成；本次用户批准的四条回测范围已验收合入，其他选股/Go/路径计划不扩展。详见[路径报告codex最终验收附录](../../archive/docs/T_OPS_32_BACKTEST_SOURCE_BOUNDARY_20261015.md)。
- [x] `T-BT-20261015-parquet-input-identity` **实验比较核对实际Parquet内容**：`merged_main_4244367`（codex，来源agy@09d217d；2026-10-15 17:11:56 UTC）。六场景独立6 passed/8.96s、原三个缺证据反例修复；最终业务/测试与已验版本一致。原始全量13/13、387pass/10skip、457.39s已核对；日志EXIT_CODE=True不是数值退出码收据，结合脚本退出契约接受。跳过及既有OPS二进制证据边界保留。统一候选已由用户交agy合入main@4244367，未部署。详见[最终验收与完整日志](../../archive/docs/T_BT_20261015_PARQUET_INPUT_IDENTITY.md)及[独立复核](../../archive/docs/T_BT_20261015_PARQUET_PREREVIEW_CODEX.md)。

- [x] `T-VERIFY-20261014-Q1-fast-stability` **快速门禁稳定性与耗时取证**: `original_contract_verified_private_metadata_write_recorded`（codex；2026-10-24源11f2051；以下保留agy历史14440e6证据）。
  - **2026-10-24最终补证（codex）**：固定11f2051，完整20次全量均13/13/直接0，20次快速全部≤25s（最慢11.368s）；原包装器额外4库物理不变断言失败(status=unmet)保留，核查仅私有strategy_config生成时刻变动，不宣称门禁纯读；5个pytest跳过继续保留。详见[当前收口](../../archive/docs/Q1_L3_CLOSEOUT_CODEX_20261024.md)。以下为历史证据，不覆盖本次结果。
  - **证据校准与统计更正（2026-10-14 14:00 UTC）**：按 20 行显示值严格复算标准中位数：外部耗时 `(21.26 + 21.29)/2 = 21.275s`，门禁耗时 `(21.11 + 21.15)/2 = 21.130s`；最小 18.59s、P95 最近秩 22.82s、最大 45.30s 保持；
  - **达标范围分开声明**：20 轮退出码 0、9 PASS/4 SKIP、59 个核心单测全通；但完整 20 轮“每轮 ≤25s”**未满足**（首轮 45.30s）；后 19 轮热态满足（18.59s ~ 22.82s）；P95 达标不能替代每轮达标；全量 13/13 连续 20 次未验证，原缺口继续保留；
  - **副作用与归因收窄**：仅证明两份私有数据库快照（`alpha_os.db` 111MB，`universe.db` 4.6MB）哈希全程未变，不宣称整个门禁无写副作用；Go 耗时首轮 26.83s 与次轮 4.43s 的差异归因于“冷编译”标为工程推断；
  - **路径衔接说明**：探针阶段初始 `/tmp` 目录已失效，正式测量数据路径固定在当前 worktree 受控目录；
  - 报告归档：完整数据见 [Q1快速门禁稳定性与耗时测量报告](../../archive/docs/Q1_FAST_STABILITY_20261014.md)。
  - **codex审阅（2026-10-14 14:03:16 UTC）**：对象8808f18；逐轮表与首版一致、统计复算匹配，后19轮中位21.26秒。当前两源SHA与报告匹配，只读私有backup重建另留收据；alpha副本复建匹配，universe本次副本物理SHA不同、未归因且未全表对照，保留历史指纹；历史原始日志已清，不冒称独立复核20轮全部输出或命中路径。修临时目录消失的未证实归因及物理指纹说明，保留未满足项；本单证据整理结束。统一候选codex/T-VERIFY-20261014-Q1-acceptance仅两Markdown待批准；不重测、不优化、不连生产。

- [x] `T-VERIFY-20261014-L3` **独立环境构建与行为对照证据**: `independent_userspace_release_behavior_verified`（codex；2026-10-24源98a1a8e；以下保留agy历史14440e6证据）。
  - **同机构建与有限对照（2026-10-14 13:00 UTC）**：在同一 WSL 中通过两个独立 Git 导出目录完成 dev profile 干净重建；Cargo.lock SHA256 (`dcc03ca5...`) 与两 main.rs 源码 SHA 匹配，产物大小相同（227,558,856 与 28,363,064 字节）。
  - **二进制差异说明**：两构建 SHA256 不同，观察到嵌入绝对路径差异，但未作全部二进制差异归因；本次未验证生产 release profile。
  - **行为对照与归一化**：xnlh-real --dry-run --once 退出码均为 0，参数签名 (`bd92ed9d...`) 与配置基线完全一致；按声明白名单（时间戳、PID、临时路径、HashSet 成员次序）归一化后控制流一致。
  - **Fixture 回放留底与范围**：归档 70 根确定性 K 线生成脚本 (SQLite SHA256: `86f6106f...`) 与完整命令；两产物 backtest-cli 退出码均为 0，终端汇总显示值（1 笔、胜率 100%、PF 99.00、MDD -0.83%、净收益 +9.53%）完全一致，仅耗时微秒级差异；不升格为完整逐交易/净值曲线的高精度一致性证明。
  - **2026-10-24最终补证（codex）**：固定98a1a8e，宿主/官方Ubuntu Base私有rootfs独立系统库与空target，锁定依赖/编译器、禁网release重建成功；16笔多空/480bar完整交易、费用/信号/曲线精确一致，dry-run一致。共享WSL内核；非二进制字节可复现或实盘发单证明。详见[当前收口](../../archive/docs/Q1_L3_CLOSEOUT_CODEX_20261024.md)。以下独立环境缺口为历史状态，已由本次用户空间验证补齐。
  - **独立环境缺口登记**：A/B 共享 WSL 主机与工具链，env -i 不能替代独立干净环境；WSL 缺容器引擎且不擅自扩建，原 L3 独立环境标准保留，缺口继续登记，未完成独立环境验证前不打勾。详见 [L3同机构建与有限离线行为对照报告](../../archive/docs/L3_CLEAN_BUILD_VERIFICATION_20261014.md)。
  - **codex审阅（2026-10-14 13:14:01 UTC）**：对象bdc9d9d；归档Python在私有目录重新生成70行fixture，物理SHA与86f6106f…一致，逻辑输入SHA另留收据。仅输入复现，未重新构建/回放；原工具链/源SHA核对匹配。两Markdown统一候选codex/T-VERIFY-20261014-L3-acceptance待批准合入；本轮部分证据整理结束，L3全目标保持未完成，Q1下一张，不安装新组件或重复构建。

- [x] `T-VERIFY-20261014-Q3` **五条风控边界突变验证**: `merged_main_14440e6`（agy执行、codex审阅；返工c83ebce；基线origin/main@2e94b09）。
  - 授权 / 返工：依据 codex 审阅意见（`codex/T-VERIFY-20261014-Q3-review@1a8cfa0`）完成证据校准与边界收窄；只做离线验证与证据登记，不修改业务代码，不部署，不连接生产。
  - 五项实测与杀死测试：
    1. 日损 5% (`DAILY_LOSS_LIMIT = 0.05`，`breaker.rs:469`)：`>=` 突变为 `>`，由 `breaker::tests::test_daily_loss_limit_reverse_and_boundary` 杀死（退出码 101，`breaker.rs:1677` 捕获 5.0% 临界拦截）；
    2. 最大回撤 10% (`MAX_DRAWDOWN_LIMIT = 0.10`，`breaker.rs:457`)：旁路熔断条件，由 `breaker::tests::test_mdd_trip_uses_persisted_peak` 杀死（退出码 101，`breaker.rs:1604` 捕获 10.08% 回撤未熔断；未覆盖 10.00% 绝对等号边界）；
    3. 连续亏损 6 次 (`CONSECUTIVE_LOSS_LIMIT = 6`，`breaker.rs:480`)：`>=` 突变为 `>`，由 `breaker::tests::test_consecutive_trip_and_persistence` 杀死（退出码 101，`breaker.rs:1576` 捕获 6 连亏未熔断）；
    4. 单标的仓位上限 20% (`WEIGHT_PER_ASSET = 0.20`，`config.rs:20`)：突变为 `0.25`，由 `engine::tests::test_risk_boundary_weight_per_asset_and_max_positions` 杀死（退出码 101，`engine.rs:4780` 捕获常量不符；验证 20% 资金权重与 2.0x 杠杆下 40% 名义敞口契约及 5 仓容量限制，未调用真实下单网络链路）；
    5. 持仓超时 3h (`MAX_HOLD_HOURS = 3`，`crates/sltp-engine/src/lib.rs:1286`)：`>=` 突变为 `>`，由 `engine::tests::test_max_hold_hours_timeout_exit_boundary` 杀死（退出码 101，`engine.rs:4856` 捕获 3h 未平仓；仅测试多单与整数小时，空单超时出场分支未突变）。
  - 验证规程与闭环：五项均在隔离 worktree 中执行“基准PASS(0) -> 最小突变 -> 突变杀死(101) -> 恢复一致(SHA256匹配) -> 复测PASS(0)”，业务代码 0 变更，未操作生产。
  - 报告归档：完整真实 git diff、代码位置、断言行号与收窄边界见 [Q3风控边界突变验证报告](../../archive/docs/Q3_MUTATION_VERIFICATION_20261014.md)。
  - **codex审阅（2026-10-14 12:12:17 UTC）**：三个源SHA与五组突变Git对象哈希、hunk及目标断言一致；主干协作段保留，最终业务差分为空。执行结果来自agy报告，codex未复跑cargo；限定五个代表突变，不升格全链路证明。统一文档候选codex/T-VERIFY-20261014-Q3-acceptance补上[原返工审阅](../../archive/docs/Q3_MUTATION_REVIEW_20261014.md)，待批准合入；L3下一张。

- [x] `T-CLOSE-20261014` **工作尾项与旧记录收尾**: `merged_main_66259b0`（codex；原分支codex/T-CLOSE-20261014-system-tail；基点origin/main@28f405b）。
  - 登记2026-10-14 01:10:18 UTC；用户明确“这些工作收尾”，授权本地整理、既有补丁验证、完成工作区清理及计划准备。主干合入、三个Python文件补部署/面板重启、符号/路径改造分别按既有规则取得具体批准；不将广义收尾视为旧生产授权扩展。
  - 范围：完整审核报告归档；更正已合/已部署与历史待办口径；核验三个现役Python差异补发布；核查T-BT-02现存证据/T-OBS-26现有性能证据；整理T-OPS-32调用闭包与最小变更计划；保留真实事件观察和缺证据状态。
  - 临时证据：scratch/closeout-20261014/。业务源文件不改，不新增研究或服务；已完成worktree先确认无未提交内容/活动进程，并保存其独有收据后再注销。远程追溯分支保留，不强推或覆盖。
  - **收尾结果**：完整历史审核归档；旧部署/已合状态校准；三个已结束worktree收据保存后注销。四模块定向20通过、三源码AST/固定commit字节一致、模拟429及SQLite实效核验。T-OBS-26不追加优化；T-BT-02历史证据阻塞；T-OPS-32计划待确认。详见[尾项结论与最小计划](../../archive/docs/SYSTEM_CLOSEOUT_20261014.md)。上述04:50历史结论后文档已合main66259b0，三Python补发布及验收已完成，最新状态见T-DEP-20261014-PY。

- [x] `T-DEP-20261014-PY` **三份现役Python补发布**: `deployed_accepted_docs_merged_50edd10`（agy执行、codex独立验收；固定源码28f405b；部署证据已合main@50edd10）。
  - 仅 feed_watch.py、trading/db.py、trading/pool_bridge.py；候选/现场旧 SHA、gzip 与 tar SHA、验证、原件备份、回滚与不变范围均在[补发布候选](../../archive/docs/SYSTEM_CLOSEOUT_20261014.md)。
  - **接手与返工（2026-10-14 07:09:25 UTC）**：codex 完成预检清单 25 项隔离验证与脚本修正。
  - **授权执行与部署后验收（2026-10-14 07:27:04 UTC）**：用户会话明确回复“执行”，agy 基于 origin/main@66259b0 创建独立分支 agy/T-DEP-20261014-PY-execute 分段执行。Step 0~5 退出码全 0。三源文件从旧 SHA 原子替换为新 SHA（5688ed34…, cc31ed92…, c94569fbc8…），AST 验证通过；原件与基线/manifest 备份至 `/opt/xnlh/backup/T-CLOSE-20261014-python/`；仅重启 dashboard（新 MainPID 2358253，07:26:15 UTC active），real（PID 2349429）与 collector（PID 1755712）未重启、运行 Rust SHA 保持一致；日志心跳新鲜无异常，面板 5002 未认证 401 通过；/tmp 暂存清理完毕。未读取生产数据库，未改 Gate，未合入 main。详见[部署执行与验收记录](../../archive/docs/T_DEP_20261014_PY_PREFLIGHT_AGY.md)。
  - **codex独立验收（2026-10-14 08:34:34 UTC）**：agy@739c5c11b0274a3715366b246f54305c56948c6d；三源码/三原件备份/两备份JSON匹配，real与collector状态/启动/SHA保持，dashboard新启动，401及暂存清理通过。心跳07:23:04–08:34:11最大34s，08:00已同步五标的行情，Gate日志day10-14仍ON。不读生产库，不写生产，未证明自然恢复开仓或429实效。本候选codex/T-DEP-20261014-PY-acceptance-final统一纳入原取证、返工和部署记录，旧分支保留，合入后无需重复合旧文档分支。


- [x] `T-AUD-20261013` **八块审核与历史报告归档**: `review_complete_report_restored_main_66259b0`。
  - 历史报告来自review-rework@1c71502，已收十五项确认问题及未验证边界；修复状态以T-AUD-01/02/03和T-DEP为准，不重新导入旧queued看板。见[完整历史审核](../../archive/docs/SYSTEM_AUDIT_20261013.md)。

- [x] T-AUD-04 **T-AUD-03与omp页面撤除联合验收及顺序合入**: merged_joint_tree_277b1ba（执行codex；分支codex/T-AUD-04-joint-verification）。
  - **具体授权**: 用户明确“验证完成后你告诉他合入，你自己也合入确定好顺序”；登记2026-10-13 16:11:37 UTC。已报备3173a50核心/CLAUDE候选与b692d62页面撤除范围；授权验证后的main快进合入，不包含部署、生产写入或Gate恢复。
  - **顺序**: 先验证3173a50 + omp b692d62业务差分；通过后codex先快进合入3173a50，再通知omp基于新主干整理自己的页面分支、保留双方看板记录后快进合入。最终业务树必须与联合验证树一致。
  - **共享输入**: 全量门禁只用独立SQLite副本；原库与其他worktree不改。两份单分支门禁不能代替联合门禁。
  - **联合验证**: 13/13 PASS（564.10s），Python367 passed/3 skipped；信号0 discrepancies，OPS parity、Go、集成均通过。验证对象afd5a9b；合并omp原始提交后对象277b1ba与其完整文件树完全相同（git diff --exit-code为空）。
  - **合入事实与状态口径**: codex已先将3173a50显式快进推送main并同步本地；omp原始b692d62提交历史已合进联合对象277b1ba。此记录随联合候选快进main生效，推送未成功前不记整个联合候选main完成；最终SHA以Git及scratch/T-AUD-04-receipts/merge-receipt.json为准。
  - **给omp的交接**: 由codex按用户授权统一完成第二步，保留omp原始提交历史；不再重复推送main，不在旧基点重做业务改动。后续fetch同步新主干并清理已完成worktree。Collab无活动连接，通知登记在本看板，不声称已送达现有CLI会话。
  - **边界**: 未部署、未重启、未读写生产库、未改变Gate。上轮本地账本指纹漂移仍未归因；本轮原四输入指纹 全部保持。详细记录见[联合验证记录](../../archive/docs/T_AUD_04_JOINT_VERIFICATION.md)。


- [x] `T-AUD-03` **剩余九项审核问题修复**: `merged_main_3173a50`（实施 codex；分支 `codex/T-AUD-03-risk-and-remaining-fixes`；基点 `a32e5004003ce2b0e331c1b820a2f5fa1fea4b6e`）。
  - **授权 / 开工**: 2026-10-13 14:51:34 UTC；用户明确按分工继续，并要求今晚推进剩余问题。codex负责 F01/F02/F03/F04/F09/F10/F13/F14/F15；omp独立负责实验页面，不共享引擎/运维控制文件。
  - **边界**: 本地隔离复现、修复、回归及最终全量门禁；不改参数/阈值、不操作生产、不恢复Gate。F04先澄清环境实体/权限，不拔链或改路径；规则文件候选单独展示diff。核心diff、main合入和部署仍分别待批准。
  - **已有六项**: F05/F06/F07/F08/F11/F12已按用户批准合入main@a32e500，未部署；状态回写分支667c9fb仍待合。
  - **最终验证**: 全量13/13（93.27s），Python375 passed/3 skipped；Rust最后113 passed、workspace/fmt/clippy通过；信号0差异、OPS与Go门禁通过。最初12/13的概览缺快照异常已修成明确未知，并保留失败证据。
  - **子工单**: F01/F02/F03/F04/F09/F10/F13/F14/F15均merged_main_3173a50；F04仅实体/权限口径澄清，T-OPS-32符号工程未实施。候选未部署，生产状态不写成已修。
  - **输入核查限制**: alpha/experiments/universe原指纹未变；根账本物理指纹在并行期间变化，交易仍20笔、权益最新10-07，归因未定。回归写入在codex私有副本；不宣称四库全不变、不擅自恢复。见归档证据。
  - **交付**: [逐项修复、证据与限制](../../archive/docs/T_AUD_03_REMAINING_FIXES_20261013.md)；核心与CLAUDE diff分别留底，用户本轮已明确批准验证后的合入；已合main@3173a50。本候选同步前批合入状态，可替代单独再合667c9fb纯状态分支；不删除旧分支。


- [x] T-AUD-02 **门禁网络与数据库输入隔离（F05/F06）**: merged_main_a32e500（实施/验收 codex；分支 codex/T-AUD-02-gate-isolation；基点 origin/main=0a292bae26dcf08235f8fe785426402eadb5fcfe）。
  - **授权 / 登记**: 用户本轮明确要求继续修复、推进验收；登记时点 2026-10-13 13:52:27 UTC。分支由最新远程main创建，再重放codex自己的T-AUD-01提交为0a371aa，保留四项核心修复；不包含main合入或生产操作授权。
  - **F05**: Go对账保留公开RunReconcile入口与只读客户端；内部事实读取依赖可注入，单测固定账户事实并验证错误原因传播，不再向真实交易所请求。20次定向重复通过，Go全包测试通过。
  - **F06**: 模块级fixture从只读源backup到测试私有库；主回归沿用全部原收益、笔数、回撤、胜率与门禁断言，确认通过后登记实际评估行/已消费K线内容签名02940db6…。保留回测输出的原文件指纹审计记录；测试不再把SQLite物理布局指纹当作策略输入身份。新增反向断言证明K线/评估内容变化会改签名，文件路径/物理布局变化不会。
  - **最终验证 (2026-10-13 14:12:30 UTC)**: 全量13/13 PASS（455.50s），Python346 passed/3 skipped；定向模块5 passed、Go对账20次通过及全包/vet通过；Rust四项修复的102+11+3用例、fmt/clippy、双端对账结果保持。六项修复待用户批准核心diff及main合入，未部署。详细记录：[T-AUD-02](../../archive/docs/T_AUD_02_GATE_ISOLATION_20261013.md)。
  - **合入事实**: 用户已批准并于2026-10-13 14:27:23 UTC快进合入main@a32e500；未部署。上文“待批准”为14:12历史验证时点，本条为后续合入状态。
  - **输入边界**: 实盘策略与风控参数不变；测试仍需要离线历史数据，输入内容改变须失败，不自动调整黄金收益断言。旧全量11/13保留为历史失败证据；中断那轮不当作验收记录。


- [x] `T-AUD-01` **第一批持仓保护修复**: `merged_main_a32e500`（实施/验收 `codex`；分支 `codex/T-AUD-01-position-protection`；基点 `0a292bae26dcf08235f8fe785426402eadb5fcfe`）。
  - **开工 / 授权**: 2026-10-13 10:53:21 UTC；用户明确“那现在开始着手吧？”及中断后“继续”，授权本地四项修复；不含main合入、部署、重启、门禁重置或生产写入。
  - **子工单实施状态**: `T-AUD-F07/F08/F11/F12` 均 `merged_main_a32e500`，实施者codex、共享同一引擎分支避免并改。审核队列先前的queued状态为登记时点；以本工单实际实施状态为准。“其余11项未开工”为当时记录；其中F05/F06随后在T-AUD-02合入，剩余九项本轮见T-AUD-03。
  - **边界 / 验证计划**: 正式回归先复现四个失败，再修止损归属/方向/覆盖数量、三入口降级裁定、拒单后的可信零仓确认、循环内持仓名额。阈值/策略参数保持；定向Rust测试、clippy/fmt/契约及主干候选全量门禁；先人工核对副作用与陈旧产物。
  - **审批**: engine/hl-client属核心下单和仓位路径，交付时单独展示核心diff供批准；本地修复不自动合入或部署。今晚T-OPS-46取证按既定范围优先。
  - **验证 / 断点 (2026-10-13 13:01:02 UTC)**: 四个原始回归先0 passed/4 failed，修复后引擎102 + hl-client 11单元/3接口通过；fmt/clippy通过，契约实盘ERROR0/WARN13；release重建后的信号对账0 discrepancies、OPS对账及集成通过。全量门禁11/13（554.23s），Python344 passed/3 skipped/1 failed；失败已独立复现为F06 universe快照指纹漂移及F05 Go网络单测超时，未调收益/指纹断言。合入仍阻塞，不报备成可合入候选。
  - **交付与限制**: 四项修复及待确认订单名额限制、原止损查询失败缓存策略、真实交易端未验证范围见 [归档修复记录](../../archive/docs/T_AUD_01_POSITION_PROTECTION_20261013.md)。该批核心diff已按用户批准合入a32e500；其余问题后续状态见T-AUD-02/T-AUD-03。
  - **T-OPS-46新证据**: 前置四库副本11:46:54–11:47:00 UTC已校验，原池5标的各20%、last_rotation_date=09-29、0持仓、Gate ON；账本窗口10-12 11:46:54至10-13 11:46:24，最大间隔35s、>90s为0。压缩超时后续传的是同一组副本。用户报告换股完成，日志已见轮换Done；12:45的GME陈旧提示早于13:00加载，整点后仍须验收，不强制换池或复位门禁。

- [x] `T-DOC-37` **现役上下文与文档状态校准**: `merged_main_e32b3af`（执行: `codex`; 分支 `codex/T-DOC-37-context-calibration`; 基点 `origin/main=8691641`）
  - **登记 / 授权**: 2026-10-12 11:19 UTC；用户明确要求“那你规划一下吧，文档这类轻活你干就可以了”。登记时授权分支内文档修改，主干合入仍待单独批准。
  - **合入核对 (2026-10-12 12:13 UTC)**: 规则文件 diff 单独展示后，用户本轮明确回复“合入”。核对候选唯一提交为 `e32b3af6e7a51ebcb36d0d4d4ac98d54aa2f77e9`，六份文档 `28+/19−`，`git diff --check` 通过；以批准的完整 SHA 显式快进推送 `refs/heads/main`，再 `git fetch origin` / `git merge --ff-only origin/main` 同步本地。终态 `main=origin/main=e32b3af`，工作树干净；状态回写另在 `codex/T-DOC-37-merge-status` 分支提交，未在本地 main 开发或提交。
  - **计划 / 范围**: 校准 `AGENTS.md`、`CLAUDE.md`、根 `README.md`、`quant/scripts/README.md`、本看板与 `DECISIONS.md` 六份现有文档。补齐全量门禁 `--full`；回写 T-DOC-36 / T-BT-07 已合入状态；更正 L2 签名说明，保留历史收益与开发记录。
  - **验证 (2026-10-12 11:26 UTC)**: 已对照门禁源码的默认快速 / `--full` 分支、L2 两端签名定义与基准入口、已合入提交的主干祖先关系；检查 20 项文档地图及研究规格例外索引、本地链接目标、代码围栏、19 项脚本职责清单与 `git diff --check`。仅六份既有 Markdown 有改动；`AGENTS.md` 只补 `--full`，权限护栏未变；历史正式收益行原样保留。纯文档未跑代码门禁。
  - **状态回写候选**: 本工单包含 `omp/T-BT-07-merge-status@a07a7c5` 的业务状态回写；该候选的 `18:10 UTC` 在本轮核查时尚未到达，不沿用，也不把提交时间当作合入发生时间。改用本轮实际 UTC 核查时点，本候选合入后无需重复合入这两行状态候选；远程分支保留，未删除。
  - **边界**: 不新增文档、不搬目录、不改业务代码与数据库、不连接生产。规则文件 diff 已单独展示并获本轮明确批准；状态回写候选不追加到本次已批准的主干提交。

- [x] `T-DOC-36` **明确用户批准后的主干快进推送**: `merged_main_1ce3568`（执行: `codex`; 分支 `codex/T-DOC-36-approved-fast-forward-merge`）
  - **登记时间**: 2026-10-12 05:08 UTC；用户在本会话选择“那就原先的呗”。登记时分支基于 `origin/main=b212926`，准备永久规则候选及相关状态记录。
  - **范围**: 仅调整 `AGENTS.md` §3 Never 1：已验收、已报备并得到用户明确批准的分支或提交，允许显式快进推送 `refs/heads/main`；保留逐次批准，禁止强推、主干开发和主干提交。其余生产、风控、规则文件审批及验证要求不变。
  - **验证 / 审批**: 纯文档，已检查内容、排版与 `git diff --check`，未跑全量门禁。规则 diff 单独展示后，用户明确回复“合”；来源提交 `1ce35682a59cf56fbb8a9cad6178f4820d786225`。T-DOC-37 于 2026-10-12 11:19 UTC 核对该提交已包含在 `origin/main=8691641`，没有新增合入授权或生产授权。

- [x] `T-BT-07` **回测 Agent 调用收口与目录整理计划**: `merged_main_8691641`（执行: `omp`; 分支 `omp/T-BT-07-backtest-entry`）
  - **状态核对 (2026-10-12 11:19 UTC, codex)**: 用户已报告合入完成；本轮 `git fetch origin` 后，本地 `main` 与 `origin/main` 均为 `8691641e09e00a7d31a2e61bb23c481ae2560d87`。以下保留原开发与验收过程记录；该核查时点不冒称合入发生时点。面板撤除、`export_to_parquet.py` 去留评估与目录搬迁未在本工单执行。
  - **授权**: 用户要求"回测 Agent 调用收口与目录整理计划"; 不新增功能、不操作生产。
  - **动因**: 回测主入口早已存在 (`run_modular_backtest.py`, 支持运行/保存/列举/比较), 但调用文档仍指向不存在的 `backtest_cli.py`, 脚本职责矩阵漏了现役主入口, 且 CLI 的列举/比较模式用**可写**方式初始化实验库。
  - **修复 1 — CLI 查询模式只读化**: `--list` / `--compare` / `--compare-baseline` 原先走 `ExperimentStore(args.experiment_db)` (可写), 触发 `_init_db()` 的 mkdir + CREATE TABLE + ALTER。实测库不存在时一次 `--list` 会凭空造出 28672 字节的空台账 (3 张表), `--compare` 同样。已改为 `_query_store()`: `read_only=True` + 库不存在时明确报错并 `SystemExit(2)`。运行模式 (无查询 flag) 仍可正常落库。
  - **修复 2 — 文档**: 重写 `quant/backtest/README.md`: 主入口与各入口分工、参数全表 (算子/回测设定/门禁刷新/数据路径/输出/查询)、数据路径与输出、实验查询与比较 (含可比性规则与旧记录局限)、需 Python API 的 7 项能力 (附示例)、9 类常见错误及处理。删掉失效的 `backtest_cli.py --symbol SNDK` 命令, 给出替代用法 `--universe static --symbols <CODE> --pool 1`。更新 `quant/scripts/README.md` 职责矩阵, 把 `run_modular_backtest.py` 标为**现役主入口**并说明查询模式只读边界。**未新增说明文档** (沿用既有两篇)。
  - **验证 3 — 只按文档走通全流程** (未写任何临时回测脚本): ① 主入口默认路径跑一次回测 -> `+26.95% / 96 笔 / MDD -4.26%` (与 TASK_BOARD 记录的当前快照回归数字一致, 证明文档可复现); ② `--list` 列出 3 条; ③ `--list --tag-filter bt07` 精确过滤; ④ `--compare` 新旧两条 -> 明确"输入、代码或时间口径不同/缺少签名; 差值仅供查看, 不能直接归因于策略改进"; ⑤ `--compare-baseline` 与官方 Plan C 穿透对比; ⑥ `--universe static --symbols XYZ-ARM --pool 1` 单标的替代用法跑通; ⑦ 指向不存在台账的 `--list` 报错退出码 2 且**未建库**。
  - **测试**: 新增 `quant/tests/test_backtest_entry_readonly.py` **11 passed** — 四种查询模式均不建库、旧 schema 库不被 ALTER、记录不存在时明确报错且不改库、运行模式仍可写、文档不含失效命令式引用、职责矩阵含主入口、README 覆盖必需章节。
  - **目录清点 (在役 / 归档候选, 附引用证据)**:
    - `quant/backtest/` 下 18 个 `.py` **全部在役**, 每个都有 ≥2 处代码引用 (`presets.py` 22、`engine.py` 14、`pipeline/engine.py` 14、`base.py` 7、`portfolio_engine.py` 4、其余 2~4)。**无孤儿候选**。
    - `quant/scripts/export_to_parquet.py` — **归档候选**: 全仓 (quant/ quant-rs/ quant-go/ README) 检索 `export_to_parquet` 仅命中其自身 docstring 与 `scratch/` 清点笔记, **零代码引用**; 也未出现在 `quant/scripts/README.md` 职责矩阵。它依赖的 `DuckDBCatalog` (`quant/backtest/adapter/duckdb_catalog.py`) 另有 2 处在役引用, **撤它不影响在役代码**。建议移入 `archive/scripts/`, 但**本轮不搬不删**。
    - 回测脚本在役清单: `run_modular_backtest.py` (主入口, 3 引用)、`backtest_hl_baseline.py` (正式基线来源, 4 引用)、`compare_trades.py` (2)、`compare_rust_py.py` (7)。
  - **实验页新增代码撤除计划 (T-BT-06 引入, 方向已调整, 本轮只列计划不动手)**:
    - 用户明确"把这件事推进成给你操作的面板, 方向偏了"; 要的是 **agent 有固定入口、随手能跑完整回测**, 人通过清楚的目录和说明掌握系统。故实验页应撤除, 但**后端修复必须保留**。
    - **保留 (后端修复, 与页面无关)**: `quant/backtest/pipeline/storage.py` 的 `read_only=True` 模式 + `_reject_if_read_only()` 守卫 + `list_experiments` 增选 `config_json`; `quant/scripts/run_modular_backtest.py` 的 `_query_store()` 只读查询。这些正是本工单修复 1 的基础。
    - **撤除候选 (纯页面)**: `quant/dashboard/experiment_gaps.py` (95 行)、`quant/dashboard/templates/experiments.html` (492 行)、`quant/dashboard/app.py` 中实验相关段 (约 31 行: `DB_EXPERIMENTS`、`_experiment_store`、3 个路由)、`quant/tests/test_experiment_page_readonly.py` (200 行)。
    - **撤除顺序建议**: ① 先把 `test_experiment_page_readonly.py` 里与"只读守卫/查询边界"相关的用例并入 `test_backtest_entry_readonly.py`; ② 删 3 个路由 + `_experiment_store` + `DB_EXPERIMENTS` + 模板 + `experiment_gaps.py`; ③ 评估 `app.py` 为 import `quant.*` 而加的仓库根 `sys.path` 是否还有其他需要, 无则一并回退; ④ 跑全量门禁确认原有监控功能 (`/`、`/api/*`) 不受影响。
    - **明确不做**: 搬目录、删文件、改 import 路径 — 等用户批准撤除计划后再单独开工。
  - **二轮返工 (2026-10-12, 用户复核发现 3 项验收漏项, 已全部修复并复测)**:
    1. **Python API 文档示例跑不通**: 清除 `PYTHONPATH` 后按 README 导入报 `No module named 'config'` — 因为 `quant/config/__init__.py` 有 `from config.settings import *`, 要求 `quant/` 自身也在 `sys.path` 上, 只加仓库根不够。README 示例已改为两行引导 (`sys.path.insert(0, '.')` + `sys.path.insert(0, 'quant')`) 并注明原因; **已实际执行完整示例** (非仅验证导入): 清空 `PYTHONPATH` 后跑通 `PipelineBacktestEngine(... exit=GenericSLTPExitOperator(backend='rust')).run()` + 落库, 得到 `EXP-20261012-065844-b5bc3b6c…` / `+21.15%` / 96 笔 / 7 期 / 1572 曲线点 / `backend: rust` / config 三键齐备。常见错误表补了 `No module named 'config'` 与旧库缺列两条。
    2. **旧库测试查错了数据库**: 原 `test_query_modes_do_not_migrate_existing_db` 建了 `legacy.db` 却通过 `_run_cli(tmp_path, ...)` 查固定的 `q.db`, 早早走"台账不存在"分支退出, **从没碰过待测库**, 断言 vacuously 通过。已删除该测试, 新建 `quant/tests/test_backtest_legacy_db_readonly.py` (**5 passed**) 正确覆盖, 并实测确认真实契约: `--list` 的 SQL 显式选 `tags`/`config_json`, 旧库无这些列 -> `OperationalError: no such column: tags`; 只读模式**不补列** (那会改写库), 契约是"明确报错且不改库"; 而 `--compare` 走 `SELECT *` 不依赖 `tags`, 旧库上**能**工作并因 `config_json` 为空对象而正确给出 `comparable=False` ("缺少签名")。测试用 md5+mtime_ns+size+schema+行数五重快照断言库完全不变, 并断言只读连接不产生 `-wal`/`-shm` 旁文件。
    3. **缺自定义因子的完整验收**: 新增 `quant/tests/test_custom_factor_acceptance.py` (**6 passed**), 用一个简单诚实的 MA 方向因子 (N=12 根收盘价均值交叉, 固定 2% 止损, 不追求赚钱) 经 `CustomSignalOperator` 接入现有引擎, 验证五项: **A** 产生真实成交 (非空跑, 字段齐全); **B** 前视免疫 — 追加 100 根人为剧烈变动的未来数据后, 过去 ≥380 行信号逐行不变; **C** 费用与净值核算 — 手工复核四条恒等式 (`total_ret_pct` 与 `final/initial` 一致、曲线首末与汇总一致、`mdd_pct` 等于曲线最小回撤、每笔资金收益方向与 pnl 一致) + 费率参数确实非零; **D** 可落库 — config 三键齐备、算子名反映自定义因子、含数据指纹、曲线与交易明细落库; **E** 同配置复跑一致 — 收益/净值/MDD/交易数全同、曲线逐点一致、交易逐行一致、`compare()` 判 `comparable=True` 且 diff 为 0。
    - **接入引擎的三个坑 (已写进测试注释, 供后续因子参考)**: ① 引擎调用信号算子前已把 ts 转字符串 (`pipeline/engine.py:224`), 随后 `set_index('ts')` 与 `pd.Timestamp` 比较 — 算子必须把 ts 转回 **tz-aware** datetime, 否则抛 `TypeError: '>=' not supported between 'str' and 'Timestamp'`; ② 用 `.values` 会丢时区变 naive, 同样报错, 必须保留 Series; ③ 输出必须**保留原始 OHLC 列** — 出场算子要读 open/high/low/close 撮合, 只返回 signal/sl_price 会 `KeyError: 'open'`。
  - **三轮返工 (2026-10-12, codex 复核发现自定义因子样例的止损方向错误, 已修复)**:
    1. **`_ma_factor` 止损方向反了**: 原写法 `sl = df['close'] * 0.98` 对多空**都用** entry 下方 2%。空单止损必须在 entry **上方**, 否则方向错误。已改为 `sl = df['close'] * (1.0 - STOP_PCT * signal)` — 多单 `*0.98`、空单 `*1.02`、FLAT `*1.0`。
    2. **旧样例不能证明多空都已验收**: codex 实测"有空信号但成交全是多单"。已复现确认: 真实行情窗口 2026-06-23~07-07 下 261 笔成交**全部是多单, 0 笔空单** — 所以旧测试从未走过空单路径, 方向错误因此被掩盖。
    3. **根因 (引擎开盘跳空守卫)**: `SLTPEngine` (`quant/backtest/engine.py:352-356`) 开仓前检查 `if new_sig == -1 and o >= pre_sl: skip`。空单止损被设在 entry 下方时 `o >= pre_sl` 恒成立, **每一个空单信号都在开仓前被拒绝** — 这就是"有空信号却零空单成交"的机理。新增 `test_engine_gap_guard_rejects_wrong_side_short_entries` 直接复现该守卫逻辑作为根因证据。
  - **三轮新增可控行情回归** (`quant/tests/test_custom_factor_acceptance.py`, 现 **9 passed**): 构造确定性合成行情 (900 根小时线, 跌→涨→跌三段趋势 + 周期波动, 时间轴覆盖 06-23 评估窗口, 固定 5 个合成标的走 `StaticUniverseOperator`), 复用 `CustomSignalOperator` 与现有撮合/流水线:
    - **多空都能成交**: 新写法 195 笔 = 多 95 / 空 100
    - **止损方向正确**: 多单 `initial_stop < entry_price`、空单 `initial_stop > entry_price`, 幅度在 (0, 3%] (引擎 `fixed_sl=3%` 硬截断)
    - **旧写法会失败 (反向验证)**: 旧写法同一条合成行情只有 95 笔且**全是多单、0 空单**, 多单数与新写法一致 (证明旧写法只破坏空单路径)
    - **可落库 + 复跑一致**: config 三键齐备、算子名 `SynthMA`、含数据指纹; 同配置复跑收益/净值/MDD/交易数全同、曲线逐点一致、交易逐行一致、`compare()` 判 `comparable=True` 且 diff 为 0
    - 保留原有真实行情样例, 但注明其局限 (该窗口无空单, 多空验收由合成行情用例负责); 前视免疫与费用净值核算改用合成行情后更快更稳
  - **接入引擎的坑 (补记)**: ① `db_path_*` 不能给 `None` — provenance 会 `os.path.realpath()` 它们, 否则 `source_versions()` 抛 TypeError; ② 用 `MomentumV2UniverseOperator` 会去真实 `universe.db` 选真实标的, 与合成行情对不上导致窗口内 0 根 bar — 可控行情必须配 `StaticUniverseOperator` 固定合成标的; ③ 合成行情的时间轴必须覆盖评估窗口 (早初版从 2026-01-01 起铺, 窗口在 06-23, 结果 0 根 bar)。
  - **二轮验证**: `test_backtest_entry_readonly.py` 10 passed (删掉查错库那条后)、`test_backtest_legacy_db_readonly.py` 5 passed、`test_custom_factor_acceptance.py` 6 passed; 全量 `pytest quant/tests/` 与 `code_check.py --full` 见门禁记录。
  - **三轮验证**: `test_custom_factor_acceptance.py` **9 passed**; 全量 `pytest quant/tests/` 与 `code_check.py --full` 见门禁记录。
  - **`export_to_parquet.py` 定位修正**: 用户指出它是**独立 CLI**, 不能仅凭没有代码引用就判定废弃。工单已撤回"归档候选"结论, 保留为"零代码引用的独立工具, 去留需单独评估"。

  - **剩余边界**: 本轮不搬目录、不删文件、不改 import 路径; 未合入 main、未连接生产、未部署。

- [x] `T-BT-06` **最小本地回测实验页面**: `merged_main_b212926`（执行: `omp`; 分支 `omp/T-BT-06-experiment-page`）
  - **状态核对 (2026-10-12 05:08 UTC, codex)**: 本地 `main` 与 `origin/main` 均为 `b2129260e292389caaf615d89078051aeb4248d3`；该提交已完成独立接口复核与 10 项定向测试，当前推送核对返回 `Everything up-to-date`。omp 最终交付记录为全量 321 passed / 3 skipped、`code_check.py --full` 13/13 PASS (443.96s)。以下保留开发与返工过程记录。
  - **授权**: 用户要求"下一步做最小的本地实验页面"，并批准工单；只读展示，不接生产、不部署。
  - **范围**: 复用现有 Flask 面板与 `experiments.db`，新增"实验"页面及必要只读接口。页面只做实验列表、实验详情（参数/数据覆盖/门禁记录/净值曲线/交易明细）、两条实验比较、旧记录缺字段提示、区分轮换日期筛选与实际回放起止。**本轮不加入回测启动、参数编辑和条件组合。**
  - **实现约束**: 复用 `ExperimentStore` 既有读取与比较逻辑，不另写计算公式；页面请求必须只读，不创建或修改数据库；数据库不存在/记录不存在/读取失败分别提示；沿用现有界面风格；不增加服务、队列、第二套数据库或新前端框架；不改研究页面或目录结构。
  - **关键设计**: `ExperimentStore.__init__` 原有 `_init_db()` 会 `os.makedirs` + `sqlite3.connect`（库不存在即新建）+ `CREATE TABLE IF NOT EXISTS` + 条件 `ALTER TABLE`，直接用于请求路径会违反"页面只读"。故新增 `read_only=True`：跳过建表迁移、连接强制 `mode=ro`、库文件不存在时 `available=False` 交由调用方提示。
  - **改动文件**: `quant/backtest/pipeline/storage.py`（只读模式 + `list_experiments` 增选 `config_json`）、`quant/dashboard/app.py`（`/experiments` 页与 3 个只读 API + 仓库根入 `sys.path`）、`quant/dashboard/templates/experiments.html`（新页面）、`quant/tests/test_experiment_page_readonly.py`（新回归）。
  - **页面入口**: `http://<host>:5002/experiments`（与实盘终端同端口，Basic 认证同 `DASHBOARD_USER`/`DASHBOARD_PASS`）。本地实测：`XNLH_DATA_DIR=<隔离目录> DASHBOARD_PORT=5099 python quant/dashboard/app.py`。
  - **只读 API**: `GET /api/experiments`（列表，含字段缺口标记）、`GET /api/experiments/<id>`（详情：config_json 解析出的 run_config/data_manifest/periods + equity_curve + trades + 缺口）、`GET /api/experiments/compare?a=&b=`（直接转发 `ExperimentStore.compare` 结论 + 两侧字段缺口）。库不存在 404、记录不存在 404、缺参数 400、读取失败 500、未认证 401，均已实测。
  - **隔离实测（2026-10-11，浏览器 CDP 驱动 + 截图）**: 隔离库含两条字段完整新实验（`EXP-20261011-144134-fc0ad967…` / `EXP-20261011-144144-e5fb3778…`，各 673 曲线点、40 笔交易、时间与止损资金费齐全）与一条旧记录（`EXP-20261009-113401-1372`）。八个视图截图：`01-list` / `02-detail-params` / `03-detail-coverage` / `04-detail-curve` / `05-detail-trades` / `06-compare-same` / `07-compare-old` / `08-old-record`，均渲染真实数据。同配置比较 `comparable=True` 且 diff 全 0；新旧比较 `comparable=False` 并明示"缺 run_config/data_manifest/periods；76/76 笔无成交时间；净值曲线坍缩"。
  - **库不变性**: 页面操作前后隔离库 md5 由 `924995a7…` 保持（无 `-wal`/`-shm` 旁文件生成）；原 `data/experiments.db` md5 `a972098e…`、mtime 2026-10-10 01:33 全程未变。
  - **测试**: 新增 `quant/tests/test_experiment_page_readonly.py` 7 项全过（只读不建库/不迁移/写入必失败/旧库 schema 不被 ALTER/list 列不回归/旧记录缺口/缺签名不可比/不存在报错）；`test_backtest_audit_regressions.py` + `test_backtest_fixes.py` 44 passed 1 skipped；全量 `pytest quant/tests/` **318 passed / 3 skipped**。
  - **已知坑（非本轮引入）**: 新 worktree 缺 gitignored 数据时 `test_modular_backtest_pipeline.py::test_pipeline_baseline_parity` 会失败（它断言真实 `alpha_os.db`/`universe.db` 的 sha256）。已按 `quant/scripts/README.md` §5 补软链后通过；在未改动的干净 worktree 上用 `git stash` 复现过同样失败，确认与本轮改动无关。
  - **踩坑**: ① `edit`/`write` 工具按主工作树路径落盘，分支 worktree 需用脚本内 `python` 文本替换或 `cp` 迁移（本轮三次误写主树均已撤销）；② Chrome 会拒绝为"URL 内联凭据"的文档构造同源 `fetch`，截图需用 CDP `Network.setExtraHTTPHeaders` 预置 Basic 头，否则页面子请求全失败（测试手法问题，非页面缺陷）；③ WSL 侧 `cd` 到绝对路径后 `pwd` 可能被改写，git 操作用 `git -C` 规避。
  - **验收返工 (2026-10-12, 用户提出 4 项问题, 已全部修复并复测)**:
    1. **只读模式未约束 save()**: `ExperimentStore(read_only=True).save()` 原走可写连接, 实测能把记录写进已存在库 (记录数 1→2, md5 变化)。已加 `_reject_if_read_only()` 守卫, `save()` 与 `_init_db()` 入口即抛 `PermissionError`; 目标库不存在时既不建库也不建目录。反向测试 3 项。
    2. **列表"版本/日期"取错字段**: 原版本列显示 `signal_op`、日期列显示曲线点数默认值"0 点曲线"。已改为取 `run_config.version` 与 `run_config.schedule.eval_dates` 范围, 缺失显示"未记录"而非 0。截图 `r01-list.png` 中新记录显示 `backtest-causal-v1` / `2026-06-23 ~ 2026-07-07`, 旧记录两列均"未记录"。
    3. **"完整"提示判定不足**: 原参数页只查 `run_config.version` 就宣称"来源签名完整", 交易页只查时间就宣称"止损和资金费全部齐备"。已改为按实际字段分别判定并各自出提示: 来源签名 (`run_config`/`data_manifest`/`periods`)、数据覆盖 (`periods[].data_coverage.assets`)、交易时间、`initial_stop`、`funding_paid`。**`funding_paid=0` 视为有效值**, 只有 `NULL` 计入未记录; 旧库 `ALTER TABLE` 补列的默认 0 会额外标注"符合迁移默认值特征, 不能视为原始记录已落库"。
    4. **损坏配置误报 404**: `json.JSONDecodeError` 是 `ValueError` 子类, 被 `except ValueError` 抢先捕获, 损坏的 `config_json` 被报成"记录不存在"(404)。已用 `isinstance(exc, json.JSONDecodeError)` 分支区分: 数据损坏返回 **500** 并提示"属于数据问题, 不是记录缺失", 记录不存在仍为 404。
  - **返工验证**: 定向测试 `test_experiment_page_readonly.py` **11 passed**; 全量 `pytest quant/tests/` **318 passed / 3 skipped**; `code_check.py --full` **13/13 PASS** (OPS_PARITY 需先 `cargo build --release --bin xnlh-ops`, 属 worktree 缺构建产物的既有依赖, 与本轮改动无关)。隔离库 CDP 截图 9 张 (`r01`~`r09`) + 旧记录参数页补拍 1 张, 均核对渲染文本。错误路径实测: 损坏 config → 500, 记录不存在 → 404, 缺参 → 400, 未认证 → 401, 空数据目录 → 404 且不新建库文件。页面操作前后隔离库 md5 不变, 无 `-wal`/`-shm` 旁文件。
  - **二轮返工 (2026-10-12, 用户复核发现 2 处测试未覆盖的回归, 已修复)**:
    1. **详情接口 config 返回成数组**: 上一轮把 `config_payload` 抽成返回 `(payload, parse_error)` 的纯函数, 但详情接口漏了解包, 直接 `detail['config'] = _experiment_config_payload(detail)`, 响应里 `config` 变成 `[{...}, null]`。前端需要对象, 于是参数与分期详情全读不到, 详情页显示"未记录"而列表有版本。已改为 `payload, _parse_error = ...; detail['config'] = payload`, 并删掉 app.py 内已被 alias 取代的残留本地函数。回归测试断言 `config` 是 `dict` 且含 `run_config`/`data_manifest`/`periods`。
    2. **覆盖页仍可能误标"完整"**: 页面只按"不完整数量为 0"判完整, `data_coverage.assets` 缺失时得到空集合, 于是显示绿色"完整"。已改为先判 `coverageRecorded` (assets 非空) 再判完整; 未记录显示 `未记录 / 无法判断是否完整` 徽章, 覆盖标的数与请求截止同步显示"未记录"。回归测试覆盖 assets 为空、data_coverage 整个缺失、覆盖确实存在三种形态, 另有模板断言防止旧写法回归。
  - **二轮验证**: 定向测试 **10 passed**; 全量 `pytest quant/tests/` 见门禁记录; `code_check.py --full` 见门禁记录; 隔离进程请求详情接口实测 `config` 为 `dict` 且含三键, `run_config.version=backtest-causal-v1`, `periods` 2 个; CDP 截图 6 张 (`s01new`/`s02nocov`/`s03old` 各 params+coverage), 渲染文本核对: 新实验详情显示真实版本与算子拓扑、覆盖页两期绿色"完整"; 覆盖缺失记录显示 `未记录 / 无法判断是否完整` (badge `gap`), 参数页提示"数据覆盖缺失的分期：P5"; 旧记录三键缺失、版本"未记录"、覆盖页提示 periods 缺失。
  - **返工中的交叉测试污染 (2026-10-12, 根因已定位并修复)**: 首轮全量 pytest 出现 `test_engine_fixes_20260816.py::test_r11_reconcile_idempotent_by_exchange_trade_id` 失败 (单独跑通过, 干净 worktree 全量也通过)。根因是测试用 `importlib` 加载 `app.py` 取字段缺口 helper, 拖进 `trading.*` 全局状态污染同会话后续测试。已将判定逻辑抽为纯函数模块 `quant/dashboard/experiment_gaps.py` (无 IO / 无 Flask 依赖), `app.py` 与测试改为从同一处导入。修复后全量 **322 passed / 3 skipped**。
  - **剩余边界**: 只证明"新代码能生成适合面板展示、可追溯且可比较的实验"与"页面只读契约成立", 不证明策略有效性; 本轮不含回测启动、参数编辑与条件组合; `test_modular_backtest_pipeline.py::test_pipeline_baseline_parity` 依赖 worktree 补 gitignored 数据软链 (`quant/scripts/README.md` §5)。已合入 `main@b212926`；未连接生产、未部署。

- [x] `T-BT-05` **新版本回测结果隔离落库验收**: `merged_main_c5e5bda`（执行: `omp`; 分支 `omp/T-BT-05-backtest-isolation`, 已合入 `main@c5e5bda`）
  - **授权**: 用户要求"新版本回测结果的隔离落库验收"；只读验证现有能力，不修改业务代码，不连接生产。
  - **动因**: `T-BT-04` 的 `581ad42` 补齐了 `run_config`/`data_manifest`/`periods`/UTC 成交时间/`initial_stop`/`funding_paid` 落库，但本地 `data/experiments.db` 唯一记录写于 `581ad42` 之前（2026-10-09 11:34），上述字段全部为空，导致面板四区块中三区块无数据。旧记录没有来源签名，`compare()` 无法证实可比性而返回 `comparable=False`，这是预期的保护行为。本轮用新代码在隔离副本中重跑，逐项验收落库完整性。
  - **范围**: 轮换日期筛选为 `--start 2026-06-23 --end 2026-07-07`；实际回放区间为该窗口起共 2 个轮换期（forward_days=14），故曲线实际截止 **2026-07-20 23:00:00 UTC**，晚于 `--end` 所指的评估日。用 `data/experiments.db` 的 ext4 副本做唯一写入目标（`--experiment-db` 显式指定），行情/alpha/universe 通过软链定位源库（软链本身不提供只读保护，只读由运行前后源库指纹一致佐证）；显式 `--db-ohlcv`/`--db-alpha`/`--db-universe` 避免新 worktree 缺 gitignored 数据时误用默认路径；禁用 dotenv 不读凭据；固定日期/配置/输入连续跑两条新实验。**不调参追求收益，不写新回测实现，不跑全量门禁。**
  - **执行命令**（两条除 `--name`/`--tags` 外完全相同，均在 worktree 内、WSL 侧执行）:
    `/home/man_shan_ji/xnlh-venv/bin/python quant/scripts/run_modular_backtest.py --start 2026-06-23 --end 2026-07-07 --universe momentum --gate breadth --signal breakout --exit planc --backend python --pool 5 --capital 500.0 --forward-days 14 --rotation-days 14 --warmup-bars 200 --seed 42 --db-ohlcv /home/man_shan_ji/bt05_isolated/data/alpha_os.db --db-alpha /home/man_shan_ji/bt05_isolated/data/alpha_os.db --db-universe /home/man_shan_ji/bt05_isolated/data/universe.db --experiment-db /home/man_shan_ji/bt05_isolated/data/experiments.db --name ... --tags ... --export-md ...`
  - **记录 ID**: A=`EXP-20261011-135419-ff9a905675d640e2bbd68258dde92668`（tags `bt05,probe,run-a`）；B=`EXP-20261011-135434-9303bc1831f0424d8addad2367f0f20b`（tags `bt05,probe,run-b`）。旧记录=`EXP-20261009-113401-1372`。
  - **验收结果（全部通过）**:
    1. `run_config`/`data_manifest`/`periods` 三键两条新记录均非空（periods 各 2 期）；旧记录三键皆缺。
    2. 净值曲线各 **673** 点，`ts` 无空值，字符串排序 = 时间排序（首 `2026-06-22 23:00:00` eq=500.0000，末 `2026-07-20 23:00:00` eq=604.8268，即轮换期 P5+P6 回放末端）；旧记录仅 1 点且 `ts=''`。
    3. 交易各 **40** 笔，`entry_time`/`exit_time` 100% 非 NULL；`initial_stop`/`funding_paid` 100% 有值（样本 `XYZ-ARM 2026-06-24 17:00:00 → 19:00:00, stop=357.47923, funding=0.0`）；旧记录 76 笔时间全 NULL、`initial_stop` 全 0。
    4. 数据覆盖可查：P5/P6 各 5 标的，`requested_end`/`observed_end`/`ends_before_window` 齐备，本轮两期 `未完整覆盖=0`；`gate_history` 每期 1 条（asof/reason=ACTIVE）；`asset_pnl` 5 条且合计与期收益吻合（P5 78.5092 / P6 26.3176）。不完整区间标记能力由既有定向测试 `test_partial_coverage_and_comparison_provenance` 证明（2 passed）。
    5. 同配置比较：`comparable=True`，note="输入快照、代码与回放时间口径一致"；净值/交易/MDD diff 全为 0；673 曲线点逐点一致；40 笔交易排除 `experiment_id` 主键后 **15 列逐行完全一致**；汇总指标与 `config_fingerprint`（`02737cde…`）逐项相同。
    6. 新旧比较：`comparable=False`，note="输入、代码或时间口径不同/缺少签名；差值仅供查看，不能直接归因于策略改进"，旧记录缺失键实测为 `['run_config','data_manifest','periods']`。**未补造旧字段、未删除旧记录**（原库 md5 `a972098e…`、mtime 2026-10-10 01:33 均与运行前一致）。
  - **输入指纹**（两条全等）：`data_manifest.fingerprint=a5557f48ffbcbd1d0af41e694b102734c790882ec255bcf32fb4dfb50115d4e1`；sources ohlcv/alpha=`439a49b6321c80db…`(alpha_os.db 111247360B)、universe=`647a2185233dbd36…`(universe.db 4673536B)；evaluation 2730 行 sha256 `5287d1a128023e74…`；`config_fingerprint=02737cdebd7b12e1…`；`gate_schedule=rotation-start`、`gate_source_policy=historical-bars-universe`、`aggregation=fixed-capital-sleeves`。
  - **隔离与凭据**: dotenv 探针实测 `load_dotenv` 调用 **0 次**；`os.environ` 无私钥/令牌类变量；主 `.env` mtime/size 未变。原 `alpha_os.db`/`trading_log.db`/`experiments.db`/`universe.db` 的 md5 与 mtime 运行前后逐项一致。
  - **误删 worktree 的影响 (2026-10-11, 补充于文案修正轮)**: 清理嵌套残留目录时 `rm -rf /d/XNLH-wt` 连带删除了当时位于 `/mnt/d/XNLH-wt/omp-T-BT-05-backtest-isolation` 的真实 worktree（Windows `/d/XNLH-wt` 与 WSL `/mnt/d/XNLH-wt` 是同一目录）。
  - 删除的工作树: `/mnt/d/XNLH-wt/omp-T-BT-05-backtest-isolation`，分支 `omp/T-BT-05-backtest-isolation`，内含当时已提交的 `0e2e75a`（TASK_BOARD 登记）。
  - 未提交内容: 无。该 worktree 内唯一改动就是 `0e2e75a` 本身，删除前 `git status` 为空；实验副本与报告在 WSL home（`/home/man_shan_ji/bt05_isolated`），不在 worktree 内，未受影响。
  - 重建恢复: 从分支 `omp/T-BT-05-backtest-isolation`（远程已有 `0e2e75a`）重新 `git worktree add`，HEAD 仍为 `0e2e75a`，工作树内容与删除前一致；重建后位置改到 ext4 `/home/man_shan_ji/wt/omp-T-BT-05-backtest-isolation`。
  - 无法确认: 被删工作树内是否残留过未被 git 跟踪的本地文件（如编辑器临时文件）——`rm -rf` 无日志，删除前也未做 `git status --porcelain -uall` 之外的盘点，故**未知**；可确认的是 git 跟踪内容零丢失。
  - **环境现象归因 (2026-10-11 14:10 UTC, 用户指正后修正)**: 早前交付把两处现象归因为"Bash 分号切断变量作用域"与"WSL /tmp 退出即清空"，**均不成立**——分号不天然切断变量作用域，`/tmp` 也不会因退出一次命令会话自然清空。真实原因**未定位**，需查引用方式、路径解析与清理过程本身，不得沿用旧归因。
  - **剩余边界**: 只证明"新代码能生成适合面板展示、可追溯且可比较的实验"，不证明策略有效性；本轮轮换日期筛选 2026-06-23~07-07 仅 2 期且覆盖完整（回放实际延伸至 07-20 23:00 UTC），不完整区间的标记路径仅由单测覆盖而非本轮回放；历史实盘门禁精确复现仍属 T-BT-02。未合入 main、未连接生产、未部署。

- [x] `T-BT-04` **回测补全与发布候选收口**: `merged_main_581ad42`（执行: `codex`; 分支 `codex/T-BT-04-backtest-completion`）
  - **状态更新 (2026-10-11 14:10 UTC, omp 核对)**: 已合入 `main`，`main` 与 `origin/main` 同为 `581ad420b14df7fb3fc383d22552404c29981013`（2026-10-11 20:43:23 +0800）。以下为当时的验收过程记录，原样保留，仅状态由"待用户批准合入"更正为已合入。
  - **授权**: 用户明确要求“剩下的你做了吧，把整套回测系统补全完整”。接手 agy `2aae483` 的已验收补丁；本分支基于 `origin/main=a9f1aeb`，不合入主干、不操作生产。
  - **范围**: 修复 Go 清单测试；补门禁冷启动、刷新时点和持仓出场回归；完善原生入口输入签名与门禁诊断、实验比较/部分窗口标注及 CLI 输入边界。核查本地 P11 门禁证据，明确历史重建与实盘历史的差别，不按收益改规则。研究、面板和目录搬迁不在本轮范围。
  - **交付**: 合并候选补丁后补齐三种后端的执行 bar 开仓权限（关门只禁入场、持仓照常出场）；可选期内刷新/UTC 偏移、日期筛选和显式源库；数据异常直接抛出，冷启动不特判日期；保存逐次门禁决策、窗口实际截止、UTC 成交与止损/资金费。原生桥签名输入数据库/WAL、池文件、代码及生效配置，检测运行中输入变化；实验比较标注不同口径，标的美元贡献使用当期真实分仓资金。
  - **验证**: `python quant/scripts/code_check.py --full` 实际 13/13 PASS（431.16s），Python 311 passed / 3 skipped；Go 同源/vet/test/build 通过；Rust workspace check/clippy/test 与 fmt 通过，契约实盘域 ERROR=0；单标的双端对账 0 discrepancies。新回归包括三后端关门后超时出场、期内恢复、旧周期延续、冷启动、来源突变、缺席资金留现金、异步两标的完整管道净值对账与 UTC 落库。全量后最后输入错误顺序/亏损符号修正再做定向 3 passed。
  - **CLI 实测**: `python quant/scripts/run_modular_backtest.py --start 2026-06-23 --end 2026-06-23 --no-save --export-md scratch/t-bt-04-cli.md`，报告导出成功，P5 ACTIVE / 14 笔 / +15.70% / 期末 578.51。临时报告已删；常规当前快照回归仍为 96 笔 / +26.95% / 期末 634.75，不替代历史正式锚点。
  - **使用**: 默认保持轮换日起点门禁；`--gate-refresh-hours 24 --gate-refresh-offset-hours 7.25` 在 UTC 07:15 刷新上一完整 UTC 日重建状态，已有仓位继续出场。源库可用 `--db-ohlcv`、`--db-alpha`、`--db-universe` 显式指定；`--experiment-db` 指定台账，`--no-save` 不创建台账。
  - **剩余边界**: 本地软件补件完成；T-BT-02 的历史成员/刷新快照与 P11 尾部数据没有被补造，历史实盘精确复现仍未完成。自检通过不等于独立第二审或用户批准。未合入 main、未连接生产、未部署。

- [x] `T-BT-01` **因果时序、双分辨率账本与输入来源修复**: `incorporated`（codex 原候选 `c8aaf7c`；由 T-BT-03 补原生入口，本轮统一纳入 T-BT-04）
  - 决策前行情截断、真实权重/现金分仓、信号收盘钟与旧信号去重、盯市/期末结算、随机池历史候选、有效参数及来源签名均保留。不借收益变化重锁历史正式基线。

- [x] `T-BT-03` **反重力补件验收**: `requested_fixes_passed`（agy `2aae483`; codex 验收记录 `b026e5b`）
  - 冷启动参照不足不再被当成急坠；真实缺失/陈旧仍阻止开仓。已有 Python/Rust 实际入口曲线对账通过，本轮再补无镜像依赖的合成双端流水线对账。
  - 测试区分固定分仓与动态再平衡的输出，不宣称实际改写 Rust 源码做过突变实验。原 GO 阻塞由 T-TEST-06 处理；旧交付不等于批准合入。

- [x] `T-DEP-20261014` **生产发布 1cb52f6 部署 (执行人 omp, 验收 codex)**: `deployed_accepted_docs_merged_28f405b`（执行/验证: `omp`; 验收: `codex`; 分支 `omp/T-DEP-20261014-production-deploy`; 基点 `origin/main=1cb52f6`）
  - **授权 / 交接**: 用户先批准 codex 报备范围，随后明确 "等等，你让 omp 执行吧"，执行人改为 omp，不重复申请同一授权。交接文件 `scratch/deploy-1cb52f6/handoff-to-omp.md`。业务来源固定完整 commit `1cb52f6a319e0e4a891bc1480c90c926c17ef085`（执行前的 `origin/main`；13 个目标文件当时与其零差异，不夹入其他改动）。
  - **批准范围**: gzip + `scp -O -C` 暂存传输与压缩/解压两级 SHA 核验；保留原二进制/源码备份；替换两 Rust 二进制与 11 个现役 Python/静态文件；停止并重启 `xnlh-real`、重启 `xnlh-dashboard`；部署后再取 SQLite backup 副本、下载只读核查并清理本次临时目录。**不含** main 合入、回滚、调度/参数/凭据变更、试单、untrip 或手动 Gate 复位。
  - **部署前基线刷新 (17:19:23 UTC, 未沿用 16:49 旧副本)**: active / MainPID 2244459 / NRestarts 0；磁盘与 `/proc/2244459/exe` SHA 均 `bfdbcd48…`，`xnlh-ops` `bced62a2…`，unit `ec96015e…`；无 `run_daily`；心跳 17:19:12（31s 前）Equity $785.76 / 0 仓；Gate ON（b_now 0.2143 / drop -25.7pp）。
  - **暂存核验 (停服前完成)**: 压缩层 `722e2488…` / 解压层 `de0fa07f…` 与 manifest 一致；包内 13 文件 SHA 逐项匹配，包内实际10个Python文件，omp原报告AST条数写9；codex本轮对相同SHA载荷独立AST核查10/10通过；生产侧 13 个 prior SHA **13/13 MATCH 零漂移**；运行 SHA、13s 前零持仓、无 `run_daily` 再核通过。
  - **备份 / 替换 / 重启**: 备份至 `/opt/xnlh/backup/deploy-1cb52f6/`（14 个文件含 manifest，逐项复核）；停服前 `install -m` 到同目录 `.stage-1cb52f6` 并逐个复核 → `systemctl stop xnlh-real`（确认 MainPID=0）→ `mv -T` 原子替换并逐文件复核 → 重启两服务。替换后无 `.stage-` 残留。
  - **部署后状态 (17:23:50 UTC部署后核验)**: `xnlh-real` active / MainPID **2349429** / NRestarts **0** / ActiveEnter 17:23:46 UTC；`xnlh-dashboard` active / MainPID **2349434**。运行与磁盘 `xnlh-real` SHA 均 `f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad`；`xnlh-ops` `4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01`。参数签名 `bd92ed9d…` 与 Baseline 全部与生产基线一致；`REAL LIVE PRODUCTION MODE`；独占锁已获取；加载池 `["CRWV","GME","HIMS","SAMSUNG","SOXL"]`；WS Feed 已连接。
  - **风控 / 资金前后对比 (本地只读副本, 逐字段一致)**: `peak_equity` 805.651642、`capital`/`equity` 785.76031、`consecutive_losses` 0、`kill_switch_stopped` 0（reason 空）、`day_start_equity` 785.76031、`exposure_pct` 0；最新 equity 17:24:28 / 0 仓 / `__FLAT__`；最新成交仍 2026-09-28，**无新成交**；`pool_symbols` 5 标的 weight 0.2 / updated_at 12:17:40 未变。
  - **Gate 未动**: `breadth_gate_state` 与部署前逐字段一致（ON / asof 2026-10-13 11:00 / b_now 0.2143 / drop -25.7pp / needs_human true / cycle.resume null）；重启后 17:23:58 日志仍 `Breadth gate CLOSED ... Skip opening entries.`。**未 untrip、未手动开门、未试单**。
  - **部署后副本 / 清理**: 四库 (`trading_log` / `alpha_os` / `hyperliquid_1h` / `universe`) SQLite 在线 backup，源库 `mode=ro`，四库 `integrity_check` 均 `ok`；下载层 SHA `8d520418…` 与远端一致，本地只读核查于 `scratch/deploy-1cb52f6/post-verify/`。远端 `/tmp/xnlh-deploy-1cb52f6` 已清理；`/opt/xnlh/backup/deploy-1cb52f6` 回滚资产保留。
  - **面板**: 未认证 401（fail-closed）；认证后 7 个只读 API 全 200（equity 785.76031 / position_count 0 / consec 0）；`/experiments` 与 `/api/experiments*` 全 **404**（实验页面已随 T-AUD-08 撤除）。新 `app.py` SHA `2e4e7d62…`，只读护栏 `mode=ro` + `query_only = ON` 在位。
  - **广度自动开仓 (核查结论, 非本轮事件)**: 恢复需连续 2~3 个有效日确认，`needs_human` 非永久锁；引擎下一有效入场周期重读 Gate，仍受持仓/熔断/时段/去重/名额/真实信号约束，OFF 不等于强制下单。当前市场仍 ON，**未发生恢复后成交，不把代码核查记成真实开仓已验收**；未来自然恢复时需核对 OFF 落库、下个入场周期与首笔成交/SL 日志。
  - **回滚预案 (未执行, 须另获授权)**: 逐文件恢复 `/opt/xnlh/backup/deploy-1cb52f6` 原件后重启两服务，不恢复/覆盖生产数据库；命令见 `scratch/deploy-1cb52f6/rollback.sh`（旧 SHA `bfdbcd48…` / `bced62a2…`）。正常发布失败不自动回滚。
  - **未做**: 未合 main、未回滚、未改 cron/unit/凭据/阈值、未触发换池/拉新/订单/untrip/Gate 复位、未重跑耗时全量门禁（业务不变，已有联合 13/13 与 26 项定向）、未人工执行生产库业务 SQL 写操作。
  - **codex独立验收（2026-10-13 18:13:03 UTC）**：13个生产目标/实际进程SHA、13个旧备份SHA均匹配；本地四库SHA、下载包SHA与integrity_check独立通过；Gate、资金/风控核心键、池与交易数量在副本范围一致。详细证据及边界见[验收记录](../../archive/docs/PRODUCTION_DEPLOYMENT_ACCEPTANCE_20261014.md)。
  - **交付文字纠正**：10个Python文件；14备份文件=13原件+manifest；云端无rollback.sh，回滚命令只在本地准备。源库未人工业务SQL写入，不否认引擎初始化归档96条旧event及正常落盘。未在生产补传脚本或执行回滚。
  - **DECISIONS**: [DEC-20261014-01](DECISIONS.md) 已登记授权人/时刻与实际结果。用户随后明确“合入吧”，独立验收文档已合main@28f405b；正文“未合main”为执行部署时点，不是当前待办。本轮补发三Python另见T-DEP-20261014-PY。

- [ ] `T-BT-02` **历史实盘门禁复现**: `blocked_historical_evidence`（omp 取证已收；codex 复核有修正）
  - 本地 trading_log.db 09-29 02:00、03:00、04:00 UTC 三条 SAMSUNG BLOCKED 原始 reason 均含 `day: 2026-09-28, b_now: Some(0.4714), drop: Some(-32.9)pp`。“47.14% 只属于 10-07，09-29 无该证据”的交付说法不成立；后来重算出同一比例不能覆盖原始记录。
  - 无新触发不等于门禁 OFF：旧触发态须经恢复确认。omp 把 7 个 no-trigger 日称为可开仓日，没有提供对应状态机恢复证据，该结论不采纳。新增回归覆盖无新触发但旧周期仍关闭。
  - 修正回测在决策前截断，不用当前成员快照追判过去；默认轮换日起点判定。可选期内刷新仅禁止新入场，持仓继续出场；采样使用上一完整 UTC 日，不冒称生产 07:15 部分日数据/历史写库节拍的精确复现。
  - 数据边界：alpha 截止 2026-10-08 06:00 UTC；缺历史成员快照、逐次刷新数据及 gate 状态留档，P11 尾部缺数据。不得用日期特判、整期人为拦截或未来历史填平。未连接生产。
  - 来源指纹：alpha `439a49b6321c80db8941c794b66cba00e0146dc0c840fd797c511b056e3f37c5`；trading `96a0d1fc3ff0fe6af4a94bf5428c707ab9cfb4a6580e353ffcae9b9d581c0b2e`；universe `647a2185233dbd36694c80d2047e142ff4c6687764d3a00b2584f31f05d0a168`。
  - 重读证据：WSL 本地只读 SQLite 查询 `SELECT ts,symbol,status,reason FROM signals WHERE ts LIKE ? AND status=? ORDER BY ts`，参数 `2026-09-29%`、`BLOCKED`；日内刷新/成员历史未补齐前，本单不标为完整实盘复现完成。
  - **本次收尾**：复核已下载副本schema及旧输入限制；现有材料未形成整个历史区间的完整成员/刷新快照链。原P11尾部缺口对应旧快照，不把新副本拼接当历史as-of证据。仅在获得可靠原时点输入后重开，不再按普通代码修复排队；软件因果回放已完成。见收尾报告。

- [x] `T-TEST-06` **Go 部署清单同源检查**: `fixed_in_T-BT-04`（codex，本地测试，无部署）
  - 两端实际都是 58 项。删除旧数量断言，逐项比较 Python FILES 与 Go 清单的本地路径、目标目录；保留文件存在性、关键依赖及敏感/归档文件禁区。Go 只在测试中加载 Python 模块，不调用部署 main。
  - 定向 `go test ./pkg/ops -run TestCollectManifest -count=1` 通过；全仓门禁记录随 T-BT-04 交付更新。

```
【硬时点：2026-10-13 12:15 UTC】 ───> 资产池 14 天轮换调度 (Python run_daily / universe.db 写池)
【换池后高危防身与架构收口】 ──────> 挂 SL 防 429(T-OBS-22) / 权益动因核查已完成(T-OBS-26) / 符号计划待确认(T-OPS-32) / 闭包清理已完成(T-OPS-28)
【日常运维巡检 Checklist】 ────────> 首笔成交(T-OBS-16) / 门禁日志(T-OBS-17) / 滑点(T-OBS-18) / 降级(T-OBS-19/24)
【挂起 / 冻结 / 历史归档】 ─────────> 权限冻结(T-SEC-01/02) / 状态机过度工程挂起(T-OPS-07/06) / 远期投研移入README
```

---

### 一、硬时点准备（2026-10-13 12:15 UTC）

> **本轮完成证据（2026-10-13 14:12:30 UTC）**：13:02四库副本逐级SHA与integrity_check通过；新池CRWV/GME/HIMS/SAMSUNG/SOXL各20%，写池12:17:40、轮换日期10-13；13:00:01引擎实际加载同池，13:00:02补入360根bar，五标的行情已补至12:00。进程与原二进制保持，0持仓；账本11:46:24–13:01:55最大权益间隔64s、>90s为0。Gate ON/needs_human=true单列人工判定，不恢复开仓。旧last_bridge_ok键不作为本次桥接判据。授权专用远端备份输出已于14:02:46清理；未强制换池或重启。细节见T-AUD-02归档记录。


- [x] `T-OPS-46` **资产池 14 天到期轮换与换池后任务安排 (P11 / P12)**: `rotation_verified_20261013`（统筹 / 验收: `codex`; 文档分支 `codex/T-OPS-46-rotation-acceptance-plan`; 基点 `origin/main=e32b3af`）
  - **初始登记 / 授权**: 2026-10-12 12:35 UTC；用户要求今晚确定明日换池流程、成功条件与后续任务。最初只授权流程准备、分支内文档记录及非数据库只读取证；生产副本与补部署随后逐项报备并取得下述具体授权。
  - **执行授权 / 开工核对**: 在上文已逐项报备单文件补部署与今晚 / 明日前置 / 换池后三次副本核查后，用户于同一会话明确回复“继续”，再次要求“继续任务吧”；codex 按该具体范围执行，不包含 main 合入、重启、回滚或手动换池。2026-10-12 14:39:11 UTC 经现有 10808 SOCKS 通道核对：服务 active/running、PID 2244459、NRestarts=0，`/proc/2244459/exe` 与磁盘二进制 SHA 均为 `bfdbcd48…`；旧 `data_refresh.py` SHA 仍为 `00f37b05…`，无运行中的 `run_daily`。12:45 UTC preflight 8/8；四个逻辑数据库解析为不同实体，副本与补部署开始前尚未执行。
  - **今晚非数据库核查 (2026-10-12 12:40:43 UTC)**: 云端为 UTC；admin crontab 仍有 `15 12 * * 2` 的 Python `run_daily`，未带 `--data-only` / `--force-rotate` / `--skip-refresh` / `--eval-only`。`xnlh-real` active/running、PID 2244459、NRestarts=0；磁盘二进制 SHA256 为 `bfdbcd4839759edf95703d126f73ef819a0484fef71f84b9da8ad7c35767ae90`。近期心跳显示权益 $785.76、0 持仓；仅证明核查时状态，不代替明日复核。已读到的最近 preflight 记录为 10-12 00:45 UTC，后续记录尚未读取。
  - **文件版本核查 (补部署前)**: 线上 `run_daily.py` / `hl/client.py` / `hl/symbols.py` 的字节 SHA 不同仅由 CRLF 引起，生成同一 CRLF 字节后与线上 SHA 全等。`pool_bridge.py` 对应 Git `3cd5ab6` 的 CRLF 版本，与当前主线仅差一处连接 timeout / busy_timeout 设置，不在今晚补部署范围。原 `data_refresh.py` 对应 Git `f9be8bf` 的 CRLF 版本，旧 SHA `00f37b05e9db2727d92abb9cdcbca928b97a49345c827aea9d44911d9e87c0c8`；缺主干已有的并发 `6→3` 与 alpha_os 请求前 `0.25s` 间隔。已追到 `run_daily.step15_refresh_data()` 实际调用这两条路径。SSH banner 超时后通过现有 10808 SOCKS 通道恢复，未更改代理 / SSH 配置，未据超时判服务器故障；该缺口已按下文单文件补部署处理。
  - **单文件补部署已完成 (14:46:56 UTC)**: 来源 `e32b3af6e7a51ebcb36d0d4d4ac98d54aa2f77e9`，本地主树 HEAD 与该 SHA 相同，`quant/universe/data_refresh.py` 的 diff 为空；补丁源提交 `04b34ce` 已在主干，不新增代码。gzip SHA `574da2409d3c747bccf2f2e700e2bcd61b5ef43356b3fdc12816af0f923fb070`；新源码 SHA `d78828bcc5e438fd1c7b27574459a09a6488fb99ad2ecc8f2c73e24f76c7fade`。核对无 `run_daily` 且旧 SHA 未变后，备份、双 SHA / AST 验证，通过同目录 `sudo install -m 644` + `sudo mv -T` 原子替换。服务 PID 2244459 / NRestarts=0 保持，14:48:32 heartbeat 仍为 $785.76 / 0 仓；未重启、未换池或改门禁。回滚候选为 `sudo install -m 644 /tmp/xnlh-rotation-20261013-file-update/data_refresh.before.py /opt/xnlh/quant/universe/data_refresh.py`，未执行且须另获授权。完整记录见 `DEC-20261012-02`；实际拉新节拍与 429 情况待明日 cron 观察。
  - **今晚副本结论**: 14:45:27–14:45:31 UTC 在线备份四库，双层传输 SHA 与逐库 SHA 匹配，仅查询本地只读副本。`last_rotation_date=2026-09-29`，10-13 到期；两处池归一后均为 ARM / KIOXIA / NBIS / SKHYNIX / SNDK，5×0.2；0 仓、未熔断、连续亏损 0。选股库五标的最新 ts 为 10-06 12:00、评分日 10-06，需等待明日拉新 / 评分；alpha 五标的为 10-12 13:00，不能替代选股库。Gate ON / `needs_human=true` 保留原恢复逻辑；账本 20 笔均早于当前引擎部署，当前版本 L4 成交样本为 0。副本与证据保留在 `scratch/rotation-20261013/baseline/`；不同采集时刻不冒称四库原子快照，也不覆盖在役本地镜像。
  - **收工核对 (15:05:15 UTC)**: 源码新 SHA 与原文件备份 SHA 再次匹配；PID 2244459 / active / NRestarts=0。15:00:02 保存 5 条信号，日志中 NBIS 受 breadth gate ON 拦截；heartbeat 延续到 15:05:10、$785.76 / 0 仓。服务器 baseline 专用临时目录及上传 / 解压中间文件已清理，只保留报备的原源码回滚备份；本地四库副本 / manifest / inspection / 收据保留，临时脚本与传输包随结论清理。
  - **调度 / 验收依据**: 生产继续使用既有 Python cron；T-OPS-06/07 保持挂起。源码 `run_daily.step4_rotate()` 仅在到期且生产集合收敛到目标集合时写 `last_rotation_date`，目标可以与旧池相同；`step45_bridge()` 失败仍可能打印 `Done`。Rust 在整点入场周期读取 `pool_symbols`，不是独立 `pool_monitor` 线程即时切换；因此退出码、TG 文案和 preflight 都不能单独作为换池成功证据。
  - **明日固定检查点 (2026-10-13，UTC)**:
    1. **11:45**: 复核调度、进程、近期 heartbeat / FeedSync / Gate / preflight 日志；经授权取得账本、选股状态、门禁行情及选股行情四个逻辑源的 `.backup` 副本（按真实物理路径去重），记录原池、持仓、最后轮换日期与数据截止，确认是否真到 14 天轮换日。已有持仓逐项记录与后续对账，不人为强平凑空仓。
    2. **12:15**: 由已有 cron 运行；观察进程与选股日志，不人工再起第二个 `run_daily`，不加 `--force-rotate`、不改参数或门禁。
    3. **12:30**: 检查任务是否启动及是否有持续进展、拉新失败、未收敛或桥接失败；任务仍运行且有进展时记为进行中，不因未打印结束行判失败。
    4. **13:00–13:15**: 若已在 13:00 前完成写池，核对第一个整点加载与新池 FeedSync / 元数据状态、进程连续性。若写池晚于该整点，记为延迟，验收顺延至写池后的第一个整点；13:15 给出成功 / 延迟 / 异常的阶段判定。
    5. **14:00–14:15**: 延迟项作第二次加载与一致性复核；14:15 仍无闭合证据则本次验收记为未完成，保存失败阶段与证据，转有范围的异常工单，不无限等待或自动重跑。
  - **到期轮换成功须同时满足**: 数据更新与评估完成；`universe.db` 本次目标 = PRODUCTION 集合，恰好 5 个不同标的，`last_rotation_date=2026-10-13`；经现有符号契约归一后，`trading_log.db:pool_symbols` 的集合与权重一致；写池后的整点运行日志证明引擎使用该池且无加载 / 元数据失败；服务未意外退出、heartbeat 延续，原有持仓及止损状态得到对账。池不变时不要求出现 `Dynamic pool rotation` 日志，也不要求实际成交或盈利；Gate 关闭可以是正常状态，不据此强行放行。若副本证明尚未到期，记录为正常非轮换周并校准日程，不强制制造换池。
  - **异常处理顺序**: 先定位拉新 / 评分收敛 / 写池桥接 / 引擎加载 / 存量持仓的实际失败阶段，再给单一问题工单。读取服务与日志不自动变成重启授权；部署、回滚、配置修改、手动换池、风控改动分别报备审批。未收敛或桥接失败时不得仅因旧池仍在运行就判成功。
  - **已批准三次副本核查**: 今晚 baseline 已完成；明日 11:45 前置、写池及整点后验收仍待检查点触发。逐库只读 SQLite online backup（与 `.backup` 相同 API）输出到 `/tmp/xnlh-rotation-20261013-{baseline,pre,post}/`，源库不执行业务 SQL。逻辑源为账本 `trading_log.db`、门禁行情 `alpha_os.db`、选股行情 `hyperliquid_1h.db`（公开路径 `/opt/xnlh/data/`），以及 `/opt/xnlh/quant/universe/universe.db`；按真实物理路径去重。gzip + `scp -O -C` 下载至本地 `scratch/rotation-20261013/`，检查压缩 / 解压与各库 SHA，仅查询本地副本；创建及清理专用临时目录已含在此次具体报备中。不读取凭据、不更新源库；未创建定时或后台自动任务。
  - **换池后推进顺序**: 当晚只完成结果与证据登记，异常优先；通过本次验收后再观察次日行情刷新、heartbeat、Gate 及首笔交易（若出现），无新增异常再进入可选工程。先拆一张本地实验页面撤除工单，保留后端只读修复与既有生产监控；再核查 T-OBS-26 的性能证据，已有 `hl-client` 5s 权益缓存，不能沿用“11 个 DEX SQLite 全扫”的旧动因直接改资金路径；T-OPS-32 最后先出三端符号契约与软链依赖清单，经计划批准再逐处改。目录只处理已证实退役项，`export_to_parquet.py` 保留手动 CLI 可能性，未核实用途不归档。
  - **13 项准则的使用**: E1/E2/E5 随本次观察留带时间窗的证据；E3 与首笔成交检查遇实际事件再记录；L4 按当前版本与可比样本积累，不将历史 20 笔自动算作当前版本样本。Q1 的 20 次记录、Q3 突变验证、L3 独立重建等缺口仍是待补证据，不因“已落地”文案冒记通过，也不一起升级为明日工程任务。研究继续不在本轮范围，工程同时只推进一张工单。
  - **文档候选 / 验证 / 边界**: 本分支包含 T-DOC-37 的状态回写，替代单独再合 `codex/T-DOC-37-merge-status`；只修改本看板与 DECISIONS，不新增文档或业务代码，按文档级核对内容 / `git diff --check`，不重复跑全量门禁。本次已按授权在线备份四库、下载只读核查并补部署一份在役源码，未更新源库、未重启服务或修改 cron / 池 / 门禁。探针与执行脚本随结论清理，副本及指纹证据保留以供明日前后比较；原源码备份保留供报备回滚。明日验收尚未执行，不预记换池成功。

---

- [x] `T-RES-08` **标准模块化流水线回测引擎建设 (Universe -> Gate -> Signal -> Exit)**: `done` (branch `agy/T-RES-08-modular-backtest-engine-foundation`)
  - **动因**: 现有回测逻辑强耦合在单一 `SLTPEngine` 大循环，选池、门禁与开仓散落在外部脚本硬编码；缺乏乐高式自由插拔与对比实验能力；缺乏统一结构化实验持久化。
  - **交付**:
    1. 构建四阶段解耦算子标准抽象与强类型契约 (`quant/backtest/pipeline/`)：
       - `UniverseOperator`: MomentumV2 (生产同源) / RandomUniverse (科学对照) / StaticUniverse / AtrUniverse;
       - `GateOperator`: BreadthGate (急坠拦截同源) / PassThroughGate (消融对照);
       - `SignalOperator`: BreakoutSignal (突破 N=57, 引线实体过滤, 动态止损);
       - `ExitOperator`: PlanCExit (1.5% BE + 1.5% Trailing + 3% 结构止损 + 8% TP + 3h 超时, Taker/Maker 分腿费率与劣价滑点放大);
    2. 实现 `PipelineBacktestEngine` 调度执行器与等权/加权组合聚合，产出强类型 `BacktestResult`；
    3. 实现 `ExperimentStore` 结构化持久化至 `data/experiments.db`，支持实验列表读取与双实验指标差分对比；
    4. 交付生产级 CLI 工具 `quant/scripts/run_modular_backtest.py`；
    5. 编写单元与物理同源测试 `test_modular_backtest_pipeline.py`：基线 Plan C 精确吻合官方指标 `+28.58% / 76 笔 / MDD -4.12% / 胜率 63.2%`；消融实验精确吻合 `+22.33% / 137 笔 / MDD -7.05%`；
    6. 本地全量门禁 13/13 PASS。
  - **属性**: 纯离线架构升级，零生产风险。

- [x] `T-TEST-05` **核心风控规则反向变红单测与格式化补齐 (Q2 / Q3)**: `done` (branch `agy/T-TEST-05-safety-rule-negative-tests-and-fmt`)
  - **动因**: 5% 单日亏损熔断（`DAILY_LOSS_LIMIT`）、单标的 20% 仓位上限（`WEIGHT_PER_ASSET`）、3 小时超时强平（`MAX_HOLD_HOURS`）缺乏反向单测，改坏参数系统不报错；`cargo fmt --check` 存在超长断言换行差异。
  - **范围**:
    1. 在 `breaker.rs` 增加 `daily_loss >= 5%` 触发熔断断言；
    2. 在 `engine.rs` 增加单仓超 20% 拦截及 3 小时超时平仓的反向单测；
    3. 执行 `cargo fmt` 修复格式差异，实现 Q2 静态检查全通。
  - **属性**: 纯离线单测，不碰线上，零生产风险。

- [x] `T-OPS-44` **回测与实盘参数哈希签名算法统合 (L2)**: `done` (branch `agy/T-OPS-44-unify-param-sha256-hash`)
  - **动因**: 实盘启动算 15 项参数 SHA256（`bd92ed9d`），回测算旧指纹（`build_param_hash`），两端算法脱节，回测无法自证参数一致。
  - **范围**:
    1. 在 Python 端实现与 Rust `config.rs::calculate_params_hash` 逐字节同源的 15 字段 SHA256；
    2. 回测脚本输出实盘同款签名，实现 L2 参数完全同源对齐。
  - **属性**: 纯离线脚本，不碰生产二进制。

- [x] `T-OPS-45` **一键门禁分级重构与回测解耦瘦身 (Q1)**: `done` (branch `agy/T-OPS-45-code-check-tiering-and-slimming`)
  - **动因**: `code_check.py` 捆绑全量盲测、ops 双端对账与集成模拟，单次耗时达 18 分钟，严重拖垮排查效率。
  - **交付**: 门禁分级为日常快速模式（默认/`--fast`，~35s）与全量发布模式（`--full`，13/13 PASS）；引入 `time.monotonic()` 杜绝负数耗时；优先原生 ruff 二进制将 F821 压至 0.14s；增加即时 stdout flush 与逐项耗时打点。
  - **属性**: 纯离线工具重构。

- [x] `T-DRILL-01` **生产高危告警送达与空仓原子回滚演练 (E3 / E4)**: `done` (branch `agy/T-DRILL-01-telegram-alert-and-atomic-rollback-drill`)
  - **动因**: 降级、SL 挂单失败、熔断等高危告警未在真机受控触发实测 Telegram 送达；生产原子回滚命令从未实测演练。
  - **交付**:
    1. 经授权在生产服务器触发 Telegram 高危演练通知（message_id 8813），HTTP 200 毫秒级必达；
    2. 在空仓且 Gate CLOSED 窗口，实测执行原子回滚至旧备份 `662b0b8a` 并切换恢复至 `bfdbcd48`，验证 `install -m 755` 规避 ETXTBSY，全流程耗时 6 秒（指标 < 5 分钟），恢复后状态 active / PID 2244459 平稳运行。
  - **属性**: 生产授权受控演练，已恢复原始基线。

---

### 三、换池后高危防身与架构收口（实盘代码 / 引擎 / 数据）

- [x] `T-OPS-43` **闭环对账修复 reduce-only 残仓误清与链上 SL 掉单假武装漏洞**: `done` (branch `agy/T-OPS-43-reconcile-reduce-only-and-sl-guard-gaps`)
  - **动因**: Check 1 (reduce-only 拒单误判残仓直接清空缓存导致裸奔)、Check 2 (报错文本黑名单易漏检)、Check 3 (交易所撤销止损后本地影子键仍让权导致止损裸奔)。
  - **交付**: ① 遇 reduce-only 强制调用 `get_positions()` 对账链上残仓，残仓存在则更新重试，仅全平才清理；② 补齐 Hyperliquid 报错文案矩阵并定向单测覆盖；③ 引入 `live_exchange_sls` 存活表对账挂单，链上单失效/被撤影子键立即注销由本地软止损无缝接管；④ 本地全量门禁 13/13 PASS。

- [x] `T-OPS-42` **执行链路过度防御瘦身与出场单一裁决官落地**: `done` (branch `agy/T-OPS-42-trading-core-slimming-decoupling`)
  - **动因**: 全系统存在多达 18 处同步阻塞点（最坏耗时 27.7s）；出场逻辑中交易所硬止损单与本地市价止损发单竞态打架；SQLite 锁等待 3s 迎战 Python 30s 倒挂；入场 pending_fill 占用 120s 锁；每秒 REST 轮询堵塞 WS 行情流。
  - **交付**: ① 统一 SQLite `busy_timeout` 为 5000ms 消除跨进程锁倒挂；② 剔除 HL Client 429 同步 sleep 250ms，瞬时短路冷却收敛至 5s；③ 确立出场单一裁决官：有交易所硬止损时本地绝不抢发市价平仓单，挂 SL 重试退避压缩至 50ms/100ms；④ 彻底移除 `exit_cooldowns`，平仓遇 `reduce-only` 拒单立即认清并瞬时清理本地缓存；⑤ 移除 `pending_fill` SQLite 写入与 120s 死等，改用纯内存原子集合 `in_flight_entries`；⑥ 主循环 REST 请求降频为无仓 30s / 有仓 5s 节拍，彻底解耦并释放 WS 毫秒行情流；⑦ 本地全量门禁 13/13 PASS。

- [x] `T-OBS-22` **`[SL-Guard]` 挂 SL 失败与 429 报错重试兜底**: `done` (branch `agy/T-OBS-22-sl-retry-429`)
  - **动因**: 生产实盘已在 `engine.rs` 增加 429 短路保护，但入场开仓后若挂交易所 SL 遭遇 429 触发限速，须明确重试窗口与持仓暴露兜底。
  - **交付**: ① `engine.rs` `arm_exchange_sl` 遇 429/瞬断增加最多 3 次尝试（250ms/500ms 渐进退避）；② 连续 3 次失败打印 CRITICAL 并直发 Telegram 高危警报（带 HTML 转义与 300s 标的级限频防风暴）；③ 定向单测 81/81 全部通过。

- [x] `T-OPS-33` **`quant-go` (`xnlh-ctl`) 控制台全面维护与生产事实对齐**: `done` (branch `agy/T-OPS-33-go-ctl-hardening`)
  - **动因**: 实盘 Rust 与 Python 近期修复与增添状态（SL 告警、连亏、峰值、14天换池），Go 控制台需同步对齐符号契约、风控全景与质检规则。
  - **交付**: ① 统一权威符号契约 `symbols.go`（别名、前缀双向兼容、CLOID 归一）；② 探针与对账解决假阴性与虚假差异；③ DB 与状态看板升级风控全景（连亏/峰值/回撤/SL告警）；④ 数据库新鲜度阈值校准为 15 天，新增 equity 90s 连续性丢点核查；⑤ 监控面板去硬编码动态池；⑥ Go 单测、静态检查与构建 100% 通过。

- [x] `T-AUD-08` **本地实验页面撤除 (T-BT-07 遗留 / T-OPS-46 后续顺序第 1 项)**: `merged_joint_tree_277b1ba`（实施/验证: `omp`; 分支 `omp/T-AUD-08-experiment-page-removal`; 基点 `origin/main=a32e500`；用户已批准方案 A）
  - **动因**: 用户明确"把这件事推进成给你操作的面板, 方向偏了"; 要的是 agent 有固定入口、随手能跑完整回测, 人通过清楚的目录和说明掌握系统。故 T-BT-06 引入的实验页面应撤除, **后端只读修复必须保留**。按 T-OPS-46 换池后推进顺序, 本项排第 1 位 (T-OBS-26 之前、T-OPS-32 最后)。
  - **授权**: 2026-10-13 用户回复 "A" 批准方案 A (连 `experiment_gaps.py` 模块一并删除, `field_gaps` 3 项用例随之删除)。
  - **实施结果 (2026-10-13 15:05 UTC, 实际改动)**:
    | 文件 | 实际 |
    |---|---|
    | `quant/dashboard/app.py` | 1865 → **1754** 行 (删 1702–1810 共 109 行 + 段间 2 个空行) |
    | `quant/dashboard/experiment_gaps.py` | **已删** (95 行) |
    | `quant/dashboard/templates/experiments.html` | **已删** (492 行) |
    | `quant/tests/test_experiment_page_readonly.py` | **已删** (200 行) |
    | `quant/tests/test_backtest_entry_readonly.py` | 7 → **12** 用例 (迁入 2 项, +约 60 行) |
    | 净变更 | **−896 行** |
  - **`sys.path` 注入块按核查结论保留** (第 22–31 行): 第 1596 行 `quant.hl.symbols` (T-73) 也依赖 `_repo_root`, 不可回退。
  - **测试迁移**: 2 项已迁入 `test_backtest_entry_readonly.py`, 且**改为自建库** — 原测试的 `SRC_DB = '/mnt/d/XNLH/data/experiments.db'` 是环境耦合 (Windows 路径在 WSL pytest 下不可用), 迁移版用 `ExperimentStore(db).save(_result_stub(), ...)` 自造记录。`field_gaps` 3 项按方案 A 删除。
  - **验证 (定向 + 冒烟, 未跑全量门禁)**:
    1. 迁移前基线: 原 `test_experiment_page_readonly.py` **10 passed** (确认待迁用例原本通过, 未搬失败用例)。
    2. 迁移后: `test_backtest_entry_readonly.py` **12 passed**。
    3. 关联回归: `test_backtest_legacy_db_readonly.py` + `test_backtest_audit_regressions.py` + `test_dashboard_env_isolation.py` **39 passed / 1 skipped** (skip 为 `alpha_os.db` 数据守卫, 与本次无关)。
    4. **面板冒烟 (隔离进程, DASHBOARD_PORT=5077, 隔离 XNLH_DATA_DIR)**: 未认证 `/` 与 `/api/overview` 均 **401** (fail-closed 未破); 认证后 `/` + 11 个 `/api/*` (overview / position_monitor / equity / trade_stats / risk_status / trades / signals / factors / market_radar / system_status / pool) **全部 200, 无 5xx**; `/experiments` 与 `/api/experiments*` 三个路径**全部 404**; 首页 HTML **零 experiment 字样**; app 进程存活; `app.log` 无 traceback/error。
    5. 残留 grep: `quant/` 下无 `experiment_gaps` / `experiments.html` / `DB_EXPERIMENTS` / `_experiment_store` / `_experiment_field_gaps` / `_experiment_config_payload` 的**在役代码引用** (仅 TASK_BOARD 历史记录与测试注释提及, 属预期)。
  - **全量门禁 (2026-10-13 15:30 UTC, `code_check.py --full`, 431.52s)**: **13/13 PASS** — BLIND +14.51% / DATA / SYNTAX 139 files / F821 / PARAM_AUDIT 52-52 / **TESTS 338 passed 3 skipped** / PARITY_CONTRACT / **INTEGRATION 6 PASS 0 FAIL** / RUST_PARITY 0 discrepancies / RUST_CONTRACT ERROR 0 WARN 13 / **OPS_PARITY 100% Match** / GO / DOCS_AUDIT。
  - **首轮 10/13 的两项 FAIL 均为 worktree 环境缺失, 与本轮改动无关, 已独立复现并补齐后转绿**:
    1. `TESTS` 首轮 4 errors — `test_modular_backtest_pipeline.py` 的 `baseline_inputs` fixture 用 `Path(original).resolve(strict=True)` 解析 `hyperliquid_1h.db`, worktree 缺该软链故 `FileNotFoundError`。补 `data/hyperliquid_1h.db` 软链后该文件 **5 passed**; 全量 TESTS 随之 338 passed。
    2. `OPS_PARITY` 首轮 FAIL — `xnlh-ops` 二进制未构建。在 worktree 内 `cargo build --release --bin xnlh-ops --offline` (2m18s) 后转绿 (100% Match)。未触碰主树 `target/`, 避免干扰他人构建。
    3. 首轮 `INTEGRATION` 报 "4 PASS / 2 FAIL" 但单独跑 `verify_integration.py` 是 **6 PASS / 0 FAIL** — 属 TESTS 失败项在同一会话内的连带表现, 非真实集成缺陷; 补齐软链后同序重跑即 6 PASS / 0 FAIL。
  - **保留项核对**: `ExperimentStore` 只读模式 + 写保护、`run_modular_backtest.py` 的 `_query_store()` 只读查询、运行/`--list`/`--compare`/`--compare-baseline` 五种 CLI 模式、生产监控首页与既有 API — **均未触碰**, 由上述测试与冒烟覆盖证明。
  - **历史初版边界（全量后来已补跑，以上15:30记录为准）**: 未部署、未连生产、未读生产库、未动 Gate; 未搬目录、未动 `export_to_parquet.py`、未碰 T-OBS-26 / T-OPS-32。
  - **引用核查结论 (基点 a32e500, 全仓 grep 含 .py/.html/.md/.rs/.go/.sh/.yml/.service)**:
    1. `experiment_gaps.py` 仅被 `app.py:1719` 一处 import (无动态导入、无其他引用)。
    2. `templates/experiments.html` 仅被 `app.py:1730` 的 `render_template` 引用; `terminal_v6.html` / `panel.js` / `manifest.json` **零实验引用** — 即生产监控首页**无任何导航入口**指向实验页, 撤除不影响现役 UI。
    3. `test_experiment_page_readonly.py` 只被自身引用; 无其他测试或脚本 import 它。
    4. **无手动入口**: 根 README、`quant/dashboard/README.md`、`quant/backtest/README.md`、`quant/scripts/README.md` 均未出现 `/experiments` URL 或页面名 (README 只提 `data/experiments.db` 这个台账文件本身, 属保留项)。
    5. `experiments.html:8` 的 `panel.css?v=20261011_experiments` 只是查询参数, 不影响缓存语义; `panel.css` 内**无实验专用样式**, 撤除后无孤儿 CSS。
    6. `app.py` 中 `_repo_root` (第 28 行) **不是实验专用** — 第 1596 行 `from quant.hl.symbols import get_symbol_resolver` (T-73) 也依赖它, 且该行在实验段 (1702 行) 之前。**故 `sys.path` 注入块必须保留, 不回退。**
  - **撤除范围 (纯页面, 共 4 处)**:
    1. `quant/dashboard/app.py` 第 **1702–1810** 行整段删除 (以 `# ===== 回测实验台账` 注释始, 至 `return jsonify(result)` 止): 含 `DB_EXPERIMENTS`、`_experiment_store()`、`experiment_gaps` 的 4 个别名 import、`/experiments` 页路由、`/api/experiments`、`/api/experiments/<id>`、`/api/experiments/compare` 共 3 个 API 路由。删除后文件剩约 1855 行。
    2. 删除文件 `quant/dashboard/experiment_gaps.py` (95 行)。
    3. 删除文件 `quant/dashboard/templates/experiments.html` (492 行)。
    4. 删除文件 `quant/tests/test_experiment_page_readonly.py` (200 行)。
    5. **保留不动**: `quant/dashboard/app.py` 第 22–31 行 `sys.path` 注入块 (T-73 需要)、`quant/backtest/pipeline/storage.py` 的 `read_only` 模式与 `_reject_if_read_only()` 守卫、`quant/scripts/run_modular_backtest.py` 的 `_query_store()`。
  - **需迁移保留的后端回归 (3 项, 全部与页面无关, 删文件即丢覆盖)**:
    1. `test_readonly_save_still_rejected` — 只读模式 `save()` 抛 `PermissionError` 且库 md5 不变。**全仓唯一覆盖** (其他测试只覆盖"不建库/不 ALTER 补列", 未覆盖"写操作被拒")。
    2. `test_broken_config_still_500_not_404` — 损坏 `config_json` 时 `compare()` 抛 `json.JSONDecodeError` (非普通 ValueError); 该语义是 T-BT-06 三轮返工成果, `json.JSONDecodeError` 是 `ValueError` 子类易被误捕获。**全仓唯一覆盖**。
    3. `field_gaps` 的 3 项覆盖判定 (`test_gaps_flag_missing_assets_coverage` / `test_gaps_flag_fully_absent_coverage` / `test_gaps_true_when_coverage_present`) — `data_coverage.assets` 缺失不得算"已记录"。**注意**: 这些用例依赖将被删除的 `experiment_gaps.py`, 而 CLI (`run_modular_backtest.py`) 经 grep 确认**不使用** `field_gaps`/`config_payload`; 故迁移的前提是先决定 `experiment_gaps.py` 去留 (见下)。
  - **`experiment_gaps.py` 去留的两种方案 (需用户择一, 这是本计划唯一未定点)**:
    - **方案 A (推荐, 改动最小)**: 连模块一起删, 上述 3 项 `field_gaps` 用例一并删除。理由: 模块职责是"为实验页面提供字段完整性徽章", 页面既已撤除, 判定逻辑无在役消费者; 且 `ExperimentStore.compare()` 已自带 `comparable` 结论, CLI 输出已有"缺少签名/不能直接归因"提示。代价是失去"assets 缺失不算已记录"这一层细粒度判定 — 但它只服务页面显示。
    - **方案 B (保守)**: 保留 `experiment_gaps.py` 并迁到 `quant/backtest/pipeline/` 下 (它是纯函数、无 IO / 无 Flask 依赖, 本就该属于回测层而非面板层), 迁移那 3 项用例到 `test_backtest_entry_readonly.py`。代价: 保留一个无在役调用方的模块, 属死代码, 与"删除死重量"冲突。
  - **测试迁移目标**: `quant/tests/test_backtest_entry_readonly.py` (T-BT-07 已建, 覆盖 CLI 查询只读边界 + 文档一致性, 同属"回测台账只读契约"主题)。迁入的用例需自建库 (不依赖将被删除的 `SRC_DB = '/mnt/d/XNLH/data/experiments.db'` 绝对路径 — 现测试用 `shutil.copy` 复制它, 属环境耦合)。**旧格式库行为另见 `test_backtest_legacy_db_readonly.py`, 不要重复登记。**
  - **不迁 (随页面一起删除)**: `test_detail_config_is_dict_not_tuple`、`test_detail_config_not_list_even_for_old_record`、`test_app_source_unpacks_config_payload` (断言 `app.py` 源码文本含特定赋值语句, 删段后必失败)、`test_template_guards_coverage_recorded_before_complete`、`test_template_coverage_cell_not_blanket_ok` (读 `experiments.html` 模板文本)。
  - **最小修改清单 (预计, 待批准后实施)**:
    | 动作 | 文件 | 预计规模 |
    |---|---|---|
    | 删段 | `quant/dashboard/app.py:1702-1810` | −109 行 |
    | 删文件 | `quant/dashboard/experiment_gaps.py` | −95 行 |
    | 删文件 | `quant/dashboard/templates/experiments.html` | −492 行 |
    | 删文件 | `quant/tests/test_experiment_page_readonly.py` | −200 行 |
    | 增用例 | `quant/tests/test_backtest_entry_readonly.py` | +2 用例 (方案 A) / +5 用例 (方案 B) |
    | 文档 | `quant/docs/TASK_BOARD.md` 本条目状态回写 | — |
  - **验证命令 (实施时执行)**:
    ```bash
    # 定向 (必须)
    pytest quant/tests/test_backtest_entry_readonly.py quant/tests/test_backtest_legacy_db_readonly.py -q
    pytest quant/tests/test_dashboard_env_isolation.py quant/tests/test_backtest_audit_regressions.py -q
    # 冒烟: 面板仍能起来且原监控 API 不受影响 (必须)
    DASHBOARD_USER=x DASHBOARD_PASS=y XNLH_DATA_DIR=<隔离目录> python quant/dashboard/app.py &
    curl -su x:y localhost:5002/api/overview | head -c 200
    curl -su x:y -o /dev/null -w '%{http_code}
' localhost:5002/experiments   # 期望 404
    curl -su x:y -o /dev/null -w '%{http_code}
' localhost:5002/api/experiments  # 期望 404
    # 撤除后 app.py 无残留引用 (必须)
    grep -rn "experiment_gaps\|experiments.html\|DB_EXPERIMENTS\|_experiment_store" quant/ --include="*.py" --include="*.html" | grep -v __pycache__
    # 文档级核对 (本轮已做, 实施后复核)
    git diff --check
    ```
  - **验收标准**:
    1. `grep` 确认 `quant/` 下无 `experiment_gaps` / `experiments.html` / `DB_EXPERIMENTS` / `_experiment_store` 残留引用 (TASK_BOARD 与 DECISIONS 的历史记录除外)。
    2. 生产监控首页 `/` 与既有 10 个 `/api/*` (overview / position_monitor / equity / trade_stats / risk_status / trades / signals / factors / market_radar / system_status) 全部正常返回, 无 5xx。
    3. `/experiments` 与 `/api/experiments*` 返回 404 (Flask 默认), 不再是 200。
    4. 迁移后的 2 项 (或 5 项) 只读回归在 `test_backtest_entry_readonly.py` 中通过, 且**先确认迁移前它们在原文件通过** (避免把已失败的用例搬过来)。
    5. `ExperimentStore` 只读模式、写保护、`_query_store()` 只读查询三项能力**未被触碰** — 由 `test_backtest_entry_readonly.py` + `test_backtest_legacy_db_readonly.py` + `test_backtest_audit_regressions.py` 覆盖证明。
    6. Agent 侧回测能力完整: `run_modular_backtest.py` 的运行 / 落库 / `--list` / `--compare` / `--compare-baseline` 五种模式仍可用 (由既有测试与文档一致性断言覆盖)。
    7. `code_check.py --full` 13/13 PASS (实施后按 AGENTS §1 分级 3 执行; 本轮纯文档未跑)。
  - **明确不做**: 不搬目录、不删 `export_to_parquet.py`、不改 import 路径、不动 `storage.py`、不碰 T-OBS-26 / T-OPS-32、不研究新因子、不连生产、不读生产库、不部署、不动 Gate。
  - **关联**: T-BT-07 (撤除计划来源, `merged_main_8691641`)、T-BT-06 (实验页面引入方)、T-OPS-46 (换池后顺序第 1 项, line 226)。

---

- [x] `T-OBS-26` **`get_equity` 现有证据与优化动因核查**: `reviewed_no_additional_optimization`（codex，T-CLOSE-20261014）
  - 代码已在役5s缓存；miss查询两个账户API，未扫描SQLite或遍历11 DEX。旧动因不成立；当前证据无可重复瓶颈，不改资金路径、不增加遥测框架。
  - 单调用耗时、命中率、持仓期请求数量仍未实测；本状态只结束现有证据核查与是否追加优化的决策，不声称量化性能验收已达标。真实异常出现后再针对性取证；详见[收尾报告](../../archive/docs/SYSTEM_CLOSEOUT_20261014.md)。

- [ ] `T-OPS-32` **三端符号契约与物理历史库路径整理**：source_fix_merged_layout_retained_no_active_move（codex；2026-10-24校准；ded414c已为main祖先；既有物理布局/手动入口按决定保留，无待合SD-01）。
  - **2026-10-22 SD-01历史验收，10-24状态复核**：ded414c限定默认源与缓存修复全量13/13，现已合main；其余手动入口/物理角色按既有决定保留，未搬目录或拔链，观察/历史/独立验证缺口不勾完。
  - **2026-10-21总项复核**：原待合状态已过时，前序子项合入/发布证据齐；真实私有源码发现session_detect显式缺库跨目录取旧源并影响Python分类，登记SESSION-SOURCE。手动/研究默认与软链保留有具体原因，不为勾完搬库；详见[收口与剩余范围](../../archive/docs/OPS32_CLOSEOUT_CODEX_20261021.md)。下方旧阶段按历史时间阅读。
  - **2026-10-20最小实施计划**：Universe/Flask显式目录缺库不跨目录、Feed/Auditor默认尊重显式目录、Go诊断HL角色使用cfg.DataDir，共5个业务文件及回归；universe实体/桥接、Go配置与Rust入口后批处理，不搬库拔链。实际私有反例、导入入边与验收见[具体计划](../../archive/docs/T_OPS_32_NON_BACKTEST_PLAN_CODEX_20261020.md)。用户已明确“按这个范围修”，首批实施中；合入和部署仍另批。
  - 已核对SymbolResolver、hl-client wire适配、Rust ops代理与Go NormalizeSymbol/ToAPICoin；本地软链为同一实体，生产两个行情库为不同实体。
  - [具体计划与调用边界](../../archive/docs/SYSTEM_CLOSEOUT_20261014.md)：先共用契约用例/现有适配入口，再复核生产、手动CLI、测试及研究的潜在闭包，按角色显式选择物理库；全调用方覆盖后才评估本地拔链，生产两实体不合并。
  - 依AGENTS §3 Ask First 6先确认计划再改路径；核心适配diff/规则文件/合入/生产操作后续各自审批。未拔链、未改import或数据库，不借此扩大研究/搬目录范围。
  - **codex初审（2026-10-14 15:09:46 UTC）**：候选0975445未接受“绝不存在漏洞”超范围结论；原表缺GME/HIMS/SOXL；Python Broker不代表Rust实盘；指出禁止盲目剥离DEX前缀以防跨DEX同名资产混淆。
  - **codex二次审阅（2026-10-14 15:25:17 UTC）**：候选2ec7702五标的矩阵和审批边界补齐，但归档Go命令`go run -`与Rust命令`rustc -e`无法执行；旧rlib无当前源码/构建绑定证据，全量实测声明不严谨；docstring引用不精确，不可扩大契约推导；生产观察无日志来源；Python附录缺少完整矩阵和feed私有库复现脚本。
  - **agy二次证据返工与校准（2026-10-15 05:20:00 UTC）**：详见[二次返工校准版报告](../../archive/docs/T_OPS_32_SYMBOL_EVIDENCE_20261014.md)。
    1. **归档命令修正与模板化**：Go执行修正为通过scratch文件执行（`go run ../scratch/reproduce_go.go`，实测退出0）；Rust以独立源码文件提供离线编译运行模板，并显式标注【复现模板，未执行】，旧rlib与当前源码构建绑定缺口继续登记，本单不盲目重新完整构建。
    2. **证据级别分项确立**：严格区分为【本轮实测】（Python 54用例及feed私有库复现、Go 5标的实测）、【历史记录/静态推导】（Rust出入站）、【未验证项】（Rust独立构建验证、第三方DEX实测）。
    3. **撤回无来源生产观察**：明确声明本阶段未连接、未读取生产环境，不生成新的生产结论；历史记录中仅见规范wire名，但无本轮运行日志。
    4. **纠正接口注释引用**：如实核对源码注释——`fetch_candles`明确注明“内部符号”，而`sync_candles_to_db`与`check_candles_freshness`仅写“标的列表”/“待检查标的列表”，源码未注明“内部”亦未禁止wire；不扩大定性为违约，仅客观记录`check_candles_freshness`因内部仅剥`XYZ-`而对`xyz:CRWV`返回`NO_DATA`的特定输入事实；静态全仓调用排查未见传入wire名，未知性保留。
    5. **完整归档与自包含复现**：附录归档完整54用例Python测试脚本与私有SQLite库`NO_DATA`复现脚本（写入当前新鲜bar，传入CRWV返回FRESH/传入xyz:CRWV返回NO_DATA），实测结果与正文表格完全一致。
    6. **停止与审批边界**：本阶段停止于证据核查与材料校准，不改业务代码、不拔软链、不改路径、不合入main、不操作生产。

  - **codex最终限定验收（2026-10-15 05:34:05 UTC）**：直接提取0291cf4附录，在scratch私有临时目录执行Python54个输入（原46计数更正）、Go21个输入，与对应表格逐行一致；feed私有库复现FRESH/NO_DATA，原库未访问。Broker为预处理等价函数，Rust未重建或执行，Go扩展输入仅静态推导；元数据SHA匹配，收据scratch/ops32-review/review-0291.json。本阶段证据整理结束，原路径计划与审批边界保留，总项不勾完成；统一候选codex/T-OPS-32-symbol-acceptance仅两Markdown待批，旧分支不重复合。
  - **Python已知xyz wire反向转换修复与最终发布验证（2026-10-15 08:45:00 UTC，agy）**：
    - 分支：`agy/T-OPS-32-python-xyz-final-verify`（基于 `main@36d59e9`）。
    - 修复收窄：在 `quant/hl/symbols.py` 的 `from_hl_symbol` 中仅剥离明确的前导 `xyz:` 前缀（`clean_raw.startswith('XYZ:')`，兼容大小写与首尾空白），权威别名优先（SAMSUNG/SMSN/SKHYNIX/SKHX）；严禁全串替换 `replace('xyz-', '')`，完整保留 `flx:TSLA`、`io:CRCL` 及 `flx:xyz-TSLA` -> `FLX:XYZ-TSLA`、`io:xyz-CRCL` -> `IO:XYZ-CRCL` 等非 xyz DEX 命名空间下级形态；不修改 `to_api_name`、精度、策略、风控或 Rust/Go 代码。
    - 验证结果：
      1. 定向回归测试：`quant/tests/test_hl_infra_hardening.py` 与 `quant/tests/test_hl_signal_auditor.py` 13/13 PASS；
      2. 覆盖 5 标的（CRWV/GME/HIMS/SAMSUNG/SOXL）及 BTC/ETH/SOL 反向转换；
      3. 覆盖 `flx:xyz-TSLA`、`io:xyz-CRCL` 边界保护用例，确认与基线 36d59e9 行为 100% 保持；
      4. 私有 SQLite 实测验证 `check_candles_freshness` 中同一新鲜数据传入 `CRWV` 与 `xyz:CRWV` 均返回 `FRESH`，缺失标的仍返回 `NO_DATA`。
    - 96 对 93 笔历史成交定性更正：
      1. 主干对照：在主干 `origin/main @ 36d59e9` 运行全量 `pytest quant/tests`，365 PASS (0 failed, 5 skipped)；
      2. 候选验证：在候选分支上运行 `test_duckdb_parquet_pipeline.py` 与 `test_modular_backtest_pipeline.py` 全部 17/17 PASS，其中 `test_pipeline_baseline_parity`、`test_pipeline_duckdb_baseline_parity`、`test_pipeline_rust_backend_baseline_parity` 均为 96 笔成交（100% 对齐基准），`test_pipeline_ablation_passthrough_gate` 严格为 135 笔；
      3. 定性结论：本轮在基准回归与全量套件中均严格产出 96 笔成交（与主干 100% 一致），93 笔未再次复现；历史单次运行 93 笔的具体根因未定位，不在看板断定为数据污染；严格保持 96 笔与 135 笔断言不变。
    - 新鲜数据与两套输入分立：
      1. agy报告源库只读未动；codex事后只读取证MAX(ts)=2026-10-08 06:00:00、mtime仍10-08，补存当前SHA。缺少本次门禁执行前后的全量源指纹，不把事后统计写成独立证明全过程原库不变；
      2. scratch私有alpha_os.db经公开无需凭据API刷新104标的，日志返回20,899条行情记录，含别名落库41,798行，并非20,899根独立新增且全部闭合的K线。事后副本379,691行、MAX(ts)=2026-10-15 08:00:00；198行是刷新结束08:15:39时尚未收盘的08:00 bar。该刷新路径未过滤open_time+1h>now；本单只校准证据，不扩大成生产故障结论；
      3. DATA/ops通过XNLH_DATA_DIR读取scratch/fresh_data，私有hyperliquid_1h.db指向同目录alpha_os.db；pytest的conftest另设临时目录，历史测试有路径回退，并使用worktree的universe副本及root/data链接。两类输入有意分开，但缺各子进程实际命中/逻辑指纹清单，不能称所有测试严格隔离；源码中已知路径回退继续由独立计划bd4ff36处理，本单不改路径。
    - 全量门禁验证：
      - `code_check.py --full` 取得 **13/13 PASS**（总耗时 465.96s）：
        - `[PASS] BLIND` (40.76s) — Total Return: +14.55% | U-1 guard ON
        - `[PASS] DATA` (3.84s) — 核心 [('SNDK', 4580), ('SPCX', 3533)], universe 175 标的, hyperliquid_1h 212 标的 (最新 0.0 天前)
        - `[PASS] SYNTAX` (1.05s) — 140 files
        - `[PASS] F821` (0.16s) — all clean
        - `[PASS] PARAM_AUDIT` (2.78s) — 52/52 吻合
        - `[PASS] TESTS` (367.40s) — 367 passed, 5 skipped in 365.99s
        - `[PASS] PARITY_CONTRACT` (3.35s) — 2 passed, 20 deselected
        - `[PASS] INTEGRATION` (18.02s) — 6 PASS / 0 FAIL
        - `[PASS] RUST_PARITY` (4.55s) — 0 discrepancies
        - `[PASS] RUST_CONTRACT` (0.96s) — ERROR 0 / WARN 14
        - `[PASS] OPS_PARITY` (16.52s) — ALL OPS PARITY CHECKS PASSED (100% Match)
        - `[PASS] GO` (6.23s) — 静态同源 / vet / test / build 全通
        - `[PASS] DOCS_AUDIT` (0.34s) — 100% 同源无过时残留
    - 停止与审批边界：
      - 本单停止于已复现 Python 符号反向转换最小修复与完整发布验证证据归档；
      - 严禁借机扩大至三端重构、拔软链或物理库路径搬迁；
      - 整个 `T-OPS-32` 总项继续保留 `phase1_partial_evidence_accepted_path_plan_pending`，不勾完成；
      - 候选仅推送到独立分支，未合入 main，未连接或操作生产。
  - **codex最终验收（2026-10-15 09:14:18 UTC登记）**：对象eee8b50；业务代码与两测试文件逐字节等同此前已独立36项通过的6a955c3，本轮复用该结果，不重复跑全量。直接读取agy原始task-84412.log，13/13、367 passed/5 skipped、465.96s与报告逐项一致；首轮12/13 OPS_PARITY失败也留证。补正闭合bar/记录数及输入隔离表述，归档事后输入指纹、来源和原始门禁输出。符号最小修复验收通过，统一候选codex/T-OPS-32-python-xyz-acceptance待批准合入；历史93根因、总项路径计划及L3独立构建缺口继续保留，未部署。详见[发布验证验收](../../archive/docs/T_OPS_32_PYTHON_XYZ_RELEASE_ACCEPTANCE_20261015.md)。
  - **离线回测数据源边界审阅返工与验证（2026-10-15 14:18:00 UTC，agy）**：
    - 分支：`agy/T-OPS-32-backtest-source-boundary-rework`（基于 `main@2eb4818`）。
    - 针对 codex 审阅意见（`codex/T-OPS-32-backtest-source-review@e697a2e` 与 `codex/T-OPS-32-source-rework-review@a72f868`）完成五项返工：
      1. R1 环境变量与入参边界统一：`data_dir > XNLH_DATA_DIR > 未配置时自动发现`；`resolve_valid_db_path` 在指定目录缺所需库时直接抛出 `FileNotFoundError`（`required=False` 时返回 `None`），绝不跨目录回退读取旧库；
      2. R2 评估库同边界隔离：`BacktestContext.db_path_universe` 优先使用显式文件覆盖；指定 `data_dir`/`XNLH_DATA_DIR` 时严格锚定指定目录，缺库绝不回退到外部全局 `_DB_PATH`；消费处明确校验；
      3. R3 解决 None 路径导致指纹崩溃：`source_versions` 与 `input_manifest` 安全忽略 None 路径；`engine.py` 纯 catalog 回测在 manifest 中记录真实 catalog 对象，真实 `engine.run()` 纯 catalog 入口完整跑通；缺少必需输入明确报错；
      4. R4 恢复关键对账单测与消除缺库 skip：`test_duckdb_parquet_pipeline.py` 新增 `duckdb_baseline_dbs` 私有备份 fixture，恢复 3 个关键对账单测（12/12 PASS，0 skipped）；`test_backtest_source_boundary.py` 新增覆盖 R1~R3 边界与反向用例；
      5. R5 补齐缺 alpha 消费者边界与默认选池隔离：指定 `data_dir` 缺 `alpha_os.db` 时严格锚定指定目录，绝不置 `None` 重新开启全局库回退；`MomentumV2UniverseOperator.select` 消费前校验物理文件，缺失立即抛出 `FileNotFoundError`；`BreadthGateOperator.evaluate` 缺库抛出携带目标路径的 `RuntimeError`；不消费 alpha 的纯 catalog 与 Static+PassThrough 保持可用，显式 `db_path_alpha` 覆盖保持生效；补齐 5 项反向边界单测（单模块 19 passed，0 skipped），断言无外部 B 库连接亦无 `_STOCK_PERP_DB_PATH` 兜底。
    - 历史 93 笔定性收窄：
      - 撤回“已确认数据污染”或单方断言，更正表述为：“本轮未复现，历史根因未定位”；
      - 当前候选在基准回归与消融实验中严格输出 96 笔成交与 135 笔消融断言（100% 对齐基准）。
    - 验证结果：
      - 定向测试：22 passed in 29.98s（`test_backtest_source_boundary.py` 19 项，3 个关键基准对账用例全部恢复并 100% 通过，0 skipped）；
      - 全量门禁：`XNLH_DATA_DIR=/mnt/d/XNLH/scratch/fresh_data python quant/scripts/code_check.py --full` 完整通过，**13/13 PASS**（总耗时 208.93s，exit code 0）；
      - TESTS 381 passed, 10 skipped in 124.53s（1项缺alpha_os.db历史用例、3项已归档环境依赖、3项pyo3数据缺口、2项Node缺口、1项无fresh release二进制，均属既有环境跳过，回测数据源相关单测 0 skipped）；
      - 详细报告见 [T-OPS-32 数据源边界修复报告](../../archive/docs/T_OPS_32_BACKTEST_SOURCE_BOUNDARY_20261015.md)；
      - 本子项已由用户明确批准合入 main@0a35148；整个 `T-OPS-32` 路径整理总项继续保留 `phase1_partial_evidence_accepted_path_plan_pending`，不勾完成。
  - **codex非回测路径限定验收（2026-10-16）**：agy@63ce16b修正Universe/Dashboard回退、Go诊断路径、Rust目录/子命令差异与feed_watch默认路径；codex补完整执行驱动并独立三场景复测，进程0。限定核查结束，保持布局；例外未修复，生产命中未知，总项不勾完成、不自动开重构。统一候选codex/T-OPS-20261016-path-acceptance仅文档待批；详见[校准报告及独立验收](../../archive/docs/T_OPS_32_NON_BACKTEST_PATHS_20261016.md)、[原预审](../../archive/docs/T_OPS_32_NON_BACKTEST_PREREVIEW_CODEX_20261016.md)。

- [x] `T-OPS-28` **`quant/trading/` 闭包外退役模块归档**: `done` (12 个历史执行层模块无损移入 `archive/legacy/trading/`，通过 `__init__.py` 透明挂载兼容历史回归单测，主业务目录瘦身 50%)

- [x] `T-RES-08` **新一代模块化混合回测底座与实验分析体系 (M1~M5)**: `done` (branch `agy/T-RES-08-modular-backtest-engine-foundation`)
  - **动因**: 旧单体回测脚本耦合度高、缺乏乐高式插拔验证与实验版本化台账。
  - **交付**:
    1. M1: DuckDB / Parquet 列存投影与谓词下推适配层 (`DuckDBCatalog`)；
    2. M2: `SignalEvent` 强类型全周期契约与毫秒物理时钟防前视校验；
    3. M3: Rust 撮合内核直连 (`quant_rs`)，Plan C 算子双后端对账基线 0 偏差 (76笔/+28.58%/-4.12% MDD)；
    4. M4: 微观物理防线 (`guards.rs`, `multi_res.rs`)，集成容量硬拦截、冲击滑点、执行时延与跳空惩罚；
    5. M5: `BacktestReporter` 富看板与 Markdown 导出，`ExperimentStore` 支持标签过滤与基线差分对比 (`experiments.db`)。
  - **属性**: 纯离线回测与投研基础设施，不触碰生产实盘。

---

### 四、日常运维巡检 Checklist（日常运行抽查，非待办工单）

> 本节为日常巡检核对项，不作为工程阻塞工单，按生产查验硬指标执行。

- [ ] `T-OBS-16` **盯首笔真实成交**: 产生新交易时核验 SL 挂单与 `[SL-Guard]` 触发日志。
- [ ] `T-OBS-17` **门禁状态翻转日志核验**: 关注每日 07:15 UTC `Breadth Gate` 计算与 Telegram 推送。
- [ ] `T-OBS-18` **实盘成交滑点与执行质量核查**: 仅在产生交易后取生产库 `.backup` 只读副本抽查。
- [ ] `T-OBS-19` / `T-OBS-24` **健康度与降级标记抽查**: 检查是否出现 `positions_degraded` 或 preflight 降级警告。

---

### 五、挂起 / 冻结 / 历史归档区

#### 1. 权限与敏感配置冻结
- [ ] `T-SEC-01` **收紧 agent 对生产服务器权限边界**: `frozen`（用户 10-01 决定暂不修改 sudoers / 暂不建专用 key）。
- [ ] `T-SEC-02` **清理 `authorized_keys` 来源不明公钥**: `frozen`（用户 09-30 决定暂不删除）。

#### 2. 过度工程无限期挂起
- [ ] `T-OPS-07` / `T-OPS-06` **Rust 状态机重写换池调度**: `suspended`
  - **说明**: Python `run_daily.py` 换池历经多月运行平稳，全 Rust 重构状态机投入产出比极低且引入新风险，无限期挂起；生产继续由 Python 调度。
- [ ] `T-OPS-14` **面板降权 + 主 `.env` 文件系统层隔离**: `suspended`（配合 T-SEC-01 冻结）。
- [ ] `T-TEST-04` **信号同源 ±1 tick 边界测试**: `suspended`（非核心阻断）。

#### 3. 远期投研规约剥离
- `T-RES-04` (Bonferroni 分母=158) / `T-RES-05` (独立子账户方案) / `T-RES-06` (60天向前记录) / `T-RES-07` (H1-H4 规格):
  - **说明**: 属于远期独立 Alpha 投研方法论规范，当前实盘仅运行 Plan C 单一策略，主看板不挂活跃工单；规范全文由 [`quant/research/README.md`](../research/README.md) 单一事实源维护。

#### 4. 本轮（2026-10-07）收官结项与环境清理
- [x] `T-OPS-31` **全库数据清单与跨语言环境基线梳理**: `done` (入账 [quant/data/README.md](../data/README.md))
- [x] `T-OPS-22` **本地 `data/` 陈旧镜像隔离标记**: `done` (创建 `data/README.mirror`，明确离线快照严禁推断线上)
- [x] `T-DOC-31` / `T-DOC-32` **任务总看板理顺与大脱水**: `done` (清退 19 项虚胖噪音，聚焦换池与高危防身)
- [x] `T-OBS-23` **引擎日志 UTC 时间戳规范化**: `done` (已随 `e1f9884` 部署上线并稳定运行)
- [x] `T-OBS-20` **Gate 无数据新鲜度日志拦截**: `done` (已实证拦截并记录 `[Gate]` 日志)
- [x] `T-OPS-26` **breadth --refresh 证据误读澄清**: `done` (已合入主干 `main`)
- [x] **5 个僵尸/过期分支物理清理**: `done` (`dsh/T-OPS-26`, `omp/T-RES-02`, `omp/T-RES-04`, `agy/T-FIX-27`, `agy/T-RES-01` 均已物理删除)
- [x] `T-CLEAN-01` **全仓归档与备份去杂与设计改动总索引确立**: `done` (物理清退 356MB 外部分散旧备份与无用草稿，确立唯一法定 `archive/` 入口，全面重构 `archive/README.md` 架构演进台账)
- [x] `T-CLEAN-02` **根除幽灵空目录自动创建病根与冷数据清退**: `done` (移除 `quant/config/settings.py` 顶层自动 mkdir 副作用，物理删除 `logs/`、`reports/`、`data/backup/` 与 1.5GB 离线冷切片)

#### 5. 历史归档索引指针
- 完整原文精简自 `origin/main@85c6264` 之 `TASK_BOARD.md`，详尽流水见对应归档：
  - [2026-09-24 ~ 2026-10-06 历史已结项流水 (`archive/docs/TASK_BOARD_20261006.md`)](../../archive/docs/TASK_BOARD_20261006.md)
  - [2026-09-23 轮次历史已结项流水 (`archive/docs/TASK_BOARD_20260923.md`)](../../archive/docs/TASK_BOARD_20260923.md)
  - [2026-09-20 及之前历史任务归档 (`archive/docs/TASK_BOARD_20260920.md`)](../../archive/docs/TASK_BOARD_20260920.md)
