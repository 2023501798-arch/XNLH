use crate::config::HlConfig;
use crate::models::{
    CancelOutcome, HlEquity, HlOpenOrder, HlPosition, OrderExecutionResult, OrderIntent, OrderKind,
    OrderOutcome, OrderTif,
};
use anyhow::{anyhow, Result};
use chrono::Utc;
use ethers::signers::LocalWallet;
use hyperliquid_rust_sdk::{
    BaseUrl, ClientCancelRequest, ClientCancelRequestCloid, ClientLimit, ClientOrder,
    ClientOrderRequest, ClientTrigger, ExchangeClient, ExchangeDataStatus, ExchangeResponseStatus,
    InfoClient,
};
use quant_core::{ClientOrderId, Price, Quantity, Symbol};
use std::collections::HashMap;
use std::sync::Arc;

pub struct HlClient {
    pub config: HlConfig,
    pub info: Arc<InfoClient>,
    pub exchange: Arc<ExchangeClient>,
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

        let exchange = Arc::new(
            ExchangeClient::new(
                None,
                wallet,
                Some(base_url),
                None,
                config.vault_address,
            )
            .await
            .map_err(|e| anyhow!("Failed to create ExchangeClient: {:?}", e))?,
        );

        Ok(Self {
            config,
            info,
            exchange,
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
        let mids = self
            .info
            .all_mids()
            .await
            .map_err(|e| anyhow!("Failed to get all mids: {:?}", e))?;

        let mut res = HashMap::with_capacity(mids.len());
        for (k, v) in mids {
            if let Ok(price_f) = v.parse::<f64>() {
                if let Some(price) = Price::new(price_f) {
                    res.insert(k, price);
                }
            }
        }
        Ok(res)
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

        let req = ClientOrderRequest {
            asset: symbol.as_str().to_string(),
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
        let req = ClientCancelRequestCloid {
            asset: symbol.as_str().to_string(),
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
        let req = ClientCancelRequest {
            asset: symbol.as_str().to_string(),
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
        let resp = self
            .exchange
            .update_leverage(leverage, symbol.as_str(), is_cross, None)
            .await
            .map_err(|e| anyhow!("Update leverage failed for {}: {:?}", symbol, e))?;

        match resp {
            ExchangeResponseStatus::Ok(_) => Ok(()),
            ExchangeResponseStatus::Err(err) => Err(anyhow!(
                "Hyperliquid rejected update_leverage for {}: {}",
                symbol,
                err
            )),
        }
    }
}
