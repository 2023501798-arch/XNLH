# 成本可信性接口：real单件发布前检

codex；2026-10-24 UTC。user明确“合入 部署”，指定21b7a7d已快进合入main；另单独回复允许本批前后副本核查清理。实际切换待完整报备后的明确执行，本轮未上传产物、stage、备份远端程序、停启或替换。

## 来源和产物

来源 `21b7a7d7dc89dc54c2ced376d05749fccee4831a`，受测业务 `02168c9231ba0cb429d55b40c5e26dbc2b57f0d0`；干净来源worktree在状态登记前git diff来源为空，quant-rs与受测源码零差异。复核原全量13/13/直捕0/日志SHA，不重跑同源门禁。

仅real：7442040B，SHA256 `d50485aa9cf4952a5b3fd43d75001c924cab235e8298f58a78911d6e4be0252b`；gzip3506543B，SHA256 `7add4680f390f7977f82b3807ae2518b6e717b14d37d3c6c02c3072ec4632680`。禁网/隔离HOME与数据目录/屏蔽.env的真实release --once --dry-run退出0；预期无真实行情时fail-closed，不冒称真实账户验证。来源、命令和收据在同名JSON。

## 前基线（2026-10-24 09:09:08–09:09:10 UTC取副本）

以mode=ro .backup导出，经gzip+scp -O -C下载；原件17661952B/SHA88a28f47c905dedc2b3654a5915815418cdb4d3a2a72242128fe5339fbe29f46，压缩2666626B/SHAd473bdb715a7fa3a7671bd8feff4d4985b93df08e27d7a9972d022ab0fc90dd5。两层远端/本地一致，integrity ok，核查后原副本SHA不变；远端专属preflight目录清理返回CLEAN。

最新权益/完整持仓批次09:08:51 UTC：capital/equity785.76031，账面0仓；权益间隔31/33秒。peak805.651642/kill0/reason空/连亏0/day_start785.76031/anchor2026-10-24/exposure0/未决键0；成交20笔/池5标的。Gate ON/asof2026-10-24 06:00:00/b_now0.1429/needs_human true，与过去一天快照区别如实保留，不当部署漂移。

当前real PID2822659/启动06:47:25 UTC/active/NRestarts0；运行与磁盘SHA均 `8e07f7e930d2402642ed456d98f828f67d4966cfdbd9fcfc8251c71173db0601`。ops d8df08e5、其他两服务原PID、unit ec96015e及cmdline208b6704未变。副本成本head1/revision28/claims0，head与最新audit的版本/摘要/载荷一致，仍Unallocated；原始216批/0events。初次本地错误把revision计数固定1已纠正，未动任何业务断言或线上数据。

上述均为取证时点事实，不保证稍后的状态；实际停服前仍须刷新副本及旧运行身份，任何漂移停止。账面空仓/未决0不扩成实时交易所挂单全量结论。

## 固定执行清单（尚未执行）

1. 再核旧PID/运行与磁盘SHA/unit/cmdline及无run_daily，新副本资金/持仓/风控/池/Gate核查；失败退出。
2. 固定gzip载荷上传、双层SHA与普通成员逐件校验；备份当前real和byte-identical ops、manifest/守卫rollback到/opt/xnlh/backup/cost-trust-20261024-21b7a7d/，同目录stage校验。
3. 仅stop real，确认inactive/MainPID0无残进程，stopped副本验证后mv -T替换再start；核新PID/双通道SHA及其他服务不变。
4. 核启动参数/锁/REST/WS/自然后台新摘要：出现as-recorded、revision/digest、settlement unproven及risk-ineligible；既有cost头/审计仍一致，不改payload版本/表结构，不让“缺证据”变已结算。
5. 新心跳及自然巡检、前后副本资金/全shadow/池/成交和原成本记录留存核查，temp/stage清理；异常留现场，不自行回滚。

回滚命令（尚未安装或执行）：`sudo -n bash /opt/xnlh/backup/cost-trust-20261024-21b7a7d/rollback.sh`。恢复当前8e07f7e9与byte-identical ops/只重启real，不覆盖数据库；回滚单独授权。脚本由现役helper渲染，bash语法通过，SHA d78838ffd1ac383295c48226ef071b9337aa36a44460b98c50511acd65ad5f10。

本批不改ops、unit、其他服务、配置、Gate、模型、原PnL或风控输入；不手动试单，不把空账户验证当非空真实手续费已归因。收到报备后的“执行本批 real 部署”才执行上传/替换/重启。

## 生产实施与验收（2026-10-24T09:26:43.627502+00:00）

user在完整前基线/来源/产物/回滚报备后明确“执行本批 real 部署”；已授权副本范围不变，执行批准记录时刻见JSON，不冒充消息精确时间；回滚未批准且未执行。即时pre/ready/stopped副本与旧PID/运行磁盘SHA/unit/cmdline、无run_daily复核后，gzip+scp固定载荷上传、两层SHA/三个普通成员和逐件SHA校验，旧real与byte-identical ops/manifest/守卫rollback备份及同目录stage完成；仅stop real，确认inactive/MainPID0无残进程后mv -T替换并start。

- 新real **2026-10-24 09:18:06 UTC** 启动，PID **2827129**，运行/磁盘均为`d50485aa9cf4952a5b3fd43d75001c924cab235e8298f58a78911d6e4be0252b`；末次2026-10-24 09:25:15 UTC仍active/NRestarts0。其他服务原PID/启动时间及ops d8df08e5未变。
- 既有参数签名bd92ed9d、独占锁、5标的、REST360 bars、WebSocket/新鲜资金心跳通过；Gate仍ON/b_now0.1429，启动后自然巡检OK。未改配置/模型/风险阈值或手动试单。
- 首个自然后台周期实际输出as-recorded only、revision/input_digest、settlement unproven、risk-ineligible，日志版本/摘要与下载head一致，无cost evidence missing/unverifiable或旧SQL失败。真实费用head仍Unallocated；本批只读投影不是资金费归属或最终净PnL启用。
- 资金785.76031/账面0仓/peak805.651642/kill0/连亏0/Gate ON及全shadow、池、成交逐行相同。启动维护删除290快照，逐条均过30天，共同快照未变，归档新增0。
- 三张cost表及旧event_log_archive schema保持。停服前30条历史revision全部原样留存；自然周期后31条，head与最新audit匹配，既有Unallocated payload/claims不变，未新建表/列或覆盖旧财务结果。原始证据当前219批/0events。
- 专属temp目录与stage精确清理；旧real8e07f7e9、byte-identical ops、manifest/守卫rollback保留于`/opt/xnlh/backup/cost-trust-20261024-21b7a7d`。未执行回滚，不恢复/覆盖生产数据库。

本批完成成本可信性接口真实空账户上线验收；非空真实成交仍待自然观察。资金费身份/归属及最终性、净PnL连亏、入出金净值政策继续独立待办。纯文档收据更新不重跑已验证同源全量；操作器全文和阶段日志先归档再清理，本候选记录分支尚未合main。
