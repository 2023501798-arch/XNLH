use crate::execution_catalog::{Catalog, ExecutionPolicy, ScopedQuotes};
use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};
use std::time::{Duration, Instant};

pub(crate) fn registry() -> Value {
    json!([null,{"name":"xyz"},null,{"name":"para"},{"name":"mkts"},{"name":"io"}])
}
pub(crate) fn payloads() -> HashMap<String, Value> {
    ["main", "xyz", "para", "mkts", "io"]
        .iter()
        .map(|dex| {
            let name = if *dex == "main" {
                "BTC".to_string()
            } else {
                format!("{dex}:ACME")
            };
            (
                dex.to_string(),
                json!({"universe":[{"name":name,"szDecimals":3,"maxLeverage":10}],
                                "collateralToken":0}),
            )
        })
        .collect()
}
fn policy() -> ExecutionPolicy {
    ExecutionPolicy::embedded().unwrap()
}
pub(crate) fn catalog() -> Catalog {
    Catalog::parse(policy(), registry(), payloads()).unwrap()
}

#[test]
fn same_ticker_has_distinct_ids_and_no_xyz_price_aliases() {
    let c = catalog();
    for (dex, id) in [
        ("xyz", 110000),
        ("para", 130000),
        ("mkts", 140000),
        ("io", 150000),
    ] {
        let a = c.asset(&format!("{dex}:ACME")).unwrap();
        assert_eq!(a.asset_id, id);
        assert_eq!(
            c.asset(&format!("{}:ACME", dex.to_uppercase()))
                .unwrap()
                .native_coin,
            format!("{dex}:ACME")
        );
    }
    let mut quotes = HashMap::new();
    crate::client::insert_mid_with_aliases(
        &mut quotes,
        "para:ACME",
        quant_core::Price::new(200.0).unwrap(),
    );
    assert!(!quotes.contains_key("ACME"));
    assert!(!quotes.contains_key("XYZ-para:ACME"));
    assert_eq!(quotes["PARA:ACME"].as_f64(), 200.0);
}
#[test]
fn new_dexs_are_prepared_but_not_admitted_and_protection_identity_survives() {
    let c = catalog();
    assert!(c.entry_check("ACME").is_ok());
    assert!(c.entry_check("para:ACME").is_err());
    assert_eq!(c.asset("PARA:ACME").unwrap().asset_id, 130000);
    assert!(!c.entry_metas(&HashSet::new()).contains_key("PARA:ACME"));
}
#[test]
fn registry_holes_duplicate_names_and_foreign_namespace_are_not_guessed() {
    assert!(Catalog::parse(
        policy(),
        json!([null,{"name":"xyz"},{"name":"xyz"}]),
        payloads()
    )
    .is_err());
    let mut p = payloads();
    p.get_mut("para").unwrap()["universe"][0]["name"] = json!("xyz:ACME");
    let c = Catalog::parse(policy(), registry(), p).unwrap();
    assert!(c.asset("para:ACME").is_err());
    assert_eq!(c.asset("ACME").unwrap().asset_id, 110000);
    assert!(c.failures.contains_key("para"));
}
#[test]
fn corrupt_provider_is_isolated_without_zero_defaults() {
    for (field, value) in [
        ("szDecimals", json!(true)),
        ("szDecimals", json!(8)),
        ("maxLeverage", json!(0)),
        ("isDelisted", json!("false")),
    ] {
        let mut p = payloads();
        p.get_mut("para").unwrap()["universe"][0][field] = value;
        let c = Catalog::parse(policy(), registry(), p).unwrap();
        assert!(c.asset("para:ACME").is_err());
        assert!(c.asset("ACME").is_ok());
    }
}
#[test]
fn metadata_drift_requires_restart_and_does_not_rebind_old_sdk() {
    let c = catalog();
    let mut p = payloads();
    p.get_mut("para").unwrap()["universe"][0]["szDecimals"] = json!(2);
    let changed = Catalog::parse(policy(), registry(), p).unwrap();
    let blocked = c.changed_dexs(&changed);
    assert!(blocked.contains("para") && !blocked.contains("xyz"));
    assert_eq!(c.asset("para:ACME").unwrap().sz_decimals, 3);
}
#[test]
fn price_ttl_is_scoped_per_provider_and_empty_snapshot_clears_provider() {
    let c = catalog();
    let mut book = ScopedQuotes::default();
    let now = Instant::now();
    book.update(&c, "para", &json!({"para:ACME":"200"}), now)
        .unwrap();
    book.update(
        &c,
        "xyz",
        &json!({"xyz:ACME":"100"}),
        now + Duration::from_secs(6),
    )
    .unwrap();
    let result = book.fresh(&c, now + Duration::from_secs(6));
    assert!(!result.contains_key("PARA:ACME"));
    assert_eq!(result["ACME"].as_f64(), 100.0);
    book.update(&c, "xyz", &json!({}), now + Duration::from_secs(6))
        .unwrap();
    assert!(book.fresh(&c, now + Duration::from_secs(6)).is_empty());
}
#[test]
fn mixed_bad_prices_cannot_partially_refresh_a_provider() {
    let c = catalog();
    let mut book = ScopedQuotes::default();
    let now = Instant::now();
    book.update(&c, "para", &json!({"para:ACME":"200"}), now)
        .unwrap();
    assert!(book
        .update(&c, "para", &json!({"para:ACME":"NaN","xyz:ACME":"1"}), now)
        .is_err());
    assert_eq!(book.fresh(&c, now)["PARA:ACME"].as_f64(), 200.0);
    assert!(book.fresh(&c, now + Duration::from_secs(6)).is_empty());
}
#[test]
fn subscriptions_use_each_prepared_native_dex() {
    let c = catalog();
    let subs = c.subscriptions();
    assert_eq!(subs.len(), 5);
    assert!(subs.iter().any(|v| v["subscription"]["dex"] == "para"));
}

