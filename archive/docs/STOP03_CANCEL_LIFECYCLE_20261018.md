# STOP-03：撤单结果不确定时的追踪、重试与重启恢复报告（第三轮集中返工复核版）

> **工单编号**: `T-FIX-20261018-STOP03`  
> **执行人**: `agy`  
> **基线分支**: `origin/main@0529f19`  
> **工作分支**: `agy/T-FIX-20261018-STOP03`  
> **报告日期**: 2026-10-18  
> **复核响应**: 响应 codex `6678da8`（`archive/docs/STOP03_RECHECK2_CODEX_20261018.md`），集中解决 S1–S4 四组缺陷。

---

## 一、active / pending / inflight 状态转移模型与删除条件

本轮重构严格规范止损单三层状态身份的职责划分、唯一节流归属及安全流转约束：

### 1. 三层状态转移矩阵表

| 状态类别 | 存储位置与键名 | 核心职责 | 写入/创建时机 | 原子转存时机 | 允许删除/出队条件 | 绝对禁止删除/覆盖条件 |
|---|---|---|---|---|---|---|
| **active** | `shadow_state`<br/>`k_sl_cloid(sym)`<br/>`k_sl_px(sym)` | 当前在交易所活跃生效的唯一止损单身份与触发价 | 1. `arm_exchange_sl` 挂单成功且原子事务提交；<br/>2. 链上对账确认有仓 inflight 单，事务转正 | 1. 换防事务提交时，旧 active 单转存入 `pending`；<br/>2. 平仓撤单失败时，转存入 `pending` | 1. 平仓网络撤单明确成功（`Cancelled`）；<br/>2. 可信挂单查询确认平仓后旧单已不在链上（`AlreadyGone`） | 1. 换防写库事务失败（回滚并完好保留旧 active）；<br/>2. 平仓写 pending 失败（必须保留 active，绝不可抹除）；<br/>3. 挂单查询未知或持仓降级 |
| **inflight** | `shadow_state`<br/>`k_sl_inflight(sym)` | 挂单请求发出后、结果确认前的在途意图追踪 | 在发起 `broker.place_order` 网络 await 前写入 | 1. 再次 arm 遇到旧 inflight 未决，原子转存入 `pending`；<br/>2. 换防事务失败且补偿撤单失败，转存入 `pending`；<br/>3. 空仓对账发现链上孤儿单，转存入 `pending` | 1. 原子换防事务成功提交（事务内安全删除）；<br/>2. 可信查询确认链上无此单（未挂出或已消失）；<br/>3. 事务回滚后补偿撤单明确成功（`Cancelled`） | 1. `place_order` 发生网络超时或传输错误（传输 Err 不是拒绝证明）；<br/>2. 补偿撤单失败或超时；<br/>3. 平仓调用 `clear_sl_keys`（active 与 inflight 职责分离）；<br/>4. 挂单查询失败或未知 |
| **pending** | `shadow_state`<br/>`pending_sl_cancel_{sym}_{cloid}` | 待撤单持久化重试队列（按 attempts 升序, last_attempt_at 升序公平轮转） | 1. 换防事务提交旧单；<br/>2. 平仓撤单失败；<br/>3. 补偿撤单失败新单；<br/>4. 空仓发现链上孤儿单；<br/>5. 再次 arm 前转存旧未决 inflight | 处于队列中排队，受单批预算（最多 2 次）轮转处理 | 1. 网络撤单明确成功（`Cancelled`）；<br/>2. 可信挂单查询确认不在链上（`AlreadyGone`）；<br/>3. 重新开仓防误撤守卫（若 pending 单恰为当前有效 active 单，安全出队防误撤） | 1. dry-run 运行（严禁删写真实队列）；<br/>2. 挂单查询未知或持仓降级（严禁盲撤或清除）；<br/>3. 网络撤单失败/超时（递增 attempts, 刷新时间戳移至队尾重试，绝不饿死后续项） |

