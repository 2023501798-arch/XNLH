# XNLH 运行与版本状态

> 更新：2026-10-29；维护者 codex。本页是带时点的事实快照，不是实时状态接口。
> 工作见 [TASK_BOARD](TASK_BOARD.md)，职责见 [系统边界图](../../archive/docs/SYSTEM_BOUNDARIES_20261027.md)。

## 仓内与交付身份

| 项目 | 最近可引用事实 | 来源 / 时间 |
|---|---|---|
| 最近合入业务版本 | origin/main 02defae029543373289d80b304c9014b42d94b31，含U1/U2/U3共享底座 | 按用户批准快进；本次发布记录另分支待合 |
| 门禁镜像补足 | b92e684 已为主干祖先，本地工具无需生产部署 | [最终业务源 83009fe 收据](../../archive/docs/gate-shm-equivalence-20261026/full.json) |
| 最近完整代码门禁 | 共享底座2e6156e：标准原命令13/13，769 passed / 5 skipped，直接退出0 | 2026-10-29，116.03秒；[完整收据](../../archive/docs/strategy-profiles-u3-20261029/full-gate-v1/receipt.json) |
| real 最近已核文件摘要 | aa8644abb9639f3d0d1b4b0a3b7ee7cd3c9794c743513ba81f41a852a20799e1 | 10-29 08:47:59 UTC运行/磁盘一致；PID2976505 |
| ops 最近已核文件摘要 | a7068e7c4bb78587cc84bcb6581c462a6ee9f69f9d23ed09779ff9c8b4001249 | 10-29 08:47:59 UTC磁盘摘要；不是Go xnlh-ctl |
| Python 现役交付 | 共享底座fbe4a2c：7份contracts、7件Python及panel.js配套发布；runtime_status.py/collector源码保持 | [本次发布](../../archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md)；面板无新增运行区，Rust模型/执行时窗未切换 |

源码、磁盘产物、进程载入版本和事件验收是不同事实；本地主干更新不意味云端自动升级。
文件/服务原始材料见 [10-26 核对](../../archive/docs/ENGINEERING_CLOSEOUT_REVIEW_CODEX_20261026.md)。

## 最近生产与副本核查（10-29带时点快照）

- 08:47:59 UTC三服务active/running、NRestarts0：real2976505、collector2976573、dashboard2976648；
  单元/启动参数摘要不变，独占锁、REST/WS、360bar同步与新心跳正常。
- 08:45:53 UTC部署后backup：最新08:45:35 equity/capital均785.76031、positions0，
  完整快照__FLAT__；peak805.651642、连亏0/未熔断、未决键空，trades20笔仍最新9月28日。
  前/临停前/停服中/部署后副本风险状态和标的池逐字段保持，双SHA/完整性及只读核查通过。
- 广度最新落盘OFF、asof10-29 06:00:00、b_now0.3714；不能继续把旧ON日志当当前状态，
  不从OFF推断强制成交，也未人工开门或试单。
- 08:46:32盘口/逐笔各20个分片有启动后更新；线上日历冬令时查询、36别名、profile/C-09读取通过，
  未认证静态401。没有读取凭据或执行认证财务API，未核交易所实时挂单。
- 发布17件，/tmp本批目录已清；回退原件保留backup/shared-foundation-fbe4a2c-20261029，未执行回滚。
  本地Go已采用，Go serve未部署，原面板布局与模型fixed_utc保持，时钟B仍未实施。
- [执行记录](../../archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md) /
  [后检汇总](../../archive/docs/shared-foundation-release-20261029/execution/verification.json)；发布记录在独立分支待合入。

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

## 调查补充（不更新为实时财务验收）

- 现役调用和六条数据链已梳理，见[调查报告](../../archive/docs/SYSTEM_SURVEY_20261027.md)；后续候选 A/B/C 见 TASK_BOARD。
- 两条 03:00/03:10 UTC 计划已辨明为账本/选股库备份，不再是未归属任务；恢复能力未验。
- 面板由Gunicorn提供；本次后端发布已去掉dca残留，原前端布局保持。页面报价、引擎输入与采样文件不能合用一个健康结论。
- 服务用户均为 admin；5002 全 IPv4 监听、未认证请求 401。未核公网 TLS/防火墙与实际钱包授权。
- 这组补充来自本会话只读返回，完整独立原始转录未留存；[证据分级](../../archive/docs/system-survey-20261027/runtime.json)。

## 已采用的本地Go巡检工具

