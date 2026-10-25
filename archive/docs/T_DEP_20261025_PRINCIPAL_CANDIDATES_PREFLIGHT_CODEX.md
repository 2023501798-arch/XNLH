# 本金候选只读评估：real发布前检（codex；2026-10-25）

## 当前状态与来源

状态 `deployed_verified_pending_docs_merge`。user已明确“合入 部署”；候选已纯快进合入，本地main=origin/main=`4ec4fa36bf0a6a233aa3db2084d3d896dc030c77`。保留main中用户原有CLAUDE.md/.claude/settings.json删除，不恢复或提交它们。

本批发布分支codex/T-DEP-20261025-PRINCIPAL-CANDIDATES基于该最新远程主干。业务门禁源`4839c14376ba862c34db20fda4e1f365c1e5454f`与已合来源在quant-rs/quant-go/quant/scripts/quant/services差分为空，构建前后干净。复用同源最终13/13/数字0、584 Rust、13项新增实际worker/SQLite/解析用例，不为部署重复全量门禁。

本批只更新本金候选分类和缺证据摘要，不启用NAV/可消费本金，不修改原风控/资金费或交易策略。现有通用发布器整体路径还会处理ops/service及直接查询生产库，本批沿既有单件real分段规程，不扩大生产闭包、不修改发布器。

## 固定本地发布物与隔离验证

- 命令：`cargo build --locked --offline --release -p xnlh-real`；实际数字退出码0，耗时56.315秒；复制冻结本次产物，不拿后续共享缓存的任意文件当已验证产物。
- real SHA256 `ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e`，7,606,840字节。
- gzip SHA256 `79a0e1cc85fdb2acf3065b4f3ec9c56bb725cd6014dbd01d4310f0e251665c0c`，3,572,250字节；固定保存在 `/mnt/d/XNLH/scratch/deploy-principal-candidates-20261025/`。传输阶段仍须复核压缩/解压两级摘要。
- 实际release `--dry-run --once` 在私有网络/挂载命名空间运行，空环境遮罩生产.env、无外网路线/loopback未启，NullBroker与独立临时DB；退出码0。空夹具的缺K线/缺Gate/不可信500模拟权益等诊断为预期fail-closed，不当作线上故障或真实账户/非空本金验收。
- dry-run/once不开真实账户client或后台worker；非空真实worker闭包证据来自固定源已有正式本地HTTP回归，不把本轮空夹具升级成真实入出金证明。

## 线上只读快照：2026-10-25 04:55:34 UTC

- real active/running、PID2852486、启动03:58:10 UTC、NRestarts0；运行与磁盘SHA均旧 `5b25d037754ac2f2b8130f21c39e01df0a3295e72e9dfb8586be4affb0bd3d0c`，7,583,288字节、admin:admin/775。
- ops SHA `d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f`。dashboard2637525、collector1755712均active/running，NRestarts0与启动时间未变。
- 原始cmdline字节摘要 `208b67044d4cec9a75f7aa75e76d2be61f46fe22f962791c808ec6ca9d535c5d`；不与参数签名算法混用。
- 最新已见心跳04:55:34，四舍五入权益785.76、0仓；巡检04:55:01 [OK]。后台旧费用摘要仍明确unallocated/risk-ineligible；本次新本金摘要尚未上线。
- 该瞬间未见run_daily进程，不保证后续无调度。仅状态/文件身份/日志检查，未sudo/未写服务器、未读库/凭据。
- **本批精确资本/equity/峰值/日初/连亏/kill/Gate及本金证据前基线尚未取得**。前批04:04:46副本不作本轮即时证明，日志0仓不等于交易所实时挂单绝对为空。

## 拟执行闭包与恢复清单（尚未执行）

