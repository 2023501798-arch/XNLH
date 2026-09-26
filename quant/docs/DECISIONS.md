---
doc_id: DEC-001
title: XNLH 架构决策集中记录台账 (ADR)
type: decision
status: active
owner: quant-team
created_utc: 2026-08-16T00:00:00Z
updated_utc: 2026-09-25T13:55:00Z
supersedes: null
related:
  - CLAUDE.md
  - quant/docs/STATUS.md
---

# DECISIONS.md — 设计决策记录

> 记录"为什么"，而不是"是什么"
> 最后更新: 2026-09-25 (资金链路防护三道锁 T-FIX-05..07 + 工具链去腐化与 Clippy/fmt 硬门禁恢复 T-FIX-08)

## 2026-09-25 (资金链路防护与工具链去腐化)

### [DEC-20260925-01] 实盘资金链路防护三道锁：持仓视图降级守卫 + 稳定业务键/超时保留锁 + 外部平仓原子幂等 (T-FIX-05..07)
- **决策时间**: 2026-09-25（当日 06:16 UTC 编译部署上线）
- **背景**:
  1. **T-FIX-05 (降级误平仓与止损自撤)**: 多 DEX 聚合查询时，若部分 DEX 请求失败，`hl-client` 会将 `positions_degraded=true` 并返回其余 DEX 的部分持仓；而主风控轨 `evaluate_exits_and_risk()` 之前的对账逻辑未检查该标志，会将缺失 DEX 的在途仓位当成“链上消失”，进而触发外部平仓结算，并调用 `cancel_exchange_sl` 撤销有效止损，使真实持仓沦为无保护裸奔。
  2. **T-FIX-06 (下单超时重复发单)**: 旧版开仓下单基于秒级时间戳生成 `trade_id`/`cloid`，并在 HTTP 网络报错时立即释放 `pending_fill` 锁。如果网络波动导致超时（请求已到撮合机但响应丢失），下一秒信号周期会因为全新的时间戳派生出全新的 `cloid`，导致 Hyperliquid 原生 cloid 去重失效，产生双倍开仓风险。
  3. **T-FIX-07 (外部平仓重复记账与状态非原子性)**: `trades` 表缺乏唯一索引约束，外部平仓使用动态秒级时间戳 `EXT_{sym}_{now}`，写交易、写事件、更断路器和清键分步执行。若进程在写表后崩溃，重启后会再次落库相同平仓记录并重复扣计熔断器。
- **决策**:
  1. **降级守卫 (Fail-Closed)**: `evaluate_exits_and_risk` 与 `reconcile_external_closes` 强制校验 `self.broker.positions_degraded()`，当降级发生时明确跳过外部对账，禁止删除持仓键，禁止向交易所发出撤销止损指令；同时将已查到的标的合并到 `cached_positions`（不丢弃未见标的），并阻止写入 `__FLAT__` 虚假空仓快照。
  2. **稳定业务键与超时保留锁**: 入场 `trade_id` 改为基于当前 K 线闭合时间戳派生 `TRD_{sym}_{bar_time}`，保证同一根 K 线周期内重试具有恒定相同的 `cloid`（触发交易所原生 duplicate cloid 拦截）；在 `evaluate_entries` 中加入 `has_pending_fill` 门禁拦截；下单发生非确定性超时错误时，保留 pending 锁禁止重复发单；并在带时间戳写入的基础上引入 >120s 自动过期自愈机制，防止死锁。
  3. **确定性 ID 与事务原子化**: 为 `trades(trade_id)` 建立唯一索引 `idx_trades_trade_id`；外部平仓 `trade_id` 改为基于开仓时间确定性派生 `EXT_{sym}_{entry_time}`；实现 `insert_or_ignore`；将交易记录落库、事件记录、断路器更新（仅新插入生效）与状态键清理全部包裹在单个 SQLite 事务中原子提交。
- **影响**: `quant-rs/bins/xnlh-real/src/{engine.rs, db.rs}`, `quant-rs/crates/quant-core/src/ledger.rs`, `quant/scripts/init_trading_db.py`。
- **验证**: 全工作区单测、Mock 降级对账用例 `test_tfix05_degraded_positions_skips_external_reconciliation`、幂等用例 `test_tfix07_external_close_idempotency_and_tx`、`compare_rust_py.py` 0 discrepancies、`code_check.py --skip-blind` 13/13 全通过。

### [DEC-20260925-02] 工具链去腐化与硬门禁常态化：Clippy/fmt 阻断项清零 + 部署脚本战役口号与假参数清理 (T-FIX-08)
- **决策时间**: 2026-09-25
- **背景**:
  1. Rust 编译器 lint 出现破窗：`cargo fmt --check` 存在排版差异，`cargo clippy --workspace -- -D warnings` 存在 3 处风格告警（`int_plus_one`、`needless_borrow`、`from_str` 命名冲突）；
  2. 运维工具输出腐化：`deploy_rust_binary.py` 无论何时发布均硬编码打印 `🎉 T-73 生产服务割接圆满成功！纯 Rust 二进制正式接管实盘。`，属于过时战役口号；
  3. 假参数破窗：模型曾在回复中幻觉脑补出 `python scripts/deploy.py --post-verify`，反手拿去执行被 CLI 拒绝。
- **决策**:
  1. 修复所有 Clippy 告警并将全工作区格式化收敛为 `cargo fmt` 0 diff，恢复 `cargo clippy --workspace -- -D warnings` 零容忍硬门禁；
  2. 彻底清除 `deploy_rust_binary.py` 中的自嗨式战役横幅，统一为客观事实输出 `[OK] Rust 二进制热部署与服务重启完成。`；
  3. 明确杜绝幽灵参数，云端验收统一以既有外测工具 `./quant-go/bin/xnlh-ctl status` 与进程监控为准。
- **影响**: `quant-rs/` 全工作区, `quant/scripts/deploy_rust_binary.py`。

### [DEC-20260925-03] 生产发布秒级留底回滚体系加固与 429 错误保真 (T-FIX-09..11)
- **决策时间**: 2026-09-25
- **背景**:
  1. **部署回滚致命逻辑与留底缺失**: `deploy_rust_binary.py` 原 `--rollback` 硬编码将服务切回已被归档废弃的旧 Python 引擎；部署新版时直接 `mv` 覆盖现役文件，云端缺少历史二进制留底归档，一旦新版故障无法秒级回退；
  2. **HTTP 429 错误上下文吞没**: `hl-client::post_with_retry` 遇到 429 时，在 3 次退避重试耗尽后未将 429 状态码赋给 `last_err`，退化为空泛的 `Unknown HTTP error`，造成错误排查困难；
  3. **选股运维命令潜在误冲洗生产池**: `xnlh-ops rotate` 默认支持直接写生产池，但生产池权威早已交由 Python `run_daily.py` 驱动（DEC-20260919-03）。
- **决策**:
  1. **生产二进制历史留底与一键秒级回退**: 部署前自动以 SHA256 留底备份 `/opt/xnlh/bin/xnlh-real.bak-<sha>` 及 `xnlh-ops.bak-<sha>`（自动保留最近 5 代）；废除 Python 回滚路径，重构为 `--rollback [sha]` 纯 Rust 二进制秒级原子回退；
  2. **429 错误保真与退避窗口优化**: `post_with_retry` 遇到 429 时捕获真实状态码并提取响应样本赋给 `last_err`，退避阶梯优化为 200ms / 600ms / 1500ms，重试耗尽时向外层抛出精准的 429 上下文错误；
  3. **生产写保护硬护栏**: `xnlh-ops rotate` 改写 `pool_symbols` 增加 `--allow-deprecated-algo` 强制参数，默认仅做对照评估，严禁静默改写生产池；
  4. **估值透明度标记**: 外部平仓 `reconcile_external_closes` 无真实 fill 时，`reason` 显式标准化为 `(estimated: trigger_px)` 或 `(estimated: entry_px_fallback)`。
- **影响**: `quant/scripts/deploy_rust_binary.py`, `quant-rs/crates/hl-client/src/client.rs`, `quant-rs/bins/xnlh-ops/src/main.rs`, `quant-rs/bins/xnlh-real/src/engine.rs`。
- **验证**: `cargo test --workspace` 101 项全通过；`deploy_rust_binary.py --dry-run` 与 `--rollback --dry-run` 实测通过；`code_check.py --skip-blind` 13/13 PASS。

### [DEC-20260925-04] Go 构建剥离 VCS 元数据实现跨环境确定性构建
- **决策时间**: 2026-09-25
- **背景**:
  `quant-go` 构建单静态二进制时，Go 1.22 默认注入 `vcs.revision`、`vcs.time`、`vcs.modified` 等印记，导致同代码在不同 commit 或工作树脏状态下构建产物产生 142 字节差异，破坏二进制复现与确定性门禁。
- **决策**:
  在 `quant/scripts/code_check.py` 第 12 道门禁与 `quant-go/README.md` 中将编译命令统一固化为 `GOTOOLCHAIN=local go build -buildvcs=false -trimpath -ldflags="-s -w" -o bin/xnlh-ctl ./cmd/xnlh-ctl`，实现构建产物与 Git VCS 元数据彻底解耦。
- **影响**: `quant/scripts/code_check.py`, `quant-go/README.md`。
- **验证**: WSL 下两次独立构建 md5 均为 `b6eed11ff3b0ef09e4030c346fad6645`，`go version -m` 确认 `vcs.*` 字段完全清除，13 道门禁 13/13 PASS。

### [DEC-20260925-05] Rust 选股同源性与前视漏洞加固：T-74 小样本豁免补全 + run_evaluate K线截止过滤 + 生产写池 --write 重构 (T-OPS-06)
- **决策时间**: 2026-09-25
- **背景**:
  1. **T-74 小样本误杀风险**: `quant-rs/crates/universe-engine/src/asset_score_v2.rs` 虽然配置了 `min_trades_30d: 8`，但在 `check_recent_health` 函数实现中未查询 `trades` 列，未实现小样本豁免。当交易清淡标的（如 KORU 近 30 天仅 6-7 笔交易）出现单笔亏损导致 `exp < 0` 或 `pf < 1.0` 时，Rust 会误判 FAIL 淘汰，而 Python 侧按宪法级 T-74 规则豁免通过，造成 Top 5 分歧。
  2. **评估前视漏洞**: `quant-rs/bins/xnlh-ops/src/main.rs:run_evaluate` 查询 K 线时缺乏 `ts <= ?`（`eval_date 23:59:59`）截断，导致在指定历史日期回溯评估时读取了未来的 K 线数据，造成前视泄露与跨阶段（features vs evaluate）时间轴脱节。
  3. **写池旗标语义混乱**: `Commands::Rotate` 原要求携带废弃的 `--allow-deprecated-algo` 才能写生产池，与最新同源决议（DEC-20260925-02）自相矛盾，生产运维命令应与 `breadth --write` 规范对齐。
- **决策**:
  1. **补全 T-74 小样本豁免**: 在 `asset_score_v2.rs` 的 `check_recent_health` 中查询 `trades` 并在 `trades_30d < min_trades_30d` 时豁免 exp/pf 淘汰判据，输出 `[LOW_SAMPLE trades_30d=X<8: exp/pf 判据豁免]` 备注，并增加独立单元测试；
  2. **封死回测与评估前视**: 在 `run_evaluate` 的 SQL 查询中注入 `AND ts <= ?`（`eval_date 23:59:59`），杜绝未来数据渗透；
  3. **规范生产写池命令**: `Commands::Rotate` 引入标准 `--write` 旗标，保留 `--allow-deprecated-algo` 作为兼容别名，无写入旗标时明确作为只读演练退出。
- **验证**: `cargo test -p universe-engine` 16 项全通过（包含 T-74 豁免单测）；`xnlh-ops rotate --force` 实测选出 Top 5 与 Python 100% 逐字吻合；`code_check.py --skip-blind` 13/13 PASS。

### [DEC-20260925-06] Go 极速监控面板全端点契约补齐与前端双副本 SHA256 门禁守护 (T-OPS-08)
- **决策时间**: 2026-09-25
- **背景**:
  1. **API 端点断链**: Go 内嵌监控面板（`quant-go/pkg/serve`）此前遗漏 `/api/price_history`, `/api/market_radar`, `/api/data_center`, `/api/factors` 4 个关键端点，导致前端 Sparkline 折线图空白、市场成交量激增雷达缺失、底层 SQLite 库状态无法监控；
  2. **前端消费契约不兼容与轮询抹空**: 原 `HandlePositionMonitor` 仅返回简易列表，而前端主干绑定 `DATA.positions = d.details` 字典，导致持仓面板变为空白；且 `HandleFastPoll` 2s 高频轮询返回空数组，周期性抹空前端已渲染的因子与雷达数据；
  3. **双副本隐蔽漂移**: Python 与 Go 双端前端静态资源出现微小漂移（缺少 `exchange_sl` 与 `unknown_backfill` 徽章），缺乏自动化门禁防腐。
- **决策**:
  1. **全量补齐端点契约**: 在 `api.go` 与 `server.go` 中实现 4 个缺失端点，以纯只读模式（`file:%s?mode=ro`）查询 `alpha_os.db`、`universe.db` 与 `trading_log.db`，严格杜绝阻塞实盘引擎写锁；
  2. **重构持仓监控与聚合轮询**: `HandlePositionMonitor` 补充输出 `details` 字典与 `prices` 映射，向下兼容 `positions` 数组；`HandleFastPoll` 聚合真实 `position_monitor`、`signals`、`factors`、`market_radar` 全量数据；
  3. **前端资源双端 SHA256 门禁守护**: 同步对齐前端静态代码，并在 `quant/scripts/code_check.py` 的 `check_go` 中引入静态资源 SHA256 同源校验，只要任一端修改未同步直接阻断门禁；
  4. **全端点集成测试闭环**: `server_test.go` 扩充至 19 个端点覆盖，并针对业务字段与数据格式增加深度断言。
- **影响**: `quant-go/pkg/serve/`, `quant/scripts/code_check.py`。
- **验证**: `quant-go` 7/7 package 单元测试全绿；重新编译 `xnlh-ctl`（15MB 单静态二进制）；`code_check.py --skip-blind` 13/13 PASS。


## 2026-09-20 (T-72 审计闭环：恢复做空对齐回测 + POLL_INTERVAL 死配置 + WS/REST 竞态 + 授权卫生)

### [DEC-20260920-01] 生产引擎恢复双向交易 —— 撤回「只做多」的静默收窄
- **决策时间**: 2026-09-20
- **背景**:
  - 审计发现 `xnlh-real` 的 `evaluate_entries` 判定为 `if factor_out.signal != 1`，
    `signal == -1`（向空突破）落进 FLAT 分支直接 `continue` → **生产实际只开多仓**；
  - 但 `BreakoutFactor` 会产出 `-1`（`signal-builder`: `momentum_breakout_short`），
    `quant-core` 亦有 `Direction::Short`；**回测口径双向都交易**
    （Python `trading/engine.py` 走 portfolio→risk→order_manager 通用链路，`rolling-cli` 同样处理空头）；
  - 实盘证据：2026-09-14 三笔做空（ARM/MRVL/SNDK）实际成交，合计 **-18.674 USDC**；
  - **本地 `quant/data/trading_log.db` 实证**（255 笔）：空单 **10 笔全部落在
    2026-08-24 ~ 08-28**，最后一笔空单 `2026-08-28T18:00`，而多单一路持续到 `2026-09-13`
    （09-12 单日即 106 笔多单）→ **08-28 之后空单归零**。
    即分叉起点是 **08-28 而非原先推测的 09-15**（Mode A 退役）—— 推测被实测修正。
    （注：该库为开发机实例，09-14 那三笔云端做空不在其中；量级结论仍成立。）
  - **云端生产库实证（2026-09-20 部署后核查，权威）**：`/opt/xnlh/data/trading_log.db`
    中 **SHORT 信号仅 4 条，全部落在 2026-09-14**（SAMSUNG 04:00 / ARM 15:00 /
    MRVL 15:00 / SNDK 16:00）；而 **LONG 信号自 09-14T17:00 起持续到 09-18，共 15 条**
    → **09-14T16:00 之后空头信号彻底消失，多头照常**。
    对应成交：ARM -2.568 + MRVL -8.585 + SNDK -7.521 = **-18.674 USDC**（与本文档
    09-14 记载完全吻合；SAMSUNG +3.619 另计）。
    结论：**生产侧的分叉起点是 09-14T16:00**（开发机实例为 08-28，两者历史不同，
    以云端为准）。分叉方式正是 `-1` 被记成 FLAT 后丢弃。
  - **量化影响（关键）**：用 `dual_mode_1h` 因子对 `data/alpha_os.db` 全库 108 个标的
    跑历史信号统计 → **LONG 969 次 / SHORT 977 次，空头占比 50.2%**。
    即生产此前**一直在静默丢弃约一半的信号**。恢复做空不是边际改动，
    而是**交易频次近乎翻倍**（手续费、敞口事件、风险敞口同步放大）。
    → 灰度不是可选项；若空头表现不佳，`ALLOW_SHORT=0` 可即时退回。
  - 即**回测含空头而生产不含**，两者口径自 09-15 Mode A 退役起即不一致，
    且该收窄**未记录于任何 Decision** —— 属"静默改变策略"，而非崩溃型故障。
- **决策**: **恢复做空，对齐回测口径（双向都要）**。
  - `engine.rs` 放行 `signal == -1`，按方向设置 `is_buy` 与限价滑点（多 `×1.01` / 空 `×0.99`）；
  - 极值锚点 `k_peak` 随方向：多头 `.max()`、空头 `.min()` ——
    否则空头的"谷值"退化为当前价，跟踪止损贴在现价上方，稍有反弹即被打掉
    （等价于给空头装了发丝级止损）；
  - 契约 `RUST_ENGINE_CONTRACT.md` 新增「三·六、交易方向范围」显式声明，防止再次静默收窄。
  - 增设**降级开关 `ALLOW_SHORT`**（默认 `1` 允许做空）：设 `0` 可**免编译**退回只做多，
    仅拦**新开**空仓、已持有的空仓照常出场 —— 空头异常时的快速回滚手段，
    比回滚二进制快得多；引擎启动时打印方向范围，被拦信号在 `signals.reason` 留痕。
- **影响**: `quant-rs/bins/xnlh-real/src/engine.rs`, `config.rs`,
  `quant/docs/RUST_ENGINE_CONTRACT.md`。
- **风险**: 恢复做空会真实改变策略行为，**需灰度观察**；空头在急跌行情中曾出现反弹止损（09-14 案例）。

### [DEC-20260920-02] POLL_INTERVAL_SECS 由死配置改为真正生效（默认值 45 → 1）
- **决策时间**: 2026-09-20
- **背景**: `config.rs` 读取 `POLL_INTERVAL_SECS`（默认 45）并传入 `run_loop`，
  但形参名为 `_poll_interval_secs`（未使用），主循环硬编码 `Duration::from_secs(1)`
  —— 改环境变量**毫无效果**。
- **决策**: 真正接入循环，但**默认值由 45 改为 1** 以保持现有真实行为。
  该间隔是 1s REST 轨周期，而此轨是 WS 失活时出场的**兜底**轨 ——
  若沿用 45 作默认值，"修复死配置"的瞬间会把出场延迟放大 45 倍。
  对 >5s 的取值在启动时告警。
- **影响**: `quant-rs/bins/xnlh-real/src/main.rs`, `config.rs`。

### [DEC-20260920-03] 修复 WS/REST 竞态导致的交易所孤儿 SL 挂单
- **决策时间**: 2026-09-20
- **背景**: WS 毫秒轨平仓后把标的记入 `closed_this_cycle`；但 1s 轨
  `evaluate_exits_and_risk` **入口第一行就 `clear()`**，随后 `ensure_exchange_sls`
  的"本轮刚平掉"守卫恒为空集 → 若 `get_positions()` 读到 `clearinghouseState`
  的陈旧缓存（数秒级），会给**已平掉的仓位补挂交易所 SL** ——
  这是**真实发往交易所**的孤儿触发单，需 `reconcile_external_closes` 满 2 轮
  （约 2~3 轮内）才撤销。逻辑最终自洽，但窗口内的挂单是真实风险。
- **决策**: 改用 `std::mem::take` 在入口**取出并清空**，把快照作为参数传给 `ensure_exchange_sls`。
  **不采用**"循环末尾 clear" —— 一旦中途 `?` 提前返回，符号会永久留在集合里，
  导致该标的从此不再补挂 SL，比原缺陷更危险。
- **影响**: `quant-rs/bins/xnlh-real/src/engine.rs`。

### [DEC-20260920-04] .claude/settings.json 清理 OKX 早期遗留授权
- **决策时间**: 2026-09-20
- **背景**: 254 条 `permissions.allow` 中存在大量早期 OKX 项目遗留
  （直跑 `run_v12_live.py` / `dashboard_server.py` / `okx_trader.py` 及 PowerShell 直跑授权），
  与 `AGENTS.md`「所有命令必须在 WSL 执行」的铁律**直接冲突** ——
  Agent 按 settings 放行会破铁律。
