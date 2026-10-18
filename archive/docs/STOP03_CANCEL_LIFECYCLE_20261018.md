# STOP-03：撤单结果不确定时的追踪、重试与重启恢复报告

> **工单编号**: `T-FIX-20261018-STOP03`  
> **执行人**: `agy`  
> **基线分支**: `origin/main@0529f19`  
> **工作分支**: `agy/T-FIX-20261018-STOP03`  
> **报告日期**: 2026-10-18  

---

## 一、核心问题诊断与结论

本工单对实盘止损生命周期中“撤单结果不确定、网络异常与状态清理”的完整链路进行了源码审计、反向复现与最小修复，回答了以下四个核心问题：

### 1. 新止损接受后，旧单撤销失败，旧 cloid 是否仍可追踪？
- **旧实现行为（有缺陷）**：不可追踪。旧 `cancel_other_sl_orders` 撤销旧单若返回 `Err`（超时或 5xx），仅打印 eprintln 告警；随后 `arm_exchange_sl` 立即用新单 cloid 覆盖 `shadow_state` 中的 `k_sl_cloid(sym)`。旧 cloid 彻底从本地状态丢失，链上旧挂单沦为幽灵单。
- **修复后行为**：可可靠追踪。旧单撤销失败或超时时，立即以强原子性写入独立键 `pending_sl_cancel_{sym}_{old_hex}`。即使当前活动止损已覆写为新单，旧单仍然被独立持久化于 SQLite，由引擎后续的节流 drain 机制持续追偿直至终态。

### 2. 平仓后撤保护单超时或失败，是否清键导致永久丢失待清理订单？
- **旧实现行为（有缺陷）**：是，导致永久丢失。旧 `cancel_exchange_sl` 发起撤单后，无论 `cancel_sl_cloid_hex` 成功或失败，无条件执行 `db::clear_sl_keys(&self.conn, sym)` 清空所有 SL 键。撤单超时的止损单被直接抹去痕迹，成为脱离账本跟踪的交易所残留订单。
- **修复后行为**：否。撤单失败时，先将目标订单写入 `pending_sl_cancel_{sym}_{cloid_hex}` 队列，再清理当前持仓的活跃 SL 键。活跃键虽然重置，但待清理身份已进入持久化队列，绝不遗漏。

### 3. Cancelled、AlreadyGone、Failed 和传输异常的处理是否符合各自证据？
- **`Cancelled`（撤销成功）**：交易所已确认撤销，属于明确终态。直接从 `pending_sl_cancel` 队列物理删除。
- **`AlreadyGone`（订单不存在/已成交/已撤销）**：交易所已确认无此订单，属于明确终态。直接从 `pending_sl_cancel` 队列物理删除。
- **`Failed(err)`（交易所业务拒绝，如 rate limit / 繁忙）**：非终态。保留在 `pending_sl_cancel` 队列中，更新重试计数和最新错误信息，等待退避重试。
- **传输异常（网络超时 / 502 / 连接中断）**：状态未决（交易所可能已执行也可能未收到）。保留在 `pending_sl_cancel` 队列中，结合后续可信 `get_open_orders` 核实或退避重发，绝不盲目假定失败或成功。

### 4. 进程中断、查询降级、跨轮重试及同标的重新开仓时，是否漏清旧单或误撤新单？
- **进程中断与重启恢复**：待撤销队列写入 SQLite `shadow_state`，引擎重启后直接通过 `list_pending_sl_cancels` 自动恢复排空，无缝衔接。
- **查询降级/未知（`orders_query_unknown` / `positions_degraded`）**：严格执行 fail-closed，绝不根据不完整或失败的查询结果盲目假定订单已消失（不触发 AlreadyGone），继续保留队列。
- **跨轮重试**：引擎主循环内置 15s 退避节流，避免在交易所接口故障或限流期每秒轰炸。
- **同标的重新开仓（防误撤新保护守卫）**：
  1. 撤单操作严格绑定确定性的 `ClientOrderId`（UUID 级精准匹配），绝不按标的符号盲撤；
  2. 显式守卫保护：若待清理订单的 cloid 恰好等于当前标的活跃持仓正在生效的 `sl_cloid`，守卫立即拦截撤单并剔除队列，坚决捍卫新保护单存活。

---

## 二、旧实现反向复现证据

在未实施修复的旧源码上，使用真实引擎接口与受控 Broker 运行定向反向复现测试，精确命中两个核心缺陷断言：

```text
running 2 tests
test engine::tests::test_stop03_reproduce_replacement_cancel_failure_loses_old_cloid ... FAILED
test engine::tests::test_stop03_reproduce_exit_cancel_failure_clears_keys_and_loses_cloid ... FAILED

failures:
---- engine::tests::test_stop03_reproduce_replacement_cancel_failure_loses_old_cloid stdout ----
thread 'engine::tests::test_stop03_reproduce_replacement_cancel_failure_loses_old_cloid' panicked at bins/xnlh-real/src/stop03_cancel_lifecycle_tests.rs:144:5:
旧单 old_cloid 撤销失败后必须被持久化追踪，绝不能丢失！

---- engine::tests::test_stop03_reproduce_exit_cancel_failure_clears_keys_and_loses_cloid stdout ----
thread 'engine::tests::test_stop03_reproduce_exit_cancel_failure_clears_keys_and_loses_cloid' panicked at bins/xnlh-real/src/stop03_cancel_lifecycle_tests.rs:189:5:
平仓撤单失败后必须转入待清理持久化队列，绝不能静默清键丢失！

failures:
    engine::tests::test_stop03_reproduce_exit_cancel_failure_clears_keys_and_loses_cloid
    engine::tests::test_stop03_reproduce_replacement_cancel_failure_loses_old_cloid

test result: FAILED. 0 passed; 2 failed; 0 ignored; 0 measured; 122 filtered out; finished in 0.14s
```

