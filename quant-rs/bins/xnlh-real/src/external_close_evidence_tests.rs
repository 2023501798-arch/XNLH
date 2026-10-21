// Real engine/SQLite regression coverage for EF-01; only the exchange boundary is mocked.
#[derive(Clone)]
struct EfBroker {
    inner: AuditMockBroker,
    history: Arc<std::sync::Mutex<Result<Vec<hl_client::HlFill>>>>,
}
impl hl_client::Broker for EfBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        self.inner.get_positions().await
    }
    async fn get_equity(&self) -> Result<hl_client::HlEquity> {
        self.inner.get_equity().await
    }
    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        self.inner.get_all_mids().await
    }
    async fn get_candles(&self, s: &Symbol, i: &str, st: i64, et: i64) -> Result<Vec<Bar>> {
        self.inner.get_candles(s, i, st, et).await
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
    async fn get_my_trades(&self, _since: Option<i64>) -> Result<Vec<hl_client::HlFill>> {
        self.history
            .lock()
            .unwrap()
            .as_ref()
            .map(Clone::clone)
            .map_err(|e| anyhow::anyhow!("{}", e))
    }
    fn positions_degraded(&self) -> bool {
        self.inner.positions_degraded()
    }
    async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
        self.inner.update_leverage(s, l, c).await
    }
}
type EfEngine =
    RealTradingEngine<EfBroker, signal_builder::BreakoutFactor, crate::pool::SqliteUniversePool>;
