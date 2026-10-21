# T-DEP-20261021-PATHS 实施收据（codex）

- **状态**：deployed_verified；业务来源7561796，合入/发布版本cc8e36f。代码未再修改，复用既有13/13、450passed/6skipped及独立审阅，不重复全量。
- **授权**：用户明确允许当批生产SQLite backup、下载核查、远端临时清理，并明确“部署 跟重启”；对应此前报备9 Python+ops、本地Go、仅dashboard停启范围。消息精确时刻宿主未提供；以下为实际执行UTC时点。
- **源码证明**：执行worktree头f5904d4（含授权文档）git diff HEAD为空；与受测7561796的全部py/rs/go差分为空。准备包来源和两层SHA见[准备清单](T_DEP_20261021_PATHS_PREFLIGHT_CODEX.md)；完整执行与脚本见[证据JSON](T_DEP_20261021_PATHS_EXECUTION_EVIDENCE_CODEX.json)。

## 实际执行

1. 10:50:22 服务/10文件旧SHA、mode/owner零漂移；mode=ro源连接SQLite backup到当批专属/tmp，再gzip/scp下载，gzip与raw两层SHA吻合，本地副本mode=ro&immutable=1，integrity_check=ok。
2. 10:52:41 校验包严格10普通成员、逐载荷SHA和9 AST；旧10文件与manifest备份到/opt/xnlh/backup/paths-20261021-7561796，逐项核验；归档rollback.sh并bash -n；10同目录stage SHA/mode/owner通过，尚未停服。
3. 停服前刷新immediate副本，两层SHA核对；资金/风控/Gate/池/成交/未决键与前基线相同，权益时间新鲜。激活脚本再次硬断言三服务、旧target/backup、new stage及基线时效；即使备份存在也不跳过旧target校验。
4. 10:54:30 前后仅stop/start xnlh-dashboard，确认停后MainPID=0、inactive。按manifest先db/state/data_refresh，后paths/app，再ops逐文件sudo mv -T原子替换；每项替换后核SHA。单文件原子，不冒称整批事务。
5. 10:54:31 面板active，新PID2637525，NRestarts=0；10载荷SHA、mode/uid/gid、9 AST和无stage残留通过；未认证/api/engine_config返回401。real2581079与collector1755712及启动时点/NRestarts/运行exe保持不变，real运行/磁盘仍80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471。
6. 10:55:06 本地WSL quant-go/bin/xnlh-ctl由8f8b96f7原子替换为1c9b4e331a1d3e077ea669d2523d15451545822cdd5b34d8ebe362f5611e3c8c（10,891,524字节），原件备份保留scratch/path-release-prep-20261021/xnlh-ctl.before-8f8b96f751b2，未运行sync/check/account等业务操作。
7. 10:55:47 再次backup核对，已有部署后权益记录；自然heartbeat于10:55:01返回OK且监控池仍为5标的。近期引擎心跳间隔约30–33秒，tail80行内panic/ERROR计数0，面板启动后journal未见Traceback/ImportError/SyntaxError。
8. 10:57:01 重核10文件new SHA、旧备份及rollback模板、无stage残留；精确清理/tmp/xnlh-paths-20261021-cc8e36f并断言不存在。旧备份/回滚模板留存。临时本地执行脚本全文转存证据JSON后删除，本地四组副本、压缩包及原始JSON收据保留。

## 财务与状态核对

- 前后权益/capital均785.76031，完整最新持仓批次为__FLAT__，peak805.651642、kill_switch_stopped=0、reason空、consecutive_losses=0、day_start_equity785.76031、anchor day2026-10-21、exposure_pct0。
- Gate原文逐字一致：ON、asof2026-10-21 06:00:00、b_now0.2、needs_human=true。未开门。
- 在途/影子保护键0；5标的pool业务字典逐字段一致，trades总数20，无新增成交。positions/equity正常追加与业务状态漂移分开比较，不以全库hash相等作为要求。
- 部署后最新持仓与equity时间2026-10-21 10:55:47，晚于激活完成10:54:31；部署后的持久化节拍已确认。四份副本integrity_check均ok。

| 副本 | 最新equity UTC | equity/capital | raw SHA256 | gzip SHA256 |
|---|---|---|---|---|
| preflight | 2026-10-21 10:49:52 | 785.76031 | 004967e888c3a66c996621b1df9405c2e49ac6c8cca41af00313df548292c74e | 1ad2b5f9e03dae9abc8416b237ba5dc8c062b5ce5d1c3965f63ad2862c2642ab |
| immediate | 2026-10-21 10:53:07 | 785.76031 | ee0e01df9baaf7031f20f356158a1e01b589d0f75243253e862e25f5d2af4a77 | 27805c335fe8d5c34cd0ad0cf0d46d8ac61b19e4b7211b9a16b4ca48d3e9e854 |
| deployed | 2026-10-21 10:54:10 | 785.76031 | 1e9770b07fb1f0a336499c4d86d7f3cbaff5378f12f728fc1ed53ecf0ec3edb5 | c3b6ba70b598cdb53a2bd357fef51c3cd939605a731f68b3a9b9f424f51b9243 |
| settled | 2026-10-21 10:55:47 | 785.76031 | 4e73b47e9be411b5d0fd56d23990758c66a6e565e0c0c49293417158f83a8411 | 97a02b4f8203744dc25017b7da2d7d316cacd5fb877fd6ddc5f7ead3ad2badef |

## 实际发布范围与恢复

- 云端10文件：bin/xnlh-ops；quant/universe/config.py；quant/dashboard/app.py；quant/hl/feed_watch.py；quant/hl/signal_auditor.py；quant/config/paths.py；quant/trading/db.py；quant/trading/state.py；quant/trading/pool_bridge.py；quant/universe/data_refresh.py。
- 新ops：2105c0846a38bab52439c10189ca6a0792ad868d098ffccda81ae0dcab083f59；8,247,032字节。没有替换Rust real或共享crate。
- 包内源码及新二进制SHA逐项与准备清单一致。旧文件备份/manifest/rollback.sh已实际落地，未执行回滚。
- 回滚入口：bash /opt/xnlh/backup/paths-20261021-7561796/rollback.sh。须另获用户明确授权；只恢复10文件并停启dashboard，不恢复数据库，不动real/collector。
- 原件与当前目标不属于预期old/new时，模板拒绝操作，不以强制覆盖“修复”现场漂移。

## 验收边界

- HTTP401仅证明未认证拒绝；本批未获专用面板凭据读取许可，未验证认证业务API，未读.env凑认证。
- 未查询交易所实时仓位/挂单，不把账面空仓及未决键空升级为交易所层面证明；未手工试单、触发真实通知、修改Gate/策略/阈值/配置/cron。
- collector继续运行，已加载的paths不自动热重载；所用常量/函数未变化，新模块在下次自然启动加载。未为此额外重启。
- 自然cron OK不等于Telegram真实送达、将来所有异常或所有未来定时任务均已验收。原观察/证据缺口保持登记。
- 只有部署收据文档待后续批准合main，业务与本批部署已经完成；不自行合入收据文档、不据此宣布全系统无缺陷。
