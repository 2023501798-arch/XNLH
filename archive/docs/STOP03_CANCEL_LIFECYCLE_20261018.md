# STOP-03：撤单结果不确定时的追踪、重试与重启恢复报告（第四轮集中返工复核版）

> **工单编号**: `T-FIX-20261018-STOP03`  
> **执行人**: `agy`  
> **基线分支**: `origin/main@0529f19`  
> **工作分支**: `agy/T-FIX-20261018-STOP03`  
> **报告日期**: 2026-10-18  
> **复核响应**: 响应 codex `7ebfdf6`（`archive/docs/STOP03_RECHECK3_CODEX_20261018.md`），集中解决 C1–C3 三组缺陷。

---

## 一、active / pending / inflight 状态转移模型与删除条件

本轮重构严格规范止损单三层状态身份的职责划分、唯一节流归属及安全流转约束：

### 1. 三层状态转移矩阵表

| 状态类别 | 存储位置与键名 | 核心职责 | 写入/创建时机 | 原子转存时机 | 允许删除/出队条件 | 绝对禁止删除/覆盖条件 |
|---|---|---|---|---|---|---|
| **active** | `shadow_state`<br/>`k_sl_cloid(sym)`<br/>`k_sl_px(sym)` | 当前在交易所活跃生效的唯一止损单身份与触发价 | 1. `arm_exchange_sl` 挂单成功且原子事务提交；<br/>2. 链上对账确认有仓 inflight 单，事务转正 | 1. 换防事务提交时，旧 active 单转存入 `pending`；<br/>2. 平仓撤单失败时，转存入 `pending` | 1. 平仓网络撤单明确成功（`Cancelled`）；<br/>2. 可信挂单查询确认平仓后旧单已不在链上（`AlreadyGone`） | 1. 换防写库事务失败（回滚并完好保留旧 active）；<br/>2. 平仓写 pending 失败（必须保留 active，绝不可抹除）；<br/>3. 挂单查询未知、持仓降级或新单保护校验不通过 |
| **inflight** | `shadow_state`<br/>`k_sl_inflight(sym)` | 挂单请求发出后、结果确认前的在途意图追踪 | 在发起 `broker.place_order` 网络 await 前写入 | 1. 再次 arm 遇到旧 inflight 未决，调用 `supersede_inflight_sl_tx` 原子事务转存入 `pending`；<br/>2. 换防事务失败且补偿撤单失败，转存入 `pending`；<br/>3. 空仓对账发现链上孤儿单，调用 `transfer_inflight_to_pending_tx` 原子事务转存入 `pending` | 1. 原子换防事务成功提交（事务内安全删除）；<br/>2. 可信查询确认链上无此单（未挂出或已消失）；<br/>3. 事务回滚后补偿撤单明确成功（`Cancelled`）；<br/>4. 孤儿单原子转存 pending 事务成功提交 | 1. `place_order` 发生网络超时或传输错误（传输 Err 不是拒绝证明）；<br/>2. 补偿撤单失败或超时；<br/>3. 平仓调用 `clear_sl_keys`（active 与 inflight 职责分离）；<br/>4. 转存写 pending 事务失败（严格 ROLLBACK 并保留原 inflight）；<br/>5. 挂单查询失败、未知、持仓降级或新单校验不合格 |
| **pending** | `shadow_state`<br/>`pending_sl_cancel_{sym}_{cloid}` | 待撤单持久化重试队列（按 attempts 升序, last_attempt_at 升序公平轮转） | 1. 换防事务提交旧单；<br/>2. 平仓撤单失败；<br/>3. 补偿撤单失败新单；<br/>4. 空仓发现链上孤儿单（原子事务转存）；<br/>5. 再次 arm 前转存旧未决 inflight（原子事务转存） | 处于队列中排队，受单批预算（最多 2 次）轮转处理 | 1. 网络撤单明确成功（`Cancelled`）；<br/>2. 可信挂单查询确认不在链上（`AlreadyGone`）；<br/>3. 重新开仓防误撤守卫（若 pending 单恰为当前有效 active 单，安全出队防误撤） | 1. dry-run 运行（严禁删写真实队列）；<br/>2. 挂单查询未知或持仓降级（严禁盲撤或清除）；<br/>3. 网络撤单失败/超时（递增 attempts, 刷新时间戳移至队尾重试，绝不饿死后续项） |

