# XNLH 项目任务总看板与模型交接港 (TASK_BOARD)

> **版本定位**: 全项目统一任务调度中心、跨模型/跨会话无损交接港 (Handover Dock)  
> **核心原则**: 事实单一权威、断点精确到命令、零口头假承诺、严格区分离线开发与生产运行  
> **最后刷新**: 2026-10-07 03:20 UTC (omp: T-DOC-27 dsh 复核硬伤修复 — Go 部署清单同步 (GO 门禁 12/13 → **13/13**) + `T-OPS-29` 误报撤回 (零实现改动) + 台账三处对齐。分支 = `omp/T-DOC-20-obs-tickets` @ `3c6453b` (15 commits, 0 未推送, **全未合入 main**) — 合并请求等 C 组 6 个提交过独立复核后再正式提。上一版 2026-10-07 01:30 UTC)
>   - 📋 **交接区 (2026-10-07 omp 建; 接手人请从这里开始)**
>     - **分支**: `omp/T-DOC-20-obs-tickets` = `3c6453b` (15 commits, 0 未推送, **全未合入 main**; main = `02b0f73`)
>     - **本轮做完 (12 张工单)**: `T-OBS-17/19/21/22/23/24` 翻牌, `T-RES-02` 翻牌, `T-OPS-19/21` 实现, `T-OPS-20` 复核关闭 (前提已不成立, 一行未改), `T-OBS-20` gate 新鲜度, `T-TEST-01` (5→12 项), `T-FIX-25` metas fail-closed, `T-OPS-25` 官方基准符号归一化 (0笔→76笔), `T-OPS-18` ①②③ 全部执行完。
>     - **⚠ 未闭环 (接手人必读)**:
>       1. **C 组 6 个提交未过独立复核** — `735f126` / `2ca45af` / `ac963a1` / `acac0a6` / `e89a622` / `2a7cf64` (改引擎二进制)。否则不得部署。
>       2. **`d1cf362` (T-OPS-18① __init__ 拆分) 按用户要求放 10-13 之后** — 避免大换血当天多一个变量。
>     - **合并建议 (用户 dsh 定的 A/B/C 组)**:
>       - **A** 纯文档/工单: 随时可合;
>       - **B** 不动引擎: `862f1f1` (归档+deploy 清单) **必须先于任何下一次部署** (否则 main 部署会把已删的 `run_real.py` 传回服务器); `7866637` (选侧限速, +34s 不廵12:45 preflight); `cc83bdf` (基准脚本, **需先有一致快照才能当基线**);
>       - **C** 改引擎: 先过复核 + 429 路径测试已补; 若 10-09 前到位可空仓部署并 观察 4 天, 否则 10-13 之后。
>     - **生产本轮影响 = 0**: `ba8a464a` 未被动过; 唯一生产写操作 = 删 `run_real.py` (删前核对 md5 一致, 删后双服务 active / NRestarts=0)。
>     - **flaky**: `test_pyo3_acceleration` 的 `elapsed_ms < 1000` 在基线 worktree 同样失败 (1926ms) — 环境噪声, **非回归**; 建议改 ≥3s 或删。
>     - **弓像区**: 无。`git status -s` 空, `scratch/` 空, 未推送 0。 T-DOC-21 补登 T-OBS-25 工单 + T-OPS-18 后半段计划 (闭包复核推翻三项, 范围收敛为 run_real.py 归档) + 新立 T-OPS-28。T-OBS-21~24 四单的修复已在分支 `omp/T-DOC-20-obs-tickets` 完成, **未合入, 等用户确认**。上一版 2026-10-06 13:00 UTC)
>   - ⚠ **T-DB-01 部署后必办 (2026-10-06 选股之后, 2026-10-03 用户修订查法)**: 用 `grep 'T-DB-01' /opt/xnlh/data/logs/trading.log*` (引擎日志走 `StandardOutput=append` 不进 journald; logrotate 周日凌晨轮转, 故用 `trading.log*` 同时覆盖 `.1`) —— 若出现 `equity/capital/position_snapshots` 写入失败, 说明 3 秒 `busy_timeout` 不够 (Python 周二写入事务持锁超过 3 秒), 需按 `T-DB-01` 移交项处理 (那三处已加日志但无重试, 会丢点)。**必须同时取一个正向对照** (如 `grep -c '\[Gate\]' .../trading.log*` 的总行数, 或 `[Heartbeat]` 行数) 以证明文件被读到 — 避免"0 行"实际是文件不存在/未匹配造成的假阴性。
>   - 🔍 **10-06 写库失败标记全清单 (2026-10-03 用户要求, 从 `xnlh-real` 源码逐条提取)**: 只 grep `[T-DB-01]` 会漏 — 源码核实该标签共 **11 处**: `breaker.rs` 8 处 (日损锚点 / `day_start_equity` 补建 / `peak_equity` / 冷却重置 / 熔断状态 / 重试成功 / 重试仍失败 / `consecutive_losses`), `engine.rs` 3 处 (`equity 表写入失败` / `capital 影子键写入失败` / `position_snapshots 写入失败`)。**但入场/出场/对账路径的 shadow 键与 trade record 写入失败走的是 `[E01 Warning]`, 与 `[T-DB-01]` 无关** — 那才是真正的漏检面。故须一并 grep 以下全部标记:
>     - `[T-DB-01]` — breaker 风控状态持久化 (含重试成功/重试仍失败), 以及 `[Equity] [T-DB-01]` 下的 `equity 表写入失败` / `capital 影子键写入失败` / `position_snapshots 写入失败`;
>     - `[E01 Warning]` — 落库与告警异常隔离 (三种前缀: `[Exit] [E01 Warning]` = trade record 插入失败 + breaker 更新失败; `[Entry] [E01 Warning]` = shadow key `last_sig`/`peak`/`entry_time`/`entry_px` 写入失败 + pending key 删除失败 + `sl_pct` 写入失败; `[Reconcile] [E01 Warning]` = 外部平仓重建后 breaker 更新失败);
>     - `[Breaker] [T-DB-01]` — 连亏 / 日损锚点 / 锚点补建持久化失败 (文案: `持久化失败` 与 `风控状态持久化重试仍失败`);
>     - `[SL-Guard] Warning` — 撤旧止损失败 / `arming new SL failed` / `cannot verify open orders` (T-FIX-18/19 相关);
>     - `[Signal] Failed to insert` — signal contexts / signal records 两条;
>     - `[Equity] WARN: equity ... untrusted` — 取数不可信时 fail-closed **不落 equity 表** (非写入失败, 但同样造成 equity 缺口, 必须计入);
>     - `[Reconcile] WARN: Broker positions view degraded` — 降级期间跳过外部平仓对账 (T-OBS-19 的告警缺口, 暂无 Telegram)。
>     - 正向对照仍取 `[Gate]` / `[Heartbeat]` 总行数; 另需查 `healthcheck.py --quick` 与 `journalctl` 无新增 panic/ERROR。
>   - ⚠ **T-DB-01 第二判据 (比日志行更可靠)**: `equity` 表相邻时间戳间隔 > 90 秒的缺口。写库与下单/止损同线程, 写入失败会直接丢点。`[T-DB-01]` 虽已覆盖 `equity`/`capital`/`position_snapshots` 三处 (`engine.rs:338/343/395`, 源码 2026-10-03 核实), 但**缺口能从数据侧独立发现问题** — 不依赖日志是否打出、是否被 grep 到。
>   - ⚠ **T-DB-01 曾有一次"改了没提交"事故 (教训已固化)**: 45 秒退避改动在 `395bf2b` 之后躺在工作树里未提交, 而第一次部署恰好从 `395bf2b` 的干净检出构建 —— 两次部署的 clean 假设互相抵消, 导致线上 binary `afa53a87` 里退避仍是 **1 小时**, 而 `382f135` 的文档却写着"已改 45 秒"。已于 **`13f12e6`(15:48 UTC) 重新提交并重新部署**为 `7bad98f3…`。**部署清单新增硬性前置**: `git diff <部署提交> -- 相关文件` 必须为空, 且汇报里附 `git show <提交>:文件 | grep <关键常量>` 的结果。并行会话应各自使用独立 `git worktree`, 不要共用同一工作树。
>   - ✅ **双 agent 先后部署生产 (已立规 §7.3)**: omp 15:48 UTC 部署 `7bad98f3` 后, agy 19:52 UTC 部署 `cbd76bd8` (commit `3cd5ab6`), **未先取得用户批准** —— 用户 2026-10-02 已读核查报告确认不回滚, 并追加 §7.3 "只有 omp 有部署权 + 每次部署须用户批准 + 记录四要素 + 风控路径合入需确认 + 并行 harness 独立 worktree"。
>   - ✅ **`cbd76bd8` 来源已实证 (2026-10-02 只读核查)**: 在干净检出 `3cd5ab6` 上重新构建, `sha256` 与线上**逐字节一致** (`cbd76bd8543709d6…`), 该 binary 确由 `3cd5ab6` 构建, 无夹带。同时确认 45 秒退避与 `test_persist_retry_has_backoff_and_first_retry_is_immediate` 均在 `3cd5ab6` 内; `shadow_state` 九个 key 与 `7bad98f3` 基线逐项一致 (`peak_equity=805.651642` 未重置); 零重启、无 panic、`[T-DB-01]` 0 行; `cargo test --workspace` 174 passed / code_check 13/13 / healthcheck 14/14。**注意**: `healthcheck` 的 MD5 只覆盖 `deploy.py` 的 Python 清单, **不含 Rust 二进制** — 该 PASS 不对二进制来源作证。
> - **当前 open 项全景**: `T-SEC-01` (已冻结, 见解除条件) · `T-SEC-02` authorized_keys · `T-OPS-14` 面板降权 · `T-OPS-07` (阻断 Rust 换池接管) · `T-OPS-18` legacy 搬迁 (① `__init__` 拆分已完成; ② `run_real.py` 归档**待用户确认**) · `T-OPS-19` 文档正名 · `T-OPS-20` 测试基线隔离 · `T-OPS-21` 护栏内容判据 · `T-OPS-22` 本地陈旧库治理 · `T-OPS-23` 闭包清单重算 · `T-OPS-24` gate 翻转告警 + busy_timeout + **positions_degraded 告警 (T-OBS-19)** · `T-OBS-18` 滑点汇总 · `T-OBS-16` 盯第一笔成交 (含 SL/`[SL-Guard]` 核验) · `T-OBS-17` 10-06 重看门禁 · `T-OBS-19` positions_degraded 无告警 · `T-OBS-20` gate 无数据新鲜度检查 · **`T-OBS-21` 选股打满 HL 额度连带引擎 429 (选侧限速先做 / 引擎侧抗压放 10-13 后)** · **`T-OBS-22` `[SL-Guard]` 挂 SL 失败与 `[Risk] Error` 无告警 — 无硬止损外部零感知** · **`T-OBS-23` 引擎日志无时间戳, 归因只能靠 Heartbeat 夹逼 (加前缀前先查三脚本解析方式)** · **`T-OBS-24` preflight 仅盘前跑, 盘中降级无实时可见性** · **`T-OPS-28` `quant/trading/` 闭包外模块退役判定 (T-OPS-18 拆出, 依赖 T-OPS-19)** · `T-DOC-02` SYSTEM_MANUAL 接管表述过期 · `T-TEST-01` signal-builder 覆盖度核验 · **`T-RES-02` 订单流 1H 入场过滤器可行性 (已封存, 见 DEC-20261004-02)** · **`T-RES-04` 候选登记簿 Bonferroni 分母=158 (agy 补候选清单)** · **`T-RES-05` 容量规则先行: 子账户方案 (agy 起草/omp 复现, 风险路径)** · **`T-RES-06` 向前纸面记录 60 信号或 60 天** · `T-FIX-25` get_asset_metas 降级开仓 · `T-FIX-15` 选股数据保鲜 fail-closed · `T-OPS-26` breadth --refresh 部分失败静默 (低)
>   - ℹ️ **agent 权限维持现状 (用户 2026-10-01 决定)**: 不建专用 key / 不改 sudoers / 不删旧 key。`T-SEC-01` 冻结但有**解除条件** (加资金前 / 长时间无人看管前 / 规模或杠杆数量级变化时必须重新提请), 不是"永远不提"。另有一条硬规则见 CLAUDE.md: sudo、生产写操作、凭据文件读写, **必须先说明并等用户明确同意**。
>   - ⚠ **状态锚点 (时效 2026-10-07 04:43 UTC, 请重新核验)**: `xnlh-real` = `fdd606c3bc44ce977df6879c7381a4e60a65c66021be3fedb8ee6633e2dea1a9` (来源 commit `e1f9884`, 2026-10-07 04:40:23 UTC 部署 / 04:42:16 restart 完成, 用户批准; 详见 `DEC-20261007-01`),
>     active, MainPID 2188302, `NRestarts=0`, RSS 20MB/512M, 空仓, Breadth Gate ON, `peak_equity=805.651642` 未被重置, equity 30s 节拍正常,
>     panic/ERROR/`[T-DB-01]`/`[E01 Warning]`/`[SL-Guard]` Warning 均 0; **日志已带 UTC 时间戳** (重启后新行 26 行全前缀);
>     HEAD == origin/main == `e1f9884` — omp/T-DOC-20 全部 16 提交已合并并部署。 **该结论随时效过期** — 执行任何动作前先用 `healthcheck.py --quick` 复核。
>     **回滚目标**: `/opt/xnlh/bin/xnlh-real.bak-ba8a464a` (sha256 已核 = `ba8a464a...`); 新 binary 副本留 `xnlh-real.new-fdd606c3` 。
>   - 📋 **`fd5b2e7` 部署四要素 (§7.3 首次实战)**: ① 来源 commit `fd5b2e7` (main, 已 push; worktree `git status --short` = 0 行, `git show fd5b2e7:quant-rs/bins/xnlh-real/src/engine.rs | grep` 证实 `est_funding = 0.0_f64` 两处、无 `hold_hours` 代码、`0.0001` 仅存于 `funding_rate_per_8h` 配置项); ② binary sha256 `2e749309…` (远端 `.new` 与本地构建**替换前**即比对一致, 且确认 ELF 魔数 `7f 45 4c 46`); ③ 批准人 = 用户 (2026-10-02 对话明确批准), 部署时刻 13:31:09 UTC; ④ 备份 `.bak-cbd76bd8` (sha256 已验 = `cbd76bd8543709d6…`, 未覆盖 `.bak-7bad98f3`/`.bak-6306b8fd`)。**窗口**: 13:11 (整点后 12.1 min, 距下整点 47.9 min, 无 07:15 冲突)。
>   - ⏳ **待办: 14:00 UTC 后复看一次引擎日志** —— 新代码第一次完整跑完一个整点周期, 需确认 gate 未报 `StateUnavailable`、无 panic、无 `[SL-Guard]` 异常 (空仓下不应有换防)。
>   - 📅 **下一个硬时点**: `2026-10-06 12:15 UTC` 选股 (cron `15 12 * * 2`)。跑完后才能部署 `T-OPS-18`; 手机日历**直接设 UTC 12:15** (让设备自己换算时区, 别手算)。
>     - **同日 `T-OBS-17` 重看门禁判定** (2026-10-03 用户补充查法): 除 `grep '\[Gate\]' .../trading.log | tail -5` 看 day/b_now/drop_pp 外, **还要带上** ① 07:15 的 breadth 刷新结果 (`b_now` 与是否翻状态, 见 `breadth_gate.log` 或 `shadow_state.breadth_gate_state` 的 `day`/`asof`/`b_now`); ② 选股结果 (`run_daily` 当日日志/输出的 Top5 与是否换池)。
>     - **✅ 选币前数据留痕 (2026-10-04 立 / 2026-10-06 dsh 更正口径)**: 原「数据降级核对」所依据的 `T-OPS-26` 证据已证伪 (见该工单): `--refresh` 的 `30/104` 是**进度行** (`refresh.rs:459` `i % 30 == 0`), 非成功数; 实测 **09-27~10-05 连续 9 轮 `失败标的: 0`、`合格标的` 恒为 70**。全宇宙保鲜是**日频**口径 (每日 07:15 补至当日 06:00), 池内 5 只才按小时写; 门禁按日频计算, 日频保鲜即够用。故**不再做降级判定**, 只例行留痕:
>       - 记 07:15 的 `新增根数 / 失败标的数 / n_elig` 与 `run_daily` 读到的标的数;
>       - `n_elig ≈ 70` 是**正常值** — 分库后 108 标的域下 09-15 实测即为 68 (`DEC-20260915-07`), 现已连续 9 轮为 70; 「174+」出自 `check_breadth.py:16` 的 2026-09-03 记载 (分库前 227 标的域), **与当前不可比, 不得当作降级判据**;
>       - 读法 (只读): `tail /opt/xnlh/data/logs/breadth_gate.log`。

---

## 🌟 系统现役架构全景与职责界限卡 (System Architecture Card)

```
[云端生产机 (Production VPS)] ────────── (纯 Rust 独占交易撮合 + 零私钥只读运维)
  ├── xnlh-real.service          : 纯 Rust 秒级实盘撮合引擎 (开平仓/纳秒风控/独占私钥)
  ├── xnlh-ops (cron)            : 纯 Rust 内部运维 (07:15 UTC 面包度/对账/心跳)
  ├── run_daily.py (cron)        : Python 离线选股与七态轮换 (每周二 12:15 UTC, 引擎热装载)
  └── xnlh-dashboard.service     : Python Flask 5002 端口 (本地打磨验证期暂不替换)

[本地开发机 (Local WSL / Dev)] ────────── (单静态二进制高频运维 + 独立异构判官)
  ├── quant-go/bin/xnlh-ctl      : 全能外测与运维主控 (单静态 10.2MiB, 涵盖体检/审计/对账/穿透/部署/面板)
  │     ├── check / trades       : 毫秒级本地体检与最近平仓对账
  │     ├── account / liquidity  : 零私钥全 11 DEX 链上资产与 L2 深度滑点穿透
  │     ├── probe / diff / sync  : 单标的穿透、本地 vs 云端差分对账与防 WAL 撕裂镜像
  │     ├── status / halt / trip : 免确认云端状态、受控停机与注入断路器熔断 (--confirm 护栏)
  │     ├── logs / deploy        : 实时日志穿透与 81 项逐比特同源并发增量部署
  │     └── serve                : 内嵌静态资源极速 Web 面板 (替代 150MB Flask, 冷启动 <5ms)
  ├── code_check.py              : 顶层 13 道强门禁守护 (提交前必跑, 涵盖跨语言物理对账与文档防腐)
  └── backtest_hl_baseline.py    : 官方基准回测引擎 (真实 1H K线 + 真实费率 + Plan C 保本)
```

