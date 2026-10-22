# TLS安全补丁发布准备（codex；2026-10-22）

状态：deploy_authorized_pending_database_backup_permission。用户明确“部署”已授权本批发布；本次数据库副本许可另待用户明确答复。记录 2026-10-22 07:34:43 UTC。没有生产写入、库读取、停服、替换或重启。

## 来源与固定产物

源码95fb8752b3d983ad6c781592f973906c9b96256d；干净独立工作树，构建前git diff 95fb875为空、git status为空。locked/offline release重新构建39.242s、退出0；与已验收261ed07的quant-rs业务源码相同。该业务候选13/13门禁、六目标公告0命中，完整audit另外五项仍登记。

- real：6839160字节，SHA256 85c39680b48d3d006fb90a80065ef055300251eafd4035978996dcde6a09dd78；gzip c4df483178b0a6860c88e5940927651de53fb43280faf6ef7cf3c69681144fb1。
- ops：6862776字节，SHA256 d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f；gzip 65bed3f6d282cadbc8aad0a76640dd35545cf24c88e0d3ec70d2fbd7600ceb20。
- 私有HOME/TMP/CWD、清除凭据/代理、禁网--once --dry-run退出0，证明启动与缺源fail-closed，不证明TLS在线连接。
- manifest、构建日志、smoke日志与只读现场原文已留存本地scratch/deploy-tls-20261022-95fb875。

## 服务器上的实际情况核实（不含数据库）

2026-10-22 07:30:21 UTC：real active/PID2645180/NRestarts0，启动2026-10-21 16:52:33 UTC。运行exe/磁盘real同为37570f0c3bc9d6da2a6e6332ff48e04211f7de038dd9d18036895951bb829160；ops磁盘2105c0846a38bab52439c10189ca6a0792ad868d098ffccda81ae0dcab083f59。
dashboard2637525、collector1755712 active；最新所见心跳07:30:05权益约785.76/0仓，cron07:30:01 OK。日志不是完整资金、风控或交易所挂单证明。

本批peak_equity、kill_switch、consecutive_losses、capital/equity精确值与最新批次、Gate及未决状态尚未从新副本核查，不套用历史副本。没有读取生产.env或凭据。

## 已授权部署的限定执行清单

1. 待本批副本许可后，在/tmp/xnlh-deploy-tls-95fb875以源库mode=ro创建trading_log.db的SQLite .backup；gzip/scp -O -C下载，核对两层SHA与integrity，仅本地只读核查。
2. 准入：新鲜完整账面空仓、风险状态可读、没有未决开仓/止损/外部待核，不以Gate关闭替代这些条件；任何不满足先报告，不清键或改Gate。
3. 报备资金基线和本清单后，复核运行/磁盘旧SHA、服务PID与无run_daily/活跃ops；先上传gzip并核对两层SHA、旧件/manifest/rollback留底，再同目录install创建两个stage并复核。
4. 只停止real，确认MainPID0/inactive且无残留进程；取stopped副本核查无新成交/非零持仓或风险变化后，同目录mv -T原子替换ops及real，再启动real。
5. 运行/磁盘双SHA、新MainPID/启动时间、参数签名bd92ed9d、独占锁、5标的、REST/WS/行情、首周期与后续心跳；dashboard和collector不重启、不改unit/配置/cron、不升级服务器软件包。
6. 取部署后副本，核查资金/持仓/风险/门禁/未决/成交；待自然巡检运行新ops并观察一个完整引擎周期后清理专属临时目录与stage，保留旧件与证据。不把空仓观察升格为真实成交验证。
7. 失败保留现场并报告，不自行回滚或恢复数据库。拟回滚命令 bash /opt/xnlh/backup/tls-20261022-95fb875/rollback.sh；仅恢复旧real/ops并停启real，需单独授权，当前未上传、未执行。

通用deploy_rust_binary.py存在直接主库查询及service顺带替换，本批仅复用其SSH代理和传输函数；本清单保留副本、停服、漂移硬断言和双产物核验，不运行其execute_cutover。

## 当前交付

用户部署授权保留有效；等待的仅是AGENTS.md §3 Ask First 2要求的本批前后数据库副本许可。Go/Python/OS根存储与其他五项审计记录不夹带本批发布。EF02继续暂停；用户主树原有两个规则文件删除不改动。