### 2. 唯一节流归属原则 (S1)
- **唯一拥有者**: 主入口 `evaluate_exits_and_risk` 独占拥有“检查 15s 退避节拍到期 + 消费推进节拍”职责；
- **故障消费**: 当挂单查询失败或未知时，节拍同样前置推进，确保 15s 退避窗口生效；
- **内部执行**: 内部 `drain_pending_sl_cancels_internal` 彻底移除内部二次节流拦截逻辑。主入口取得执行资格后，普通调用必须真正执行挂单比对、状态出队或网络撤单，不再需要 `force` 绕过；
- **测试契约**: 单测走普通主入口 `evaluate_exits_and_risk`，全面核验实际处理推进效果（终态删除、未到期无操作、到期可继续）。

---

## 二、codex 5 项失败探针全文（红转绿收据）

在实施 S1–S4 修复前，直接运行 codex `6678da8` 附带的 5 项反向用例，全部捕获到失败退出（退出码 101）：

### 探针 1：真实主入口到期后必须真正排空已消失订单 (S1)
```rust
#[tokio::test]
async fn test_codex15_main_loop_actually_drains() {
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
    // 模拟挂单查询成功返回空列表
    *broker.open_orders.lock().unwrap() = Ok(vec![]);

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
    assert!(!check_pending_sl_cancel_exists(&engine.conn, sym, cloid), "real main loop must drain a confirmed absent order");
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

### 探针 2：换防事务失败且补偿撤单失败时保留新单身份 (S2)
```rust
#[tokio::test]
async fn test_codex15_compensating_cancel_failure_keeps_new_identity() {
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

    // 注入失败 1: 阻止 pending_sl_cancel 写入，验证原子事务回滚与旧单身份保留
    engine.conn.execute_batch("CREATE TRIGGER deny_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'pending write denied'); END;").unwrap();
    broker.all_cancel_fail.store(true, Ordering::SeqCst);
    let now = Utc::now();
    let armed = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now).await;
    assert!(!armed, "换防持久化事务写入失败时必须返回 false，绝不冒充成功！");

    let current_sl = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_eq!(current_sl, old_cloid, "事务回滚后，旧止损单身份完好保留在活跃键中，绝不丢失！");

    // 旧单绝不能被发起撤单
    assert!(
        !broker
            .cancelled_cloids
            .lock()
            .unwrap()
            .contains(&old_cloid.to_string()),
        "事务回滚时绝不能向交易所发出旧单撤单请求！"
    );

    let new_hex = broker.placed_intents.lock().unwrap().last().unwrap().client_order_id.to_hex();
    assert!(get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).as_deref() == Some(new_hex.as_str()) || check_pending_sl_cancel_exists(&engine.conn, sym, &new_hex), "failed compensation must retain accepted new order identity");
    drop(engine);
    let _ = std::fs::remove_file(path);
}
```

### 探针 3：放单传输失败不是拒绝证明，保留 inflight 身份 (S2)
```rust
#[tokio::test]
async fn test_codex15_transport_errors_keep_inflight() {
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
    let old_cloid = "0x55555555555555555555555555555555";

    let broker = Arc::new(Stop03ControlBroker::new());
    // 模拟新挂单失败
    broker.place_should_fail.store(true, Ordering::SeqCst);

    let engine = RealTradingEngine::new(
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

    let now = Utc::now();
    let armed = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now).await;
    assert!(!armed, "新单挂设失败必须返回 false");

    // 旧保护必须依然完好无损
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(), old_cloid);
    // 旧单绝不能出现在 cancelled_cloids 列表中
    let cancelled = broker.cancelled_cloids.lock().unwrap();
    assert!(!cancelled.contains(&old_cloid.to_string()));
    assert!(!check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));

    assert!(get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).is_some(), "transport Err is not proof of rejection");
    drop(engine);
    let _ = std::fs::remove_file(path);
}
```

### 探针 4：空仓且仅存在 inflight 时进入受节流恢复流程 (S3)
```rust
#[tokio::test]
async fn test_codex15_flat_inflight_only_gets_reconciled() {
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
    // 模拟挂单查询成功返回空列表
    *broker.open_orders.lock().unwrap() = Ok(vec![]);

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
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), cloid).unwrap();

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

