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

## 2026-09-29 (选股流动性门禁失明 incident 与双侧修复)

### [DEC-20260929-01] 24H 成交额门禁双侧失效的发现与修复 (T-FIX-12)
- **决策时间**: 2026-09-29
- **背景**:
  1. **Python 侧 — 键名不匹配静默失效**: 门禁映射表由 alpha_os.db 的 ohlcv_1h 构建
     (键为裸名 NCLD), 查找用 universe.db symbols 表的名字 (HL 全名 XYZ-NCLD) —
     symbol in vol_percentile_map 恒 False, 不进 if、无 else 无告警, 对全部 XYZ-
     前缀的 HIP-2 标静默放行 (asset_score_v2.py 历史缺陷, 09-29 生产换池暴露)。
  2. **Python 侧 — 别名盲区 (第二层)**: HL 短代码与库全名是两套名字
     (XYZ-SKHX ↔ SKHYNIX, XYZ-SMSN ↔ SAMSUNG), 前缀/USDT 变体覆盖不到; 实测
     119 个宇宙符号中 17 个在成交额表无条目 (含旧池成员 SMSN/SKHX), 门禁被跳过。
     symbols.base_asset 存的正是库侧名 — 用它补注册。
  3. **Rust 侧 — 门禁整体关闭**: bins/xnlh-ops/src/main.rs run_rotate 向
     run_rotation 传 vol_percentile_map=None, 全符号无门禁; 且注释停留在旧阈值
     20.0 (实为 50.0, DEC-20260919-03 时代口径)。
  4. **同源核验的覆盖盲区**: 09-25 的 Python vs Rust Top5 100% 一致之所以通过,
     是因为当天分歧未被触发 (门禁只做减法且 Rust 侧无门禁) — 两侧错误路径在
     当天的数据上恰好输出一致。同源对账通过不等于实现正确。
- **决策**:
  1. Python: _vol_key_variants 统一名字变体 (XYZ- 全名/裸名/USDT 互达),
     map 构建与查找双端归一;_extend_vol_map_with_aliases 用
     symbols.base_asset 补注册别名; 各补回归单测。
  2. Rust: universe-engine 新增 build_vol_percentile_map / vol_key_variants /
     lookup_vol_pct / extend_vol_map_with_aliases (与 Python 同口径), run_rotate
     构造并传入 map (fail-open 时打 WARN); 门禁查找改归一化; 更新过期注释。
  3. 测试隔离修复: test_rotation_freeze 补 monkeypatch
     universe.asset_score_v2._DB_PATH — 该模块顶部拷贝了 _DB_PATH 绑定,
     不补则测试内 compute_asset_scores 读真实 dev 库 (修复后暴露)。
- **影响**: quant/universe/asset_score_v2.py, quant/tests/test_volume_gate_keys.py,
  quant/tests/test_rotation_freeze.py, quant-rs/crates/universe-engine/src/
  asset_score_v2.rs, quant-rs/bins/xnlh-ops/src/main.rs。
- **验证**: Python 6/6 新单测 + 248 全量通过; Rust 21/21 (universe-engine),
  clippy -D warnings 0, fmt 0 diff, workspace 全绿; code_check 13/13;
  **双端实盘数据对账: 同步云端三库后 Python 与 Rust 目标池逐字一致** =
  [XYZ-NBIS, XYZ-KIOXIA, XYZ-SNDK, XYZ-ARM, XYZ-SKHX]; NCLD (vol_pct=13.1)/
  SOFTBANK (36.4) 双侧判 FAIL 淘汰; SKHX/SMSN 别名补注册后百分位 94.4/93.5
  纳入门禁。残余跳过项 15 个全部是 alpha_os 无 K 线的商品/指数/外汇,
  选股引擎同样无法评估。
- **未决 (需用户拍板)**: 生产 pool_symbols 当前仍是坏门禁写入的 5 标的 (含
  NCLD/SOFTBANK)。今日门禁 ON 无新开仓, 恢复开仓前需用修复后端到端重跑
  换池 (run_daily 常规路径或 deploy + rotate --write) — 未写生产, 待确认。