1. 先独立取得本批前后只读trading_log.db `.backup` /下载核查/专属临时目录清理授权。只读源库备份、gzip+scp -O -C下载、两层SHA及完整性后，本地副本核实资金、完整持仓批次、原风控/Gate、费用/风险审计与本金采集前基线；不直查主库业务SQL。
2. 财务基线、来源/clean证明、新旧完整SHA与回滚命令报备后，等待最终“执行本批 real 部署”。计划临时目录 `/tmp/xnlh-deploy-principal-candidates-4ec4fa3`，旧件备份 `/opt/xnlh/backup/principal-candidates-20261025-4ec4fa3/xnlh-real`。
3. 只替换 `/opt/xnlh/bin/xnlh-real`：旧5b25d037→新ad5ec661。复核压缩/解压摘要、旧运行/磁盘SHA与最新副本基线、无run_daily；备份已存在也不跳过旧SHA。资金/持仓/风险异常或版本漂移即停本批切换并报告。
4. 同目录stage校验，保持现场admin:admin/775；停服确认MainPID=0/无残留进程，按已批准空仓闭包复查后才mv -T原子替换；仅启动real，验证运行/磁盘新SHA、原参数、WS/REST/行情、连续心跳及自然后台摘要。ops、其他服务、service配置、cron、Gate和策略均不改。
5. 首轮可能轮转其他来源，不能把not evaluated写成本金已核；待自然NonFunding轮转验证实际候选/空窗及不可消费边界。无非空真实事件时保留该验证缺口，不加速调度、不转账造样本、不手动开仓。
6. 前后副本核验、旧件留底、精确清理本批暂存。异常保留日志，不自动回滚。核验区分引擎正常归档/写快照/追加证据与核心资金风控字段，不声称整个DB零变化。

本地守卫回滚模板已固化、bash -n通过但未执行，命令：`wsl -d Ubuntu-24.04 bash /mnt/d/XNLH/scratch/deploy-principal-candidates-20261025/rollback-real.sh --execute-approved`。只有本批备份存在且核对为旧SHA、线上仍为本批新SHA时才恢复旧real并停启该服务；不改数据库/ops。回滚另需明确授权，此时服务器尚无本批备份或脚本。

[原始收据索引](PRINCIPAL_DEPLOY_20261025/index.json)｜[收据与守卫模板](PRINCIPAL_DEPLOY_20261025/preflight-receipts.tar.gz)。本轮未上传任何生产文件、未创建远端暂存/备份、未替换、未重启或操作Gate。

## 本批授权副本与前基线：2026-10-25 05:01:36 UTC

用户明确“允许本批前后取副本核查并清理”。源库只执行mode=ro的SQLite backup，压缩后scp下载，两级SHA相符；本地mode=ro&immutable=1核对，检查前后原副本SHA一致，完整性ok。05:03:01 UTC仅删除本批两个远端副本文件并rmdir，返回CLEAN；无上传发布物、备份二进制、stage、替换或服务停启。

| 项目 | 本批已核实 |
|---|---|
| 原始副本 | 18,485,248字节；SHA256 `40e27bef6979dc8faa846cba9c0a15774aaab509ef885d6c72fce17770bff123` |
| gzip | 2,792,832字节；SHA256 `c4a1fa95795371e7ecf9c131b3beab66a28e59ec909ca5c72b9e216a6deb11f8` |
| 最新资金/权益/持仓 | 2026-10-25 05:01:27 UTC；capital=equity=785.76031，positions0；完整同批快照唯一__FLAT__且size/notional0 |
| 权益节拍 | 04:59:49、05:00:23、05:00:54、05:01:27 UTC，均785.76031/0仓；间隔31–34秒 |
| 峰值/日初 | peak_equity805.651642；day_start_equity785.76031；daily_anchor_day2026-10-25 |
| 熔断/连亏/敞口 | kill_switch_stopped0、reason空，consecutive_losses0，shadow exposure_pct0 |
| Gate | ON/拦新仓；实际asof2026-10-24 06:00:00 UTC，b_now0.1429、drop_pp-8.6、needs_human=true；未冒称本日实时重算 |
| 在途与历史成交 | entry_inflight_、sl_inflight_、pending_sl_cancel_、sl_cloid_匹配0；trades20笔，最新仍09-28 KORU/eod。只证明账本/影子键，不证明交易所实时挂单绝对为空 |
| 本金/费用证据 | 各来源151批，共453；events0、checkpoints3、cost_heads1/revisions265/claims0；151页NonFunding实际raw空、records0，不能推定无限历史全无本金流 |
| NAV/风险决定审计 | 当前未见nav_/cashflow_/peak_nav/day_start_nav键；risk_decision_audit表仍不存在，无真实退出，不补造决定或本金样本 |
| 旧服务与运行身份 | real active/PID2852486/NRestarts0，运行磁盘同5b25d037完整SHA如上；ops仍d8df08e5、dashboard2637525/collector1755712未变 |