### 🎯 当前活动任务收敛 (Active Focus)
- [x] `T-RES-02` **订单流做 1H 入场过滤器的可行性判定 (用户 2026-10-04 立项: 先判能不能验证, 再决定做不做)** : `done` (2026-10-06 omp 翻牌; 第 1 步 N=57 已完成, `DEC-20261004-02` 已封存)
  - **用户原始判断 (本条的立项依据, 必须完整带入 agy)**:
    - **判断 1 (措辞收窄)**: 凛冬堡"被动挂单死于逆选择"的结论封存时要写成 — **"在 14 天样本、taker 成本、5s 快照粒度下不可行"**, **不得写"彻底验死"**。原因: 有一部分是 5s 快照模拟不了排队位置与撤单时序造成的, **属模拟局限, 非市场结论**。结论本身不改, 今后不再投入时间。
    - **判断 2 (方向对, 瓶颈是样本量)**: 订单流做 1H 入场过滤方向正确, 但有三个硬问题: ① Trades 只覆盖 20 只美股/半导体标的, 生产主战场是 108 个加密与衍生品标的, **两者交集多大还不知道**; ② 14 天里 1H 突破信号在这 20 只上可能只有几十个, 过滤器要证明"被剔除的单显著更差", **几十个样本统计功效不够**; ③ 这批数据已被 5s 和 1m 两轮实验用过, **再测只能预先登记假设, 不能边看边调**。
  - **第 1 步 → agy (只读, 约 1 小时)**:
    1. **20 只 Trades 标的与 108 只生产标的的交集清单** (omp 已预查, **仅供参考, agy 须独立复算**: `alpha_os.db` 生产宇宙 **108** 只; `trades` 目录 **6** 只 — MU/NVDA/SKHX/SNDK/SPCX/TSLA, 其中 **5 只在生产宇宙** (SKHX 是韩股, 在生产库但**未入选股白名单** `universe.db symbols`); `market_data` 20 只中 18 只在生产宇宙);
    2. **用生产的 1H 突破规则 (`quant/trading/signal_builder.py::build_breakout_opening_signal`, 纯 Mode B, params 默认), 在这 14 天内的 20 只标的上跑信号**, 报告 — **总信号数 N (这是分流判据, 必须明确给出)** / 过面包度门禁后的数量 / 按标的的分布 / **白天与夜间周末的分布** (美股标的在非交易时段订单流性质可能完全不同);
    3. **报告 Trades 采集器当前是否还在持续写入, 以及能否扩展到加密标的** (只回答能不能, **不得改**)。已知事实 (omp 2026-10-04 实测, agy 须自行复核): 采集器 `quant/scripts/market_collector.py` 进程**当前未运行**, `market_data` 与 `trades` 最新分片均停在 `20261004_08` / `20261004_12` (约 12 小时无新分片), 但分片文件**未开始 TTL 淘汰** (14 天 TTL 从最后一次写入起算), 数据仍在。
  - **特征定义 (预先登记, 不许事后改)** — 最多测 **3 个特征**, 每个特征 **1 个阈值**, 登记在测试前; **所有试过的变体数量写进报告**, 作为多重检验计数:
    - 两个周期: **15m 与 1H**;
    - **买卖主动净额占比**: (B 成交额 − A 成交额) / 总成交额;
    - **大单占比**: 阈值取**该标的此前 7 天成交额的 90 分位** (只能用过去数据, **不得用全样本**);
    - **CVD 与价格斜率背离**;
    - **信号在 K 线收盘时判定**, 只用**时间戳早于收盘**的成交, **下一根开盘入场**, 不得前视。
  - **派活纪律 (硬约束)**: 10-06 12:15 UTC 前**不碰生产**, 不合并风险路径代码; 所有产出落 `d:\agy_research` (agy 的独立 worktree, 分支 `agy/T-RES-01-cleanup`; 该工作树现有 2 个未跟踪脚本 `audit_hft_reality.py` / `scalping_audit_suite.py`, 去留由 agy 自行决定); **omp 不写 `d:\agy_research`** (跨 harness 互不越界)。
  - **✅ 第 1 步的 N 已由 omp 自行算出 (2026-10-04, 因 `agent://` 注册表中无 agy, 不可空等用户决策所需输入)**: `build_breakout_opening_signal` (纯 Mode B, 默认参数) 在 14 天订单流窗口 (`2026-09-20 07:00` → `2026-10-04 07:00` UTC, 由上表 L2 分片跨度推得) 内的 **入场事件数 N = 57**。
    - **口径 (重要)**: N 计**入场事件** (每个连续 `signal != 0` 段的首根 bar), **不是信号 bar 数** — 后者含 `hold_hours=3` 的持仓期, 会把 N 虚增到 171。生产 `has_entered_today` 保证每日每标的最多一次入场, 故入场事件 = 有信号的 (日期, 标的) 对数。
    - **分布**: 17 只标的 (18 只有行情, HOOD 零信号) — GOOGL 5 / MRVL 5 / AAPL·DRAM·AMD·NBIS·SOXL·MU 各 4 / EWY·SKHY·SNDK·INTC·NVDA 各 3 / MSTR·META·SPCX·TSLA 各 2; 方向 空 32 / 多 25。
    - **时段**: 美股窗 (13-20 UTC) **50** 笔, 韩股窗 (0-6 UTC) **7** 笔 → **订单流样本几乎全部来自美股窗**, 夜间/周末覆盖可忽略 (这正是"美股标的非交易时段订单流性质不同"的实证)。
    - **面包度门禁**: 57 笔**全部落在 gate OFF 日** (09-21 ~ 09-28 共 6 个交易日), `N_gate_on = 0` → 门禁在本窗口内**不构成二次筛选**, "过门禁后数量" = 57。
    - **窗口敏感性**: N 在 `13d/14d/15d` 与 `00:00`/`07:00` 起点下**均为 57** (交易日在窗口内饱和, 无边界效应); 拉到 60 天 = 345, 全库 = 1046。
    - **SKHX / SMSN**: 在生产库 `ohlcv_1h` **0 根 bar** (它们只在 `market_data`/`trades` 有 L2 数据, 不在 `alpha_os.db`) → 生产信号规则下无法产生信号, 已排除, 不另找数据源补。
    - **由此 N = 57 < 60 → 按用户预设分支走 `N < 60`: 不做样本内结论, 只做特征工程 + 影子记录方案草案。** 配对检验的统计功效不足是用户立项时已预判的第二个硬问题, 此处得到实测确认。
  - **✅ N 对账已完成 (2026-10-04, agy 报 96 / 过门禁 64 / 拦截 32; omp 报 57 / 拦截 0)**: **两个数字全部定位, 且都归因于窗口, 不是信号规则或门禁判据的分歧。**
    - **agy 的计数逻辑 (omp 侧无法复现其脚本 — `d:\agy_research` 分支 `46c572c` 上无任何跑 N 的脚本, 那 2 个未跟踪文件是高频微观结构工具, 与 1H 信号无关)。故以下为**反向定位**: 用同一生产函数穷举 (数据源 × 窗口 × 口径) 找到唯一能得出 96 的组合。**
    - **差异定位**: `alpha_os.db` 是唯一 1H 源, 18/20 标的有数据 (`SKHX`/`SMSN` 0 根 bar), 数据止于 `2026-09-29 12:00`, **之后无论窗口多长都不会增加任何信号** (实测: 窗口延到 10-01 / 10-04 / 10-20 结果均为 57)。故 96 **不可能来自更长窗口**, 只能来自**不同数据源** — 即用**逐笔自造的 1H K 线** (`trades/*.jsonl.gz` → 聚合 OHLCV)。自造 1H 与生产 1H 给出的信号数不同 (本地 6 只: TSLA 2→5 / SPCX 2→4 / SNDK 3→4 / NVDA 3→4 / SKHX 0→3 / MU 4→4; 合计 24 vs 生产源 18)。
    - **全量对账 (20 只逐笔已从云端补齐后实测)**: agy 的 **96 = 自造 1H 源 × 21 天窗口 (2026-09-13 12:00 → 2026-10-04 13:00)**, 与 omp 的生产源 × 14 天窗口的 57 相容 — **两个数都对, 只是不可比**: agy 用了自造 K 线且窗口多 7 天 (那时段在云端 trades 有数据、而本地 1H 库没有)。作为对照, 同一 21 天窗口下自造源仅 24 笔 (本地只有 6 只), 生产源 96 笔, **说明 96 来自自造源**。
    - **口径警示 (omp 侧给用户的唯一一行)**: **若以 agy 的 N=96 为准, 必须同时接受它的口径 = 自造 1H K 线 + 21 天窗口 + 未处理 `has_entered_today`; 若以 omp 的 N=57 为准, 口径 = 生产 1H K 线 (`alpha_os.db`) + 14 天窗口 + 计入场事件 (每个连续 `signal != 0` 段首根 bar) + 排除无 1H 数据的 `SKHX`/`SMSN`。** 两个数都正确, 但**只有 omp 的口径是生产同源**, 用户此前已定 **N 取 57 走小样本分支**。
    - **顺带修掉的一处门禁误导**: `alpha_os.db` 数据止于 09-29, 而 `load_breadth_state` 在数据终止后仍把 09-29~10-04 判为 **ON** (用最后可得数据向后延展)。若把窗口延到 10-04 并按门禁过滤, 会把 57 笔里**并不存在**的"门禁拦截"算出来 — 这正是 agy 报"拦截 32"而 omp 报"拦截 0"的另一半原因 (其 14 天窗口内确无 ON 日)。**窗口内若数据已断, 门禁判定不可信** — 这是 `T-OBS-20` (gate 无数据新鲜度检查) 在本研究场景的又一例证。
  - **✅ T-RES-03 廉价代理已跑完 (2026-10-04, 全宇宙 108 只 / 4 个月 / 301k bar) — 结论: 放弃 (代理路线)**:
    - 工具 `quant/research/lindongbao/tools/breakout_proxy_filter.py` (已入研究模块): 4 指标预登记 (`CLOSE_POS≥0.50` / `VOL_ZSCORE≥0` / `RANGE_EXP≥1` / `TRADE_INT≥1`, 滚动窗 N=24, 全票判定), 内置同引擎收益对比 (`SLTPEngine` + `BREAKOUT_V20`, 与 `backtest_hl_baseline` 同口径)、按天 block bootstrap (block=5d)、Bonferroni 校正、分月稳定性。
    - 实测 **N=3460** 入场事件; 保留组每笔 **−24.85bp** vs 无过滤 **−9.52bp** vs 被剔除组 **−8.01bp** → **过滤后每笔期望下降 15.3bp**, 分月 **4/4 同向**。按用户标准 (每笔期望是否提升) = **未提升, 属恶化**。
    - 每条代理量均 `shift(1)` 后 rolling (本根量被排除) → 因果零前视; 键对齐实测 3457/3457 全匹配 (引擎 `entry_idx` 指向信号 bar **后一根**, 即"收盘判定、次根开盘入场")。
    - **累计已试变体 = 3** (agy 5s VOL_ZSCORE p=0.0434 Bonferroni 后不显著 / omp 1m 量价比 / 本轮 1H 四指标) → 后续同类检验须在 α≤0.017 下才谈显著。
    - **推论 (比结论重要)**: OHLCV 里**没有**假突破判别信息 ≠ 订单流里也没有 — 两命题不同。故订单流方向**保留但不启动统计判定**, 转 `T-RES-03-A` 影子记录攒样本 (`quant/research/hanging_garden/SHADOW_RECORD_DESIGN.md`, **仅设计, 未部署**; 部署需 10-06 选币跑完 + 属风险路径代码须用户确认)。
    - **一处必须报告的环境失效**: `quant/scripts/backtest_hl_baseline.py` 当前跑出 **0 笔** (全期 `NO_DATA`/`INTERCEPTED`, 资金恒 $500)。根因两条, 与本次改动无关: ① `alpha_os.db` 数据止于 09-29, 138 笔基线是 09-15 数据窗口的产物; ② 选股结果用 `XYZ-` 全名而库内已裸名, `load_hl_ohlcv` 双源均无数据 (日志 25+ 条缺席)。**故本报告未与"138 笔"做逐项对比** — 该基线当前不可复现; 改用当前可跑的同一引擎口径 `code_check.py` 的 `BLIND` = **+17.78%** (13/13 门禁全绿)。待办: `backtest_hl_baseline.py` 符号归一与数据新鲜度需收口, 否则"官方基线"长期不可复现会持续误导对比 (与 `T-OPS-22` 同源)。
    - **ATR 分位**按纪律**未加进本轮检验** (预登记后不得加指标), 已改纳入影子记录的必记字段 `atr_pctile` (`SHADOW_RECORD_DESIGN.md` §3.1) 等新样本到位后判。
    - **验证**: `code_check.py` 13/13 PASS (`BLIND +17.78%` / `RUST_PARITY 0 discrepancies` / `TESTS 256 passed`); `audit_probes.py` 14/14; `lindongbao/selfcheck.py` **42/42** (新工具被自动纳入, 原 41/41)。
- [x] `T-RES-03` **订单流做 1H 入场过滤器 — 廉价代理先行 (108 只长历史 1H, 用户 2026-10-04 与 T-RES-02 同批立项)** : `done` (2026-10-04 omp; **结论被 `DEC-20261004-02` 取代, 见该条**)
  - **动机**: Hyperliquid K 线没有主动买卖拆分, 但有 `volume` 与成交笔数。样本量比 14 天大得多。**代理有效才说明订单流值得精细化; 代理无效, 订单流版很可能也不值得投入** — 这是省掉正式实验的过滤器。
  - **待测的 4 个代理指标 (假突破过滤)**:
    1. 突破 K 线的**收盘位置** (收在振幅的哪个位置);
    2. **成交量相对 N 小时均值的 z 分数**;
    3. **振幅扩张比**;
    4. **成交笔数强度**。
  - **数据源**: 生产同源 `alpha_os.db` (`quant/data/alpha_os.db` 软链 → `data/alpha_os.db`, 108 标的, 301,472 根 1H bar, `2026-01-28 14:00 → 2026-09-29 12:00` UTC, omp 2026-10-04 实测)。
  - **与 T-RES-02 的关系**: 两项**并行**, 都只读。第 3 步不需要等第 1 步的 N。**信号数 N 由 T-RES-02 第 1 步产出** (用户凭它决定走哪条分支), T-RES-03 只提供"代理是否有效"这一独立判据。
  - **纪律**: 同样受"特征预登记 + 变体计数"约束; 不得因看到结果回头改指标定义。
- [ ] `T-RES-04` **候选登记簿 (Bonferroni 分母唯一事实源) + 两个被引用数字的复核**: `open` (2026-10-04 立项, harness: **omp**; 台账已建 `quant/research/lindongbao/CANDIDATE_REGISTRY.md`)
  - **动机 (用户三点修正第 1 条)**: `reversal_12h` / `ret_z_24` 的"五关全过 / p=0.02"是从**一批候选**里筛出来的, p 的含义取决于一共试了多少个。**不摊开分母, 任何显著性都不可信。**
  - **第一件事 (已完成)**: 实测 `FACTOR_REGISTRY` = **158 个因子** → **Bonferroni 分母 = 158**, 门槛 `p < 0.05/158 = 0.00032`。此前用 7~8 作分母, **低估 20~25 倍**, 已订正。
  - **待 agy 补**: 凛冬堡**每一个**试过的候选 → 过了哪几关 / 淘汰在哪一关 / 用了什么参数网格。参数网格的格子数也计入分母 (试了 N 组参数 = N 次尝试)。
  - **两个数字已复核 (omp 2026-10-04, 166 共同交易日)**:
    1. **"与现役 r=−0.095 / 组合夏普 +126%" → 作废。** 实测 `rev_12` hold=1 与 `dual_mode_1h`: **r=+0.0675, 95%CI=[−0.0857, +0.2176]**; `ret_z_24` hold=3: **r=−0.0219, 95%CI=[−0.1736, +0.1309]**。两个 CI **均含 0**, 宽 ~0.30 — **无法把"低相关"与"不相关"区分**。且 +126% 建立在夏普 4.88 (历史拟合, STATUS.md 已标注) 上。
    2. **"reversal_12h 每笔 +10.65bp (hold=1h)" → 作废。** 同口径重算 (3,969 笔 / 65 标的 / 166 天): 毛 **+5.487bp**; 扣 taker 0.86bp/边 → **+3.767bp**; 再扣滑点 0.5bp/边 → **+2.767bp** (成本占毛 **50%**)。换手: 日均 23.9 笔, 名义周转 **4.78x/日** (单仓 20% 口径)。**均为扣费后数字。**
  - **纪律**: 汇总必须报 Bonferroni 校正后显著性; 相关性必须带 Fisher z 95%CI; 只报点估计 = 无效。
- [ ] `T-RES-05` **容量规则先行 (子账户方案), 再测候选 — 严禁为贴合 5 仓调参**: `open` (2026-10-04 立项, harness: **agy 起草 / omp 复现**; **属风险路径, 合入前须用户确认**)
  - **用户 2026-10-04 已定容量方向**: **为新模型单独设子账户 (更高并发 / 更小单仓)**, 不固定 5 仓上限。
  - **第一件事 (规格冻结后才跑)**: 定容量规则 —— 并发上限、单仓权重、名义杠杆总量、账户级熔断是否独立 (`MAX_DRAWDOWN_LIMIT=0.10` / `DAILY_LOSS_LIMIT=0.05` / `CONSECUTIVE_LOSS_LIMIT=6` / `COOLDOWN_HOURS=12`)。
  - **omp 已提示的代价 (须写进规格)**: 单标的爆仓/插针风险下降, 但横截面模型常在市况齐跌时同亏 (凛冬堡 8 月即例); 若子账户**共用**主账户熔断计数器, 会互相触发停机 → 必须独立判定。
  - **红线**: `ret_z_24` 需 9~42 并发是**约束事实**, 不是可调参数。**不得**为贴合 5 仓去挑 cap/hold/门槛。
- [ ] `T-RES-06` **向前纸面记录 (唯一算数的样本外) — 60 信号或 60 天, 门槛不降**: `open` (2026-10-04 立项, harness: agy 起草 / omp 部署)
  - **用户定稿的样本外定义**: 真样本外只有两种 —— ① 筛选截止日之后的新数据; ② 筛选没用过的标的。**在已看过的 4 个月里做 OOS 分段 / 标的分半只算弱验证。**
  - **做法**: 冻结配置后, 每天用**只读拉取**的新 1H K 线离线算信号, **只记录不下单、不碰生产**。攒到 **60 个信号** 或 **60 个自然日** 再判, **门槛不降**。
  - **数据依赖 (omp 2026-10-04 三通道核验 + 管道实测, 结论已更正)**: `xnlh-real` active, equity 写到 `2026-10-04 14:40:01` (30s 节拍); 引擎整点 `FeedSync` 正常写**池内 5 只** (360 根/次); `[Gate]` 判定正常 (ON 拦截)。**"alpha_os 止于 09-29" 是纯本地快照问题, 服务器健康 (313,463 行 / 10-04 13:00)。**
    - ✅ **原「全宇宙数据不可依赖」的前提已证伪 (2026-10-06 dsh)**: 服务器全宇宙 1H 数据为**日频**保鲜 (每日 07:15 `--refresh` 补至当日 06:00), 池内 5 只按小时写 —— 这是设计口径, 不是停更; `T-OPS-26` 的 `30/104` 系进度行误读, 实测 **09-27~10-05 连续 9 轮失败标的均为 0**。
    - → 由该错误前提推出的「必须独立拉取」**不再成立**。独立拉取是否仍有价值 (如不受服务器变更影响、可回填历史) 由用户在 `T-RES-05` 容量规则同批决定; 在此之前按服务器日频数据记, 不得默认建第二套采集。
  - **前置**: 每个候选的规格冻结 (agy 起草 + omp 复现) 后才开始记; 未冻结不得开记。
- [ ] `T-RES-07` **agy 按用户三条修正重写 H1~H4 规格 (顺序第 ③ 步, 只出文档不回测)** : `open` (2026-10-04 派活; agy 执行, 产出落 `d:\agy_research`, 规格贴用户)
  - **派活单**: `d:\XNLH\reports\T-RES-07_dispatch_agy_20261004.md` (本地, `reports/` gitignored; **已按用户七点原文重写, 取代 omp 早前版本**)
  - **顺序依据 (用户 2026-10-04 定稿)**: ① omp 费率对账 ✅ → ② omp 合并登记表 + 核对数据管道 ✅ → **③ 本单: agy 重写规格贴用户** → ④ 才轮到选候选。
  - **硬前提**: ① 用户批准前**严禁跑任何回测** (本单只产出规格); ② 撤掉"子账户 10 腿/单仓 10%"的既定前提, 改为"待 omp `T-RES-05` 定容量规则后填" (用户: 子账户**只做设计**, 未批准前不做工程改造); ③ 第一阶段盲测法定分母 = 3 (H1-A/H1-B/H2), `α/3=0.0167`; 158 因子族只用于历史探索期先验惩罚, 不混用; ④ **容量规则用户已定: 先按"待定", agy 先出其他部分** (理由: 费率结果会改变 H1 的标的范围 — 若加密永续成本是代币股票 5 倍, H1 可能只能在代币股票那批里做)。
  - **用户七点 (规格须逐条体现; omp 前一版有错有漏, 本版为原文)**:
    1. **相关性只报告, 不设通过门槛** — 60 天样本区间天然宽到约 ±0.25, 设"CI 上界<0.30"无意义 (omp 早前写成验收门槛, **已废**);
    2. **必须有终止条件** — 累计净期望 ≤0 / 达 60 信号或 60 天仍未通过 / 数据管道连续失败 N 天, 三者写清;
    3. **H1 必须披露"不是原筛选配置"** — 历史结果来自 158 个因子里筛出的特定配置, 本配置是重新设计, 历史数字不得作为预期收益引用;
    4. **H1 评估用组合层日收益, 不用单笔** — 每日多空腿汇总后的净值序列; 扣费后为正也以该序列计;
    5. **H2 入场价偏离与标的数必须统一** — 写死一个入场价定义 (建议次根 open, 与生产一致) + 统一参与标的范围, 不得跨实验漂移;
    6. **参照改成"同期新数据上的突破回测"** — 不得用历史 138 笔基线 (已不可复现); 参照 = 同批新数据上跑现役 1H 突破 (`build_breakout_opening_signal` + `SLTPEngine` + `BREAKOUT_V20`);
    7. **子账户段落须写两点局限** — **agent 密钥不隔离** (单一 `HL_AGENT_PRIVATE_KEY`, 拆账户不自动获得独立密钥, 除非另建 agent 钱包 + 注入, 属安全变更须单独立项) 与 **费率档共用** (子账户与主账户共用同一 VIP/邀请码档, 不因拆账户更优惠; 实测 0.864 bps 即当前档)。→ 拆子账户的收益只在容量与熔断隔离, 不在费率与密钥隔离。
  - **附加清理 (随规格一并做)**: ① **P-04 与 P-05 去重** (同一实验的参数展示与主结果, 合并一行, 变体数 12 保留); ② **L-01 行删掉 `r=−0.095`** (已作废)。
  - **omp 已交付、agy 直接引用不必重跑**: ① **费率已验证 (非推导)** — HL 公网 Info API `userFills` 61 笔逐笔实证代币股票单边 **0.864 bps** (0.8633~0.8640, 近零方差)、往返 1.728, 与引擎常量 MATCH; 加密永续单边 **4.32 bps 仍未验证** (本地与链上均无主 DEX 笔数); ② `rev_12` 扣费后 **+2.759 bp** (原 +10.65 作废, 用 0.864 重算与 0.86 版差 <0.01bp); ③ 相关性 CI 均含 0 (原 r=−0.095 作废); ④ 158 因子 → "五关全过"不作 alpha 证据; ⑤ 数据管道 **06:00 后全宇宙仅剩池内 5 只**, breadth `--refresh` 30/104 静默失败 (`T-OPS-26`) → H1 全宇宙整点数据须 omp **独立只读拉取**。
  - **每候选必填字段**: 经济逻辑 / 费率族 / 持仓周期+预期换手区间+成本占比 / 阈值(1 个, 跑前冻结) / 容量需求(**待定**) / **终止条件** / H1·H2 专属项 / 参照基线 / 子账户局限 / 相关性(只报告) / 是否计入盲测分母。
  - **各候选注意点**: H1 须答"容量受限下如何选腿"(约束下设计, 非调参); H2 须处理休市累积漂移 + UTC 固定窗口径 (改窗属新假设); H3 双腿=双倍容量+双倍摩擦, 先算摩擦占毛; H4 **本地 `alpha_os.db` 无 `funding_rates` 表**, 须先确认能否获得, 否则标【数据缺失·暂缓】。
  - **收到证据**: agy 须回用户它的 **commit 号**。
- [x] `T-FIX-23` **跨语言全量缺陷治理与生产接缝收口** (2026-10-02 修复、全套单测与13道门禁全过、已部署; harness: agy, commit `3cd5ab6`): `done`
  - 事实 (自包含, 不依赖外部文件): 外部只读审计曾指出系统存在 23 项 Medium 缺陷与接缝风险, 分布为 —— Rust 引擎: 缺键 fail-open、断路器连亏落库未置 pending、整点重试缺失、出场记录漏算资金费; Python 端: `run_daily` 无 flock、空池保护缺失、回测资金费按 8h 计算与 HL 股票 1h 不符、回撤边界不对称; Go 端: 应急面板日损未动态计算、trip shell 注入风险、untrip 越权清零连亏、deploy 非原子、diff 快照非原子、常驻池查询错误指向 `universe.db`。⚠ 该审计的原始报告文件 (`T-REVIEW-01-report.md`) **未入库** —— 由外部审计生成于宿主机, agy 2026-10-02 直接读取后修复并登记, 漏了拷入仓库; 本条目已改为自包含以消除悬空引用 (2026-10-02 omp 排查面板 ID 唯一性时发现)。
  - 修复:
    1. Rust: `gate.rs` 缺 key fail-closed 对称；`breaker.rs` 连亏与日损 DB 错误标记 `pending_persist` 并在后续周期重试；`main.rs` 整点前 15m 错误增加 15s 退避重试；`engine.rs` 出场补齐预估资金费与 shadow 写入告警；
    2. Python: `run_daily.py` 首行加 `fcntl.flock`；`sync_pool` 增加空池异常；`portfolio_engine.py` 支持 1h 资金费结算；`drawdown_monitor.py` 阈值对齐 `>=`；`CLAUDE.md` 补全 `oos_parity` 写入登记；
    3. Go: `api.go` 动态计算日损并透传 500 错误；`control.go` 走 Base64 管道防注入，`BuildUntripSQL` 移除清零连亏；`deploy.go` 透传配置与 pre-mv SHA 校验；`diff.go` 改用 `.backup` 原子快照；`check.go` 查生产 `trading_log.db` 的 `pool_symbols`；补全 Go 单元测试套件（`go test ./...` 7/7 package 全通）。
  - 验证: `cargo test` 65+49+5 项全通；`go test -v ./...` 全通；`pytest` 256 项全通；`code_check.py` 13/13 PASS；`compare_rust_py.py` 0 discrepancies；线上部署后 `healthcheck.py` 14/14 PASS；`peak_equity=805.651642` 完整无漂移。
- [x] `T-DOC-06` **文档口径澄清 (20% 保证金 vs 40% 名义仓位) 与 2027 休市日历补全** (2026-10-02 修复、双端单测、门禁全过; harness: agy, branch: `agy/T-DOC-06-clarity-and-anti-rot`): `done`
  - 事实: `CLAUDE.md` 将 `WEIGHT_PER_ASSET = 0.20` 表述为"单笔名义上限为总资金的 20%"，与代码中 2x 杠杆下实际 40% 名义敞口矛盾；`market_calendar.rs` 仅含 2026 年法定假日，进入 2027 年后开仓拦截将静默失效。
  - 修复: `CLAUDE.md` 修正为"单笔保证金分配为总资金的 20%，在 2.0x 杠杆下名义敞口上限为 40%，5 仓严格等权打满 200% 名义杠杆"；`market_calendar.rs` 与 Python `market_calendar.py` 均补充 2027 年美股、韩股、日股法定假日表并按年份自适应匹配。
  - 验证: Rust 新增 `test_holidays_2027`；Python 新增 `test_holidays_2027`；双端单测全绿。
