# STOP-03：撤单结果不确定时的追踪、重试与重启恢复报告（返工复核版）

> **工单编号**: `T-FIX-20261018-STOP03`  
> **执行人**: `agy`  
> **基线分支**: `origin/main@0529f19`  
> **工作分支**: `agy/T-FIX-20261018-STOP03`  
> **报告日期**: 2026-10-18  

---

## 一、核心问题诊断与返工结论

本工单对实盘止损生命周期中“撤单结果不确定、网络异常与状态清理”的完整链路进行了源码审计、反向复现、最小修复，并结合 codex 预审（`7d85ede`）指出的 R1–R4 缺陷完成了集中返工。以下为四个核心问题的实测结论：

### 1. 新止损接受后，旧单撤销失败，旧 cloid 是否仍可追踪？
- **旧实现行为**：不可追踪。旧 `cancel_other_sl_orders` 撤销旧单若返回 `Err` 仅打日志；随后 `arm_exchange_sl` 立即用新单 cloid 覆盖 `shadow_state` 中的 `k_sl_cloid(sym)`，旧 cloid 彻底丢失。
- **首次修复问题（R2 崩溃窗口）**：新单接受后若在撤旧单网络 await 期间发生进程崩溃或中断，新单尚未落盘，旧单仍可能被误判。
- **返工修复后行为**：在发起撤旧单网络 await 之前，优先在本地 SQLite 中完成状态交接：旧单写入 `pending_sl_cancel_{sym}_{old_hex}` 待撤队列，新单写入当前活跃保护键。随后发起旧单撤销，成功则出队，失败或中断则保留在 pending 队列中。重启后新单为活跃保护，旧单在待撤队列中等待排空，避免跨网络 await 状态丢失。

### 2. 平仓后撤保护单超时或失败，是否清键导致永久丢失待清理订单？
- **旧实现行为**：是。旧 `cancel_exchange_sl` 无论撤单成功失败，无条件清空所有 SL 键。
- **首次修复问题（R2 持久化失败清键）**：若写入 `pending_sl_cancel` 发生数据库错误（如被触发器拦截或磁盘满），仍无条件调用 `clear_sl_keys`，导致唯一订单身份被抹除。
- **返工修复后行为**：平仓撤单失败时，若写入 `pending_sl_cancel` 队列失败，系统严格执行保留守卫，**绝不清除** `k_sl_cloid(sym)` 活跃键，仅清理价格和告警键，确保数据库中至少保留一份持久化订单身份。

### 3. Cancelled、AlreadyGone、Failed 和传输异常的处理是否符合各自证据？
- **`Cancelled`（撤销成功）**：交易所已确认撤销，属于明确终态，从 `pending_sl_cancel` 队列删除。
- **`AlreadyGone`（订单不存在/已成交/已撤销）**：在挂单查询视图可信且该订单已不在挂单列表时，判定为 AlreadyGone 终态，从 `pending_sl_cancel` 队列删除，不发多余网络撤单。
- **`Failed(err)`（交易所业务拒绝/繁忙）**：非终态，保留在 `pending_sl_cancel` 队列，递增重试计数并记录错误。
- **传输异常（网络超时 / 502 / 连接中断）**：非终态，保留在 `pending_sl_cancel` 队列，结合后续 15 秒节流的可信查询或退避重发核实。

### 4. 进程中断、查询降级、跨轮重试及同标的重新开仓时，是否漏清旧单或误撤新单？
- **查询降级/未知（R1 硬守卫）**：挂单查询为 `None` 或持仓处于 `degraded` 状态时，执行硬守卫直接返回，**发出 0 次网络撤单请求**，全部待撤记录保留在 SQLite 中，杜绝未知视图下的盲目撤单。
- **节流与批次预算（R4）**：15 秒退避节流前置覆盖空仓挂单查询与排空调用，主循环不再每秒发起多 DEX 挂单扫描；单批排空限制最大网络撤单请求数为 2（`MAX_DRAIN_REQUESTS_PER_CYCLE = 2`），未处理项递延到下个周期；有仓时优先执行 `evaluate_exits`，保障紧急退出不受待撤清理阻塞。
- **dry-run 隔离（R3）**：在 dry-run 模式下直接返回，既不发网络撤单，也**不删除或推进**真实的 `pending_sl_cancel` 队列。
- **同标的重新开仓**：排空过程校验待撤 `cloid` 是否与当前标的活跃持仓生效的 `k_sl_cloid` 一致，一致则拦截撤单并剔除队列，避免误撤新保护。

---

## 二、codex 3 项反向探针复现与修复（红转绿）

在返工前，将 codex 预审报告中附带的 3 项反向探针直接加入测试套件运行，捕获到确切的失败退出（退出码 101 / 1）：

```text
failures:
---- engine::tests::test_codex_stop03_unknown_view_must_not_send_cancel stdout ----
assertion `left == right` failed: unknown orders must not send cancel (left: 1, right: 0)

---- engine::tests::test_codex_stop03_failed_pending_write_must_retain_identity stdout ----
panicked at failed pending write must not erase the only durable order identity

---- engine::tests::test_codex_stop03_dry_run_must_preserve_real_pending stdout ----
assertion failed: check_pending_sl_cancel_exists(&engine.conn, sym, cloid)

test result: FAILED. 0 passed; 3 failed; 0 ignored; 0 measured; 133 filtered out; finished in 0.10s
```

