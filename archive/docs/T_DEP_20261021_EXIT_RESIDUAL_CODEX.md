# EXIT-RESIDUAL 交易引擎发布（codex；2026-10-21）

## 授权与最小范围

- 用户明确“合入 并且部署”，随后单独明确允许本次部署前后取生产trading_log.db只读backup副本、下载核查并清理远端当批临时目录。消息精确时刻未提供，不冒充记录时间。
- codex已将4bcdebe008817fd5d43ab9a7e29ce1ea2afe386b纯快进推送main，并ff-only同步；原主树CLAUDE.md和.claude/settings.json删除保留。
- 仅替换/备份/stage生产 /opt/xnlh/bin/xnlh-real，停启xnlh-real服务；不替换ops、服务单元、配置或其他源码，不重启dashboard/collector，不开门、不试单、不改凭据；回滚另批。
- 用户本轮不启用子Agent；codex自行复核，不声称独立审阅。

## 来源、发布前验证及基线

- 来源 4bcdebe008817fd5d43ab9a7e29ce1ea2afe386b；受测业务87427acc824304cadfd522b055672274d0fe3da2；204 Rust单测与全量13/13收据复用，不重复跑全量。
- 干净独立工作树离线locked release build直接退出0；构建前后tracked diff为空，source-proof.json记录于2026-10-21 14:49:08 UTC。仅构建real，不构建/发布ops。
- 新binary SHA256 736f77fa28c4ff7c3c5d889685bf099434ac3520e642982b9881ef0bba7ae9cd，8141848字节；gzip SHA256 10abad1d52ee047306c7d8fac37000ddd0a5e237da040dc524b3176d1c1a1c96，3855540字节。
- 新release真实入口在禁网/私有HOME/TMPDIR/库/无凭据下 --once --dry-run 退出0；参数哈希bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85一致。NullBroker取数不可信/缺私有池和Gate的预期fail-closed诊断，不当成生产或交易执行验收。
- 生产只读版本14:43:06 UTC：三服务active，real PID2581079、运行与磁盘80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471；ops2105c084；dashboard2637525、collector1755712，run_daily未见。
- 本次backup双层SHA核对一致，integrity_check=ok。最新equity 2026-10-21 14:42:36 UTC，capital/equity785.76031，最新完整快照__FLAT__；peak805.651642，kill0/原因空，连亏0，day_start785.76031，Gate ON/asof2026-10-21 06:00:00，b_now0.2；在途键缺席，交易20条，5标的池。交易所实时账户/挂单未单独核查。
- 用户已给部署授权，上述来源/新旧SHA/基线/回滚命令在替换前报备；实际替换前再次刷新backup和身份并硬断言无漂移。
- 原发布脚本入口会额外发布ops和服务文件、直接查源库，不适用于本批最小权限；复用其SSH/SCP工具函数，按本地分段操作器只执行本批已授权动作。操作器全文随最终证据归档。

## 回滚准备（未批准/未执行）

- 旧版留底目录 /opt/xnlh/backup/residual-20261021-4bcdebe；仅保存binary/manifest/rollback.sh，不备份凭据。
- 回滚命令：bash /opt/xnlh/backup/residual-20261021-4bcdebe/rollback.sh。校验预期新旧SHA，临时同目录安装旧binary、停服务、原子替换并启动；不恢复/覆盖数据库。
- 留底脚本仅准备与语法核验；任何实际回滚须用户单独批准。

## 当前阶段

- 部署已完成且限定核验通过；详细实测结果如下。发布记录在独立文档分支，尚未合main。

## 实际执行与验收（2026-10-21 14:57:42 UTC记录）

- 14:49:35 UTC，gzip与解压binary双SHA验证；旧real以保留权限方式留底至/opt/xnlh/backup/residual-20261021-4bcdebe/xnlh-real，manifest及rollback.sh完整留存；同目录stage为0755/root:root，摘要为新736f77fa，尚未停服。
- 停服前再次刷新服务/运行exe/磁盘/ops身份并独立取immediate backup；业务字典与已批准前副本完全一致；旧件与stage硬断言通过。随后stop并确认inactive/MainPID0且pgrep无引擎残留，mv -T原子替换real，再start；未daemon-reload、未更新unit/ops或任何配置。
- 新服务启动时间2026-10-21 14:50:22 UTC，MainPID2641443、NRestarts0；14:50:35与14:56:11两次运行/proc/exe及磁盘SHA均为736f77fa28c4ff7c3c5d889685bf099434ac3520e642982b9881ef0bba7ae9cd。dashboard2637525/collector1755712及启动时间/NRestarts不变，ops2105c084不变。
- 启动参数签名bd92ed9d全值一致，独占锁成功，5标的载入、Hyperliquid WS连接/订阅、10 DEX聚合正常；360 bars同步成功，Gate CLOSED/ON拦截开仓。最新所见心跳14:55:57，最后8个心跳最大间隔34s；14:55:01自然cron heartbeat OK。限定日志窗口无panic/ERROR；不声称全历史无异常。
- 三份本地下载副本pre/immediate/post均双层SHA吻合、integrity_check ok，关键业务字典逐项一致：capital/equity785.76031、__FLAT__/0仓、peak805.651642、kill0/空原因、连亏0、day_start785.76031、Gate ON/asof2026-10-21 06:00:00/b_now0.2、未决键0、成交20条（最新2026-09-28）、5标的完整池配置/updated_at不变。post完整equity及仓位批次时间14:50:32 UTC。
- 账本发生预期变化：equity/快照继续自然追加，启动时既有30天保留清理删除8个old event_log与8141个old snapshots；immediate→post快照89316→81176（删除8141并追加1），event_log41→33，trades仍20。未人工执行业务SQL、恢复/覆盖原库；“关键资金/风险状态一致”不等于“数据库字节未变”。
- 14:56:11 UTC精确清理 /tmp/xnlh-residual-20261021-4bcdebe；当批stage不存在，远端旧件/manifest/回滚脚本保留。未执行回滚，不删除其他备份。
- 生产旧源码99cd4a6至新4bcdebe的real及shared crates差分核对：仅engine.rs增加13行与正式测试追加727行；无共享crate业务差分，不携带额外模型/风控参数改动。
- 本轮无真实成交/部分退出，不能用平稳空仓证明真实部分成交场景已在线发生；修复正确性依据离线反向/回归，新版本上线身份与无状态漂移按本次收据限定验收。
- [完整操作器、原始收据及三副本业务对照](T_DEP_20261021_EXIT_RESIDUAL_EVIDENCE_CODEX.json)。本地原始日志/二进制/三份副本留在scratch/deploy-residual-20261021；临时脚本归档后清理，不入活跃业务目录。