pub(crate) fn admitted_policy() -> ExecutionPolicy {
    let mut p: Value = serde_json::from_str(include_str!(
        "../../../../contracts/instrument-execution.rules.json"
    ))
    .unwrap();
    for (dex, id) in [("para", 130000), ("mkts", 140000), ("io", 150000)] {
        p["reviewed_contracts"][format!("hyperliquid/{dex}/{dex}:ACME")] = json!({
            "enabled":true,"underlying_id":"ACME","market":"US","asset_class":"equity",
            "asset_id":id,"sz_decimals":3,"max_leverage":10,"collateral_token":0,"only_isolated":false
        });
    }
    ExecutionPolicy::parse(&p.to_string()).unwrap()
}
pub(crate) fn api_response(body: &Value) -> (u16, Value) {
    if body["type"] == "perpDexs" {
        return (200, registry());
    }
    if body["type"] == "meta" {
        return (
            200,
            payloads()[body["dex"].as_str().unwrap_or("main")].clone(),
        );
    }
    if body["type"] == "allMids" {
        let dex = body["dex"].as_str().unwrap_or("main");
        let name = if dex == "main" {
            "BTC".to_string()
        } else {
            format!("{dex}:ACME")
        };
        return (200, json!({name:"100.0"}));
    }
    if body["action"]["type"] == "order" {
        if body["action"]["orders"][0]["r"] == true
            && body["action"]["orders"][0]["t"].get("trigger").is_some()
        {
            return (
                200,
                json!({"status":"ok","response":{"type":"order","data":{"statuses":[{"resting":{"oid":88}}]}}}),
            );
        }
        return (
            200,
            json!({"status":"ok","response":{"type":"order","data":{"statuses":[{"filled":{"oid":77,"totalSz":"0.35","avgPx":"100"}}]}}}),
        );
    }
    (200, json!({"status":"ok","response":{"type":"default"}}))
}
#[tokio::test]
async fn real_http_snapshot_sdk_orders_stops_and_cancel_use_same_asset_id() {
    use crate::models::{OrderIntent, OrderKind, OrderOutcome, OrderTif};
    use crate::{Broker, HlClient};
    use quant_core::{ClientOrderId, Price, Quantity, Symbol};
    use std::sync::Arc;
    let server = crate::offline_fixture::HttpFixture::new(api_response);
    let http = reqwest::Client::builder().no_proxy().build().unwrap();
    let c = Catalog::fetch(admitted_policy(), &http, &format!("{}/info", server.url))
        .await
        .unwrap();
    let client = Arc::new(HlClient::offline_fixture(&server.url, c).await.unwrap());
    assert_eq!(
        client.get_all_mids().await.unwrap()["PARA:ACME"].as_f64(),
        100.0
    );
    for (dex, id) in [
        ("xyz", 110000),
        ("para", 130000),
        ("mkts", 140000),
        ("io", 150000),
    ] {
        let symbol = Symbol::new(if dex == "xyz" {
            "ACME".to_string()
        } else {
            format!("{}:ACME", dex.to_uppercase())
        });
        assert!(Broker::validate_entry(client.as_ref(), &symbol)
            .await
            .is_err()); // No leverage ack yet.
        client.update_leverage(&symbol, 2, true).await.unwrap();
        Broker::validate_entry(client.as_ref(), &symbol)
            .await
            .unwrap();
        let cloid = ClientOrderId::from_raw(id as u128);
        let result = client
            .place_order(OrderIntent {
                symbol: symbol.clone(),
                is_buy: true,
                reduce_only: false,
                quantity: Quantity::new(1.001).unwrap(),
                price: Some(Price::new(100.0).unwrap()),
                kind: OrderKind::Limit { tif: OrderTif::Ioc },
                client_order_id: cloid,
            })
            .await
            .unwrap();
        assert!(matches!(result.outcome, OrderOutcome::Filled { .. }));
        client
            .place_order(OrderIntent {
                symbol: symbol.clone(),
                is_buy: false,
                reduce_only: true,
                quantity: Quantity::new(0.35).unwrap(),
                price: Some(Price::new(97.0).unwrap()),
                kind: OrderKind::Trigger {
                    trigger_px: Price::new(97.0).unwrap(),
                    is_market: true,
                    tpsl: "sl".into(),
                },
                client_order_id: cloid,
            })
            .await
            .unwrap();
        client.cancel_by_cloid(&symbol, cloid).await.unwrap();
        client.cancel_by_oid(&symbol, 88).await.unwrap();
        let requests = server.requests.lock().unwrap();
        let order = requests
            .iter()
            .rev()
            .find(|r| r["action"]["type"] == "order")
            .unwrap();
        assert_eq!(order["action"]["orders"][0]["a"], id);
        assert_eq!(order["action"]["orders"][0]["s"], "0.35");
        let cancel = requests
            .iter()
            .rev()
            .find(|r| r["action"]["type"] == "cancel")
            .unwrap();
        assert_eq!(cancel["action"]["cancels"][0]["a"], id);
        let by_cloid = requests
            .iter()
            .rev()
            .find(|r| r["action"]["type"] == "cancelByCloid")
            .unwrap();
        assert_eq!(by_cloid["action"]["cancels"][0]["asset"], id);
    }
}
#[tokio::test]
async fn failed_leverage_is_not_acknowledged_and_entry_never_reaches_exchange() {
    use crate::{Broker, HlClient};
    use quant_core::Symbol;
    let server = crate::offline_fixture::HttpFixture::new(|body| {
        if body["action"]["type"] == "updateLeverage" {
            return (200, json!({"status":"err","response":"unknown asset"}));
        }
        api_response(body)
    });
    let client = HlClient::offline_fixture(
        &server.url,
        Catalog::parse(admitted_policy(), registry(), payloads()).unwrap(),
    )
    .await
    .unwrap();
    client.get_all_mids().await.unwrap();
    assert!(client
        .update_leverage(&Symbol::new("PARA:ACME"), 2, true)
        .await
        .is_err());
    assert!(Broker::validate_entry(&client, &Symbol::new("PARA:ACME"))
        .await
        .is_err());
    assert!(!server
        .requests
        .lock()
        .unwrap()
        .iter()
        .any(|r| r["action"]["type"] == "order"));
}
#[tokio::test]
async fn disabled_provider_still_accepts_reduce_only_protection_and_exact_cancel() {
    use crate::models::{OrderIntent, OrderKind};
    use crate::HlClient;
    use quant_core::{ClientOrderId, Price, Quantity, Symbol};
    let server = crate::offline_fixture::HttpFixture::new(api_response);
    let client = HlClient::offline_fixture(&server.url, catalog())
        .await
        .unwrap();
    assert!(client
        .update_leverage(&Symbol::new("PARA:ACME"), 2, false)
        .await
        .is_err());
    let id = ClientOrderId::from_raw(99);
    client
        .place_order(OrderIntent {
            symbol: Symbol::new("PARA:ACME"),
            is_buy: false,
            reduce_only: true,
            quantity: Quantity::new(0.35).unwrap(),
            price: Some(Price::new(97.0).unwrap()),
            kind: OrderKind::Trigger {
                trigger_px: Price::new(97.0).unwrap(),
                is_market: true,
                tpsl: "sl".into(),
            },
            client_order_id: id,
        })
        .await
        .unwrap();
    client
        .cancel_by_cloid(&Symbol::new("PARA:ACME"), id)
        .await
        .unwrap();
}
#[tokio::test]
async fn websocket_real_frames_keep_provider_prices_separate() {
    use futures_util::{SinkExt, StreamExt};
    use std::sync::{atomic::AtomicU64, Arc};
    use tokio_tungstenite::tungstenite::Message;
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let server = tokio::spawn(async move {
        let (socket, _) = listener.accept().await.unwrap();
        let mut ws = tokio_tungstenite::accept_async(socket).await.unwrap();
        for _ in 0..5 {
            let msg = ws.next().await.unwrap().unwrap();
            assert!(msg.is_text());
        }
        ws.send(Message::Text(
            json!({"channel":"allMids","data":{"mids":{"para:ACME":"200"}}})
                .to_string()
                .into(),
        ))
        .await
        .unwrap();
        ws.send(Message::Text(
            json!({"channel":"allMids","data":{"mids":{"xyz:ACME":"100"}}})
                .to_string()
                .into(),
        ))
        .await
        .unwrap();
        tokio::time::sleep(Duration::from_millis(80)).await;
        ws.close(None).await.unwrap();
    });
    let c = Arc::new(catalog());
    let book = Arc::new(tokio::sync::RwLock::new(ScopedQuotes::default()));
    let mirror = Arc::new(tokio::sync::RwLock::new(HashMap::new()));
    let (tx, mut rx) = tokio::sync::watch::channel(Arc::new(HashMap::new()));
    let task = tokio::spawn(async move {
        crate::client::stream_mids(
            &format!("ws://{address}"),
            c,
            book,
            mirror,
            Arc::new(AtomicU64::new(0)),
            tx,
        )
        .await
    });
    // Both actual frames must be processed, not just the first callback.
    tokio::time::timeout(Duration::from_secs(3), async {
        loop {
            rx.changed().await.unwrap();
            if rx.borrow().len() >= 6 {
                break;
            }
        }
    })
    .await
    .unwrap();
    assert_eq!(rx.borrow()["PARA:ACME"].as_f64(), 200.0);
    assert_eq!(rx.borrow()["ACME"].as_f64(), 100.0);
    server.await.unwrap();
    let _ = task.await;
}