- **决策**: 仅删除**含 okx 的 42 条**（unambiguous 遗留），254 → 212，备份 `settings.json.bak`。
  **未做**更宽的"引用不存在文件即删"清扫 —— 那会命中 123 条，其中约 **27 条误伤**
  （例如 `dashboard_server.py` 实际存在于 `archive/legacy_dca/` 属真实存档；
  `get-pip.py` 是运行时下载物）。剩余 v12 相关条目**留待人工复核**。
- **影响**: `.claude/settings.json`。

### [DEC-20260920-05] 实盘止损口径对齐回测（固定 3% → `min(3%, 结构止损)`）并当日上实盘
- **决策时间**: 2026-09-20（当日 14:34 UTC 部署生效）
- **背景**:
  - 三方口径核对发现 **Rust 实盘是唯一吃固定 3% 止损的一方**：回测吃信号结构止损
    （约 0.3%，`signal-builder` 长 `open×0.997` / 空 `open×1.003`）；Python 实盘取
    `min(3%, abs(1 - sl/price))`（`engine.py:1263`）。属**移植遗漏**，不是设计选择 ——
    实盘每笔止损的名义风险比回测口径宽近一个量级。
  - 实证：`backtest-cli --fixed-sl 0.03 → 0.10` 结果一字不差 → 回测根本不读 fixed_sl。
- **决策**:
  1. `sl_trigger_price` 增加 `sl_pct` 参数；新增 `effective_sl_pct = min(FIXED_SL, 结构止损)`，
     与 Python 同语义；挂 SL 的方向按持仓方向取（**修复空头 SL 挂反**），并将 `sl_pct_{sym}` 落库供换防复用。
  2. 补"开盘跳空已穿过结构止损 → 放弃入场"守卫（对齐 `engine.py:1252-1260`）——
     止损收紧后该守卫从"可有可无"变为"必须"。
  3. **追加引擎内兜底结构止损（R1）**：仅在交易所 SL 缺失/挂失败窗口生效，按同一结构档执行 ——
     针对的正是 2026-09-18 SNDK 无交易所 SL 需人工平仓的事故形态。
- **影响**: `quant-rs/bins/xnlh-real/src/{engine.rs, db.rs}`；参数门禁 `param_audit` 50/50 已覆盖。
- **风险**: 止损收紧**改变实际亏损分布**（单笔亏损变小、触发频率上升、费用占比上升），
  Rust 实盘从未以该口径运行过 —— 自 2026-09-21 起观察；异常处置见 `RUN-003`（做空方向另有 ALLOW_SHORT=0）。

---

## 2026-09-16 (生产实盘全面由 Rust 单二进制接管 + 10 条强类型架构契约定案)

### [DEC-20260916-01] 生产执行端全量 Rust 单二进制替代决策与 10 条跨语言架构契约 (T-72)
- **决策时间**: 2026-09-16，经 29 个模块 / 11,540 行全面逻辑审计后定案
- **审计结论与背景**:
  全面审计揭示了旧 Python 实盘引擎（`engine.py` 2936 行上帝类 + `broker.py` 1126 行）深陷 5 类系统性模式缺陷（14 处静默降级、8 处失败方向不一致、10 处多事实源、12 处隐式契约、9 处数值不可复现），并暴露出 5 个直接危及资金安全的 P0 级暗坑（出场脏值击穿出场、安全门与去重闩锁共享 fail-open 通道、条件单撤旧挂新裸奔无 cloid、熔断器 NaN/布尔解析漏洞、时间戳秒与毫秒混淆致立即强平）。
- **关键定案**:
  1. **禁止在 Python 屎山打补丁**: 审计建议“移植前先修”是出于防复制，而我们不做逐行直译。在注定退役的面条代码上缝补是纯粹的资源浪费，且极易引入新次生灾害。当前云端维持面包度空仓关闸（`state=ON`），现有生产端处于安全防守位。
  2. **生产实盘 100% Rust 单二进制化**: 线上撮合、状态机、出场规则、风控门禁、HL 下单与资金落库全部编译为单一二进制 `xnlh-real`，取代 84 个散落的 Python 脚本。
  3. **投研保留在 Python**: 因子挖掘、数据分析与 Jupyter 保持在 Python，负责灵活找钱；Rust 负责死板管钱。
  4. **10 条跨语言架构宪法（Rust 强制落地）**:
     - ① **显式类型**: `trade_id` 强类型字段化，`Direction` 穷尽 match，接口严格 trait 抽象；
     - ② **统一时间**: 全局统一 `chrono::DateTime<Utc>`，所有整型时间必须在字段名显式带后缀（`_ms` / `_ns`）；
     - ③ **精确数值**: 价格与下单数量强校验标的 `AssetMeta { sz_decimals, price_decimals }`，建立黄金测试向量逐位比对；
     - ④ **显式缺失**: 统一 `Option<T>`，禁止用 0 或负数代表缺失；
     - ⑤ **严防 fail-open**: 所有安全门/门禁返回 `Result<GateDecision, GateError>`，异常一律 fail-closed 严禁开仓；
     - ⑥ **稳定幂等键**: `client_order_id` 由业务确定性派生（`trade_id + sequence`），跨进程重启不丢防重；
     - ⑦ **订单安全生命周期**: 条件单必带 cloid，支持原子替换或先挂新后撤旧，绝不允许裸奔空窗；
     - ⑧ **单一事实源**: 费率、路径、参数预设、标的命名归一化各仅保留一个实现；
     - ⑨ **告警零静默**: 告警发送失败必须回退本地磁盘持久化与标准错误日志，严禁被静默丢弃；
     - ⑩ **清晰 DB 事务**: 单写连接池（Actor 通道），WAL 模式，落库绝不阻塞核心交易循环。

### [DEC-20260916-02] 实盘双轨事件驱动架构重构与 HIP-2 创新区多 DEX 寻址定案 (T-74)
- **决策时间**: 2026-09-16，实盘实测后定案
- **背景与问题**:
  1. 旧生产实盘主循环采用 45 秒粗暴轮询，不仅风控响应严重滞后（止损可能被延后近 1 分钟），且由于进程模型割裂，导致 `alpha_os.db` 生产数据源发生断流停更；
  2. Hyperliquid 创新区（HIP-2 代币化美股/外盘标的如 KORU, SAMSUNG, NBIS, ORCL, SNDK）部署于 `xyz` DEX，官方 `hyperliquid-rust-sdk` 默认仅拉取主 DEX 资产元数据，直接抛出 `AssetNotFound`；且 K 线 `candleSnapshot` 请求若传未带 DEX 前缀的符号会直接返回 HTTP 500；
  3. Hyperliquid L1 对 builder DEX 标的不支持调用 `updateLeverage`，抛出 `out of range` 异常导致进程退出；
  4. 未闭合的 forming bar 若直接写入 `ohlcv_1h`，会导致信号计算在残缺 K 线上执行，破坏与回测引擎的严格同源性。
- **定案与实现**:
  1. **分频双轨事件驱动取代 45 秒轮询**:
     - **2 秒极速出场风控轨 (`evaluate_exits_and_risk`)**: 2s 轮询盘口实时行情，有仓位击穿 3% 硬止损、1.5% 保本损（Plan C）、1.5% 跟踪止损、8% 止盈或 EOD 到期时，毫秒级发出 IOC 减仓单，杜绝等待；
     - **UTC 整点精准唤醒与保鲜轨 (`sync_candles_and_evaluate_entries`)**: 在每小时 `XX:00:01` 精准触发，拉取池内 5 标的闭合 1H K 线写入 `alpha_os.db`，确保数据库永不断流；随后执行大盘面包度门禁与 Donchian 突破入场评估；
     - **快照与账本轨**: 30 秒周期向 `trading_log.db` 写入 `equity` 与 `position_snapshots`。
  2. **HIP-2 多 DEX 协议通道与别名解析器**:
     - 客户端启动时并行拉取主网与 `xyz` DEX 元数据并做合并（`combined_meta`），彻底消除 `AssetNotFound`；
     - 实现 `resolve_hl_api_coin`，精准映射内部清洁代码（如 `SAMSUNG` -> `xyz:SMSN`、`KORU` -> `xyz:KORU`）；
     - builder DEX 标的杠杆设置捕获异常并安全降级，按 DEX 原生杠杆运行。
  3. **Closed Bar 防污染机制 (Forming Bar 排除)**:
     - 在拉取 1H K 线时，若 `c.t + 3600_000 > end_time_ms` 则判定为当前未闭合 forming bar，严格剔除，只持久化与回测同源的完整闭合 Bar。
- **实测验证**:
  - 云端 Release 二进制稳定托管于 `xnlh-real.service`，内存占用从 130MB 降至 5.8MB；
  - 逐小时自动落库 5 标的 1H K 线至 `alpha_os.db`，数据断流问题彻底根治；
  - `python quant/scripts/compare_rust_py.py` 逐笔对账 0 偏差。

## 2026-09-15 (面包度门禁触发基准修订 + Mode A 退役连锁收口 + T-25 跨 DEX equity 口径定案)

### [DEC-20260915-01] 面包度门禁触发基准由"7 天前对比"改为"7 日内最高 B 回撤"
- **决策时间**: 2026-09-15, 用户决策（恢复阈值选项 A：保持 `B_COLD=30%` 不动）
- **背景**: 门禁原触发判据为 `B >= 45% & (B - B_7天前) <= -10pp & B <= 55%`，隐含"**渐进下跌**"假设 —— 要求 B 在 45~55% 高位区间停留数日，同时 7 日跌幅累积到 -10pp。但触发区间宽度仅 10pp（45%→55%），当**单日跌幅超过 10pp** 时 B 会直接跨过整个区间：前一日"还在高位但跌得不够"，次日"跌够了但已不在高位"，**两个条件在时间上永不重叠**。2026-09 云端实证（HL 真实数据）：09-10 B=49.1% 而 7 日前仅 38.5% → `drop=+10.6pp`（判为"上涨"）；09-12 `drop=-8.5pp`（差 1.5pp 未达标）；09-13 起 B<45% → 条件①失效。**整段暴跌（66%→31%）被完整跳过、门禁全程 OFF**，直接后果是 09-14 三笔做空（ARM/MRVL/SNDK）在暴跌中被反弹止损，合计 **-18.674 USDC**。
- **定案**:
  1. **触发基准修订**: `load_breadth` 的 `ref` 由 `raw.shift(7)` 改为 `b.rolling(7, min_periods=7).max()`（**7 日内最高 B**），判据变为"B 仍 >=45% 且自 7 日内高点回撤 >=10pp 且 B <=55%" —— 可捕捉断崖急坠；
  2. **三条条件框架不变**（`B_TREND=0.45` / `DROP_PP=0.10` / `B_DEEP=0.55` 均不动），仅改基准口径；
  3. **恢复阈值保持 `B_COLD=0.30`**（选项 A）：不因"跌透未破 30%"而放宽 —— 本次 09-13 最低仅 30.9%（差 0.9pp）导致恢复链未启动，门禁将持续 ON 至 B 真正跌破 30% 再回升，属**有意保守**（弱市中假突破概率高，宁少做）；
  4. 返回键 `b_ref_7d` 名称保留以兼容引擎镜像/面板消费者，语义已变更为"7 日内最高 B"。
- **验证依据**:
  - **A/B 回测**（本地 81 天 / 7 期）：无门禁 588.13 / MDD -8.73% / Sharpe 2.91 → Legacy 门禁 615.30 / -8.38% / 4.88 → 修订后 615.26 / -8.38% / 4.88。修订**额外拦住 09-12 一期，收益代价仅 0.04 USDC**；
  - **云端真实数据实证**：修订后 09-10 即触发（`drop=-17.0pp`），09-10~09-15 逐日状态 Legacy=OFF / 修订=ON，**09-14 的开仓会被完整拦截**（净改善 +12.31 USDC = 当日净亏损绝对值）；
  - **门禁整体价值**：有门禁 vs 无门禁 = +4.6% 收益 / MDD 改善 0.35pp / Sharpe +68% / 剔除 22 笔低质量单。
- **生效记录**: 2026-09-15 11:02 UTC 写入引擎镜像，`trading.log` 出现 `breadth gate ON (周期 2026-09-10, 判定 2026-09-15), skip signal generation`，实盘停止新开仓（持仓止损止盈照常）。

### [DEC-20260915-02] `get_balance` 维持"现货 USDC 单一口径"，明确不做 Σ per-dex 聚合（T-25 定案）
- **决策时间**: 2026-09-15，T-25 链上实测后
- **背景**: T-25 原假设是"现役标的仓位全在 xyz DEX，而 `get_balance` 只读主 DEX marginSummary → 持仓期保证金占用与 uPnL 不进 equity"，修复方向拟为跨 DEX 聚合（Σ per-dex `accountValue`）。
- **实测推翻假设**（`audit_hl_account.py` + 逐 DEX 探针 + 引擎账本三方对照）:
  1. 统一账户 (Portfolio Margin) 下 **9 个 DEX 的 `accountValue` 全为 0** — 各 DEX 不持有独立余额；
  2. 全局资金真相在 `spotClearinghouseState` — `USDC total=789.496054`，与 `get_balance()` 返回的 equity **逐位相等**；
  3. 09-14 持仓期 **303 行** equity 记录随 uPnL 逐分钟波动（801.86 → … → 790.91），幅度与当日 5 笔盈亏合计 −12.31 吻合。
- **定案**: **不做聚合，维持现状**。理由：统一账户下现货清算所口径**已含跨 DEX 仓位保证金与浮盈亏**；若额外做 Σ per-dex 聚合，同一笔保证金会在"现货"与"所属 DEX"被计数两次 → **双计**（正是 T-25 立项时要防的风险）。现有"主 DEX `accountValue` ≤0 → 回落现货 USDC"的兜底路径即官方口径，非降级妥协。
- **附带定案**: `equity` 表 `capital` 列与 `equity` 恒等，系 `engine.py:1676` 每周期 `self.capital = equity`（capital = 复利口径的当前策略资金，供 sizing 使用）设计使然，非缺陷 — **不要"修"成静态本金**。
- **影响面**: 回撤熔断、复利 sizing、面板净值曲线三者使用的 equity 口径**均正确**，无需改动。

### [DEC-20260915-04] Rust 孪生补齐「三段式保本止损」，并锁定对账工具的参数来源纪律
- **决策时间**: 2026-09-15，T-65 逐 bar 对账闭环后
- **背景**: T-63 修完数据层错配后，滚动组合层仍差 **+17.63% vs +6.15%**。经逐 bar 三层对账（信号 / 止损价 / 权益曲线）定位到**根因是 Rust 孪生缺失整个「三段式保本止损」逻辑** —— `EngineConfig` 无 `be_threshold` / `be_buffer` 字段，全代码库 grep `breakeven` **零匹配**；而 Python `presets.BREAKOUT_V20` 默认启用 `be_threshold=0.015, be_buffer=0.002`。Rust 只移植了 `else` 分支（纯 trailing），少了浮盈保护 → 交易以更深回撤出局。
- **为何长期未被发现**: 所有既有对账工具的 cfg 都是**内联维护**（`compare_rust_py` 用 `pos_size=0.20` 且无 be 字段；新工具初版同样漏传），导致**两侧都没启用保本 → 假一致**。只有滚动路径走 `SLTPEngine(**BREAKOUT_V20)` 才暴露。
- **修复**:
  1. `EngineConfig` 增加 `be_threshold`（默认 `0.0`，与 Python 默认逐位一致）+ `be_buffer`（`0.002`）；`Default` 同时把 `slippage` 0.0001→**0.0003**、`funding_rate_per_8h` 0.0→**0.0001** 对齐权威预设。
  2. `sltp-engine` 移植保本状态机（与 Python **逐行同构**）：`be_threshold>0` 时浮盈未达标则**完全不更新**止损（trailing 亦不启动），达标后止损抬到 `入场价 ± be_buffer` 并与 trailing 取更优者。
  3. `rolling.rs` 显式启用 `0.015 / 0.002`；`backtest-cli` 新增 `--be-threshold` / `--be-buffer`（默认即权威值）。
- **纪律锁定**: 对账工具的引擎参数**必须全部取自 `presets.BREAKOUT_V20`，严禁内联维护或硬编码** —— 内联漂移会同时污染两侧而使对账"假绿"。`compare_rust_py` 的内联 cfg 已删除，改为 `dict(BREAKOUT_V20)`。
### [DEC-20260915-05] 选股拉新并发化 + 清除部署链路中的币安时代僵尸步骤（T-66）
- **触发**: 复盘 09-15 换股当日的多次「太慢」投诉后逐条核实 —— 此前的 `07a2227` 只治了症状（`deploy` 的 chunk 25→50 本就是批量，`feed_watch` 只堵了 500 分支），两个**真瓶颈**原封未动。
- **实测定位**:
  1. **选股拉新串行**: `data_refresh.refresh_stock_perp` 为 串行逐个 + **每标的 `commit()`**（N 次 fsync）+ 每标的 `sleep(0.05)`；且 `feed_watch.fetch_candles` **每个标的、每次重试都同步 `gethostbyname`**（TUN 代理下 10~100ms/次）。最致命的是无响应标的会吃满 `timeout(12s)×3 重试` 并**阻塞整个队列** —— 全宇宙实测 5~10 分钟。
  2. **部署链路残留币安僵尸**: `deploy.py --full` 首步调 `quant/data/master_fetch.py`，而该脚本 **100% 指向 `fapi.binance.com/fapi/v1/klines`** 并写入已于 09-14 冻结为只读归档的 `binance_tradifi.db` —— 与"全量补新 alpha_os"的原注释完全不符，纯白拉数百个币安标的 × 3 周期。（注：`--full` 后续已被退役为硬错误，但僵尸步骤仍在代码里误导读者。）
- **动作**:
  1. `data_refresh` 改 **6 线程并发做网络 IO + 单事务落库**（SQLite 连接不跨线程使用）。并发度依据: HL `candleSnapshot` weight=2、限频 1200 weight/min → 理论上限 ≈360 req/min，安全裕量 >3x；429/418 仍走既有 Retry-After 退避。
  2. `feed_watch` 加 **DNS 解析缓存**（`_resolve_host_cached`，同进程同域名只解析一次；**DNS rebinding 防护语义不变** —— 缓存的是解析结果，仍逐个经 `_is_forbidden_ip` 判定），`timeout` 12s → **8s**；**重试次数保持 3 次不动**（并发已消除队头阻塞，可靠性优先）。
  3. **删除** `deploy.py` 的 `master_fetch` 步骤；修正 `data_refresh` 中 "fapi TRADING 标的" 等币安时代表述与 "206 全 TRADIFI 宇宙" 的过时注释。
- **实测**: 本地 104 标的 **28.8s**；云端 104 标的 **9.0s**（改造前 5~10 分钟）；增量部署全流程 **49.4s**；`code_check` **9/9**、体检 **13/13 PASS**。
- **遗留（非阻塞）**: 云端 `hl_meta.json` 仍含别名键 `XYZ-SMSN`，产生 1 个标的拉取失败的日志噪音（`FRESH` 断言仍通过，不影响选股）—— 随下次 `hl_meta.json` 刷新自然消解。

- **闭环证据**: `compare_rolling_rust_py` **双步 100% PASS**（`+17.63% vs +17.63%` / MDD `−8.73% vs −8.73%` / Sharpe `2.911 vs 2.911` / 交易 125=125）；新增的逐 bar 三层对账 `compare_equity_curves` 对 5 标的（2520/1971/2883/2883/2810 根 bar）**信号 / 止损价 / 权益曲线全部零偏差**；`compare_rust_py` 0 discrepancies；`code_check` **9/9**。

