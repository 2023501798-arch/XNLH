// STOP-03: 撤单结果不确定时的追踪、重试与重启恢复专项测试
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};

#[derive(Clone)]
struct Stop03ControlBroker {
    positions: Arc<std::sync::Mutex<Vec<HlPosition>>>,
    open_orders: Arc<std::sync::Mutex<Result<Vec<HlOpenOrder>>>>,
    placed_intents: Arc<std::sync::Mutex<Vec<OrderIntent>>>,
    cancelled_cloids: Arc<std::sync::Mutex<Vec<String>>>,
    // 模拟 cancel_by_cloid 的响应规则: cloid_hex -> Result<CancelOutcome>
    cancel_rules: Arc<std::sync::Mutex<HashMap<String, Result<CancelOutcome>>>>,
    // 模拟 place_order 是否失败
    place_should_fail: Arc<AtomicBool>,
    // 模拟 place_order 挂起
    place_hang_notify: Arc<tokio::sync::Notify>,
    place_hang_enabled: Arc<AtomicBool>,
    // 是否模拟持仓查询降级
    degraded: Arc<AtomicBool>,
    get_open_orders_count: Arc<AtomicUsize>,
    get_open_orders_held_count: Arc<AtomicUsize>,
    leverage_calls: Arc<std::sync::Mutex<Vec<String>>>,
    pub all_cancel_fail: Arc<AtomicBool>,
}

impl Stop03ControlBroker {
    fn new() -> Self {
        Self {
            positions: Arc::new(std::sync::Mutex::new(Vec::new())),
            open_orders: Arc::new(std::sync::Mutex::new(Ok(Vec::new()))),
            placed_intents: Arc::new(std::sync::Mutex::new(Vec::new())),
            cancelled_cloids: Arc::new(std::sync::Mutex::new(Vec::new())),
            cancel_rules: Arc::new(std::sync::Mutex::new(HashMap::new())),
            place_should_fail: Arc::new(AtomicBool::new(false)),
            place_hang_notify: Arc::new(tokio::sync::Notify::new()),
            place_hang_enabled: Arc::new(AtomicBool::new(false)),
            degraded: Arc::new(AtomicBool::new(false)),
            get_open_orders_count: Arc::new(AtomicUsize::new(0)),
            get_open_orders_held_count: Arc::new(AtomicUsize::new(0)),
            leverage_calls: Arc::new(std::sync::Mutex::new(Vec::new())),
            all_cancel_fail: Arc::new(AtomicBool::new(false)),
        }
    }

    fn set_cancel_rule(&self, cloid_hex: &str, outcome: Result<CancelOutcome>) {
        self.cancel_rules
            .lock()
            .unwrap()
            .insert(cloid_hex.to_string(), outcome);
    }
}

impl hl_client::Broker for Stop03ControlBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        Ok(self.positions.lock().unwrap().clone())
    }
    async fn get_equity(&self) -> Result<HlEquity> {
        hl_client::NullBroker.get_equity().await
    }
    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        hl_client::NullBroker.get_all_mids().await
    }
    async fn get_candles(&self, s: &Symbol, i: &str, st: i64, et: i64) -> Result<Vec<Bar>> {
        hl_client::NullBroker.get_candles(s, i, st, et).await
    }
    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        hl_client::NullBroker.get_asset_metas().await
    }
    async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
        if self.place_hang_enabled.load(Ordering::SeqCst) {
            self.placed_intents.lock().unwrap().push(intent.clone());
            self.place_hang_notify.notify_waiters();
            std::future::pending::<()>().await;
        }
        if self.place_should_fail.load(Ordering::SeqCst) {
            anyhow::bail!("simulated place order failure");
        }
        self.placed_intents.lock().unwrap().push(intent.clone());
        Ok(OrderExecutionResult {
            symbol: intent.symbol,
            client_order_id: intent.client_order_id,
            outcome: if matches!(intent.kind, OrderKind::Trigger { .. }) {
                OrderOutcome::WaitingForTrigger
            } else { OrderOutcome::WaitingForFill },
        })
    }
    async fn cancel_by_cloid(&self, _s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
        let hex = c.to_hex();
        self.cancelled_cloids.lock().unwrap().push(hex.clone());
        if self.all_cancel_fail.load(Ordering::SeqCst) {
            anyhow::bail!("transport cancel timeout");
        }
        let rules = self.cancel_rules.lock().unwrap();
        if let Some(rule) = rules.get(&hex) {
            match rule {
                Ok(outcome) => Ok(outcome.clone()),
                Err(e) => anyhow::bail!("{}", e),
            }
        } else {
            Ok(CancelOutcome::Cancelled)
        }
    }
    async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
        hl_client::NullBroker.cancel_by_oid(s, o).await
    }
    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        self.get_open_orders_count.fetch_add(1, Ordering::SeqCst);
        self.open_orders
            .lock()
            .unwrap()
            .as_ref()
            .map(|v| v.clone())
            .map_err(|e| anyhow::anyhow!("{}", e))
    }
    async fn get_open_orders_held(&self) -> Result<Vec<HlOpenOrder>> {
        self.get_open_orders_held_count
            .fetch_add(1, Ordering::SeqCst);
        self.open_orders
            .lock()
            .unwrap()
            .as_ref()
            .map(|v| v.clone())
            .map_err(|e| anyhow::anyhow!("{}", e))
    }
    fn positions_degraded(&self) -> bool {
        self.degraded.load(Ordering::SeqCst)
    }
    async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
        self.leverage_calls
            .lock()
            .unwrap()
            .push(s.as_str().to_string());
        hl_client::NullBroker.update_leverage(s, l, c).await
    }
}

