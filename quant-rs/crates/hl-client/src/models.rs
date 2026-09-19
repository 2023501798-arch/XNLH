use quant_core::{ClientOrderId, Price, Quantity, Symbol, Timestamp};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct HlPosition {
    pub symbol: Symbol,
    pub size: f64,
    pub entry_price: Option<Price>,
    pub unrealized_pnl: f64,
    pub return_on_equity: f64,
    pub liquidation_price: Option<Price>,
    pub margin_used: f64,
    pub max_leverage: u32,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct HlEquity {
    pub account_value: f64,
    pub total_margin_used: f64,
    pub total_ntl_pos: f64,
    pub total_raw_usd: f64,
    pub withdrawable: f64,
    pub updated_at: Timestamp,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct HlOpenOrder {
    pub symbol: Symbol,
    pub oid: u64,
    pub limit_px: Price,
    pub quantity: Quantity,
    pub side: String,
    pub timestamp_ms: u64,
    /// 条件单 (Stop/TP) 才有; 普通限价单为 false
    pub is_trigger: bool,
    /// 条件单类型: "sl" / "tp"
    pub tpsl: Option<String>,
    pub reduce_only: bool,
}

/// 成交回报 (userFills)。symbol 已归一为引擎内部名。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct HlFill {
    pub symbol: Symbol,
    pub side: String,
    pub px: f64,
    pub sz: f64,
    pub time_ms: i64,
    pub fee: f64,
    pub closed_pnl: f64,
    pub dir: String,
    pub oid: u64,
    pub tid: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum OrderTif {
    Gtc,
    Ioc,
    Alo,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum OrderKind {
    Limit { tif: OrderTif },
    Trigger { trigger_px: Price, is_market: bool, tpsl: String },
}

/// C-03: 订单意图（必须携带确定性 ClientOrderId，价格与数量必须强类型）
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct OrderIntent {
    pub client_order_id: ClientOrderId,
    pub symbol: Symbol,
    pub is_buy: bool,
    pub quantity: Quantity,
    pub price: Option<Price>,
    pub reduce_only: bool,
    pub kind: OrderKind,
}

/// C-03: 明确的订单终态代数类型 (严禁裸 String)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum OrderOutcome {
    Resting { oid: u64 },
    Filled { oid: u64, avg_px: String, total_sz: String },
    WaitingForTrigger,
    WaitingForFill,
    Success,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct OrderExecutionResult {
    pub symbol: Symbol,
    pub client_order_id: ClientOrderId,
    pub outcome: OrderOutcome,
}

/// C-03: 撤销结果三态契约 (禁止二元 bool 或裸 String)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum CancelOutcome {
    Cancelled,
    AlreadyGone,
    Failed(String),
}
