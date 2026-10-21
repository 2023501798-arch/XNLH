# EF-01 限定发布准备（codex）

记录 2026-10-21 16:45:15 UTC。本地日期2026-10-22，所有技术时间戳仍为UTC。

## 授权、合入与来源

用户明确“合入，部署”：已将经报备/验收的核心候选111b7615f8a39780a928bb5ed455b6f2af7403cb快进到main；本地main与origin/main一致，用户原有CLAUDE.md/.claude/settings.json删除保持不动。本分支codex/T-DEP-20261022-external-close只登记发布材料，不追加业务源码。

业务受测b78cb7f全量13/13、引擎220通过的收据已随111b761合入，本轮不重复全量门禁。仅从111b761干净worktree构建xnlh-real release，构建前git diff 111b761为空，offline/locked构建退出0；未重新构建或替换其他生产文件。原额外client8项SDK测试网初始化失败与历史费用/部分减仓/资金流等边界保持登记。

本次部署授权已收到，按常规必要步骤准备上传gzip、两层SHA、旧件备份、同目录stage、只停启xnlh-real、原子替换、运行/磁盘SHA及日志和副本前后核查、清理本批远端临时目录。生产数据库读库按AGENTS §3 Ask First 2须单独授权，当前尚缺；因此没有上传/创建远端stage/停服/替换/重启，也未读取生产库或凭据。回滚没有授权。

## 固定产物

- 源码111b7615f8a39780a928bb5ed455b6f2af7403cb；
- xnlh-real：8220024字节，SHA256 37570f0c3bc9d6da2a6e6332ff48e04211f7de038dd9d18036895951bb829160；
- gzip：3889262字节，SHA256 0cc4a8af96289c4452a6e65e315dca061d7c99a8298526f639c3ce3b1482522e；
- 构建耗时69.409s，退出0；私有HOME/TMP/CWD、禁网--once --dry-run退出0；参数签名bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85。只证明离线启动与fail-closed，不证明真实交易、网络/通知或生产恢复。

## 只读现场快照（非数据库基线）

2026-10-21T16:41:56.334894+00:00：real active/running PID2641443/NRestarts0，运行与磁盘SHA均736f77fa28c4ff7c3c5d889685bf099434ac3520e642982b9881ef0bba7ae9cd；dashboard2637525/collector1755712 active；ops仍2105c0846a38bab52439c10189ca6a0792ad868d098ffccda81ae0dcab083f59。没有run_daily进程。引擎最新所见16:41:29日志权益$785.76、0仓/0敞口，巡检最新16:40:01 OK。

日志中的权益与仓数不是生产库逐字段证明；peak_equity、kill switch、连亏、capital精确值、Gate、未决订单、真实交易所挂单目前均未重新核查。不能沿用上一批副本当本次前基线。

## 待读库授权后的执行顺序

1. 在/tmp/xnlh-deploy-ef01-111b761创建源库mode=ro的trading_log.db .backup，gzip+scp -O -C下载、校验gzip/raw两层SHA；仅本地副本mode=ro核查完整性、最新权益/仓位完整批次、峰值/熔断/连亏/日基准/Gate/未决键/成交。
2. 未满足可部署稳态时停在报告；不默认交易所无挂单，不手动开门/试单，不自改风控。
3. 当前授权范围只更新real；立即复核旧MainPID/运行+磁盘SHA/无run_daily；保存旧件和manifest/rollback模板到/opt/xnlh/backup/external-close-20261022-111b761。备份已存在也不省略漂移断言。
4. gzip上传、两层SHA、root:root/755同目录stage校验后停止real；确认inactive/MainPID0，取stopped副本核查通过后mv -T原子替换再start。
5. 校验新MainPID/运行+磁盘目标SHA、启动参数/独占锁/心跳/Gate日志；核对dashboard/collector/ops没有改动；取deployed副本核查资金风险与未决状态，清理专属临时目录及stage。异常明确报告，不自行回滚、不恢复生产库。

## 回滚计划（模板未上传、未执行，仍需另批）

拟执行命令：bash /opt/xnlh/backup/external-close-20261022-111b761/rollback.sh。仅还原旧real并重启real，严格校验旧SHA，既不恢复数据库也不动其他服务/配置；模板归档于[证据JSON](T_DEP_20261022_EXTERNAL_CLOSE_EVIDENCE_CODEX.json)。通用deploy_rust_binary.py包含直接主库查询、ops/service顺带安装，本轮仅复用其SSH代理/传输函数，不能直接运行execute_cutover扩大范围。

## 当前状态

合入完成；发布产物与只读现场核对完成，待单独取得本批前后生产数据库副本读取许可。没有生产写入。当前工程任务、核查缺口与审批边界已更新到看板与DECISIONS。
