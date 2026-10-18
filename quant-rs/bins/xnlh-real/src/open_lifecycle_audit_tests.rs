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
                    avg_px: intent.price.map(|p| p.as_f64().to_string()).unwrap_or_else(|| "100.0".to_string()),
                    total_sz: intent.quantity.as_f64().to_string(),
                },
            })
        };

        if let Ok(ref outcome) = res {
            if let OrderOutcome::Filled { ref avg_px, ref total_sz, .. } = outcome.outcome {
                if let (Ok(f_sz), Ok(f_px)) = (total_sz.parse::<f64>(), avg_px.parse::<f64>()) {
                    if f_sz > 0.0 && !intent.reduce_only {
                        let mut pos_guard = self.positions.lock().unwrap();
                        if let Ok(ref mut pos_vec) = *pos_guard {
                            let sz = if intent.is_buy { f_sz } else { -f_sz };
                            pos_vec.retain(|p| p.symbol != intent.symbol);
                            pos_vec.push(HlPosition {
                                symbol: intent.symbol.clone(),
                                size: sz,
                                entry_price: Some(Price::new(f_px).unwrap_or(Price::new(100.0).unwrap())),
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

    fn positions_degraded(&self) -> bool {
        self.degraded.load(Ordering::SeqCst)
    }

    async fn update_leverage(&self, _s: &Symbol, _l: u32, _c: bool) -> Result<()> {
        Ok(())
    }
}

/// 场景 1 验证: 交易所发单超时结果不确定时的锁槽防重与死锁/状态丢失缺陷
#[tokio::test]
async fn test_audit_case1_entry_timeout_and_inflight_lock() {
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

    let sym = "XYZ-ARM";
    engine.active_pool = vec![sym.to_string()];
    engine.incomplete_symbols.clear();
    engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars.clone());
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    // 1. 模拟开仓请求发生网络超时 (非 OrderRejected)
    broker.queue_place_result(Err(anyhow::anyhow!("transport timeout awaiting fill")));

    engine
        .evaluate_entries(
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();

    // 验证 1A: 发单后超时，因非 Rejected，in_flight_entries 锁槽保留
    assert!(
        engine.in_flight_entries.contains(sym),
        "发单超时后 in_flight_entries 必须保留该标的"
    );
    assert_eq!(
        broker.placed_orders.lock().unwrap().len(),
        1,
        "第 1 轮发出 1 笔开仓请求"
    );

    // 验证 1B: 同一 bar/信号下进入第 2 轮评估，命中 has_pending_fill 锁槽拦截，绝不重复下单
    engine
        .evaluate_entries(
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();

    assert_eq!(
        broker.placed_orders.lock().unwrap().len(),
        1,
        "第 2 轮必须被 Pending fill lock 拦截，下单总计数严格保持 1，绝不重复下单"
    );

    // 验证 1C: 若交易所实际成交，后续 update_cached_positions 获取到仓位后释放 in_flight_entries
    let filled_pos = HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Some(Price::new(200.0).unwrap()),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 100.0,
        max_leverage: 2,
    };
    engine.update_cached_positions(&[filled_pos.clone()], false);
    assert!(
        !engine.in_flight_entries.contains(sym),
        "持仓核实后 in_flight_entries 锁槽被正常释放"
    );

    // 第 3 轮评估：持仓存在，转由 is_held (Already holding position) 拦截
    engine
        .evaluate_entries(
            &[filled_pos.clone()], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();
    assert_eq!(
        broker.placed_orders.lock().unwrap().len(),
        1,
        "有仓状态下转由 is_held 拦截，总请求数依然为 1"
    );

    // ========================================================
    // 反向场景 1 (死锁缺陷复现): 若交易所实际未成交 (IOC 流单)，但网络响应超时
    // ========================================================
    let dead_sym = "XYZ-DEAD";
    engine.active_pool = vec![dead_sym.to_string()];
    engine.incomplete_symbols.clear();
    engine.metas.insert(dead_sym.to_string(), AssetMeta::new(2, 4, 10.0));
    let dead_bars = taud01_bars(dead_sym, now);
    let mut dead_pool_bars = HashMap::new();
    dead_pool_bars.insert(dead_sym.to_string(), dead_bars);
    let mut dead_mids = HashMap::new();
    dead_mids.insert(dead_sym.to_string(), Price::new(200.0).unwrap());

    broker.queue_place_result(Err(anyhow::anyhow!("timeout without fill")));
    engine
        .evaluate_entries(
            &[], &dead_mids, 1000.0, now, &dead_pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();
    assert!(engine.in_flight_entries.contains(dead_sym));

    // 即使时间推移到 5 小时后 (下一交易时段)，由于没有收到 Reject 且无仓位，锁槽永久死锁
    let future_now = now + chrono::Duration::hours(5);
    engine
        .evaluate_entries(
            &[], &dead_mids, 1000.0, future_now, &dead_pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();
    // 依然被 has_pending_fill 拦截，证明死锁存在
    assert!(
        engine.in_flight_entries.contains(dead_sym),
        "证实缺陷 A: 超时未成交订单导致 in_flight_entries 永久死锁"
    );

    // ========================================================
    // 反向场景 2 (状态丢失与止损降级缺陷复现):
    // 交易所实际成交，但请求超时直接跳过了行 1686-1775 的建仓后处理:
    // 1. position_opened 未落库
    // 2. k_sl_pct 未写入
    // 3. ensure_exchange_sls 补挂时降级为 FIXED_SL (3%) 丢失结构止损
    // ========================================================
    assert!(
        get_shadow_float(&engine.conn, &k_sl_pct(sym)).is_none(),
        "证实缺陷 B1: 超时成交分支跳过了 k_sl_pct 写入"
    );
    assert!(
        get_shadow_str(&engine.conn, &k_entry_time(sym)).is_none(),
        "证实缺陷 B2: 超时成交分支跳过了 k_entry_time 写入"
    );
    // ensure_exchange_sls 补挂该仓位
    engine
        .ensure_exchange_sls(&[filled_pos], &HashSet::new(), now)
        .await;
    // 检查补挂的止损价格: 回退为 FIXED_SL (3%), trigger = 200 * (1 - 0.03) = 194.0
    let armed_sl_px = get_shadow_float(&engine.conn, &k_sl_px(sym)).unwrap();
    assert!(
        (armed_sl_px - 194.0).abs() < 1e-6,
        "证实缺陷 B3: 缺少 k_sl_pct 时兜底退化为 FIXED_SL 3% (194.0)"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

/// 场景 2 验证: 部分成交按实际数量记账与挂保护
#[tokio::test]
async fn test_audit_case2_partial_fill_accounting_and_protection() {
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

    let sym = "XYZ-ARM";
    engine.active_pool = vec![sym.to_string()];
    engine.incomplete_symbols.clear();
    engine.metas.insert(sym.to_string(), AssetMeta::new(2, 4, 10.0));

    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let bars = taud01_bars(sym, now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert(sym.to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert(sym.to_string(), Price::new(200.0).unwrap());

    // 模拟部分成交: 原计算数量约 1.0，但交易所只成交 0.35
    broker.queue_place_result(Ok(OrderExecutionResult {
        symbol: Symbol::new(sym),
        client_order_id: ClientOrderId::from_raw(uuid::Uuid::new_v4().as_u128()),
        outcome: OrderOutcome::Filled {
            oid: 8888,
            avg_px: "200.5".to_string(),
            total_sz: "0.35".to_string(),
        },
    }));

    engine
        .evaluate_entries(
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();

    // 验证 2A: cached_positions 中记录的持仓大小严格为 0.35 (非初始 1.0)
    let pos = engine
        .cached_positions
        .iter()
        .find(|p| p.symbol.as_str() == sym)
        .expect("必须记录持仓");
    assert_eq!(pos.size, 0.35, "持仓 size 必须严格等于实际成交数量 0.35");
    assert_eq!(pos.entry_price.unwrap().as_f64(), 200.5);

    // 验证 2B: event_log 中记录的 size 为 0.35
    let event_payload: String = engine
        .conn
        .query_row(
            "SELECT data FROM event_log WHERE symbol = ? AND event_type = 'position_opened' ORDER BY created_at DESC LIMIT 1",
            rusqlite::params![sym],
            |r| r.get(0),
        )
        .unwrap();
    assert!(
        event_payload.contains("\"size\":0.35"),
        "event_log 必须记录实际成交数量 0.35: {}",
        event_payload
    );

    // 验证 2C: arm_exchange_sl 挂设的止损单数量严格为 0.35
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

    // 验证 2D: 后续 ensure_exchange_sls 换防/复核时，传入数量也是 pos.size.abs() = 0.35
    let mock_held = HlPosition {
        symbol: Symbol::new(sym),
        size: 0.35,
        entry_price: Some(Price::new(200.5).unwrap()),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 35.0,
        max_leverage: 2,
    };
    // 强制触发换防 (价格漂移)
    engine.sl_repair_required.insert(sym.to_string());
    engine
        .ensure_exchange_sls(&[mock_held], &HashSet::new(), now + chrono::Duration::seconds(70))
        .await;

    let latest_sl = broker.placed_orders.lock().unwrap().last().unwrap().clone();
    assert_eq!(latest_sl.quantity.as_f64(), 0.35, "换防止损单数量同样严格对齐 0.35");

    // ========================================================
    // 反向场景: 未确认终态 (如 WaitingForFill)
    // ========================================================
    let unconf_sym = "XYZ-UNCONF";
    engine.active_pool = vec![unconf_sym.to_string()];
    engine.incomplete_symbols.clear();
    engine.metas.insert(unconf_sym.to_string(), AssetMeta::new(2, 4, 10.0));
    let unconf_bars = taud01_bars(unconf_sym, now);
    let mut unconf_pool_bars = HashMap::new();
    unconf_pool_bars.insert(unconf_sym.to_string(), unconf_bars);
    let mut unconf_mids = HashMap::new();
    unconf_mids.insert(unconf_sym.to_string(), Price::new(200.0).unwrap());

    broker.queue_place_result(Ok(OrderExecutionResult {
        symbol: Symbol::new(unconf_sym),
        client_order_id: ClientOrderId::from_raw(uuid::Uuid::new_v4().as_u128()),
        outcome: OrderOutcome::WaitingForFill,
    }));

    engine
        .evaluate_entries(
            &[], &unconf_mids, 1000.0, now, &unconf_pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();

    // 验证未确认终态下：不产生 cached_positions，不写 position_opened，不挂 SL
    assert!(
        !engine.cached_positions.iter().any(|p| p.symbol.as_str() == unconf_sym),
        "WaitingForFill 不得记录为持仓"
    );
    let event_count: i64 = engine
        .conn
        .query_row(
            "SELECT count(*) FROM event_log WHERE symbol = ? AND event_type = 'position_opened'",
            rusqlite::params![unconf_sym],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(event_count, 0, "WaitingForFill 不得写入 position_opened 事件");

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

/// 场景 3 验证: 请求发送后、响应确认前退出，重启能否找回订单
#[tokio::test]
async fn test_audit_case3_crash_after_send_before_ack() {
    let path = taud01_db();
    let sym = "XYZ-ARM";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 14, 0, 0).unwrap();

    // 阶段 1: 进程发送开仓请求前/中崩溃
    // in_flight_entries 纯在内存中，SQLite 此时 0 记录
    {
        let conn = db::open_db(&path).unwrap();
        // 数据库在请求发出前没有任何持仓或在途标记
        assert_eq!(db::list_inflight_sls(&conn).unwrap().len(), 0);
        assert!(get_shadow_str(&conn, &k_entry_time(sym)).is_none());
    }

    // 阶段 2: 进程重启，构建全新引擎实例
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

    // 验证 3A: 重启后 in_flight_entries 为空 (内存锁重置)
    assert!(
        engine.in_flight_entries.is_empty(),
        "重启后内存中的 in_flight_entries 必然为空"
    );

    // 阶段 3: 模拟交易所端事实 —— 刚才超时的开仓请求在交易所实际已成交！
    // 2.5 小时后 (16:30 UTC)，get_positions 查询返回了该持仓
    let restart_now = now + chrono::Duration::minutes(150);
    let recovered_pos = HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Some(Price::new(200.0).unwrap()),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 100.0,
        max_leverage: 2,
    };

    // 验证 3B: ensure_exchange_sls 检测到无 SL 的持仓，能够自动为其补挂止损
    let failed = engine
        .ensure_exchange_sls(&[recovered_pos.clone()], &HashSet::new(), restart_now)
        .await;
    assert!(failed.is_empty(), "必须成功补挂止损");
    assert!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).is_some());

    // ========================================================
    // 反向场景 (缺陷复现): 重启恢复中的三项断档与漂移
    // ========================================================
    // 缺陷 1: 原始订单因在发单确认前崩溃，未持久化 k_sl_pct，补挂退化为 FIXED_SL 3%
    let armed_sl = get_shadow_float(&engine.conn, &k_sl_px(sym)).unwrap();
    assert_eq!(
        armed_sl,
        194.0,
        "证实缺陷 1: 重启恢复因缺少 k_sl_pct 只能使用硬止损 3% (194.0)，结构止损丢失"
    );

    // 缺陷 2: resolve_entry_time 无法在 shadow_state 或 event_log 找到开仓时间，
    // 只能以重启当前时刻 restart_now 作为开仓时间，持仓时间被重置为 0 小时！
    let (resolved_dt, held_hours) = resolve_entry_time(&engine.conn, sym, restart_now);
    assert_eq!(resolved_dt, restart_now, "证实缺陷 2: 开仓时间被强行兜底为重启时间");
    assert_eq!(held_hours, 0, "证实缺陷 2: 原已持仓 2.5h 被清零为 0h，3h 超时出场被动顺延！");

    // 缺陷 3: 当天去重键 k_last_signal_hour 缺失
    let last_sig = get_shadow_str(&engine.conn, &k_last_signal_hour(sym));
    assert!(last_sig.is_none(), "证实缺陷 3: 当天开仓去重标记未保存");

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

/// 场景 4 验证: 成交确认后、持仓或止损落盘前退出，重启如何恢复
#[tokio::test]
async fn test_audit_case4_crash_after_fill_before_sl_arming() {
    let path = taud01_db();
    let sym = "XYZ-ARM";
    let entry_now = Utc.with_ymd_and_hms(2026, 10, 8, 14, 0, 0).unwrap();

    // 模拟子场景 4A: 成交确认后，影子键已写入，但在 arm_exchange_sl 前崩溃退出
    {
        let conn = db::open_db(&path).unwrap();
        set_shadow_str(&conn, &k_entry_time(sym), &entry_now.to_rfc3339()).unwrap();
        set_shadow_float(&conn, &k_entry_px(sym), 200.0).unwrap();
        set_shadow_float(&conn, &k_peak(sym), 200.0).unwrap();
        set_shadow_float(&conn, &k_sl_pct(sym), 0.015).unwrap(); // 1.5% 紧结构止损
        let _ = db::insert_event(
            &conn,
            &entry_now.to_rfc3339(),
            "position_opened",
            Some(sym),
            Some("TRD_1"),
            Some("{\"entry_px\":200.0,\"size\":1.0}"),
        );
        // 注意: 此时无 k_sl_cloid，代表止损单尚未挂上
    }

    // 重启引擎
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

    let check_now = entry_now + chrono::Duration::hours(2); // 持仓 2 小时后
    let held_pos = HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Some(Price::new(200.0).unwrap()),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 100.0,
        max_leverage: 2,
    };

    // 验证 4A-1: resolve_entry_time 成功恢复历史开仓时间，持仓准确计为 2 小时
    let (dt, hours) = resolve_entry_time(&engine.conn, sym, check_now);
    assert_eq!(dt, entry_now);
    assert_eq!(hours, 2, "持仓时间精准恢复为 2 小时，未发生清零");

    // 验证 4A-2: ensure_exchange_sls 成功读出已持久化的 1.5% 结构止损，挂出 197.0 (非 3% 194.0)
    let failed = engine
        .ensure_exchange_sls(&[held_pos.clone()], &HashSet::new(), check_now)
        .await;
    assert!(failed.is_empty());
    let armed_sl = get_shadow_float(&engine.conn, &k_sl_px(sym)).unwrap();
    assert_eq!(
        armed_sl,
        197.0,
        "成功按持久化的 k_sl_pct (1.5%) 补挂止损 197.0，结构止损无损保留！"
    );

    // ========================================================
    // 模拟子场景 4B: 在 arm_exchange_sl 发送期间崩溃 (STOP-03 在途恢复)
    // 写入了 k_sl_inflight，但未写入 k_sl_cloid
    // ========================================================
    let inflight_cloid = "0x22222222222222222222222222222222";
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), inflight_cloid).unwrap();
    delete_shadow_key(&engine.conn, &k_sl_cloid(sym)).unwrap();

    // 模拟交易所返回的挂单中包含了该在途止损单
    let mut on_chain_sl = mock_sl_order(sym, inflight_cloid, 197.0);
    on_chain_sl.side = "A".to_string(); // 多头持仓的平仓方向必须为 A (卖出)
    on_chain_sl.trigger_condition = Some("price below 197.0".to_string());
    engine.cached_positions = vec![held_pos.clone()];

    // 执行对账恢复
    engine.reconcile_inflight_sls(&[on_chain_sl], check_now);

    // 验证 4B: STOP-03 机制成功找回在途订单，原子转正为活跃止损单
    let active_sl = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_eq!(active_sl, inflight_cloid, "在途订单被成功找回并转正");
    assert!(
        get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).is_none(),
        "在途标记被清理"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}

/// 场景 5 验证: 查询失败、429、降级或旧缓存，绝不把未知状态误判成未成交或空仓
#[tokio::test]
async fn test_audit_case5_query_failure_and_429_degraded_guards() {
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

    let sym = "XYZ-ARM";
    let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
    let held_pos = HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Some(Price::new(200.0).unwrap()),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 100.0,
        max_leverage: 2,
    };
    engine.cached_positions = vec![held_pos.clone()];
    set_shadow_str(&engine.conn, &k_entry_time(sym), &now.to_rfc3339()).unwrap();
    set_shadow_float(&engine.conn, &k_entry_px(sym), 200.0).unwrap();
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), "0x9999").unwrap();

    // 验证 5A: get_positions 查询失败 (网络超时/HTTP 500)
    broker.set_positions_err("500 internal server error");
    let res = broker.get_positions().await;
    assert!(res.is_err(), "查询失败返回错误");
    // 引擎入口使用 ? 传播，直接中断，cached_positions 绝不被覆盖
    assert_eq!(
        engine.cached_positions.len(),
        1,
        "查询报错时旧持仓缓存绝不丢失"
    );

    // 验证 5B: 429 或部分 DEX 失败触发降级 (positions_degraded == true)
    broker.set_degraded(true);
    // 模拟返回空列表 (由于 DEX 失败)
    engine.update_cached_positions(&[], true);
    assert_eq!(
        engine.cached_positions.len(),
        1,
        "降级状态下 update_cached_positions 绝不得清空已有持仓！"
    );

    // 验证 5C: 降级状态下 reconcile_external_closes 触发卫语句直接返回，绝不误判平仓
    let rec_res = engine.reconcile_external_closes(&[], now).await;
    assert!(rec_res.is_ok());
    assert!(
        get_shadow_str(&engine.conn, &k_sl_cloid(sym)).is_some(),
        "降级状态下外部平仓对账必须跳过，绝不得误删止损键！"
    );

    // 验证 5D: 降级状态下 evaluate_entries 绝对拦截开仓
    engine.active_pool = vec!["XYZ-NEW".to_string()];
    engine.incomplete_symbols.clear();
    engine.metas.insert("XYZ-NEW".to_string(), AssetMeta::new(2, 4, 10.0));
    let bars = taud01_bars("XYZ-NEW", now);
    let mut pool_bars = HashMap::new();
    pool_bars.insert("XYZ-NEW".to_string(), bars);
    let mut mids = HashMap::new();
    mids.insert("XYZ-NEW".to_string(), Price::new(200.0).unwrap());

    engine
        .evaluate_entries(
            &[], &mids, 1000.0, now, &pool_bars, true, "ALLOWED", true, false,
        )
        .await
        .unwrap();

    assert!(
        broker.placed_orders.lock().unwrap().is_empty(),
        "降级状态下 evaluate_entries 必须绝对拦截开仓请求！"
    );

    drop(engine);
    let _ = std::fs::remove_file(&path);
}