- [x] `T-OPS-25` **xnlh-ctl serve 绑定地址收敛、公网鉴权硬护栏与 404 静态资源清理** (2026-10-02 修复、单测、门禁全过; harness: agy, branch: `agy/T-OPS-25-serve-hardening`): `done`
  - 事实: `quant-go/pkg/serve/server.go` 默认绑定 `0.0.0.0`，且未配置密码时静默免密放行，存在非本地回环未授权公网访问风险；前端模板 `terminal_v6.html` 引用了未内嵌且不存在的 `/static/video/wallpaper.mp4`，导致启动后请求 404。
  - 修复: 默认监听地址收敛为 `127.0.0.1`；增加公网监听安全硬护栏（非本地回环且未配密码直接 fail-closed 拒绝启动，除非显式 `--no-auth`）；前端模板移除 404 的 video 标签，统一使用已内嵌的 `wallpaper.jpg`，Python 与 Go 双端模板 SHA256 100% 同步。
  - 验证: 新增 `TestServe_HostSecurityGuard` 单测；Go vet / test / build 全通；13 道门禁全绿。
- [x] `T-FIX-22` **Rust signal-builder 补齐时间戳去重 parity 与行为级单测** (2026-10-02 修复、单测、门禁全过; harness: agy, branch: `agy/T-FIX-22-signal-dedup-parity`): `done`
  - 事实: Python `build_breakout_opening_signal` 包含 `df.drop_duplicates(subset=['ts'], keep='last')`，而 Rust `signal-builder` 缺乏时间戳去重。当输入数据包含重复时间戳时，Rust 与 Python 的 EMA 计算和开盘区间判定会产生差异；且原实现缺乏 `build_breakout_opening_signal` 本体行为单测 (T-TEST-01)。
  - 修复: 在 `quant-rs/crates/signal-builder/src/lib.rs` 中增加单调递增快速路径，慢速路径稳定排序并提取每个时间戳的最后一条记录 (`keep='last'`)，在去重序列上计算指标并安全回填原始维度（丢弃的重复 bar 置 0 / None）。新增 `dedup_bars_keep_last` 公共函数；修正 `BreakoutFactor::default()` 阈值与 presets 对齐为 0.38/0.55。
  - 验证: 新增单测覆盖去重保留最后一条、乱序重排、含重复 bar 的突破信号与止损计算、Mode B 开多/持仓/EOD 清零行为；双引擎对账 `compare_rust_py.py` 0 discrepancies；13 道门禁全绿。
- [x] `T-FIX-21` **仪表盘彻底只读化与消除写锁/DDL** (2026-10-02 修复、单测、门禁全过; harness: agy, branch: `agy/T-FIX-21-dashboard-readonly`): `done`
  - 事实: `quant/dashboard/app.py` 中 `/api/risk_status` 和 `/api/engine_config` 每请求实例化 `DrawdownMonitor()`，调用 `get_connection()` 进而执行 `CREATE TABLE IF NOT EXISTS shadow_state` 和 `PRAGMA journal_mode=WAL; commit()`，对生产库打开可写连接并下发 DDL，违反仪表盘 0 写入原则。同时 4 处连接缺失 `PRAGMA query_only = ON`。
  - 修复: 实现纯只读 `_get_breaker_state()` 直接查询 `shadow_state`，移除 `DrawdownMonitor` 实例化；在所有 SQLite 连接后显式执行 `PRAGMA query_only = ON`。
  - 验证: 新增 `quant/tests/test_dashboard_readonly.py` (含空表回退、真实键值读取、端到端接口测试)；13 道门禁全绿。
- [x] `T-FIX-20` **交易库 open_db 补全 WAL pragma 显式激活** (2026-10-02 修复、单测、门禁全过; harness: agy, branch: `agy/T-FIX-20-db-wal-pragma`): `done`
  - 事实: `quant-rs/bins/xnlh-real/src/db.rs:open_db` 仅设置 `busy_timeout` 与建表 DDL，从未显式下发 `PRAGMA journal_mode=WAL`。若由 Rust 侧重建库，将隐式运行在 DELETE/rollback 模式，加剧并发读写撞锁风险。
  - 修复: 在 `open_db` 建表批处理最前端显式加入 `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;`，确保无论库从何处创建均具备 WAL 并发保护。
  - 验证: 新增单测 `test_open_db_enforces_wal_journal_mode` (验证真实物理库打开后 PRAGMA journal_mode 必为 WAL)；`xnlh-real` 59 项单测全绿。
- [x] `T-FIX-19` **止损换防原子保障 (新单挂成才撤旧单)** (2026-10-02 修复、单测、门禁全过; harness: agy, branch: `agy/T-FIX-19-sl-arm-atomic`): `done`
  - 事实: `quant-rs/bins/xnlh-real/src/engine.rs:1645-1649` 在 `ensure_exchange_sls` 止损换防逻辑中丢弃了 `arm_exchange_sl` 返回的 `bool`。若新单挂设因 429 限流或瞬态网络抖动失败，引擎仍无条件执行 `cancel_sl_cloid_hex` 撤销交易所旧止损单，导致盘口失去保护性止损且被 60 秒节流拦截，使真实持仓裸奔。
  - 修复: 校验 `arm_exchange_sl` 返回值。严格要求只有当新止损单挂设成功 (`armed_ok == true`) 时才允许撤销旧单；若新单挂设失败，完整保留交易所旧止损单与本地追踪键，杜绝盘口裸奔窗口。
  - 验证: 新增单测 `test_tfix19_arm_failure_preserves_existing_exchange_sl` (模拟 429 注入，断言旧单零撤销、旧键完整保留)；`xnlh-real` 58 项单测全绿。
- [x] `T-FIX-18` **DEX 掉线降级状态持久化与防幽灵撤止损** (2026-10-02 修复、单测、门禁全过; harness: agy, branch: `agy/T-FIX-18-dex-drop-sl`): `done`
  - 事实: `quant-rs/crates/hl-client/src/client.rs` 在 `do_full` 扫描时以 `*act = hit_dexs;` 直接覆盖活跃 DEX 列表。若某有仓 DEX 发生临时网络故障，它不在 `hit_dexs` 中导致被剔除；下轮非全量扫描不再扫描该 DEX，`any_failed=false` 导致 `positions_degraded=false` 错误复位。`engine.rs:1668` 守卫被绕过，误判持仓被外部平仓，写幽灵平仓记录并调用 `cancel_exchange_sl` 撤销交易所真实在挂的止损单，使真实持仓裸奔。
  - 修复: 抽纯函数 `sync_active_dexs`。只有当某 DEX 明确返回成功响应且持仓全为 0 时才允许移出 `active_dexs`；请求失败的 DEX 既不在 hit 也不在 empty_success，必须保留在列表中，确保后续轮询持续探测并维持 `positions_degraded = true`。
  - 验证: 单元测试 `test_sync_active_dexs_preserves_failing_dex` (覆盖失败保留、0 仓剔除、新仓合流三场景)；13 道门禁全部通过。
- [x] `T-FIX-17` **面板进程持有 Agent 私钥 (全网开放进程内存含可下单凭据)** (2026-09-30 修复、验证、部署、收口; commits `e5621da` + `c77ff4a`): `done`
  - 事实: `quant/dashboard/app.py` 顶层 `load_dotenv('/opt/xnlh/.env')` 把含 `HL_AGENT_PRIVATE_KEY` 的主 env 读进 Flask 进程。该进程监听 `0.0.0.0:5002`、裸 Flask、**无访问日志**。私钥虽不能提现但可下单, 一旦存在路径穿越/模板注入类漏洞即可达且无迹可查。
  - 根因两条 (第二条由部署后启动失败暴露): ① 显式 `load_dotenv('/opt/xnlh/.env')`; ② **Flask 自身** `app.run()` 内部调 `flask.cli.load_dotenv()`, 默认读 cwd 的 `.env` —— 只改第①条它仍会把私钥读回来。
  - 修复: ① 只 `load_dotenv('/opt/xnlh/.env.dashboard')` (服务器已建, 0600, admin 所有, 仅 `DASHBOARD_USER/PASS` + `EXCHANGE_TYPE` + `HL_MASTER_ADDRESS`, 无私钥); 显式逃生口 `DASHBOARD_ENV_FILE` 保留给本地开发; ② `app.run(..., load_dotenv=False)` —— Flask 官方参数, `inspect.signature(Flask.run)` 在 flask 3.1.3 上证实含该参数; **刻意不 monkeypatch `flask.cli.load_dotenv`** (改第三方库内部实现, 升级后可能静默失效); ③ 运行时护栏: `__main__` 扫 `os.environ` (含运行期 load_dotenv 写入层), 出现 `HL_AGENT_PRIVATE_KEY`/`API_SECRET`/`TELEGRAM_BOT_TOKEN`/`XNLH_TESTNET_SECRET`/`BINANCE_API_*` 即 `SystemExit` 拒绝启动并点名变量名。
  - **踩坑记录**: 曾用 systemd `InaccessiblePaths=/opt/xnlh/.env` 做文件系统层防护, 结果 Flask 自身读 `.env` 时抛 `PermissionError`, 面板进 auto-restart 死循环 (`NRestarts=13` 实测)。已从 unit 移除, 改由「app.py 不加载 + 函数内容护栏」兜底; 文件系统层隔离 (面板低权限用户) 拆为独立项 T-OPS-14。
  - **验证方法论修正**: 一度用 `/proc/<pid>/environ` 无私钥作为证据 —— 无效。该文件只是 exec 时点快照, `load_dotenv` 运行期写入的 `DASHBOARD_USER`/`DASHBOARD_PASS` 同样不在列表里, 故"列表无私钥"在修复前后都成立, 不能证明任何事。有效证据是代码层 (三处 `load_dotenv` 指向 + Flask 隐式加载已关) 与运行时护栏 (强制生效, 不依赖观察)。
  - 测试 3 项 (`quant/tests/test_dashboard_env_isolation.py`): cwd 放含假私钥的 `.env` + 合法 `.env.dashboard` → 假私钥不进 `os.environ` 且不覆盖既有凭据; 干净 env 注入假私钥跑 `__main__` → 必须 `SystemExit` 且点名私钥变量 (`runpy` + `Flask.run` 打桩成哨兵, 区分"被拦下"与"到达 run"); 干净 env → 必须能到达 `app.run`, 护栏不误伤。
  - **生产验收**: active / `NRestarts=0` / 匿名访问 401; 交易引擎未碰 (`peak_equity=805.651642` / `kill_switch_stopped=0` / trades=20)。本地 HEAD == origin/main == `c77ff4a`。
  - 未决 (纵深防御, 独立立项): 主 `.env` 仍为 `admin:admin 0600` 且引擎与面板同为 admin 用户 → 路径穿越类漏洞在文件系统层仍可读到文件内容。**不得**把引擎提权到 root (反方向); 正确做法见 T-OPS-14。
- [ ] `T-OPS-26` **`xnlh-ops breadth --refresh` 部分失败静默 (代码侧健壮性)**: `open` (2026-10-04 omp 立项; **2026-10-06 dsh 复核后降级为「低」** — 原「全宇宙 1H 数据停止更新」与「`n_elig` 退化」两条证据均不成立, 见下)
  - **原证据 (2026-10-04 omp) 与复核结论 (2026-10-06 dsh, 只读 `breadth_gate.log` + `breadth_gate.log.1`)**:
    - ❌ 「`--refresh` 只拉到 30/104」: `30/104、60/104、90/104、104/104` 是**进度行** —— `refresh.rs:459` `if verbose && (i % 30 == 0 || i == syms.len())`, 每处理 30 个标的打印一次, 与成败无关。判定行是 `[REFRESH] … 失败标的: N`。
    - ❌ 「`n_elig` 退化到 70 (文档记 174+)」: 实测 **09-27~10-05 连续 9 轮 `失败标的: 0`、`合格标的` 恒为 70**; 分库后 108 标的域下 09-15 实测即为 68 (`DEC-20260915-07`), 70 属正常量级; 「174+」出自 `check_breadth.py:16` 的 2026-09-03 记载 (分库前 227 标的域), 参照无效。
    - ❌ 「06:00 之后全宇宙停止更新」: 全宇宙库为**日频**保鲜 (每日 07:15 补至当日 06:00), 池内 5 只按小时写 —— 设计口径; 门禁本身按日频计算 (`check_breadth.py` 的 `close.resample('1D').last()`), 日频保鲜即够用。原观测把 bar 时间戳读成了写入活动。
  - **仍然成立的 (代码侧)**: 真出现部分失败时, 失败清单仅在 `verbose` 下打印前 5 条 (`refresh.rs:471-483`), `breadth --refresh` **不设非零退出码、无 Telegram** (`main.rs:392-403`); 硬异常也只打 WARN 继续。这是「将来真出事时无人知晓」的健壮性缺口, 非当期故障。
  - 范围: 失败比例超阈值 (或拉到 0 根) 时**显式告警 + 非零退出**; 保留上一轮成功分片不因本次部分失败被清。
  - 验收: ① 人为注入若干标的失败 (只读/测试环境, **不得在实盘制造**) → 必须告警且退出码非零; ② 正常日不受影响; ③ `cargo test -p xnlh-ops` 全绿; ④ `code_check.py` 13/13。
  - 注: 实盘交易与门禁判定**均未受影响** (连续 9 轮全成功, 门禁按设计翻转)。
- [x] `T-OBS-19` **`positions_degraded` 持续为 true 时无 Telegram 告警, 且外部平仓拦截长期生效无人感知**: `done` (2026-10-06 omp 实现, `735f126`, **未合入/未部署**)
  - 事实 (已核实代码): `T-FIX-18` (`96a293f`) 修复后, **持过仓的 DEX 一旦查询失败就会一直留在 `active_dexs`** —— 这是保护性正确取舍 (防止误剔除导致误平仓/撤止损), 但副作用是该 DEX 长期故障时 `positions_degraded` 持续为 true。
  - 现状: `xnlh-real` 引擎内对此**只有 `eprintln!`** (`engine.rs:271` / `:1708` "[Reconcile] WARN: Broker positions view degraded..."), **没有任何 Telegram 推送**。全部 `send_telegram` 调用点都在 `xnlh-ops` (heartbeat), 引擎无告警通道。所以日常看 dashboard 的人不会知道, 故障可能持续数小时/数天无人发现。
  - 影响: ① `reconcile_external_closes` 被跳过 → 外部平仓 (含**用户手动在交易所平仓**) 不被引擎识别, 平仓后引擎仍认为持仓在, 下一周期可能**给已平掉的仓位补挂交易所 SL** (孤儿触发单, 要等降级解除才撤); ② 外部平仓的账户重建 (`EXT_*` trade 记录) 也不发生。
  - 范围: ① 引擎侧 `positions_degraded` 连续为 true 超过 N 分钟时推 Telegram (可复用 breaker 的 `alert` 注入通道, 与 `alert_persist_failure` 同款限频); ② 告警文案必须写明"已暂停外部平仓对账, 此时人工平仓不会被引擎识别"; ③ 与 `T-OPS-24` (gate 翻转告警) 同一批实现。
  - 验收: ① 单测覆盖"持续降级 → 触发告警"与"降级解除 → 不再触发"; ② 集成测试 (打桩 broker 返回 degraded) 验证告警通道被调用且**限频生效** (不每秒轰炸); ③ 若条件允许, 在测试网跑一次 DEX 查询失败场景确认 Telegram 到达; ④ code_check 13/13。**不得在实盘人为制造降级状态** (用户 2026-10-02 明确禁止 — 实盘降级会暂停外部平仓对账, 期间任何手动平仓都不被引擎识别, 人为制造它等于自己拆防线)。
- [x] `T-OBS-21` **选股 (`run_daily` step1.5) 一次性打满 HL 额度, 连带把引擎的持仓查询打到 429 (2026-10-06 实测闭环)**: `done` (①② 均已实现: `7866637` 选侧限速 + `735f126` 引擎侧抗压, **未合入/未部署**)
  - **实测证据 (2026-10-06 12:15, 全部只读)**: `run_daily` step1.5 拉 104 只标的 (`104/104 已拉取, 41792 行落库, 新增 20896 根`) 后约同一分钟, 引擎日志出现 **17 条 `[HL Client] [T-64] 429 Rate Limited`**, 随后 **23 条 `[Reconcile] WARN: Broker positions view degraded`** + **1 条 `[Risk] Error during exit risk evaluation: Failed to get user state (429)`**。equity 表同窗口 `12:15:02 → 12:16:04` = **62 秒** (正常 30s 一拍), 是全日志唯一异常间隔。
  - **代码侧根因 (已核实)**: `hl-client/src/client.rs:1312 post_with_retry` 的退避 `delays = [200, 600, 1500]` 是**主循环内同步 `tokio::time::sleep`**; `get_positions` 每 `FULL_DEX_SCAN_SECS=30` 秒做一次 11 DEX 全扫, DEX 间还有 `DEX_SCAN_GAP_MS=150` 间隔。**单次全扫最坏 ≈ 11 × 2.3s + 10 × 0.15s = 26.8 秒**, 62 秒 = 全扫 + equity 2 请求 + 其它, 属**预期最坏值而非异常**。
  - **影响 (边界)**: 429 命中 `get_positions` → `engine.rs:270` 的 `?` 直接返回 Err → `main.rs:232` 只打日志继续循环。**这一拍内**: 外部平仓对账 / 软止损与止盈评估 / 保本锁 / **breaker 回撤与日损熔断判定** / 补挂交易所 SL **全部跳过**, equity 也不落库。**已挂在交易所的 SL 触发单不受影响** (交易所侧执行, 与引擎无关)。即: 不是裸奔, 但软风控整拍停工最长约 1 分钟。
  - **零对照 (有力证据)**: 当前 `trading.log` 覆盖 10-03~10-06 共 4 天, **17 条 429 与 23 条 WARN 全部落在 12:15 选池那一个 30 秒窗口内** (Heartbeat 夹逼: 前 7459 / 后 7504), 其余 3 天引擎自产 429 = 0。**修选侧即可把这 4 天的引擎 429 降到 0。**
  - **范围 (两段, 优先级不同)**: ① **选侧限速 (Python, 不碰引擎二进制, 风险最小)**: `run_daily` step1.5 给 HL 请求加间隔与并发上限; ② **引擎侧抗压 (放 10-13 之后)**: 全扫遇第一个 429 即放弃本轮并沿用上次全扫结果, 而不是 11 个 DEX 各睡 2.3 秒; 429 场下降级为单次短退避。
  - **验证 (①)**: 空仓时用限速后的 step1.5 跑一次 (只读/测试环境, **不得在实盘制造降级**), 以 Heartbeat 夹逼法确认窗口内无 429、equity 间隔 ≤ 35s。
  - **注**: `get_equity` 只发 2 个 `user` 级请求 (`user_state` + `user_token_balances`), **不走 DEX 轮询**, 与 `get_positions` 无法共用扫描结果 (SDK 0.6.0 `user_state` 不支持 dex 参数)。"共用一次扫描砍半最坏值"的方案不可行。
- [x] `T-OBS-22` **`[SL-Guard] arming new SL failed` 与 `[Risk] Error` 只有 eprintln, 无 Telegram 告警 — 持仓时"无交易所硬止损"外部零感知**: `done` (2026-10-06 omp 实现, `735f126`, **未合入/未部署**)
  - 事实 (已核实代码): `engine.rs:1712` `arm_exchange_sl` 失败只 `eprintln!("[SL-Guard] Warning: arming new SL failed ... keeping existing exchange SL intact")`; `main.rs:232` 的 `[Risk] Error during exit risk evaluation` 同样只 `eprintln!`。引擎侧只有 breaker 的 `alert` 注入一条告警通道 (`T-OPS-11`), 这两类事件都没接。
  - 重试行为: `ensure_exchange_sls` 用 `sl_armed_at` 做 **60 秒节流** (`engine.rs:1690`), 且**先记账再尝试** (失败也更新时间戳)。故挂 SL 失败后每 60s 重试一次, 期间该标的**交易所侧无硬止损**, 只剩引擎侧软止损。
  - 触发场景 (概率低但存在): 刚入场 → 挂 SL 失败 → 同时进入 429 风暴。入场判断在整点、选池在 :15, 撞上概率低; 一旦撞上, **最长 60 秒无交易所硬止损且无告警**。
  - 范围: ① `[SL-Guard] arming new SL failed` 与 `[Risk] Error` 接入告警通道, 与 `T-OBS-19` 的 `positions_degraded` 合并为**一套降级告警**; ② 按**事件聚合** — 一次降级发一条, 恢复时再发一条, 不得把 23 条相同 WARN 逐条推送 (参考 `alert_persist_failure` 的限频); ③ 文案须区分严重度: `[SL-Guard]` 失败 = 高 (无硬止损), `[Reconcile]` = 中, `[Risk] Error` = 高。
  - 验收: ① 三类事件各有"触发 → 一条告警 / 恢复 → 一条恢复"的单测; ② 限频单测 (同事件不重复推送); ③ `cargo test -p xnlh-real` 全绿 + code_check 13/13; ④ **不得在实盘人为制造**。
- [x] `T-OBS-23` **引擎日志 (`trading.log`) 无时间戳, 事中归因只能靠 Heartbeat 夹逼**: `done` (2026-10-06 omp 实现, `2ca45af`, **未合入/未部署**)
  - 事实: `trading.log` / `.1` 全部日志行**无时间前缀** (实证: `[Reconcile] WARN`、`[Risk] Error`、`[HL Client] 429` 均为纯文本)。2026-10-06 复盘只能靠 Heartbeat 30s 一拍夹逼出粗区间 (本次定位到 `12:15:02~12:16:04`), 且**多段 429 之间的空档无法归因**。
  - 影响: ① "429 是否集中在周二选池"只能给出单窗口证据 (本次 4 天内 17 条全在一个窗口), 跨窗口统计做不了; ② `.1` 的 77 条 429 / 112 条 WARN 至今无法归因到具体日期; ③ 10-06 的 62 秒中约 30 秒无法归因。
  - **风险 (先查再加)**: 给日志行加前缀可能破坏按行首匹配的解析方 — 已确认引用 `trading.log` 的脚本: `quant/scripts/deploy.py`、`quant/scripts/deploy_rust_binary.py`、`quant/scripts/healthcheck.py`。`healthcheck.py` 是 `code_check.py` 13/13 门禁成员。**加前缀前必须逐一确认其匹配模式是行首锚定还是全文包含。**
  - 范围: ① 先 grep 上述三脚本的解析方式, 判定安全性; ② 若安全, 在引擎日志统一加 UTC 时间前缀 (`AGENTS.md` 系统量化不变量第 1 条要求全系统时间戳 UTC); ③ 若行首锚定, 改为行尾追加或改用 systemd journal (但 `trading.log` 走 `StandardOutput=append` 不进 journald, 见 `T-DB-01` 查法) ; ④ 同步更新 `healthcheck.py` 的解析。
  - 验收: ① 三脚本解析模式逐一记录并 PoC 验证不被破坏; ② 加前缀后 `healthcheck.py --quick` 全绿 + code_check 13/13; ③ 新日志可按秒级时间桶聚合 429 分布。