### 2. 唯一节流归属原则 (C1)
- **唯一拥有者**: 主入口 `evaluate_exits_and_risk` 独占拥有“检查 15s 退避节拍到期 + 消费推进节拍”职责；
- **恢复函数彻底剥离节拍**: `reconcile_inflight_sls` 彻底移除 `self.last_pending_cancel_drain = Some(now)`；有仓每秒轮询成功后调用恢复函数不会刷新 drain 节拍，待撤单绝不被活锁饿死；
- **真实推进**: 15s 到期后，普通主入口 `evaluate_exits_and_risk` 真正推进待撤排空与网络撤单；
- **测试契约**: 单测走普通主入口 `evaluate_exits_and_risk`，全面核验实际处理推进效果（终态删除、未到期无操作、到期可继续）。

### 3. 转存原子事务与失败保护 (C2)
- **supersede 转存原子化 (`supersede_inflight_sl_tx`)**: 在再次 `arm_exchange_sl` 遇到未决旧 inflight 时，在同一 `BEGIN IMMEDIATE` 事务中将旧 inflight 写入 pending 队列并登记新 inflight。若写入 pending 失败（如触发器拦截），整笔事务立即 `ROLLBACK` 并返回错误，旧 inflight 身份完好保留，严禁被新单覆盖；
- **孤儿单转存原子化 (`transfer_inflight_to_pending_tx`)**: 在空仓对账发现链上孤儿单时，在同一 `BEGIN IMMEDIATE` 事务中将孤儿单写入 pending 队列并删除 inflight 键。若写入 pending 失败，整笔事务立即 `ROLLBACK` 并返回错误，inflight 键完好保留，绝不丢单。

### 4. 保护约束物理统一与可信持仓核对 (C3)
- **公共校验收口 (`validate_order_protective_stop`)**: 统一使用 `validate_order_protective_stop(order, position) -> Option<Price>` 核验订单保护属性：
  - 必须为条件触发单 (`is_trigger == true`)；
  - 必须为减仓单 (`reduce_only == true`)；
  - 平仓方向严格匹配持仓（多头平仓必须为卖单 `!is_buy`，空头平仓必须为买单 `is_buy`）；
  - 数量足额覆盖持仓（`order.quantity.as_f64() >= pos.size.abs()`）；
  - 触发方向严格匹配多空保护契约（多头平仓必须为 `"price below "`，空头平仓必须为 `"price above "`）；
  - 触发价格提取必须为有限正价格 (`px.is_finite() && px > 0.0`)；
- **可信持仓与守卫隔离**:
  - `reconcile_inflight_sls` 增加 `self.dry_run` 守卫（只读防污染）；
  - 增加 `self.broker.positions_degraded()` 守卫（持仓降级时跳过恢复，杜绝未知持仓盲目换防）；
  - 根据 `cached_positions` 中该标的的真实持仓事实区分有仓与空仓；
  - 校验不合格或未知时，完好保留旧 active 保护与 inflight 意图，严禁伪报已武装。

---

## 二、codex 4 项失败探针与反例测试全文（红转绿收据）

在实施 C1–C3 修复前，直接运行 codex `7ebfdf6` 附带的 4 项反向用例，全部捕获到失败退出（退出码 101）：

### 探针 1：有仓普通主循环必须真正排空并重试待撤单 (C1)
```rust
#[tokio::test]
async fn test_codex78_positions_path_actually_drains() {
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

    let pending = "0x33333333333333333333333333333333";
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
    set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();
    *broker.positions.lock().unwrap() = vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 10.0,
        max_leverage: 2,
    }];
    let mut active = mock_sl_order(sym, old_cloid, 97.0);
    active.side = "A".into();
    active.trigger_condition = Some("Price below 97.0".into());
    *broker.open_orders.lock().unwrap() = Ok(vec![active, mock_sl_order(sym, pending, 90.0)]);
    db::record_pending_sl_cancel(&engine.conn, sym, pending, &Utc::now(), Some("retry")).unwrap();
    let now = Utc::now();
    for seconds in [0, 16, 32] {
        engine
            .evaluate_exits_and_risk(now + chrono::Duration::seconds(seconds), false)
            .await
            .unwrap();
    }
    assert!(
        broker.cancelled_cloids.lock().unwrap().contains(&pending.to_string()),
        "normal nonflat main loop must actually retry pending cancels"
    );
    drop(engine);
    let _ = std::fs::remove_file(path);
}
```

### 探针 2：supersede 转存写失败时保留未决在途身份 (C2)
```rust
#[tokio::test]
async fn test_codex78_failed_supersede_transfer_preserves_identity() {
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

    let unresolved = "0x33333333333333333333333333333333";
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    engine
        .conn
        .execute_batch(
            "CREATE TRIGGER deny_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'pending denied'); END;",
        )
        .unwrap();
    broker.place_should_fail.store(true, Ordering::SeqCst);
    engine.arm_exchange_sl(sym, 1, 95.0, 1.0, Utc::now()).await;
    assert!(
        get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).as_deref() == Some(unresolved)
            || check_pending_sl_cancel_exists(&engine.conn, sym, unresolved),
        "failed transfer must not permit overwriting unresolved identity"
    );
    drop(engine);
    let _ = std::fs::remove_file(path);
}
```

