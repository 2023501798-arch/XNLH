# XNLH 运行与版本状态

> 更新：2026-10-28；维护者 codex。本页是带时点的事实快照，不是实时状态接口。
> 工作见 [TASK_BOARD](TASK_BOARD.md)，职责见 [系统边界图](../../archive/docs/SYSTEM_BOUNDARIES_20261027.md)。

## 仓内与交付身份

| 项目 | 最近可引用事实 | 来源 / 时间 |
|---|---|---|
| A/B/C合入版本 | origin/main c9e818c8e60826cad0b5a38fcdac49a70b86afbf | 本会话批准后快进；发布回执/示意图另分支待合 |
| 门禁镜像补足 | b92e684 已为主干祖先，本地工具无需生产部署 | [最终业务源 83009fe 收据](../../archive/docs/gate-shm-equivalence-20261026/full.json) |
| 最近完整代码门禁 | 原面板恢复、后端保留候选3c74b63：最终13/13，657 passed / 5 skipped，直接退出0 | 2026-10-27，88.04秒；首轮12/13另保留，尚未合/发布 |
| real 最近已核文件摘要 | ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e | 10-27 05:20:55 UTC 再核文件及运行进程摘要一致 |
| ops 最近已核文件摘要 | d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f | 10-27 05:20:55 UTC 再核磁盘摘要；不是 Go xnlh-ctl |
| Python 现役交付 | 面板后端c9e818c两件已发布；前端保留原版；目录兼容c10077f与collector6860c98保持 | [面板](../../archive/docs/T_DEP_20261026_DASHBOARD_DATA_CONSISTENCY_CODEX.md) / [目录](../../archive/docs/T_DEP_20261026_DIRECTORY_CLARITY_CODEX.md) / [采集器](../../archive/docs/T_DEP_20261026_COLLECTOR_SHUTDOWN_CODEX.md) |

源码、磁盘产物、进程载入版本和事件验收是不同事实；本地主干更新不意味云端自动升级。
文件/服务原始材料见 [10-26 核对](../../archive/docs/ENGINEERING_CLOSEOUT_REVIEW_CODEX_20261026.md)。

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

- c9e818c已合入；本地xnlh-ctl现为ea914351…，与3c74b63最终门禁产物相同，version/help通过；旧25f20fdc…保存在bin/xnlh-ctl.bak-25f20fdc。
- 本次修过的check/status/doctor/diff将远端服务/日志与明确本地副本分开，读错不填正常，diff不自动创建生产备份；其他入口按各自实际目标授权。
- [采用及发布收据](../../archive/docs/T_DEP_20261028_DASHBOARD_BACKEND_CODEX.md)。没有替换云端Rust ops或部署Go serve。

## 后端状态接口已发布（原面板保留）

- 按用户要求保留B后端成果，原面板不加运行区。c9e818c的app.py/runtime_status.py已发布；前端、Rust和collector未随本批替换。
- dashboard现为PID2934780，2026-10-27 16:49:44 UTC启动；独立后检和暂存清理后active/running/NRestarts0，real2855416/collector2903448保持。
- 新源SHA、401认证边界、三个服务/十种任务登记结构已核对；没有读生产数据库或认证财务API，不更新资金/持仓/Gate数值。首次末项动态ExecStart校验误报及只读补证完整保留。
- [执行记录](../../archive/docs/T_DEP_20261028_DASHBOARD_BACKEND_CODEX.md) / [系统示意图](../../archive/docs/SYSTEM_FLOW_20261028.md)。[原黑底方案截图](../../archive/docs/DASHBOARD_RUNTIME_CODEX_20261027.md)是已撤回的历史方案。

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