## 固定最终切换清单（等待用户执行）

- 来源已合`4ec4fa36bf0a6a233aa3db2084d3d896dc030c77`；业务测试源`4839c14376ba862c34db20fda4e1f365c1e5454f`。构建时完整工作树干净；来源与业务测试源在相关业务目录差分为空，当前交接分支只追加文档/收据。最终13/13/数字0与release隔离启动0保持有效，不重新构建或换包。
- **只替换并停启real**：旧SHA `5b25d037754ac2f2b8130f21c39e01df0a3295e72e9dfb8586be4affb0bd3d0c` → 新SHA `ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e`，新件7,606,840字节；gzip `79a0e1cc85fdb2acf3065b4f3ec9c56bb725cd6014dbd01d4310f0e251665c0c`。仍保持admin:admin/775。
- 实际执行前再次刷新运行/磁盘旧SHA、最新副本资金/完整持仓/风控、其他服务和无run_daily。任何版本或资金/持仓异常停止切换；已有备份不豁免旧SHA核对。不用本节时点越过即时守卫。
- gzip+scp -O -C，两级校验；旧件留底 `/opt/xnlh/backup/principal-candidates-20261025-4ec4fa3/xnlh-real`；同目录stage校验后，stop确认MainPID0，再mv -T替换，仅start real。
- 核运行/磁盘新SHA、原参数、WS/REST/行情、连续心跳、前后副本；自然后台轮转验证principal摘要，未到NonFunding轮转则保留相应未验证，不改调度或转账制造事件。ops、其他服务、配置、cron、Gate、阈值与旧资金/盈亏不改。
- 专属暂存目录 `/tmp/xnlh-deploy-principal-candidates-4ec4fa3`；核验后只清本批目录，旧二进制备份保留。异常保留现场，不自动回滚。
- **本地守卫回滚命令**：`wsl -d Ubuntu-24.04 bash /mnt/d/XNLH/scratch/deploy-principal-candidates-20261025/rollback-real.sh --execute-approved`。bash -n已通过，未执行；只在已生成本批旧备份且当前仍为本批新SHA时，恢复旧real并停启该服务，不恢复数据库/ops。回滚另需授权，目前远端尚未生成本批二进制备份。

[本批副本收据索引](PRINCIPAL_DEPLOY_20261025/baseline-index.json)｜[原始收据与回滚模板](PRINCIPAL_DEPLOY_20261025/baseline-receipts.tar.gz)。本批副本授权已取得，无需重复；实际切换仍需完整前基线报备后的最终“执行”。

## 最新执行结果

user已明确“执行本批 real 部署”；05:09:37 UTC单件real替换启动PID2855416/新ad5ec661双SHA一致，前后财务风控不变，首轮自然NonFunding已真实输出空观察及不可消费边界；05:17:19旧备份复核、专属暂存清理完成。前文待授权为当时前检快照，当前见[执行收据](T_DEP_20261025_PRINCIPAL_CANDIDATES_EXECUTION_CODEX.md)。
