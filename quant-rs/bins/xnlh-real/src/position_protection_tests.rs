// Regression coverage for T-AUD-F07/F08/F11/F12. Included inside engine::tests.
#[derive(Clone, Copy)]
enum EntryReply {
    Pending,
    Rejected,
    TransportError,
    ZeroFill,
    InvalidFill(&'static str),
}
struct EntryReplyBroker {
    inner: ExitInspectBroker,
    reply: EntryReply,
}
impl hl_client::Broker for EntryReplyBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        self.inner.get_positions().await
    }
    async fn get_equity(&self) -> Result<HlEquity> {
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
    async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
        if !intent.reduce_only && intent.symbol.as_str() == "XYZ-ARM" {
            self.inner
                .placed_intents
                .lock()
                .unwrap()
                .push(intent.clone());
            let outcome = match self.reply {
                EntryReply::Pending => OrderOutcome::WaitingForFill,
                EntryReply::Rejected => {
                    return Err(
                        hl_client::OrderRejected("explicit exchange rejection".into()).into(),
                    )
                }
                EntryReply::TransportError => anyhow::bail!("acknowledgement lost"),
                EntryReply::ZeroFill => OrderOutcome::Filled {
                    oid: 1,
                    avg_px: "100".into(),
                    total_sz: "0".into(),
                },
                EntryReply::InvalidFill(value) => OrderOutcome::Filled {
                    oid: 1,
                    avg_px: "100".into(),
                    total_sz: value.into(),
                },
            };
            return Ok(OrderExecutionResult {
                symbol: intent.symbol,
                client_order_id: intent.client_order_id,
                outcome,
            });
        }
        self.inner.place_order(intent).await
    }
    async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
        self.inner.cancel_by_cloid(s, c).await
    }
    async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
        self.inner.cancel_by_oid(s, o).await
    }
    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        self.inner.get_open_orders().await
    }
    fn positions_degraded(&self) -> bool {
        false
    }
    async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
        self.inner.update_leverage(s, l, c).await
    }
}

#[tokio::test]
async fn test_taud01_unconfirmed_orders_reserve_slots_and_rejections_release_them() {
    for (reply, expected_requests, pending) in [
        (EntryReply::Pending, 1, true),
        (EntryReply::TransportError, 1, true),
        (EntryReply::InvalidFill("NaN"), 1, true),
        (EntryReply::InvalidFill("-1"), 1, true),
        (EntryReply::InvalidFill("bad"), 1, true),
        (EntryReply::Rejected, 2, false),
        (EntryReply::ZeroFill, 2, false),
    ] {
        let path = taud01_db();
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let inner = ExitInspectBroker {
            placed_intents: intents.clone(),
            should_fail: false,
            fail_error: None,
            mock_positions: Some(Vec::new()),
            mock_open_orders: None,
        };
        let mut engine = RealTradingEngine::new(
            Arc::new(EntryReplyBroker { inner, reply }),
            signal_builder::BreakoutFactor {
                hold_hours: MAX_HOLD_HOURS,
                wick_threshold: WICK_THRESHOLD,
                body_threshold: BODY_THRESHOLD,
                enable_sweep: ENABLE_SWEEP,
            },
            crate::pool::SqliteUniversePool,
            db::open_db(&path).unwrap(),
            &taud01_cfg(),
        )
        .await
        .unwrap();
        let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
        let held = vec![
            taud01_pos("BTC", 0.01),
            taud01_pos("ETH", 0.01),
            taud01_pos("SOL", 0.01),
            taud01_pos("HYPE", 0.01),
        ];
        engine.active_pool = vec!["XYZ-ARM".into(), "XYZ-NBIS".into()];
        engine.incomplete_symbols.clear();
        let mut bars = HashMap::new();
        let mut mids = HashMap::new();
        for sym in &engine.active_pool {
            engine.metas.insert(sym.clone(), AssetMeta::new(2, 4, 10.0));
            let input = taud01_bars(sym, now);
            assert_ne!(engine.factor.evaluate(sym, &input).signal, 0);
            bars.insert(sym.clone(), input);
            mids.insert(sym.clone(), Price::new(200.0).unwrap());
        }
        engine
            .evaluate_entries(
                &held, &mids, 1000.0, now, &bars, true, "ALLOWED", true, false,
            )
            .await
            .unwrap();
        assert_eq!(engine.in_flight_entries.contains("XYZ-ARM"), pending);
        assert_eq!(
            intents
                .lock()
                .unwrap()
                .iter()
                .filter(|i| !i.reduce_only)
                .count(),
            expected_requests
        );
        if pending {
            engine
                .evaluate_entries(
                    &held, &mids, 1000.0, now, &bars, true, "ALLOWED", true, false,
                )
                .await
                .unwrap();
            assert_eq!(
                intents
                    .lock()
                    .unwrap()
                    .iter()
                    .filter(|i| !i.reduce_only)
                    .count(),
                1,
                "unknown acknowledgement cannot be retried as a fresh entry"
            );
        }
        drop(engine);
        let _ = std::fs::remove_file(path);
    }
}
fn taud01_db() -> std::path::PathBuf {
    let p = std::env::temp_dir().join(format!("aud_taud01_{}.db", uuid::Uuid::new_v4())); // @contract-exempt:C-08 cfg(test)-only isolated database filename, never an order id
    let _ = std::fs::remove_file(&p);
    p
}

fn taud01_cfg() -> AppConfig {
    AppConfig {
        data_dir: std::path::PathBuf::from("."),
        alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
        poll_interval_secs: 1,
        allow_default_pool: true,
        dry_run: false,
        allow_short: true,
    }
}

fn taud01_pos(sym: &str, size: f64) -> HlPosition {
    HlPosition {
        symbol: Symbol::new(sym),
        size,
        entry_price: Some(Price::new(100.0).unwrap()),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 0.0,
        max_leverage: 2,
    }
}

/// 记录所有 place_order 的 mock broker (std::sync::Mutex — 用户规则)
struct PositionOrderSpyBroker {
    placed: Arc<std::sync::Mutex<Vec<String>>>,
}

impl hl_client::Broker for PositionOrderSpyBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        Ok(Vec::new())
    }
    async fn get_equity(&self) -> Result<hl_client::HlEquity> {
        Ok(hl_client::HlEquity {
            account_value: 1000.0,
            total_margin_used: 0.0,
            total_ntl_pos: 0.0,
            total_raw_usd: 1000.0,
            withdrawable: 1000.0,
            equity_trusted: true,
            updated_at: chrono::Utc::now(),
        })
    }
    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        Ok(HashMap::new())
    }
    async fn get_candles(&self, _s: &Symbol, _i: &str, _st: i64, _et: i64) -> Result<Vec<Bar>> {
        Ok(Vec::new())
    }
    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        Ok(HashMap::new())
    }
    async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
        self.placed.lock().unwrap().push(format!(
            "{:?}/buy={}/reduce_only={}",
            intent.kind, intent.is_buy, intent.reduce_only
        ));
        Ok(OrderExecutionResult {
            symbol: intent.symbol.clone(),
            client_order_id: intent.client_order_id,
            outcome: OrderOutcome::Filled {
                oid: 1,
                avg_px: "100.0".to_string(),
                total_sz: "1.0".to_string(),
            },
        })
    }
    async fn cancel_by_cloid(&self, _s: &Symbol, _c: ClientOrderId) -> Result<CancelOutcome> {
        Ok(CancelOutcome::Cancelled)
    }
    async fn cancel_by_oid(&self, _s: &Symbol, _o: u64) -> Result<CancelOutcome> {
        Ok(CancelOutcome::Cancelled)
    }
    async fn get_open_orders(&self) -> Result<Vec<hl_client::HlOpenOrder>> {
        Ok(Vec::new())
    }
    fn positions_degraded(&self) -> bool {
        false
    }
    async fn update_leverage(&self, _s: &Symbol, _l: u32, _c: bool) -> Result<()> {
        Ok(())
    }
}

/// 造能真正触发 breakout 多头信号的 1H K 线。
///
/// 依据 signal_builder::build_breakout_opening_signal_inner 的判定:
///   - 只在 session_hours (美股 13-20 UTC) 内找信号, entry_hours = 14-16
///   - range_high/low 取当日 session 第一根的 high/low
///   - is_bull_break = close > range_high && body_ratio > 0.55 && close > ema_9
/// 所以: 首根压住 high, 之后在 entry hour 用一根大阳线 (实体占比 > 55%,
/// 几乎无上下影) 冲破 range_high。
fn taud01_bars(sym: &str, now: chrono::DateTime<chrono::Utc>) -> Vec<quant_core::Bar> {
    let mut bars: Vec<quant_core::Bar> = Vec::new();
    // 从 3 天前的 13:00 UTC 开始, 覆盖多个美股 session
    // 必须对齐到交易日: signal_builder 跳过周末 (wd>=5), 用周三起算保证有交易日
    use chrono::Datelike;
    let mut start_day = (now - chrono::Duration::days(5)).date_naive();
    while start_day.weekday().num_days_from_monday() >= 5 {
        start_day -= chrono::Duration::days(1);
    }
    let start = start_day.and_hms_opt(13, 0, 0).unwrap();
    let mut t = chrono::DateTime::<chrono::Utc>::from_naive_utc_and_offset(start, chrono::Utc);
    let end = now;
    let mut day_first_high: Option<f64> = None;
    let mut cur_day = t.date_naive();
    let mut i = 0usize;
    while t <= end {
        if t.date_naive() != cur_day {
            cur_day = t.date_naive();
            day_first_high = None;
        }
        let hr = t.hour();
        let in_session = (13..=20).contains(&hr);
        let in_entry = (14..=16).contains(&hr);
        let (open, high, low, close) = if in_session {
            match day_first_high {
                None => {
                    // 当日 session 首根: 压住区间 (high 固定 100)
                    day_first_high = Some(100.0);
                    (99.0, 100.0, 98.0, 99.0)
                }
                Some(rh) if in_entry => {
                    // entry hour: 大阳线突破 (实体 2.0, 影线各 0.05 -> body_ratio≈0.95)
                    let o = rh + 1.0;
                    let c = rh + 3.0;
                    (o, c + 0.05, o - 0.05, c)
                }
                Some(_) => (103.0, 104.0, 102.0, 103.0),
            }
        } else {
            (100.0, 100.5, 99.5, 100.0)
        };
        bars.push(quant_core::Bar {
            symbol: sym.to_string(),
            timestamp: t,
            open,
            high,
            low,
            close,
            volume: 1000.0,
        });
        t += chrono::Duration::hours(1);
        i += 1;
        if i > 400 {
            break;
        }
    }
    // 因子只读 signals.last() — 末尾必须是一根有效突破 entry。
    // 找到最后一个交易日, 在其 entry hour (14-16) 收尾:
    //   首根压区间 high=100, 紧跟一根大阳线 close=103 > 100, body_ratio≈1。
    if let Some(last_day) = bars.last().map(|b| b.timestamp.date_naive()) {
        bars.retain(|b| b.timestamp.date_naive() != last_day);
        let base = chrono::DateTime::<chrono::Utc>::from_naive_utc_and_offset(
            last_day.and_hms_opt(13, 0, 0).unwrap(),
            chrono::Utc,
        );
        bars.push(quant_core::Bar {
            symbol: sym.to_string(),
            timestamp: base,
            open: 99.0,
            high: 100.0,
            low: 98.0,
            close: 99.0,
            volume: 1000.0,
        });
        bars.push(quant_core::Bar {
            symbol: sym.to_string(),
            timestamp: base + chrono::Duration::hours(1),
            open: 101.0,
            high: 103.0,
            low: 101.0,
            close: 103.0,
            volume: 1000.0,
        });
    }
    bars
}

async fn taud01_engine(
    path: &std::path::Path,
) -> (
    RealTradingEngine<
        PositionOrderSpyBroker,
        signal_builder::BreakoutFactor,
        crate::pool::SqliteUniversePool,
    >,
    Arc<std::sync::Mutex<Vec<String>>>,
) {
    let placed = Arc::new(std::sync::Mutex::new(Vec::new()));
    let broker = PositionOrderSpyBroker {
        placed: placed.clone(),
    };
    let cfg = taud01_cfg();
    let engine = RealTradingEngine::new(
        Arc::new(broker),
        signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        },
        crate::pool::SqliteUniversePool,
        db::open_db(path).unwrap(),
        &cfg,
    )
    .await
    .unwrap();
    (engine, placed)
}

// ─────────── B1: 换池后旧仓退出不受新池限制 ───────────

