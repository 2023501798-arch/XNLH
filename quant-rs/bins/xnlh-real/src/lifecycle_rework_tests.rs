// Included in the existing engine::tests module of a private source snapshot.
// Assertions document observed behavior; defect reproduction is not a system PASS.
type ReworkEngine = RealTradingEngine<
    AuditMockBroker,
    signal_builder::BreakoutFactor,
    crate::pool::SqliteUniversePool,
>;
async fn rework_setup() -> (
    ReworkEngine,
    AuditMockBroker,
    std::path::PathBuf,
    DateTime<Utc>,
) {
    static N: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    let path = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../../scratch/rework-fixtures")
        .join(format!(
            "{}-{}.db",
            std::process::id(),
            N.fetch_add(1, Ordering::SeqCst)
        ));
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    let conn = db::open_db(&path).unwrap();
    conn.execute("INSERT INTO pool_symbols(symbol) VALUES ('ETH')", [])
        .unwrap();
    let b = AuditMockBroker::new();
    b.set_positions(vec![taud01_pos("ETH", 1.0)]);
    b.mids
        .lock()
        .unwrap()
        .insert("ETH".into(), Price::new(95.0).unwrap());
    let mut cfg = taud01_cfg();
    cfg.data_dir = path.parent().unwrap().to_path_buf();
    cfg.alpha_db_path = cfg.data_dir.join("no-alpha.db");
    let mut e = RealTradingEngine::new(
        Arc::new(b.clone()),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();
    e.breaker = BreakerMonitor::load_or_init(&e.conn, 1000., true, None).unwrap();
    let now = Utc.with_ymd_and_hms(2026, 11, 5, 16, 0, 5).unwrap();
    let entry = (now - chrono::Duration::hours(4))
        .format("%Y-%m-%d %H:%M:%S")
        .to_string();
    set_shadow_str(&e.conn, &k_entry_time("ETH"), &entry).unwrap();
    set_shadow_float(&e.conn, &k_entry_px("ETH"), 100.).unwrap();
    set_shadow_float(&e.conn, &k_entry_sz("ETH"), 1.).unwrap();
    set_shadow_float(&e.conn, &k_sl_pct("ETH"), 0.03).unwrap();
    e.cached_positions = vec![taud01_pos("ETH", 1.0)];
    (e, b, path, now)
}
fn rework_count(e: &ReworkEngine) -> i64 {
    e.conn
        .query_row("SELECT count(*) FROM trades", [], |r| r.get(0))
        .unwrap()
}
fn rework_mids(px: f64) -> HashMap<String, Price> {
    HashMap::from([("ETH".to_string(), Price::new(px).unwrap())])
}
fn rework_cleanup(e: ReworkEngine, path: std::path::PathBuf) {
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn lifecycle_rework_invalid_fill_never_becomes_a_financial_fact() {
    for (price, size) in [("95", "2"), ("NaN", "1"), ("garbage", "1"), ("95", "NaN")] {
        let (mut e, b, path, now) = rework_setup().await;
        let reply = b.clone();
        let price = price.to_string();
        let size = size.to_string();
        b.set_place_order_hook(move |i| {
            reply.queue_place_result(Ok(OrderExecutionResult {
                symbol: i.symbol.clone(),
                client_order_id: i.client_order_id,
                outcome: OrderOutcome::Filled {
                    oid: 1,
                    avg_px: price.clone(),
                    total_sz: size.clone(),
                },
            }))
        });
        e.evaluate_exits(&[taud01_pos("ETH", 1.)], &rework_mids(95.), now)
            .await
            .unwrap();
        assert_eq!(rework_count(&e), 0);
        assert_eq!(e.breaker.consecutive_losses, 0);
        assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_some());
        rework_cleanup(e, path);
    }
}
#[tokio::test]
async fn lifecycle_rework_unconfirmed_sl_keeps_the_old_protection() {
    for outcome in [
        OrderOutcome::Success,
        OrderOutcome::WaitingForFill,
        OrderOutcome::Filled {
            oid: 1,
            avg_px: "97".into(),
            total_sz: "1".into(),
        },
    ] {
        let (e, b, path, now) = rework_setup().await;
        let old = ClientOrderId::from_raw(42).to_hex();
        set_shadow_str(&e.conn, &k_sl_cloid("ETH"), &old).unwrap();
        set_shadow_float(&e.conn, &k_sl_px("ETH"), 98.).unwrap();
        let reply = b.clone();
        b.set_place_order_hook(move |i| {
            reply.queue_place_result(Ok(OrderExecutionResult {
                symbol: i.symbol.clone(),
                client_order_id: i.client_order_id,
                outcome: outcome.clone(),
            }))
        });
        assert!(!e.arm_exchange_sl("ETH", 1, 97., 1., now).await);
        assert_eq!(get_shadow_str(&e.conn, &k_sl_cloid("ETH")), Some(old));
        assert!(b.cancelled_cloids.lock().unwrap().is_empty());
        assert!(get_shadow_str(&e.conn, &k_sl_inflight("ETH")).is_some());
        rework_cleanup(e, path);
    }
}
#[tokio::test]
async fn lifecycle_rework_ledger_recovery_does_not_apply_loss_twice() {
    let (mut e, b, path, now) = rework_setup().await;
    e.conn.execute_batch("CREATE TRIGGER rework_trade_fail BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'injected trade write failure'); END;").unwrap();
    e.evaluate_exits(&[taud01_pos("ETH", 1.)], &rework_mids(95.), now)
        .await
        .unwrap();
    assert_eq!(e.breaker.consecutive_losses, 1);
    assert_eq!(rework_count(&e), 0);
    assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_some());
    e.conn
        .execute_batch("DROP TRIGGER rework_trade_fail;")
        .unwrap();
    b.set_positions(vec![]);
    for seconds in [1, 31, 61] {
        e.evaluate_exits_and_risk(now + chrono::Duration::seconds(seconds), true)
            .await
            .unwrap();
    }
    assert_eq!(rework_count(&e), 1);
    assert_eq!(e.breaker.consecutive_losses, 1);
    assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_none());
    rework_cleanup(e, path);
}
#[tokio::test]
async fn lifecycle_rework_corrupt_risk_blocks_entry_but_engine_and_recovery_survive() {
    for (key, bad, good) in [
        ("kill_switch_stopped", "bad", "0"),
        ("consecutive_losses", "bad", "0"),
        ("peak_equity", "NaN", "1000"),
        ("day_start_equity", "bad", "1000"),
        ("daily_anchor_day", "bad", "2026-11-05"),
        ("stopped_at", "bad", "2026-11-05T00:00:00Z"),
    ] {
        let (e, b, path, now) = rework_setup().await;
        set_shadow_str(&e.conn, key, bad).unwrap();
        drop(e);
        let mut cfg = taud01_cfg();
        cfg.data_dir = path.parent().unwrap().to_path_buf();
        cfg.alpha_db_path = cfg.data_dir.join("no-alpha.db");
        let mut e = RealTradingEngine::new(
            Arc::new(b.clone()),
            exit_residual_factor(),
            crate::pool::SqliteUniversePool,
            db::open_db(&path).unwrap(),
            &cfg,
        )
        .await
        .unwrap();
        assert!(!e
            .breaker
            .check_and_update(&e.conn, 1000., now, true)
            .unwrap());
        assert_eq!(get_shadow_str(&e.conn, key).as_deref(), Some(bad));
        e.evaluate_exits(&[taud01_pos("ETH", 1.)], &rework_mids(95.), now)
            .await
            .unwrap();
        assert!(
            e.cached_positions.is_empty(),
            "risk corruption must not disable the physical exit"
        );
        assert_eq!(e.pending_internal_exits.len(), 1);
        b.set_positions(vec![]);
        set_shadow_str(&e.conn, key, good).unwrap();
        assert!(
            !e.breaker
                .check_and_update(&e.conn, 1000., Utc::now(), true)
                .unwrap(),
            "unbooked execution still pauses new entries"
        );
        e.evaluate_exits_and_risk(now + chrono::Duration::seconds(1), true)
            .await
            .unwrap();
        assert_eq!(rework_count(&e), 1);
        assert_eq!(e.breaker.consecutive_losses, 1);
        assert!(e.breaker.recovery_error.is_none());
        assert!(e.pending_internal_exits.is_empty());
        rework_cleanup(e, path);
    }
}

