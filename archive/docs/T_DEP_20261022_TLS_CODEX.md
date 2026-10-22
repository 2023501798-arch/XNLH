# TLS安全补丁生产发布与核验（qdr；2026-10-22）

状态：`deployed_verified_receipt_pending_merge`。执行人 `qdr`；用户在本会话明确授权本批 real/ops 部署、必要备份/暂存/原子替换、real 停止/启动、部署前后 `trading_log.db` 只读 `.backup` 副本下载核查，以及本批远端临时目录清理。未授权回滚、恢复数据库、修改配置/cron/Gate、手动下单或更新服务器软件包。授权消息精确时刻未提供；执行完成时刻 **2026-10-22 07:45:39 UTC**，核验截至 **07:50:15 UTC**。

## 来源与固定产物

- 源码 `95fb8752b3d983ad6c781592f973906c9b96256d`；main=origin/main=95fb875。
- 与受测业务 `261ed07c73002b3630cbeff460abee8913509b73` 的 `quant-rs` 差分为空（`QUANT_RS_IDENTICAL`）。
- 受测业务 `261ed07`：全量 13/13、468 passed / 5 skipped、数字退出 0（138.422s）；六目标 TLS 公告 0 命中；完整 `cargo audit` 仍 5 项退出 1。
- real：6,839,160 字节，SHA256 `85c39680b48d3d006fb90a80065ef055300251eafd4035978996dcde6a09dd78`；gzip SHA256 `c4df483178b0a6860c88e5940927651de53fb43280faf6ef7cf3c69681144fb1`。
- ops：6,862,776 字节，SHA256 `d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f`；gzip SHA256 `65bed3f6d282cadbc8aad0a76640dd35545cf24c88e0d3ec70d2fbd7600ceb20`。
- 本地产物与 manifest 逐项一致；gzip 解压内容与二进制逐字节一致。构建记录声明构建前 `git diff 95fb875` 与 `git status` 为空；本轮未重复全量门禁。主树存在交接说明中的两个预存删除，未触碰。

## 部署前基线（2026-10-22 07:42:23 UTC）

- 服务：`xnlh-real` active/PID **2645180**/NRestarts 0/启动 2026-10-21 16:52:33 UTC；dashboard 2637525、collector 1755712 active。
- 运行/磁盘 real 均 `37570f0c3bc9d6da2a6e6332ff48e04211f7de038dd9d18036895951bb829160`；ops `2105c0846a38bab52439c10189ca6a0792ad868d098ffccda81ae0dcab083f59`；real 8,220,024 字节、ops 8,247,032 字节，`root:root 755`。
- 最新引擎心跳 07:42:22 UTC：权益 $785.76 / 0 仓 / 0 敞口；自然 ops 心跳 07:40:01 `[OK]`。
- 无活跃 `run_daily.py` 或 `xnlh-ops` 进程。
- 前副本：`trading_log.db` 17,207,296 字节；backup SHA256 `7cb479c54d77498b5d6f142a42702d1290e79f5724308a5d0fc4dc6252ac57f8`；gzip SHA256 `e113cec7419aaf07982020ce15cf864a0cf161e17366562d84fb6c5416ca02a5`；integrity `ok`。
- 关键值：equity 785.76031；capital 785.76031；peak 805.651642；day_start 785.76031；consecutive_losses 0；kill_switch_stopped 0；exposure 0；最新持仓快照 `__FLAT__` 0；trades 20，最后 2026-09-28 06:00；池 5 标的各 20%；Gate `state=ON`、asof 2026-10-22 06:00、b_now 0.1286、drop -10.0pp、needs_human=true。
- 准入：完整、可读、账面空仓、无未决键、无新成交或风险变化。

## 执行时间线（UTC）