fn mock_sl_order(sym: &str, cloid: &str, px: f64) -> HlOpenOrder {
    HlOpenOrder {
        symbol: Symbol::new(sym),
        oid: 1001,
        limit_px: Price::new(px).unwrap(),
        quantity: Quantity::new(1.0).unwrap(),
        side: "B".to_string(),
        timestamp_ms: Utc::now().timestamp_millis() as u64,
        is_trigger: true,
        trigger_condition: Some("triggered".to_string()),
        cloid: Some(cloid.to_string()),
        reduce_only: true,
    }
}

/// 辅助检查：是否存在待清理的 pending_sl_cancel 记录
fn check_pending_sl_cancel_exists(conn: &rusqlite::Connection, sym: &str, cloid_hex: &str) -> bool {
    let key = format!("pending_sl_cancel_{}_{}", sym, cloid_hex);
    get_shadow_str(conn, &key).is_some()
}

/// 场景 1: 新单接受、旧单撤销失败；随后 drain 恢复成功
#[tokio::test]
async fn test_stop03_new_sl_accepted_old_cancel_failed_then_recovered() {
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

/// 场景 2: 请求报错但交易所可能已撤销，随后可信查询确认终态 (AlreadyGone)
#[tokio::test]
async fn test_stop03_cancel_request_errored_then_trusted_query_confirms_already_gone() {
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
    let active_cloid = "0x22222222222222222222222222222222";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(active_cloid, Err(anyhow::anyhow!("network timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), active_cloid).unwrap();
    engine.cancel_exchange_sl(sym, Utc::now()).await;

    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, active_cloid));

    // 可信查询返回 open_orders (空列表，说明链上已无此单)
    let open_orders = Vec::<HlOpenOrder>::new();
    let now = Utc::now();
    engine.drain_pending_sl_cancels_forced(now, Some(&open_orders)).await;

    // 可信查询确认终态后，自动从 shadow_state 清理
    assert!(!check_pending_sl_cancel_exists(&engine.conn, sym, active_cloid));

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 场景 3: 平仓后撤单失败，重启仍能找回待处理身份并成功清理
#[tokio::test]
async fn test_stop03_exit_cancel_failed_restart_recovery() {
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
    let active_cloid = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(active_cloid, Ok(CancelOutcome::Failed("server busy".into())));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor.clone(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), active_cloid).unwrap();
    engine.cancel_exchange_sl(sym, Utc::now()).await;
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, active_cloid));

    drop(engine);

    // 模拟引擎重启：打开同一数据库
    let new_conn = db::open_db(&path).unwrap();
    let pending_before = db::list_pending_sl_cancels(&new_conn).unwrap();
    assert_eq!(pending_before.len(), 1);
    assert_eq!(pending_before[0], (sym.to_string(), active_cloid.to_string()));

    // 重启后 broker 恢复正常
    broker.set_cancel_rule(active_cloid, Ok(CancelOutcome::Cancelled));
    let mut new_engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        new_conn,
        &cfg,
    )
    .await
    .unwrap();

    let old_order = mock_sl_order(sym, active_cloid, 90.0);
    new_engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&[old_order])).await;
    assert!(!check_pending_sl_cancel_exists(&new_engine.conn, sym, active_cloid));

    drop(new_engine);
    let _ = std::fs::remove_file(path);
}

