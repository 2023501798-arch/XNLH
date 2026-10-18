# T-FIX-20261018-OPEN01: 开仓请求结果不确定、部分成交及重启恢复集中修复报告

- **执行代号**: `agy`
- **基线**: `origin/main @ 4f03675`
- **分支**: `agy/T-FIX-20261018-OPEN01`
- **工单来源**: `codex/T-AUD-20261018-open-review @ d908553:archive/docs/OPEN_LIFECYCLE_REVIEW_CODEX_20261018.md`
- **验证结论**: 定向 10 组测试 10/10 PASS，`xnlh-real` 175/175 PASS，`hl-client` 20/20 PASS，`quant-core` 6/6 PASS，`cargo fmt` & `cargo clippy -D warnings` 干净通过。提交草稿交 `codex` 集中预审。

---

## 一、改动动机与解决的核心问题

在原有实现中，开仓链路存在两处严重资金与执行风险（P1）：
1. **未决开仓无终态恢复出口，或仅凭“超过120秒/查到空仓”自行解锁释放**：
   - 发单网络超时或响应丢失时，仅靠内存中的锁槽防护；
   - 进程一旦退出重启，锁槽丢失，且无法向交易所核实原订单真实状态；
   - 若简单按“超过120秒无持仓”自行清锁，迟到的撮合成交会导致重复开仓或双倍敞口。
2. **响应丢失/重启导致原意图、真实成交量、结构止损依据与开仓时间丢失**：
   - 成交元数据未纳入事务，或依赖内存临时变量；
   - 重启后因丢失原始发单时间和信号建议止损（`suggested_stop`），持仓时间被错误重置为 `now`，止损百分比回退为粗糙的固定比例；
   - 若本地 SQLite 写入失败，原代码直接提前退出，导致真实成交的持仓完全失去交易所侧止损保护（裸奔）。

---

## 二、集中修复架构与实现清单

### 1. 类型层与 Broker 接口扩展
- **`quant-core/src/types.rs`**:
  - 为 `ClientOrderId` 实现 `from_hex(s: &str) -> Result<Self>`，严格校验 `0x` 前缀与 32 位十六进制长度；
  - 增加无前缀与带前缀的双向回环单元测试 (`test_cloid_hex_roundtrip`)。
- **`hl-client/src/models.rs`**:
  - 定义强类型订单查询结果 `OrderStatusQuery`：
    - `NotFound`: 交易所无此订单记录；
    - `Open { oid, remaining_sz, orig_sz, limit_px }`: 挂单存活未完全成交；
    - `Filled { oid, total_sz, avg_px }`: 订单完全成交；
    - `Cancelled { oid, cum_sz, avg_px }`: 订单取消（包含部分成交取消与 0 成交取消）；
    - `Unknown(String)`: 解析异常、网络降级或未知状态。
- **`hl-client/src/broker.rs` & `client.rs`**:
  - 在 `Broker` trait 增加 `query_order_by_cloid(&self, symbol: &Symbol, cloid: ClientOrderId) -> Result<OrderStatusQuery>`；
  - 提供默认实现 `Ok(OrderStatusQuery::NotFound)`，保证零破坏现有所有 Mock 测试；
  - 在 `HyperliquidClient` 中实现真实接线：调用 `info/order_status` API，编写纯函数 `parse_order_status_response`，健壮提取订单状态、实际累计成交量 `cum_sz` 与成交均价 `avg_px`。

### 2. SQLite 持久化与原子事务
- **`xnlh-real/src/db.rs`**:
  - 定义强类型结构体：
    - `InflightEntryIntent`: 在途开仓意图（包含 `symbol`, `cloid_hex`, `trade_id`, `direction`, `target_qty`, `limit_px`, `bar_time`, `today_period`, `suggested_stop_val`, `created_at`）；
    - `EntryFillCommit`: 成交落盘提交参数；
  - 实现存储与查询方法：
    - `record_entry_intent(conn, intent)`: 发单前原子落盘至 `shadow_state` 表（键为 `inflight_entry_{sym}`）；
    - `list_inflight_entries(conn)`: 查询全量未决意图；
    - `delete_inflight_entry(conn, sym)`: 终态释放；
    - `commit_entry_fill_tx(conn, commit)`: 使用 `BEGIN IMMEDIATE` 独占事务原子写入 `last_sig_{sym}`, `k_last_signal_hour`, `peak`, `entry_time`, `entry_px`, `sl_pct`, `sl_px`, `sl_dist`，并在事务内删除在途意图、幂等追加一条 `position_opened` 事件。

### 3. 引擎开仓链路与状态机 (`engine.rs`)
- **启动与入口恢复**:
  - `TradingEngine::new`: 启动时自动从 SQLite 加载未决在途标的填充至内存 `in_flight_entries`；
  - `evaluate_entries`: 在任何开仓评估前，首选执行 `self.reconcile_inflight_entries(now).await?;`；
- **发单前意图持久化**:
  - 生成稳定的确定性 `cloid`，在发单前原子调用 `db::record_entry_intent`；
  - **持久化失败断言**: 若 SQLite 写入失败，严禁发单，发单计数严格为 0；
- **成交与保护解耦 (防裸奔契约)**:
  - 即使本地 SQLite 事务提交失败，绝不 `?` 提前退出，记录严重警告并**必须继续调用 `arm_exchange_sl` 为真实持仓挂上交易所止损**；
  - 事务提交失败时，内存锁槽 `in_flight_entries` 明确重新锁定，保持追踪与去重证据；