#[tokio::test]
async fn metadata_http_failures_and_429_are_bounded_and_do_not_guess_ids() {
    use crate::offline_fixture::HttpFixture;
    let http = reqwest::Client::builder().no_proxy().build().unwrap();
    for code in [500, 429] {
        let server = HttpFixture::new(move |body| {
            if body["type"] == "meta" && body["dex"] == "para" {
                return (code, json!({"error":"fixture"}));
            }
            api_response(body)
        });
        let result =
            Catalog::fetch(admitted_policy(), &http, &format!("{}/info", server.url)).await;
        if code == 500 {
            let c = result.unwrap();
            assert!(c.asset("PARA:ACME").is_err());
            assert_eq!(c.asset("IO:ACME").unwrap().asset_id, 150000);
        } else {
            assert!(result.is_err());
            let requests = server.requests.lock().unwrap();
            assert_eq!(requests.len(), 4); // registry, main, xyz, para; no further scan/retry.
            assert!(!requests
                .iter()
                .any(|r| r["dex"] == "mkts" || r["dex"] == "io"));
        }
    }
}
#[tokio::test]
async fn registry_change_during_http_snapshot_is_rejected() {
    use std::sync::atomic::{AtomicUsize, Ordering};
    let count = AtomicUsize::new(0);
    let server = crate::offline_fixture::HttpFixture::new(move |body| {
        if body["type"] == "perpDexs" && count.fetch_add(1, Ordering::SeqCst) > 0 {
            return (
                200,
                json!([null,{"name":"para"},null,{"name":"xyz"},{"name":"mkts"},{"name":"io"}]),
            );
        }
        api_response(body)
    });
    let http = reqwest::Client::builder().no_proxy().build().unwrap();
    let error = Catalog::fetch(admitted_policy(), &http, &format!("{}/info", server.url))
        .await
        .unwrap_err();
    assert!(error.to_string().contains("registry changed"));
}
#[tokio::test]
async fn quote_429_short_circuits_all_providers_and_the_next_poll() {
    let server = crate::offline_fixture::HttpFixture::new(|body| {
        if body["type"] == "allMids" {
            return (429, json!({"error":"fixture"}));
        }
        api_response(body)
    });
    let client = crate::HlClient::offline_fixture(&server.url, catalog())
        .await
        .unwrap();
    assert!(client.get_all_mids().await.is_err());
    assert!(client.get_all_mids().await.is_err());
    assert_eq!(server.requests.lock().unwrap().len(), 1);
}

#[tokio::test]
async fn sub_lot_or_fractional_lot_protection_never_reaches_exchange() {
    use crate::models::{OrderIntent, OrderKind, OrderTif};
    use quant_core::{ClientOrderId, Price, Quantity, Symbol};
    let server = crate::offline_fixture::HttpFixture::new(api_response);
    let client = crate::HlClient::offline_fixture(&server.url, catalog())
        .await
        .unwrap();
    for size in [1e-12, 0.3501] {
        assert!(client
            .place_order(OrderIntent {
                symbol: Symbol::new("PARA:ACME"),
                is_buy: false,
                reduce_only: true,
                quantity: Quantity::new(size).unwrap(),
                price: Some(Price::new(97.0).unwrap()),
                kind: OrderKind::Limit { tif: OrderTif::Ioc },
                client_order_id: ClientOrderId::from_raw(999)
            })
            .await
            .is_err());
    }
    assert!(server.requests.lock().unwrap().is_empty());
}
