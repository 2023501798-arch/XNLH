// Included in the existing engine::tests module of a private source snapshot.
// Assertions document observed behavior; defect reproduction is not a system PASS.
type LifecycleEngine = RealTradingEngine<AuditMockBroker, signal_builder::BreakoutFactor, crate::pool::SqliteUniversePool>;
async fn lifecycle_setup() -> (LifecycleEngine, AuditMockBroker, std::path::PathBuf, DateTime<Utc>) {
    static N: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    let path = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../../scratch/lifecycle-fixtures")
        .join(format!("{}-{}.db", std::process::id(), N.fetch_add(1, Ordering::SeqCst)));
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    let conn=db::open_db(&path).unwrap();
    conn.execute("INSERT INTO pool_symbols(symbol) VALUES ('ETH')",[]).unwrap();
    let b=AuditMockBroker::new();
    b.set_positions(vec![taud01_pos("ETH",1.0)]);
    b.mids.lock().unwrap().insert("ETH".into(),Price::new(95.0).unwrap());
    let mut cfg=taud01_cfg();
    cfg.data_dir=path.parent().unwrap().to_path_buf();
    cfg.alpha_db_path=cfg.data_dir.join("no-alpha.db");
    let mut e=RealTradingEngine::new(Arc::new(b.clone()),exit_residual_factor(),crate::pool::SqliteUniversePool,conn,&cfg).await.unwrap();
    e.breaker=BreakerMonitor::load_or_init(&e.conn,1000.,true,None).unwrap();
    let now=Utc.with_ymd_and_hms(2026,11,5,16,0,5).unwrap();
    let entry=(now-chrono::Duration::hours(4)).format("%Y-%m-%d %H:%M:%S").to_string();
    set_shadow_str(&e.conn,&k_entry_time("ETH"),&entry).unwrap();
    set_shadow_float(&e.conn,&k_entry_px("ETH"),100.).unwrap();
    set_shadow_float(&e.conn,&k_entry_sz("ETH"),1.).unwrap();
    set_shadow_float(&e.conn,&k_sl_pct("ETH"),0.03).unwrap();
    e.cached_positions=vec![taud01_pos("ETH",1.0)];
    (e,b,path,now)
}
fn lifecycle_count(e:&LifecycleEngine)->i64 {
    e.conn.query_row("SELECT count(*) FROM trades",[],|r|r.get(0)).unwrap()
}
fn lifecycle_mids(px:f64)->HashMap<String,Price>{
    HashMap::from([("ETH".to_string(),Price::new(px).unwrap())])
}
fn lifecycle_reply(symbol:&str,cloid:u128,px:&str,qty:&str)->OrderExecutionResult {
    OrderExecutionResult{symbol:Symbol::new(symbol),client_order_id:ClientOrderId::from_raw(cloid),
        outcome:OrderOutcome::Filled{oid:9001,avg_px:px.into(),total_sz:qty.into()}}
}
fn lifecycle_cleanup(e:LifecycleEngine,path:std::path::PathBuf){ drop(e); let _=std::fs::remove_file(path); }
#[tokio::test]
async fn lifecycle_audit_01_normal_and_partial_exit_positive_controls() {
    for qty in ["1","0.4"] {
        let (mut e,b,p,now)=lifecycle_setup().await;
        let responder=b.clone();
        let quantity=qty.to_string();
        b.set_place_order_hook(move |intent|{
            let mut reply=lifecycle_reply("ETH",1,"95",&quantity);
            reply.client_order_id=intent.client_order_id;
            responder.queue_place_result(Ok(reply));
        });
        e.evaluate_exits(&[taud01_pos("ETH",1.)],&lifecycle_mids(95.),now).await.unwrap();
        assert_eq!(lifecycle_count(&e),1);
        let size=e.cached_positions.first().map_or(0.,|p|p.size);
        assert!((size-(1.-qty.parse::<f64>().unwrap())).abs()<1e-8);
        assert_eq!(get_shadow_str(&e.conn,&k_entry_time("ETH")).is_some(),qty=="0.4");
        println!("OBS normal_exit {}",json!({"filled":qty,"trades":1,"remaining":size,"loss_streak":e.breaker.consecutive_losses}));
        lifecycle_cleanup(e,p);
    }
}
#[tokio::test]
async fn lifecycle_audit_02_trade_insert_failure_clears_recovery_anchor() {
    let (mut e,b,p,now)=lifecycle_setup().await;
    e.conn.execute_batch("CREATE TRIGGER audit_abort_trade BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'injected trade write failure'); END;").unwrap();
    let responder=b.clone();
    b.set_place_order_hook(move |intent|{
        let mut response=lifecycle_reply("ETH",1,"95","1");
        response.client_order_id=intent.client_order_id;
        responder.queue_place_result(Ok(response));
    });
    e.evaluate_exits(&[taud01_pos("ETH",1.)],&lifecycle_mids(95.),now).await.unwrap();
    assert_eq!(lifecycle_count(&e),0);
    assert!(get_shadow_str(&e.conn,&k_entry_time("ETH")).is_none());
    assert!(e.cached_positions.is_empty());
    assert_eq!(e.breaker.consecutive_losses,1);
    e.conn.execute_batch("DROP TRIGGER audit_abort_trade;").unwrap();
    b.set_positions(vec![]);
    e.reconcile_external_closes(&[],now+chrono::Duration::seconds(180)).await.unwrap();
    assert_eq!(lifecycle_count(&e),0);
    assert!(e.pending_external_closes.is_empty());
    println!("OBS lost_trade_after_write_failure {}",json!({"trades":lifecycle_count(&e),"entry_anchor":false,"pending_close":0,"loss_streak":e.breaker.consecutive_losses,"later_reconcile_recovers":false}));
    lifecycle_cleanup(e,p);
}
#[tokio::test]
async fn lifecycle_audit_03_reduce_only_flat_cleanup_loses_unbooked_close() {
    let (mut e,b,p,now)=lifecycle_setup().await;
    b.queue_place_result(Err(hl_client::OrderRejected("reduce-only order would increase position".into()).into()));
    b.set_positions(vec![]);
    e.evaluate_exits(&[taud01_pos("ETH",1.)],&lifecycle_mids(95.),now).await.unwrap();
    assert_eq!(lifecycle_count(&e),0);
    assert!(get_shadow_str(&e.conn,&k_entry_time("ETH")).is_none());
    e.reconcile_external_closes(&[],now+chrono::Duration::seconds(180)).await.unwrap();
    assert!(e.pending_external_closes.is_empty());
    assert_eq!(e.breaker.consecutive_losses,0);
    println!("OBS reduce_only_flat_unbooked {}",json!({"trades":0,"entry_anchor":false,"pending_close":0,"loss_streak":0,"later_reconcile_recovers":false}));
    lifecycle_cleanup(e,p);
}
#[tokio::test]
async fn lifecycle_audit_04_dirty_exit_acknowledgement_is_booked() {
    for (name,symbol,qty,px) in [("overfill","ETH","2","95"),("wrong_symbol","BTC","1","95"),("invalid_price","ETH","1","NaN")] {
        let (mut e,b,p,now)=lifecycle_setup().await;
        let responder=b.clone();
        let reply=lifecycle_reply(symbol,444,px,qty);
        b.set_place_order_hook(move |intent|{
            let mut response=reply.clone();
            response.client_order_id=intent.client_order_id;
            responder.queue_place_result(Ok(response));
        });
        e.evaluate_exits(&[taud01_pos("ETH",1.)],&lifecycle_mids(95.),now).await.unwrap();
        assert_eq!(lifecycle_count(&e),1);
        let (booked_symbol,booked_px):(String,f64)=e.conn.query_row("SELECT symbol,exit_price FROM trades",[],|r|Ok((r.get(0)?,r.get(1)?))).unwrap();
        let payload:String=e.conn.query_row("SELECT data FROM event_log WHERE event_type='position_closed' ORDER BY rowid DESC LIMIT 1",[],|r|r.get(0)).unwrap();
        let event:serde_json::Value=serde_json::from_str(&payload).unwrap();
        if name=="overfill" { assert_eq!(event["size"],2.0); }
        assert_eq!(booked_symbol,"ETH");
        assert_eq!(booked_px,95.);
        println!("OBS dirty_exit_ack {}",json!({"case":name,"reply_symbol":symbol,"requested_qty":1,"recorded_qty":event["size"],"recorded_price":booked_px,"trades":1,"reply_cloid_matches":true}));
        lifecycle_cleanup(e,p);
    }
}
#[tokio::test]
async fn lifecycle_audit_05_nonresting_sl_ack_promotes_and_cancels_old() {
    for outcome in [OrderOutcome::Success,OrderOutcome::WaitingForFill,OrderOutcome::Filled{oid:7,avg_px:"97".into(),total_sz:"1".into()}] {
        let (mut e,b,p,now)=lifecycle_setup().await;
        set_shadow_str(&e.conn,&k_entry_time("ETH"),&(now-chrono::Duration::minutes(10)).to_rfc3339()).unwrap();
        let old=ClientOrderId::from_raw(42).to_hex();
        set_shadow_str(&e.conn,&k_sl_cloid("ETH"),&old).unwrap();
        set_shadow_float(&e.conn,&k_sl_px("ETH"),98.).unwrap();
        let responder=b.clone();
        let reply_outcome=outcome.clone();
        b.set_place_order_hook(move |intent| {
            responder.queue_place_result(Ok(OrderExecutionResult{
                symbol:intent.symbol.clone(),client_order_id:intent.client_order_id,
                outcome:reply_outcome.clone()}));
        });
        let failed=e.ensure_exchange_sls(&[taud01_pos("ETH",1.)],&HashSet::new(),now).await;
        assert!(failed.is_empty());
        assert!(e.live_exchange_sls.contains("ETH"));
        assert!(b.cancelled_cloids.lock().unwrap().contains(&old));
        assert_ne!(get_shadow_str(&e.conn,&k_sl_cloid("ETH")).unwrap(),old);
        e.evaluate_exits_fast(&lifecycle_mids(96.),now+chrono::Duration::seconds(1)).await.unwrap();
        assert_eq!(b.placed_orders.lock().unwrap().len(),1,"the wrongly live SL suppresses local stop until next verification");
        println!("OBS false_sl_armed {}",json!({"reply":format!("{outcome:?}"),"old_cancelled":true,"marked_live":true,"soft_stop_orders":0,"reply_cloid_matches":true}));
        lifecycle_cleanup(e,p);
    }
}
#[tokio::test]
async fn lifecycle_audit_06_missing_sl_open_order_erases_unknown_identity() {
    let (mut e,_b,p,now)=lifecycle_setup().await;
    let id=ClientOrderId::from_raw(500).to_hex();
    set_shadow_str(&e.conn,&db::k_sl_inflight("ETH"),&id).unwrap();
    e.reconcile_inflight_sls(&[],now);
    assert!(get_shadow_str(&e.conn,&db::k_sl_inflight("ETH")).is_none());
    println!("OBS inflight_sl_missing_view {}",json!({"identity_retained":false,"terminal_order_query":false,"known_cancelled":false}));
    lifecycle_cleanup(e,p);
}
#[tokio::test]
async fn lifecycle_audit_07_unknown_close_and_degraded_view_preserve_protection_anchors() {
    let (mut e,b,p,now)=lifecycle_setup().await;
    let old=ClientOrderId::from_raw(42).to_hex();
    set_shadow_str(&e.conn,&k_sl_cloid("ETH"),&old).unwrap();
    b.queue_place_result(Err(anyhow::anyhow!("transport timeout after send")));
    e.evaluate_exits(&[taud01_pos("ETH",1.)],&lifecycle_mids(95.),now).await.unwrap();
    assert_eq!(lifecycle_count(&e),0);
    assert!(get_shadow_str(&e.conn,&k_entry_time("ETH")).is_some());
    assert_eq!(e.cached_positions.len(),1);
    b.set_degraded(true);
    e.reconcile_external_closes(&[],now).await.unwrap();
    assert!(get_shadow_str(&e.conn,&k_entry_time("ETH")).is_some());
    assert!(b.cancelled_cloids.lock().unwrap().is_empty());
    println!("OBS unknown_and_degraded_preserved {}",json!({"trades":0,"entry_anchor":true,"cached_positions":1,"cancelled_sls":0}));
    lifecycle_cleanup(e,p);
}

