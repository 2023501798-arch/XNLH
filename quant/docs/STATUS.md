# XNLH 运行与版本状态

> 更新：2026-11-03，codex。本批仅面板双文件发布，独立服务/静态后检至2026-11-02 17:58:27 UTC；没有新增生产财务读库。real财务/二进制核验仍按此前获准副本时点，下方原记录保留。
> 工作队列见 [TASK_BOARD](TASK_BOARD.md)，系统职责与历史依据见 [阶段知识总览](../../archive/docs/SYSTEM_KNOWLEDGE_20261101.md)。

## 当前状态（2026-11-08 09:2x，整理进行中）

引擎仍停，录制器在录。整理已做完阶段 0、6、1：主干打标签、证据材料移出、突破定时任务停掉，只保留全宇宙小时线刷新。[完整记录](DECISIONS.md#decision-dec-20261108-03-restructure)

## 上一次变更（2026-11-08 08:04，链上录制器上线）

xnlh-real 仍停。新增 `xnlh-onchain-recorder` 只读录制结果市场和最活跃永续，数据保留 3 天，本机每天拉回。[完整记录](DECISIONS.md#decision-dec-20261108-02-onchain-recorder)

## 上一次变更（2026-11-08 04:2x，引擎已停）

突破策略验证失败，xnlh-real 已停并禁用，空仓。4 条推送定时任务暂停，其余照常。[完整记录](DECISIONS.md#decision-dec-20261108-01-breakout-stop)

## 上一次发布（2026-11-07 15:54，手账版面板）

来源b0b3b047已合main。替换面板 4 个文件并新增 2 个字体，面板已重启；real 43ad33c6、ops cfedd3d6 未变未重启。[完整记录](DECISIONS.md#decision-dec-20261107-09-panel-notebook)

## 上一次发布（2026-11-07 13:2x，1m 完成判定）

来源d999f643已合main。sync_candles_1m.py 25e6d904；real 43ad33c6、ops cfedd3d6 未变未重启。[完整记录](DECISIONS.md#decision-dec-20261107-08-review-followup)

## 上一次发布（2026-11-07 11:56，每日 1m K 线）

来源c5bda515已合main。新增脚本 sync_candles_1m.py 5bf57b80 和一行 crontab；real 43ad33c6、ops cfedd3d6 未变未重启。[完整记录](DECISIONS.md#decision-dec-20261107-07-candles-1m)

## 上一次发布（2026-11-07 08:30，零权益风控和外部平仓）

来源217c727e已合main。real运行/磁盘SHA 43ad33c63e94a482193b951f0026ed4efd975ceb64d73cc5bff15b6a8a0e93df，08:30:13 UTC启动PID3204058。ops cfedd3d6。成交39笔、连亏4、权益752.686439、空仓。[完整记录](DECISIONS.md#decision-dec-20261107-06-zero-equity)

## 上一次发布（2026-11-07 07:07，定时备份和 ops）

来源9eb8f089已合main。ops 23893d17；real cabb5c1b 未变未重启。[完整记录](DECISIONS.md#decision-dec-20261107-05-backup-schedule)

## 上一次发布（2026-11-07 06:18，统一 Telegram，门禁 13 道）

来源fd73a30b已合main。real运行/磁盘SHA cabb5c1b8f1698dad4ef758cebd00878f7ad5f470e322470f02743d2fb919b78，06:18:01 UTC启动PID3189685。ops e06b3792；alert 25ad9dd3、check_breadth 655531fd、manifest b839f668。成交39笔、连亏4、权益752.686439、空仓。[完整记录](DECISIONS.md#decision-dec-20261107-04-one-telegram)

## 上一次发布（2026-11-07 03:16，删除 Go，引擎改告警文案）

来源69760ef1已合main。real运行/磁盘SHA bc4709d09fd08d748056ffb190cf1ddfbf0d2b4752ff84836f2eac3363fba9ce，03:16:33 UTC启动PID3179611。ops fd8ac7b1未变。成交39笔、连亏4、权益752.686439、空仓。[完整记录](DECISIONS.md#decision-dec-20261107-03-remove-go)

## 上一次发布（2026-11-07 02:38，精简和新 xnlh-ops）

来源2199c7d8已合main。real 2f9d0508 未变未重启；ops fd8ac7b1；run_daily 601cec49、trading/__init__ 74d5d21a、contracts/manifest dd5c0411。[完整记录](DECISIONS.md#decision-dec-20261107-02-subtraction)

## 上一次发布（2026-11-06 22:25，周二流程与备份）

来源c400db74已合main。只替换 run_daily/db/registry/hl client/面板 app 五个文件，real（2f9d0508）与 ops（08aa8df1）未变，面板 22:25:25 重启。本机备份在 D:\XNLH-backup，未排定时。[完整记录](DECISIONS.md#decision-dec-20261107-01-rotation-recovery)

## 上一次发布（2026-11-06 15:19，后端修复总分支）

来源8441365e已合main并部署。real运行/磁盘SHA 2f9d050822c1019469e75801e457da2908b22f8f2088ae504bdc68cd40f5398c，15:19:25 UTC启动PID3156574。xnlh-ops 08aa8df1…，面板app 9a3a4523…、JS 43e9ddba…、CSS 528c90be…、alert.py 69db95e8…，dashboard 15:26:38重启。后检15:28:55：成交39、连亏4、权益752.686439、peak 805.651642、kill 0、空仓、未结案0，doctor 0问题。[完整记录](DECISIONS.md#decision-dec-20261106-03-backend-all)

## 上一次 real 发布（2026-11-06 04:09）

来源da781b1已部署，运行/磁盘SHA 62ff2749dee88c0cf90672f55a4fbfd7be1d6ba0eaede5d02d8db002a262e9e4，04:09:46 UTC启动PID3139603。成交39笔、连亏4、权益752.686439、空仓、未结案0（04:11 UTC）。xnlh-ops仍为a7068e7c，未升级。[完整记录](DECISIONS.md#decision-dec-20261106-02-stuck-evidence)；同日较早发布见[DEC-20261106-01](DECISIONS.md#decision-dec-20261106-01-entry-scope)。

## 更早 real 发布（2026-11-05）

来源2d190a6候选已部署，06:09:28 UTC启动PID3112810，运行/磁盘新SHA96fd37935da2e2566e042c4a60b34acd90877ecb03621a823aee418fbdd90e45。06:09:40自动解除NBIS历史快照误判隔离。06:10:10只读部署后备份为权益780.995996/FLAT0/成交35，成交全表摘要与前副本一致；KORU启动信号BLOCKED/EOD，无补开。独立服务/心跳后检至06:21:26，06:21:29暂存CLEAN。源码及发布记录仍在候选分支待用户批准合入主干。[完整记录](../../archive/docs/NBIS_REDUCTION_SNAPSHOT_CODEX_20261105.md)。

## 版本一览

| 层次 | 版本 / 位置 | 时间与含义 |
|---|---|---|
| 已记录的源码合入 | 面板候选043f9e9及本次收尾记录 | user明确“合入吧”，从e1feecd快进归集面板修复与发布收据 |
| 最近已记录的生产 dashboard | 发布源4a18c3c候选；app05500d66…、JS247ee945…；master3075214/worker3075216 | 2026-11-02 17:56:11 UTC启动，后检至2026-11-02 17:58:27 UTC active/running/NRestarts0；未认证401，未访问认证财务API |
| 最近已记录的生产 real | 业务源d1cca80；运行/磁盘0f095a4a…；PID3070170 | 2026-11-02 11:35:16 UTC启动；后检至2026-11-02 11:38:38 UTC，KORU已自动补记；非持续在线保证 |
| 已交付的共同底座 | U1/U2/U3 来源 02defae；10-29 发布 | 详见[部署执行收据](../../archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md#9-生产部署执行收据)；常规 DST 后续另有发布 |
| 本地业务候选 | agy/T-FEAT-20261031-multi-dex-rebase：5139141 | 2026-11-01 本地工作树核对；M1–M3 整合候选未进入当前主干，不作为线上版本 |
| 本批维护候选 | codex/T-CLOSE-20261101-maintenance | 文档导航、本地环境检查、独立运行概览与门禁收据已归集；尚未合入/采用，联合13/13已通过，见[收尾记录](../../archive/docs/MAINTENANCE_CLOSEOUT_CODEX_20261101.md)；不代表云端更新 |


## 最新面板发布（2026-11-02 17:56 UTC）

- 来源4a18c3c候选已按user“部署吧”发布两件；user随后明确“合入吧”，源码与收据随本次快进合入main。新master3075214、worker3075216，后检至2026-11-02 17:58:27 UTC服务与文件核验通过。
- app.py与panel.js为新05500d66…/247ee945…；背景、视频、HTML/CSS与Gunicorn配置摘要/元数据保持；只停启dashboard，real3070170/collector2976573及其启动时间未变。
- 专属暂存已清理；旧件保留/opt/xnlh/backup/deploy-dashboard-data-20261103-4a18c3c，未执行回滚。本批没有生产读库/凭据/认证财务API；下方旧金融数值不升级为当前值。[完整发布收据](../../archive/docs/DASHBOARD_DATA_RELEASE_CODEX_20261103.md)。

## 最新生产锚点（2026-11-02，手动平仓real单件发布）

- 11:35:16 UTC新real启动，PID3070170；运行/磁盘均0f095a4ae237c1b502a08ef2b3510c7bda9e3d96c9c63ed7084b450b20da24ad，最终2026-11-02 11:38:38 UTC仍active/running/NRestarts0，参数签名保持。
- 实际引擎恢复KORU：trades28→29、external_close_pending_KORU消除；真实退出05:51:54/均价11.944。配置净额0.610670634、配置费0.052329366；公开实际费后0.488601另记，不冒称同口径。
- 后检副本equity=capital762.743071、FLAT0、peak805.651642、kill0/连亏0/GateOFF保持；没有第二次扣余额。dashboard/collector进程和面板两件文件未变，既有面板时窗更新仍待发布。
- 本批暂存CLEAN、旧real6cfdbae3备份保留。[完整发布收据](../../archive/docs/MANUAL_CLOSE_RELEASE_CODEX_20261102.md#实际发布完成收据)。业务198e444已合；发布记录获user本轮“合入”批准归集主干。下方保留旧版带时点锚点，旧“KORU未决”不作为当前未修状态。

## 本批生产锚点（2026-11-02，real-only）

- 新real于08:25:59 UTC启动：PID3068210，active/running、NRestarts0；运行与磁盘SHA256均为 `6cfdbae3cae1289506c6574a1d23ad4773abf935e9a00ab8dd5a1e65d553e189`。nonce与新触发/闭合bar入口修复已发布。
- 后检副本权益/仓位同拍08:34:47 UTC：equity=capital762.743071，FLAT0；peak805.651642、熔断0、连亏0、GateOFF/B0.2571；trades28和KORU外部平仓未决1项保留，手动平仓对账未因本次发布自动修复。
- dashboard PID3059329、collector PID2976573及启动时间均保持；面板JS/HTML未换，日期时窗说明修复仍待发布。没有手动试单、改参数、开Gate或回滚。
- 远端批次暂存08:35:12 UTC已清理；有效旧件回退 `/opt/xnlh/backup/deploy-nonce-entry-clock-8b434e9/bin/xnlh-real`（旧SHA f288a940…）。[本批完整收据](../../archive/docs/NONCE_ENTRY_CLOCK_RELEASE_CODEX_20261102.md#real-only实际部署完成收据)，发布记录在独立分支待合。

## 当前功能状态

- 实盘为 Rust xnlh-real；Python 承担选股、行情采集、只读面板，Go 为运维工具。
- 账户证据、手续费侧账、退出审计、本金候选已有实现与发布；原口径和修订记录分别保留。
- 资金费归属/最终性、真实成本切换连亏政策、资金流中性 NAV 风控未启用。
- Q/E/L 十三项和自然成交/换池观察见任务面板；不以无交易或无 ERROR 代替业务验收。

## 最近已记录的生产核查（2026-10-30 05:52 UTC）

- 主干业务22b0b02、发布记录4172372；常规美股参考/触发bar/EOD按日期切换冬夏时窗，见[DEC-20261030-02](DECISIONS.md)。
- 本会话05:52:14 UTC只读SSH复核：real PID2994416、active/running、NRestarts0；磁盘与/proc/2994416/exe均为f288a940c2136f6b49a4da1a72ecf992911d0e93264bfe57401c8e2a0d403b56。
- 线上signal_builder.py为0310b780fa620d95b69a3c912f898833247bd05fa1a9287f358242f1fd5ba8f2；panel.js为c1dcb814db9d9f870697069e895432c667d048d18a1e8958e70f78a5c1bbee22，与22b0b02 Git blob相同。
- 05:51:53 UTC日志心跳755.41/0仓。只是日志读数；本批未取数据库副本，不将先前764.841172或连亏3当当前财务核验值。dashboard仅按4172372保留已重启记录，本次没有独立重新核对其PID。
- 当前real回退原件按发布记录为/opt/xnlh/bin/xnlh-real.bak-20261030；更早备份按各批来源保留，不能将旧批回退当作当前完整回退。
- [共享底座10-29执行收据](../../archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md#9-生产部署执行收据)证明U1/U2/U3已发布；以下旧PID/SHA/权益均按各自时点解释。

<a id="status-history"></a>

## 历史版本与专项记录

按原时点保留，不覆盖上方版本分层。展开任一记录可查当时的 PID、文件摘要、余额与证据范围。

<details>
<summary>展开事故恢复时点锚点（2026-10-30 00:47 UTC，历史）</summary>

## 事故恢复时点锚点（2026-10-30 00:47 UTC，历史）

- real：a12c54b225efcdf3fc613033df0cb83173adc4f71369a1ce5a7cb92e4c5d0cb9，PID2989310、active/running、NRestarts0；00:44:41 UTC启动，00:47:00再核。构建源3d5803b，部署从ee87963候选执行，user已明确批准本批代码与部署记录快进合入main；受测业务源码保持。
- 真实事故恢复：00:44:53 UTC三笔止损自动补记；两份后检均23笔、连亏3、pending0；最新副本00:46:28 UTC权益764.841172、FLAT0仓，峰值/熔断/Gate原值保持。
- dashboard2976648与collector2976573保持；ops a7068e7c…、app8536ae14…、panel35d4f3a5…保持。线上未认证401；未执行线上认证财务API。
- 回退留底 /opt/xnlh/backup/deploy-live-ledger-3d5803b/，本批远端暂存已清。部署记录、SHA、真实金额和副本时效边界见[事故发布收据](../../archive/docs/LIVE_TRADE_LOSS_LEDGER_INCIDENT_CODEX_20261030.md#6-已授权生产部署与真实恢复2026-10-30)。

下面保留的10-28及更早表格是当时记录，不覆盖上述新锚点。

</details>

<details>
<summary>展开早前仓内与交付身份（保留10-28记录）</summary>

## 早前仓内与交付身份（保留10-28记录）

| 项目 | 最近可引用事实 | 来源 / 时间 |
|---|---|---|
| 最近合入业务版本 | origin/main 9513ef0474e20558fa184e92b8cc6f00469abcc1，含c9e818c及日历A底座 | 按用户批准快进；本次发布记录另分支待合 |
| 门禁镜像补足 | b92e684 已为主干祖先，本地工具无需生产部署 | [最终业务源 83009fe 收据](../../archive/docs/gate-shm-equivalence-20261026/full.json) |
| 最近完整代码门禁 | 日历A底座9513ef0：标准原命令最终13/13，691 passed / 5 skipped，直接退出0 | 2026-10-28，外部单调95.58秒；早前失败/诊断轮保留，偶发测试根因未明；[完整收据](../../archive/docs/market-clock-a-release-20261028/gate-v5/receipt.json) |
| real 最近已核文件摘要 | ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e | 10-28 11:44:46 UTC 再核文件及运行进程摘要一致；PID2855416未重启 |
| ops 最近已核文件摘要 | d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f | 10-28 11:44:46 UTC 再核磁盘摘要；不是 Go xnlh-ctl |
| Python 现役交付 | 日历A的app.py、market_calendar.py、两份JSON、panel.js已从9513ef0发布；runtime_status.py/collector源码保持 | [本次发布](../../archive/docs/T_DEP_20261028_CALENDAR_A_CODEX.md)；面板无新增运行区，Rust模型/执行时窗未切换 |

源码、磁盘产物、进程载入版本和事件验收是不同事实；本地主干更新不意味云端自动升级。
文件/服务原始材料见 [10-26 核对](../../archive/docs/ENGINEERING_CLOSEOUT_REVIEW_CODEX_20261026.md)。

</details>

<details>
<summary>展开早前生产日志观察（保留原时点）</summary>

## 早前生产日志观察（保留原时点）

取自本会话 2026-10-27 04:24–04:30 UTC 只读服务/日志输出（北京时间 12:24–12:30）。
阶段二另于05:20:55 UTC复核文件/服务，三个PID与下表相同；[实物清单](../../archive/docs/SYSTEM_PHYSICAL_INVENTORY_20261027.md)。以下04:24–04:30账户/门禁数值仍只来自当时日志，不是新数据库副本财务验收。

| 项目 | 当时观察 |
|---|---|
| xnlh-real | active/running，PID 2855416，NRestarts=0；启动 10-25 05:09:37 UTC |
| xnlh-dashboard | active/running，PID 2900248，NRestarts=0；启动 10-26 10:04:36 UTC |
| xnlh-market-collector | active/running，PID 2903448，NRestarts=0；启动 10-26 12:16:07 UTC |
| 引擎心跳 | 04:29:11 UTC 日志显示 Equity $785.76、Positions 0、Exposure 0%；未独立核对交易所/主库 |
| 定时巡检 | heartbeat.log 04:25:01 UTC 记录 OK；监控池 CRWV/GME/HIMS/SAMSUNG/SOXL |
| 广度门禁 | 04:00:02 UTC 引擎记 CLOSED / ON；day=10-26、B=0.1，不是今天重算值 |
| 行情 WS | 尾段有断开及后续 Connected/AllMids 订阅记录，未据此证明行情完整覆盖 |
| 采集器 | 04:16 UTC 有两类数据 TTL 日志；不是 K 线已更新的证明 |
| 换池日志 | universe.log 当时为空，不能据此判今天已换池或失败 |
| 磁盘 | 根分区约 29% 使用 |

上面是早前工具/日志取证时点；A批已修复并采用上述巡检入口的副本边界，当前工具状态见后文。只读元数据和运行日志不替代生产副本财务核查。

</details>

<details>
<summary>展开调查补充（不更新为实时财务验收）</summary>

## 调查补充（不更新为实时财务验收）

- 现役调用和六条数据链已梳理，见[调查报告](../../archive/docs/SYSTEM_SURVEY_20261027.md)；后续候选 A/B/C 见 TASK_BOARD。
- 两条 03:00/03:10 UTC 计划已辨明为账本/选股库备份，不再是未归属任务；恢复能力未验。
- 面板由Gunicorn提供；本次后端发布已去掉dca残留，原前端布局保持。页面报价、引擎输入与采样文件不能合用一个健康结论。
- 服务用户均为 admin；5002 全 IPv4 监听、未认证请求 401。未核公网 TLS/防火墙与实际钱包授权。
- 这组补充来自本会话只读返回，完整独立原始转录未留存；[证据分级](../../archive/docs/system-survey-20261027/runtime.json)。

</details>

<details>
<summary>展开已采用的本地Go巡检工具</summary>

## 已采用的本地Go巡检工具

- c9e818c已合入；本地xnlh-ctl现为ea914351…，与3c74b63最终门禁产物相同，version/help通过；旧25f20fdc…保存在bin/xnlh-ctl.bak-25f20fdc。
- 本次修过的check/status/doctor/diff将远端服务/日志与明确本地副本分开，读错不填正常，diff不自动创建生产备份；其他入口按各自实际目标授权。
- [采用及发布收据](../../archive/docs/T_DEP_20261028_DASHBOARD_BACKEND_CODEX.md)。没有替换云端Rust ops或部署Go serve。

</details>

<details>
<summary>展开后端状态接口已发布（c9e818c历史批次）</summary>

## 后端状态接口已发布（c9e818c历史批次）

- 按用户要求保留B后端成果，原面板不加运行区。c9e818c的app.py/runtime_status.py已发布；前端、Rust和collector未随本批替换。
- dashboard现为PID2934780，2026-10-27 16:49:44 UTC启动；独立后检和暂存清理后active/running/NRestarts0，real2855416/collector2903448保持。
- 新源SHA、401认证边界、三个服务/十种任务登记结构已核对；没有读生产数据库或认证财务API，不更新资金/持仓/Gate数值。首次末项动态ExecStart校验误报及只读补证完整保留。
- [执行记录](../../archive/docs/T_DEP_20261028_DASHBOARD_BACKEND_CODEX.md) / [系统示意图](../../archive/docs/SYSTEM_FLOW_20261028.md)。[原黑底方案截图](../../archive/docs/DASHBOARD_RUNTIME_CODEX_20261027.md)是已撤回的历史方案。

</details>

<details>
<summary>展开日历A发布完成（10-28 11:44:46 UTC快照）</summary>

## 日历A发布完成（10-28 11:44:46 UTC快照）

- 来源9513ef0，五件Python日历/面板文件已发布；前述c9批次dashboard PID2934780是历史记录，已由本次新进程替代。
- dashboard PID2955182、collector PID2955183，11:42:39 UTC启动；active/running/NRestarts0，Gunicorn有worker、未认证API401。两类采样文件11:44:41 UTC继续更新，只查元数据，不代表完整行情覆盖。
- real PID2855416与运行/磁盘摘要保持，ops未替换；原HTML/CSS、unit/cron、collector源码保持。日历规则与UTC生成表摘要、五件源码/权限/属主后检通过。
- 正股冬夏令时、假期/提前收盘在共享日历显示与查询中生效；Rust突破模型/执行仍为旧fixed_utc，本次没有完成B批模型切换。
- 早前SSH/SCP失败保留；本次/tmp专属目录已清理，backup/calendar-a-9513ef0-20261028留底。没有读生产库/凭据、取副本、执行认证财务API或真实回滚，不更新资金/Gate财务核验状态。
- [发布记录](../../archive/docs/T_DEP_20261028_CALENDAR_A_CODEX.md) / [后检](../../archive/docs/market-clock-a-release-20261028/resume-20261028/postcheck.json)。业务已经发布，本次记录尚待用户批准合入。

</details>

<details>
<summary>展开资产保留核对（C批，未删除）</summary>

## 资产保留核对（C批，未删除）

- 2026-10-27 14:42:12 UTC只读元数据：三个服务active/running，PID与前表相同；real运行/磁盘仍ad5ec661，ops磁盘仍d8df08e5。没有更新资金、持仓或门禁结论。
- 130项本地历史材料与现用开发环境保留。云端23项bin中3件同摘要副本列为待批准去重候选，另20件保留；发布备份47项、数据备份18项保留，6个0700目录未打开。
- 每日备份按星期槽命名；cron的+13清理条件不等于已验14份恢复点。未读备份内容、未演练恢复，不改保留配置。
- [逐项决定与精确三件清单](../../archive/docs/ASSET_RETENTION_CODEX_20261027.md)。C处置准备完成；没有实际清理、服务修改、部署或回滚。

</details>

<details>
<summary>展开历史与使用范围</summary>

## 历史与使用范围

旧资金、标的池、费率和构建记录按原日期保存在
[历史快照](../../archive/docs/system-boundaries-20261027/STATUS.before.md)，不再充当当前事实。
本地库是离线/研究数据，不能据此更新云端账户或运行状态。

</details>