#[tokio::test]
async fn test_taud01_take_profit_is_not_a_stop_loss() {
    // A foreign TP must not suppress local protection when SL replacement fails.
    let path = tfix03_test_db_path();
    let conn = db::open_db(&path).unwrap();
    let cfg = AppConfig {
        data_dir: std::path::PathBuf::from("."),
        alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
        poll_interval_secs: 1,
        allow_default_pool: true,
        dry_run: false,
        allow_short: true,
    };
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let pos = HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 5.0,
        max_leverage: 2,
    };
    let valid_order = HlOpenOrder {
        symbol: Symbol::new(sym),
        oid: 9999,
        limit_px: Price::new(110.0).unwrap(),
        quantity: Quantity::new(1.0).unwrap(),
        side: "A".to_string(),
        timestamp_ms: 1000,
        is_trigger: true,
        trigger_condition: Some("Price above 110.0".to_string()),
        cloid: Some(ClientOrderId::from_raw(13).to_hex()),
        reduce_only: true,
    };
    let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
    let broker = StopFailureBroker {
        inner: ExitInspectBroker {
            placed_intents: intents.clone(),
            should_fail: false,
            fail_error: None,
            mock_positions: Some(vec![pos.clone()]),
            mock_open_orders: Some(vec![valid_order]), // only a foreign take-profit remains
        },
    };
    let mut engine = RealTradingEngine::new(
        Arc::new(broker),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    // 锁定美股盘中有效交易时间 (夏令时 15:00 UTC)，避免非交易时段误触发 is_eod 导致发出 EOD 市价单
    let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
    set_shadow_str(
        &engine.conn,
        &k_sl_cloid(sym),
        &ClientOrderId::from_raw(12).to_hex(),
    )
    .unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
    set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();

    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(96.0).unwrap());

    // Reconciliation sees only the foreign TP, and the simulated SL replacement fails.
    let _ = engine.evaluate_exits_and_risk(t0, false).await;
    assert!(
        !engine.live_exchange_sls.contains(sym),
        "foreign TP must not confirm the failed SL"
    );

    // 清空前序 intents 计数 (只关注当前 evaluate_exits 决策)
    intents.lock().unwrap().clear();

    // With no confirmed SL, crossing 97 must submit the local reduce-only exit.
    let _ = engine.evaluate_exits(&[pos], &mids, t0).await;
    assert_ne!(
        intents.lock().unwrap().len(),
        0,
        "with only TP and failed SL repair the local stop must still close"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

#[tokio::test]
async fn test_taud01_degraded_entry_refresh_keeps_unknown_positions() {
    let path = tfix03_test_db_path();
    let cfg = AppConfig {
        data_dir: ".".into(),
        alpha_db_path: "data/alpha_os.db".into(),
        poll_interval_secs: 1,
        allow_default_pool: true,
        dry_run: false,
        allow_short: true,
    };
    let mut engine = RealTradingEngine::new(
        Arc::new(DegradedBroker),
        signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        },
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &cfg,
    )
    .await
    .unwrap();
    let held = vec![tfix03_long_position("XYZ-ARM")];
    engine.cached_positions = held.clone();
    engine
        .evaluate_entries(
            &held,
            &HashMap::new(),
            500.0,
            Utc::now(),
            &HashMap::new(),
            false,
            "test_gate_closed",
            false,
            false,
        )
        .await
        .unwrap();
    let retained = engine.cached_positions.len();
    drop(engine);
    let _ = std::fs::remove_file(path);
    println!("degraded_cache: retained={retained} expected=1");
    assert_eq!(
        retained, 1,
        "unavailable DEX position must remain protected by cached WS exit"
    );
}

#[tokio::test]
async fn test_taud01_same_cycle_respects_max_positions_after_fills() {
    let path = taud01_db();
    let (mut engine, placed) = taud01_engine(&path).await;
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let held = vec![
        taud01_pos("BTC", 0.01),
        taud01_pos("ETH", 0.01),
        taud01_pos("SOL", 0.01),
        taud01_pos("HYPE", 0.01),
    ];
    engine.active_pool = vec!["XYZ-ARM".into(), "XYZ-NBIS".into()];
    engine.incomplete_symbols.clear();
    let mut bars = HashMap::new();
    let mut mids = HashMap::new();
    for sym in &engine.active_pool {
        engine.metas.insert(sym.clone(), AssetMeta::new(2, 4, 10.0));
        let input = taud01_bars(sym, now);
        assert_ne!(engine.factor.evaluate(sym, &input).signal, 0);
        bars.insert(sym.clone(), input);
        mids.insert(sym.clone(), Price::new(200.0).unwrap());
    }
    engine
        .evaluate_entries(
            &held,
            &mids,
            1000.0,
            now,
            &bars,
            true,
            "ALLOWED",
            true,
            held.len() >= MAX_POSITIONS,
        )
        .await
        .unwrap();
    let entries = placed
        .lock()
        .unwrap()
        .iter()
        .filter(|item| item.ends_with("reduce_only=false"))
        .count();
    drop(engine);
    let _ = std::fs::remove_file(path);
    println!("max_positions: existing=4 filled_new_symbols={entries} expected_at_most=1");
    assert!(
        entries <= 1,
        "max-five limit must be reevaluated after a successful fill within a cycle"
    );
}

struct AuditDegradedReduceBroker {
    inner: ExitInspectBroker,
}
impl hl_client::Broker for AuditDegradedReduceBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        self.inner.get_positions().await
    }
    async fn get_equity(&self) -> Result<HlEquity> {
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
    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        self.inner.get_open_orders().await
    }
    fn positions_degraded(&self) -> bool {
        true
    }
    async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
        self.inner.update_leverage(s, l, c).await
    }
}
#[tokio::test]
async fn test_taud01_reduce_only_rejection_does_not_treat_degraded_empty_as_flat() {
    let path = taud01_db();
    let broker = AuditDegradedReduceBroker {
        inner: ExitInspectBroker {
            placed_intents: Arc::new(std::sync::Mutex::new(Vec::new())),
            should_fail: true,
            fail_error: None,
            mock_positions: Some(Vec::new()),
            mock_open_orders: None,
        },
    };
    let mut engine = RealTradingEngine::new(
        Arc::new(broker),
        signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        },
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let held = vec![taud01_pos("XYZ-ARM", 1.0)];
    engine.cached_positions = held.clone();
    set_shadow_str(
        &engine.conn,
        &k_entry_time("XYZ-ARM"),
        &(now - chrono::Duration::minutes(30)).to_rfc3339(),
    )
    .unwrap();
    let mids = HashMap::from([("XYZ-ARM".to_string(), Price::new(95.0).unwrap())]);
    engine.evaluate_exits(&held, &mids, now).await.unwrap();
    let retained = engine.cached_positions.len();
    let key_exists = get_shadow_str(&engine.conn, &k_entry_time("XYZ-ARM")).is_some();
    drop(engine);
    let _ = std::fs::remove_file(path);
    println!(
        "reduce_only_degraded: retained={retained} entry_key_exists={key_exists} expected=1,true"
    );
    assert_eq!(
        retained, 1,
        "missing position in a degraded scan cannot prove exchange flat"
    );
    assert!(key_exists);
}

struct StopFailureBroker {
    inner: ExitInspectBroker,
}
impl hl_client::Broker for StopFailureBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        self.inner.get_positions().await
    }
    async fn get_equity(&self) -> Result<HlEquity> {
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
        if matches!(i.kind, OrderKind::Trigger { .. }) {
            anyhow::bail!("simulated SL arm failure");
        }
        self.inner.place_order(i).await
    }
    async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
        self.inner.cancel_by_cloid(s, c).await
    }
    async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
        self.inner.cancel_by_oid(s, o).await
    }
    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        self.inner.get_open_orders().await
    }
    fn positions_degraded(&self) -> bool {
        false
    }
    async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
        self.inner.update_leverage(s, l, c).await
    }
}

#[test]
fn test_taud01_owned_stop_matrix() {
    let id = ClientOrderId::from_raw(12).to_hex();
    let pos = taud01_pos("XYZ-ARM", 1.0);
    let valid = HlOpenOrder {
        symbol: pos.symbol.clone(),
        oid: 1,
        limit_px: Price::new(97.0).unwrap(),
        quantity: Quantity::new(1.0).unwrap(),
        side: "A".into(),
        timestamp_ms: 1,
        is_trigger: true,
        trigger_condition: Some("Price below 97.0".into()),
        cloid: Some(id.clone()),
        reduce_only: true,
    };
    let stop = Price::new(97.0).unwrap();
    assert!(confirms_owned_stop(&valid, &pos, &id, stop));
    let mut changed = valid.clone();
    changed.cloid = Some(ClientOrderId::from_raw(13).to_hex());
    assert!(!confirms_owned_stop(&changed, &pos, &id, stop));
    changed = valid.clone();
    changed.side = "B".into();
    assert!(!confirms_owned_stop(&changed, &pos, &id, stop));
    changed = valid.clone();
    changed.quantity = Quantity::new(0.4).unwrap();
    assert!(!confirms_owned_stop(&changed, &pos, &id, stop));
    changed = valid.clone();
    changed.trigger_condition = Some("Price above 110.0".into());
    assert!(!confirms_owned_stop(&changed, &pos, &id, stop));
    changed = valid.clone();
    changed.trigger_condition = None;
    assert!(!confirms_owned_stop(&changed, &pos, &id, stop));
    changed = valid.clone();
    changed.trigger_condition = Some("Price below 95.0".into());
    assert!(!confirms_owned_stop(&changed, &pos, &id, stop));
    changed = valid.clone();
    changed.reduce_only = false;
    assert!(!confirms_owned_stop(&changed, &pos, &id, stop));
    changed = valid.clone();
    changed.quantity = Quantity::new(2.0).unwrap();
    assert!(confirms_owned_stop(&changed, &pos, &id, stop));
    changed = valid.clone();
    changed.cloid = Some(id.trim_start_matches("0x").into());
    assert!(confirms_owned_stop(&changed, &pos, &id, stop));
    let short = taud01_pos("XYZ-ARM", -1.0);
    changed = valid.clone();
    changed.side = "B".into();
    changed.trigger_condition = Some("Price above 103.0".into());
    assert!(confirms_owned_stop(
        &changed,
        &short,
        &id,
        Price::new(103.0).unwrap()
    ));
    changed.trigger_condition = Some("Price below 90.0".into());
    assert!(!confirms_owned_stop(
        &changed,
        &short,
        &id,
        Price::new(103.0).unwrap()
    ));
    changed = valid;
    changed.trigger_condition = Some("Price below 100.2".into());
    assert!(
        confirms_owned_stop(&changed, &pos, &id, Price::new(100.2).unwrap()),
        "long breakeven SL above entry is valid"
    );
}

