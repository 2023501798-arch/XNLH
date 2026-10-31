use crate::models::{
    CancelOutcome, HlEquity, HlOpenOrder, HlPosition, OrderExecutionResult, OrderIntent,
    OrderOutcome,
};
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
    /// Called before creating an entry intent; protection operations remain independent.
    async fn validate_entry(&self, _symbol: &Symbol) -> Result<()> {
        Ok(())
    }
    fn underlying_identity(&self, symbol: &Symbol) -> Result<String> {
        Ok(symbol.as_str().to_string())
    }
    fn native_identity(&self, symbol: &Symbol) -> Result<String> {
        Ok(crate::client::resolve_hl_api_coin(symbol.as_str()))
    }
    fn requires_us_signal(&self, _symbol: &Symbol) -> bool {
        false
    }

    async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult>;
    async fn cancel_by_cloid(&self, symbol: &Symbol, cloid: ClientOrderId)
        -> Result<CancelOutcome>;
    async fn cancel_by_oid(&self, symbol: &Symbol, oid: u64) -> Result<CancelOutcome>;
    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>>;
    /// 按 cloid 核实订单终态与成交事实 (带入预期方向与数量校验)
    async fn query_order_by_cloid(
        &self,
        _symbol: &Symbol,
        _cloid: ClientOrderId,
        _expected: Option<crate::models::OrderQueryExpectation>,
    ) -> Result<crate::models::OrderStatusQuery> {
        Ok(crate::models::OrderStatusQuery::NotFound)
    }
    /// Read-only execution history; unsupported/failed history is unknown, never an empty success.
    async fn get_my_trades(&self, _since_ms: Option<i64>) -> Result<Vec<crate::models::HlFill>> {
        anyhow::bail!("broker execution history unavailable")
    }
    /// Finite-window account evidence; unsupported backends must not return an empty success.
    async fn get_account_evidence(
        &self,
        _source: crate::models::LedgerSource,
        _window: crate::models::LedgerWindow,
    ) -> Result<crate::models::LedgerBatch> {
        anyhow::bail!("broker account evidence unavailable")
    }
    /// 持仓视图是否不完整 (有 DEX 查询失败) — 为 true 时应拒绝开仓
    fn positions_degraded(&self) -> bool;
    async fn update_leverage(&self, symbol: &Symbol, leverage: u32, is_cross: bool) -> Result<()>;
    /// Same setup for startup and rotated-in symbols; an exchange acknowledgement is required.
    async fn configure_entry_leverage(&self, symbol: &Symbol, leverage: u32) -> Result<()> {
        match self.update_leverage(symbol, leverage, true).await {
            Ok(()) => Ok(()),
            Err(cross) => self
                .update_leverage(symbol, leverage, false)
                .await
                .map_err(|isolated| {
                    anyhow::anyhow!("leverage setup failed: cross={cross}; isolated={isolated}")
                }),
        }
    }
    fn subscribe_mids(
        &self,
    ) -> Option<tokio::sync::watch::Receiver<std::sync::Arc<HashMap<String, Price>>>> {
        None
    }
}

impl Broker for crate::client::HlClient {
    fn native_identity(&self, symbol: &Symbol) -> Result<String> {
        Ok(self.execution_binding(symbol)?.native_coin.clone())
    }
    fn requires_us_signal(&self, symbol: &Symbol) -> bool {
        self.execution_binding(symbol)
            .is_ok_and(|b| b.dex != "main" && b.dex != "xyz")
    }

