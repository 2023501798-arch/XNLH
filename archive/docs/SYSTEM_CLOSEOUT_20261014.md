# 2026-10-14 工作尾项收尾（codex）

- 基点及补发布源码：`28f405b8528d5f470db1329098c606cdeb0f7510`；分支 `codex/T-CLOSE-20261014-system-tail`。
- 授权：用户明确“这些工作收尾”。本次完成本地证据核查、文档整理、已结束工作区注销和补发布准备；未取得新的 main 合入、生产补写/重启、路径改造批准。
- 原完整审核来自 `origin/codex/T-AUD-20261013-review-rework@1c71502e7f7c45e7d717e08c9581dabe88ccb783`，已补入 [SYSTEM_AUDIT_20261013.md](SYSTEM_AUDIT_20261013.md)。正文是业务基线 `0a292ba` 的历史证据，不能将当时的十五个问题读成今天全部未修。
- 当前已上线发布与独立验收见 [PRODUCTION_DEPLOYMENT_ACCEPTANCE_20261014.md](PRODUCTION_DEPLOYMENT_ACCEPTANCE_20261014.md)，对应 main 文档提交 `28f405b`；不重复合入旧状态分支。

## 结论与剩余状态

| 工作 | 本次结论 | 后续触发条件 |
|---|---|---|
| 完整审核报告、任务状态与部署来源 | 本地整理完成；保存历史原文，补当前状态索引 | 本收尾文档候选经用户批准合入 |
| 三个已结束 worktree | 已逐个确认干净、无引用进程；收据另存，已注销并物理删除 | 无；远程/本地追溯分支保留 |
| 三个现役 Python 差异 | 定向验证与源码打包完成；生产仍是旧 SHA | 单独批准 T-DEP-20261014-PY 后补发布；不重启 Rust |
| T-OBS-26 权益性能动因 | 现有证据核查完成，不做额外优化 | 仅出现可重复的耗时/请求异常时重新取证；未测指标不写成通过 |
| T-BT-02 历史精确门禁重放 | 当前材料无法恢复当时完整成员与刷新输入；明确历史证据阻塞 | 获得带原始时点、成员、数据截止及 Gate 决策的可靠快照后重开验证 |
| T-OPS-32 符号/物理路径整理 | 已列真实调用边界与最小计划；未改代码或拔链 | 用户先确认以下计划；实现后仍按核心 diff / 全量门禁 / 合入 / 部署分别批准 |
| Gate 自然恢复、首笔成交/SL、当前版本滑点 | 保留原运行观察项 | 遇真实事件核验；不为收尾试单或手动开门 |

## 三文件补发布候选 T-DEP-20261014-PY

本次只准备已有主干源码，不再修改业务代码。01:18:07 UTC 只读现场确认三项服务 active，real/dashboard PID 2349429/2349434，NRestarts 均 0；collector PID 1755712。运行 Rust SHA 与既有 `f69dc785…` 一致。01:00:02 UTC 真实 FeedSync 成功同步当前 CRWV/GME/HIMS/SAMSUNG/SOXL 的 360 根 K 线，Gate 仍 ON；01:17:52 心跳显示权益 $785.76、0 仓。未访问生产数据库。金融全字段仅引用上次 10-13 17:24:28 副本，不能说成此次重新测量。

| 文件 | 候选 SHA256 | 现场旧 SHA256 | 实际差异 |
|---|---|---|---|
| quant/hl/feed_watch.py | 5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6 | d9ebf645935eee9d39be9f90063f97d8e1d92ee28824bae488449e180b1a7dfd | 429 后等待 5/10 秒；普通重试保持 1/2 秒 |
| quant/trading/db.py | cc31ed92287aae21575f8fb1140716555927f3723db1ec813b1a32e28d937ede | c59450a7d5bfaf2c6fc0794b58054b57285e09e303a446c135f4f86ca9995776 | connect timeout=30；之后 PRAGMA 生效为 5000ms，不能声称实际等待 30 秒 |
| quant/trading/pool_bridge.py | c94569fbc83253368ccf18d9d0685d3d00548b8e24b1bb1e273d2a6e473da45c | c720511cf93606b69664e43f21db3e48545432df2839e11d6377ce3fe722518e | 显式相同 5000ms；旧默认也是 5000ms，属于口径一致性而非新性能提升 |

真实依赖：`run_daily.py` 调用 `data_refresh` / `trading.db.get_connection` / `pool_bridge.sync_pool`；`data_refresh.py` 调用 FeedWatcher。旧生产 `trading/__init__.py` 归档兼容 hook 不在补发布范围，不恢复归档交易模块。