#[derive(Clone)]
struct LifecycleSlowHistoryBroker {
    inner:AuditMockBroker,
    entered:Arc<tokio::sync::Notify>,
    release:Arc<tokio::sync::Notify>,
}
impl hl_client::Broker for LifecycleSlowHistoryBroker {
    async fn get_positions(&self)->Result<Vec<HlPosition>>{self.inner.get_positions().await}
    async fn get_equity(&self)->Result<HlEquity>{self.inner.get_equity().await}
    async fn get_all_mids(&self)->Result<HashMap<String,Price>>{self.inner.get_all_mids().await}
    async fn get_candles(&self,s:&Symbol,i:&str,a:i64,b:i64)->Result<Vec<Bar>>{self.inner.get_candles(s,i,a,b).await}
    async fn get_asset_metas(&self)->Result<HashMap<String,AssetMeta>>{self.inner.get_asset_metas().await}
    async fn place_order(&self,i:OrderIntent)->Result<OrderExecutionResult>{self.inner.place_order(i).await}
    async fn cancel_by_cloid(&self,s:&Symbol,c:ClientOrderId)->Result<CancelOutcome>{self.inner.cancel_by_cloid(s,c).await}
    async fn cancel_by_oid(&self,s:&Symbol,c:u64)->Result<CancelOutcome>{self.inner.cancel_by_oid(s,c).await}
    async fn get_open_orders(&self)->Result<Vec<HlOpenOrder>>{self.inner.get_open_orders().await}
    async fn get_my_trades(&self,_since:Option<i64>)->Result<Vec<hl_client::HlFill>> {
        self.entered.notify_one();
        self.release.notified().await;
        anyhow::bail!("injected history unavailable after controlled release")
    }
    fn positions_degraded(&self)->bool{self.inner.positions_degraded()}
    async fn update_leverage(&self,s:&Symbol,l:u32,c:bool)->Result<()>{self.inner.update_leverage(s,l,c).await}
}
#[tokio::test]
async fn lifecycle_audit_08_slow_history_delays_protection_and_exit_in_actual_cycle() {
    let (old,inner,path,now)=lifecycle_setup().await;
    drop(old);
    inner.set_positions(vec![taud01_pos("ETH",0.5)]);
    let b=LifecycleSlowHistoryBroker{inner:inner.clone(),entered:Default::default(),release:Default::default()};
    let mut cfg=taud01_cfg();
    cfg.data_dir=path.parent().unwrap().to_path_buf();
    cfg.alpha_db_path=cfg.data_dir.join("no-alpha.db");
    let mut e=RealTradingEngine::new(Arc::new(b.clone()),exit_residual_factor(),crate::pool::SqliteUniversePool,db::open_db(&path).unwrap(),&cfg).await.unwrap();
    e.cached_positions=vec![taud01_pos("ETH",1.)];
    {
        let future=e.evaluate_exits_and_risk(now,true);
        tokio::pin!(future);
        tokio::select! {
            _=b.entered.notified()=>{},
            result=&mut future=>panic!("must reach controlled history wait, got {result:?}"),
        }
        tokio::select! {
            _=tokio::time::sleep(std::time::Duration::from_millis(50))=>{},
            result=&mut future=>panic!("must remain held by history, got {result:?}"),
        }
        assert!(inner.placed_orders.lock().unwrap().is_empty());
        b.release.notify_one();
        tokio::time::timeout(std::time::Duration::from_secs(2), &mut future).await.unwrap().unwrap();
    }
    assert!(!inner.placed_orders.lock().unwrap().is_empty());
    println!("OBS history_blocks_exit {}",json!({"exit_orders_while_history_held":0,"exit_orders_after_history_released":inner.placed_orders.lock().unwrap().len(),"blocking_scope":"same exit/protection cycle","hold_ms_lower_bound":50}));
    drop(e);let _=std::fs::remove_file(path);
}

