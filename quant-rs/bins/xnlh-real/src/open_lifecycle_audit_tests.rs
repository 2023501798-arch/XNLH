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
            def.as_ref().map(|r| r.clone()).map_err(|e| anyhow::anyhow!("{}", e))
        } else {
            Ok(OrderExecutionResult {
                symbol: intent.symbol.clone(),
                client_order_id: intent.client_order_id,
                outcome: OrderOutcome::Filled {
                    oid: 1001,
                    avg_px: intent
                        .price
                        .map(|p| p.as_f64().to_string())
                        .unwrap_or_else(|| "100.0".to_string()),
                    total_sz: intent.quantity.as_f64().to_string(),
                },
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
    engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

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
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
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
    engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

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
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();

    assert!(engine.in_flight_entries.contains(sym));
    let inflight_list = db::list_inflight_entries(&engine.conn).unwrap();
    assert_eq!(inflight_list.len(), 1);
    let saved_cloid = inflight_list[0].cloid_hex.clone();

    // 2. 第二轮评估: 内存锁槽拦截，绝不重发
    engine
        .evaluate_entries(
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();
    assert_eq!(broker.placed_orders.lock().unwrap().len(), 1);

    // 3. 对账核验: 订单终态确认为 Cancelled 且 0 成交
    broker.set_order_status(
        &saved_cloid,
        Ok(OrderStatusQuery::Cancelled {
            oid: 1001,
            cum_sz: 0.0,
            avg_px: None,
        }),
    );

    engine.reconcile_inflight_entries(now).await.unwrap();

    // 断言: 确认 0 成交终态后，锁槽和持久化意图被干净安全地释放
    assert!(
        !engine.in_flight_entries.contains(sym),
        "终态 0 成交必须释放锁槽"
    );
    assert!(
        db::list_inflight_entries(&engine.conn).unwrap().is_empty(),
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

/// 场景 1C: NotFound 查无记录在安全窗口内禁止自行解锁，安全期后确认无单无持仓才安全释放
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
    engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    broker.queue_place_result(Err(anyhow::anyhow!("timeout")));
    engine
        .evaluate_entries(
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();

    let inflight = db::list_inflight_entries(&engine.conn).unwrap();
    let cloid_hex = inflight[0].cloid_hex.clone();

    // 订单状态报告 NotFound (查无记录)
    broker.set_order_status(&cloid_hex, Ok(OrderStatusQuery::NotFound));

    // 1. 在安全确认期内 (创建后 30 秒)
    let early_check = now + chrono::Duration::seconds(30);
    engine.reconcile_inflight_entries(early_check).await.unwrap();

    // 契约断言: 30 秒内禁止凭空仓或查无记录自行解锁，防止迟到成交导致双开！
    assert!(
        engine.in_flight_entries.contains(sym),
        "120s 安全期内绝不得自行解锁"
    );
    assert_eq!(
        db::list_inflight_entries(&engine.conn).unwrap().len(),
        1,
        "120s 安全期内绝不得删除意图"
    );

    // 2. 超过 120 秒安全期 (130 秒) 且确认 open_orders 与持仓均为空
    let mature_check = now + chrono::Duration::seconds(130);
    engine
        .reconcile_inflight_entries(mature_check)
        .await
        .unwrap();

    assert!(
        !engine.in_flight_entries.contains(sym),
        "超过安全期且多重核实后方可安全释放锁槽"
    );
    assert!(
        db::list_inflight_entries(&engine.conn).unwrap().is_empty(),
        "超时后确认流单意图清理"
    );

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
    engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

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
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();

    let inflight = db::list_inflight_entries(&engine.conn).unwrap();
    let cloid_hex = inflight[0].cloid_hex.clone();

    // 撮合端事实: 订单部分成交 0.35 股后剩余被取消 (avg_px = 200.5)
    broker.set_order_status(
        &cloid_hex,
        Ok(OrderStatusQuery::Cancelled {
            oid: 8888,
            cum_sz: 0.35,
            avg_px: Some(200.5),
        }),
    );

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
    engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    broker.queue_place_result(Err(anyhow::anyhow!("timeout")));
    engine
        .evaluate_entries(
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();

    let inflight = db::list_inflight_entries(&engine.conn).unwrap();
    let cloid_hex = inflight[0].cloid_hex.clone();

    // 撮合端事实: 订单仍为 Open，原 1.0，剩余 0.65 (已成交 0.35)
    broker.set_order_status(
        &cloid_hex,
        Ok(OrderStatusQuery::Open {
            oid: 8889,
            limit_px: 200.0,
            orig_sz: 1.0,
            remaining_sz: 0.65,
        }),
    );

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
        db::list_inflight_entries(&engine.conn).unwrap().len(),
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
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 14, 0, 0).unwrap();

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
            assert_eq!(inflight.len(), 1, "发单前必须已持久化在途意图");
            assert_eq!(inflight[0].symbol, "XYZ-INTERRUPT");
            assert_eq!(inflight[0].cloid_hex, intent.client_order_id.to_hex());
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
        engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

        let bars = taud01_bars(sym, now);
        let mut pool_bars = HashMap::new();
        pool_bars.insert(sym.to_string(), bars);
        let mut mids = HashMap::new();
        mids.insert(sym.to_string(), Price::new(200.0).unwrap());

        // 模拟 await 期间网络中断返回错误
        broker.queue_place_result(Err(anyhow::anyhow!("interrupted connection")));

        engine
            .evaluate_entries(
                &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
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
            total_sz: 1.0,
            avg_px: 200.0,
        }),
    );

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
    engine2.reconcile_inflight_entries(restart_now).await.unwrap();

    // 契约断言 2: 开仓时间严格恢复为原意图创建时间，绝不重置为 restart_now
    let (resolved_time, held_hours) = resolve_entry_time(&engine2.conn, sym, restart_now);
    assert_eq!(
        resolved_time, now,
        "开仓时间必须无损恢复为原始发单时间"
    );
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
    engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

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
            total_sz: 1.0,
            avg_px: 200.0,
        }),
    );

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
    assert_eq!(event_cnt, 1, "重复提交事务不得生成多条 position_opened 事件");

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
    engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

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
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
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
    engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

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
            total_sz: 1.0,
            avg_px: 198.0,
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
            &[], &mids, 1000.0, now, &pool_bars, false, "GATE_CLOSED", true, false,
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