验证：四个定向测试模块共 20 passed（2.85s），数据目录固定为 worktree 私有验证目录。全三份载荷逐字节等于固定 commit 的 git show，AST 通过。隔离模拟 429→429→200，等待为 5/10 秒；连续三次 429 抛 HTTPError，不出现第四次请求。私有 SQLite 实测两个新入口及旧 bridge 默认的 busy_timeout 都是 5000ms。没有真实交易所请求、原库写入或生产部署。

本地准备物位于 `scratch/closeout-20261014/`：deployment-manifest.json、patch-verification.json、live-readonly.json、release.tar.gz、rollback.sh 和 deployment-plan.md。压缩 SHA `ecb6cbd63a376c158318a60fe3f2fc02c3a273ea000d831550434496abb94424`，解压 tar SHA `9efb9757566b0f15edb662d38b65350c35c0924e165f4fdee1bf83fd4b68db86`。

批准后的动作限定为：gzip/scp 暂存并核对两层及三份文件 SHA；确认无 run_daily 正在执行，当前源文件仍等于旧 SHA；保留三份旧源码与清单到 `/opt/xnlh/backup/T-CLOSE-20261014-python/`；同目录暂存后逐文件原子替换；仅重启 `xnlh-dashboard`；复核服务/源码/日志，清理本任务 `/tmp/xnlh-closeout-20261014/` 暂存。跨三文件不宣称原子事务。失败停止留证，不自动回滚。

不变更二进制、Rust/collector 进程、数据库、unit、cron、凭据、风控参数、Gate 或交易；不人工拉新、换池、试单。上次完整发布授权不自动涵盖这次补发布。回滚脚本只在本地，须另获授权后经 SSH stdin 执行，恢复三份旧源码并重启 dashboard，不覆盖数据库。

## T-OBS-26：完成动因核查，不追加优化

`quant-rs/crates/hl-client/src/client.rs:get_equity()` 先读取 5 秒缓存；未命中时调用 user_state、user_token_balances 两个账户查询。该方法没有 SQLite 全表读取，也没有 11-DEX 遍历，持仓聚合是另一条路径。因此原“扫库收敛”动因不成立。现有日志能证明限定空仓窗口的 heartbeat/整点同步，不能推导单次权益查询延迟、缓存命中率、实际 API 次数或持仓时的性能。

本工单结束现有证据核查及是否追加优化的决策：保持已在役缓存，不改资金路径，不临时向交易所压测，不为了凑指标增加遥测系统。单调用计时、缓存命中率、持仓性能仍未实测；若真实异常出现，再针对异常留证。这里不把性能指标标成已达标。

## T-BT-02：限定历史证据阻塞

已读取上次批准下载的四库副本 schema（mode=ro&immutable=1）；行情库含 ohlcv_1h/feed_sync_meta，历史库含 ohlcv_1h/symbol_universe，账本含 signals/signal_context/event_log/shadow_state，选股库含 symbols/rolling_eval/state_log 等。存在当前状态及事件表不等于完整历史成员、每次刷新可见数据和 Gate 输入快照；本轮没有找到可证明覆盖整个旧回放期的完整快照链，不由“没有专门表名”推断所有历史资料都不存在。

原评估快照截止 10-08、P11 尾部不完整，这是原输入限制；较新下载副本并不能还原旧时点当时可见的成员/行情，不能直接拼接后声称真实历史精确复现。09-29 原始 BLOCKED 证据继续保留；no-trigger 不等于 OFF。已有因果截断、冷启动和门禁/退出分离软件修复已完成，这个证据阻塞不表示回测 CLI 无法运行。

重新启动本工单的最小材料：当时成员与元数据版本、逐次刷新 UTC 与数据截止、原始 Gate 状态/恢复周期，以及对应价格/信号输入。材料到位后按同一口径回放；材料不到位时，结果只能称因果历史重建，不能称实盘逐次精确复现。不改历史收益锚点，不补造日期特例或历史数据。

## T-OPS-32：供确认的最小计划

### 目标与实际边界

保留内部 canonical（SAMSUNG）、数据库名称（XYZ-SMSN）、交易所 wire coin（xyz:SMSN）三种有明确边界的表示；原 Q4 每端单一表示约束需要按内部实体定义，不能把所有外部协议字符串粗暴改成同一种。Python 以 `quant/hl/symbols.py` SymbolResolver 为现有入口；Rust 以 `hl-client/src/client.rs` resolve_hl_api_coin/from_hl_api_coin 为现有入口，`xnlh-ops/src/refresh.rs` 已代理 resolve_hl_api_coin；Go 以 `pkg/hyperliquid/symbols.go` NormalizeSymbol/ToAPICoin 为现有入口。不另建服务，不复制一套元数据。

