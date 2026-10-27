# XNLH 运行与版本状态

> 更新：2026-10-27；维护者 codex。本页是带时点的事实快照，不是实时状态接口。
> 工作见 [TASK_BOARD](TASK_BOARD.md)，职责见 [系统边界图](../../archive/docs/SYSTEM_BOUNDARIES_20261027.md)。

## 仓内与交付身份

| 项目 | 最近可引用事实 | 来源 / 时间 |
|---|---|---|
| 本轮整理基点 | origin/main 586320a9246d2a9eb084ef4fd8727b5e0a57f569 | 2026-10-27 本地 fetch，本批尚未合 |
| 门禁镜像补足 | b92e684 已为主干祖先，本地工具无需生产部署 | [最终业务源 83009fe 收据](../../archive/docs/gate-shm-equivalence-20261026/full.json) |
| 最近完整代码门禁 | B候选0e01c60：13/13，659 passed / 5 skipped，直接退出 0 | 2026-10-27 12:11:57 UTC 开始；87.18秒，尚未合/发布 |
| real 最近已核文件摘要 | ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e | 10-27 05:20:55 UTC 再核文件及运行进程摘要一致 |
| ops 最近已核文件摘要 | d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f | 10-27 05:20:55 UTC 再核磁盘摘要；不是 Go xnlh-ctl |
| Python 现役交付 | 面板 f70b9b4 发布、目录兼容 c10077f 发布、collector 6860c98 发布均有收据 | [面板](../../archive/docs/T_DEP_20261026_DASHBOARD_DATA_CONSISTENCY_CODEX.md) / [目录](../../archive/docs/T_DEP_20261026_DIRECTORY_CLARITY_CODEX.md) / [采集器](../../archive/docs/T_DEP_20261026_COLLECTOR_SHUTDOWN_CODEX.md) |

源码、磁盘产物、进程载入版本和事件验收是不同事实；本地主干更新不意味云端自动升级。
文件/服务原始材料见 [10-26 核对](../../archive/docs/ENGINEERING_CLOSEOUT_REVIEW_CODEX_20261026.md)。

## 最近的生产运行观察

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

Go logs 可读取日志；check --remote/status/doctor 部分路径直接读生产主库，
不能绕过 AGENTS 的副本与授权要求。今天日志获取用了临时本地 SSH 适配，未改生产配置。

## 调查补充（不更新为实时财务验收）

- 现役调用和六条数据链已梳理，见[调查报告](../../archive/docs/SYSTEM_SURVEY_20261027.md)；后续候选 A/B/C 见 TASK_BOARD。
- 两条 03:00/03:10 UTC 计划已辨明为账本/选股库备份，不再是未归属任务；恢复能力未验。
- 面板已由 Gunicorn 提供；仍列 dca，但现场 unit not-found。页面报价、引擎输入与采样文件不能合用一个健康结论。
- 服务用户均为 admin；5002 全 IPv4 监听、未认证请求 401。未核公网 TLS/防火墙与实际钱包授权。
- 这组补充来自本会话只读返回，完整独立原始转录未留存；[证据分级](../../archive/docs/system-survey-20261027/runtime.json)。

## Go 核查候选（未安装到现用工具）

- A 批已实现，候选业务源 9f65d6b：远端服务/日志与本地副本分开，错误不填正常，diff 不自动建远端备份。
- 最终完整检查13/13、直接0；首轮一条合成回测重复一致性测试失败，单独复跑和最终整轮通过，原因未明，记录未撤回。
- 本地现用 xnlh-ctl 仍保持原 SHA 25f20fdc；门禁临时构建后已恢复。没有改变云端工具/服务/数据。
- [修复及完整记录](../../archive/docs/GO_INSPECTION_FIX_CODEX_20261027.md)。本分支待合，不把候选能力当现用工具行为。

## 面板运行说明候选（未发布）

- B 批在现有系统页逐链显示引擎落盘、闭合 K 线、两类样本、池配置、门禁、巡检与告警回执；计划登记和浏览器报价另列。
- 固定业务0e01c60：定向114通过、完整13/13；电脑/手机私有数据页面已查看。缺失、过期、失败不会续用旧成功。
- 云端仍是上方带时点记录的现役面板，候选未发布；这不是一次新生产核查。F4 仅作输入边界观察，选股/突破逻辑未改。
- [实现、截图与收据](../../archive/docs/DASHBOARD_RUNTIME_CODEX_20261027.md)。当前分支包含A与B；C资产处置未开始。

## 当前功能状态

- 实盘为 Rust xnlh-real；Python 承担选股、行情采集、只读面板，Go 为运维工具。
- 账户证据、手续费侧账、退出审计、本金候选已有实现与发布；原口径和修订记录分别保留。
- 资金费归属/最终性、真实成本切换连亏政策、资金流中性 NAV 风控未启用。
- Q/E/L 十三项和自然成交/换池观察见任务面板；不以无交易或无 ERROR 代替业务验收。

## 历史与使用范围

旧资金、标的池、费率和构建记录按原日期保存在
[历史快照](../../archive/docs/system-boundaries-20261027/STATUS.before.md)，不再充当当前事实。
本地库是离线/研究数据，不能据此更新云端账户或运行状态。