- 本地xnlh-ctl现为023a2338…，来源fbe4a2c/业务02defae，构建与隔离version/calendar通过；旧ea914351留bin/xnlh-ctl.bak-shared-foundation-20261029-ea914351，早前25f20fdc备份也保留。
- 本次修过的check/status/doctor/diff将远端服务/日志与明确本地副本分开，读错不填正常，diff不自动创建生产备份；其他入口按各自实际目标授权。
- [本次采用及发布收据](../../archive/docs/T_DEP_20261029_SHARED_FOUNDATION_CODEX.md)。本次配套替换了云端Rust ops；未部署Go serve。

## 后端状态接口已发布（c9e818c历史批次）

- 按用户要求保留B后端成果，原面板不加运行区。c9e818c的app.py/runtime_status.py已发布；前端、Rust和collector未随本批替换。
- dashboard现为PID2934780，2026-10-27 16:49:44 UTC启动；独立后检和暂存清理后active/running/NRestarts0，real2855416/collector2903448保持。
- 新源SHA、401认证边界、三个服务/十种任务登记结构已核对；没有读生产数据库或认证财务API，不更新资金/持仓/Gate数值。首次末项动态ExecStart校验误报及只读补证完整保留。
- [执行记录](../../archive/docs/T_DEP_20261028_DASHBOARD_BACKEND_CODEX.md) / [系统示意图](../../archive/docs/SYSTEM_FLOW_20261028.md)。[原黑底方案截图](../../archive/docs/DASHBOARD_RUNTIME_CODEX_20261027.md)是已撤回的历史方案。

## 日历A发布完成（10-28 11:44:46 UTC快照）

- 来源9513ef0，五件Python日历/面板文件已发布；前述c9批次dashboard PID2934780是历史记录，已由本次新进程替代。
- dashboard PID2955182、collector PID2955183，11:42:39 UTC启动；active/running/NRestarts0，Gunicorn有worker、未认证API401。两类采样文件11:44:41 UTC继续更新，只查元数据，不代表完整行情覆盖。
- real PID2855416与运行/磁盘摘要保持，ops未替换；原HTML/CSS、unit/cron、collector源码保持。日历规则与UTC生成表摘要、五件源码/权限/属主后检通过。
- 正股冬夏令时、假期/提前收盘在共享日历显示与查询中生效；Rust突破模型/执行仍为旧fixed_utc，本次没有完成B批模型切换。
- 早前SSH/SCP失败保留；本次/tmp专属目录已清理，backup/calendar-a-9513ef0-20261028留底。没有读生产库/凭据、取副本、执行认证财务API或真实回滚，不更新资金/Gate财务核验状态。
- [发布记录](../../archive/docs/T_DEP_20261028_CALENDAR_A_CODEX.md) / [后检](../../archive/docs/market-clock-a-release-20261028/resume-20261028/postcheck.json)。业务已经发布，本次记录尚待用户批准合入。

## 资产保留核对（C批，未删除）

- 2026-10-27 14:42:12 UTC只读元数据：三个服务active/running，PID与前表相同；real运行/磁盘仍ad5ec661，ops磁盘仍d8df08e5。没有更新资金、持仓或门禁结论。
- 130项本地历史材料与现用开发环境保留。云端23项bin中3件同摘要副本列为待批准去重候选，另20件保留；发布备份47项、数据备份18项保留，6个0700目录未打开。
- 每日备份按星期槽命名；cron的+13清理条件不等于已验14份恢复点。未读备份内容、未演练恢复，不改保留配置。
- [逐项决定与精确三件清单](../../archive/docs/ASSET_RETENTION_CODEX_20261027.md)。C处置准备完成；没有实际清理、服务修改、部署或回滚。

## 当前功能状态

- 实盘为 Rust xnlh-real；Python 承担选股、行情采集、只读面板，Go 为运维工具。
- 账户证据、手续费侧账、退出审计、本金候选已有实现与发布；原口径和修订记录分别保留。
- 资金费归属/最终性、真实成本切换连亏政策、资金流中性 NAV 风控未启用。
- Q/E/L 十三项和自然成交/换池观察见任务面板；不以无交易或无 ERROR 代替业务验收。

## 历史与使用范围

旧资金、标的池、费率和构建记录按原日期保存在
[历史快照](../../archive/docs/system-boundaries-20261027/STATUS.before.md)，不再充当当前事实。
本地库是离线/研究数据，不能据此更新云端账户或运行状态。
