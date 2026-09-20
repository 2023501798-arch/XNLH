---
doc_id: MAP-001
title: Python 侧模块功能地图与 Rust 移植对照
type: module
status: active
owner: quant-team
created_utc: 2026-09-19T13:00:00Z
updated_utc: 2026-09-20T15:10:00Z
supersedes: null
related:
  - CLAUDE.md
  - quant/docs/DECISIONS.md
  - quant/docs/TASK_BOARD.md
  - quant/docs/SYSTEM_MANUAL.md
---

# Python 侧模块功能地图与 Rust 移植对照 (PY_MODULE_MAP)

> **用途**: 回答两个问题 —— ① Python 侧到底实现了哪些功能？② Rust 移植是否完整？
> **背景**: 2026-09-19 审计发现 Rust 移植漏了 5 处 Python 已打过补丁的逻辑，
> 且都是"逐个踩坑才发现"。本表把对照关系一次性摊开，供后续自查。
> **不含运行时数字**（余额/持仓/池成员）。
>
> **边界 (2026-09-20)**: 本文是**对照参考**，不承载任务 —— §7 的未决项
> （信号频率/分布监控、Alpha 健康监控、scripts 对账覆盖扫描）已迁入
> `TASK_BOARD.md`（T-OBS-1..3 / T-AUDIT-1），未决事项以看板为准。

---

## 1. 四层分工

```
quant/trading/     引擎层   —— 生产逻辑的权威实现 (已封存, 由 Rust 接管运行)
quant/scripts/     工具层   —— 部署 / 巡检 / 对账 / 回测 / 数据
quant/universe/    研究层   —— 选股与滚动评估
quant/dashboard/   展示层   —— 只读面板 (Python, 仍生产运行)
quant-rs/          Rust 生产 —— 引擎 + 运维工具
```

---

## 2. `quant/trading/` 模块职责 (26 个)

| 模块 | 行数 | 职责 | Rust 对应 |
|:---|---:|:---|:---|
| `engine.py` | **2936** | 主编排器（见第 3 节拆解）| `xnlh-real` |
| `exchange.py` | 663 | 交易所适配（下单/查询/杠杆/止损单）| `hl-client` |
| `health.py` | 527 | 健康监控中心 | `xnlh-ops heartbeat/doctor` |
| `strategy_config.py` | 393 | 策略配置版本化 | ⚠️ **面板仍 import** |
| `monitor.py` | 376 | 记录一切供回放分析 | `event_log` + `signal_context` |
| `state.py` | 296 | shadow_state 键名注册表 | ✅ 已移植（#7）|
| `models.py` | 282 | 交易数据结构 | `quant-core` |
| `drawdown_monitor.py` | 278 | 回撤监控 + 熔断 | `breaker.rs` |
| `event_log.py` | 252 | 事件日志 | ✅ 已移植（#8）|
| `daily_report.py` | 226 | 日报 | ✅ 已移植（#9）|
| `pool_bridge.py` | 218 | 池桥接 | ✅ **生产在用** — `run_daily.step45_bridge` 调用（`xnlh-ops rotate` 已撤出 cron）|
| `order_manager.py` | 216 | 订单生命周期 | `engine.rs` 内联 |
| `risk.py` | 215 | 风控控制器 | `breaker.rs` + `config.rs` |
| `signal_builder.py` | 202 | 信号构建 | `signal-builder` crate |
| `shadow_exchange.py` | 202 | 影子交易所（模拟撮合）| `xnlh-ops`（部分）|
| `bar_watch.py` | 198 | K线流水线哨兵 | `xnlh-ops refresh` |
| `alert.py` | 142 | Telegram 告警 | `alert.rs` |
| `alpha_engine.py` | 140 | Alpha 引擎（dual_mode_1h）| `signal-builder` |
| `snapshot.py` | 120 | 数据快照 | ✅ 已移植（#10）|
| `exit_rules.py` | 117 | 出场判定**纯函数** | `sltp` crate |
| `factor_base.py` | 98 | 因子基类注册表 | `signal-builder` |
| `portfolio_manager.py` | 97 | 组合风险管理 | `config.rs` 常量 |
| `portfolio.py` | 72 | 持仓权重 | `WEIGHT_PER_ASSET` |
| `db.py` | 36 | DB 连接 | `db.rs` |