async fn ef_engine(
    stop: Option<f64>,
    side: f64,
) -> (EfEngine, EfBroker, std::path::PathBuf, DateTime<Utc>) {
    let path = taud01_db();
    let now = Utc::now();
    let conn = db::open_db(&path).unwrap();
    let b = EfBroker {
        inner: AuditMockBroker::new(),
        history: Arc::new(std::sync::Mutex::new(Err(anyhow::anyhow!(
            "history unknown"
        )))),
    };
    let mut e = RealTradingEngine::new(
        Arc::new(b.clone()),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        conn,
        &taud01_cfg(),
    )
    .await
    .unwrap();
    e.breaker = BreakerMonitor::load_or_init(&e.conn, 1000.0, true, None).unwrap();
    for _ in 0..5 {
        e.breaker.record_trade_result(&e.conn, -1.0).unwrap();
    }
    let t = (now - chrono::Duration::minutes(10))
        .format("%Y-%m-%d %H:%M:%S")
        .to_string();
    set_shadow_str(&e.conn, &k_entry_time("ETH"), &t).unwrap();
    set_shadow_float(&e.conn, &k_entry_px("ETH"), 100.0).unwrap();
    set_shadow_float(&e.conn, &k_entry_sz("ETH"), 1.0).unwrap();
    e.cached_positions = vec![taud01_pos("ETH", side)];
    db::insert_position_snapshots(
        &e.conn,
        &[db::PositionSnapshot {
            ts: t,
            symbol: "ETH".into(),
            size: side,
            entry_price: 100.0,
            mark_price: 100.0,
            notional: 100.0,
            notional_pct: 0.1,
            equity: 1000.0,
        }],
    )
    .unwrap();
    if let Some(px) = stop {
        set_shadow_float(&e.conn, &k_sl_px("ETH"), px).unwrap();
        set_shadow_str(
            &e.conn,
            &k_sl_cloid("ETH"),
            &ClientOrderId::from_raw(701).to_hex(),
        )
        .unwrap();
    }
    (e, b, path, now)
}
fn ef_summary(now: DateTime<Utc>, price: f64, size: f64) -> hl_client::OrderFillSummary {
    hl_client::OrderFillSummary {
        total_sz: size,
        avg_px: price,
        first_fill_time_ms: Some((now - chrono::Duration::seconds(2)).timestamp_millis()),
        last_fill_time_ms: Some((now - chrono::Duration::seconds(1)).timestamp_millis()),
        fill_count: 1,
    }
}
fn ef_fill(
    now: DateTime<Utc>,
    opening: bool,
    side: f64,
    price: f64,
    qty: f64,
    tid: u64,
) -> hl_client::HlFill {
    hl_client::HlFill {
        symbol: Symbol::new("ETH"),
        side: if (side > 0.0) == opening {
            "buy"
        } else {
            "sell"
        }
        .into(),
        px: price,
        sz: qty,
        time_ms: if opening {
            (now - chrono::Duration::minutes(10)).timestamp_millis()
        } else {
            (now - chrono::Duration::seconds(1)).timestamp_millis()
        },
        fee: 0.01,
        closed_pnl: 0.0,
        dir: match (side > 0.0, opening) {
            (true, true) => "Open Long",
            (true, false) => "Close Long",
            (false, true) => "Open Short",
            (false, false) => "Close Short",
        }
        .into(),
        oid: if opening { 1 } else { 2 },
        tid,
        cloid: None,
    }
}
#[tokio::test]
async fn test_ef_unknown_keeps_streak_and_no_fake_trade() {
    for sl in [Some(97.0), Some(103.0), None] {
        let (mut e, _b, path, now) = ef_engine(sl, 1.0).await;
        e.reconcile_external_closes(&[], now).await.unwrap();
        assert_eq!(
            e.breaker.consecutive_losses, 5,
            "unknown execution must not modify streak"
        );
        assert_eq!(
            e.conn
                .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            0
        );
        assert!(
            e.conn
                .query_row(
                    "SELECT COUNT(*) FROM shadow_state WHERE key GLOB 'external_close_pending_*'",
                    [],
                    |r| r.get::<_, i64>(0)
                )
                .unwrap()
                > 0
        );
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_ef_stop_uses_confirmed_fill_not_trigger_and_is_idempotent() {
    let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
    b.inner.set_order_status(
        &ClientOrderId::from_raw(701).to_hex(),
        Ok(OrderStatusQuery::Filled {
            oid: 99,
            fills: ef_summary(now, 91.0, 1.0),
        }),
    );
    e.reconcile_external_closes(&[], now).await.unwrap();
    let px: f64 = e
        .conn
        .query_row("SELECT exit_price FROM trades", [], |r| r.get(0))
        .unwrap();
    assert_eq!(px, 91.0);
    assert_eq!(e.breaker.consecutive_losses, 6);
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(
        e.conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        1
    );
    assert_eq!(e.breaker.consecutive_losses, 6);
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_ef_manual_no_cloid_binds_complete_actual_cycle() {
    for side in [1.0, -1.0] {
        let (mut e, b, path, now) = ef_engine(None, side).await;
        *b.history.lock().unwrap() = Ok(vec![
            ef_fill(now, true, side, 100.0, 1.0, 1),
            ef_fill(
                now,
                false,
                side,
                if side > 0.0 { 104.0 } else { 96.0 },
                1.0,
                2,
            ),
        ]);
        e.reconcile_external_closes(&[], now).await.unwrap();
        let (pnl, reason): (f64, String) = e
            .conn
            .query_row("SELECT pnl,reason FROM trades", [], |r| {
                Ok((r.get(0)?, r.get(1)?))
            })
            .unwrap();
        assert!(pnl > 0.0);
        assert!(!reason.contains("estimated:"));
        assert_eq!(e.breaker.consecutive_losses, 0);
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}

#[tokio::test]
async fn test_ef_restart_resumes_cursor_with_original_stop_and_anchor() {
    let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
    e.reconcile_external_closes(&[], now).await.unwrap();
    let raw = get_shadow_str(&e.conn, "external_close_pending_ETH").unwrap();
    assert!(
        get_shadow_str(&e.conn, &k_sl_cloid("ETH")).is_none(),
        "owned orphan SL cleaned independently of accounting"
    );
    drop(e);
    let mut e = RealTradingEngine::new(
        Arc::new(b.clone()),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();
    b.inner.set_order_status(
        &ClientOrderId::from_raw(701).to_hex(),
        Ok(OrderStatusQuery::Filled {
            oid: 99,
            fills: ef_summary(now, 94.0, 1.0),
        }),
    );
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(e.breaker.consecutive_losses, 6);
    let px: f64 = e
        .conn
        .query_row("SELECT exit_price FROM trades", [], |r| r.get(0))
        .unwrap();
    assert_eq!(px, 94.0);
    assert!(get_shadow_str(&e.conn, "external_close_pending_ETH").is_none());
    assert!(raw.contains(&ClientOrderId::from_raw(701).to_hex()));
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_ef_invalid_or_incomplete_facts_remain_unknown() {
    for case in 0..8 {
        let (mut e, b, path, now) = ef_engine(None, 1.0).await;
        let open = ef_fill(now, true, 1.0, 100.0, 1.0, 1);
        let mut close = ef_fill(now, false, 1.0, 103.0, 1.0, 2);
        let fills = match case {
            0 => {
                close.sz = 0.5;
                vec![open, close]
            }
            1 => {
                close.side = "buy".into();
                vec![open, close]
            }
            2 => {
                close.dir = "Long > Short".into();
                vec![open, close]
            }
            3 => {
                close.px = f64::NAN;
                vec![open, close]
            }
            4 => {
                close.time_ms = (now + chrono::Duration::seconds(3)).timestamp_millis();
                vec![open, close]
            }
            5 => {
                let mut conflict = close.clone();
                conflict.px = 99.0;
                vec![open, close, conflict]
            }
            6 => {
                close.time_ms = open.time_ms;
                vec![open, close]
            }
            _ => vec![close],
        };
        *b.history.lock().unwrap() = Ok(fills);
        e.reconcile_external_closes(&[], now).await.unwrap();
        assert_eq!(e.breaker.consecutive_losses, 5, "case {}", case);
        assert_eq!(
            e.conn
                .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            0,
            "case {}",
            case
        );
        assert!(pending_external_exists(&e.conn).unwrap());
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_ef_duplicate_fills_do_not_double_quantity() {
    let (mut e, b, path, now) = ef_engine(None, 1.0).await;
    let open = ef_fill(now, true, 1.0, 100.0, 1.0, 1);
    let close = ef_fill(now, false, 1.0, 104.0, 1.0, 2);
    *b.history.lock().unwrap() = Ok(vec![open.clone(), close.clone(), open, close]);
    e.reconcile_external_closes(&[], now).await.unwrap();
    assert_eq!(e.breaker.consecutive_losses, 0);
    assert_eq!(
        e.conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        1
    );
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_ef_database_abort_retains_cursor_and_does_not_change_memory_risk() {
    let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
    b.inner.set_order_status(
        &ClientOrderId::from_raw(701).to_hex(),
        Ok(OrderStatusQuery::Filled {
            oid: 99,
            fills: ef_summary(now, 93.0, 1.0),
        }),
    );
    e.conn.execute_batch("CREATE TRIGGER reject_external BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'private failure'); END;").unwrap();
    e.reconcile_external_closes(&[], now).await.unwrap();
    assert_eq!(e.breaker.consecutive_losses, 5);
    assert_eq!(get_shadow_str(&e.conn, "consecutive_losses").unwrap(), "5");
    assert!(pending_external_exists(&e.conn).unwrap());
    assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_some());
    e.conn
        .execute_batch("DROP TRIGGER reject_external;")
        .unwrap();
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(e.breaker.consecutive_losses, 6);
    assert!(!pending_external_exists(&e.conn).unwrap());
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_ef_unknown_does_not_prevent_other_position_exit() {
    let (mut e, b, path, now) = ef_engine(None, 1.0).await;
    let btc = taud01_pos("BTC", 1.0);
    b.inner.set_positions(vec![btc]);
    b.inner
        .mids
        .lock()
        .unwrap()
        .insert("BTC".into(), Price::new(100.0).unwrap());
    set_shadow_str(
        &e.conn,
        &k_entry_time("BTC"),
        &(now - chrono::Duration::hours(4))
            .format("%Y-%m-%d %H:%M:%S")
            .to_string(),
    )
    .unwrap();
    set_shadow_float(&e.conn, &k_entry_px("BTC"), 100.0).unwrap();
    e.evaluate_exits_and_risk(now, true).await.unwrap();
    assert!(b
        .inner
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .any(|x| x.symbol.as_str() == "BTC" && x.reduce_only));
    assert_eq!(
        e.conn
            .query_row("SELECT COUNT(*) FROM trades WHERE symbol='ETH'", [], |r| {
                r.get::<_, i64>(0)
            })
            .unwrap(),
        0
    );
    assert!(pending_external_exists(&e.conn).unwrap());
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_ef_pending_blocks_real_entry_with_positive_control() {
    let (mut e, b, path, now) = ef_engine(None, 1.0).await;
    e.reconcile_external_closes(&[], now).await.unwrap();
    let at = Utc.with_ymd_and_hms(2026, 10, 21, 15, 0, 0).unwrap();
    e.active_pool = vec!["XYZ-ARM".into()];
    e.incomplete_symbols.clear();
    e.metas.insert("XYZ-ARM".into(), AssetMeta::new(2, 4, 10.0));
    let bars = taud01_bars("XYZ-ARM", at);
    assert_ne!(e.factor.evaluate("XYZ-ARM", &bars).signal, 0);
    let bars = HashMap::from([("XYZ-ARM".into(), bars)]);
    let mids = HashMap::from([("XYZ-ARM".into(), Price::new(200.0).unwrap())]);
    e.evaluate_entries(&[], &mids, 1000.0, at, &bars, true, "ALLOWED", true, false)
        .await
        .unwrap();
    assert!(b
        .inner
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .all(|x| x.reduce_only));
    // A fresh instance must also see the durable pending state before a risk cycle.
    drop(e);
    let mut e = RealTradingEngine::new(
        Arc::new(b.clone()),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();
    e.active_pool = vec!["XYZ-ARM".into()];
    e.incomplete_symbols.clear();
    e.metas.insert("XYZ-ARM".into(), AssetMeta::new(2, 4, 10.0));
    e.evaluate_entries(&[], &mids, 1000.0, at, &bars, true, "ALLOWED", true, false)
        .await
        .unwrap();
    assert!(b
        .inner
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .all(|x| x.reduce_only));
    e.conn
        .execute(
            "DELETE FROM shadow_state WHERE key GLOB 'external_close_pending_*'",
            [],
        )
        .unwrap();
    db::clear_position_keys(&e.conn, "ETH").unwrap();
    e.evaluate_entries(&[], &mids, 1000.0, at, &bars, true, "ALLOWED", true, false)
        .await
        .unwrap();
    assert!(
        b.inner
            .placed_orders
            .lock()
            .unwrap()
            .iter()
            .any(|x| !x.reduce_only),
        "same actual signal opens after uncertainty is removed in the private fixture"
    );
    drop(e);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_ef_delayed_profit_precedes_newer_loss_in_streak() {
    let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
    e.reconcile_external_closes(&[], now).await.unwrap();
    let later = (now + chrono::Duration::seconds(1))
        .format("%Y-%m-%d %H:%M:%S")
        .to_string();
    e.conn.execute("INSERT INTO trades(trade_id,ts,symbol,exit_time,pnl) VALUES('real-newer-loss',?1,'BTC',?1,-1)",[later]).unwrap();
    e.breaker.record_trade_result(&e.conn, -1.0).unwrap();
    assert_eq!(e.breaker.consecutive_losses, 6);
    b.inner.set_order_status(
        &ClientOrderId::from_raw(701).to_hex(),
        Ok(OrderStatusQuery::Filled {
            oid: 99,
            fills: ef_summary(now, 104.0, 1.0),
        }),
    );
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(
        e.breaker.consecutive_losses, 1,
        "older profit resets before the newer real loss, not after it"
    );
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_ef_independent_risk_reset_is_not_overwritten() {
    let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
    e.reconcile_external_closes(&[], now).await.unwrap();
    e.breaker.consecutive_losses = 0;
    set_shadow_str(&e.conn, "consecutive_losses", "0").unwrap();
    b.inner.set_order_status(
        &ClientOrderId::from_raw(701).to_hex(),
        Ok(OrderStatusQuery::Filled {
            oid: 99,
            fills: ef_summary(now, 94.0, 1.0),
        }),
    );
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(e.breaker.consecutive_losses, 0);
    assert!(pending_external_exists(&e.conn).unwrap());
    assert_eq!(
        e.conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        0
    );
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_ef_cursor_write_failure_and_corrupt_cursor_fail_closed() {
    let (mut e, _b, path, now) = ef_engine(None, 1.0).await;
    e.conn.execute_batch("CREATE TRIGGER reject_cursor BEFORE INSERT ON shadow_state WHEN NEW.key GLOB 'external_close_pending_*' BEGIN SELECT RAISE(ABORT,'private cursor failure'); END;").unwrap();
    e.reconcile_external_closes(&[], now).await.unwrap();
    assert!(e.external_closes_unknown);
    assert_eq!(e.breaker.consecutive_losses, 5);
    assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_some());
    e.conn.execute_batch("DROP TRIGGER reject_cursor;").unwrap();
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert!(pending_external_exists(&e.conn).unwrap());
    set_shadow_str(&e.conn, "external_close_pending_ETH", "{broken").unwrap();
    assert!(e
        .reconcile_external_closes(&[], now + chrono::Duration::seconds(120))
        .await
        .is_err());
    assert!(pending_external_exists(&e.conn).unwrap());
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_ef_stop_unknown_open_or_invalid_summary_cannot_be_washed_by_history() {
    for case in 0..4 {
        let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
        *b.history.lock().unwrap() = Ok(vec![
            ef_fill(now, true, 1.0, 100.0, 1.0, 1),
            ef_fill(now, false, 1.0, 104.0, 1.0, 2),
        ]);
        let result = match case {
            0 => OrderStatusQuery::Unknown {
                reason: "429 or truncated fills".into(),
                fills: None,
            },
            1 => OrderStatusQuery::Open {
                oid: 99,
                limit_px: 97.0,
                orig_sz: 1.0,
                remaining_sz: 1.0,
                fills: None,
            },
            2 => OrderStatusQuery::Filled {
                oid: 99,
                fills: ef_summary(now, 97.0, 0.5),
            },
            _ => {
                let mut f = ef_summary(now, 97.0, 1.0);
                f.last_fill_time_ms = Some((now + chrono::Duration::seconds(3)).timestamp_millis());
                OrderStatusQuery::Filled { oid: 99, fills: f }
            }
        };
        b.inner
            .set_order_status(&ClientOrderId::from_raw(701).to_hex(), Ok(result));
        e.reconcile_external_closes(&[], now).await.unwrap();
        assert_eq!(e.breaker.consecutive_losses, 5, "case {}", case);
        assert!(pending_external_exists(&e.conn).unwrap(), "case {}", case);
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}

#[tokio::test]
async fn test_ef_overlapping_unknown_closes_share_the_original_risk_boundary() {
    let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
    e.reconcile_external_closes(&[], now).await.unwrap();
    let later = (now + chrono::Duration::seconds(1))
        .format("%Y-%m-%d %H:%M:%S")
        .to_string();
    e.conn.execute("INSERT INTO trades(trade_id,ts,symbol,exit_time,pnl) VALUES('known-newer-loss',?1,'SOL',?1,-1)",[later]).unwrap();
    e.breaker.record_trade_result(&e.conn, -1.0).unwrap();
    let t = (now - chrono::Duration::minutes(5))
        .format("%Y-%m-%d %H:%M:%S")
        .to_string();
    set_shadow_str(&e.conn, &k_entry_time("BTC"), &t).unwrap();
    set_shadow_float(&e.conn, &k_entry_px("BTC"), 100.0).unwrap();
    set_shadow_str(
        &e.conn,
        &k_sl_cloid("BTC"),
        &ClientOrderId::from_raw(702).to_hex(),
    )
    .unwrap();
    e.cached_positions = vec![taud01_pos("BTC", 1.0)];
    b.inner.set_order_status(
        &ClientOrderId::from_raw(701).to_hex(),
        Ok(OrderStatusQuery::Filled {
            oid: 99,
            fills: ef_summary(now, 104.0, 1.0),
        }),
    );
    let mut btc_fill = ef_summary(now, 95.0, 1.0);
    btc_fill.first_fill_time_ms = Some((now + chrono::Duration::seconds(10)).timestamp_millis());
    btc_fill.last_fill_time_ms = Some((now + chrono::Duration::seconds(11)).timestamp_millis());
    b.inner.set_order_status(
        &ClientOrderId::from_raw(702).to_hex(),
        Ok(OrderStatusQuery::Filled {
            oid: 100,
            fills: btc_fill,
        }),
    );
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(
        e.breaker.consecutive_losses, 2,
        "older ETH profit then SOL and BTC losses, regardless of map iteration order"
    );
    assert!(!pending_external_exists(&e.conn).unwrap());
    assert_eq!(
        e.conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        3
    );
    drop(e);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_ef_execution_before_or_same_second_as_risk_boundary_stays_pending() {
    for age in [1, 2] {
        let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
        let boundary = (now - chrono::Duration::seconds(1))
            .format("%Y-%m-%d %H:%M:%S")
            .to_string();
        e.conn.execute(
            "INSERT INTO trades(trade_id,ts,symbol,exit_time,pnl) VALUES('prior-booked',?1,'BTC',?1,-1)",
            [boundary],
        ).unwrap();
        // Last inserted row is older: the baseline maximum time must still protect it.
        let older = (now - chrono::Duration::seconds(10))
            .format("%Y-%m-%d %H:%M:%S")
            .to_string();
        e.conn.execute("INSERT INTO trades(trade_id,ts,symbol,exit_time,pnl) VALUES('late-older',?1,'SOL',?1,-1)", [older]).unwrap();
        let mut fills = ef_summary(now, 104.0, 1.0);
        fills.last_fill_time_ms = Some((now - chrono::Duration::seconds(age)).timestamp_millis());
        fills.first_fill_time_ms = fills.last_fill_time_ms;
        b.inner.set_order_status(
            &ClientOrderId::from_raw(701).to_hex(),
            Ok(OrderStatusQuery::Filled { oid: 99, fills }),
        );
        e.reconcile_external_closes(&[], now).await.unwrap();
        assert_eq!(e.breaker.consecutive_losses, 5);
        assert!(pending_external_exists(&e.conn).unwrap());
        assert_eq!(
            e.conn
                .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            2
        );
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}

#[tokio::test]
async fn test_ef_same_second_late_fact_does_not_invent_order() {
    let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
    e.reconcile_external_closes(&[], now).await.unwrap();
    let tied = (now - chrono::Duration::seconds(1))
        .format("%Y-%m-%d %H:%M:%S")
        .to_string();
    e.conn.execute("INSERT INTO trades(trade_id,ts,symbol,exit_time,pnl) VALUES('same-second-loss',?1,'BTC',?1,-1)",[tied]).unwrap();
    e.breaker.record_trade_result(&e.conn, -1.0).unwrap();
    b.inner.set_order_status(
        &ClientOrderId::from_raw(701).to_hex(),
        Ok(OrderStatusQuery::Filled {
            oid: 99,
            fills: ef_summary(now, 104.0, 1.0),
        }),
    );
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(e.breaker.consecutive_losses, 6);
    assert!(pending_external_exists(&e.conn).unwrap());
    assert_eq!(
        e.conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        1
    );
    drop(e);
    let _ = std::fs::remove_file(path);
}