## 2026-09-29 (日股时段误判修复 T-42 收口)

### [DEC-20260929-02] KIOXIA 入池暴露日股会话误判: 静态分类表补录 + 东证假日表 (T-42)
- **决策时间**: 2026-09-29
- **背景**:
  1. **误判链**: `classify_session` 的静态表只收录东证代码形式 (TYO7203 等), 而 HL
     xyz DEX 上的日股以公司名上架 — KIOXIA 五张表全不中, 落 Default=Us。
  2. **后果 (is_eod 反置)**: 引擎 is_eod 对 Us 判 '13-20 UTC 之外即日终态' — 翻成
     KIOXIA: 东京正盘 (00-06 UTC) 被判日终强平+禁开; 东京深夜 (13-20 UTC) 反成唯一
     放行窗口。开盘突破策略在错误会话上运行, 假信号与滑点直接放大。
  3. **休市兜底错**: market_calendar 的 Jp 分支暂借美股表 — 东证假日 (9/22 国民の休日
     等) 不拦截; 美国假日反误伤日股。该模块注释自留 '待有该市场标的时补表' — KIOXIA
     即触发条件。
  4. **信号层未受影响 (实测)**: 因子侧 signal_session_is_kr 走成交量指纹 (KIOXIA
     UTC 0-6 窗口占 60.8% → 判 KR 时辰), 与 JP 窗口重合, 双端信号口径不变 —
     坏的只是引擎层 (is_eod/holiday) 的静态分类。
- **决策**:
  1. `signal-builder` JP_STOCK_CODES 补录 KIOXIA / SOFTBANK (软银 9984.TO; 成交量
     指纹实测 80.2% 集中 UTC 0-6);
  2. `market_calendar` 新增 JP_HOLIDAYS_2026 (2026 东证法定假日 19 天; 星期规则
     已用 Python 核准 — 成人/海/敬老=当月第 N 周一, 5/3 周日→5/6 振替; 春分 3/20、
     秋分 9/23 为公布值), closed_reason 路由 Jp → 东证表; EU 仍借美股表 (无标的);
  3. 回归测试: classify_session(KIOXIA/XYZ-KIOXIA/SOFTBANK)==Jp;
     is_eod 东京时辰行为 (正盘非 EOD/收盘后 EOD, 对照 SNDK/SKHYNIX);
     closed_reason(Jp) 拦 9/22·5/6、放 11/26·9/24。
- **影响**: quant-rs/crates/signal-builder/src/lib.rs,
  quant-rs/bins/xnlh-real/src/{market_calendar.rs, engine.rs}。
- **验证**: cargo test (signal-builder/xnlh-real/universe-engine) 全绿;
  clippy -D warnings 0; fmt 0 diff; code_check 13/13。
- **未决 (需部署生效)**: 云端 xnlh-real 为旧二进制, KIOXIA 此刻在引擎池内 —
  本次修复须随二进制部署上云才生效; 门禁 ON 期间无新开仓, 构成安全窗口,
  但门禁恢复前必须完成部署 (与 volume-gate 修复同批)。
- **备注**: Python 冻结蓝图 classify_session 无 JP 类型, KIOXIA 经成交量指纹判
  'KR' (同时窗) — 蓝图层行为与引擎信号层一致, 不动 (改静态表反而会使蓝图信号
  翻去美区, 造成孪生分叉)。蓝图假日表无 JP 覆盖, 属冻结层已知缺口, 不影响生产。

