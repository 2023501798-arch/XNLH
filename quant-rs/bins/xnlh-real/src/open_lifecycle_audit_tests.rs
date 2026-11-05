use std::collections::VecDeque;

#[derive(Clone)]
struct AuditMockBroker {
    positions: Arc<std::sync::Mutex<Result<Vec<HlPosition>>>>,
    open_orders: Arc<std::sync::Mutex<Result<Vec<hl_client::HlOpenOrder>>>>,
    mids: Arc<std::sync::Mutex<HashMap<String, Price>>>,
    placed_orders: Arc<std::sync::Mutex<Vec<OrderIntent>>>,
    place_order_queue: Arc<std::sync::Mutex<VecDeque<Result<OrderExecutionResult>>>>,
    default_place_result: Arc<std::sync::Mutex<Option<Result<OrderExecutionResult>>>>,
    degraded: Arc<AtomicBool>,
    cancelled_cloids: Arc<std::sync::Mutex<Vec<String>>>,
    order_status_queries: Arc<std::sync::Mutex<HashMap<String, Result<OrderStatusQuery>>>>,
    place_order_hook: Arc<std::sync::Mutex<Option<Arc<dyn Fn(&OrderIntent) + Send + Sync>>>>,
}

impl AuditMockBroker {
    fn new() -> Self {
        Self {
            positions: Arc::new(std::sync::Mutex::new(Ok(Vec::new()))),
            open_orders: Arc::new(std::sync::Mutex::new(Ok(Vec::new()))),
            mids: Arc::new(std::sync::Mutex::new(HashMap::new())),
            placed_orders: Arc::new(std::sync::Mutex::new(Vec::new())),
            place_order_queue: Arc::new(std::sync::Mutex::new(VecDeque::new())),
            default_place_result: Arc::new(std::sync::Mutex::new(None)),
            degraded: Arc::new(AtomicBool::new(false)),
            cancelled_cloids: Arc::new(std::sync::Mutex::new(Vec::new())),
            order_status_queries: Arc::new(std::sync::Mutex::new(HashMap::new())),
            place_order_hook: Arc::new(std::sync::Mutex::new(None)),
        }
    }

    #[allow(dead_code)]
    fn queue_place_result(&self, res: Result<OrderExecutionResult>) {
        self.place_order_queue.lock().unwrap().push_back(res);
    }

    #[allow(dead_code)]
    fn set_default_place_result(&self, res: Result<OrderExecutionResult>) {
        *self.default_place_result.lock().unwrap() = Some(res);
    }

    #[allow(dead_code)]
    fn set_positions(&self, pos: Vec<HlPosition>) {
        *self.positions.lock().unwrap() = Ok(pos);
    }

    #[allow(dead_code)]
    fn set_positions_err(&self, err_msg: &str) {
        *self.positions.lock().unwrap() = Err(anyhow::anyhow!("{}", err_msg));
    }

    #[allow(dead_code)]
    fn set_degraded(&self, d: bool) {
        self.degraded.store(d, Ordering::SeqCst);
    }

    #[allow(dead_code)]
    fn set_order_status(&self, cloid_hex: &str, status: Result<OrderStatusQuery>) {
        self.order_status_queries
            .lock()
            .unwrap()
            .insert(cloid_hex.to_string(), status);
    }

    #[allow(dead_code)]
    fn set_place_order_hook<H: Fn(&OrderIntent) + Send + Sync + 'static>(&self, hook: H) {
        *self.place_order_hook.lock().unwrap() = Some(Arc::new(hook));
    }
}

impl hl_client::Broker for AuditMockBroker {
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        self.positions
            .lock()
            .unwrap()
            .as_ref()
            .map(|p| p.clone())
            .map_err(|e| anyhow::anyhow!("{}", e))
    }

    async fn get_equity(&self) -> Result<hl_client::HlEquity> {
        Ok(hl_client::HlEquity {
            account_value: 1000.0,
            total_margin_used: 0.0,
            total_ntl_pos: 0.0,
            total_raw_usd: 1000.0,
            withdrawable: 1000.0,
            equity_trusted: true,
            updated_at: Utc::now(),
        })
    }

    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        Ok(self.mids.lock().unwrap().clone())
    }

    async fn get_candles(&self, _s: &Symbol, _i: &str, _st: i64, _et: i64) -> Result<Vec<Bar>> {
        Ok(Vec::new())
    }

    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        Ok(HashMap::new())
    }

    async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
        if let Some(ref hook) = *self.place_order_hook.lock().unwrap() {
            hook(&intent);
        }
        self.placed_orders.lock().unwrap().push(intent.clone());
        let res = if let Some(queued) = self.place_order_queue.lock().unwrap().pop_front() {
            queued
        } else if let Some(ref def) = *self.default_place_result.lock().unwrap() {
            def.as_ref()
                .map(|r| r.clone())
                .map_err(|e| anyhow::anyhow!("{}", e))
        } else {
            Ok(OrderExecutionResult {
                symbol: intent.symbol.clone(),
                client_order_id: intent.client_order_id,
                outcome: if matches!(intent.kind, OrderKind::Trigger { .. }) {
                    OrderOutcome::WaitingForTrigger
                } else { OrderOutcome::Filled {
                    oid: 1001,
                    avg_px: intent
                        .price
                        .map(|p| p.as_f64().to_string())
                        .unwrap_or_else(|| "100.0".to_string()),
                    total_sz: intent.quantity.as_f64().to_string(),
                } },
            })
        };

        if let Ok(ref outcome) = res {
            if let OrderOutcome::Filled {
                ref avg_px,
                ref total_sz,
                ..
            } = outcome.outcome
            {
                if let (Ok(f_sz), Ok(f_px)) = (total_sz.parse::<f64>(), avg_px.parse::<f64>()) {
                    if f_sz > 0.0 && !intent.reduce_only {
                        let mut pos_guard = self.positions.lock().unwrap();
                        if let Ok(ref mut pos_vec) = *pos_guard {
                            let sz = if intent.is_buy { f_sz } else { -f_sz };
                            pos_vec.retain(|p| p.symbol != intent.symbol);
                            pos_vec.push(HlPosition {
                                symbol: intent.symbol.clone(),
                                size: sz,
                                entry_price: Some(
                                    Price::new(f_px).unwrap_or(Price::new(100.0).unwrap()),
                                ),
                                unrealized_pnl: 0.0,
                                return_on_equity: 0.0,
                                liquidation_price: None,
                                margin_used: f_sz * f_px / 2.0,
                                max_leverage: 2,
                            });
                        }
                    }
                }
            }
        }
        res
    }

    async fn cancel_by_cloid(&self, _s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
        self.cancelled_cloids.lock().unwrap().push(c.to_hex());
        Ok(CancelOutcome::Cancelled)
    }

    async fn cancel_by_oid(&self, _s: &Symbol, _o: u64) -> Result<CancelOutcome> {
        Ok(CancelOutcome::Cancelled)
    }

    async fn get_open_orders(&self) -> Result<Vec<hl_client::HlOpenOrder>> {
        self.open_orders
            .lock()
            .unwrap()
            .as_ref()
            .map(|v| v.clone())
            .map_err(|e| anyhow::anyhow!("{}", e))
    }

    async fn query_order_by_cloid(
        &self,
        _symbol: &Symbol,
        cloid: ClientOrderId,
        _expected: Option<hl_client::OrderQueryExpectation>,
    ) -> Result<OrderStatusQuery> {
        let hex = cloid.to_hex();
        let guard = self.order_status_queries.lock().unwrap();
        if let Some(res) = guard.get(&hex) {
            return res
                .as_ref()
                .map(|s| s.clone())
                .map_err(|e| anyhow::anyhow!("{}", e));
        }
        Ok(OrderStatusQuery::NotFound)
    }

    fn positions_degraded(&self) -> bool {
        self.degraded.load(Ordering::SeqCst)
    }

    async fn update_leverage(&self, _s: &Symbol, _l: u32, _c: bool) -> Result<()> {
        Ok(())
    }
}

// =========================================================================
// 场景 1: 开仓意图发单前持久化与未决终态对账释放
// =========================================================================