---

## 3. `engine.py` 聚合了什么（2936 行上帝对象）

| 方法 | 行数 | 职责 |
|:---|---:|:---|
| `run_cycle()` | **788** | 主循环：门禁 → 信号 → 风控 → 下单 |
| `sync_dashboard_state()` | 512 | 写面板所需状态 |
| `check_exits()` | 221 | 出场判定（TP/SL/EOD/保本/trailing）|
| `send_daily_report()` | 371 | 日报生成与推送 |
| `run()` | 123 | 进程循环 |
| `run_health_check()` | 37 | 健康检查 |
| `get_status()` | 10 | 状态查询 |

### `run_cycle()` 内部的门禁链（Python 权威顺序）

```
1. 更新当日 PnL
2. 回撤检查 + 熔断 (kill switch)
3. 未注资守卫 (equity 为 0 跳过信号与下单)
4. Preflight Gate (preflight_passed 键)        ← 已废弃
5. Breadth Gate (breadth_gate_state 键)
6. 更新 capital (mark-to-market)
7. Alpha Engine 生成信号
8. 周期去重 (dedup_bucket: day/hour)
9. 信号 DB 日志 (EXECUTED/BLOCKED/REVERSAL/HOLDING)
10. 组合权重分配 → 风控审批 → 订单生成
```

### 与 Rust 的对应

| Python 门禁 | Rust 状态 |
|:---|:---|
| 熔断 | ✅ `breaker_allowed` |
| 未注资守卫 | ⚠️ 仅 `breaker.rs` 内 `equity <= 0` 检查，**非独立守卫** |
| Preflight Gate | ✅ 不需移植（Python 侧 `preflight_gate.py` 已不存在）|
| Breadth Gate | ✅ `gate_allowed` |
| **Holiday Guard** | ✅ **2026-09-19 补上**（此前缺失）|
| 周期去重 | ✅ `has_daily_sig` |
| EOD | ✅ `is_eod` |
| 满仓 | ✅ `at_max_positions` |
| 持仓视图降级 | ✅ `positions_degraded`（Rust 独有，Python 无）|

---

## 4. 为什么做解耦 —— `[DEC-20260911-01]`

**背景**（原文）:

> 系统拟进一步利用 Rust 提升核心执行确定性与并发安全性，但现役 `quant/trading/engine.py`
> 达 2700 行，揉合了网络 I/O、交易所协议、数据库样板与订单状态机。**直接重写会产生巨大的回归风险。**

**两阶段定案**:

1. **阶段一（Python 增量解耦）**: 把分散在 `engine.py` 的 `_save_peak_price` / `_save_order` /
   `_load_state` 等数据库样板与状态机流转抽到 `state.py`，**外部签名不变**，
   用 `compare_trades.py` 验证 100% 逐比特同源。
2. **阶段二（Rust 状态机下沉）**: 纯确定性核心状态转移（持仓流转 / 保本锁 / 并发占位）
   用 Rust 实现，PyO3 导出给主流程；**网络与 Broker 适配保留在 Python**。

**实际演进**: 阶段二最终**超出原计划** —— `[DEC-20260917-01]` 改为 **Rust 全量接管**
（含网络与 Broker），Python 实盘服务物理拔除。

> **这就是"移植不完整"的结构性原因**: 原计划是"Rust 只做纯状态机 + Python 保留 I/O"，
> 实际做成了纯 Rust。**计划变更时，原 Python 侧的边界逻辑没有被系统地盘点**，
> 于是补丁（保本三段式 / asset ID 偏移 / DEX 列表 / 止损滑点 / 休市门禁）
> 在重写过程中逐个丢失，只能靠事后踩坑发现。