### [DEC-20260929-03] Rust 选股轮换接管前三缺口补齐 (告警/门禁镜像/日报) 与双轨对账结论 (T-OPS-06 / T-OPS-07)
- **决策时间**: 2026-09-29
- **背景**:
  1. `xnlh-ops rotate` 已具备决策层同源能力 (DEC-20260925-02/05), 但 dry-run 对账
     暴露出**收尾三件套缺失**: 轮换未收敛只 eprintln 无告警 (Python `step4_rotate`
     未收敛不盖章 + Telegram error 告警防静默冻结); 面包度门禁 universe.db kv 无人写
     (`step46_breadth_gate` 职责); 选股日报无对应物 (`step5_report` → report.py)。
  2. 同时"实质轮换路径"从未在有进有出的场景下对过账 (此前只验过已收敛的 0 调整路径)。
- **决策**:
  1. `universe-engine::registry` 新增 `rotation_alert_message` / `mirror_breadth_gate_state`
     (fail-closed: FAIL 或引擎侧无状态不覆盖 kv) / `breadth_gate_weekly_message` /
     `generate_daily_report` (Python report.py 同格式, 落 `daily_reports`) /
     `universe_report_push_message` (HTML 转义 + 按转义后长度收敛 <4000);
  2. `xnlh-ops rotate` 收尾统一走 `main.rs::finalize_rotation`: 未收敛告警 → 门禁 kv
     镜像 + 周报推送 → 选股日报打印落库; 任一步失败不阻断轮换主体;
  3. 新增 `xnlh-ops universe-report [--date] [--push]` 子命令 (日报独立入口);
  4. 单测 5 项覆盖告警文案/镜像 fail-closed/周报 ON-OFF/日报逐字段格式/推送截断转义。
- **双轨对账结论 (有进有出场景)**: 从 state_log 逆推 09-29 轮换前状态, 同一输入分别
  喂 Python `evaluate_transitions(allow_rotation=True)` 与 Rust `rotate --force`:
  **轮换层 100% 同源** — 跌出 (KORU/SMSN) / 进入 (KIOXIA L=86.1, SKHX L=77.2) /
  state_log 审计文本逐字一致 / 最终池集合一致 / 门禁映射 434 键 + 110 别名键一致。
- **新发现缺口 (登记 T-OPS-07, 未在本次范围)**: Python 的**逐标的七态状态机**
  (`evaluate_transitions`: UNSEEN→QUALIFIED 的 720 根 bar 门槛、QUALIFIED→SHADOW
  分数连续确认、PRODUCTION→DECAY 连续低分+多窗恶化、DECAY→QUARANTINE、
  QUARANTINE→QUALIFIED) 在 Rust 侧**完全未实现** — 对账中 Python 额外产出
  META/QCOM QUALIFIED→SHADOW 两条, Rust 无。**cron 切换前必须补齐**, 否则新标的
  永停 UNSEEN、劣化标的不进 DECAY/QUARANTINE, "出选慢"防线失效。
- **影响**: quant-rs/crates/universe-engine/src/{registry.rs, asset_score_v2.rs},
  quant-rs/bins/xnlh-ops/src/main.rs (新 UniverseReport 子命令 + finalize_rotation),
  quant-rs/crates/sltp-engine/src/lib.rs (仅测试代码 clippy 收敛)。
- **验证**: cargo test --workspace 142 passed / 0 failed; cargo clippy --workspace
  --all-targets -D warnings 0 error; cargo fmt 0 diff; pytest 248 passed (基线不变);
  code_check 13/13 PASS; 实库日报演练 51KB 渲染正常。完整证据见
  [ROTATE_TAKEOVER_PARITY_20260929.md](ROTATE_TAKEOVER_PARITY_20260929.md)。
- **未决**: 本轮改动**未提交未部署**; cron 切换 (T-OPS-06) 须待 T-OPS-07 状态机移植
  完成后重新对账, 并由用户逐次批准部署。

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



---

## 早期架构决策历史归档

> 2026-09-20 及更早期的历史架构决策记录（DEC-20260910-01 ~ DEC-20260920-05 等 18 项决策）已归档至 [archive/docs/DECISIONS_ARCHIVE_20260920.md](../../archive/docs/DECISIONS_ARCHIVE_20260920.md)，历史全文亦由 Git 提交记录永久保存。
