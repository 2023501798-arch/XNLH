# 面板资金费移除与两位显示发布（codex，2026-10-25）

- 用户明确“合入 部署 发布”；已报备候选7d8a6ad纯快进至main，本地主干同步。来源四前端源文件同源，生产仅发布Python面板HTML与JS两件；源门禁13/13/直接0，532 passed/5 skipped。
- 15:38:52 UTC只读基线：旧HTML/JS与f458756匹配，dashboard2875893，real2855416/collector1755712，NRestarts0。app.py/CSS/Gunicorn config/unit/real/ops全部登记为不变守卫。
- 本批生产写入已逐项说明：专属临时目录与gzip+scp、双层SHA、两文件旧件备份与同目录stage、停止dashboard确认inactive/MainPID0后rename两文件、仅启动dashboard、验证并清理。未扩大到依赖、后台、数据库或凭据。
- 15:41:08 stage通过：两件SHA与压缩/解压包匹配；备份目录`/opt/xnlh/backup/dashboard-fee2-7d8a6ad-20261025`。
- 15:42:24 UTC新master2877280/worker2877282运行，NRestarts0，未认证401。新HTML9fe1040b…、JS4a8909bb…与已合来源一致。
- 15:43:58独立后检：两件摘要匹配，app.py/CSS/unit/config/real/ops不变；real/collector PID、计数和启动时间未变。15:43:51 real日志继续785.76/0仓；本批未读生产数据库，不当作交易所实时持仓证明。
- 15:44:10专属暂存确认清除。原件备份保留；回滚命令`python3 -B /opt/xnlh/backup/dashboard-fee2-7d8a6ad-20261025/rollback.py`仅恢复两件，须另获用户授权，未执行。
- 没有读取任何凭据或认证后的财务HTTP端点；实际费用数值未在本批重新读取核验。文件一致性与服务运行验收不扩大到金融归属或策略验收。

[清单](deploy-dashboard-fee-format-20261025/manifest.json) · [前基线](deploy-dashboard-fee-format-20261025/baseline.json) · [stage](deploy-dashboard-fee-format-20261025/stage.json) · [执行](deploy-dashboard-fee-format-20261025/activate.json) · [后检](deploy-dashboard-fee-format-20261025/post.json) · [清理](deploy-dashboard-fee-format-20261025/cleanup.json)。
