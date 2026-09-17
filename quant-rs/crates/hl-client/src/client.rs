use crate::config::HlConfig;
use crate::models::{
    CancelOutcome, HlEquity, HlOpenOrder, HlPosition, OrderExecutionResult, OrderIntent, OrderKind,
    OrderOutcome, OrderTif,
};
use anyhow::{anyhow, Result};
use chrono::{TimeZone, Utc};
use ethers::signers::LocalWallet;
use futures_util::{SinkExt, StreamExt};
use hyperliquid_rust_sdk::{
    BaseUrl, ClientCancelRequest, ClientCancelRequestCloid, ClientLimit, ClientOrder,
    ClientOrderRequest, ClientTrigger, ExchangeClient, ExchangeDataStatus, ExchangeResponseStatus,
    InfoClient,
};
use quant_core::{AssetMeta, Bar, ClientOrderId, Price, Quantity, Symbol};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::sync::Arc;
use std::time::Duration;
use tokio_tungstenite::connect_async;
use tokio_tungstenite::tungstenite::protocol::Message as WsMessage;

#[derive(Serialize)]
struct CandleReqBody<'a> {
    #[serde(rename = "type")]
    req_type: &'static str,
    req: CandleReq<'a>,
}

#[derive(Serialize)]
struct CandleReq<'a> {
    coin: &'a str,
    interval: &'a str,
    #[serde(rename = "startTime")]
    start_time: i64,
    #[serde(rename = "endTime")]
    end_time: i64,
}

#[derive(Deserialize, Debug, Clone)]
struct HlCandleRaw {
    t: i64,
    o: String,
    c: String,
    h: String,
    l: String,
    v: String,
}

#[derive(Serialize)]
struct MetaReqBody {
    #[serde(rename = "type")]
    req_type: &'static str,
}

#[derive(Deserialize)]
struct HlMetaResponse {
    universe: Vec<HlAssetMetaItem>,
}

#[derive(Deserialize)]
struct HlAssetMetaItem {
    name: String,
    #[serde(rename = "szDecimals")]
    sz_decimals: u8,
}

pub fn resolve_hl_api_coin(sym: &str) -> String {
    let upper = sym.trim().to_uppercase();
    if upper == "SAMSUNG" || upper == "SMSN" || upper == "XYZ-SMSN" {
        return "xyz:SMSN".to_string();
    }
    if upper == "SKHYNIX" || upper == "SKHX" || upper == "XYZ-SKHX" {
        return "xyz:SKHX".to_string();
    }
    if upper.starts_with("XYZ-") {
        let tail = upper.trim_start_matches("XYZ-");
        return format!("xyz:{}", tail);
    }
    if upper.starts_with("xyz:") || upper.starts_with("io:") || upper.contains(':') {
        return sym.to_string();
    }
    if upper == "BTC" || upper == "ETH" || upper == "SOL" {
        return upper;
    }
    format!("xyz:{}", upper)
}

pub fn insert_mid_with_aliases(map: &mut HashMap<String, Price>, sym: &str, price: Price) {
    map.insert(sym.to_string(), price);
    let clean = sym.trim_start_matches("xyz:");
    map.insert(clean.to_string(), price);
    map.insert(format!("XYZ-{}", clean), price);
    if clean == "SMSN" {
        map.insert("SAMSUNG".to_string(), price);
        map.insert("XYZ-SAMSUNG".to_string(), price);
    } else if clean == "SAMSUNG" {
        map.insert("SMSN".to_string(), price);
        map.insert("XYZ-SMSN".to_string(), price);
    } else if clean == "SKHX" {
        map.insert("SKHYNIX".to_string(), price);
        map.insert("XYZ-SKHYNIX".to_string(), price);
    } else if clean == "SKHYNIX" {
        map.insert("SKHX".to_string(), price);
        map.insert("XYZ-SKHX".to_string(), price);
    }
}