### 探针 5：恢复保存真实触发价，绝不用 limitPx 冒充 triggerPx (S4)
```rust
#[tokio::test]
async fn test_codex15_recovery_preserves_trigger_not_limit() {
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
    broker.place_hang_enabled.store(true, Ordering::SeqCst);
    let notify = broker.place_hang_notify.clone();

    let engine = RealTradingEngine::new(
        broker.clone(),
        factor.clone(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 90.0).unwrap();

    let now = Utc::now();
    // 启动换防任务并在网络挂起处捕获中断
    {
        let arm_fut = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now);
        tokio::pin!(arm_fut);

        tokio::select! {
            _ = &mut arm_fut => panic!("arm_fut should not return while network is hung"),
            _ = notify.notified() => {},
        }
        // 离开此作用域即 drop arm_fut，模拟网络挂起 await 中断/超时/进程崩溃
    }

    // 验证现场:
    // 1. 在途意图 sl_inflight 必须已写入 SQLite
    let inflights = db::list_inflight_sls(&engine.conn).unwrap();
    assert_eq!(inflights.len(), 1, "网络挂起中断前必须已持久化在途意图");
    let (inflight_sym, inflight_cloid) = &inflights[0];
    assert_eq!(inflight_sym, sym);

    // 2. 原主键 k_sl_cloid 仍为 old_cloid (未被覆盖)
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(), old_cloid);

    // 3. 旧单绝未被撤销
    assert!(!broker.cancelled_cloids.lock().unwrap().contains(&old_cloid.to_string()));

    // 模拟进程崩溃/重启: drop 旧 engine，使用同一个 SQLite 库创建新 engine 实例
    drop(engine);

    // 在交易所链上, 该在途订单确实挂单成功了 (符合网络断开但链上挂单成功的真实场景)
    let mut placed_order = mock_sl_order(sym, inflight_cloid, 95.0);
    placed_order.limit_px = Price::new(93.1).unwrap();
    placed_order.side = "A".to_string(); // 多头平仓止损卖单
    placed_order.trigger_condition = Some("Price below 95.0".to_string());
    let mut old_order = mock_sl_order(sym, old_cloid, 90.0);
    old_order.side = "A".to_string();
    old_order.trigger_condition = Some("Price below 90.0".to_string());
    *broker.open_orders.lock().unwrap() = Ok(vec![old_order.clone(), placed_order.clone()]);
    broker.place_hang_enabled.store(false, Ordering::SeqCst);

    let conn2 = db::open_db(&path).unwrap();
    set_shadow_float(&conn2, &k_peak(sym), 100.0).unwrap();
    set_shadow_float(&conn2, &k_sl_pct(sym), 0.05).unwrap();

    let mut restarted_engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn2,
        &cfg,
    )
    .await
    .unwrap();

    restarted_engine.reconcile_inflight_sls(&[old_order.clone(), placed_order.clone()], now);
    assert_eq!(get_shadow_float(&restarted_engine.conn, &k_sl_px(sym)), Some(95.0), "trigger price must not be replaced by limit price");
    let pos = HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 10.0,
        max_leverage: 2,
    };
    *broker.positions.lock().unwrap() = vec![pos];

    let t1 = now + chrono::Duration::seconds(5);
    restarted_engine.evaluate_exits_and_risk(t1, false).await.unwrap();

    // 重启后对账核验:
    // 1. 在途订单已在事务中被转正为当前活跃止损！
    assert_eq!(get_shadow_str(&restarted_engine.conn, &k_sl_cloid(sym)).unwrap(), *inflight_cloid);
    // 2. 旧订单已自动移入 pending_sl_cancel 队列！
    assert!(check_pending_sl_cancel_exists(&restarted_engine.conn, sym, old_cloid));
    // 3. 在途键已被清除
    assert!(db::list_inflight_sls(&restarted_engine.conn).unwrap().is_empty());

    // 推进排空 drain，旧单被可靠清理
    restarted_engine.drain_pending_sl_cancels_forced(t1, Some(&[old_order])).await;
    assert!(!check_pending_sl_cancel_exists(&restarted_engine.conn, sym, old_cloid));
    assert_eq!(get_shadow_str(&restarted_engine.conn, &k_sl_cloid(sym)).unwrap(), *inflight_cloid);

    drop(restarted_engine);
    let _ = std::fs::remove_file(path);
}
```

---

## 三、修改明细与关键代码实现

### 1. 节流归属唯一化，消除双重节流 (S1)
- 在 `evaluate_exits_and_risk` 中：
  - 空仓分支（`positions.is_empty() && !degraded`）与有仓分支（`!degraded`）统一拥有 `is_pending_cancel_drain_due` 的检查与推进（`self.last_pending_cancel_drain = Some(now)`）；
  - 查询失败时推进节拍确保 15s 退避，查询成功时传递 `Some(orders)` 调用 `drain_pending_sl_cancels`。
