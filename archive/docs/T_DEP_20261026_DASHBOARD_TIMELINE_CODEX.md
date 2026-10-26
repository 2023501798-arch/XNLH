# 面板时间线定点发布（codex；2026-10-26）

## 授权与固定来源

user明确“合入，并且部署”。来源758f8f942ed8afac5a5ffe701c8651639d0e7514已纯快进main；干净源两件资源逐字节相同，业务433f645已通过完整13/13与独立只读审阅。本批无新业务代码，验证记录不重跑耗时全量。

只发布Python面板HTML与JS两件：app.py/CSS现场已与来源一致，仅作不变守卫；不安装依赖、不改unit/Gunicorn或其他服务、不发布Go运维二进制。已有Go源码副本同源来自已合主干，服务端当前现役面板为Python/Gunicorn。

## 服务器实际前基线

00:23:26 UTC：三服务active/NRestarts0；dashboard2880956/worker2880957（2026-10-25 18:05:52 UTC启动），real2855416/运行磁盘ad5ec661，collector1755712，ops d8df08e5。应用52e2b223/CSS a8028b82与已合来源一致。旧HTML9fe1040b/JS9b0606a5均与6cf81ee一致。unit/config指纹保存；未认证HTTP401。

00:22:59 real日志心跳785.76/0仓，是日志观察，不是生产数据库或交易所账户核查。没有读取数据库、凭据、生产.env或认证后财务接口。

初次代理默认链路握手超时，7897失败/10808成功后明确固定10808 SOCKS。未在失败时盲目重跑生产写操作。

## 定点执行清单

两件资源用gzip+scp传输，压缩/解压双层SHA与成员集合、资源SHA、旧源、备份、stage逐项硬校验。00:27:52 UTC暂存就绪；备份包含两旧件、manifest和受守卫rollback.py。停面板前再次核旧源及旁路不变；停止后确认inactive/MainPID0；两件同目录rename并核SHA；只启动dashboard，核master/worker、cmdline签名、HTTP401和旁路不变。实际后验结果随后据实追加。

备份 /opt/xnlh/backup/dashboard-timeline-758f8f9-20261026。
回滚命令：sudo -n python3 -B /opt/xnlh/backup/dashboard-timeline-758f8f9-20261026/rollback.py。实际回滚须另获user明确授权，失败不自动回滚。私有文件夹中验证全新/混合/全旧资源均可恢复两旧件，第三种SHA在停服前拒绝。未在生产执行回滚。

最终收据和必要执行脚本归档到同名证据目录；临时脚本在引用后清理，不保留本地临时大包。生产备份留底，专属/tmp目录待后验通过后精确清理。

## 已完成的执行收据

- user本轮明确批准已按范围执行。00:29:48 UTC确认dashboard停止且MainPID0；两件rename后SHA与来源一致；00:29:49确认新master2889378/worker2889380、active/NRestarts0、HTTP401。Gunicorn启动命令签名、unit/config不变。
- 00:30:39 UTC独立后验：HTML7c27d047f2952335bcc67ab992f60d294b55237b3513b1d749590fc60180c827、JS4626d532d58597ba6054efa08036c83f0b0d3d5c964e173e2baee0318a4d78e8，均与758f8f9一致。app.py/CSS、real/ops、服务定义/启动配置保持前值；real2855416和collector1755712的PID/启动时点/重启数一致。
- 00:30:27 UTC实盘心跳785.76/0仓，距后验12秒；不将日志观察冒称数据库/交易所财务验收。
- 00:31:45 UTC确认专属/tmp目录不存在，旧件/manifest/rollback.py备份摘要复核通过，无stage残留；未回滚。
- 一个已授权只读审阅者静态检查stage/activate/rollback，无阻塞发现，未执行脚本或连接生产；本地回退四项验证留存。
- 只做两件页面资源发布，未发布回测测试文件、Go二进制或交易引擎，不读取数据库与凭据。待正常用户刷新登录页面查看；未在本批读取认证后的真实信号记录。

[源清单](deploy-dashboard-timeline-20261026/manifest.json) · [包指纹](deploy-dashboard-timeline-20261026/package.json) · [前基线](deploy-dashboard-timeline-20261026/baseline.json) · [暂存](deploy-dashboard-timeline-20261026/stage.json) · [切换](deploy-dashboard-timeline-20261026/activate.json) · [独立后验](deploy-dashboard-timeline-20261026/post.json) · [清理](deploy-dashboard-timeline-20261026/cleanup.json) · [本地回退测试](deploy-dashboard-timeline-20261026/rollback-local-tests.json)。执行助手源码一并归档，临时副本已清理。部署记录在独立分支，未直接提交main。
