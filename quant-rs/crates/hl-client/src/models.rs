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

/// Proven local failure before the exchange request was transmitted.
#[derive(Debug, thiserror::Error)]
#[error("order not sent: {0}")]
pub struct OrderNotSent(pub String);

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

/// The query purpose is explicit: an owned protective close is not an entry.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum OrderQueryPurpose {
    #[default]
    Entry,
    ReduceOnly,
}

/// 订单查询预期约束 (带入真实 HTTP 链路验证)
#[derive(Debug, Clone, Copy, PartialEq, Default, Serialize, Deserialize)]
pub struct OrderQueryExpectation {
    #[serde(default)]
    pub purpose: OrderQueryPurpose,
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

/// Signed finite decimal evidence. Keep the exchange text; never coerce missing cost to zero.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(try_from = "String", into = "String")]
pub struct LedgerAmount(String);

impl TryFrom<String> for LedgerAmount {
    type Error = anyhow::Error;

    fn try_from(raw: String) -> anyhow::Result<Self> {
        let text = raw.trim();
        let unsigned = text.strip_prefix(['-', '+']).unwrap_or(text);
        let mut parts = unsigned.split('.');
        let whole = parts.next().unwrap_or("");
        let fraction = parts.next();
        anyhow::ensure!(
            !whole.is_empty()
                && whole.bytes().all(|c| c.is_ascii_digit())
                && fraction.is_none_or(|s| !s.is_empty() && s.bytes().all(|c| c.is_ascii_digit()))
                && parts.next().is_none(),
            "cost is not a decimal string"
        );
        let n: f64 = text.parse()?;
        anyhow::ensure!(n.is_finite(), "non-finite cost");
        anyhow::ensure!(
            n != 0.0 || !unsigned.bytes().any(|c| matches!(c, b'1'..=b'9')),
            "cost underflow"
        );
        Ok(Self(raw))
    }
}

impl From<LedgerAmount> for String {
    fn from(value: LedgerAmount) -> Self {
        value.0
    }
}

impl LedgerAmount {
    pub fn raw(&self) -> &str {
        &self.0
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum LedgerSource {
    FillFees,
    Funding,
    NonFunding,
}

impl LedgerSource {
    pub fn endpoint_type(self) -> &'static str {
        match self {
            Self::FillFees => "userFillsByTime",
            Self::Funding => "userFunding",
            Self::NonFunding => "userNonFundingLedgerUpdates",
        }
    }

    pub fn page_limit(self) -> usize {
        match self {
            Self::FillFees => 2000,
            Self::Funding | Self::NonFunding => 500,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct LedgerScope {
    pub network: String,
    /// Origin only: never credentials, path, query or agent private key.
    pub origin: String,
    pub account: String,
    /// Raw userAbstraction response; unsupported/new modes remain visible.
    pub abstraction: serde_json::Value,
}

impl LedgerScope {
    pub fn validate(&self) -> anyhow::Result<()> {
        anyhow::ensure!(
            matches!(self.network.as_str(), "mainnet" | "testnet"),
            "unknown network"
        );
        anyhow::ensure!(
            self.account.len() == 42
                && self.account.starts_with("0x")
                && self.account[2..].bytes().all(|c| c.is_ascii_hexdigit())
                && self.account == self.account.to_ascii_lowercase(),
            "invalid account scope"
        );
        let url = reqwest::Url::parse(&self.origin)?;
        anyhow::ensure!(
            url.origin().ascii_serialization() == self.origin
                && url.username().is_empty()
                && url.password().is_none(),
            "invalid origin scope"
        );
        Ok(())
    }

    pub fn supported(&self) -> bool {
        self.abstraction.as_str() == Some("unifiedAccount")
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct LedgerWindow {
    pub start_ms: i64,
    pub end_ms: i64,
}

impl LedgerWindow {
    pub fn validate(&self, collected_at_ms: i64) -> anyhow::Result<()> {
        anyhow::ensure!(
            self.start_ms >= 0
                && self.end_ms >= self.start_ms
                && collected_at_ms >= self.end_ms
                && chrono::DateTime::from_timestamp_millis(collected_at_ms).is_some(),
            "invalid/future ledger window"
        );
        Ok(())
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum LedgerIssue {
    UnsupportedMode,
    MissingCost,
    MissingCurrency,
    UnprovenIdentity,
    UnclassifiedDelta,
    IdentityConflict,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum LedgerTraversal {
    /// Only the requested window was traversed. Not proof of historical retention or finality.
    QueryComplete,
    Incomplete(String),
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum LedgerFetchFailure {
    Http(u16),
    Request(String),
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct LedgerPage {
    pub start_ms: i64,
    /// Exact successful HTTP response text, including repeated observations and unknown fields.
    pub body: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct LedgerRecord {
    /// Only exchange fill tid is accepted as a stable identity in this first batch.
    pub event_id: Option<String>,
    pub time_ms: i64,
    /// Full wire name, preserving DEX/spot namespaces; never the engine's alias mapping.
    pub coin: Option<String>,
    pub amount: Option<LedgerAmount>,
    pub currency: Option<String>,
    pub issues: Vec<LedgerIssue>,
    pub raw: serde_json::Value,
}

impl LedgerRecord {
    fn parse(source: LedgerSource, raw: &serde_json::Value) -> anyhow::Result<Self> {
        use anyhow::{anyhow, ensure};
        let time_ms = raw
            .get("time")
            .and_then(|v| v.as_i64())
            .ok_or_else(|| anyhow!("missing event time"))?;
        ensure!(time_ms >= 0, "negative event time");
        let mut issues = Vec::new();
        let text = |v: Option<&serde_json::Value>| -> Option<String> {
            v.and_then(|v| v.as_str())
                .filter(|s| !s.trim().is_empty())
                .map(str::to_owned)
        };
        let (event_id, coin, amount_raw, currency) = match source {
            LedgerSource::FillFees => {
                let coin = text(raw.get("coin")).ok_or_else(|| anyhow!("missing fill coin"))?;
                ensure!(
                    matches!(raw.get("side").and_then(|v| v.as_str()), Some("B" | "A")),
                    "invalid fill side"
                );
                for field in ["px", "sz"] {
                    let n: LedgerAmount = serde_json::from_value(
                        raw.get(field)
                            .cloned()
                            .ok_or_else(|| anyhow!("missing {field}"))?,
                    )?;
                    ensure!(
                        n.raw().trim().parse::<f64>()? > 0.0,
                        "non-positive fill {field}"
                    );
                }
                ensure!(
                    raw.get("oid")
                        .and_then(|v| v.as_u64())
                        .is_some_and(|id| id > 0),
                    "invalid fill oid"
                );
                let id = raw
                    .get("tid")
                    .and_then(|v| v.as_u64())
                    .filter(|id| *id > 0)
                    .map(|id| format!("tid:{id}"));
                (id, Some(coin), raw.get("fee"), text(raw.get("feeToken")))
            }
            LedgerSource::Funding | LedgerSource::NonFunding => {
                let delta = raw
                    .get("delta")
                    .and_then(|v| v.as_object())
                    .ok_or_else(|| anyhow!("missing delta"))?;
                let kind = text(delta.get("type")).ok_or_else(|| anyhow!("missing delta type"))?;
                if source == LedgerSource::Funding {
                    ensure!(kind == "funding", "non-funding event in funding response");
                    ensure!(text(delta.get("coin")).is_some(), "missing funding coin");
                    for field in ["szi", "fundingRate"] {
                        let _: LedgerAmount = serde_json::from_value(
                            delta
                                .get(field)
                                .cloned()
                                .ok_or_else(|| anyhow!("missing {field}"))?,
                        )?;
                    }
                } else {
                    // Do not infer principal/sign/fee semantics from an unverified delta type.
                    issues.push(LedgerIssue::UnclassifiedDelta);
                }
                ensure!(text(raw.get("hash")).is_some(), "missing ledger hash");
                (
                    None,
                    text(delta.get("coin")),
                    delta.get("usdc"),
                    Some("USDC".to_string()),
                )
            }
        };
        if event_id.is_none() {
            issues.push(LedgerIssue::UnprovenIdentity);
        }
        let amount = match amount_raw {
            None | Some(serde_json::Value::Null) => {
                issues.push(LedgerIssue::MissingCost);
                None
            }
            Some(value) => Some(serde_json::from_value(value.clone())?),
        };
        if currency.is_none() {
            issues.push(LedgerIssue::MissingCurrency);
        }
        Ok(Self {
            event_id,
            time_ms,
            coin,
            amount,
            currency,
            issues,
            raw: raw.clone(),
        })
    }
}

/// Immutable evidence DTO. It is not a capital adjustment, trade PnL or a risk decision.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct LedgerBatch {
    pub version: u32,
    pub scope: LedgerScope,
    pub source: LedgerSource,
    pub window: LedgerWindow,
    pub collected_at_ms: i64,
    pub pages: Vec<LedgerPage>,
    pub records: Vec<LedgerRecord>,
    pub issues: Vec<LedgerIssue>,
    pub traversal: LedgerTraversal,
    /// Transport/HTTP/parse failures preserve any earlier successful pages.
    pub failure: Option<LedgerFetchFailure>,
    pub next_page_start_ms: Option<i64>,
}

impl LedgerBatch {
    pub const MAX_PAGES: usize = 5;

    pub fn from_pages(
        scope: LedgerScope,
        source: LedgerSource,
        window: LedgerWindow,
        collected_at_ms: i64,
        pages: Vec<LedgerPage>,
        failure: Option<LedgerFetchFailure>,
    ) -> anyhow::Result<Self> {
        scope.validate()?;
        window.validate(collected_at_ms)?;
        anyhow::ensure!(pages.len() <= Self::MAX_PAGES, "too many ledger pages");
        let mut records = Vec::new();
        let mut issues = Vec::new();
        let mut expected_start = window.start_ms;
        let mut finished = false;
        let mut problem = failure
            .as_ref()
            .map(|reason| format!("ledger request failed: {reason:?}"));
        let mut stable: std::collections::HashMap<String, serde_json::Value> =
            std::collections::HashMap::new();
        if !scope.supported() {
            issues.push(LedgerIssue::UnsupportedMode);
        }
        for page in &pages {
            anyhow::ensure!(
                !finished && page.start_ms == expected_start,
                "invalid ledger page chain"
            );
            anyhow::ensure!(
                page.body.len() <= 8 * 1024 * 1024,
                "oversized ledger response"
            );
            let raw: serde_json::Value = match serde_json::from_str(&page.body) {
                Ok(value) => value,
                Err(e) => {
                    problem = Some(format!("invalid ledger JSON: {e}"));
                    break;
                }
            };
            let Some(items) = raw.as_array() else {
                problem = Some("ledger response is not an array".into());
                break;
            };
            let mut max_time = expected_start;
            let mut last_time = expected_start;
            let mut invalid = false;
            for item in items {
                let record = match LedgerRecord::parse(source, item) {
                    Ok(record) => record,
                    Err(e) => {
                        problem = Some(format!("invalid ledger record: {e}"));
                        invalid = true;
                        continue;
                    }
                };
                if record.time_ms < page.start_ms || record.time_ms > window.end_ms {
                    problem = Some("ledger event outside requested window".into());
                    invalid = true;
                    continue;
                }
                if record.time_ms < last_time {
                    problem = Some("ledger response is not ordered by time".into());
                    invalid = true;
                }
                last_time = record.time_ms;
                max_time = max_time.max(record.time_ms);
                issues.extend(record.issues.iter().cloned());
                if let Some(id) = &record.event_id {
                    if let Some(previous) = stable.get(id) {
                        if previous != &record.raw {
                            issues.push(LedgerIssue::IdentityConflict);
                        }
                        // Pages retain every observation; canonical records consume a tid only once.
                        continue;
                    }
                    stable.insert(id.clone(), record.raw.clone());
                }
                records.push(record);
            }
            if invalid {
                break;
            }
            if items.len() < source.page_limit() {
                finished = true;
            } else if max_time <= expected_start {
                problem = Some("ledger boundary saturated / no time progress".into());
                break;
            } else {
                expected_start = max_time;
            }
        }
        if !scope.supported() {
            problem = Some("unsupported account abstraction".into());
        }
        let traversal = match (problem.as_ref(), finished) {
            (None, true) => LedgerTraversal::QueryComplete,
            (Some(reason), _) => LedgerTraversal::Incomplete(reason.clone()),
            (None, false) => {
                LedgerTraversal::Incomplete("ledger page limit or missing response".into())
            }
        };
        issues.sort_by_key(|v| format!("{v:?}"));
        issues.dedup();
        let next_page_start_ms = if !finished && problem.is_none() && pages.len() < Self::MAX_PAGES
        {
            Some(expected_start)
        } else {
            None
        };
        Ok(Self {
            version: 1,
            scope,
            source,
            window,
            collected_at_ms,
            pages,
            records,
            issues,
            traversal,
            failure,
            next_page_start_ms,
        })
    }

    /// Safe to advance this finite query-window cursor, never evidence of financial finality.
    pub fn cursor_eligible(&self) -> bool {
        self.traversal == LedgerTraversal::QueryComplete && self.issues.is_empty()
    }

    /// Rebuild from raw responses before persistence; serialized caller flags cannot grant coverage.
    pub fn validate(&self) -> anyhow::Result<()> {
        let rebuilt = Self::from_pages(
            self.scope.clone(),
            self.source,
            self.window.clone(),
            self.collected_at_ms,
            self.pages.clone(),
            self.failure.clone(),
        )?;
        anyhow::ensure!(
            *self == rebuilt,
            "ledger evidence metadata does not match raw responses"
        );
        Ok(())
    }
}

/// Observation categories only: none of these grants a principal adjustment or a NAV value.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize)]
pub enum PrincipalCandidateKind {
    Deposit,
    Withdrawal,
    AccountTransfer,
    AccountClassTransfer,
    SpotTransfer,
    Vault,
    Liquidation,
    Rewards,
    Genesis,
    Unknown,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub enum PrincipalCandidateDirection {
    Incoming,
    Outgoing,
    SameAccount,
    Undetermined,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub enum PrincipalCandidateAsset {
    UsdcLabel,
    OtherToken,
    Unproven,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub enum PrincipalEvidenceGap {
    StableIdentityUnproven,
    PreFlowValuationUnproven,
    SettlementUnproven,
    AmountMissingOrInvalid,
    FeeMissingOrInvalid,
    WithdrawalAmountFeeRelationUnproven,
    EndpointsMissingOrInvalid,
    AccountScopeMismatch,
    AccountBoundaryUnproven,
    AssetMappingOrValuationUnproven,
    NotAnApprovedPrincipalType,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct PrincipalCandidate {
    pub time_ms: i64,
    pub kind: PrincipalCandidateKind,
    pub direction: PrincipalCandidateDirection,
    pub asset: PrincipalCandidateAsset,
    /// Original finite decimal text, never signed/relabelled/summed as verified principal.
    pub amount: Option<LedgerAmount>,
    pub fee: Option<LedgerAmount>,
    pub gaps: Vec<PrincipalEvidenceGap>,
}
impl PrincipalCandidate {
    /// Intentionally no VerifiedPrincipal state in this observation-only API.
    pub fn risk_eligible(&self) -> bool {
        false
    }
}

fn principal_decimal(value: Option<&serde_json::Value>) -> Option<LedgerAmount> {
    let text = value?.as_str()?;
    if text.len() > 128 {
        return None;
    }
    let amount = LedgerAmount::try_from(text.to_owned()).ok()?;
    // A negative field is not silently reinterpreted as an opposite-direction principal flow.
    if amount.raw().trim().parse::<f64>().ok()? < 0.0 {
        return None;
    }
    Some(amount)
}
fn principal_address(value: Option<&serde_json::Value>) -> Option<String> {
    let text = value?.as_str()?;
    (text.len() == 42 && text.starts_with("0x") && text[2..].bytes().all(|b| b.is_ascii_hexdigit()))
        .then(|| text.to_ascii_lowercase())
}
impl LedgerBatch {
    /// Reconstruct first; callers cannot grant eligibility by editing serialized record flags.
    /// Duplicated observations remain duplicated; there is no money total or event consumption.
    pub fn principal_candidates(&self) -> anyhow::Result<Vec<PrincipalCandidate>> {
        self.validate()?;
        anyhow::ensure!(
            self.source == LedgerSource::NonFunding,
            "principal requires non-funding evidence"
        );
        anyhow::ensure!(self.scope.supported(), "principal account mode unsupported");
        anyhow::ensure!(
            self.traversal == LedgerTraversal::QueryComplete,
            "principal batch incomplete"
        );
        anyhow::ensure!(
            self.records.len() <= 2500,
            "principal observation budget exceeded"
        );
        self.records
            .iter()
            .map(|record| {
                use PrincipalCandidateAsset as A;
                use PrincipalCandidateDirection as D;
                use PrincipalCandidateKind as K;
                use PrincipalEvidenceGap as G;
                let delta = record
                    .raw
                    .get("delta")
                    .and_then(|v| v.as_object())
                    .ok_or_else(|| anyhow::anyhow!("principal delta missing"))?;
                let kind = match delta.get("type").and_then(|v| v.as_str()) {
                    Some("deposit") => K::Deposit,
                    Some("withdraw") => K::Withdrawal,
                    Some("internalTransfer" | "subAccountTransfer") => K::AccountTransfer,
                    Some("accountClassTransfer") => K::AccountClassTransfer,
                    Some("spotTransfer") => K::SpotTransfer,
                    Some(
                        "vaultCreate"
                        | "vaultDeposit"
                        | "vaultWithdraw"
                        | "vaultDistribution"
                        | "vaultLeaderCommission",
                    ) => K::Vault,
                    Some("liquidation") => K::Liquidation,
                    Some("rewardsClaim") => K::Rewards,
                    Some("spotGenesis") => K::Genesis,
                    _ => K::Unknown,
                };
                let mut gaps = vec![
                    G::StableIdentityUnproven,
                    G::PreFlowValuationUnproven,
                    G::SettlementUnproven,
                ];
                let mut direction = match kind {
                    K::Deposit => D::Incoming,
                    K::Withdrawal => D::Outgoing,
                    _ => D::Undetermined,
                };
                let mut asset = match kind {
                    K::Deposit | K::Withdrawal | K::AccountTransfer | K::AccountClassTransfer => {
                        A::UsdcLabel
                    }
                    _ => A::Unproven,
                };
                if matches!(kind, K::AccountTransfer | K::SpotTransfer) {
                    let from = principal_address(delta.get("user"));
                    let to = principal_address(delta.get("destination"));
                    match (from, to) {
                        (Some(from), Some(to)) => {
                            let src = from == self.scope.account;
                            let dst = to == self.scope.account;
                            direction = match (src, dst) {
                                (true, false) => D::Outgoing,
                                (false, true) => D::Incoming,
                                (true, true) => D::SameAccount,
                                _ => D::Undetermined,
                            };
                            if !src && !dst {
                                gaps.push(G::AccountScopeMismatch);
                            }
                        }
                        _ => gaps.push(G::EndpointsMissingOrInvalid),
                    }
                }
                if kind == K::AccountClassTransfer {
                    gaps.push(G::AccountBoundaryUnproven);
                    if !delta.get("toPerp").is_some_and(|v| v.is_boolean()) {
                        gaps.push(G::EndpointsMissingOrInvalid);
                    }
                }
                if kind == K::SpotTransfer {
                    asset = match delta.get("token").and_then(|v| v.as_str()) {
                        Some("USDC") => A::UsdcLabel,
                        Some(s) if !s.is_empty() => A::OtherToken,
                        _ => A::Unproven,
                    };
                    gaps.push(G::AssetMappingOrValuationUnproven);
                } else if asset == A::UsdcLabel
                    && ["token", "coin"]
                        .iter()
                        .any(|k| delta.get(*k).is_some_and(|v| v.as_str() != Some("USDC")))
                {
                    asset = A::Unproven;
                    gaps.push(G::AssetMappingOrValuationUnproven);
                }
                let amount_field = if kind == K::SpotTransfer {
                    "amount"
                } else {
                    "usdc"
                };
                let amount = principal_decimal(delta.get(amount_field));
                if amount.is_none() {
                    gaps.push(G::AmountMissingOrInvalid);
                }
                let fee = principal_decimal(delta.get("fee"));
                let fee_required = kind == K::Withdrawal
                    || kind == K::SpotTransfer
                    || delta.get("type").and_then(|v| v.as_str()) == Some("internalTransfer");
                if (fee_required || delta.contains_key("fee")) && fee.is_none() {
                    gaps.push(G::FeeMissingOrInvalid);
                }
                if kind == K::Withdrawal {
                    gaps.push(G::WithdrawalAmountFeeRelationUnproven);
                }
                if matches!(
                    kind,
                    K::Vault | K::Liquidation | K::Rewards | K::Genesis | K::Unknown
                ) {
                    gaps.push(G::NotAnApprovedPrincipalType);
                }
                Ok(PrincipalCandidate {
                    time_ms: record.time_ms,
                    kind,
                    direction,
                    asset,
                    amount,
                    fee,
                    gaps,
                })
            })
            .collect()
    }
}

#[cfg(test)]
mod ledger_amount_tests {
    use super::*;

    #[test]
    fn ledger_amount_missing_is_not_zero_and_signed_text_survives() {
        for raw in ["0", "-0.0005", " 1.25 ", "+2.5"] {
            let amount = LedgerAmount::try_from(raw.to_string()).unwrap();
            assert_eq!(amount.raw(), raw);
            assert_eq!(
                serde_json::from_str::<LedgerAmount>(&serde_json::to_string(&amount).unwrap())
                    .unwrap(),
                amount
            );
        }
        for raw in [
            "",
            " ",
            "NaN",
            "inf",
            "-Infinity",
            "1e309",
            "1.",
            ".1",
            "0x12",
            "--1",
        ] {
            assert!(LedgerAmount::try_from(raw.to_string()).is_err(), "{raw}");
        }
        assert!(serde_json::from_str::<LedgerAmount>("0").is_err());
        let tiny = format!("0.{}1", "0".repeat(400));
        assert!(LedgerAmount::try_from(tiny).is_err());
    }

    fn scope() -> LedgerScope {
        LedgerScope {
            network: "testnet".into(),
            origin: "http://127.0.0.1:12345".into(),
            account: "0x0000000000000000000000000000000000000001".into(),
            abstraction: serde_json::json!("unifiedAccount"),
        }
    }

    fn fill() -> serde_json::Value {
        serde_json::json!({"time":500,"coin":"flx:SMSN","side":"A","px":"100.1","sz":"1.0",
            "oid":1,"tid":10,"fee":"0","feeToken":"USDC"})
    }

    fn batch(source: LedgerSource, items: Vec<serde_json::Value>) -> LedgerBatch {
        LedgerBatch::from_pages(
            scope(),
            source,
            LedgerWindow {
                start_ms: 100,
                end_ms: 1000,
            },
            2000,
            vec![LedgerPage {
                start_ms: 100,
                body: serde_json::to_string(&items).unwrap(),
            }],
            None,
        )
        .unwrap()
    }

    #[test]
    fn ledger_bad_or_missing_evidence_never_grants_cursor() {
        let zero = batch(LedgerSource::FillFees, vec![fill()]);
        assert!(zero.cursor_eligible());
        assert_eq!(zero.records[0].amount.as_ref().unwrap().raw(), "0");
        for field in ["fee", "feeToken", "tid"] {
            let mut raw = fill();
            raw.as_object_mut().unwrap().remove(field);
            let b = batch(LedgerSource::FillFees, vec![raw]);
            assert!(!b.cursor_eligible(), "missing {field}");
            b.validate().unwrap();
        }
        for field in ["coin", "side", "px", "sz", "oid", "time"] {
            let mut raw = fill();
            raw.as_object_mut().unwrap().remove(field);
            let b = batch(LedgerSource::FillFees, vec![fill(), raw]);
            assert!(
                matches!(b.traversal, LedgerTraversal::Incomplete(_)),
                "missing {field}"
            );
            assert!(!b.cursor_eligible());
        }
        for value in [
            serde_json::json!(""),
            serde_json::json!("NaN"),
            serde_json::json!("inf"),
            serde_json::json!(0),
        ] {
            let mut raw = fill();
            raw["fee"] = value;
            let b = batch(LedgerSource::FillFees, vec![raw]);
            assert!(!b.cursor_eligible());
        }
        for time in [99, 1001, -1] {
            let mut raw = fill();
            raw["time"] = serde_json::json!(time);
            assert!(!batch(LedgerSource::FillFees, vec![raw]).cursor_eligible());
        }
        let mut no_fee = fill();
        no_fee["fee"] = serde_json::Value::Null;
        assert!(batch(LedgerSource::FillFees, vec![no_fee]).records[0]
            .amount
            .is_none());
        let mut token = fill();
        token["feeToken"] = serde_json::json!("HYPE");
        let token = batch(LedgerSource::FillFees, vec![token]);
        assert_eq!(token.records[0].currency.as_deref(), Some("HYPE")); // never relabel as USD
    }

    #[test]
    fn ledger_identity_conflicts_and_unknown_deltas_remain_observations() {
        let b = batch(LedgerSource::FillFees, vec![fill(), fill()]);
        assert_eq!(b.records.len(), 1);
        assert!(b.cursor_eligible());
        let mut changed = fill();
        changed["fee"] = serde_json::json!("-0.5");
        let b = batch(LedgerSource::FillFees, vec![fill(), changed]);
        assert!(b.issues.contains(&LedgerIssue::IdentityConflict));
        assert!(!b.cursor_eligible());
        let funding = serde_json::json!({"time":500,"hash":"same-transaction",
            "delta":{"type":"funding","coin":"xyz:SMSN","szi":"-2","usdc":"0.1","fundingRate":"-0.001"}});
        let b = batch(LedgerSource::Funding, vec![funding.clone(), funding]);
        assert_eq!(b.records.len(), 2); // same hash and raw text must not merge two real ledger events
        assert!(b.issues.contains(&LedgerIssue::UnprovenIdentity));
        assert!(!b.cursor_eligible());
        for kind in [
            "deposit",
            "withdraw",
            "internalTransfer",
            "subAccountTransfer",
            "vaultDeposit",
            "brandNewType",
        ] {
            let raw = serde_json::json!({"time":500,"hash":"h","delta":{"type":kind,"usdc":"50","fee":"1"}});
            let b = batch(LedgerSource::NonFunding, vec![raw]);
            assert!(b.issues.contains(&LedgerIssue::UnclassifiedDelta));
            assert!(!b.cursor_eligible());
            assert_eq!(b.records[0].amount.as_ref().unwrap().raw(), "50");
        }
    }

    #[test]
    fn ledger_corruption_truncation_future_and_metadata_forgery_blocked() {
        for body in ["", "{", "{}", "null"] {
            let b = LedgerBatch::from_pages(
                scope(),
                LedgerSource::Funding,
                LedgerWindow {
                    start_ms: 0,
                    end_ms: 1000,
                },
                2000,
                vec![LedgerPage {
                    start_ms: 0,
                    body: body.into(),
                }],
                None,
            )
            .unwrap();
            assert!(!b.cursor_eligible());
            b.validate().unwrap();
        }
        let mut b = batch(LedgerSource::FillFees, vec![fill()]);
        b.records[0].amount = Some(LedgerAmount::try_from("99".to_string()).unwrap());
        assert!(b.validate().is_err());
        let mut b = batch(LedgerSource::FillFees, vec![fill()]);
        b.version = 2;
        assert!(b.validate().is_err());
        assert!(LedgerWindow {
            start_ms: 100,
            end_ms: 99
        }
        .validate(2000)
        .is_err());
        assert!(LedgerWindow {
            start_ms: 0,
            end_ms: 2001
        }
        .validate(2000)
        .is_err());
        let mut pages = Vec::new();
        for page in 0..LedgerBatch::MAX_PAGES {
            let start = 100 + page as i64 * 100;
            let body = serde_json::to_string(
                &(1..=2000)
                    .map(|i| {
                        let mut f = fill();
                        f["tid"] = serde_json::json!(page * 2000 + i);
                        f["time"] = serde_json::json!(start + 100);
                        f
                    })
                    .collect::<Vec<_>>(),
            )
            .unwrap();
            pages.push(LedgerPage {
                start_ms: start,
                body,
            });
        }
        let b = LedgerBatch::from_pages(
            scope(),
            LedgerSource::FillFees,
            LedgerWindow {
                start_ms: 100,
                end_ms: 1000,
            },
            2000,
            pages,
            None,
        )
        .unwrap();
        assert_eq!(b.records.len(), 10000);
        assert!(b.next_page_start_ms.is_none());
        assert!(!b.cursor_eligible());
    }
}

#[cfg(test)]
mod principal_candidate_tests {
    use super::*;
    use serde_json::json;
    fn batch(delta: serde_json::Value) -> LedgerBatch {
        LedgerBatch::from_pages(
            LedgerScope {
                network: "testnet".into(),
                origin: "http://127.0.0.1:1".into(),
                account: "0x0000000000000000000000000000000000000001".into(),
                abstraction: json!("unifiedAccount"),
            },
            LedgerSource::NonFunding,
            LedgerWindow {
                start_ms: 0,
                end_ms: 1000,
            },
            2000,
            vec![LedgerPage {
                start_ms: 0,
                body: json!([{"time":500,"hash":"same-hash","delta":delta}]).to_string(),
            }],
            None,
        )
        .unwrap()
    }
    #[test]
    fn principal_deposit_withdrawal_and_fee_are_only_candidates() {
        for (kind, direction, delta) in [
            (
                PrincipalCandidateKind::Deposit,
                PrincipalCandidateDirection::Incoming,
                json!({"type":"deposit","usdc":"100"}),
            ),
            (
                PrincipalCandidateKind::Withdrawal,
                PrincipalCandidateDirection::Outgoing,
                json!({"type":"withdraw","usdc":"100","fee":"1"}),
            ),
        ] {
            let b = batch(delta);
            let c = b.principal_candidates().unwrap().remove(0);
            assert_eq!(c.kind, kind);
            assert_eq!(c.direction, direction);
            assert_eq!(c.amount.unwrap().raw(), "100");
            assert!(c
                .gaps
                .contains(&PrincipalEvidenceGap::StableIdentityUnproven));
            assert!(c
                .gaps
                .contains(&PrincipalEvidenceGap::PreFlowValuationUnproven));
            assert!(!b.cursor_eligible());
            if kind == PrincipalCandidateKind::Withdrawal {
                assert_eq!(c.fee.unwrap().raw(), "1");
                assert!(c
                    .gaps
                    .contains(&PrincipalEvidenceGap::WithdrawalAmountFeeRelationUnproven));
            }
        }
    }
    #[test]
    fn principal_transfer_endpoints_and_scopes_are_not_owner_aliases() {
        let own = "0x0000000000000000000000000000000000000001";
        let other = "0x0000000000000000000000000000000000000002";
        for kind in ["internalTransfer", "subAccountTransfer"] {
            for (from, to, expected) in [
                (own, other, PrincipalCandidateDirection::Outgoing),
                (other, own, PrincipalCandidateDirection::Incoming),
                (own, own, PrincipalCandidateDirection::SameAccount),
                (other, other, PrincipalCandidateDirection::Undetermined),
            ] {
                let c =
                    batch(json!({"type":kind,"usdc":"50","fee":"0","user":from,"destination":to}))
                        .principal_candidates()
                        .unwrap()
                        .remove(0);
                assert_eq!(c.direction, expected);
                assert!(!c.risk_eligible());
                if from == other && to == other {
                    assert!(c.gaps.contains(&PrincipalEvidenceGap::AccountScopeMismatch));
                }
            }
        }
        for from in [json!("not-an-address"), json!(null), json!(1)] {
            let c=batch(json!({"type":"internalTransfer","usdc":"50","fee":"0","user":from,"destination":own})).principal_candidates().unwrap().remove(0);
            assert!(c
                .gaps
                .contains(&PrincipalEvidenceGap::EndpointsMissingOrInvalid));
            assert_eq!(c.direction, PrincipalCandidateDirection::Undetermined);
        }
    }
    #[test]
    fn principal_non_usdc_vault_rewards_and_unknown_do_not_become_capital() {
        for (kind, delta) in [
            (
                PrincipalCandidateKind::SpotTransfer,
                json!({"type":"spotTransfer","token":"HYPE","amount":"2","usdcValue":"999","fee":"0"}),
            ),
            (
                PrincipalCandidateKind::Vault,
                json!({"type":"vaultWithdraw","requestedUsd":"100","netWithdrawnUsd":"90"}),
            ),
            (
                PrincipalCandidateKind::Liquidation,
                json!({"type":"liquidation","accountValue":"100"}),
            ),
            (
                PrincipalCandidateKind::Rewards,
                json!({"type":"rewardsClaim","amount":"10"}),
            ),
            (
                PrincipalCandidateKind::Genesis,
                json!({"type":"spotGenesis","token":"USDC","amount":"10"}),
            ),
            (
                PrincipalCandidateKind::Unknown,
                json!({"type":"new\nTYPE","usdc":"100"}),
            ),
        ] {
            let c = batch(delta).principal_candidates().unwrap().remove(0);
            assert_eq!(c.kind, kind);
            assert!(!c.risk_eligible());
            if kind == PrincipalCandidateKind::SpotTransfer {
                assert_eq!(c.amount.unwrap().raw(), "2");
                assert_eq!(c.asset, PrincipalCandidateAsset::OtherToken);
                assert!(c
                    .gaps
                    .contains(&PrincipalEvidenceGap::AssetMappingOrValuationUnproven));
            } else {
                assert!(c
                    .gaps
                    .contains(&PrincipalEvidenceGap::NotAnApprovedPrincipalType));
            }
        }
        let c = batch(json!({"type":"deposit","usdc":"20","token":"BTC"}))
            .principal_candidates()
            .unwrap()
            .remove(0);
        assert_eq!(c.asset, PrincipalCandidateAsset::Unproven);
    }
    #[test]
    fn principal_missing_bad_signed_or_numeric_fields_never_grant_eligibility() {
        for value in [
            json!(null),
            json!(-1),
            json!(1),
            json!("NaN"),
            json!("inf"),
            json!("-1"),
            json!("1e3"),
        ] {
            let b = batch(json!({"type":"withdraw","usdc":"100","fee":value}));
            let c = b.principal_candidates().unwrap().remove(0);
            assert!(c.gaps.contains(&PrincipalEvidenceGap::FeeMissingOrInvalid));
            assert!(c.fee.is_none());
            assert!(!c.risk_eligible());
        }
        let c = batch(json!({"type":"deposit"}))
            .principal_candidates()
            .unwrap()
            .remove(0);
        assert!(c.amount.is_none());
        assert!(c
            .gaps
            .contains(&PrincipalEvidenceGap::AmountMissingOrInvalid));
        let b = batch(json!({"type":"deposit","usdc":"-1"}));
        let c = b.principal_candidates().unwrap().remove(0);
        assert!(c.amount.is_none());
        assert!(!c.risk_eligible());
        let c = batch(json!({"type":"accountClassTransfer","usdc":"10","toPerp":"true"}))
            .principal_candidates()
            .unwrap()
            .remove(0);
        assert_eq!(c.direction, PrincipalCandidateDirection::Undetermined);
        assert!(c
            .gaps
            .contains(&PrincipalEvidenceGap::AccountBoundaryUnproven));
    }
    #[test]
    fn principal_duplicate_observations_and_empty_windows_are_not_money_totals() {
        let mut b = batch(json!({"type":"deposit","usdc":"10"}));
        let mut raw: serde_json::Value = serde_json::from_str(&b.pages[0].body).unwrap();
        let item = raw[0].clone();
        raw.as_array_mut().unwrap().push(item);
        b = LedgerBatch::from_pages(
            b.scope.clone(),
            b.source,
            b.window.clone(),
            b.collected_at_ms,
            vec![LedgerPage {
                start_ms: 0,
                body: raw.to_string(),
            }],
            None,
        )
        .unwrap();
        let c = b.principal_candidates().unwrap();
        assert_eq!(c.len(), 2);
        assert!(c.iter().all(|v| !v.risk_eligible()));
        assert!(!b.cursor_eligible());
        let empty = LedgerBatch::from_pages(
            b.scope,
            b.source,
            b.window,
            b.collected_at_ms,
            vec![LedgerPage {
                start_ms: 0,
                body: "[]".into(),
            }],
            None,
        )
        .unwrap();
        assert!(empty.principal_candidates().unwrap().is_empty());
    }
    #[test]
    fn principal_forged_batch_mode_and_incomplete_evidence_are_rejected() {
        let b = batch(json!({"type":"deposit","usdc":"10"}));
        let mut forged = b.clone();
        forged.records[0].event_id = Some("forged".into());
        assert!(forged.principal_candidates().is_err());
        let mut forged = b.clone();
        forged.scope.abstraction = json!("unknown-mode");
        assert!(forged.principal_candidates().is_err());
        let mut forged = b.clone();
        forged.source = LedgerSource::Funding;
        assert!(forged.principal_candidates().is_err());
        let failed = LedgerBatch::from_pages(
            b.scope,
            b.source,
            b.window,
            b.collected_at_ms,
            vec![],
            Some(LedgerFetchFailure::Http(429)),
        )
        .unwrap();
        assert!(failed.principal_candidates().is_err());
    }
}
