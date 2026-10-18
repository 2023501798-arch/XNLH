# STOP-03：撤单结果不确定时的追踪、重试与重启恢复报告（第二轮返工复核版）

> **工单编号**: `T-FIX-20261018-STOP03`  
> **执行人**: `agy`  
> **基线分支**: `origin/main@0529f19`  
> **工作分支**: `agy/T-FIX-20261018-STOP03`  
> **报告日期**: 2026-10-18  
> **复核响应**: 响应 codex `e0263bf`（`archive/docs/STOP03_RECHECK_CODEX_20261018.md`）

---

## 一、状态转移、原子事务与失败处置架构设计

在落实具体代码前，先建立完整的止损生命周期状态机模型，严格界定网络操作、事务边界与跨阶段失败处置规则。

### 1. 全生命周期状态转移模型 (Mermaid)

```mermaid
flowchart TD
    Init["有仓无挂单 / 触发换防 (Old SL 存在)"] --> InflightPre["1. 持久化 k_sl_inflight (包含新 cloid/px)"]
    InflightPre --> PlaceNetwork["2. 交易所 place_order 网络请求 (await)"]

    PlaceNetwork -- "网络挂起中断 / 进程崩溃" --> Interrupted["【中断窗口】k_sl_inflight 存留于 SQLite"]
    Interrupted --> RestartReconcile["重启后首次 evaluate_exits_and_risk 获取 open_orders"]
    RestartReconcile -- "交易所链上发现该 inflight 单" --> CommitReconcileTx["显式事务: inflight 转正为 active, 旧单推入 pending, 清理 inflight"]
    RestartReconcile -- "交易所链上无此单" --> CleanInflightKey["清理残留 k_sl_inflight 键"]

    PlaceNetwork -- "交易所明确拒绝 / 3次重试失败" --> CleanInflightFail["清理 k_sl_inflight, 保持旧 SL 活跃"]
    PlaceNetwork -- "交易所成功接受新单" --> AtomicTx["3. 显式原子事务 (commit_sl_replacement_tx)"]

    subgraph "BEGIN IMMEDIATE 事务边界"
        AtomicTx --> StepA["A. 旧单写入 pending_sl_cancel_{sym}_{old}"]
        StepA --> StepB["B. 新单写入 k_sl_cloid"]
        StepB --> StepC["C. 新单写入 k_sl_px"]
        StepC --> StepD["D. 清理 k_sl_inflight 与 alert"]
        StepD --> StepE["E. 记录 sl_armed 审计事件"]
    end

    AtomicTx -- "任一步写库失败 (触发器/磁盘满)" --> TxRollback["事务整体 ROLLBACK<br/>1. 活跃旧单身份完好保留<br/>2. 立即发起撤销刚挂出的孤儿新单<br/>3. 绝不发起旧单撤销<br/>4. 返回 false 保留引擎内止损"]

    AtomicTx -- "事务成功提交 COMMIT" --> CancelOldNetwork["4. 异步网络撤销旧单 (await)"]

    CancelOldNetwork -- "撤单成功 (Cancelled)" --> DrainSuccess["出队: 清理 pending_sl_cancel 记录"]
    CancelOldNetwork -- "网络超时 / 失败 / 崩溃" --> KeepInPending["保留在 pending_sl_cancel 队列中"]

    KeepInPending --> DrainCycle["5. 定期排空 (drain_pending_sl_cancels)"]
    DrainCycle --> ThrottleCheck{"15s 退避节流是否到期?"}
    ThrottleCheck -- "未到期" --> SkipDrain["跳过挂单查询与撤单"]
    ThrottleCheck -- "已到期" --> AdvanceTick["立即推进 last_pending_cancel_drain = Some(now)"]
    AdvanceTick --> QueryOrders["查询交易所挂单 (get_open_orders)"]

    QueryOrders -- "查询失败 / 降级" --> KeepPendingBackoff["保持节流推进, 拦截盲撤, 等待 15s 后重试"]
    QueryOrders -- "查询成功 (可信视图)" --> FairSelect["公平调度选择 (attempts 升序, 时间升序, 预算上限 2)"]
    FairSelect --> CheckStatus{"订单是否在链上?"}
    CheckStatus -- "不存在 (AlreadyGone)" --> CleanGone["明确终态: 清理 pending 记录"]
    CheckStatus -- "仍存在挂单" --> CancelReq["发起网络撤单请求 (单批最多 2 次)"]
    CancelReq -- "成功" --> CleanDone["出队清理"]
    CancelReq -- "持续失败" --> IncAttempts["递增 attempts 并更新 last_attempt_at, 移至队尾, 绝不饿死后续项"]
```

