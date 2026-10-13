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