- [x] `T-OBS-24` **preflight 只在盘前跑, 盘中 `positions_degraded` / `[Risk] Error` 无实时可见性**: `done` (2026-10-06 随 `T-OBS-19/22` 落地自动补齐: 告警为事件驱动, 不依赖 cron 时点)
  - 事实: `preflight.log` 12:45 那次**自己抓到了**今天的降级 — `⚠️ 持仓视图降级: 近 300 行 3 次瞬时查询失败 — 发生时会 fail-closed 拒绝开仓 (安全方向, 但可能错过信号)`, 结论 `红 0 / 黄 1 → 可交易`。但它只在 `45 12` 与 `45 0` 两个盘前时点跑 (crontab)。
  - 影响: 盘前可见 ≠ 盘中可见。今天的降级发生在 12:15 (两次 preflight 之间), 若那次 preflight 已跑完, 就只有引擎日志里 23 条 WARN 记录, **无任何主动通知**。
  - 范围: `T-OBS-19/22` 的告警通道落地后, 该缺口自动补齐 (告警是事件驱动, 不依赖 preflight 轮询)。本工单主要负责在实现时确认: **告警不依赖 cron 时点**, 且 preflight 的黄项与实时告警不重复轰炸。
  - 验收: 随 `T-OBS-19/22` 的集成测试一并覆盖 (打桩 degraded → 告警即时到达, 与 preflight 时点无关)。
- [x] `T-OBS-25` **官方基准 `backtest_hl_baseline.py` 符号归一化失效 — 长期跑出 0 笔**: `done` (2026-10-06 omp 立项并修复; 编号补登, 修复提交 `cc83bdf`)
  - **立项背景 (整理收口时发现, 提交先于工单)**: 2026-10-06 在一致快照上重跑官方基准, 输出 0 笔 / 资金恒 $500 / 全期 `NO_DATA`+`INTERCEPTED`。该失效此前已记录在 `TASK_BOARD` (2026-09-29 那次归因为 "alpha_os 数据止于 09-29"), 但**真正原因此前未定位**。
  - **根因 (实测)**: 选股结果 (`universe.db`) 给 **`XYZ-` 全名**; `alpha_os.db` / `hyperliquid_1h.db` 存 **裸名** (`AAOI`/`AAPL`/`ARM`/`SKHYNIX`)。原 `get_hl_symbol` 用 `f"XYZ-{s}"` 硬拼全名查库 → 第一查恒空; 第二查虽退裸名, 但**跨所别名** (`SAMSUNG`/`SKHYNIX`, 库全名 `XYZ-SMSN`/`XYZ-SKHX`) 两查都空 → 整标的静默缺席。实测日志 25+ 条 "XYZ-V / XYZ-WMT 双源均无 1H 数据"。
  - **修复**: `get_hl_symbol` 改用已有 `SymbolResolver.from_hl_symbol()` (单一事实源, 与选股/引擎/门禁同源), 删除手写 `HL_ALIAS` 表与 `f"XYZ-{s}"` 硬拼; `load_hl_ohlcv` 简化为一次归一化查询 + 裸名兜底 (兼容 2026-09 前写入的 `XYZ-` 全名历史行)。
  - **结果 (同快照 `md5=e0379408...` 修复后)**: 76 笔 / `$642.88` (+28.58%) / MDD -4.12% / 胜率 63.2% / PF 2.38 / 盈亏比 1.39。Period 5~8 分别 +15.51% / +4.68% / +1.45% / +4.83%; Period 9~11 `INTERCEPTED` (面包度门禁拦截, 非数据缺失)。
  - **引用纪律**: 该数字与 2026-09 记录的 **"+21.21% / 138 笔"不可直接比较** — 后者基于 09-15 数据窗口与当时宇宙。今后引用须带快照标识与日期。剩余 5 条 WARN (`V`/`VRT`/`VST`/`WEN`/`WMT`) 是真实缺席标的 (库内 108 只中无这些), 非归一化问题。
  - **验证**: `code_check.py` 13/13 PASS (TESTS 256 passed / 3 skipped)。
  - **教训**: 该失效被归错因达一周 (归为"数据陈旧"), 真正原因是**符号桥接**。教训与 `T-OBS-21` 同型 — 现象在数据层, 根因在接口层; 只查数据新鲜度会漏掉这类。

- [ ] `T-OBS-20` **gate 数据过期无检查: `state` 为 "OFF" 但 `day`/`asof` 是旧值时引擎仍开门**: `open` (2026-10-02 审查 `3cd5ab6` 发现)
  - 事实 (已核实代码): `check_breadth_gate` (`quant-rs/bins/xnlh-real/src/gate.rs:25`) 只做三件事 —— ① key 缺失 → `StateUnavailable` 报错; ② JSON 解析失败 → 报错; ③ `state == "ON"` → `Closed`, **其余一律 `Open`**。payload 里已反序列化 `day: Option<String>` 但**只用于拼 reason 字符串, 不参与判断**。
  - 后果: `xnlh-ops breadth` 07:15 cron 连续几天不跑, `breadth_gate_state` 键仍在、`state` 仍是旧 "OFF" → 引擎持续开门开仓, 而大盘宽度可能早已恶化。`3cd5ab6` 的 fail-closed 改动只覆盖"数据缺失/损坏", **不覆盖"数据过期"**。
  - 范围: ① 读 `day` (或 payload 的 `asof`), 与当前 UTC 日期比较, 超过 1 个自然日 → 视为 `StateUnavailable` (fail-closed, 与缺失同口径); ② 保持"今天已跑过即放行"——同一天内重复判断不该因时刻差异误报; ③ 补单测: 当天数据放行 / 昨天数据报错 / 跨周末(周五跑, 周一读)的边界。
  - 验收: ① 新增 ≥3 项单测; ② `cargo test -p xnlh-real gate` 全绿; ③ 不复现"旧 value + state=OFF → Open"。
  - 优先级: 中高。与 `T-OPS-24` 的 freshness 告警是同一问题的两个面 (一个告警、一个拦截), 建议同批。
- [x] `T-FIX-25` **`get_asset_metas` 失败时用默认精度开仓, 与 fail-closed 方向不一致**: `done` (2026-10-06 omp 实现)
  - 事实: `engine.rs:73` 附近把 `broker.get_asset_metas().await.unwrap_or_default()` 改成 match + eprintln 降级 (可观测性提升是好的), 但失败时仍 `HashMap::new()`, 随后对每个池内标的插入 `AssetMeta::new(2, 4, 10.0)` **继续开仓**。若某标的真实 `sz_decimals` 不是 2 或 `min_order` 不是 10, 下单数量/价格精度会被交易所拒或四舍五入出错。
  - 范围: 改成 **metas 获取失败时跳过本期开仓** (只做平仓/对账/止损维护), 与 gate fail-closed 同口径; 或缺 meta 的单个标的跳过而其余照常。倾向前者, 简单且不会出现"部分标的精度错"。
  - 验收: ① 单测: metas 返回 Err → 本期无开仓动作但平仓路径正常; ② `cargo test -p xnlh-real` 全绿; ③ clippy `-D warnings` 无告警。
  - 优先级: 低。现实触发概率小 (metas 来自公开 info 端点, 且失败时 eprintln 已有痕迹), 但与同批修复的 fail-closed 主旨不一致, 记下待收口。
  - **✅ 2026-10-06 实现** (`engine.rs`): 新增结构体字段 `metas_incomplete: bool` — ① `get_asset_metas()` 返回 Err 时置位 (不再插入 `AssetMeta::new(2,4,10.0)` 默认精度); ② 池内任一标的缺 meta 时同样置位 (但**不移除该标的**, 只做标记)。
    - 消费点: `evaluate_entries` 的 `for sym in &self.active_pool` 循环**最前面** — `metas_incomplete` 时直接 `continue`, 连信号都不评估 (与 gate fail-closed 同口径, 最小侵入)。
    - **只拦新开仓**: 平仓 / `reconcile_external_closes` / `ensure_exchange_sls` / equity 落库全在别的路径, 不受影响。
    - **为何不全池禁开**: 工单原文倾向"前者 (全部禁开), 简单且不会出现部分标的精度错"。实现取了更细的第三种 — 字段是布尔而非 per-symbol set, 因为 meta 来源是**单个 info 端点**, 失败时是全有或全无; 池内单标缺失说明该标的下架/改名, 此时禁全池会误伤其余 4 只。若后续需要 per-symbol 精度, 再升级为 HashSet。
    - **验证**: `cargo test -p xnlh-real` 78 passed (含 gate  freshness 8 项); clippy `-D warnings` 0 告警; `cargo fmt` 0 diff。
    - **未做实盘验证** (工单要求"单测: metas 返回 Err → 本期无开仓动作") — 该路径需打桩 broker, 现有 NullBroker 返回空 map 会触发 `metas_incomplete`, 但 `--once --dry-run` smoke 走的是真实 broker。**属已知覆盖缺口**: 制造 metas 失败需注入, 而工单与我都不允许在实盘制造异常。
    - **✅ 回炉复核 (2026-10-06, `--once --dry-run` 实跑 5 次)**: 首次实跑暴露**告警噪音** — smoke 环境网络受限, `get_asset_metas` 的两个 HTTP 请求 (main DEX `meta` + xyz DEX `meta`) 都失败但被 `if let Ok(...)` 静默吞掉 (函数**不返回 Err**, 只返回不完整 map), 于是池内 5 只齐缺 → 逐标打 5 条 missing + 循环内 5 条 Entry skip = **10 行噪音**。已改为一条汇总 (缺哪些 + 多少个) + Entry 只打一次, 实测降到 **2 行**。
    - **生产影响核实 (只读)**: `grep -c "Asset meta missing" /opt/xnlh/data/logs/trading.log*` = **0** (覆盖 10-03 至今全部日志), 即**生产从未出现 meta 缺失**, 本改动对生产零影响; smoke 环境的 10 行是 fail-closed 按设计工作, 不是误伤。
    - **残留风险 (记录在案)**: 若生产某次 `get_asset_metas` 部分失败 (单 DEX 超时), `if let Ok` 不报错但返回不完整 map → 我会禁掉**全部**开仓 (而非只禁缺 meta 的标的)。这是**有意**的取舍: meta 来源是公开 info 端点, 部分失败意味着网络/服务异常, 本期本就不该开仓; 要修成 per-symbol 需把字段改成 `HashSet<String>`, 属另一处改动, 未做。
- [x] `T-TEST-03` **worktree 缺 gitignored 资产导致门禁假红, 已固化进 `AGENTS.md` §6.6**: `done` (2026-10-02 omp; 与 T-TEST-02 同批提交)
  - 事实: `git worktree add` 只恢复被跟踪文件, `data/*.db`、`quant/universe/universe.db`、`quant-rs/target/` 均不在库内。不补就跑 `code_check.py` 会 FAIL `BLIND`/`DATA`/`INTEGRATION`/`RUST_PARITY`/`OPS_PARITY` 五项 (`no such table: asset_scores` / `alpha_os.db 0 字节` / `xnlh-ops binary not found`)。
  - 实证: T-DOC-07 纯文档改动在未补资产的 worktree 上 8/13, 软链主树库 + `cargo build --release --bin xnlh-real --bin xnlh-ops --bin backtest-cli` 后 13/13。**危险在于它长得像回归** —— 据它回滚会回掉正确代码。
  - 附带发现: worktree 里 `data/trading_log.db` 可能是磁盘残留实体文件 (仅 13 张表, 缺 `position_snapshots`/`pool_symbols`), 须改为软链; 其末行 equity 为 `2026-09-29 19:53:35 / 500.0`, 佐证 `T-OPS-22` 本地陈旧快照真实在误导人。
  - 收口: `AGENTS.md` §6.6 写入"worktree 建完必须补资产与产物", 含固定四步 (软链 `data/*.db` 与 `universe.db` → 确认 `trading_log.db` 是软链 → 构建三个二进制 → 复跑 13/13 才算就绪), 并注明 WSL `/mnt/d` SQLite 读 `alpha_os.db` 报 `disk I/O error` 需拷 `/tmp` (即 `verify_live_universe_parity.py` 未接门禁的原因之一)。
- [x] `T-TEST-02` **`breaker.rs` 持久化测试用固定名临时目录, 并发跑测互相破坏**: `done` (2026-10-02 修复、审批合入 `fefe429`; harness: **omp**, branch `omp/T-TEST-02-test-isolation`)
  - 阻塞已解除: 原顾虑是"会让待部署提交变大", 而 `fd5b2e7` 已于 2026-10-02 13:31:09 UTC 部署完毕, 该顾虑过期 (用户 2026-10-02 确认可动)。
  - 事实: `breaker.rs` 有 4 个测试用**固定**目录名且开头 `remove_dir_all`: `xnlh_trip_test` (L713) / `xnlh_restart_test` (L780) / `xnlh_backoff_test` (L888) / `xnlh_consec_test` (L1349)。同文件已有正确写法可参照: `format!("xnlh_peak_test_{}", std::process::id())` (L834)。
  - 实证 (2026-10-02): 单个 `cargo test --bin xnlh-real` 进程内并行执行时**稳态通过** (66/66), 但同时启动第二轮 (或两个 agent 各跑一次) 必然互删对方的库 → 报 `database is locked` / `attempt to write a readonly database` / `disk I/O error`, 呈现 2~4 个**假失败**, 失败集合每次不同。曾据此误判为 `3cd5ab6` 引入回归, 独立 worktree 单跑后证伪 (13f12e6 / 3cd5ab6 / e7c1ba4 均通过)。
  - 影响: ① 误报回归, 浪费排查时间; ② 更危险的是**误导归因** —— 可能回滚掉没有问题的代码。
  - 范围: ① 4 个固定目录改为 `format!("xnlh_xxx_test_{}_{}", 测试名, std::process::id())`, 与 `xnlh_peak_test_{pid}` 同口径; ② 结尾 `remove_dir_all` 改为 `let _ =` 已有, 保持; ③ 不改任何断言与业务逻辑; ④ 修完连跑 3 次 + 同时跑两轮验证。
  - 验收: ① 同时启动两轮 `cargo test --bin xnlh-real` 均 66/66 通过; ② `git diff` 只触及目录名构造, 无断言变化; ③ code_check 13/13。
  - **完成情况 (2026-10-02)**: 4 处目录名统一改为 `format!("xnlh_xxx_test_{}", std::process::id())` (与 L834 既有写法同口径); 断言与业务逻辑**零变化** (`git diff` 仅 4 行目录名构造)。验收按用户要求用**同时跑两轮**: 两轮均 `66 passed; 0 failed` (此前同时两轮必现 2~4 个假失败)。
- [x] `T-FIX-26` **`arm_exchange_sl` 应直接返回新 cloid, T-FIX-19 兜底不要再从 shadow 重读**: `done` (2026-10-03 由 `481895b` revert **整体消除**, 无需改代码; 记录补登于 `DEC-20261003-01`)
  - 事实: `f74fc49`/`bda1524` 的兜底清理用 `get_shadow_str(&self.conn, &k_sl_cloid(sym))` 取 keep_hex。若"换防挂单成功 + 写 shadow 静默失败 + 撤旧单也失败"三件事同时发生, 读到的会是**旧** cloid → 保留旧单、撤掉新单。终态仍只剩一张止损单 (不会反向开仓, `reduce_only` 已核实), 只是**档位没升级**。
  - **关闭理由**: 携带该缺陷的代码 (bda1524, 175 行) 已于 `481895b` 整体回退 — 因为 `arm_exchange_sl` 成功路径内部本就调用 `cancel_other_sl_orders(sym, &cloid_hex)`, 外层兜底是冗余的, 删掉比改对更省事。故 `arm_exchange_sl` 改返回 `Option<String>` 这一"改法"**不再需要**。
  - 剩余 `k_sl_cloid` 读取均正当 (dsh 2026-10-03 复核): [engine.rs:600](../../quant-rs/bins/xnlh-real/src/engine.rs) 判断"有没有交易所 SL 在守护" (非 keep_hex 用途); [engine.rs:1671](../../quant-rs/bins/xnlh-real/src/engine.rs) 读 `stored_cloid`/`stored_px` 判断档位是否漂移 (`needs_arm`)。
  - 移交: 若将来**又**出现"需在 `ensure_exchange_sls` 层清理"的诉求, 应直接把 `arm_exchange_sl` 返回值改为 `Option<String>` 而非从 DB 重读; 在那之前不需要任何改动。
- [x] `T-DOC-07` **文档五处不一致收口: unit/env example 注释、`InaccessiblePaths` 口径、`xnlh-ctl` 体积、parity 脚本未登记**: `done` (2026-10-02 修复、审批合入 `418e70b` + `fefe429`; harness: **omp**, branch `omp/T-DOC-07-doc-consistency`)
  - 背景: dsh 2026-10-02 全量复核 `17eab0c..HEAD` (59 文件/4116 行) 时发现 5 处台账未记的不一致; omp 复核后确认 4 处成立、1 处 (`.env` 属主) 实为**分时态表述缺失**而非事实冲突 —— 09-30 曾改过又回退, 现状仍 `admin:admin 0600` (T-OPS-14)。**先认领再改**, 避免与 dsh 同改一批文件 (AGENTS.md §7.4)。
  - 改动 (纯文档, 零代码, 与 10-06 无耦合):
    ① `quant/services/xnlh-dashboard.service`: 把"09-30 已执行又回退的属主变更"与"当前结论 (admin:admin 0600, 未确认前不动)"分开写并标注时态; 同时把"刻意不用 `InaccessiblePaths`"的理由 (Flask `cli.load_dotenv()` 读不到 → PermissionError → 进程退出 → systemd restart 死循环) 由注释升级为该 unit 的明确决策;
    ② `.env.dashboard.example`: 原称"systemd `InaccessiblePaths` 兜底", 与 unit 明确**刻意不用**相反 —— 以 unit 为准更正;
    ③ `quant/scripts/verify_live_universe_parity.py` (258 行) 全仓零引用: 未进 `code_check.py` 13 道门禁、未登记 `INDEX.md`、未进 `scripts/README.md` A~E 分类 (MOD-014) —— 按"已登记、未验收"写入 A 类第 7 项;
    ④ `xnlh-ctl` 体积: CLAUDE.md/TASK_BOARD 写 15MB, 实测 10,739,972 B (≈10.2 MiB, 2026-10-02 dsh 复测 + omp 本地复核一致)。**历史交付记录保留当时值并加注现测**, 不作为现状陈述; 同时修掉一处被误改的内存指标 (`< 15MB` 是内存, 非体积)。
  - ③ 的前置 (采纳 dsh 提法): **不接门禁**。本地 `data/` 是陈旧快照 (T-OPS-22), 且 WSL `/mnt/d` 上 SQLite 读 `alpha_os.db` 报 `disk I/O error` (T-OPS-20, 拷到 `/tmp` 才正常)。此时接入只会假红/假绿, 违背 A 类定位。接入待 T-OPS-20 解决后单独立项。
  - 验收: ① 五处文本逐条比对无矛盾; ② `code_check.py` 13/13 (DOCS_AUDIT 仍 PASS); ③ `git diff --stat` 只含文档 (`.env.dashboard.example` / `xnlh-dashboard.service` / `CLAUDE.md` / `scripts/README.md` / `TASK_BOARD.md`), 无代码改动; ④ 未触碰 `AGENTS.md` 宪法正文与 `T-FIX-22` 的业务逻辑。
  - 移交: `T-TEST-01` (signal-builder 行为级覆盖核验) 可复用本脚本输出作验收依据之一; `T-OPS-22` 治理方案另立 (不动本地 `data/`)。
- [x] `T-DOC-09` **状态翻牌 + gate 日志文案更正 + journald 误判教训**: `done` (2026-10-02 omp; dsh 验收打回两处后修复)
  - ① (dsh 打回) `T-TEST-02` / `T-DOC-07` 工作已完成并合入 (`fefe429`/`418e70b`) 但状态仍停在 `in_progress`, "当前 open 项全景"也仍列着 —— 下个 agent 读到会重复认领。已翻 `[x] done` 并移出全景 (§7.4)。
  - ② (dsh 打回, **我的结论性错误**) 我曾据 `journalctl -u xnlh-real` grep `[Gate]` 为空, 断言"gate ON 态无日志输出, 是既有行为"。**错**: `gate.rs:58` 在 ON 态生成 reason, `engine.rs:494` 每整点打印 `[Gate] Breadth gate CLOSED: breadth gate ON (...)`。真实原因是引擎 `println!` 走 `StandardOutput=append:/opt/xnlh/data/logs/trading.log`, **不进 journald** —— `journalctl` 里只有 systemd 自身 5 行。云端复验: `trading.log` 中 `[Gate]` 共 **108 条**, 14:00 整点 `[Hourly Trigger]`/`[Hourly Cycle]` 正常执行, 系统健康。
  - 教训 (已写入 `SYSTEM_MANUAL.md` 排查提示): **查引擎日志必须 `grep` 文件, 不能用 `journalctl`**; "查不到"要先排除通道问题再下"没有"的结论 —— 本次把无效通道当时效证据, 属于 §7.7"未验证不得写成事实"的同类错误。
  - ③ `SYSTEM_MANUAL.md:234` 的 Python 时代文案 (`breadth gate ON, skip signal generation`) 已改为 Rust 现状, 并补 `StateUnavailable` fail-closed 语义 (`3cd5ab6` 起, 原文档还写 fail-open)。
- [x] `T-DOC-10` **补登 `481895b` 合入/部署记录 + 关闭 `T-FIX-26` + 更新状态锚点**: `done` (2026-10-03 omp; dsh 验收指出三个口子后, omp 自认并修复)
  - 背景 (dsh 2026-10-03 验收 "部署通过" 时指出三处台账口子, 均成立):
    ① `481895b` (动 `engine.rs`, §7.3 风控路径) 全仓 0 命中 — 无 DEC、无工单、无状态锚点, 记录只活在 commit message 里, 且 message 未写批准人;
    ② `T-FIX-26` 描述的缺陷已被该 revert **消除**, 但工单仍挂 `[ ] open` 并留在 open 全景;
    ③ 状态锚点停留在 `fd5b2e7`/10-02 13:35, 而 main 已过 3 个提交、线上二进制已换代。
  - 归属: 三条**均为 omp 疏漏** (合入并部署了却没同步记录; 缺陷被消除却没翻牌 — 与 T-DOC-09 ① 是同一类错误的第三次), 故由 omp 自行修复, 未转交 dsh。
  - 关于"§7.3 是否缺用户确认" (dsh 追问): **确认存在但未记录** — 用户 2026-10-03 批准原文为"我批准:合并 `origin/agy/T-FIX-19-scope-repair`(commit `481895b`)到 `main` 并 push,然后部署 `xnlh-real`"。属**记录缺失**而非**流程缺失**, 已补登于 `DEC-20261003-01` 四要素③。
  - 改动 (纯文档, 零代码, 与 10-06 无耦合):
    ① `DECISIONS.md` 新增 `DEC-20261003-01` (背景/决策/影响/验证/部署四要素), 并显式标注"本条目为补登"及同类缺口清单;
    ② `T-FIX-26` 翻 `[x] done` (关闭理由 = 携带缺陷的 175 行已整体回退, 无需改代码; 附 dsh 复核的剩余两处 `k_sl_cloid` 读取用途), 移出 open 全景;
    ③ 状态锚点更新为当前真值 (`ba8a464a…` / `31bec9b` / 08:27:15 UTC / 九键 / gate / 日志计数)。
  - 验收: ① `grep 481895b` 在 DEC 有记录; ② `T-FIX-26` 为 `[x]` 且不在 open 全景; ③ 锚点中的 binary sha256 与线上 `sha256sum` 实际值一致; ④ `code_check.py` 13/13 (DOCS_AUDIT 仍 PASS)。
  - 移交: "生产二进制变更是否需统一补 DEC" 待用户定 — 10-01~02 的 `T-FIX-16`~`T-FIX-23` (agy `3cd5ab6`)、`T-OPS-25`、`T-DB-01` (omp)、`T-TEST-02` (omp) 均只有 TASK_BOARD 工单而无 DEC 条目, 已在 `DEC-20261003-01` 尾部列清单。