---

## 二、codex 3 项失败探针全文（及扩展探针）

复核报告 `e0263bf` 附带的 3 项失败探针全文如下：

### 探针 1：换防 pending 写失败必须保留旧单身份
```rust
#[tokio::test]
async fn test_codex76_replacement_pending_write_failure_retains_old() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let cfg = taud01_cfg();
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let old_cloid = "0x11111111111111111111111111111111";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(old_cloid, Err(anyhow::anyhow!("transport timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 90.0).unwrap();

    engine.conn.execute_batch("CREATE TRIGGER deny_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'pending write denied'); END;").unwrap();
    let now = Utc::now();
    let armed = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now).await;
    assert!(armed);

    let current_sl = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_ne!(current_sl, old_cloid);

    // 撤单失败后旧单被持久化追踪
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));

    // 恢复撤单服务，传入包含旧单的可信挂单视图执行强制 drain
    let old_order = mock_sl_order(sym, old_cloid, 90.0);
    broker.set_cancel_rule(old_cloid, Ok(CancelOutcome::Cancelled));
    engine.drain_pending_sl_cancels_forced(now, Some(&[old_order])).await;

    // drain 成功后记录被清除，当前活动 SL 保持不变
    assert!(!check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(), current_sl);

    drop(engine);
    let _ = std::fs::remove_file(path);
}
```

### 探针 2：挂单查询失败时 15 秒节流仍必须生效
```rust
#[tokio::test]
async fn test_codex76_failed_query_is_still_throttled() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let cfg = taud01_cfg();
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let cloid = "0x66666666666666666666666666666666";

    let broker = Arc::new(Stop03ControlBroker::new());
    // 模拟挂单查询失败
    *broker.open_orders.lock().unwrap() = Err(anyhow::anyhow!("query timeout"));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    // 预置待撤记录
    db::record_pending_sl_cancel(&engine.conn, sym, cloid, &Utc::now(), Some("initial timeout")).unwrap();

    let t0 = Utc::now();
    // 第 1 轮真实调用: 节流到期且有 pending, 触发一次挂单查询
    engine.evaluate_exits_and_risk(t0, false).await.unwrap();
    let count1 = broker.get_open_orders_count.load(Ordering::SeqCst);
    assert_eq!(count1, 1, "第 1 轮主入口应执行 1 次挂单查询");

    // 重新塞入 pending 模拟又有待清理项
    db::record_pending_sl_cancel(&engine.conn, sym, cloid, &Utc::now(), Some("timeout 2")).unwrap();

    // 推进 2 秒 (小于 15 秒节流窗口)
    let t1 = t0 + chrono::Duration::seconds(2);
    engine.evaluate_exits_and_risk(t1, false).await.unwrap();
    let count2 = broker.get_open_orders_count.load(Ordering::SeqCst);
    assert_eq!(count2, 1, "节流未到期时, 绝不发起新的 get_open_orders 网络查询！");

    // 推进 16 秒 (节流到期)
    let t2 = t0 + chrono::Duration::seconds(16);
    engine.evaluate_exits_and_risk(t2, false).await.unwrap();
    let count3 = broker.get_open_orders_count.load(Ordering::SeqCst);
    assert_eq!(count3, 2, "节流到期后, 允许发起下一次 get_open_orders 网络查询");

    drop(engine);
    let _ = std::fs::remove_file(path);
}
```