路径事实：本地 `data/hyperliquid_1h.db -> alpha_os.db` 为同一实体；生产 `alpha_os.db` 与 `hyperliquid_1h.db` 是分别职责的两个实体。本地别名不等于冗余副本，禁止据此合并生产库。Rust registry 的真实文件是 `crates/universe-engine/src/registry.rs`，不是 bins/xnlh-ops/src/registry.rs。

### 实施顺序（尚未批准、未执行）

1. 在现有三端测试中对齐同一组 canonical/DB/wire 用例：BTC/ETH/SOL、普通 XYZ 股票、SMSN/SAMSUNG、SKHX/SKHYNIX、已有合法非 xyz DEX namespace、USDT 后缀、大小写/空白、未知资产。未知精度和 DEX 身份不凭名字猜测新的交易行为。先复现差异，再通过现有适配入口最小修正；不新增统一大框架，不改数量/价格精度、杠杆、策略信号或下单参数。
2. 复算 `run_daily`、面板、数据刷新及所有手动 CLI/测试/研究读取端的 import 与路径闭包。静态潜在闭包列表附后；函数内/条件 import 已计入，runtime archive hook、动态 import 和手动调用仍须逐项核对。只因没有直接 import 不能判定废弃。
3. 将历史库角色与物理路径显式区分：优先既有 CLI 源库参数；如确需配置，计划引入明确历史库路径配置且默认保留生产独立 hyperliquid_1h.db，测试缺库明确失败，禁止静默回退到 alpha。先在本地私有副本验证同一配置的原/新读取实体与回测输入签名一致。
4. 仅当每个调用方（包含手动 CLI 和未改动的研究读取方）均能明确指定实际库且不再依赖软链，才提交本地拔链候选。任一依赖尚未覆盖就保留别名并登记原因；不为了拔链而扩大研究模块或搬库范围。生产两实体保持。规则/README 如需新路径说明，另展示 diff 审批。
5. 实现后定向验证三端符号 round-trip、持仓/订单匹配、别名行情读取、各 CLI 源路径、缺库 fail-closed、私有副本不被只读入口创建/改写；含代码主干候选须全量 13/13，核心订单/仓位适配 diff 再单独批准。生产发布独立审批。

### 主要调用边界清单

- Python 入口：quant/universe/run_daily.py → data_refresh/config/registry/rolling_engine/context_features；quant/trading/pool_bridge.py；quant/dashboard/app.py 行情候选及库读取。
- Rust：quant-core/types.rs 的 Symbol；hl-client/client.rs 的 wire 转换/别名；xnlh-ops/refresh.rs 与 breadth.rs；universe-engine/registry.rs、portfolio-engine 历史读取；hl-sync 的 CLI 库参数。
- Go：hyperliquid/client.go 与 symbols.go；ops/compare.go、reconcile.go、probe.go；serve/api.go；ops/db_diag.go。
- 手动与测试：quant/scripts/backtest_hl_baseline.py、export_to_parquet.py、verify_integration.py、code_check.py、healthcheck.py；backtest/pipeline/base.py、config/session_detect.py；对应路径/回测回归；quant/research/factor_lab.py、regime_profiler.py 只登记依赖、不改研究。
- 不把 `export_to_parquet.py` 判为死代码；它是保留的手动工具。不移动业务目录，不撤服务。

## 原 13 条准则的当前证据索引

以下只更新证据版本，不更换原标准。完整目标定义及原时点证据在历史审核报告中。

