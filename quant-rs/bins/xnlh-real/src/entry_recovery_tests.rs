// Audit probes: call actual production engine. Only broker I/O is controlled.
#[derive(Clone)]
struct EntryRecoveryBroker {
    inner: AuditMockBroker,
    metas: Arc<std::sync::Mutex<HashMap<String, AssetMeta>>>,
    meta_calls: Arc<std::sync::atomic::AtomicUsize>,
    candle_calls: Arc<std::sync::atomic::AtomicUsize>,
    candle_failures: Arc<std::sync::atomic::AtomicUsize>,
    candles: Arc<std::sync::Mutex<Vec<Bar>>>,
    presend_failures: Arc<std::sync::atomic::AtomicUsize>,
}
impl hl_client::Broker for EntryRecoveryBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        self.inner.get_positions().await
    }
    async fn get_equity(&self) -> Result<hl_client::HlEquity> {
        self.inner.get_equity().await
    }
    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        self.inner.get_all_mids().await
    }
    async fn get_candles(&self, _s: &Symbol, _i: &str, _st: i64, _et: i64) -> Result<Vec<Bar>> {
        self.candle_calls.fetch_add(1, Ordering::SeqCst);
        if self
            .candle_failures
            .try_update(Ordering::SeqCst, Ordering::SeqCst, |n| n.checked_sub(1))
            .is_ok()
        {
            anyhow::bail!("audit: transient candle failure");
        }
        Ok(self.candles.lock().unwrap().clone())
    }
    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        self.meta_calls.fetch_add(1, Ordering::SeqCst);
        Ok(self.metas.lock().unwrap().clone())
    }
    async fn place_order(&self, i: OrderIntent) -> Result<OrderExecutionResult> {
        if self
            .presend_failures
            .try_update(Ordering::SeqCst, Ordering::SeqCst, |n| n.checked_sub(1))
            .is_ok()
        {
            return Err(hl_client::OrderNotSent("asset mapping unavailable".into()).into());
        }
        self.inner.place_order(i).await
    }
    async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
        self.inner.cancel_by_cloid(s, c).await
    }
    async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
        self.inner.cancel_by_oid(s, o).await
    }
    async fn get_open_orders(&self) -> Result<Vec<hl_client::HlOpenOrder>> {
        self.inner.get_open_orders().await
    }
    async fn query_order_by_cloid(
        &self,
        s: &Symbol,
        c: ClientOrderId,
        e: Option<hl_client::OrderQueryExpectation>,
    ) -> Result<OrderStatusQuery> {
        self.inner.query_order_by_cloid(s, c, e).await
    }
    async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
        self.inner.update_leverage(s, l, c).await
    }
    fn positions_degraded(&self) -> bool {
        self.inner.positions_degraded()
    }
}
type EntryRecoveryEngine = RealTradingEngine<
    EntryRecoveryBroker,
    signal_builder::BreakoutFactor,
    crate::pool::SqliteUniversePool,