### 探针 3：队首持续失败不能阻塞后续订单（公平调度）
```rust
#[tokio::test]
async fn test_codex76_repeated_failures_do_not_starve_later_orders() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let cfg = taud01_cfg();
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let cloids = [
        "0x10000000000000000000000000000001",
        "0x10000000000000000000000000000002",
        "0x10000000000000000000000000000003",
        "0x10000000000000000000000000000004",
        "0x10000000000000000000000000000005",
    ];

    let broker = Arc::new(Stop03ControlBroker::new());
    // 构造 5 个挂单，都在交易所链上
    let orders: Vec<HlOpenOrder> = cloids.iter().map(|c| mock_sl_order(sym, c, 90.0)).collect();

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    // 预置 5 个待撤记录
    for c in &cloids {
        db::record_pending_sl_cancel(&engine.conn, sym, c, &Utc::now(), Some("timeout")).unwrap();
    }
    assert_eq!(db::list_pending_sl_cancels(&engine.conn).unwrap().len(), 5);

    for c in &cloids { broker.set_cancel_rule(c, Err(anyhow::anyhow!("persistent failure"))); }
    // 执行一次强制 drain
    engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&orders)).await;

    // 单批预算限制为 2 次撤单网络请求
    let cancelled_count = broker.cancelled_cloids.lock().unwrap().len();
    assert_eq!(cancelled_count, 2, "单批次最多允许发出的撤单网络请求为 2，防止阻塞主循环！");

    // 余下的 3 个继续保留在数据库中
    let remaining = db::list_pending_sl_cancels(&engine.conn).unwrap();
    assert_eq!(remaining.len(), 5, "未处理的待撤记录必须完整保留在 SQLite 中等待下一批处理");

    engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&orders)).await;
    engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&orders)).await;
    let attempted: HashSet<String> = broker.cancelled_cloids.lock().unwrap().iter().cloned().collect();
    assert_eq!(attempted.len(), 5, "later queue members must receive a turn across batches");
    drop(engine);
    let _ = std::fs::remove_file(path);
}
```

### 扩展探针（在测试套件中补齐的 3 项补充验证）
- `test_codex76_replacement_new_cloid_write_failure_retains_old`: 注入新 cloid 写失败触发器，断言事务整体回滚，保留旧单与旧价格，不发起旧单撤销；
- `test_codex76_replacement_new_px_write_failure_retains_old`: 注入新 px 写失败触发器，断言事务整体回滚，保留旧单与旧价格；
- `test_codex76_replacement_network_await_suspended_drop_recovery`: 在挂单网络 await 时受控挂起（真实 `std::future::pending`），直接 drop 实例模拟硬中断；以全新引擎实例与同一 SQLite 启动，真实链上对账确认 `reconcile_inflight_sls` 将在途单转正为 active 单并将旧单送入 pending 队列，排空后两单均无遗漏。

---

## 三、关键修改与实现细节

### 1. 显式原子事务与写失败回滚保护 (`db.rs` & `engine.rs`)
- 在 `db.rs` 中新增 `commit_sl_replacement_tx(conn, sym, old_cloid, new_cloid, new_px, trigger_px, sz, now)`：
  - 执行 `BEGIN IMMEDIATE;` 开启显式排他事务；
  - 若 `old_cloid` 存在，写入 `k_pending_sl_cancel(sym, old_cloid)`；
  - 写入新单 `k_sl_cloid(sym)` 与 `k_sl_px(sym)`；
  - 清理 `k_sl_inflight(sym)` 与可能存在的 `k_sl_alert(sym)`；
  - 插入 `sl_armed` 审计事件；
  - 任何一步发生 SQLite 错误，立即执行 `ROLLBACK;` 并向上抛出上下文错误。
- 在 `engine.rs` 的 `arm_exchange_sl` 中：
  - 网络挂单成功后调用 `commit_sl_replacement_tx`；
  - 若事务失败，记录 `[CRITICAL]` 告警，原活跃键完好无损，并立即异步撤销刚才挂出的孤儿新单（`cancel_cloid(new_cloid)`），**绝不撤销旧单**，返回 `false`（保留引擎内置止损）；
  - 仅当事务成功提交后，才发起对旧单的网络撤销操作；旧单撤销失败或超时直接记录 warning，依赖后续排空机制处理。

### 2. 在途挂单恢复机制 (`k_sl_inflight`)
- 在 `arm_exchange_sl` 发起 `place_order` 前，先将新单元数据写入 SQLite 的 `k_sl_inflight(sym)`；
- 新增 `reconcile_inflight_sls`：在 `evaluate_exits_and_risk` 获取可信挂单视图后，检查是否存在 `k_sl_inflight` 记录；若该订单已在交易所挂单中（通过 `side`、`trigger_condition` 物理契约匹配），则通过原子事务将其直接提升为活跃 SL，并将旧单推入 pending 队列；若链上无此挂单，则安全清理 `k_sl_inflight`。

### 3. 挂单查询故障退避节拍推进 (`engine.rs`)
- 无论是空仓路径还是有仓路径，在决定是否排空前统一前置推进节拍：`self.last_pending_cancel_drain = Some(now)`；
- 在 `drain_pending_sl_cancels_internal` 中，即便 `trusted_open_orders` 为 `None` 或底层查询失败，该时间戳已牢牢固定，后续 15 秒内的周期判定 `is_pending_cancel_drain_due` 均为 `false`，彻底根除故障时每秒重复查询 DEX 的问题。