---

## 5. `quant/scripts/` 39 个脚本按功能分类

### 部署 (3)
| 脚本 | 作用 |
|:---|:---|
| `deploy.py` | Python 侧部署（含数据同步、选股行情拉新）|
| `deploy_rust_binary.py` | **Rust 二进制部署**（持仓门禁 + SHA256 强校验 + 自动重启）|
| `_server_migrate.py` | 服务器迁移辅助 |

### 巡检 / 健康 (8)
| 脚本 | 作用 | Rust 对应 |
|:---|:---|:---|
| `healthcheck.py` | 全系统体检门禁（13 项）| `xnlh-ops doctor` |
| `code_check.py` | 代码门禁（10 项，含 OPS_PARITY）| — |
| `check_breadth.py` | 面包度判定 | `xnlh-ops breadth` |
| `check_feed_live.py` | K线流活性检查 | `xnlh-ops refresh` 内 |
| `check_hl_data.py` | HL 数据检查 | — |
| `heartbeat_real.py` | 实盘心跳 | `xnlh-ops heartbeat` |
| `_server_freshness_gate.py` | 数据保鲜门禁 | `xnlh-ops` 内 |
| `_server_rotation_guard.py` | 轮换守卫 | ⚠️ **仍在 crontab 运行** |

### 对账 / 验证 (12)
| 脚本 | 作用 | Rust 对应 |
|:---|:---|:---|
| `compare_trades.py` | 实盘 vs 回测逐笔同源对账 | — |
| `compare_rust_py.py` | Python vs Rust 双引擎逐笔对账 | — |
| `compare_equity_curves.py` | 净值曲线对比 | — |
| `compare_portfolio_rust_py.py` | 组合层双端对账 | — |
| `compare_rolling_rust_py.py` | 滚动回测双端对账 | — |
| `verify_ops_parity.py` | 运维工具双端同源门禁 | — |
| `verify_integration.py` | 集成验证 | — |
| `verify_universe_gates.py` | 四道选股门禁核验 | — |
| `oos_parity.py` | 样本外一致性 | — |
| `rust_contract_audit.py` | Rust 契约审计 | — |
| `param_audit.py` | 参数一致性白盒审计 | — |
| `fresh_start_audit.py` | 冷启动审计 | — |

### 回测 / 研究 (4)
`backtest_hl_baseline.py`（官方基准回测）· `backtest_perf_snapshot.py` ·
`shadow_breakout.py` · `risk_envelope_sim.py`

### 数据 (6)
| 脚本 | 作用 | Rust 对应 |
|:---|:---|:---|
| `market_collector.py` | **行情采集器（生产运行）** | ⚠️ 仍是 Python |
| `sync_market_data.py` | 行情同步 | — |
| `sync_pool_candles.py` | 池内 K 线同步 | `xnlh-ops refresh` |
| `backfill_hl_history.py` | 历史回填 | — |
| `split_databases.py` | 分库 | — |
| `init_trading_db.py` | 建库 | `db.rs` open_db |

### 只读审计 (3)
`audit_hl_account.py`（账户审计）· `audit_hl_liquidity.py`（流动性审计）· `inspect_cloud.py`

### 测试 / 演练 (3)
`test_monday_signal_order.py` · `testnet_rehearsal_hl.py`（测试网演练）· `hl_setup_agent.py`

---

## 6. 已确认的移植缺失（本轮共补 5 处）

| # | 缺失项 | Python 权威位置 | 补齐日期 |
|:--:|:---|:---|:---|
| 1 | 保本三段式（BE_THRESHOLD/BE_BUFFER）| `exit_rules.py` | 本轮之前 |
| 2 | asset ID `110000` 偏移 | Python SDK 内置 | 本轮之前 |
| 3 | DEX 列表（10 个动态解析）| `exchange.py` | 本轮之前 |
| 4 | 止损滑点缓冲 2% | `broker.py:689`（T-23 补丁）| 2026-09-19 |
| 5 | **休市门禁 Holiday Guard** | `engine.py:1094`（2026-09-04）| 2026-09-19 |