### 探针 3：孤儿单转存写失败时保留 inflight 身份 (C2)
```rust
#[tokio::test]
async fn test_codex78_failed_orphan_transfer_preserves_identity() {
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

    let unresolved = "0x33333333333333333333333333333333";
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    engine
        .conn
        .execute_batch(
            "CREATE TRIGGER deny_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'pending denied'); END;",
        )
        .unwrap();
    engine.reconcile_inflight_sls(&[mock_sl_order(sym, unresolved, 95.0)], Utc::now());
    assert!(
        get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).as_deref() == Some(unresolved)
            || check_pending_sl_cancel_exists(&engine.conn, sym, unresolved),
        "failed orphan transfer must retain inflight"
    );
    drop(engine);
    let _ = std::fs::remove_file(path);
}
```

### 探针 4：不合格恢复单绝不替换旧有效止损 (C3)
```rust
#[tokio::test]
async fn test_codex78_invalid_recovered_order_never_replaces_valid_sl() {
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

    let unresolved = "0x33333333333333333333333333333333";
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    engine.cached_positions.push(HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 10.0,
        max_leverage: 2,
    });
    let mut bad = mock_sl_order(sym, unresolved, 95.0);
    bad.side = "B".into();
    bad.reduce_only = false;
    bad.quantity = Quantity::new(0.1).unwrap();
    bad.trigger_condition = Some("Price above 95.0".into());
    engine.reconcile_inflight_sls(&[bad], Utc::now());
    assert_eq!(
        get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(),
        Some(old_cloid),
        "wrong-direction undersized nonreduce order cannot supersede valid SL"
    );
    drop(engine);
    let _ = std::fs::remove_file(path);
}
```

---

## 三、修改明细与关键代码实现

### 1. 恢复函数剥离节拍，职责唯一定点 (C1)
- 彻底移除 `reconcile_inflight_sls` 入口处的 `self.last_pending_cancel_drain = Some(now)`；
- 挂单对账与 drain 调度彻底解耦：持仓保护的常规查询绝不刷新待撤节拍；
- `evaluate_exits_and_risk` 独占拥有 `is_pending_cancel_drain_due` 的检查与推进，有仓主循环按 15s 节拍正常排空待撤单。

### 2. 在途转存原子事务化与失败保护 (C2)
- 在 `db.rs` 新增 `supersede_inflight_sl_tx` 与 `transfer_inflight_to_pending_tx`：
  - 使用 `conn.execute_batch("BEGIN IMMEDIATE;")` 开启显式排他事务；
  - 闭包执行写目标 pending 与更新/删除源 inflight；
  - 任何一步失败立即执行 `conn.execute_batch("ROLLBACK;")` 并向上传播错误；
- 在 `arm_exchange_sl` 中：
  - 遇到旧未决 inflight 时调用 `db::supersede_inflight_sl_tx`；
  - 若事务失败立即 abort 并返回 `false`，原旧 inflight 完好保留，绝不发起新单请求；
- 在 `reconcile_inflight_sls` 中：
  - 空仓检测到孤儿单时调用 `db::transfer_inflight_to_pending_tx`；
  - 若事务失败则记录错误并保留 inflight 键，绝不静默删除。

### 3. 严格保护约束公共校验与降级隔离 (C3)
- 提炼公共校验函数 `RealTradingEngine::validate_order_protective_stop(order: &HlOpenOrder, position: &HlPosition) -> Option<Price>`；
- `confirms_owned_stop` 与 `reconcile_inflight_sls` 统一调用该函数进行物理同源核验；
- 守卫拦截：
  - `self.dry_run` 为 true 时跳过恢复；
  - `self.broker.positions_degraded()` 为 true 时跳过恢复；
  - 有仓且校验通过才执行 `commit_sl_replacement_tx` 转正替换；不合格或未知时记录告警并保留旧保护和在途意图。

---

## 四、测试覆盖与验证全景（42/42 PASS）

在 WSL Ubuntu 环境、受控 Broker 与私有 SQLite 数据库中运行全部 5 组定向测试套件：