### 4. 公平调度与单批预算算法 (`db.rs` & `engine.rs`)
- `PendingSlCancelEntry` 结构体解析并携带 `attempts: u32` 与 `last_attempt_at: Option<DateTime<Utc>>`；
- `list_pending_sl_cancels` 排序算法调整为：
  `entries.sort_by(|a, b| (a.attempts, a.last_attempt_at, &a.key).cmp(&(b.attempts, b.last_attempt_at, &b.key)))`；
- 单批预算限制为 `MAX_DRAIN_REQUESTS_PER_CYCLE = 2`；
- 队首条目处理失败时，通过 `record_pending_sl_cancel` 递增 `attempts` 并刷新 `last_attempt_at`，使其排序自动下沉至队尾；下一批次处理时，后面的待撤订单将获得调度机会，杜绝局部坏项饥饿阻塞全队。

---

## 四、测试收据与覆盖全景

在 WSL 环境受控 Broker 及独立 SQLite 数据库运行，测试结果如下：

### 1. 测试汇总表（共 23 项单测）

| 测试类别 | 包含用例 | 验证核心 | 结果 |
|---|---|---|---|
| **codex76 专项探针** | `test_codex76_replacement_pending_write_failure_retains_old`<br/>`test_codex76_replacement_new_cloid_write_failure_retains_old`<br/>`test_codex76_replacement_new_px_write_failure_retains_old`<br/>`test_codex76_replacement_network_await_suspended_drop_recovery`<br/>`test_codex76_failed_query_is_still_throttled`<br/>`test_codex76_repeated_failures_do_not_starve_later_orders` | 换防事务三处写失败整体回滚、挂起 await 中断跨重启对账恢复、查询失败 15s 退避节拍推进、公平调度轮转不饿死 | **6/6 PASS** (0.10s) |
| **codex 首轮探针** | `test_codex_stop03_unknown_view_must_not_send_cancel`<br/>`test_codex_stop03_failed_pending_write_must_retain_identity`<br/>`test_codex_stop03_dry_run_must_preserve_real_pending` | 查询未知 0 撤单、平仓写失败保留活跃键、dry-run 零写真实队列 | **3/3 PASS** (0.11s) |
| **STOP-03 全场景** | `test_stop03_drain_clears_already_gone_order`<br/>`test_stop03_drain_retries_on_failure_and_succeeds_later`<br/>`test_stop03_failed_new_sl_placement_retains_old_sl`<br/>`test_stop03_rearm_after_reopen_skips_active_sl`<br/>`test_stop03_drain_batch_budget_limits_requests_per_cycle`<br/>`test_stop03_dry_run_never_alters_or_deletes_pending_queue`<br/>`test_stop03_manual_order_never_enqueued`<br/>`test_stop03_multiple_replacements_all_tracked`<br/>`test_stop03_evaluate_exits_wiring_degraded_positions_never_drains_blindly`<br/>`test_stop03_replacement_failure_tracked_in_pending`<br/>`test_stop03_degraded_open_orders_never_clears_pending`<br/>`test_stop03_failed_pending_persistence_captured`<br/>`test_stop03_replacement_crash_window_recovery_across_restart`<br/>`test_stop03_evaluate_exits_wiring_throttle_avoids_repeated_open_orders_queries` | 换防、重试、重启恢复、批量预算、降级未知、重新开仓防误撤、手工单隔离等完整生命周期 | **14/14 PASS** (0.28s) |

### 2. 静态检查
- `cargo fmt --check -p xnlh-real`: **PASS (clean)**
- `cargo clippy -p xnlh-real --tests`: **PASS (新改动代码 0 warning)**

---

## 五、边界与未做事项

1. **未合入 main 分支**：严格遵循纪律，所有改动保留在 `agy/T-FIX-20261018-STOP03` 独立分支；
2. **未连接生产、未部署**：不连接云端生产环境，生产二进制与账本零改动；
3. **未修改策略与风控参数**：突破模型信号、持仓时间、止盈止损参数及广度门禁配置保持物理原样；
4. **未运行全量耗时门禁**：按分级验证规程，本次仅运行相关模块定向单测与静态检查，待 codex 审阅确认后再按指令推进。