## 7. 未实现清单（2026-09-19 扫描）

### 7.1 真缺失 — 有实际风险

| 项 | Python 权威位置 | 风险 | 状态 |
|:---|:---|:---|:---|
| **★ 轮换写池缺失** | `trading/pool_bridge.py:138` `sync_pool` | **14D 轮换名存实亡**: Rust `rotate` 更新 `universe.symbols` 状态与 `kv.last_rotation_date`，但**从不写引擎读池的 `pool_symbols`** → 09-29 轮换时日志显示"完成"、状态日期都更新，**生产池一个标的不换**（新标的不交易、该淘汰的继续交易）| ✅ 2026-09-19 已补 |
| 未注资时代重置 | `drawdown_monitor.py:170` `apply_fresh_start` | 账户清零后重入金 → peak 基线残留 → 新资金 < 旧峰值×90% → 每周期秒触发熔断（12h 冷却一过即复发）→ "系统活着但永远不下单" | ✅ 2026-09-19 已补 |
| 休市门禁 Holiday Guard | `engine.py:1094` | 周末/假日开仓，盘口极薄 | ✅ 2026-09-19 已补 |
| 止损滑点缓冲 2% | `broker.py:689`（T-23）| 跳空被 IOC 杀单，仓位裸奔 | ✅ 2026-09-19 已补 |

**共同模式**: 四项都是"Python 有补丁、Rust 重写时漏搬"，且都是**静默失效** ——
不报错、不崩溃、日志显示正常，只是功能不生效。这类缺陷最难发现，只能靠系统性对照。

**`apply_fresh_start` 的完整语义**（Python 原文注释）:

> 旧资金时代的 `peak_equity` 若跨清零残留, 会造成两类"信号出现但永不下单":
> a) 零权益周期: `drawdown_pct = peak/peak = 100% > 10%` → 当场熔断;
> b) 重入金后: 新资金 < 旧峰值×90% → 每周期秒触发熔断 (12h 冷却一过即复发)。
> 权益为 0 时无仓可护, 重置 peak/连亏计数/熔断闩锁**不放松任何在险约束**。

Rust 现状: `breaker.rs` 仅在 `equity <= 0` 时返回 `false`(拒绝开仓), **不重置 peak / 连亏 / 闩锁**。

### 7.2 能力缺失但当前不需要 — 无风险

| 项 | Python | Rust | 判定依据 |
|:---|:---|:---|:---|
| **影子模式** | `shadow_exchange.py`(202) 虚拟交易所 + `shadow_breakout.py` | 无 | Python 侧 crontab **0 条**、systemd **无单元** —— 已废弃不用。生产跑 real |
| 反转 `full_reverse` | `reversal_mode` 支持 `close_only`(默认)/`full_reverse` | 仅 `close_only`（`ExitKind::Signal` → `OrderPurpose::Reduce`）| 当前配置即 `close_only`, 行为一致 |
| Alpha 健康监控 | `health.py:128` `check_alpha_health`（IC 阈值 0.10）| 无 | 属研究侧能力, 对应任务板 `[WAIT-SAMPLE]` #11（样本不足）|
| 信号频率监控 | `health.py:80` `check_signal_frequency`（每标的每日预期 2 次 ±1）| 无 | 检测"数据新鲜但信号长期不出"（策略静默失效）。**非安全关键**（不亏钱, 只是不交易），但值得补 |
| 轮换成功标记 | `run_daily.py:494` 写 `kv.last_bridge_ok` | 无 | ✅ **已消解** — 选股链路回归 Python 后该标记恢复写入（Rust `rotate` 已撤出 cron）|
| 信号分布监控 | `health.py:207` `check_signal_distribution` | 无 | 同上, 观测性能力非风控 |
| 未注资守卫形态 | 独立守卫, `capital <= 0` 时跳过整个信号生成 | `breaker.rs` 内联 `equity <= 0` 拒绝开仓 | 效果等价, 只是语义不如 Python 清晰 |

