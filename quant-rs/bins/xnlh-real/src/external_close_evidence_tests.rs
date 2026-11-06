// Real engine/SQLite regression coverage for EF-01; only the exchange boundary is mocked.
#[derive(Clone)]
struct EfBroker {
    initial_equity: Option<f64>,
    inner: AuditMockBroker,
    history: Arc<std::sync::Mutex<Result<Vec<hl_client::HlFill>>>>,
    raw_orders: Arc<std::sync::Mutex<HashMap<String, serde_json::Value>>>,
}
impl hl_client::Broker for EfBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        self.inner.get_positions().await
    }
    async fn get_equity(&self) -> Result<hl_client::HlEquity> {
        let mut equity=self.inner.get_equity().await?;
        if let Some(value)=self.initial_equity {
            equity.account_value=value;
            equity.total_raw_usd=value;
            equity.withdrawable=value;
        }
        Ok(equity)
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
        let raw = self.raw_orders.lock().unwrap().get(&c.to_hex()).cloned();
        if let Some(raw) = raw {
            let fills = self.get_my_trades(e.and_then(|x| x.since_ms)).await?;
            hl_client::client::parse_order_status_and_fills(&raw, &fills, s, &c.to_hex(), e.as_ref())
        } else {
            self.inner.query_order_by_cloid(s, c, e).await
        }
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
        initial_equity: None,
        inner: AuditMockBroker::new(),
        raw_orders: Default::default(),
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
async fn test_ef_cursor_write_failure_fails_closed_and_corrupt_cursor_is_set_aside() {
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
    e.pending_external_closes.clear();
    e.reconcile_external_closes(&[], now + chrono::Duration::seconds(120))
        .await
        .unwrap();
    assert!(!pending_external_exists(&e.conn).unwrap());
    let kept: String = e
        .conn
        .query_row(
            "SELECT value FROM shadow_state WHERE key GLOB 'unbooked_close_ETH_*'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(kept, "{broken");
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

// EF-02: actual engine/SQLite; only the exchange boundary uses the audited fixture.
// Formal regressions exercise the production engine with a private broker/database.
async fn ef02_setup(side: f64) -> (EfEngine, EfBroker, std::path::PathBuf, DateTime<Utc>) {
    let stop = if side > 0.0 { 97.0 } else { 103.0 };
    let (e, b, path, now) = ef_engine(Some(stop), side * 2.0).await;
    set_shadow_float(&e.conn, &db::k_entry_sz("ETH"), 2.0).unwrap();
    b.inner.set_positions(vec![taud01_pos("ETH", side)]);
    b.inner
        .mids
        .lock()
        .unwrap()
        .insert("ETH".into(), Price::new(100.0).unwrap());
    *b.inner.open_orders.lock().unwrap() = Ok(vec![hl_client::HlOpenOrder {
        symbol: Symbol::new("ETH"),
        oid: 701,
        limit_px: Price::new(stop).unwrap(),
        quantity: Quantity::new(2.0).unwrap(),
        side: if side > 0.0 { "A" } else { "B" }.into(),
        timestamp_ms: now.timestamp_millis() as u64,
        is_trigger: true,
        trigger_condition: Some(format!(
            "Price {} {}",
            if side > 0.0 { "below" } else { "above" },
            stop
        )),
        cloid: Some(ClientOrderId::from_raw(701).to_hex()),
        reduce_only: true,
    }]);
    *b.history.lock().unwrap() = Ok(vec![
        ef_fill(now, true, side, 100.0, 2.0, 801),
        ef_fill(
            now,
            false,
            side,
            if side > 0.0 { 91.0 } else { 109.0 },
            1.0,
            802,
        ),
    ]);
    (e, b, path, now)
}

fn reduction_count(e: &EfEngine) -> i64 {
    e.conn
        .query_row(
            "SELECT COUNT(*) FROM trades WHERE exit_type='external_reduction'",
            [],
            |r| r.get(0),
        )
        .unwrap()
}
#[tokio::test]
async fn test_reduction_actual_execution_and_idempotency() {
    for side in [1.0, -1.0] {
        let (mut e, b, path, now) = ef02_setup(side).await;
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        assert_eq!(reduction_count(&e), 1);
        let (price, pnl, fee): (f64, f64, f64) = e
            .conn
            .query_row("SELECT exit_price,pnl,fee_total FROM trades", [], |r| {
                Ok((r.get(0)?, r.get(1)?, r.get(2)?))
            })
            .unwrap();
        assert_eq!(price, if side > 0.0 { 91.0 } else { 109.0 });
        assert!((pnl + fee + 9.0).abs() < 1e-9);
        assert_eq!(e.breaker.consecutive_losses, 6);
        let entry = get_shadow_str(&e.conn, &k_entry_time("ETH")).unwrap();
        for t in [1, 40] {
            e.evaluate_exits_and_risk(now + chrono::Duration::seconds(t), true)
                .await
                .unwrap();
        }
        assert_eq!(reduction_count(&e), 1);
        assert_eq!(e.cached_positions[0].size, side);
        assert_eq!(
            get_shadow_str(&e.conn, &k_entry_time("ETH")).unwrap(),
            entry
        );
        assert!(b.inner.cancelled_cloids.lock().unwrap().is_empty());
        assert!(b.inner.placed_orders.lock().unwrap().is_empty());
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_reduction_unknown_survives_restart_and_complete_history() {
    for side in [1.0, -1.0] {
        let (mut e, b, path, now) = ef02_setup(side).await;
        *b.history.lock().unwrap() = Err(anyhow::anyhow!("429 history"));
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        assert!(pending_external_exists(&e.conn).unwrap());
        assert_eq!(reduction_count(&e), 0);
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
        assert!(pending_external_exists(&e.conn).unwrap());
        let mut last = ef_fill(
            now,
            false,
            side,
            if side > 0.0 { 92.0 } else { 108.0 },
            1.0,
            803,
        );
        last.time_ms = (now + chrono::Duration::seconds(1)).timestamp_millis();
        *b.history.lock().unwrap() = Ok(vec![
            ef_fill(now, true, side, 100.0, 2.0, 801),
            ef_fill(
                now,
                false,
                side,
                if side > 0.0 { 91.0 } else { 109.0 },
                1.0,
                802,
            ),
            last,
        ]);
        b.inner.set_positions(vec![]);
        e.evaluate_exits_and_risk(now + chrono::Duration::seconds(40), true)
            .await
            .unwrap();
        assert_eq!(reduction_count(&e), 1);
        let gross: f64 = e
            .conn
            .query_row("SELECT SUM(pnl+fee_total) FROM trades", [], |r| r.get(0))
            .unwrap();
        assert!((gross + 17.0).abs() < 1e-9);
        assert!(!pending_external_exists(&e.conn).unwrap());
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_reduction_degraded_positive_view_is_tracked() {
    let (mut e, b, path, now) = ef02_setup(1.0).await;
    b.inner.set_degraded(true);
    e.evaluate_exits_and_risk(now, true).await.unwrap();
    assert_eq!(reduction_count(&e), 1);
    assert_eq!(e.cached_positions[0].size, 1.0);
    drop(e);
    let _ = std::fs::remove_file(path);
}

fn reduction_rows(e: &EfEngine) -> i64 {
    e.conn
        .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get(0))
        .unwrap()
}
async fn reduction_force_internal(
    e: &mut EfEngine,
    b: &EfBroker,
    now: DateTime<Utc>,
    side: f64,
    qty: f64,
) {
    *b.inner.open_orders.lock().unwrap() = Ok(vec![]);
    b.inner.mids.lock().unwrap().insert(
        "ETH".into(),
        Price::new(if side > 0.0 { 96.0 } else { 104.0 }).unwrap(),
    );
    b.inner.queue_place_result(Ok(OrderExecutionResult {
        symbol: Symbol::new("ETH"),
        client_order_id: ClientOrderId::derive(
            &TradeId::new(format!("TRD_ETH_{}", now.format("%Y%m%d_%H%M%S_%f"))),
            OrderPurpose::Reduce, 1),
        outcome: OrderOutcome::Filled {
            oid: 901,
            avg_px: if side > 0.0 { "91" } else { "109" }.into(),
            total_sz: qty.to_string(),
        },
    }));
    let positions = b.inner.positions.clone();
    b.inner.set_place_order_hook(move |intent| {
        if intent.reduce_only && matches!(intent.kind, OrderKind::Limit { .. }) {
            let mut lock = positions.lock().unwrap();
            if let Ok(pos) = lock.as_mut() {
                for p in pos.iter_mut() {
                    p.size -= side * qty;
                }
                pos.retain(|p| p.size.abs() > 1e-8);
            }
        }
    });
    e.evaluate_exits_and_risk(now, true).await.unwrap();
    b.inner
        .mids
        .lock()
        .unwrap()
        .insert("ETH".into(), Price::new(100.0).unwrap());
}
fn reduction_internal_fill(now: DateTime<Utc>, side: f64, qty: f64, tid: u64) -> hl_client::HlFill {
    let mut f = ef_fill(
        now,
        false,
        side,
        if side > 0.0 { 91.0 } else { 109.0 },
        qty,
        tid,
    );
    f.time_ms = now.timestamp_millis();
    f.cloid = Some(
        ClientOrderId::derive(
            &TradeId::new(&format!("TRD_ETH_{}", now.format("%Y%m%d_%H%M%S_%f"))),
            OrderPurpose::Reduce,
            1,
        )
        .to_hex(),
    );
    f.oid = 901;
    f
}
#[tokio::test]
async fn test_reduction_sequential_slices_duplicates_and_restart() {
    for side in [1.0, -1.0] {
        let (mut e, b, path, now) = ef02_setup(side).await;
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        assert_eq!(reduction_count(&e), 1);
        for (step, remaining) in [(2, 0.5), (4, 0.0)] {
            let mut rows = b.history.lock().unwrap().as_ref().unwrap().clone();
            let mut f = ef_fill(
                now,
                false,
                side,
                if side > 0.0 { 92.0 } else { 108.0 },
                0.5,
                810 + step as u64,
            );
            f.time_ms = (now + chrono::Duration::seconds(step)).timestamp_millis();
            rows.push(f.clone());
            rows.push(f);
            rows.reverse();
            *b.history.lock().unwrap() = Ok(rows);
            b.inner.set_positions(if remaining > 0.0 {
                vec![taud01_pos("ETH", side * remaining)]
            } else {
                vec![]
            });
            drop(e);
            e = RealTradingEngine::new(
                Arc::new(b.clone()),
                exit_residual_factor(),
                crate::pool::SqliteUniversePool,
                db::open_db(&path).unwrap(),
                &taud01_cfg(),
            )
            .await
            .unwrap();
            e.evaluate_exits_and_risk(now + chrono::Duration::seconds(step + 1), true)
                .await
                .unwrap();
            assert_eq!(reduction_count(&e), if step == 2 { 2 } else { 3 });
            assert!(!pending_external_exists(&e.conn).unwrap());
        }
        assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_none());
        assert!(load_reductions(&e.conn).unwrap().is_empty());
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_reduction_unknown_external_then_internal_exit_is_not_lost() {
    for side in [1.0, -1.0] {
        let (mut e, b, path, now) = ef02_setup(side).await;
        *b.history.lock().unwrap() = Err(anyhow::anyhow!("429 history"));
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        let exit_at = now + chrono::Duration::seconds(3);
        reduction_force_internal(&mut e, &b, exit_at, side, 1.0).await;
        assert_eq!(reduction_rows(&e), 1);
        assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_none());
        assert!(pending_external_exists(&e.conn).unwrap());
        drop(e);
        e = RealTradingEngine::new(
            Arc::new(b.clone()),
            exit_residual_factor(),
            crate::pool::SqliteUniversePool,
            db::open_db(&path).unwrap(),
            &taud01_cfg(),
        )
        .await
        .unwrap();
        *b.history.lock().unwrap() = Ok(vec![
            ef_fill(now, true, side, 100.0, 2.0, 801),
            ef_fill(
                now,
                false,
                side,
                if side > 0.0 { 91.0 } else { 109.0 },
                1.0,
                802,
            ),
            reduction_internal_fill(exit_at, side, 1.0, 803),
        ]);
        e.evaluate_exits_and_risk(now + chrono::Duration::seconds(40), true)
            .await
            .unwrap();
        assert_eq!(reduction_rows(&e), 2);
        assert_eq!(reduction_count(&e), 1);
        assert_eq!(e.breaker.consecutive_losses, 7);
        let gross: f64 = e
            .conn
            .query_row("SELECT SUM(pnl+fee_total) FROM trades", [], |r| r.get(0))
            .unwrap();
        assert!((gross + 18.0).abs() < 1e-9);
        assert!(!pending_external_exists(&e.conn).unwrap());
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_reduction_internal_partial_before_external_is_not_double_booked() {
    for side in [1.0, -1.0] {
        let (mut e, b, path, now) = ef02_setup(side).await;
        b.inner.set_positions(vec![taud01_pos("ETH", side * 2.0)]);
        *b.history.lock().unwrap() = Ok(vec![ef_fill(now, true, side, 100.0, 2.0, 801)]);
        reduction_force_internal(&mut e, &b, now, side, 0.5).await;
        assert_eq!(reduction_rows(&e), 1);
        assert_eq!(reduction_count(&e), 0);
        let later = now + chrono::Duration::seconds(3);
        let mut external = ef_fill(
            now,
            false,
            side,
            if side > 0.0 { 92.0 } else { 108.0 },
            0.5,
            804,
        );
        external.time_ms = later.timestamp_millis();
        *b.history.lock().unwrap() = Ok(vec![
            ef_fill(now, true, side, 100.0, 2.0, 801),
            reduction_internal_fill(now, side, 0.5, 803),
            external,
        ]);
        b.inner.set_positions(vec![taud01_pos("ETH", side)]);
        e.evaluate_exits_and_risk(later + chrono::Duration::seconds(1), true)
            .await
            .unwrap();
        assert_eq!(reduction_rows(&e), 2);
        assert_eq!(reduction_count(&e), 1);
        assert!(!pending_external_exists(&e.conn).unwrap());
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_reduction_corrupt_conflicting_missing_and_dirty_evidence_stays_pending() {
    for case in [
        "missing_open",
        "missing_close",
        "duplicate_conflict",
        "nan_price",
        "inf_size",
        "negative_fee_nan",
        "direction",
        "cloid",
        "future",
        "overlap_order",
    ] {
        let (mut e, b, path, now) = ef02_setup(1.0).await;
        let mut rows = b.history.lock().unwrap().as_ref().unwrap().clone();
        match case {
            "missing_open" => {
                rows.remove(0);
            }
            "missing_close" => {
                rows.pop();
            }
            "duplicate_conflict" => {
                let mut f = rows[1].clone();
                f.px = 90.0;
                rows.push(f);
            }
            "nan_price" => rows[1].px = f64::NAN,
            "inf_size" => rows[1].sz = f64::INFINITY,
            "negative_fee_nan" => rows[1].fee = f64::NAN,
            "direction" => rows[1].dir = "Close Short".into(),
            "cloid" => rows[1].cloid = Some("invalid".into()),
            "future" => rows[1].time_ms = (now + chrono::Duration::seconds(60)).timestamp_millis(),
            "overlap_order" => {
                let mut f = rows[1].clone();
                rows[1].sz = 0.5;
                f.sz = 0.5;
                f.oid += 1;
                f.tid += 1;
                rows.push(f);
            }
            _ => unreachable!(),
        }
        *b.history.lock().unwrap() = Ok(rows);
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        assert_eq!(reduction_rows(&e), 0, "case {case}");
        assert_eq!(e.breaker.consecutive_losses, 5, "case {case}");
        assert!(pending_external_exists(&e.conn).unwrap(), "case {case}");
        assert!(e.live_exchange_sls.contains("ETH"));
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_reduction_atomic_trade_abort_and_cursor_restart() {
    for failure in ["trade", "cursor", "risk", "cursor_after_trade"] {
        let (mut e, b, path, now) = ef02_setup(1.0).await;
        match failure {
            "trade"=>e.conn.execute_batch("CREATE TRIGGER reject_write BEFORE INSERT ON trades WHEN NEW.exit_type='external_reduction' BEGIN SELECT RAISE(ABORT,'private trade failure'); END;").unwrap(),
            "cursor"=>e.conn.execute_batch("CREATE TRIGGER reject_write BEFORE INSERT ON shadow_state WHEN NEW.key GLOB 'external_reduction_*' BEGIN SELECT RAISE(ABORT,'private cursor failure'); END;").unwrap(),
            "risk"=>e.conn.execute_batch("CREATE TRIGGER reject_write BEFORE INSERT ON shadow_state WHEN NEW.key='consecutive_losses' BEGIN SELECT RAISE(ABORT,'private risk failure'); END;").unwrap(),
            "cursor_after_trade"=>e.conn.execute_batch(r#"CREATE TRIGGER reject_write BEFORE INSERT ON shadow_state WHEN NEW.key GLOB 'external_reduction_*' AND instr(NEW.value,'"tid":')>0 BEGIN SELECT RAISE(ABORT,'private progress failure'); END;"#).unwrap(),
            _=>unreachable!()
        }
        e.evaluate_exits_and_risk(now, false).await.unwrap();
        assert_eq!(reduction_rows(&e), 0);
        assert_eq!(e.breaker.consecutive_losses, 5);
        assert!(e.external_closes_unknown);
        assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_some());
        e.conn.execute_batch("DROP TRIGGER reject_write").unwrap();
        drop(e);
        e = RealTradingEngine::new(
            Arc::new(b.clone()),
            exit_residual_factor(),
            crate::pool::SqliteUniversePool,
            db::open_db(&path).unwrap(),
            &taud01_cfg(),
        )
        .await
        .unwrap();
        e.evaluate_exits_and_risk(now + chrono::Duration::seconds(40), true)
            .await
            .unwrap();
        assert_eq!(reduction_count(&e), 1, "case {failure}");
        assert_eq!(e.breaker.consecutive_losses, 6);
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_reduction_corrupt_state_and_independent_risk_reset_do_not_wash_loss() {
    for corrupt in [false, true] {
        let (mut e, b, path, now) = ef02_setup(1.0).await;
        let saved = b.history.lock().unwrap().as_ref().unwrap().clone();
        *b.history.lock().unwrap() = Err(anyhow::anyhow!("history unknown"));
        e.evaluate_exits_and_risk(now, false).await.unwrap();
        if corrupt {
            set_shadow_str(&e.conn, "external_reduction_ETH", "{broken").unwrap();
        } else {
            e.breaker.consecutive_losses = 0;
            set_shadow_str(&e.conn, "consecutive_losses", "0").unwrap();
        }
        *b.history.lock().unwrap() = Ok(saved);
        e.evaluate_exits_and_risk(now + chrono::Duration::seconds(40), false)
            .await
            .unwrap();
        assert_eq!(reduction_rows(&e), 0);
        assert!(e.external_closes_unknown);
        assert!(pending_external_exists(&e.conn).unwrap_or(true));
        assert!(e.live_exchange_sls.contains("ETH"));
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_reduction_degraded_missing_is_not_flat_and_order_429_protects() {
    let (mut e, b, path, now) = ef02_setup(1.0).await;
    *b.history.lock().unwrap() = Err(anyhow::anyhow!("history unknown"));
    e.evaluate_exits_and_risk(now, false).await.unwrap();
    b.inner.set_positions(vec![]);
    b.inner.set_degraded(true);
    e.evaluate_exits_and_risk(now + chrono::Duration::seconds(40), false)
        .await
        .unwrap();
    assert_eq!(load_reductions(&e.conn).unwrap()[0].remaining, 1.0);
    assert_eq!(e.cached_positions[0].size, 1.0);
    b.inner.set_positions(vec![taud01_pos("ETH", 1.0)]);
    *b.inner.open_orders.lock().unwrap() = Err(anyhow::anyhow!("429 orders"));
    e.evaluate_exits_and_risk(now + chrono::Duration::seconds(80), false)
        .await
        .unwrap();
    assert!(e.orders_query_unknown);
    assert!(b.inner.placed_orders.lock().unwrap().is_empty());
    assert!(b.inner.cancelled_cloids.lock().unwrap().is_empty());
    assert!(pending_external_exists(&e.conn).unwrap());
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_reduction_flip_increase_and_conflicting_anchor_quarantine() {
    for (size, entry) in [(-1.0, 2.0), (3.0, 2.0), (1.0, 1.0)] {
        let (mut e, b, path, now) = ef02_setup(1.0).await;
        b.inner.set_positions(vec![taud01_pos("ETH", size)]);
        set_shadow_float(&e.conn, &db::k_entry_sz("ETH"), entry).unwrap();
        e.evaluate_exits_and_risk(now, false).await.unwrap();
        assert_eq!(reduction_rows(&e), 0);
        assert!(pending_external_exists(&e.conn).unwrap());
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}

#[tokio::test]
async fn test_reduction_same_order_same_time_distinct_fills_and_fallback_dedupe() {
    for fallback in [false, true] {
        let (mut e, b, path, now) = ef02_setup(1.0).await;
        let open = ef_fill(now, true, 1.0, 100.0, 2.0, 801);
        let mut one = ef_fill(now, false, 1.0, 90.0, 0.4, if fallback { 0 } else { 802 });
        let mut two = ef_fill(now, false, 1.0, 92.0, 0.6, if fallback { 0 } else { 803 });
        one.fee = 0.01;
        two.fee = 0.02;
        *b.history.lock().unwrap() = Ok(vec![two.clone(), one.clone(), open, one, two]);
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        assert_eq!(reduction_count(&e), 1);
        let px: f64 = e
            .conn
            .query_row("SELECT exit_price FROM trades", [], |r| r.get(0))
            .unwrap();
        assert!((px - 91.2).abs() < 1e-9);
        assert_eq!(load_reductions(&e.conn).unwrap()[0].booked.len(), 2);
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_reduction_consumed_fill_disappearing_or_changing_blocks_new_booking() {
    for changed in [false, true] {
        let (mut e, b, path, now) = ef02_setup(1.0).await;
        e.evaluate_exits_and_risk(now, false).await.unwrap();
        let mut rows = b.history.lock().unwrap().as_ref().unwrap().clone();
        if changed {
            rows[1].px = 90.0;
        } else {
            rows.remove(1);
        }
        let mut next = ef_fill(now, false, 1.0, 92.0, 0.5, 804);
        next.time_ms = (now + chrono::Duration::seconds(2)).timestamp_millis();
        rows.push(next);
        *b.history.lock().unwrap() = Ok(rows);
        b.inner.set_positions(vec![taud01_pos("ETH", 0.5)]);
        e.evaluate_exits_and_risk(now + chrono::Duration::seconds(3), false)
            .await
            .unwrap();
        assert_eq!(reduction_count(&e), 1);
        assert!(pending_external_exists(&e.conn).unwrap());
        assert_eq!(e.breaker.consecutive_losses, 6);
        drop(e);
        let _ = std::fs::remove_file(path);
    }
}
#[tokio::test]
async fn test_reduction_internal_commit_abort_retains_physical_exit_and_recovery() {
    let (mut e, b, path, now) = ef02_setup(1.0).await;
    e.evaluate_exits_and_risk(now, false).await.unwrap();
    e.conn.execute_batch("CREATE TRIGGER reject_internal BEFORE INSERT ON trades WHEN NEW.trade_id GLOB 'TRD_*' BEGIN SELECT RAISE(ABORT,'private internal failure'); END;").unwrap();
    let exit_at = now + chrono::Duration::seconds(3);
    reduction_force_internal(&mut e, &b, exit_at, 1.0, 1.0).await;
    assert_eq!(reduction_rows(&e), 1);
    assert_eq!(e.breaker.consecutive_losses, 6);
    assert!(get_shadow_str(&e.conn, &k_entry_time("ETH")).is_some());
    assert!(e.cached_positions.is_empty());
    assert!(b.get_positions().await.unwrap().is_empty());
    e.conn
        .execute_batch("DROP TRIGGER reject_internal")
        .unwrap();
    let mut rows = b.history.lock().unwrap().as_ref().unwrap().clone();
    rows.push(reduction_internal_fill(exit_at, 1.0, 1.0, 803));
    *b.history.lock().unwrap() = Ok(rows);
    drop(e);
    e = RealTradingEngine::new(
        Arc::new(b.clone()),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();
    e.evaluate_exits_and_risk(now + chrono::Duration::seconds(40), false)
        .await
        .unwrap();
    assert_eq!(reduction_rows(&e), 2);
    assert_eq!(e.breaker.consecutive_losses, 7);
    assert!(!pending_external_exists(&e.conn).unwrap());
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_reduction_distinct_external_orders_keep_separate_risk_results() {
    let (mut e, b, path, now) = ef02_setup(1.0).await;
    b.inner.set_positions(vec![taud01_pos("ETH", 0.5)]);
    let mut rows = b.history.lock().unwrap().as_ref().unwrap().clone();
    let mut next = ef_fill(now, false, 1.0, 110.0, 0.5, 804);
    next.oid = 3;
    next.time_ms = now.timestamp_millis();
    rows.push(next);
    *b.history.lock().unwrap() = Ok(rows);
    e.evaluate_exits_and_risk(now + chrono::Duration::seconds(1), false)
        .await
        .unwrap();
    assert_eq!(reduction_count(&e), 2);
    assert_eq!(e.breaker.consecutive_losses, 0);
    assert!(!pending_external_exists(&e.conn).unwrap());
    drop(e);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_reduction_pending_blocks_real_signal_with_positive_control() {
    let (mut e, b, path, now) = ef02_setup(1.0).await;
    *b.history.lock().unwrap() = Err(anyhow::anyhow!("history unknown"));
    e.evaluate_exits_and_risk(now, false).await.unwrap();
    let entry_now = Utc.with_ymd_and_hms(2026, 10, 22, 15, 0, 0).unwrap();
    let symbol = "XYZ-ARM";
    let bars = taud01_bars(symbol, entry_now);
    assert_eq!(e.factor.evaluate(symbol, &bars).signal, 1);
    e.active_pool = vec![symbol.into()];
    e.incomplete_symbols.clear();
    e.metas.insert(symbol.into(), AssetMeta::new(3, 2, 1.0));
    let bars = HashMap::from([(symbol.to_string(), bars)]);
    let mids = HashMap::from([(symbol.to_string(), Price::new(200.0).unwrap())]);
    let held = b.get_positions().await.unwrap();
    e.evaluate_entries(
        &held, &mids, 1000.0, entry_now, &bars, true, "ALLOWED", true, false,
    )
    .await
    .unwrap();
    assert!(b
        .inner
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .all(|o| o.reduce_only));
    // An isolated positive control proves the signal/metadata/other entry guards are usable.
    delete_shadow_key(&e.conn, "external_reduction_ETH").unwrap();
    e.external_reductions.clear();
    e.external_closes_unknown = false;
    e.evaluate_entries(
        &held, &mids, 1000.0, entry_now, &bars, true, "ALLOWED", true, false,
    )
    .await
    .unwrap();
    assert!(b
        .inner
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .any(|o| !o.reduce_only));
    drop(e);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_reduction_simultaneous_symbols_share_earliest_risk_boundary() {
    let (mut e, b, path, now) = ef02_setup(1.0).await;
    let entry = get_shadow_str(&e.conn, &k_entry_time("ETH")).unwrap();
    for (key, value) in [(k_entry_px("BTC"), 100.0), (db::k_entry_sz("BTC"), 2.0)] {
        set_shadow_float(&e.conn, &key, value).unwrap();
    }
    set_shadow_str(&e.conn, &k_entry_time("BTC"), &entry).unwrap();
    e.cached_positions.push(taud01_pos("BTC", 2.0));
    b.inner
        .set_positions(vec![taud01_pos("ETH", 1.0), taud01_pos("BTC", 1.0)]);
    b.inner
        .mids
        .lock()
        .unwrap()
        .insert("BTC".into(), Price::new(100.0).unwrap());
    let mut ep = ef_fill(now, false, 1.0, 110.0, 1.0, 802);
    ep.time_ms = (now - chrono::Duration::seconds(5)).timestamp_millis();
    let mut bo = ef_fill(now, true, 1.0, 100.0, 2.0, 811);
    bo.symbol = Symbol::new("BTC");
    let mut bc = ef_fill(now, false, 1.0, 90.0, 1.0, 812);
    bc.symbol = Symbol::new("BTC");
    bc.oid = 3;
    *b.history.lock().unwrap() = Ok(vec![ef_fill(now, true, 1.0, 100.0, 2.0, 801), ep, bo, bc]);
    e.evaluate_exits_and_risk(now, false).await.unwrap();
    assert_eq!(reduction_count(&e), 2);
    assert_eq!(e.breaker.consecutive_losses, 1);
    assert!(!pending_external_exists(&e.conn).unwrap());
    drop(e);
    let _ = std::fs::remove_file(path);
}
#[tokio::test]
async fn test_reduction_flat_unknown_cancels_only_saved_stop_and_retains_cursor() {
    let (mut e, b, path, now) = ef02_setup(1.0).await;
    *b.history.lock().unwrap() = Err(anyhow::anyhow!("history unknown"));
    e.evaluate_exits_and_risk(now, false).await.unwrap();
    b.inner.set_positions(vec![]);
    e.evaluate_exits_and_risk(now + chrono::Duration::seconds(40), false)
        .await
        .unwrap();
    assert!(pending_external_exists(&e.conn).unwrap());
    assert_eq!(reduction_rows(&e), 0);
    let ids = b.inner.cancelled_cloids.lock().unwrap().clone();
    assert_eq!(ids, vec![ClientOrderId::from_raw(701).to_hex()]);
    assert_eq!(load_reductions(&e.conn).unwrap()[0].remaining, 0.0);
    drop(e);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_reduction_mixed_full_and_partial_share_risk_boundary() {
    let (mut e, b, path, now) = ef02_setup(1.0).await;
    let entry = get_shadow_str(&e.conn, &k_entry_time("ETH")).unwrap();
    for (key, value) in [(k_entry_px("BTC"), 100.0), (db::k_entry_sz("BTC"), 2.0)] {
        set_shadow_float(&e.conn, &key, value).unwrap();
    }
    set_shadow_str(&e.conn, &k_entry_time("BTC"), &entry).unwrap();
    e.cached_positions.push(taud01_pos("BTC", 2.0));
    let mut partial = ef_fill(now, false, 1.0, 110.0, 1.0, 802);
    partial.time_ms = (now - chrono::Duration::seconds(1)).timestamp_millis();
    let mut opening = ef_fill(now, true, 1.0, 100.0, 2.0, 811);
    opening.symbol = Symbol::new("BTC");
    let mut closing = ef_fill(now, false, 1.0, 90.0, 2.0, 812);
    closing.symbol = Symbol::new("BTC");
    closing.oid = 3;
    closing.time_ms = (now - chrono::Duration::seconds(5)).timestamp_millis();
    *b.history.lock().unwrap() = Ok(vec![
        ef_fill(now, true, 1.0, 100.0, 2.0, 801),
        partial,
        opening,
        closing,
    ]);
    e.evaluate_exits_and_risk(now, false).await.unwrap();
    assert_eq!(reduction_rows(&e), 2);
    assert_eq!(e.breaker.consecutive_losses, 0);
    assert!(!pending_external_exists(&e.conn).unwrap());
    drop(e);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_reduction_valid_disk_cursor_conflict_is_not_overwritten() {
    let (mut e, b, path, now) = ef02_setup(1.0).await;
    let history = b.history.lock().unwrap().as_ref().unwrap().clone();
    *b.history.lock().unwrap() = Err(anyhow::anyhow!("history unavailable"));
    e.evaluate_exits_and_risk(now, false).await.unwrap();
    let mut changed = load_reductions(&e.conn).unwrap().remove(0);
    changed.anchor.risk_streak_before = 0;
    let raw = serde_json::to_string(&changed).unwrap();
    set_shadow_str(&e.conn, &changed.key(), &raw).unwrap();
    *b.history.lock().unwrap() = Ok(history);
    e.evaluate_exits_and_risk(now + chrono::Duration::seconds(40), false)
        .await
        .unwrap();
    assert_eq!(reduction_rows(&e), 0);
    assert!(e.external_closes_unknown);
    assert_eq!(get_shadow_str(&e.conn, &changed.key()).unwrap(), raw);
    drop(e);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_reduction_full_cursor_write_failure_blocks_partial_booking() {
    let (mut e, b, path, now) = ef02_setup(1.0).await;
    let entry = get_shadow_str(&e.conn, &k_entry_time("ETH")).unwrap();
    set_shadow_float(&e.conn, &k_entry_px("BTC"), 100.0).unwrap();
    set_shadow_float(&e.conn, &db::k_entry_sz("BTC"), 2.0).unwrap();
    set_shadow_str(&e.conn, &k_entry_time("BTC"), &entry).unwrap();
    e.cached_positions.push(taud01_pos("BTC", 2.0));
    let mut opening = ef_fill(now, true, 1.0, 100.0, 2.0, 811);
    opening.symbol = Symbol::new("BTC");
    let mut closing = ef_fill(now, false, 1.0, 90.0, 2.0, 812);
    closing.symbol = Symbol::new("BTC");
    closing.oid = 3;
    closing.time_ms = (now - chrono::Duration::seconds(5)).timestamp_millis();
    let mut history = b.history.lock().unwrap().as_ref().unwrap().clone();
    history.extend([opening, closing]);
    *b.history.lock().unwrap() = Ok(history);
    e.conn.execute_batch("CREATE TRIGGER reject_full_cursor BEFORE INSERT ON shadow_state WHEN NEW.key='external_close_pending_BTC' BEGIN SELECT RAISE(ABORT,'private discovery failure'); END;").unwrap();
    e.evaluate_exits_and_risk(now, false).await.unwrap();
    assert_eq!(reduction_rows(&e), 0);
    assert_eq!(e.breaker.consecutive_losses, 5);
    assert!(e.external_closes_unknown);
    assert!(get_shadow_str(&e.conn, "external_reduction_ETH").is_some());
    assert!(e.live_exchange_sls.contains("ETH"));
    drop(e);
    let _ = std::fs::remove_file(path);
}


// Regression for 2026-10-29 live stops: real wire parser, durable pending cursors,
// multi-fill execution facts, SQLite commit and a second engine instance.
#[tokio::test]
async fn test_live_stop_wire_recovery_three_losses_and_restart() {
    let path = taud01_db();
    let now = Utc.with_ymd_and_hms(2026, 10, 30, 0, 5, 0).unwrap();
    let source = std::env::var_os("XNLH_INCIDENT_READONLY_COPY");
    if let Some(source) = &source {
        let source = std::path::Path::new(source).canonicalize().unwrap();
        let allowed = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../scratch/incident-20261030-trades")
            .canonicalize().unwrap();
        assert!(source.starts_with(allowed), "only this incident's local downloaded backup");
        std::fs::copy(source, &path).unwrap();
    }
    let conn = db::open_db(&path).unwrap();
    let protected_state = |conn: &Connection| -> Vec<(String,String)> {
        conn.prepare("SELECT key,value FROM shadow_state WHERE key IN ('peak_equity','kill_switch_stopped','kill_switch_reason','day_start_equity','daily_anchor_day','breadth_gate_state','capital') ORDER BY key")
            .unwrap().query_map([],|r|Ok((r.get(0)?,r.get(1)?))).unwrap()
            .collect::<rusqlite::Result<Vec<_>>>().unwrap()
    };
    let before: i64 = conn.query_row("SELECT COUNT(*) FROM trades", [], |r| r.get(0)).unwrap();
    let entry = Utc.with_ymd_and_hms(2026, 10, 29, 16, 0, 1).unwrap();
    let broker = EfBroker {
        initial_equity: source.as_ref().map(|_| conn.query_row(
            "SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1",[],|r|r.get(0)).unwrap()),
        inner: AuditMockBroker::new(),
        history: Arc::new(std::sync::Mutex::new(Ok(vec![]))),
        raw_orders: Default::default(),
    };
    let cases = [
        ("NBIS", 1.76, 177.9, 173.61, 589573406560_u64,
         "0x9ca7307915f90f236ac276274aa6f097", 1793294076819_i64,
         vec![(0.35, 849251082066008_u64), (1.41, 599472832523404_u64)]),
        ("AMD", 0.546, 574.93, 565.93, 589573322375,
         "0xa50068d9acaefc0f60fde16eee5285ea", 1793294142729,
         vec![(0.546, 849391598978498)]),
        ("CRWV", 4.91, 63.975, 62.287, 589573366404,
         "0xddc50eba2d9a4b73d63601bd392f2067", 1793295672798,
         vec![(4.91, 685532811428791)]),
    ];
    let mut wire_fills = vec![];
    for (symbol, qty, entry_px, exit_px, oid, cloid, time, parts) in &cases {
        broker.raw_orders.lock().unwrap().insert(cloid.to_string(), json!({
            "status":"order","order":{"status":"filled","statusTimestamp":time,"order":{
                "coin":format!("xyz:{symbol}"),"side":"A","limitPx":(exit_px*0.9).to_string(),
                "sz":"0.0","origSz":qty.to_string(),"oid":oid,"timestamp":time,
                "triggerCondition":"Triggered","isTrigger":false,"triggerPx":"0.0",
                "children":[],"isPositionTpsl":false,"reduceOnly":true,
                "orderType":"Stop Market","tif":"Gtc","cloid":cloid
            }}
        }));
        for (part, tid) in parts {
            wire_fills.push(hl_client::HlFill {
                symbol:Symbol::new(*symbol), side:"sell".into(), px:*exit_px, sz:*part,
                time_ms:*time, fee:0.0, closed_pnl:0.0, dir:"Close Long".into(),
                oid:*oid, tid:*tid, cloid:Some(cloid.to_string()),
            });
        }
        if source.is_none() {
            save_pending_external(&conn, &PendingExternalClose {
                symbol:Symbol::new(*symbol), entry_time:entry,
                detected_at:Utc.timestamp_millis_opt(*time+1000).unwrap(),
                direction:1, quantity:Quantity::new(*qty).unwrap(),
                entry_price:Price::new(*entry_px).unwrap(),
                stop_reference:Some(cloid.to_string()), last_query:None,
                risk_streak_before:0, risk_row_before:0, risk_anchor_id:None,
            }).unwrap();
        }
    }
    *broker.history.lock().unwrap()=Ok(wire_fills);
    let mut cfg=taud01_cfg();
    cfg.dry_run=true;
    let mut engine=RealTradingEngine::new(
        Arc::new(broker.clone()),exit_residual_factor(),
        crate::pool::SqliteUniversePool,conn,&cfg
    ).await.unwrap();
    // Initialization may perform the normal UTC day rollover.
    let protected_before=protected_state(&engine.conn);
    // Exercise parser rejection first, retaining every cursor and risk baseline.
    let raw = broker.raw_orders.lock().unwrap().clone();
    for order in broker.raw_orders.lock().unwrap().values_mut() {
        order["order"]["order"]["reduceOnly"]=json!(false);
    }
    engine.reconcile_external_closes(&[],now).await.unwrap();
    assert_eq!(engine.conn.query_row("SELECT COUNT(*) FROM trades",[],|r|r.get::<_,i64>(0)).unwrap(),before);
    assert_eq!(load_pending_external(&engine.conn).unwrap().len(),3);
    assert_eq!(engine.breaker.consecutive_losses,0);
    assert!(engine.external_closes_unknown);
    *broker.raw_orders.lock().unwrap()=raw;
    engine.reconcile_external_closes(&[],now+chrono::Duration::seconds(31)).await.unwrap();
    assert_eq!(engine.conn.query_row("SELECT COUNT(*) FROM trades",[],|r|r.get::<_,i64>(0)).unwrap(),before+3);
    assert_eq!(engine.breaker.consecutive_losses,3);
    assert!(load_pending_external(&engine.conn).unwrap().is_empty());
    assert!(!engine.external_closes_unknown);
    for (symbol,qty,entry_px,exit_px,_,_,time,_) in &cases {
        let (px,net,fee,exit_time,kind):(f64,f64,f64,String,String)=engine.conn.query_row(
            "SELECT exit_price,pnl,fee_total,exit_time,exit_type FROM trades WHERE trade_id LIKE ?1",
            [format!("EXT_{symbol}_%")],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?))
        ).unwrap();
        let expected_fee=(entry_px+exit_px)*qty*FEE_TAKER;
        assert!((px-exit_px).abs()<1e-9);
        assert!((fee-expected_fee).abs()<1e-9);
        assert!((net-((exit_px-entry_px)*qty-expected_fee)).abs()<1e-9);
        assert_eq!(exit_time,Utc.timestamp_millis_opt(*time).unwrap().format("%Y-%m-%d %H:%M:%S").to_string());
        assert_eq!(kind,"exchange_sl");
        assert!(get_shadow_str(&engine.conn,&k_entry_time(symbol)).is_none());
        println!("RECOVERED {symbol} exit={px} pnl={net:.8} fee={fee:.8} time={exit_time}");
    }
    assert!(broker.inner.placed_orders.lock().unwrap().is_empty(),"recovery must not place orders");
    drop(engine);
    let conn=db::open_db(&path).unwrap();
    let mut restarted=RealTradingEngine::new(
        Arc::new(broker),exit_residual_factor(),crate::pool::SqliteUniversePool,conn,&cfg
    ).await.unwrap();
    restarted.reconcile_external_closes(&[],now+chrono::Duration::seconds(62)).await.unwrap();
    assert_eq!(restarted.breaker.consecutive_losses,3);
    assert_eq!(restarted.conn.query_row("SELECT COUNT(*) FROM trades",[],|r|r.get::<_,i64>(0)).unwrap(),before+3);
    assert_eq!(protected_state(&restarted.conn), protected_before,
        "ledger recovery must not change monetary baselines, gate or kill-switch");
    drop(restarted);
    if source.is_some() {
        // All connections are closed, including WAL checkpoints. Keep only a local
        // recovered copy for read-only dashboard/API verification.
        let out=std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../scratch/incident-20261030-trades/recovered-offline.db");
        std::fs::copy(&path,&out).unwrap();
        println!("RECOVERED_COPY {}",out.display());
    }
    std::fs::remove_file(path).unwrap();
}

fn ef_filled_stop(cloid: &str, side: f64) -> serde_json::Value {
    json!({"status":"order","order":{"status":"filled","order":{
        "coin":"ETH","side":if side>0.0 {"A"} else {"B"},"reduceOnly":true,"cloid":cloid,
        "oid":701,"limitPx":"97.0","origSz":"1.0","sz":"0.0"}}})
}

// 2026-11-06 KORU: the stop filled 53ms after the cycle timestamp stored as detected_at,
// which made a proven close permanently unbookable.
#[tokio::test]
async fn test_stop_fill_just_after_detection_books() {
    for (delay_ms, booked) in [(53_i64, true), (60_000, true), (60_001, false)] {
        let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
        let cloid = ClientOrderId::from_raw(701).to_hex();
        b.raw_orders.lock().unwrap().insert(cloid.clone(), ef_filled_stop(&cloid, 1.0));
        let mut close = ef_fill(now, false, 1.0, 97.0, 1.0, 2);
        close.time_ms = now.timestamp_millis() + delay_ms;
        close.oid = 701;
        close.cloid = Some(cloid.clone());
        *b.history.lock().unwrap() = Ok(vec![ef_fill(now, true, 1.0, 100.0, 1.0, 1), close]);
        e.reconcile_external_closes(&[], now).await.unwrap();
        // Booking happens on a later cycle, after the evidence read returns.
        e.reconcile_external_closes(&[], now + chrono::Duration::seconds(70))
            .await
            .unwrap();
        assert_eq!(!pending_external_exists(&e.conn).unwrap(), booked, "delay {delay_ms}");
        assert_eq!(
            e.conn.query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0)).unwrap(),
            i64::from(booked),
            "delay {delay_ms}"
        );
        assert!(b.inner.placed_orders.lock().unwrap().is_empty());
        drop(e);
        std::fs::remove_file(path).unwrap();
    }
}

#[tokio::test]
async fn test_fallback_fill_just_after_detection_books() {
    for (delay_ms, booked) in [(53_i64, true), (60_001, false)] {
        let (mut e, b, path, now) = ef_engine(None, 1.0).await;
        let mut close = ef_fill(now, false, 1.0, 97.0, 1.0, 2);
        close.time_ms = now.timestamp_millis() + delay_ms;
        *b.history.lock().unwrap() = Ok(vec![ef_fill(now, true, 1.0, 100.0, 1.0, 1), close]);
        e.reconcile_external_closes(&[], now).await.unwrap();
        // Booking happens on a later cycle, after the evidence read returns.
        e.reconcile_external_closes(&[], now + chrono::Duration::seconds(70))
            .await
            .unwrap();
        assert_eq!(!pending_external_exists(&e.conn).unwrap(), booked, "delay {delay_ms}");
        drop(e);
        std::fs::remove_file(path).unwrap();
    }
}

// 2026-11-05 AMD: three opening fills average 411.13364; the tracked price is the
// exchange's rounded 411.133, outside a one-part-per-million tolerance.
#[tokio::test]
async fn test_fallback_accepts_rounded_entry_price_only() {
    for (tracked, booked) in [(411.133, true), (411.0, false)] {
        let (mut e, b, path, now) = ef_engine(None, 1.0).await;
        set_shadow_float(&e.conn, &k_entry_px("ETH"), tracked).unwrap();
        let open = |px, qty, tid| ef_fill(now, true, 1.0, px, qty, tid);
        *b.history.lock().unwrap() = Ok(vec![
            open(411.15, 0.64, 1),
            open(411.11, 0.32, 2),
            open(411.06, 0.04, 3),
            ef_fill(now, false, 1.0, 400.0, 1.0, 4),
        ]);
        e.reconcile_external_closes(&[], now).await.unwrap();
        assert_eq!(!pending_external_exists(&e.conn).unwrap(), booked, "tracked {tracked}");
        drop(e);
        std::fs::remove_file(path).unwrap();
    }
}

#[tokio::test]
async fn test_rejected_owned_stop_books_close_from_fills() {
    // 2026-11-05 NBIS: the owned stop reported reduceOnlyRejected after the position closed.
    for status in ["reduceOnlyRejected", "rejected"] {
        for side in [1.0, -1.0] {
            let (mut e, b, path, now) =
                ef_engine(Some(if side > 0.0 { 97.0 } else { 103.0 }), side).await;
            let cloid = ClientOrderId::from_raw(701).to_hex();
            let exit = 100.0 - side * 4.0;
            b.raw_orders.lock().unwrap().insert(cloid.clone(),json!({"status":"order","order":{
                "status":status,"order":{"coin":"ETH","side":if side>0.0 {"A"} else {"B"},
                "reduceOnly":true,"cloid":cloid,"oid":701,"limitPx":"97.0","origSz":"1.0","sz":"1.0"}}}));
            *b.history.lock().unwrap() = Ok(vec![
                ef_fill(now, true, side, 100.0, 1.0, 1),
                ef_fill(now, false, side, exit, 1.0, 2),
            ]);
            e.reconcile_external_closes(&[], now).await.unwrap();
            let (px, kind): (f64, String) = e
                .conn
                .query_row("SELECT exit_price,exit_type FROM trades", [], |r| {
                    Ok((r.get(0)?, r.get(1)?))
                })
                .unwrap();
            assert_eq!(px, exit, "{status}");
            assert_eq!(kind, "external_close");
            assert!(!pending_external_exists(&e.conn).unwrap(), "{status}");
            assert!(!e.external_closes_unknown, "{status}");
            assert!(b.inner.placed_orders.lock().unwrap().is_empty());
            drop(e);
            std::fs::remove_file(path).unwrap();
        }
    }
}

#[tokio::test]
async fn test_manual_close_cancelled_stop_books_profit_loss_and_restarts_once() {
    for side in [1.0, -1.0] {
        for profit in [true, false] {
            for remaining in ["1.0", "0.0"] {
                let (mut e, b, path, now) =
                    ef_engine(Some(if side > 0.0 { 97.0 } else { 103.0 }), side).await;
                let cloid = ClientOrderId::from_raw(701).to_hex();
                let exit = 100.0 + side * if profit { 4.0 } else { -4.0 };
                b.raw_orders.lock().unwrap().insert(cloid.clone(),json!({"status":"order","order":{
                    "status":"reduceOnlyCanceled","order":{"coin":"ETH","side":if side>0.0 {"A"} else {"B"},
                    "reduceOnly":true,"cloid":cloid,"oid":701,"limitPx":"97.0","origSz":"1.0","sz":remaining}}}));
                *b.history.lock().unwrap() = Ok(vec![
                    ef_fill(now, true, side, 100.0, 1.0, 1),
                    ef_fill(now, false, side, exit, 1.0, 2),
                ]);
                let capital_before = get_shadow_str(&e.conn, "capital");
                e.reconcile_external_closes(&[], now).await.unwrap();
                let (px, net, fee, kind): (f64, f64, f64, String) = e
                    .conn
                    .query_row(
                        "SELECT exit_price,pnl,fee_total,exit_type FROM trades",
                        [],
                        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
                    )
                    .unwrap();
                assert_eq!(px, exit);
                let expected_fee = (100.0 + exit) * FEE_TAKER;
                assert!((fee - expected_fee).abs() < 1e-9);
                assert!((net - ((exit - 100.0) * side - expected_fee)).abs() < 1e-9);
                assert_eq!(kind, "external_close");
                assert_eq!(e.breaker.consecutive_losses, if profit { 0 } else { 6 });
                assert!(!pending_external_exists(&e.conn).unwrap());
                assert!(!e.external_closes_unknown);
                assert_eq!(
                    get_shadow_str(&e.conn, "capital"),
                    capital_before,
                    "no second equity deduction"
                );
                drop(e);
                let mut restarted = RealTradingEngine::new(
                    Arc::new(b.clone()),
                    exit_residual_factor(),
                    crate::pool::SqliteUniversePool,
                    db::open_db(&path).unwrap(),
                    &taud01_cfg(),
                )
                .await
                .unwrap();
                restarted
                    .reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
                    .await
                    .unwrap();
                assert_eq!(
                    restarted
                        .conn
                        .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
                        .unwrap(),
                    1
                );
                assert_eq!(
                    restarted.breaker.consecutive_losses,
                    if profit { 0 } else { 6 }
                );
                assert!(b.inner.placed_orders.lock().unwrap().is_empty());
                drop(restarted);
                std::fs::remove_file(path).unwrap();
            }
        }
    }
}

#[tokio::test]
async fn test_manual_close_koru_wire_replays_once_without_touching_account_equity() {
    let path = taud01_db();
    let source = std::env::var_os("XNLH_MANUAL_CLOSE_READONLY_COPY");
    if let Some(source) = &source {
        let source = std::path::Path::new(source).canonicalize().unwrap();
        let allowed = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../../scratch/combined-release/real-only")
            .canonicalize()
            .unwrap();
        assert!(source.starts_with(allowed) && source.file_name().unwrap() == "after.db");
        std::fs::copy(source, &path).unwrap();
    }
    let conn = db::open_db(&path).unwrap();
    let mut pending: PendingExternalClose = serde_json::from_str(include_str!(
        "../../../../archive/docs/manual-close-20261102/pending-anchor.json"
    ))
    .unwrap();
    pending.last_query = None;
    if source.is_none() {
        pending.risk_row_before = 0;
        pending.risk_anchor_id = None;
    }
    save_pending_external(&conn, &pending).unwrap();
    let fills: Vec<hl_client::HlFill> = serde_json::from_str(include_str!(
        "../../../../archive/docs/manual-close-20261102/fills.normalized.json"
    ))
    .unwrap();
    let raw: serde_json::Value = serde_json::from_str(include_str!(
        "../../../../archive/docs/manual-close-20261102/stop-status.raw.json"
    ))
    .unwrap();
    let initial = source.as_ref().map(|_| {
        conn.query_row(
            "SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1",
            [],
            |r| r.get::<_, f64>(0),
        )
        .unwrap()
    });
    let before = conn
        .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
        .unwrap();
    let broker = EfBroker {
        initial_equity: initial,
        inner: AuditMockBroker::new(),
        history: Arc::new(std::sync::Mutex::new(Ok(fills.clone()))),
        raw_orders: Default::default(),
    };
    broker
        .raw_orders
        .lock()
        .unwrap()
        .insert(pending.stop_reference.clone().unwrap(), raw);
    let mut cfg = taud01_cfg();
    cfg.dry_run = true;
    let mut e = RealTradingEngine::new(
        Arc::new(broker.clone()),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();
    let protect = |c: &Connection| {
        c.prepare("SELECT key,value FROM shadow_state WHERE key IN ('peak_equity','capital','kill_switch_stopped','kill_switch_reason','breadth_gate_state','day_start_equity','daily_anchor_day') ORDER BY key").unwrap().query_map([],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?))).unwrap().collect::<rusqlite::Result<Vec<_>>>().unwrap()
    };
    let protected = protect(&e.conn);
    let now = Utc::now().max(pending.detected_at + chrono::Duration::seconds(60));
    e.reconcile_external_closes(&[], now).await.unwrap();
    assert_eq!(
        e.conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        before + 1
    );
    let (px,net,fee,exit_time,kind):(f64,f64,f64,String,String)=e.conn.query_row("SELECT exit_price,pnl,fee_total,exit_time,exit_type FROM trades WHERE symbol='KORU' ORDER BY rowid DESC LIMIT 1",[],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?))).unwrap();
    let closes: Vec<_> = fills.iter().filter(|f| f.dir == "Close Long").collect();
    let qty = closes.iter().map(|f| f.sz).sum::<f64>();
    let weighted = closes.iter().map(|f| f.px * f.sz).sum::<f64>() / qty;
    assert!((qty - pending.quantity.as_f64()).abs() < 1e-9);
    assert!((px - weighted).abs() < 1e-9);
    let expected_fee = (pending.entry_price.as_f64() + weighted) * qty * FEE_TAKER;
    assert!((fee - expected_fee).abs() < 1e-9);
    assert!((net - ((weighted - pending.entry_price.as_f64()) * qty - expected_fee)).abs() < 1e-9);
    assert_eq!(
        exit_time,
        Utc.timestamp_millis_opt(closes.iter().map(|f| f.time_ms).max().unwrap())
            .unwrap()
            .format("%Y-%m-%d %H:%M:%S")
            .to_string()
    );
    assert_eq!(kind, "external_close");
    assert!(net > 0.0);
    assert_eq!(e.breaker.consecutive_losses, 0);
    assert!(!e.external_closes_unknown);
    assert!(!pending_external_exists(&e.conn).unwrap());
    assert_eq!(protect(&e.conn), protected);
    println!("KORU_MANUAL_REPLAY source_copy={} rows={}=>{} exit={} pnl={} configured_fee={} exit_time={}",source.is_some(),before,before+1,px,net,fee,exit_time);
    drop(e);
    let mut restart = RealTradingEngine::new(
        Arc::new(broker.clone()),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &cfg,
    )
    .await
    .unwrap();
    restart
        .reconcile_external_closes(&[], now + chrono::Duration::seconds(60))
        .await
        .unwrap();
    assert_eq!(
        restart
            .conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        before + 1
    );
    assert_eq!(restart.breaker.consecutive_losses, 0);
    assert!(broker.inner.placed_orders.lock().unwrap().is_empty());
    drop(restart);
    std::fs::remove_file(path).unwrap();
}

#[tokio::test]
async fn test_manual_close_cancelled_stop_without_complete_fills_stays_pending() {
    for case in ["empty", "partial", "network_error"] {
        let (mut e, b, path, now) = ef_engine(Some(97.0), 1.0).await;
        let cloid = ClientOrderId::from_raw(701).to_hex();
        b.raw_orders.lock().unwrap().insert(cloid.clone(),json!({"status":"order","order":{
            "status":"reduceOnlyCanceled","order":{"coin":"ETH","side":"A",
            "reduceOnly":true,"cloid":cloid,"oid":701,"limitPx":"97.0","origSz":"1.0","sz":"0.0"}}}));
        *b.history.lock().unwrap() = match case {
            "empty" => Ok(vec![]),
            "partial" => Ok(vec![
                ef_fill(now, true, 1.0, 100.0, 1.0, 1),
                ef_fill(now, false, 1.0, 104.0, 0.35, 2),
            ]),
            _ => Err(anyhow::anyhow!("429 or unavailable history")),
        };
        let capital = get_shadow_str(&e.conn, "capital");
        e.reconcile_external_closes(&[], now).await.unwrap();
        assert_eq!(
            e.conn
                .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            0,
            "{case}"
        );
        assert!(pending_external_exists(&e.conn).unwrap(), "{case}");
        assert!(e.external_closes_unknown, "{case}");
        assert_eq!(e.breaker.consecutive_losses, 5, "{case}");
        assert_eq!(get_shadow_str(&e.conn, "capital"), capital);
        assert!(b.inner.placed_orders.lock().unwrap().is_empty());
        drop(e);
        std::fs::remove_file(path).unwrap();
    }
}

#[tokio::test]
async fn test_reduction_ignores_snapshot_from_prior_position() {
    let (mut e, _b, path, now) = ef_engine(None, -1.0).await;
    e.cached_positions.clear();
    db::clear_position_keys(&e.conn, "ETH").unwrap();
    let entry_time = (now - chrono::Duration::seconds(8)).to_rfc3339();
    db::commit_entry_fill_tx(
        &e.conn,
        &db::EntryFillCommit {
            symbol: "ETH",
            trade_id: "TRD_ETH_NEW",
            direction: -1,
            fill_sz: 2.17,
            fill_px: 100.0,
            sl_pct: 0.03,
            entry_time: &entry_time,
            today_period: "test",
            last_sig_key: "test_signal",
            delete_inflight: false,
        },
    )
    .unwrap();
    let current = taud01_pos("ETH", -2.17);
    e.reconcile_external_reductions(&[current], false, now)
        .await
        .unwrap();
    assert!(load_reductions(&e.conn).unwrap().is_empty());
    assert!(!pending_external_exists(&e.conn).unwrap());

    // The current lifecycle's own entry can still prove a genuine expansion.
    let expanded = taud01_pos("ETH", -2.20);
    assert!(e
        .reconcile_external_reductions(&[expanded], false, now)
        .await
        .is_err());
    assert!(load_reductions(&e.conn).unwrap()[0].quarantined);
    drop(e);
    std::fs::remove_file(path).unwrap();
}

#[tokio::test]
async fn test_reduction_retirement_requires_full_owned_flat_lifecycle() {
    let (mut e, b, path, now) = ef_engine(None, -1.0).await;
    e.bind_cost_scope(hl_client::models::LedgerScope {
        network: "mainnet".into(),
        origin: "https://api.hyperliquid.xyz".into(),
        account: format!("0x{}", "1".repeat(40)),
        abstraction: json!("unifiedAccount"),
    });
    let (entry_time, _) = resolve_entry_time(&e.conn, "ETH", now);
    let cursor = ReductionCursor {
        anchor: PendingExternalClose {
            symbol: Symbol::new("ETH"),
            entry_time,
            detected_at: now,
            direction: -1,
            quantity: Quantity::new(1.0).unwrap(),
            entry_price: Price::new(100.0).unwrap(),
            stop_reference: None,
            last_query: None,
            risk_streak_before: e.breaker.consecutive_losses,
            risk_row_before: 0,
            risk_anchor_id: None,
        },
        remaining: 1.0,
        internal: vec![],
        booked: vec![],
        quarantined: true,
    };
    save_reduction(&e.conn, &cursor).unwrap();
    e.external_reductions.insert("ETH".into(), cursor);
    b.inner.set_positions(vec![taud01_pos("ETH", -1.0)]);
    let exit = now + chrono::Duration::seconds(3);
    reduction_force_internal(&mut e, &b, exit, -1.0, 1.0).await;
    assert_eq!(reduction_rows(&e), 1);
    assert!(pending_external_exists(&e.conn).unwrap());
    let losses = e.breaker.consecutive_losses;

    let open = ef_fill(now, true, -1.0, 100.0, 1.0, 801);
    let close = reduction_internal_fill(exit, -1.0, 1.0, 802);
    let mut unowned_close = close.clone();
    unowned_close.cloid = None;
    *b.history.lock().unwrap() = Ok(vec![open.clone(), unowned_close]);
    assert!(e
        .reconcile_external_reductions(&[], false, exit + chrono::Duration::seconds(1))
        .await
        .is_err());
    assert!(pending_external_exists(&e.conn).unwrap());

    let later = exit + chrono::Duration::seconds(32);
    *b.history.lock().unwrap() = Ok(vec![open, close]);
    assert!(e
        .reconcile_external_reductions(&[], true, later)
        .await
        .is_ok());
    assert!(pending_external_exists(&e.conn).unwrap());
    e.reconcile_external_reductions(&[], false, later)
        .await
        .unwrap();
    assert!(!pending_external_exists(&e.conn).unwrap());
    assert_eq!(reduction_rows(&e), 1);
    assert_eq!(e.breaker.consecutive_losses, losses);
    drop(e);
    std::fs::remove_file(path).unwrap();
}
#[tokio::test]
async fn test_ef_overdue_close_is_booked_when_evidence_arrives_and_moved_aside_when_it_cannot() {
    let (mut e, b, path, now) = ef_engine(None, 1.0).await;
    e.reconcile_external_closes(&[], now).await.unwrap();
    assert!(pending_external_exists(&e.conn).unwrap());
    let later = now + chrono::Duration::hours(UNBOOKED_CLOSE_RELEASE_HOURS);
    e.reconcile_external_closes(&[], later).await.unwrap();
    assert!(!pending_external_exists(&e.conn).unwrap(), "no evidence: moved aside");
    assert_eq!(
        e.conn
            .query_row(
                "SELECT COUNT(*) FROM shadow_state WHERE key GLOB 'unbooked_close_ETH_*'",
                [],
                |r| r.get::<_, i64>(0)
            )
            .unwrap(),
        1
    );
    assert_eq!(e.breaker.consecutive_losses, 5, "the streak does not change");
    assert!(!e.external_closes_unknown);
    drop(e);
    let _ = std::fs::remove_file(path);

    let (mut e, b2, path, now) = ef_engine(None, 1.0).await;
    let _ = b;
    e.reconcile_external_closes(&[], now).await.unwrap();
    *b2.history.lock().unwrap() = Ok(vec![
        ef_fill(now, true, 1.0, 100.0, 1.0, 1),
        ef_fill(now, false, 1.0, 104.0, 1.0, 2),
    ]);
    let later = now + chrono::Duration::hours(UNBOOKED_CLOSE_RELEASE_HOURS);
    e.reconcile_external_closes(&[], later).await.unwrap();
    assert_eq!(
        e.conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        1,
        "late evidence is booked, not discarded"
    );
    assert_eq!(
        e.conn
            .query_row(
                "SELECT COUNT(*) FROM shadow_state WHERE key GLOB 'unbooked_close_*'",
                [],
                |r| r.get::<_, i64>(0)
            )
            .unwrap(),
        0
    );
    drop(e);
    let _ = std::fs::remove_file(path);
}