#[tokio::test]
async fn test_taud01_partial_views_merge_and_complete_views_replace() {
    let path = taud01_db();
    let (mut engine, _) = taud01_engine(&path).await;
    engine.cached_positions = vec![taud01_pos("XYZ-ARM", 1.0), taud01_pos("XYZ-NBIS", 2.0)];
    engine.in_flight_entries = HashSet::from(["SOL".into(), "HYPE".into()]);
    engine.update_cached_positions(&[taud01_pos("XYZ-ARM", 0.5), taud01_pos("SOL", 1.0)], true);
    assert_eq!(engine.cached_positions.len(), 3);
    assert!(engine
        .cached_positions
        .iter()
        .any(|p| p.symbol.as_str() == "XYZ-NBIS" && p.size == 2.0));
    assert!(engine
        .cached_positions
        .iter()
        .any(|p| p.symbol.as_str() == "XYZ-ARM" && p.size == 0.5));
    assert!(!engine.in_flight_entries.contains("SOL"));
    assert!(
        engine.in_flight_entries.contains("HYPE"),
        "absence does not settle unknown submission"
    );
    engine.update_cached_positions(&[taud01_pos("XYZ-ARM", 0.5)], false);
    assert_eq!(engine.cached_positions.len(), 1);
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_taud03_one_exit_publishes_survivors_and_same_second_final_flat() {
    let path = taud01_db();
    let broker = PositionOrderSpyBroker { placed: Arc::new(std::sync::Mutex::new(Vec::new())) };
    let mut engine = RealTradingEngine::new(Arc::new(broker),
        signal_builder::BreakoutFactor { hold_hours: MAX_HOLD_HOURS, wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD, enable_sweep: ENABLE_SWEEP },
        crate::pool::SqliteUniversePool, db::open_db(&path).unwrap(), &taud01_cfg()).await.unwrap();
    engine.breaker.trip(&engine.conn, "audit manual stop".into(), Utc::now());
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let positions = vec![taud01_pos("XYZ-ARM", 1.0), taud01_pos("XYZ-NBIS", 1.0)];
    for p in &positions {
        set_shadow_float(&engine.conn, &k_entry_px(p.symbol.as_str()), 100.0).unwrap();
        set_shadow_float(&engine.conn, &k_sl_pct(p.symbol.as_str()), 0.03).unwrap();
        set_shadow_float(&engine.conn, &k_peak(p.symbol.as_str()), 100.0).unwrap();
        set_shadow_str(&engine.conn, &k_entry_time(p.symbol.as_str()), &now.to_rfc3339()).unwrap();
    }
    let mut mids = HashMap::from([
        ("XYZ-ARM".to_string(), Price::new(96.0).unwrap()),
        ("XYZ-NBIS".to_string(), Price::new(100.0).unwrap()),
    ]);
    engine.evaluate_exits(&positions, &mids, now).await.unwrap();
    let rows: Vec<(String,f64)> = engine.conn.prepare("SELECT symbol,size FROM position_snapshots WHERE ts=(SELECT MAX(ts) FROM position_snapshots)")
        .unwrap().query_map([],|r| Ok((r.get(0)?,r.get(1)?))).unwrap().map(|r|r.unwrap()).collect();
    assert_eq!(rows, vec![("XYZ-NBIS".into(),1.0)]);
    let survivors = engine.cached_positions.clone();
    mids.insert("XYZ-NBIS".into(), Price::new(96.0).unwrap());
    engine.evaluate_exits(&survivors, &mids, now).await.unwrap();
    let rows: Vec<String> = engine.conn.prepare("SELECT symbol FROM position_snapshots WHERE ts=(SELECT MAX(ts) FROM position_snapshots)")
        .unwrap().query_map([],|r|r.get(0)).unwrap().map(|r|r.unwrap()).collect();
    assert_eq!(rows, vec!["__FLAT__"]);
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_taud03_partial_close_keeps_remaining_size_in_full_batch() {
    let path = taud01_db();
    let broker = PositionOrderSpyBroker { placed: Arc::new(std::sync::Mutex::new(Vec::new())) };
    let mut engine = RealTradingEngine::new(Arc::new(broker),
        signal_builder::BreakoutFactor { hold_hours: MAX_HOLD_HOURS, wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD, enable_sweep: ENABLE_SWEEP },
        crate::pool::SqliteUniversePool, db::open_db(&path).unwrap(), &taud01_cfg()).await.unwrap();
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let positions = vec![taud01_pos("XYZ-ARM",2.0), taud01_pos("XYZ-NBIS",1.0)];
    for p in &positions {
        set_shadow_float(&engine.conn, &k_entry_px(p.symbol.as_str()), 100.0).unwrap();
        set_shadow_float(&engine.conn, &k_sl_pct(p.symbol.as_str()), 0.03).unwrap();
        set_shadow_float(&engine.conn, &k_peak(p.symbol.as_str()), 100.0).unwrap();
        set_shadow_str(&engine.conn, &k_entry_time(p.symbol.as_str()), &now.to_rfc3339()).unwrap();
    }
    let mids = HashMap::from([("XYZ-ARM".into(),Price::new(96.0).unwrap()), ("XYZ-NBIS".into(),Price::new(100.0).unwrap())]);
    engine.evaluate_exits(&positions,&mids,now).await.unwrap();
    assert_eq!(engine.cached_positions.len(),2);
    let size: f64 = engine.conn.query_row("SELECT size FROM position_snapshots WHERE symbol='XYZ-ARM'",[],|r|r.get(0)).unwrap();
    assert_eq!(size,1.0);
    assert!(get_shadow_str(&engine.conn,&k_entry_time("XYZ-ARM")).is_some());
    drop(engine);
    let _ = std::fs::remove_file(path);
}

struct LeverageSpyBroker(Arc<std::sync::Mutex<u32>>);
impl hl_client::Broker for LeverageSpyBroker {
    fn positions_degraded(&self) -> bool { false }
    async fn get_positions(&self) -> Result<Vec<HlPosition>> { hl_client::NullBroker.get_positions().await }
    async fn get_equity(&self) -> Result<HlEquity> { hl_client::NullBroker.get_equity().await }
    async fn get_all_mids(&self) -> Result<HashMap<String,Price>> { hl_client::NullBroker.get_all_mids().await }
    async fn get_candles(&self,s:&Symbol,i:&str,a:i64,b:i64)->Result<Vec<Bar>> { hl_client::NullBroker.get_candles(s,i,a,b).await }
    async fn get_asset_metas(&self)->Result<HashMap<String,AssetMeta>> { hl_client::NullBroker.get_asset_metas().await }
    async fn place_order(&self,i:OrderIntent)->Result<OrderExecutionResult> { *self.0.lock().unwrap()+=1; hl_client::NullBroker.place_order(i).await }
    async fn cancel_by_cloid(&self,s:&Symbol,c:ClientOrderId)->Result<CancelOutcome> { *self.0.lock().unwrap()+=1; hl_client::NullBroker.cancel_by_cloid(s,c).await }
    async fn cancel_by_oid(&self,s:&Symbol,o:u64)->Result<CancelOutcome> { *self.0.lock().unwrap()+=1; hl_client::NullBroker.cancel_by_oid(s,o).await }
    async fn get_open_orders(&self)->Result<Vec<HlOpenOrder>> { hl_client::NullBroker.get_open_orders().await }
    async fn update_leverage(&self,s:&Symbol,l:u32,c:bool)->Result<()> { *self.0.lock().unwrap()+=1; hl_client::NullBroker.update_leverage(s,l,c).await }
}

#[tokio::test]
async fn test_taud03_dry_run_constructor_never_writes_exchange() {
    let path=taud01_db();
    let writes=Arc::new(std::sync::Mutex::new(0));
    let mut cfg=taud01_cfg();
    cfg.dry_run=true;
    let engine=RealTradingEngine::new(Arc::new(LeverageSpyBroker(writes.clone())),
        signal_builder::BreakoutFactor { hold_hours: MAX_HOLD_HOURS, wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD, enable_sweep: ENABLE_SWEEP },
        crate::pool::SqliteUniversePool, db::open_db(&path).unwrap(), &cfg).await.unwrap();
    assert_eq!(*writes.lock().unwrap(),0);
    drop(engine);
    let _=std::fs::remove_file(path);
}

#[test]
fn test_taud03_snapshot_batch_failure_rolls_back_same_second_replacement() {
    let path=taud01_db();
    let conn=db::open_db(&path).unwrap();
    let snapshot=db::PositionSnapshot { ts:"2026-10-13 12:00:00".into(),symbol:"ARM".into(),
        size:1.0,entry_price:100.0,mark_price:100.0,notional:100.0,notional_pct:10.0,equity:1000.0 };
    db::insert_position_snapshots(&conn,std::slice::from_ref(&snapshot)).unwrap();
    conn.execute_batch("CREATE TRIGGER reject_bad_snapshot BEFORE INSERT ON position_snapshots WHEN NEW.symbol='FAIL' BEGIN SELECT RAISE(ABORT,'injected failure'); END;").unwrap();
    let mut bad=snapshot.clone();
    bad.symbol="FAIL".into();
    assert!(db::insert_position_snapshots(&conn,&[snapshot,bad]).is_err());
    let (symbol,count):(String,u32)=conn.query_row("SELECT symbol,COUNT(*) FROM position_snapshots",[],|r|Ok((r.get(0)?,r.get(1)?))).unwrap();
    assert_eq!((symbol,count),("ARM".into(),1));
    drop(conn); let _=std::fs::remove_file(path);
}

// -----------------------------------------------------------------------------
// T-FIX-20261016-SL-01: 订单查询失败状态未知与本地软止损兜底回归验证
// -----------------------------------------------------------------------------
struct Stop01SpyBroker {
    positions: Arc<std::sync::Mutex<Vec<HlPosition>>>,
    mids: Arc<std::sync::Mutex<HashMap<String, Price>>>,
    open_orders_mock: Arc<std::sync::Mutex<Result<Vec<HlOpenOrder>>>>,
    placed_intents: Arc<std::sync::Mutex<Vec<OrderIntent>>>,
}

impl hl_client::Broker for Stop01SpyBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        Ok(self.positions.lock().unwrap().clone())
    }
    async fn get_equity(&self) -> Result<HlEquity> {
        Ok(HlEquity {
            account_value: 1000.0,
            total_raw_usd: 1000.0,
            total_margin_used: 10.0,
            total_ntl_pos: 100.0,
            withdrawable: 1000.0,
            equity_trusted: true,
            updated_at: Utc::now(),
        })
    }
    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        Ok(self.mids.lock().unwrap().clone())
    }
    async fn get_candles(&self, s: &Symbol, i: &str, st: i64, et: i64) -> Result<Vec<Bar>> {
        hl_client::NullBroker.get_candles(s, i, st, et).await
    }
    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        hl_client::NullBroker.get_asset_metas().await
    }
    async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
        self.placed_intents.lock().unwrap().push(intent.clone());
        Ok(OrderExecutionResult {
            symbol: intent.symbol,
            client_order_id: intent.client_order_id,
            outcome: OrderOutcome::Filled {
                oid: 8888,
                avg_px: intent
                    .price
                    .map(|p| p.as_f64().to_string())
                    .unwrap_or_else(|| "100.0".to_string()),
                total_sz: intent.quantity.as_f64().to_string(),
            },
        })
    }
    async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
        hl_client::NullBroker.cancel_by_cloid(s, c).await
    }
    async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
        hl_client::NullBroker.cancel_by_oid(s, o).await
    }
    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        match &*self.open_orders_mock.lock().unwrap() {
            Ok(orders) => Ok(orders.clone()),
            Err(e) => anyhow::bail!("{}", e),
        }
    }
    fn positions_degraded(&self) -> bool {
        false
    }
    async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
        hl_client::NullBroker.update_leverage(s, l, c).await
    }
}