### [DEC-20260915-03] 因子命名收敛为 breakout 体系，但保留 `dual_mode_1h` 作为数据契约 ID
- **决策时间**: 2026-09-15，T-57 实施时
- **背景**: Mode A（插针洗盘）退役后，`dual_mode`（双模态）命名名不副实 — 现役仅剩 Mode B 单模态（实体真突破）。
- **实施**: 代码符号全面收敛 — `build_dual_mode_opening_signal` → `build_breakout_opening_signal`（92 处，Python + Rust 同步）、`DUAL_MODE_V20[_SIGNAL]` → `BREAKOUT_V20[_SIGNAL]`（91 处）、`DualModeFactor` → `BreakoutFactor`、`factors/dual_mode.py` → `factors/breakout.py`、`scripts/shadow_dual_mode.py` → `scripts/shadow_breakout.py`；注释 / docstring 层一并清理（残留 `dual_mode` 归零）。
- **关键边界 — 字符串 `dual_mode_1h` 保持不变**（94 处）。理由：它同时承担三重身份 — ① `FactorRegistry` 注册名；② `universe.db` 的 `rolling_eval.strategy_id` / `asset_scores` 主键值（且 `db.py:201,249` 与 `rolling_engine.py:187` 存在 `!= 'dual_mode_1h'` 的**硬门禁**）；③ `trades.alpha_name` 历史值。改它必须同步做数据迁移，迁移失败会断裂全部历史评估（选股打分的输入）。**因子 / 策略 ID 一旦发布即不再更改，属工程惯例**。
- **显示层分离（同日追加，用户要求"能看到的地方都要改"）**: 新增 `StrategyVersion.factor_display`（现值 **`momentum_breakout`**）—— **契约 ID 与展示名解耦**：`factor` 仍为 `dual_mode_1h`（仅用于寻址与落库），而面板 API（`/api/system_status`、`/api/engine_config` 新增 `factor_display` 字段）、面板 HTML 兜底文案、面板 JS 动态显示、PWA `manifest.json` 描述、引擎启动日志、信号 `reason` 字段、参数指纹前缀（`dm1h_` → **`mb1h_`**）**全部改走显示名**。指纹前缀变更仅属标识更新（参数值与哈希算法未变），历史影子账本的 `param_hash` 保留旧前缀值以供溯源。
- **验证**: `code_check` **9/9**（PARAM_AUDIT 28/28、RUST_PARITY 0 discrepancies）、pytest **241 passed**、Rust 全 crate 重编译（21.8s）、`compare_rust_py` 逐标的笔数与逐笔价格 100% 吻合；部署后云端实证 `Starting REAL Trading Engine (HYPERLIQUID, momentum_breakout)...`、面板模板旧名残留 **0**、PARITY 全一致。
- **遗留（另案）**: `compare_rolling_rust_py.py` 报 `Python=7 / Rust=6` 周期数不匹配 — 判定与本次改名**无关**（纯符号替换不改逻辑，且 `compare_rust_py` 逐笔一致），系 rolling 组合层既有分叉，需单独排查。

### [DEC-20260916-01] 审计结论定案：Python 侧不修 P0，审计报告转为 Rust 引擎契约（T-72）
- **决策时间**: 2026-09-16
- **背景**: 09-16 对实盘链路做 11,540 行 / 29 模块全量审计，发现 5 类**模式性缺陷**：
  静默降级（≥14 处）、失败方向不一致（≥8 处）、多事实源（≥10 处）、隐式契约（≥12 处）、
  数值不可复现（≥9 处）。其中 5 条 P0 直接影响资金安全（出场脏值击穿 / 安全门 fail-open /
  条件单裸奔与幽灵止损 / 熔断三失效 / 时间单位混淆）。
- **决策**: **不在 Python 侧修复这 5 类 P0**。理由：
  ① 其中 3 类**仍在持续生成新缺陷** —— 当日 T-69（门禁读到 8 标的空壳库）正是
  "静默降级 + 多事实源"的产物，逐个修补是**打地鼠**而非根治；
  ② 修完还需配套单测，而引擎即将由 Rust 替代（T-72），投入将被整体废弃；
  ③ **类型系统可一次性消掉整类缺陷**，Python 只能靠纪律与代码评审维持。
- **转化物**: 审计报告**不再视为 Python 修补清单**，而是 Rust 实盘引擎的**架构设计契约**
  → 新建 `quant/docs/RUST_ENGINE_CONTRACT.md`（10 条契约 C-01~C-10 + Rust 类型定义草案 +
  黄金测试向量 + CI 门禁清单 + 模块划分 + 验收标准）。
- **云端防守（过渡期）**: Python 引擎保持现状运行，**门禁 ON + 空仓**即当前防护边界；
  过渡期内**不新增 Python 功能特性**，只做必要的运行态维护。
- **验收基准（最关键的一条）**: Rust 引擎的任何实现，必须通过既有对账工具与已验证的
  Python 基线**逐位一致**（单标的逐 bar 三序列零偏差 + 滚动组合层 100% PASS）——
  这是"重写不跑偏"的唯一裁判，也是防止"更干净但行为不同"的唯一手段。
- **影响面**: T-72 立项（含 T-72a~d 四个子项）；Python 侧代码冻结为"生产运行态"，
  不再承接 P0/P1 修复。

### [DEC-20260915-06] 门禁恢复判定改为双通道，取先到者（T-68）
- **决策时间**: 2026-09-15，离线量化后
- **旧口径**: 首次跌破 30%（`B_COLD`）→ 其后首次回升 → 次日恢复。
- **实证缺陷 B（过早恢复）**: 2026-08 周期 08-28 跌破 30%（29.4%）、08-29 微升至 31.4% 即判 `rise` → **08-30 恢复开仓**，而 08-30 / 09-01 / 09-02 的 B 实为 **21.6% / 21.2% / 28.8%** —— 门禁在灾难最深的三天恰好 OFF。「门禁 OFF 期间的深跌日」= **3 天**。
- **缺陷 A（死锁）**: 恢复前置硬要求跌破 30%。2026-09-10 周期触发时 B=50%，**若市场就此反弹则永不满足** → `resume` 恒 None。（注: 后续实时数据显示本轮最终跌至 30.88%，逼近但未跌破 —— 死锁在此轮未实际发生，但机制风险真实存在。）
- **新口径（双通道，取先到者）**:
  1. **深度通道**（治缺陷 B）: 首次跌破 30% 后，**自最低点回升 ≥ DROP_PP（10pp）且为真实上行**，连续 `CONFIRM_DEEP=2` 日确认；
  2. **不再急坠通道**（治缺陷 A）: 7 日回撤修复回 -DROP_PP 内 **且 B ≥ B_TREND（45%）**，连续 `CONFIRM_RISE=3` 日确认。
- **设计原则**: 与触发条件**对称** —— 进入靠「7 日急坠 ≥10pp」，退出靠「回撤修复至 10pp 内」；连续确认是防抖必需（`ref` 为滚动高点，急坠后 1~2 天高点滚出窗口会制造"假修复"，无确认则门禁次日即解除——实测 08-20 即恢复的错误行为）。
- **离线量化**（`quant/scratch/_gate_fix_eval.py`）: 「OFF 期深跌日」现状 **3 天** → 双通道 **0 天**；历史回测（`backtest_perf_snapshot.py`）**+23.05% / MDD −8.38% / 夏普 4.881 逐位不变**（新旧 resume 差异窗口 08-30~09-06 内无轮换日，两版本判定等价 —— 即**零代价修复**）。
- **测试**: `test_breadth_judge.py` 重写 2 例（死锁解除断言 + 确认期防抖断言），门禁测试 **14 passed**。

### [DEC-20260915-07] 门禁数据源解析统一收敛至 `config.paths` 单一事实源（T-69）
- **决策时间**: 2026-09-15，云端实测定位后
- **现象**: 云端 `check_breadth.py`（命令行）恒返回 `[FAIL] 面包度数据不足`，`judge()` 返回 `state=FAIL, n_elig=0`；而**引擎侧镜像（`run_daily` step46 写入）一直正常**。
- **根因**: `check_breadth._find_db()` 用硬编码候选列表，且 **`quant/data/alpha_os.db` 排在 `data/alpha_os.db` 之前**；部署流程会把本地 `quant/data/` 的残缺副本推上云端（实测 **8 标的 / 274KB / 数据停在 2026-09-12 06:00**，真库 `/opt/xnlh/data/alpha_os.db` 为 **108 标的 / 80.7MB / 实时**）→ 命令行门禁自 09-12 起读到假数据。而写入路径（step46）的库解析**不经 `_find_db()`**，故引擎侧一直正确 —— **失明的仅是人工核查路径**。
- **危害**: 门禁判定恒 FAIL → 镜像不更新 → **门禁状态被冻结在最后一次成功判定上**；更严重的是，**人工核查（依赖命令行）全部读到假数据**，任何"门禁为什么还在 ON"的人工判断都建立在 8 标的的幻影上。
- **修法**: `_find_db()` 改为**优先复用 `config.paths.DB_ALPHA_OS`**（其解析规则更稳健: 优先 `XNLH_DATA_DIR` 环境变量，其次探测"确实含有效 *.db (>1KB)"的目录，且根级 `data/` 优先于 `quant/data/`），硬编码候选降为兜底且**顺序对调**。
- **实测修复后**: 库中 symbols **8 → 108**、`state` **FAIL → ON**、`n_elig` **0 → 68**、`b_now` **None → 32.35%**；本地/云端 `check_breadth.py` MD5 一致（`ec9ab981...`）。
- **遗留（T-70）**: ① 空壳库 `quant/data/alpha_os.db` 待删除；② 部署推送范围为何含 `quant/data/*.db` 待收窄；③ `stock_perp.db-shm/-wal` 于 09-15 14:56 仍在变动 → **有代码仍在读退役库**，待定位。

## 2026-09-12 (Hyperliquid 生产割接完成与选股管线 100% 原生化)

### [DEC-20260912-01] Hyperliquid 生产集中割接完成与统一账户 (Portfolio Margin) 结算定案
- **决策时间**: 2026-09-12 (周六美股休市窗口), 生产割接与实盘点火
- **背景**: 币安历史账本已运行多月，迁移至 Hyperliquid 时面临跨交易所账本合并还是独立隔离的选择；同时 Hyperliquid 采用统一账户体系，注资默认存放在现货清算所。
- **定案**:
  1. **账本物理隔离**: 币安旧账本下行备份至 `quant/data/backup/trading_log_binance_final_20260912.db.gz`，云端就地初始化纯净新库，以 Trade #0 起步独立核算 HL 真实净值与曲线；
  2. **统一账户结算**: 遵循 HL 官方统一账户规范，`spotClearinghouseState` 现货 USDC 余额作为合约与现货共享全局保证金，由 `quant/hl/broker.py` 自动识别读取，禁止多余的人工或脚本划转。

### [DEC-20260912-02] 选股管线与数据保鲜彻底去币安依赖 (100% Hyperliquid 原生化)
- **决策时间**: 2026-09-12, 选股架构去币安治理
- **背景**: 周二定时选股管线 (`run_daily.py`) 底层仍残留对币安 `fapi.binance.com` 与旧 `stock_perp.db` 的调用。在 HL 交易美股，选股若依赖币安数据将产生跨交易所标的失配与数据断档风险。
- **定案**:
  1. **彻底拔除币安 API**: `data_refresh.py` 移除全部 `fapi` 外部请求，改用 `FeedWatcher` 直连 Hyperliquid 官方 candleSnapshot API；
  2. **统一数据源与费率**: 选股评估、滚动回测统一读取 `hyperliquid_1h.db` (`ohlcv_1h` 表)，注入 HL 官方真实低费率（Taker 0.009%，Maker 0.0015%）；
  3. **轮换节拍归位**: `universe.db` 轮换盖章推进至 `2026-09-08`，下次轮换锁定为 `2026-09-22`，彻底消除时间漂移。

## 2026-09-11 (架构治理：主引擎状态解耦下沉路线与选股评估插件化立项)

### [DEC-20260911-01] 主引擎持久化状态解耦 (T-16) 与 Rust 下沉两阶段路线定案
- **决策时间**: 2026-09-11, 架构评审与用户决策
- **背景**: 系统拟进一步利用 Rust 提升核心执行确定性与并发安全性，但现役 `quant/trading/engine.py` 达 2700 行，揉合了网络 I/O、交易所协议、数据库样板与订单状态机。直接重写会产生巨大的回归风险。
- **定案**:
  1. **阶段一 (Python 增量解耦)**: 在 Python 层将分散在 `engine.py` 各处的 `_save_peak_price`、`_save_order`、`_load_state` 等数据库样板与状态机流转抽离至 `state.py`，外部签名完全不变，通过 `compare_trades.py` 验证 100% 逐比特同源；
  2. **阶段二 (Rust 状态机下沉)**: 待状态机与并发锁边界彻底固化后，将纯确定性的核心状态转移（持仓流转、保本锁判定、并发占位）用 Rust 实现并通过 PyO3 导出给主流程。网络与 Broker 适配保留在 Python，避免系统臃肿并获得物理级并发安全。

### [DEC-20260911-02] 策略适配选股评估插件化接口立项 (T-19)
- **决策时间**: 2026-09-11, 因子与选股架构断链梳理
- **背景**: 现有 `quant/universe/rolling_engine.py` 硬编码了 `build_breakout_opening_signal` 与 `BREAKOUT_V20`；`universe.db` 库表主键为 `(symbol, eval_date)`，没有 `strategy_id` / `factor_id` 维度。当前选出的 Top 5 仅代表资产对 `dual_mode_1h` 动量策略的历史适配度，而非资产通用绝对质量。新策略因子（如 `BaseFactor` 插件）无法驱动专属的选股与滚动评估。
- **定案**:
  1. 立项 T-19 作为割接后 P2 架构任务；
  2. 抽象通用选股策略评估器（`BaseUniverseEvaluator`），与 `BaseFactor.compute_signals_df` 规范对接；
  3. `universe.db` 表结构增补 `strategy_id` 与 `strategy_version`，联合主键升级为 `(symbol, eval_date, window, strategy_id)`，支持多策略独立选池。

## 2026-09-10 (研究沙盒口径纠正与 ER 状态特征只读留存)

### [DEC-20260910-01] Factor Lab 因子准入门禁截面统计口径纠正
- **决策时间**: 2026-09-10, 因子研发沙盒白盒复核
- **背景**: 复核 `quant/research/factor_lab.py` 时发现，其计算 IC_IR 与 t 统计量时，使用了 5 只标的的单期截面离散度（$t = \text{IC\_IR} \times \sqrt{5}$），而非跨评估日期的时序 IC 序列。这导致单期截面被过度包装出显著性，造成假 PASS。
- **定案**:
  1. 废除该截面 t 统计量作为准入门禁的裁决效力；
  2. 确立准则：因子方向预测力与选股模型必须区分——单标的信号本质是全系统（含选股与平仓）的有机组成部分，严禁脱离选股适配度用全市场无条件均值否定策略；
  3. 待 T-19 选股接口解耦后，统一按全历史时序分布重构真实的 IC_IR 评估。

### [DEC-20260910-02] 市场状态特征 ER(24) 纯只读数据留存定案
- **决策时间**: 2026-09-10, 割接前夜研发纪律冻结
- **背景**: 探讨是否引入效率比 ER(24) 辅助过滤震荡市假突破。
- **定案**:
  1. 确立 ER(24) 为**市场状态特征**而非方向性开仓 Alpha，不与动量信号混淆；
  2. 仅在 `quant/universe/context_features.py` 中增加只读字段入库留存，绝对不修改生产开仓条件、不更改选股打分、不提前拟合搜索过滤阈值；
  3. 待周六 HL 割接上线且运行稳定后，仅在离线环境中通过条件交易样本集（止损单 vs 大赢家单分布）检验其减损增量。

## 2026-09-09 (并发持仓上限运行时动态注入修复闭环)

### [DEC-20260909-01] 修复并发持仓上限运行时注入断链 (max_positions=5 落地)
- **决策时间**: 2026-09-09 13:10, 用户实盘告警 ("为什么只能同时持仓两个...同时出的信号却只能等另外一个退出")
- **背景**: 09-08 美股盘中 ARM, MRVL, NBIS, SNDK 连续出信号，但 NBIS 和 SNDK 在日志中被频繁输出 `[RiskController] REJECT: 并发持仓 2 已达上限 2`，必须等前一标的移动止损平仓释放空位后方能进场。
- **根因**: 08-23 升级 Top 5 动态池时，`strategy_config.py` 注释与字典已声明 `'max_positions': 5`，但底层的 `quant/trading/risk.py`（入参默认值 `max_positions=2`，初始化漏读 `_rp['max_positions']`）与 `quant/trading/engine.py`（向 `self.risk` 注入参数时漏赋 `max_positions`）两处均未接通，导致实盘引擎启动后永久锁死在 legacy 默认值 2。单测用例此前手动强赋 `ctrl.max_positions = 5` 导致全绿却掩盖了生产断链。
- **修复与闭环**:
  1. `quant/trading/risk.py`: 默认值改为 5，从 `strategy_config` 中显式读取 `_rp.get('max_positions', 5)` 并同步 `portfolio_manager.max_concurrent_positions`；
  2. `quant/trading/engine.py`: 注入逻辑中显式增加 `self.risk.max_positions = self.active_config.risk_params.get('max_positions', 5)` 并同步组合管理器；
  3. `quant/tests/test_max_positions_gate.py`: 增加不手动赋值时自校验从配置装载 5 的回归测试；
  4. 等待 09-09 三星多单超时平仓后，全仓 100% FLAT 窗口通过 `deploy.py` 一键热修部署至阿里云，MD5 100% 校验一致，`healthcheck.py` 13/13 PASS 闭环。

## 2026-09-08 (Plan C 保本损定案 + 首次 14 天轮换闭环 + Hyperliquid 极简割接路线)


### [DEC-20260908-01] Plan C 三段式动态保本损定案 (防慢刀磨损核心防线)
- **决策时间**: 2026-09-08, 盘中交易复盘与用户实盘磨损痛点解决
- **背景**: 用户反馈近期震荡市中，标的多次在浮盈 +1.5%~+2.0% 后冲高回落，由于原版策略仅有 -3.0% 宽幅初始止损与 0.015 移动止盈，导致多次“由盈转亏”触碰完整止损，产生漫长而疲惫的资产磨损（Binance 账户从 529U 回撤至 507U）。
- **设计与验证**:
  - **机制**:
    1. `peak_pnl < 1.5%`: 仅守初始结构止损（-2.5%~-3.0%），留足震荡呼吸空间；
    2. `peak_pnl >= 1.5%`: 触发保本损，止损价强制抬升至 `entry * (1 + 0.002)`（保本 +0.2% 缓冲，锁死零亏损）；
    3. `peak_pnl >= 2.5%`: 激活移动追踪止盈（Trailing Stop），且止损线永不低于保本价。
  - **实证对比 (同源 2026-06~2026-09 14D 滚动回测)**:
    - 币安数据: 净值 $545.34 (+9.07%, WR 44.1%) $\to$ **$632.86 (+26.57%, WR 55.7%, PF 1.47)**。
    - HL 真实数据 (0.009% 极低费率): 净值从 $609.77 (+21.95%) $\to$ **$664.83 (+32.97%, WR 56.6%, PF 1.83, MDD -10.64%)**。
- **结论**: Plan C 成为全系统防慢刀磨损的核心标准机制，集成入后续 HL 执行端。

### [DEC-20260908-02] Hyperliquid 迁移账本极简归档定案 (否决多账本前端过度设计)
- **决策时间**: 2026-09-08, 架构评审与用户直接决策 ("又不会回币安, 直接云上拉下来保存, 重新跑空的就是了")
- **背景**: 原 Phase 5 设想在前端增加下拉框与 `?db=` 路由切换 Binance 历史与 HL 实盘，徒增复杂度。
- **定案**:
  - 践行“简洁优先”准则，彻底否决前端与 API 改动。
  - 周六割接时：云端旧 `trading_log.db` 复制归档并通过 SCP 拉回本地长期留存；云端就地初始化全新的空 `trading_log.db`（写入 500 USDC 初始金）。
  - Dashboard 零改动，继续读取原生路径，从干净的 Trade #1 起步。

### [DEC-20260908-03] 股票池自动轮换保持周二 12:00 UTC 既有节拍定案 (否决周末轮换改动)
- **决策时间**: 2026-09-08, 割接方案推演与用户终审拍板 ("换股逻辑照旧在周二，不乱变了")
- **背景**: 曾考虑将周二轮换迁移至周六周末休市期，但进一步审视发现：① 官方唯一 14 天全自动滚动回测基线（+9.07%）是严格按周二步进生成的；② 面包度门禁（step46）也是周二 12:00 UTC 判定；③ 变动定时任务会引入额外维护变量。
- **定案**:
  - 维持全系统既有的**周二 12:00 UTC 选股 + 12:30 UTC 握手守卫重载**节奏不变，不向周末迁移；
  - 云端 Crontab 保持当前已验证的 `0 12 * * 2` 和 `30 12 * * 2` 零改动，恪守系统稳定性第一与最小变动原则。

### [DEC-20260908-04] 后备因子研发储备定案 (用户主导因子逻辑 + FactorRegistry 插件化标准)
- **决策时间**: 2026-09-08, 用户长远规划决策 ("后续的因子开发 这个因子可能使用不长时间 所以提前做好打算 / 我会想的")
- **背景**: `dual_mode_1h` (开盘放量突破) 在单边行情下表现优异，但在宽幅震荡与假突破频繁的市况下存在周期性慢刀磨损。单一因子不可能永久处于顺风期，必须储备后备 Alpha。
- **定案**:
  - **权责清晰**: 具体因子的业务构想、交易假设与量化逻辑由用户全权主导定义与构思，系统层不擅自预设或猜测具体因子形态；
  - **架构解耦**: 底层保持已交付的标准可插拔因子框架（`quant/trading/factor_base.py` 中 `BaseFactor` 与 `@FactorRegistry.register`），用户提出因子逻辑后可一键接入；
  - **准入铁律**: 新因子必须严格执行 OOS 滚动盲测 (Sharpe $\ge 1.5$, MDD $\le 12\%$)、与动量收益低相关性 ($< 0.3$)、两周影子运行、灰度注资四步门禁方可上线。

