# 采集器停止修复单件发布（codex；2026-10-26）

## 来源、授权与边界

user明确“合入 部署”；6860c98db3ea3226af0a09569eb682dbf2fbda79已纯快进main。
主仓为agy在用分支，不切换或覆盖；通过独立短期main worktree同步本地main后移除。
另建codex/T-DEP-20261026-collector-shutdown记录分支。
固定业务5b39a8b最终完整13/13，直接0、611通过/5既有跳过及独立只读审阅通过。
准备载荷前本地git diff HEAD为空，payload对6860c98无差分。

发布只含/opt/xnlh/quant/scripts/market_collector.py，旧aff6e6b37e31e276e3be37dcb8571f3460fa1c3721a38c55fce6eb718b4c8edc（30313字节）
→新5e0768b2101ece337fb47de1b7594481cee0085964eaa77edd840a4f0c524068（34956字节）。
保留0775/admin:admin元数据，不上传通用deploy.py，不改systemd、参数、Rust或面板，不读取生产数据库/凭据。
两端websockets版本不同（本地16.1.1、生产17.1），已只读核对现场connect签名支持所用close_timeout/open_timeout等参数；不升级依赖。

## 具体执行授权

DEC-20261026-05已要求首次旧进程停止的超时处置单独说明。本轮制作具体清单后，
user明确回复“执行本批采集器部署及停启验收”。
授权包括：旧进程按当前unit停止；若已知90秒超时，只在PID0、空cgroup、旧源与备份一致、Result=timeout/status9时前向切换；
新版本启动并确认两类样本落盘后，再做一次正常停止/启动验收。
不手动kill，不自动回滚。批准人user；消息本身未提供独立秒级时间，不虚构。
manifest为确认前产物，授权字段保留生成时pending原文；实际确认另留approval.json，不重写原包。

## 前基线与准备

12:00:51 UTC三服务active/NRestarts0：
real2855416、dashboard2900248、collector2900249；
real运行/磁盘ad5ec661，collector TimeoutStop=90s。
最新日志12:00:25 Equity785.76/0仓，仅是日志观察，不替代读库/交易所核查。
旁路源码、二进制、unit、命令签名均固定；未读取.env。

gzip/scp -O -C，两层SHA、严格manifest+collector两个普通成员、AST与34956字节均核验。
12:12:24远端原件备份及同目录stage完成，原件仍旧SHA；本地9项旧件漂移/坏stage/软链/缺执行确认/停止状态守卫通过。
一个已获授权的只读审阅者核对singlefile/包/内嵌manifest与rollback、旁路与停止前确认守卫，无代码阻塞；未执行云端操作。

备份：/opt/xnlh/backup/collector-stop-6860c98-20261026。
回滚命令：sudo -n python3 -B /opt/xnlh/backup/collector-stop-6860c98-20261026/rollback.py。
回滚必须另获明确授权，未执行；只恢复该源码并停启collector。
阶段执行助手经SSH stdin运行；本地SSH上限480秒，覆盖旧stop、两次start/就绪与一次正常stop验收，不把客户等待设成90秒。
不因为增加等待就把旧超时当成功。

## 实际切换与验收

- 12:13:02开始停止旧PID2900249；12:14:33耗时90.22秒，unit Result=timeout/status9/PID0、空cgroup。
  systemctl stop本身返回0；原activation为rc0追加的“正常停止”守卫因此拒绝，助手最终退出1，尚未替换源码。
  这是助手把命令退出码与unit结果等同的判断不足，保留原失败脚本与日志，未将它改写为成功。
- 12:15:48独立只读核对：target/backup仍旧aff6，stage仍新5e07，collector PID0/timeout9，旁路正常。
  在user已明确批准的同一timeout续行范围内，resume.py重新守卫后前向执行；不重复stop、不手动kill、不回滚。
  一个已授权只读审阅者检查resume与中断收据，无范围或守卫阻塞。
- 12:15:55原子替换collector源码并启动PID2903391；12:16:07确认20标的WS订阅和两类新鲜文件。
- 12:16:07执行批准的新版本正常停止验收：耗时0.1731478116秒，systemctl退出0、unit Result=success/ExecMainStatus0，
  MainPID0/空cgroup。关闭日志记录msgs235、written40、dedup20、reconnects0，trades_recv=trades_written=757。
  该证明针对新版本本次已接收且成功转换的逐笔记录，不证明旧版本SIGKILL前缓冲完整或断电级持久性。
- 同秒再次启动最终PID2903448；12:16:18确认20标的订阅、盘口与逐笔文件更新。
- 12:17:38独立后检：三服务active/Resultsuccess/NRestarts0，real2855416与dashboard2900248身份/启动时间不变；
  source精确新SHA34956字节，unit/启动参数/其他源码与real/ops字节均保持前值。
  12:17:35交易心跳785.76/0仓，仅日志观察，不冒称读库验收。
- 12:17:44核对新源、旧备份、无stage残留后，精确删除本批/tmp/xnlh-collector-stop-6860c98-20261026；
  rollback/manifest/旧件留底，未执行回滚。
- 12:19:30再次只stat同八个样本文件，两类均持续增加字节数和mtime；不读样本内容或生产数据库。

状态：deployed_verified_pending_docs_merge。此次已在线验明新版本正常停止；不是只凭active推定修复。

## 收据与复现

详细收据统一保存于deploy-collector-shutdown-20261026。
stage.py/activate.py/rollback.py为本批固定清单助手，不是泛用部署入口；
activate首次停服前必须有明确确认标志，额外停启和旧timeout续行均已报备并获确认。
本地测试只调用guard/replace等真实函数并使用私有文件，不是线上停服验证；线上结果以实际日志为准。


[固定清单](deploy-collector-shutdown-20261026/manifest.json) · [包摘要](deploy-collector-shutdown-20261026/package.json) · [具体授权记录](deploy-collector-shutdown-20261026/approval.json) · [前基线](deploy-collector-shutdown-20261026/baseline.json) · [原activation失败](deploy-collector-shutdown-20261026/activate-result.json) · [中断独立核对](deploy-collector-shutdown-20261026/interruption.json) · [续行原始JSONL](deploy-collector-shutdown-20261026/resume.log.gz) · [后检](deploy-collector-shutdown-20261026/post.json) · [持续增长](deploy-collector-shutdown-20261026/growth.json) · [清理](deploy-collector-shutdown-20261026/cleanup-result.json) · [只读审阅](deploy-collector-shutdown-20261026/readonly-review.txt)。
