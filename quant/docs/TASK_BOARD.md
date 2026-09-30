---
doc_id: TSK-001
title: XNLH 项目任务总看板与模型交接港
type: task
status: active
owner: quant-team
created_utc: 2026-09-08T00:00:00Z
updated_utc: 2026-09-29T20:08:39Z
supersedes: REP-002
related:
  - quant/docs/STATUS.md
  - archive/docs/RUNBOOK_SHORT_ROLLOUT.md
---

# XNLH 项目任务总看板与模型交接港 (TASK_BOARD)

> **版本定位**: 全项目统一任务调度中心、跨模型/跨会话无损交接港 (Handover Dock)  
> **核心原则**: 事实单一权威、断点精确到命令、零口头假承诺、严格区分离线开发与生产运行  
> **最后刷新**: 2026-09-30 04:08 BJT (T-FIX-13 / T-FIX-16 已分批部署；云端 SHA256 与 release 产物一致；本地代码提交待文档收口后推送)

---

## 🌟 系统现役架构全景与职责界限卡 (System Architecture Card)

```
[云端生产机 (Production VPS)] ────────── (纯 Rust 独占交易撮合 + 零私钥只读运维)
  ├── xnlh-real.service          : 纯 Rust 秒级实盘撮合引擎 (开平仓/纳秒风控/独占私钥)
  ├── xnlh-ops (cron)            : 纯 Rust 内部运维 (07:15 UTC 面包度/对账/心跳)
  ├── run_daily.py (cron)        : Python 离线选股与七态轮换 (每周二 12:15 UTC, 引擎热装载)
  └── xnlh-dashboard.service     : Python Flask 5002 端口 (本地打磨验证期暂不替换)

[本地开发机 (Local WSL / Dev)] ────────── (单静态二进制高频运维 + 独立异构判官)
  ├── quant-go/bin/xnlh-ctl      : 全能外测与运维主控 (单静态 15MB, 涵盖体检/审计/对账/穿透/部署/面板)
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
- `T-FIX-05` **持仓视图降级时禁止外部平仓误判**: `done` (evaluate_exits_and_risk 与对账均加降级拦截，合并持仓视图，单测通过)
- `T-FIX-06` **入场下单模糊结果按 cloid 闭环**: `done` (K线稳定 trade_id/cloid、pending 锁超时自愈、未知网络超时保留锁拦截重发)
- `T-FIX-07` **外部平仓账务写入幂等化**: `done` (确定性 trade_id、唯一索引约束、insert_or_ignore 与 SQLite 事务原子化)
- `T-FIX-08` **恢复 Rust workspace 格式与 Clippy 硬门禁**: `done` (cargo fmt 0 diff, cargo clippy -D warnings 0 error, workspace 单测全绿)
- `T-FIX-09` **生产部署二进制留底与秒级 Rust 回退**: `done` (deploy_rust_binary.py 废除切回 Python 危险逻辑，自动备份 .bak-<sha>，支持 --rollback [sha])
- `T-FIX-10` **HTTP 429 错误保真与退避阶梯优化**: `done` (hl-client post_with_retry 消除 Unknown HTTP error 吞没，退避阶梯 200/600/1500ms)
- `T-FIX-11` **选股运维写生产池护栏与估值透明度**: `done` (xnlh-ops rotate 增 --allow-deprecated-algo 守卫，reconcile 标显式 estimated)
- `T-OPS-12` **实盘 vs 回测逐笔孪生对账 (AUD-001 G2)**: `done` (实现 xnlh-ctl compare，只读调度纯 Rust backtest-cli 毫秒级单射对账，单测与实盘 100% 吻合闭环)
- `T-OPS-06` **资产池 14 天轮换调度接管 (`xnlh-ops rotate --full --write`)**: `blocked_pending_T-OPS-07` (决策层同源已双轨对账确认；收尾三件套 2026-09-29 补齐，见 DEC-20260929-03 与 [ROTATE_TAKEOVER_PARITY_20260929.md](ROTATE_TAKEOVER_PARITY_20260929.md)；**切换前置 = T-OPS-07 逐标的七态状态机移植完成并复测**)
- `T-OPS-07` **逐标的七态状态机移植到 Rust (`evaluate_transitions` 同源)**: `open` (2026-09-29 双轨对账发现，阻断 T-OPS-06 cron 切换)
  - 缺口事实: Python `registry.evaluate_transitions` 的逐标的转换 (UNSEEN→QUALIFIED 720 根 1H bar 门槛 / QUALIFIED→SHADOW 分数连续 2 次 ≥50 / SHADOW→PRODUCTION 连续 3 次 ≥65 且无重大 decay / PRODUCTION→DECAY 连续 2 次 <45 且 30D+60D PF 双恶化 / DECAY→QUARANTINE 连续 3 次 / QUARANTINE→QUALIFIED 连续 2 次 ≥55) 在 Rust `registry.rs` 一行未实现；对账实测 Python 额外产出 META/QCOM QUALIFIED→SHADOW 两条而 Rust 无。
  - 风险: 此刻切 cron，新标的永停 UNSEEN 无法晋级、劣化标的不进 DECAY/QUARANTINE，"入选快/出选慢"防线只剩 Top5 搅动。
  - 范围: `universe-engine::registry` 补全六条转换判据 (含 `_count_1h_bars` 等价的 K 线计数与 score history 连续确认) + 单测；完成后按 §四 方法复跑双轨对账 (预期 Python/Rust 转换集完全一致)。
  - 验收: ① 同输入副本下 Python 与 Rust 的 transitions 集合逐条一致 (含 reason 文本)；② cargo test / clippy -D warnings / fmt 全绿；③ code_check 13/13。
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
   - 产物：`quant-go/bin/xnlh-ctl`（单静态二进制 ~15MB，本地/外测节点免安装运行，冷启动 < 5ms）；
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

- [x] `T-OPS-07` **Go 模块工程护栏、轻契约与顶层门禁接入 (已交付 / 2026-09-23 验毕)**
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
    1. **静态全内嵌，防二进制膨胀**: HTML/CSS/JS/Manifest/Poster 采用 `//go:embed` 打包，`wallpaper.mp4` 大媒体严格排除在二进制外（防止膨胀 14MB+），改为磁盘动态探测流式分发；二进制严格维持在 15MB；
    2. **冷启动与资源飞跃**: 启动耗时由 Python Flask 的 ~2.5s 骤降至 `< 5ms`，内存占用由 150MB 降至 `< 15MB`；
    3. **时序与数据安全**: `/api/equity` 内存反转为升序（oldest first），确保前端资金折线图渲染无逆转；全链路 SQLite `mode=ro` 只读；
    4. **鉴权兼容**: 支持 `DASHBOARD_USER`/`DASHBOARD_PASS` 安全环境变量鉴权与 `--no-auth` 调试模式；未鉴权与错误鉴权精准 401 拦截，正确鉴权 200 放行；
    5. **实测闭环**: 本地端口实测 HTML 挂载 200 OK、`/api/equity`、`/api/trade_stats`、`/api/system_status` 核心数据精准响应。
  - 验收证据: 单元测试 4 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-06` **资产池 14 天轮换调度接管 (`xnlh-ops rotate --full`) (100% 同源闭环 / DEC-20260925-02)**
  - owner: quant-team | status: ready_for_cutover (2026-09-25)
  - 闭环事实: 2026-09-20 起经由提交 `bc5e542`、`28712d1`、`85e2683`、`10b18c5`，Rust 选股引擎已完整实现 AssetScore v2 与七态慢速状态机，5 步全量数据管线打通；2026-09-25 实盘核验 Python vs Rust Top 5 标的、排名与换防动作 100% 逐字吻合，DEC-20260925-02 批准由纯 Rust `xnlh-ops rotate --full --write` 于下周二（2026-09-29 12:15 UTC）接管生产换池。

- [x] `T-OPS-08` **Go 极速监控面板全端点契约补齐与前端双副本防漂移 (100% 契约闭环 / DEC-20260925-06)**
  - owner: quant-team | status: ready_for_cutover (2026-09-25)
  - 闭环事实: 逆向对齐前端 `panel.js` 全部 17 个端点，补齐 `/api/price_history`, `/api/market_radar`, `/api/data_center`, `/api/factors` 4 个核心端点；重构 `HandlePositionMonitor`（补充 `details` 字典）与 `HandleFastPoll` 聚合数据，根治高频轮询抹空前端的缺陷；同步补齐前端徽章并实装 `code_check` 前端三文件 SHA256 同源校验门禁；扩充 `server_test.go` 覆盖 19 个端点业务断言；单静态 15MB 二进制 `xnlh-ctl` 构建就绪，具备生产平滑替代 Python Flask 的完整能力。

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

- [x] `T-OPS-12` **实盘 vs 回测孪生逐笔同源对账闭环 (闭环 G2 缺口) (已交付 / 2026-09-26 验毕)**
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