## 2026-09-06 (Breadth Gate 纯股票雷达重构 + Hyperliquid 去中心化 L1 子系统长久化规划)


### [DEC-20260906-01] Hyperliquid 去中心化 L1 子系统独立立项与长久化模块规划
- **决策时间**: 2026-09-06, 用户指令 ("冷钱包在自己手里心里舒坦 / 出块快 / 拒绝 CEX 冻结风险 / 融入长久规划")
- **背景**: 当前生产系统依赖中心化交易所 (CEX) 永续合约, 面临不可控的交易对手方风险 (账户冻结、KYC 审查、系统维护拔插头、如本地拉取触发的 HTTP 451 限制)。用户明确要求将交易主阵地逐步演进至去中心化 L1 基础设施 (Hyperliquid)。
- **核心架构设计**:
  1. **资产自托管 (Self-Custody) + Agent Wallet 权限隔离**: Master Wallet (冷钱包/Ledger) 离线保管资金所有权; 生产云端服务器 (`/opt/xnlh`) 仅持有经主钱包授权的 Agent Wallet (代理签名私钥)。Agent 仅有挂单/撤单权限, 协议层物理无法发起提现, 杜绝服务器沦陷导致的资金被盗风险;
  2. **物理隔离与长久化并重**: 在 `quant/hyperliquid/` 建立独立子系统, 涵盖 `api.py` (EIP-712 Agent 签名), `symbols.py` (XYZ-* 与美股/韩股对齐), `data.py` (历史与增量行情保鲜), `backtest.py` (同源回测跑道), `broker.py` (标准交易执行适配器);
  3. **演进三阶段**: Phase 1 离线回测与数据基建 (当前) → Phase 2 测试网 Agent 签名联调 → Phase 3 生产 Broker 拔插接管 (与现有 breakout / AssetScore v2 绝对物理同源)。

### [DEC-20260906-02] 面包度门禁纯股票雷达与 30% 低波防御股剔除
- **决策时间**: 2026-09-06, 实盘运维排查与用户复盘 (见报告 BREADTH_GATE_STOCK_PURITY_20260906.md)
- **背景**: 08-20 周期门禁触发后停留在 ON, 提示 needs_human (未破 30% 永久死锁)。排查发现: ① 28 只纯 Crypto 资产混入宽基雷达, 08-30 美股崩盘时 Crypto 逆势反弹 (92.9% 站线) 把综合面包度从 20.2% 拉抬至 31.0%, 阻断了跌破 30% 极冷冰点的自动解封闭环; ② WMT/KO/PG 等低波消费防御股年化波动率 <30%, 形成 ~38% 的天然托盘。
- **治理**: `check_breadth.py` 物理剔除 `CRYPTO_EXCLUSIONS` 28 只加密资产; 引入 `EXCLUDE_LOW_VOL_PCT = 0.30` 动态剔除后 30% 低波标的 (带平局破除); 标的地板自适应缩放至 35; 云端同步重置 shadow_state 为 OFF 并热重启生效。

## 2026-09-03 (Breadth Gate 全链路: 周频定案 + 引擎接线 + 判定自动化 + 对账幽灵单修复)

### [DEC-20260903-03] 面包度门禁周频定案 — 判定+恢复唯一周二窗, 日检否决
- **决策时间**: 2026-09-03, 用户拍板 ("行 就周二" / "一觉睡到 9-8")
- **背景**: 引擎接线后遗留判定节奏问题 — 恢复条件 (B 破 30% 后首升) 原为日频语义
  ("次日恢复"), 若逐日监测则需每天刷 206 标的全宇宙 + 周中状态翻转, 用户明确不要
  人工盯盘也不要天天跑管线。
- **定案**: **判定与恢复都只在每周二 12:00 UTC 管线窗内执行** (step46, 与选股/轮换同节拍):
  - 周中触发 (急坠发生在周四) → 最迟下周二才拦上, 最多 **6 天暴露延迟**;
  - 周中恢复 (本周破 30%、下周二前已回升) → 下周二判定即解锁, 最多多封 **6 天**;
  - 7d 判定窗 × 周二节拍 与 14d 轮换 × 周二节拍 **同构不冲突** (门禁是交易层, 轮换是选股层, 两者只在周二空窗相遇)。
- **否决日检的理由**: ① 需每日全宇宙刷新 (206 标的 API 载荷) 且周中数据保鲜无管线背书;
  ② 周中 B 抖动会造成状态翻转/假信号 (8 月假信号事件的教训); ③ 用户要的是"无人值守
  保险", 不是"最快反应择时器" — 7 天窗早 6 天暴露的优势本来就只属于日频形态, 已列为
  09-23 判决会候选升级项, 不预支。
- **配套**: 面板服务区加门禁状态行 (commit 0fda2c8, 读引擎镜像键, 与服务/宿主机同区);
  MARKET_TAGS 台账补齐 08-27~09-03 云端真实逐日盈亏与行情标签 (权益 524.29→507.97U),
  供 09-23 判决会做 标签 × 盈亏 × 门禁 三维交叉。

### [DEC-20260903-02] Breadth Gate 引擎接线 — ON 拦新开仓 (commit 9980dda)
- **决策时间**: 2026-09-03, 用户指令 (中断等待后明确 "现在就接线")
- **背景**: 判定侧 (step46) 已上线但引擎不读状态, 门禁形同情报不执法。用户复盘 08-20 周期 ON 期间实盘持续开仓 (09-01 期 CTA -10.02% 即底稿反事实中门禁本应躲掉的一期), 决定立即接线。
- **实现**: engine.py run_cycle 在 preflight gate 之后加同构守卫 — 读 `trading_log.shadow_state.breadth_gate_state` (step46 周二判定时镜像写入), ON 时跳过信号生成直接 return。语义与 kill switch/连亏熔断一致: **只拦新开仓, 持仓止损/止盈/移动止损/EOD 在主循环独立照管**。
- **失效语义**:
  - 判定 FAIL → step46 不覆盖镜像 (fail-closed, 引擎沿用上次状态);
  - 引擎读状态异常 → 不拦 + Telegram 告警 (fail-open, 与 preflight 一致) — 拦截逻辑坏掉不能把交易系统也弄瘫。
- **验证**: 云端双向实测 — ON 时每周期打 "breadth gate ON, skip signal generation"; 切 OFF 立即恢复 "Polling Alpha Engine"; 切回 ON 恢复拦截。单测 5 用例 (JSON 语义 ON/OFF/损坏/缺失 + 源码静态断言守卫位置), 全套 97 passed。
- **状态键**: `trading/state.py` K_BREADTH_GATE_STATE (唯一注册处, 勿手写字符串键)。

### [DEC-20260903-01] Breadth Gate 判定自动化 + 全宇宙数据保鲜 (commit fff5aaa/9097a34)
- **决策**:
  1. B 值口径定案 **全宇宙 206 标的** (stock_perp 144 股票型弃用: 缺 05-15~06-27 历史段无 5 月校准样本, 且 8 月多 2 个踏空假触发; 全宇宙 55% depth 线天然滤掉 08-18 类高位回踩);
  2. `data_refresh.py` 新增 `refresh_alpha_os()` 挂 run_daily step15 — 周二选股前顺手刷 206 全宇宙 (此前 alpha_os 只有引擎 5 标的实时写, 宇宙冻结在 09-01, B 周中永远是假数);
  3. check_breadth.py 修两个 bug: ts 秒级漂移按小时整点对齐 (B=0% 假读数根因) + 当日覆盖率 <80% fail-closed 拒判 (不吃半冻结日数据);
  4. step46 判定自动化: 周二 12:00 UTC 判定 → universe.db kv + 引擎镜像 + Telegram 周报 (needs_human 提示周期超 7 天未恢复)。
- **排期**: 09-08 (下周二) 首次自动判定 + 08-20 周期 needs_human 重判; 09-23 判决会正式裁决 (n=1 样本期)。

### [DEC-20260903-00] 引擎对账幽灵单 + NULL pnl 根因修复 (commit 92a43e5)
- **根因**: 启动对账 "本地有单、交易所无仓" 时按模糊匹配 (symbol+direction+entry_time 前 19 字符) 匹配成交, 且只写 exit_price/time/type 不算 pnl → 产生 RECON_ 幽灵双记账 (5 笔) + NULL pnl 空账 (喂连亏熔断的输入也被污染)。
- **修复**: 按 trade_id 精确 UPDATE; 取成交加入场时间过滤 + 拆单聚合 (±2s 窗) 算加权均价; 方向感知 pnl + 双边费率估算; 结果喂 drawdown_monitor。云端实测: 幽灵单清零、NULL pnl 清零、两次重启对账日志干净。


## 2026-08-31 (健康分数误熔断排查 + settings.py 根路径与 db.py 解析器彻底归一)

### [DEC-20260831-01] settings.py 根路径校准与 health_score 假熔断彻底排雷 (2026-08-31)
- **现象**: 面板风控区报 `⛔ 触发熔断 — 健康分数 0 低于限制 40`，引擎处于 `KILL SWITCH ACTIVE` 停止开仓状态。
- **根因**:
  1. `config/settings.py` 在 posix 下误用了 `Path(__file__).resolve().parents[1]`（指向 `quant/` 目录而非项目顶层根目录 `parents[2]`），导致 `PROJECT_ROOT / 'data'` 变为 `/opt/xnlh/quant/data`；
  2. 云端 `/opt/xnlh/quant/data` 作为 Python 模块目录存放了 `stock_perp.db` (183MB)，命中 `_has_valid_db()`，导致 `DATA_ROOT` 被锁定在 `/opt/xnlh/quant/data` 而非真实的 `/opt/xnlh/data`；
  3. `trading/db.py` 内部引入 `config.settings`，导致 `get_db_path('trading_log.db')` 打开了空壳数据库 `/opt/xnlh/quant/data/trading_log.db`；
  4. `health.py` 查询 `trades` 表报 `no such table: trades`，异常分支将标的健康度赋为 0，导致全局 `health_score = 0`，进而触发 `DrawdownMonitor` 熔断；
- **治理与加固**:
  1. `settings.py`：对齐 `paths.py` 的绝对根路径解析（`parents[2]`）；
  2. `trading/db.py`：优先调用 `config.paths.get_db_path()` 作为唯一事实源；
  3. `health.py`：在 `check_alpha_health()` 查询前确保 `CREATE TABLE IF NOT EXISTS trades`，且非结构性异常采用 fail-open（设为 `None` 不拉低全局健康度），防止误触发全局熔断；
  4. 云端清理：删除 `/opt/xnlh/quant/data/trading_log.db` 空壳假库，复位 `shadow_state` 中的熔断闩锁，引擎恢复正常运作。

## 2026-08-30 (路径解析排雷 + 部署体检盲区收口 + 仓库卫生三轮闭环)

### [DEC-20260830-01] 统一路径解析器排雷与部署盲区收口 (2026-08-30)
- **背景与根因**:
  1. `paths.py` 原采用 `elif (QUANT_DIR / 'data').exists():` 粗暴判断目录存在性，在云端 `/opt/xnlh/quant/data/` 存在但主账本在 `/opt/xnlh/data/` 时存在潜在读库漂移风险；
  2. `config/paths.py` 与 `config/settings.py` 此前未纳入 `deploy.py` 增量同步清单与 `healthcheck.py` MD5 巡检，处于“部署无通道、体检无监控”盲区；
  3. `deploy.py` 本地清理了废弃的 `character.webp` 与独立 `snow.js` 后，云端副本未同步，导致 MD5 出现历史遗留漂移。
- **实施对策**:
  1. `paths.py` 与 `settings.py` 统一定义并采用 `_has_valid_db()` 函数：验证目录存在且包含 `st_size > 1024` 的真实 `.db` 文件，彻底杜绝 0 字节空壳假库触发误判；云端精准定位 `/opt/xnlh/data/`，本地精准定位 `quant/data/`；
  2. 将 `config/paths.py` 与 `config/settings.py` 纳入 `deploy.py` 增量同步清单；
  3. 将 `config/paths.py`、`config/settings.py`、`panel.css`、`panel.js` 纳入 `healthcheck.py` PARITY 校验闭环；
  4. 部署 `deploy.py` 与 `config/*` 至云端，消除 MD5 漂移，体检恢复 100% 绿色。

### [DEC] MARKET_TAGS 活台账归位: reports/ → docs/ 顶层 (2026-08-30)
- **归类事故**: 仓库大扫除将 MARKET_TAGS_202608.md 当"历史专题报告"归档进 docs/reports/, 但它是观察期评审点 (09-23/满50笔) 每日要写的活台账, ROADMAP 第41行引用随之断链。
- **纪律沉淀**: 活文档 vs 历史报告的分类标准 = "当前制度是否仍要写它", 不是"它长得像不像报告"。已归位并修引用。

### [DEC] stable-live 分支重钉: 旧时代锚点退役 (2026-08-30, 强推 2cf8e51→efb81e0)
- **发现**: 远程 stable-live 含 2 个 main 没有的提交, 其中 8e8eb26 是 190U 时代风控热修 (kill switch 20%/10%, 扫尾 0.95, 尾仓 2%) — 已被 8/23 用户指令的现行风控体系 (熔断6笔/MDD 10%/日亏5%) 全面取代, 合并即复活旧参数。
- **裁定**: 强推重钉到当前已验证生产态; 锚点语义从"历史快照"改为"当前已验证生产态", 以后全绿验收后可随手前滚。被弃提交永久留档 git 历史可考古 (git show 8e8eb26)。