/// 验收用例 1: 多头与空头在查询未知时的软止损解除抑制与恢复处理 (入口 expect, 时点推进防 trade_id 碰撞)
#[tokio::test]
async fn test_stop01_query_unknown_unsuppresses_local_stops_for_long_and_short() {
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
    let pos_long = taud01_pos(sym, 1.0);
    let valid_sl_order = HlOpenOrder {
        symbol: Symbol::new(sym),
        oid: 1001,
        limit_px: Price::new(97.0).unwrap(),
        quantity: Quantity::new(1.0).unwrap(),
        side: "A".to_string(),
        timestamp_ms: 1000,
        is_trigger: true,
        trigger_condition: Some("Price below 97.0".to_string()),
        cloid: Some("0x11111111111111111111111111111111".to_string()),
        reduce_only: true,
    };

    let positions_mock = Arc::new(std::sync::Mutex::new(vec![pos_long.clone()]));
    let mids_mock = Arc::new(std::sync::Mutex::new(HashMap::new()));
    let open_orders_mock = Arc::new(std::sync::Mutex::new(Ok(vec![valid_sl_order.clone()])));
    let placed_intents = Arc::new(std::sync::Mutex::new(Vec::new()));

    let broker = Arc::new(Stop01SpyBroker {
        positions: positions_mock.clone(),
        mids: mids_mock.clone(),
        open_orders_mock: open_orders_mock.clone(),
        placed_intents: placed_intents.clone(),
    });

    let mut engine = RealTradingEngine::new(
        broker,
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .expect("engine initialization must succeed");

    let mut t = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let t_entry = t - chrono::Duration::hours(1);
    set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), "0x11111111111111111111111111111111").unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
    set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();
    set_shadow_str(&engine.conn, &k_entry_time(sym), &t_entry.to_rfc3339()).unwrap();

    // 阶段 1: 多头正常在位确认 (mid 100.0)
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(100.0).unwrap());
    engine.evaluate_exits_and_risk(t, false).await.expect("cycle 1 must succeed");
    assert!(!engine.orders_query_unknown, "查询正常时未知状态为 false");
    assert!(engine.live_exchange_sls.contains(sym), "有效 SL 确认武装");
    assert_eq!(placed_intents.lock().unwrap().len(), 0);

    // 阶段 2: 查询失败 (Err 429) + 跌破止损线 (mid 96.0 < 97.0)
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(96.0).unwrap());
    *open_orders_mock.lock().unwrap() = Err(anyhow::anyhow!("429 Too Many Requests"));
    placed_intents.lock().unwrap().clear();

    engine.evaluate_exits_and_risk(t, false).await.expect("cycle 2 with query error must succeed");
    assert!(engine.orders_query_unknown, "Err 发生时进入未知状态");
    assert!(engine.live_exchange_sls.is_empty(), "未知时旧存活缓存必须清空");

    // 期待正确行为: 本地软止损解除抑制，成功发出 IOC 平多单！
    let exit_orders: Vec<OrderIntent> = placed_intents
        .lock()
        .unwrap()
        .iter()
        .filter(|i| i.reduce_only && matches!(i.kind, hl_client::OrderKind::Limit { .. }))
        .cloned()
        .collect();
    assert_eq!(exit_orders.len(), 1, "查询未知且破位时，本地软止损必须立即发出平仓单");
    assert_eq!(exit_orders[0].symbol.as_str(), sym);
    assert!(!exit_orders[0].is_buy, "平多单为卖出 (is_buy == false)");
    assert_eq!(exit_orders[0].kind, hl_client::OrderKind::Limit { tif: hl_client::OrderTif::Ioc });
    assert_eq!(exit_orders[0].quantity, Quantity::new(1.0).unwrap());

    // 阶段 3: 查询恢复且链上有单 (Ok), 推进 1 秒
    t += chrono::Duration::seconds(1);
    *open_orders_mock.lock().unwrap() = Ok(vec![valid_sl_order.clone()]);
    placed_intents.lock().unwrap().clear();
    engine.evaluate_exits_and_risk(t, false).await.expect("cycle 3 must succeed");
    assert!(!engine.orders_query_unknown, "查询恢复后未知标志消除");
    // 已平仓标的绝不补挂孤儿单
    let orphan_arms: Vec<OrderIntent> = placed_intents
        .lock()
        .unwrap()
        .iter()
        .filter(|i| matches!(i.kind, hl_client::OrderKind::Trigger { .. }))
        .cloned()
        .collect();
    assert_eq!(orphan_arms.len(), 0, "已平仓标的绝不得补挂孤儿 SL");

    // -------------------------------------------------------------------------
    // 阶段 4: 空头仓位验证 (推进 1 小时, 避免同秒 trade_id 碰撞)
    // -------------------------------------------------------------------------
    t += chrono::Duration::hours(1);
    let t_entry_short = t - chrono::Duration::hours(1);
    let pos_short = taud01_pos(sym, -1.0);
    *positions_mock.lock().unwrap() = vec![pos_short.clone()];
    let short_sl_order = HlOpenOrder {
        symbol: Symbol::new(sym),
        oid: 2001,
        limit_px: Price::new(103.0).unwrap(),
        quantity: Quantity::new(1.0).unwrap(),
        side: "B".to_string(),
        timestamp_ms: 2000,
        is_trigger: true,
        trigger_condition: Some("Price above 103.0".to_string()),
        cloid: Some("0x22222222222222222222222222222222".to_string()),
        reduce_only: true,
    };
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), "0x22222222222222222222222222222222").unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 103.0).unwrap();
    set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();
    set_shadow_str(&engine.conn, &k_entry_time(sym), &t_entry_short.to_rfc3339()).unwrap();

    // 空头在位确认
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(100.0).unwrap());
    *open_orders_mock.lock().unwrap() = Ok(vec![short_sl_order.clone()]);
    placed_intents.lock().unwrap().clear();
    engine.evaluate_exits_and_risk(t, false).await.expect("short cycle 1 must succeed");
    assert!(!engine.orders_query_unknown);
    assert!(engine.live_exchange_sls.contains(sym));

    // 空头查询 Err + 价格涨破止损 (mid 104.0 > 103.0)
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(104.0).unwrap());
    *open_orders_mock.lock().unwrap() = Err(anyhow::anyhow!("429 Rate limited"));
    placed_intents.lock().unwrap().clear();
    engine.evaluate_exits_and_risk(t, false).await.expect("short cycle 2 must succeed");
    assert!(engine.orders_query_unknown);

    // 期待正确行为: 本地发出平空单
    let short_exits: Vec<OrderIntent> = placed_intents
        .lock()
        .unwrap()
        .iter()
        .filter(|i| i.reduce_only && matches!(i.kind, hl_client::OrderKind::Limit { .. }))
        .cloned()
        .collect();
    assert_eq!(short_exits.len(), 1, "空头在未知破位时必须发出平仓单");
    assert!(short_exits[0].is_buy, "平空单为买入 (is_buy == true)");
    assert_eq!(short_exits[0].kind, hl_client::OrderKind::Limit { tif: hl_client::OrderTif::Ioc });
    assert_eq!(short_exits[0].quantity, Quantity::new(1.0).unwrap());

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 验收用例 2: 结构止损比固定 3% 更紧时，在未知状态下优先触发更紧的结构兜底
#[tokio::test]
async fn test_stop01_structural_stop_tighter_than_fixed_triggers_in_unknown() {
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
    let pos_long = taud01_pos(sym, 1.0);

    let positions_mock = Arc::new(std::sync::Mutex::new(vec![pos_long.clone()]));
    let mids_mock = Arc::new(std::sync::Mutex::new(HashMap::new()));
    let open_orders_mock = Arc::new(std::sync::Mutex::new(Err(anyhow::anyhow!("500 Internal Error"))));
    let placed_intents = Arc::new(std::sync::Mutex::new(Vec::new()));

    let broker = Arc::new(Stop01SpyBroker {
        positions: positions_mock.clone(),
        mids: mids_mock.clone(),
        open_orders_mock: open_orders_mock.clone(),
        placed_intents: placed_intents.clone(),
    });

    let mut engine = RealTradingEngine::new(
        broker,
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .expect("init must succeed");

    let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let t_entry = t0 - chrono::Duration::hours(1);
    // 设定更紧的结构止损 2% (触发价 98.0), 而固定止损为 3% (触发价 97.0)
    set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.02).unwrap();
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), "0x11111111111111111111111111111111").unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 98.0).unwrap();
    set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();
    set_shadow_str(&engine.conn, &k_entry_time(sym), &t_entry.to_rfc3339()).unwrap();

    // 价格下跌 2.5% 至 97.5 (跌破 2% 结构止损，但未达到 3% 固定止损)
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(97.5).unwrap());
    engine.evaluate_exits_and_risk(t0, false).await.expect("evaluate exits must succeed");

    // 验证更紧的结构止损成功触发平仓
    let exits: Vec<OrderIntent> = placed_intents
        .lock()
        .unwrap()
        .iter()
        .filter(|i| i.reduce_only && matches!(i.kind, hl_client::OrderKind::Limit { .. }))
        .cloned()
        .collect();
    assert_eq!(exits.len(), 1, "更紧的结构止损必须在未知状态下有效兜底");
    assert!(!exits[0].is_buy);

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 验收用例 3: 查询未知且未破位时，不平仓、不盲挂 (覆盖旧 repair=true 与价格漂移)
#[tokio::test]
async fn test_stop01_unknown_state_suppresses_blind_arming_and_migration() {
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
    let pos_long = taud01_pos(sym, 1.0);

    let positions_mock = Arc::new(std::sync::Mutex::new(vec![pos_long.clone()]));
    let mids_mock = Arc::new(std::sync::Mutex::new(HashMap::new()));
    let open_orders_mock = Arc::new(std::sync::Mutex::new(Err(anyhow::anyhow!("503 Service Unavailable"))));
    let placed_intents = Arc::new(std::sync::Mutex::new(Vec::new()));

    let broker = Arc::new(Stop01SpyBroker {
        positions: positions_mock.clone(),
        mids: mids_mock.clone(),
        open_orders_mock: open_orders_mock.clone(),
        placed_intents: placed_intents.clone(),
    });

    let mut engine = RealTradingEngine::new(
        broker,
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .expect("init must succeed");

    let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let t_entry = t0 - chrono::Duration::hours(1);
    // 注入组合:
    // 1. 旧 repair 标记 = true
    engine.sl_repair_required.insert(sym.to_string());
    // 2. 模拟峰值创新高导致保本触发价漂移 (peak 106.0 -> expected 100.2, stored_px 97.0 产生漂移)
    set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), "0x11111111111111111111111111111111").unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
    set_shadow_float(&engine.conn, &k_peak(sym), 106.0).unwrap();
    set_shadow_str(&engine.conn, &k_entry_time(sym), &t_entry.to_rfc3339()).unwrap();

    // 价格在安全区间 (mid 105.0)
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(105.0).unwrap());
    engine.evaluate_exits_and_risk(t0, false).await.expect("cycle must succeed");

    // 核心断言: 未知时绝不盲目补挂或换防
    assert!(engine.orders_query_unknown);
    let trigger_orders: Vec<OrderIntent> = placed_intents
        .lock()
        .unwrap()
        .iter()
        .filter(|i| matches!(i.kind, hl_client::OrderKind::Trigger { .. }))
        .cloned()
        .collect();
    assert_eq!(trigger_orders.len(), 0, "未知状态下严禁盲目向交易所挂单换防");

    // 且价格未破位时不平仓
    let exit_orders: Vec<OrderIntent> = placed_intents
        .lock()
        .unwrap()
        .iter()
        .filter(|i| i.reduce_only && matches!(i.kind, hl_client::OrderKind::Limit { .. }))
        .cloned()
        .collect();
    assert_eq!(exit_orders.len(), 0, "未破位时绝不平仓");

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 验收用例 4: 重启未知、恢复有效与恢复缺失全链路
#[tokio::test]
async fn test_stop01_restart_query_failure_pauses_arming_and_unsuppresses_exit() {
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
    let pos_long = taud01_pos(sym, 1.0);

    let mut t = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let t_entry = t - chrono::Duration::hours(1);
    set_shadow_float(&conn, &k_sl_pct(sym), 0.03).unwrap();
    set_shadow_str(&conn, &k_sl_cloid(sym), "0x11111111111111111111111111111111").unwrap();
    set_shadow_float(&conn, &k_sl_px(sym), 97.0).unwrap();
    set_shadow_float(&conn, &k_peak(sym), 100.0).unwrap();
    set_shadow_str(&conn, &k_entry_time(sym), &t_entry.to_rfc3339()).unwrap();

    let positions_mock = Arc::new(std::sync::Mutex::new(vec![pos_long.clone()]));
    let mids_mock = Arc::new(std::sync::Mutex::new(HashMap::new()));
    // 重启首轮查询失败 (503)
    let open_orders_mock = Arc::new(std::sync::Mutex::new(Err(anyhow::anyhow!("503 Service Unavailable"))));
    let placed_intents = Arc::new(std::sync::Mutex::new(Vec::new()));

    let broker = Arc::new(Stop01SpyBroker {
        positions: positions_mock.clone(),
        mids: mids_mock.clone(),
        open_orders_mock: open_orders_mock.clone(),
        placed_intents: placed_intents.clone(),
    });

    let mut engine = RealTradingEngine::new(
        broker,
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .expect("init must succeed");

    // 1. 首轮价格正常 (mid 100.0) -> 未知状态成立, 不盲挂
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(100.0).unwrap());
    engine.evaluate_exits_and_risk(t, false).await.expect("cycle 1 must succeed");
    assert!(engine.orders_query_unknown);
    assert_eq!(placed_intents.lock().unwrap().len(), 0);

    // 2. 价格破位 (mid 96.0 < 97.0) 持续 Err -> 软止损出场
    t += chrono::Duration::seconds(1);
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(96.0).unwrap());
    placed_intents.lock().unwrap().clear();
    engine.evaluate_exits_and_risk(t, false).await.expect("cycle 2 must succeed");
    let exits: Vec<OrderIntent> = placed_intents
        .lock()
        .unwrap()
        .iter()
        .filter(|i| i.reduce_only && matches!(i.kind, hl_client::OrderKind::Limit { .. }))
        .cloned()
        .collect();
    assert_eq!(exits.len(), 1, "重启后遇到破位成功由软止损出场");

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 验收用例 5: 降级告警观测与恢复机制
#[tokio::test]
async fn test_stop01_degrade_alarm_observed_and_recovers() {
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
    let pos_long = taud01_pos(sym, 1.0);

    let positions_mock = Arc::new(std::sync::Mutex::new(vec![pos_long.clone()]));
    let mids_mock = Arc::new(std::sync::Mutex::new(HashMap::new()));
    let open_orders_mock = Arc::new(std::sync::Mutex::new(Err(anyhow::anyhow!("429 Rate limited"))));
    let placed_intents = Arc::new(std::sync::Mutex::new(Vec::new()));

    let broker = Arc::new(Stop01SpyBroker {
        positions: positions_mock.clone(),
        mids: mids_mock.clone(),
        open_orders_mock: open_orders_mock.clone(),
        placed_intents: placed_intents.clone(),
    });

    let mut engine = RealTradingEngine::new(
        broker,
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .expect("init must succeed");

    let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(100.0).unwrap());

    // 发生查询失败 -> 观测到 SlQueryDegraded 告警状态
    engine.evaluate_exits_and_risk(t0, false).await.expect("cycle 1 must succeed");
    assert!(engine.orders_query_unknown);
    assert!(engine.degrade.is_notifying(crate::degrade::DegradeKind::SlQueryDegraded));

    // 恢复正常查询 (返回空订单) -> 解除 orders_query_unknown，但静默不足 60 秒前保持 notifying
    *open_orders_mock.lock().unwrap() = Ok(Vec::new());
    engine.evaluate_exits_and_risk(t0 + chrono::Duration::seconds(10), false).await.expect("cycle 2 must succeed");
    assert!(!engine.orders_query_unknown);
    assert!(engine.degrade.is_notifying(crate::degrade::DegradeKind::SlQueryDegraded), "静默不足 60 秒前不发恢复");

    // 跨越 60 秒静默 -> 触发恢复通知并清除 notifying 状态
    engine.degrade.age_event_for_test(crate::degrade::DegradeKind::SlQueryDegraded, 61);
    engine.evaluate_exits_and_risk(t0 + chrono::Duration::seconds(70), false).await.expect("cycle 3 must succeed");
    assert!(!engine.degrade.is_notifying(crate::degrade::DegradeKind::SlQueryDegraded), "可信恢复且静默跨越 60 秒后必须恢复正常");

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 验收用例 6: R1 防回归 — 未知状态未解除时，即使时间超过 60 秒且调用了 report_exit_risk_failure 亦绝不误报恢复
#[tokio::test]
async fn test_stop01_unknown_state_never_falsely_recovers_without_successful_query() {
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
    let pos_long = taud01_pos(sym, 1.0);

    let positions_mock = Arc::new(std::sync::Mutex::new(vec![pos_long.clone()]));
    let mids_mock = Arc::new(std::sync::Mutex::new(HashMap::new()));
    let open_orders_mock = Arc::new(std::sync::Mutex::new(Err(anyhow::anyhow!("503 Service Unavailable"))));
    let placed_intents = Arc::new(std::sync::Mutex::new(Vec::new()));

    let broker = Arc::new(Stop01SpyBroker {
        positions: positions_mock.clone(),
        mids: mids_mock.clone(),
        open_orders_mock: open_orders_mock.clone(),
        placed_intents: placed_intents.clone(),
    });

    let mut engine = RealTradingEngine::new(
        broker,
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .expect("init must succeed");

    let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(100.0).unwrap());

    // 1. 查询失败进入未知状态并告警
    engine.evaluate_exits_and_risk(t0, false).await.expect("cycle 1 must succeed");
    assert!(engine.orders_query_unknown);
    assert!(engine.degrade.is_notifying(crate::degrade::DegradeKind::SlQueryDegraded));

    // 2. 模拟静默超过 61 秒，随后出现持仓/出场整拍异常，调用 report_exit_risk_failure
    engine.degrade.age_event_for_test(crate::degrade::DegradeKind::SlQueryDegraded, 61);
    engine.report_exit_risk_failure();

    // 核心断言: orders_query_unknown 持续为 true，且 SlQueryDegraded 绝不能被误判为恢复！
    assert!(engine.orders_query_unknown);
    assert!(
        engine.degrade.is_notifying(crate::degrade::DegradeKind::SlQueryDegraded),
        "没有成功的订单查询解除未知状态时，report_exit_risk_failure 绝不得导致假恢复"
    );

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 验收用例 7: R2 防回归 — dry-run 模式下正确记录模拟武装并更新价格档位，且不发出真实下单
#[tokio::test]
async fn test_stop01_dry_run_arms_and_updates_price_brackets_without_live_orders() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let mut cfg = taud01_cfg();
    cfg.dry_run = true; // 启用 dry-run
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let pos_long = taud01_pos(sym, 1.0);

    let positions_mock = Arc::new(std::sync::Mutex::new(vec![pos_long.clone()]));
    let mids_mock = Arc::new(std::sync::Mutex::new(HashMap::new()));
    let open_orders_mock = Arc::new(std::sync::Mutex::new(Ok(Vec::new())));
    let placed_intents = Arc::new(std::sync::Mutex::new(Vec::new()));

    let broker = Arc::new(Stop01SpyBroker {
        positions: positions_mock.clone(),
        mids: mids_mock.clone(),
        open_orders_mock: open_orders_mock.clone(),
        placed_intents: placed_intents.clone(),
    });

    let mut engine = RealTradingEngine::new(
        broker,
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .expect("init must succeed");

    let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let t_entry = t0 - chrono::Duration::hours(1);
    set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
    set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();
    set_shadow_str(&engine.conn, &k_entry_time(sym), &t_entry.to_rfc3339()).unwrap();

    // 1. 初始无 SL 影子键 -> dry-run 成功模拟武装 (写入 DRY_RUN cloid 与 97.0 止损价)
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(100.0).unwrap());
    engine.evaluate_exits_and_risk(t0, false).await.expect("cycle 1 must succeed");

    let cloid = get_shadow_str(&engine.conn, &k_sl_cloid(sym));
    assert_eq!(cloid.as_deref(), Some("DRY_RUN"), "dry-run 必须写入 DRY_RUN cloid");
    let px = get_shadow_float(&engine.conn, &k_sl_px(sym));
    assert_eq!(px, Some(97.0), "dry-run 必须记录模拟止损触发价 97.0");
    assert!(engine.live_exchange_sls.contains(sym));
    assert_eq!(placed_intents.lock().unwrap().len(), 0, "dry-run 绝不得向交易所发出真实下单");

    // 2. 价格上涨刷新 peak (例如 peak 106.0 -> 产生保本档位升级 100.2)
    let t1 = t0 + chrono::Duration::seconds(65); // 跨越 60s 节流窗口
    set_shadow_float(&engine.conn, &k_peak(sym), 106.0).unwrap();
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(105.0).unwrap());
    engine.evaluate_exits_and_risk(t1, false).await.expect("cycle 2 must succeed");

    let updated_px = get_shadow_float(&engine.conn, &k_sl_px(sym)).unwrap();
    assert!(
        (updated_px - 100.2).abs() < 1e-3,
        "dry-run 必须成功将价格档位升级至保本价 100.2, 实际: {}",
        updated_px
    );
    assert_eq!(placed_intents.lock().unwrap().len(), 0, "档位升级在 dry-run 下亦不得发出真实下单");

    drop(engine);
    let _ = std::fs::remove_file(path);
}