- **07:44:57** 停服前硬断言旧运行/磁盘 real 与 ops SHA、PID 2645180；stage SHA 复核通过；仅停止 `xnlh-real`，确认 `inactive`、`MainPID=0`、无残留进程。
- **停服副本**：backup SHA256 `9eb675c75bc29c6781a0eab1fc3602336af4533ea819b509321db4020f8d5386`；gzip `a85109ce061120e3397f397866aa84dc753e98893bd81d6510748a913f943ca8`；integrity `ok`。值与停服前一致：equity 785.76031、`__FLAT__`、20 笔成交、风险与 Gate 未变。
- **07:45:39** 同目录 `mv -T` 先替换 ops、再替换 real；两者 `root:root 755`，stage 已消费。启动 `xnlh-real`。
- 新 MainPID **2666345**；启动 07:45:39 UTC；NRestarts 0；运行/磁盘 real `85c39680...`；ops `d8df08e5...`。
- **07:45:48–51** 初始化完成：参数签名 `bd92ed9d...` 零漂移；独占锁获取；5 标的加载；WS 连接并订阅 AllMids；初始权益 $785.76；FeedSync 360 bars；Gate 按原状态 CLOSED（ON）拦截入场；5 条信号落库；WS 实时流 ACTIVE。
- **07:50:01** 自然 cron 心跳 `[OK]`，cron 命令指向 `/opt/xnlh/bin/xnlh-ops heartbeat`，即新 ops。
- 07:45:50–07:51:13 引擎心跳连续，约 31 秒一次；dashboard/collector PID 与启动时间未变，未重启。

## 部署后副本（07:50:15 UTC）

- post backup SHA256 `355d435c3527f16f2c252ca17a78af42fc1375fb7f0fdc173c857e2f823229fe`；gzip `368bc6d5c3874fb7f34596767734bc4d2f865858164d14bd73bbb2458462615b`；integrity `ok`。
- equity 785.76031；capital 785.76031；peak 805.651642；day_start 785.76031；consecutive_losses 0；kill_switch_stopped 0；exposure 0；最新快照 `__FLAT__`；trades 20，最后 2026-09-28 06:00；池与 Gate 完全一致。
- `event_log` 27→24，`event_log_archive` 5505→5508（恰好归档 3 条）；`position_snapshots` 83069→80310（清理 2768 条旧快照 + 新增 9 条）；`signals` 5085→5090（初始周期新增 5 条）。其中3条事件已逐项核实归档完整；快照清理虽为旧代码行为，但codex复核确认1,872条尚未满30天记录提前清除，已登记保留边界缺陷，不能将其全部称为正常到期清理。
- 最后 200 行日志无 panic/ERROR/WARN。

## 回滚

- 旧件、`manifest.sha256` 与 `rollback.sh` 位于 `/opt/xnlh/backup/tls-20261022-95fb875/`；旧 real `37570f0c...`、旧 ops `2105c084...`。
- 拟回滚命令：`bash /opt/xnlh/backup/tls-20261022-95fb875/rollback.sh`。**未执行**，需单独授权。

## 边界

- 未合 main；未回滚或恢复数据库；未改 unit/配置/cron/Gate；未手动下单；未升级服务器软件包；dashboard/collector 未重启。
- 完整 `cargo audit` 仍剩 5 项（PyO3 2 项、quinn-proto 3 项）退出 1；本批六条目标 TLS 公告 0 命中；不声称全仓漏洞清零。
- 新 real 已在生产实际建立 REST/WS 连接并完成 360 bars 同步，验证了 TLS 在线链路；未发生自然开仓/成交，执行与成交路径未验证。
- 远端本批临时目录已清理；`/opt/xnlh/backup/tls-20261022-95fb875/` 保留。本地证据在 `scratch/deploy-tls-20261022-95fb875/`。

## Codex独立复核补充

2026-10-22 11:55:30 UTC运行身份/四小时稳定性、三副本及事件归档通过；历史快照保留边界与未演练回滚模板缺口另单登记。以[独立验收与修正](T_DEP_20261022_TLS_ACCEPTANCE_CODEX.md)为准，原执行材料保留。