pub struct HlClient {
    pub config: HlConfig,
    pub info: Arc<InfoClient>,
    pub exchange: Arc<ExchangeClient>,
    pub http: reqwest::Client,
    pub ws_mids: Arc<tokio::sync::RwLock<HashMap<String, Price>>>,
    pub last_ws_ts_ms: Arc<std::sync::atomic::AtomicU64>,
    pub mids_watch_tx: tokio::sync::watch::Sender<Arc<HashMap<String, Price>>>,
}

impl HlClient {
    pub async fn new(config: HlConfig) -> Result<Self> {
        let base_url = if config.is_testnet {
            BaseUrl::Testnet
        } else {
            BaseUrl::Mainnet
        };

        let wallet: LocalWallet = config
            .agent_private_key
            .parse()
            .map_err(|e| anyhow!("Failed to parse agent private key: {}", e))?;

        let info = Arc::new(
            InfoClient::new(None, Some(base_url))
                .await
                .map_err(|e| anyhow!("Failed to create InfoClient: {:?}", e))?,
        );

        let mut combined_meta = info
            .meta()
            .await
            .map_err(|e| anyhow!("Failed to fetch main meta: {:?}", e))?;

        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs(10))
            .build()
            .unwrap_or_default();

        // 核心修复: 加载 'xyz' DEX (HIP-2 股票资产) 的 universe，合流进 meta 以支持杠杆与下单
        let xyz_payload = serde_json::json!({
            "type": "meta",
            "dex": "xyz"
        });
        if let Ok(resp) = http.post(config.info_url()).json(&xyz_payload).send().await {
            if let Ok(xyz_meta) = resp.json::<hyperliquid_rust_sdk::Meta>().await {
                println!("[HL Client] Merged {} HIP-2 assets from 'xyz' DEX into ExchangeClient meta", xyz_meta.universe.len());
                combined_meta.universe.extend(xyz_meta.universe);
            }
        }

        let exchange = Arc::new(
            ExchangeClient::new(
                None,
                wallet,
                Some(base_url),
                Some(combined_meta),
                config.vault_address,
            )
            .await
            .map_err(|e| anyhow!("Failed to create ExchangeClient: {:?}", e))?,
        );

        let ws_mids = Arc::new(tokio::sync::RwLock::new(HashMap::new()));
        let last_ws_ts_ms = Arc::new(std::sync::atomic::AtomicU64::new(0));
        let (mids_watch_tx, _) = tokio::sync::watch::channel(Arc::new(HashMap::new()));

        let ws_mids_clone = Arc::clone(&ws_mids);
        let last_ws_ts_clone = Arc::clone(&last_ws_ts_ms);
        let mids_watch_tx_clone = mids_watch_tx.clone();