/// 验收用例 8: R3 验证 — 重启未知状态暂停补挂，恢复可信查询后准确区分“有效SL已在位”与“缺失SL正常补挂”
#[tokio::test]
async fn test_stop01_restart_recovery_distinguishes_valid_sl_and_missing_sl() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let cfg = taud01_cfg();
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym_valid = "XYZ-VALID";
    let sym_missing = "XYZ-MISS";

    let pos_valid = taud01_pos(sym_valid, 1.0);
    let pos_missing = taud01_pos(sym_missing, 1.0);

    let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let t_entry = t0 - chrono::Duration::hours(1);

    // 设置 valid 标的的影子键 (预期 97.0)
    set_shadow_float(&conn, &k_sl_pct(sym_valid), 0.03).unwrap();
    set_shadow_str(&conn, &k_sl_cloid(sym_valid), "0x11111111111111111111111111111111").unwrap();
    set_shadow_float(&conn, &k_sl_px(sym_valid), 97.0).unwrap();
    set_shadow_float(&conn, &k_peak(sym_valid), 100.0).unwrap();
    set_shadow_str(&conn, &k_entry_time(sym_valid), &t_entry.to_rfc3339()).unwrap();

    // 设置 missing 标的的影子键 (预期 97.0)
    set_shadow_float(&conn, &k_sl_pct(sym_missing), 0.03).unwrap();
    set_shadow_str(&conn, &k_sl_cloid(sym_missing), "0x22222222222222222222222222222222").unwrap();
    set_shadow_float(&conn, &k_sl_px(sym_missing), 97.0).unwrap();
    set_shadow_float(&conn, &k_peak(sym_missing), 100.0).unwrap();
    set_shadow_str(&conn, &k_entry_time(sym_missing), &t_entry.to_rfc3339()).unwrap();

    let valid_sl_order = HlOpenOrder {
        symbol: Symbol::new(sym_valid),
        oid: 1001,
        limit_px: Price::new(97.0).unwrap(),
        quantity: Quantity::new(1.0).unwrap(),
        side: "A".to_string(),
        timestamp_ms: 1000,
        is_trigger: true,
        trigger_condition: Some("Price below 97.0".to_string()),
        cloid: Some("0x11111111111111111111111111111111".to_string()),
        reduce_only: true,
    };

    let positions_mock = Arc::new(std::sync::Mutex::new(vec![pos_valid.clone(), pos_missing.clone()]));
    let mids_mock = Arc::new(std::sync::Mutex::new(HashMap::new()));
    // 重启首轮查询失败 (503)
    let open_orders_mock = Arc::new(std::sync::Mutex::new(Err(anyhow::anyhow!("503 Service Unavailable"))));
    let placed_intents = Arc::new(std::sync::Mutex::new(Vec::new()));

    let broker = Arc::new(Stop01SpyBroker {
        positions: positions_mock.clone(),
        mids: mids_mock.clone(),
        open_orders_mock: open_orders_mock.clone(),
        placed_intents: placed_intents.clone(),
    });

    let mut engine = RealTradingEngine::new(
        broker,
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .expect("init must succeed");

    mids_mock.lock().unwrap().insert(sym_valid.to_string(), Price::new(100.0).unwrap());
    mids_mock.lock().unwrap().insert(sym_missing.to_string(), Price::new(100.0).unwrap());

    // 1. 重启首轮查询失败 -> 未知状态成立，暂停补挂
    engine.evaluate_exits_and_risk(t0, false).await.expect("cycle 1 must succeed");
    assert!(engine.orders_query_unknown);
    assert_eq!(placed_intents.lock().unwrap().len(), 0, "未知状态下严禁盲目补挂");

    // 2. 恢复可信订单查询: valid 标的存在匹配 SL，missing 标的没有任何 SL
    *open_orders_mock.lock().unwrap() = Ok(vec![valid_sl_order]);
    placed_intents.lock().unwrap().clear();

    let t1 = t0 + chrono::Duration::seconds(1);
    engine.evaluate_exits_and_risk(t1, false).await.expect("cycle 2 must succeed");
    assert!(!engine.orders_query_unknown, "恢复可信查询后未知标志消除");

    // 验证 valid 标的被确认有效，不重复补挂
    assert!(engine.live_exchange_sls.contains(sym_valid));
    assert!(!engine.sl_repair_required.contains(sym_valid));

    // 验证 missing 标的识别缺失并正常补挂成功 (补挂后已确认为有效存活单)
    assert!(engine.live_exchange_sls.contains(sym_missing), "missing 标的补挂成功后应记录为有效武装");
    let missing_arms: Vec<OrderIntent> = placed_intents
        .lock()
        .unwrap()
        .iter()
        .filter(|i| i.symbol.as_str() == sym_missing && matches!(i.kind, hl_client::OrderKind::Trigger { .. }))
        .cloned()
        .collect();
    assert_eq!(missing_arms.len(), 1, "missing 标的必须在恢复可信查询后正常补挂止损单");

    let valid_arms: Vec<OrderIntent> = placed_intents
        .lock()
        .unwrap()
        .iter()
        .filter(|i| i.symbol.as_str() == sym_valid && matches!(i.kind, hl_client::OrderKind::Trigger { .. }))
        .cloned()
        .collect();
    assert_eq!(valid_arms.len(), 0, "valid 标的绝不得重复补挂");

    drop(engine);
    let _ = std::fs::remove_file(path);
}

struct Stop01RejectBroker {
    positions: Arc<std::sync::Mutex<Vec<HlPosition>>>,
    mids: Arc<std::sync::Mutex<HashMap<String, Price>>>,
    open_orders_mock: Arc<std::sync::Mutex<Result<Vec<HlOpenOrder>>>>,
}

impl hl_client::Broker for Stop01RejectBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        Ok(self.positions.lock().unwrap().clone())
    }
    async fn get_equity(&self) -> Result<HlEquity> {
        Ok(HlEquity {
            account_value: 1000.0,
            total_raw_usd: 1000.0,
            total_margin_used: 10.0,
            total_ntl_pos: 100.0,
            withdrawable: 1000.0,
            equity_trusted: true,
            updated_at: Utc::now(),
        })
    }
    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        Ok(self.mids.lock().unwrap().clone())
    }
    async fn get_candles(&self, s: &Symbol, i: &str, st: i64, et: i64) -> Result<Vec<Bar>> {
        hl_client::NullBroker.get_candles(s, i, st, et).await
    }
    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        hl_client::NullBroker.get_asset_metas().await
    }
    async fn place_order(&self, _intent: OrderIntent) -> Result<OrderExecutionResult> {
        anyhow::bail!("Order rejected by exchange: reduce-only size exceeded")
    }
    async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
        hl_client::NullBroker.cancel_by_cloid(s, c).await
    }
    async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
        hl_client::NullBroker.cancel_by_oid(s, o).await
    }
    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        match &*self.open_orders_mock.lock().unwrap() {
            Ok(orders) => Ok(orders.clone()),
            Err(e) => anyhow::bail!("{}", e),
        }
    }
    fn positions_degraded(&self) -> bool {
        false
    }
    async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
        hl_client::NullBroker.update_leverage(s, l, c).await
    }
}

