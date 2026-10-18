use quant_core::{ClientOrderId, Price, Quantity, Symbol, Timestamp};
use serde::{Deserialize, Serialize};

/// A terminal exchange rejection is distinct from a lost acknowledgement/transport error.
#[derive(Debug)]
pub struct OrderRejected(pub String);

impl std::fmt::Display for OrderRejected {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for OrderRejected {}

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
    /// 权益取数是否可信。true = 主 DEX `account_value` 成功解析为有限值且现货
    /// USDC 查询成功 (两个数据源都真实到达)。
    ///
    /// **为什么需要这个字段**: 取数失败会以两条路径静默产出 `account_value: 0.0`
    /// 并作为 `Ok` 返回 —— ① 主 DEX 字段缺失/非数字 (`.parse().unwrap_or(0.0)`);
    /// ② `user_token_balances` 查询失败被 `if let Ok(..)` 吞掉。零权益会驱动断路器
    /// 的 FRESH-START 时代重置 (清 peak/连亏/熔断闩锁), 即一次瞬时取数异常就能
    /// 把 $805.65 的风控基准永久改写为新权益。breaker 的归零判定必须先看这个标志。
    pub equity_trusted: bool,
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
    /// 触发条件文本 (triggerCondition, 如 "Price below 193.69")。
    /// ⚠ HL frontendOpenOrders **没有** "sl"/"tp" 分类字段 —— 曾把本字段误命名为
    /// `tpsl` 并让全仓 `tpsl == Some("sl")` 判据恒假 (SL 清理/核对整条防线失效,
    /// 2026-09-21 云端实证修复)。判别保护单请用 `is_protective_trigger()`。
    pub trigger_condition: Option<String>,
    /// 客户端订单 ID (引擎自挂 SL 的归属凭据; 与 shadow_state `sl_cloid_{sym}` 同值)
    pub cloid: Option<String>, // @contract-exempt:C-03 交易所回执只读 DTO, 外部订单本就可无 cloid (契约只约束我方下单必带)
    pub reduce_only: bool,
}

impl HlOpenOrder {
    /// 保护性触发单 (止损/止盈类): 触发价 + 只减仓。引擎自挂的交易所 SL 属此类。
    pub fn is_protective_trigger(&self) -> bool {
        self.is_trigger && self.reduce_only
    }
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
    pub cloid: Option<String>, // @contract-exempt:C-03 交易所成交回报 (userFills) 协议字段, 网页端/手工成交无 cloid 故为 Option
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum OrderTif {
    Gtc,
    Ioc,
    Alo,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum OrderKind {
    Limit {
        tif: OrderTif,
    },
    Trigger {
        trigger_px: Price,
        is_market: bool,
        tpsl: String,
    },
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
    Resting {
        oid: u64,
    },
    Filled {
        oid: u64,
        avg_px: String,
        total_sz: String,
    },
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

/// 真实成交事实聚合结果 (契约: 数量与加权均价必须严格为有限正数，绝不允许用委托限价冒充)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct OrderFillSummary {
    /// 实际累计成交数量 (严格 > 0.0 且有限)
    pub total_sz: f64,
    /// 真实成交加权均价 (严格 > 0.0 且有限)
    pub avg_px: f64,
    /// 首笔成交时间戳 (UTC 毫秒，用于真实开仓持有计时起点)
    pub first_fill_time_ms: Option<i64>,
    /// 最后一笔成交时间戳 (UTC 毫秒)
    pub last_fill_time_ms: Option<i64>,
    /// 包含的成交记录条数
    pub fill_count: usize,
}

/// 订单查询预期约束 (带入真实 HTTP 链路验证)
#[derive(Debug, Clone, Copy, PartialEq, Default, Serialize, Deserialize)]
pub struct OrderQueryExpectation {
    pub direction: Option<i32>,
    pub target_qty: Option<f64>,
    pub since_ms: Option<i64>,
}

/// 订单查询结果代数类型 (契约: 严禁裸 String，严格区分订单挂单状态与真实成交事实)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum OrderStatusQuery {
    /// 订单未找到（例如在撮合引擎查无此单且 userFills 中也无此单）
    NotFound,
    /// 订单仍处于挂单中（例如部分成交或尚未成交）
    Open {
        oid: u64,
        limit_px: f64,
        orig_sz: f64,
        remaining_sz: f64,
        fills: Option<OrderFillSummary>,
    },
    /// 订单已完全成交 (必须提供真实成交事实，不能用限价冒充)
    Filled { oid: u64, fills: OrderFillSummary },
    /// 订单已取消/流单（含 0 成交取消与部分成交后取消）
    Cancelled {
        oid: u64,
        orig_sz: f64,
        remaining_sz: f64,
        fills: Option<OrderFillSummary>,
    },
    /// 无法确定终态状态（如解析异常、响应结构未知、缺失真实 fills 等，但可携带已知已绑定的成交事实）
    Unknown {
        reason: String,
        fills: Option<OrderFillSummary>,
    },
}

impl OrderStatusQuery {
    pub fn fills(&self) -> Option<&OrderFillSummary> {
        match self {
            Self::Filled { fills, .. } => Some(fills),
            Self::Cancelled { fills, .. }
            | Self::Open { fills, .. }
            | Self::Unknown { fills, .. } => fills.as_ref(),
            Self::NotFound => None,
        }
    }
}
