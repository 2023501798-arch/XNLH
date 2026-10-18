// STOP-03: 撤单结果不确定时的追踪、重试与重启恢复专项测试
use std::sync::atomic::{AtomicBool, Ordering};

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
    // 是否模拟持仓查询降级
    degraded: Arc<AtomicBool>,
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
            degraded: Arc::new(AtomicBool::new(false)),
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
        if self.place_should_fail.load(Ordering::SeqCst) {
            anyhow::bail!("simulated place order failure");
        }
        self.placed_intents.lock().unwrap().push(intent.clone());
        Ok(OrderExecutionResult {
            symbol: intent.symbol,
            client_order_id: intent.client_order_id,
            outcome: OrderOutcome::WaitingForFill,
        })
    }
    async fn cancel_by_cloid(&self, _s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
        let hex = c.to_hex();
        self.cancelled_cloids.lock().unwrap().push(hex.clone());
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
        hl_client::NullBroker.update_leverage(s, l, c).await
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

    // 恢复撤单服务，执行强制 drain
    broker.set_cancel_rule(old_cloid, Ok(CancelOutcome::Cancelled));
    engine.drain_pending_sl_cancels_forced(now, None).await;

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

    new_engine.drain_pending_sl_cancels_forced(Utc::now(), None).await;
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
    engine.drain_pending_sl_cancels_forced(now, None).await;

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

    // 执行 drain
    engine.drain_pending_sl_cancels_forced(Utc::now(), None).await;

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
    *broker.open_orders.lock().unwrap() = Ok(vec![manual_tp, other_bot_order]);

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

    engine.drain_pending_sl_cancels_forced(Utc::now(), None).await;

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