/// 场景 4: 连续两次换防，多个旧 cloid 都不丢失
#[tokio::test]
async fn test_stop03_consecutive_replacements_multiple_old_cloids_tracked() {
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
    let cloid_1 = "0x10000000000000000000000000000001";

    let broker = Arc::new(Stop03ControlBroker::new());
    // 所有旧单撤销均超时
    broker.set_cancel_rule(cloid_1, Err(anyhow::anyhow!("timeout 1")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), cloid_1).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 90.0).unwrap();

    let now = Utc::now();
    // 第一次换防
    assert!(engine.arm_exchange_sl(sym, 1, 92.0, 1.0, now).await);
    let cloid_2 = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_ne!(cloid_2, cloid_1);
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, cloid_1));

    // 第二次换防，模拟 cloid_2 撤单也超时
    broker.set_cancel_rule(&cloid_2, Err(anyhow::anyhow!("timeout 2")));
    let now2 = now + chrono::Duration::seconds(10);
    assert!(engine.arm_exchange_sl(sym, 1, 94.0, 1.0, now2).await);
    let cloid_3 = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_ne!(cloid_3, cloid_2);
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, &cloid_2));

    // 检查：cloid_1 和 cloid_2 同时被完整保留，无一遗漏
    let pending = db::list_pending_sl_cancels(&engine.conn).unwrap();
    assert_eq!(pending.len(), 2);
    assert!(pending.iter().any(|(_, c)| c == cloid_1));
    assert!(pending.iter().any(|(_, c)| c == &cloid_2));

    // 恢复撤单，全部成功 drain
    broker.set_cancel_rule(cloid_1, Ok(CancelOutcome::Cancelled));
    broker.set_cancel_rule(&cloid_2, Ok(CancelOutcome::Cancelled));
    let order1 = mock_sl_order(sym, cloid_1, 90.0);
    let order2 = mock_sl_order(sym, &cloid_2, 92.0);
    engine.drain_pending_sl_cancels_forced(now, Some(&[order1, order2])).await;

    assert_eq!(db::list_pending_sl_cancels(&engine.conn).unwrap().len(), 0);
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(), cloid_3);

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 场景 5: 新单挂设失败时，旧保护不被撤销
#[tokio::test]
async fn test_stop03_new_sl_placement_failed_old_protection_retained() {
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

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 场景 6: 订单/持仓查询未知或降级，不能假定空仓、已撤或盲目操作
#[tokio::test]
async fn test_stop03_query_degraded_or_unknown_never_assumes_cancelled_or_flat() {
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
    broker.set_cancel_rule(cloid, Err(anyhow::anyhow!("timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    db::record_pending_sl_cancel(&engine.conn, sym, cloid, &Utc::now(), Some("timeout")).unwrap();

    // 当查询为 None (降级或未知) 且撤单请求依然失败时
    engine.drain_pending_sl_cancels_forced(Utc::now(), None).await;

    // 绝不能盲目判定已撤销，记录必须继续保留！
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, cloid));

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 场景 7: 同标的重新开仓后，旧清理任务不能撤新保护
#[tokio::test]
async fn test_stop03_reopened_same_symbol_drain_never_cancels_new_protection() {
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
    let old_cloid = "0x77777777777777777777777777777771";
    let new_cloid = "0x77777777777777777777777777777772";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    // 旧订单残留于待清理队列
    db::record_pending_sl_cancel(&engine.conn, sym, old_cloid, &Utc::now(), Some("prev timeout")).unwrap();

    // 同标的重新开仓并挂设新保护
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), new_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 95.0).unwrap();
    engine.cached_positions.push(HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 10.0,
        max_leverage: 10,
    });

    // 若意外将当前活跃的 new_cloid 也写入了待撤队列
    db::record_pending_sl_cancel(&engine.conn, sym, new_cloid, &Utc::now(), Some("accidental")).unwrap();

    // 执行 drain (传入包含旧单与新单的可信挂单视图)
    let old_order = mock_sl_order(sym, old_cloid, 90.0);
    let new_order = mock_sl_order(sym, new_cloid, 95.0);
    engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&[old_order, new_order])).await;

    let cancelled = broker.cancelled_cloids.lock().unwrap();
    // 必须撤销了旧单 old_cloid
    assert!(cancelled.contains(&old_cloid.to_string()));
    // 守卫必须生效：绝不能撤销新保护 new_cloid！
    assert!(!cancelled.contains(&new_cloid.to_string()));
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(), new_cloid);

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 场景 8: 手工单、其他模型/DEX的订单不因同名标的被撤销
#[tokio::test]
async fn test_stop03_manual_orders_and_other_models_never_cancelled() {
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
    let our_cloid = "0x88888888888888888888888888888888";

    let broker = Arc::new(Stop03ControlBroker::new());
    // 挂单中包含同名标的的手工单和其他模型订单
    let manual_tp = HlOpenOrder {
        symbol: Symbol::new(sym),
        oid: 1001,
        limit_px: Price::new(120.0).unwrap(),
        quantity: Quantity::new(1.0).unwrap(),
        side: "A".to_string(),
        timestamp_ms: 1000,
        is_trigger: true,
        trigger_condition: Some("price above 120".to_string()),
        cloid: None, // 手工单无 cloid
        reduce_only: true,
    };
    let other_bot_order = HlOpenOrder {
        symbol: Symbol::new(sym),
        oid: 1002,
        limit_px: Price::new(80.0).unwrap(),
        quantity: Quantity::new(1.0).unwrap(),
        side: "B".to_string(),
        timestamp_ms: 1001,
        is_trigger: false,
        trigger_condition: None,
        cloid: Some("0x99999999999999999999999999999999".to_string()),
        reduce_only: false,
    };
    let our_order = mock_sl_order(sym, our_cloid, 90.0);
    let open_list = vec![manual_tp, other_bot_order, our_order];
    *broker.open_orders.lock().unwrap() = Ok(open_list.clone());

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    db::record_pending_sl_cancel(&engine.conn, sym, our_cloid, &Utc::now(), Some("timeout")).unwrap();

    engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&open_list)).await;

    let cancelled = broker.cancelled_cloids.lock().unwrap();
    assert!(cancelled.contains(&our_cloid.to_string()));
    assert!(!cancelled.contains(&"0x99999999999999999999999999999999".to_string()));
    assert_eq!(cancelled.len(), 1);

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 场景 9: dry-run 无真实写请求；清理逻辑不阻断必要平仓
#[tokio::test]
async fn test_stop03_dry_run_zero_writes_and_exit_not_blocked() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let mut cfg = taud01_cfg();
    cfg.dry_run = true; // 开启 dry-run

    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), "DRY_RUN").unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 90.0).unwrap();

    // 触发平仓撤单
    engine.cancel_exchange_sl(sym, Utc::now()).await;

    // dry-run 下绝对无真实网络撤单
    assert_eq!(broker.cancelled_cloids.lock().unwrap().len(), 0);
    // 本地键已干净清除
    assert!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).is_none());

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 场景 10: 持久化失败必须明确捕获与记录，不能把未保存状态报告为已可靠追踪
#[tokio::test]
async fn test_stop03_persistence_failure_handling() {
    let conn = rusqlite::Connection::open_in_memory().unwrap();
    // 故意不创建 shadow_state 表
    let res = db::record_pending_sl_cancel(&conn, "XYZ", "0x1234", &Utc::now(), Some("err"));
    assert!(res.is_err(), "向不存在的表写入必须返回 Err，严禁静默成功！");
}