### [OPS] 仓库卫生三轮闭环: 双 Agent 报告审计实录 (2026-08-30)
- **流程**: 清理 Agent 报告 → 独立 Agent 审计 → 修复 → 验收。三轮共抓出: 报告架构树编造 notifier.py (实为 alert.py)、运维脚本数 13→14、"清理空目录"说辞掩盖 backup/ 整目录删除、MARKET_TAGS 活台账误归档、paths.py 目录存在性判断地雷、config/* 部署无通道盲区。
- **backup/ 裁定**: 确认为旧腾讯云快照 (untracked), 代码在 git、生产数据在阿里云完整 (体检实证), 用户知情确认删除。
- **价值**: 五步核验规程再次实战验证 — "不可照单全收汇报文本"持续必要; 修复方 Agent 已学会主动采纳审计建议并一次闭环 (commit+deploy+push+验收复跑)。

### [OPS] .qoder 退追踪 + git identity 修正 (2026-08-30)
- `.qoder/` 179 个 IDE 生成 wiki 移出仓库 (git rm --cached + gitignore, 本地磁盘保留): 工具生成文档不入库, 防 Agent 误读为项目文档。
- git 提交邮箱 manshanji@example.com (占位) → 用户真实 foxmail (repo+global 双层), 新提交起 GitHub 归属生效; 历史不改写 (filter-repo 高风险零收益, 明确不做)。

## 2026-08-26 ~ 08-29 (选股参数调整 + 迁移 + 面板安全)

### [DEC] 选股海选放宽: strong_pool_size 30 → 50 (2026-08-26, 用户拍板保留)
- **动机**: 首期池标的 30D 期望普遍为负, "开一笔损一笔"; DRAM 类近期爆发黑马被 Top30 海选截断。
- **过程**: 并行代理 commit f8f3a66 (旧哈希 385f2e0) 同时放宽 context_reorder_range 5.0→8.0;
  用户以 A/B 对照回测后拍板保留, 理由="负期望标的被硬门禁挡死, 海选放宽只影响入口宽度"。
- **配套事实**: min_exp_30d≥0 / min_pf_30d≥1.0 / 流动性前 50% 三道一票否决门禁 (c2b8a22) 不变,
  负期望标的仍进不了池; 加宽语义 = 偏向"近期高波动"的进攻性, 代价在 regime 切换周显形 (whipsaw)。

### [DEC] ATR 同档区间锁回: context_reorder_range 8.0 → 5.0 (2026-08-27, cf84bdc)
- 8.0 档下"垃圾小盘股跨档逆袭挤掉稳健龙头"风险暴露, 锁回严格档。
- **终态 = 50 宽海选 + 5.0 严档内重排**: 入口宽、档内纪律严; 已部署云端并经 MD5 核对 (08-27)。

### [DEC] DRAM 手选入池正规化 (2026-08-26 12:47 UTC)
- 用户手动挑选 DRAM 入池, 经当日 v2 轮换管线正式 PRODUCTION 化 (非长期旁路);
  后续轮换由管线自动裁决, 09-08 首次全自动轮换为首个无人工参与的检验点。

### [OPS] 生产环境迁移: 腾讯云 → 阿里云新加坡 (2026-08-29)
- 8.219.7.110 (admin@:2222, UTC, 2C/2G+2G swap, 月成本 ~6 元 vs 腾讯 35 元)。
- 验收全绿: 双服务 active / 核心文件 MD5=本地 / 净值 514.52 迁移零资金事件 / 腾讯旧机断火 (全休眠)。
- 采买的直接动机: 腾讯 961MB 内存长期贴地飞行 + 35 元/月成本; 新机内存翻倍 + 成本 1/6。

### [DEC] terminal 三件套删除 (2026-08-29, 用户下令)
- 删除 `terminal/index.html` + `terminal_server.py` + `run_terminal.bat` (本地只读复盘终端, V26.2.3 起休眠)。
- **动机**: 唯一作战面板已是 :5002, 休眠件零维护价值; 且 V25.7.2 复审证实 terminal_server.py
  6 个 API 中 4 个返回编造数据 (假持仓/假 Sharpe), 留着是误信风险而非资产。
- 云端两台机核查: 腾讯无残留; 阿里云核查因家宽链路干扰暂缓 (deploy.py 从未上传过该文件, 预期无残留)。

### [DEC] 面板解耦: terminal_v6 单文件拆三层 (2026-08-29, 用户验收)
- **痛点**: 2289 行单文件 HTML (CSS/JS/结构混体), 改外观/挪框/加功能需全文件考古。
- **拆法 (机械剪切, 零逻辑变更)**: templates/terminal_v6.html 208 行纯骨架 +
  static/css/panel.css 543 行全部外观 + static/js/panel.js 1538 行全部逻辑 (自带 20+ 分节横幅)。
  模板零 Jinja 表达式是安全前提; Flask 默认 static 目录伺服, app.py 零 API 变更。
- **验收**: 本地 test_client + 云端外网逐字节对照原版 (8974B/28419B/64941B 完全一致), 用户浏览器双面板
  (/ 与临时 /legacy) 对比后拍板; legacy 路由已移除, 原版永远可从 git 历史找回。
- **后续可选**: JS 按 RENDER 分节拆多文件 (需核副作用语句位置), PWA / WebSocket 仍在功能想法区。

### [SEC] 面板 5002 公网开放 + 凭据轮换 (2026-08-29)
- 阿里防火墙放行 5002, 面板公网可达; 旧密码 dongerssxx. 已进 GitHub 历史 = 视为烧毁。
- 新凭据经 .env 覆盖生效 (admin / 见服务器 .env), 旧密码实测 401。
- **遗留**: app.py 硬编码默认凭据应恢复 P0-14 env-only 语义 (env 缺失→503), 代码提交归用户。
- **脚枪登记**: 0111e3a 起 deploy.py --full 会上传本地 trading_log.db 覆盖服务器 —
  **--full 前必须先从服务器拉最新库**。

## 2026-08-25 (V26.4.3: Toast 收益口径修正 + 观察期评审点制度化 + 大扫除)

### [BUG] 面板平仓 Toast 收益与真实账本对不上 (用户肉眼发现, 已修)
- **现象**: 平仓提示框盈亏数字与 Telegram 推送/trades 账本不一致。
- **根因** (三失真叠加): 前端 checkPositionChanges 直接用 position_monitor 浮盈快照 —
  (1) 不含双边手续费; (2) trailing 触发瞬间价格飞驰, 轮询快照价 vs 实际成交价时序滑点;
  (3) 两接口 pnl_pct 口径不同(trades 小数 / monitor 已乘100百分数)。
- **修复** (terminal_v6.html, commit 7a7af0d): 平仓时主动 fetchTrades 取引擎已实现净盈亏
  (含手续费), 新鲜度窗口 15 分钟防历史旧单串台, 浮盈快照降级为兜底;
  node 语法校验 + MD5 同步 + 面板重启生效。
- **价值**: 用户逐笔核对账本肉眼抓到的口径失真 — 三方对齐(TG/面板/账本)是信任基线。

### [DEC] 观察期评审点制度化 + 每日行情标签制度 (ROADMAP Phase A)
- 开闸初期连续震荡市防守性止损引发"策略不稳"体感; 经核验回撤仅占设计预算(MDD)的 9%,
  样本量不足以支撑结论 — 以制度对抗情绪: 2026-09-23 或满50笔先到为准触发正式评审,
  输出三分支(一致进Phase B / 局部偏离立项因子研究 / 系统性不一致暂停排查)。
- 配套 MARKET_TAGS_202608.md 每日行情标签台账(震荡反抽/趋势上行已记),
  因子挖掘方向由失效行情标签靶向决定, 不撒网批量挖(吸取 context_features 5因子仅ATR幸存教训)。

### [OPS] 双端大扫除 + Antigravity 通道核验归档
- 云端 __pycache__ x613 清零, /tmp 历史运维残留清(含账户数据副本躺tmp隐患),
  google-genai 卸载(15M); 本地缓存全清, backup/ 经裁定保留。
- Antigravity Interactions API 通道核验方法论入档(配额计数为铁证/in_progress非完成/
  StepDelta.delta.text 提取/output_text 兜底), AI 研报层经用户裁定裁撤,
  回归引擎原生 23:55 UTC 电报日报。

### [OPS] BarWatch 上线自动化 + 交易模块死码考古
- 自动部署哨兵: 后台盯云端持仓, 空仓双确认(90s间隔两次)即自动 deploy + 重启引擎,
  失败不重试交人工, 最长值守6h — 部署不再依赖人肉等窗口。
- AST import 链扫描(修正包内引用误归外部依赖的解析bug): trading/ 25模块中
  23个入口可达, 孤儿仅2:
  - ws_feed.py (本轮产生, fstream数据面不可达被BarWatch替代) -> 已删除,
    git c5870d7 可随时找回; fstream 对本服务器数据面阻断疑风控/链路QoS,
    若未来解除可从历史恢复即插即用。
  - pool_bridge.py -> 核实为池管理写接口(pool_symbols表唯一写入方),
    strategy_config 读其产出, 非死码保留。
- .env 死配置清理: MiMo LLM 三键(MIMO_API_KEY/BASE_URL/MODEL, 服务已过期)
  连同注释行移除; GOOGLE_API_KEY 前轮已随 Antigravity 裁撤清除。
- 云端 alpha_os_db_pre_tsfix_server.db (383MB tsfix前备份) 待裁定去留。

## 2026-08-25 (V26.4.2: entry_time 修复部署上云 + Antigravity 日报层接入即裁撤 + 双端大扫除)

### [OPS] P1-X entry_time 修复完成部署闭环
- 空仓窗口(持仓=0)执行 deploy.py 增量上传。插曲: deploy 输出被静默吞掉, 经「本地↔云端 MD5 对比 +
  ExecMainStartTimestamp」双证据核查, 文件已传但重启步骤未执行 — 补 systemctl restart 后
  13/13 体检全 PASS, 引擎循环恢复正常。
- **教训**: 长耗时 SSH/deploy 输出被吞 ≠ 未执行。生效判定必须双证据: (1) 关键文件 MD5 一致;
  (2) 服务进程启动时间戳刷新。二者缺一不可。

### [DEC] Antigravity 智能体通道(Google Interactions API)接入即裁撤
- **通道核验方法论**: AI Studio 配额面板计数变化(0/100 -> 6/100)是通道真实性的铁证;
  `status='in_progress'` 只是请求被接受, 不见到完整回复文本与配额跳动不算闭环验证。
- **实测事件形状** (google-genai 2.19.0): 正文增量在 StepDelta.delta.text; 思考块 delta 无 .text
  自然跳过; 完成事件 InteractionCompletedEvent.interaction.output_text 可整段取回(增量缺失时兜底);
  Agent 输出存在非确定性 flake(偶发全部内容留在思考块) — 提取器必须带完成事件兜底。
- **接入**: 外部 Antigravity Agent 重写日报脚本并升级 daily_report.py 确定性指标
  (盈亏比/单笔极值/出场类型分布, 全部带默认值向后兼容旧 JSON) 与 alert.py 发送韧性
  (HTML 解析失败自动纯文本重发); cron 挂载 21:05 UTC。
- **裁撤裁定**: 用户评定 AI 点评层不采用("太low"), 回归引擎原生 send_daily_report
  (23:55 UTC 电报日报)。裁撤动作(commit 0b4bcc9): 删 cron/脚本/GOOGLE_API_KEY
  (key 曾在聊天与外部平台流转, 一并废弃), **保留 daily_report.py/alert.py 确定性增强**。
- **留存价值**: Interactions API 调用范式与事件形状已摸清并存档于本文档;
  未来若需"每周深度复盘自动跑"类多步自主任务, 配额(100/天)与方法随时可用。
- **双 Agent 协作规程**(本次沉淀): 外部 Agent 直接改动生产库后, 必须逐项核验其声明 —
  git commit 实证 / 改动文件 diff 向后兼容审查 / 云端同步 MD5 / 在途修复健在性 /
  服务健康五步, 不可照单全收汇报文本。

### [OPS] 双端大扫除
- 本地: __pycache__ x36 全清; .pytest_cache/.ruff_cache/.mimosa(8.3M)/tmp 实验件清;
  backup/(234M) 经用户裁定保留不动。
- 云端: __pycache__ x613 清零; /tmp 历史运维残留清(旧 db 快照/弃用 OI 单元/yf 实验件/
  xnlh_upload 暂存 — 含账户数据副本躺 tmp 的安全隐患一并消除);
  google-genai 卸载(15M); 服务单元副本确认 /etc 正本后删。

### 附: 当日实盘终态 (2026-08-24)
- 4 笔全平 净 -1.59U: KORU -3.00 / SKHYNIX +1.54 / SAMSUNG +1.95 / AAOI -2.15;
- 权益 524.29 -> 峰值 529.31 -> 收 522.70; 连亏 1/6; 引擎空仓轮询;
- 体检 13/13 PASS x 多轮, 本地↔云端 MD5 持续一致。

## 2026-08-24 (V26.4.1: SAMSUNG entry_time 记账修复(本地就绪待部署) + trailing 双口径核验维持现状)

### [BUG] signal 出场路径 entry_time 被兜底覆盖为出场时刻 (已修, 待部署)
- **现象**: trades 表 SAMSUNG 条目 entry_time == exit_time == 05:00:06, 但 orders 表与
  trade_id 内嵌戳 (`020004`) 自证实际 02:00:07 开仓。trailing_sl 出场三笔均正常, 仅 signal 出场中招。
- **根因**: `_execute_exit` 的 positions 来自 `exchange.get_positions()` (交易所查询不携带 entry_time),
  P1-7 兜底分支直接 `entry_dt = now()`; 而 trailing 出场走 check_exits 的本地持仓结构故无此问题。
- **修复** (engine.py 一处, py_compile 通过): 兜底前先查 event_log 的 position_opened 事件恢复
  真实开仓时刻 (与 _reconcile_fallback_exit 同款模式), 恢复失败才退回 now()。
  云端数据源已验证: SAMSUNG position_opened @ 02:00:11 可正确恢复。
- **部署约束**: 需重启实盘引擎, 按用户指令等待空仓/不开单窗口执行 deploy。

### [DEC] trailing 初始峰值是否含信号bar极值 — 定量核验后维持现状
- **起疑**: AAOI 15:00 开多仅 3分38秒 即被 trailing_sl 扫出 (-1.02%), 疑峰值初始化 bug。
- **机制还原**: 引擎峰值基准 = 开仓时最新**已闭合**bar (14:00 H=111.05, 止损线 109.385);
  触发时 15:00 bar 才走 3 分钟 (其 L=107.47 尚不可见)。当日四笔全部按此机制自洽。
- **弯路警示**: 曾因回测重演 force_close/bars_held=0 推断"两口径不一致构成同源破坏",
  该结论被后续全量实验推翻 — 单笔个例不能外推为系统性偏差。
- **定量实验** (7330 样本 = 5标的 x 30天 x 双方向):
  两口径触发率差仅 3/7330 (0.04%); 同向触发样本出场价差期望 +0.000%
  (P10 -0.89% / P90 +0.99%, 对称无偏); 实盘口径平均早 1 根 bar (~1h) 离场。
- **结论**: 差异本质是出场时机分布不同 (实盘更快落袋/切断), 期望中性, 属设计选择而非缺陷。
  结合"实盘观察期禁动"铁律, 维持现状不统一口径。若未来改判, 修改点在
  engine.py _update_peak_from_1h_bar 的 `new_bars.empty -> tail(1)` 兜底分支。

### 附: 当日实盘复盘 (4 笔全平, 净 -1.59U, 连亏 1/6)
- KORU SHORT 20.30->20.57 trailing -3.00 | SKHYNIX SHORT 1240.89->1230.06 trailing +1.54
- SAMSUNG SHORT 188.67->186.73 signal +1.95 | AAOI LONG 110.29->109.27 trailing -2.15
- 权益轨迹 524.29 (注资) -> 峰值 529.31 -> 收 522.70; 全程引擎/面板 active, 体检 13/13 PASS。

## 2026-08-24 (V26.4: WSL 原生执行基建 + DSH 历史会话无损迁移 + 账户注资开闸)

### 为什么确立 WSL (Ubuntu-24.04) 为唯一执行与命令基准？
- Windows PowerShell / CMD 的引号嵌套转义规则、管道处理机制、路径反斜杠以及 GBK 编码，
  导致开发和 AI Agent 调度命令时频繁触发伪语法错误；且 Windows 多进程缺少 `fork` 支持。
- 确立环境铁律 (写入 CLAUDE.md 与 AGENTS.md): 所有测试、体检、回测与 Python 脚本
  必须在 WSL (Ubuntu-24.04) 原生环境执行 (`wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "..."`)。
- 配套就位: WSL 专属虚拟环境 `~/xnlh-venv` (钉版依赖)、清华源加速、`sudo NOPASSWD` 免密、
  以及极客工具箱 (`uv`, `btop`, `ripgrep`, `fzf`, `tmux`, `build-essential`)。

### 为什么 DSH 历史会话迁移不能直接复制文件？
- DSH 持久化层 (`dsh-session-persistence-jsonl`) 拥有 `assertStoredIdentity` 强校验：
  工作目录编码从 Windows `D:\XNLH` (`--D-XNLH--`) 变为 Linux `/mnt/d/XNLH` (`--mnt-d-XNLH--`)，
  且每个 `session.jsonl.zstd` 的第 0 帧硬编码了 `cwd`。如果未重写 `cwd` 直接移动，
  DSH 会以路径不匹配为由全部按损坏丢弃。
- 处置方案: 编写流式解压/重构脚本，将第 0 帧 `cwd` 映射为 Linux 路径并重新压缩，
  成功恢复 71 个历史会话 (61 个 XNLH + 10 个 dsh)，经官方持久化模块校验 100% 通过。

### 实盘注资与开闸状态
- 2026-08-23 18:56:33 UTC (北京时间 02:56) 账户重新入金 **$524.29 USDT**。
- 引擎 10s 轮询自动捕获资金并退出未注资空转状态，G1-G6 开闸审计与 14 项系统体检全 PASS，
  韩股开盘正常执行双模态信号轮询，系统运行平稳。

## 2026-08-24 (V26.3: 清零时代重置语义 + 部署自动收编)

### 为什么熔断监控要有"时代"概念？
- 账户清零重入金是本项目的真实常态 (已发生一次)。旧时代的 peak_equity 若跨清零存活,
  权益=0 的空转周期会被算成 -100% 回撤当场触发熔断闩锁; 入金后只要资金 < 旧峰值 90%,
  每周期秒触发 + 12h 冷却一过就复发 —— 表现就是"信号出现了但交易所一点动静没有"。
- 语义定为: **权益归零边界 = 新时代**, apply_fresh_start 自动清 peak_equity/连亏计数/
  熔断闩锁; engine 未注资启动时镜像同款守卫。查证当前生产库干净 (peak=0),
  但此雷每次清零都会踩, 属结构性隐患而非当次数据问题。

### 为什么 deploy 放弃手工文件清单？
- FILES 手工清单漏了 drawdown_monitor.py, 导致服务器长期跑旧版监控; 引擎启动时的
  AttributeError 又被通用 except 吞掉, 连带跳过杠杆设置 —— "部署成功但没生效"的完整案例。
- 规则改为: **trading/*.py 运行时 glob 全量收编**, 新增模块自动进部署, 不再依赖人记清单。
  教训: 静默部分部署比不部署更危险, 因为它给出"已同步"的假象。

## 2026-08-24 (terminal 子系统定位: 休眠备件)

### 为什么 terminal 保留但不再投入？
- 用户定性 (2026-08-24): terminal/index.html 是自己写的参考件, 实际体验
  "感觉不是很好用" — 作战场景本来就不需要多少操作, 终端的操作面无真实需求。
- 处置: **保留不删** ("以后万一真的想用"), 定位从"与 :5002 互补的复盘 UI"
  降级为**休眠备件** — 平时零维护、零新功能、不重构; 仅当安全/正确性缺陷
  波及全仓库时顺手修 (V26.2/V26.2.2 的无认证+CORS 通配+虚构数据清理属此类)。
- 对后续代理的纪律: 不主动给 terminal 加功能; 改动仅限修错, 且不得为它
  引入新依赖或新维护面。唯一作战面板 = 云端 :5002。

## 2026-08-23 (V25.5: 三路深审修复批 + max_positions 池驱动)

### 为什么 max_positions 从 2 改成 5？
- 旧值是 SNDK/SPCX 双标的时代遗留。桥接上线后池为 Top5, 韩股窗
  (SAMSUNG/SKHYNIX/KORU) 同窗可出 3 个信号, max_positions=2 会把第 3 个
  **静默 REJECT** — 用户明确指令"有几个信号交易几个"。
- 风险包络不变的数学: weight 语义 = 保证金预算占比, 等权归一后 Σw≡1.0,
  无论并发 2 还是 5, 满池保证金占用都 = 100% 资金 (2x 下名义 ≤2×资金)。
  变化的只是单仓从 75%/25% 变为各 20% — 单标的集中度下降。
- 已知代价 (记录在案): 韩股窗 3 标的高度相关, 同向全接时单时段方向敞口
  最大 60% 预算; 且逐标的盲测未建模组合并发成交的滑点相关性。
  kill switch (10% MDD / 5% 日亏) 为全局包络, 不随本参数变化。
- 参数性质: 组合构建参数, 非 signal 因子参数 — wick/body/SL/TP/trailing/
  hold_hours 冻结值未动, 不触发重验证铁律; 但按纪律留痕于此。

### 为什么连亏熔断从 3 笔改成 6 笔？
- 池驱动并发 (同上条) 后单日最多 5 信号, 正常波动下 3 连亏出现频率显著升高,
  频繁锁机 12h 会错过后续有效信号 — 用户指令放宽到 6。
- 放宽方向的安全性: 全局风险包络不依赖本阈值 — 10% MDD 与 5% 日亏双闸
  独立兜底 (回测冻结口径), 连亏熔断只是第三道行为闸。
- 配套: R-1/R-10 测试更新到新临界态 (5 笔不触发 / 6 笔触发)。
  原"P1-B 未修完前 fallback 亏损不计连亏"的保留意见已被同日 V25.6 取代:
  fallback 对账现以估算净额喂入 record_trade_result, 连亏计数不再有旁路。

### 为什么做三路深审修复批 (16 项)？
- 用户对实盘路径"不放心"。三路独立审查 (数据保鲜/桥接链路/引擎资金安全)
  共确认 20+ 真实缺陷, 共性模式 = **正常路径数学都对, 故障路径没人知道**
  (异常吞掉只 print stdout)。完整清单与处置见 docs/BUG_AUDIT_20260823.md。
- P0 与三条对账 P1 已在 V25.6 收口 (确认链闭环 + 净额口径 + fallback 计数),
  账户空转期即安全修复窗 — 入金前全部归零。

### 为什么成交确认要按 clientOrderId 主动复查？(V25.6)
- 市价单通常瞬时成交, -4116 恢复分支在挂单列表找不到它 ≠ 未成交;
  置 SUBMITTED 又无 exchange_order_id → update_order 前置校验永不通过
  → SL/TP 条件单与 stop 键持久化全跳过, 只能等 300s 巡检按 default_sl=3%
  补挂 — 设计止损 ~0.3%, 2x 下敞口放大 ~10 倍且最长裸奔 5 分钟。
- 双保险: exchange 层置 SUBMITTED 前先查终态 (FILLED 当场迁移闭环) +
  engine 每周期对 submitted_tracker 复查 (closed→finalize / 拒绝→清 pending /
  连续 5 复查周期无终态→cancel+CRITICAL, 开仓通道永不卡死)。

### 为什么面板参数卡要全部动态化？(V25.7)
- 审计发现 api_risk_status 读的是 Flask 进程启动时的全局单例 — 引擎在自己
  进程更新 DB, 面板永远显示旧快照 (熔断阈值改 6 后面板仍显示 3 即实证)。
- 修法: risk_status 每请求新建 DrawdownMonitor 读 shadow_state 引擎落库真相;
  新增 /api/engine_config 读 strategy_config 表 active 行; FROZEN PARAMS 卡
  wick/body/HOLD/SL/trailing/TP/maxpos 全部来自该端点, 无数据回退冻结文案。
- 原则落地: 面板是引擎状态的**视图**, 不是第二份配置 — 视图不允许自持数值。

## 2026-08-22 (V22.1-V22.6: U-1 去重叠 + 架构重建 Phase 1-5 + 一键检验门禁)

### 为什么盲测数字从 +42.08% 改为 +27.57%？
- 旧 rolling_backtest 按全部 eval_date 逐期回测 [T,T+14) 并复利拼接, 但实测评估日间隔
  7/7/2/7/1 天 → 窗口重叠, 同批 bar 收益被重复计入。修复: 贪心间隔过滤
  (min_gap = max(forward_days, rotation_days)), 年化基数改用实际期间均隔。
- 三基线同口径复跑: v2 +27.57% vs momentum +4.66% vs 纯ATR +0.58%。
  旧结论"纯ATR只差2pp、96% alpha 来自 ATR 层"是重叠伪影, 已在 README 重写:
  诚实账本下三层架构对两基线均有真实大幅优势。

### 为什么出场判定抽成 exit_rules.py 纯函数？
- risk.py 的 shadow/real 双分支判定逻辑重复且无法被真测试覆盖。
- 抽出后新套件 test_exit_rules_and_chaos 上线首日即抓出脏 stop_price 崩溃 bug。

### 为什么建 market_store / state.py？
- 五个写入方各自手搓 upsert 曾造成 T/空格时间戳分裂 (ORDER BY 取错最新 bar);
  shadow_state 裸字符串键跨六模块耦合。现写入唯一出口 + 键名唯一注册,
  engine 12 处裸键与三处行情读全部收口。

### 为什么删掉三个旧测试文件？
- chaos(5个假测试: 故障注入后立即复位)/regime(测自身影子闭包)/unification(0用例)
  提供虚假安全感。分别由 test_exit_rules_and_chaos 与 test_signal_unification 取代,
  后者含 presets↔signal_builder 默认值一致性断言与因果性篡改探针。

### 验证基线
- `python quant/scripts/code_check.py` = 一键门禁 (SYNTAX 86文件 / TESTS 61过3诚实skip /
  INTEGRATION 6链路 / DATA 四库完整 / BLIND v2冒烟), 当前 5/5 PASS EXIT=0。
- 集成验证 verify_integration.py 6 链路 PASS (选股池→market_store roundtrip→
  物理同源信号→风控订单→state键值→引擎import)。
- SAMSUNGEM 补入 KR_STOCK_CODES; EOD 按标的时段分判; funding 按方向取号;
  trailing 首根基线锚定入场 bar; master_fetch/data_cleaner fail-closed。

---

## 2026-08-20 (Bug 扫描修复: 25 条逐条验证, 17 误报 + 3 修复)

> 覆盖范围: SLTPEngine / signal_builder / portfolio_engine / market_calendar / data_cleaner / shadow_breakout / alpha_engine / run_dual_shadow
> 方法: 逐条交叉验证源码 → 区分误报/已修/真 bug → 修复并配冒烟测试

### 为什么 take_profit=0 时不再自动生成 fallback TP (Bug 10, High)？
- 旧代码: `if take_profit > 0: ... elif sl_dist > 0: tp_price = entry_price + 2.0 * sl_dist * pos`
- 问题: 研究口径 `take_profit=0` 意为"明确禁用 TP"，但旧代码的 `elif` 分支会自动生成 `2x sl_dist` 的 fallback TP，导致研究场景产生非预期止盈出场
- 修复: 移除 `elif sl_dist > 0` 分支，`take_profit=0` 时 `tp_price=0`（不生成 TP）
- 影响范围: 仅研究场景; v2.0 生产口径 `take_profit=0.15 > 0` 不受影响

### 为什么 signal_builder hold_hours 默认值从 1 改为 3 (Bug 20, Low)？
- 旧值: `hold_hours: int = 1`
- 问题: 所有生产路径 (alpha_engine / shadow_breakout / presets) 均显式传 `hold_hours=3`，但默认值是 1。若新脚本忘记传参，信号持续期会变为 1h 而非 3h
- 修复: 默认值改为 3，与冻结参数口径一致

### 为什么给 presets.py max_hold 参数加注释 (Bug 9, 低影响)？
- 问题: `BREAKOUT_V20` 同时传 `max_hold=3` 和 `bar_hours=1.0` 但不传 `max_hold_hours`，代码走 `else: self.max_hold = max_hold = 3`，行为正确但参数冗余易误读
- 修复: 添加注释说明 `max_hold_hours` 未传是故意的（`max_hold=3 + bar_hours=1.0` 已正确表达 3h）

### 为什么 17 条报告为误报？
核心原因: 报告存在几个系统性理解偏差——
1. **忽略 `action_taken` 门控** (Bug 4/5/6/7/13/14): 代码中每个出场分支执行后都设 `action_taken = True`，后续分支被 `not action_taken` 门控跳过。报告假设多个出场可"同时触发"，但代码设计上它们是互斥的
2. **将安全门误判为 bug** (Bug 1/8): 入场前 `o <= pre_sl` 拦截与实盘 `engine.py:1112-1124` 的 `gap_through_sl` 逻辑物理一致——开盘价已穿过动态 SL 则拒绝入场
3. **混淆不同系统** (Bug 2): `portfolio_engine.py` 是独立的 6H 三标的组合引擎 (HYPE/ZEC/ETH)，与 `dual_mode_1h` 1H 单标的引擎无关
4. **忽略去重逻辑正确性** (Bug 3): `signal_builder.py:35-36` 已按 `ts` 完整去重，不可能有重复 bar
5. **将设计选择误判为 bug** (Bug 11/15/22): `entry_price * (1 - fixed_sl * pos)` 符号数学正确; TP 成交价用开盘价优于 TP 价是正确模拟; `bars_per_year=8760` 在 preset 中显式传入

### 验证基线
- 本地+云端冒烟测试通过: `SLTPEngine(**BREAKOUT_V20)` 20 笔交易, discrepancy=0.11%
- `hold_hours` 默认值 = 3 ✓
- `take_profit=0` 时 0 笔 TP 出场 ✓
- 3 个文件本地/云端 MD5 一致, SCP 同步完成

---

## 2026-08-17 (首盘实战复盘: 币安 TradFi 协议签署 + 5 项实盘热修 + 真实胜率校准)

### 币安 TradFi 协议限制 (-4411)
- 首次市价开仓 SNDK 被币安拒绝 (`-4411 Please sign TradFi-Perps agreement contract fapi`)。
- 解决: 调用 `POST https://fapi.binance.com/fapi/v1/stock/contract` 永久签署合约，打通实盘权限。

### 5 项实盘关键热修 (本地/云端 100% 同步, 47/47 测试通过)
1. `portfolio_manager.py`: 增加已有持仓判定，若当前标的与方向已持有，跳过保证金重复核算，防重入开仓误阻断。
2. `engine.py:1139`: 修复 `ExchangeAdapter` 错误访问 `.positions` 属性导致的未捕获异常。
3. `engine.py:2046`: 循环异常中断时增加 `cancel_all()` 与 `pending_orders.clear()`，防遗留在途挂单死锁下周期。
4. `engine.py:1295`: `SUBMITTED` 状态平滑委托给下一周期真实持仓查询，不盲目标记 REJECTED。
5. `engine.py:598`: 平仓出场失败时增加 `cancel_pending(symbol)`，杜绝孤儿条件挂单残留。

### 真实量化大数定律与胜率认知校准
- 全量 4~8 月回测真实胜率: **SNDK 51.4% (PF 1.67, +52.35%)**, **SPCX 41.2% (PF 1.45, +26.92%)**。
- AI 爆发期 (6~8月) 胜率: **SNDK 65.9% (PF 2.86, +59.43%)**。
- 首日战报: SNDK 损 4.59U, SPCX 损 0.93U，两笔均在 1% 左右被 1.5% 移动止损毫秒级斩断，资金 194.60U，日内回撤 2.70% (在 5% 红线内)，零孤儿单。

## 2026-08-16 (回炉: 陷阱审计 12/12 + 废物归档 106 文件 + 轮动/OOS 两工具)

### 陷阱审计 (test_backtest_traps.py, 12 微场景全过)
- 经典: 前视/同bar双触/跳空/劣价/空头符号/费用足额/重进/超时 — 全部正确
- 新型: trailing 只紧不松/peak 用前闭合bar/双轨收敛 0.027%/无幻影MFE — 全部正确
- 结论: 引擎无陷阱实锤; 非引擎风险 (选择偏差/单 regime/样本内) 由 OOS 门禁覆盖

### 废物归档 (research/archive/20260816_superseded/, git mv 历史保留)
- 5M 时代 9 脚本 + LLM/MIMO 时代 19 脚本 + OI 时代 1 + 调试一次性 11 + 研究目录 13
- research/ 从 49 脚本瘦身到 16 个 v2.0 活跃; 零破坏 (47/47 + 基线逐字节一致)

### 新工具
- research/candidate_screener.py: 冻结信号+置换检验+三档判定 (数字与 8-16 审计逐位复现)
- scripts/oos_parity.py: 实盘 vs 回测反事实 + 30 笔预注册门禁 (GO/STOP/空头预警)

### 工程教训 (第二次入库)
- sqlite3.connect 静默建空壳的陷阱再现: 服务器上残留字面名 `D:\XNLH\...` 的
  0 字节垃圾骗过 os.path.exists → 种子源必须"查表验证"而非"文件存在"

### 验证基线
- 本机 47/47, 服务器 33/33 (3 个测试文件全绿); backtest_top3 基线逐字节一致

## 2026-08-16 (回测系统架构迭代: 5 轮, 死接口清除 + 参数单一事实源)

> 目标: 模块可复用、接口清晰、看架构图知改处。全程以"回测数字字节级不变"为硬门禁。

### 为什么删 run_strategy / run_lifecycle / ic_analysis / __main__ 演示 (迭代2)？
- run_strategy 与 run_lifecycle import 已删除的 strategies.base → 调用即 ModuleNotFoundError;
  ic_analysis 零调用方 (OI 工具); __main__ 演示引用已删的 duckdb 加载器
- 1106 → 917 行 (-189), 引擎仅剩被实际使用的公共 API

### 为什么建 backtest/presets.py (迭代3)？
- v2.0 冻结参数曾在 4 处重复定义 (top3/control_tests/shadow_breakout/scratch) —
  TP 0.99→015 时只改了 2 处的事故重演风险
- presets 零依赖 (不 import trading.*), 回测层与实盘 DB 基础设施解耦
- 3 个活跃消费方改为 import; test_backtest_presets.py 4 项守卫钉死 (P-1~P-4)

### 为什么 __init__.py 用惰性导出 (PEP 562, 迭代4)？
- 急切导入破坏了 `quant.backtest.engine` 根寻径用法 (触发 portfolio_engine 的
  trading.* 依赖链, 而 trading 包内部绝对自导入在根寻径下断裂)
- 惰性导出让三种寻径全部可用: quant/ 寻径包根导入 / 根寻径包根导入 / 根寻径子模块直导
- 已知约定 (文档化): PortfolioBacktestEngine 依赖 trading.strategy_config,
  需要 quant/ 在 sys.path — 本仓库全部入口的既定约定

### 为什么修 run_control_tests.py 的 vision 库守卫 (迭代5)？
- binance_vision_2021_2025.db 在数据大清理时已删, 但 sqlite3.connect 静默创建了
  0 字节空壳 → "文件存在"检查被骗过 → C 段仍崩
- 修复: 删空壳 + 守卫加 getsize>1024; A(MU交叉)/B(同期负对照) 段恢复可用
- 工程教训入库: **对可能不存在的 sqlite 文件, connect 前必须 os.path.exists + 大小检查**

### 验证基线 (架构迭代后)
- 35/35 测试通过 (31 项 + presets 守卫 4 项)
- backtest_top3_1h.py 输出与重构前基线**逐字节一致** (SNDK干净窗 +40.79%/25笔, 组合 +35.03%)
- run_control_tests A/B 段出数, C/D 优雅跳过; 三种 import 寻径全通

## 2026-08-16 (持续迭代体检战役: 4 轮深扫, 9 项修复, 26 项测试)

> 覆盖范围: 全部 trading/ + backtest/ + scripts/ + dashboard/ + run_*.py 逐文件审读;
> 方法: 逐条验证既有声称 → 区分误报/已修/真 bug → 修复并配回归测试 (tests/test_engine_fixes_20260816.py R-1~R-7)

### 为什么对账路径必须补连亏计数 (R-1, P1)？
- 交易所侧 STOP_MARKET 触发的平仓走 `_reconcile_external_exit`，该路径不调用 `record_trade_result`
- 连续 3 次交易所止损——最典型的连亏场景——无法触发连亏熔断 (P0-2 缺口)

### 为什么 equity 表写入要节流 (R-2, P1)？
- run_real interval 300s→10s 后，`sync_dashboard_state` 每周期 INSERT = 8640 行/天 → 300 万行/年
- 修复: DB 落盘 ≥60s 一次；capital 更新不受节流。日损基线/面板粒度不受影响

### 为什么因果性回归测试重写 (test_b11)？
- 旧测试 import OI 时代的 `build_signal` (已改名)，重命名时护栏失效——防前视的自动防线恰是死的
- 重写为标准因果性探针 + 自检断言 (合成数据必须真的出信号，防探针空转假通过)

### 为什么 run_dual_shadow.py 加环境变量硬门？
- 红线 #1 (本机 shadow 会覆盖服务器账本) 原本只靠"记得别跑"——无物理载体
- 未设 `XNLH_ALLOW_LOCAL_SHADOW=1` 时启动即拒

### 为什么 SL 重挂改"先快照后撤" (R-3, P1)？
- 旧 make-before-break: 挂新单后 fetch 列表，用 `algoId != new_id` 排除自己
- Binance 条件单 create 返回 id 与列表 algoId 不保证同格式 → 可能自撤新 SL，仓位裸奔
- 修复: 下单前快照旧单 ID，挂新后只撤快照内的——结构上排除自撤

### 为什么 -4116 要按 clientOrderId 找回 (R-4, P2)？
- 网络超时但交易所已受理时，重试同 clientOrderId 被拒 → 旧逻辑标 REJECTED
- REJECTED 允许下周期新 order.id 重新下单 → 重复开仓风险
- 修复: duplicate 错误按 clientOrderId 找回实际状态，找不到保守置 SUBMITTED 交对账

### 为什么 log_trade 归一化 str entry_time (R-5, P1)？
- 函数为算日桶转换了 str→datetime，但 INSERT 仍调 `.isoformat()` (str 无此方法) → AttributeError → 整笔平仓记录丢失

### 为什么 db_cleanup 从行数裁剪改时间窗 (R-6, P1)？
- 旧"保留最近1000行": 10s 写入节奏下 ≈ 2.8 小时——日损熔断的当日首行基线被裁掉，-5% 日损保护失真
- event_log 1000 行 ≈ 数天，毁故障复盘审计链 (OI 事故教训)
- 修复: 90 天时间窗保留 + 表/列存在守卫 (open_interest 等已删表旧版会崩) + --dry-run 模式

### 为什么 trailing=0 语义对齐 (R-7 衍生, P2)？
- risk.py 两分支中 `trail_pct > 0` 恒真 → trailing=0 退化为"任意回撤出场"的 hairtrigger
- 回测 SLTPEngine 语义是 `trailing_sl > 0` 才启用——隐性回测/实盘分叉
- 修复: 加 `> 0` 守卫。实盘 config 恒为 0.015，行为零变化；同时修正注释残留的"4%"
- R-7 顺带钉死出场语义: SL 先于 trailing (P1-FIX #6 设计)、动态价优先、价格缺失跳过不崩溃

### 记录不改的发现
- 健康分熔断数学上不可达: health 最低扣至 40，熔断条件 < 40 → 永不触发 (仅 DB 异常路径给 0 可触发)。
  属"防误报优先"取向; 真实防线是日损/回撤/连亏三个熔断。按红线 #3 不动风控硬约束，仅记录
- M-3 澄清: 实盘其实有 signal_exit 等价物 (hold 窗结束 FLAT 平仓，与回测同 bar 时点)
- portfolio_engine.py 为 OI 时代三标的 6H 组合回测工具，参数化+有测试，breakout 不依赖，保留

### 为什么修 shadow_breakout 数据更新管道 (迭代8, P1)？
- `update_market_data` 的 DataFrame 带着多余的 `open_time` 列去 to_sql append (8列→7列表)
  → 每次必抛 OperationalError — 本地 Vision 拉数管道实际已断, 此前数据靠其他路径
- 修复: 写库前裁剪列序。修复后实测补齐 8/12-8/15 四天×24根, 零重复

### 为什么 log_trade 的 trade_id 列改写引擎 trade_id (迭代20, P1)？
- 旧版 INSERT 写 `trade.id` (随机 uuid)，而引擎各路径均设置 `trade_record.trade_id = active_id`
  → trades 表与 event_log 表的 trade_id 永不匹配，审计链 join 断裂 (OI 复盘教训)
- 修复: `getattr(trade, 'trade_id', None) or trade.id` — 两表现在可按 trade_id 对账
- R-11 顺带钉死交易所对账幂等 (同 exchange_trade_id 不重复记账)

### 迭代9-20 其他事项
- R-9: EOD 硬清仓测试 (14:30 开仓 → 20:05 无条件平仓, exit_type=timeout)
- R-10: 连亏熔断全周期测试 (2笔不触发 → 3笔触发 → 12h冷却自动复位 → 盈利重置计数)
- R-12: 面板 API 冒烟 (无凭据 503 / 无 Authorization 401 / 带凭据 200 JSON)
- .env.example 创建 (变量清单: 必填 BINANCE_*/TELEGRAM_*, 可选 DASHBOARD_*/路径)
- requirements.txt 钉版重写: 删除无引用的 fastapi/uvicorn, pytest 解注释,
  duckdb 标注为研究专用, ccxt==4.5.51 带升级警示
