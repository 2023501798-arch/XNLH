# EF-02 与快照保留修复生产发布前检 — codex — 2026-10-23

## 授权与当前状态

用户“允许 全部允许”承接本批部署前后trading_log.db只读.backup、下载核查与临时目录清理请求。已完成本次前副本，后续刷新/停服/部署后副本仍在相同授权范围，不重复索取读库同意。该回复尚不替代AGENTS §3要求的基线报备后具体生产替换/重启“执行”；当前未上传发布物、未stage、未停服/替换/重启，未执行回滚。

本分支从最新origin/main abbc64b建立，承接已推送本地扩展安装与上一合入状态回写；旧文档分支不重复合。只新增证据文档，不改业务或规则文件，不重复全量门禁。

## 来源、产物与干净构建证明

- 来源完整commit：eaf303139840ff55a40a148db8604684a5544450，已是主干abbc64b714b79b8fcc9a5bed94acd237170b3192的祖先；该源全量门禁前后tracked差分为空，原始直接收据保存在已合[组合验收](RELEASE_INTEGRATION_CODEX_20261023.md)及JSON。本轮quant-rs与该commit差分为空，部署前再次检查来源和产物身份。
- real文件：/mnt/d/XNLH/scratch/release-integration-20261023/release/xnlh-real，7010296字节，SHA256 939351e78e96b88d2d602d06e58aa06ba99e0d21b7aa0c45838e1491e0c22ed5。
- gzip：/mnt/d/XNLH/scratch/release-integration-20261023/release/xnlh-real.gz，3314635字节，SHA256 da37eddb0f41a725f1a3cdf57be11c24117781a6316b7f352a8ec6c655a63984；本轮解压回环摘要匹配。
- 现役real运行与磁盘：85c39680b48d3d006fb90a80065ef055300251eafd4035978996dcde6a09dd78，PID2666345，2026-10-22 07:45:39 UTC启动，NRestarts0；取证前后均一致。dashboard/collector均active。
- ops现役d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f与本批相同：正常发布不替换ops、不改unit，不重启dashboard/collector，不动配置/cron/Gate或策略阈值。
- 新real禁网、隔离凭据与私有运行目录的--once --dry-run退出0。其空池/无行情/无真实账户门禁诊断为刻意私有夹具的fail-closed输出，只证明初始化和单轮可退出，不声称已验证真实REST/WS或成交。

## 07:32:02–07:32:03 UTC 前基线

使用服务器专属/tmp/xnlh-release-20261023-abbc64b-preflight目录，sqlite3以file:/opt/xnlh/data/trading_log.db?mode=ro仅执行.backup；gzip后scp -O -C下载，原件及压缩包摘要/字节两级匹配。本地以mode=ro&immutable=1核查；远端目录已精确清理并返回CLEAN。

| 项目 | 实测 |
|---|---|
| 副本原件 | 17207296字节 / 814b1c46f16e683a717a96a1fa109c967e3bf51bbde0bc342b65102fc280c451 |
| gzip | 2601867字节 / 2bd57da687929d1f54449c626c5f6d8c137bcb788a4abde4cd9baccc521dce60 |
| integrity_check | ok；本地只读核查前后文件摘要不变 |
| 权益/资金 | 785.76031 / 785.76031 |
| 最新权益与完整持仓批次 | 2026-10-23 07:31:54 UTC；__FLAT__，size/notional=0，1行；equity.positions=0 |
| 权益节拍 | 最近三行07:31:54、07:31:24、07:30:51，间隔30/33秒 |
| peak_equity | 805.651642 |
| consecutive_losses | 0 |
| kill switch | stopped=0，reason为空 |
| 当日基准 | day_start_equity=785.76031，daily_anchor_day=2026-10-23 |
| exposure_pct | shadow_state=0 |
| Gate | ON，asof=2026-10-23 06:00:00，b_now=0.0857，drop_pp=-14.3，needs_human=true |
| 在途/未决 | entry_inflight/sl_inflight/pending_sl_cancel/sl_cloid/sl_px/external_close_pending/external_reduction前缀键均0项；库内无独立pending/inflight表 |
| 成交 | 20笔，最新仍为2026-09-28 KORU平仓，无新增 |
| 巡检 | 07:30:01 UTC [OK] |

以上是本次数据库账面及服务日志事实。未查询交易所实时持仓/挂单，不把“未发现账本在途键”扩张为交易所无单。Gate ON是取证时状态，不能保证未来不自然恢复。执行部署时重新取副本并要求资金/风险/持仓/未决项仍满足本批基线，旧PID/运行与磁盘SHA再硬断言；漂移或未知时停在替换前，不能沿用旧快照默认安全。

## 待批准的一批生产动作

1. 本地再核对固定来源、real与gzip双SHA；刷新线上服务/PID、二进制与即时只读.backup并下载核查。
2. 创建本批传输目录/tmp/xnlh-ef02-20261023-abbc64b，仅上传新real.gz、manifest与经本地语法验证的固定回滚脚本；压缩/解压两层SHA及字节数不符立即中断。
3. 备份现役real、ops及本批manifest到/opt/xnlh/backup/ef02-20261023-abbc64b，校验旧SHA，留存当前TLS安全版本；不清理任何历史备份。
4. 同目录install新real stage并验SHA；在停服前再断言旧PID/运行/磁盘SHA，执行源未漂移。不得因备份存在而跳过断言。
5. 仅stop xnlh-real；确认inactive/MainPID0且无残留，取停服副本并下载核对账面基线；异常不替换。
6. 仅mv -T同目录新real，核对磁盘SHA后start xnlh-real；确认active、新PID与运行/proc及磁盘SHA均为939351e7完整目标值，参数签名保持bd92ed9d。
7. 检查独占锁、5标的、实际REST/WS/行情同步与新心跳；检查新启动窗口无panic/TLS错误及新增异常；服务查询异常时交叉核查进程和日志，不自动重启重试或回滚。
8. 取部署后只读.backup下载，复核资金/峰值/连亏/熔断/Gate、持仓完整批次及未决状态；正常初始化允许按30天清理到期事件/快照，但不可将业务值漂移视为正常。等待一次自然5分钟巡检取证，不手动重复触发通知或下单。
9. 核查所有本批stage与云端传输目录无遗留后清理本批临时目录；保留版本备份、manifest、回滚脚本与本地副本证据。DECISIONS/TASK_BOARD登记批准人与执行时刻，执行收据留独立文档分支待后续合入。

## 回滚预案（未执行）

命令：bash /opt/xnlh/backup/ef02-20261023-abbc64b/rollback.sh

回滚草稿SHA256 5392dd6ef57f28a67656074706f32a13498e25dca03969ad527d9cd6e066ed49，调用已合守卫生成器并通过bash -n。需备份的TLS安全real85c39680/opsd8df08e5为目标；拒绝回到TLS修复前版本。执行前同时核验当前新real/ops、双stage、旧PID，停服后校验inactive/PID0/无残留，逐文件原子还原，新PID运行/磁盘SHA一致后才报成功。本批远端备份及脚本尚未建立，不能冒称命令现在可用。

本次部署批准将覆盖上述备份/上传/新回滚脚本留存、仅real停启替换、已授权前后副本及本批目录清理。**实际回滚仍须单独明确批准**；若部署失败，保存现场并报故障，不自动切回旧件。当前生产未改变。