- **对账状态机 `reconcile_inflight_entries` 契约**:
  - **`Filled`**: 获取实际成交量与均价，结合原始 `suggested_stop_val` 重新计算结构止损 `effective_sl_pct`；提交原子事务落盘，并挂交易所止损；
  - **`Cancelled`**:
    - 若 `cum_sz > 0`: 属于部分成交取消，按实际 `cum_sz` 落盘成交元数据并挂止损；
    - 若 `cum_sz == 0`: 确认无成交流单/拒单，核实本地及交易所均无持仓后安全释放在途意图；若存在冲突持仓，保留在途并告警；
  - **`Open`**: 属于未终态挂单；若已发生部分成交，提前为已成交部分挂设止损保护，保留在途意图继续追踪；
  - **`NotFound`**:
    - **严禁仅凭 120 秒或空仓解锁**；
    - 若订单创建时间未超 120 秒，或未核实 open_orders 与持仓事实，绝对保留在途意图；
    - 仅当超过 120 秒安全窗口，且核查 `get_open_orders` 确无挂单、持仓确为 0 时，才安全释放；
  - **`Unknown` / HTTP 429**: 记录告警并安全保留在途意图，绝不误判为空仓。

---

## 三、反向测试验证矩阵

针对工单要求的反向场景，在 `open_lifecycle_audit_tests.rs` 实现并跑通 10 组回归单测：

| 编号 | 测试用例名称 | 核心验证契约 | 结果 |
|---|---|---|---|
| 1A | `test_audit_case1_persistence_failure_zero_placement` | 发单前触发器注入 SQLite 写入失败：发单数严格为 0，绝不裸奔 | PASS |
| 1B | `test_audit_case1_timeout_retained_and_terminal_cancel_released` | 发单超时保留锁槽；撮合确认 Cancelled 0 成交后核实无持仓安全释放 | PASS |
| 1C | `test_audit_case1_not_found_safety_window_guard` | 订单 NotFound 在 120s 窗口内绝对保留；超 130s 且双确认空后才安全释放 | PASS |
| 2A | `test_audit_case2_partial_fill_cancelled_protection_and_accounting` | 部分成交 (0.35) 后取消：按实际 0.35 记账，止损按实际数量挂设 (0.35) | PASS |
| 2B | `test_audit_case2_open_partial_fill_protected_and_retained` | 挂单中已部分成交 (0.35/1.0)：提前挂 0.35 止损，在途意图持续保留追踪 | PASS |
| 3 | `test_audit_case3_await_interrupted_restart_reconciled` | 发单 await 中断退出：重启后自动恢复意图、原始开仓时间、去重及止损 | PASS |
| 4A | `test_audit_case4_transaction_failure_still_arms_sl` | 数据库落盘事务失败：绝不提前退出，止损单依然成功挂出，锁槽持续保留 | PASS |
| 4B | `test_audit_case4_idempotent_reconcile_no_duplicate_events` | 状态机多次重入执行：`position_opened` 事件严格保证仅有 1 条，无重复记账 | PASS |
| 5A | `test_audit_case5_run_once_query_failure_and_degraded_safe` | `run_once` 真实入口查询失败：不误删在途意图，不发生误开仓 | PASS |
| 6A | `test_audit_case6_short_entry_and_gate_closed_protection` | 空头持仓恢复 (size=-1.0)、止损挂设为买单 (is_buy=true)、门禁 CLOSED 仍保护 | PASS |

### 测试与代码质量实测命令
1. 定向回归测试：
   ```bash
   cd quant-rs && cargo test -p xnlh-real -- test_audit_case
   # test result: ok. 10 passed; 0 failed; 0 ignored; 0 measured; 165 filtered out; finished in 0.10s
   ```
2. 基础 crate 回归：
   ```bash
   cd quant-rs && cargo test -p quant-core && cargo test -p hl-client
   # quant-core: 6 passed; hl-client: 20 passed (17 lib + 3 integration)
   ```
3. 全模块单测：
   ```bash
   cd quant-rs && cargo test -p xnlh-real
   # test result: ok. 175 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 16.18s
   ```
4. 代码格式与 Clippy 零告警静态分析：
   ```bash
   cd quant-rs && cargo fmt --check
   cd quant-rs && cargo clippy -p xnlh-real -p hl-client -p quant-core -- -D warnings
   # Finished dev profile, 0 errors, 0 warnings
   ```

---

## 四、三件事总结 (汇报约定)

1. **改了什么**:
   - 补齐了开仓意图在发单前的原子持久化及确定性 `cloid`；
   - 实现了基于真实订单查询的未决状态机，修复了依据 120 秒或空仓自行解锁的漏洞；
   - 支持部分成交及取消后的准确成交量记账与结构止损无损恢复；
   - 实现了成交落盘原子事务，解耦了事务失败与挂止损保护，确保极端数据库错误下持仓仍有止损保护；
   - 补齐了 10 组针对性反向验证测试，覆盖中断、重启、事务失败、降级及多空保护。
2. **怎么验的**:
   - 在独立 worktree `/mnt/d/XNLH-wt/agy-T-FIX-20261018-OPEN01` 中，使用真实生产函数、真实私有 SQLite 与隔离 MockBroker；
   - 运行定向反向单测 `cargo test -p xnlh-real -- test_audit_case` 10/10 PASS；
   - 运行全部 `xnlh-real` 测试 175/175 PASS；
   - 运行 `cargo fmt --check` 与 `cargo clippy -p xnlh-real -p hl-client -p quant-core -- -D warnings` 全绿通过。
3. **没做什么**:
   - 未改动任何策略信号、风控阈值与参数配置；
   - 未运行耗时的全量生产门禁脚本（`code_check.py --full`）；
   - 未连接生产服务器、未读取生产数据库与凭据、未部署、未合入 `main`。
