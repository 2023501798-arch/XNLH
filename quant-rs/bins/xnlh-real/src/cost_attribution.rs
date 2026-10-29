//! Evidence-only fee attribution. Never a trade result, equity adjustment or risk decision.
use anyhow::{ensure, Result};
use hl_client::models::{LedgerBatch, LedgerScope};
use serde::{Deserialize, Serialize};

pub(crate) const MAX_BATCHES: usize = 128;
pub(crate) const MAX_RECORDS: usize = 2048;
pub(crate) const MAX_CONTEXT_BYTES: usize = 8 * 1024 * 1024;
pub(crate) const MAX_LIFECYCLE_ROWS: usize = 256;

/// Local acknowledgement evidence, persisted with the original lifecycle event.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub(crate) struct OrderOwnership {
    pub scope: LedgerScope,
    pub oid: u64,
    pub cloid: String,
    pub trade_id: String,
    pub symbol: String,
    pub direction: i32,
    pub opening: bool,
}
impl OrderOwnership {
    pub(crate) fn confirmed(
        scope: &LedgerScope,
        oid: u64,
        cloid: &str,
        trade_id: &str,
        symbol: &str,
        direction: i32,
        opening: bool,
    ) -> Option<Self> {
        let proof = Self {
            scope: scope.clone(),
            oid,
            cloid: cloid.into(),
            trade_id: trade_id.into(),
            symbol: hl_client::client::resolve_hl_api_coin(symbol),
            direction,
            opening,
        };
        proof.validate().ok()?;
        Some(proof)
    }
    fn validate(&self) -> Result<()> {
        self.scope.validate()?;
        ensure!(
            self.scope.supported()
                && self.oid > 0
                && !self.trade_id.is_empty()
                && !self.symbol.is_empty()
                && matches!(self.direction, -1 | 1),
            "invalid order ownership"
        );
        let purpose = if self.opening {
            quant_core::OrderPurpose::Entry
        } else {
            quant_core::OrderPurpose::Reduce
        };
        ensure!(
            self.cloid == owned_cloid(&self.trade_id, purpose),
            "order ownership cloid mismatch"
        );
        Ok(())
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub(crate) struct ObservedBatch {
    pub order: i64,
    pub batch: LedgerBatch,
    pub conflicting_ids: Vec<String>,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
pub(crate) struct ExitEvidence {
    pub trade_id: String,
    pub entry_time_ms: i64,
    pub exit_time_ms: i64,
    pub quantity: quant_core::Quantity,
    pub price: quant_core::Price,
    pub direction: i32,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
pub(crate) struct CostInput {
    pub scope: LedgerScope,
    pub lifecycle_id: String,
    pub symbol: String,
    pub direction: i32,
    pub entry_time_ms: i64,
    pub open_quantity: f64,
    pub through_ms: i64,
    pub exits: Vec<ExitEvidence>,
    #[serde(default)]
    pub ownership: Vec<OrderOwnership>,
    pub batches: Vec<ObservedBatch>,
    pub unavailable: Option<String>,
}
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub(crate) struct FeeSlice {
    pub exit_trade_id: String,
    pub quantity: quant_core::Quantity,
    pub opening_fee: f64,
    pub closing_fee: f64,
    pub close_fill_ids: Vec<String>,
}
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "status")]
pub(crate) enum FeeConclusion {
    Unallocated {
        reason: String,
    },
    FeesOnly {
        opened_quantity: f64,
        remaining_quantity: f64,
        opening_fee: f64,
        remaining_opening_fee: f64,
        slices: Vec<FeeSlice>,
        claimed_fill_ids: Vec<String>,
        through_ms: i64,
    },
}

/// A stored fee conclusion is an observation at one revision, never a risk input.
/// These types deliberately have no Deserialize: wire flags cannot grant trust.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub(crate) struct CostHeadIdentity {
    pub scope: LedgerScope,
    pub lifecycle_id: String,
    pub revision: i64,
    pub input_digest: String,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub(crate) enum CostEvidenceMissing {
    TablesAbsent,
    HeadAbsent,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub(crate) enum FundingEvidence {
    NotAttributed,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub(crate) enum SettlementEvidence {
    Unproven,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub(crate) enum CostRiskUse {
    Ineligible,
}
#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(tag = "evidence", content = "details")]
pub(crate) enum CostEvidenceRead {
    Missing(CostEvidenceMissing),
    Unverifiable { reason: String },
    Recorded(Box<CostEvidenceSnapshot>),
}
#[derive(Debug, Clone, PartialEq, Serialize)]
pub(crate) struct CostEvidenceSnapshot {
    identity: CostHeadIdentity,
    fees: FeeConclusion,
    funding: FundingEvidence,
    settlement: SettlementEvidence,
    risk_use: CostRiskUse,
}
impl CostEvidenceSnapshot {
    pub(crate) fn from_record(
        scope: &LedgerScope,
        lifecycle_id: &str,
        revision: i64,
        input_digest: &str,
        payload: &str,
    ) -> Result<Self> {
        scope.validate()?;
        ensure!(scope.supported(), "unsupported cost evidence scope");
        ensure!(
            !lifecycle_id.trim().is_empty() && lifecycle_id.len() <= 256,
            "invalid cost evidence lifecycle"
        );
        ensure!(
            revision > 0
                && input_digest.len() == 64
                && input_digest.bytes().all(|b| b.is_ascii_hexdigit()),
            "invalid cost evidence revision/digest"
        );
        ensure!(
            payload.len() <= MAX_CONTEXT_BYTES,
            "oversized cost evidence payload"
        );
        let value: serde_json::Value = serde_json::from_str(payload)?;
        let keys: &[&str] = match value.get("status").and_then(|x| x.as_str()) {
            Some("Unallocated") => &["status", "reason"],
            Some("FeesOnly") => &[
                "status",
                "opened_quantity",
                "remaining_quantity",
                "opening_fee",
                "remaining_opening_fee",
                "slices",
                "claimed_fill_ids",
                "through_ms",
            ],
            _ => anyhow::bail!("unknown cost evidence status/version"),
        };
        exact_cost_fields(&value, keys)?;
        if let Some(slices) = value.get("slices").and_then(|x| x.as_array()) {
            for slice in slices {
                exact_cost_fields(
                    slice,
                    &[
                        "exit_trade_id",
                        "quantity",
                        "opening_fee",
                        "closing_fee",
                        "close_fill_ids",
                    ],
                )?;
            }
        }
        // Parse the original text too: Value alone would silently discard duplicate JSON keys.
        let fees: FeeConclusion = serde_json::from_str(payload)?;
        validate_stored_fees(&fees)?;
        Ok(Self {
            identity: CostHeadIdentity {
                scope: scope.clone(),
                lifecycle_id: lifecycle_id.to_owned(),
                revision,
                input_digest: input_digest.to_owned(),
            },
            fees,
            funding: FundingEvidence::NotAttributed,
            settlement: SettlementEvidence::Unproven,
            risk_use: CostRiskUse::Ineligible,
        })
    }
    pub(crate) fn identity(&self) -> &CostHeadIdentity {
        &self.identity
    }
    pub(crate) fn fees(&self) -> &FeeConclusion {
        &self.fees
    }
    pub(crate) fn funding(&self) -> FundingEvidence {
        self.funding
    }
    pub(crate) fn settlement(&self) -> SettlementEvidence {
        self.settlement
    }
    pub(crate) fn risk_use(&self) -> CostRiskUse {
        self.risk_use
    }
    pub(crate) fn limits_summary(&self) -> &'static str {
        let (FundingEvidence::NotAttributed, SettlementEvidence::Unproven, CostRiskUse::Ineligible) =
            (self.funding(), self.settlement(), self.risk_use());
        "funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged"
    }
}
/// Read-only contrast, never a new risk input or a claim that funding is settled.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub(crate) struct DecisionFeeComparison {
    pub exit_trade_id: String,
    pub decided_at_utc: String,
    pub parameter_hash: String,
    pub risk_audit_version: u32,
    pub decision_cost_basis: crate::db::RiskCostInput,
    pub quantity: quant_core::Quantity,
    pub gross_pnl: crate::db::RiskAuditAmount,
    pub decision_fee: crate::db::RiskAuditAmount,
    pub decision_net: crate::db::RiskAuditAmount,
    pub allocated_opening_fee: crate::db::RiskAuditAmount,
    pub allocated_closing_fee: crate::db::RiskAuditAmount,
    pub fee_adjusted_pnl_excluding_funding: crate::db::RiskAuditAmount,
    pub difference_from_decision: crate::db::RiskAuditAmount,
    pub loss_sign_changed: bool,
    pub transition: crate::db::RiskTransition,
    pub commit_mode: crate::db::RiskCommitMode,
    pub decision_mode: ComparisonDecisionMode,
    pub risk_store_matched_at_decision: bool,
    pub funding: FundingEvidence,
    pub settlement: SettlementEvidence,
    pub risk_use: CostRiskUse,
}
#[derive(Debug, Clone, PartialEq, Serialize)]
pub(crate) enum ComparisonDecisionMode {
    Immediate,
    ExecutionTailReplay {
        anchor_row: i64,
        before_rows: usize,
        after_rows: usize,
    },
}
#[derive(Debug, Clone, PartialEq, Serialize)]
pub(crate) enum DecisionFeeComparisonItem {
    Unavailable {
        exit_trade_id: String,
        reason: String,
    },
    Compared(Box<DecisionFeeComparison>),
}
#[derive(Debug, Clone, PartialEq, Serialize)]
pub(crate) enum RiskFeeComparisonRead {
    Unavailable {
        reason: String,
    },
    Recorded {
        identity: CostHeadIdentity,
        items: Vec<DecisionFeeComparisonItem>,
    },
}
impl RiskFeeComparisonRead {
    pub(crate) fn unavailable(error: impl std::fmt::Display) -> Self {
        Self::Unavailable {
            reason: error.to_string().chars().take(512).collect(),
        }
    }
}
/// Bind the immutable conclusion to the exact evaluated input before reading decisions.
/// The input is the existing collector's work, not a new HTTP request or guessed journal.
pub(crate) struct FeeComparisonContext<'a> {
    input: &'a CostInput,
    snapshot: &'a CostEvidenceSnapshot,
    opening_price: quant_core::Price,
}
impl<'a> FeeComparisonContext<'a> {
    pub(crate) fn new(input: &'a CostInput, snapshot: &'a CostEvidenceSnapshot) -> Result<Self> {
        use sha2::Digest;
        ensure!(
            input.scope == snapshot.identity.scope
                && input.lifecycle_id == snapshot.identity.lifecycle_id,
            "comparison account/lifecycle mismatch"
        );
        let digest = format!("{:x}", sha2::Sha256::digest(serde_json::to_vec(input)?));
        ensure!(
            digest == snapshot.identity.input_digest,
            "comparison input/head digest mismatch"
        );
        let computed = evaluate_checked(input)?;
        ensure!(
            computed == snapshot.fees,
            "comparison conclusion does not match evaluated input"
        );
        let FeeConclusion::FeesOnly {
            slices,
            claimed_fill_ids,
            ..
        } = &snapshot.fees
        else {
            anyhow::bail!("costs unallocated")
        };
        // Reuse the canonical claimed fill identities, excluding all closing slices.
        // This extra arithmetic cannot change the existing fee conclusion on failure.
        let closing: std::collections::HashSet<_> = slices
            .iter()
            .flat_map(|s| s.close_fill_ids.iter())
            .collect();
        let mut seen = std::collections::HashSet::new();
        let mut quantity = 0.;
        let mut notional = 0.;
        for batch in &input.batches {
            if batch.batch.source != hl_client::models::LedgerSource::FillFees {
                continue;
            }
            for record in &batch.batch.records {
                let Some(id) = &record.event_id else {
                    continue;
                };
                if closing.contains(id) || !claimed_fill_ids.contains(id) || !seen.insert(id) {
                    continue;
                }
                let qty = decimal(&record.raw, "sz")?;
                quantity = finite(quantity + qty)?;
                notional = finite(notional + product(qty, decimal(&record.raw, "px")?)?)?;
            }
        }
        ensure!(
            near(quantity, input.open_quantity),
            "comparison opening quantity mismatch"
        );
        let opening_price = quant_core::Price::new(finite(notional / quantity)?)
            .ok_or_else(|| anyhow::anyhow!("comparison opening price invalid"))?;
        Ok(Self {
            input,
            snapshot,
            opening_price,
        })
    }
    pub(crate) fn slices(&self) -> &[FeeSlice] {
        match &self.snapshot.fees {
            FeeConclusion::FeesOnly { slices, .. } => slices,
            FeeConclusion::Unallocated { .. } => &[],
        }
    }
    pub(crate) fn compare(
        &self,
        audit: &crate::db::RiskDecisionAudit,
    ) -> Result<DecisionFeeComparison> {
        use crate::db::{
            RiskAuditAmount, RiskAuditScope, RiskDecisionMode, RiskStateWrite,
            RiskStoreObservation, RiskTradeBinding,
        };
        audit.validate()?;
        ensure!(
            matches!(&audit.scope, RiskAuditScope::Bound(scope) if scope == &self.input.scope),
            "comparison decision account unbound or mismatched"
        );
        ensure!(
            audit.trade_binding == RiskTradeBinding::Matched,
            "comparison original trade binding unavailable"
        );
        ensure!(
            hl_client::client::resolve_hl_api_coin(&audit.trade.symbol)
                == hl_client::client::resolve_hl_api_coin(&self.input.symbol),
            "comparison DEX symbol mismatch"
        );
        let direction = if audit.trade.direction == "LONG" {
            1
        } else {
            -1
        };
        ensure!(
            direction == self.input.direction,
            "comparison direction mismatch"
        );
        let slice = self
            .slices()
            .iter()
            .find(|s| s.exit_trade_id == audit.trade.trade_id)
            .ok_or_else(|| anyhow::anyhow!("comparison exit absent from fee slices"))?;
        let exit = self
            .input
            .exits
            .iter()
            .find(|e| e.trade_id == slice.exit_trade_id)
            .ok_or_else(|| anyhow::anyhow!("comparison exit evidence absent"))?;
        ensure!(
            near(audit.quantity.as_f64(), slice.quantity.as_f64())
                && near(audit.quantity.as_f64(), exit.quantity.as_f64())
                && near(audit.trade.entry_price, self.opening_price.as_f64())
                && near(audit.trade.exit_price, exit.price.as_f64())
                && timestamp_ms(&audit.trade.entry_time)? / 1000 == self.input.entry_time_ms / 1000
                && timestamp_ms(&audit.trade.exit_time)? / 1000 == exit.exit_time_ms / 1000,
            "comparison execution quantity/price/time mismatch"
        );
        if let RiskStateWrite::MemoryOnly { error } = &audit.transition.write {
            ensure!(
                error.len() <= 2048,
                "oversized comparison persistence diagnostic"
            );
        }
        let gross = f64::from(audit.gross_pnl);
        let fee = finite(slice.opening_fee + slice.closing_fee)?;
        let adjusted = finite(gross - fee)?;
        let difference = finite(adjusted - audit.trade.pnl)?;
        let decision_mode = match &audit.mode {
            RiskDecisionMode::Immediate => ComparisonDecisionMode::Immediate,
            RiskDecisionMode::ExecutionTailReplay {
                anchor_row,
                before,
                after,
                ..
            } => ComparisonDecisionMode::ExecutionTailReplay {
                anchor_row: *anchor_row,
                before_rows: before.len(),
                after_rows: after.len(),
            },
        };
        Ok(DecisionFeeComparison {
            exit_trade_id: audit.trade.trade_id.clone(),
            decided_at_utc: audit.decided_at.format("%Y-%m-%d %H:%M:%S").to_string(),
            parameter_hash: audit.parameter_hash.clone(),
            risk_audit_version: audit.version,
            decision_cost_basis: audit.cost_input,
            quantity: audit.quantity,
            gross_pnl: audit.gross_pnl,
            decision_fee: RiskAuditAmount::try_from(audit.trade.fee_total)?,
            decision_net: RiskAuditAmount::try_from(audit.trade.pnl)?,
            allocated_opening_fee: RiskAuditAmount::try_from(slice.opening_fee)?,
            allocated_closing_fee: RiskAuditAmount::try_from(slice.closing_fee)?,
            fee_adjusted_pnl_excluding_funding: RiskAuditAmount::try_from(adjusted)?,
            difference_from_decision: RiskAuditAmount::try_from(difference)?,
            loss_sign_changed: (adjusted < 0.) != (audit.trade.pnl < 0.),
            transition: audit.transition.clone(),
            commit_mode: audit.commit_mode.clone(),
            decision_mode,
            risk_store_matched_at_decision: audit.risk_store == RiskStoreObservation::Matched,
            funding: FundingEvidence::NotAttributed,
            settlement: SettlementEvidence::Unproven,
            risk_use: CostRiskUse::Ineligible,
        })
    }
}
pub(crate) fn risk_fee_comparison_summary(value: &RiskFeeComparisonRead) -> String {
    match value {
        RiskFeeComparisonRead::Unavailable { reason } => {
            format!(
                "risk comparison unavailable: {}",
                serde_json::to_string(reason)
                    .unwrap_or_else(|e| format!("diagnostic serialization failed: {e}"))
            )
        }
        RiskFeeComparisonRead::Recorded { identity, items } => {
            let compared = items
                .iter()
                .filter(|v| matches!(v, DecisionFeeComparisonItem::Compared(_)))
                .count();
            let sign_changes = items
                .iter()
                .filter(
                    |v| matches!(v, DecisionFeeComparisonItem::Compared(c) if c.loss_sign_changed),
                )
                .count();
            let example = items
                .iter()
                .find(
                    |v| matches!(v, DecisionFeeComparisonItem::Compared(c) if c.loss_sign_changed),
                )
                .or_else(|| {
                    items
                        .iter()
                        .find(|v| matches!(v, DecisionFeeComparisonItem::Compared(_)))
                })
                .or_else(|| items.first());
            let example = match example {
                Some(value) => serde_json::to_string(value)
                    .unwrap_or_else(|_| "comparison serialization unavailable".into()),
                None => "no confirmed exit slices (not verified zero cost)".into(),
            };
            format!("risk comparison lifecycle={} revision={} input_digest={} compared={} unavailable={} loss_sign_changes={} example={}",
                serde_json::to_string(&identity.lifecycle_id).unwrap_or_else(|e|format!("identity serialization failed: {e}")), identity.revision, identity.input_digest, compared,
                items.len() - compared, sign_changes, example.chars().take(4096).collect::<String>())
        }
    }
}

fn exact_cost_fields(value: &serde_json::Value, fields: &[&str]) -> Result<()> {
    let object = value
        .as_object()
        .ok_or_else(|| anyhow::anyhow!("cost evidence is not an object"))?;
    ensure!(
        object.len() == fields.len() && object.keys().all(|k| fields.contains(&k.as_str())),
        "unknown/missing cost evidence fields"
    );
    Ok(())
}
fn validate_stored_fees(fees: &FeeConclusion) -> Result<()> {
    use std::collections::HashSet;
    let (
        opened_quantity,
        remaining_quantity,
        opening_fee,
        remaining_opening_fee,
        slices,
        claimed_fill_ids,
        through_ms,
    ) = match fees {
        FeeConclusion::Unallocated { reason } => {
            ensure!(
                !reason.trim().is_empty() && reason.len() <= 2048 && reason.chars().count() <= 512,
                "invalid unallocated reason"
            );
            return Ok(());
        }
        FeeConclusion::FeesOnly {
            opened_quantity,
            remaining_quantity,
            opening_fee,
            remaining_opening_fee,
            slices,
            claimed_fill_ids,
            through_ms,
        } => (
            opened_quantity,
            remaining_quantity,
            opening_fee,
            remaining_opening_fee,
            slices,
            claimed_fill_ids,
            through_ms,
        ),
    };
    ensure!(
        opened_quantity.is_finite()
            && *opened_quantity > 0.
            && remaining_quantity.is_finite()
            && *remaining_quantity >= 0.
            && remaining_quantity <= opened_quantity
            && *through_ms >= 0
            && chrono::DateTime::from_timestamp_millis(*through_ms).is_some(),
        "invalid stored cost quantity/time"
    );
    finite(*opening_fee)?;
    finite(*remaining_opening_fee)?;
    ensure!(
        slices.len() <= MAX_LIFECYCLE_ROWS
            && !claimed_fill_ids.is_empty()
            && claimed_fill_ids.len() <= MAX_RECORDS,
        "invalid stored cost evidence limits"
    );
    let mut claimed = HashSet::new();
    for id in claimed_fill_ids {
        ensure!(
            id.len() <= 64
                && id
                    .strip_prefix("tid:")
                    .and_then(|x| x.parse::<u64>().ok())
                    .is_some_and(|x| x > 0 && id == &format!("tid:{x}"))
                && claimed.insert(id),
            "invalid/duplicate claimed fill identity"
        );
    }
    let mut exits = HashSet::new();
    let mut closed = HashSet::new();
    let mut quantity = *remaining_quantity;
    let mut fee = *remaining_opening_fee;
    let mut scale = remaining_opening_fee.abs();
    for slice in slices {
        ensure!(
            !slice.exit_trade_id.trim().is_empty()
                && slice.exit_trade_id.len() <= 256
                && exits.insert(&slice.exit_trade_id),
            "invalid/duplicate fee slice identity"
        );
        ensure!(
            slice.quantity.as_f64() > 0. && slice.quantity.as_f64().is_finite(),
            "invalid stored fee slice quantity"
        );
        finite(slice.opening_fee)?;
        finite(slice.closing_fee)?;
        ensure!(
            !slice.close_fill_ids.is_empty() && slice.close_fill_ids.len() <= MAX_RECORDS,
            "missing/oversized fee slice fills"
        );
        for id in &slice.close_fill_ids {
            ensure!(
                claimed.contains(id) && closed.insert(id),
                "unclaimed/duplicate closing fill identity"
            );
        }
        quantity = finite(quantity + slice.quantity.as_f64())?;
        fee = finite(fee + slice.opening_fee)?;
        scale = finite(scale + slice.opening_fee.abs())?;
    }
    ensure!(
        near(quantity, *opened_quantity)
            && near_scaled(fee, *opening_fee, scale.max(opening_fee.abs())),
        "stored cost shares do not conserve quantity/fee"
    );
    ensure!(
        *remaining_quantity != 0. || *remaining_opening_fee == 0.,
        "closed lifecycle retains opening fee"
    );
    Ok(())
}

pub(crate) fn evaluate(input: &CostInput) -> FeeConclusion {
    match evaluate_checked(input) {
        Ok(conclusion) => conclusion,
        Err(error) => FeeConclusion::Unallocated {
            reason: error.to_string().chars().take(512).collect(),
        },
    }
}
fn finite(value: f64) -> Result<f64> {
    ensure!(value.is_finite(), "non-finite fee arithmetic");
    Ok(value)
}
fn near(a: f64, b: f64) -> bool {
    near_scaled(a, b, a.abs().max(b.abs()))
}
fn near_scaled(a: f64, b: f64, scale: f64) -> bool {
    a == b || (a - b).abs() <= scale.abs() * 1e-12
}
fn product(a: f64, b: f64) -> Result<f64> {
    let value = finite(a * b)?;
    ensure!(
        value != 0. || a == 0. || b == 0.,
        "nonzero cost product underflow"
    );
    Ok(value)
}
fn decimal(raw: &serde_json::Value, key: &str) -> Result<f64> {
    let amount: hl_client::models::LedgerAmount = serde_json::from_value(
        raw.get(key)
            .cloned()
            .ok_or_else(|| anyhow::anyhow!("missing {key}"))?,
    )?;
    finite(amount.raw().trim().parse()?)
}
fn owned_cloid(id: &str, purpose: quant_core::OrderPurpose) -> String {
    quant_core::ClientOrderId::derive(&quant_core::TradeId::new(id), purpose, 1).to_hex()
}
fn covered(input: &CostInput, start: i64, end: i64) -> Result<()> {
    use hl_client::models::LedgerSource;
    ensure!(end >= start, "negative cost coverage");
    let stop = end
        .checked_add(1)
        .ok_or_else(|| anyhow::anyhow!("coverage overflow"))?;
    let mut edges = vec![start, stop];
    for b in &input.batches {
        if b.batch.source != LedgerSource::FillFees {
            continue;
        }
        edges.push(b.batch.window.start_ms.clamp(start, stop));
        edges.push(b.batch.window.end_ms.saturating_add(1).clamp(start, stop));
    }
    edges.sort_unstable();
    edges.dedup();
    for edge in edges.into_iter().filter(|x| *x < stop) {
        let latest = input
            .batches
            .iter()
            .filter(|b| {
                b.batch.source == LedgerSource::FillFees
                    && b.batch.window.start_ms <= edge
                    && edge <= b.batch.window.end_ms
            })
            .max_by_key(|b| b.order)
            .ok_or_else(|| anyhow::anyhow!("missing fee query coverage"))?;
        ensure!(
            latest.batch.cursor_eligible(),
            "latest fee query is incomplete or has unknown costs"
        );
    }
    Ok(())
}
fn evaluate_checked(input: &CostInput) -> Result<FeeConclusion> {
    use hl_client::models::LedgerSource;
    use quant_core::OrderPurpose;
    use std::collections::{BTreeMap, HashMap, HashSet};
    if let Some(reason) = &input.unavailable {
        anyhow::bail!("context unavailable: {reason}");
    }
    input.scope.validate()?;
    ensure!(input.scope.supported(), "unsupported cost account");
    ensure!(
        !input.lifecycle_id.is_empty() && !input.symbol.is_empty(),
        "missing lifecycle identity"
    );
    ensure!(
        matches!(input.direction, -1 | 1)
            && input.open_quantity.is_finite()
            && input.open_quantity > 0.
            && input.entry_time_ms >= 0
            && input.through_ms >= input.entry_time_ms,
        "invalid lifecycle quantity/time"
    );
    ensure!(
        input.batches.len() <= MAX_BATCHES && input.exits.len() <= MAX_LIFECYCLE_ROWS,
        "cost input limit"
    );
    let entry_cloid = owned_cloid(&input.lifecycle_id, OrderPurpose::Entry);
    let logical_wire = hl_client::client::resolve_hl_api_coin(&input.symbol);
    // Confirmed SDK ownership carries the exact native spelling. Do not guess it from
    // an uppercase display/internal symbol; ledger coin matching below remains exact.
    let wire = if let Some(proof) = input.ownership.first() {
        ensure!(
            hl_client::client::from_hl_api_coin(&proof.symbol)
                == hl_client::client::from_hl_api_coin(&logical_wire),
            "native ownership does not match lifecycle instrument"
        );
        proof.symbol.clone()
    } else {
        logical_wire
    };
    ensure!(
        input.ownership.len() <= MAX_LIFECYCLE_ROWS,
        "order ownership limit"
    );
    let mut oid_map = HashMap::new();
    for proof in &input.ownership {
        proof.validate()?;
        ensure!(
            proof.scope == input.scope
                && proof.symbol == wire
                && proof.direction == input.direction,
            "order ownership scope/symbol/direction mismatch"
        );
        ensure!(
            if proof.opening {
                proof.trade_id == input.lifecycle_id
            } else {
                input.exits.iter().any(|e| e.trade_id == proof.trade_id)
            },
            "order ownership lifecycle mismatch"
        );
        if let Some(old) = oid_map.insert(proof.oid, proof) {
            ensure!(old == proof, "conflicting order ownership");
        }
    }
    let mut cloid_oids = HashMap::new();
    for proof in &input.ownership {
        if let Some(oid) = cloid_oids.insert(&proof.cloid, proof.oid) {
            ensure!(
                oid == proof.oid,
                "one client order has conflicting exchange order identities"
            );
        }
    }
    let execution_cloid = |raw: &serde_json::Value| -> Result<String> {
        let binding = raw
            .get("oid")
            .and_then(|v| v.as_u64())
            .and_then(|oid| oid_map.get(&oid));
        let reported = match raw.get("cloid") {
            None | Some(serde_json::Value::Null) => None,
            Some(v) => Some(
                v.as_str()
                    .ok_or_else(|| anyhow::anyhow!("invalid execution cloid"))?,
            ),
        };
        if let Some(proof) = binding {
            ensure!(
                reported.is_none() || reported == Some(proof.cloid.as_str()),
                "execution oid/cloid conflict"
            );
            return Ok(proof.cloid.clone());
        }
        let cloid =
            reported.ok_or_else(|| anyhow::anyhow!("unowned/manual execution in lifecycle"))?;
        quant_core::ClientOrderId::from_hex(cloid).map_err(anyhow::Error::msg)?;
        // A known cloid cannot contradict a persisted oid for that order.
        ensure!(
            !input.ownership.iter().any(|p| p.cloid == cloid),
            "execution oid missing or conflicts with ownership"
        );
        Ok(cloid.into())
    };
    let mut records = BTreeMap::new();
    let mut bytes = 0usize;
    let mut orders = HashSet::new();
    for b in &input.batches {
        bytes = bytes
            .checked_add(serde_json::to_vec(b)?.len())
            .ok_or_else(|| anyhow::anyhow!("cost input size overflow"))?;
        ensure!(
            bytes <= MAX_CONTEXT_BYTES && orders.insert(b.order),
            "oversized or duplicate batch ordering"
        );
        ensure!(
            b.batch.scope == input.scope,
            "mixed account scope in cost input"
        );
        b.batch.validate()?;
        if b.batch.source != LedgerSource::FillFees {
            continue;
        }
        if b.batch.window.start_ms <= input.through_ms
            && b.batch.window.end_ms >= input.entry_time_ms
        {
            ensure!(
                b.conflicting_ids.is_empty(),
                "fee identity conflict or previously seen event missing"
            );
        }
        for record in &b.batch.records {
            if record.coin.as_deref() != Some(wire.as_str())
                || record.time_ms < input.entry_time_ms
                || record.time_ms > input.through_ms
            {
                continue;
            }
            let id = record
                .event_id
                .as_ref()
                .ok_or_else(|| anyhow::anyhow!("fill has no stable tid"))?;
            if let Some(previous) = records.insert(id.clone(), record) {
                ensure!(previous == record, "conflicting fee fill identity");
            }
            ensure!(records.len() <= MAX_RECORDS, "cost fill count limit");
        }
    }
    let mut records: Vec<_> = records.into_iter().collect();
    records.sort_by_key(|(_, record)| record.time_ms);
    let first = records
        .iter()
        .position(|(_, r)| execution_cloid(&r.raw).ok().as_deref() == Some(entry_cloid.as_str()))
        .ok_or_else(|| anyhow::anyhow!("owned opening execution absent"))?;
    ensure!(
        first == 0 || records[first - 1].1.time_ms != records[first].1.time_ms,
        "ambiguous opening millisecond boundary"
    );
    let mut exit_map = HashMap::new();
    for exit in &input.exits {
        ensure!(
            exit.direction == input.direction
                && exit.entry_time_ms / 1000 == input.entry_time_ms / 1000
                && exit.quantity.as_f64().is_finite()
                && exit.quantity.as_f64() > 0.
                && exit.price.as_f64().is_finite()
                && exit.price.as_f64() > 0.
                && exit.exit_time_ms >= input.entry_time_ms,
            "invalid or ambiguous exit evidence"
        );
        let id = owned_cloid(&exit.trade_id, OrderPurpose::Reduce);
        ensure!(
            exit_map.insert(id, exit).is_none(),
            "duplicate exit identity"
        );
    }
    let mut opened = 0.;
    let mut remaining = 0.;
    let mut opening_fee = 0.;
    let mut claims = Vec::new();
    let mut closes: BTreeMap<String, (f64, f64, f64, Vec<String>)> = BTreeMap::new();
    let mut closed_started = false;
    // Full-close short-circuit must not hide another execution at the same millisecond.
    let mut times = HashMap::new();
    for (_, record) in &records {
        *times.entry(record.time_ms).or_insert(0usize) += 1;
    }
    let mut previous_time = None;
    let mut end = input.through_ms;
    for (id, record) in records.into_iter().skip(first) {
        ensure!(
            previous_time != Some(record.time_ms) && times.get(&record.time_ms) == Some(&1),
            "ambiguous same-millisecond fill ordering"
        );
        previous_time = Some(record.time_ms);
        ensure!(
            record.issues.is_empty() && record.currency.as_deref() == Some("USDC"),
            "unknown fee or non-USDC currency"
        );
        let raw = &record.raw;
        let cloid = execution_cloid(raw)?;
        let qty = decimal(raw, "sz")?;
        let px = decimal(raw, "px")?;
        let start = decimal(raw, "startPosition")?;
        let fee = record
            .amount
            .as_ref()
            .ok_or_else(|| anyhow::anyhow!("missing execution fee"))?;
        let fee = finite(fee.raw().trim().parse()?)?;
        ensure!(
            qty > 0. && px > 0. && near(start, remaining * f64::from(input.direction)),
            "position flow/quantity mismatch"
        );
        let dir = raw
            .get("dir")
            .and_then(|v| v.as_str())
            .ok_or_else(|| anyhow::anyhow!("missing execution direction"))?;
        let open_dir = if input.direction == 1 {
            "Open Long"
        } else {
            "Open Short"
        };
        let close_dir = if input.direction == 1 {
            "Close Long"
        } else {
            "Close Short"
        };
        let side = raw.get("side").and_then(|v| v.as_str());
        if cloid == entry_cloid {
            ensure!(
                dir == open_dir
                    && side == Some(if input.direction == 1 { "B" } else { "A" })
                    && !closed_started,
                "reversed or late scale-in lifecycle"
            );
            opened = finite(opened + qty)?;
            remaining = finite(remaining + qty)?;
            opening_fee = finite(opening_fee + fee)?;
            ensure!(
                opened <= input.open_quantity || near(opened, input.open_quantity),
                "opening execution exceeds committed quantity"
            );
        } else {
            closed_started = true;
            let exit = exit_map.get(&cloid).ok_or_else(|| {
                anyhow::anyhow!("closing execution lacks unique engine order/quantity evidence")
            })?;
            ensure!(
                dir == close_dir
                    && side == Some(if input.direction == 1 { "A" } else { "B" })
                    && (qty <= remaining || near(qty, remaining))
                    && record.time_ms >= exit.exit_time_ms,
                "invalid closing side, time or over-consumption"
            );
            let row = closes
                .entry(exit.trade_id.clone())
                .or_insert((0., 0., 0., vec![]));
            row.0 = finite(row.0 + qty)?;
            row.1 = finite(row.1 + product(qty, px)?)?;
            row.2 = finite(row.2 + fee)?;
            row.3.push(id.clone());
            remaining = finite(remaining - qty)?;
            if near_scaled(remaining, 0., opened) {
                remaining = 0.;
                end = record.time_ms;
                claims.push(id);
                break;
            }
        }
        claims.push(id);
    }
    ensure!(
        near(opened, input.open_quantity),
        "missing or uncommitted opening fills"
    );
    covered(input, input.entry_time_ms, end)?;
    let mut slices = Vec::new();
    let mut allocated = 0.;
    let mut closed_quantity = 0.;
    for exit in &input.exits {
        if exit.exit_time_ms > end {
            ensure!(
                remaining != 0. || exit.exit_time_ms > input.through_ms,
                "additional persisted exit after proven flat"
            );
            continue;
        }
        let (qty, notional, fee, ids) = closes
            .remove(&exit.trade_id)
            .ok_or_else(|| anyhow::anyhow!("exit quantity evidence has no matched fills"))?;
        ensure!(
            near(qty, exit.quantity.as_f64()) && near(notional / qty, exit.price.as_f64()),
            "closing fills contradict persisted exit"
        );
        let fraction = finite(qty / opened)?;
        ensure!(fraction > 0., "opening fee fraction underflow");
        let share = product(opening_fee, fraction)?;
        allocated = finite(allocated + share)?;
        closed_quantity = finite(closed_quantity + qty)?;
        slices.push(FeeSlice {
            exit_trade_id: exit.trade_id.clone(),
            quantity: quant_core::Quantity::new(qty)
                .ok_or_else(|| anyhow::anyhow!("invalid allocated quantity"))?,
            opening_fee: share,
            closing_fee: fee,
            close_fill_ids: ids,
        });
    }
    ensure!(
        closes.is_empty() && near(closed_quantity + remaining, opened),
        "unmatched closing fills or fee quantity not conserved"
    );
    let reserve = finite(opening_fee - allocated)?;
    ensure!(
        remaining != 0. || near_scaled(reserve, 0., opening_fee),
        "opening fee not conserved after full close"
    );
    Ok(FeeConclusion::FeesOnly {
        opened_quantity: opened,
        remaining_quantity: remaining,
        opening_fee,
        remaining_opening_fee: if remaining == 0. { 0. } else { reserve },
        slices,
        claimed_fill_ids: claims,
        through_ms: end,
    })
}

pub(crate) fn timestamp_ms(text: &str) -> Result<i64> {
    if let Ok(t) = chrono::DateTime::parse_from_rfc3339(text) {
        ensure!(t.offset().local_minus_utc() == 0, "non-UTC cost timestamp");
        return Ok(t.timestamp_millis());
    }
    let t = chrono::DateTime::parse_from_str(&format!("{text} +0000"), "%Y-%m-%d %H:%M:%S %z")?;
    ensure!(
        t.format("%Y-%m-%d %H:%M:%S").to_string() == text,
        "noncanonical UTC cost timestamp"
    );
    Ok(t.timestamp_millis())
}
#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use hl_client::models::{LedgerPage, LedgerSource, LedgerWindow};
    use quant_core::{ClientOrderId, OrderPurpose, TradeId};
    use serde_json::{json, Value};

    pub(crate) fn cloid(id: &str, purpose: OrderPurpose) -> String {
        ClientOrderId::derive(&TradeId::new(id), purpose, 1).to_hex()
    }
    pub(crate) fn input() -> CostInput {
        let scope = LedgerScope {
            network: "testnet".into(),
            origin: "http://127.0.0.1:1".into(),
            account: "0x0000000000000000000000000000000000000001".into(),
            abstraction: json!("unifiedAccount"),
        };
        CostInput {
            scope,
            lifecycle_id: "TRD_OPEN".into(),
            symbol: "CRWV".into(),
            direction: 1,
            entry_time_ms: 1000,
            open_quantity: 2.,
            through_ms: 9000,
            exits: vec![],
            ownership: vec![],
            batches: vec![],
            unavailable: None,
        }
    }
    pub(crate) fn fill(
        tid: u64,
        time: i64,
        qty: &str,
        start: &str,
        dir: &str,
        id: &str,
        fee: &str,
    ) -> Value {
        json!({"coin":"xyz:CRWV","side":if dir=="Open Long"{"B"}else{"A"},"px":"100","sz":qty,"startPosition":start,"dir":dir,"oid":tid+100,"tid":tid,"time":time,"fee":fee,"feeToken":"USDC","builderFee":"99","cloid":cloid(id,if dir=="Open Long"{OrderPurpose::Entry}else{OrderPurpose::Reduce})})
    }
    pub(crate) fn batch(i: &CostInput, items: Vec<Value>, order: i64) -> ObservedBatch {
        ObservedBatch {
            order,
            batch: LedgerBatch::from_pages(
                i.scope.clone(),
                LedgerSource::FillFees,
                LedgerWindow {
                    start_ms: 1000,
                    end_ms: 9000,
                },
                10000,
                vec![LedgerPage {
                    start_ms: 1000,
                    body: serde_json::to_string(&items).unwrap(),
                }],
                None,
            )
            .unwrap(),
            conflicting_ids: vec![],
        }
    }
    pub(crate) fn complete() -> CostInput {
        let mut i = input();
        i.exits = vec![
            ExitEvidence {
                trade_id: "TRD_CLOSE1".into(),
                entry_time_ms: 1000,
                exit_time_ms: 4000,
                quantity: quant_core::Quantity::new(0.5).unwrap(),
                price: quant_core::Price::new(100.).unwrap(),
                direction: 1,
            },
            ExitEvidence {
                trade_id: "TRD_CLOSE2".into(),
                entry_time_ms: 1000,
                exit_time_ms: 6000,
                quantity: quant_core::Quantity::new(1.5).unwrap(),
                price: quant_core::Price::new(100.).unwrap(),
                direction: 1,
            },
        ];
        i.batches = vec![batch(
            &i,
            vec![
                fill(1, 2000, "2", "0", "Open Long", "TRD_OPEN", "0.20"),
                fill(2, 4000, "0.5", "2", "Close Long", "TRD_CLOSE1", "0.03"),
                fill(3, 6000, "1.5", "1.5", "Close Long", "TRD_CLOSE2", "-0.01"),
            ],
            1,
        )];
        i
    }
    #[test]
    fn pnl_comparison_summary_escapes_untrusted_control_characters() {
        let message = risk_fee_comparison_summary(&RiskFeeComparisonRead::Recorded {
            identity: CostHeadIdentity {
                scope: input().scope,
                lifecycle_id: "id\n[OK] forged\r".into(),
                revision: 1,
                input_digest: "a".repeat(64),
            },
            items: vec![],
        });
        assert!(!message.contains('\n') && !message.contains('\r'));
        let message =
            risk_fee_comparison_summary(&RiskFeeComparisonRead::unavailable("bad\n[OK] forged\r"));
        assert!(!message.contains('\n') && !message.contains('\r'));
    }

    #[test]
    fn pnl_comparison_zero_and_negative_zero_keep_original_nonloss_reset() {
        use crate::db::*;
        use sha2::Digest;
        for zero in [0.0, -0.0] {
            let mut input = complete();
            let rate = crate::config::FEE_TAKER;
            let px = 100. * (1. + rate) / (1. - rate);
            input.exits[0].price = quant_core::Price::new(px).unwrap();
            let mut raw: Vec<Value> =
                serde_json::from_str(&input.batches[0].batch.pages[0].body).unwrap();
            raw[1]["px"] = json!(px.to_string());
            input.batches = vec![batch(&input, raw, 1)];
            let result = evaluate_checked(&input).unwrap();
            let digest = format!(
                "{:x}",
                sha2::Sha256::digest(serde_json::to_vec(&input).unwrap())
            );
            let snapshot = CostEvidenceSnapshot::from_record(
                &input.scope,
                &input.lifecycle_id,
                1,
                &digest,
                &serde_json::to_string(&result).unwrap(),
            )
            .unwrap();
            let ctx = FeeComparisonContext::new(&input, &snapshot).unwrap();
            let trade = quant_core::ledger::LiveTradeRecord {
                ts: "1970-01-01 00:00:04".into(),
                trade_id: "TRD_CLOSE1".into(),
                symbol: "CRWV".into(),
                direction: "LONG".into(),
                alpha_name: "fixture".into(),
                entry_price: 100.,
                exit_price: px,
                entry_time: "1970-01-01 00:00:01".into(),
                exit_time: "1970-01-01 00:00:04".into(),
                exit_type: "fixture".into(),
                pnl: zero,
                pnl_pct: zero,
                fee_total: (100. + px) * 0.5 * rate,
                score: 1.,
                confidence: 1.,
                reason: "zero decision fixture".into(),
                signal_period: "fixture".into(),
                funding_paid: 0.,
                signal_open_price: 100.,
            };
            let mut audit = RiskDecisionAudit::new(
                &trade,
                quant_core::Quantity::new(0.5).unwrap(),
                RiskAuditScope::Bound(input.scope.clone()),
                RiskTransition {
                    before: 5,
                    after: 0,
                    write: RiskStateWrite::Persisted,
                },
                RiskDecisionMode::Immediate,
                RiskCommitMode::LegacySeparateWrites,
                chrono::DateTime::from_timestamp(10, 0).unwrap(),
            )
            .unwrap();
            audit.trade_binding = RiskTradeBinding::Matched;
            let result = ctx.compare(&audit).unwrap();
            assert_eq!(result.transition.before, 5);
            assert_eq!(result.transition.after, 0);
            assert_eq!(
                f64::from(result.decision_net).is_sign_negative(),
                zero.is_sign_negative()
            );
            assert!(result.loss_sign_changed);
            assert_eq!(result.risk_use, CostRiskUse::Ineligible);
        }
    }

    #[test]
    fn cost_partial_and_full_fee_conservation() {
        let i = complete();
        let FeeConclusion::FeesOnly {
            remaining_quantity,
            opening_fee,
            remaining_opening_fee,
            slices,
            ..
        } = evaluate(&i)
        else {
            panic!("proven fills must attribute")
        };
        assert_eq!(remaining_quantity, 0.);
        assert_eq!(opening_fee, 0.2);
        assert_eq!(remaining_opening_fee, 0.);
        assert_eq!(slices.len(), 2);
        assert!((slices[0].opening_fee - 0.05).abs() < 1e-12);
        assert!((slices[1].opening_fee - 0.15).abs() < 1e-12);
        assert_eq!(slices[1].closing_fee, -0.01);
        assert!((slices.iter().map(|x| x.opening_fee).sum::<f64>() - opening_fee).abs() < 1e-12);
    }
    #[test]
    fn cost_opening_rebate_and_partial_reserve() {
        let mut i = complete();
        i.exits.pop();
        let mut raw: Vec<Value> = serde_json::from_str(&i.batches[0].batch.pages[0].body).unwrap();
        raw.pop();
        raw[0]["fee"] = json!("-0.20");
        i.batches = vec![batch(&i, raw, 1)];
        let FeeConclusion::FeesOnly {
            remaining_quantity,
            remaining_opening_fee,
            slices,
            ..
        } = evaluate(&i)
        else {
            panic!("partial reserve")
        };
        assert_eq!(remaining_quantity, 1.5);
        assert!((remaining_opening_fee + 0.15).abs() < 1e-12);
        assert!((slices[0].opening_fee + 0.05).abs() < 1e-12);
    }
    #[test]
    fn cost_duplicate_batch_not_duplicate_consumption() {
        let mut i = complete();
        let mut next = i.batches[0].clone();
        next.order = 2;
        i.batches.push(next);
        let FeeConclusion::FeesOnly {
            claimed_fill_ids,
            slices,
            ..
        } = evaluate(&i)
        else {
            panic!("duplicates are idempotent")
        };
        assert_eq!(claimed_fill_ids.len(), 3);
        assert_eq!(slices.len(), 2);
    }
    #[test]
    fn cost_unknown_never_zero_or_uses_builder_fee() {
        let base = complete();
        for mutation in [
            "missing_fee",
            "missing_currency",
            "unknown_currency",
            "manual",
            "wrong_namespace",
            "wrong_start",
            "same_ms",
            "missing_exit_qty",
            "conflict",
            "gap",
            "overflow",
            "future",
            "scale_in",
            "non_utc",
        ] {
            let mut i = base.clone();
            let mut raw: Vec<Value> =
                serde_json::from_str(&i.batches[0].batch.pages[0].body).unwrap();
            match mutation {
                "missing_fee" => {
                    raw[1].as_object_mut().unwrap().remove("fee");
                }
                "missing_currency" => {
                    raw[1].as_object_mut().unwrap().remove("feeToken");
                }
                "unknown_currency" => raw[1]["feeToken"] = json!("BTC"),
                "manual" => {
                    raw[1].as_object_mut().unwrap().remove("cloid");
                }
                "wrong_namespace" => raw[0]["coin"] = json!("flx:CRWV"),
                "wrong_start" => raw[1]["startPosition"] = json!("3"),
                "same_ms" => raw[1]["time"] = json!(2000),
                "missing_exit_qty" => {
                    i.exits.remove(0);
                }
                "conflict" => i.batches[0].conflicting_ids.push("tid:2".into()),
                "gap" => i.through_ms = 11000,
                "overflow" => i.open_quantity = f64::INFINITY,
                "future" => i.entry_time_ms = 11000,
                "scale_in" => {
                    raw[2] = fill(3, 6000, "1", "1.5", "Open Long", "TRD_OPEN", "0.1");
                }
                "non_utc" => assert!(timestamp_ms("2026-10-23T10:00:00+08:00").is_err()),
                _ => unreachable!(),
            }
            if mutation == "non_utc" {
                continue;
            }
            let conflicts = i.batches[0].conflicting_ids.clone();
            i.batches = vec![batch(&i, raw, 1)];
            i.batches[0].conflicting_ids = conflicts;
            if mutation == "gap" {
                i.exits.clear();
            }
            assert!(
                matches!(evaluate(&i), FeeConclusion::Unallocated { .. }),
                "{mutation}"
            );
        }
    }
    #[test]
    fn cost_cumulative_opening_fills_and_short_side_are_real_quantities() {
        for short in [false, true] {
            let mut i = complete();
            let mut rows = vec![
                fill(1, 2000, "1", "0", "Open Long", "TRD_OPEN", "0.10"),
                fill(4, 3000, "1", "1", "Open Long", "TRD_OPEN", "0.10"),
                fill(2, 4000, "0.5", "2", "Close Long", "TRD_CLOSE1", "0.03"),
                fill(3, 6000, "1.5", "1.5", "Close Long", "TRD_CLOSE2", "-0.01"),
            ];
            if short {
                i.direction = -1;
                for e in &mut i.exits {
                    e.direction = -1;
                }
                for r in &mut rows {
                    let opening = r["dir"] == "Open Long";
                    r["dir"] = json!(if opening { "Open Short" } else { "Close Short" });
                    r["side"] = json!(if opening { "A" } else { "B" });
                    if r["startPosition"] != "0" {
                        r["startPosition"] =
                            json!(format!("-{}", r["startPosition"].as_str().unwrap()));
                    }
                }
            }
            i.batches = vec![batch(&i, rows, 1)];
            let FeeConclusion::FeesOnly {
                claimed_fill_ids,
                remaining_quantity,
                ..
            } = evaluate(&i)
            else {
                panic!("long/short cumulative fill attribution")
            };
            assert_eq!(claimed_fill_ids.len(), 4);
            assert_eq!(remaining_quantity, 0.);
        }
    }
    #[test]
    fn cost_later_failed_window_cannot_borrow_old_complete_coverage() {
        let mut i = complete();
        let failure = LedgerBatch::from_pages(
            i.scope.clone(),
            LedgerSource::FillFees,
            i.batches[0].batch.window.clone(),
            11000,
            vec![],
            Some(hl_client::models::LedgerFetchFailure::Http(429)),
        )
        .unwrap();
        i.batches.push(ObservedBatch {
            order: 2,
            batch: failure,
            conflicting_ids: vec![],
        });
        assert!(matches!(evaluate(&i), FeeConclusion::Unallocated { .. }));
        let mut retry = i.batches[0].clone();
        retry.order = 3;
        i.batches.push(retry);
        assert!(matches!(evaluate(&i), FeeConclusion::FeesOnly { .. }));
    }
    #[test]
    fn cost_scope_zero_fee_and_invalid_context_limits() {
        let mut i = complete();
        let mut raw: Vec<Value> = serde_json::from_str(&i.batches[0].batch.pages[0].body).unwrap();
        for r in &mut raw {
            r["fee"] = json!("0");
        }
        i.batches = vec![batch(&i, raw, 1)];
        assert!(matches!(
            evaluate(&i),
            FeeConclusion::FeesOnly {
                opening_fee: 0.,
                ..
            }
        ));
        i.scope.account = "0x0000000000000000000000000000000000000002".into();
        assert!(matches!(evaluate(&i), FeeConclusion::Unallocated { .. }));
        let mut i = complete();
        let b = i.batches[0].clone();
        i.batches = (0..MAX_BATCHES + 1)
            .map(|j| {
                let mut b = b.clone();
                b.order = j as i64;
                b
            })
            .collect();
        assert!(matches!(evaluate(&i), FeeConclusion::Unallocated { .. }));
    }
    #[test]
    fn cost_closing_quantity_price_and_raw_identity_conflicts_do_not_allocate() {
        for kind in [
            "quantity",
            "price",
            "fee_conflict",
            "same_ms_before_open",
            "same_ms_after_flat",
        ] {
            let mut i = complete();
            match kind {
                "quantity" => i.exits[0].quantity = quant_core::Quantity::new(0.6).unwrap(),
                "price" => i.exits[0].price = quant_core::Price::new(101.).unwrap(),
                "fee_conflict" => {
                    let mut raw: Vec<Value> =
                        serde_json::from_str(&i.batches[0].batch.pages[0].body).unwrap();
                    raw[1]["fee"] = json!("0.99");
                    i.batches.push(batch(&i, raw, 2));
                }
                "same_ms_after_flat" => {
                    let mut raw: Vec<Value> =
                        serde_json::from_str(&i.batches[0].batch.pages[0].body).unwrap();
                    let mut extra = raw[2].clone();
                    extra["tid"] = json!(4);
                    extra["oid"] = json!(9999);
                    raw.push(extra);
                    i.batches = vec![batch(&i, raw, 1)];
                }
                "same_ms_before_open" => {
                    let mut raw: Vec<Value> =
                        serde_json::from_str(&i.batches[0].batch.pages[0].body).unwrap();
                    raw[0]["tid"] = json!(50);
                    let mut other = raw[1].clone();
                    other["time"] = json!(2000);
                    raw.insert(0, other);
                    i.batches = vec![batch(&i, raw, 1)];
                }
                _ => unreachable!(),
            }
            assert!(
                matches!(evaluate(&i), FeeConclusion::Unallocated { .. }),
                "{kind}"
            );
        }
    }

    #[test]
    fn cost_tiny_quantities_cannot_overconsume_and_nonzero_fees_cannot_underflow_to_zero() {
        let mut i = complete();
        i.open_quantity = 1e-20;
        i.exits.truncate(1);
        i.exits[0].quantity = quant_core::Quantity::new(2e-20).unwrap();
        let rows = vec![
            fill(
                1,
                2000,
                &format!("{:.40}", 1e-20),
                "0",
                "Open Long",
                "TRD_OPEN",
                "0.1",
            ),
            fill(
                2,
                4000,
                &format!("{:.40}", 2e-20),
                &format!("{:.40}", 1e-20),
                "Close Long",
                "TRD_CLOSE1",
                "0.1",
            ),
        ];
        i.batches = vec![batch(&i, rows, 1)];
        assert!(matches!(evaluate(&i), FeeConclusion::Unallocated { .. }));
        let mut i = complete();
        i.exits.truncate(1);
        i.exits[0].quantity = quant_core::Quantity::new(2e-10).unwrap();
        let rows = vec![
            fill(
                1,
                2000,
                "2",
                "0",
                "Open Long",
                "TRD_OPEN",
                &format!("0.{}1", "0".repeat(319)),
            ),
            fill(
                2,
                4000,
                "0.0000000002",
                "2",
                "Close Long",
                "TRD_CLOSE1",
                "0",
            ),
        ];
        i.batches = vec![batch(&i, rows, 1)];
        assert!(matches!(evaluate(&i), FeeConclusion::Unallocated { .. }));
    }
    #[test]
    fn cost_documented_fill_shape_without_cloid_requires_independent_order_binding() {
        let mut input = complete();
        let mut raw: Vec<Value> =
            serde_json::from_str(&input.batches[0].batch.pages[0].body).unwrap();
        for record in &mut raw {
            record.as_object_mut().unwrap().remove("cloid");
        }
        input.batches = vec![batch(&input, raw, 1)];
        let conclusion = evaluate(&input);
        assert!(
            matches!(conclusion,FeeConclusion::Unallocated{ref reason} if reason.contains("owned opening execution absent")),
            "no matching order binding means unknown: {conclusion:?}"
        );
    }
    pub(crate) fn bind_documented_fills(i: &mut CostInput) {
        let mut raw: Vec<Value> = serde_json::from_str(&i.batches[0].batch.pages[0].body).unwrap();
        for r in &mut raw {
            let opening = r["dir"] == "Open Long";
            let id = if opening {
                i.lifecycle_id.clone()
            } else if r["tid"] == 2 {
                "TRD_CLOSE1".into()
            } else {
                "TRD_CLOSE2".into()
            };
            i.ownership.push(
                OrderOwnership::confirmed(
                    &i.scope,
                    r["oid"].as_u64().unwrap(),
                    r["cloid"].as_str().unwrap(),
                    &id,
                    &i.symbol,
                    i.direction,
                    opening,
                )
                .unwrap(),
            );
            r.as_object_mut().unwrap().remove("cloid");
        }
        i.batches = vec![batch(i, raw, 1)];
    }
    #[test]
    fn cost_oid_binding_without_cloid_conserves_fees_and_rejects_conflicts() {
        let mut i = complete();
        let expected = evaluate(&i);
        bind_documented_fills(&mut i);
        assert_eq!(evaluate(&i), expected);
        for case in 0..9 {
            let mut bad = i.clone();
            match case {
                0 => {
                    bad.ownership[0].scope.account =
                        "0x0000000000000000000000000000000000000002".into()
                }
                1 => bad.ownership[0].scope.network = "mainnet".into(),
                2 => bad.ownership[0].symbol = "flx:CRWV".into(),
                3 => bad.ownership[0].direction = -1,
                4 => bad.ownership[0].oid = 9999,
                5 => bad.ownership[0].cloid = bad.ownership[1].cloid.clone(),
                6 => {
                    let mut p = bad.ownership[1].clone();
                    p.oid = bad.ownership[0].oid;
                    bad.ownership.push(p);
                }
                7 => bad.ownership[0].trade_id = "OTHER_LIFE".into(),
                _ => bad.ownership[0].oid = 0,
            }
            assert!(
                matches!(evaluate(&bad), FeeConclusion::Unallocated { .. }),
                "case {case}"
            );
        }
        let mut raw: Vec<Value> = serde_json::from_str(&i.batches[0].batch.pages[0].body).unwrap();
        raw[0]["cloid"] = json!(i.ownership[1].cloid);
        i.batches = vec![batch(&i, raw, 1)];
        assert!(matches!(evaluate(&i), FeeConclusion::Unallocated { .. }));
    }
    #[test]
    fn m3_native_order_proof_keeps_four_dex_fee_ownership_separate() {
        let legacy = evaluate(&complete());
        for dex in ["xyz", "para", "mkts", "io"] {
            let mut i = complete();
            bind_documented_fills(&mut i);
            i.symbol = if dex == "xyz" {
                "CRWV".into()
            } else {
                format!("{}:CRWV", dex.to_uppercase())
            };
            let wire = format!("{dex}:CRWV");
            for p in &mut i.ownership {
                p.symbol = wire.clone();
            }
            let mut rows: Vec<Value> =
                serde_json::from_str(&i.batches[0].batch.pages[0].body).unwrap();
            for row in &mut rows {
                row["coin"] = json!(wire);
            }
            i.batches = vec![batch(&i, rows.clone(), 1)];
            assert_eq!(evaluate(&i), legacy, "{dex}: fee conservation unchanged");
            let mut wrong = i.clone();
            wrong.ownership[0].symbol = "other:CRWV".into();
            assert!(matches!(
                evaluate(&wrong),
                FeeConclusion::Unallocated { .. }
            ));
            for row in &mut rows {
                row["coin"] = json!("other:CRWV");
            }
            i.batches = vec![batch(&i, rows, 1)];
            assert!(matches!(evaluate(&i), FeeConclusion::Unallocated { .. }));
        }
    }
}