#[tokio::test]
async fn test_codex_stop03_unknown_view_must_not_send_cancel() {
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
    broker.set_cancel_rule(cloid, Err(anyhow::anyhow!("timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    db::record_pending_sl_cancel(&engine.conn, sym, cloid, &Utc::now(), Some("timeout")).unwrap();

    // 当查询为 None (降级或未知) 且撤单请求依然失败时
    engine.drain_pending_sl_cancels(Utc::now(), None).await;
    assert_eq!(broker.cancelled_cloids.lock().unwrap().len(), 0, "unknown orders must not send cancel");

    // 绝不能盲目判定已撤销，记录必须继续保留！
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, cloid));

    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex_stop03_failed_pending_write_must_retain_identity() {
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
    let active_cloid = "0x22222222222222222222222222222222";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(active_cloid, Err(anyhow::anyhow!("network timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), active_cloid).unwrap();
    engine.conn.execute_batch("CREATE TRIGGER fail_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'injected pending persistence failure'); END;").unwrap();
    engine.cancel_exchange_sl(sym, Utc::now()).await;
    let preserved = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref() == Some(active_cloid)
        || check_pending_sl_cancel_exists(&engine.conn, sym, active_cloid);
    assert!(preserved, "failed pending write must not erase the only durable order identity");
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex_stop03_dry_run_must_preserve_real_pending() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let mut cfg = taud01_cfg();
    cfg.dry_run = true;
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let cloid = "0x66666666666666666666666666666666";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(cloid, Err(anyhow::anyhow!("timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    db::record_pending_sl_cancel(&engine.conn, sym, cloid, &Utc::now(), Some("timeout")).unwrap();

    // 当查询为 None (降级或未知) 且撤单请求依然失败时
    engine.drain_pending_sl_cancels(Utc::now(), None).await;
    assert_eq!(broker.cancelled_cloids.lock().unwrap().len(), 0, "unknown orders must not send cancel");

    // 绝不能盲目判定已撤销，记录必须继续保留！
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, cloid));

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 真实接线测试 1: 真实 evaluate_exits_and_risk 入口下，15 秒节流未到期绝不重复发起挂单查询
#[tokio::test]
async fn test_stop03_evaluate_exits_wiring_throttle_avoids_repeated_open_orders_queries() {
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

/// 真实接线测试 2: 真实 evaluate_exits_and_risk 下，持仓查询降级时绝不盲目撤单
#[tokio::test]
async fn test_stop03_evaluate_exits_wiring_degraded_positions_never_drains_blindly() {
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
    // 模拟持仓查询降级报错
    broker.degraded.store(true, Ordering::SeqCst);
    // 挂单中即使有该单，只要持仓降级也绝不盲撤
    let order = mock_sl_order(sym, cloid, 90.0);
    *broker.open_orders.lock().unwrap() = Ok(vec![order]);

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    db::record_pending_sl_cancel(&engine.conn, sym, cloid, &Utc::now(), Some("timeout")).unwrap();

    // 真实调用 evaluate_exits_and_risk
    engine.evaluate_exits_and_risk(Utc::now(), false).await.unwrap();

    // 持仓降级状态下，系统跳过 drain，不发出任何撤单
    assert_eq!(broker.cancelled_cloids.lock().unwrap().len(), 0, "持仓降级时绝不盲撤任何订单！");
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, cloid), "待撤记录必须完整保留！");

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 真实边界测试 3: 单批次网络撤单请求预算限制 (MAX_DRAIN_REQUESTS_PER_CYCLE = 2)
#[tokio::test]
async fn test_stop03_drain_batch_budget_limits_requests_per_cycle() {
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

    // 执行一次强制 drain
    engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&orders)).await;

    // 单批预算限制为 2 次撤单网络请求
    let cancelled_count = broker.cancelled_cloids.lock().unwrap().len();
    assert_eq!(cancelled_count, 2, "单批次最多允许发出的撤单网络请求为 2，防止阻塞主循环！");

    // 余下的 3 个继续保留在数据库中
    let remaining = db::list_pending_sl_cancels(&engine.conn).unwrap();
    assert_eq!(remaining.len(), 3, "未处理的待撤记录必须完整保留在 SQLite 中等待下一批处理");

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 真实边界测试 4: 换防跨 await 中断与重启恢复全生命周期
#[tokio::test]
async fn test_stop03_replacement_crash_window_recovery_across_restart() {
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
    let engine = RealTradingEngine::new(
        broker.clone(),
        factor.clone(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    // 预置已有持仓与旧保护
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 90.0).unwrap();

    // 换防：新单成功，但旧单撤销网络 await 失败 (模拟网络中断)
    broker.set_cancel_rule(old_cloid, Err(anyhow::anyhow!("network transport dropped")));
    let now = Utc::now();
    assert!(engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now).await);

    let new_cloid = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_ne!(new_cloid, old_cloid);

    // 验证崩溃窗口防护：在网络 await 期间/之后，新单必须已成为活跃保护，旧单必须已在 pending 队列中！
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(), new_cloid);

    // 模拟进程中断/崩溃：drop 旧 engine，重新建立新实例
    drop(engine);

    let new_conn = db::open_db(&path).unwrap();
    let mut restarted_engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        new_conn,
        &cfg,
    )
    .await
    .unwrap();

    // 重启后活跃保护依然是新单！
    assert_eq!(get_shadow_str(&restarted_engine.conn, &k_sl_cloid(sym)).unwrap(), new_cloid);
    // 重启后旧单依然在待撤队列！
    assert!(check_pending_sl_cancel_exists(&restarted_engine.conn, sym, old_cloid));

    // 模拟恢复正常：旧单依然在挂单中，新单也在挂单中
    let old_order = mock_sl_order(sym, old_cloid, 90.0);
    let new_order = mock_sl_order(sym, &new_cloid, 95.0);
    broker.set_cancel_rule(old_cloid, Ok(CancelOutcome::Cancelled));

    restarted_engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&[old_order, new_order])).await;

    // 旧单已被成功撤销并移出队列
    assert!(!check_pending_sl_cancel_exists(&restarted_engine.conn, sym, old_cloid));
    // 守卫生效：绝不能撤销新保护 new_cloid！
    let cancelled = broker.cancelled_cloids.lock().unwrap();
    assert!(!cancelled.contains(&new_cloid));
    assert_eq!(get_shadow_str(&restarted_engine.conn, &k_sl_cloid(sym)).unwrap(), new_cloid);

    drop(restarted_engine);
    let _ = std::fs::remove_file(path);
}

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

    // 注入失败 1: 阻止 pending_sl_cancel 写入，验证原子事务回滚与旧单身份保留
    engine.conn.execute_batch("CREATE TRIGGER deny_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'pending write denied'); END;").unwrap();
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

    // 恢复数据库写能力，重试换防
    engine.conn.execute_batch("DROP TRIGGER deny_pending;").unwrap();
    let armed_retry = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now).await;
    assert!(armed_retry, "恢复后换防事务必须成功提交");

    let new_sl = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_ne!(new_sl, old_cloid);

    // 撤单失败后旧单被持久化追踪
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));

    // 恢复撤单服务，传入包含旧单的可信挂单视图执行强制 drain
    let old_order = mock_sl_order(sym, old_cloid, 90.0);
    broker.set_cancel_rule(old_cloid, Ok(CancelOutcome::Cancelled));
    engine.drain_pending_sl_cancels_forced(now, Some(&[old_order])).await;

    // drain 成功后记录被清除，当前活动 SL 保持不变
    assert!(!check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(), new_sl);

    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex76_replacement_new_cloid_write_failure_retains_old() {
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

    // 注入失败 2: 阻止 sl_cloid 写入
    engine.conn.execute_batch("CREATE TRIGGER deny_cloid BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'sl_cloid_%' BEGIN SELECT RAISE(FAIL, 'cloid write denied'); END;").unwrap();
    let now = Utc::now();
    let armed = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now).await;
    assert!(!armed, "新 cloid 写失败时事务必须回滚且 arm 返回 false");

    let current_sl = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_eq!(current_sl, old_cloid, "事务回滚后保留原活跃 cloid");
    assert!(!check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid), "回滚后旧单不进入待撤队列");
    assert!(!broker.cancelled_cloids.lock().unwrap().contains(&old_cloid.to_string()), "旧单不被撤销");

    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex76_replacement_new_px_write_failure_retains_old() {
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

    // 注入失败 3: 阻止 sl_px 写入
    engine.conn.execute_batch("CREATE TRIGGER deny_px BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'sl_px_%' BEGIN SELECT RAISE(FAIL, 'px write denied'); END;").unwrap();
    let now = Utc::now();
    let armed = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now).await;
    assert!(!armed, "新 px 写失败时事务必须回滚且 arm 返回 false");

    let current_sl = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_eq!(current_sl, old_cloid, "事务回滚后保留原活跃 cloid");
    let current_px = get_shadow_float(&engine.conn, &k_sl_px(sym)).unwrap();
    assert_eq!(current_px, 90.0, "事务回滚后价格不发生漂移");
    assert!(!check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid), "回滚后旧单不进入待撤队列");
    assert!(!broker.cancelled_cloids.lock().unwrap().contains(&old_cloid.to_string()), "旧单不被撤销");

    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex76_replacement_network_await_suspended_drop_recovery() {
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
    restarted_engine.last_pending_cancel_drain = Some(now);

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
    // 模拟挂单查询成功返回空列表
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
    *broker.positions.lock().unwrap() = vec![pos.clone()];
    restarted_engine.cached_positions = vec![pos];
    restarted_engine.last_pending_cancel_drain = Some(now);

    restarted_engine.reconcile_inflight_sls(&[old_order.clone(), placed_order.clone()], now);
    assert_eq!(get_shadow_float(&restarted_engine.conn, &k_sl_px(sym)), Some(95.0), "trigger price must not be replaced by limit price");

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

// ============================================================
// T-FIX-20261018-STOP03 / C1-C3: 状态转移、转存原子性及保护校验完备性测试
// ============================================================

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

    let engine = RealTradingEngine::new(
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

// ------------------------------------------------------------
// 单字段破坏与正反向完备测试
// ------------------------------------------------------------

#[tokio::test]
async fn test_codex78_reconcile_rejects_non_reduce_only() {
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
    let unresolved = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(broker, factor, crate::pool::SqliteUniversePool, conn, &cfg).await.unwrap();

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

    let mut order = mock_sl_order(sym, unresolved, 95.0);
    order.side = "A".into();
    order.reduce_only = false; // 唯一破坏点: 非 reduce_only
    order.quantity = Quantity::new(1.0).unwrap();
    order.trigger_condition = Some("Price below 95.0".into());

    engine.reconcile_inflight_sls(&[order], Utc::now());
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(), Some(old_cloid), "非 reduce-only 严禁替换原有效止损");
    assert_eq!(get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).as_deref(), Some(unresolved), "校验失败保留在途意图");
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_reconcile_rejects_wrong_side() {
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
    let unresolved = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(broker, factor, crate::pool::SqliteUniversePool, conn, &cfg).await.unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    engine.cached_positions.push(HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0, // 多头仓位
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 10.0,
        max_leverage: 2,
    });

    let mut order = mock_sl_order(sym, unresolved, 95.0);
    order.side = "B".into(); // 唯一破坏点: 多头平仓应为 A，误为 B
    order.reduce_only = true;
    order.quantity = Quantity::new(1.0).unwrap();
    order.trigger_condition = Some("Price below 95.0".into());

    engine.reconcile_inflight_sls(&[order], Utc::now());
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(), Some(old_cloid), "平仓方向错误严禁替换有效止损");
    assert_eq!(get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).as_deref(), Some(unresolved));
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_reconcile_rejects_undersized_quantity() {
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
    let unresolved = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(broker, factor, crate::pool::SqliteUniversePool, conn, &cfg).await.unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    engine.cached_positions.push(HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0, // 持仓 1.0
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 10.0,
        max_leverage: 2,
    });

    let mut order = mock_sl_order(sym, unresolved, 95.0);
    order.side = "A".into();
    order.reduce_only = true;
    order.quantity = Quantity::new(0.5).unwrap(); // 唯一破坏点: 委托量不足覆盖持仓
    order.trigger_condition = Some("Price below 95.0".into());

    engine.reconcile_inflight_sls(&[order], Utc::now());
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(), Some(old_cloid), "数量不足覆盖严禁替换有效止损");
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_reconcile_rejects_wrong_condition_direction() {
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
    let unresolved = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(broker, factor, crate::pool::SqliteUniversePool, conn, &cfg).await.unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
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

    let mut order = mock_sl_order(sym, unresolved, 95.0);
    order.side = "A".into();
    order.reduce_only = true;
    order.quantity = Quantity::new(1.0).unwrap();
    order.trigger_condition = Some("Price above 95.0".into()); // 唯一破坏点: 多头止损误设为 price above

    engine.reconcile_inflight_sls(&[order], Utc::now());
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(), Some(old_cloid), "触发条件方向错误严禁替换有效止损");
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_reconcile_rejects_non_finite_or_zero_price() {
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
    let unresolved = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(broker, factor, crate::pool::SqliteUniversePool, conn, &cfg).await.unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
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

    for bad_cond in ["Price below 0.0", "Price below -10.0", "Price below NaN", "Price below Inf"] {
        let mut order = mock_sl_order(sym, unresolved, 95.0);
        order.side = "A".into();
        order.reduce_only = true;
        order.quantity = Quantity::new(1.0).unwrap();
        order.trigger_condition = Some(bad_cond.into());

        engine.reconcile_inflight_sls(&[order], Utc::now());
        assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(), Some(old_cloid), "非有限/非正触发价严禁替换: {}", bad_cond);
    }
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_reconcile_positions_degraded_retains_inflight() {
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
    let unresolved = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.degraded.store(true, Ordering::SeqCst); // 模拟持仓降级
    let mut engine = RealTradingEngine::new(broker, factor, crate::pool::SqliteUniversePool, conn, &cfg).await.unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    let mut order = mock_sl_order(sym, unresolved, 95.0);
    order.side = "A".into();
    order.reduce_only = true;
    order.quantity = Quantity::new(1.0).unwrap();
    order.trigger_condition = Some("Price below 95.0".into());

    engine.reconcile_inflight_sls(&[order], Utc::now());
    // 降级时严禁转正也严禁清键，必须保留在途身份与原保护单
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(), Some(old_cloid));
    assert_eq!(get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).as_deref(), Some(unresolved));
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_reconcile_dry_run_retains_inflight() {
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
    let unresolved = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(broker, factor, crate::pool::SqliteUniversePool, conn, &cfg).await.unwrap();
    engine.dry_run = true; // 模拟 dry-run 模式

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    let mut order = mock_sl_order(sym, unresolved, 95.0);
    order.side = "A".into();
    order.reduce_only = true;
    order.quantity = Quantity::new(1.0).unwrap();
    order.trigger_condition = Some("Price below 95.0".into());

    engine.reconcile_inflight_sls(&[order], Utc::now());
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(), Some(old_cloid));
    assert_eq!(get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).as_deref(), Some(unresolved));
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_reconcile_valid_long_protection_promotes() {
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
    let unresolved = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(broker, factor, crate::pool::SqliteUniversePool, conn, &cfg).await.unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 90.0).unwrap();
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    engine.cached_positions.push(HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0, // 多头
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 10.0,
        max_leverage: 2,
    });

    let mut order = mock_sl_order(sym, unresolved, 95.0);
    order.side = "A".into();
    order.reduce_only = true;
    order.quantity = Quantity::new(1.0).unwrap();
    order.trigger_condition = Some("Price below 95.0".into());

    engine.reconcile_inflight_sls(&[order], Utc::now());
    // 成功转正核验:
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(), Some(unresolved));
    assert_eq!(get_shadow_float(&engine.conn, &k_sl_px(sym)), Some(95.0));
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));
    assert!(db::list_inflight_sls(&engine.conn).unwrap().is_empty());
    assert!(engine.live_exchange_sls.contains(sym));
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_reconcile_valid_short_protection_promotes() {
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
    let unresolved = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(broker, factor, crate::pool::SqliteUniversePool, conn, &cfg).await.unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 110.0).unwrap();
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    engine.cached_positions.push(HlPosition {
        symbol: Symbol::new(sym),
        size: -1.0, // 空头
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 10.0,
        max_leverage: 2,
    });

    let mut order = mock_sl_order(sym, unresolved, 105.0);
    order.side = "B".into(); // 空头平仓买入
    order.reduce_only = true;
    order.quantity = Quantity::new(1.0).unwrap();
    order.trigger_condition = Some("Price above 105.0".into());

    engine.reconcile_inflight_sls(&[order], Utc::now());
    // 成功转正核验:
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(), Some(unresolved));
    assert_eq!(get_shadow_float(&engine.conn, &k_sl_px(sym)), Some(105.0));
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));
    assert!(db::list_inflight_sls(&engine.conn).unwrap().is_empty());
    assert!(engine.live_exchange_sls.contains(sym));
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_orphan_transfer_success_moves_to_pending() {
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
    let unresolved = "0x33333333333333333333333333333333";

    let broker = Arc::new(Stop03ControlBroker::new());
    let mut engine = RealTradingEngine::new(broker, factor, crate::pool::SqliteUniversePool, conn, &cfg).await.unwrap();

    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    // 标的可信空仓 (cached_positions 中无该标的)
    let order = mock_sl_order(sym, unresolved, 95.0);

    engine.reconcile_inflight_sls(&[order], Utc::now());
    // 孤儿单成功转存入 pending_sl_cancel，并在途键已被清除
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, unresolved));
    assert!(db::list_inflight_sls(&engine.conn).unwrap().is_empty());
    drop(engine);
    let _ = std::fs::remove_file(path);
}

