# 面板五项一致性定点发布（codex；2026-10-26）

user明确“合入 部署”。候选f70b9b4已快进远程主干，固定运行代码与d3d73c6全量13/13受测源一致；573通过/5既有跳过、89定向、真实桌面/390手机交互及只读审阅已验。原并行测试间歇失败与最终通过记录均留存，不重跑文档门禁。

只发布Python面板app.py与static/js/panel.js两件，不发布Go二进制；HTML/CSS、Gunicorn配置/unit、real/ops与采集器均为不变守卫。不读取生产数据库、凭据或.env，不操作策略/风控/下单。

05:54:04 UTC只读前检：dashboard2889378/worker2889380，real2855416、collector1755712均active/NRestarts0；real运行磁盘ad5ec661。旧app52e2b223、JS4626d532与758f8f9一致。05:53:36心跳785.76/0仓仅为日志事实，不冒称数据库或交易所核查。启动命令/unit/config摘要存manifest。

源树对固定commit的diff为空，两件载荷逐字节匹配git blob，Python AST通过。使用gzip+scp并校验两层SHA/严格普通文件成员；旧源、备份、同目录stage及旁路不变硬校验后，仅停启dashboard。失败保留现场，不自动回滚。

备份：/opt/xnlh/backup/dashboard-consistency-f70b9b4-20261026。
回滚命令：sudo -n python3 -B /opt/xnlh/backup/dashboard-consistency-f70b9b4-20261026/rollback.py。仅恢复两件旧面板文件并停启dashboard；实际回滚另需user明确授权，当前未执行。

本页为执行前记录，实际收据随后据实补记。

## 实际执行与独立后检

- 05:57:19 UTC：gzip/tar双层摘要、成员白名单、两件载荷SHA、旧源与旁路守卫通过；两旧件备份与同目录stage核验完成，受守卫rollback.py已留底。
- 05:57:58 UTC：仅停dashboard并确认inactive/MainPID0；两件原子rename后SHA逐项一致；启动新master2895539/worker2895541，active/NRestarts0、未认证401，启动命令签名保持。
- 05:58:27 UTC独立后检：新app.py SHA7851f552c9081e493ec18b6d5051cd60db5a8248321f6428fd78df2981024844；新JS SHA712a7497f8939b018a14fda55462631ac87cf1e3764a7f8216384516b6e56f47。权限/属主保留，HTML/CSS/config/unit不变；real2855416和collector1755712的PID、启动时点、重启数、命令及可核对文件均保持前值。
- 05:58:25 UTC交易心跳785.76/0仓，为发布后日志事实，未读取生产数据库或认证后财务接口；不会把401与源摘要当作真实资金/异常数据场景的线上验收。
- 05:59:06 UTC：核对旧备份/manifest/rollback.py摘要与新文件、无stage残留后，仅删除本批/tmp专属目录，确认temp_absent；未回滚。
- 沿用先前已审阅的面板分段发布助手，仅替换本批manifest、包摘要及路径参数；本地私有文件真实执行恢复函数，新/混合/全旧均恢复正确，第三种SHA在停服前拒绝。此次未新增业务逻辑、未改门禁。

[固定清单](deploy-dashboard-consistency-20261026/manifest.json) · [包摘要](deploy-dashboard-consistency-20261026/package.json) · [前基线](deploy-dashboard-consistency-20261026/baseline.json) · [stage](deploy-dashboard-consistency-20261026/stage.json) · [切换收据](deploy-dashboard-consistency-20261026/activate.json) · [独立后检](deploy-dashboard-consistency-20261026/post.json) · [清理](deploy-dashboard-consistency-20261026/cleanup.json) · [本地回退验证](deploy-dashboard-consistency-20261026/rollback-local-tests.json)。

状态：deployed_verified_pending_docs_merge。本批业务源已合并与发布；状态回写另在codex/T-DEP-20261026-dashboard-data-consistency-sync分支提交，不直接写main。主工作树当时在他人的agy分支，保留其现场，不擅自切换/合入他人的待合提交。

记录推送期间主干另合入1a774ea门禁优化。本记录基于最新主干承接ddfad07，仅文档和部署收据，无业务差分；原不带-sync的记录分支由此分支替代，不重复合入。生产面板来源仍为f70b9b4，不将新门禁工具写入生产。
