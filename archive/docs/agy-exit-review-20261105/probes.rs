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

async fn lifecycle_review_ef_setup() -> (EfEngine, EfBroker, std::path::PathBuf, DateTime<Utc>) {
    let (old,inner,path,now)=lifecycle_setup().await;
    drop(old);
    let b=EfBroker{initial_equity:Some(1000.),inner,history:Arc::new(std::sync::Mutex::new(Err(anyhow::anyhow!("history pending")))),raw_orders:Default::default()};
    let mut cfg=taud01_cfg();
    cfg.data_dir=path.parent().unwrap().to_path_buf();
    cfg.alpha_db_path=cfg.data_dir.join("no-alpha.db");
    let mut e=RealTradingEngine::new(Arc::new(b.clone()),exit_residual_factor(),crate::pool::SqliteUniversePool,db::open_db(&path).unwrap(),&cfg).await.unwrap();
    set_shadow_str(&e.conn,&k_entry_time("ETH"),&(now-chrono::Duration::minutes(10)).to_rfc3339()).unwrap();
    db::insert_position_snapshots(&e.conn,&[db::PositionSnapshot{
        ts:(now-chrono::Duration::minutes(5)).format("%Y-%m-%d %H:%M:%S").to_string(),
        symbol:"ETH".into(),size:1.,entry_price:100.,mark_price:100.,
        notional:100.,notional_pct:0.1,equity:1000.,
    }]).unwrap();
    e.cached_positions=vec![taud01_pos("ETH",1.)];
    (e,b,path,now)
}
#[tokio::test]
async fn lifecycle_review_01_failed_booking_then_reconcile_counts_same_loss_twice() {
    let (mut e,b,path,now)=lifecycle_review_ef_setup().await;
    e.conn.execute_batch("CREATE TRIGGER fail_review_trade BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'injected trade failure'); END;").unwrap();
    e.evaluate_exits(&[taud01_pos("ETH",1.)],&lifecycle_mids(95.),now).await.unwrap();
    let before:i64=e.conn.query_row("SELECT count(*) FROM trades",[],|r|r.get(0)).unwrap();
    assert_eq!(before,0);
    assert_eq!(e.breaker.consecutive_losses,1);
    assert!(get_shadow_str(&e.conn,&k_entry_time("ETH")).is_some());
    e.conn.execute_batch("DROP TRIGGER fail_review_trade;").unwrap();
    b.inner.set_positions(vec![]);
    *b.history.lock().unwrap()=Ok(vec![ef_fill(now,true,1.,100.,1.,111),ef_fill(now,false,1.,94.05,1.,112)]);
    e.reconcile_external_closes(&[],now+chrono::Duration::seconds(180)).await.unwrap();
    let after:i64=e.conn.query_row("SELECT count(*) FROM trades",[],|r|r.get(0)).unwrap();
    assert_eq!(after,1);
    assert_eq!(e.breaker.consecutive_losses,2);
    e.reconcile_external_closes(&[],now+chrono::Duration::seconds(240)).await.unwrap();
    assert_eq!(e.breaker.consecutive_losses,2);
    println!("REVIEW double_loss {}",json!({"actual_exits":1,"trades":after,"losses_after_failed_insert":1,"losses_after_recovery":2}));
    drop(e);let _=std::fs::remove_file(path);
}
#[tokio::test]
async fn lifecycle_review_02_reduce_only_flat_anchor_now_recovers_once() {
    let (mut e,b,path,now)=lifecycle_review_ef_setup().await;
    b.inner.queue_place_result(Err(hl_client::OrderRejected("reduce-only order would increase position".into()).into()));
    b.inner.set_positions(vec![]);
    e.evaluate_exits(&[taud01_pos("ETH",1.)],&lifecycle_mids(95.),now).await.unwrap();
    assert!(get_shadow_str(&e.conn,&k_entry_time("ETH")).is_some());
    *b.history.lock().unwrap()=Ok(vec![ef_fill(now,true,1.,100.,1.,111),ef_fill(now,false,1.,95.,1.,112)]);
    for seconds in [180,240] {
        e.reconcile_external_closes(&[],now+chrono::Duration::seconds(seconds)).await.unwrap();
    }
    let count:i64=e.conn.query_row("SELECT count(*) FROM trades",[],|r|r.get(0)).unwrap();
    assert_eq!(count,1);
    assert_eq!(e.breaker.consecutive_losses,1);
    println!("REVIEW reduce_only_positive {}",json!({"trades":1,"losses":1,"entry_anchor_cleared":get_shadow_str(&e.conn,&k_entry_time("ETH")).is_none()}));
    drop(e);let _=std::fs::remove_file(path);
}
#[tokio::test]
async fn lifecycle_review_03_quantity_clamped_and_bad_price_still_booked_as_fact() {
    for (case,px,qty) in [("overfill","95","2"),("invalid_price","NaN","1")] {
        let (mut e,b,path,now)=lifecycle_setup().await;
        let responder=b.clone();
        let price=px.to_string();let size=qty.to_string();
        b.set_place_order_hook(move|intent|responder.queue_place_result(Ok(OrderExecutionResult{
            symbol:intent.symbol.clone(),client_order_id:intent.client_order_id,
            outcome:OrderOutcome::Filled{oid:1,avg_px:price.clone(),total_sz:size.clone()}})));
        e.evaluate_exits(&[taud01_pos("ETH",1.)],&lifecycle_mids(95.),now).await.unwrap();
        let (price,data):(f64,String)=e.conn.query_row("SELECT exit_price,(SELECT data FROM event_log WHERE event_type='position_closed' ORDER BY rowid DESC LIMIT 1) FROM trades",[],|r|Ok((r.get(0)?,r.get(1)?))).unwrap();
        let v:serde_json::Value=serde_json::from_str(&data).unwrap();
        assert_eq!(v["size"],1.);
        assert_eq!(price,95.);
        assert!(get_shadow_str(&e.conn,&k_entry_time("ETH")).is_none());
        println!("REVIEW invalid_fill_normalized {}",json!({"case":case,"raw_qty":qty,"raw_price":px,"booked_qty":v["size"],"booked_price":price,"anchor_cleared":true}));
        lifecycle_cleanup(e,path);
    }
}
#[tokio::test]
async fn lifecycle_review_04_missing_quote_entry_proxy_is_nonmarketable_ioc() {
    for side in [1.,-1.] {
        let (mut e,b,path,now)=lifecycle_setup().await;
        let responder=b.clone();
        b.set_place_order_hook(move|intent|{
            let px=intent.price.unwrap().as_f64();
            let market=if side>0. {80.}else{120.};
            let crosses=if intent.is_buy{px>=market}else{px<=market};
            assert!(!crosses);
            assert!(matches!(intent.kind,OrderKind::Limit{tif:OrderTif::Ioc}));
            responder.queue_place_result(Ok(OrderExecutionResult{
                symbol:intent.symbol.clone(),client_order_id:intent.client_order_id,outcome:OrderOutcome::Success}));
        });
        e.evaluate_exits(&[taud01_pos("ETH",side)],&HashMap::new(),now).await.unwrap();
        assert_eq!(lifecycle_count(&e),0);
        assert_eq!(e.cached_positions.len(),1);
        let order=b.placed_orders.lock().unwrap()[0].clone();
        println!("REVIEW forced_exit_not_filled {}",json!({"side":side,"entry":100.,"synthetic_executable_quote":if side>0.{80.}else{120.},"ioc_limit":order.price.unwrap().as_f64(),"remaining":e.cached_positions[0].size,"trades":0}));
        lifecycle_cleanup(e,path);
    }
}
#[tokio::test]
async fn lifecycle_review_05_corrupt_risk_prevents_engine_start_with_open_position() {
    let (e,b,path,now)=lifecycle_setup().await;
    set_shadow_str(&e.conn,"kill_switch_stopped","corrupt").unwrap();
    drop(e);
    let mut cfg=taud01_cfg();cfg.data_dir=path.parent().unwrap().to_path_buf();cfg.alpha_db_path=cfg.data_dir.join("no-alpha.db");
    let result=RealTradingEngine::new(Arc::new(b.clone()),exit_residual_factor(),crate::pool::SqliteUniversePool,db::open_db(&path).unwrap(),&cfg).await;
    assert!(result.is_err());
    assert_eq!(b.get_positions().await.unwrap().len(),1);
    assert!(b.placed_orders.lock().unwrap().is_empty());
    println!("REVIEW corrupt_risk_startup {}",json!({"open_positions":1,"engine_created":false,"error":result.err().unwrap().to_string(),"observed":now.to_rfc3339()}));
    let _=std::fs::remove_file(path);
}
