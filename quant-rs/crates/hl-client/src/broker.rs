use crate::models::{CancelOutcome, HlEquity, HlPosition, OrderExecutionResult, OrderIntent};
use anyhow::Result;
use quant_core::{AssetMeta, Bar, ClientOrderId, Price, Symbol};
use std::collections::HashMap;

#[allow(async_fn_in_trait)]
pub trait Broker: Send + Sync {
    async fn get_equity(&self) -> Result<HlEquity>;
    async fn get_positions(&self) -> Result<Vec<HlPosition>>;
    async fn get_all_mids(&self) -> Result<HashMap<String, Price>>;
    async fn get_candles(
        &self,
        symbol: &Symbol,
        interval: &str,
        start_time_ms: i64,
        end_time_ms: i64,
    ) -> Result<Vec<Bar>>;
    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>>;
    async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult>;
    async fn cancel_by_cloid(&self, symbol: &Symbol, cloid: ClientOrderId) -> Result<CancelOutcome>;
    async fn update_leverage(&self, symbol: &Symbol, leverage: u32, is_cross: bool) -> Result<()>;
}

impl Broker for crate::client::HlClient {
    async fn get_equity(&self) -> Result<HlEquity> {
        self.get_equity().await
    }
    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        self.get_positions().await
    }
    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        self.get_all_mids().await
    }
    async fn get_candles(
        &self,
        symbol: &Symbol,
        interval: &str,
        start_time_ms: i64,
        end_time_ms: i64,
    ) -> Result<Vec<Bar>> {
        self.get_candles(symbol, interval, start_time_ms, end_time_ms).await
    }
    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        self.get_asset_metas().await
    }
    async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
        self.place_order(intent).await
    }
    async fn cancel_by_cloid(&self, symbol: &Symbol, cloid: ClientOrderId) -> Result<CancelOutcome> {
        self.cancel_by_cloid(symbol, cloid).await
    }
    async fn update_leverage(&self, symbol: &Symbol, leverage: u32, is_cross: bool) -> Result<()> {
        self.update_leverage(symbol, leverage, is_cross).await
    }
}
