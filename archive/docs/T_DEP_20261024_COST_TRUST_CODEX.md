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