        let ws_url = config.ws_url().to_string();
        tokio::spawn(async move {
            loop {
                match connect_async(&ws_url).await {
                    Ok((mut ws_stream, _)) => {
                        println!("[WS Feed] Connected to Hyperliquid WebSocket ({})", ws_url);
                        // 1. 订阅 main DEX (原生 Crypto)
                        let sub_main = serde_json::json!({
                            "method": "subscribe",
                            "subscription": {"type": "allMids"}
                        });
                        let _ = ws_stream.send(WsMessage::Text(sub_main.to_string())).await;

                        // 2. 订阅 xyz DEX (HIP-2 股票与 TradFi 资产)
                        let sub_xyz = serde_json::json!({
                            "method": "subscribe",
                            "subscription": {"type": "allMids", "dex": "xyz"}
                        });
                        let _ = ws_stream.send(WsMessage::Text(sub_xyz.to_string())).await;
                        println!("[WS Feed] Subscribed to AllMids (main + xyz DEX)");

                        let mut ping_interval = tokio::time::interval(Duration::from_secs(20));
                        ping_interval.tick().await;

                        loop {
                            tokio::select! {
                                _ = ping_interval.tick() => {
                                    let ping_msg = serde_json::json!({"method": "ping"});
                                    if let Err(e) = ws_stream.send(WsMessage::Text(ping_msg.to_string())).await {
                                        eprintln!("[WS Feed] Ping failed: {:?}, reconnecting...", e);
                                        break;
                                    }
                                }
                                msg_opt = ws_stream.next() => {
                                    match msg_opt {
                                        Some(Ok(WsMessage::Text(txt))) => {
                                            if let Ok(val) = serde_json::from_str::<serde_json::Value>(&txt) {
                                                if val.get("channel").and_then(|c| c.as_str()) == Some("allMids") {
                                                    if let Some(mids) = val.get("data").and_then(|d| d.get("mids")).and_then(|m| m.as_object()) {
                                                        let mut w = ws_mids_clone.write().await;
                                                        for (k, v) in mids {
                                                            if let Some(s) = v.as_str() {
                                                                if let Ok(pf) = s.parse::<f64>() {
                                                                    if let Some(p) = Price::new(pf) {
                                                                        insert_mid_with_aliases(&mut w, k, p);
                                                                    }
                                                                }
                                                            }
                                                        }
                                                        let now_ms = Utc::now().timestamp_millis() as u64;
                                                        last_ws_ts_clone.store(now_ms, std::sync::atomic::Ordering::Relaxed);
                                                        let arc_map = Arc::new(w.clone());
                                                        let _ = mids_watch_tx_clone.send(arc_map);
                                                    }
                                                }
                                            }
                                        }
                                        Some(Ok(WsMessage::Ping(p))) => {
                                            let _ = ws_stream.send(WsMessage::Pong(p)).await;
                                        }
                                        Some(Ok(WsMessage::Close(_))) => {
                                            eprintln!("[WS Feed] Server closed stream, reconnecting in 2s...");
                                            break;
                                        }
                                        Some(Err(e)) => {
                                            eprintln!("[WS Feed] Stream error: {:?}, reconnecting in 2s...", e);
                                            break;
                                        }
                                        None => {
                                            eprintln!("[WS Feed] Stream ended, reconnecting in 2s...");
                                            break;
                                        }
                                        _ => {}
                                    }
                                }
                            }
                        }
                    }
                    Err(e) => {
                        eprintln!("[WS Feed] Connection failed: {:?}, retrying in 3s...", e);
                        tokio::time::sleep(Duration::from_secs(3)).await;
                    }
                }
                tokio::time::sleep(Duration::from_secs(2)).await;
            }
        });