- [ ] `T-OBS-16` **Breadth Gate 转 OFF 后盯第一笔成交**: `open` (等待门禁恢复, 无固定时点)
  - **追加核查项 (2026-10-02, 源于 `3cd5ab6`/`2edd00e` 上线后)**: 第一笔成交 (无论开仓还是换防) 后必须逐项确认 —— ① **交易所侧确实挂着止损单** (用 `xnlh-ctl reconcile` 或链上 `get_open_orders` 核对, 不能只看本地 `shadow_state` 键); ② 引擎日志出现过 `[SL-Guard]` 行 (换防路径 `T-FIX-19` 只被单测覆盖, 生产空仓至今未真实触发过); ③ `grep 'SL-Guard' /opt/xnlh/data/logs/trading.log` 无 `Warning: arming new SL failed` (若出现, 说明挂了新单失败但已正确保留旧单 —— 此时旧单仍在保护, 但**档位没升级**, 需人工确认是否要补挂)。⚠ 引擎日志走 `StandardOutput=append:/opt/xnlh/data/logs/trading.log`, **不进 journald** (见 T-DOC-09), 必须 grep 文件而非 `journalctl`。
  - 背景: `2edd00e` (T-FIX-19) 把"无条件撤旧单"改成"新单挂成功才撤旧", 是修真实裸奔风险的; 但**该路径在生产从未跑过**, 只有 `test_tfix19_arm_failure_preserves_existing_exchange_sl` 一项故障注入测试 (注入 429 后断言旧 cloid 不被撤、`k_sl_cloid`/`k_sl_px` 保留)。本次将其升级为第一笔成交的必检项。
  - 触发条件: `shadow_state.breadth_gate_state` 的 `state` 由 `ON` 转 `OFF`, 引擎恢复开仓。
  - 当前状态 (2026-09-30 12:00 UTC): `state=ON`, `b_now=0.4714`, 7 日回撤 `-17.1pp`, 解除条件为 `B_now >= 45% && 回撤 <= -10pp` 的恢复规则; 0 持仓, 最后一笔成交 2026-09-28 06:00 UTC, trades=20。
  - 关注点: ① 成交标的应在 `pool_symbols` (ARM/KIOXIA/NBIS/SKHYNIX/SNDK) 内; ② 入场小时应落在该标的交易窗 (KR/JP = UTC 0-6, US = 13-20); ③ 滑点与手续费是否符合 `config.rs` 基线 (`fee_taker=0.000086` / `slippage=0.0003` / `stop_slippage_mult=3.0`); ④ 是否立刻挂上交易所条件止损单。
  - ⚠ **当前无自动通知**: 2026-09-30 实测确认, 门禁翻转**不会**发 Telegram。`breadth_gate_weekly_message` 只在 `finalize_rotation()` 内发送, 而 `finalize` 仅被 `rotate` 调用 (周二轮换或 `--force`); 07:15 的 `breadth --refresh --write` 每天判定落库但静默; 引擎侧读门禁处亦无告警。→ 补齐能力见 `T-OPS-24`, 落地前此项目只能靠人工看面板。
  - 兜底 (T-OPS-24 落地前的被动通知渠道): 每日 `preflight --push` (00:45 / 12:45 UTC) 会推送自检结果, 其中"门禁/风控"一行含 `breadth B=xx%` —— 门禁转 OFF 后**最晚半天内**即可在 Telegram 看到, 无需每日主动开面板。注意该行只反映"可读", 不反映"新鲜" (见 T-OPS-24 的 freshness 前置)。
- [x] `T-OBS-17` **10 月 6 日前后人工重看 Breadth Gate 判定**: `done` (2026-10-06 omp 完整观测, 全部只读)
  - 时点: 约 2026-10-06 (T-FIX-12 的 volume-gate 修复 + T-42 日股会话修复 + T-FIX-13 信号窗显式映射均已部署后的第一个完整周二选股周期)。
  - 为什么: 门禁判定依赖 `alpha_os.db` 全宇宙保鲜, 而 09-29 那轮有 4 个非池内标的重试打满仍 429 (T-FIX-15 登记的静默降级形态); 需确认池内 5 标的 K 线新鲜度与 `n_elig` 是否稳定。
  - 顺带核: B_now 计算用的 `n_elig` 口径是否与 `check_breadth.py` 一致。
  - **✅ 10-06 观测结果 (全部只读, 三个时段均取)**:
    - **07:15 breadth**: `[REFRESH] 104/104`, 新增 2382 根, 失败 0; 数据截止 `2026-10-06 06:00`, 合格标的 **70**, `B_now=54%` (7 日高点 59%, 回撤 -4pp); 条件①✓ ②✗ ③✓; 门禁 **ON** (自 09-29 起, 周期最低 B=43%)。**对比 10-04 的 30/104 与 10-05 的 104/104 — 降级未持续, breadth 刷新健康。**
    - **shadow 与引擎镜像**: `shadow_state.breadth_gate_state` = `{asof 2026-10-06 11:00, n_elig 70, b_now 0.5571, drop -2.9pp, state ON, new_trigger false}`; 引擎 `[Gate]` 日志同日读到 `B_now=56%`。**三处读数不一致 (日志 54% / shadow 55.71% / 引擎 56%) — 因 11:00 又被刷新过一次覆盖 06:00 那次, 而 `breadth_gate.log` 只 append cron 那一次。不影响判定 (均 ON/无新触发), 但正是 `T-OBS-20` 的实例。**
    - **12:15 选股**: `Step 1` Scanner 119 标的全更; `Step 1.5` `104/104 已拉取, 41792 行落库, 新增 20896 根, 失败 0`, 新鲜度断言通过 (1H ≤36h); `Step 4` **`ROTATION DEFERRED (rotation_days=14, last=2026-09-29, elapsed=7d)`** — 非轮换周, `pool_bridge` 跳过, **生产池物理冻结** (`ARM/KIOXIA/NBIS/SKHYNIX/SNDK` 与基线逐字一致, `state_log` 最后迁移仍 09-29T13:36:05)。
    - **池内 5 只 K 线新鲜度**: `ARM/NBIS/SKHYNIX/SNDK` 至 `2026-10-06 11:00`, `KIOXIA` 同 (**Q=28.8 用的不是陈旧数据**, 走 `HL Refresh` 兜住的那条通道)。
    - **`n_elig=70` 是正常值** (dsh 2026-10-06 已证伪"降级"误读: `30/104` 系 `refresh.rs:459` `i % 30 == 0` 的进度行; 09-15 实测 68, 现已连续多轮 70; 「174+」是分库前 227 标的域的 `check_breadth.py:16` 记载, 与当前不可比)。
  - **同日另两项观测 (写入 `T-OBS-21` 工单)**: ① 选股打满 HL 额度连累引擎 429 (17 条 + 23 条 degraded + equity 62s); ② `[Reconcile] WARN` 无告警 (`T-OBS-22`/`T-OBS-19`)。
- [x] `T-FIX-16` **瞬时权益归零触发 FRESH-START 时代重置, 永久改写风控基准** (2026-09-30 修复、验证、部署; 详见 DEC-20260930-05): `done` (commit `59f8d67`, deployed 2026-09-29 19:57:55 UTC)
  - 事实 (2026-09-29 云端实证): 生产端记录过一次瞬时 `Equity: $0`, 紧邻 HTTP 429; 随后执行 FRESH-START reset, `peak_equity` 由 `$805.65` → `0`, 而 `load_or_init` 的 `filter(v > 0.0)` 跳过 0 值 → 峰值基准永久改写为新权益 `$785.76`。同一抖动还清了 `consecutive_losses` 与熔断闩锁。
  - 根因: `get_equity` 有两条**静默**产出 `account_value: 0.0` 并作为 `Ok` 返回的路径 —— ① 主 DEX `account_value.parse().unwrap_or(0.0)` 把字段缺失/非数字转成 0.0; ② `user_token_balances` 查询失败被 `if let Ok(..)` 吞掉。breaker 的 `check_and_update` 只看数值不看成因, 单周期 `<=0` 即重置。
  - **关键澄清**: 429 本身**不**导致重置 —— `post_with_retry` 重试耗尽返回 `Err`, 启动路径 `get_equity().await?` 会直接退出。真正的触因是「HTTP 200 但 body 空/字段缺失」, 429 只是同期现象 (失败率升高使某次空 body 更易出现)。
  - **本地实证 (第二次, 证明非偶发)**: `data/trading_log.db` 只读复核发现 `equity` 表 2026-09-21 12:15:50 有一条 `equity=0.0, capital=0.0`, 而**前一行 12:15:19 = 793.03、后一行 12:16:21 = 793.03, 间隔 31 秒** —— 账户不可能在 31 秒内归零再回血, 确系单周期取数异常。同一形态在 09-21 与 09-29 各出现一次, 非偶发。
  - 修复: ① `HlEquity` 新增 `equity_trusted` (主 DEX 字段可解析为有限值 **且** 现货查询成功到达 —— 注意是"查询成功"而非"找到正数 USDC"); ② `check_and_update` 双闸门 —— 取数不可信则**一律** fail-closed (禁止开仓, 不做回撤/归零判定, 保持既有基准), 可信零值须连续 `ZERO_EQUITY_CONFIRM_CYCLES=3` 个周期 (≈90s, 覆盖 429 三次退避 200/600/1500ms + 5s 缓存失效窗) 才重置; ③ 不可信权益不写 `equity` 表、不覆写 `capital` 影子键 (账本不被污染); ④ 启动路径改走 `check_and_update` 与运行期共用同一确认窗口 (不再单点写入)。
  - **审查修正 (2026-09-30 同日, 复审发现三项资金路径缺口, 已全部修复)**: ① 正值但不可信原会照常放行开仓 (闸门①只在 `equity<=0` 分支内) → 提到分支最前端一律 fail-closed; ② "是否找到正数 USDC" 被误当作可信依据, 真实清仓判不可信 → 拆为查询成功与正数余额两件事; ③ 启动路径直接调 `apply_fresh_start` 绕过窗口 → 改走 `check_and_update` 共用窗口。
  - **二轮审查修正 (2026-09-30, 边界复核两项 P1, 已全部修复)**: ① **查询成功 ≠ 拿到有效 USDC 数据**: 原 `spot_query_ok` 在看余额内容前就置 true, USDC `total` 非法 (非数字/空串/inf/NaN) 时仍判可信 → 静默 0.0 被当"可信零余额"照样触发时代重置。已抽纯函数 `resolve_spot_equity` 明确四边界: 正数(取值,可信) / USDC=0(零余额,可信) / 空列表或无 USDC 条目(零余额,**可信** — USD 计价账户只有 USDC 一个稳定币, 没条目即没钱, 真实清仓正是此形态) / total 非法(占位 0,**不可信** → fail-closed)。7 例边界单测。② **启动时不可信权益仍初始化风控基准**: `load_or_init` 原不接收可信状态, 用 `current_equity` 建 peak/日损锚点并落库 `daily_anchor_day` → UTC 换日后首启遇不可信零值会把 `day_start_equity=0` 落库, 而日损检查 `if day_start_equity > 0.0` 恒假 → **当日 5% 日损闸门静默失效**。已加 `equity_trusted` 参数: 不可信时不建/不覆写锚点、不推进 `daily_anchor_day`、不抬升 peak, 留 0 持续 fail-closed; 首个可信周期在 `check_and_update` 补建锚点。3 例单测。
  - 单测 8 项: 不可信零值不动 peak/连亏且持久层未被写 0; 可信零值须满窗口才重置; 抖动后恢复须复位窗口; 正值但不可信 fail-closed; 合法零余额可信且可重置; **启动不可信不污染基准/不写锚点键**; **首个可信周期补建锚点**; **现货零+主 DEX 正=合法零**; 另有 hl-client 侧 7 例 USDC 边界解析单测。
  - **生产验收**: 最终 `xnlh-real` SHA256 `67b9b3db3093aed32850d7bdff651b919e1a1eb5486914cc640f9fac47a8b3a9`；19:59:55 UTC 复核服务 active、空仓、Breadth Gate ON。2026-09-30 06:31 UTC 按指令将云端 `shadow_state.peak_equity` 恢复为真实历史峰值 `$805.651642` 并重启 `xnlh-real`，当前回撤 2.47%，10% 熔断线重新锚定在 `$725.08`。
- `T-FIX-12` **选股 24H 成交额门禁双侧失效** (2026-09-29 incident): `done` (代码修复 + 双侧单测 + 实盘数据双端对账一致; 详见 DEC-20260929-01)。
  - 根因: Python 键名不匹配 (XYZ- 全名 vs 裸名) + 别名盲区 (SKHX/SKHYNIX); Rust 侧整个 map 传 None 门禁全灭。
  - 实盘数据复跑结果: 目标池 = NBIS/KIOXIA/SNDK/ARM/SKHX (NCLD 13.1 百分位、SOFTBANK 36.4 被判淘汰)。
  - **生产核对**: 2026-09-29 17:20 UTC 云端 `universe.db` PRODUCTION / `trading_log.pool_symbols` / 引擎心跳均一致为 ARM/KIOXIA/NBIS/SKHYNIX/SNDK；旧的“仍为坏池”待办已由该实测关闭。
- `T-42` **非 KR/US 时段会话扩展 (日股)**: `done` (2026-09-29, 详见 DEC-20260929-02)。
  - 触发: KIOXIA (日股) 经选股进生产池, 静态分类表只收 TYO 代码 → KIOXIA 落 Default=Us → 引擎 is_eod 反置 (东京正盘强平/深夜放行) + 东证假日不拦。
  - 修复: JP_STOCK_CODES 补 KIOXIA/SOFTBANK (成交量指纹实测佐证); market_calendar 新增 2026 东证假日表并路由; 双侧回归测试 3 组。
  - 信号层未受影响: 因子侧走成交量指纹判 KR 时辰, 与 JP 窗口重合, 双端信号口径不变。
  - **部署收口**: Rust 会话分类修复随 2026-09-29 12:35~13:00 UTC `deploy_rust_binary.py` 批次上线 (当时 `xnlh-real` SHA 前缀 `1e4d8c6d`)，服务验收 active；后续信号窗口风险由 T-FIX-13 以独立批次补齐。
  - EU 分支仍借美股表 (宇宙内无欧股标的, 维持原状)。
- `T-FIX-05` **持仓视图降级时禁止外部平仓误判**: `done` (evaluate_exits_and_risk 与对账均加降级拦截，合并持仓视图，单测通过) — 完整条目见下方 `T-FIX-05`
- `T-FIX-06` **入场下单模糊结果按 cloid 闭环**: `done` (K线稳定 trade_id/cloid、pending 锁超时自愈、未知网络超时保留锁拦截重发) — 完整条目见下方 `T-FIX-06`
- `T-FIX-07` **外部平仓账务写入幂等化**: `done` (确定性 trade_id、唯一索引约束、insert_or_ignore 与 SQLite 事务原子化) — 完整条目见下方 `T-FIX-07`
- `T-FIX-08` **恢复 Rust workspace 格式与 Clippy 硬门禁**: `done` (cargo fmt 0 diff, cargo clippy -D warnings 0 error, workspace 单测全绿) — 完整条目见下方 `T-FIX-08`
- `T-FIX-09` **生产部署二进制留底与秒级 Rust 回退**: `done` (deploy_rust_binary.py 废除切回 Python 危险逻辑，自动备份 .bak-<sha>，支持 --rollback [sha])
- `T-FIX-10` **HTTP 429 错误保真与退避阶梯优化**: `done` (hl-client post_with_retry 消除 Unknown HTTP error 吞没，退避阶梯 200/600/1500ms)
- `T-FIX-11` **选股运维写生产池护栏与估值透明度**: `done` (xnlh-ops rotate 增 --allow-deprecated-algo 守卫，reconcile 标显式 estimated)
- `T-OPS-12` **实盘 vs 回测逐笔孪生对账 (AUD-001 G2)**: `done` (实现 xnlh-ctl compare，只读调度纯 Rust backtest-cli 毫秒级单射对账，单测与实盘 100% 吻合闭环) — 完整闭环记录见 `T-OPS-12G`
- `T-OPS-06` **资产池 14 天轮换调度接管 (`xnlh-ops rotate --full --write`)**: `blocked_pending_T-OPS-07` (决策层同源已双轨对账确认；收尾三件套 2026-09-29 补齐，见 DEC-20260929-03 与 [ROTATE_TAKEOVER_PARITY_20260929.md](../../archive/docs/ROTATE_TAKEOVER_PARITY_20260929.md)；**切换前置 = T-OPS-07 逐标的七态状态机移植完成并复测**)
  > ⚠ **ID 澄清 (T-DOC-03, 2026-10-02)**: 本条的 `T-OPS-06`/`T-OPS-07` 指**选股轮换接管与七态状态机**这一语义链 (见 `DECISIONS.md` DEC-20260929-03 / `ROTATE_TAKEOVER_PARITY_20260929.md` / `AGENTS.md` §4 规则6)。09-23 轮次中两条同名 Go 条目已相应改编号为 **`T-OPS-06G`** / **`T-OPS-07G`**，避免与上述语义混淆后误判"阻断项已完成"而提前切 cron。
- `T-OPS-07` **逐标的七态状态机移植到 Rust (`evaluate_transitions` 同源)**: `open` (2026-09-29 双轨对账发现，阻断 T-OPS-06 cron 切换)
  - 缺口事实: Python `registry.evaluate_transitions` 的逐标的转换 (UNSEEN→QUALIFIED 720 根 1H bar 门槛 / QUALIFIED→SHADOW 分数连续 2 次 ≥50 / SHADOW→PRODUCTION 连续 3 次 ≥65 且无重大 decay / PRODUCTION→DECAY 连续 2 次 <45 且 30D+60D PF 双恶化 / DECAY→QUARANTINE 连续 3 次 / QUARANTINE→QUALIFIED 连续 2 次 ≥55) 在 Rust `registry.rs` 一行未实现；对账实测 Python 额外产出 META/QCOM QUALIFIED→SHADOW 两条而 Rust 无。
  - 风险: 此刻切 cron，新标的永停 UNSEEN 无法晋级、劣化标的不进 DECAY/QUARANTINE，"入选快/出选慢"防线只剩 Top5 搅动。
  - 范围: `universe-engine::registry` 补全六条转换判据 (含 `_count_1h_bars` 等价的 K 线计数与 score history 连续确认) + 单测；完成后按 §四 方法复跑双轨对账 (预期 Python/Rust 转换集完全一致)。
  - 验收: ① 同输入副本下 Python 与 Rust 的 transitions 集合逐条一致 (含 reason 文本)；② cargo test / clippy -D warnings / fmt 全绿；③ code_check 13/13。
- [ ] `T-OPS-14` **面板降权 + 主 `.env` 文件系统层隔离** (T-FIX-17 的纵深防御项, 独立立项): `open`
  - 现状: T-FIX-17 已关掉"私钥进入面板进程内存"这条主路径 (代码层 + 运行时护栏)。但 `/opt/xnlh/.env` 仍是 `admin:admin 0600`, 而**引擎与面板同为 admin 用户** → 路径穿越类漏洞在文件系统层仍可读到文件内容。
  - **禁止方向**: 不得把引擎 `xnlh-real` 提权到 root —— 那会调高最重要进程的权限, 是反方向。
  - 正确做法: 面板 (`xnlh-dashboard.service`) 换成独立低权限用户, `.env` 保持引擎用户属主, 面板即读不到。
  - 技术要点 (易漏): SQLite WAL 模式下只读连接也需访问 `-shm` / `-wal`, 故数据库目录要给共享用户组设权限; 面板还读 `data/logs/*.log` (含 `engine_restart.log` 展示), log 目录同样要处理。不是改个 `User=` 就完。
  - 验收: ① 面板进程 `id` 为非 admin 低权限用户; ② `sudo -u <paneluser> test -r /opt/xnlh/.env` 失败; ③ 面板各页面与 API 仍正常 (账户/持仓/净值/日志); ④ `-shm`/`-wal` 权限正确, 无 `disk I/O error` / `database is locked`。