/// 验收用例 9: R3 验证 — 未知状态下残仓对账验证（模拟外部仓位变动更新残仓，且本地出场遭遇 reduce-only 拒单时不误清本地持仓）
#[tokio::test]
async fn test_stop01_unknown_state_residual_position_reconcile_and_reduce_only_retains_position() {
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
    // 初始持仓 1.0
    let pos = taud01_pos(sym, 1.0);

    let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let t_entry = t0 - chrono::Duration::hours(1);
    set_shadow_float(&conn, &k_sl_pct(sym), 0.03).unwrap();
    set_shadow_str(&conn, &k_sl_cloid(sym), "0x11111111111111111111111111111111").unwrap();
    set_shadow_float(&conn, &k_sl_px(sym), 97.0).unwrap();
    set_shadow_float(&conn, &k_peak(sym), 100.0).unwrap();
    set_shadow_str(&conn, &k_entry_time(sym), &t_entry.to_rfc3339()).unwrap();

    let positions_mock = Arc::new(std::sync::Mutex::new(vec![pos]));
    let mids_mock = Arc::new(std::sync::Mutex::new(HashMap::new()));
    // 订单查询失败 (500)
    let open_orders_mock = Arc::new(std::sync::Mutex::new(Err(anyhow::anyhow!("500 Internal Error"))));

    let broker = Arc::new(Stop01RejectBroker {
        positions: positions_mock.clone(),
        mids: mids_mock.clone(),
        open_orders_mock: open_orders_mock.clone(),
    });

    let mut engine = RealTradingEngine::new(
        broker,
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .expect("init must succeed");

    // 1. 残仓对账验证: 交易所外部仓位从 1.0 变更为 0.4 残仓
    positions_mock.lock().unwrap()[0].size = 0.4;
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(100.0).unwrap());

    // 运行对账周期
    engine.evaluate_exits_and_risk(t0, false).await.expect("cycle 1 must succeed");
    assert!(engine.orders_query_unknown);
    // 验证本地 cached_positions 保持 0.4 残仓，绝对未误清持仓
    assert_eq!(engine.cached_positions.len(), 1);
    assert!((engine.cached_positions[0].size - 0.4).abs() < 1e-6, "对账后必须保留 0.4 残仓");

    // 2. 价格破位 (mid 96.0 < 97.0)，本地触发软止损试图发出平仓单，但遭到交易所 reduce-only 拒单
    mids_mock.lock().unwrap().insert(sym.to_string(), Price::new(96.0).unwrap());
    let t1 = t0 + chrono::Duration::seconds(1);
    let res = engine.evaluate_exits_and_risk(t1, false).await;
    // 遇到 reduce-only 拒单时，evaluate_exits 会从 broker 实时对账并保留 tracking，函数正常返回 Ok(())
    assert!(res.is_ok(), "遇到 reduce-only 拒单时，引擎应当对账实盘仓位并安全恢复，而非异常终止");

    // 核心断言: 拒单后本地持仓缓存绝不能被误清，依然保留 0.4 残仓与 broker 一致
    assert_eq!(engine.cached_positions.len(), 1, "reduce-only 拒单绝不能误清持仓");
    assert!((engine.cached_positions[0].size - 0.4).abs() < 1e-6);

    drop(engine);
    let _ = std::fs::remove_file(path);
}

// Full-cycle regressions: reuse real engine orchestration and SQLite; only Broker IO is synthetic.
// AuditMockBroker is supplied by the existing open_lifecycle_audit_tests.rs include.
struct ExitResidualDir(std::path::PathBuf);
impl Drop for ExitResidualDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
#[derive(Clone)]
struct ExitResidualBroker {
    inner: AuditMockBroker,
    partial_first: bool,
    fail_first: bool,
    closes: Arc<std::sync::atomic::AtomicUsize>,
    reject_remaining: Arc<std::sync::Mutex<Option<f64>>>,
    zero_fill: Arc<AtomicBool>,
    inflate_fill: Arc<AtomicBool>,
    _fixture: Arc<ExitResidualDir>,
}
impl ExitResidualBroker {
    fn fresh(partial_first: bool, fail_first: bool, fixture: Arc<ExitResidualDir>) -> Self {
        Self {
            inner: AuditMockBroker::new(),
            partial_first,
            fail_first,
            closes: Arc::new(std::sync::atomic::AtomicUsize::new(0)),
            reject_remaining: Arc::new(std::sync::Mutex::new(None)),
            zero_fill: Arc::new(AtomicBool::new(false)),
            inflate_fill: Arc::new(AtomicBool::new(false)),
            _fixture: fixture,
        }
    }
}
impl Broker for ExitResidualBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        self.inner.get_positions().await
    }
    async fn get_equity(&self) -> Result<HlEquity> {
        self.inner.get_equity().await
    }
    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        self.inner.get_all_mids().await
    }
    async fn get_candles(&self, s: &Symbol, _i: &str, _a: i64, b: i64) -> Result<Vec<Bar>> {
        Ok(taud01_bars(
            s.as_str(),
            DateTime::<Utc>::from_timestamp_millis(b).unwrap(),
        ))
    }
    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        Ok(["XYZ-ARM", "XYZ-NBIS"]
            .into_iter()
            .map(|s| (s.to_string(), AssetMeta::new(3, 2, 1.0)))
            .collect())
    }
    async fn place_order(&self, i: OrderIntent) -> Result<OrderExecutionResult> {
        self.inner.placed_orders.lock().unwrap().push(i.clone());
        if let OrderKind::Trigger { trigger_px, .. } = &i.kind {
            let order = HlOpenOrder {
                symbol: i.symbol.clone(),
                oid: 9000,
                limit_px: i.price.unwrap(),
                quantity: i.quantity,
                side: if i.is_buy { "B".into() } else { "A".into() },
                timestamp_ms: 0,
                is_trigger: true,
                trigger_condition: Some(format!(
                    "Price {} {}",
                    if i.is_buy { "above" } else { "below" },
                    trigger_px.as_f64()
                )),
                cloid: Some(i.client_order_id.to_hex()),
                reduce_only: i.reduce_only,
            };
            let mut orders = self.inner.open_orders.lock().unwrap();
            if let Ok(ref mut v) = *orders {
                v.push(order);
            }
            return Ok(OrderExecutionResult {
                symbol: i.symbol,
                client_order_id: i.client_order_id,
                outcome: OrderOutcome::Resting { oid: 9000 },
            });
        }
        assert!(
            i.reduce_only,
            "No new entries permitted in closed-gate/breaker fixture"
        );

        let index = self.closes.fetch_add(1, Ordering::SeqCst);
        if let Some(remaining) = self.reject_remaining.lock().unwrap().take() {
            if let Ok(ref mut v) = *self.inner.positions.lock().unwrap() {
                for p in v.iter_mut().filter(|p| p.symbol == i.symbol) {
                    p.size = p.size.signum() * remaining;
                }
            }
            anyhow::bail!("reduce-only: exchange already reduced part of this position");
        }
        if self.zero_fill.load(Ordering::SeqCst) {
            return Ok(OrderExecutionResult {
                symbol: i.symbol,
                client_order_id: i.client_order_id,
                outcome: OrderOutcome::Success,
            });
        }
        if self.inflate_fill.load(Ordering::SeqCst) {
            let px = self
                .inner
                .mids
                .lock()
                .unwrap()
                .get(i.symbol.as_str())
                .map(|p| p.as_f64())
                .or_else(|| i.price.map(|p| p.as_f64()))
                .unwrap_or(100.0);
            return Ok(OrderExecutionResult {
                symbol: i.symbol,
                client_order_id: i.client_order_id,
                outcome: OrderOutcome::Filled {
                    oid: 7000 + index as u64,
                    avg_px: px.to_string(),
                    total_sz: (i.quantity.as_f64() * 5.0).to_string(),
                },
            });
        }

        if self.fail_first && index == 0 {
            anyhow::bail!("HTTP 429 simulated reduce-only placement unavailable");
        }
        let fill = if self.partial_first && index == 0 {
            0.5
        } else {
            i.quantity.as_f64()
        };
        let px = self
            .inner
            .mids
            .lock()
            .unwrap()
            .get(i.symbol.as_str())
            .map(|p| p.as_f64())
            .or_else(|| i.price.map(|p| p.as_f64()))
            .unwrap_or(100.0);
        let mut state = self.inner.positions.lock().unwrap();
        if let Ok(ref mut v) = *state {
            for p in v.iter_mut().filter(|p| p.symbol == i.symbol) {
                let remaining = (p.size.abs() - fill).max(0.0);
                p.size = p.size.signum() * remaining;
            }
            v.retain(|p| p.size.abs() > 1e-8);
        }
        Ok(OrderExecutionResult {
            symbol: i.symbol,
            client_order_id: i.client_order_id,
            outcome: OrderOutcome::Filled {
                oid: 7000 + index as u64,
                avg_px: px.to_string(),
                total_sz: fill.to_string(),
            },
        })
    }
    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        self.inner.get_open_orders().await
    }
    async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
        if let Ok(ref mut v) = *self.inner.open_orders.lock().unwrap() {
            v.retain(|o| o.cloid.as_deref() != Some(c.to_hex().as_str()));
        }
        self.inner.cancel_by_cloid(s, c).await
    }
    async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
        self.inner.cancel_by_oid(s, o).await
    }
    async fn query_order_by_cloid(
        &self,
        s: &Symbol,
        c: ClientOrderId,
        e: Option<hl_client::OrderQueryExpectation>,
    ) -> Result<OrderStatusQuery> {
        self.inner.query_order_by_cloid(s, c, e).await
    }
    fn positions_degraded(&self) -> bool {
        self.inner.positions_degraded()
    }
    async fn update_leverage(&self, _s: &Symbol, _l: u32, _c: bool) -> Result<()> {
        Ok(())
    }
}
type ExitResidualEngine = RealTradingEngine<
    ExitResidualBroker,
    signal_builder::BreakoutFactor,
    crate::pool::SqliteUniversePool,