    async fn validate_entry(&self, symbol: &Symbol) -> Result<()> {
        crate::client::HlClient::validate_entry(self, symbol).await
    }
    fn underlying_identity(&self, symbol: &Symbol) -> Result<String> {
        crate::client::HlClient::underlying_identity(self, symbol)
    }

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
        self.get_candles(symbol, interval, start_time_ms, end_time_ms)
            .await
    }
    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        self.get_asset_metas().await
    }
    async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
        self.place_order(intent).await
    }
    async fn cancel_by_cloid(
        &self,
        symbol: &Symbol,
        cloid: ClientOrderId,
    ) -> Result<CancelOutcome> {
        self.cancel_by_cloid(symbol, cloid).await
    }
    async fn cancel_by_oid(&self, symbol: &Symbol, oid: u64) -> Result<CancelOutcome> {
        self.cancel_by_oid(symbol, oid).await
    }
    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        self.get_open_orders().await
    }
    async fn query_order_by_cloid(
        &self,
        symbol: &Symbol,
        cloid: ClientOrderId,
        expected: Option<crate::models::OrderQueryExpectation>,
    ) -> Result<crate::models::OrderStatusQuery> {
        self.query_order_by_cloid(symbol, cloid, expected).await
    }
    async fn get_my_trades(&self, since_ms: Option<i64>) -> Result<Vec<crate::models::HlFill>> {
        crate::client::HlClient::get_my_trades(self, since_ms).await
    }
    async fn get_account_evidence(
        &self,
        source: crate::models::LedgerSource,
        window: crate::models::LedgerWindow,
    ) -> Result<crate::models::LedgerBatch> {
        crate::client::HlClient::get_account_evidence(self, source, window).await
    }
    fn positions_degraded(&self) -> bool {
        self.positions_degraded()
    }
    async fn update_leverage(&self, symbol: &Symbol, leverage: u32, is_cross: bool) -> Result<()> {
        self.update_leverage(symbol, leverage, is_cross).await
    }
    fn subscribe_mids(
        &self,
    ) -> Option<tokio::sync::watch::Receiver<std::sync::Arc<HashMap<String, Price>>>> {
        Some(self.subscribe_mids_watch())
    }
}

/// 演练/模拟专用的只读与空操作 Broker (无需网络与签名密钥)
#[derive(Debug, Clone, Default)]
pub struct NullBroker;

impl Broker for NullBroker {
    async fn get_equity(&self) -> Result<HlEquity> {
        Ok(HlEquity {
            account_value: 500.0,
            total_margin_used: 0.0,
            total_ntl_pos: 0.0,
            total_raw_usd: 500.0,
            withdrawable: 500.0,
            // 合成常量, 非真实取数 — 绝不作为真实归零的证据
            equity_trusted: false,
            updated_at: chrono::Utc::now(),
        })
    }

    async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        Ok(Vec::new())
    }

    async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        let mut mids = HashMap::new();
        mids.insert("SNDK".to_string(), Price::new(100.0).unwrap());
        mids.insert("ORCL".to_string(), Price::new(100.0).unwrap());
        mids.insert("NVDA".to_string(), Price::new(100.0).unwrap());
        mids.insert("BABA".to_string(), Price::new(100.0).unwrap());
        mids.insert("TSLA".to_string(), Price::new(100.0).unwrap());
        Ok(mids)
    }

    async fn get_candles(
        &self,
        _symbol: &Symbol,
        _interval: &str,
        _start_time_ms: i64,
        _end_time_ms: i64,
    ) -> Result<Vec<Bar>> {
        Ok(Vec::new())
    }

    async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        Ok(HashMap::new())
    }

    async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
        let avg_px = intent
            .price
            .map(|p| p.as_f64().to_string())
            .unwrap_or_else(|| "100.0".to_string());
        let total_sz = intent.quantity.as_f64().to_string();
        Ok(OrderExecutionResult {
            symbol: intent.symbol,
            client_order_id: intent.client_order_id,
            outcome: OrderOutcome::Filled {
                oid: 0,
                avg_px,
                total_sz,
            },
        })
    }

    async fn cancel_by_cloid(
        &self,
        _symbol: &Symbol,
        _cloid: ClientOrderId,
    ) -> Result<CancelOutcome> {
        Ok(CancelOutcome::Cancelled)
    }

    async fn cancel_by_oid(&self, _symbol: &Symbol, _oid: u64) -> Result<CancelOutcome> {
        Ok(CancelOutcome::Cancelled)
    }

    async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        Ok(Vec::new())
    }

    async fn query_order_by_cloid(
        &self,
        _symbol: &Symbol,
        _cloid: ClientOrderId,
        _expected: Option<crate::models::OrderQueryExpectation>,
    ) -> Result<crate::models::OrderStatusQuery> {
        Ok(crate::models::OrderStatusQuery::NotFound)
    }

    fn positions_degraded(&self) -> bool {
        false
    }

    async fn update_leverage(
        &self,
        _symbol: &Symbol,
        _leverage: u32,
        _is_cross: bool,
    ) -> Result<()> {
        Ok(())
    }
}