实施 R1–R4 修复后重新运行：

```text
running 3 tests
test engine::tests::test_codex_stop03_dry_run_must_preserve_real_pending ... ok
test engine::tests::test_codex_stop03_unknown_view_must_not_send_cancel ... ok
test engine::tests::test_codex_stop03_failed_pending_write_must_retain_identity ... ok

test result: ok. 3 passed; 0 failed; 0 ignored; 0 measured; 137 filtered out; finished in 0.12s
```

3 项反向探针全部转绿。

---

## 三、修改明细与关键代码

### 1. `quant-rs/bins/xnlh-real/src/engine.rs`
- **R1 守卫**：在 `drain_pending_sl_cancels_internal` 中，若 `trusted_open_orders` 为 `None`，记录 warning 并立即 `return`，不发出任何撤单网络请求；
- **R2 崩溃窗口与写失败保护**：
  - `arm_exchange_sl`：新单 `place_order` 成功后，先将旧单写入 `pending_sl_cancel`、新单写入活跃键，然后再进入 `cancel_single_old_sl.await`；
  - `cancel_exchange_sl`：撤单失败后若 `record_pending_sl_cancel` 也返回 `Err`，标记 `retain_active_key = true`，保留 `k_sl_cloid`，不执行抹除；
- **R3 dry-run 隔离**：在 `drain_pending_sl_cancels_internal` 开头，若 `self.dry_run` 为 true 直接 `return`，不枚举删除真实待撤记录；
- **R4 节流前置与执行序调整**：
  - 增加 `is_pending_cancel_drain_due(&self, now) -> bool`；
  - 在空仓路径中，仅当节流到期且存在待撤记录时才发起 `get_open_orders` 与排空；
  - 在有仓路径中，先执行 `self.evaluate_exits` 和 `self.ensure_exchange_sls`，随后复用已查询的挂单切片在节流到期时执行排空；
  - 单批次引入 `MAX_DRAIN_REQUESTS_PER_CYCLE = 2` 网络撤单预算。

---

## 四、测试覆盖与验证收据

在受控 Broker 与私有 SQLite 运行专项测试：

### 1. 场景列表（共 17 项测试）

| 分类 | 编号 / 名称 | 验证点 | 结果 |
|---|---|---|---|
| **codex 探针** | `test_codex_stop03_unknown_view_must_not_send_cancel` | 未知挂单视图下撤单调用为 0，队列保留 | **PASS** |
| **codex 探针** | `test_codex_stop03_failed_pending_write_must_retain_identity` | 触发器注入 pending 写失败，活跃键不被抹除 | **PASS** |
| **codex 探针** | `test_codex_stop03_dry_run_must_preserve_real_pending` | dry-run 运行不删除预置真实 pending | **PASS** |
| **真实接线** | `test_stop03_evaluate_exits_wiring_throttle_avoids_repeated_open_orders_queries` | 真实主入口下，15s 内多次调用不重复查挂单 | **PASS** |
| **真实接线** | `test_stop03_evaluate_exits_wiring_degraded_positions_never_drains_blindly` | 真实主入口下，持仓降级跳过排空，0 撤单 | **PASS** |
| **真实边界** | `test_stop03_drain_batch_budget_limits_requests_per_cycle` | 5 个挂单待撤时，单批仅发 2 次网络撤单，余项递延 | **PASS** |
| **真实边界** | `test_stop03_replacement_crash_window_recovery_across_restart` | 换防网络 await 失败后重启，新单为活跃，旧单可排空 | **PASS** |
| **原有全场景** | 场景 1~10（带可信视图上下文更新） | 换防、AlreadyGone、重启、多次换防、挂设失败保留原单、降级未知、重新开仓防误撤、其他订单隔离、dry-run 零写、写失败捕获 | **10 项 PASS** |

### 2. 命令执行收据
- `cargo test -p xnlh-real -- test_stop03`: **14 passed; 0 failed** (0.25s)；
- `cargo test -p xnlh-real -- test_codex_stop03`: **3 passed; 0 failed** (0.12s)；
- `cargo fmt --check -p xnlh-real`: **clean**；
- `cargo clippy -p xnlh-real`: **clean (0 warnings)**。

---

## 五、未验证场景与边界说明

1. **多 DEX 并发超时部分完成时的混合终态**：当前测试在受控 Broker 模拟了单 DEX 语义，多 DEX 部分成功部分超时的真实并发响应仍依赖实盘真实事件推进；
2. **SQLite 进程级硬 kill 掉电**：当前测试通过 drop 实例并重新 open 数据库模拟中断重启，未覆盖系统掉电导致的 SQLite WAL 恢复阶段；
3. **未改动策略与风控参数**：未修改突破模型计算、未修改任何交易参数与阈值；
4. **未连接生产、未部署、未合入 main**：分支提交供 codex 集中复核。