---

## 三、最小修复实现

修复高度聚焦于止损订单追踪与清理的健壮性，复用既有 SQLite `shadow_state` 表，不新建多余基础设施，不修改策略模型与入场信号逻辑。

### 1. `db.rs`：待清理止损单独立持久化键
- 注册键前缀：`k_pending_sl_cancel(sym, cloid_hex) -> String { format!("pending_sl_cancel_{sym}_{cloid_hex}") }`；
- 提供标准化操作函数：
  - `record_pending_sl_cancel(&conn, sym, cloid, now, err)`：记录待清理订单元数据（创建时间、重试次数、最新错误）；
  - `update_pending_sl_cancel_attempt(&conn, sym, cloid, now, err)`：重试递增计数并刷新时间戳；
  - `delete_pending_sl_cancel(&conn, sym, cloid)`：终态物理删除；
  - `list_pending_sl_cancels(&conn)`：跨标的查询所有待清理项；
  - `has_pending_sl_cancels(&conn)`：轻量探测是否存在待清理项。

### 2. `engine.rs`：撤单失败入队与 Draining 闭环
- **换防时**（`cancel_other_sl_orders`）：撤销旧止损若失败，将 `old_hex` 写入 `pending_sl_cancel` 队列，随后才允许新单覆盖 `k_sl_cloid`；
- **平仓时**（`cancel_exchange_sl`）：撤单失败时先将目标 cloid 写入 `pending_sl_cancel` 队列，再清理当前仓位的活跃键；
- **排空重试**（`drain_pending_sl_cancels`）：
  - **15s 退避节流**：记录 `last_pending_cancel_drain`，非强制调用下至少间隔 15s 触发一次；
  - **防误撤守卫**：检查待撤 cloid 是否与当前有持仓标的的活跃 `k_sl_cloid` 一致，一致则拒绝撤销；
  - **可信查询终态**：若传入完整的 `trusted_open_orders` 且该 cloid 已不在挂单列表中，确认其已终态（`AlreadyGone`），直接删除待撤项；
  - **精准执行**：调用 `cancel_sl_cloid_hex`，仅在返回 `Cancelled` 或 `AlreadyGone` 时出队，其余错误保留并更新状态；
- **主流程接线**：
  - `evaluate_exits_and_risk` 在持仓状态收到可信 `get_open_orders` 时驱动 drain，在查询报错降级时传入 `None` 尝试基于超时的保守重发；
  - 空仓且无降级时，若发现 `has_pending_sl_cancels`，同样执行挂单查询与 drain 闭环。

---

## 四、10 大场景定向验证

在 `stop03_cancel_lifecycle_tests.rs` 中实现了针对工单约束的全场景覆盖测试：

| 编号 | 场景描述 | 验证结果 |
|---|---|---|
| 1 | 新单接受、旧单撤销失败；随后 drain 恢复成功 | **PASS** |
| 2 | 请求报错但交易所可能已撤销，随后可信查询确认终态 (AlreadyGone) | **PASS** |
| 3 | 平仓后撤单失败，重启仍能找回待处理身份并成功清理 | **PASS** |
| 4 | 连续两次换防，多个旧 cloid 都不丢失，全部可靠留存并排空 | **PASS** |
| 5 | 新单挂设失败时，旧保护不被撤销，完好保持原单存活 | **PASS** |
| 6 | 订单/持仓查询未知或降级，不能假定空仓、已撤或盲目操作 | **PASS** |
| 7 | 同标的重新开仓后，旧清理任务不能撤新保护，守卫有效拦截 | **PASS** |
| 8 | 手工单、其他模型/DEX的订单不因同名标的被撤销，精准隔离 | **PASS** |
| 9 | dry-run 模式零真实写请求；清理逻辑不阻断必要平仓 | **PASS** |
| 10 | 持久化失败明确捕获与向上传播，不冒称可靠追踪 | **PASS** |

### 验证输出收据
- **专项测试**: `cargo test -p xnlh-real -- test_stop03` -> **10 passed; 0 failed** (0.23s)；
- **全量定向单测**: `cargo test -p xnlh-real` -> **133 passed; 0 failed** (16.29s)；
- **代码规范与 Lint**: `cargo clippy -p xnlh-real && cargo fmt --check` -> **0 warnings, clean**。

---

## 五、未做事项与边界声明

1. **未修改业务策略与参数**：未改动突破模型、入场信号、K 线指标及风控阈值；
2. **未引入外部平台**：未新增外部监控服务或独立数据库；
3. **未合入主干、未连生产、未部署**：代码保留在独立工作分支 `agy/T-FIX-20261018-STOP03`，交 `codex` 集中预审。