- generate_living_state.py INITIAL_CAPITAL 547.4 (OI残留) → 1000.0
- 文档-代码一致性机检: SYSTEM_MANUAL 10/10 参数一致, HANDOVER 29 项全部有代码证据,
  ROADMAP 已勾选已完成项 (回测引擎适配 breakout)
- 安全面审计: 日志无密钥泄露 / innerHTML 数据源全为引擎写入 (XSS 低风险) /
  @app.before_request 认证覆盖全部 23 路由 / SQL 全参数化
- 循环 import 检查: 20/20 模块干净
- 已知不改: 16 个文件的未用 import (装饰性, 避免 diff 噪音); LIVING_STATE.md 过期属
  服务器侧任务 (工具需 SSH 生产库)

### 验证基线 (修复后)
- pytest 31/31 通过 (R-1~R-12: 单元+集成+面板冒烟); test_i1_peak_fix 5/5; 全模块 py_compile 通过
- 数据管道修复后本地库补齐至 2026-08-15 23:00 (零重复), 预测力审计数字复核一致
- M-5 关闭证据: TP=15% 口径回测出场统计中 take_profit=0 次 (干净窗口组合 +35%/MDD -4.3%)





### 为什么修 SYMBOL_CONFIG 与交易所过滤器对齐？
- 实测 fapiPublicGetExchangeInfo：SNDKUSDT/SPCXUSDT 均为 stepSize=0.01, minQty=0.01, minNotional=5, tickSize=0.01
- SPCX 曾误配 step_size/min_qty=0.001 → 真实下单必然被交易所拒收
- price_precision 曾配 4，tickSize=0.01 下 SL/TP 挂单 (4位小数) 必拒 → 两标的均改为 2
- 影响文件: strategy_config.py → SYSTEM_MANUAL.md → 本条 (三处同步)

### 为什么修 engine.py balance NameError (P0)？
- f519593 重构移除 run_cycle 局部 balance 变量但保留引用 → 首个非空信号周期必 NameError，引擎活着但永远开不了仓
- 修复: 就地安全获取 free margin，失败退回 capital

### 为什么改 alpha_engine timestamp 语义 (P1)？
- 旧代码传 datetime.now() → engine 迟到入场门 (>65min) bar_age 恒为 0，门禁从未生效
- 修复: timestamp = 信号 bar 闭合时刻 (bar_close_ts = d.index[-1] + 1H)，迟到入场保护真正生效

### 为什么 Telegram 告警必须配置才能注资？
- 排查发现服务器全环境无 TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID，alert.py 静默 return False
- 真实账户下，下单失败/熔断/裸奔补挂等关键告警全部失明 → 列为注资前置条件
- 配置: @XNLH_bot, chat_id=7667731887, 写入 /opt/xnlh/.env
- 验证: curl sendMessage 返回 ok=true，用户确认收到测试消息

### 为什么改 alert.py timeout 文字 + 新增 exit reason？
- 旧代码 timeout 显示 "24H超时强平" — 但 dual_mode_1h 持仓只有 3h，文字误导
- 新增 `eod` (日内硬清仓) 和 `reversal_signal` (反转信号平仓) 两个缺失的 exit reason 映射
- 确保所有出场原因在 Telegram 推送时正确翻译为中文

### 为什么做面板 terminal_v5 → v6 重构？
- v5 问题: pos-container 3列但只有2标的 (第三格空白); dc-count ID 引用错误; 连亏进度条硬编码 0; 缺 -webkit- 前缀
- v6 重构关键改动:
  - 三区制布局: 作战区 (Equity/Position/Risk/Signal) / 交易区 (Trades/Markets) / 系统区 (Session/System/Logs)
  - 市场面板三合一: TICKERS + MARKET RADAR + 1H PRICE TREND → 单一 MARKETS 面板 (价格+涨跌+量能+徽章+sparkline)
  - 真 Tab 切换: 移动端不再锚点跳转，改为 Tab 显隐切换 (战况/交易/日志/系统)
  - Stats Bar: REALIZED PnL → PROFIT FACTOR (总盈利/总亏损)
  - 交易表新增: PNL$ 绝对值 + EXIT 出场原因徽章 (SL/TP/TRL/TMO/EOD/SIG/RISK)
  - Phase Bar 合一: 时段状态 + 倒计时 + 纽约时间合并到顶部
  - 连亏进度条: 按 consecutive_losses/maxCL 动态填充 (v5 硬编码 0)
  - pos-container: 3列 → 2列 (匹配 SNDK+SPCX)
  - dc-count → sys-count ID 修正
  - CSS: -webkit-backdrop-filter / -webkit-user-select 前缀兼容
  - 空态统一: `emptyHTML()` 函数, 所有面板无数据时显示 `◌ 暂无...`
  - 服务灯真实驱动: systemd 状态 + 数据新鲜度 30min 阈值
  - 无障碍: `prefers-reduced-motion` 支持, 触控目标 ≥40px

---

## 2026-08-15 (V19: OI/LLM 全面弃用 + 仓库大清理 + 文档更新)

### 为什么全面弃用 OI 策略 (oiv_chg_6h)？
- 2026-08-14 发现 alpha_os.db 中 K 线数据存在 +8 小时时间戳偏移 (live_data.py 的 pd.to_datetime 未指定 utc=True 导致 UTC+8 服务器时间被当作 UTC 存储)
- 用正确数据重新回测 (2026-01~07, HYPE+ZEC+ETH 等权, RegimeGate 门控): 166 笔, 胜率 40.4%, PF 0.88, 区间复利 -11.32%
- 之前报告的 74.9% 胜率是基于错误时间戳数据的回测结果，不可信
- OI 因子在正确数据上表现不佳，决定全面弃用

### 为什么全面弃用 LLM 交易引擎？
- LLM 实验阶段 (phase0~phase1) 产出了大量 jsonl 结果文件但未能形成稳定可交易的策略
- LLM 推理成本高、延迟大、不可复现，不适合高频交易场景
- 双模态策略基于纯规则 (影线/实体/EMA)，可复现、可回测、低延迟

### 为什么选择双模态 1H 开盘策略？
- 美股开盘时段 (13:00-20:00 UTC) 流动性集中, 信号质量高
- 双模态设计覆盖两种互补形态: 流动性扫荡 (反转) + 放量突破 (趋势)
- 108 组参数稳健性扫描确认平原中心 (hold=3, wick=0.38, body=0.55), 不易过拟合
- MU 交叉验证 + BTC/ETH 五年负对照通过, 证明策略非偶然

### 为什么用动态止损而非固定百分比？
- 双模态信号的入场点不同 (扫荡 vs 突破), 风险结构不同
- 扫荡模式: SL = 极值点 ±0.3% (扫荡失败 = 突破成功, 需快速止损)
- 突破模式: SL = 开盘价 ±0.3% (突破失败 = 回到区间内)
- 固定 3% 后备兜底, 防止动态 SL 失效

