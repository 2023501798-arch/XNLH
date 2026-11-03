//! Real engine + SQLite + signed SDK requests. Only the exchange boundary is local HTTP.
use super::*;
use chrono::TimeZone;
use hl_client::execution_catalog::{Catalog, ExecutionPolicy};
use hl_client::offline_fixture::HttpFixture;
use quant_core::Bar;
use serde_json::{json, Value};
use std::sync::atomic::{AtomicBool, Ordering};

fn fixture_policy() -> ExecutionPolicy {
    let mut raw: Value = serde_json::from_str(include_str!(
        "../../../../contracts/instrument-execution.rules.json"
    ))
    .unwrap();
    for (dex, id) in [("para", 130000), ("mkts", 140000), ("io", 150000)] {
        raw["reviewed_contracts"][format!("hyperliquid/{dex}/{dex}:ACME")] = json!({
            "enabled":true,"underlying_id":"ACME","market":"US","asset_class":"equity",
            "asset_id":id,"sz_decimals":3,"max_leverage":10,"collateral_token":0,"only_isolated":false
        });
    }
    ExecutionPolicy::parse(&raw.to_string()).unwrap()
}
fn server_for(target: &str) -> HttpFixture {
    let target = target.to_string();
    let open = Arc::new(AtomicBool::new(false));
    let stop = std::sync::Mutex::new(None::<Value>);
    HttpFixture::new(move |body| {
        let dex = body["dex"].as_str().unwrap_or("main");
        let coin = if dex == "main" {
            "BTC".to_string()
        } else {
            format!("{dex}:ACME")
        };
        let kind = body["type"].as_str().unwrap_or("");
        if kind == "perpDexs" {
            return (
                200,
                json!([null,{"name":"xyz"},null,{"name":"para"},{"name":"mkts"},{"name":"io"}]),
            );
        }
        if kind == "meta" {
            return (
                200,
                json!({"universe":[{"name":coin,"szDecimals":3,"maxLeverage":10}],"collateralToken":0}),
            );
        }
        if kind == "allMids" {
            return (200, json!({coin:"102"}));
        }
        if kind == "spotClearinghouseState" {
            return (
                200,
                json!({"balances":[{"coin":"USDC","total":"500","hold":"0","entryNtl":"0"}]}),
            );
        }
        if kind == "clearinghouseState" {
            let pos = if dex == target && open.load(Ordering::SeqCst) {
                json!([{"type":"oneWay","position":{"coin":coin,"szi":"0.35","entryPx":"102",
                    "positionValue":"35.7","leverage":{"type":"cross","value":2},"liquidationPx":null,
                    "marginUsed":"17.85","unrealizedPnl":"0","returnOnEquity":"0","maxLeverage":10,
                    "cumFunding":{"allTime":"0","sinceOpen":"0","sinceChange":"0"}}}])
            } else {
                json!([])
            };
            let summary = json!({"accountValue":"500","totalMarginUsed":"0","totalNtlPos":"0","totalRawUsd":"500"});
            return (
                200,
                json!({"assetPositions":pos,"marginSummary":summary,"crossMarginSummary":summary,"withdrawable":"500"}),
            );
        }
        if kind == "frontendOpenOrders" {
            let orders = if dex == target {
                stop.lock().unwrap().clone().into_iter().collect::<Vec<_>>()
            } else {
                vec![]
            };
            return (200, json!(orders));
        }
        if kind == "userFills" || kind == "userFillsByTime" {
            return (200, json!([]));
        }
        if body["action"]["type"] == "cancelByCloid" || body["action"]["type"] == "cancel" {
            *stop.lock().unwrap() = None;
        }
        if body["action"]["type"] == "order" {
            let order = &body["action"]["orders"][0];
            if order["t"].get("trigger").is_some() {
                *stop.lock().unwrap() = Some(json!({"coin":format!("{target}:ACME"),"oid":88,
                    "sz":order["s"],"limitPx":order["p"],"side":"A","timestamp":1793282400000_u64,
                    "reduceOnly":true,"isTrigger":true,"triggerCondition":"sl","cloid":order["c"]}));
                return (
                    200,
                    json!({"status":"ok","response":{"type":"order","data":{"statuses":[{"resting":{"oid":88}}]}}}),
                );
            }
            open.store(order["r"] != true, Ordering::SeqCst);
            let oid = if order["r"] == true { 79 } else { 77 };
            return (
                200,
                json!({"status":"ok","response":{"type":"order","data":{"statuses":[{"filled":{"oid":oid,"totalSz":"0.35","avgPx":"102"}}]}}}),
            );
        }
        (200, json!({"status":"ok","response":{"type":"default"}}))
    })
}
fn bars(symbol: &str, now: DateTime<Utc>) -> Vec<Bar> {
    (0..=62)
        .map(|i| {
            let t = now - chrono::Duration::hours(62 - i);
            let close = if i == 62 { 102.0 } else { 100.0 };
            Bar {
                symbol: symbol.into(),
                timestamp: t,
                open: 100.0,
                close,
                high: close + 0.1,
                low: 99.9,
                volume: 1.0,
            }
        })
        .collect()
}
#[tokio::test]
async fn m3_real_engine_http_partial_fill_stop_restart_and_exit_four_dexs() {
    for (dex, asset_id) in [
        ("xyz", 110000),
        ("para", 130000),
        ("mkts", 140000),
        ("io", 150000),
    ] {
        let server = server_for(dex);
        let http = reqwest::Client::builder().no_proxy().build().unwrap();
        let catalog = Catalog::fetch(fixture_policy(), &http, &format!("{}/info", server.url))
            .await
            .unwrap();
        let broker = Arc::new(
            hl_client::HlClient::offline_fixture(&server.url, catalog)
                .await
                .unwrap(),
        );
        let symbol = if dex == "xyz" {
            "ACME".to_string()
        } else {
            format!("{}:ACME", dex.to_uppercase())
        };
        let dir = std::env::temp_dir().join(format!(
            "xnlh-m3-{}-{}-{dex}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("ledger.sqlite");
        let conn = db::open_db(&path).unwrap();
        conn.execute("INSERT INTO pool_symbols(symbol) VALUES(?1)", [&symbol])
            .unwrap();
        let cfg = AppConfig {
            data_dir: dir.clone(),
            alpha_db_path: dir.join("alpha.sqlite"),
            poll_interval_secs: 1,
            allow_default_pool: false,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let mut engine = RealTradingEngine::new(
            broker.clone(),
            factor.clone(),
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();
        engine.bind_cost_scope(hl_client::models::LedgerScope {
            network: "testnet".into(),
            origin: server.url.clone(),
            account: "0x0000000000000000000000000000000000000000".into(),
            abstraction: json!("unifiedAccount"),
        });
        let now = Utc.with_ymd_and_hms(2026, 10, 29, 15, 0, 0).unwrap();
        let closed_bar = now - chrono::Duration::hours(1);
        let candles = bars(&symbol, closed_bar);
        assert_eq!(factor.evaluate(&symbol, &candles).signal, 1);
        let mids = broker.get_all_mids().await.unwrap();
        engine
            .evaluate_entries(
                &[],
                &mids,
                500.0,
                now,
                &HashMap::from([(symbol.clone(), candles)]),
                true,
                "allowed",
                true,
                false,
            )
            .await
            .unwrap();
        let requests = server.requests.lock().unwrap().clone();
        let orders: Vec<_> = requests
            .iter()
            .filter(|r| r["action"]["type"] == "order")
            .collect();
        assert_eq!(orders.len(), 2, "{dex}: expected entry and protective stop");
        assert!(orders
            .iter()
            .all(|r| r["action"]["orders"][0]["a"] == asset_id));
        assert_eq!(orders[1]["action"]["orders"][0]["s"], "0.35");
        assert_eq!(orders[1]["action"]["orders"][0]["r"], true);
        let entry = get_shadow_str(&engine.conn, &db::k_entry_time(&symbol)).unwrap();
        let sl = get_shadow_float(&engine.conn, &db::k_sl_pct(&symbol)).unwrap();
        assert!(sl > 0.0 && sl <= FIXED_SL);
        let proof:String=engine.conn.query_row(
            "SELECT data FROM event_log WHERE event_type='position_opened' ORDER BY id DESC LIMIT 1",
            [],|r|r.get(0)).unwrap();
        assert!(
            proof.contains(&format!("{dex}:ACME")),
            "native ownership must be persisted"
        );
        drop(engine);
        let mut resumed = RealTradingEngine::new(
            broker.clone(),
            factor,
            crate::pool::SqliteUniversePool,
            db::open_db(&path).unwrap(),
            &cfg,
        )
        .await
        .unwrap();
        assert_eq!(
            get_shadow_str(&resumed.conn, &db::k_entry_time(&symbol)).unwrap(),
            entry
        );
        assert_eq!(
            get_shadow_float(&resumed.conn, &db::k_sl_pct(&symbol)).unwrap(),
            sl
        );
        let positions = broker.get_positions().await.unwrap();
        assert_eq!(positions.len(), 1);
        assert_eq!(positions[0].symbol.as_str(), symbol);
        let protection = broker.get_open_orders().await.unwrap();
        assert_eq!(protection.len(), 1);
        assert_eq!(protection[0].symbol.as_str(), symbol);
        assert_eq!(protection[0].quantity.as_f64(), 0.35);
        assert!(protection[0].is_trigger && protection[0].reduce_only);
        assert_eq!(
            protection[0].cloid,
            get_shadow_str(&resumed.conn, &db::k_sl_cloid(&symbol))
        );
        resumed
            .evaluate_exits(&positions, &mids, now + chrono::Duration::hours(4))
            .await
            .unwrap();
        let n: i64 = resumed
            .conn
            .query_row(
                "SELECT count(*) FROM trades WHERE symbol=?1",
                [&symbol],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(n, 1);
        let requests = server.requests.lock().unwrap();
        assert!(requests
            .iter()
            .filter(|r| r["action"]["type"] == "order")
            .all(|r| r["action"]["orders"][0]["a"] == asset_id));
        drop(requests);
        drop(resumed);
        drop(broker);
        drop(server);
        std::fs::remove_dir_all(dir).unwrap();
    }
}

#[tokio::test]
async fn m3_real_engine_same_underlying_never_occupies_two_provider_slots() {
    let server = server_for("para");
    let http = reqwest::Client::builder().no_proxy().build().unwrap();
    let catalog = Catalog::fetch(fixture_policy(), &http, &format!("{}/info", server.url))
        .await
        .unwrap();
    let broker = Arc::new(
        hl_client::HlClient::offline_fixture(&server.url, catalog)
            .await
            .unwrap(),
    );
    let dir = std::env::temp_dir().join(format!(
        "xnlh-m3-dedupe-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    std::fs::create_dir_all(&dir).unwrap();
    let conn = db::open_db(&dir.join("ledger.sqlite")).unwrap();
    for symbol in ["ACME", "PARA:ACME"] {
        conn.execute("INSERT INTO pool_symbols(symbol) VALUES(?1)", [symbol])
            .unwrap();
    }
    let cfg = AppConfig {
        data_dir: dir.clone(),
        alpha_db_path: dir.join("alpha.sqlite"),
        poll_interval_secs: 1,
        allow_default_pool: false,
        dry_run: false,
        allow_short: true,
    };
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
        &cfg,
    )
    .await
    .unwrap();
    let now = Utc.with_ymd_and_hms(2026, 10, 29, 15, 0, 0).unwrap();
    let closed_bar = now - chrono::Duration::hours(1);
    let candles = HashMap::from([
        ("ACME".to_string(), bars("ACME", closed_bar)),
        ("PARA:ACME".to_string(), bars("PARA:ACME", closed_bar)),
    ]);
    let mids = broker.get_all_mids().await.unwrap();
    engine
        .evaluate_entries(
            &[],
            &mids,
            500.0,
            now,
            &candles,
            true,
            "allowed",
            true,
            false,
        )
        .await
        .unwrap();
    let requests = server.requests.lock().unwrap();
    let entries: Vec<_> = requests
        .iter()
        .filter(|r| r["action"]["type"] == "order" && r["action"]["orders"][0]["r"] == false)
        .collect();
    assert_eq!(
        entries.len(),
        1,
        "same underlying must not consume two slots in one cycle"
    );
    assert_eq!(
        requests
            .iter()
            .filter(|r| r["action"]["type"] == "order")
            .count(),
        2,
        "exactly entry plus protection"
    );
    drop(requests);
    drop(engine);
    drop(broker);
    drop(server);
    std::fs::remove_dir_all(dir).unwrap();
}

#[tokio::test]
async fn m3_real_pool_rotation_configures_new_asset_without_restart() {
    let server = server_for("para");
    let http = reqwest::Client::builder().no_proxy().build().unwrap();
    let catalog = Catalog::fetch(fixture_policy(), &http, &format!("{}/info", server.url))
        .await
        .unwrap();
    let broker = Arc::new(
        hl_client::HlClient::offline_fixture(&server.url, catalog)
            .await
            .unwrap(),
    );
    let dir = std::env::temp_dir().join(format!(
        "xnlh-m3-rotate-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    std::fs::create_dir_all(&dir).unwrap();
    let conn = db::open_db(&dir.join("ledger.sqlite")).unwrap();
    conn.execute("INSERT INTO pool_symbols(symbol) VALUES('ACME')", [])
        .unwrap();
    let cfg = AppConfig {
        data_dir: dir.clone(),
        alpha_db_path: dir.join("alpha.sqlite"),
        poll_interval_secs: 1,
        allow_default_pool: false,
        dry_run: false,
        allow_short: true,
    };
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
        &cfg,
    )
    .await
    .unwrap();
    broker.get_all_mids().await.unwrap();
    let symbol = Symbol::new("PARA:ACME");
    assert!(broker.validate_entry(&symbol).await.is_err());
    engine.conn.execute("DELETE FROM pool_symbols", []).unwrap();
    engine
        .conn
        .execute("INSERT INTO pool_symbols(symbol) VALUES('PARA:ACME')", [])
        .unwrap();
    let now = Utc.with_ymd_and_hms(2026, 10, 29, 14, 0, 0).unwrap();
    engine.sync_candles_and_evaluate_entries(now).await.unwrap();
    assert_eq!(engine.active_pool, vec!["PARA:ACME"]);
    broker.get_all_mids().await.unwrap();
    broker.validate_entry(&symbol).await.unwrap();
    let requests = server.requests.lock().unwrap();
    let setups: Vec<_> = requests
        .iter()
        .filter(|r| r["action"]["type"] == "updateLeverage" && r["action"]["asset"] == 130000)
        .collect();
    assert_eq!(setups.len(), 1);
    assert_eq!(setups[0]["action"]["leverage"], 2);
    assert_eq!(setups[0]["action"]["isCross"], true);
    drop(requests);
    drop(engine);
    drop(broker);
    drop(server);
    std::fs::remove_dir_all(dir).unwrap();
}