### 7.3 已确认「不需移植」

| 项 | 原因 |
|:---|:---|
| Preflight Gate | `preflight_gate.py` 已不存在, `preflight_passed` 在 Python 侧无人引用（历史机制）|
| EOD 强平 | ✅ 已有: `ExitKind::EndOfDay`（`engine.rs:386`）|
| 出场类型全集 | ✅ 已有 7 种: TakeProfit / BreakEven / Trailing / StopLoss / Timeout / Signal / EndOfDay |
| 挂单卡住检查 | `health.py:380` `check_order_execution` 读 `orders` 表 —— 该表已删, 且 Rust 入场用 **IOC**（立即成交或取消）不会挂住 |
| `monitor.py` 部分能力 | `log_decision`/`log_intent`/`log_order`/`log_alpha_health` 对应的 4 张表**本轮已作为死表删除**；决策上下文改由 `signal_context` 承担（#10）|
| 信号锁 | Python `alpha_engine.py` 无实际锁机制（仅 engine 注释提及），非功能 |
| **`_server_rotation_guard.py`** | 2026-09-19 从 crontab **移除**。原逻辑: 查 `kv.last_bridge_ok`（当日戳）→ 有则 `restart xnlh-real` 装载新池。**但 Rust 引擎每整点周期自动检测池子轮换**（`engine.rs:267` `fresh_pool != self.active_pool` → 热更新），不需要重启；且 `last_bridge_ok` 的唯一写入者 `run_daily.py` 已不在 crontab → **09-29 轮换日起会误报**"轮换到期但无选股成功标记"。已移除, 备份在 `/tmp/cron.bak` |
| `_server_freshness_gate.py` | 仅 `--full` 部署时调用（部署期守卫），非运行时能力 |
| `order_manager.py` | 生命周期管理已在 `engine.rs` 内联 + `xnlh-ops cancel-all` 覆盖 |
| **状态转移审计表名** | ✅ 2026-09-19 已修：Rust `update_symbol_state` 原写**不存在的** `state_transitions`（字段名也与 Python 不同），错误被 `let _ =` 吞掉 → 转移记录静默丢失。已对齐 Python `db.py:100/165` 的 `state_log`（补 `from_state`）|

### 7.4 仍未扫描（本清单的边界）

以下**尚未逐一对照**，不代表无缺失:

- `scripts/` 中 12 个对账脚本的**覆盖完整性**（哪些 Rust 侧缺对应工具）
- `universe/`(16 个模块) 研究侧与 `universe-engine` crate 的逐项对应
- `health.py` 剩余项（`check_data_freshness` / `check_signal_frequency` / `check_positions`）与 `xnlh-ops heartbeat/doctor` 的**阈值**是否逐项一致

> 已扫描范围（本轮）: `trading/` 全部 26 个模块的关键函数 + `health.py` 8 项检查 +
> `order_manager` / `bar_watch` / `monitor` / `shadow_exchange` / `alpha_engine` 功能面。

---

## 8. 自查方法（复用本表）

改 Rust 交易逻辑前，按此三步：

1. **定位 Python 权威实现**: `grep -rn "<关键词>" quant/trading/ quant/config/`
2. **判断是否有补丁**: 看该处注释里的日期与 `P0/P1/T-xx` 标记 —— Python 的补丁都带编号
3. **确认 Rust 是否等价**: `grep -rn "<关键词>" quant-rs/`，若无对应实现即为缺失候选

> **Python 侧注释里的 `P0/P1/T-xx` 编号 = 踩过的坑**。Rust 重写时最容易丢的就是这些。