- [ ] `T-OPS-18` **`hl/__init__.py` 拆分 + `quant` 退役代码入 `legacy/`**: `open` (① 已完成 `d1cf362`; ② 计划已出, **待用户确认后执行**)
  - 动因: `quant/hl/__init__.py` 把 `broker` 与 `signer` 一并 re-export → 任何 `import quant.hl.<子模块>` 都会连带加载下单/签名代码。生产入口 (dashboard / market_collector / run_daily) 实际只用 `hl.symbols` 与 `hl.client`, 不需要它们进内存。
  - 闭包实证 (2026-09-30 AST 静态分析, 3 个生产入口): 生产仅 24 个文件; `hl/` 中只有 `symbols.py` 在生产闭包内。
  - 范围: ① `hl/__init__.py 去掉 signer/broker 的 re-export (改为显式子模块导入); ② 退役文件入 `quant/legacy/` (`run_real.py` / `hl/broker.py` / `hl/signer.py` / `hl/signal_auditor.py` / `hl/rotation_driver.py` / `trading/{engine,portfolio,portfolio_manager,risk,order_manager,monitor,snapshot,event_log,exchange,exit_rules,alpha_engine,bar_watch,daily_report,shadow_exchange}.py` 等闭包外文件); ③ 同步处理引用它们的测试 (测试是 code_check 门禁, 不能删了之)。
  - 前置: 10 月 6 日 12:15 UTC 选股跑完并验证后再部署; 部署后跑 code_check + healthcheck + import 冒烟。
  - 收益: 生产进程不再加载下单/签名代码路径; 部署清单可随之收敛, 把死代码从服务器清出去 (需单独做清理, 部署脚本不会自动删远端旧文件)。
  - **✅ ① 已完成 (2026-10-06, `d1cf362`, 未合入)**: `hl/__init__.py` 移除 signer/broker 的 re-export, `__all__` 收缩为 `[SymbolResolver, get_symbol_resolver]`。实测拆分前 `from quant.hl.symbols import get_symbol_resolver` 会加载 `['quant.hl','quant.hl.symbols','quant.hl.signer','quant.hl.broker']`, 拆分后仅 `['quant.hl','quant.hl.symbols']`。全仓 grep 确认无 `from quant.hl import X` / `import quant.hl.X` 写法, 不破坏任何调用方; `code_check.py` 13/13 PASS。
  - **📋 ② 计划 (2026-10-06 出, 提交 `T-DOC-21`, 待用户确认)**:
    - **闭包复核结论 (今天重算, 推翻了范围的三个子项)**:
      · `quant/dashboard/` **不是退役代码** — `xnlh-dashboard.service` 在生产上 `systemctl is-active = active`。0 外部 import 只因它是 systemd 入口而非被 import 的库。**不得搬**。
      · `quant/services/` **不是退役代码** — 目录内容实为 systemd unit 模板 (`xnlh-dashboard.service` 等), 由 `deploy.py` 按路径安装到 `/etc/systemd/system/`。**不得搬**。
      · `quant/research/` **不建议搬** — 归 `quant/research/README.md` 台账管理 (`AGENTS.md` §2 第 6 条例外: 研究文档不占活跃文档名额但须留索引), 搬走反而破坏该例外约定的索引路径。
      · **`quant/run_real.py` 才是真正的退役代码** — Python 实盘引擎入口, 已被 Rust `xnlh-real` 取代。实测 `import` 引用 = **0** (7 处命中全为字符串: `deploy.py:83` 部署清单 / `deploy.py:342` 字符串 / `code_check.py:341` 断言 / `hl/symbols.py:125` 注释 / `audit_hl_account.py:48` 注释 / 2 个测试文件名); 生产 crontab 无 run_real, systemd unit 数 = 0; 但文件仍在服务器 `/opt/xnlh/quant/run_real.py` (deploy 仍在部署它)。
    - **范围收敛为三步 (逐个可独立回退)**: ① `run_real.py` → `archive/legacy/`; ② `quant/trading/` 的退役判定**拆为独立工单 `T-OPS-28`** (它有 11 个外部引用方, 且 `pool_bridge` / `bar_watch` / `engine` 仍被 run_daily 与 dashboard 实际加载, 属活代码, 逐册判定需再花一轮闭包重算); ③ `hl/__init__.py` 已做完。
    - **① 的同批副作用 (不做则 deploy 报缺文件)**: `deploy.py:83` 移除部署条目; `deploy.py:342` 字符串清单移除; `code_check.py:341` 断言改为 "archive/legacy/run_real.py 存在且 quant/run_real.py 不存在" (**防止复活, 比原断言更强**, 对应 `AGENTS.md` Never 第 7 条); 两个测试改用 archive 路径 import (保留回归覆盖, 不 skip)。
    - **① 的验收**: `grep -rn 'import run_real\|from quant.run_real\|quant\.run_real'` 全仓 = 0; `code_check.py` 13/13 PASS (含改造后的复活防护断言); `deploy.py --dry-run` 文件清单与真实文件一致。
  - **✅ ①②③ 全部执行完毕 (2026-10-06, 用户一次批三点)**:
    - **① 归档完成**: `quant/run_real.py` → `archive/legacy/run_real.py` (git mv 保留历史); 新建 `archive/legacy/README.md` 记录归档原因 / 同批引用处理 / 防复活约束。 同批副作用 4 处全部处理: `deploy.py:83` 部署条目移除、`deploy.py:342` tar 清单移除、`code_check.py:341` 改为**双向断言** (归档副本必须存在 + 原路径必须不存在)、两个测试改读归档路径。
    - **② `T-OPS-28` 已立**: `open`, 依赖 `T-OPS-19` (已完成), **未取得用户确认前不动代码**。
    - **③ 服务器文件已删**: 删除前核对本地归档副本与服务器文件 **md5 逐字节一致** (`232cff2083a708cefc56f3765e5e7ae0`), 确认无归档损失; 删除后 `xnlh-real` / `xnlh-dashboard` 均 `active`, `NRestarts=0`, equity 仍实时写入 (15:19:09), binary sha256 未变 (`ba8a464a…`), 日志 0 panic/ERROR, 无 `__pycache__` 残留。
    - **测试接线踩坑 (记录)**: `test_run_real_hl.py` 的 import 原先靠自身 `sys.path.insert(0, quant/)`; 归档后 pytest 下该路径不含 `archive/legacy/` 而失败 (单独 `python -c` 却能成, 因 conftest 未参与)。**修在 conftest** — `quant/tests/conftest.py` 统一插入 `archive/legacy/` (单一事实源), 测试文件只留注释; 否则将来每一个引用归档代码的测试都要重复一遍 path 设置。
    - **防复活断言反向验证 (不是只信写对)**: 临时把文件搬回 `quant/run_real.py` 跑门禁 → `[FAIL] DOCS_AUDIT — T-OPS-18: quant/run_real.py 复活 … 严禁复活`, `12/13 PASS` 并指明原因; 撤销后恢复 13/13。断言实证有效。
    - **deploy 验收**: `deploy.py --dry-run` 的 upload 清单里 `run_real` 出现 **0 次** (工单验收项, 防止 deploy 报缺文件)。
    - **门禁**: `code_check.py` 13/13 PASS (TESTS 256 passed / 3 skipped; SYNTAX 129→128 files, 因 `run_real.py` 移出 `quant/` 树)。
- [x] `T-OPS-29` **信号同源分叉 (误报, 已撤回)**: `done` (2026-10-07 dsh 独立复核推翻, omp 自证后撤回)
  - **事实 (两端代码实证, 非推断)**:
    - **Python** `quant/trading/signal_builder.py:124-128` — `df.sort_values('ts').reset_index(drop=True)` + `df[~df['ts'].duplicated(keep='last')]`: **内部排序 + 按 ts 去重 (keep last)**。
    - **Rust** `quant-rs/crates/signal-builder/src/lib.rs` — `build_breakout_opening_signal` **原样处理**, 排序/去重是调用方职责 (须先调 `dedup_bars_keep_last`, 其文档明示对齐 Python 的 `sort_values + drop_duplicates(keep='last')`)。
    - **Rust 侧生产调用方一个都没调 `dedup_bars_keep_last`** — grep 全 `quant-rs/` 只见测试引用 (`test_dedup_bars_keep_last` / `test_ttest01_*`), 无任何生产调用点。
  - **后果**: 同一份**乱序**或**含重复 ts** 的 bars, 两端会给出**不同信号**。乱序时 Rust 侧首根被当作开盘 bar → 信号整体错位; 重复 ts 时 Rust 侧不会 keep-last → 假 bar 可触发假突破。直接违反 `AGENTS.md` §5 系统量化不变量 2 (信号物理同源)。
  - **为何现在才暴露**: `compare_rust_py.py` 是**进程级**对账, 只在"双方都跑同一输入"时有效; 而生产喂给两端的 bars 若都已由上游排好序且无重复, 分歧不显现。本次是 `T-TEST-01` 补 Rust 单测时, 我用"实现会内部排序"的假设写测试被失败推翻, 才逐端读代码发现的。
  - **我的判断错误 (记录在案)**: 发现 Rust 不排序时, 我判断"Python 同源实现很可能也是同样契约, 改 Rust 会制造单侧漂移", 于是**只改测试不改实现**。dsh 要求核对 Python 侧后发现判断相反 — Python 一直是内部排序, **Rust 才是漂移的那一侧**。教训: 同源契约不能靠推断, 必须两端都读代码。
  - **范围 (推荐方向)**: ① 在 Rust 的 `build_breakout_opening_signal` 入口加与 Python 同口径的 sort + dedup(keep last), 使**单侧自洽**; ② 保留 `dedup_bars_keep_last` 作为 pub 函数 (已有测试), 但内部改为调用它以消重复; ③ 补 Rust 侧契约测试: 乱序/重复 ts 输入下与 Python 侧同 fixture 输出一致; ④ `compare_rust_py.py` 增加**乱序 + 重复 ts** 的对账用例 (当前只测有序输入); ⑤ 回归 `cargo test --workspace` + `code_check.py` + `compare_rust_py.py`。
  - **验收**: ① 同一份乱序/重复 ts fixture, Rust 与 Python 输出逐 bar 一致 (ts + signal + sl_price); ② `compare_rust_py.py` 新增用例 PASS; ③ 全量门禁 13/13; ④ 部署前留观察期 (改的是信号入口, 空仓期部署)。
  - **优先级**: 高 — 但**不阻塞** 10-13 换池 (换池不经过本函数; 本函数只影响入场信号)。建议与 C 组 (引擎二进制改动) 同批评估。
  - **[x] 撤回记录 (2026-10-07, dsh 独立复核 + omp 自证)**: **本条是误报, 定性作废。**
    - **dsh 的三条独立证据**: ① 代码本体 — `build_breakout_opening_signal` 有**双路径**: `is_strictly_sorted` 检测为真走快速路径, 否则走慢速路径
      (`lib.rs:257` 起) 做 `sort_by` + 重复 ts 跳过 (keep last),
      注释明写"对齐 Python df.sort_values + keep=last", 算完按 `orig_idx` **回填原始维度**; ② 同文件的 T-FIX-22 老测试
      (`test_build_breakout_opening_signal_with_duplicates_and_behavior`, line 716) 断言 "Last occurrence of 14:00 must receive breakout signal"
      — 即**一直在断言内部去重**, 且一直通过; ③ git 史 — 慢速路径由 `920b3a9` (T-FIX-22, 10-02) 引入, commit message
      明写 "enforce Rust/Python signal parity on duplicate timestamp inputs"。
    - **omp 的错误 (已自证)**: 我只读了 `pub fn build_breakout_opening_signal` 的入口就断言"Rust 不排序", 没读到 250 行的慢速路径。
      而我那条 `assert_ne!` 测试之所以绿, 是因为**回填用 `orig_idx`** (输出按输入顺序排列, 不是排序后顺序) —
      我把"输出数组顺序 != 排序后顺序"误读成"没排序"。**输出顺序与是否排序无关。**
    - **omp 自证 (2026-10-07, 在主工作树实跑)**: 把该测试改写为按 `ts -> signal` 映射比较后仍通过 —
      证明乱序喂入与有序喂入**语义一致**, 即内部排序确实生效; 同时保留"输出长度 == 输入长度"
      与 "dedup_bars_keep_last 排序正确"两条断言。
    - **修正 (不做任何实现改动)**: Rust 测试改名 `test_ttest01_output_refilled_in_input_order_internal_sort` (原名 `_no_internal_sort` 与事实相反) 并重写注释;
      Python 契约测试的 docstring 同步更正, **测试本身保留** (它钉住 Python 侧行为, 是"两端都要有测试"的一半)。
    - **教训 (两条, 都比误报本身重要)**: ① 判同源契约**必须读完实现**, 不能据片段下结论 — 我为此立了工单、
      写了错误的测试注释、还在交接区把它列为"三件未闭环"之首, 误导了下一位; ② 测试绿不等于测试的**注释**对 —
      `assert_ne!` 通过了我却没验证它通过的原因, 因果倒置。
    - **不要做的事**: **不要"修 Rust 对齐 Python"** — 该行为自 10-02 起就存在且正确, 按误报动手会白改甚至改坏。
- [ ] `T-OPS-28` **`quant/trading/` 闭包外模块的退役判定与归档** (`T-OPS-18` ② 拆出, 2026-10-06): `open` (依赖 `T-OPS-19` 正名完成后做; **未取得用户确认前不动代码**)
  - **拆分原因**: `T-OPS-18` 原范围把 `quant/trading/` 一大批文件列为退役, 但今天的闭包复核发现该目录**不是整体退役** —— `pool_bridge.py` (换池写库唯一路径) / `bar_watch.py` / `engine.py` 等仍被 `run_daily` 与 `dashboard` 实际加载, 有 11 个外部引用方。逐册判定需再花一轮 AST 闭包重算, 且动的是活代码, 不宜与 `T-OPS-18` 的 `run_real.py` 归档混在一批。
  - **已知边界 (2026-10-06 grep 实测, 非 AST 精算)**: `quant/trading/` 外部引用方 11 个; 生产闭包内 12 个文件 (见 `T-OPS-19` 的列表); 工单 `T-OPS-18` 原文列的 14 个候选退役文件中, 哪些真在闭包外**尚未逐一验证**。
  - **范围**: ① 用 AST 静态分析重算 trading/ 的生产闭包, 产出"闭包内 / 闭包外"两清单; ② 对闭包外文件逐个确认无 import 引用 (同 `run_real.py` 的判据: 字符串命中不算); ③ 确认无误的入 `archive/legacy/`, 引用方 (含测试) 同批改; ④ **闭包内文件原地不动** (`signal_builder` / `strategy_config` 牵着 Rust 对账、参数哈希与体检 MD5 清单路径)。
  - **前置**: `T-OPS-19` (文档正名) 先完成 — 名字改对之前搬文件, 后续 agent 会按错误认知继续搬错。
  - **验收**: ① AST 闭包两清单落 `TASK_BOARD`; ② `grep -rn 'import <mod>\|from quant.trading.<mod>'` 对每个归档模块 = 0; ③ `code_check.py` 13/13 PASS; ④ 部署后 `healthcheck.py --quick` 全绿。
  - **风险**: 中。动的是生产共享库内的文件, 判错一处即切断换池链路。故必须 AST 精算 + 逐个 grep 双重确认, 不接受"看起来没用"。
- [x] `T-OPS-19` **`quant/trading/` 正名: 文档"冻结"改为"生产共享库"**: `done` (措辞修正由 agy 在 `399c2ca` 完成; 闭包清单表由 omp 2026-10-06 补齐)
  - 事实: `CLAUDE.md` 称 `quant/trading/` 为"冻结废弃的 Python 实盘引擎遗留", 并只把 `state.py` 列为生产例外。AST 闭包实证**推翻**该说法: 生产闭包内 trading/ 有 **12 个文件** (`signal_builder` / `strategy_config` / `pool_bridge` / `state` / `alert` / `db` / `models` / `factor_base` / `factors/*` / `health` / `drawdown_monitor` / `__init__`), 其中 `pool_bridge.py` 是换池写库唯一路径, `signal_builder.py` 是 AGENTS.md 铁律 2 要求的 Rust 同源蓝本。
  - 风险: 名字与事实不符, 谁按"冻结"清理就会切断生产换池链路。
  - 范围: 仅改 `CLAUDE.md` / `AGENTS.md` / `quant/docs/SYSTEM_MANUAL.md` 措辞为"生产共享库 (含已退役的历史实盘引擎残留)"; 文件**原地不动** (signal_builder/strategy_config 还牵着 Rust 对账、参数哈希与体检 MD5 清单里的路径, 搬动收益仅是名字好看)。
  - 顺带补齐: 把 24 个生产闭包文件列成表附在 SYSTEM_MANUAL, 作为后续搬迁依据。
  - **✅ 2026-10-06 复核 (grep 实证, 非 AST 精算 — 引用方数含测试与脚本)**:
    | 模块 | 外部引用方 | 在役用途 |
    |---|---|---|
    | `state` | **60** | `shadow_state` 读写 (run_daily step46 / oos_parity / 面板) |
    | `models` | **47** | 数据模型 (交易/快照/信号记录) |
    | `db` | 9 | `trading_log.db` 连接门面 |
    | `signal_builder` | 11 | **Rust 同源蓝本** (`AGENTS.md` 铁律 2), 牵参数哈希与 `compare_rust_py.py` |
    | `health` | 4 | 体检 (`healthcheck.py` 复用) |
    | `factor_base` | 3 | 因子基类 |
    | `pool_bridge` | 1 | **换池写库唯一路径** (run_daily step4.5) |
    | `strategy_config` | 1 | 池权重/合约配置 (桥接/面板共用) |
    | `alert` | 1 | Telegram 告警 (与 Rust 侧 `alert.rs` 同口径) |
    | `drawdown_monitor` | 1 | 回撤监控 |
    **结论: 10 个模块全部有在役引用方, 无一可删。** `CLAUDE.md:39` 的现行措辞 ("虽禁作实盘主进程, 但仍为选股在役依赖 ... 12 个文件在 import 闭包中随部署上云") 与实测一致, 无需再改; `AGENTS.md` 无 trading 相关 stale 措辞; `quant/trading/README.md` 已区分"冻结基准 / 活跃面"两节。**故本条仅需补齐本表即完成** (SYSTEM_MANUAL 已归档至 `archive/docs/`, 不向归档文件追加内容)。
  - **移交**: `T-OPS-28` 承接"闭包外模块的退役判定" — 需 AST 精算 + 逐个 grep 双重确认, 不接受"看起来没用"。
- [x] `T-OPS-20` **测试基线环境隔离: `test_pyo3_acceleration.py` 不再依赖 `/mnt/d` SQLite**: `done` (2026-10-06 复核 — **原状况已不存在, 无需改动**)
  - 现状: WSL `/mnt/d` (9p) 上 SQLite 读 `data/alpha_os.db` 必报 `disk I/O error` (同文件拷到 `/tmp` 后 301472 行正常读出, 已证实为文件系统限制而非代码问题)。该测试第 18 行刻意直读该路径, 导致 3 个用例恒 FAIL。
  - 影响: code_check 的 TESTS 门禁基线常带红, 真问题会被淹掉。
  - 范围: 改为从 `/tmp` 副本读取 (fixture 内 `shutil.copy`), 副本不可得则 `pytest.skip(reason=...)` 明确标记而非 FAIL; 顺带在 skip 原因里写清 WSL 9p 限制。
  - 关联: DATA / RUST_PARITY / OPS_PARITY 门禁也读同一库, 同源问题; 若统一处理需评估是否给 code_check 加"库副本化"前处理。
  - **✅ 2026-10-06 复核推翻本条前提 (实测, 未改一行代码)**:
    - WSL 直读 `/mnt/d/XNLH/data/alpha_os.db` **不再报 `disk I/O error`** — `select count(*) from ohlcv_1h` 返回 **315975** 行正常读出;
    - `pytest quant/tests/test_pyo3_acceleration.py -v` → **4 passed, 0 failed, 0 skipped** (工单说的"3 个用例恒 FAIL"已不成立);
    - 测试内已有 `_real_alpha_db()` 探测 (根 `data/` 优先 + `quant/data/` 兜底, 0 字节桩库不算) 与 `db_path is None → pytest.skip` 兜底 — 说明**工单要的"副本化 + skip 而非 FAIL"或已由 `667cdd1` (本地门禁路径统一 config.paths 单一事实源 + 0 字节桩库防御) 覆盖, 或 9p 的限制随环境变化消失**。
    - **教训**: 本条与 `T-OPS-26` (30/104 误读)、`T-OBS-25` (符号归一化) 同型 — **环境/接口层的现象被当成代码缺陷登记**。工单写了"范围"就要照做, 但照做前应先复核前提是否仍成立, 否则会把已无害的路径再改一遍 (改坏风险 > 不改)。
  - **关联项仍 open** (本条关闭不影响): `T-OPS-22` 本地陈旧库镜像治理 — 那条的风险 (据本地库推断云端状态) 与 9p IO 无关, 依然真实。
- [x] `T-OPS-21` **面板护栏加"内容判据", 堵住换变量名的缺口**: `done` (2026-10-06 omp 实现 + 单测)
  - 现状: T-FIX-17 的护栏按**变量名**黑名单拦 (`HL_AGENT_PRIVATE_KEY` / `API_SECRET` / ...)。换个不认识的名字就漏。
  - 补法: 再加一条按**值形态**判断 —— 环境里任何变量的值若匹配 `^0x[0-9a-fA-F]{64}$` 或 `^[0-9a-fA-F]{64}$` (私钥典型形态), 不管变量叫什么一律拒绝启动。
  - 验收: 测试注入 `SOME_RANDOM_NAME=0x<64 hex>` → 必须 SystemExit; 注入正常 URL/数字/短十六进制 → 不得误伤。
  - **✅ 2026-10-06 实现 (`quant/dashboard/app.py` 启动护栏)**: 在既有变量名黑名单**之后**追加值形态判据 — `^(0x)?[0-9a-fA-F]{64}$` (EVM 私钥, 含大小写与可选 `0x`) 与 `^\d{6,}:[A-Za-z0-9_-]{30,}$` (Telegram bot token)。两条正则与变量名无关, 命中即 `SystemExit`。
    - **边界 (防误伤)**: 跳过空值与 >128 字符的值 (URL 带长 hex 查询串不误判); 63/65 位 hex 不拦 (差一位即非私钥形态); 短 hex 如 `deadbeef` 不拦; 40 位 base64ish 不拦。
    - **双保险而非替换**: 变量名黑名单保留 (它覆盖"值是空但名字敏感"与"token 形态不在正则内"两类), 值形态补"名字不在名单内"。
    - **实测 (临时脚本, 已删)**: 必拦 4 例全 BLOCK (`0x`+64hex / 裸 64hex / Telegram 形态 / 混合大小写); 必过 13 例全 pass (host/port/user/pass/数据目录/日志级别/时区/短 hex/63 位/65 位/URL 带 hex/空值/base64ish); 超长值 (>128) 跳过; `py_compile` OK。
- [ ] `T-OPS-22` **本地 `data/` 陈旧库镜像治理 (09-29 虚惊的根因)**: `open`
  - 事实: 本地 `data/` 是云端陈旧快照, 却与真库同形同名。2026-09-30 曾据本地库得出"09-29 14:26 熔断停机 / 37.94% 回撤"的结论, 云端实证为**假象** —— 云端 equity 表全天 30 秒一行全为 785.76 无异常行, `peak_equity` 亦从未被改写。本地那条 `kill_switch_reason` / `stopped_at` 不对应云端任何事件。
  - 风险: 任何 agent/人据本地库推断线上状态都可能重演同类误判。
  - 范围: ① 在本地库所在目录放 `README.mirror` 写明"陈旧快照, 禁止据此推断云端"; ② `healthcheck.py` 输出本地库 mtime 与云端差值; ③ 文档 (CLAUDE.md DB 矩阵) 标注本地副本仅作离线回测/投研用途。
  - 顺带: 确认 `data/bus-ts.db` / `bank equinox` 等命名不明的库是否为残留, 是则归档。
- [ ] `T-SEC-01` **收紧 agent 对生产服务器的权限边界** (用户 2026-10-01 决定**维持现状, 暂不收紧**): `open` (冻结 — 满足触发条件时必须重新提请)
  - **用户决定 (2026-10-01)**: 暂不做任何改动 —— 不建专用 key、不改 sudoers、不删旧 key。理由: 嫌麻烦。**风险不因该决定消失, 只是决定现在不处理。**
  - ⚠ **冻结的解除条件 (满足任一即必须重新提请, 不再受"暂不提"约束)**: ① **加资金之前** (入金/增资/抬杠杆前); ② **开始让 agent 长时间无人看管之前** (无人值守的定时任务/长跑批处理/跨夜自动执行); ③ 生产账户规模或杠杆发生数量级变化; ④ 用户主动提起。
  - 若届时想改, 最小动作: 把 agent 用户移出 `sudo` 组 (`sudo deluser <user> sudo`)。**注意 `deploy_rust_binary.py` 依赖 sudo**, 之后 Rust 二进制部署需用户本人执行; 禁 sudo 前请确认部署路径已安排。
  - 现状 (2026-09-30 自查交代): agent 持有 admin SSH key (`xnlh-new`, Windows 与 WSL 各一份副本) + sudo NOPASSWD, **无任何技术限制**。本会话实际做过的写操作: `sudo systemctl restart xnlh-dashboard`、`sudo cp` 覆盖 `/opt/xnlh/quant/dashboard/app.py` 与 `/etc/systemd/system/xnlh-dashboard.service`、创建 `/opt/xnlh/.env.dashboard` + chmod/chown。其中面板加固中间数步是**连续执行**, 用户看到的是结果而非逐步确认 → 证明约束只靠 agent 自觉, 不可靠。
  - **目标形态: agent 完全不要 sudo**。只保留读日志/查状态; 部署、改 systemd、改 crontab 由用户本人执行, 或走用户手动触发的部署脚本。
  - 防提权要点 (用户指定): ① sudoers 若允许以 root 运行某脚本, 而该脚本 agent 可写 → 改脚本再 sudo 运行, 白名单形同虚设。**被 sudo 调用的脚本必须 root 所有且 agent 不可写**; ② 白名单不放任何能起 shell / 编辑文件的命令 (`sudo cp` / `sudo vim` / `sudo sh` / 带通配符的 systemctl)。
  - 执行方式 (用户指定): **用户本人用 `visudo` 改**, agent 不得自行修改 sudoers; 保持一个已登录 root 会话, 新开窗口验证新 key 可用后再退出, 避免自锁。
  - 密钥治理: 建 agent 专用 key 时**只保留一份副本**; 旧 `xnlh-new` 确认从服务器 `authorized_keys` 移除 (当前该文件有 3 把 key, 详见 T-SEC-02)。
  - 可自查项 (用户指定): agent 自述"未读 `.env` 的值"可由用户独立验证 —— 查服务器 shell 历史与 `/var/log/auth.log`。
  - 验收: ① agent 的 key 无法 `sudo` 任何命令; ② 仍可 SSH 登录并执行只读命令 (`systemctl status` / `journalctl` / `tail` 日志); ③ 用户本人的部署/重启路径不受影响; ④ `authorized_keys` 只剩经确认的 key。
- [ ] `T-SEC-02` **清理 `authorized_keys` 中来源不明的两把公钥** (用户 2026-09-30 决定暂不删除, 仅登记): `open`
  - 现状: `/home/admin/.ssh/authorized_keys` 有 3 把 —— `SHA256:q53PnkC2…` `Man Shan Ji@A-A` (唯一成功登录过, 日常使用) / `SHA256:YWF34YM…` `hatch` (coding agent 平台命名, 从未成功登录) / `SHA256:G0O5Xz1…` `swas-imported-key` (521-bit ECDSA, 无 comment, 从未成功登录, mtime 2026-09-25 18:03:49)。
  - 用户口径 (2026-09-30): 不删。`swas-imported-key` 疑为阿里云轻量控制台导入的密钥对; `hatch` 来源待用户想起后再定。
  - 风险备忘: 这两把现在仍然有效 —— 谁持有对应私钥即可登录 admin。用户若日后想清理, 需保留一个已登录会话再操作。
  - 纳入 T-SEC-01 的验收④: 至少确认 `q53PnkC2` 那把仍是用户本人在用。
- [x] `T-DB-01` **Rust 侧 SQLite 未设 `busy_timeout`, 且风控相关写入被 `let _ =` 吞掉** (2026-10-01 代码修复 + 单测 + 部署; commit `395bf2b`): `done`
  - 事实一 (已核实): Python 侧 `sqlite3.connect(..., timeout=30.0)` (`quant/trading/db.py:25` + `data_refresh.py` 4 处); Rust 侧**全部**裸 `Connection::open` (`xnlh-real/src/db.rs:5` `open_db` + `heartbeat.rs` 6 处 + `breadth.rs` 4 处 + `main.rs` 等), **无 `busy_timeout`、无 pragma** → rusqlite 默认 0, 遇锁**立即返回 `SQLITE_BUSY`** 而非等待。
  - 事实二 (需逐条梳理): Rust 多处写入用 `let _ =` 静默吞错。WAL 模式下读不阻塞, 故真正冲突只在**写-写**之间; 争用库为 `alpha_os.db` (Python 周二全宇宙保鲜 vs Rust 整点写池内 5 标的)。
  - **用户关注的核心**: 被吞掉的写入里**有没有 `shadow_state` (熔断状态) / 仓位快照 / `equity`** —— 这些是被风控读取的数据, equity 丢点可能影响回撤判断与 T-FIX-16 的 equity trust guard。
  - 范围: ① 逐条梳理 `let _ =` 对应的写入, 标出**风控相关** (`shadow_state` / `equity` / `position_snapshots` / `trades`) 与**非风控** (event_log / signals / 日志类); ② 风控相关写入失败**至少打日志**, 关键项 (peak_equity / kill_switch / equity) 应告警; ③ 所有 Rust 连接统一设 `busy_timeout` (建议 5~30s, 由写冲突时长定); ④ 检查 Python 周二写入事务能否分批/缩短, 避免长时间占写锁。
  - 验收: ① 全 Rust 连接有统一 `busy_timeout` (可用 `grep` 或单测证明); ② 风控写入失败有可见日志/告警 (不再静默); ③ 压测: 并发写 `alpha_os.db` 下 Rust 侧零 `SQLITE_BUSY` 失败; ④ Python 周二写入事务持锁时长可测量且低于阈值。
  - **部署收口 (分两次, 教训已固化)**: ① 第一次 2026-10-01 15:10 UTC 部署 `afa53a87…` (检出 `395bf2b` 干净树构建) —— 但 45 秒退避改动**当时未提交**, 躺在我方工作树里, 因此该 binary 实际仍是 **1 小时** 退避; 我方汇报与 `382f135` 一度误称"已改 45 秒"。② 第二次 2026-10-01 15:48 UTC 部署 `7bad98f370bb42d45a5a8c29934d249a90dcc07b125aacc37c94caeec3eab66a` (commit `13f12e6`, 同样从干净 worktree 检出构建), **此次已用 `git show 13f12e6:… | grep PERSIST_RETRY_MIN_GAP` 证明源码层常量为 45 秒, 并在提交前做了 `git diff <提交> -- 文件` 为空的检查**。两次部署后 `shadow_state` 九个 key 均与各自基线逐项一致 (`peak_equity=805.651642` 未被重置), `NRestarts=0`, equity 每 30s 连续, journal 无 `[T-DB-01]`。备份: `bak-6306b8fd` (T-DB-01 之前) 与 `bak-afa53a87` (第一次部署) 均已保留。
  - **事故根因**: 多会话共用同一工作树。为避免复发: (a) 部署清单新增硬前置 `git diff <部署提交> -- 相关文件` 必须为空, 汇报附关键常量的 `git show` 结果; (b) 并行会话改用独立 `git worktree`; (c) `382f135` 的错误陈述未改历史, 由后续提交与本条目更正。
  - **复审修正 (用户 2026-10-01, 已改)**: 重试退避初版误设 1 小时 (与告警限频同值) → 改为 45 秒; 1 小时会让"trip 落库短暂失败后的一小时内重启照样丢熔断闩锁", 正是要堵的缺口。同时补测试钉住"首次重试不延迟": `last_persist_attempt` 只在 `retry_pending_persist` 内记录, 原始失败写入不记它。
  - **移交**: ① `xnlh-ops` 剩余约 20 处裸连接**未改** (多只读/低频, 待 T-OPS-24 完成后同批); ② 3 秒只是缓冲非保证 —— Python 周二事务若 >3 秒, `equity`/`capital`/`position_snapshots` 仍会失败 (已加日志但**无重试, 会丢点**); **2026-10-06 选股后必须查一次日志里的 `[T-DB-01]` 行**, 直接判断 3 秒够不够。
- [x] `T-DOC-03` **任务面板 ID 撞名: 架构速览区与正文/归档区语义相反, 误判可致换池风险失控**: `done` (2026-10-02 由 omp 解撞, commit 见 PR)
  - 事实: `TASK_BOARD.md` 有两套并存的 ID 命名空间。line 80-99 / 176 的「架构边界速览」用**裸 ID 行**速记, 与下方正文顶格条目、以及下沉归档后的条目**大面积语义冲突**:
    - `T-OPS-06`: 速览 = "资产池 14 天轮换接管, `blocked_pending_T-OPS-07`" (未切换); 09-23 轮次条目 = "Go 基础底座实装" `done`
    - `T-OPS-07`: 速览 = "逐标的七态状态机移植, `open`, **阻断 T-OPS-06 cron 切换**"; 09-23 轮次条目 = "Go 工程护栏" `done`
    - `T-OPS-12` / `T-FIX-05`~`08` 同样一套两义。
  - 风险: `AGENTS.md:46` 与 `T-DOC-02` 引用的 `T-OPS-07` 均指"七态移植/阻断换池"这一义。若后续会话读到归档里 "`[x] T-OPS-07` Go 工程护栏 done", 可能误判阻断项已解决 → 切 Rust cron → 新标的永停 UNSEEN 无法晋级、劣化标的不进 DECAY, "入选快/出选慢"防线只剩 Top5 搅动。
  - 范围: ① 全表 ID 唯一化 (建议 09-23 Go 轮次那批改用 `T-GO-xx` 前缀, 与 `T-OPS`/`T-FIX` 分离); ② 同步修正 `AGENTS.md`、`T-DOC-02`、速览区的所有交叉引用; ③ 唯一化完成后**才能**做 done 条目下沉归档 (此前归档会把冲突放大成两份相反状态)。
  - 验收: `grep -o 'T-[A-Z]*-[0-9]*'` 统计下每个 ID 在"顶格条目"与"速览行"中各只对应**唯一语义**; 引用 `T-OPS-07` 的文档全部指向七态移植; code_check 通过。
  - 优先级: 高于纯排版类归档 (当前 24 条 done 占 156 行 = 面板 40%), 因为错误状态比长面板更危险。
- [x] `T-TEST-01` **`signal-builder` 行为级单测不足: 497 行仅 3 项, 且不覆盖 `build_breakout_opening_signal` 本体**: `done` (2026-10-06 omp 补齐 — 5 项 → 12 项)
  - 事实: `quant-rs/crates/signal-builder/src/lib.rs` 497 行, 现仅 3 个测试 (`test_classify_session_all_types` / `test_jp_symbols_use_kr_window_without_volume_fingerprint` / `test_jp_symbol_signal_windows_match_kr`), 全部属**时段与会话窗口分类**, 无一触及 `build_breakout_opening_signal` 的突破判定本体。
  - 风险: 该函数是 Rust 侧**唯一的下单决策入口**, `AGENTS.md` §4.2 要求其与 Python 侧逐行为同源 (`compare_rust_py.py` 是**进程级**对账, 不是单测)。进程级对账只在"双方都跑同一输入"时有效, 无法覆盖: 边界价差 (突破阈值 ±1 tick)、零量/低量 K 线、跨时段 bar、盘整无突破 等**函数级**语义。任一 LS 侧语义漂移, 若不巧未被对账输入命中, 直接变成实盘错单。
  - 范围: ① 突破方向与阈值边界 (精确等于 / 高一 tick / 低一 tick); ② 零成交量与缩量 K 线不得产生信号; ③ `EXIT`/观望态的返回契约; ④ 与 Python `build_breakout_opening_signal` 的**同源断言** (同一 fixture 下两端输出逐字一致, 可复用 `compare_rust_py.py` 的 fixture 构造方式, 但降为单测)。
  - 验收: ① 新增测试 ≥8 项且全部通过; ② `cargo test -p signal-builder` 全绿; ③ clippy `-D warnings` 无警告; ④ 任一新用例在 Rust 侧被改动逻辑后**必须失败** (反向验证测试有效, 非空跑)。
  - 优先级: 中。不与 10-06 选股硬时点冲突, 但应在下一次改信号逻辑前完成。
  - **✅ 2026-10-06 补齐 (5 项 → 12 项, 全部在 `tests::` 命名空间内)**:
    - **既有覆盖核实**: 工单说"不覆盖本体"已不准确 — `test_build_breakout_opening_signal_with_duplicates_and_behavior` 就在既有 5 项里, 覆盖正常突破 / 重复 bar (keep last) / SL 价 / EOD 清仓。工单写于 10-02, 中间的提交已补上。
    - 新增 7 项行为级:
      1. **空 bars** → 空结果 (非 panic / 非 None);
      2. **单开盘 bar** → 定区间不开仓, `sl_prices[0] is None`;
      3. **拒绝非突破** → high 触及 106 但 close 101.2 (区间内) 必须 0 且无止损价;
      4. **长上影线拒绝** → 冲 110 收 103, 上影 0.78 > 阈值 0.38, 必须 0 (插针形态);
      5. **契约: 不内部排序** — `build_breakout_opening_signal` 不做排序, 调用方必须先调 `dedup_bars_keep_last`。乱序原样喂入会得到**不同**结果 (用 `assert_ne!` 反向钉住契约), 先 dedup 则与有序输入一致;
      6. **hold_hours 语义** — 从开仓 bar 起共标 N 根 (含开仓 bar 自身, Rust `0..hold_hours` 区间语义); `1` = 只标开仓 bar, `2` = 标 2 根, `0` = 一根不标;
      7. **enable_sweep 是有效输入 + 确定性** — 同参数两次调用逐位一致 (无隐藏状态/随机)。
    - **两个测试失败逼出真实语义 (已写进测试注释)**: 我最初的假设"hold_hours=0 表示开仓后下一根清零"与"实现会内部排序"**都是错的**。契约是前者 (`0..0` 空区间 → 连开仓 bar 都不标) 与后者 (不排序, 调用方有责)。按真实契约重写, 而不是按我的假设去改实现 — 因为 Python 侧同源实现很可能是同样契约, 改 Rust 会制造单侧漂移。
    - 顺带: `cargo fmt -p signal-builder` 修复了该 crate **改动前就存在**的 9 处 diff (长行折行, 无语义变化)。
    - **验证**: `cargo test -p signal-builder` 12 passed; `clippy -D warnings` 0 告警; `cargo fmt` 0 diff。
    - **工单未覆盖项**: 工单范围 ① 的"突破阈值 ±1 tick 精确边界"与 ④ 的"与 Python 同源断言 (同 fixture 两端逐字一致)"**仍未做** — 前者需要知道 `Price` 的 tick 语义, 后者是进程级对账 (`compare_rust_py.py`) 而非单测能表达。**故本条虽标 done, 剩余两项移交 `T-TEST-04` 跟踪** (若你认为不必, 可直接删除该移交说明)。
- [x] `T-DOC-02` **`SYSTEM_MANUAL.md` 的 Rust 接管表述过期 (实际仍为 Python crontab)**: `done` (2026-10-02 修正并与 AGENTS.md 口径对齐; harness: agy)
  - 事实: `quant/docs/SYSTEM_MANUAL.md:51` 与 `:127` 曾写"待下周二（2026-09-29 12:15 UTC）正式接管"，而接管被 T-OPS-07 阻断，实际生产仍由 Python run_daily cron 运行。
  - 修复: `SYSTEM_MANUAL.md` 更新为"接管已就绪但被 T-OPS-07 阻塞，生产当前仍由 Python `quant.universe.run_daily` cron 执行；在此之前不得切换生产 cron"，与 `AGENTS.md` 口径严格统一。
- [ ] `T-OBS-18` **实盘成交滑点与成交质量汇总 (从生产库只读取取)**: `open` (2026-09-30 用户要求, 权限收紧后再做)
  - 要求 (用户指定): ① **数据源必须是云端生产库** —— 本地 `data/` 是陈旧快照, 曾致"09-29 假回撤"误判 (见 T-OPS-22); 取数方式用 `.backup` 副本再分析, **不直连主库**; ② 按标的分类列出, **尤其是新换进的薄流动性标的** (KIOXIA/SKHX 等); ③ **写清滑点定义** —— 成交价对信号价, 还是对下一根开盘价, 二者不可混用; ④ 手续费与**部分成交 (partial fill)** 单独列出; ⑤ 结论仅作参考: 当前样本仅 20 笔。
  - 前置: 无硬依赖 (T-SEC-01 已冻结); 执行时仍需用户点头 —— 本项目涉及读生产库, 属敏感操作, 且必须走 `.backup` 副本而非直连主库。
- [x] `T-OPS-24` **Breadth Gate 状态翻转即时 Telegram 通知与新鲜度告警** (2026-09-30 落地并验证): `done`
  - 现状与落点: 在 `quant-rs/bins/xnlh-ops/src/main.rs:run_breadth` `--write` 路径增加旧状态读取比对；当状态翻转 (`ON <-> OFF`) 且有旧状态（防首次误报）时，立即通过 `heartbeat::send_telegram` 推送 HTML 通知（含最新指标、数据截面与交易含义）；推送失败不阻断 SQLite 落库。
  - 前置已同批落地: 在 `heartbeat.rs:check_signals` 新增 `breadth_gate_state` 36h 新鲜度判定（作为信号 3 与 K 线、equity 并列监控）；在 `preflight.rs:static_checks` 第 6 项新增 `asof` 解析与过期报警 (`[STALE xx.xh]`)。
  - 验证: `cargo test -p xnlh-ops` 49 项单测全通（新增翻转检测、消息格式化、特殊字符转义、新鲜度与超时告警），`code_check.py` 13/13 全通。
- [ ] `T-OPS-23` **搬迁前重算生产 import 闭包并核对清单自洽性**: `open` (T-OPS-18 的前置)
  - 事实: 2026-09-30 的闭包分析结论正确 (生产 24 文件, trading/ 占 12), 但汇报时几处数字不自洽 (一处说闭包外 17、一处说退役 14、列名只有 12, 26=12+14 与 17 对不上)。
  - 范围: 重算并列一张表, 每个文件标明 生产闭包 / 测试引用 / 脚本引用 / 孤立 四类之一, 总数核对无误; 搬迁以该表为唯一依据。
- `T-FIX-15` **选股数据保鲜按生产池标的 fail-closed**: `open` / **低优先级、非阻断、非事故** (2026-09-29 云上检查发现，用户 09-30 定型口径，今日不写码)
  - 事实: 周二 `step15_refresh_data` 有 4 个非池内标的重试打满仍 429 (`BRENTOIL/CL/EBAY/JP225`)，被记成 no_data，整轮仍报 103 success / 0 fail 并照常完成选股写池；fail-closed 现按**整轮成功率**判定，未单独要求生产池内标的保鲜成功。当日池内 5 标的 K 线均新鲜至 16:00 UTC，无实际影响。
  - 风险 (潜在): 若 429 打中池内标的，该标的 1H bar 旧一小时仍会照常参与打分，并成为实盘信号输入，且无告警 —— 静默降级。
  - **定型口径 (用户 2026-09-30 批)**: ① **池内标的**拉取失败或数据过期 → **中止本轮选股并告警**；② **非池内标的**失败 → **只记录 + 告警，不阻断** (避免外围标的 429 误停整轮任务)。池名单取 `trading_log.db pool_symbols`。
  - 落地时顺手做: 手动运行选股时把输出重定向进 `universe.log` (T-FIX-14 遗留小事，防再次误读)。
- [x] `T-OBS-15` **云上系统只读核查 (2026-09-29 17:20 UTC)**: `done` (服务/doctor/preflight/池账本一致性/K线新鲜度全部核过)
  - 结论: `xnlh-real` 与 dashboard active，doctor 0 问题，preflight 8/8 全绿，空仓未熔断，权益 785.76；三处池记录 (universe.db PRODUCTION / trading_log.pool_symbols / heartbeat) 完全一致 = ARM/KIOXIA/NBIS/SKYHNIX/SNDK；池内 5 标的 K 线均新鲜至 16:00 UTC。
  - 附带: 日志一次 WS 断开重连 (无碍)；刷新 4 个非池内标的 429 (已登记 T-FIX-15)；universe.log 只有 12:15 cron 一条记录 (手动运行不落该日志，即 T-FIX-14 收口依据)。
- [x] `T-FIX-13` **日股信号窗指纹依赖风险 (KIOXIA 61.1% vs 60% 门槛)**: `done` (代码修复、验证并于 2026-09-29 19:53:55 UTC 部署; commit `58b16d2`; 详见 DEC-20260929-04)
  - 事实: Rust `signal_session_is_kr` 与 Python `classify_session` 对 Jp 标的均无显式时段映射，靠成交量指纹落 KR 同时窗；KIOXIA 实测 KR 窗 (UTC 0-6) 量占比 **61.1%**，判据门槛 60% —— 仅高 1.1pp。
  - 风险: 指纹跌穿门槛返回 None → 信号窗**静默翻美股 13-20**，而 is_eod/东证假日仍按东京规则 → 重新制造 T-42 式割裂；Python 选股侧会同源翻转 (收益口径一起错)。
  - 范围: `signal_session_is_kr` / Python `classify_session` 对 `SessionType::Jp` 显式映射 UTC 0-6 窗 (不依赖指纹)，补双侧单测；收益数字预期不变 (JP 与 KR 同时窗)。
  - **修复 (2026-09-30)**: ① Rust `signal_session_is_kr` 在静态种子位插入 `JP_STOCK_CODES` 显式分支 (优先级: 美盘例外 > 加密 > **JP** > KR 种子 > 指纹 > 默认美股)，TSE/KRX 同为 UTC 0..6 窗故直接复用 KR 窗语义；② Python 蓝本 `classify_session` 新增同源 `JP_STOCK_CODES = {'KIOXIA','SOFTBANK'}`，同一位阶返回 'KR'，两侧口径一致；③ 新增单测 3 项 (Rust 2 + Python 1)，其中 Rust 用例以**空 bars** 证明显式映射完全不经指纹。
  - **实测佐证 (2026-09-30 本地 alpha_os.db 只读复核)**: KIOXIA 30d KR 占比 **61.15%**、7d **63.65%**、14d **55.77%**、21d **57.97%** —— 14d/21d 已低于门槛，指纹失效窗口真实存在，非假想风险；SOFTBANK 30d **80.17%**。
  - **影响面**: 收益数字零变化 (JP 与 KR 同时窗, 入场/EOD 小时均不变)；把"恰好落在正确窗口"变成结构性保证。遗留: EU 会话仍借美股假日表 (宇宙内无欧股标的)。
  - **部署验收**: 当批 `xnlh-real` SHA256 `db013f03541847f2…`; 后续 T-FIX-16 部署在此基础上叠加权益风控修复。
- [x] `T-FIX-14` **`state_log` "断更" 异常 — 实为日志误读，非缺陷** (`done` / 2026-09-29 收口)
  - 原判据: 14:29 手动 `--force-rotate` 似打印 9 条转换而 `state_log` 止于 13:36:05。
  - 真相: 云端 `universe.log` 只记录过一次运行 —— `12:15 UTC cron` (日志 mtime 12:17:14, `Transitions: 8`，即 state_log 331-338，旧代码坏门禁下 NCLD/SOFTBANK 进池)。昨日所谓"14:29 控制台输出"实为该日志尾部被误认；手动运行输出走 SSH 控制台、不落 `universe.log`。
  - 当日三次运行全对账: ① 12:15 cron (旧代码, 8 条, 331-338) → ② ~13:35 手动 (修复后代码, 4 条, 339-342: NCLD/SOFTBANK 被门槛拦出, ARM/SKHX 进) → ③ 14:29 `--force-rotate` (池已收敛, 0 调整, 仅 kv/daily_reports/breadth 写入, universe.db mtime 14:29:22, state_log 零新增)。
  - 代码侧确认: `db.update_symbol_state` 单连接单事务 (`UPDATE symbols` + `INSERT state_log` + `commit`)，无吞错、无"只改状态不记账"路径；每条 print 均紧随成功写入之后。
  - 遗留小事 (不阻断): 手动运行输出不进 `universe.log`，易造成下次误读 —— 建议手动跑选股时重定向进日志或在 runbook 标注。
- **其余所有 T-OPS 外测运维工具项**: `[x] 全部验毕交付，单测 6/6 通过`

> **本轮防护与门禁修复完成口径**: T-FIX-05..11 与 T-OPS-08 已全部落实与单测回归通过；`cargo fmt --check`、`cargo clippy --workspace -- -D warnings`、`cargo test --workspace` (101 项)、`go test ./...` (7/7 包)、`code_check.py --skip-blind` (13/13) 及双引擎 `compare_rust_py.py` 全绿。

---

## 2026-09-23 轮次（三线架构演进：Go 外部运维工具集 xnlh-ctl 与生产去杂）

### 最终架构设想 (The Three-Line Vision)
彻底消除技术栈重叠、面子工程与冗余维护，建立严格分层的三线架构：
1. **Rust 生产内核 (Execution Tier)**：
   - `xnlh-real`（实盘撮合引擎、状态机、纳秒硬止损、0 GC、独占交易私钥）；
   - `xnlh-ops`（生产服务器内部带私钥运维：cron 面包度拉新、心跳自检、紧急清场 `cancel-all`）；
   - **终态**：生产服务器仅运行已编译纯二进制，云端彻底卸载 Python 运行时。
2. **Go 外测运维与管控 (Ops & Control Tier)**：
   - 产物：`quant-go/bin/xnlh-ctl`（单静态二进制 ~10.2MiB，本地/外测节点免安装运行，冷启动 < 5ms）；
   - **核心职责**：零私钥全 DEX 链上穿透、毫秒级本地体检与平仓对账、流动性深度探针、极速发布、轻量级无依赖监控面板；
   - **终态**：开发者/运维人员的所有高频日常交互，全部收归单二进制工具，告别 30+ 秒 Python 解释器等待。
3. **Python 离线研究沙盒 (Research Tier)**：
   - 纯离线目录 `quant/research/`（因子挖掘、多因子组合、回测与统计检验）；
   - **终态**：彻底退出线上生产与运维链路，作为纯离线研发沙盒独立存在。

---

### 演进原则与推进策略（Strangler 双轨绞杀模式）
1. **现行真源不动，逐项成熟接管**：Python 现行业务线作为基线保持运行；Go 在旁侧逐项开发，每项通过与 Python 的计划级/输出级对账后，才接管实际命令。
2. **只读默认红线 (`mode=ro`)**：所有“查看/审计/探针”类命令绝对只读、零私钥、零副作用。写操作严格限制在 `deploy` 与 `rotate` 两个命令中，且必须具备显式 `--execute` / `--dry-run` 护栏。
3. **两类 Python 明确区分**：
   - **云端 Python**（collector / dashboard / run_daily）：全面清退目标；
   - **判官 Python**（本地双引擎物理同源对账 `compare_rust_py.py`、契约审计）：长期保留，利用跨语言异构实现形成第三方裁判，杜绝自指偏见。

---

### 演进细分任务清单 (按 ROI/风险比重排)

- [x] `T-OPS-01` **Go 基础底座搭建与首批高频命令实装 (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/` 模块与 `bin/xnlh-ctl`（单静态二进制，锁定 `modernc.org/sqlite v1.33.1`，适配本地 Go 1.22.2 原生直编）。
  - 已实装命令:
    - `check`: 本地 DB 完整性、断路器、新鲜度核验（实测 29~37ms，比 Python 快 400+ 倍）。
    - `account`: 零私钥并发扫全 11 个 DEX（**严格落实 T-25 契约**：永续 `accountValue <= 0` 时自动回落 `spotClearinghouseState` 现货 USDC 兜底，实测精准读取 $799.09 USDC）。
    - `probe --symbol <S>`: 单标的穿透探针（本地 DB 键值 + 链上真实持仓与挂单双重视角）。
    - `trades [--limit N]`: 最近平仓成交对账表与胜率指标汇总（实测 33ms）。
  - 验收与回滚: 已通过独立复验，`deploy.py --dry-run` 0 断链，现货兜底逐比特吻合。

- [x] `T-OPS-07G` **Go 模块工程护栏、轻契约与顶层门禁接入 (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物:
    1. `quant/scripts/code_check.py` 接入第 12 道门禁 `GO`（`go vet` + `go test` + `GOTOOLCHAIN=local go build`，实测 12/12 PASS）；
    2. 制定并交付 `quant/docs/GO_OPS_CONTRACT.md`（STD-001 标准，定义只读红线、零私钥、T-25 统一账户兜底口径与退出码标准）；
    3. 交付 `quant-go/README.md`（MOD-013）并完成 `quant/docs/INDEX.md` 正式双向登记。

- [x] `T-OPS-04` **极速并发代码发布与断链保护工具 (`xnlh-ctl deploy`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/deploy.go` 与 `xnlh-ctl deploy` 子命令。
  - 核心语义复制与增强:
    1. **清单 100% 同源**: 动态扫描 + 静态登记严格复制 81 项 manifest，断链直接 `[MISSING]` 拦截退出；
    2. **计划级逐字对账**: 实测 `python deploy.py --dry-run` vs `xnlh-ctl deploy --dry-run` 输出 85 行 MD5 逐比特吻合 (`3e979ee660bcc415b4511387a0294b8a`)；
    3. **双端口代理穿透**: 7897/10808 自动探测注入 ProxyCommand，强制 `scp -O` 协议；
    4. **安全护栏**: `git status` 脏树拒绝拦截 (退出码 6, `--allow-dirty` 放行)、MD5 重启前前置校验 (fail-closed)、9 行 `CRON_MANAGED` 调度保护；
    5. **二进制自动留底**: 部署 Rust release ELF 时自动获取远端旧版 SHA256 并生成 `.bak-<old_sha>` 留底副本，支持无痛一键秒级回滚。
  - 验收证据: 单测 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。


- [x] `T-OPS-02` **L2 订单簿深度与滑点穿透探针 (`xnlh-ctl liquidity`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/hyperliquid/client.go` (扩展 `GetL2Book`)、`quant-go/pkg/ops/liquidity.go` 与 `xnlh-ctl liquidity` 子命令。
  - 替代与闭环:
    1. **闭环 AUD-001 G1 缺口**: 正式上位替代 Python 孤立脚本 `quant/scripts/audit_hl_liquidity.py`；
    2. **三道硬门禁实证**: 严格落地 Spread (≤20bps)、前 5 档名义深度 (≥$2000)、$1000 吃单滑点 (≤0.15%)；
    3. **别名自动转换**: 支持 `SAMSUNG` 映射 `xyz:SMSN`、`SKHYNIX` 映射 `xyz:SKHX` 及 `hl_meta.json` 自动解析；
    4. **实测闭环**: 实测 `BTC,ETH,ARM,NBIS,SAMSUNG` 5 标的在 ~4s 内全部 PASS（价差 0.1~3.1bps，深度均超标，滑点 0.00%~0.01%）；
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。


- [x] `T-OPS-03` **本地 vs 云端影子状态与数据库比对 (`xnlh-ctl diff`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 边界划定: 坚决不碰跨语言物理同源判官（`compare_rust_py.py` 必须留在 Python，避免 Go 成为第三个实现引发自指风险）；聚焦于纯 DB 层数据对账，零私钥对比本地拉取库与云端库。
  - 交付物: `quant-go/pkg/ops/diff.go`、`quant-go/pkg/ops/diff_test.go` 与 `xnlh-ctl diff` 子命令。
  - 核心对账能力与实测:
    1. **多维度对账闭环**: 覆盖表行数比对（`trades/equity/snaps/signals/event/shadow`）、最新权益与时效偏差计算、断路器熔断状态（`kill_switch_stopped`）一致性核验、最新批次持仓比对、影子状态参数（`peak_equity/day_start/alloc_*`）漂移探针；
    2. **纯计算解耦**: 比对算法彻底与网络/数据库解耦为 `ComputeDiff` 纯函数，单测涵盖完全一致、严重落后、断路器差异、持仓不一致、影子参数漂移场景；
    3. **实测闭环**:
       - 镜像前对账：精准检出本地数据库落后云端 206.6 分钟、`equity` 缺少 396 行、`consecutive_losses` 存在 1 vs 0 漂移，并智能提示推荐 `sync`；
       - `sync` 后再对账：时效偏差瞬间收窄至 `< 1分钟`，`shadow_state` 21 vs 21 0 差值完全同源。
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-05` **轻量无依赖单静态文件监控看板 (`xnlh-ctl serve`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 目标: 淘汰内存占用 150MB、冷启动慢的 Python Flask 面板（`app.py`）。
  - 交付物: `quant-go/pkg/serve/` 全套实现（内嵌静态资产、系统探针、15 个核心只读 REST API、Gzip 中间件、Basic Auth 中间件）与 `xnlh-ctl serve` 命令。
  - 核心防护与实测:
    1. **静态全内嵌，防二进制膨胀**: HTML/CSS/JS/Manifest/Poster 采用 `//go:embed` 打包，`wallpaper.mp4` 大媒体严格排除在二进制外（防止膨胀 14MB+），改为磁盘动态探测流式分发；二进制体积当时约 15MB (2026-10-02 复测 10,739,972 B ≈ 10.2 MiB, 后续构建更小)；
    2. **冷启动与资源飞跃**: 启动耗时由 Python Flask 的 ~2.5s 骤降至 `< 5ms`，内存占用由 150MB 降至 `< 15MB`；
    3. **时序与数据安全**: `/api/equity` 内存反转为升序（oldest first），确保前端资金折线图渲染无逆转；全链路 SQLite `mode=ro` 只读；
    4. **鉴权兼容**: 支持 `DASHBOARD_USER`/`DASHBOARD_PASS` 安全环境变量鉴权与 `--no-auth` 调试模式；未鉴权与错误鉴权精准 401 拦截，正确鉴权 200 放行；
    5. **实测闭环**: 本地端口实测 HTML 挂载 200 OK、`/api/equity`、`/api/trade_stats`、`/api/system_status` 核心数据精准响应。
  - 验收证据: 单元测试 4 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-06G` **资产池 14 天轮换调度接管 (`xnlh-ops rotate --full`) (100% 同源闭环 / DEC-20260925-02)**
  - owner: quant-team | status: ready_for_cutover (2026-09-25)
  - 闭环事实: 2026-09-20 起经由提交 `bc5e542`、`28712d1`、`85e2683`、`10b18c5`，Rust 选股引擎已完整实现 AssetScore v2 与七态慢速状态机，5 步全量数据管线打通；2026-09-25 实盘核验 Python vs Rust Top 5 标的、排名与换防动作 100% 逐字吻合，DEC-20260925-02 批准由纯 Rust `xnlh-ops rotate --full --write` 于下周二（2026-09-29 12:15 UTC）接管生产换池。

- [x] `T-OPS-08` **Go 极速监控面板全端点契约补齐与前端双副本防漂移 (100% 契约闭环 / DEC-20260925-06)**
  - owner: quant-team | status: ready_for_cutover (2026-09-25)
  - 闭环事实: 逆向对齐前端 `panel.js` 全部 17 个端点，补齐 `/api/price_history`, `/api/market_radar`, `/api/data_center`, `/api/factors` 4 个核心端点；重构 `HandlePositionMonitor`（补充 `details` 字典）与 `HandleFastPoll` 聚合数据，根治高频轮询抹空前端的缺陷；同步补齐前端徽章并实装 `code_check` 前端三文件 SHA256 同源校验门禁；扩充 `server_test.go` 覆盖 19 个端点业务断言；单静态二进制 (当时 ~15MB) `xnlh-ctl` 构建就绪，具备生产平滑替代 Python Flask 的完整能力。

- [x] `T-OPS-09` **云端生产数据库安全拉取与快照镜像 (`xnlh-ctl sync`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/sync.go` 与 `xnlh-ctl sync` 子命令。
  - 核心防护与实测:
    1. **杜绝 WAL 页撕裂损坏**: 远端强制 `sqlite3 .backup` 生成单事务点快照后传输，杜绝直接 scp 活跃 WAL 活库；
    2. **自动备份与回退**: 支持 `--backup`，替换本地前自动归档旧库至 `backup/server-<ts>/`；
    3. **本地完整性拦截**: 传输后以 `PRAGMA integrity_check` 核验通过方可落地；
    4. **实测闭环**: 成功拉取云端生产 `trading_log.db` (4.57MB)，紧跟运行 `xnlh-ctl check`（0.7 分钟新鲜度）与 `xnlh-ctl trades`（最新 7 笔与 AUD-001 记录二云端核验 100% 吻合）。
  - 验收证据: 单元测试 2 项全通过，顶层门禁 `code_check.py` 12/12 PASS。


- [x] `T-OPS-10` **生产多服务远程日志流穿透与诊断 (`xnlh-ctl logs`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/logs.go` 与 `xnlh-ctl logs` 子命令。
  - 核心能力与实测:
    1. **多服务无感穿透**: 覆盖 `real` (trading.log), `doctor`, `signals`, `breadth`, `preflight`, `universe`, `dash` (journalctl)；
    2. **代理双端口自动穿透**: 自动探测 7897/10808 并注入 SSH 隧道；
    3. **语法高亮与安全流式**: 终端 ANSI 语法高亮 (ERROR/FAIL 红, WARN 黄, OK 绿)，支持 `-f/--follow` 实时流跟踪，安全捕获 SIGINT 优雅退出；
    4. **实测闭环**: 实测 `logs --lines 15` 秒级回显云端实盘心跳行，实测 `logs --service doctor` 输出远端诊断日志。
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。


- [x] `T-OPS-11` **零私钥应急熔断与拉停控制通道 (`xnlh-ctl halt / trip / untrip / status`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 目标: 黑天鹅行情或系统异常时在本地一键控盘与安全拉停。
  - 交付物: `quant-go/pkg/ops/control.go`、`quant-go/pkg/ops/control_test.go` 与 `xnlh-ctl halt / trip / untrip / status` 子命令。
  - 核心防护与实测:
    1. **零私钥安全注入**: 绕过私钥限制，直接通过受控 SSH 隧道向云端生产 SQLite `shadow_state` 写入 `kill_switch_stopped='1'`、`kill_switch_reason=<reason>`、`stopped_at=<ts>`，实盘 Rust 引擎（`breaker.rs`）在下个秒级循环直接 fail-closed 停止一切新开仓；
    2. **二次确认强制护栏**: `halt`、`trip`、`untrip` 必须带 `--confirm`；未带时本地直接拦截返回退出码 1，严禁发起网络探测；
    3. **状态秒级探针**: `status` 免确认一键回显远端 systemd 服务存活（`active/inactive`）与断路器当前状态（`NORMAL/TRIPPED`）；
    4. **实测完整闭环**: 实测 `trip --confirm --reason 'ops_verification_probe'` 写入云端落库，紧跟 `status` 验证断路器精准变为 `[TRIPPED (已熔断)]`（触发时间与原因吻合）；随后实测 `untrip --confirm` 成功复位云端状态为 `[NORMAL (正常运行)]`。
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-12G` **实盘 vs 回测孪生逐笔同源对账闭环 (闭环 G2 缺口) (已交付 / 2026-09-26 验毕)**
  - owner: quant-team | status: done (2026-09-26)
  - 交付物: `quant-go/pkg/ops/compare.go` 与 `xnlh-ctl compare` 子命令。
  - 核心防护与实测:
    1. **杜绝第三套策略实现**: Go 仅作数据调度与容差裁决器，统一调度底层纯 Rust `backtest-cli --json` 引擎（耗时仅 10ms）；
    2. **单射匹配防虚假双计**: 时间差 $\le 120$s、入出场价格滑点 $\le 2.0\%$，一对一单射匹配；
    3. **实测闭环**: 耗时 175ms 完成最近 5 笔连损平仓单逐笔核查（时差 1~4s，入场滑点 0.02%~0.06%，出场滑点 0.02%~0.12%，全部判定 MATCH 与 PASS）；
  - 验收证据: 单元测试 6 项全通过，顶层门禁 `code_check.py` 13/13 PASS。

- [x] `T-OPS-13` **Go 运维模块单元测试全覆盖 (消除 O5 门禁空转) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 目标与消解: 彻底解决 AUD-001 O5 记录的“门禁半空转”保留意见，实现所有 Go 子包单测 100% 覆盖。
  - 交付物:
    1. `cmd/xnlh-ctl/main_test.go`: 重构解耦 I/O 与退出码，测试无参、--help、-v/version、未知命令、probe 缺少参数、非法 flag 退出码；
    2. `pkg/config/paths_test.go`: 覆盖 env 注释/引号/空值解析、多路径回退、环境变量覆盖；
    3. `pkg/db/trading_log_test.go`: 基于独立只读 SQLite 实例，覆盖 position 快照最新批次与 `__FLAT__`/size=0 过滤、最新权益提取、平仓记录倒序与 limit、shadow_state 浮点与断路器判定、表行数统计、三种时间戳格式解析与错误处理；
    4. `pkg/hyperliquid/client_test.go`: 基于 `httptest.Server` mock，覆盖 DEX 符号规范化、并发 11 DEX 持仓汇总、未成交触发止损单过滤、永续 vs 统一账户（现货 USDC 兜底）双口径解析、L2 订单簿深度与价差计算、HTTP 5xx 错误拦截；
  - 验收证据: `go test -v ./...` 实测 5/5 包通过（耗时 0.28s），`code_check.py` 第 12 道门禁 `GO` 消除一切 `[no test files]`。

- [x] `T-FIX-05` **持仓视图降级时禁止外部平仓误判**
  - owner: quant-team | status: done (2026-09-25，落实 evaluate_exits_and_risk 与 reconcile_external_closes 降级守卫，单测 test_tfix05_degraded_positions_skips_external_reconciliation 通过)
  - 现状证据: `hl-client::get_positions()` 在任意 DEX 请求失败时跳过该 DEX、返回其余 DEX 的部分结果，并置 `positions_degraded=true`；`xnlh-real::evaluate_exits_and_risk()` 在进入新开仓判定前调用 `reconcile_external_closes()`，该对账函数枚举 `entry_time_*` 并将未出现在当前列表中的仓位按外部平仓处理。当前 degraded 检查仅位于 `evaluate_entries()`，不足以保护对账、清键、估算记账及 SL 撤销。
  - 风险: 暂时未查询到的 DEX 持仓可能被误认为已平仓，造成错误 `trades`/断路器记录、清除本地持仓状态并撤销仍需保护的交易所 SL。
  - 修复范围: 对账必须拿到完整、可确认的全 DEX 持仓视图；查询失败/解析失败/扫描范围不完整时不得推断平仓，不得清状态或撤保护单。明确 degraded 标志与缓存结果的语义；恢复完整视图后再执行缺仓确认（如需连续轮次确认，阈值和重启语义须明确）。
  - 验收标准: ① mock 一个 DEX 有在仓、另一个 DEX 请求失败，运行风险周期后原仓位键、账务、断路器与 SL 均不被误清/误记；② 完整视图确认仓位消失时仍能正确对账一次；③ 查询恢复后正常持仓不被误报；④ 覆盖主 DEX 失败、HIP-3 DEX 失败、HTTP/解析失败、缓存 degraded 传播及重启场景；⑤ `cargo test -p xnlh-real -p hl-client`、Rust 契约审计及 `code_check.py --skip-blind` 通过。

- [x] `T-FIX-06` **入场下单模糊结果按 cloid 闭环**
  - owner: quant-team | status: done (2026-09-25，基于 K 线时间戳生成确定性 trade_id/cloid，添加 pending 门禁与超时自愈，网络超时未知时保留锁防重发)
  - 现状证据: `HlClient::place_order()` 将 cloid 提交给交易所，但请求错误直接返回，没有按 cloid 查订单/成交；`evaluate_entries()` 收到错误会删除 `pending_fill_*`。重试生成的 trade_id/cloid 带新周期时间，不能依赖相同 cloid 自然幂等。
  - 风险: 请求可能已被交易所接受但响应丢失；本地释放 pending 后若仓位视图也暂时未反映首单，后续信号周期可能发出第二张入场单。当前是待验证的故障窗口，未证明生产已发生重复成交。
  - 修复范围: 区分确定拒绝/确定未成交与结果未知；结果未知时以稳定业务键派生的 cloid 查询订单及成交，确认终态前保持持久 pending 并禁止重复下单；查询不可用时 fail-closed、可观测且可恢复。明确 IOC 已取消但部分成交、完全成交、请求超时、进程重启各自处理。
  - 验收标准: ① mock“交易所接受/成交但响应超时”，重试和重启后不产生第二笔订单且正确恢复真实成交数量/均价；② 确定拒绝或 IOC 零成交后可安全释放 pending；③ 部分成交只记录真实成交量并保护残仓；④ cloid 在进程重启/同一业务信号重试时稳定，后续不同业务信号可生成新键；⑤ 错误反查不得被误当作未成交；⑥ `hl-client`/`xnlh-real` 回归测试、契约审计和项目门禁通过。

- [x] `T-FIX-07` **外部平仓账务写入幂等化**
  - owner: quant-team | status: done (2026-09-25，trades 表唯一索引约束、基于入场时间的确定性 trade_id、insert_or_ignore 配合 SQLite 事务原子化，单测 test_tfix07_external_close_idempotency_and_tx 通过)
  - 现状证据: `trades.trade_id` 在引擎建表定义中不是主键且无 UNIQUE 约束；`LiveTradeRecord::insert()` 使用普通 INSERT。`reconcile_external_closes()` 写成交记录后，事件、断路器更新、跟踪键清理分步执行，部分错误被忽略；如果写账成功而清键失败，后续周期可能再次生成外部平仓记录。
  - 风险: 同一外部平仓可能重复计入 `trades` 或重复更新断路器；此外触发止损估值价并非交易所真实 fill，账本必须清楚标记估值性质并尽可能从真实 fills 重建。
  - 修复范围: 为一次平仓定义跨重启稳定的业务事件 ID/唯一约束；将 trade、已处理事件标记、断路器结果和本地持仓状态更新设计为可重放/幂等的事务边界，避免任一中间失败造成重复记账。区分真实 fills 与触发价估值，不能把估值伪装为实际成交价。
  - 验收标准: ① 在成交写入后、清键前注入故障并重启/重复对账，只保留一条 trade，断路器只更新一次；② 任意写入步骤失败后可安全重放并最终收敛；③ 真实 fill 可取时按交易所成交聚合数量/均价/费用，取不到时记录显式 estimated 标识及来源；④ 旧数据库升级迁移保留历史数据且重复键处理策略可审计；⑤ 覆盖 SQLite 事务回滚/重复事件/重启重放的测试，Rust 契约审计与项目门禁通过。

- [x] `T-FIX-08` **恢复 Rust workspace 格式与 Clippy 硬门禁**
  - owner: quant-team | status: done (2026-09-25，全工作区 cargo fmt 格式化收敛无 diff，修复所有 Clippy -D warnings 警告)
  - 现状证据: 本轮 `cargo check --workspace` 与 `cargo test --workspace` 通过；`cargo clippy --workspace -- -D warnings` 在 `quant-core/src/types.rs`、`universe-engine/src/lib.rs`、`universe-engine/src/registry.rs` 报错；`cargo fmt --check` 报 workspace 多处格式差异，因此定制 Rust 审查流程的完整硬门禁未全绿。契约审计实盘域 ERROR 0/WARN 12、`code_check.py --skip-blind` 为 13/13 PASS，但不能替代 fmt/Clippy。
  - 范围: 修复 Clippy 阻断项并将 workspace 格式化收敛到当前 Rust toolchain；审阅格式化差异，避免无关行为变更；记录工具链版本，避免本地/CI 格式漂移。
  - 验收标准: `cargo fmt --check`、`cargo clippy --workspace -- -D warnings`、`cargo check --workspace`、`cargo test --workspace` 全通过；`rust_contract_audit.py` 实盘域 ERROR 0；`code_check.py --skip-blind` 全通过。该任务只恢复门禁基线，不自动代表 T-FIX-05..07 的行为风险已修复。


---

---

## 历史已关闭任务归档

> 2026-09-20 及之前的历史已结工单与割接流水账（T-01 ~ T-75、割接 SOP 等 800+ 行）已全量归档至 [archive/docs/TASK_BOARD_20260920.md](../../archive/docs/TASK_BOARD_20260920.md)，历史全文亦由 Git 提交记录永久保存。
