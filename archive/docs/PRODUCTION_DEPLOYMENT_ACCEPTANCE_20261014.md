# T-DEP-20261014 独立部署验收

- 审核者codex；登记2026-10-13 18:13:03 UTC；业务来源1cb52f6a319e0e4a891bc1480c90c926c17ef085。
- 后续状态：用户明确“合入吧”，本验收文档已随main@28f405b合入；下面“候选/未合main”均为当时登记，不是当前待合任务。三Python补发布另见[SYSTEM_CLOSEOUT_20261014.md](SYSTEM_CLOSEOUT_20261014.md)。
- omp交付文档提交43b9f10eb50d0ef03ffeaed2b6e3f13d250243ab，仅DECISIONS/TASK_BOARD两份文档。本候选以最新origin/main为基点承接该两份登记文本，保留来源引用并增加codex自己的验收/文案校准；未改写omp分支历史，未合main。
- 本轮只读生产文件、进程、服务、crontab与日志；业务SQL只查已有本地只读immutable backup副本。未新增生产备份、写脚本、改配置、重启、回滚或开门。

## 核查结论

- 13个发布目标（两Rust+11现役文件，其中10个Python/1个JS）逐项SHA与已批准manifest匹配；Python源码SHA另与git show 1cb52f6逐字节核对。实际运行/proc SHA与磁盘一致，Rust两SHA为f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad及4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01。
- OMP重新封装包：tar de0fa07f69ee09cd974645ad09116452c2a58bbf3bb2739a06754e37157a255f；gzip 722e24888251d0b6cca9b41cfd045719559caa14fb8eff8977a8e9ac9b721d89。两层本地独立核验，包内文件集仅13载荷+manifest，全部载荷SHA同批准候选；容器hash改变不等于业务改变。未重新跑无关全量门禁；复用已验证同一业务版本。
- 服务截至2026-10-13 17:55:46 UTC：real active/PID2349429/NRestarts0，dashboard active/PID2349434；实际启动17:23:46 UTC。参数bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85、真实模式、独占锁、五标的池与WS启动均有实际日志。
- 13个备份原件逐项匹配旧SHA，另有release-manifest.json，共14文件。临时/tmp目录已不存在，无stage残留；unit SHA ec96015e224ab61d97c823bcc2977c17d05bb336416f7d94b37e7debac21eeee保持，广度cron保持07:15 UTC。
- 下载包SHA 8d52041879f13b09c294cbd3a1efda8c9a3a3019b83099656df38551aa51fdd4；四份已下载库各自SHA与SHA256SUMS及压缩包内原件一致，integrity_check均ok。本轮未将四库独立采集称为跨库原子快照。
- 账本副本截至17:24:28 UTC：capital/equity785.76031，peak805.651642，day_start_equity785.76031，consecutive_losses0，kill0/reason空，exposure0，最新快照__FLAT__；20笔交易，末笔2026-09-28 06:00:00。资金/核心风控/Gate/池/交易数量与codex16:49:14副本一致。omp报告17:19现场刷新，本轮没有独立留存额外的17:19账本，不虚报该时点已独立查询。
- Gate ON/asof11:00 UTC/B21.43%/drop-25.7pp/needs_human=true/resume空；启动17:23:58明确CLOSED并保存5条信号。未来自然恢复后的开仓/止损挂单不属于本轮已发生事件；保留既有T-OBS-16/17观察项，不造新试单。
- 心跳窗口2026-10-13 17:23:57 UTC至2026-10-13 17:55:34 UTC，60个点，最大间隔34.0s、>90s为0；此所读日志窗口未见panic/ERROR/SL-Guard Warning，不外推全天。没有新增生产数据库统计。
- 面板认证后7API的200记录由omp提供，本轮独立核实其服务、源码SHA和仓内只读实现；未读取生产登录凭据或声称自己又登录验证。实验页移除对应源码与此前独立路由验收一致。

## 校准与可操作回滚入口

- 交付的9个Python文件为笔误，实际10个；14个备份文件包含manifest，不能称14个原件；TASK_BOARD到同目录DECISIONS的链接已修正。
- 线上rollback.sh不存在，先前给出的bash /opt/xnlh/backup/deploy-1cb52f6/rollback.sh不可用。本地rollback.sh语法通过、引用的所有旧原件存在且SHA正确。以下为候选命令，必须先另获明确回滚批准，未执行：

    wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && ssh xnlh-aliyun 'bash -s' < scratch/deploy-1cb52f6/rollback.sh"

- 主工作树被omp短暂文档污染并撤销的过程不由本轮追溯重建；fetch时及最终git status核查主树干净，main仍1cb52f6。omp现存已完成worktree由其本人注销，不擅自删其工作区。

## 结果与证据

部署本体独立验收通过。候选只更新文档与版本锚点，不改业务/规则/资金/参数；main合入另须用户批准。旧准备分支与omp原文档分支作为来源保留，不再把两份旧状态重复合并。

机器收据：scratch/deploy-1cb52f6/codex-acceptance/live-readonly.json、snapshot-verification.json；业务输入四库副本留在post-verify/。收据使用UTC时间；北京时间对应10-14凌晨，不把标识中的日期冒充服务器UTC日期。

- 语法补证：本轮codex对已核对SHA的10个Python载荷逐个AST解析通过；仅证明本轮检查，不把omp文案的9条自动当作原先确已执行10条。