### 为什么用日桶去重而非周期去重？
- 双模态信号在 14-16 UTC 窗口内触发, 每日最多一笔有意义
- 日桶粒度比固定小时更灵活 (适应夏/冬令时差异)
- 反转信号豁免去重 (已平旧仓, 必须开新仓)

### 为什么做仓库大清理？
- data/ 目录 50 个文件中 30+ 是 LLM 实验残留, 严重影响可读性
- quant/ 下 12 个废弃模块 (llm/factor_library/features/validation/validators/alpha/alpha_os/engine/ashare 等) 仍在目录中, Agent 每次扫描都误判为"活跃"
- 清理后: data/ 5 个文件, quant/ 6 个活跃目录 + archive/
- 归档不删除: 所有废弃模块移到 quant/archive/20260815_*/ 下, 保留完整历史

---

## 2026-08-15 (双模态 v2.0 账本清零 + 全面适配)

### 为什么旧账本全部归档清零而不是保留？
- OIV 时代账本 (云端 15.9MB: 5.4 万条 equity / 312 信号 / 91 笔) 与双模态 v2.0 的标的、参数、口径完全不同
- shadow 对账要求账本与回测同源同起点: 从 1000 USDT 全新开始, since_date 锁定 08-15
- 归档不清除: `trading_log_oiv_archive_20260815.db` 本地+云端各留一份

### 为什么账本同步放在 cycle_hook 开头 (先同步后拉数)？
- 同步上传的是上一周期已落库的完整状态, 避免读到写一半的账本
- 备份用 sqlite backup API 导出快照 + 云端 mv 原子替换, 面板不会读到截断文件
- 替换后 chown ubuntu + 清 WAL 残留, 否则 dashboard (写 WAL 模式) 读取出错

### 为什么云端采集器宇宙切到 SNDK/SPCX？
- 面板 factors/price_history 读云端 alpha_os.db, 旧宇宙 (BTC/ETH/HYPE/ZEC) 导致 SNDK/SPCX 无行情、bar 显示 "--"
- 云端有直连币安能力, 服务端自采比本地推送更稳 (本地宕机不影响面板行情)

### 为什么 Session 面板做 DST 自适应而入场窗保持冻结 UTC？
- 9:30 ET = 13:30 UTC (夏令时) / 14:30 UTC (冬令时), 硬编码 13:30 冬季会差一小时
- 入场窗 14:00-16:59 UTC 是冻结参数 (回测仅覆盖夏令时数据), 改动需完整重验证
- 显示层动态计算开盘时间 + 冬季加警告提示; 11 月初切换冬令时前需用冬季数据重新评估窗口口径

### 为什么杀掉两个 runner 进程？
- 锁文件机制无法拦截旧版本进程 (无锁代码时代启动的残留), 双实例会重复写账本
- 清零前必须停写, 清零后单实例重启, 锁机制对新版本有效

---

## 2026-08-04 (V14)

### 为什么去重锁移到下单后？
- 之前在下单前保存, 若下单失败则本周期被锁死
- 移到下单成功后, 失败时可自动重试
- 防止 CCXT 瞬时错误导致信号永久遗漏

### 为什么 check_exits 要独立 try/except？
- 之前与信号处理在同一个 try/except 中
- 信号处理异常会导致 TP/SL 不被检查
- 独立隔离确保退出逻辑永远执行

### 为什么 capital_updated 保持每 10 秒记录？
- 用户明确要求随时看到资金变动
- 即使其他日志做了去重优化, 这条保持原频率
- 不要自作主张"优化"用户明确要求的行为

### 为什么 alpha_engine 不做去重？
- 去重的目的是防止同一周期重复开仓
- 但 FLAT (平仓) 信号不能被拦截
- 去重逻辑放在 engine.py 开仓环节, 只拦新开仓

---

## 2026-08-03 (V12-V13)

### 为什么 get_positions 失败返回 None 而非 {}？
- {} 表示"无持仓", None 表示"查询失败"
- 返回 {} 时引擎会认为真的无持仓, 可能误开仓
- 返回 None 时引擎 abort, 保护现有持仓

### 为什么用 max() 恢复 peak_equity？
- 重启时直接赋值会覆盖已恢复的峰值
- max(已恢复值, 当前余额) 确保峰值不被覆盖

### 为什么删除熔断自动复位分支？
- elif 分支允许绕过冷却期直接复位
- 熔断只能通过冷却计时器或手动 reset 复位
- 防止误触发后自动恢复导致连续亏损

### 为什么 sync_dashboard_state 只在 run() 调用？
- 之前 run_cycle() 和 run() 各调一次, 每周期双写
- 统一由 run() 循环调用, 避免重复写入

---

## 2026-07-18 (初始设计)

### 为什么用市价单？
- 宁愿滑点也不要漏信号
- 限价单可能挂不上，错过行情
- 手续费0.07%已计入回测

### 为什么用80/20分位阈值？
- 分位收益开始明显拉开
- 80%以上正收益，20%以下负收益
- 统计显著p<0.001

### 为什么TP=5%？
- Sensitivity测试结果最好
- 邻近参数(4%/6%)都正期望
- 不过拟合

### 为什么SL=5%？
- 与TP对称
- 避免单笔大亏
- 回测验证有效

### 为什么Trail=4%？
- 比SL略小，锁定利润
- 不会过早出场
- 回测验证有效

### 为什么MaxHold=24h？
- 超过24h信号已失效
- 避免持仓过夜风险
- 与因子周期匹配

### 为什么用 Binance 而非 OKX？
- Binance Futures 流动性更好
- API 更稳定, 限流更宽松
- CCXT 支持完善

### 为什么3个标的？
- BTC/HYPE/ZEC都有足够数据
- 分散风险
- 不过多增加复杂度

### 为什么1x杠杆？
- 学生资金有限，风险控制优先
- 回测也是1x
- 先验证再加杠杆

### 为什么Shadow永远不删？
- Real赚钱，Shadow验证
- 任何策略升级Shadow先跑
- 永远不要直接升级Real

### 为什么用全仓模式？
- 简化资金管理
- 避免逐仓爆仓
- 1x杠杆下风险可控

### 为什么用systemd管理服务？
- 自动重启
- 日志管理
- 开机自启

---

## 2026-08-07 (V16)

### 为什么引入 RegimeGate 自动门控？
- 因子 oiv_chg_6h 在去杠杆后市场环境中持续磨损资金
- OI 绝对水位与 IC 负相关(-0.18), 不是有效触发指标
- OI 活跃度(7日|oi_chg|均值)与 IC 正相关(+0.29, p<1e-82), 是真正驱动变量
- P30 活跃度门控回测验证: 胜率从68.7%提升至71.4%, PF从3.0提升至3.1
- 48h 观察期防止阈值边缘反复横跳导致交易不稳定

### 为什么用预测性 IC 而非同期 IC？
- health.py 原用同期 IC, 导致误报 Healthy
- 同期 IC 无法判断因子对未来收益的预测能力
- 改用 36h 前瞻收益的 Spearman 秩相关, 更准确反映因子有效性

---

## 故障复盘台账 (原 INCIDENT_LOG.md)

### [INC-20260804-01] V14: P1-F 去重锁时序问题
- **发生时间**: 2026-08-04
- **严重程度**: 高 (下单失败时锁死本周期)
- **根因**: `last_signal_hour` 在下单前写入 `shadow_state`, 若 CCXT 下单失败, 该周期被锁死无法重试
- **修复**: 将 `last_signal_hour` 保存移到下单成功后

### [INC-20260804-02] V14: P1-C check_exits 异常未隔离
- **发生时间**: 2026-08-04
- **严重程度**: 高 (TP/SL 无人监控)
- **根因**: `check_exits()` 与信号处理在同一个 try/except 中
- **修复**: 为 `check_exits()` 添加独立的 try/except

### [INC-20260803-01] OI 数据单位 Bug
- **发生时间**: 2026-08-03 发现 (自 7/12 起存在)
- **严重程度**: 严重 (因子完全失效)
- **根因**: `live_data.py` 中 Binance API 返回的 `openInterestAmount` 和 `openInterestValue` 字段映射错误
- **修复**: 修正字段映射, 增加 `oi_val<=0` 校验, SQL 修复历史数据

### [INC-20260803-02] P0-CRITICAL: 信号去重拦平仓
- **发生时间**: 2026-08-03
- **严重程度**: 严重 (BTC 多单在 FLAT 信号下不平仓)
- **根因**: `alpha_engine.py` 去重逻辑返回 None, 拦截 FLAT 平仓信号
- **修复**: `alpha_engine.py` 永远返回真实信号, 去重移到 `engine.py` 开仓环节

### [INC-20260725-01] ZEC 信号开仓失败与自动重试
- **发生时间**: 2026-07-25
- **严重程度**: 中 (信号生成成功但建仓遗漏)
- **根因**: CCXT `create_market_order` 瞬时网络波动, 旧版无重试逻辑
- **修复**: `submit_order(order, max_retries=3)` 引入 3 次重试 + 防重复 clientOrderId

### [INC-20260725-02] HYPE 震荡洗盘出场
- **发生时间**: 2026-07-24 ~ 07-25
- **严重程度**: 低 (正常策略行为)
- **分析**: 趋势跟踪策略在横盘无趋势电锯期必须付出的"防守保护费"

## 设计决策

### [DEC-20260808-01] RegimeGate V17 门控最终方案
- **决策时间**: 2026-08-08
- **背景**: 全量回测 1197 笔, 对比不同门控组合的过滤效果
- **关键发现**:
  - OR (7D或30D): 1180/1197 通过, 形同虚设
  - AND (7D且30D): 351/1197 通过, 太严, 砍掉 60% 收益
  - p 值 < 0.1: 28 个样本上很少能过, 过于严格
  - 30D 地板 -0.05: 几乎不拦截任何交易
  - 48h 观察期: 砍掉 56% 剩余收益, 拦掉的全是高质量交易 (PF 6.40)
- **最终决策**: `ic_7d > 0.10 AND activity >= 1.452%`, 无观察期, 无 p 值, 无 30D 地板
- **回测验证**: 513 笔, 胜率 74.9%, PF 4.91, 保留 59% 总收益
- **核心逻辑**: `ic_pass = ic_7d is not None and ic_7d > IC_THRESHOLD`
- **同步**: regime_gate.py / engine.py / oi_monitor.py / SYSTEM_MANUAL.md / CLAUDE.md 已全部同步

### [DEC-20260808-02] engine.py RegimeGate 检查位置修复
- **决策时间**: 2026-08-08
- **背景**: RegimeGate 检查原来在反转平仓之后执行
- **问题**: 不达标的标的先平旧仓 → 门控拦截新仓 → 裸奔 FLAT (无仓位无保护)
- **修复**: RegimeGate 检查移到反转平仓之前 → 不达标标的保持旧仓位, 由 TP/SL/Trail 保护
- **额外**: 信号 DB 日志新增 GATE_BLOCKED 状态, 被拦信号不再误记为 EXECUTED

### [DEC-20260808-03] Universe 替换: BTC → ETH
- **决策时间**: 2026-08-08
- **背景**: BTC 回测 TP 率仅 6.6% (425 笔中只有 28 笔打到 5% 止盈), 平均盈利 0.45%, 波动率不足
- **对比**: ETH 回测 TP 率 18.8%, 平均盈利 0.72%, PF 3.95, 数据 14 个月
- **决策**: 用 ETH 替换 BTC, universe 改为 HYPE + ZEC + ETH, 等权 1/3
- **影响**: strategy_config.py, regime_gate.py, portfolio.py, order_manager.py, monitors.py, health.py, dashboard/app.py, terminal_v6.html, oi_monitor.py, portfolio_engine.py 共 10 个文件

### [DEC-20260904-01] 市场法定休市日历防御门禁 (Market Holiday Guard)
- **决策时间**: 2026-09-04
- **背景**: 下周一（2026-09-07）为美国劳动节（Labor Day），NYSE/NASDAQ 全日休市。加密股票合约在正股休市期间处于流动性真空，缺乏量能与真实定价，容易产生假信号与大滑点。
- **决策**:
  - 创建 `quant/config/market_calendar.py`，内置 2026 年度 NYSE/NASDAQ 及 KRX 全年法定休市日历（零外部网络依赖）；
  - 在 `quant/trading/engine.py` 信号执行链路中接入 `_holiday_blocked`，只拦截新建仓，存量持仓止损/止盈完全放行；
  - 拦截状态标记为 `BLOCKED_HOLIDAY`，保留完整日志审计痕迹。
- **验证**: 101 项单元测试全过，Rust vs Python 100% 逐笔毫厘对齐，滚动盲测基线锁定 +9.07% 完好无损。
- **影响**: `quant/config/market_calendar.py`, `quant/trading/engine.py`, `quant/scripts/deploy.py`, `SYSTEM_MANUAL.md`。

### [DEC-20260904-02] 代码库归档彻底物理清零与 Git 追溯模式固化
- **决策时间**: 2026-09-04
- **背景**: 历史实验模块曾归档于 `quant/archive/`，占用 250MB+ 且包含大量被 `.gitignore` 忽略的文件（`_*.py`、`*.pyc`、废弃测试 `*.db`），导致 IDE 索引污染、代码扫描误判与部署体积膨胀。
- **决策**:
  - 彻底物理抹除工作区 `quant/archive/` 与 `quant/research/archive/`；
  - 历史代码追溯权全面移交 Git commit 历史树，本地工作区保持极简生产结构（仅保留 95 个活跃生产文件）；
  - 部署脚本 `deploy.py` 增量清单改为自动 glob `quant/config/*.py`，消除未来配置模块部署死角。
- **影响**: `CLAUDE.md`, `quant/README.md`, `quant/docs/METHODOLOGY.md`, `quant/docs/SYSTEM_MANUAL.md`。

### [DEC-20260912-01] 14D 生产资产池非轮换周物理冻结与守卫静默机制
- **决策时间**: 2026-09-12
- **背景**: 
  - `quant/universe/run_daily.py` 每周二 12:00 UTC 运行。历史设计中，若处于非轮换周（14 天间隔内），`step4_rotate` 虽跳过轮换逻辑，但状态机 `evaluate_transitions` 内部仍可能因评分变动触发 `SHADOW → PRODUCTION` 晋升或 `PRODUCTION → DECAY` 降级；
  - 随后盲跑 `step45_bridge` 会将变化后的 4 标的或 6 标的强写进生产表，导致池成员偏离 5 且破坏 20% 等权；
  - 轮换守卫 `_server_rotation_guard.py` 在非轮换周因未见当日 `last_bridge_ok` 标记，会发出假告警并阻断运维透明度。
- **决策**:
  - `quant/universe/registry.py:evaluate_transitions(allow_rotation=False)` 时严格拦截 `SHADOW → PRODUCTION` 与 `PRODUCTION → DECAY`，非轮换周生产池成员数物理锁死；
  - `quant/universe/run_daily.py:step4_rotate` 返回布尔值 `due`；非轮换周主流程跳过 `step45_bridge` 且不盖章；
  - `quant/scripts/_server_rotation_guard.py` 读取 `kv.last_rotation_date`，若 `elapsed < 14`，直接判定为设计预期的冻结周，exit 0 静默退出，不重启引擎且不推 Telegram 误报警。
- **验证**: 单元测试 `test_rotation_freeze.py` 3/3 PASS；全量门禁 7/7 PASS；云端体检 13/13 PASS。
- **影响**: `quant/universe/registry.py`, `quant/universe/run_daily.py`, `quant/scripts/_server_rotation_guard.py`, `quant/scripts/deploy.py`。

### [DEC-20260912-02] 硬止盈阈值由 15% 收敛至 8% (Take Profit Optimization)
- **决策时间**: 2026-09-12 (用户指令)
- **背景**:
  - 系统核心出场依赖 Plan C（+1.5% 激活保本单到 +0.2%，配合 1.5% Trailing 移动止损）与 3 小时持仓超时（`hold_hours=3`）；
  - 在 3 小时持仓约束下，正股合约极端拉升打到 15% 硬止盈的概率极低（历史 138 笔真实交易中触发 0 次，几乎沦为休眠逻辑）；
  - 调紧至 8% 能够更有效捕获单针极速拉升并及时锁定超额收益。
- **决策**:
  - `quant/trading/strategy_config.py` 与 `quant/backtest/presets.py` 统一将 `take_profit` 由 0.15 (15%) 改为 0.08 (8%)；
  - 风控与引擎内部 fallback 默认值同步收敛至 0.08；
  - `param_audit.py` 门禁与 Rust 双引擎（`sltp-engine`, `portfolio-engine`）及对账体系同步更新至 0.08。
- **实证核验**:
  - 在 Hyperliquid 真实 1H 历史行情盲测中，8% 止盈对历史 138 笔交易 0 负面拦截，累计收益（+20.54%）与最大回撤（-8.66%）原值零漂移；
  - `code_check.py` 7/7 PASS（26 项参数 100% 对齐，179 单测全绿）；
  - 周一全链路实测 `test_monday_signal_order.py` 12/12 PASS，交易所止盈单精确生成为 `entry * 1.08`。
- **影响**: `quant/trading/strategy_config.py`, `quant/backtest/presets.py`, `quant/trading/risk.py`, `quant/trading/engine.py`, `quant/scripts/param_audit.py`, `quant-rs`, 关联测试文件。

### [DEC-20260912-03] Hyperliquid 真实手续费率核实与全端统一 (T-26 闭环)
- **决策时间**: 2026-09-12 (用户实证注入)
- **背景**:
  - 用户确认 Hyperliquid 账户绑定邀请码享受 4% 手续费减免，真实费率为 Taker 0.0086%（0.000086），Maker 0.0029%（0.000029）；
  - 历史代码中存在三处口径打架：`quant/hl/broker.py` 默认写为 0.00045/0.00015，`submit_order` 内部写死 `0.00035`，选股与回测基线写为 0.009%/0.0015%。
- **决策**:
  - `quant/hl/broker.py`: 默认 `fee_taker = 0.000086`，`fee_maker = 0.000029`；`submit_order` 剔除硬编码 `0.00035`，全部改用 `self.fee_taker` 动态计费；
  - `quant/universe/rolling_engine.py`: 选股回测参数统一对齐为 `fee_taker: 0.000086`, `fee_maker: 0.000029`；
  - `quant/scripts/backtest_hl_baseline.py`: 基准回测函数同步更新为 `fee_taker=0.000086`, `fee_maker=0.000029`；
  - `test_hyperliquid_broker.py`: 回归单测核销 0.00035 旧硬编码，按 0.000086 严格断言。
- **实证核验**:
  - `backtest_hl_baseline.py`: 收益由 +21.16% 修正至 +21.21%（$500 → $606.04），回撤 -8.62%，138 笔交易全样本无前视验证；
  - `code_check.py`: 7/7 PASS（179 项单测全绿）；
  - 周一全链路实测 `test_monday_signal_order.py`: 12/12 PASS。
- **影响**: `quant/hl/broker.py`, `quant/universe/rolling_engine.py`, `quant/scripts/backtest_hl_baseline.py`, `quant/tests/test_hyperliquid_broker.py`, `quant/docs/TASK_BOARD.md`.

## 2026-09-13 (全仓生产审计闭环、高频采集上线与韩国交易新规裁决)

### [DEC-20260913-01] 高频市场数据采集器 (xnlh-market-collector) 轻量化改造与 14 天 TTL 滚动归档
- **决策时间**: 2026-09-13
- **背景**:
  - 历史期权数据采集器曾因未压缩写入与多合约并发导致云端磁盘打满崩溃；
  - 探索高频做市与跨市场毫秒级套利需积累美股/韩股在真实交易时段（In-Session）的 L2 深度与点差分布（TWAS），周末假盘点差无参考价值。
- **决策**:
  - 重构 `quant/scripts/market_collector.py`：仅轮询 Top 20 活跃标的（4 韩股 + 16 美股），采用 RFC 1952 追加式 Gzip 分片流按小时写入，内置 14 天滚动 TTL 自动清理，物理隔离主撮合引擎；
  - 云端托管为 systemd 服务 `xnlh-market-collector.service`，内存限额 256MB（实测约 72MB）；
  - 交付本地一键同步与聚合脚本 `quant/scripts/sync_market_data.py`，rsync 增量拉取后按 1 分钟窗口聚合入库本地 `market_summary.db`，精确标记 `in_sess` 交易时段。
- **影响**: `quant/scripts/market_collector.py`, `quant/scripts/sync_market_data.py`, `quant/scripts/deploy.py`, `.gitignore`。

### [DEC-20260913-02] 韩国交易所 2026-09-14 交易时间新规影响核定与实盘零调整裁决
- **决策时间**: 2026-09-13
- **背景**:
  - 韩国交易所（KRX）自 2026-09-14 起延长盘后时段至 16:00-20:00 KST 并采用连续撮合；
  - 需评估对现役韩股标的（SAMSUNG, DRAM 等）开盘双模态策略及实盘引擎的影响。
