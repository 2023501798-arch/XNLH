# 开仓拦截审计探针全文

本文件保存测试证据，未加入业务构建。原测对象是09eab8d的隔离源码副本，业务与已部署2d190a6一致。只在该副本的engine::tests中追加下述包含文件，复用既有AuditMockBroker与entry_clock_bars，除Broker边界不复刻引擎判断。

复现：在仓库scratch下创建空source，使用`git archive 09eab8d quant-rs contracts archive/docs`解包至source；将下列代码保存到scratch的probes.rs，在副本engine.rs原tests模块中使用绝对路径include该文件。不得修改实际候选或生产源码。构建目标用独立或既有本地缓存，禁用Telegram两个环境变量。

```bash
TELEGRAM_BOT_TOKEN= TELEGRAM_CHAT_ID= cargo test --locked --offline -p xnlh-real entry_audit_ -- --nocapture --test-threads=1
```

生产网络/HTTP未被执行；订单结果由已有Broker夹具提供。头部helper使用固定2026-11-05真实BreakoutFactor正例，不用自写信号代替生产因子。原始命令、结果、源摘要见receipt.json；探针13错误注入只验证引擎错误分类，SDK发出前阶段由源码另行核实。

```rust
// Audit probes: call actual production engine. Only broker I/O is controlled.
#[derive(Clone)]
struct EntryAuditBroker {
    inner: AuditMockBroker,
    metas: Arc<std::sync::Mutex<HashMap<String, AssetMeta>>>,
    meta_calls: Arc<std::sync::atomic::AtomicUsize>,
    candle_calls: Arc<std::sync::atomic::AtomicUsize>,
    candle_failures: Arc<std::sync::atomic::AtomicUsize>,
    candles: Arc<std::sync::Mutex<Vec<Bar>>>,
}
impl hl_client::Broker for EntryAuditBroker {
    async fn get_positions(&self)->Result<Vec<HlPosition>> { self.inner.get_positions().await }
    async fn get_equity(&self)->Result<hl_client::HlEquity> { self.inner.get_equity().await }
    async fn get_all_mids(&self)->Result<HashMap<String,Price>> { self.inner.get_all_mids().await }
    async fn get_candles(&self,_s:&Symbol,_i:&str,_st:i64,_et:i64)->Result<Vec<Bar>> {
        self.candle_calls.fetch_add(1, Ordering::SeqCst);
        if self.candle_failures.fetch_update(Ordering::SeqCst,Ordering::SeqCst,|n| n.checked_sub(1)).is_ok() {
            anyhow::bail!("audit: transient candle failure");
        }
        Ok(self.candles.lock().unwrap().clone())
    }
    async fn get_asset_metas(&self)->Result<HashMap<String,AssetMeta>> {
        self.meta_calls.fetch_add(1,Ordering::SeqCst);
        Ok(self.metas.lock().unwrap().clone())
    }
    async fn place_order(&self,i:OrderIntent)->Result<OrderExecutionResult> {self.inner.place_order(i).await}
    async fn cancel_by_cloid(&self,s:&Symbol,c:ClientOrderId)->Result<CancelOutcome>{self.inner.cancel_by_cloid(s,c).await}
    async fn cancel_by_oid(&self,s:&Symbol,o:u64)->Result<CancelOutcome>{self.inner.cancel_by_oid(s,o).await}
    async fn get_open_orders(&self)->Result<Vec<hl_client::HlOpenOrder>>{self.inner.get_open_orders().await}
    async fn query_order_by_cloid(&self,s:&Symbol,c:ClientOrderId,e:Option<hl_client::OrderQueryExpectation>)->Result<OrderStatusQuery>{self.inner.query_order_by_cloid(s,c,e).await}
    async fn update_leverage(&self,s:&Symbol,l:u32,c:bool)->Result<()>{self.inner.update_leverage(s,l,c).await}
    fn positions_degraded(&self)->bool {self.inner.positions_degraded()}
}
type EntryAuditEngine=RealTradingEngine<EntryAuditBroker,signal_builder::BreakoutFactor,crate::pool::SqliteUniversePool>;
async fn entry_audit_setup(missing_meta:bool)->(EntryAuditEngine,EntryAuditBroker,std::path::PathBuf,DateTime<Utc>,Vec<Bar>){
    let root=std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../cases").join(uuid::Uuid::new_v4().to_string());
    std::fs::create_dir_all(&root).unwrap();
    let conn=db::open_db(&root.join("trading.db")).unwrap();
    conn.execute("INSERT INTO pool_symbols(symbol) VALUES ('AMD')",[]).unwrap();
    let day=Utc::now().format("%Y-%m-%d").to_string();
    set_shadow_str(&conn,"breadth_gate_state",&format!(r#"{{"state":"OFF","day":"{}"}}"#,day)).unwrap();
    let now=Utc.with_ymd_and_hms(2026,11,5,16,0,5).unwrap();
    let bars=entry_clock_bars("AMD",now.date_naive(),14,15,1);
    assert_eq!(signal_builder::BreakoutFactor::default().evaluate("AMD",&bars).signal,1);
    let inner=AuditMockBroker::new();
    inner.mids.lock().unwrap().insert("AMD".into(),Price::new(103.0).unwrap());
    let broker=EntryAuditBroker{inner,metas:Arc::new(std::sync::Mutex::new(if missing_meta {HashMap::new()}else{HashMap::from([("AMD".into(),AssetMeta::new(2,4,10.0))])})),meta_calls:Default::default(),candle_calls:Default::default(),candle_failures:Default::default(),candles:Arc::new(std::sync::Mutex::new(bars.clone()))};
    let cfg=AppConfig{data_dir:root.clone(),alpha_db_path:root.join("alpha.db"),poll_interval_secs:1,allow_default_pool:false,dry_run:false,allow_short:true};
    let engine=RealTradingEngine::new(Arc::new(broker.clone()),signal_builder::BreakoutFactor::default(),crate::pool::SqliteUniversePool,conn,&cfg).await.unwrap();
    (engine,broker,root,now,bars)
}
async fn entry_audit_eval(e:&mut EntryAuditEngine,now:DateTime<Utc>,bars:Vec<Bar>){
    let mids=HashMap::from([("AMD".to_string(),Price::new(103.0).unwrap())]);
    e.evaluate_entries(&[],&mids,1000.0,now,&HashMap::from([("AMD".to_string(),bars)]),true,"",true,false).await.unwrap();
}
fn entry_audit_count(e:&EntryAuditEngine)->i64{e.conn.query_row("SELECT COUNT(*) FROM signals",[],|r|r.get(0)).unwrap()}
fn entry_audit_cleanup(e:EntryAuditEngine,p:std::path::PathBuf){drop(e);std::fs::remove_dir_all(p).unwrap();}
#[tokio::test]
async fn entry_audit_01_normal_real_breakout_places(){
    let(mut e,b,p,n,bars)=entry_audit_setup(false).await;
    entry_audit_eval(&mut e,n,bars).await;
    assert_eq!(b.inner.placed_orders.lock().unwrap().iter().filter(|o|!o.reduce_only).count(),1);
    assert_eq!(entry_audit_count(&e),1);
    println!("AUDIT normal breakout -> entry sent, signal persisted");
    entry_audit_cleanup(e,p);
}
#[tokio::test]
async fn entry_audit_02_unrelated_cursor_blocks_all_before_signal(){
    let(mut e,b,p,n,bars)=entry_audit_setup(false).await;
    set_shadow_str(&e.conn,"external_close_pending_OTHER","{}").unwrap();
    entry_audit_eval(&mut e,n,bars.clone()).await;
    assert_eq!(b.inner.placed_orders.lock().unwrap().len(),0);
    assert_eq!(entry_audit_count(&e),0);
    e.conn.execute("DELETE FROM shadow_state WHERE key='external_close_pending_OTHER'",[]).unwrap();
    entry_audit_eval(&mut e,n,bars).await;
    assert!(b.inner.placed_orders.lock().unwrap().iter().any(|o|!o.reduce_only));
    println!("AUDIT unrelated pending cursor -> all entries blocked, 0 signals; removal -> same valid signal places");
    entry_audit_cleanup(e,p);
}
#[tokio::test]
async fn entry_audit_03_orphan_entry_time_blocks_all(){
    let(mut e,b,p,n,bars)=entry_audit_setup(false).await;
    set_shadow_str(&e.conn,&k_entry_time("OTHER"),"2026-10-01 12:00:00").unwrap();
    entry_audit_eval(&mut e,n,bars).await;
    assert_eq!(entry_audit_count(&e),0);
    assert!(b.inner.placed_orders.lock().unwrap().is_empty());
    println!("AUDIT unrelated entry_time key without current position -> all entries blocked, 0 signals");
    entry_audit_cleanup(e,p);
}
#[tokio::test]
async fn entry_audit_04_clean_scan_does_not_clear_global_corruption_latch(){
    let(mut e,_b,p,n,_bars)=entry_audit_setup(false).await;
    set_shadow_str(&e.conn,"entry_inflight_","broken").unwrap();
    e.reconcile_inflight_entries_with_positions(&[],false,n).await.unwrap();
    assert!(e.entries_blocked_due_to_db_corruption);
    e.conn.execute("DELETE FROM shadow_state WHERE key='entry_inflight_'",[]).unwrap();
    let scan=db::list_inflight_entries(&e.conn).unwrap();
    assert!(!scan.unidentifiable_corrupted);
    e.reconcile_inflight_entries_with_positions(&[],false,n).await.unwrap();
    assert!(e.entries_blocked_due_to_db_corruption);
    println!("AUDIT global corruption latch remains TRUE after clean confirmed scan");
    entry_audit_cleanup(e,p);
}
#[tokio::test]
async fn entry_audit_05_initial_missing_meta_has_no_hourly_retry(){
    let(mut e,b,p,n,_bars)=entry_audit_setup(true).await;
    assert!(e.incomplete_symbols.contains("AMD"));
    b.metas.lock().unwrap().insert("AMD".into(),AssetMeta::new(2,4,10.0));
    e.sync_candles_and_evaluate_entries(n).await.unwrap();
    e.sync_candles_and_evaluate_entries(n).await.unwrap();
    assert_eq!(b.meta_calls.load(Ordering::SeqCst),1);
    assert!(e.incomplete_symbols.contains("AMD"));
    assert_eq!(entry_audit_count(&e),0);
    e.refresh_asset_metas().await.unwrap();
    assert!(!e.incomplete_symbols.contains("AMD"));
    println!("AUDIT recovered metadata not retried across 2 normal hourly cycles; explicit refresh clears symbol block");
    entry_audit_cleanup(e,p);
}
#[tokio::test]
async fn entry_audit_06_refresh_drops_fetched_precision(){
    let(mut e,b,p,_n,_bars)=entry_audit_setup(true).await;
    b.metas.lock().unwrap().insert("AMD".into(),AssetMeta::new(6,1,10.0));
    e.refresh_asset_metas().await.unwrap();
    assert!(!e.incomplete_symbols.contains("AMD"));
    assert!(e.metas.get("AMD").is_none());
    println!("AUDIT explicit metadata refresh clears block but does NOT install fetched precision; sizing falls back to default");
    entry_audit_cleanup(e,p);
}
#[tokio::test]
async fn entry_audit_07_transient_candle_failure_returns_success(){
    let(mut e,b,p,n,_bars)=entry_audit_setup(false).await;
    b.candle_failures.store(1,Ordering::SeqCst);
    let result=e.sync_candles_and_evaluate_entries(n).await;
    assert!(result.is_ok());
    assert_eq!(entry_audit_count(&e),0);
    assert!(b.inner.placed_orders.lock().unwrap().is_empty());
    println!("AUDIT one transient candle failure -> Ok with 0 evaluated signals; hourly caller treats hour completed");
    entry_audit_cleanup(e,p);
}
#[tokio::test]
async fn entry_audit_08_boot_failure_loop_does_not_retry(){
    let(e,b,p,_n,_bars)=entry_audit_setup(false).await;
    b.inner.set_positions_err("audit boot positions unavailable");
    let observer=b.clone();
    let result=tokio::time::timeout(std::time::Duration::from_millis(2100),crate::run_loop(e,false,1,None)).await;
    assert!(result.is_err());
    assert_eq!(observer.candle_calls.load(Ordering::SeqCst),0);
    println!("AUDIT boot failed before candle sync; normal loop ticks 2 times, no initial hourly retry");
    std::fs::remove_dir_all(p).unwrap();
}
#[tokio::test]
async fn entry_audit_09_out_of_order_feed_disagrees_with_real_factor(){
    let(mut e,b,p,n,mut bars)=entry_audit_setup(false).await;
    bars.push(bars[0].clone());
    let fact=e.factor.evaluate("AMD",&bars);
    assert_eq!(fact.signal,0); // Result maps to original input order; raw .last() is stale.
    entry_audit_eval(&mut e,n,bars).await;
    assert!(b.inner.placed_orders.lock().unwrap().is_empty());
    let status:String=e.conn.query_row("SELECT status FROM signals LIMIT 1",[],|r|r.get(0)).unwrap();
    assert_eq!(status,"FLAT");
    println!("AUDIT unordered feed ends in old duplicate: chronological trigger exists but output last becomes FLAT; valid sorted control opens");
    entry_audit_cleanup(e,p);
}
#[tokio::test]
async fn entry_audit_10_individual_guards_use_real_entry_pipeline(){
    for case in ["gate","breaker","capacity","degraded","holding","pending","weekend","eod","daily","continuation","stale","missing_mid","small_qty","min_cost","gap","intent_write"] {
        let(mut e,b,p,mut n,mut bars)=entry_audit_setup(false).await;
        let mut gate=true;let mut breaker=true;let mut capacity=false;
        let mut mids=HashMap::from([("AMD".to_string(),Price::new(103.0).unwrap())]);
        let mut positions=Vec::new();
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
        let equity=match case {"small_qty"=>0.01,"min_cost"=>10.0,_=>1000.0};
        e.evaluate_entries(&positions,&mids,equity,n,&HashMap::from([("AMD".into(),bars)]),gate,"audit breadth closed",breaker,capacity).await.unwrap();
        assert!(!b.inner.placed_orders.lock().unwrap().iter().any(|o|!o.reduce_only),"{case} must block entry");
        let rows=entry_audit_count(&e);
        assert_eq!(rows,if case=="gap"{0}else{1},"{case}: signal record count");
        println!("AUDIT individual guard {case}: no entry, signal_rows={rows}");
        entry_audit_cleanup(e,p);
    }
}
#[tokio::test]
async fn entry_audit_11_transient_scan_error_latches_after_table_recovers(){
    let(mut e,_b,p,n,_bars)=entry_audit_setup(false).await;
    e.conn.execute_batch("ALTER TABLE shadow_state RENAME TO temporarily_unavailable").unwrap();
    assert!(e.reconcile_inflight_entries_with_positions(&[],false,n).await.is_err());
    assert!(e.entries_blocked_due_to_db_corruption);
    e.conn.execute_batch("ALTER TABLE temporarily_unavailable RENAME TO shadow_state").unwrap();
    assert!(db::list_inflight_entries(&e.conn).unwrap().valid_entries.is_empty());
    e.reconcile_inflight_entries_with_positions(&[],false,n).await.unwrap();
    assert!(e.entries_blocked_due_to_db_corruption);
    println!("AUDIT temporary scan error -> all-account latch; table restored and clean scan -> latch still true");
    entry_audit_cleanup(e,p);
}
#[tokio::test]
async fn entry_audit_12_boot_candle_failure_marks_hour_done(){
    let(e,b,p,_n,_bars)=entry_audit_setup(false).await;
    b.candle_failures.store(1,Ordering::SeqCst);
    let observer=b.clone();
    assert!(tokio::time::timeout(std::time::Duration::from_millis(2100),crate::run_loop(e,false,1,None)).await.is_err());
    assert_eq!(observer.candle_calls.load(Ordering::SeqCst),1);
    assert_eq!(observer.candle_failures.load(Ordering::SeqCst),0);
    println!("AUDIT boot candle failure already cleared in broker; 2 subsequent loop ticks make no retry");
    std::fs::remove_dir_all(p).unwrap();
}
#[tokio::test]
async fn entry_audit_13_proven_presend_failure_treated_as_unknown_forever(){
    let(mut e,b,p,n,bars)=entry_audit_setup(false).await;
    b.inner.set_default_place_result(Err(anyhow::anyhow!("Hyperliquid order call failed: AssetNotFound")));
    entry_audit_eval(&mut e,n,bars).await;
    let status:String=e.conn.query_row("SELECT status FROM signals LIMIT 1",[],|r|r.get(0)).unwrap();
    assert_eq!(status,"PENDING");
    assert!(e.in_flight_entries.contains("AMD"));
    e.reconcile_inflight_entries_with_positions(&[],false,n+chrono::Duration::minutes(1)).await.unwrap();
    e.reconcile_inflight_entries_with_positions(&[],false,n+chrono::Duration::hours(1)).await.unwrap();
    assert!(e.in_flight_entries.contains("AMD"));
    assert!(db::get_inflight_entry(&e.conn,"AMD").unwrap().is_some());
    println!("AUDIT SDK local AssetNotFound maps to PENDING; trusted empty positions + NotFound at 1 minute and 1 hour never release symbol lock");
    entry_audit_cleanup(e,p);
}

```