#[tokio::test]
async fn lifecycle_audit_09_corrupt_existing_risk_values_load_as_normal() {
    for (key,value) in [("kill_switch_stopped","corrupt"),("kill_switch_stopped","2"),("consecutive_losses","corrupt")] {
        let (e,_b,path,_now)=lifecycle_setup().await;
        let now=Utc::now();
        set_shadow_str(&e.conn,"daily_anchor_day",&now.format("%Y-%m-%d").to_string()).unwrap();
        set_shadow_float(&e.conn,"day_start_equity",1000.).unwrap();
        set_shadow_float(&e.conn,"peak_equity",1000.).unwrap();
        set_shadow_str(&e.conn,"kill_switch_stopped","0").unwrap();
        set_shadow_str(&e.conn,"consecutive_losses","0").unwrap();
        set_shadow_str(&e.conn,key,value).unwrap();
        let mut risk=BreakerMonitor::load_or_init(&e.conn,1000.,true,None).unwrap();
        let allowed=risk.check_and_update(&e.conn,1000.,now,true).unwrap();
        assert!(matches!(risk.state,crate::breaker::BreakerState::Normal));
        assert_eq!(risk.consecutive_losses,0);
        assert!(allowed);
        println!("OBS corrupt_risk_restart {}",json!({"field":key,"raw":value,"loaded_state":"Normal","loaded_losses":0,"entry_allowed":allowed}));
        lifecycle_cleanup(e,path);
    }
}