/// 场景 1A: 发单前 SQLite 持久化失败时，绝不发出任何下单请求 (发单数严格为 0)
#[tokio::test]
async fn test_audit_case1_persistence_failure_zero_placement() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-PERSIST";
    engine.active_pool = vec![sym.to_string()];
    engine.incomplete_symbols.clear();
    engine
        .metas
        .insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    // 故意注入 SQLite 持久化失败: 允许读取已有在途，但拦截新在途意图的写入
    engine
        .conn
        .execute_batch(
            "CREATE TRIGGER fail_intent_insert BEFORE INSERT ON shadow_state \
             BEGIN SELECT RAISE(ABORT, 'injected intent insert failure'); END;",
        )
        .unwrap();

    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            now,
            &pool_bars,
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();

    // 契约断言: 意图持久化失败时，下单请求计数绝对为 0，绝不发单裸奔
    assert_eq!(
        broker.placed_orders.lock().unwrap().len(),
        0,
        "持久化失败时发单数严格为 0"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

/// 场景 1B: 发单超时后保留锁槽；撮合流单确认终态为 Cancelled 0 成交后安全释放
#[tokio::test]
async fn test_audit_case1_timeout_retained_and_terminal_cancel_released() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-TIMEOUT";
    engine.active_pool = vec![sym.to_string()];
    engine.incomplete_symbols.clear();
    engine
        .metas
        .insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    // 1. 发单发生网络超时未决
    broker.queue_place_result(Err(anyhow::anyhow!("transport timeout")));

    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            now,
            &pool_bars,
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();

    assert!(engine.in_flight_entries.contains(sym));
    let inflight_list = db::list_inflight_entries(&engine.conn).unwrap();
    assert_eq!(inflight_list.valid_entries.len(), 1);
    let saved_cloid = inflight_list.valid_entries[0].cloid_hex.clone();

    // 2. 第二轮评估: 内存锁槽拦截，绝不重发
    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            now,
            &pool_bars,
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();
    assert_eq!(broker.placed_orders.lock().unwrap().len(), 1);

    // 3. 对账核验: 订单终态确认为 Cancelled 且 0 成交
    broker.set_order_status(
        &saved_cloid,
        Ok(OrderStatusQuery::Cancelled {
            oid: 1001,
            orig_sz: 1.0,
            remaining_sz: 1.0,
            fills: None,
        }),
    );

    engine.reconcile_inflight_entries(now).await.unwrap();

    // 断言: 确认 0 成交终态后，锁槽和持久化意图被干净安全地释放
    assert!(
        !engine.in_flight_entries.contains(sym),
        "终态 0 成交必须释放锁槽"
    );
    assert!(
        db::list_inflight_entries(&engine.conn)
            .unwrap()
            .valid_entries
            .is_empty(),
        "持久化在途记录必须清理"
    );

    let event_cnt: i64 = engine
        .conn
        .query_row(
            "SELECT count(*) FROM event_log WHERE symbol = ? AND event_type = 'entry_cancelled'",
            rusqlite::params![sym],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(event_cnt, 1, "必须记录 entry_cancelled 事件");

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

/// 场景 1C / R1: NotFound 绝不凭时间或空仓自行解锁，持续保留意图与防重，直到迟到事实消歧
#[tokio::test]
async fn test_audit_case1_not_found_safety_window_guard() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-NOTFOUND";
    engine.active_pool = vec![sym.to_string()];
    engine.incomplete_symbols.clear();
    engine
        .metas
        .insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    broker.queue_place_result(Err(anyhow::anyhow!("timeout")));
    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            now,
            &pool_bars,
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();

    let inflight = db::list_inflight_entries(&engine.conn).unwrap();
    let cloid_hex = inflight.valid_entries[0].cloid_hex.clone();

    // 订单状态报告 NotFound (查无记录)
    broker.set_order_status(&cloid_hex, Ok(OrderStatusQuery::NotFound));

    // 1. 在 30 秒时核验
    let early_check = now + chrono::Duration::seconds(30);
    engine
        .reconcile_inflight_entries(early_check)
        .await
        .unwrap();

    // 契约断言: 30 秒内禁止自行解锁
    assert!(
        engine.in_flight_entries.contains(sym),
        "30s 时 NotFound 绝不得自行解锁"
    );
    assert_eq!(
        db::list_inflight_entries(&engine.conn)
            .unwrap()
            .valid_entries
            .len(),
        1,
        "30s 时绝不得删除意图"
    );

    // 2. 超过 120 秒 (130 秒、300 秒) 且确认 open_orders 与持仓均为空: R1 铁律禁止释放！
    let mature_check = now + chrono::Duration::seconds(130);
    engine
        .reconcile_inflight_entries(mature_check)
        .await
        .unwrap();

    assert!(
        engine.in_flight_entries.contains(sym),
        "R1 铁律: 超过 120 秒的 NotFound 仍绝不得凭空仓自行释放锁槽！"
    );
    assert_eq!(
        db::list_inflight_entries(&engine.conn)
            .unwrap()
            .valid_entries
            .len(),
        1,
        "R1 铁律: 超过 120 秒的 NotFound 意图必须继续保留"
    );

    // 3. 5 分钟后迟到成交到达: 终态事实消歧，成功恢复持仓并解除在途
    let late_now = now + chrono::Duration::seconds(300);
    broker.set_order_status(
        &cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 9999,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 200.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    engine.reconcile_inflight_entries(late_now).await.unwrap();

    assert!(
        !engine.in_flight_entries.contains(sym),
        "迟到成交核实后原子释放锁槽"
    );
    assert!(
        db::list_inflight_entries(&engine.conn)
            .unwrap()
            .valid_entries
            .is_empty(),
        "迟到成交核实后意图完成交接清理"
    );
    assert_eq!(engine.cached_positions.len(), 1);
    assert_eq!(engine.cached_positions[0].size, 1.0);

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 2: 部分成交与分批成交的精确数量与止损保护
// =========================================================================

/// 场景 2A: 部分成交后取消，按实际成交数量记账并重算结构止损与挂保护
#[tokio::test]
async fn test_audit_case2_partial_fill_cancelled_protection_and_accounting() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-PARTIAL";
    engine.active_pool = vec![sym.to_string()];
    engine.incomplete_symbols.clear();
    engine
        .metas
        .insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    // 模拟下单发生超时
    broker.queue_place_result(Err(anyhow::anyhow!("timeout")));
    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            now,
            &pool_bars,
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();

    let inflight = db::list_inflight_entries(&engine.conn).unwrap();
    let cloid_hex = inflight.valid_entries[0].cloid_hex.clone();

    // 撮合端事实: 订单部分成交 0.35 股后剩余被取消 (avg_px = 200.5)
    broker.set_order_status(
        &cloid_hex,
        Ok(OrderStatusQuery::Cancelled {
            oid: 8888,
            orig_sz: 1.0,
            remaining_sz: 0.65,
            fills: Some(hl_client::OrderFillSummary {
                total_sz: 0.35,
                avg_px: 200.5,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            }),
        }),
    );
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 0.35,
        entry_price: Price::new(200.5),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 0.35 * 200.5 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    // 执行对账恢复
    engine.reconcile_inflight_entries(now).await.unwrap();

    // 验证 2A-1: 本地 cached_positions 严格记录实际成交数量 0.35 (非计划的 1.0)
    let pos = engine
        .cached_positions
        .iter()
        .find(|p| p.symbol.as_str() == sym)
        .expect("必须记录持仓");
    assert_eq!(pos.size, 0.35, "持仓 size 必须严格等于实际成交数量 0.35");
    assert_eq!(pos.entry_price.unwrap().as_f64(), 200.5);

    // 验证 2A-2: 止损单数量严格等于 0.35
    let sl_orders: Vec<OrderIntent> = broker
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .filter(|o| o.reduce_only)
        .cloned()
        .collect();
    assert_eq!(sl_orders.len(), 1, "必须挂出 1 笔止损单");
    assert_eq!(
        sl_orders[0].quantity.as_f64(),
        0.35,
        "止损单 quantity 必须严格等于实际成交数量 0.35"
    );

    // 验证 2A-3: k_sl_pct 是基于 200.5 成交均价重新计算，而不是发单前的估算
    let persisted_sl_pct = db::get_shadow_float(&engine.conn, &db::k_sl_pct(sym)).unwrap();
    assert!(
        persisted_sl_pct > 0.0,
        "必须持久化基于成交价重算的有效止损比例"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

/// 场景 2B: 未终态部分成交为已成交部分挂设止损并保持追踪锁槽
#[tokio::test]
async fn test_audit_case2_open_partial_fill_protected_and_retained() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-OPENPARTIAL";
    engine.active_pool = vec![sym.to_string()];
    engine.incomplete_symbols.clear();
    engine
        .metas
        .insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    broker.queue_place_result(Err(anyhow::anyhow!("timeout")));
    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            now,
            &pool_bars,
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();

    let inflight = db::list_inflight_entries(&engine.conn).unwrap();
    let cloid_hex = inflight.valid_entries[0].cloid_hex.clone();

    // 撮合端事实: 订单仍为 Open，原 1.0，剩余 0.65 (已成交 0.35)
    broker.set_order_status(
        &cloid_hex,
        Ok(OrderStatusQuery::Open {
            oid: 8889,
            limit_px: 200.0,
            orig_sz: 1.0,
            remaining_sz: 0.65,
            fills: Some(hl_client::OrderFillSummary {
                total_sz: 0.35,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            }),
        }),
    );
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 0.35,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 0.35 * 200.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    engine.reconcile_inflight_entries(now).await.unwrap();

    // 验证: 已成交的 0.35 挂设止损保护
    let sl_orders: Vec<OrderIntent> = broker
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .filter(|o| o.reduce_only)
        .cloned()
        .collect();
    assert_eq!(sl_orders.len(), 1);
    assert_eq!(sl_orders[0].quantity.as_f64(), 0.35);

    // 锁槽和在途意图依然保持，等待剩余委托的最终结果
    assert!(engine.in_flight_entries.contains(sym));
    assert_eq!(
        db::list_inflight_entries(&engine.conn)
            .unwrap()
            .valid_entries
            .len(),
        1,
        "未终态订单继续保留在途意图"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 3: 真实 await 中断后重启恢复原 cloid、结构止损、真实时间与去重
// =========================================================================

/// 场景 3: 发单发送中断退出，重启后从数据库找回原 cloid、原始建议止损与原开仓时间
#[tokio::test]
async fn test_audit_case3_await_interrupted_restart_reconciled() {
    let path = taud01_db();
    let sym = "XYZ-INTERRUPT";
    // The mock trigger bar starts at 14:00; like the real candle reader, evaluate only after it closes.
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();

    // 阶段 1: 在真实发送 await 中断
    let db_path_clone = path.clone();
    let saved_cloid_arc = Arc::new(std::sync::Mutex::new(String::new()));
    let saved_cloid_clone = saved_cloid_arc.clone();

    {
        let broker = Arc::new(AuditMockBroker::new());
        // 注册 hook: 当进入 place_order 时，验证 SQLite 中已先原子持久化了意图
        broker.set_place_order_hook(move |intent| {
            let conn = db::open_db(&db_path_clone).unwrap();
            let inflight = db::list_inflight_entries(&conn).unwrap();
            assert_eq!(
                inflight.valid_entries.len(),
                1,
                "发单前必须已持久化在途意图"
            );
            assert_eq!(inflight.valid_entries[0].symbol, "XYZ-INTERRUPT");
            assert_eq!(
                inflight.valid_entries[0].cloid_hex,
                intent.client_order_id.to_hex()
            );
            *saved_cloid_clone.lock().unwrap() = intent.client_order_id.to_hex();
        });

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
            db::open_db(&path).unwrap(),
            &taud01_cfg(),
        )
        .await
        .unwrap();

        engine.active_pool = vec![sym.to_string()];
        engine.incomplete_symbols.clear();
        engine
            .metas
            .insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

        let bars = taud01_bars(sym, now);
        let mut pool_bars = HashMap::new();
        pool_bars.insert(sym.to_string(), bars);
        let mut mids = HashMap::new();
        mids.insert(sym.to_string(), Price::new(200.0).unwrap());

        // 模拟 await 期间网络中断返回错误
        broker.queue_place_result(Err(anyhow::anyhow!("interrupted connection")));

        engine
            .evaluate_entries(
                &[],
                &mids,
                1000.0,
                now,
                &pool_bars,
                true,
                "ALLOWED",
                true,
                false,
            )
            .await
            .unwrap();
    }

    let cloid_hex = saved_cloid_arc.lock().unwrap().clone();
    assert!(!cloid_hex.is_empty(), "必须已捕获发单 cloid");

    // 阶段 2: 进程重启 (新建全新引擎实例)
    let broker2 = Arc::new(AuditMockBroker::new());
    // 交易所事实: 该中断订单实际上已在撮合引擎成交！
    broker2.set_order_status(
        &cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 9999,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    broker2.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 200.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    let factor2 = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let mut engine2 = RealTradingEngine::new(
        broker2.clone(),
        factor2,
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    // 契约断言 1: 重启后内存中的 in_flight_entries 自动从 SQLite 加载恢复
    assert!(
        engine2.in_flight_entries.contains(sym),
        "重启后 in_flight_entries 必须自动找回未决在途标的"
    );

    // 2 小时后执行循环
    let restart_now = now + chrono::Duration::hours(2);
    engine2
        .reconcile_inflight_entries(restart_now)
        .await
        .unwrap();

    // 契约断言 2: 开仓时间严格恢复为原意图创建时间，绝不重置为 restart_now
    let (resolved_time, held_hours) = resolve_entry_time(&engine2.conn, sym, restart_now);
    assert_eq!(resolved_time, now, "开仓时间必须无损恢复为原始发单时间");
    assert_eq!(held_hours, 2, "持仓时间精准计为 2 小时");

    // 契约断言 3: 当天去重标记 k_last_signal_hour 正确保存
    let last_sig = db::get_shadow_str(&engine2.conn, &db::k_last_signal_hour(sym));
    assert!(last_sig.is_some(), "当天去重标记必须已恢复落盘");

    // 契约断言 4: 止损单已挂设成功
    assert!(
        db::get_shadow_str(&engine2.conn, &db::k_sl_cloid(sym)).is_some(),
        "止损单必须已成功挂出"
    );

    drop(engine2);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 4: 事务原子性与提交失败保护
// =========================================================================

/// 场景 4A: 成交后本地数据库提交失败，绝不提前退出，依然成功为真实持仓挂设止损
#[tokio::test]
async fn test_audit_case4_transaction_failure_still_arms_sl() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-TXFAIL";
    engine.active_pool = vec![sym.to_string()];
    engine.incomplete_symbols.clear();
    engine
        .metas
        .insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    // 预先写入在途意图
    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: "0x11111111111111111111111111111111".to_string(),
        trade_id: "TRD_TXFAIL_1".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(196.0),
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();

    // 撮合端事实: 订单已完全成交
    broker.set_order_status(
        &intent.cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 7777,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 200.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    // 破坏 event_log 表，导致 commit_entry_fill_tx 在事务内失败
    engine.conn.execute_batch("DROP TABLE event_log;").unwrap();

    // 执行对账恢复: 本地事务落盘失败
    let rec_res = engine.reconcile_inflight_entries(now).await;
    assert!(rec_res.is_ok(), "引擎整体循环不应崩溃");

    // 关键契约断言: 即使数据库事务失败，arm_exchange_sl 依然被成功调用挂出止损！
    let sl_orders: Vec<OrderIntent> = broker
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .filter(|o| o.reduce_only)
        .cloned()
        .collect();
    assert_eq!(
        sl_orders.len(),
        1,
        "数据库落盘失败时，绝不提前退出，必须继续为真实持仓挂上止损保护！"
    );
    assert_eq!(sl_orders[0].quantity.as_f64(), 1.0);

    // 在途意图因事务失败回滚而继续保留，保留追踪证据
    assert!(engine.in_flight_entries.contains(sym));

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

/// 场景 4B: 重复恢复保证幂等性，position_opened 事件仅记录 1 条
#[tokio::test]
async fn test_audit_case4_idempotent_reconcile_no_duplicate_events() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-IDEMPOTENT";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();

    let commit = db::EntryFillCommit {
        symbol: sym,
        trade_id: "TRD_IDEM_1",
        direction: 1,
        fill_sz: 1.0,
        fill_px: 200.0,
        sl_pct: 0.02,
        entry_time: &now.to_rfc3339(),
        today_period: "2026-10-08-d",
        last_sig_key: "last_sig_XYZ-IDEMPOTENT",
        delete_inflight: true,
    };

    // 第一次提交事务
    db::commit_entry_fill_tx(&engine.conn, &commit).unwrap();

    // 第二次重复提交相同 trade_id 的事务
    db::commit_entry_fill_tx(&engine.conn, &commit).unwrap();

    let event_cnt: i64 = engine
        .conn
        .query_row(
            "SELECT count(*) FROM event_log WHERE trade_id = 'TRD_IDEM_1' AND event_type = 'position_opened'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(
        event_cnt, 1,
        "重复提交事务不得生成多条 position_opened 事件"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 5: 真实循环、429 与降级防护
// =========================================================================

/// 场景 5: Broker 查询遇到 429 或 get_positions 错误时，未决意图不被误清，不重复入场
#[tokio::test]
async fn test_audit_case5_run_once_query_failure_and_degraded_safe() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-DEGRADE";
    engine.active_pool = vec![sym.to_string()];
    engine.incomplete_symbols.clear();
    engine
        .metas
        .insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    // 预置在途意图
    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: "0x55555555555555555555555555555555".to_string(),
        trade_id: "TRD_DEG_1".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(196.0),
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    engine.in_flight_entries.insert(sym.to_string());

    // 模拟 Broker 在对账查询时报 429 限流
    broker.set_order_status(
        &intent.cloid_hex,
        Err(anyhow::anyhow!("HTTP 429 Too Many Requests")),
    );

    // 执行真实 evaluate_entries
    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            now,
            &pool_bars,
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();

    // 断言: 429 报错绝不误删未决意图，绝不误解锁槽，绝不重复发单
    assert!(
        engine.in_flight_entries.contains(sym),
        "429 限流时必须保留在途锁槽"
    );
    assert_eq!(
        broker.placed_orders.lock().unwrap().len(),
        0,
        "锁槽存在时绝不重复发单"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 6: 空头订单与 Gate CLOSED 保护
// =========================================================================

/// 场景 6: 空头入场 (dir = -1) 止损触发价高于入场价；Gate 关闭拦截新开仓但不影响已在途恢复
#[tokio::test]
async fn test_audit_case6_short_entry_and_gate_closed_protection() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-SHORT";
    engine.active_pool = vec![sym.to_string()];
    engine.incomplete_symbols.clear();
    engine
        .metas
        .insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    // 预置在途空头意图 (direction = -1, limit_px = 198.0)
    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: "0x66666666666666666666666666666666".to_string(),
        trade_id: "TRD_SHORT_1".to_string(),
        direction: -1,
        target_qty: 1.0,
        limit_px: 198.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(204.0), // 空头上方结构止损
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    engine.in_flight_entries.insert(sym.to_string());

    // 交易所事实: 空头已成交 (avg_px = 198.0)
    broker.set_order_status(
        &intent.cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 6601,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 198.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: -1.0,
        entry_price: Price::new(198.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 198.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    // 模拟广度门禁 CLOSED: gate_allowed = false
    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            now,
            &pool_bars,
            false,
            "GATE_CLOSED",
            true,
            false,
        )
        .await
        .unwrap();

    // 验证 6A: 空头持仓被正确恢复 (size = -1.0)
    let pos = engine
        .cached_positions
        .iter()
        .find(|p| p.symbol.as_str() == sym)
        .expect("空头持仓必须恢复");
    assert_eq!(pos.size, -1.0, "空头持仓 size 必须为负");

    // 验证 6B: 空头止损单挂设成功，触发价必须高于入场价 (198.0)
    let sl_orders: Vec<OrderIntent> = broker
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .filter(|o| o.reduce_only)
        .cloned()
        .collect();
    assert_eq!(sl_orders.len(), 1, "必须为恢复的空头挂设止损");
    assert!(
        sl_orders[0].is_buy,
        "空头平仓止损单的买卖方向必须为买入 (is_buy = true)"
    );

    let armed_sl_px = db::get_shadow_float(&engine.conn, &db::k_sl_px(sym)).unwrap();
    assert!(
        armed_sl_px > 198.0,
        "空头止损触发价 ({}) 必须高于入场价 (198.0)",
        armed_sl_px
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 7 (R2): 委托限价严禁充当成交均价，真实 userFills 加权均价记账与止损
// =========================================================================

#[tokio::test]
async fn test_audit_case2_limit_vs_actual_fill_price() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-R2-AVG";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();

    // 预置在途意图: 委托限价 202.0
    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: "0x22222222222222222222222222222222".to_string(),
        trade_id: "TRD_R2_1".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 202.0, // 委托限价 202.0
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(190.0),
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    engine.in_flight_entries.insert(sym.to_string());

    // 交易所事实: 实际加权均价 199.6 (非委托限价 202.0)
    // 真实成交由两笔构成: 0.4 @ 199.0 + 0.6 @ 200.0 = 199.6
    broker.set_order_status(
        &intent.cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 3301,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 199.6,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 2,
            },
        }),
    );
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(199.6),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 199.6 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    engine.reconcile_inflight_entries(now).await.unwrap();

    // 契约断言: entry_px 必须落盘真实成交均价 199.6，严禁被委托限价 202.0 冒充！
    let persisted_entry_px = db::get_shadow_float(&engine.conn, &db::k_entry_px(sym)).unwrap();
    assert_eq!(
        persisted_entry_px, 199.6,
        "入场价格必须为真实成交均价 199.6，严禁为限价 202.0"
    );

    // 止损触发价基于真实均价 199.6 计算 (fixed_sl 3%: 199.6 * 0.97 = 193.612, 结构 190 更宽松取 3%)
    let persisted_sl_px = db::get_shadow_float(&engine.conn, &db::k_sl_px(sym)).unwrap();
    assert!(
        (persisted_sl_px - (199.6 * (1.0 - crate::config::FIXED_SL))).abs() < 1e-4,
        "止损价格必须严格基于真实成交均价 199.6 计算"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 8 (R3): 历史成交与当前敞口解耦 — 已平仓/部分减仓/冲突仓位
// =========================================================================

#[tokio::test]
async fn test_audit_case3_already_closed_no_zombie_pos_or_sl() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-R3-CLOSED";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();

    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: "0x33333333333333333333333333333333".to_string(),
        trade_id: "TRD_R3_CLOSED".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(194.0),
        created_at: (now - chrono::Duration::seconds(120)).to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    // C2: 权威平仓证据 — 系统 trades 表已有该 trade_id 的平仓记录
    engine.conn.execute(
        "INSERT INTO trades (ts, trade_id, symbol, direction, alpha_name, entry_price, exit_price, entry_time, exit_time, exit_type, pnl, pnl_pct, fee_total, score, confidence, reason, signal_period)
         VALUES (?1, ?2, ?3, 'LONG', 'breakout', 200.0, 205.0, ?1, ?1, 'TP', 5.0, 0.025, 0.1, 1.0, 1.0, 'take_profit', '2026-10-08-d')",
        rusqlite::params![now.to_rfc3339(), intent.trade_id, sym],
    ).unwrap();
    engine.in_flight_entries.insert(sym.to_string());

    // 交易所事实: 历史订单确实成交了，但目前仓位已平 (positions 为空)
    broker.set_order_status(
        &intent.cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 4401,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some((now - chrono::Duration::seconds(120)).timestamp_millis()),
                last_fill_time_ms: Some((now - chrono::Duration::seconds(120)).timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    broker.set_positions(vec![]); // 已平仓！

    engine.reconcile_inflight_entries(now).await.unwrap();

    // 契约断言:
    // 1. 绝不得重新造出僵尸持仓
    assert!(
        engine
            .cached_positions
            .iter()
            .all(|p| p.symbol.as_str() != sym),
        "已平仓生命周期绝不得在本地重新构建僵尸仓位！"
    );
    // 2. 绝不得挂出孤儿止损单
    let sl_orders = broker.placed_orders.lock().unwrap().clone();
    assert!(
        sl_orders.is_empty(),
        "已平仓标的绝不得向交易所补挂孤儿止损单！"
    );
    // 3. 意图生命周期安全结束，锁槽释放
    assert!(!engine.in_flight_entries.contains(sym));
    assert!(db::list_inflight_entries(&engine.conn)
        .unwrap()
        .valid_entries
        .is_empty());

    // 4. 事件日志记录 entry_fill_already_closed
    let evt_cnt: i64 = engine
        .conn
        .query_row(
            "SELECT count(*) FROM event_log WHERE symbol = ? AND event_type = 'entry_fill_already_closed'",
            rusqlite::params![sym],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(evt_cnt, 1);

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

#[tokio::test]
async fn test_audit_case3_partial_reduction_protects_remaining_exposure() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-R3-REDUCE";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();

    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: "0x33333333333333333333333333333334".to_string(),
        trade_id: "TRD_R3_REDUCE".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(194.0),
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    engine.in_flight_entries.insert(sym.to_string());

    // 交易所事实: 历史成交 1.0，但当前仓位已被部分平掉/减仓至 0.4
    broker.set_order_status(
        &intent.cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 4402,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 0.4,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 0.4 * 200.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    engine.reconcile_inflight_entries(now).await.unwrap();

    // 契约断言:
    // 1. cached_positions 保持真实剩余敞口 0.4
    let pos = engine
        .cached_positions
        .iter()
        .find(|p| p.symbol.as_str() == sym)
        .unwrap();
    assert_eq!(pos.size, 0.4);

    // 2. 止损保护数量严格为剩余敞口 0.4，绝不能按历史成交 1.0 挂止损！
    let sl_orders: Vec<OrderIntent> = broker
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .filter(|o| o.reduce_only)
        .cloned()
        .collect();
    assert_eq!(sl_orders.len(), 1);
    assert_eq!(
        sl_orders[0].quantity.as_f64(),
        0.4,
        "减仓后止损保护必须严格保护剩余敞口 0.4"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

#[tokio::test]
async fn test_audit_case3_conflicting_direction_retains_intent() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-R3-CONFLICT";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();

    // 多头意图 (direction = 1)
    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: "0x33333333333333333333333333333335".to_string(),
        trade_id: "TRD_R3_CONFLICT".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(194.0),
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    engine.in_flight_entries.insert(sym.to_string());

    broker.set_order_status(
        &intent.cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 4403,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    // 交易所当前持仓为空头 (-1.0)！方向冲突！
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: -1.0,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 200.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    engine.reconcile_inflight_entries(now).await.unwrap();

    // 契约断言: 方向冲突时保留在途意图，绝不修改现有仓位或挂错单！
    assert!(engine.in_flight_entries.contains(sym));
    assert_eq!(
        db::list_inflight_entries(&engine.conn)
            .unwrap()
            .valid_entries
            .len(),
        1
    );
    let sl_orders = broker.placed_orders.lock().unwrap().clone();
    assert!(sl_orders.is_empty(), "冲突仓位绝不盲目挂错止损单");

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 9 (R4): 恢复接入常驻循环，优先于原元数据依赖保护；dry_run 隔离
// =========================================================================

#[tokio::test]
async fn test_audit_case4_exits_loop_restores_before_protection_and_dry_run() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-R4-RESTORE";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 30, 0).unwrap(); // 非整点 (15:30)

    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: "0x44444444444444444444444444444444".to_string(),
        trade_id: "TRD_R4_1".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(196.0), // 结构止损 2%
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    engine.in_flight_entries.insert(sym.to_string());

    broker.set_order_status(
        &intent.cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 5501,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 200.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    // 调用非整点常驻出场与风控循环 (无需等待下一小时 evaluate_entries)
    engine.evaluate_exits_and_risk(now, false).await.unwrap();

    // 契约断言:
    // 1. 原元数据 k_sl_pct 已被恢复为结构止损 2% (0.02)，而不是未恢复时的兜底 3% (0.03)！
    let restored_sl_pct = db::get_shadow_float(&engine.conn, &db::k_sl_pct(sym)).unwrap();
    assert!(
        (restored_sl_pct - 0.02).abs() < 1e-4,
        "常驻循环中必须先恢复原元数据，防止误用 3% 兜底覆盖"
    );
    assert!(!engine.in_flight_entries.contains(sym));

    // 2. dry_run 模式测试: dry_run 下绝不执行恢复的真实交易所副作用
    engine.dry_run = true;
    engine.in_flight_entries.insert(sym.to_string());
    engine.reconcile_inflight_entries(now).await.unwrap();
    assert!(
        engine.in_flight_entries.contains(sym),
        "dry_run 模式下跳过恢复，不产生外部查询与副作用"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 10 (R5): 坏意图 fail-closed 锁定，无法识别标的则全局阻断新开仓
// =========================================================================

#[tokio::test]
async fn test_audit_case5_corrupted_intents_fail_closed() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();

    // 注入坏意图 1: 定位明确的 symbol 但数值损坏 (target_qty = NaN)
    let bad_val_nan = serde_json::json!({
        "symbol": "XYZ-CORRUPT",
        "cloid_hex": "0x11111111111111111111111111111111",
        "trade_id": "TRD_BAD_1",
        "direction": 1,
        "target_qty": f64::NAN,
        "limit_px": 200.0,
        "bar_time": "20261008_150000",
        "today_period": "2026-10-08-d",
        "suggested_stop_val": null,
        "created_at": "2026-10-08T15:00:00Z"
    });
    db::set_shadow_str(
        &conn,
        "entry_inflight_XYZ-CORRUPT",
        &bad_val_nan.to_string(),
    )
    .unwrap();

    let scan = db::list_inflight_entries(&conn).unwrap();
    assert!(scan.valid_entries.is_empty());
    assert!(
        scan.corrupted_symbols.iter().any(|s| s == "XYZ-CORRUPT"),
        "损坏行必须识别出 symbol 并锁定"
    );

    // 注入坏意图 2: 无法识别 symbol 的损坏 key
    db::set_shadow_str(&conn, "entry_inflight_", "corrupted_json").unwrap();
    let scan2 = db::list_inflight_entries(&conn).unwrap();
    assert!(
        scan2.unidentifiable_corrupted,
        "无法识别标的的损坏必须标记 unidentifiable"
    );

    // 引擎重启加载该数据库
    let broker = Arc::new(AuditMockBroker::new());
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

    // 契约断言:
    // 1. XYZ-CORRUPT 被装入 in_flight_entries 锁定
    assert!(engine.in_flight_entries.contains("XYZ-CORRUPT"));
    // 2. 全局 entries_blocked_due_to_db_corruption 被置为 true
    assert!(engine.entries_blocked_due_to_db_corruption);

    // 3. 评估开仓: 必须 fail-closed 退出，绝不发单
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars("XYZ-CORRUPT", now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert("XYZ-CORRUPT".to_string(), bars);
    let mids = HashMap::new();

    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            now,
            &pool_bars,
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();
    assert_eq!(
        broker.placed_orders.lock().unwrap().len(),
        0,
        "数据库损坏必须阻断开仓"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 11 (R6): 推进峰值不回退覆盖，删除失败绝不释放内存锁
// =========================================================================

#[tokio::test]
async fn test_audit_case6_peak_protection_and_tx_rollback() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-R6-PEAK";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();

    // 预先写入已经推进的高位 peak 220.0
    db::set_shadow_float(&engine.conn, &db::k_peak(sym), 220.0).unwrap();

    // 成交价格为 200.0
    let commit = db::EntryFillCommit {
        symbol: sym,
        trade_id: "TRD_R6_PEAK",
        direction: 1, // 多头
        fill_sz: 1.0,
        fill_px: 200.0,
        sl_pct: 0.03,
        entry_time: &now.to_rfc3339(),
        today_period: "2026-10-08-d",
        last_sig_key: "last_sig_XYZ-R6-PEAK",
        delete_inflight: true,
    };

    db::commit_entry_fill_tx(&engine.conn, &commit).unwrap();

    // 契约断言: peak 绝不回退到 200.0，必须维持已推进的 220.0！
    let peak_after = db::get_shadow_float(&engine.conn, &db::k_peak(sym)).unwrap();
    assert_eq!(
        peak_after, 220.0,
        "重复或迟到恢复绝不得使已有推进的 peak 价格回退！"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 12 (B2): 订单与持仓归属严格校验 (异生命周期/冲突仓位绝不提交覆盖)
// =========================================================================

#[tokio::test]
async fn test_audit_b2_conflicting_position_attribution_retains_intent_and_params() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-B2-ATTR";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();

    // 1. 模拟数据库中已存在同标的另一生命周期仓位 (例如人工开仓或先前订单 TRD_EXISTING)
    db::set_shadow_str(&engine.conn, &db::k_entry_trade_id(sym), "TRD_EXISTING").unwrap();
    db::set_shadow_float(&engine.conn, &db::k_entry_px(sym), 150.0).unwrap();
    db::set_shadow_float(&engine.conn, &db::k_sl_pct(sym), 0.05).unwrap();

    // 2. 传入属于另一意图 TRD_NEW 的成交订单
    let cloid_hex = "0x22222222222222222222222222222222";
    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: cloid_hex.to_string(),
        trade_id: "TRD_NEW".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(194.0),
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    engine.in_flight_entries.insert(sym.to_string());

    broker.set_order_status(
        cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 9901,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    // 交易所持仓量为 1.0
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(150.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 150.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    // 3. 执行对账
    let res = engine.reconcile_inflight_entries(now).await;
    assert!(res.is_ok());

    // 契约断言 (B2):
    // ① 原意图不得删除/释放，内存锁槽保留
    assert!(
        engine.in_flight_entries.contains(sym),
        "归属冲突时，原在途意图内存锁必须保留以待人工排查"
    );
    assert!(
        db::get_inflight_entry(&engine.conn, sym).unwrap().is_some(),
        "归属冲突时，数据库中的在途意图绝不得删除"
    );

    // ② 绝不得覆盖已有仓位的元数据
    let tid_after = db::get_shadow_str(&engine.conn, &db::k_entry_trade_id(sym)).unwrap();
    assert_eq!(tid_after, "TRD_EXISTING", "绝不得篡改已有仓位的 trade_id 归属！");
    let ep_after = db::get_shadow_float(&engine.conn, &db::k_entry_px(sym)).unwrap();
    assert_eq!(ep_after, 150.0, "绝不得覆盖已有仓位的开仓均价！");

    // ③ 绝不得向交易所挂错误保护止损
    let sl_orders = broker.placed_orders.lock().unwrap().clone();
    assert!(
        sl_orders.is_empty(),
        "归属冲突时绝不得用新意图参数挂错误止损！"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 13 (B3): 递增分批成交更新累计均价与止损，首笔成交时间保持冻结
// =========================================================================

#[tokio::test]
async fn test_audit_b3_incremental_partial_fills_and_first_fill_time_pinned() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-B3-INCR";
    let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let t1 = t0 + chrono::Duration::minutes(5);

    let cloid_hex = "0x33333333333333333333333333333333";
    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: cloid_hex.to_string(),
        trade_id: "TRD_INCR_1".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 120.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(95.0),
        created_at: t0.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    engine.in_flight_entries.insert(sym.to_string());

    // 第一轮: 首次部分成交 0.4 @ 100.0 (首笔成交时间 t0)
    broker.set_order_status(
        cloid_hex,
        Ok(OrderStatusQuery::Open {
            oid: 8801,
            limit_px: 120.0,
            orig_sz: 1.0,
            remaining_sz: 0.6,
            fills: Some(hl_client::OrderFillSummary {
                total_sz: 0.4,
                avg_px: 100.0,
                first_fill_time_ms: Some(t0.timestamp_millis()),
                last_fill_time_ms: Some(t0.timestamp_millis()),
                fill_count: 1,
            }),
        }),
    );
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 0.4,
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 0.4 * 100.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    engine.reconcile_inflight_entries(t0).await.unwrap();

    // 校验第 1 轮状态:
    assert_eq!(db::get_shadow_float(&engine.conn, &db::k_entry_px(sym)).unwrap(), 100.0);
    let entry_time_1 = db::get_shadow_str(&engine.conn, &db::k_entry_time(sym)).unwrap();
    assert_eq!(entry_time_1, t0.to_rfc3339());
    assert_eq!(db::get_shadow_float(&engine.conn, &db::k_peak(sym)).unwrap(), 100.0);

    // 假设在持仓期间价格推进，peak 更新为 105.0
    db::set_shadow_float(&engine.conn, &db::k_peak(sym), 105.0).unwrap();

    // 第二轮: 剩余 0.6 成交 @ 110.0，累计 1.0 @ 106.0，最后一笔时间为 t1
    broker.set_order_status(
        cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 8801,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 106.0,
                first_fill_time_ms: Some(t0.timestamp_millis()),
                last_fill_time_ms: Some(t1.timestamp_millis()),
                fill_count: 2,
            },
        }),
    );
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(106.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 1.0 * 106.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    engine.reconcile_inflight_entries(t1).await.unwrap();

    // 校验第 2 轮状态 (B3 契约):
    // ① 首笔成交时间绝不顺延至 t1，必须牢牢冻结在 t0！
    let entry_time_2 = db::get_shadow_str(&engine.conn, &db::k_entry_time(sym)).unwrap();
    assert_eq!(entry_time_2, t0.to_rfc3339(), "开仓持有时间必须锚定首笔成交时间，绝不随后续成交顺延！");

    // ② 累计均价更新为 106.0
    let entry_px_2 = db::get_shadow_float(&engine.conn, &db::k_entry_px(sym)).unwrap();
    assert_eq!(entry_px_2, 106.0, "分批成交推进后，entry_px 必须更新为累计加权均价！");

    // ③ peak 保护: 105.0 推进值与 106.0 比较，取 max(105, 106) = 106.0，绝不回退
    let peak_2 = db::get_shadow_float(&engine.conn, &db::k_peak(sym)).unwrap();
    assert!(peak_2 >= 105.0, "推进 peak 绝不回退");

    // ④ 审计事件追溯: position_opened 只有 1 条，新增 1 条 position_fill_increment
    let opened_cnt: i64 = engine
        .conn
        .query_row(
            "SELECT COUNT(*) FROM event_log WHERE event_type = 'position_opened' AND trade_id = 'TRD_INCR_1';",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(opened_cnt, 1, "position_opened 事件必须幂等唯一");

    let incr_cnt: i64 = engine
        .conn
        .query_row(
            "SELECT COUNT(*) FROM event_log WHERE event_type = 'position_fill_increment' AND trade_id = 'TRD_INCR_1';",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(incr_cnt, 1, "必须记录增量成交事件 position_fill_increment");

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 14 (B4): 多标的持仓缓存隔离 (更新 A 不抹去 B)
// =========================================================================

#[tokio::test]
async fn test_audit_b4_multi_symbol_cache_isolation_no_wipeout() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym_a = "SYM_A";
    let sym_b = "SYM_B";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();

    // 1. 预设引擎内存中已存在标的 A 的持仓
    let pos_a = HlPosition {
        symbol: Symbol::new(sym_a),
        size: 2.0,
        entry_price: Price::new(50.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 100.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    };
    engine.cached_positions = vec![pos_a.clone()];

    // 2. 标的 B 在途意图完全成交
    let cloid_b = "0x44444444444444444444444444444444";
    let intent_b = db::InflightEntryIntent {
        symbol: sym_b.to_string(),
        cloid_hex: cloid_b.to_string(),
        trade_id: "TRD_B_FILL".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 100.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(95.0),
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent_b).unwrap();
    engine.in_flight_entries.insert(sym_b.to_string());

    broker.set_order_status(
        cloid_b,
        Ok(OrderStatusQuery::Filled {
            oid: 9902,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 100.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    let pos_b = HlPosition {
        symbol: Symbol::new(sym_b),
        size: 1.0,
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 100.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    };
    broker.set_positions(vec![pos_a.clone(), pos_b.clone()]);

    // 3. 执行对账
    engine.reconcile_inflight_entries(now).await.unwrap();

    // 契约断言 (B4):
    // ① 标的 A 的持仓必须完好无损保留在 cached_positions 中，绝未被抹去！
    assert!(
        engine.cached_positions.iter().any(|p| p.symbol.as_str() == sym_a),
        "B4 铁律: 单标的恢复绝不得抹除其他标的的既有缓存持仓！"
    );
    assert!(
        engine.cached_positions.iter().any(|p| p.symbol.as_str() == sym_b),
        "标的 B 必须成功合并入 cached_positions"
    );
    assert_eq!(engine.cached_positions.len(), 2);

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

// =========================================================================
// 场景 15 (B4): 恢复中从空变有仓 (clearinghouse 缓存延迟时保留意图，不误删)
// =========================================================================

#[tokio::test]
async fn test_audit_b4_clearinghouse_delay_empty_then_open_retained() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();

    let sym = "XYZ-B4-DELAY";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();

    let cloid_hex = "0x55555555555555555555555555555555";
    let intent = db::InflightEntryIntent {
        symbol: sym.to_string(),
        cloid_hex: cloid_hex.to_string(),
        trade_id: "TRD_B4_DELAY".to_string(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".to_string(),
        today_period: "2026-10-08-d".to_string(),
        suggested_stop_val: Some(194.0),
        created_at: now.to_rfc3339(), // 刚创建 0 秒
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    engine.in_flight_entries.insert(sym.to_string());

    // 撮合端: 已 Filled
    broker.set_order_status(
        cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 9903,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    // 第一拍: clearinghouseState 存在缓存延迟，返回空仓！
    broker.set_positions(vec![]);

    engine.reconcile_inflight_entries(now).await.unwrap();

    // 契约断言 (B4):
    // age < 60s 且无已平仓事实证据时，绝不得武断当作已平仓删除意图！必须保留等待下一拍！
    assert!(
        engine.in_flight_entries.contains(sym),
        "清算层缓存延迟返回空仓时，意图内存锁必须保留"
    );
    assert!(
        db::get_inflight_entry(&engine.conn, sym).unwrap().is_some(),
        "清算层缓存延迟返回空仓时，数据库在途意图必须保留"
    );

    // 第二拍: 10 秒后清算层缓存更新，返回真实持仓 ("从空变有仓")
    let now_2 = now + chrono::Duration::seconds(10);
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 200.0 / LEVERAGE,
        max_leverage: LEVERAGE as u32,
    }]);

    engine.reconcile_inflight_entries(now_2).await.unwrap();

    // 此时持仓恢复成功，落库并释放意图
    assert!(!engine.in_flight_entries.contains(sym));
    assert!(db::get_inflight_entry(&engine.conn, sym).unwrap().is_none());
    assert!(engine.cached_positions.iter().any(|p| p.symbol.as_str() == sym));

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

#[tokio::test]
async fn codex_open01_partial_db_failure_must_still_protect() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();
    let sym = "XYZ-PROBE";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let cloid = "0x11111111111111111111111111111111";
    let intent = db::InflightEntryIntent {
        symbol: sym.into(),
        cloid_hex: cloid.into(),
        trade_id: "TRD_PROBE".into(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 202.0,
        bar_time: "20261008_150000".into(),
        today_period: "2026-10-08-d".into(),
        suggested_stop_val: Some(196.0),
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    engine.metas.insert(sym.into(), AssetMeta::new(2, 4, 10.0));
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 0.5,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 50.0,
        max_leverage: 2,
    }]);
    broker.set_order_status(
        cloid,
        Ok(OrderStatusQuery::Open {
            oid: 999,
            limit_px: 202.0,
            orig_sz: 1.0,
            remaining_sz: 0.5,
            fills: Some(hl_client::OrderFillSummary {
                total_sz: 0.5,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            }),
        }),
    );
    engine.conn.execute_batch("DROP TABLE event_log;").unwrap();
    engine.reconcile_inflight_entries(now).await.unwrap();
    let count = broker
        .placed_orders
        .lock()
        .unwrap()
        .iter()
        .filter(|x| x.reduce_only)
        .count();
    assert!(
        count > 0,
        "partial fill persisted unsuccessfully, but protection requests = {count}"
    );
}

#[tokio::test]
async fn codex_open01_sixty_seconds_is_not_exit_proof() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();
    let sym = "XYZ-PROBE";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let cloid = "0x11111111111111111111111111111111";
    let intent = db::InflightEntryIntent {
        symbol: sym.into(),
        cloid_hex: cloid.into(),
        trade_id: "TRD_PROBE".into(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 202.0,
        bar_time: "20261008_150000".into(),
        today_period: "2026-10-08-d".into(),
        suggested_stop_val: Some(196.0),
        created_at: (now - chrono::Duration::seconds(61)).to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    broker.set_positions(vec![]);
    broker.set_order_status(
        cloid,
        Ok(OrderStatusQuery::Filled {
            oid: 999,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    engine.reconcile_inflight_entries(now).await.unwrap();
    assert!(
        db::get_inflight_entry(&engine.conn, sym).unwrap().is_some(),
        "intent deleted although fill occurred now and no exit evidence exists"
    );
}

#[tokio::test]
async fn codex_c4_idempotent_reconcile_no_pseudo_incremental_event() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();
    let sym = "XYZ-IDEMPOTENT";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let cloid = "0x22222222222222222222222222222222";
    let intent = db::InflightEntryIntent {
        symbol: sym.into(),
        cloid_hex: cloid.into(),
        trade_id: "TRD_IDEM".into(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 202.0,
        bar_time: "20261008_150000".into(),
        today_period: "2026-10-08-d".into(),
        suggested_stop_val: Some(196.0),
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 0.5,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 100.0,
        max_leverage: 3,
    }]);
    broker.set_order_status(
        cloid,
        Ok(OrderStatusQuery::Open {
            oid: 1001,
            limit_px: 202.0,
            orig_sz: 1.0,
            remaining_sz: 0.5,
            fills: Some(hl_client::OrderFillSummary {
                total_sz: 0.5,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            }),
        }),
    );

    // 第一轮对账: 产生首次成交事件 position_opened
    engine.reconcile_inflight_entries(now).await.unwrap();
    let opened1: i64 = engine
        .conn
        .query_row(
            "SELECT COUNT(*) FROM event_log WHERE event_type = 'position_opened' AND symbol = ?1",
            rusqlite::params![sym],
            |r| r.get(0),
        )
        .unwrap();
    let incr1: i64 = engine
        .conn
        .query_row(
            "SELECT COUNT(*) FROM event_log WHERE event_type = 'position_fill_increment' AND symbol = ?1",
            rusqlite::params![sym],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(opened1, 1, "First reconcile must emit exactly 1 position_opened event");
    assert_eq!(incr1, 0, "First reconcile has no incremental fill event yet");

    // 第二轮对账: 相同的成交快照重复恢复，严禁产生伪 position_opened 或伪 position_fill_increment
    engine.reconcile_inflight_entries(now).await.unwrap();
    let opened2: i64 = engine
        .conn
        .query_row(
            "SELECT COUNT(*) FROM event_log WHERE event_type = 'position_opened' AND symbol = ?1",
            rusqlite::params![sym],
            |r| r.get(0),
        )
        .unwrap();
    let incr2: i64 = engine
        .conn
        .query_row(
            "SELECT COUNT(*) FROM event_log WHERE event_type = 'position_fill_increment' AND symbol = ?1",
            rusqlite::params![sym],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(opened2, 1, "Duplicate snapshot must NOT emit duplicate position_opened");
    assert_eq!(incr2, 0, "Duplicate snapshot must NOT emit pseudo fill increment event");

    // 第三轮对账: 发生真实增量成交 (0.5 -> 0.8)
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 0.8,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 160.0,
        max_leverage: 3,
    }]);
    broker.set_order_status(
        cloid,
        Ok(OrderStatusQuery::Open {
            oid: 1001,
            limit_px: 202.0,
            orig_sz: 1.0,
            remaining_sz: 0.2,
            fills: Some(hl_client::OrderFillSummary {
                total_sz: 0.8,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis() + 1000),
                fill_count: 2,
            }),
        }),
    );
    engine.reconcile_inflight_entries(now).await.unwrap();
    let incr3: i64 = engine
        .conn
        .query_row(
            "SELECT COUNT(*) FROM event_log WHERE event_type = 'position_fill_increment' AND symbol = ?1",
            rusqlite::params![sym],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(incr3, 1, "Real fill increment must emit exactly 1 position_fill_increment event");

    // 第四轮对账: 重复恢复 0.8 成交快照，增量事件数严格维持 1，绝不虚增
    engine.reconcile_inflight_entries(now).await.unwrap();
    let incr4: i64 = engine
        .conn
        .query_row(
            "SELECT COUNT(*) FROM event_log WHERE event_type = 'position_fill_increment' AND symbol = ?1",
            rusqlite::params![sym],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(incr4, 1, "Duplicate incremental snapshot must NOT emit extra fill increment event");
}

#[tokio::test]
async fn codex_c4_reject_regressive_cum_qty() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let sym = "XYZ-REGRESS";
    let intent = db::InflightEntryIntent {
        symbol: sym.into(),
        cloid_hex: "0x44444444444444444444444444444444".into(),
        trade_id: "TRD_REGRESS".into(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".into(),
        today_period: "2026-10-08-d".into(),
        suggested_stop_val: Some(194.0),
        created_at: "2026-10-08T15:00:00Z".into(),
    };
    db::record_entry_intent(&conn, &intent).unwrap();

    // 记录初始成交 0.6
    let commit1 = db::EntryFillCommit {
        symbol: sym,
        trade_id: &intent.trade_id,
        direction: intent.direction,
        fill_sz: 0.6,
        fill_px: 200.0,
        sl_pct: 0.03,
        entry_time: "2026-10-08T15:00:01Z",
        today_period: &intent.today_period,
        last_sig_key: "last_sig_XYZ-REGRESS",
        delete_inflight: false,
    };
    db::commit_entry_fill_tx(&conn, &commit1).unwrap();

    // 尝试提交倒退的累计成交量 0.5，必须严格拒绝
    let commit_regress = db::EntryFillCommit {
        symbol: sym,
        trade_id: &intent.trade_id,
        direction: intent.direction,
        fill_sz: 0.5,
        fill_px: 200.0,
        sl_pct: 0.03,
        entry_time: "2026-10-08T15:00:02Z",
        today_period: &intent.today_period,
        last_sig_key: "last_sig_XYZ-REGRESS",
        delete_inflight: false,
    };
    let err = db::commit_entry_fill_tx(&conn, &commit_regress);
    assert!(err.is_err(), "Regressive cumulative fill qty must be rejected");
}

#[tokio::test]
async fn codex_c4_atomic_trade_id_mismatch_rejection() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let sym = "XYZ-ATOMIC-MISMATCH";
    let intent = db::InflightEntryIntent {
        symbol: sym.into(),
        cloid_hex: "0x77777777777777777777777777777777".into(),
        trade_id: "TRD_NEW".into(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".into(),
        today_period: "2026-10-08-d".into(),
        suggested_stop_val: Some(194.0),
        created_at: "2026-10-08T15:00:00Z".into(),
    };
    db::record_entry_intent(&conn, &intent).unwrap();

    // 旧任务尝试用不匹配的 trade_id 提交已取消结案，必须拒绝并不删除新意图
    let cancel_commit = db::CancelledCommit {
        symbol: sym,
        trade_id: "TRD_OLD_STALE",
        cloid_hex: "0x77777777777777777777777777777777",
        oid: 555,
        cancel_time: "2026-10-08T15:00:05Z",
        reason: "stale_cancel",
    };
    let err = db::commit_inflight_cancelled_tx(&conn, &cancel_commit);
    assert!(err.is_err(), "Mismatching trade_id in cancel tx must be rejected");
    assert!(
        db::get_inflight_entry(&conn, sym).unwrap().is_some(),
        "New intent must be preserved when stale task tries to delete it"
    );
}

#[tokio::test]
async fn codex_c3_unknown_status_with_fills_protects_existing_position() {
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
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
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();
    let sym = "XYZ-UNKNOWN-FILLS";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let cloid = "0x88888888888888888888888888888888";
    let intent = db::InflightEntryIntent {
        symbol: sym.into(),
        cloid_hex: cloid.into(),
        trade_id: "TRD_UNKNOWN_PROTECT".into(),
        direction: 1,
        target_qty: 1.0,
        limit_px: 200.0,
        bar_time: "20261008_150000".into(),
        today_period: "2026-10-08-d".into(),
        suggested_stop_val: Some(194.0),
        created_at: now.to_rfc3339(),
    };
    db::record_entry_intent(&engine.conn, &intent).unwrap();
    broker.set_positions(vec![HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(200.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 100.0,
        max_leverage: 3,
    }]);
    broker.set_order_status(
        cloid,
        Ok(OrderStatusQuery::Unknown {
            reason: "unknownOid".into(),
            fills: Some(hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 200.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            }),
        }),
    );

    engine.reconcile_inflight_entries(now).await.unwrap();

    // 契约断言:
    // 1. 识别到未知单但有成交事实且当前有仓位，必须挂出止损保护单
    let placed = broker.placed_orders.lock().unwrap().clone();
    assert!(
        placed.iter().any(|o| o.reduce_only),
        "SL protection must be armed for unknown status with fill evidence"
    );
    // 2. 在途意图必须保留
    assert!(
        db::get_inflight_entry(&engine.conn, sym).unwrap().is_some(),
        "Intent must be retained for unknown status"
    );
}

// Fresh trigger bars and hold-continuation bars must have different entry eligibility.
fn entry_clock_bars(
    sym: &str,
    date: chrono::NaiveDate,
    reference: u32,
    trigger: u32,
    dir: i32,
) -> Vec<Bar> {
    let start = date.and_hms_opt(0, 0, 0).unwrap().and_utc() - chrono::Duration::days(2);
    let end = date.and_hms_opt(trigger, 0, 0).unwrap().and_utc();
    let mut bars = Vec::new();
    let mut t = start;
    while t <= end {
        let (open, high, low, close) = if t.date_naive() == date && t.hour() == reference {
            (99.0, 100.0, 98.0, 99.0)
        } else if t == end && dir == 1 {
            (101.0, 103.05, 100.95, 103.0)
        } else if t == end {
            (97.0, 97.05, 94.95, 95.0)
        } else {
            (99.0, 100.0, 98.0, 99.0)
        };
        bars.push(Bar {
            symbol: sym.into(),
            timestamp: t,
            open,
            high,
            low,
            close,
            volume: 1000.0,
        });
        t += chrono::Duration::hours(1);
    }
    bars
}

#[tokio::test]
async fn test_entry_clock_rejected_trigger_never_opens_on_next_hour_hold() {
    for (sym, date, reference, trigger) in [
        ("KORU", (2026, 11, 2), 0, 3),
        ("XYZ-ARM", (2026, 10, 30), 13, 16),
        ("XYZ-ARM", (2026, 11, 2), 14, 17),
    ] {
        for dir in [1, -1] {
            let date = chrono::NaiveDate::from_ymd_opt(date.0, date.1, date.2).unwrap();
            let path = taud01_db();
            let broker = Arc::new(AuditMockBroker::new());
            let mut engine = RealTradingEngine::new(
                broker.clone(),
                signal_builder::BreakoutFactor::default(),
                crate::pool::SqliteUniversePool,
                db::open_db(&path).unwrap(),
                &taud01_cfg(),
            )
            .await
            .unwrap();
            engine.active_pool = vec![sym.into()];
            engine.incomplete_symbols.clear();
            engine.metas.insert(sym.into(), AssetMeta::new(2, 4, 10.0));
            let mut bars = entry_clock_bars(sym, date, reference, trigger, dir);
            let now = bars.last().unwrap().timestamp + chrono::Duration::hours(1);
            let mids = HashMap::from([(
                sym.to_string(),
                Price::new(if dir == 1 { 103.0 } else { 95.0 }).unwrap(),
            )]);
            broker.queue_place_result(Err(hl_client::OrderRejected(
                "Invalid nonce: nonce too low".into(),
            )
            .into()));
            engine
                .evaluate_entries(
                    &[],
                    &mids,
                    1000.0,
                    now,
                    &HashMap::from([(sym.to_string(), bars.clone())]),
                    true,
                    "ALLOWED",
                    true,
                    false,
                )
                .await
                .unwrap();
            assert_eq!(
                broker.placed_orders.lock().unwrap().len(),
                1,
                "fresh trigger must reach order submission"
            );
            assert!(db::list_inflight_entries(&engine.conn)
                .unwrap()
                .valid_entries
                .is_empty());
            let mut hold_bar = bars.last().unwrap().clone();
            hold_bar.timestamp += chrono::Duration::hours(1);
            bars.push(hold_bar);
            assert_eq!(
                engine.factor.evaluate(sym, &bars).signal,
                dir,
                "hold signal must remain unchanged"
            );
            engine
                .evaluate_entries(
                    &[],
                    &mids,
                    1000.0,
                    now + chrono::Duration::hours(1),
                    &HashMap::from([(sym.to_string(), bars)]),
                    true,
                    "ALLOWED",
                    true,
                    false,
                )
                .await
                .unwrap();
            assert_eq!(
                broker.placed_orders.lock().unwrap().len(),
                1,
                "{sym} {dir}: prior trigger must not place a new order in the next hour"
            );
            assert!(db::list_inflight_entries(&engine.conn)
                .unwrap()
                .valid_entries
                .is_empty());
            let (status, reason): (String, String) = engine.conn.query_row(
                "SELECT status, reason FROM signals WHERE symbol=?1 ORDER BY rowid DESC LIMIT 1", [sym],
                |row| Ok((row.get(0)?, row.get(1)?))).unwrap();
            assert_eq!(status, "BLOCKED");
            assert!(reason.contains("Hold continuation is not a new breakout"));
            drop(engine);
            std::fs::remove_file(path).unwrap();
        }
    }
}

#[tokio::test]
async fn test_entry_clock_old_and_forming_trigger_bars_cannot_open() {
    let date = chrono::NaiveDate::from_ymd_opt(2026, 11, 2).unwrap();
    for offset in [-1, 0, 2] {
        let sym = "KORU";
        let path = taud01_db();
        let broker = Arc::new(AuditMockBroker::new());
        let mut engine = RealTradingEngine::new(
            broker.clone(),
            signal_builder::BreakoutFactor::default(),
            crate::pool::SqliteUniversePool,
            db::open_db(&path).unwrap(),
            &taud01_cfg(),
        )
        .await
        .unwrap();
        engine.active_pool = vec![sym.into()];
        engine.incomplete_symbols.clear();
        engine.metas.insert(sym.into(), AssetMeta::new(2, 4, 10.0));
        let bars = entry_clock_bars(sym, date, 0, 3, 1);
        let now = bars.last().unwrap().timestamp + chrono::Duration::hours(offset);
        engine
            .evaluate_entries(
                &[],
                &HashMap::from([(sym.to_string(), Price::new(103.0).unwrap())]),
                1000.0,
                now,
                &HashMap::from([(sym.to_string(), bars)]),
                true,
                "ALLOWED",
                true,
                false,
            )
            .await
            .unwrap();
        assert!(
            broker.placed_orders.lock().unwrap().is_empty(),
            "offset {offset}: require the immediately closed hour"
        );
        drop(engine);
        std::fs::remove_file(path).unwrap();
    }
}

#[tokio::test]
async fn test_entry_clock_late_confirmation_keeps_original_order_and_stop() {
    let sym = "KORU";
    let path = taud01_db();
    let broker = Arc::new(AuditMockBroker::new());
    let mut engine = RealTradingEngine::new(
        broker.clone(),
        signal_builder::BreakoutFactor::default(),
        crate::pool::SqliteUniversePool,
        db::open_db(&path).unwrap(),
        &taud01_cfg(),
    )
    .await
    .unwrap();
    engine.active_pool = vec![sym.into()];
    engine.incomplete_symbols.clear();
    engine.metas.insert(sym.into(), AssetMeta::new(2, 4, 10.0));
    let mut bars = entry_clock_bars(
        sym,
        chrono::NaiveDate::from_ymd_opt(2026, 11, 2).unwrap(),
        0,
        3,
        1,
    );
    let now = bars.last().unwrap().timestamp + chrono::Duration::hours(1);
    let mids = HashMap::from([(sym.to_string(), Price::new(103.0).unwrap())]);
    broker.queue_place_result(Err(anyhow::anyhow!("response timed out")));
    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            now,
            &HashMap::from([(sym.to_string(), bars.clone())]),
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();
    let pending = db::list_inflight_entries(&engine.conn)
        .unwrap()
        .valid_entries
        .remove(0);
    let mut hold_bar = bars.last().unwrap().clone();
    hold_bar.timestamp += chrono::Duration::hours(1);
    bars.push(hold_bar);
    // Unknown status still keeps the original intent; no replacement order is sent.
    let later = now + chrono::Duration::hours(1);
    let pool_bars = HashMap::from([(sym.to_string(), bars)]);
    engine
        .evaluate_entries(
            &[],
            &mids,
            1000.0,
            later,
            &pool_bars,
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();
    assert_eq!(broker.placed_orders.lock().unwrap().len(), 1);
    assert_eq!(
        db::list_inflight_entries(&engine.conn)
            .unwrap()
            .valid_entries
            .len(),
        1
    );
    broker.set_order_status(
        &pending.cloid_hex,
        Ok(OrderStatusQuery::Filled {
            oid: 1234,
            fills: hl_client::OrderFillSummary {
                total_sz: 1.0,
                avg_px: 103.0,
                first_fill_time_ms: Some(now.timestamp_millis()),
                last_fill_time_ms: Some(now.timestamp_millis()),
                fill_count: 1,
            },
        }),
    );
    let position = HlPosition {
        entry_price: Price::new(103.0),
        ..taud01_pos(sym, 1.0)
    };
    broker.set_positions(vec![position.clone()]);
    engine
        .evaluate_entries(
            &[position],
            &mids,
            1000.0,
            later,
            &pool_bars,
            true,
            "ALLOWED",
            true,
            false,
        )
        .await
        .unwrap();
    let orders = broker.placed_orders.lock().unwrap();
    assert_eq!(
        orders.iter().filter(|o| !o.reduce_only).count(),
        1,
        "never replace the original entry"
    );
    assert_eq!(
        orders.iter().filter(|o| o.reduce_only).count(),
        1,
        "confirmed old fill still gets a protective stop"
    );
    assert!(db::list_inflight_entries(&engine.conn)
        .unwrap()
        .valid_entries
        .is_empty());
    assert_eq!(engine.cached_positions[0].size, 1.0);
    drop(orders);
    drop(engine);
    std::fs::remove_file(path).unwrap();
}