>;
async fn entry_recovery_setup(
    missing_meta: bool,
) -> (
    EntryRecoveryEngine,
    EntryRecoveryBroker,
    std::path::PathBuf,
    DateTime<Utc>,
    Vec<Bar>,
) {
    let root = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../../scratch/entry-recovery-fixtures")
        .join(uuid::Uuid::new_v4().to_string()); // @contract-exempt:C-08 cfg(test)-only private fixture directory; never order or position identity
    std::fs::create_dir_all(&root).unwrap();
    let conn = db::open_db(&root.join("trading.db")).unwrap();
    conn.execute("INSERT INTO pool_symbols(symbol) VALUES ('AMD')", [])
        .unwrap();
    let day = Utc::now().format("%Y-%m-%d").to_string();
    set_shadow_str(
        &conn,
        "breadth_gate_state",
        &format!(r#"{{"state":"OFF","day":"{}"}}"#, day),
    )
    .unwrap();
    let now = Utc.with_ymd_and_hms(2026, 11, 5, 16, 0, 5).unwrap();
    let bars = entry_clock_bars("AMD", now.date_naive(), 14, 15, 1);
    assert_eq!(
        signal_builder::BreakoutFactor::default()
            .evaluate("AMD", &bars)
            .signal,
        1
    );
    let inner = AuditMockBroker::new();
    inner
        .mids
        .lock()
        .unwrap()
        .insert("AMD".into(), Price::new(103.0).unwrap());
    let broker = EntryRecoveryBroker {
        inner,
        metas: Arc::new(std::sync::Mutex::new(if missing_meta {
            HashMap::new()
        } else {
            HashMap::from([("AMD".into(), AssetMeta::new(2, 4, 10.0))])
        })),
        meta_calls: Default::default(),
        candle_calls: Default::default(),
        candle_failures: Default::default(),
        candles: Arc::new(std::sync::Mutex::new(bars.clone())),
        presend_failures: Default::default(),
    };
    let cfg = AppConfig {
        data_dir: root.clone(),
        alpha_db_path: root.join("alpha.db"),
        poll_interval_secs: 1,
        allow_default_pool: false,
        dry_run: false,
        allow_short: true,
    };
    let engine = RealTradingEngine::new(
        Arc::new(broker.clone()),
        signal_builder::BreakoutFactor::default(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();
    (engine, broker, root, now, bars)
}
async fn entry_recovery_eval(e: &mut EntryRecoveryEngine, now: DateTime<Utc>, bars: Vec<Bar>) {
    let mids = HashMap::from([("AMD".to_string(), Price::new(103.0).unwrap())]);
    e.evaluate_entries(
        &[],
        &mids,
        1000.0,
        now,
        &HashMap::from([("AMD".to_string(), bars)]),
        true,
        "",
        true,
        false,
    )
    .await
    .unwrap();
}
fn entry_recovery_count(e: &EntryRecoveryEngine) -> i64 {
    e.conn
        .query_row("SELECT COUNT(*) FROM signals", [], |r| r.get(0))
        .unwrap()
}
fn entry_recovery_cleanup(e: EntryRecoveryEngine, p: std::path::PathBuf) {
    drop(e);
    std::fs::remove_dir_all(p).unwrap();
}
#[tokio::test]
async fn entry_recovery_01_normal_real_breakout_places() {
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    entry_recovery_eval(&mut e, n, bars).await;
    assert_eq!(
        b.inner
            .placed_orders
            .lock()
            .unwrap()
            .iter()
            .filter(|o| !o.reduce_only)
            .count(),
        1
    );
    assert_eq!(entry_recovery_count(&e), 1);
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_02_unrelated_pending_close_does_not_block_entry() {
    // ENTRY-SCOPE: was "account block"; another symbol's pending close now pauses only it.
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    set_shadow_str(&e.conn, "external_close_pending_OTHER", "{}").unwrap();
    entry_recovery_eval(&mut e, n, bars).await;
    assert_eq!(entry_scope_entries(&b), 1);
    assert_eq!(entry_recovery_count(&e), 1);
    assert!(get_shadow_str(&e.conn, "external_close_pending_OTHER").is_some());
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_03_orphan_tracking_is_kept_and_blocks_only_its_symbol() {
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    set_shadow_str(&e.conn, &k_entry_time("OTHER"), "2026-10-01 12:00:00").unwrap();
    entry_recovery_eval(&mut e, n, bars).await;
    assert_eq!(entry_recovery_count(&e), 1);
    assert_eq!(entry_scope_entries(&b), 1);
    assert!(get_shadow_str(&e.conn, &k_entry_time("OTHER")).is_some());
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_04_repaired_scan_clears_global_scan_latch() {
    let (mut e, _b, p, n, _bars) = entry_recovery_setup(false).await;
    set_shadow_str(&e.conn, "entry_inflight_", "broken").unwrap();
    e.reconcile_inflight_entries_with_positions(&[], false, n)
        .await
        .unwrap();
    assert!(e.entries_blocked_due_to_db_corruption);
    e.conn
        .execute("DELETE FROM shadow_state WHERE key='entry_inflight_'", [])
        .unwrap();
    let scan = db::list_inflight_entries(&e.conn).unwrap();
    assert!(!scan.unidentifiable_corrupted);
    e.reconcile_inflight_entries_with_positions(&[], false, n)
        .await
        .unwrap();
    assert!(!e.entries_blocked_due_to_db_corruption);
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_05_missing_meta_recovers_without_pool_rotation() {
    let (mut e, b, p, n, _bars) = entry_recovery_setup(true).await;
    assert!(e.incomplete_symbols.contains("AMD"));
    b.metas
        .lock()
        .unwrap()
        .insert("AMD".into(), AssetMeta::new(2, 4, 10.0));
    e.sync_candles_and_evaluate_entries(n).await.unwrap();
    e.sync_candles_and_evaluate_entries(n).await.unwrap();
    assert!(b.meta_calls.load(Ordering::SeqCst) >= 2);
    assert!(!e.incomplete_symbols.contains("AMD"));
    assert!(entry_recovery_count(&e) > 0);
    e.refresh_asset_metas().await.unwrap();
    assert!(!e.incomplete_symbols.contains("AMD"));
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_06_refresh_installs_fetched_precision() {
    let (mut e, b, p, _n, _bars) = entry_recovery_setup(true).await;
    b.metas
        .lock()
        .unwrap()
        .insert("AMD".into(), AssetMeta::new(6, 1, 10.0));
    e.refresh_asset_metas().await.unwrap();
    assert!(!e.incomplete_symbols.contains("AMD"));
    assert_eq!(e.metas.get("AMD").unwrap().sz_decimals, 6);
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_07_transient_candle_failure_requests_retry() {
    let (mut e, b, p, n, _bars) = entry_recovery_setup(false).await;
    b.candle_failures.store(1, Ordering::SeqCst);
    let result = e.sync_candles_and_evaluate_entries(n).await;
    assert!(result.is_ok());
    assert_eq!(entry_recovery_count(&e), 1);
    assert!(get_shadow_str(&e.conn, "entry_cycle_status")
        .unwrap()
        .contains("retry_pending"));
    assert!(b.inner.placed_orders.lock().unwrap().is_empty());
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_09_canonical_bar_drives_signal_and_entry_clock() {
    let (mut e, b, p, n, mut bars) = entry_recovery_setup(false).await;
    bars.push(bars[0].clone());
    let fact = e.factor.evaluate("AMD", &bars);
    assert_eq!(fact.signal, 0); // Result maps to original input order; raw .last() is stale.
    entry_recovery_eval(&mut e, n, bars).await;
    assert!(b
        .inner
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .any(|o| !o.reduce_only));
    let status: String = e
        .conn
        .query_row("SELECT status FROM signals LIMIT 1", [], |r| r.get(0))
        .unwrap();
    assert_eq!(status, "EXECUTED");
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_10_individual_guards_use_real_entry_pipeline() {
    for case in [
        "gate",
        "breaker",
        "capacity",
        "degraded",
        "holding",
        "pending",
        "weekend",
        "eod",
        "daily",
        "continuation",
        "stale",
        "missing_mid",
        "small_qty",
        "min_cost",
        "gap",
        "intent_write",
    ] {
        let (mut e, b, p, mut n, mut bars) = entry_recovery_setup(false).await;
        let mut gate = true;
        let mut breaker = true;
        let mut capacity = false;
        let mut mids = HashMap::from([("AMD".to_string(), Price::new(103.0).unwrap())]);
        let mut positions = Vec::new();
        match case {
            "gate"=>gate=false,"breaker"=>breaker=false,"capacity"=>capacity=true,
            "degraded"=>b.inner.set_degraded(true),
            "holding"=>positions.push(taud01_pos("AMD",1.0)),
            "pending"=>{e.in_flight_entries.insert("AMD".into());},
            "weekend"=>{n=Utc.with_ymd_and_hms(2026,11,7,16,0,5).unwrap();bars=entry_clock_bars("AMD",n.date_naive(),14,15,1);},
            "eod"=>n=Utc.with_ymd_and_hms(2026,11,5,21,0,5).unwrap(),
            "daily"=>set_shadow_str(&e.conn,&k_last_signal_hour("AMD"),"2026-11-05-d").unwrap(),
            "continuation"=>{let mut next=bars.last().unwrap().clone();next.timestamp+=chrono::Duration::hours(1);bars.push(next);n+=chrono::Duration::hours(1);},
            "stale"=>n+=chrono::Duration::hours(1),
            "missing_mid"=>mids.clear(),
            "gap"=>{mids.insert("AMD".into(),Price::new(97.0).unwrap());},
            "intent_write"=>e.conn.execute_batch("CREATE TRIGGER stop_entry BEFORE INSERT ON shadow_state BEGIN SELECT RAISE(ABORT,'audit write unavailable'); END;").unwrap(),
            _=>{}
        }
        let equity = match case {
            "small_qty" => 0.01,
            "min_cost" => 10.0,
            _ => 1000.0,
        };
        e.evaluate_entries(
            &positions,
            &mids,
            equity,
            n,
            &HashMap::from([("AMD".into(), bars)]),
            gate,
            "audit breadth closed",
            breaker,
            capacity,
        )
        .await
        .unwrap();
        assert!(
            !b.inner
                .placed_orders
                .lock()
                .unwrap()
                .iter()
                .any(|o| !o.reduce_only),
            "{case} must block entry"
        );
        let rows = entry_recovery_count(&e);
        assert_eq!(rows, 1, "{case}: signal record count");
        entry_recovery_cleanup(e, p);
    }
}
#[tokio::test]
async fn entry_recovery_11_scan_error_clears_after_authoritative_recovery() {
    let (mut e, _b, p, n, _bars) = entry_recovery_setup(false).await;
    e.conn
        .execute_batch("ALTER TABLE shadow_state RENAME TO temporarily_unavailable")
        .unwrap();
    assert!(e
        .reconcile_inflight_entries_with_positions(&[], false, n)
        .await
        .is_err());
    assert!(e.entries_blocked_due_to_db_corruption);
    e.conn
        .execute_batch("ALTER TABLE temporarily_unavailable RENAME TO shadow_state")
        .unwrap();
    assert!(db::list_inflight_entries(&e.conn)
        .unwrap()
        .valid_entries
        .is_empty());
    e.reconcile_inflight_entries_with_positions(&[], false, n)
        .await
        .unwrap();
    assert!(!e.entries_blocked_due_to_db_corruption);
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_13_proven_presend_failure_releases_only_its_intent() {
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    b.presend_failures.store(1, Ordering::SeqCst);
    entry_recovery_eval(&mut e, n, bars).await;
    let status: String = e
        .conn
        .query_row("SELECT status FROM signals LIMIT 1", [], |r| r.get(0))
        .unwrap();
    assert_eq!(status, "FAILED");
    assert!(!e.in_flight_entries.contains("AMD"));
    e.reconcile_inflight_entries_with_positions(&[], false, n + chrono::Duration::minutes(1))
        .await
        .unwrap();
    e.reconcile_inflight_entries_with_positions(&[], false, n + chrono::Duration::hours(1))
        .await
        .unwrap();
    assert!(!e.in_flight_entries.contains("AMD"));
    assert!(db::get_inflight_entry(&e.conn, "AMD").unwrap().is_none());
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_retry_uses_production_scheduler_and_places_once() {
    let (mut e, b, p, n, _bars) = entry_recovery_setup(false).await;
    b.candle_failures.store(1, Ordering::SeqCst);
    let first = e.sync_candles_and_evaluate_entries(n).await.unwrap();
    assert_eq!(first, EntryCycleOutcome::RetryPending);
    let at = Instant::now();
    let mut schedule = crate::HourlyEntrySchedule::after_boot(n, at, Some(first));
    assert!(schedule.due(
        n + chrono::Duration::seconds(15),
        at + Duration::from_secs(15)
    ));
    let next = e
        .sync_candles_and_evaluate_entries(n + chrono::Duration::seconds(15))
        .await
        .unwrap();
    assert_eq!(next, EntryCycleOutcome::Complete);
    schedule.observe(n, at + Duration::from_secs(15), Some(next));
    assert!(!schedule.due(
        n + chrono::Duration::seconds(30),
        at + Duration::from_secs(30)
    ));
    assert_eq!(
        b.inner
            .placed_orders
            .lock()
            .unwrap()
            .iter()
            .filter(|o| !o.reduce_only)
            .count(),
        1
    );
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_transport_unknown_retains_durable_intent() {
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    b.inner
        .queue_place_result(Err(anyhow::anyhow!("transport lost after send")));
    entry_recovery_eval(&mut e, n, bars).await;
    assert!(e.in_flight_entries.contains("AMD"));
    e.reconcile_inflight_entries_with_positions(&[], false, n + chrono::Duration::hours(1))
        .await
        .unwrap();
    assert!(db::get_inflight_entry(&e.conn, "AMD").unwrap().is_some());
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_deadline_checked_again_after_network_time() {
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    e.entry_cycle_started = Some(Instant::now() - Duration::from_secs(15 * 60));
    entry_recovery_eval(&mut e, n, bars).await;
    assert!(!b
        .inner
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .any(|o| !o.reduce_only));
    assert!(db::list_inflight_entries(&e.conn)
        .unwrap()
        .valid_entries
        .is_empty());
    assert_eq!(e.entry_cycle_outcome, EntryCycleOutcome::Expired);
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_notsent_cleanup_retries_without_forgetting_its_proof() {
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    e.conn.execute_batch("CREATE TRIGGER fail_no_entry_delete BEFORE DELETE ON shadow_state WHEN OLD.key LIKE 'entry_inflight_%' BEGIN SELECT RAISE(ABORT,'temporary cleanup failure'); END;").unwrap();
    b.presend_failures.store(1, Ordering::SeqCst);
    entry_recovery_eval(&mut e, n, bars).await;
    assert!(e.in_flight_entries.contains("AMD"));
    assert!(db::get_inflight_entry(&e.conn, "AMD").unwrap().is_some());
    assert!(b.inner.placed_orders.lock().unwrap().is_empty());
    e.conn
        .execute_batch("DROP TRIGGER fail_no_entry_delete")
        .unwrap();
    e.reconcile_inflight_entries_with_positions(&[], false, n)
        .await
        .unwrap();
    assert!(!e.in_flight_entries.contains("AMD"));
    assert!(db::get_inflight_entry(&e.conn, "AMD").unwrap().is_none());
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_notsent_cleanup_cannot_delete_a_replacement_intent() {
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    e.conn.execute_batch("CREATE TRIGGER fail_no_entry_delete BEFORE DELETE ON shadow_state WHEN OLD.key LIKE 'entry_inflight_%' BEGIN SELECT RAISE(ABORT,'temporary cleanup failure'); END;").unwrap();
    b.presend_failures.store(1, Ordering::SeqCst);
    entry_recovery_eval(&mut e, n, bars).await;
    let old = db::get_inflight_entry(&e.conn, "AMD").unwrap().unwrap();
    let mut replacement = old.clone();
    replacement.cloid_hex = ClientOrderId::from_raw(999).to_hex();
    db::record_entry_intent(&e.conn, &replacement).unwrap();
    e.conn
        .execute_batch("DROP TRIGGER fail_no_entry_delete")
        .unwrap();
    assert!(!db::delete_inflight_entry_if_cloid(&e.conn, "AMD", &old.cloid_hex).unwrap());
    e.reconcile_inflight_entries_with_positions(&[], false, n)
        .await
        .unwrap();
    assert_eq!(
        db::get_inflight_entry(&e.conn, "AMD")
            .unwrap()
            .unwrap()
            .cloid_hex,
        replacement.cloid_hex
    );
    assert!(e.in_flight_entries.contains("AMD"));
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_metadata_retries_are_throttled_then_recover() {
    let (mut e, b, p, n, _bars) = entry_recovery_setup(true).await;
    assert_eq!(
        e.sync_candles_and_evaluate_entries(n).await.unwrap(),
        EntryCycleOutcome::RetryPending
    );
    let count = b.meta_calls.load(Ordering::SeqCst);
    e.sync_candles_and_evaluate_entries(n).await.unwrap();
    assert_eq!(b.meta_calls.load(Ordering::SeqCst), count);
    b.metas
        .lock()
        .unwrap()
        .insert("AMD".into(), AssetMeta::new(2, 4, 10.0));
    e.last_meta_refresh = Some(Instant::now() - Duration::from_secs(META_RETRY_SECS));
    assert_eq!(
        e.sync_candles_and_evaluate_entries(n + chrono::Duration::seconds(30))
            .await
            .unwrap(),
        EntryCycleOutcome::Complete
    );
    assert!(b
        .inner
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .any(|o| !o.reduce_only));
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_missing_input_is_not_reported_as_a_flat_model_signal() {
    let (mut e, b, p, n, _bars) = entry_recovery_setup(false).await;
    b.candle_failures.store(1, Ordering::SeqCst);
    e.sync_candles_and_evaluate_entries(n).await.unwrap();
    let (direction, status, reason): (String, String, String) = e
        .conn
        .query_row(
            "SELECT direction,status,reason FROM signals ORDER BY rowid DESC LIMIT 1",
            [],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
        )
        .unwrap();
    assert_eq!(direction, "UNAVAILABLE");
    assert_eq!(status, "BLOCKED");
    assert!(!reason.contains("bar=unavailable"));
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn entry_recovery_expiry_preserves_original_failure_and_attempt_time() {
    // ENTRY-SCOPE: an unattributable record is still an account-level block.
    let (mut e, _b, p, n, bars) = entry_recovery_setup(false).await;
    set_shadow_str(&e.conn, "internal_exit_receipt_broken", "not-json").unwrap();
    entry_recovery_eval(&mut e, n, bars).await;
    let first: serde_json::Value =
        serde_json::from_str(&get_shadow_str(&e.conn, "entry_cycle_status").unwrap()).unwrap();
    e.report_entry_window_expired(n + chrono::Duration::minutes(15));
    let expired: serde_json::Value =
        serde_json::from_str(&get_shadow_str(&e.conn, "entry_cycle_status").unwrap()).unwrap();
    assert_eq!(expired["phase"], "expired");
    assert_eq!(expired["global_reason"], first["global_reason"]);
    assert_eq!(expired["attempted_at"], first["attempted_at"]);
    assert!(expired["tracking_keys"]
        .as_array()
        .unwrap()
        .iter()
        .any(|k| k == "internal_exit_receipt_broken"));
    entry_recovery_cleanup(e, p);
}

#[tokio::test]
async fn data_clock_forming_bar_does_not_hide_a_valid_closed_breakout() {
    let (mut e, b, p, n, mut bars) = entry_recovery_setup(false).await;
    let mut forming = bars.last().unwrap().clone();
    forming.timestamp = n.date_naive().and_hms_opt(16, 0, 0).unwrap().and_utc();
    bars.push(forming);
    entry_recovery_eval(&mut e, n, bars).await;
    assert_eq!(
        b.inner
            .placed_orders
            .lock()
            .unwrap()
            .iter()
            .filter(|i| !i.reduce_only)
            .count(),
        1,
        "the valid just-closed breakout must survive a later forming bar"
    );
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn data_clock_invalid_or_foreign_bars_never_create_an_order() {
    for foreign in [false, true] {
        let (mut e, b, p, n, mut bars) = entry_recovery_setup(false).await;
        let latest = bars.last_mut().unwrap();
        if foreign {
            latest.symbol = "ETH".into()
        } else {
            latest.volume = -1.;
        }
        entry_recovery_eval(&mut e, n, bars).await;
        assert!(
            b.inner.placed_orders.lock().unwrap().is_empty(),
            "foreign={foreign}"
        );
        entry_recovery_cleanup(e, p);
    }
}
#[tokio::test]
async fn data_clock_forming_data_cannot_pollute_the_alpha_database() {
    let (mut e, b, p, n, mut bars) = entry_recovery_setup(false).await;
    let mut forming = bars.last().unwrap().clone();
    forming.timestamp = n.date_naive().and_hms_opt(16, 0, 0).unwrap().and_utc();
    bars.push(forming);
    *b.candles.lock().unwrap() = bars;
    e.sync_candles_and_evaluate_entries(n).await.unwrap();
    let alpha = Connection::open(&e.alpha_db_path).unwrap();
    let max: String = alpha
        .query_row("SELECT MAX(ts) FROM ohlcv_1h", [], |row| row.get(0))
        .unwrap();
    assert_eq!(max, "2026-11-05 15:00:00");
    assert_eq!(
        b.inner
            .placed_orders
            .lock()
            .unwrap()
            .iter()
            .filter(|i| !i.reduce_only)
            .count(),
        1
    );
    drop(alpha);
    entry_recovery_cleanup(e, p);
}

#[tokio::test]
async fn data_clock_closed_boundary_and_last_valid_duplicate() {
    let (e, _b, p, n, bars) = entry_recovery_setup(false).await;
    let bar = bars.last().unwrap().clone();
    let close = bar.timestamp + chrono::Duration::hours(1);
    assert!(closed_signal_bars(
        "AMD",
        std::slice::from_ref(&bar),
        close - chrono::Duration::nanoseconds(1)
    )
    .is_empty());
    assert_eq!(
        closed_signal_bars("AMD", std::slice::from_ref(&bar), close).len(),
        1
    );
    let mut zero_volume = bar.clone();
    zero_volume.volume = 0.;
    let mut bad = bar.clone();
    bad.high = f64::NAN;
    assert_eq!(
        closed_signal_bars("AMD", &[bar, zero_volume, bad], n)[0].volume,
        0.
    );
    entry_recovery_cleanup(e, p);
}
#[tokio::test]
async fn data_clock_close_without_anchor_is_kept_aside_and_stops_nobody() {
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    set_shadow_str(&e.conn, &k_entry_time("GHOST"), "2026-10-01 12:00:00").unwrap();
    e.reconcile_external_closes(&[], n).await.unwrap();
    // It can never be booked, and left in place it stopped discovery for every other symbol.
    assert!(!pending_external_exists(&e.conn).unwrap());
    assert!(get_shadow_str(&e.conn, &k_entry_time("GHOST")).is_none());
    let kept: String = e
        .conn
        .query_row(
            "SELECT value FROM shadow_state WHERE key GLOB 'unbooked_close_GHOST_*'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert!(kept.contains("anchor unavailable"));
    e.reconcile_external_closes(&[], n).await.unwrap();
    entry_recovery_eval(&mut e, n, bars).await;
    assert_eq!(entry_scope_entries(&b), 1);
    entry_recovery_cleanup(e, p);
}

// T-FIX-20261105-ENTRY-SCOPE: unresolved evidence of one symbol blocks only that symbol.
// 2026-11-04: an NBIS reduction quarantine froze every entry for 14h and KORU's valid
// breakout was skipped. Account-wide stops stay reserved for account-level facts.
fn entry_scope_entries(b: &EntryRecoveryBroker) -> usize {
    b.inner
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .filter(|o| !o.reduce_only)
        .count()
}
fn entry_scope_signal(e: &EntryRecoveryEngine, sym: &str) -> (String, String) {
    e.conn
        .query_row(
            "SELECT status, reason FROM signals WHERE symbol=?1 ORDER BY rowid DESC LIMIT 1",
            [sym],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )
        .unwrap()
}
fn entry_scope_quarantine(e: &mut EntryRecoveryEngine, sym: &str, now: DateTime<Utc>) {
    let cursor = ReductionCursor {
        anchor: PendingExternalClose {
            symbol: Symbol::new(sym),
            entry_time: now - chrono::Duration::hours(1),
            detected_at: now,
            direction: -1,
            quantity: Quantity::new(2.17).unwrap(),
            entry_price: Price::new(100.0).unwrap(),
            stop_reference: None,
            last_query: None,
            risk_streak_before: e.breaker.consecutive_losses,
            risk_row_before: 0,
            risk_anchor_id: None,
        },
        remaining: 2.17,
        internal: vec![],
        booked: vec![],
        quarantined: true,
    };
    save_reduction(&e.conn, &cursor).unwrap();
    e.external_reductions.insert(sym.into(), cursor);
    e.external_closes_unknown = true;
}

#[tokio::test]
async fn entry_scope_01_quarantined_symbol_does_not_freeze_other_breakouts() {
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    entry_scope_quarantine(&mut e, "NBIS", n);
    e.active_pool.push("NBIS".into());
    entry_recovery_eval(&mut e, n, bars).await;
    assert_eq!(entry_scope_entries(&b), 1, "AMD's valid breakout must still be placed");
    assert!(e.entry_global_block.is_none());
    let (status, reason) = entry_scope_signal(&e, "NBIS");
    assert_eq!(status, "BLOCKED");
    assert!(reason.contains("仅此标的"), "{reason}");
    // The quarantine itself is untouched: only its blast radius changed.
    assert!(load_reductions(&e.conn).unwrap()[0].quarantined);
    entry_recovery_cleanup(e, p);
}

#[tokio::test]
async fn entry_scope_02_unbooked_closes_count_as_losses() {
    // 4 booked losses + 1 unbooked close = 5 < 6: entries continue.
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    e.breaker.consecutive_losses = 4;
    set_shadow_str(&e.conn, &k_entry_time("OTHER"), "2026-10-01 12:00:00").unwrap();
    entry_recovery_eval(&mut e, n, bars.clone()).await;
    assert_eq!(entry_scope_entries(&b), 1);
    entry_recovery_cleanup(e, p);

    // 5 booked losses + 1 unbooked close = 6: treated as the consecutive-loss limit.
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    e.breaker.consecutive_losses = 5;
    set_shadow_str(&e.conn, &k_entry_time("OTHER"), "2026-10-01 12:00:00").unwrap();
    entry_recovery_eval(&mut e, n, bars.clone()).await;
    assert_eq!(entry_scope_entries(&b), 0);
    let reason = e.entry_global_block.clone().unwrap();
    assert!(reason.contains("连亏"), "{reason}");
    // Counting is a check only: nothing is persisted and the breaker is not latched.
    assert_eq!(e.breaker.consecutive_losses, 5);
    assert!(matches!(e.breaker.state, crate::breaker::BreakerState::Normal));
    // Resolution as a win removes the provisional loss and entries resume.
    e.conn
        .execute("DELETE FROM shadow_state WHERE key=?1", [k_entry_time("OTHER")])
        .unwrap();
    entry_recovery_eval(&mut e, n, bars).await;
    assert_eq!(entry_scope_entries(&b), 1);
    entry_recovery_cleanup(e, p);
}

#[tokio::test]
async fn entry_scope_03_unattributable_record_still_blocks_account() {
    let (mut e, b, p, n, bars) = entry_recovery_setup(false).await;
    set_shadow_str(&e.conn, "internal_exit_receipt_broken", "not-json").unwrap();
    entry_recovery_eval(&mut e, n, bars.clone()).await;
    assert_eq!(entry_scope_entries(&b), 0);
    assert!(e.entry_global_block.is_some());
    e.conn
        .execute(
            "DELETE FROM shadow_state WHERE key='internal_exit_receipt_broken'",
            [],
        )
        .unwrap();
    entry_recovery_eval(&mut e, n, bars).await;
    assert_eq!(entry_scope_entries(&b), 1);
    entry_recovery_cleanup(e, p);
}