| 项 | 最新支持 | 仍缺 |
|---|---|---|
| Q1 | 主干联合树 13/13，F05/F06 测试输入/网络隔离已合 | 连续 20 次以及当前快速 ≤25s 的完整记录 |
| Q2 | T-AUD-03 workspace/test/clippy/fmt；联合树验证与部署源一致 | 不把本次文档检查称为新一次 Rust 全量复跑 |
| Q3 | 五项边界及本次生命周期/持仓循环回归已合并部署 | 对五项逐项实施源码突变的实证 |
| Q4 | F04 区分本地别名/生产四实体；三端已有适配 | T-OPS-32 全路径契约，尚未拔链；源冗余范围需按实体判断 |
| E1 | 部署后已验 heartbeat 窗口最大 34s；01:18 服务 NRestarts=0 | 不代表今天全日连续性；取证窗口外不能预记正常 |
| E2 | 部署后限定日志窗口及 01:00 整点同步；旧限速源码仍在役 | 429 自然事件及每日全日志；三 Python 补发布尚未执行 |
| E3 | 历史消息演练与定向通知测试 | 当前版本实际关键事件端到端收件及去重证据 |
| E4 | 原件备份 SHA 已核对；历史演练；本地回滚命令已纠正 | 本次未执行回滚；跨文件替换不是原子事务 |
| E5 | T-OPS-46 实际 10-13 换池/五目标一致/整点加载，部署后再加载一致 | 下轮到期行为与有旧持仓时真实切换只能等事件；preflight 不是专项证明 |
| L1 | 联合树固定信号 fixture 0 discrepancies，真实入口完整净值回归 | 任意因子及全历史逐笔，不由固定 fixture 覆盖 |
| L2 | 15 字段仓内签名及部署启动 bd92ed9d… 一致 | 不将回测实验 fingerprint 代替生产签名，不冒报 52/52 当次独立复跑 |
| L3 | 传输两层 SHA/实际运行来源，历史 Go 重建证据 | Rust 独立干净环境重建与同输入行为对照 |
| L4 | 部署后副本当前版本新成交为 0；旧 20 笔保留 | 当前同版本 ≥30 笔、滑点与信号回溯快照；不得拼旧样本 |

## 清理与验证留底

三个 worktree 名称为 codex-T-AUD-20261013、omp-T-AUD-08-experiment-page、omp-T-DEP-20261014-deploy。清理前 status 为空，HEAD 为各自 origin 分支祖先，无进程 cwd/命令引用；用 git worktree remove（未 force）。16 份历史审核输入/收据与 2 份 OMP 部署收据先压缩并逐文件解包 SHA 核对；页撤除 worktree 无独有收据。生成缓存/target 未保留。所有本地和远程追溯分支保留，未删除提交。

证据目录 scratch/closeout-20261014/ 保存 worktree-inventory.json、worktree-cleanup.json、三份 receipts.tar.gz、context-evidence.json 与补发布材料。临时探针脚本随本轮检查完成删除；临时 worktree 在文档候选提交推送后注销。只新增 archive Markdown，未扩大活跃文档数量。

本次提交只改文档：检查相对链接、代码围栏、git diff --check 与仅文档差分；不运行耗时全量门禁。补发布已有源码另有上述定向验证，不冒称发布后已验证。未合 main，未生产写入、重启或新取库副本。

## 静态潜在 import 闭包（供改造前复核）

### quant.universe.run_daily

- `quant/backtest/engine.py`
- `quant/backtest/presets.py`
- `quant/config/paths.py`
- `quant/config/session_detect.py`
- `quant/config/settings.py`
- `quant/hl/client.py`
- `quant/hl/feed_watch.py`
- `quant/hl/symbols.py`
- `quant/trading/__init__.py`
- `quant/trading/alert.py`
- `quant/trading/db.py`
- `quant/trading/pool_bridge.py`
- `quant/trading/signal_builder.py`
- `quant/trading/state.py`
- `quant/trading/strategy_config.py`
- `quant/universe/asset_score_v2.py`
- `quant/universe/config.py`
- `quant/universe/context_features.py`
- `quant/universe/data_refresh.py`
- `quant/universe/db.py`
- `quant/universe/models.py`
- `quant/universe/momentum_selector.py`
- `quant/universe/quality_scorer.py`
- `quant/universe/registry.py`
- `quant/universe/report.py`
- `quant/universe/rolling_engine.py`
- `quant/universe/run_daily.py`

### quant.dashboard.app

- `quant/backtest/presets.py`
- `quant/config/paths.py`
- `quant/config/session_detect.py`
- `quant/config/settings.py`
- `quant/dashboard/app.py`
- `quant/data/market_calendar.py`
- `quant/hl/symbols.py`
- `quant/trading/__init__.py`
- `quant/trading/alert.py`
- `quant/trading/db.py`
- `quant/trading/factor_base.py`
- `quant/trading/factors/__init__.py`
- `quant/trading/factors/breakout.py`
- `quant/trading/factors/template_factor.py`
- `quant/trading/health.py`
- `quant/trading/models.py`
- `quant/trading/signal_builder.py`
- `quant/trading/state.py`
- `quant/trading/strategy_config.py`

### quant.hl.feed_watch

- `quant/config/paths.py`
- `quant/hl/client.py`
- `quant/hl/feed_watch.py`
- `quant/hl/symbols.py`

此清单包含条件导入，不证明每个模块在生产本次调用；静态分析未执行模块。

收尾登记：2026-10-14 04:50:46 UTC。