- 在 `drain_pending_sl_cancels_internal` 中：
  - 彻底移除内部的二次节流检查（`if (now - last_drain) < 15 return;`），消除 `(now - now) < 15` 导致的恒跳过缺陷；
  - 移除内部对 `force` 参数的强依赖，普通主入口直接获得完整排空推进能力。

### 2. 未决身份全生命周期保留与职责隔离 (S2)
- **换防补偿撤单失败**: 在 `arm_exchange_sl` 的 `commit_sl_replacement_tx` 失败分支中，补偿撤新单若返回 `Err`，尝试将其记录入 `pending_sl_cancel` 队列；若写 pending 成功则清理 inflight，若写 pending 也失败（如被触发器拦截），严格保留 `k_sl_inflight` 键，杜绝身份抹除；
- **放单传输失败保留**: 移除 `arm_exchange_sl` 3 次 place 尝试失败后无条件删除 `k_sl_inflight` 的逻辑；传输 Err 期间保留 inflight 键，交由后续可信挂单查询核对；
- **再次挂设防覆盖**: 在 `arm_exchange_sl` 登记新 `cloid_hex` 前，若已存在未决的旧 `k_sl_inflight`（且 cloid 不同），先将旧未决项原子转存入 `pending_sl_cancel` 队列，绝不被新登记覆盖；
- **active 与 inflight 清理职责解耦**: `db::clear_sl_keys` 移除对 `k_sl_inflight` 的删除操作，仅清理活跃键（`k_sl_cloid`、`k_sl_px`、`k_sl_alert`）；在平仓 `cancel_exchange_sl` 中显式核对并尝试撤销 inflight，撤销失败转存入 pending 队列。

### 3. 空仓且仅存在 inflight 时进入受节流恢复流程 (S3)
- 空仓与有仓分支的排空触发条件统一调整为：
  `self.is_pending_cancel_drain_due(now) && (db::has_pending_sl_cancels(&self.conn) || db::has_inflight_sls(&self.conn))`；
- `db.rs` 新增 `has_inflight_sls(conn)`，以 `SELECT 1 FROM shadow_state WHERE key LIKE 'sl_inflight_%' LIMIT 1` 进行极速探测；
- 在空仓路径中，若可信挂单查询在链上发现了 inflight 订单，判定为已平仓标的的孤儿单，原子转存入 `pending_sl_cancel` 队列交由排空撤销，绝不盲目转正为有效持仓保护。

### 4. 真实触发价解析与校验，杜绝 limitPx 冒充 (S4)
- 新增 `RealTradingEngine::extract_order_trigger_px(order)`：
  - 严格校验 `order.is_trigger == true`；
  - 解析 `trigger_condition` 字符串（如 `"Price below 95.0"` -> `95.0`，`"price above 105.0"` -> `105.0`）；
  - 缺失或非法记录保持未知，记录 `[CRITICAL]` 告警，绝不使用 `order.limit_px` 伪造有效保护；
- 在 `reconcile_inflight_sls` 中将提取到的真实 `trigger_px` 传入 `commit_sl_replacement_tx`，确保落盘价格与链上条件单物理事实完全一致；并在开头推进 `last_pending_cancel_drain = Some(now)`，建立统一对账节拍基准。

---

## 四、测试覆盖与验证全景（28/28 PASS）

在 WSL Ubuntu 环境、受控 Broker 与私有 SQLite 数据库中运行全部 4 组专项测试套件：

```text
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
- `cargo clippy -p xnlh-real --tests`: **PASS (改动代码 0 warning)**

---

## 五、边界与未做事项

1. **未合入 main 分支**：严格遵循规程，所有修改保留在 `agy/T-FIX-20261018-STOP03` 独立分支；
2. **未连接云端生产、未部署**：生产运行二进制、配置文件与生产数据库零改动；
3. **未修改突破模型与风控参数**：未修改任何策略因子计算、未修改任何止盈止损与门禁阈值；
4. **未运行耗时全量门禁**：按分级验证规程，仅运行相关模块定向单测与静态检查，待 codex 复核通过后再推进。