>;
fn exit_residual_now() -> DateTime<Utc> {
    Utc.with_ymd_and_hms(2026, 10, 21, 15, 0, 0).unwrap()
}
fn exit_residual_factor() -> signal_builder::BreakoutFactor {
    signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    }
}
async fn exit_residual_engine(
    case: &str,
    side: f64,
    partial: bool,
    fail: bool,
    gate: bool,
    kill: bool,
) -> (
    ExitResidualEngine,
    ExitResidualBroker,
    std::path::PathBuf,
    AppConfig,
) {
    let root = taud01_db().with_extension(case);
    let fixture = Arc::new(ExitResidualDir(root.clone()));
    std::fs::create_dir_all(&root).unwrap();
    let path = root.join("ledger.db");
    let conn = db::open_db(&path).unwrap();
    conn.execute(
        "INSERT INTO pool_symbols(symbol,config) VALUES('XYZ-ARM','{}')",
        [],
    )
    .unwrap();
    let broker = ExitResidualBroker::fresh(partial, fail, fixture);
    broker
        .inner
        .set_positions(vec![taud01_pos("XYZ-ARM", side * 2.0)]);
    broker.inner.mids.lock().unwrap().extend([
        ("XYZ-ARM".into(), Price::new(100.0).unwrap()),
        ("XYZ-NBIS".into(), Price::new(103.0).unwrap()),
    ]);
    let cfg = AppConfig {
        data_dir: root.clone(),
        alpha_db_path: root.join("alpha.db"),
        poll_interval_secs: 1,
        allow_default_pool: false,
        dry_run: false,
        allow_short: true,
    };
    let mut engine = RealTradingEngine::new(
        Arc::new(broker.clone()),
        exit_residual_factor(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();
    let now = exit_residual_now();
    set_shadow_str(&engine.conn,"breadth_gate_state",&json!({"state":if gate {"ON"} else {"OFF"},"day":Utc::now().format("%Y-%m-%d").to_string()}).to_string()).unwrap();
    for (key, val) in [
        (k_entry_px("XYZ-ARM"), 100.0),
        (k_peak("XYZ-ARM"), 100.0),
        (k_sl_pct("XYZ-ARM"), 0.03),
    ] {
        set_shadow_float(&engine.conn, &key, val).unwrap();
    }
    set_shadow_str(
        &engine.conn,
        &k_entry_time("XYZ-ARM"),
        &(now - chrono::Duration::hours(1)).to_rfc3339(),
    )
    .unwrap();
    if kill {
        engine
            .breaker
            .trip(&engine.conn, "combination audit trip".into(), now);
    }
    assert_eq!(
        exit_residual_factor()
            .evaluate("XYZ-NBIS", &taud01_bars("XYZ-NBIS", now))
            .signal,
        1,
        "new pool actually has an entry signal"
    );
    let other = Connection::open(&path).unwrap();
    other.execute_batch("BEGIN; DELETE FROM pool_symbols; INSERT INTO pool_symbols(symbol,config) VALUES('XYZ-NBIS','{}'); COMMIT;").unwrap();
    engine.sync_candles_and_evaluate_entries(now).await.unwrap();
    assert_eq!(engine.active_pool, vec!["XYZ-NBIS"]);
    assert!(
        broker.inner.placed_orders.lock().unwrap().is_empty(),
        "entry gate/breaker must reject actual signal"
    );
    (engine, broker, path, cfg)
}
fn exit_residual_snapshot(engine: &ExitResidualEngine) -> Vec<(String, f64)> {
    let mut stmt=engine.conn.prepare("SELECT symbol,size FROM position_snapshots WHERE ts=(SELECT MAX(ts) FROM position_snapshots) ORDER BY symbol").unwrap();
    stmt.query_map([], |r| Ok((r.get(0)?, r.get(1)?)))
        .unwrap()
        .map(|r| r.unwrap())
        .collect()
}
#[tokio::test]
async fn test_exit_residual_rotated_gate_breaker_exit_matrix() {
    for side in [1.0, -1.0] {
        for (guard, gate, kill) in [
            ("gate", true, false),
            ("breaker", false, true),
            ("both", true, true),
        ] {
            for kind in ["stop", "timeout", "tp", "eod"] {
                let case = format!("matrix_{side}_{guard}_{kind}");
                let (mut e, b, _, _) =
                    exit_residual_engine(&case, side, false, false, gate, kill).await;
                let now = exit_residual_now();
                let (at, px) = match kind {
                    "stop" => (now, if side > 0.0 { 96.0 } else { 104.0 }),
                    "timeout" => {
                        set_shadow_str(
                            &e.conn,
                            &k_entry_time("XYZ-ARM"),
                            &(now - chrono::Duration::hours(3)).to_rfc3339(),
                        )
                        .unwrap();
                        (now, 100.0)
                    }
                    "tp" => (now, if side > 0.0 { 109.0 } else { 91.0 }),
                    _ => (now.with_hour(21).unwrap(), 100.0),
                };
                b.inner
                    .mids
                    .lock()
                    .unwrap()
                    .insert("XYZ-ARM".into(), Price::new(px).unwrap());
                e.evaluate_exits_and_risk(at, true).await.unwrap();
                let orders = b.inner.placed_orders.lock().unwrap();
                assert_eq!(orders.len(), 1, "{case}: only one close, no orphan SL");
                assert!(orders[0].reduce_only && orders[0].is_buy == (side < 0.0));
                assert_eq!(orders[0].symbol.as_str(), "XYZ-ARM");
                assert_eq!(orders[0].quantity.as_f64(), 2.0);
                assert_eq!(exit_residual_snapshot(&e), vec![("__FLAT__".into(), 0.0)]);
                let result: String = e
                    .conn
                    .query_row("SELECT exit_type FROM trades LIMIT 1", [], |r| r.get(0))
                    .unwrap();
                assert_eq!(
                    result,
                    match kind {
                        "stop" => "stop_loss",
                        "tp" => "take_profit",
                        x => x,
                    }
                );
                println!("EXIT_RESIDUAL_PASS {case}");
            }
        }
    }
}
async fn exit_residual_partial_probe(side: f64, case: &str, record_equity: bool) {
    let (mut e, b, _, _) = exit_residual_engine(case, side, true, false, true, true).await;
    b.inner.mids.lock().unwrap().insert(
        "XYZ-ARM".into(),
        Price::new(if side > 0.0 { 96.0 } else { 104.0 }).unwrap(),
    );
    e.evaluate_exits_and_risk(exit_residual_now(), record_equity)
        .await
        .unwrap();
    let live = b.get_positions().await.unwrap()[0].size;
    let cached = e.cached_positions[0].size;
    let persisted = exit_residual_snapshot(&e)[0].1;
    let orders = b.inner.placed_orders.lock().unwrap();
    let stop_qty = orders
        .iter()
        .find(|o| matches!(o.kind, OrderKind::Trigger { .. }))
        .map(|o| o.quantity.as_f64());
    let report = json!({"case":case,"record_equity":record_equity,"side":side,"actual_exchange_size":live,"cached_size":cached,
        "persisted_size":persisted,"new_stop_quantity":stop_qty,
        "gate_closed":true,"breaker_tripped":true,"active_pool":e.active_pool,
        "positions":exit_residual_snapshot(&e),"exposure_pct":get_shadow_float(&e.conn,"exposure_pct")});
    println!("EXIT_RESIDUAL_OBSERVED {report}");
    assert_eq!(cached, live);
    assert_eq!(
        persisted, live,
        "Full risk cycle must not overwrite actual residual position with the pre-close snapshot"
    );
    if record_equity {
        let mid = b.inner.mids.lock().unwrap()["XYZ-ARM"].as_f64();
        let expected_exposure = live.abs() * mid / 1000.0 * 100.0;
        assert!(
            (get_shadow_float(&e.conn, "exposure_pct").unwrap() - expected_exposure).abs() < 1e-10
        );
    }

    assert_eq!(
        stop_qty,
        Some(live.abs()),
        "new protection quantity must follow residual"
    );
}
#[tokio::test]
async fn test_exit_residual_partial_long_full_risk_snapshot() {
    exit_residual_partial_probe(1.0, "partial_long", true).await;
}
#[tokio::test]
async fn test_exit_residual_partial_short_full_risk_snapshot() {
    exit_residual_partial_probe(-1.0, "partial_short", true).await;
}
#[tokio::test]
async fn test_exit_residual_query_and_close_429_retry_preserves_old_position() {
    for side in [1.0, -1.0] {
        let (mut e, b, _, _) =
            exit_residual_engine(&format!("retry_{side}"), side, false, true, true, true).await;
        *b.inner.open_orders.lock().unwrap() = Err(anyhow::anyhow!("HTTP 429 open orders"));
        b.inner.mids.lock().unwrap().insert(
            "XYZ-ARM".into(),
            Price::new(if side > 0.0 { 96.0 } else { 104.0 }).unwrap(),
        );
        let now = exit_residual_now();
        e.evaluate_exits_and_risk(now, false).await.unwrap();
        assert_eq!(b.get_positions().await.unwrap()[0].size, side * 2.0);
        assert_eq!(e.cached_positions[0].size, side * 2.0);
        assert!(get_shadow_str(&e.conn, &k_entry_time("XYZ-ARM")).is_some());
        let count: i64 = e
            .conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get(0))
            .unwrap();
        assert_eq!(count, 0);
        assert!(e.orders_query_unknown);
        e.evaluate_exits_and_risk(now + chrono::Duration::seconds(1), true)
            .await
            .unwrap();
        assert!(b.get_positions().await.unwrap().is_empty());
        assert_eq!(exit_residual_snapshot(&e), vec![("__FLAT__".into(), 0.0)]);
        assert_eq!(b.closes.load(Ordering::SeqCst), 2);
        let count: i64 = e
            .conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get(0))
            .unwrap();
        assert_eq!(count, 1);
        assert!(b
            .inner
            .placed_orders
            .lock()
            .unwrap()
            .iter()
            .all(|o| o.reduce_only && matches!(o.kind, OrderKind::Limit { .. })));
        println!("EXIT_RESIDUAL_PASS retry_side_{side}");
    }
}
#[tokio::test]
async fn test_exit_residual_partial_restart_old_out_of_pool_timeout() {
    for side in [1.0, -1.0] {
        let (mut e, b, path, cfg) =
            exit_residual_engine(&format!("restart_{side}"), side, true, false, true, true).await;
        let now = exit_residual_now();
        let original_entry = get_shadow_str(&e.conn, &k_entry_time("XYZ-ARM")).unwrap();
        b.inner.mids.lock().unwrap().insert(
            "XYZ-ARM".into(),
            Price::new(if side > 0.0 { 96.0 } else { 104.0 }).unwrap(),
        );
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        assert_eq!(b.get_positions().await.unwrap()[0].size, side * 1.5);
        drop(e);
        let mut restored = RealTradingEngine::new(
            Arc::new(b.clone()),
            exit_residual_factor(),
            crate::pool::SqliteUniversePool,
            db::open_db(&path).unwrap(),
            &cfg,
        )
        .await
        .unwrap();
        assert_eq!(restored.active_pool, vec!["XYZ-NBIS"]);
        assert_eq!(
            get_shadow_str(&restored.conn, &k_entry_time("XYZ-ARM")).unwrap(),
            original_entry
        );
        assert_eq!(
            get_shadow_float(&restored.conn, &k_sl_pct("XYZ-ARM")),
            Some(0.03)
        );
        b.inner
            .mids
            .lock()
            .unwrap()
            .insert("XYZ-ARM".into(), Price::new(100.0).unwrap());
        restored
            .evaluate_exits_and_risk(
                now + chrono::Duration::hours(2) + chrono::Duration::seconds(1),
                true,
            )
            .await
            .unwrap();
        let orders = b.inner.placed_orders.lock().unwrap();
        let closes: Vec<_> = orders
            .iter()
            .filter(|o| matches!(o.kind, OrderKind::Limit { .. }))
            .collect();
        assert_eq!(closes.len(), 2);
        assert_eq!(
            closes[1].quantity.as_f64(),
            1.5,
            "restart close must follow live residual"
        );
        assert_eq!(
            exit_residual_snapshot(&restored),
            vec![("__FLAT__".into(), 0.0)]
        );
        assert!(get_shadow_str(&restored.conn, &k_entry_time("XYZ-ARM")).is_none());
        let types: Vec<String> = restored
            .conn
            .prepare("SELECT exit_type FROM trades ORDER BY rowid")
            .unwrap()
            .query_map([], |r| r.get(0))
            .unwrap()
            .map(|r| r.unwrap())
            .collect();
        assert_eq!(types, vec!["stop_loss", "timeout"]);
        println!("EXIT_RESIDUAL_PASS restart_side_{side}");
    }
}

#[tokio::test]
async fn test_exit_residual_partial_long_without_equity_tick() {
    exit_residual_partial_probe(1.0, "partial_long_no_equity", false).await;
}
#[tokio::test]
async fn test_exit_residual_partial_short_without_equity_tick() {
    exit_residual_partial_probe(-1.0, "partial_short_no_equity", false).await;
}

// A trusted complete batch must keep the untouched holding when another one shrinks or closes.
#[tokio::test]
async fn test_exit_residual_multi_symbol_preserves_survivor_and_no_orphan() {
    for side in [1.0, -1.0] {
        for partial in [true, false] {
            let (mut e, b, _, _) =
                exit_residual_engine("multi", side, partial, false, true, true).await;
            let mut positions = b.get_positions().await.unwrap();
            positions.push(taud01_pos("XYZ-NBIS", 1.0));
            b.inner.set_positions(positions);
            b.inner
                .mids
                .lock()
                .unwrap()
                .insert("XYZ-NBIS".into(), Price::new(100.0).unwrap());
            b.inner.mids.lock().unwrap().insert(
                "XYZ-ARM".into(),
                Price::new(if side > 0.0 { 96.0 } else { 104.0 }).unwrap(),
            );
            set_shadow_str(
                &e.conn,
                &k_entry_time("XYZ-NBIS"),
                &exit_residual_now().to_rfc3339(),
            )
            .unwrap();
            e.evaluate_exits_and_risk(exit_residual_now(), true)
                .await
                .unwrap();
            let mut expected = vec![("XYZ-NBIS".into(), 1.0)];
            if partial {
                expected.insert(0, ("XYZ-ARM".into(), side * 1.5));
            }
            assert_eq!(exit_residual_snapshot(&e), expected);
            let orders = b.inner.placed_orders.lock().unwrap();
            let old_stops: Vec<_> = orders
                .iter()
                .filter(|i| {
                    i.symbol.as_str() == "XYZ-ARM" && matches!(i.kind, OrderKind::Trigger { .. })
                })
                .collect();
            if partial {
                assert_eq!(old_stops.len(), 1);
                assert_eq!(old_stops[0].quantity.as_f64(), 1.5);
            } else {
                assert!(old_stops.is_empty());
            }
            let survivor = orders
                .iter()
                .find(|i| {
                    i.symbol.as_str() == "XYZ-NBIS" && matches!(i.kind, OrderKind::Trigger { .. })
                })
                .unwrap();
            assert_eq!(survivor.quantity.as_f64(), 1.0);
        }
    }
}

