# 面板明细定点发布（codex，2026-10-25）

- 用户明确“部署”，范围为已合入f458756的面板四文件：app.py、terminal_v6.html、panel.js、panel.css；仅停启dashboard。
- 只读基线15:03:10 UTC：dashboard为Gunicorn26.2.0、PID2871225；real PID2855416/运行磁盘ad5ec661；collector1755712。三服务active且NRestarts0。交易心跳15:02:41权益785.76、0仓，15:00行情360bars/Gate ON来自日志，未读生产数据库。
- 旧四文件SHA与e70beec逐项匹配，无软链；服务定义与gunicorn.conf.py不变。干净来源f458756四文件diff为空，业务源22ac5e5原门禁13/13/直接0。
- 发布动作：gzip+scp，压缩/解压两层SHA与四文件SHA校验；备份四旧件至/opt/xnlh/backup/dashboard-details-f458756-20261025；同目录stage并验证；停止dashboard确认inactive/MainPID0；四文件rename后逐项复核并启动dashboard。
- 实盘/采集器PID与时间、real/ops文件SHA、dashboard unit/config在每阶段做未变化守卫；不安装依赖，不改配置，不读任何凭据、生产数据库或账户接口，不运行59文件通用同步。
- 回退准备：`python3 -B /opt/xnlh/backup/dashboard-details-f458756-20261025/rollback.py`，仅四文件，受新SHA/旧备份SHA守卫；回退需用户另行明确授权，失败不自动执行。
- 验收：新master/worker与新启动时间，四文件SHA、未认证HTTP401、原real/collector持续运行及最新心跳。登录后的费用界面由正常用户会话刷新；不将本次部署验收冒称为读取了生产费用或资金费实际归属。
- 最终结果与执行时点随后据实际收据追加，当前尚未上传/替换/停启。


## 最终执行收据

- 用户本次明确“部署”，按已报备四文件定点发布执行；未扩大到二进制、数据库、依赖、服务定义、凭据或其他Python链路。
- stage完成15:11:26 UTC：压缩层835c910f…、解压层efd0d174…与4件内容摘要验证通过；旧4件备份校验完成，同目录stage就绪。
- 停服前再次核对旧SHA、服务和旁路不变；停止dashboard确认inactive/MainPID0后rename四文件，再校验并启动。
- 15:12:07启动新dashboard MainPID2875893/Worker2875895，NRestarts0；15:12:08验证active及未认证401。运行方式仍为Gunicorn26.2.0、单worker四线程，unit/config不变。
- 15:13:29独立只读复核四文件SHA与固定f458756一致；real PID2855416/运行磁盘ad5ec661、collector1755712及其启动时间/重启计数不变，ops d8df08e5不变。15:13:23 real继续心跳785.76/0仓，来自运行日志，不是读库基线。
- 15:13:39清理本批/tmp专属目录并确认不存在；旧备份与受守卫回退命令保留。未执行回滚。
- 回退助手在本地私有文件中验证全新/新旧混合/全旧均恢复四件旧源，第三种SHA在停服前拒绝；实际生产回滚仍须另行授权。
- 没有读取生产数据库或登录凭据；没有请求认证后的资金/费用接口。上线确认是文件一致性、实际master/worker与401认证边界、旁路服务和新鲜心跳；页面真实费用结果不冒称本批已读取验收。

[源清单](deploy-dashboard-details-20261025/manifest.json) · [前基线](deploy-dashboard-details-20261025/baseline.json) · [stage](deploy-dashboard-details-20261025/stage.json) · [切换](deploy-dashboard-details-20261025/activate.json) · [独立后检](deploy-dashboard-details-20261025/post.json) · [清理](deploy-dashboard-details-20261025/cleanup.json) · [回退本地验证](deploy-dashboard-details-20261025/rollback-local-tests.json)。