- **决策**:
  - 裁定实盘策略与撮合引擎维持 100% 物理冻结，不做任何参数与代码修改；
  - **核心依据**: 现货常规开盘交易时段（09:00-15:30 KST = 00:00-06:30 UTC）完全未变。现役策略为开盘动量策略（入场窗 10:00-12:00 KST，持仓上限 3 根 1H bar，15:00 KST 触发 EOD 硬清仓），在盘后时段开启前早已全额平仓空仓；盘后现货延长交易反而改善 Hyperliquid 对应永续合约在傍晚的流动性与点差稳定性。
- **影响**: 实盘代码与配置 0 变动。

### [DEC-20260913-03] Astra 风险审查修复批部署上线与周一开盘代码冻结裁决
- **决策时间**: 2026-09-13
- **背景**:
  - 完成系统全流程白盒审计后，Astra 交付针对 T-39~T-53、R02、R06 的整改代码（HL真实资金费入账、平仓幂等键保护、出场定因区分 BE/SL、下单量相对容差、参数哈希覆盖、Rust 面包度快照解耦与面板公网 Basic Auth）；
  - 离线审查随后探针发现极端异常边界（E01/E02/E03）与投研统计口径缺陷（R01~R07）。
- **决策**:
  - Astra 修复批（commit `05e0dae`）经本地单测 184 passed 全绿、7/7 code_check 校验后，于 18:38 UTC 通过 `deploy.py` 全量部署上线，完成云端冷备（`/opt/xnlh_backup_20260913_183622.tar.gz`，375MB），`xnlh-real` 与 `xnlh-dashboard` active (running)，云端体检 12/13 PASS；
  - 严格恪守周一开盘代码冻结铁律：生产撮合、风控与执行逻辑全量冻结，不因开盘前夜的非阻塞缺陷临时改动实盘状态；
  - 探针缺陷规范立项：E01~E03 立项为 `[T-55]`（定档 09-19~20 周末 T-16 批次集中攻坚），R01~R07 立项为 `[T-56]`（归入离线投研课题治理），面板增强立项为 `[T-54]`。
- **影响**: `quant/docs/TASK_BOARD.md`, `quant/docs/STATUS.md`, `quant/docs/DECISIONS.md`。

### [DEC-20260917-01] Rust 生产引擎全量接管、双轨事件驱动与 HIP-2 xyz DEX 协议击穿裁决
- **决策时间**: 2026-09-17
- **背景**:
  - 原 Python 生产执行脚本（`run_real.py`）依赖 2 秒 `time.sleep(2)` 轮询 REST 查价并做风控判定，延迟高达 2000ms 级别，且面临网络阻塞；
  - 生产执行端正式由 Rust 单二进制（`quant-rs/bins/xnlh-real`）全量接管，需实现出场亚毫秒级低延迟与高可靠；
  - 实测排查发现重大协议断链：实盘池中 5 标的全部为 TradFi 股票永续合约，在 Hyperliquid 协议层归属于 `xyz` DEX。Hyperliquid 默认订阅只推送 DEX 0（原生加密货币），官方 `hyperliquid_rust_sdk-0.6.0` 内部未支持多 DEX，导致股票合约行情漏推、出场逻辑降级。
- **决策**:
  1. **架构双轨化**: `xnlh-real` 彻底剔除主循环阻塞 sleep，重构为 `tokio::select!` 双轨事件驱动（轨一：整点定时驱动 K 线保鲜、数据入库、因子打分与入场判定；轨二：长连接 WebSocket mids 变动瞬时触发 `evaluate_exits_fast`，持仓内存缓存读写锁隔离，出场判定延迟压至微秒级）；
  2. **协议层多 DEX 穿透**: 底层 `hl-client` 引入 `tokio-tungstenite`，原生长连接并行订阅 `{"type": "allMids"}` 与 `{"type": "allMids", "dex": "xyz"}`，并在内存构建别名归一化映射（如 `xyz:SMSN` <-> `SAMSUNG`），REST 兜底接口同步合流两区资产；元数据层启动合并 122 个 HIP-2 资产，杜绝下单/杠杆异常；
  3. **生产交付与前端对齐**: 编译 Release 产物替换云端 `/opt/xnlh/bin/xnlh-real`（内存 22MB，CPU 0.1%）；`terminal_v6.html` 静态资源强制增加缓存击穿版本戳（`20260917_live_xyz`），前端直连 WS 与后端推流同步接入 `dex="xyz"`。
- **影响**: `quant-rs/bins/xnlh-real`, `quant-rs/crates/hl-client`, `quant/dashboard/app.py`, `quant/dashboard/templates/terminal_v6.html`, `quant/docs/`。

### [DEC-20260917-02] xnlh-ops 运维工具链 Rust 收敛与双端对账门禁裁决 (PLAN-RUST-CONV-001 Phase 1)

- **决策时间**: 2026-09-17 (UTC)
- **背景**:
  - Python 生产执行已由 `xnlh-real` 全量接管 (DEC-20260917-01)，但运维层（面包度门禁/数据保鲜/心跳巡检/对账）仍散落 Python 脚本，按 PLAN-RUST-CONV-001 执行 Rust 收敛；
  - 云端 4 条 Python cron（run_daily / rotation_guard / check_breadth / heartbeat_real）待分批接管，切换前提 = 双端影子 ≥7 天零偏差。
- **决策**:
  1. **四件套同源移植**: `xnlh-ops` 落地 `breadth`/`refresh`/`heartbeat`/`reconcile` 四子命令，权威契约逐一锚定 Python 源文件行号（`check_breadth.py` / `data_refresh.py L361-490`+`feed_watch.py` 五重 K 线校验 / `heartbeat_real.py` / compare_trades 语义），注入式单测 23/23；
  2. **验收门禁化**: `verify_ops_parity.py` 固化双端对账并入 `code_check.py` 第 10 项 OPS_PARITY（9/9→10/10）；验收中发现 refresh 子门禁仅查表行数（假门禁），裁决修复为"能力+schema 快速检查（高频链）+ `--refresh-full` 双库复制并行拉新双向 EXCEPT 专项门禁（低频/切换前）"双层结构 — **门禁宣称 100% 必须有真实对账背书，禁止用存在性检查冒充同源性证明**；
  3. **切换纪律**: cron 暂不切换（deploy.py 装配段保持 Python = 影子期正确状态）；`--refresh-full` 通过 + 云端影子 ≥7 天零偏差后方可按 SOP 分批切换（先 breadth 后 heartbeat，间隔 ≥3 天，避开 14:00-16:00 UTC 入场窗与周二守卫窗）；
  4. **Phase 2 超范围交付处理**: AssetScore v2 + registry 状态机 Rust 移植落地但**未接 cron、未进生产链路**，标记 `[PARTIAL]` 待专项深审（Layer 逐行对照 + 滚动回测对账），禁止未验收直接启用。
- **验收记录**: P1-2~P1-6 有条件通过；xnlh-real 既有审计修复（parse_exit_fill / SL-Guard / breaker 冷却清零 / 整点自愈）100% 保全（17/17）；三件收口项（假门禁修复 / T-76~T-78 文档补记 / deploy_rust_binary.py 提交）当日闭环。
- **影响**: `quant-rs/bins/xnlh-ops/`, `quant-rs/crates/universe-engine/`, `quant/scripts/verify_ops_parity.py`, `quant/scripts/code_check.py`, `quant/scripts/healthcheck.py`, `quant/scripts/deploy_rust_binary.py`, `quant/docs/`。

### [DEC-20260919-01] 失效模式审计闭环与系统自愈体系建立（含 429 限流事故复盘）

- **决策时间**: 2026-09-19 (UTC)
- **背景**:
  - 生产暴露"仓位没有管理"现象：持仓平掉后交易所仍挂止损单（用户手动撤过）、面板看不到持仓/止损价/决策/收益；
  - 既有排查按"功能模块"进行，无法回答"还有什么会让我不放心"，改用**失效模式**视角逐项读代码验证：每个"什么情况会让钱消失"都必须有结论与代码依据。
- **决策**:
  1. **孤儿止损单三道防线**: 源头 `closed_this_cycle` 不补挂 + `cancel_stale_sl_orders` 挂新单前按交易所实况清残留（不再依赖本地 `sl_cloid` 键）+ 崩溃残留反向清扫 2 轮确认；
  2. **止损滑点缓冲**: 交易所 SL 的 `limit_px` 语义是**成交滑点上限**而非委托价，必须留 2% 劣价空间，否则跳空急杀时被 IOC 杀单、仓位裸奔（对齐 Python `broker.py:689` T-23 补丁）；
  3. **fail-closed**: `get_positions` 单 DEX 查询失败是降级返回而非抛错，此时持仓视图不完整 → 新增 `positions_degraded` 标志，为 true 时**拒绝开仓**（避免 `MAX_POSITIONS` 与 `is_held` 判断失准导致超额开仓）；
  4. **可观测性补齐**: 新增 `xnlh-ops doctor`（每小时交叉体检）/ `fills`（每日成交对账）/ `report`（每日交易报告），均接 Telegram，有问题才推送；
  5. **证据链补齐**: 事件日志 5 个关键节点（此前 **Rust 引擎从未写过 `event_log`**，表里行全为 Python 遗留）+ 信号决策快照表 `signal_context`。
- **事故与教训**:
  - 本轮**引入一次 429 限流事故**: `get_positions` 的 DEX 数由硬编码 2 个改为动态解析 10 个，主循环 1s → 660 次/分钟；
  - 后果不止日志报错：xyz 查询失败 = 引擎看不见持仓（股票标的全在 xyz），且 429 退避重试形成"失败→重试→更多请求"雪崩；
  - **裁决：凡改 API 调用数量，必须先算 QPS。** 编译器能挡类型错误，挡不住"设计意图"层面的错误。
- **验收**: 24 单测全绿（新增 `sl_limit_px` 断言与键名/清理测试）；云端 `doctor` 0 问题；三服务 active；429/失败/panic 归零；13 笔提交全部推送。
- **未验证**: 止损滑点缓冲与挂前清残留两条路径需**下次开仓**才走真实交易所往返（空仓时 `arm_exchange_sl` 不执行）。
- **影响**: `quant-rs/crates/hl-client/`, `quant-rs/bins/xnlh-real/`, `quant-rs/bins/xnlh-ops/`, `quant/dashboard/app.py`, `quant/scripts/deploy_rust_binary.py`, `quant/docs/`。

### [DEC-20260919-02] 幽灵持仓根治：消费者侧时效窗口 → 引擎侧空仓快照

- **决策时间**: 2026-09-19 (UTC)
- **背景**:
  - 引擎原逻辑 `if !snapshots.is_empty()` 才写 `position_snapshots`，**空仓时干脆不写** → `MAX(ts)` 停在有仓的最后一批 → 所有用 `MAX(ts)` 取"最新持仓"的消费者都会读到**已平仓的持仓**（幽灵持仓）；
  - 该缺陷今日在三处复发：面板 `engine_positions()`、部署脚本 `[3/5]` 持仓校验、日报 `run_report`；
  - 此前处置为**消费者侧加 5 分钟时效窗口**（超 5 分钟没更新即视为空仓）—— 能止血，但**平仓后要等 5 分钟才显示空仓**，且把"判断有无持仓"的责任推给了消费者。
- **裁决**: **治标方案不作为最终形态。** 判断"有没有持仓"是引擎的职责，不该让消费者去猜。改为引擎侧把事实写清楚：
  1. 空仓时写 `symbol=__FLAT__ size=0` 的快照（随 `record_equity` 30 秒节流）；
  2. **平仓成功瞬间补写一条**，不等节流 —— 保证 1 秒内反映；
  3. 新增 `idx_ps_ts` 索引（原表无索引，持续写入会让 `MAX(ts)` 退化为全表扫描）。
- **效果**: `MAX(ts)` 与当前时间差由 **14 小时 → 7 秒**；平仓后 1 秒内面板/日报反映空仓。5 分钟时效窗口**保留**，但语义退化为纯粹的**引擎停摆检测**（正常情况永不触发）。
- **纪律（修正）**: 新加 `position_snapshots` 读取方时仍需带时效窗口 —— 它的语义是"引擎是否还在写"，不是"持仓是否为零"。
- **影响**: `quant-rs/bins/xnlh-real/src/engine.rs`, `quant-rs/bins/xnlh-real/src/db.rs`, `quant/docs/TASK_BOARD.md`。

### [DEC-20260919-03] 选股链路归属 Python —— Rust rotate 撤出生产 cron (已于 2026-09-25 被 [DEC-20260925-02] 废止取代)

- **决策时间**: 2026-09-19 (UTC)
- **背景**: Rust 选股收敛（PLAN-RUST-CONV-001 Phase 2）已把 `xnlh-ops rotate` 接入云端 cron，但 2026-09-19 深度审计发现**两侧选池标准根本不等价**:
  - **Rust = 纯排名制**: `eligible` 只过滤 DECAY/QUARANTINE 状态，然后 `take(production_pool_size)`；降级也只看"是否跌出 Top5"。
  - **Python = 绝对门槛制**（`config.py:54 GATES`）: QUALIFIED→SHADOW 需 `final_score ≥ 50` 连续 2 次；SHADOW→PRODUCTION 需 `≥ 65` 连续 3 次 + 无重大 decay；PRODUCTION→DECAY 需 `< 45` 连续 2 次 **且** 30D+60D 双恶化。
  - **后果**: 负期望标的只要 L_score 相对靠前就**永远赖在 PRODUCTION**。实测池内 `KORU`（`EXP30D = -1.00%`, `final_score = 12.9`）与 `SAMSUNG`（`-0.10%`, `19.7`）按 Python 门槛早该降级，却被 Rust 的排名制留在池中 → **持续贡献负收益**。
- **为何不直接对齐门槛**: `final_score = quality_score × confidence`，而 `confidence` 因"交易数不足"打 **0.6 折** → 全宇宙最高 `final_score` 仅 **49.8**，**够不着 65 的晋升门槛**。严格对齐会让目标池萎缩至空，而空池触发引擎 `fail-closed` 拒绝启动（`pool.load_symbols` 显式 Err）。
- **决策**:
  1. **选股整条链路（数据管线 + 状态机 + 写池）全部由 Python `run_daily` 承担**，crontab 恢复完整调用（去掉本轮临时加的 `--data-only`）；
  2. **`xnlh-ops rotate` 从云端 cron 撤下**（二进制保留，不再进生产链路）；
  3. 本轮为 Rust 补的 `sync_pool_symbols`（写池）与 `run_daily --data-only` **保留但不使用** —— 若将来重启 Rust 选股收敛，这两块是已完成的地基；
  4. 引擎侧**池子热更新**（每整点检测 `fresh_pool != active_pool`）保持，Python 写完池后引擎自动装载，无需重启。
- **边界**: 选股属**研究/决策**性质，不碰交易执行 —— 与 AGENTS.md「Python 限研究、只读监控、同源验证」的定位一致；Rust 仍独占**交易执行 + 运维工具**。
- **后效与废止**: 本决策所记录的“两侧选池标准不等价”技术断链已于 2026-09-20 由 `bc5e542`、`28712d1`、`85e2683`、`10b18c5` 等一系列提交完成同源闭环，并在 2026-09-25 经由现役实况核验 100% 逐字吻合，本决策正式被 **[DEC-20260925-02]** 废止与取代。
- **影响**: `quant/universe/run_daily.py`, 云端 crontab, `quant-rs/bins/xnlh-ops/src/main.rs`（保留备用）, `quant/docs/TASK_BOARD.md`。

### [DEC-20260925-01] 止损硬上限（3% fixed_sl）回测与实盘 100% 同源对齐

- **决策时间**: 2026-09-25 (UTC)
- **背景**:
  - 2026-09-24 ARM 空单中，由于突破 K 线实体跌幅 3.48%，Mode B 计算的结构止损（319.867）距入场价达 3.91%；
  - 实盘引擎（`xnlh-real`）此前依据 T-75 规范引入 `effective_sl_pct = min(FIXED_SL (3.0%), structural_sl)` 硬截断保护，挂单价 317.062 被日内反抽刺穿出局（-3.02%）；而回测引擎（Python 与 Rust 双端）此前动态止损初始化只取原始结构止损，导致认知与实盘产生出场规则撕裂。
- **实证核验**:
  - 7 周期（142 笔）全历史回测样本实测：加入 3% 截断后，开启面包度门禁（breadth_gate=True）收益从 +23.05% 提升至 +25.31% (+2.26%)，最大回撤由 -8.38% 显著压缩至 -5.66% (+2.72%)，夏普比率由 4.88 升至 5.67。证明 3% 截断长期能有效抑制单笔肥尾深度亏损风险（无门禁下收益亦由 +15.60% 增至 +16.93%）。
  - 大实体过滤实测否定：若在开仓前过滤结构止损 > 3% 的大阴大阳线，收益会由 +23.05% 暴跌至 -1.93%（顺风主升浪严重依赖放量大实体驱动，绝对不可一刀切过滤）。
- **落地实施**:
  1. **回测对齐**: Python `quant/backtest/engine.py` 与 Rust `quant-rs/crates/sltp-engine/src/lib.rs` 均在动态止损初始化时增加 `fixed_sl` 截断（取更紧者），确保历史回测逻辑与实盘 100% 同源；
  2. **预警提示**: Rust 实盘引擎 `fmt_entry_alert` 在止损命中 3% 截断时自动标注 `[3%上限截断]`；
  3. **前端显示**: 面板 `panel.js` 补齐 `exchange_sl` 映射，杜绝出场原因降级为 `--`；
  4. **同源对账**: `compare_rust_py.py` 验证 0 discrepancies，系统门禁 `code_check.py` 13/13 PASS。
- **影响**: `quant/backtest/engine.py`, `quant-rs/crates/sltp-engine/src/lib.rs`, `quant-rs/bins/xnlh-real/src/engine.rs`, `quant/dashboard/static/js/panel.js`。

### [DEC-20260925-02] Rust 选股全链 100% 同源闭环 —— 废除 DEC-20260919-03 不等价判定，备战下周二接管资产池轮换

- **决策时间**: 2026-09-25 (UTC)
- **背景**:
  - 早前 `DEC-20260919-03` 因两侧参数不一致（权重、阈值、缺少小样本豁免）而将 `xnlh-ops rotate` 撤出生产 cron，暂由 Python 兜底；
  - 随后在 2026-09-20，经由提交 `0c6d57d`、`75f7785`、`930f6ba`、`94c502c`、`2a81118`、`85e2683`、`bc5e542`、`28712d1`、`10b18c5` 等一系列工作，Rust 选股引擎已完整实现 AssetScore v2 三层体系（长期 6 因子、近期健康 4 门禁含 T-74 样本不足豁免、ATR 链式重排、No-Trade 截断）与七态慢速状态机，并通过 `xnlh-ops rotate --full` 串联起 5 步全量数据管线（refresh → evaluate → score → features → rotate → sync_pool_symbols）。
- **实证核验**:
  - **最新实盘日对比 (2026-09-25)**:
    - Python `compute_asset_scores` 选出的 Top 5：`XYZ-SNDK` (91.2), `XYZ-SMSN` (90.3), `XYZ-NBIS` (88.1), `XYZ-KORU` (86.9), `XYZ-ORCL` (83.7)；
    - Rust `xnlh-ops rotate` 选出的 Top 5：`XYZ-SNDK`, `XYZ-SMSN`, `XYZ-NBIS`, `XYZ-KORU`, `XYZ-ORCL`；
    - 标的名单、排名次序、状态机换防动作（ARM 降级至 SHADOW、ORCL 晋升至 PRODUCTION）与收敛裁决 **100% 逐字吻合**。
  - **历史滚动对账验证**: `compare_rolling_rust_py.py` 全历史 7/7 周期收益 diff 0.0000%，交易笔数 100% 吻合。
- **决策**:
  1. **废止 DEC-20260919-03 中关于“两端不等价”的过时判定**，确认 Rust 选股引擎具备生产级准确度与完整自洽能力；
  2. **消除代码层人工防守锁**: 将 `xnlh-ops rotate` 中针对旧认识加设的 `--allow-deprecated-algo` 统一理顺为标准的 `--write` 旗标（与 `breadth --write` 规范对齐）；
  3. **下周二（2026-09-29 12:15 UTC）资产池轮换正式由纯 Rust `xnlh-ops rotate --full --write` 接管**，全面闭环“纯 Rust 生产执行与运维闭环”最后一块拼图。
- **影响**: `quant/docs/DECISIONS.md`, `quant/docs/TASK_BOARD.md`, `quant/docs/STATUS.md`, `CLAUDE.md`, `AGENTS.md`, `quant-rs/bins/xnlh-ops/src/main.rs`。