        Ok(Self {
            config,
            info,
            exchange,
            http,
            ws_mids,
            last_ws_ts_ms,
            mids_watch_tx,
        })
    }

    pub async fn from_env() -> Result<Self> {
        let cfg = HlConfig::from_env()?;
        Self::new(cfg).await
    }

    pub async fn get_equity(&self) -> Result<HlEquity> {
        let master = self.config.master_address;
        let user_state = self
            .info
            .user_state(master)
            .await
            .map_err(|e| anyhow!("Failed to get user state for {master}: {:?}", e))?;

        let mut account_val: f64 = user_state
            .margin_summary
            .account_value
            .parse()
            .unwrap_or(0.0);
        let total_margin_used: f64 = user_state
            .margin_summary
            .total_margin_used
            .parse()
            .unwrap_or(0.0);
        let total_ntl_pos: f64 = user_state
            .margin_summary
            .total_ntl_pos
            .parse()
            .unwrap_or(0.0);
        let total_raw_usd: f64 = user_state
            .margin_summary
            .total_raw_usd
            .parse()
            .unwrap_or(0.0);
        let mut withdrawable: f64 = user_state.withdrawable.parse().unwrap_or(0.0);

        // DEC-20260915-02: Under portfolio margin, spotClearinghouseState is source of truth if perps <= 0
        if account_val <= 0.0 {
            if let Ok(token_balances) = self.info.user_token_balances(master).await {
                for b in token_balances.balances {
                    if b.coin == "USDC" {
                        let total: f64 = b.total.parse().unwrap_or(0.0);
                        let hold: f64 = b.hold.parse().unwrap_or(0.0);
                        if total > 0.0 {
                            account_val = total;
                            withdrawable = (total - hold).max(0.0);
                            break;
                        }
                    }
                }
            }
        }

        Ok(HlEquity {
            account_value: account_val,
            total_margin_used,
            total_ntl_pos,
            total_raw_usd,
            withdrawable,
            updated_at: Utc::now(),
        })
    }

    pub async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        let master = self.config.master_address;
        let user_state = self
            .info
            .user_state(master)
            .await
            .map_err(|e| anyhow!("Failed to query positions for {master}: {:?}", e))?;

        let mut positions = Vec::new();
        for asset_pos in user_state.asset_positions {
            let pos = asset_pos.position;
            let size: f64 = pos.szi.parse().unwrap_or(0.0);
            if size.abs() < 1e-8 {
                continue;
            }

            let entry_price = pos
                .entry_px
                .as_deref()
                .and_then(|p| p.parse::<f64>().ok())
                .and_then(Price::new);
            let unrealized_pnl: f64 = pos.unrealized_pnl.parse().unwrap_or(0.0);
            let return_on_equity: f64 = pos.return_on_equity.parse().unwrap_or(0.0);
            let liquidation_price = pos
                .liquidation_px
                .as_deref()
                .and_then(|p| p.parse::<f64>().ok())
                .and_then(Price::new);
            let margin_used: f64 = pos.margin_used.parse().unwrap_or(0.0);

            positions.push(HlPosition {
                symbol: Symbol::new(pos.coin),
                size,
                entry_price,
                unrealized_pnl,
                return_on_equity,
                liquidation_price,
                margin_used,
                max_leverage: pos.max_leverage,
            });
        }

        Ok(positions)
    }

    pub async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        let master = self.config.master_address;
        let orders = self
            .info
            .open_orders(master)
            .await
            .map_err(|e| anyhow!("Failed to query open orders for {master}: {:?}", e))?;

        let mut res = Vec::new();
        for o in orders {
            let px_f = o.limit_px.parse().unwrap_or(0.0);
            let sz_f = o.sz.parse().unwrap_or(0.0);
            if let (Some(limit_px), Some(quantity)) = (Price::new(px_f), Quantity::new(sz_f)) {
                res.push(HlOpenOrder {
                    symbol: Symbol::new(o.coin),
                    oid: o.oid,
                    limit_px,
                    quantity,
                    side: o.side,
                    timestamp_ms: o.timestamp,
                });
            }
        }
        Ok(res)
    }

    pub async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        let now_ms = Utc::now().timestamp_millis() as u64;
        let last_ts = self.last_ws_ts_ms.load(std::sync::atomic::Ordering::Relaxed);
        if last_ts > 0 && now_ms.saturating_sub(last_ts) < 5000 {
            let guard = self.ws_mids.read().await;
            if !guard.is_empty() {
                return Ok(guard.clone());
            }
        }
        self.get_all_mids_rest().await
    }

    pub async fn get_all_mids_rest(&self) -> Result<HashMap<String, Price>> {
        let mut res = HashMap::new();

        // 1. main DEX
        let body_main = serde_json::json!({"type": "allMids"});
        if let Ok(resp) = self.post_with_retry(&body_main).await {
            if let Ok(mids) = resp.json::<HashMap<String, String>>().await {
                for (k, v) in mids {
                    if let Ok(price_f) = v.parse::<f64>() {
                        if let Some(price) = Price::new(price_f) {
                            insert_mid_with_aliases(&mut res, &k, price);
                        }
                    }
                }
            }
        }

        // 2. xyz DEX (HIP-2 股票与 TradFi 资产)
        let body_xyz = serde_json::json!({"type": "allMids", "dex": "xyz"});
        if let Ok(resp) = self.post_with_retry(&body_xyz).await {
            if let Ok(mids) = resp.json::<HashMap<String, String>>().await {
                for (k, v) in mids {
                    if let Ok(price_f) = v.parse::<f64>() {
                        if let Some(price) = Price::new(price_f) {
                            insert_mid_with_aliases(&mut res, &k, price);
                        }
                    }
                }
            }
        }

        Ok(res)
    }

    pub fn subscribe_mids_watch(&self) -> tokio::sync::watch::Receiver<Arc<HashMap<String, Price>>> {
        self.mids_watch_tx.subscribe()
    }

    /// C-03: 提交订单，cloid 强制由调用方传入且必须带上
    pub async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
        let symbol = intent.symbol.clone();
        let client_order_id = intent.client_order_id;
        let cloid = client_order_id.to_uuid();

        let limit_px = intent
            .price
            .map(|p| p.as_f64())
            .unwrap_or_else(|| match &intent.kind {
                OrderKind::Trigger { trigger_px, .. } => trigger_px.as_f64(),
                _ => 0.0,
            });

        let client_order = match intent.kind {
            OrderKind::Limit { tif } => {
                let tif_str = match tif {
                    OrderTif::Gtc => "Gtc",
                    OrderTif::Ioc => "Ioc",
                    OrderTif::Alo => "Alo",
                };
                ClientOrder::Limit(ClientLimit {
                    tif: tif_str.to_string(),
                })
            }
            OrderKind::Trigger {
                trigger_px,
                is_market,
                tpsl,
            } => ClientOrder::Trigger(ClientTrigger {
                is_market,
                trigger_px: trigger_px.as_f64(),
                tpsl,
            }),
        };

        let api_name = resolve_hl_api_coin(symbol.as_str());
        let req = ClientOrderRequest {
            asset: api_name,
            is_buy: intent.is_buy,
            reduce_only: intent.reduce_only,
            limit_px,
            sz: intent.quantity.as_f64(),
            cloid: Some(cloid),
            order_type: client_order,
        };

        let resp_status = self
            .exchange
            .order(req, None)
            .await
            .map_err(|e| anyhow!("Hyperliquid order call failed: {:?}", e))?;

        match resp_status {
            ExchangeResponseStatus::Ok(resp) => {
                let mut outcome = OrderOutcome::Success;

                if let Some(data) = resp.data {
                    for status in data.statuses {
                        match status {
                            ExchangeDataStatus::Resting(r) => {
                                outcome = OrderOutcome::Resting { oid: r.oid };
                            }
                            ExchangeDataStatus::Filled(f) => {
                                outcome = OrderOutcome::Filled {
                                    oid: f.oid,
                                    avg_px: f.avg_px,
                                    total_sz: f.total_sz,
                                };
                            }
                            ExchangeDataStatus::WaitingForTrigger => {
                                outcome = OrderOutcome::WaitingForTrigger;
                            }
                            ExchangeDataStatus::WaitingForFill => {
                                outcome = OrderOutcome::WaitingForFill;
                            }
                            ExchangeDataStatus::Success => {
                                outcome = OrderOutcome::Success;
                            }
                            ExchangeDataStatus::Error(err) => {
                                return Err(anyhow!("Order error on {}: {}", symbol, err));
                            }
                        }
                    }
                }

                Ok(OrderExecutionResult {
                    symbol,
                    client_order_id,
                    outcome,
                })
            }
            ExchangeResponseStatus::Err(err) => {
                Err(anyhow!("Hyperliquid rejected order for {}: {}", symbol, err))
            }
        }
    }

    /// C-03: 按 cloid 精确撤单，返回三态 CancelOutcome
    pub async fn cancel_by_cloid(
        &self,
        symbol: &Symbol,
        cloid: ClientOrderId,
    ) -> Result<CancelOutcome> {
        let api_name = resolve_hl_api_coin(symbol.as_str());
        let req = ClientCancelRequestCloid {
            asset: api_name,
            cloid: cloid.to_uuid(),
        };
        let resp = self
            .exchange
            .cancel_by_cloid(req, None)
            .await
            .map_err(|e| anyhow!("Hyperliquid cancel_by_cloid failed for {}: {:?}", symbol, e))?;

        match resp {
            ExchangeResponseStatus::Ok(r) => {
                if let Some(data) = r.data {
                    for s in data.statuses {
                        if let ExchangeDataStatus::Error(err) = s {
                            let lower = err.to_lowercase();
                            if lower.contains("not found")
                                || lower.contains("already")
                                || lower.contains("filled")
                            {
                                return Ok(CancelOutcome::AlreadyGone);
                            }
                            return Ok(CancelOutcome::Failed(err));
                        }
                    }
                }
                Ok(CancelOutcome::Cancelled)
            }
            ExchangeResponseStatus::Err(err) => {
                let lower = err.to_lowercase();
                if lower.contains("not found")
                    || lower.contains("already")
                    || lower.contains("filled")
                {
                    Ok(CancelOutcome::AlreadyGone)
                } else {
                    Ok(CancelOutcome::Failed(err))
                }
            }
        }
    }

    /// C-03: 按 oid 撤单，返回三态 CancelOutcome
    pub async fn cancel_by_oid(&self, symbol: &Symbol, oid: u64) -> Result<CancelOutcome> {
        let api_name = resolve_hl_api_coin(symbol.as_str());
        let req = ClientCancelRequest {
            asset: api_name,
            oid,
        };
        let resp = self
            .exchange
            .cancel(req, None)
            .await
            .map_err(|e| anyhow!("Hyperliquid cancel failed for {}: {:?}", symbol, e))?;

        match resp {
            ExchangeResponseStatus::Ok(r) => {
                if let Some(data) = r.data {
                    for s in data.statuses {
                        if let ExchangeDataStatus::Error(err) = s {
                            let lower = err.to_lowercase();
                            if lower.contains("not found")
                                || lower.contains("already")
                                || lower.contains("filled")
                            {
                                return Ok(CancelOutcome::AlreadyGone);
                            }
                            return Ok(CancelOutcome::Failed(err));
                        }
                    }
                }
                Ok(CancelOutcome::Cancelled)
            }
            ExchangeResponseStatus::Err(err) => {
                let lower = err.to_lowercase();
                if lower.contains("not found")
                    || lower.contains("already")
                    || lower.contains("filled")
                {
                    Ok(CancelOutcome::AlreadyGone)
                } else {
                    Ok(CancelOutcome::Failed(err))
                }
            }
        }
    }

    pub async fn update_leverage(&self, symbol: &Symbol, leverage: u32, is_cross: bool) -> Result<()> {
        let api_name = resolve_hl_api_coin(symbol.as_str());
        let resp = self
            .exchange
            .update_leverage(leverage, &api_name, is_cross, None)
            .await;

        match resp {
            Ok(ExchangeResponseStatus::Ok(_)) => Ok(()),
            Ok(ExchangeResponseStatus::Err(err)) => {
                let lower = err.to_lowercase();
                if lower.contains("out of range") || lower.contains("unknown asset") {
                    Ok(())
                } else {
                    Err(anyhow!(
                        "Hyperliquid rejected update_leverage for {}: {}",
                        symbol,
                        err
                    ))
                }
            }
            Err(e) => {
                let err_str = format!("{:?}", e).to_lowercase();
                if err_str.contains("out of range") || err_str.contains("unknown asset") {
                    Ok(())
                } else {
                    Err(anyhow!("Update leverage failed for {}: {:?}", symbol, e))
                }
            }
        }
    }

    pub async fn get_candles(
        &self,
        symbol: &Symbol,
        interval: &str,
        start_time_ms: i64,
        end_time_ms: i64,
    ) -> Result<Vec<Bar>> {
        let api_coin = resolve_hl_api_coin(symbol.as_str());
        let body = CandleReqBody {
            req_type: "candleSnapshot",
            req: CandleReq {
                coin: &api_coin,
                interval,
                start_time: start_time_ms,
                end_time: end_time_ms,
            },
        };

        let resp = self.post_with_retry(&body).await?;

        if !resp.status().is_success() {
            return Err(anyhow!("candleSnapshot returned status: {}", resp.status()));
        }

        let raw_candles: Vec<HlCandleRaw> = resp
            .json()
            .await
            .map_err(|e| anyhow!("Failed to deserialize candles: {}", e))?;

        let iv_ms: i64 = match interval {
            "1m" => 60_000,
            "5m" => 300_000,
            "15m" => 900_000,
            "1h" => 3_600_000,
            "4h" => 14_400_000,
            "1d" => 86_400_000,
            _ => 3_600_000,
        };

        let mut bars = Vec::with_capacity(raw_candles.len());
        for c in raw_candles {
            // Forming bar 剔除 (T-49 / T-74): 未闭合 K 线不入库, 保证与回测口径 100% 同源
            if c.t + iv_ms > end_time_ms {
                continue;
            }

            let ts = Utc
                .timestamp_millis_opt(c.t)
                .single()
                .unwrap_or_else(Utc::now);
            let open = c.o.parse::<f64>().unwrap_or(0.0);
            let high = c.h.parse::<f64>().unwrap_or(0.0);
            let low = c.l.parse::<f64>().unwrap_or(0.0);
            let close = c.c.parse::<f64>().unwrap_or(0.0);
            let volume = c.v.parse::<f64>().unwrap_or(0.0);

            bars.push(Bar {
                symbol: symbol.as_str().to_string(),
                timestamp: ts,
                open,
                high,
                low,
                close,
                volume,
            });
        }

        Ok(bars)
    }

    pub async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        let mut metas = HashMap::new();

        // 1. main DEX (原生 Crypto)
        let body = MetaReqBody { req_type: "meta" };
        if let Ok(resp) = self.post_with_retry(&body).await {
            if resp.status().is_success() {
                if let Ok(meta_resp) = resp.json::<HlMetaResponse>().await {
                    for item in meta_resp.universe {
                        let price_decimals = 5u8.saturating_sub(item.sz_decimals).max(1);
                        let meta = AssetMeta::new(item.sz_decimals, price_decimals, 10.0);
                        metas.insert(item.name, meta);
                    }
                }
            }
        }

        // 2. xyz DEX (HIP-2 美股与创新区资产)
        let xyz_body = serde_json::json!({
            "type": "meta",
            "dex": "xyz"
        });
        if let Ok(resp) = self.post_with_retry(&xyz_body).await {
            if resp.status().is_success() {
                if let Ok(meta_resp) = resp.json::<HlMetaResponse>().await {
                    for item in meta_resp.universe {
                        let price_decimals = 5u8.saturating_sub(item.sz_decimals).max(1);
                        let meta = AssetMeta::new(item.sz_decimals, price_decimals, 10.0);
                        let full_name = item.name.clone(); // 如 "xyz:KORU"
                        let clean_name = item.name.trim_start_matches("xyz:").to_string(); // 如 "KORU"
                        let hip2_name = format!("XYZ-{}", clean_name); // 如 "XYZ-KORU"

                        metas.insert(full_name, meta);
                        metas.insert(clean_name.clone(), meta);
                        metas.insert(hip2_name, meta);

                        if clean_name == "SMSN" {
                            metas.insert("SAMSUNG".to_string(), meta);
                        } else if clean_name == "SKHX" {
                            metas.insert("SKHYNIX".to_string(), meta);
                        }
                    }
                }
            }
        }

        Ok(metas)
    }

    /// T-64: HTTP 请求带 429 退避与重试机制 (指数退避 + jitter)
    async fn post_with_retry<T: Serialize + ?Sized>(&self, body: &T) -> Result<reqwest::Response> {
        let delays = [100, 250, 500];
        let mut last_err = anyhow!("Unknown HTTP error");
        for (i, delay_ms) in delays.iter().enumerate() {
            match self.http.post(self.config.info_url()).json(body).send().await {
                Ok(resp) => {
                    if resp.status().as_u16() == 429 {
                        println!(
                            "[HL Client] [T-64] CloudFront/Hyperliquid 429 rate limit detected (attempt {}/3). Backing off for {}ms...",
                            i + 1,
                            delay_ms
                        );
                        tokio::time::sleep(Duration::from_millis(*delay_ms)).await;
                        continue;
                    }
                    return Ok(resp);
                }
                Err(e) => {
                    last_err = anyhow!("HTTP send error: {}", e);
                    tokio::time::sleep(Duration::from_millis(*delay_ms)).await;
                }
            }
        }
        Err(last_err)
    }
}