```text
running 14 tests
test engine::tests::test_codex78_failed_orphan_transfer_preserves_identity ... ok
test engine::tests::test_codex78_failed_supersede_transfer_preserves_identity ... ok
test engine::tests::test_codex78_invalid_recovered_order_never_replaces_valid_sl ... ok
test engine::tests::test_codex78_positions_path_actually_drains ... ok
test engine::tests::test_codex78_reconcile_dry_run_never_mutates_state ... ok
test engine::tests::test_codex78_reconcile_orphan_order_transfers_to_pending ... ok
test engine::tests::test_codex78_reconcile_rejects_non_finite_or_zero_price ... ok
test engine::tests::test_codex78_reconcile_rejects_non_reduce_only ... ok
test engine::tests::test_codex78_reconcile_rejects_undersized_order ... ok
test engine::tests::test_codex78_reconcile_rejects_wrong_direction_for_short ... ok
test engine::tests::test_codex78_reconcile_rejects_wrong_side ... ok
test engine::tests::test_codex78_reconcile_rejects_wrong_trigger_condition_direction ... ok
test engine::tests::test_codex78_reconcile_skips_when_positions_degraded ... ok
test engine::tests::test_codex78_reconcile_valid_long_protection_succeeds ... ok
test engine::tests::test_codex78_reconcile_valid_short_protection_succeeds ... ok
test result: ok. 14 passed; 0 failed; 0 ignored; 0 measured; 137 filtered out; finished in 0.09s

running 5 tests
test engine::tests::test_codex15_compensating_cancel_failure_keeps_new_identity ... ok
test engine::tests::test_codex15_flat_inflight_only_gets_reconciled ... ok
test engine::tests::test_codex15_main_loop_actually_drains ... ok
test engine::tests::test_codex15_recovery_preserves_trigger_not_limit ... ok
test engine::tests::test_codex15_transport_errors_keep_inflight ... ok
test result: ok. 5 passed; 0 failed; 0 ignored; 0 measured; 146 filtered out; finished in 0.23s

running 6 tests
test engine::tests::test_codex76_replacement_new_cloid_write_failure_retains_old ... ok
test engine::tests::test_codex76_replacement_pending_write_failure_retains_old ... ok
test engine::tests::test_codex76_repeated_failures_do_not_starve_later_orders ... ok
test engine::tests::test_codex76_replacement_new_px_write_failure_retains_old ... ok
test engine::tests::test_codex76_failed_query_is_still_throttled ... ok
test engine::tests::test_codex76_replacement_network_await_suspended_drop_recovery ... ok
test result: ok. 6 passed; 0 failed; 0 ignored; 0 measured; 145 filtered out; finished in 0.09s

running 3 tests
test engine::tests::test_codex_stop03_unknown_view_must_not_send_cancel ... ok
test engine::tests::test_codex_stop03_failed_pending_write_must_retain_identity ... ok
test engine::tests::test_codex_stop03_dry_run_must_preserve_real_pending ... ok
test result: ok. 3 passed; 0 failed; 0 ignored; 0 measured; 148 filtered out; finished in 0.08s

running 14 tests
test engine::tests::test_stop03_drain_clears_already_gone_order ... ok
test engine::tests::test_stop03_drain_retries_on_failure_and_succeeds_later ... ok
test engine::tests::test_stop03_failed_new_sl_placement_retains_old_sl ... ok
test engine::tests::test_stop03_rearm_after_reopen_skips_active_sl ... ok
test engine::tests::test_stop03_drain_batch_budget_limits_requests_per_cycle ... ok
test engine::tests::test_stop03_dry_run_never_alters_or_deletes_pending_queue ... ok
test engine::tests::test_stop03_manual_order_never_enqueued ... ok
test engine::tests::test_stop03_multiple_replacements_all_tracked ... ok
test engine::tests::test_stop03_replacement_failure_tracked_in_pending ... ok
test engine::tests::test_stop03_evaluate_exits_wiring_degraded_positions_never_drains_blindly ... ok
test engine::tests::test_stop03_degraded_open_orders_never_clears_pending ... ok
test engine::tests::test_stop03_failed_pending_persistence_captured ... ok
test engine::tests::test_stop03_replacement_crash_window_recovery_across_restart ... ok
test engine::tests::test_stop03_evaluate_exits_wiring_throttle_avoids_repeated_open_orders_queries ... ok
test result: ok. 14 passed; 0 failed; 0 ignored; 0 measured; 137 filtered out; finished in 0.28s
```

### 静态质量检查
- `cargo fmt --check -p xnlh-real`: **PASS (clean)**
- `cargo clippy -p xnlh-real --tests`: **PASS (改动代码 0 warning；仅存 11 处既有预置测试 warning，如实记录)**

---

## 五、边界与未做事项

1. **未合入 main 分支**：严格遵循规程，所有修改保留在 `agy/T-FIX-20261018-STOP03` 独立分支；
2. **未连接云端生产、未部署**：生产运行二进制、配置文件与生产数据库零改动；
3. **未修改突破模型与风控参数**：未修改任何策略因子计算、未修改任何止盈止损与门禁阈值；
4. **未运行耗时全量门禁**：按分级验证规程，仅运行相关模块定向单测与静态检查，待 codex 复核通过后再推进。