// Keep an already sufficient owned reduce-only SL: residual alignment is not a quantity-rearm policy.
#[tokio::test]
async fn test_exit_residual_existing_sufficient_stop_is_not_replaced() {
    for side in [1.0, -1.0] {
        let (mut e, b, _, _) =
            exit_residual_engine("existing_stop", side, true, false, true, true).await;
        let now = exit_residual_now();
        set_shadow_str(
            &e.conn,
            &k_entry_time("XYZ-ARM"),
            &(now - chrono::Duration::hours(3)).to_rfc3339(),
        )
        .unwrap();
        let id = ClientOrderId::derive(
            &TradeId::new("existing-residual-test"),
            OrderPurpose::StopLoss,
            1,
        );
        let stop_px = if side > 0.0 { 97.0 } else { 103.0 };
        set_shadow_str(&e.conn, &k_sl_cloid("XYZ-ARM"), &id.to_hex()).unwrap();
        set_shadow_float(&e.conn, &k_sl_px("XYZ-ARM"), stop_px).unwrap();
        *b.inner.open_orders.lock().unwrap() = Ok(vec![HlOpenOrder {
            symbol: Symbol::new("XYZ-ARM"),
            oid: 12,
            limit_px: Price::new(stop_px).unwrap(),
            quantity: Quantity::new(2.0).unwrap(),
            side: if side > 0.0 { "A".into() } else { "B".into() },
            timestamp_ms: 0,
            is_trigger: true,
            trigger_condition: Some(format!(
                "Price {} {stop_px}",
                if side > 0.0 { "below" } else { "above" }
            )),
            cloid: Some(id.to_hex()),
            reduce_only: true,
        }]);
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        assert_eq!(
            exit_residual_snapshot(&e),
            vec![("XYZ-ARM".into(), side * 1.5)]
        );
        assert_eq!(
            get_shadow_str(&e.conn, &k_sl_cloid("XYZ-ARM")),
            Some(id.to_hex())
        );
        let orders = b.inner.placed_orders.lock().unwrap();
        assert_eq!(
            orders.len(),
            1,
            "sufficient old SL should not produce a replacement"
        );
        assert!(matches!(orders[0].kind, OrderKind::Limit { .. }));
    }
}

#[tokio::test]
async fn test_exit_residual_reduce_only_recheck_uses_live_remaining_size() {
    for side in [1.0, -1.0] {
        for record in [false, true] {
            let (mut e, b, _, _) =
                exit_residual_engine("reject_recheck", side, false, false, true, true).await;
            *b.reject_remaining.lock().unwrap() = Some(1.5);
            b.inner.mids.lock().unwrap().insert(
                "XYZ-ARM".into(),
                Price::new(if side > 0.0 { 96.0 } else { 104.0 }).unwrap(),
            );
            e.evaluate_exits_and_risk(exit_residual_now(), record)
                .await
                .unwrap();
            assert_eq!(e.cached_positions[0].size, side * 1.5);
            let orders = b.inner.placed_orders.lock().unwrap();
            let stop = orders
                .iter()
                .find(|i| matches!(i.kind, OrderKind::Trigger { .. }))
                .unwrap();
            assert_eq!(stop.quantity.as_f64(), 1.5);
            if record {
                assert_eq!(
                    exit_residual_snapshot(&e),
                    vec![("XYZ-ARM".into(), side * 1.5)]
                );
            }
            let count: i64 = e
                .conn
                .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get(0))
                .unwrap();
            assert_eq!(
                count, 0,
                "a rejected close must not invent an acknowledged fill"
            );
        }
    }
}

#[tokio::test]
async fn test_exit_residual_zero_fill_keeps_full_position_and_keys() {
    for side in [1.0, -1.0] {
        let (mut e, b, _, _) =
            exit_residual_engine("zero_fill", side, false, false, true, true).await;
        b.zero_fill.store(true, Ordering::SeqCst);
        let entry = get_shadow_str(&e.conn, &k_entry_time("XYZ-ARM"));
        b.inner.mids.lock().unwrap().insert(
            "XYZ-ARM".into(),
            Price::new(if side > 0.0 { 96.0 } else { 104.0 }).unwrap(),
        );
        e.evaluate_exits_and_risk(exit_residual_now(), true)
            .await
            .unwrap();
        assert_eq!(e.cached_positions[0].size, side * 2.0);
        assert_eq!(
            exit_residual_snapshot(&e),
            vec![("XYZ-ARM".into(), side * 2.0)]
        );
        assert_eq!(get_shadow_str(&e.conn, &k_entry_time("XYZ-ARM")), entry);
        let count: i64 = e
            .conn
            .query_row("SELECT COUNT(*) FROM trades", [], |r| r.get(0))
            .unwrap();
        assert_eq!(count, 0);
    }
}

#[tokio::test]
async fn test_exit_residual_degraded_view_does_not_promote_cached_only_symbols() {
    let (mut e, b, _, _) =
        exit_residual_engine("degraded_subset", 1.0, true, false, true, true).await;
    let missing = "XYZ-UNOBSERVED";
    e.cached_positions.push(taud01_pos(missing, 1.0));
    let id = ClientOrderId::derive(
        &TradeId::new("unobserved-owned-stop"),
        OrderPurpose::StopLoss,
        1,
    );
    set_shadow_str(&e.conn, &k_sl_cloid(missing), &id.to_hex()).unwrap();
    b.inner.set_degraded(true);
    b.inner
        .mids
        .lock()
        .unwrap()
        .insert("XYZ-ARM".into(), Price::new(96.0).unwrap());
    e.evaluate_exits_and_risk(exit_residual_now(), false)
        .await
        .unwrap();
    assert_eq!(
        e.cached_positions
            .iter()
            .find(|p| p.symbol.as_str() == "XYZ-ARM")
            .unwrap()
            .size,
        1.5
    );
    assert_eq!(
        e.cached_positions
            .iter()
            .find(|p| p.symbol.as_str() == missing)
            .unwrap()
            .size,
        1.0
    );
    assert_eq!(
        get_shadow_str(&e.conn, &k_sl_cloid(missing)),
        Some(id.to_hex())
    );
    let orders = b.inner.placed_orders.lock().unwrap();
    assert!(
        orders.iter().all(|i| i.symbol.as_str() != missing),
        "cached-only holding is not a newly confirmed SL target"
    );
    let stop = orders
        .iter()
        .find(|i| matches!(i.kind, OrderKind::Trigger { .. }))
        .unwrap();
    assert_eq!(stop.quantity.as_f64(), 1.5);
}

#[tokio::test]
async fn test_pl07_evaluate_exits_without_mid_price_executes_timeout_and_eod() {
    let now = exit_residual_now();

    // 1. 超时强平：持仓满 3 小时，mids 为空字典
    {
        let (mut e, b, _, _) =
            exit_residual_engine("pl07_timeout", 1.0, false, false, true, false).await;
        // 清空所有行情 mids，模拟 get_all_mids 失败或网络拉取不到该标的行情
        b.inner.mids.lock().unwrap().clear();
        // 设置持仓已达 3 小时
        set_shadow_str(
            &e.conn,
            &k_entry_time("XYZ-ARM"),
            &(now - chrono::Duration::hours(3)).to_rfc3339(),
        )
        .unwrap();
        // 执行出场评估
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        let orders = b.inner.placed_orders.lock().unwrap();
        let close_orders: Vec<_> = orders
            .iter()
            .filter(|o| o.reduce_only && !matches!(o.kind, OrderKind::Trigger { .. }))
            .collect();
        assert_eq!(
            close_orders.len(),
            1,
            "mids 为空时，持仓超时必须强制触发市价平仓"
        );
        assert_eq!(close_orders[0].symbol.as_str(), "XYZ-ARM");
    }

    // 2. EOD 强平：到达收盘时点 (21:00 UTC)，mids 为空字典
    {
        let (mut e, b, _, _) =
            exit_residual_engine("pl07_eod", 1.0, false, false, true, false).await;
        b.inner.mids.lock().unwrap().clear();
        let eod_time = now.with_hour(21).unwrap();
        e.evaluate_exits_and_risk(eod_time, true).await.unwrap();
        let orders = b.inner.placed_orders.lock().unwrap();
        let close_orders: Vec<_> = orders
            .iter()
            .filter(|o| o.reduce_only && !matches!(o.kind, OrderKind::Trigger { .. }))
            .collect();
        assert_eq!(
            close_orders.len(),
            1,
            "mids 为空时，到达 EOD 必须强制触发市价平仓"
        );
        assert_eq!(close_orders[0].symbol.as_str(), "XYZ-ARM");
    }

    // 3. 动态止损/止盈：持仓 1 小时，非 EOD，mids 为空字典
    {
        let (mut e, b, _, _) =
            exit_residual_engine("pl07_skip_dyn", 1.0, false, false, true, false).await;
        b.inner.mids.lock().unwrap().clear();
        // 持仓仅 1 小时，未超时，且非 EOD
        e.evaluate_exits_and_risk(now, true).await.unwrap();
        let orders = b.inner.placed_orders.lock().unwrap();
        let close_orders: Vec<_> = orders
            .iter()
            .filter(|o| o.reduce_only && !matches!(o.kind, OrderKind::Trigger { .. }))
            .collect();
        assert_eq!(
            close_orders.len(),
            0,
            "mids 为空且未到超时/EOD 时，动态止损安全跳过，绝不发市价平仓单"
        );
    }
}

#[tokio::test]
async fn test_pl01_internal_close_db_failure_preserves_anchor() {
    let (mut e, b, _, _) =
        exit_residual_engine("pl01_db_fail", 1.0, false, false, true, false).await;
    let now = exit_residual_now();
    b.inner
        .mids
        .lock()
        .unwrap()
        .insert("XYZ-ARM".into(), Price::new(100.0).unwrap());

    // 设置触发超时平仓
    set_shadow_str(
        &e.conn,
        &k_entry_time("XYZ-ARM"),
        &(now - chrono::Duration::hours(3)).to_rfc3339(),
    )
    .unwrap();

    // 注入数据库触发器，使 trades 插入必失败
    e.conn
        .execute_batch(
            "CREATE TRIGGER fail_trades_pl01 BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT, 'forced DB insert failure for PL01'); END;",
        )
        .unwrap();

    // 执行平仓（会发出订单成交，但在插入 trades 表时失败）
    let _ = e.evaluate_exits_and_risk(now, true).await;

    // 验证：锚点 entry_time 绝不能被抹除！必须保留以供后续对账恢复
    let entry_time = get_shadow_str(&e.conn, &k_entry_time("XYZ-ARM"));
    assert!(
        entry_time.is_some(),
        "落库失败时 entry_time 锚点必须保留供对账恢复，绝不能提前 clear"
    );
}

#[tokio::test]
async fn test_pl02_reduce_only_rejection_empty_position_preserves_anchor() {
    let (mut e, b, _, _) =
        exit_residual_engine("pl02_reduce_only", 1.0, false, false, true, false).await;
    let now = exit_residual_now();
    b.inner
        .mids
        .lock()
        .unwrap()
        .insert("XYZ-ARM".into(), Price::new(100.0).unwrap());

    // 设置触发超时平仓
    set_shadow_str(
        &e.conn,
        &k_entry_time("XYZ-ARM"),
        &(now - chrono::Duration::hours(3)).to_rfc3339(),
    )
    .unwrap();

    // 模拟交易所返回 reduce-only 拒单，且链上持仓已为 0（外部已平仓）
    *b.reject_remaining.lock().unwrap() = Some(0.0);

    // 执行出场评估，内部捕获到 reduce-only 拒单并确认空仓
    let _ = e.evaluate_exits_and_risk(now, true).await;

    // 验证：锚点 entry_time 绝不能被删除，以便后续 discover_external_closes 能够扫描出并建立待补记游标
    let entry_time = get_shadow_str(&e.conn, &k_entry_time("XYZ-ARM"));
    assert!(
        entry_time.is_some(),
        "reduce-only 确认空仓后 entry_time 锚点必须保留，等待外部对账扫描"
    );
}

#[tokio::test]
async fn test_pl03_close_fill_qty_clamped_to_req_qty() {
    let (mut e, b, _, _) =
        exit_residual_engine("pl03_clamp", 1.0, false, false, true, false).await;
    let now = exit_residual_now();
    b.inner
        .mids
        .lock()
        .unwrap()
        .insert("XYZ-ARM".into(), Price::new(100.0).unwrap());

    // 设置持仓 3 小时超时
    set_shadow_str(
        &e.conn,
        &k_entry_time("XYZ-ARM"),
        &(now - chrono::Duration::hours(3)).to_rfc3339(),
    )
    .unwrap();

    // 开启恶意膨胀回报（返回 5 倍数量）
    b.inflate_fill.store(true, Ordering::SeqCst);

    // 执行出场平仓
    e.evaluate_exits_and_risk(now, true).await.unwrap();

    // 验证：落入 event_log 表中的 size 必须被截断到实际请求数量 2.0，而不是膨胀后的 10.0
    let log_data: String = e
        .conn
        .query_row(
            "SELECT data FROM event_log WHERE event_type='position_closed' ORDER BY id DESC LIMIT 1",
            [],
            |r| r.get(0),
        )
        .unwrap();
    let parsed: serde_json::Value = serde_json::from_str(&log_data).unwrap();
    let exit_sz = parsed["size"].as_f64().unwrap();
    assert_eq!(
        exit_sz, 2.0,
        "平仓回报数量超过请求量时必须安全裁剪到 requested qty，杜绝膨胀"
    );
}