#[derive(Clone)]
struct ReworkSlowHistoryBroker {
    inner: AuditMockBroker,
    entered: Arc<tokio::sync::Notify>,
    release: Arc<tokio::sync::Notify>,
}
impl hl_client::Broker for ReworkSlowHistoryBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        self.inner.get_positions().await
    }
    async fn get_equity(&self) -> Result<HlEquity> {
        self.inner.get_equity().await
    }
    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        self.inner.get_all_mids().await
    }
    async fn get_candles(&self, s: &Symbol, i: &str, a: i64, b: i64) -> Result<Vec<Bar>> {
        self.inner.get_candles(s, i, a, b).await
    }
    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        self.inner.get_asset_metas().await
    }
    async fn place_order(&self, i: OrderIntent) -> Result<OrderExecutionResult> {
        self.inner.place_order(i).await
    }
    async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
        self.inner.cancel_by_cloid(s, c).await
    }
    async fn cancel_by_oid(&self, s: &Symbol, c: u64) -> Result<CancelOutcome> {
        self.inner.cancel_by_oid(s, c).await
    }
    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        self.inner.get_open_orders().await
    }
    async fn get_my_trades(&self, _since: Option<i64>) -> Result<Vec<hl_client::HlFill>> {
        self.entered.notify_one();
        self.release.notified().await;
        anyhow::bail!("injected history unavailable after controlled release")
    }
    fn positions_degraded(&self) -> bool {
        self.inner.positions_degraded()
    }
    async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
        self.inner.update_leverage(s, l, c).await
    }
}
#[tokio::test]
async fn lifecycle_rework_slow_history_cannot_hold_the_exit_cycle() {
    let (old, inner, path, now) = rework_setup().await;
    drop(old);
    inner.set_positions(vec![taud01_pos("ETH", 0.5)]);
    let b = ReworkSlowHistoryBroker {
        inner: inner.clone(),
        entered: Default::default(),
        release: Default::default(),
    };
    let mut cfg = taud01_cfg();
    cfg.data_dir = path.parent().unwrap().to_path_buf();
    cfg.alpha_db_path = cfg.data_dir.join("no-alpha.db");
    let mut e = RealTradingEngine::new(
        Arc::new(b.clone()),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &cfg,
    )
    .await
    .unwrap();
    e.cached_positions = vec![taud01_pos("ETH", 1.)];
    tokio::time::timeout(Duration::from_secs(1), e.evaluate_exits_and_risk(now, true))
        .await
        .unwrap()
        .unwrap();
    assert!(
        !inner.placed_orders.lock().unwrap().is_empty(),
        "necessary exit must happen while history is still held"
    );
    assert!(e.evidence_task.is_some());
    b.release.notify_one();
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn lifecycle_rework_restart_finishes_receipt_without_replaying_risk() {
    let (mut e, b, path, now) = rework_setup().await;
    e.conn.execute_batch("CREATE TRIGGER rework_trade_fail BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'injected trade failure'); END;").unwrap();
    e.evaluate_exits(&[taud01_pos("ETH", 1.)], &rework_mids(95.), now)
        .await
        .unwrap();
    assert_eq!(e.breaker.consecutive_losses, 1);
    assert!(e.pending_internal_exits[0].persisted);
    drop(e);
    b.set_positions(vec![]);
    let conn = db::open_db(&path).unwrap();
    conn.execute_batch("DROP TRIGGER rework_trade_fail;")
        .unwrap();
    let mut cfg = taud01_cfg();
    cfg.data_dir = path.parent().unwrap().to_path_buf();
    cfg.alpha_db_path = cfg.data_dir.join("no-alpha.db");
    let mut e = RealTradingEngine::new(
        Arc::new(b),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();
    e.evaluate_exits_and_risk(now + chrono::Duration::seconds(1), true)
        .await
        .unwrap();
    assert_eq!(rework_count(&e), 1);
    assert_eq!(e.breaker.consecutive_losses, 1);
    assert!(e.pending_internal_exits.is_empty());
    rework_cleanup(e, path);
}
#[tokio::test]
async fn lifecycle_rework_receipt_failure_cannot_leak_an_unjournaled_risk_mirror() {
    let (mut e, b, path, now) = rework_setup().await;
    e.conn.execute_batch("CREATE TRIGGER rework_receipt_fail BEFORE INSERT ON shadow_state WHEN NEW.key GLOB 'internal_exit_receipt_*' BEGIN SELECT RAISE(ABORT,'injected receipt failure'); END;").unwrap();
    e.evaluate_exits(&[taud01_pos("ETH", 1.)], &rework_mids(95.), now)
        .await
        .unwrap();
    assert_eq!(e.breaker.consecutive_losses, 1);
    assert!(e.breaker.execution_journal_pending);
    assert!(!e
        .breaker
        .check_and_update(&e.conn, 1000., now, true)
        .unwrap());
    assert_eq!(
        get_shadow_float(&e.conn, "consecutive_losses").unwrap_or(0.),
        0.
    );
    assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_some());
    e.conn
        .execute_batch("DROP TRIGGER rework_receipt_fail;")
        .unwrap();
    b.set_positions(vec![]);
    e.evaluate_exits_and_risk(now + chrono::Duration::seconds(1), true)
        .await
        .unwrap();
    assert_eq!(rework_count(&e), 1);
    assert_eq!(e.breaker.consecutive_losses, 1);
    assert!(!e.breaker.execution_journal_pending);
    rework_cleanup(e, path);
}
#[tokio::test]
async fn lifecycle_rework_two_pending_results_survive_restart_in_decision_order() {
    let (mut e, b, path, now) = rework_setup().await;
    let entered = (now - chrono::Duration::hours(4)).to_rfc3339();
    set_shadow_str(&e.conn, &k_entry_time("BTC"), &entered).unwrap();
    set_shadow_float(&e.conn, &k_entry_px("BTC"), 100.).unwrap();
    set_shadow_float(&e.conn, &k_entry_sz("BTC"), 1.).unwrap();
    e.conn.execute_batch("CREATE TRIGGER rework_trade_fail BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'injected trade failure'); END;").unwrap();
    let positions = vec![taud01_pos("ETH", 1.), taud01_pos("BTC", 1.)];
    let mids = HashMap::from([
        ("ETH".to_string(), Price::new(95.).unwrap()),
        ("BTC".to_string(), Price::new(105.).unwrap()),
    ]);
    e.evaluate_exits(&positions, &mids, now).await.unwrap();
    assert_eq!(e.pending_internal_exits.len(), 2);
    assert_eq!(
        e.breaker.consecutive_losses, 0,
        "loss then profit keeps the current policy"
    );
    assert_eq!(get_shadow_float(&e.conn, "consecutive_losses"), Some(0.));
    drop(e);
    b.set_positions(vec![]);
    let conn = db::open_db(&path).unwrap();
    conn.execute_batch("DROP TRIGGER rework_trade_fail;")
        .unwrap();
    let mut cfg = taud01_cfg();
    cfg.data_dir = path.parent().unwrap().to_path_buf();
    cfg.alpha_db_path = cfg.data_dir.join("no-alpha.db");
    let mut e = RealTradingEngine::new(
        Arc::new(b),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();
    e.evaluate_exits_and_risk(now + chrono::Duration::seconds(1), true)
        .await
        .unwrap();
    assert_eq!(rework_count(&e), 2);
    assert_eq!(e.breaker.consecutive_losses, 0);
    assert!(e.pending_internal_exits.is_empty());
    rework_cleanup(e, path);
}
#[tokio::test]
async fn lifecycle_rework_corrupt_durable_receipt_is_not_overwritten_from_memory() {
    let (mut e, _b, path, now) = rework_setup().await;
    e.conn.execute_batch("CREATE TRIGGER rework_trade_fail BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'injected trade failure'); END;").unwrap();
    e.evaluate_exits(&[taud01_pos("ETH", 1.)], &rework_mids(95.), now)
        .await
        .unwrap();
    let key = e.pending_internal_exits[0].key();
    set_shadow_str(&e.conn, &key, "corrupt").unwrap();
    assert!(e.flush_internal_exits().is_err());
    assert_eq!(get_shadow_str(&e.conn, &key).as_deref(), Some("corrupt"));
    assert_eq!(e.breaker.consecutive_losses, 1);
    assert_eq!(rework_count(&e), 0);
    assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_some());
    rework_cleanup(e, path);
}
#[tokio::test]
async fn lifecycle_rework_partial_receipt_recovers_without_false_external_reduction() {
    let (mut e, b, path, now) = rework_setup().await;
    set_shadow_str(
        &e.conn,
        &k_entry_time("ETH"),
        &(now - chrono::Duration::minutes(10)).to_rfc3339(),
    )
    .unwrap();
    let reply = b.clone();
    b.set_place_order_hook(move |i| {
        reply.queue_place_result(Ok(OrderExecutionResult {
            symbol: i.symbol.clone(),
            client_order_id: i.client_order_id,
            outcome: if matches!(i.kind, OrderKind::Trigger { .. }) {
                OrderOutcome::WaitingForTrigger
            } else {
                OrderOutcome::Filled {
                    oid: 1,
                    avg_px: "95".into(),
                    total_sz: "0.4".into(),
                }
            },
        }))
    });
    e.conn.execute_batch("CREATE TRIGGER rework_trade_fail BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'injected trade failure'); END;").unwrap();
    e.evaluate_exits(&[taud01_pos("ETH", 1.)], &rework_mids(95.), now)
        .await
        .unwrap();
    assert_eq!(e.cached_positions[0].size, 0.6);
    e.conn
        .execute_batch("DROP TRIGGER rework_trade_fail;")
        .unwrap();
    b.set_positions(vec![taud01_pos("ETH", 0.6)]);
    b.mids
        .lock()
        .unwrap()
        .insert("ETH".into(), Price::new(100.).unwrap());
    e.evaluate_exits_and_risk(now + chrono::Duration::seconds(1), true)
        .await
        .unwrap();
    assert!(
        !pending_external_exists(&e.conn).unwrap(),
        "a booked internal partial is not an unknown external reduction"
    );
    assert!(e.live_exchange_sls.contains("ETH"));
    assert_eq!(rework_count(&e), 1);
    assert_eq!(e.breaker.consecutive_losses, 1);
    assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_some());
    assert!(e.pending_internal_exits.is_empty());
    rework_cleanup(e, path);
}
#[tokio::test]
async fn lifecycle_rework_read_worker_is_bounded_and_cancelled_with_engine() {
    let (old, inner, path, _now) = rework_setup().await;
    drop(old);
    let b = ReworkSlowHistoryBroker {
        inner,
        entered: Default::default(),
        release: Default::default(),
    };
    let mut cfg = taud01_cfg();
    cfg.data_dir = path.parent().unwrap().to_path_buf();
    cfg.alpha_db_path = cfg.data_dir.join("no-alpha.db");
    let mut e = RealTradingEngine::new(
        Arc::new(b.clone()),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &cfg,
    )
    .await
    .unwrap();
    assert!(e.read_execution_history(10).await.is_err());
    let id = e.evidence_task.as_ref().unwrap().handle.id();
    assert!(e.read_execution_history(10).await.is_err());
    assert!(e.read_execution_history(20).await.is_err());
    assert_eq!(e.evidence_task.as_ref().unwrap().handle.id(), id);
    let abort = e.evidence_task.as_ref().unwrap().handle.abort_handle();
    drop(e);
    tokio::task::yield_now().await;
    assert!(abort.is_finished());
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn lifecycle_rework_valid_json_receipt_damage_blocks_restart_booking() {
    let (mut e, b, path, now) = rework_setup().await;
    e.conn.execute_batch("CREATE TRIGGER rework_trade_fail BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'injected trade failure'); END;").unwrap();
    e.evaluate_exits(&[taud01_pos("ETH", 1.)], &rework_mids(95.), now)
        .await
        .unwrap();
    let key = e.pending_internal_exits[0].key();
    let raw = get_shadow_str(&e.conn, &key).unwrap();
    let mut value: serde_json::Value = serde_json::from_str(&raw).unwrap();
    value["trade"]["exit_price"] = json!(96.);
    set_shadow_str(&e.conn, &key, &value.to_string()).unwrap();
    drop(e);
    b.set_positions(vec![]);
    let conn = db::open_db(&path).unwrap();
    conn.execute_batch("DROP TRIGGER rework_trade_fail;")
        .unwrap();
    let mut cfg = taud01_cfg();
    cfg.data_dir = path.parent().unwrap().to_path_buf();
    cfg.alpha_db_path = cfg.data_dir.join("no-alpha.db");
    let mut e = RealTradingEngine::new(
        Arc::new(b),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();
    assert!(e.flush_internal_exits().is_err());
    assert!(e
        .reconcile_external_reductions(&[], false, now)
        .await
        .is_err());
    assert!(e.reconcile_external_closes(&[], now).await.is_err());
    assert_eq!(rework_count(&e), 0);
    assert_eq!(e.breaker.consecutive_losses, 1);
    assert_eq!(get_shadow_str(&e.conn, &key).unwrap(), value.to_string());
    rework_cleanup(e, path);
}