async fn order_scan_engine(
    broker: Arc<Stop03ControlBroker>,
) -> (
    RealTradingEngine<Stop03ControlBroker, signal_builder::BreakoutFactor, crate::pool::SqliteUniversePool>,
    std::path::PathBuf,
) {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let engine = RealTradingEngine::new(
        broker,
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &taud01_cfg(),
    )
    .await
    .unwrap();
    (engine, path)
}

#[tokio::test]
async fn holding_confirms_stops_from_held_dexs_without_a_full_scan() {
    let broker = Arc::new(Stop03ControlBroker::new());
    *broker.positions.lock().unwrap() = vec![taud01_pos("XYZ-ARM", 1.0)];
    let (mut engine, path) = order_scan_engine(broker.clone()).await;
    engine.evaluate_exits_and_risk(Utc::now(), false).await.unwrap();
    assert_eq!(broker.get_open_orders_held_count.load(Ordering::SeqCst), 1);
    assert_eq!(broker.get_open_orders_count.load(Ordering::SeqCst), 0);
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn in_flight_stop_needs_the_full_scan_before_it_can_be_declared_gone() {
    let broker = Arc::new(Stop03ControlBroker::new());
    *broker.positions.lock().unwrap() = vec![taud01_pos("XYZ-ARM", 1.0)];
    let (mut engine, path) = order_scan_engine(broker.clone()).await;
    set_shadow_str(
        &engine.conn,
        &db::k_sl_inflight("OTHER"),
        "0x77777777777777777777777777777777",
    )
    .unwrap();
    engine.evaluate_exits_and_risk(Utc::now(), false).await.unwrap();
    assert_eq!(broker.get_open_orders_count.load(Ordering::SeqCst), 1);
    assert_eq!(broker.get_open_orders_held_count.load(Ordering::SeqCst), 0);
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn pending_cancel_drains_only_on_a_full_scan_and_only_when_due() {
    let cloid = "0x66666666666666666666666666666666";
    let broker = Arc::new(Stop03ControlBroker::new());
    *broker.positions.lock().unwrap() = vec![taud01_pos("XYZ-ARM", 1.0)];
    let (mut engine, path) = order_scan_engine(broker.clone()).await;
    let t0 = Utc::now();
    db::record_pending_sl_cancel(&engine.conn, "OTHER", cloid, &t0, Some("timeout")).unwrap();
    engine.evaluate_exits_and_risk(t0, false).await.unwrap();
    assert_eq!(broker.get_open_orders_count.load(Ordering::SeqCst), 1, "due: full");
    db::record_pending_sl_cancel(&engine.conn, "OTHER", cloid, &t0, Some("timeout")).unwrap();
    let drained_at = engine.last_pending_cancel_drain;
    assert!(drained_at.is_some());
    engine
        .evaluate_exits_and_risk(t0 + chrono::Duration::seconds(5), false)
        .await
        .unwrap();
    assert_eq!(broker.get_open_orders_count.load(Ordering::SeqCst), 1, "not due");
    assert_eq!(broker.get_open_orders_held_count.load(Ordering::SeqCst), 1);
    assert_eq!(engine.last_pending_cancel_drain, drained_at);
    engine
        .evaluate_exits_and_risk(t0 + chrono::Duration::seconds(16), false)
        .await
        .unwrap();
    assert_eq!(broker.get_open_orders_count.load(Ordering::SeqCst), 2, "due again");
    assert_ne!(engine.last_pending_cancel_drain, drained_at);
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn pool_rotation_sets_leverage_on_new_symbols_only() {
    let broker = Arc::new(Stop03ControlBroker::new());
    let path = taud01_db();
    {
        let conn = db::open_db(&path).unwrap();
        conn.execute("INSERT INTO pool_symbols(symbol) VALUES ('AMD')", [])
            .unwrap();
    }
    let conn = db::open_db(&path).unwrap();
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &taud01_cfg(),
    )
    .await
    .unwrap();
    assert_eq!(*broker.leverage_calls.lock().unwrap(), vec!["AMD".to_string()]);
    broker.leverage_calls.lock().unwrap().clear();
    engine
        .conn
        .execute("INSERT INTO pool_symbols(symbol) VALUES ('ARM')", [])
        .unwrap();
    let _ = engine.run_cycle().await;
    assert_eq!(engine.active_pool.len(), 2);
    assert_eq!(*broker.leverage_calls.lock().unwrap(), vec!["ARM".to_string()]);
    drop(engine);
    let _ = std::fs::remove_file(path);
}
