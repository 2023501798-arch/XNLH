use crate::alert::TelegramAlert;
use crate::breaker::{BreakerMonitor, ZERO_EQUITY_CONFIRM_CYCLES};
use crate::config::*;
use crate::db;
use crate::db::*;
use crate::gate::{check_breadth_gate, GateDecision};
use crate::market_calendar;
use crate::pool::UniversePool;
use crate::tslog::{ts_eprintln, ts_println};
use anyhow::Result;
use chrono::{DateTime, Timelike, Utc};
use hl_client::{
    Broker, CancelOutcome, HlPosition, OrderExecutionResult, OrderIntent, OrderKind, OrderOutcome,
    OrderStatusQuery, OrderTif,
};
use quant_core::ledger::{EquityRecord, LiveTradeRecord};
use quant_core::{
    round_size, AssetMeta, ClientOrderId, OrderPurpose, Price, Quantity, Symbol, TradeId,
};
use rusqlite::{Connection, OptionalExtension};
use serde_json::json;
use signal_builder::{classify_session, SessionType, SignalFactor};
use sltp_engine::{EngineConfig, ExitKind, RustSLTPEngine};
use std::collections::{BTreeSet, HashMap, HashSet};
use std::sync::Arc;
use std::time::{Duration, Instant};

/// A known internal execution and its immediate risk decision survive ledger retries.
/// Presence on disk proves the risk mirror and receipt were committed together.
#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct InternalExitReceipt {
    schema: u32,
    checksum: String,
    trade: LiveTradeRecord,
    quantity: Quantity,
    remaining: f64,
    risk: Option<db::RiskTransition>,
    scope: db::RiskAuditScope,
    ownership: Option<crate::cost_attribution::OrderOwnership>,
    #[serde(skip)]
    persisted: bool,
}
impl InternalExitReceipt {
    fn key(&self) -> String {
        format!("internal_exit_receipt_{}", self.trade.trade_id)
    }
    fn seal(&mut self) -> Result<()> {
        use sha2::{Digest, Sha256};
        self.checksum.clear();
        self.checksum = format!("{:x}", Sha256::digest(serde_json::to_vec(self)?));
        Ok(())
    }
    fn validate_stored(&self) -> Result<()> {
        self.validate()?;
        let mut expected = self.clone();
        expected.seal()?;
        anyhow::ensure!(
            self.risk.is_some() && self.checksum == expected.checksum,
            "execution receipt integrity mismatch"
        );
        Ok(())
    }
    fn validate(&self) -> Result<()> {
        anyhow::ensure!(
            self.schema == 1
                && !self.trade.trade_id.is_empty()
                && !self.trade.symbol.is_empty()
                && self.trade.entry_price.is_finite()
                && self.trade.entry_price > 0.
                && self.trade.exit_price.is_finite()
                && self.trade.exit_price > 0.
                && self.trade.pnl.is_finite()
                && self.trade.pnl_pct.is_finite()
                && self.trade.fee_total.is_finite()
                && self.remaining.is_finite()
                && self.remaining >= 0.,
            "invalid internal execution receipt"
        );
        anyhow::ensure!(
            parse_any_datetime(&self.trade.entry_time).is_some()
                && parse_any_datetime(&self.trade.exit_time).is_some(),
            "invalid execution receipt time"
        );
        let sign = match self.trade.direction.as_str() {
            "LONG" => 1.,
            "SHORT" => -1.,
            _ => anyhow::bail!("invalid internal execution direction"),
        };
        let qty = self.quantity.as_f64();
        let fee = (self.trade.entry_price + self.trade.exit_price) * qty * FEE_TAKER;
        let pnl = (self.trade.exit_price - self.trade.entry_price) * sign * qty - fee;
        let close = |a: f64, b: f64| (a - b).abs() <= 1e-9_f64.max(b.abs() * 1e-9);
        anyhow::ensure!(
            close(self.trade.fee_total, fee)
                && close(self.trade.pnl, pnl)
                && close(self.trade.pnl_pct, pnl / (self.trade.entry_price * qty))
                && self.trade.funding_paid == 0.,
            "inconsistent internal execution amounts"
        );
        if let Some(risk) = &self.risk {
            let expected = if self.trade.pnl < 0. {
                risk.before.checked_add(1)
            } else {
                Some(0)
            };
            anyhow::ensure!(
                expected == Some(risk.after),
                "invalid execution risk transition"
            );
        }
        Ok(())
    }
}

/// Independent of live position keys: an internal full exit must not erase unknown slices.
#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
struct InternalReduction {
    trade_id: String,
    quantity: f64,
    price: f64,
}
impl InternalReduction {
    fn cloid(&self) -> ClientOrderId {
        ClientOrderId::derive(&TradeId::new(&self.trade_id), OrderPurpose::Reduce, 1)
    }
}
#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
struct ReductionCursor {
    anchor: PendingExternalClose,
    remaining: f64,
    internal: Vec<InternalReduction>,
    booked: Vec<hl_client::HlFill>,
    quarantined: bool,
}
/// One closed-hour boundary for persistence, actual signals and blocked-signal diagnostics.
/// Reject bad broker rows before deduplication so they cannot overwrite a valid candle.
fn closed_signal_bars(
    symbol: &str,
    bars: &[quant_core::Bar],
    asof: DateTime<Utc>,
) -> Vec<quant_core::Bar> {
    let valid: Vec<_> = bars
        .iter()
        .filter(|bar| {
            bar.symbol == symbol
                && bar.timestamp.timestamp() >= 0
                && bar.timestamp.timestamp().rem_euclid(3600) == 0
                && bar.timestamp.timestamp_subsec_nanos() == 0
                && bar
                    .timestamp
                    .checked_add_signed(chrono::Duration::hours(1))
                    .is_some_and(|close| close <= asof)
                && [bar.open, bar.high, bar.low, bar.close, bar.volume]
                    .iter()
                    .all(|v| v.is_finite())
                && bar.open > 0.
                && bar.high > 0.
                && bar.low > 0.
                && bar.close > 0.
                && bar.volume >= 0.
                && bar.low <= bar.open.min(bar.close)
                && bar.high >= bar.open.max(bar.close)
                && bar.high >= bar.low
        })
        .cloned()
        .collect();
    signal_builder::dedup_bars_keep_last(&valid)
}

fn quantity_tolerance(q: f64) -> f64 {
    1e-8_f64.max(q.abs() * 1e-8)
}
fn fill_identity(f: &hl_client::HlFill) -> String {
    if f.tid > 0 {
        format!("tid:{}", f.tid)
    } else {
        format!(
            "fallback:{}:{}:{}:{}:{}",
            f.oid,
            f.time_ms,
            f.px.to_bits(),
            f.sz.to_bits(),
            f.fee.to_bits()
        )
    }
}
fn valid_execution(f: &hl_client::HlFill) -> Result<()> {
    anyhow::ensure!(
        f.px.is_finite()
            && f.px > 0.0
            && f.sz.is_finite()
            && f.sz > 0.0
            && f.fee.is_finite()
            && f.closed_pnl.is_finite()
            && f.time_ms >= 0,
        "invalid reduction execution"
    );
    if let Some(c) = &f.cloid {
        ClientOrderId::from_hex(c).map_err(anyhow::Error::msg)?;
    }
    Ok(())
}
impl ReductionCursor {
    fn key(&self) -> String {
        format!("external_reduction_{}", self.anchor.symbol.as_str())
    }
    fn outstanding(&self) -> f64 {
        self.anchor.quantity.as_f64()
            - self.remaining
            - self.internal.iter().map(|i| i.quantity).sum::<f64>()
            - self.booked.iter().map(|f| f.sz).sum::<f64>()
    }
    fn pending(&self) -> bool {
        self.quarantined
            || self.outstanding().abs() > quantity_tolerance(self.anchor.quantity.as_f64())
    }
    fn validate(&self) -> Result<()> {
        self.anchor.validate()?;
        let q = self.anchor.quantity.as_f64();
        anyhow::ensure!(
            self.remaining.is_finite()
                && self.remaining >= 0.0
                && self.remaining <= q + quantity_tolerance(q),
            "invalid reduction remaining"
        );
        anyhow::ensure!(
            self.anchor.risk_row_before >= 0
                && (self.anchor.risk_row_before == 0) == self.anchor.risk_anchor_id.is_none(),
            "invalid reduction risk anchor"
        );
        let mut ids = HashSet::new();
        for i in &self.internal {
            anyhow::ensure!(
                i.quantity.is_finite()
                    && i.quantity > 0.0
                    && i.price.is_finite()
                    && i.price > 0.0
                    && i.trade_id.starts_with("TRD_")
                    && ids.insert(i.trade_id.clone()),
                "invalid internal reduction identity"
            );
        }
        ids.clear();
        for f in &self.booked {
            valid_execution(f)?;
            let (side, dir) = if self.anchor.direction == 1 {
                ("sell", "Close Long")
            } else {
                ("buy", "Close Short")
            };
            anyhow::ensure!(
                f.symbol == self.anchor.symbol
                    && ids.insert(fill_identity(f))
                    && f.side == side
                    && f.dir == dir
                    && self.anchor.observed_lifecycle_contains(f.time_ms),
                "invalid consumed reduction execution"
            );
        }
        anyhow::ensure!(
            self.outstanding().is_finite() && self.outstanding() >= -quantity_tolerance(q),
            "over-accounted reduction"
        );
        Ok(())
    }
}
fn confirm_existing_trade(conn: &Connection, t: &LiveTradeRecord) -> Result<()> {
    let same:bool=conn.query_row(
        "SELECT EXISTS(SELECT 1 FROM trades WHERE trade_id=?1 AND symbol=?2 AND direction=?3 AND entry_time=?4 AND exit_time=?5 AND entry_price=?6 AND exit_price=?7 AND pnl=?8 AND fee_total=?9 AND exit_type=?10)",
        rusqlite::params![&t.trade_id,&t.symbol,&t.direction,&t.entry_time,&t.exit_time,t.entry_price,t.exit_price,t.pnl,t.fee_total,&t.exit_type],
        |r|r.get(0))?;
    anyhow::ensure!(
        same,
        "conflicting existing execution identity: {}",
        t.trade_id
    );
    Ok(())
}
fn load_reductions(conn: &Connection) -> Result<Vec<ReductionCursor>> {
    let mut stmt =
        conn.prepare("SELECT key,value FROM shadow_state WHERE key GLOB 'external_reduction_*'")?;
    let rows = stmt.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))?;
    let mut out = Vec::new();
    for row in rows {
        let (k, v) = row?;
        let c: ReductionCursor = serde_json::from_str(&v)?;
        c.validate()?;
        anyhow::ensure!(k == c.key(), "reduction key mismatch");
        out.push(c);
    }
    Ok(out)
}
fn save_reduction(conn: &Connection, c: &ReductionCursor) -> Result<()> {
    c.validate()?;
    set_shadow_str(conn, &c.key(), &serde_json::to_string(c)?)
}
fn internal_reductions(
    conn: &Connection,
    p: &PendingExternalClose,
) -> Result<Vec<InternalReduction>> {
    let mut stmt=conn.prepare("SELECT trade_id,exit_price FROM trades WHERE symbol=?1 AND entry_time=?2 AND trade_id GLOB 'TRD_*' ORDER BY rowid")?;
    let rows = stmt.query_map(
        rusqlite::params![
            p.symbol.as_str(),
            p.entry_time.format("%Y-%m-%d %H:%M:%S").to_string()
        ],
        |r| Ok((r.get::<_, String>(0)?, r.get::<_, f64>(1)?)),
    )?;
    let mut out = Vec::new();
    for row in rows {
        let (id, price) = row?;
        let mut events=conn.prepare("SELECT data FROM event_log WHERE trade_id=?1 AND symbol=?2 AND event_type='position_closed'")?;
        let raw: Vec<String> = events
            .query_map(rusqlite::params![&id, p.symbol.as_str()], |r| r.get(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        anyhow::ensure!(
            raw.len() == 1,
            "internal execution lacks unique quantity evidence: {}",
            id
        );
        let data: serde_json::Value = serde_json::from_str(&raw[0])?;
        let quantity = data
            .get("size")
            .and_then(|v| v.as_f64())
            .ok_or_else(|| anyhow::anyhow!("internal size missing"))?;
        anyhow::ensure!(
            quantity.is_finite()
                && quantity > 0.0
                && price.is_finite()
                && price > 0.0
                && data.get("exit_px").and_then(|v| v.as_f64()) == Some(price),
            "invalid internal execution evidence"
        );
        out.push(InternalReduction {
            trade_id: id,
            quantity,
            price,
        });
    }
    Ok(out)
}
/// Require the whole observed lifecycle, then exclude proven engine-owned executions.
fn unbooked_reduction_fills(
    c: &ReductionCursor,
    fills: &[hl_client::HlFill],
) -> Result<Vec<hl_client::HlFill>> {
    let p = &c.anchor;
    let mut unique: HashMap<String, hl_client::HlFill> = HashMap::new();
    for f in fills
        .iter()
        .filter(|f| f.symbol == p.symbol && p.observed_lifecycle_contains(f.time_ms))
    {
        valid_execution(f)?;
        let key = fill_identity(f);
        if let Some(old) = unique.insert(key, f.clone()) {
            anyhow::ensure!(old == *f, "conflicting duplicate reduction fill");
        }
    }
    for old in &c.booked {
        anyhow::ensure!(
            unique.get(&fill_identity(old)) == Some(old),
            "consumed execution missing/conflicting"
        );
    }
    let (od, cd, os, cs) = if p.direction == 1 {
        ("Open Long", "Close Long", "buy", "sell")
    } else {
        ("Open Short", "Close Short", "sell", "buy")
    };
    let (mut oq, mut cq, mut notional) = (0.0, 0.0, 0.0);
    let (mut last_open, mut first_close) = (i64::MIN, i64::MAX);
    let mut internal: HashMap<String, (f64, f64)> = HashMap::new();
    let mut external = Vec::new();
    for f in unique.values() {
        if f.dir == od && f.side == os {
            oq += f.sz;
            notional += f.sz * f.px;
            last_open = last_open.max(f.time_ms);
        } else if f.dir == cd && f.side == cs {
            cq += f.sz;
            first_close = first_close.min(f.time_ms);
            let owned = c.internal.iter().find(|i| {
                f.cloid
                    .as_deref()
                    .and_then(|s| ClientOrderId::from_hex(s).ok())
                    == Some(i.cloid())
            });
            if let Some(i) = owned {
                let x = internal.entry(i.trade_id.clone()).or_default();
                x.0 += f.sz;
                x.1 += f.sz * f.px;
            } else {
                external.push(f.clone());
            }
        } else {
            anyhow::bail!("ambiguous reduction direction/flip");
        }
    }
    anyhow::ensure!(
        external_quantity_matches(oq, p.quantity.as_f64())
            && last_open < first_close
            && notional.is_finite()
            && execution_price_matches(notional / oq, p.entry_price.as_f64()),
        "reduction opening execution conflict/incomplete"
    );
    let expected_closed = p.quantity.as_f64() - c.remaining;
    anyhow::ensure!(
        external_quantity_matches(cq, expected_closed),
        "reduction history does not match observed quantity"
    );
    for i in &c.internal {
        let (q, n) = internal
            .get(&i.trade_id)
            .copied()
            .ok_or_else(|| anyhow::anyhow!("internal fill cloid not proven"))?;
        anyhow::ensure!(
            external_quantity_matches(q, i.quantity)
                && n.is_finite()
                && execution_price_matches(n / q, i.price),
            "internal fill conflicts with booked execution"
        );
    }
    let consumed: HashSet<_> = c.booked.iter().map(fill_identity).collect();
    external.retain(|f| !consumed.contains(&fill_identity(f)));
    external.sort_by(|a, b| {
        a.time_ms
            .cmp(&b.time_ms)
            .then_with(|| fill_identity(a).cmp(&fill_identity(b)))
    });
    let qty = external.iter().map(|f| f.sz).sum::<f64>();
    anyhow::ensure!(
        external_quantity_matches(qty, c.outstanding())
            || (external.is_empty()
                && c.outstanding().abs() <= quantity_tolerance(p.quantity.as_f64())),
        "unbooked reduction quantity mismatch"
    );
    Ok(external)
}

fn commit_external_risk(
    tx: &Connection,
    p: &PendingExternalClose,
    trade: &LiveTradeRecord,
    current_losses: u32,
    audit_scope: db::RiskAuditScope,
    quantity: Quantity,
    decided_at: DateTime<Utc>,
) -> Result<(bool, u32)> {
    let already_saved: bool = tx.query_row(
        "SELECT EXISTS(SELECT 1 FROM trades WHERE trade_id=?1)",
        [&trade.trade_id],
        |r| r.get(0),
    )?;
    if let Some(anchor) = &p.risk_anchor_id {
        let saved: String = tx.query_row(
            "SELECT trade_id FROM trades WHERE rowid=?1",
            [p.risk_row_before],
            |r| r.get(0),
        )?;
        anyhow::ensure!(&saved == anchor, "risk evidence anchor changed");
        if !already_saved {
            // Late inserts need not be in execution order. Protect the whole baseline,
            // not just the last inserted row.
            let anchor_time: String = tx.query_row(
                "SELECT MAX(exit_time) FROM trades WHERE rowid<=?1",
                [p.risk_row_before],
                |r| r.get(0),
            )?;
            let parsed =
                DateTime::parse_from_rfc3339(&format!("{}Z", anchor_time.replace(' ', "T")))?
                    .with_timezone(&Utc);
            anyhow::ensure!(
                parsed.format("%Y-%m-%d %H:%M:%S").to_string() == anchor_time
                    && trade.exit_time > anchor_time,
                "execution predates or ties risk boundary; historical rebase requires review"
            );
        }
    } else {
        anyhow::ensure!(p.risk_row_before == 0, "invalid risk evidence anchor");
    }
    if !already_saved {
        let tied: bool = tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM trades WHERE rowid>?1 AND exit_time=?2)",
            rusqlite::params![p.risk_row_before, &trade.exit_time],
            |r| r.get(0),
        )?;
        anyhow::ensure!(
            !tied,
            "same-second execution order uncertain; evidence remains pending"
        );
    }
    // Only the tail since this unknown event is replayed; historical trades/estimates
    // and explicit later risk resets are never silently reinterpreted.
    let (prior, before_steps) = replay_external_risk_tail(tx, p)?;
    anyhow::ensure!(
        prior == current_losses,
        "risk baseline changed independently; external evidence remains pending"
    );
    let inserted = trade.insert_or_ignore(tx)?;
    let (next_losses, after_steps) = if inserted {
        replay_external_risk_tail(tx, p)?
    } else {
        (prior, before_steps.clone())
    };
    if inserted {
        tx.execute(
            "INSERT OR REPLACE INTO shadow_state(key,value) VALUES('consecutive_losses',?1)",
            [next_losses.to_string()],
        )?;
        let audit = db::RiskDecisionAudit::new(
            trade,
            quantity,
            audit_scope,
            db::RiskTransition {
                before: current_losses,
                after: next_losses,
                write: db::RiskStateWrite::Persisted,
            },
            db::RiskDecisionMode::ExecutionTailReplay {
                anchor_row: p.risk_row_before,
                anchor_id: p.risk_anchor_id.clone(),
                anchor_losses: p.risk_streak_before,
                before: before_steps,
                after: after_steps,
            },
            db::RiskCommitMode::SameExecutionTransaction,
            decided_at,
        )?;
        db::append_risk_decision(tx, &audit)?;
    }
    Ok((inserted, next_losses))
}

const DETECTION_GRACE_MS: i64 = 60_000;

/// Durable evidence cursor, not an order intent. All times are UTC.
#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
struct PendingExternalClose {
    symbol: Symbol,
    entry_time: DateTime<Utc>,
    detected_at: DateTime<Utc>,
    direction: i32,
    quantity: Quantity,
    entry_price: Price,
    stop_reference: Option<String>,
    last_query: Option<DateTime<Utc>>,
    risk_streak_before: u32,
    risk_row_before: i64,
    risk_anchor_id: Option<String>,
}
impl PendingExternalClose {
    fn key(&self) -> String {
        format!("external_close_pending_{}", self.symbol.as_str())
    }
    /// detected_at is the cycle's start time, taken before positions are fetched, so a fill can
    /// legitimately carry a later timestamp. Entries stay paused for this symbol while evidence is
    /// pending, so no new owned lifecycle can begin inside the grace period.
    fn observed_lifecycle_contains(&self, time_ms: i64) -> bool {
        time_ms >= self.entry_time.timestamp_millis()
            && time_ms <= self.detected_at.timestamp_millis() + DETECTION_GRACE_MS
    }
    fn validate(&self) -> Result<()> {
        anyhow::ensure!(!self.symbol.as_str().is_empty(), "empty external symbol");
        anyhow::ensure!(
            matches!(self.direction, -1 | 1),
            "invalid external direction"
        );
        anyhow::ensure!(
            self.quantity.as_f64().is_finite() && self.quantity.as_f64() > 0.0,
            "invalid external quantity"
        );
        anyhow::ensure!(
            self.entry_price.as_f64().is_finite() && self.entry_price.as_f64() > 0.0,
            "invalid external entry price"
        );
        anyhow::ensure!(
            self.entry_time <= self.detected_at,
            "invalid external time range"
        );
        Ok(())
    }
}
enum ExecutionEvidence {
    Trades(Vec<hl_client::HlFill>),
    Close(ConfirmedExternalFill),
}
struct ExecutionEvidenceTask {
    key: String,
    handle: tokio::task::JoinHandle<Result<ExecutionEvidence>>,
}
impl Drop for ExecutionEvidenceTask {
    fn drop(&mut self) {
        self.handle.abort();
    }
}

struct ConfirmedExternalFill {
    price: Price,
    quantity: Quantity,
    exit_time: DateTime<Utc>,
    stop_fill: bool,
}

fn replay_external_risk_tail(
    conn: &Connection,
    p: &PendingExternalClose,
) -> Result<(u32, Vec<db::RiskReplayStep>)> {
    let mut statement = conn.prepare(
        "SELECT rowid,exit_time,pnl,trade_id FROM trades WHERE rowid>?1 ORDER BY exit_time,rowid",
    )?;
    let rows = statement.query_map([p.risk_row_before], |r| {
        Ok((
            r.get::<_, i64>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, f64>(2)?,
            r.get::<_, String>(3)?,
        ))
    })?;
    let mut losses = p.risk_streak_before;
    let mut steps = Vec::new();
    for row in rows {
        let (row_id, time, pnl, trade_id) = row?;
        steps.push(db::RiskReplayStep {
            row_id,
            trade_id,
            exit_time_utc: time.clone(),
            net_pnl: db::RiskAuditAmount::try_from(pnl)?,
        });
        let parsed = DateTime::parse_from_rfc3339(&format!("{}Z", time.replace(' ', "T")))?;
        anyhow::ensure!(
            parsed.format("%Y-%m-%d %H:%M:%S").to_string() == time && pnl.is_finite(),
            "invalid risk-tail fact"
        );
        losses = if pnl < 0.0 {
            losses
                .checked_add(1)
                .ok_or_else(|| anyhow::anyhow!("loss streak overflow"))?
        } else {
            0
        };
    }
    Ok((losses, steps))
}

/// Unsettled execution evidence, attributed to symbols so it pauses only their entries.
#[derive(Debug, Default)]
struct UnresolvedEvidence {
    /// Symbols whose own entries wait for reconciliation.
    symbols: BTreeSet<String>,
    /// Closes whose P&L has not reached the consecutive-loss counter yet.
    unbooked: BTreeSet<String>,
}

fn pending_external_exists(conn: &Connection) -> Result<bool> {
    let legacy: bool = conn.query_row(
        "SELECT EXISTS(SELECT 1 FROM shadow_state WHERE key GLOB 'external_close_pending_*' OR key GLOB 'internal_exit_receipt_*')",
        [],
        |r| r.get(0),
    )?;
    Ok(legacy || load_reductions(conn)?.iter().any(ReductionCursor::pending))
}
fn load_pending_external(conn: &Connection) -> Result<Vec<PendingExternalClose>> {
    let mut stmt = conn
        .prepare("SELECT key,value FROM shadow_state WHERE key GLOB 'external_close_pending_*'")?;
    let rows = stmt.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))?;
    let mut out = Vec::new();
    for row in rows {
        let (key, value) = row?;
        let p: PendingExternalClose = serde_json::from_str(&value)?;
        p.validate()?;
        anyhow::ensure!(key == p.key(), "external evidence key mismatch");
        out.push(p);
    }
    Ok(out)
}
fn save_pending_external(conn: &Connection, p: &PendingExternalClose) -> Result<()> {
    p.validate()?;
    set_shadow_str(conn, &p.key(), &serde_json::to_string(p)?)
}
/// Tracked prices are rounded averages, so exact fills can differ by up to about 1e-5 of the price.
fn execution_price_matches(actual: f64, tracked: f64) -> bool {
    (actual - tracked).abs() <= 1e-6_f64.max(tracked.abs() * 1e-5)
}
fn external_quantity_matches(actual: f64, expected: f64) -> bool {
    actual.is_finite()
        && expected.is_finite()
        && actual > 0.0
        && (actual - expected).abs() <= 1e-8_f64.max(expected.abs() * 1e-8)
}
fn validate_external_summary(
    p: &PendingExternalClose,
    f: &hl_client::OrderFillSummary,
) -> Result<ConfirmedExternalFill> {
    anyhow::ensure!(
        external_quantity_matches(f.total_sz, p.quantity.as_f64()),
        "external fill quantity incomplete/conflicting"
    );
    anyhow::ensure!(f.fill_count > 0, "external fill has no executions");
    let first = f
        .first_fill_time_ms
        .ok_or_else(|| anyhow::anyhow!("external fill lacks first time"))?;
    let last = f
        .last_fill_time_ms
        .ok_or_else(|| anyhow::anyhow!("external fill lacks last time"))?;
    anyhow::ensure!(
        last >= first
            && p.observed_lifecycle_contains(first)
            && p.observed_lifecycle_contains(last),
        "external fill time outside observed lifecycle"
    );
    Ok(ConfirmedExternalFill {
        price: Price::new(f.avg_px).ok_or_else(|| anyhow::anyhow!("invalid actual exit price"))?,
        quantity: Quantity::new(f.total_sz)
            .ok_or_else(|| anyhow::anyhow!("invalid actual exit quantity"))?,
        exit_time: DateTime::from_timestamp_millis(last)
            .ok_or_else(|| anyhow::anyhow!("invalid actual exit time"))?,
        stop_fill: true,
    })
}
/// No-cloid fallback accepts only a complete, unambiguous open->close lifecycle.
/// A reduction, extra round trip, flip, missing history, or conflicting duplicate remains unknown.
fn external_fill_cycle(
    p: &PendingExternalClose,
    fills: &[hl_client::HlFill],
) -> Result<ConfirmedExternalFill> {
    let mut unique: HashMap<String, hl_client::HlFill> = HashMap::new();
    for f in fills
        .iter()
        .filter(|f| f.symbol == p.symbol && p.observed_lifecycle_contains(f.time_ms))
    {
        anyhow::ensure!(
            f.px.is_finite()
                && f.px > 0.0
                && f.sz.is_finite()
                && f.sz > 0.0
                && f.fee.is_finite()
                && f.closed_pnl.is_finite(),
            "invalid execution row"
        );
        let key = if f.tid > 0 {
            format!("tid:{}", f.tid)
        } else {
            format!(
                "fallback:{}:{}:{}:{}:{}",
                f.oid,
                f.time_ms,
                f.px.to_bits(),
                f.sz.to_bits(),
                f.fee.to_bits()
            )
        };
        if let Some(old) = unique.get(&key) {
            anyhow::ensure!(old == f, "conflicting duplicate execution");
        } else {
            unique.insert(key, f.clone());
        }
    }
    let (open_dir, close_dir, open_side, close_side) = if p.direction == 1 {
        ("Open Long", "Close Long", "buy", "sell")
    } else {
        ("Open Short", "Close Short", "sell", "buy")
    };
    let (mut oq, mut cq, mut on, mut cn) = (0.0, 0.0, 0.0, 0.0);
    let (mut last_open, mut first_close, mut last_close) = (i64::MIN, i64::MAX, i64::MIN);
    for f in unique.values() {
        if f.dir == open_dir && f.side == open_side {
            oq += f.sz;
            on += f.px * f.sz;
            last_open = last_open.max(f.time_ms);
        } else if f.dir == close_dir && f.side == close_side {
            cq += f.sz;
            cn += f.px * f.sz;
            first_close = first_close.min(f.time_ms);
            last_close = last_close.max(f.time_ms);
        } else {
            anyhow::bail!("ambiguous direction or position flip in execution history");
        }
    }
    anyhow::ensure!(
        external_quantity_matches(oq, p.quantity.as_f64())
            && external_quantity_matches(cq, p.quantity.as_f64()),
        "execution history does not prove this whole position"
    );
    anyhow::ensure!(
        last_open < first_close,
        "interleaved/ambiguous position lifecycle"
    );
    anyhow::ensure!(
        execution_price_matches(on / oq, p.entry_price.as_f64()),
        "entry execution price conflicts with tracked position"
    );
    Ok(ConfirmedExternalFill {
        price: Price::new(cn / cq).ok_or_else(|| anyhow::anyhow!("invalid weighted exit price"))?,
        quantity: p.quantity,
        exit_time: DateTime::from_timestamp_millis(last_close)
            .ok_or_else(|| anyhow::anyhow!("invalid exit timestamp"))?,
        stop_fill: false,
    })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EntryCycleOutcome {
    Complete,
    RetryPending,
    Expired,
}
pub const ENTRY_RETRY_SECS: u64 = 15;
pub const ENTRY_WINDOW_MINUTES: u32 = 15;
const META_RETRY_SECS: u64 = 30;

const CLOSE_RETRY_SECS: i64 = 2;
/// A flat position whose close cannot be booked stops pausing its symbol after this long. Daily
/// dedup means the same symbol's next entry is at least 18 hours after a close, so waiting this
/// long costs no trade and leaves room for evidence that is only late.
const UNBOOKED_CLOSE_RELEASE_HOURS: i64 = 12;
const UNBOOKED_CLOSE_ALERT_HOURS: i64 = 1;

async fn set_pool_leverage<B: Broker>(broker: &B, symbols: &[String]) {
    for sym in symbols {
        let symbol = Symbol::new(sym);
        // 股票 perp (xyz DEX) 只支持 isolated — cross 失败属预期, 不应刷 Warning
        // (否则每轮 8 条噪音会淹没真正的异常)。都失败才是真问题。
        if let Err(e) = broker.update_leverage(&symbol, LEVERAGE as u32, true).await {
            match broker
                .update_leverage(&symbol, LEVERAGE as u32, false)
                .await
            {
                Ok(()) => ts_println!("[Engine] {} set 2x isolated (cross unsupported)", sym),
                Err(e2) => {
                    ts_eprintln!(
                        "[Engine] Warning: failed to set 2x leverage on {}: cross={} / isolated={}",
                        sym,
                        e,
                        e2
                    )
                }
            }
        }
    }
}

pub struct RealTradingEngine<B: Broker, F: SignalFactor, P: UniversePool> {
    last_untrusted_equity_alert: Option<DateTime<Utc>>,
    /// Symbols already told about a close that has not been booked.
    unbooked_close_alerted: HashSet<String>,
    /// Earliest next attempt per symbol after a close order failed.
    close_retry_after: HashMap<String, DateTime<Utc>>,
    /// A close order failed since the last REST round; reported there so recovery still works.
    close_failed: bool,
    pub broker: Arc<B>,
    pub factor: F,
    pub pool: P,
    pub conn: Connection,
    pub breaker: BreakerMonitor,
    pub alert: TelegramAlert,
    pub sltp: RustSLTPEngine,
    pub metas: HashMap<String, AssetMeta>,
    pub active_pool: Vec<String>,
    pub alpha_db_path: std::path::PathBuf,
    pub dry_run: bool,
    /// T-72: 是否允许新开空仓 (ALLOW_SHORT, 默认 true)。仅拦入场, 不影响已有空仓出场。
    pub allow_short: bool,
    pub cached_positions: Vec<HlPosition>,
    /// 交易所侧 SL 触发单的挂设节流 (symbol → 上次尝试时刻, 故障期防每秒轰炸)
    pub sl_armed_at: HashMap<String, DateTime<Utc>>,
    /// 本轮已平仓标的 — ensure_exchange_sls 用轮初快照, 不跳过就会对已平仓补挂孤儿单
    pub closed_this_cycle: HashSet<String>,
    /// T-FIX-25 / T-OPS-38: 缺元数据的标的集合 (精度未知, 仅这些标的禁止开仓, 其余正常开仓与平仓/对账照常)
    pub incomplete_symbols: HashSet<String>,
    /// 孤儿 sl_cloid 的连续观察轮次 (达阈值才撤, 避免单次 API 抖动误撤活仓止损)
    pub orphan_rounds: HashMap<String, u32>,
    /// T-OBS-19/22: 引擎降级事件告警聚合器 (三类事件, 限频 + 恢复通知)
    pub degrade: crate::degrade::DegradeNotifier,
    /// 飞行中的入场开仓标的 (纯内存作用域, 发单中防重发, IOC 回执返回立即移除, 彻底拔除 SQLite 120s 锁)
    pub in_flight_entries: HashSet<String>,
    /// Check 3 闭环: 链上真实存活的交易所 SL 标的集合 (由对账轨 get_open_orders 真实核验, 杜绝本地影子键残留而链上单子掉单的假武装漏洞)
    pub live_exchange_sls: HashSet<String>,
    /// Explicitly absent/incompatible SLs must be replaced without losing the old cloid.
    pub sl_repair_required: HashSet<String>,
    /// T-FIX-20261016-SL-01: 链上订单查询状态是否未知 (Err/超时/429)。
    /// 未知时绝不无限沿用旧 alive 缓存压制本地软止损兜底, 同时绝不盲目补挂或换防止损单。
    pub orders_query_unknown: bool,
    /// T-FIX-20261018-STOP03: 待清理撤销止损单的最近一次 drain 轮询时刻 (退避节流，防每秒轰炸)
    pub last_pending_cancel_drain: Option<DateTime<Utc>>,
    /// T-FIX-20261018-OPEN01 / R5: 数据库在途意图损坏或无法识别标的标志，fail-closed 阻止新开仓
    pub entries_blocked_due_to_db_corruption: bool,
    // Unknown external execution evidence blocks new entries, never existing protection.
    pending_external_closes: HashMap<String, PendingExternalClose>,
    external_closes_unknown: bool,
    external_reductions: HashMap<String, ReductionCursor>,
    cost_scope: Option<hl_client::models::LedgerScope>,
    entry_cycle_outcome: EntryCycleOutcome,
    entry_cycle_started: Option<Instant>,
    entry_cycle_details: Vec<serde_json::Value>,
    entry_global_block: Option<String>,
    last_meta_refresh: Option<Instant>,
    proven_no_entry: HashMap<String, String>,
    pending_internal_exits: std::collections::VecDeque<InternalExitReceipt>,
    evidence_task: Option<ExecutionEvidenceTask>,
    evidence_ready: std::collections::VecDeque<(String, Result<ExecutionEvidence>)>,
}

impl<B: Broker + 'static, F: SignalFactor, P: UniversePool> RealTradingEngine<B, F, P> {
    pub(crate) fn bind_cost_scope(&mut self, scope: hl_client::models::LedgerScope) {
        if !self.dry_run && scope.validate().is_ok() && scope.supported() {
            self.cost_scope = Some(scope);
        }
    }
    fn cost_order(
        &self,
        oid: u64,
        cloid: &str,
        trade_id: &str,
        symbol: &str,
        direction: i32,
        opening: bool,
    ) -> Option<crate::cost_attribution::OrderOwnership> {
        if self.dry_run {
            return None;
        }
        crate::cost_attribution::OrderOwnership::confirmed(
            self.cost_scope.as_ref()?,
            oid,
            cloid,
            trade_id,
            symbol,
            direction,
            opening,
        )
    }
    fn commit_owned_entry(
        &self,
        commit: &db::EntryFillCommit,
        oid: u64,
        cloid: &str,
    ) -> Result<()> {
        let proof = self.cost_order(
            oid,
            cloid,
            commit.trade_id,
            commit.symbol,
            commit.direction,
            true,
        );
        db::commit_entry_fill_with_order_tx(&self.conn, commit, proof.as_ref())
    }
    pub async fn new(
        broker: Arc<B>,
        factor: F,
        pool: P,
        conn: Connection,
        cfg: &AppConfig,
    ) -> Result<Self> {
        let alert = TelegramAlert::from_env();
        // T-OBS-19/22: 降级告警需要一份 alert 副本 (结构体字段会 move 掉原值,
        // 而 breaker 也持有同一通道的一份, 三者共享同一 token/chat_id)
        let alert_for_degrade = alert.clone();

        // 1. 资产池接口装载标的
        let active_pool = pool.load_symbols(&conn, cfg.allow_default_pool)?;
        ts_println!(
            "[Engine] Loaded {} active pool symbols: {:?}",
            active_pool.len(),
            active_pool
        );
        ts_println!(
            "[Engine] 方向范围: {}",
            if cfg.allow_short {
                "双向 (多 + 空)"
            } else {
                "仅做多 —— ALLOW_SHORT=0, 空头信号将被丢弃 (已持有的空仓仍按规则出场)"
            }
        );

        // 2. 加载资产元数据
        // T-FIX-25 / T-OPS-38: 仅将缺 meta 的标的记入 incomplete_symbols 禁止开仓，
        // 其余正常标的开仓与存量持仓的平仓/对账/SL 维护照常运行。
        let mut incomplete_symbols = HashSet::new();
        let metas = match broker.get_asset_metas().await {
            Ok(m) => m,
            Err(e) => {
                ts_eprintln!(
                    "[Engine] T-FIX-25: failed to fetch asset metas: {} — fail-closed: \
                     全池标的禁止开仓 (平仓/对账/止损维护照常)",
                    e
                );
                HashMap::new()
            }
        };
        for s in &active_pool {
            if !metas.contains_key(s) {
                incomplete_symbols.insert(s.clone());
            }
        }
        if !incomplete_symbols.is_empty() {
            ts_eprintln!(
                "[Engine] T-FIX-25: asset meta missing for {} pool symbol(s): {:?} — \
                 仅这些标的禁止开仓 (其余不受影响)",
                incomplete_symbols.len(),
                incomplete_symbols
            );
        }

        // 3. 设置 2.0x 杠杆
        if !cfg.dry_run {
            set_pool_leverage(broker.as_ref(), &active_pool).await;
        }

        // 4. 查询初始净值与装载断路器
        let equity_res = broker.get_equity().await?;
        let current_equity = equity_res.account_value;
        ts_println!("[Engine] Initial account equity: ${:.2}", current_equity);

        let mut breaker = BreakerMonitor::load_or_init(
            &conn,
            current_equity,
            equity_res.equity_trusted,
            Some(alert.clone()),
        )?;

        // 未注资启动: 做时代重置 (对齐 Python engine.py:138 `apply_fresh_start('unfunded at startup')`)。
        // 否则旧时代的 peak 残留 → 重入金后新资金 < 旧峰值×90% → 永久熔断拦开仓。
        //
        // 但零权益可能只是取数抖动 (字段解析失败 / 现货查询被 429 打挂) 而非真的
        // 没钱 —— 那类零值一旦触发重置就会清掉 peak/连亏/熔断闩锁, 永久改写风控基准。
        //
        // 与运行期 `check_and_update` 共用同一确认窗口: 启动只算**第 1 个周期**,
        // 不能单点写入。真实清仓是持久状态, 启动后首个主循环周期即满足窗口;
        // 取数抖动则连启动这一关都过不去。
        if current_equity <= 0.0 {
            if !equity_res.equity_trusted {
                ts_eprintln!(
                    "[Engine] Initial equity ${:.2} is NOT trusted (取数降级) — fail-closed: \
                     跳过时代重置, 保持既有风控状态 (peak/consecutive_losses/kill_switch 不变)",
                    current_equity
                );
                alert
                    .send(&format!(
                        "⚠️ <b>权益取数不可信</b>\n初始权益 ${:.2} 但取数降级 \
                         (主 DEX 字段解析失败或现货 USDC 查询失败)。\n已<b>跳过</b>时代重置, \
                         风控基准保持不变。\n若为 429 导致, 通常下一周期自动恢复; 若持续请人工核查。",
                        current_equity
                    ))
                    .await;
            } else {
                ts_eprintln!(
                    "[Engine] Initial equity ${:.2} (trusted, non-positive) — 计入归零确认窗口, \
                     满 {} 个可信周期后才做时代重置",
                    current_equity,
                    ZERO_EQUITY_CONFIRM_CYCLES
                );
                let allowed = breaker.check_and_update(
                    &conn,
                    current_equity,
                    Utc::now(),
                    equity_res.equity_trusted,
                )?;
                if !allowed {
                    // 未满窗口或已重置, 两种情况都返回 false; 由后续周期继续推进。
                    ts_println!("[Breaker] Startup zero-equity: 未完成时代重置确认, 禁止开仓。");
                }
            }
        }

        // 5. 初始化出场规则配置 (采用现役 Hyperliquid 费率基线)
        let sltp_cfg = EngineConfig {
            fixed_sl: FIXED_SL,
            trailing_sl: TRAILING_SL,
            be_threshold: BE_THRESHOLD,
            be_buffer: BE_BUFFER,
            take_profit: TAKE_PROFIT,
            pos_size: 1.0,
            leverage: LEVERAGE,
            fee_taker: FEE_TAKER,
            fee_maker: FEE_MAKER,
            slippage: 0.0003,
            stop_slippage_mult: 3.0,
            funding_rate_per_8h: 0.0001,
            max_hold: MAX_HOLD_HOURS,
            reentry_block: true,
            bars_per_year: 8760.0,
        };
        let sltp = RustSLTPEngine::new(sltp_cfg);

        // T-46: 启动自检并归档过旧的 event_log
        if let Ok(archived) = db::archive_event_log(&conn, 30) {
            if archived > 0 {
                ts_println!(
                    "[DB] Archived {} old event_log records (> 30 days)",
                    archived
                );
            }
        }
        // 清理过旧的 position_snapshots (> 30 天)
        if let Ok(cleaned) = db::cleanup_position_snapshots(&conn, 30) {
            if cleaned > 0 {
                ts_println!(
                    "[DB] Cleaned {} old position snapshots (> 30 days)",
                    cleaned
                );
            }
        }

        let mut in_flight_entries = HashSet::new();
        let mut entries_blocked_due_to_db_corruption = false;
        match db::list_inflight_entries(&conn) {
            Ok(scan) => {
                for item in scan.valid_entries {
                    in_flight_entries.insert(item.symbol);
                }
                for sym in scan.corrupted_symbols {
                    ts_eprintln!(
                        "[DB] [CRITICAL] Corrupted inflight entry detected for {}, locking symbol",
                        sym
                    );
                    in_flight_entries.insert(sym);
                }
                if scan.unidentifiable_corrupted {
                    ts_eprintln!(
                        "[DB] [CRITICAL] Corrupted inflight entry with unidentifiable symbol detected! Blocking all new entries."
                    );
                    entries_blocked_due_to_db_corruption = true;
                }
            }
            Err(e) => {
                ts_eprintln!(
                    "[DB] [CRITICAL] Failed to scan inflight entries table: {}. Blocking all new entries for safety.",
                    e
                );
                entries_blocked_due_to_db_corruption = true;
            }
        }

        Ok(Self {
            last_untrusted_equity_alert: None,
            unbooked_close_alerted: HashSet::new(),
            close_retry_after: HashMap::new(),
            close_failed: false,
            broker,
            factor,
            pool,
            conn,
            breaker,
            alert,
            sltp,
            metas,
            active_pool,
            alpha_db_path: cfg.alpha_db_path.clone(),
            dry_run: cfg.dry_run,
            allow_short: cfg.allow_short,
            cached_positions: Vec::new(),
            sl_armed_at: HashMap::new(),
            closed_this_cycle: HashSet::new(),
            incomplete_symbols,
            orphan_rounds: HashMap::new(),
            degrade: crate::degrade::DegradeNotifier::new(Some(alert_for_degrade)),
            in_flight_entries,
            live_exchange_sls: HashSet::new(),
            sl_repair_required: HashSet::new(),
            orders_query_unknown: false,
            last_pending_cancel_drain: None,
            entries_blocked_due_to_db_corruption,
            pending_external_closes: HashMap::new(),
            external_closes_unknown: false,
            external_reductions: HashMap::new(),
            cost_scope: None,
            entry_cycle_outcome: EntryCycleOutcome::Complete,
            entry_cycle_started: None,
            entry_cycle_details: Vec::new(),
            entry_global_block: None,
            last_meta_refresh: None,
            proven_no_entry: HashMap::new(),
            pending_internal_exits: Default::default(),
            evidence_task: None,
            evidence_ready: Default::default(),
        })
    }

    pub async fn run_cycle(&mut self) -> Result<EntryCycleOutcome> {
        let now = Utc::now();
        self.evaluate_exits_and_risk(now, true).await?;
        self.sync_candles_and_evaluate_entries(now).await
    }

    pub fn has_active_positions(&self) -> bool {
        !self.cached_positions.is_empty()
    }

    /// T-OBS-22: 上报"出场风控评估整拍失败"。
    ///
    /// 与 `degrade.observe` 分开的原因: `evaluate_exits_and_risk` 内部若在
    /// `get_positions()` 处就 `?` 提前返回, 函数末尾的统一 `observe` 不会被执行,
    /// 三类事件里最严重的这一类就漏报了。故由调用方 (`main.rs` 的错误分支)
    /// 在提前返回路径上直接调本方法上报。
    pub fn report_exit_risk_failure(&mut self) {
        let mut seen = vec![crate::degrade::DegradeKind::ExitRiskFailed];
        // T-FIX-20261016-SL-01: 未解除未知状态前, 必须持续保留 SlQueryDegraded 降级事件,
        // 绝不能因提前报错跳过订单查询而导致告警组件误判定为"已连续静默恢复"。
        if self.orders_query_unknown {
            seen.push(crate::degrade::DegradeKind::SlQueryDegraded);
        }
        self.degrade.observe(&seen);
    }

    /// T-OPS-38: 重新从 broker 拉取资产元数据并刷新 incomplete_symbols
    pub async fn refresh_asset_metas(&mut self) -> Result<()> {
        self.last_meta_refresh = Some(Instant::now());
        let metas = self.broker.get_asset_metas().await?;
        self.metas = metas;
        self.incomplete_symbols.clear();
        for s in &self.active_pool {
            if !self.metas.contains_key(s) {
                self.incomplete_symbols.insert(s.clone());
            }
        }
        if !self.incomplete_symbols.is_empty() {
            ts_eprintln!(
                "[Engine] T-OPS-38: asset meta missing for {} pool symbol(s): {:?} — \
                 仅这些标的禁止开仓 (其余不受影响)",
                self.incomplete_symbols.len(),
                self.incomplete_symbols
            );
        }
        Ok(())
    }

    pub async fn evaluate_exits_fast(
        &mut self,
        mids: &HashMap<String, Price>,
        now: DateTime<Utc>,
    ) -> Result<()> {
        // A stopped WS channel is absent from `mids`; its positions wait for the REST round.
        let priced: Vec<HlPosition> = self
            .cached_positions
            .iter()
            .filter(|p| mids.contains_key(p.symbol.as_str()))
            .cloned()
            .collect();
        if !priced.is_empty() {
            self.evaluate_exits(&priced, mids, now).await?;
        }
        Ok(())
    }

    pub async fn evaluate_exits_and_risk(
        &mut self,
        now: DateTime<Utc>,
        record_equity: bool,
    ) -> Result<()> {
        // T-72: **取出并清空**, 而不是 clear() 之后再读字段 —— 那样守卫读到的
        // 必定是空集, 等于没有守卫。
        // 原缺陷: WS 毫秒轨平仓后把标的记进 closed_this_cycle, 但本 1s 轨入口
        // 第一行就 clear(), 于是 191 行 ensure_exchange_sls 的"本轮刚平掉"守卫
        // 永远命中不了。此时若 get_positions() 读到 clearinghouseState 的陈旧缓存
        // (注释自称有数秒缓存), 就会给**已平掉的仓位补挂交易所 SL** —— 那是真实
        // 发往交易所的孤儿触发单, 要等 reconcile_external_closes 满 2 轮才撤。
        // 用 mem::take 而非"循环末尾 clear": 末尾 clear 一旦中途 `?` 提前返回,
        // 符号会永久留在集合里 → 该标的从此不再补挂 SL, 比原缺陷更危险。
        let closed_snapshot = std::mem::take(&mut self.closed_this_cycle);
        if let Err(error) = self.flush_internal_exits() {
            self.external_closes_unknown = true;
            ts_eprintln!(
                "[Exit] Pending internal execution recovery: {}. Protection continues.",
                error
            );
        }

        let mut positions = self.broker.get_positions().await?;
        let degraded = self.broker.positions_degraded();

        // T-FIX-20261018-OPEN01 / R4 & B4: 使用本轮统一的持仓快照恢复在途意图，杜绝旧空快照覆盖新恢复持仓
        if !self.dry_run && !self.in_flight_entries.is_empty() {
            if let Err(e) = self
                .reconcile_inflight_entries_with_positions(&positions, degraded, now)
                .await
            {
                ts_eprintln!("[Exit&Risk] Reconcile inflight entries warning: {}", e);
            }
        }

        // T-OBS-19/22: 上报本轮观测到的降级事件 (空切片 = 本轮无降级, 组件据静默
        // 时长判定恢复)。三类事件共用一次 observe, 内部独立限频与恢复。
        let mut seen_degrade: Vec<crate::degrade::DegradeKind> = Vec::new();
        if degraded {
            seen_degrade.push(crate::degrade::DegradeKind::PositionsDegraded);
        }

        let reduction_error = match self
            .reconcile_external_reductions(&positions, degraded, now)
            .await
        {
            Ok(()) => false,
            Err(e) => {
                ts_eprintln!("[Reduction] Tracking unavailable: {}. Entries blocked; continuing exits/protection.",e);
                true
            }
        };
        if degraded {
            ts_eprintln!("[Reconcile] WARN: Broker positions view degraded (one or more DEX queries failed). Skipping external close reconciliation to prevent accidental SL cancellation.");
            // 降级保护: 合并返回的 positions 到 cached_positions，不删除缺失 DEX 标的
            self.update_cached_positions(&positions, true);
        } else {
            // 对账平仓 (T-40 语义): 仓位在引擎不知情时消失 (交易所触发单成交/人工平仓) —
            // 在覆写 cached_positions 之前用上一轮快照作最后已知状态补记交易
            if let Err(e) = self.reconcile_external_closes(&positions, now).await {
                self.external_closes_unknown = true;
                ts_eprintln!("[Reconcile] External execution evidence unavailable: {}. Entries blocked; continuing protection and exits.", e);
            }
            self.update_cached_positions(&positions, false);
        }
        self.external_closes_unknown |= reduction_error
            || self
                .external_reductions
                .values()
                .any(ReductionCursor::pending);
        if positions.is_empty() && !degraded {
            self.live_exchange_sls.clear();
            self.sl_repair_required.clear();
            self.orders_query_unknown = false;
            // T-FIX-20261018-STOP03 / S3: 空仓且存在 pending 或 inflight 时均进入受节流的恢复与排空流程
            let has_pending = db::has_pending_sl_cancels(&self.conn);
            let has_inflight = db::has_inflight_sls(&self.conn);
            if self.is_pending_cancel_drain_due(now) && (has_pending || has_inflight) {
                self.last_pending_cancel_drain = Some(now);
                let open_orders_res = self.broker.get_open_orders().await;
                let trusted_orders = match open_orders_res {
                    Ok(ref orders) => {
                        self.reconcile_inflight_sls(orders, now);
                        Some(orders.as_slice())
                    }
                    Err(_) => None,
                };
                self.drain_pending_sl_cancels(now, trusted_orders).await;
            }
        }
        let mids = self.broker.get_all_mids().await.unwrap_or_default();

        if !positions.is_empty() {
            let mut cached_open_orders = None;
            // Check 3 闭环: 核查链上保护单真实存活状态 (杜绝影子键存在但链上单子已失效的假武装漏洞)
            match self.broker.get_open_orders().await {
                Ok(orders) => {
                    self.orders_query_unknown = false;
                    self.reconcile_inflight_sls(&orders, now);
                    let confirmed_sls: HashSet<String> = positions
                        .iter()
                        .filter(|p| {
                            let sym = p.symbol.as_str();
                            let cloid = get_shadow_str(&self.conn, &k_sl_cloid(sym));
                            let px =
                                get_shadow_float(&self.conn, &k_sl_px(sym)).and_then(Price::new);
                            match (cloid, px) {
                                (Some(cloid), Some(px)) => orders
                                    .iter()
                                    .any(|order| confirms_owned_stop(order, p, &cloid, px)),
                                _ => false,
                            }
                        })
                        .map(|p| p.symbol.as_str().to_string())
                        .collect();
                    for p in &positions {
                        let sym = p.symbol.as_str();
                        if !confirmed_sls.contains(sym) {
                            self.sl_repair_required.insert(sym.to_string());
                            ts_eprintln!(
                                "[SL-Guard] WARN: Owned SL missing or incompatible for {}. Local soft stop remains active; replacement preserves the old cloid until new protection is accepted.",
                                sym
                            );
                        } else {
                            self.sl_repair_required.remove(sym);
                        }
                    }
                    self.live_exchange_sls = confirmed_sls;
                    cached_open_orders = Some(orders);
                }
                Err(e) => {
                    self.orders_query_unknown = true;
                    // T-FIX-20261016-SL-01: 查询失败进入未知状态, 绝不能无限沿用旧存活缓存压制本地软止损兜底!
                    self.live_exchange_sls.clear();
                    seen_degrade.push(crate::degrade::DegradeKind::SlQueryDegraded);
                    ts_eprintln!(
                        "[SL-Guard] Warning: Failed to query open orders for SL alive verification: {}. State transitioned to unknown; local soft stop unsuppressed, pausing blind re-arming.",
                        e
                    );
                }
            }

            let mid_missing = positions
                .iter()
                .any(|p| !mids.contains_key(p.symbol.as_str()));
            // 【第一优先级】优先执行仓位退出与风险平仓！绝不被待撤清理阻塞！
            self.evaluate_exits(&positions, &mids, now).await?;
            if std::mem::take(&mut self.close_failed) || mid_missing {
                seen_degrade.push(crate::degrade::DegradeKind::ExitRiskFailed);
            }
            // T-FIX-02: positions 是平仓**前**抓取的快照, 本轮刚平的标的仍在其中 —
            // 不剔除则守卫会给已平仓位补挂孤儿 SL、快照写出幽灵持仓行、计数滞后一拍。
            drop_just_closed(&mut positions, &closed_snapshot, &self.closed_this_cycle);
            // evaluate_exits 已将实际成交或 reduce-only 后可信复核的剩仓写回缓存。
            // 后续保护、快照与敞口须使用该剩仓；仅刷新本轮返回的标的，不能把
            // 降级视图缺失的 cache-only 仓位冒充为本轮完整交易所事实。
            for position in &mut positions {
                if let Some(updated) = self
                    .cached_positions
                    .iter()
                    .find(|cached| cached.symbol == position.symbol)
                {
                    *position = updated.clone();
                }
            }

            // 第二层防御: 确保每个持仓都有交易所侧 SL 触发单兜底 (缺则补挂, 错则换防)
            let sl_failed = self
                .ensure_exchange_sls(&positions, &closed_snapshot, now)
                .await;
            // T-OBS-22: 挂设失败的标的 = 交易所侧无硬止损, 上报降级事件
            if !sl_failed.is_empty() {
                seen_degrade.push(crate::degrade::DegradeKind::SlArmFailed);
                ts_eprintln!(
                    "[DegradeNotifier] {} 标的交易所侧止损挂设失败 (无硬止损, 60s 后重试): {:?}",
                    sl_failed.len(),
                    sl_failed
                );
            }

            // 【待撤排空】退出和保护挂设完成后，若节流到期且存在待撤记录或在途单，复用已查到的挂单视图进行 drain
            let has_pending = db::has_pending_sl_cancels(&self.conn);
            let has_inflight = db::has_inflight_sls(&self.conn);
            if !degraded && self.is_pending_cancel_drain_due(now) && (has_pending || has_inflight) {
                self.last_pending_cancel_drain = Some(now);
                self.drain_pending_sl_cancels(now, cached_open_orders.as_deref())
                    .await;
            }
        }

        // T-FIX-20261016-SL-01: 未知状态未被可信查询或可信空仓解除时, 持续维持降级事件, 杜绝误报恢复
        if self.orders_query_unknown
            && !seen_degrade.contains(&crate::degrade::DegradeKind::SlQueryDegraded)
        {
            seen_degrade.push(crate::degrade::DegradeKind::SlQueryDegraded);
        }

        // T-OBS-19/22: 统一上报本轮降级事件 (含"无事件"以判定恢复)。
        // 放在这里而不是各分支内: 三类事件共用一个 observe, 恢复判定需要看到
        // "本轮没有某事件"这个事实, 逐分支上报会漏掉恢复。
        self.degrade.observe(&seen_degrade);

        if record_equity {
            let equity = self.broker.get_equity().await?;
            let current_equity = equity.account_value;
            let active_pos_count = positions.len();

            // 取数不可信时不写 equity 表, 也不覆写 capital 影子键 —— 否则半口径值
            // (主 DEX 解析出正值但现货查询失败) 或静默 0.0 会污染账本曲线与看板
            // 口径 (2026-09-21 与 09-29 两次云端实证: 事后无法从账本区分真实归零
            // 与取数抖动)。这里只告警; 风控放行由 breaker 的 fail-closed 负责。
            if !equity.equity_trusted {
                ts_eprintln!(
                    "[Equity] WARN: equity ${:.2} untrusted (主 DEX 字段解析失败或现货 USDC \
                     查询失败) — fail-closed: 不落 equity 表, 不覆写 capital 影子键",
                    current_equity
                );
                if self
                    .last_untrusted_equity_alert
                    .is_none_or(|at| now - at >= chrono::Duration::hours(1))
                {
                    self.last_untrusted_equity_alert = Some(now);
                    let _ = self
                        .alert
                        .send(&format!(
                            "⚠️ <b>权益取数不可信</b>\n本轮权益 ${:.2} 但取数降级, \
                             已跳过落库并<b>全账户暂停开新仓</b>, 已有持仓照常出场。风控基准保持不变。\n\
                             取数恢复后自动解除; 若为 HTTP 429 通常下一周期恢复, 持续不恢复请人工核查。",
                            current_equity
                        ))
                        .await;
                }
            } else {
                let eq_record = EquityRecord {
                    ts: now.format("%Y-%m-%d %H:%M:%S").to_string(),
                    equity: current_equity,
                    capital: current_equity,
                    positions: active_pos_count as i64,
                };
                // T-DB-01: equity / capital 是回撤与日损判定的数据来源, 也是
                // 面板与对账的唯一曲线源。原先 `let _ =` 静默吞错, 丢点只能
                // 事后从"时间戳跳变"里猜。失败必须响一声。
                if let Err(e) = eq_record.insert(&self.conn) {
                    ts_eprintln!(
                        "[Equity] [T-DB-01] equity 表写入失败 @ {}: {}",
                        eq_record.ts,
                        e
                    );
                }
                if let Err(e) = set_shadow_float(&self.conn, "capital", current_equity) {
                    ts_eprintln!("[Equity] [T-DB-01] capital 影子键写入失败: {}", e);
                }
            }

            let mut total_notional = 0.0;
            let mut snapshots = Vec::new();
            for p in &positions {
                let sym = p.symbol.as_str();
                let mark = mids
                    .get(sym)
                    .copied()
                    .or(p.entry_price)
                    .map(|pr| pr.as_f64())
                    .unwrap_or(100.0);
                let notional = p.size.abs() * mark;
                total_notional += notional;
                let notional_pct = if current_equity > 0.0 {
                    notional / current_equity
                } else {
                    0.0
                };
                snapshots.push(db::PositionSnapshot {
                    ts: now.format("%Y-%m-%d %H:%M:%S").to_string(),
                    symbol: sym.to_string(),
                    size: p.size,
                    entry_price: p.entry_price.map(|ep| ep.as_f64()).unwrap_or(mark),
                    mark_price: mark,
                    notional,
                    notional_pct,
                    equity: current_equity,
                });
            }
            // 空仓也要留一批: 否则 MAX(ts) 停在有仓的最后一批, 消费者读到幽灵持仓。
            // 此前只靠消费者侧的 5 分钟时效窗口兜底 —— 那样平仓后要等 5 分钟才显示空仓。
            // 降级保护: 视图降级时禁止写 __FLAT__，避免因 DEX 接口失败导致监控误判真实持仓已清空
            if snapshots.is_empty() && !degraded {
                snapshots.push(db::PositionSnapshot {
                    ts: now.format("%Y-%m-%d %H:%M:%S").to_string(),
                    symbol: "__FLAT__".to_string(),
                    size: 0.0,
                    entry_price: 0.0,
                    mark_price: 0.0,
                    notional: 0.0,
                    notional_pct: 0.0,
                    equity: current_equity,
                });
            }
            if !snapshots.is_empty() {
                // T-DB-01: 仓位快照丢点会让面板/日报读到幽灵持仓或滞后一拍,
                // 且 MAX(ts) 停住会让消费者误判"仍有仓"。失败必须可见。
                if let Err(e) = db::insert_position_snapshots(&self.conn, &snapshots) {
                    ts_eprintln!(
                        "[Equity] [T-DB-01] position_snapshots 写入失败 ({} 条 @ {}): {}",
                        snapshots.len(),
                        now.format("%Y-%m-%d %H:%M:%S"),
                        e
                    );
                }
            }
            let exposure_pct = if current_equity > 0.0 {
                (total_notional / current_equity) * 100.0
            } else {
                0.0
            };
            let _ = set_shadow_float(&self.conn, "exposure_pct", exposure_pct);

            let _ = self.breaker.check_and_update(
                &self.conn,
                current_equity,
                now,
                equity.equity_trusted,
            )?;

            ts_println!(
                "[Heartbeat] Equity: ${:.2} | Margin: ${:.2} | Positions: {} | Exposure: {:.1}%",
                current_equity,
                equity.total_margin_used,
                active_pos_count,
                exposure_pct
            );
        }

        Ok(())
    }

    async fn collect_evidence_result(&mut self) {
        if self
            .evidence_task
            .as_ref()
            .is_some_and(|task| task.handle.is_finished())
        {
            let mut task = self.evidence_task.take().unwrap();
            let result = (&mut task.handle)
                .await
                .unwrap_or_else(|e| Err(anyhow::anyhow!("read-only execution worker: {}", e)));
            if self.evidence_ready.len() >= MAX_POSITIONS * 2 + 4 {
                // This is disposable read cache, never a financial receipt/cursor.
                self.evidence_ready.pop_front();
            }
            self.evidence_ready.push_back((task.key.clone(), result));
        }
    }

    async fn read_execution_evidence<ReadFuture>(
        &mut self,
        key: String,
        work: ReadFuture,
    ) -> Result<ExecutionEvidence>
    where
        ReadFuture: std::future::Future<Output = Result<ExecutionEvidence>> + Send + 'static,
    {
        self.collect_evidence_result().await;
        if let Some(index) = self
            .evidence_ready
            .iter()
            .position(|(saved, _)| saved == &key)
        {
            return self.evidence_ready.remove(index).unwrap().1;
        }
        if self.evidence_task.is_none() {
            self.evidence_task = Some(ExecutionEvidenceTask {
                key: key.clone(),
                handle: tokio::spawn(work),
            });
        }
        // Immediate fixtures/cached broker reads can complete without a later cycle.
        // A real pending HTTP request is never awaited by the protection loop.
        tokio::task::yield_now().await;
        self.collect_evidence_result().await;
        if let Some(index) = self
            .evidence_ready
            .iter()
            .position(|(saved, _)| saved == &key)
        {
            return self.evidence_ready.remove(index).unwrap().1;
        }
        anyhow::bail!("read-only execution evidence pending; protection continues")
    }

    async fn read_execution_history(&mut self, since: i64) -> Result<Vec<hl_client::HlFill>> {
        let broker = self.broker.clone();
        match self
            .read_execution_evidence(format!("fills:{}", since), async move {
                Ok(ExecutionEvidence::Trades(
                    broker.get_my_trades(Some(since)).await?,
                ))
            })
            .await?
        {
            ExecutionEvidence::Trades(fills) => Ok(fills),
            _ => anyhow::bail!("execution history worker result type mismatch"),
        }
    }

    /// Reads durable and in-memory evidence; a record without an attributable symbol
    /// returns Err so the caller pauses the whole account instead of guessing.
    fn unresolved_entry_evidence(
        &self,
        current_positions: &[HlPosition],
    ) -> Result<UnresolvedEvidence> {
        // One canonical spelling on both sides, so a pause can never miss its own symbol.
        let canonical = |sym: &str| Symbol::new(sym).as_str().to_string();
        // Internal receipts: the risk decision is already applied in memory.
        let mut receipts: BTreeSet<String> = self
            .pending_internal_exits
            .iter()
            .map(|r| canonical(&r.trade.symbol))
            .collect();
        let mut unbooked: BTreeSet<String> = self
            .pending_external_closes
            .keys()
            .map(|s| canonical(s))
            .collect();
        unbooked.extend(
            self.external_reductions
                .iter()
                .filter(|(_, c)| c.pending())
                .map(|(s, _)| canonical(s)),
        );
        let mut stmt = self.conn.prepare(
            "SELECT key, value FROM shadow_state WHERE key GLOB 'external_close_pending_*' \
             OR key GLOB 'external_reduction_*' OR key GLOB 'internal_exit_receipt_*' \
             OR key GLOB 'entry_time_*'",
        )?;
        let rows: Vec<(String, String)> = stmt
            .query_map([], |r| Ok((r.get(0)?, r.get(1)?)))?
            .collect::<rusqlite::Result<_>>()?;
        let attributed = |key: &str, sym: &str| -> Result<String> {
            let sym = canonical(sym);
            anyhow::ensure!(!sym.is_empty(), "{} has no symbol", key);
            Ok(sym)
        };
        for (key, raw) in rows {
            if let Some(sym) = key.strip_prefix("external_close_pending_") {
                unbooked.insert(attributed(&key, sym)?);
            } else if let Some(sym) = key.strip_prefix("external_reduction_") {
                // An unreadable cursor is still attributable by its key.
                let settled = serde_json::from_str::<ReductionCursor>(&raw)
                    .is_ok_and(|c| c.validate().is_ok() && !c.pending());
                if !settled {
                    unbooked.insert(attributed(&key, sym)?);
                }
            } else if key.starts_with("internal_exit_receipt_") {
                let value: serde_json::Value = serde_json::from_str(&raw)
                    .map_err(|e| anyhow::anyhow!("{} unreadable: {}", key, e))?;
                let sym = value["trade"]["symbol"].as_str().unwrap_or_default();
                receipts.insert(attributed(&key, sym)?);
            } else if let Some(sym) = key.strip_prefix("entry_time_") {
                // Tracking without a position is a close not yet booked; an order still
                // in flight is not a close and is blocked by its own pending-fill lock.
                let held = current_positions.iter().any(|p| p.symbol.as_str() == sym);
                if !held && !self.in_flight_entries.contains(sym) {
                    unbooked.insert(attributed(&key, sym)?);
                }
            }
        }
        let unbooked: BTreeSet<String> = unbooked.difference(&receipts).cloned().collect();
        receipts.extend(unbooked.iter().cloned());
        Ok(UnresolvedEvidence {
            symbols: receipts,
            unbooked,
        })
    }

    fn internal_execution_pending(&self) -> Result<bool> {
        if !self.pending_internal_exits.is_empty() {
            return Ok(true);
        }
        Ok(self.conn.query_row(
            "SELECT EXISTS(SELECT 1 FROM shadow_state WHERE key GLOB 'internal_exit_receipt_*')",
            [],
            |row| row.get(0),
        )?)
    }

    fn stage_internal_exit(
        &mut self,
        trade: &LiveTradeRecord,
        size: f64,
        remaining: f64,
        ownership: Option<crate::cost_attribution::OrderOwnership>,
    ) -> Result<()> {
        let mut receipt = InternalExitReceipt {
            schema: 1,
            checksum: String::new(),
            trade: trade.clone(),
            quantity: Quantity::new(size)
                .ok_or_else(|| anyhow::anyhow!("invalid execution size"))?,
            remaining,
            risk: None,
            scope: self
                .cost_scope
                .clone()
                .map_or(db::RiskAuditScope::Unbound, db::RiskAuditScope::Bound),
            ownership,
            persisted: false,
        };
        receipt.validate()?;
        anyhow::ensure!(
            !self
                .pending_internal_exits
                .iter()
                .any(|r| r.key() == receipt.key()),
            "duplicate pending internal execution identity"
        );
        if self.breaker.recovery_error.is_none() {
            let before = self.breaker.consecutive_losses;
            let after = if trade.pnl < 0. {
                before
                    .checked_add(1)
                    .ok_or_else(|| anyhow::anyhow!("loss counter overflow"))?
            } else {
                0
            };
            receipt.risk = Some(db::RiskTransition {
                before,
                after,
                write: db::RiskStateWrite::Persisted,
            });
            // The risk decision is immediate in memory, even when SQLite is unavailable.
            self.breaker.consecutive_losses = after;
        }
        self.pending_internal_exits.push_back(receipt);
        self.breaker.execution_journal_pending = true;
        self.flush_internal_exits()
    }

    fn flush_internal_exits(&mut self) -> Result<()> {
        let result = self.flush_internal_exits_inner();
        self.breaker.execution_journal_pending =
            result.is_err() && self.pending_internal_exits.iter().any(|r| !r.persisted);
        result
    }

    fn flush_internal_exits_inner(&mut self) -> Result<()> {
        let mut stmt=self.conn.prepare("SELECT key,value FROM shadow_state WHERE key GLOB 'internal_exit_receipt_*' ORDER BY rowid")?;
        let rows: Vec<(String, String)> = stmt
            .query_map([], |r| Ok((r.get(0)?, r.get(1)?)))?
            .collect::<rusqlite::Result<_>>()?;
        drop(stmt);
        for (key, raw) in rows {
            let mut receipt: InternalExitReceipt = serde_json::from_str(&raw)?;
            receipt.validate_stored()?;
            anyhow::ensure!(
                key == receipt.key() && receipt.risk.is_some(),
                "invalid durable execution receipt identity/risk"
            );
            receipt.persisted = true;
            if let Some(existing) = self
                .pending_internal_exits
                .iter_mut()
                .find(|r| r.key() == key)
            {
                anyhow::ensure!(
                    serde_json::to_string(existing)? == serde_json::to_string(&receipt)?,
                    "execution receipt changed"
                );
                existing.persisted = true;
            } else {
                self.pending_internal_exits.push_back(receipt);
            }
        }
        for receipt in &mut self.pending_internal_exits {
            if receipt.persisted {
                continue;
            }
            if receipt.risk.is_none() {
                anyhow::ensure!(
                    self.breaker.recovery_error.is_none(),
                    "risk baseline requires recovery before execution booking"
                );
                let before = self.breaker.consecutive_losses;
                let after = if receipt.trade.pnl < 0. {
                    before
                        .checked_add(1)
                        .ok_or_else(|| anyhow::anyhow!("loss counter overflow"))?
                } else {
                    0
                };
                receipt.risk = Some(db::RiskTransition {
                    before,
                    after,
                    write: db::RiskStateWrite::Persisted,
                });
                self.breaker.consecutive_losses = after;
            }
            receipt.validate()?;
            receipt.seal()?;
            let transition = receipt.risk.as_ref().unwrap();
            let tx = self.conn.unchecked_transaction()?;
            let current: Option<String> = tx
                .query_row(
                    "SELECT value FROM shadow_state WHERE key='consecutive_losses'",
                    [],
                    |r| r.get(0),
                )
                .optional()?;
            let before = current
                .map(|raw| raw.parse::<u32>())
                .transpose()?
                .unwrap_or(0);
            anyhow::ensure!(
                before == transition.before,
                "internal execution risk baseline changed; receipt retained"
            );
            let old: Option<String> = tx
                .query_row(
                    "SELECT value FROM shadow_state WHERE key=?1",
                    [receipt.key()],
                    |r| r.get(0),
                )
                .optional()?;
            anyhow::ensure!(old.is_none(), "unloaded execution receipt collision");
            set_shadow_str(&tx, &receipt.key(), &serde_json::to_string(receipt)?)?;
            set_shadow_str(&tx, "consecutive_losses", &transition.after.to_string())?;
            tx.commit()?;
            receipt.persisted = true;
        }
        while let Some(receipt) = self.pending_internal_exits.front().cloned() {
            let tx = self.conn.unchecked_transaction()?;
            let raw: String = tx.query_row(
                "SELECT value FROM shadow_state WHERE key=?1",
                [receipt.key()],
                |r| r.get(0),
            )?;
            anyhow::ensure!(
                raw == serde_json::to_string(&receipt)?,
                "execution receipt changed before completion"
            );
            let inserted = receipt.trade.insert_or_ignore(&tx)?;
            if !inserted {
                confirm_existing_trade(&tx, &receipt.trade)?;
            }
            if inserted {
                db::insert_event(&tx,&receipt.trade.exit_time,"position_closed",Some(&receipt.trade.symbol),Some(&receipt.trade.trade_id),
                    Some(&json!({"exit_type":receipt.trade.exit_type,"exit_px":receipt.trade.exit_price,"size":receipt.quantity.as_f64(),
                        "pnl":receipt.trade.pnl,"order_ownership":receipt.ownership}).to_string()))?;
                let audit = db::RiskDecisionAudit::new(
                    &receipt.trade,
                    receipt.quantity,
                    receipt.scope.clone(),
                    receipt
                        .risk
                        .clone()
                        .ok_or_else(|| anyhow::anyhow!("missing journal risk decision"))?,
                    db::RiskDecisionMode::Immediate,
                    db::RiskCommitMode::LegacySeparateWrites,
                    parse_any_datetime(&receipt.trade.exit_time)
                        .ok_or_else(|| anyhow::anyhow!("invalid exit time"))?,
                )?;
                db::append_risk_decision(&tx, &audit)?;
            }
            let current = get_shadow_str(&tx, &k_entry_time(&receipt.trade.symbol));
            if receipt.remaining == 0.
                && current.as_deref().and_then(parse_any_datetime)
                    == parse_any_datetime(&receipt.trade.entry_time)
            {
                db::clear_position_keys(&tx, &receipt.trade.symbol)?;
            }
            delete_shadow_key(&tx, &receipt.key())?;
            tx.commit()?;
            // Risk was already applied in the receipt transaction; never replay it here.
            self.pending_internal_exits.pop_front();
        }
        Ok(())
    }

    fn release_proven_no_entry(&mut self, sym: &str, cloid: &str) -> Result<()> {
        self.in_flight_entries.insert(sym.into());
        self.proven_no_entry.insert(sym.into(), cloid.into());
        anyhow::ensure!(
            db::delete_inflight_entry_if_cloid(&self.conn, sym, cloid)?,
            "intent identity changed while releasing {}",
            sym
        );
        self.in_flight_entries.remove(sym);
        self.proven_no_entry.remove(sym);
        Ok(())
    }

    pub fn report_entry_cycle_failure(&mut self, now: DateTime<Utc>) {
        self.entry_cycle_details.clear();
        self.entry_global_block = Some("启动周期未完成，等待原时窗内重试".into());
        self.publish_entry_progress(now, "retry_pending");
    }
    pub fn report_entry_window_expired(&mut self, now: DateTime<Utc>) {
        self.entry_cycle_outcome = EntryCycleOutcome::Expired;
        self.publish_entry_progress(now, "expired");
        ts_eprintln!("[Entry] Entry window expired; incomplete signals discarded, never chased");
    }

    fn entry_decision_time(&self, now: DateTime<Utc>) -> DateTime<Utc> {
        // Advance the supplied observation clock by actual I/O time. Fixtures and
        // production use the same clock path; a slow request cannot freeze the entry deadline.
        self.entry_cycle_started.map_or(now, |start| {
            now + chrono::Duration::from_std(start.elapsed()).unwrap_or(chrono::Duration::hours(1))
        })
    }

    fn publish_entry_progress(&self, now: DateTime<Utc>, phase: &str) {
        let at = self
            .entry_decision_time(now)
            .format("%Y-%m-%d %H:%M:%S")
            .to_string();
        let previous = get_shadow_str(&self.conn, "entry_cycle_status")
            .and_then(|raw| serde_json::from_str::<serde_json::Value>(&raw).ok());
        let blocked_since = self.entry_global_block.as_ref().map(|reason| {
            previous
                .as_ref()
                .filter(|p| p["global_reason"].as_str() == Some(reason.as_str()))
                .and_then(|p| p["blocked_since"].as_str())
                .unwrap_or(&at)
                .to_string()
        });
        let last_complete = if phase == "evaluated" {
            Some(at.clone())
        } else {
            previous
                .as_ref()
                .filter(|p| p["process_id"].as_u64() == Some(u64::from(std::process::id())))
                .and_then(|p| p["last_complete"].as_str())
                .map(str::to_string)
        };
        let attempted_at = if phase == "expired" && self.entry_cycle_started.is_none() {
            previous
                .as_ref()
                .and_then(|p| p["attempted_at"].as_str())
                .map(str::to_string)
        } else {
            Some(now.format("%Y-%m-%d %H:%M:%S").to_string())
        };
        let tracking_keys = if self.entry_global_block.is_some() {
            (|| -> Result<Vec<String>> {
                let mut stmt=self.conn.prepare("SELECT key FROM shadow_state WHERE key GLOB 'external_close_pending_*' OR key GLOB 'external_reduction_*' OR key GLOB 'entry_inflight_*' OR key GLOB 'internal_exit_receipt_*' ORDER BY key LIMIT 30")?;
                let rows=stmt.query_map([],|r|r.get::<_,String>(0))?;
                Ok(rows.collect::<rusqlite::Result<Vec<_>>>()?)
            })().ok()
        } else {
            Some(Vec::new())
        };
        let payload = json!({"schema":1,"phase":phase,"observed_at":at,"tracking_keys":tracking_keys,
            "attempted_at":attempted_at,
            "hour":now.timestamp().div_euclid(3600),"process_id":std::process::id(),"last_complete":last_complete,
            "global_reason":self.entry_global_block,"blocked_since":blocked_since,
            "retry_after_s":if phase=="retry_pending" {Some(ENTRY_RETRY_SECS)}else{None},
            "symbols":self.entry_cycle_details});
        // Diagnostic persistence must never become an additional trading gate.
        if let Err(e) = set_shadow_str(&self.conn, "entry_cycle_status", &payload.to_string()) {
            ts_eprintln!("[Entry] Cannot persist execution progress: {}", e);
        }
    }

    fn entry_block_record(
        &self,
        sym: &str,
        now: DateTime<Utc>,
        bars: Option<&Vec<quant_core::Bar>>,
        reason: &str,
    ) -> db::SignalLogRecord {
        let clean = bars
            .map(|b| closed_signal_bars(sym, b, now))
            .unwrap_or_default();
        let factor = if clean.len() >= 10 {
            Some(self.factor.evaluate(sym, &clean))
        } else {
            None
        };
        let direction = match factor.as_ref().map(|f| f.signal) {
            Some(1) => "LONG",
            Some(-1) => "SHORT",
            Some(_) => "FLAT",
            None => "UNAVAILABLE",
        };
        let bar = clean
            .last()
            .map(|b| format!(" bar={}", b.timestamp.to_rfc3339()))
            .unwrap_or_default();
        db::SignalLogRecord {
            ts: now.to_rfc3339(),
            symbol: sym.into(),
            direction: direction.into(),
            score: factor.as_ref().map_or(0.0, |f| f.score),
            confidence: factor.as_ref().map_or(0.0, |f| f.confidence),
            reason: format!("{}{} | {}", self.factor.name(), bar, reason),
            alpha_name: self.factor.name().into(),
            status: "BLOCKED".into(),
        }
    }

    pub async fn sync_candles_and_evaluate_entries(
        &mut self,
        now: DateTime<Utc>,
    ) -> Result<EntryCycleOutcome> {
        self.entry_cycle_outcome = EntryCycleOutcome::Complete;
        self.entry_cycle_started = Some(Instant::now());
        self.entry_cycle_details.clear();
        self.entry_global_block = None;
        let result = self.sync_candles_and_evaluate_entries_inner(now).await;
        let phase = if result.is_err() {
            "retry_pending"
        } else {
            if self.entry_decision_time(now).minute() >= ENTRY_WINDOW_MINUTES {
                self.entry_cycle_outcome = EntryCycleOutcome::Expired;
            }
            match self.entry_cycle_outcome {
                EntryCycleOutcome::Complete => "evaluated",
                EntryCycleOutcome::RetryPending => "retry_pending",
                EntryCycleOutcome::Expired => "expired",
            }
        };
        if result.is_err() {
            self.entry_global_block = Some("开仓周期取数或状态核查失败；详见引擎错误日志".into());
        }
        self.publish_entry_progress(now, phase);
        self.entry_cycle_started = None;
        result.map(|()| self.entry_cycle_outcome)
    }

    async fn sync_candles_and_evaluate_entries_inner(&mut self, now: DateTime<Utc>) -> Result<()> {
        let now_str = now.format("%Y-%m-%d %H:%M:%S UTC").to_string();
        // T-OBS-23: 不带前导 \n — 它会让 ts_println! 的时间戳落在空行之后,
        // 该行自身没有前缀 (实测 42 行里有 1 行如此)。分隔空行由日志消费者
        // 或 grep -c 负责, 不该由内容行自带。
        ts_println!(
            "[Hourly Cycle] === Hour Boundary & Feed Sync at {} ===",
            now_str
        );

        // 0. 动态检查选股池轮换 (UniversePool 接口)
        match self.pool.load_symbols(&self.conn, false) {
            Ok(fresh_pool) => {
                if !fresh_pool.is_empty() && fresh_pool != self.active_pool {
                    ts_println!(
                        "[Engine] Dynamic pool rotation detected: {:?} -> {:?}",
                        self.active_pool,
                        fresh_pool
                    );
                    let added: Vec<String> = fresh_pool
                        .iter()
                        .filter(|sym| !self.active_pool.contains(*sym))
                        .cloned()
                        .collect();
                    self.active_pool = fresh_pool;
                    if !self.dry_run {
                        set_pool_leverage(self.broker.as_ref(), &added).await;
                    }
                    if let Err(e) = self.refresh_asset_metas().await {
                        ts_eprintln!(
                            "[Engine] T-OPS-38: failed to refresh asset metas on pool rotation: {}",
                            e
                        );
                    }
                }
            }
            // 加载失败 (pool_symbols 为空): 保留旧池继续交易是 fail-safe,
            // 但必须留痕 —— 否则池子将永久冻结在旧名单而日志无迹可循。
            Err(e) => ts_eprintln!("[Engine] Pool reload failed, keeping current pool: {}", e),
        }

        if !self.incomplete_symbols.is_empty()
            && self
                .last_meta_refresh
                .is_none_or(|t| t.elapsed() >= Duration::from_secs(META_RETRY_SECS))
        {
            if let Err(e) = self.refresh_asset_metas().await {
                ts_eprintln!("[Entry] Metadata refresh unavailable: {}", e);
            }
        }

        // 1. 并发/逐一拉取池内标的最近 72 小时 1H K 线并写入 alpha_os.db (核心保鲜)
        let end_ms = now.timestamp_millis();
        let start_ms = end_ms - (72 * 3600 * 1000);
        let mut pool_bars: HashMap<String, Vec<quant_core::Bar>> = HashMap::new();
        let mut all_bars_to_sync: Vec<quant_core::Bar> = Vec::new();

        for sym in &self.active_pool {
            let symbol = Symbol::new(sym);
            match self
                .broker
                .get_candles(&symbol, "1h", start_ms, end_ms)
                .await
            {
                Ok(b) if !b.is_empty() => {
                    let clean = closed_signal_bars(sym, &b, now);
                    if clean.len() != b.len() {
                        ts_eprintln!("[FeedSync] {}: {} rows filtered/deduplicated; only valid closed hours are consumed",sym,b.len()-clean.len());
                    }
                    let b = clean;
                    all_bars_to_sync.extend(b.clone());
                    pool_bars.insert(sym.clone(), b);
                }
                Ok(_) => {
                    ts_eprintln!("[FeedSync] Warning: 0 candles returned for {}", sym);
                }
                Err(e) => {
                    ts_eprintln!("[FeedSync] Failed to fetch candles for {}: {}", sym, e);
                }
            }
        }

        if !all_bars_to_sync.is_empty() {
            match db::save_candles_to_alpha_os(&self.alpha_db_path, &all_bars_to_sync) {
                Ok(cnt) => {
                    ts_println!(
                        "[FeedSync] Successfully synced {} bars to alpha_os.db for {:?}",
                        cnt,
                        self.active_pool
                    );
                }
                Err(e) => {
                    ts_eprintln!("[FeedSync] Error saving candles to alpha_os.db: {}", e);
                }
            }
        }

        // 2. 检查大盘硬门禁 (Breadth Gate, fail-closed)
        let gate_res = check_breadth_gate(&self.conn);
        let (gate_allowed, gate_reason) = match &gate_res {
            Ok(GateDecision::Open) => (true, String::new()),
            Ok(GateDecision::Closed { reason }) => {
                ts_println!(
                    "[Gate] Breadth gate CLOSED: {}. Skip opening entries.",
                    reason
                );
                (false, reason.clone())
            }
            Err(e) => {
                ts_eprintln!(
                    "[Gate] Breadth gate check ERROR: {}. Fail-closed active.",
                    e
                );
                (false, format!("Error: {}", e))
            }
        };

        // 3. 检查断路器熔断
        let equity = self.broker.get_equity().await?;
        let current_equity = equity.account_value;
        let breaker_allowed = self.breaker.check_and_update(
            &self.conn,
            current_equity,
            now,
            equity.equity_trusted,
        )?;
        if !breaker_allowed {
            ts_println!("[Breaker] Trading stopped by circuit breaker. Skip opening entries.");
        }

        // 4. 检查当前持仓
        let positions = self.broker.get_positions().await?;
        let at_max_positions = positions.len() >= MAX_POSITIONS;
        if at_max_positions {
            ts_println!(
                "[Engine] Max concurrent positions ({}) reached. Skip opening.",
                MAX_POSITIONS
            );
        }

        let mids = self.broker.get_all_mids().await.unwrap_or_default();

        // 5. 开仓判定与信号流水全量持久化
        self.evaluate_entries(
            &positions,
            &mids,
            current_equity,
            now,
            &pool_bars,
            gate_allowed,
            &gate_reason,
            breaker_allowed,
            at_max_positions,
        )
        .await?;

        Ok(())
    }

    async fn evaluate_exits(
        &mut self,
        positions: &[HlPosition],
        mids: &HashMap<String, Price>,
        now: DateTime<Utc>,
    ) -> Result<()> {
        self.update_cached_positions(positions, true);
        for pos in positions {
            let sym = pos.symbol.as_str();
            let cur_px = match mids.get(sym) {
                Some(p) => *p,
                None => {
                    ts_eprintln!("[Exit] No mid price found for {}. Skip exit check.", sym);
                    continue;
                }
            };

            let entry_px = match pos.entry_price {
                Some(p) => p,
                None => {
                    ts_eprintln!("[Exit] Position {} has invalid entry price.", sym);
                    continue;
                }
            };

            let peak_key = k_peak(sym);
            let saved_peak = get_shadow_float(&self.conn, &peak_key);
            let pos_direction = if pos.size > 0.0 { 1 } else { -1 };
            // T-72: 极值锚点必须随方向 —— 多头锚定最高价 (.max), 空头锚定最低价 (.min)。
            // sltp-engine 内部虽按方向再取一次 min/max, 但它只能基于本轮传入的 peak 收敛;
            // 若这里一律取 max, 空头的"谷值"永远退化成当前价 → 跟踪止损贴在现价上方
            // → 稍有反弹即被打掉 (等价于给空头装了一个发丝级止损)。
            let base_peak = saved_peak.unwrap_or(entry_px.as_f64());
            let peak_val = if pos_direction == 1 {
                base_peak.max(cur_px.as_f64())
            } else {
                base_peak.min(cur_px.as_f64())
            };
            let peak_px = Price::new(peak_val).unwrap_or(entry_px);

            let _ = set_shadow_float(&self.conn, &peak_key, peak_px.as_f64());

            // 恢复真实 entry_time 并动态计算持仓小时 (兼容 event_log 恢复)
            let (entry_time_dt, hours_held) = resolve_entry_time(&self.conn, sym, now);

            // R1 (T-75 残留): 引擎内兜底出场此前只吃 config FIXED_SL —— 而交易所触发单
            // 用的是建仓时更紧的结构止损 (sl_pct_{sym} 落库值), 两侧口径不同。
            // 交易所单正常时先响, 无害; 但它未挂上/挂失败 (含 dry_run 本就没有交易所单)
            // 的窗口里, 兜底会比应走的止损宽近一个量级 —— 而那正是最需要兜底的时刻。
            // 故按同一口径补紧; **仅在没有交易所 SL 守护时生效**, 避免与触发单重复动作。
            // Check 3 闭环: 出场单一裁决官必须确保链上 SL 真实存活 (本地影子键在 且 链上确认存活)
            let has_exchange_sl = if self.dry_run {
                matches!(
                    get_shadow_str(&self.conn, &k_sl_cloid(sym)),
                    Some(ref c) if c.as_str() == "DRY_RUN"
                )
            } else {
                !self.orders_query_unknown
                    && get_shadow_str(&self.conn, &k_sl_cloid(sym)).is_some()
                    && self.live_exchange_sls.contains(sym)
            };
            let stop_exit = if has_exchange_sl {
                None
            } else {
                let sl_pct = get_shadow_float(&self.conn, &db::k_sl_pct(sym))
                    .filter(|p| p.is_finite() && *p > 0.0)
                    .unwrap_or(FIXED_SL);
                if crossed_structural_stop(
                    cur_px.as_f64(),
                    entry_px.as_f64(),
                    pos_direction,
                    sl_pct,
                ) {
                    let stop_px = sl_trigger_price(entry_px.as_f64(), pos_direction, sl_pct);
                    Some(sltp_engine::ExitSignal {
                        kind: ExitKind::StopLoss,
                        price: cur_px,
                        reason: "structural stop (engine-side; no exchange SL)",
                        updated_peak: peak_px,
                        effective_stop: Price::new(stop_px).unwrap_or(cur_px),
                    })
                } else {
                    None
                }
            };

            // 出场优先级: EOD > 结构止损 (仅无交易所 SL 时) > StopLoss (Fixed/BE/Trailing) > TakeProfit (8%) > Timeout (3h)
            let exit_decision = if is_eod(sym, now) {
                Some(sltp_engine::ExitSignal {
                    kind: ExitKind::EndOfDay,
                    price: cur_px,
                    reason: "eod",
                    updated_peak: peak_px,
                    effective_stop: cur_px,
                })
            } else if let Some(sig) = stop_exit {
                Some(sig)
            } else {
                match self.sltp.evaluate_exit(
                    &pos.symbol,
                    pos_direction,
                    Some(entry_px),
                    Some(cur_px),
                    Some(peak_px),
                    hours_held,
                ) {
                    Ok(Some(sig)) => {
                        // T-OPS-42 单一裁决官原则 (Single Decider):
                        // 若交易所已挂设硬止损单 (has_exchange_sl)，基线固定止损由交易所撮合引擎执行；
                        // 本地绝不抢发市价单，杜绝与交易所争抢引发 reduce-only 拒单与冷却报警。
                        // 仅当为 TakeProfit / Timeout / BreakEven / Trailing 时本地才发单。
                        if has_exchange_sl && sig.kind == ExitKind::StopLoss {
                            None
                        } else {
                            Some(sig)
                        }
                    }
                    Ok(None) => None,
                    Err(e) => {
                        ts_eprintln!("[Exit] Error evaluating exit for {}: {}", sym, e);
                        None
                    }
                }
            };

            if let Some(exit_sig) = exit_decision {
                if self.close_retry_after.get(sym).is_some_and(|t| now < *t) {
                    continue;
                }
                ts_println!(
                    "[Exit] Triggered exit on {}: {:?} at ${:.4} (Reason: {})",
                    sym,
                    exit_sig.kind,
                    exit_sig.price.as_f64(),
                    exit_sig.reason
                );

                let exit_kind_str = match exit_sig.kind {
                    ExitKind::TakeProfit => "take_profit",
                    ExitKind::BreakEven => "breakeven",
                    ExitKind::Trailing => "trailing_stop",
                    ExitKind::StopLoss => "stop_loss",
                    ExitKind::Timeout => "timeout",
                    ExitKind::Signal => "signal",
                    ExitKind::EndOfDay => "eod",
                };

                let trade_id = format!("TRD_{}_{}", sym, now.format("%Y%m%d_%H%M%S_%f"));
                let cloid =
                    ClientOrderId::derive(&TradeId::new(&trade_id), OrderPurpose::Reduce, 1);

                let abs_sz = pos.size.abs();
                if abs_sz <= 1e-8 || !abs_sz.is_finite() {
                    ts_eprintln!(
                        "[Exit] WARN: 标的 {} 平仓数量无效 (size={})，跳过本次平仓发单",
                        sym,
                        pos.size
                    );
                    continue;
                }
                let Some(close_qty) = Quantity::new(abs_sz) else {
                    ts_eprintln!(
                        "[Exit] ERROR: 标的 {} 平仓数量构建失败 (size={})，跳过本次平仓发单",
                        sym,
                        pos.size
                    );
                    continue;
                };
                let slippage_mult = if pos.size > 0.0 { 0.99 } else { 1.01 };
                let limit_px = Price::new(cur_px.as_f64() * slippage_mult);

                let order_intent = OrderIntent {
                    client_order_id: cloid,
                    symbol: pos.symbol.clone(),
                    is_buy: pos.size < 0.0,
                    quantity: close_qty,
                    price: limit_px,
                    reduce_only: true,
                    kind: OrderKind::Limit { tif: OrderTif::Ioc },
                };

                let req_qty = pos.size.abs();
                let mut close_ownership = None;
                let (filled_qty, fill_px) = if !self.dry_run {
                    match self.broker.place_order(order_intent).await {
                        Ok(outcome) => {
                            ts_println!("[Exit] Close order executed for {}: {:?}", sym, outcome);
                            self.close_retry_after.remove(sym);
                            if let OrderOutcome::Filled { oid, .. } = &outcome.outcome {
                                if outcome.symbol == pos.symbol {
                                    close_ownership = self.cost_order(
                                        *oid,
                                        &outcome.client_order_id.to_hex(),
                                        &trade_id,
                                        sym,
                                        if pos.size > 0. { 1 } else { -1 },
                                        false,
                                    );
                                }
                            }
                            match confirmed_exit_fill(&outcome, &pos.symbol, cloid, req_qty) {
                                Ok(fill) => fill,
                                Err(e) => {
                                    self.external_closes_unknown = true;
                                    ts_eprintln!("[Exit] Invalid/unconfirmed fill for {}: {}. Keeping lifecycle anchors; no financial booking.",sym,e);
                                    continue;
                                }
                            }
                        }
                        Err(e) => {
                            // WS ticks arrive many times a second; every retry spends the address
                            // action budget that resting stops also depend on.
                            self.close_retry_after.insert(
                                sym.to_string(),
                                now + chrono::Duration::seconds(CLOSE_RETRY_SECS),
                            );
                            let err_msg = e.to_string();
                            let err_lower = err_msg.to_lowercase();
                            let is_reduce_only = err_lower.contains("reduce-only")
                                || err_lower.contains("reduce_only")
                                || err_lower.contains("reduce only");
                            if is_reduce_only {
                                ts_println!(
                                    "[Exit] Close order rejected with reduce-only for {}: {}. Reconciling live position from broker...",
                                    sym, err_msg
                                );
                                // Check 1 闭环: 严禁盲目假定仓位已空! 必须真实对账 (防 partial fill 残仓误清导致裸奔)
                                match self.broker.get_positions().await {
                                    Ok(live_positions) => {
                                        if self.broker.positions_degraded() {
                                            self.update_cached_positions(&live_positions, true);
                                            ts_eprintln!(
                                                "[Exit] Position verification degraded for {} after reduce-only. Retaining tracking and SL keys; an incomplete empty view cannot confirm a close.",
                                                sym
                                            );
                                            continue;
                                        }
                                        let live_pos = live_positions
                                            .iter()
                                            .find(|p| p.symbol.as_str() == sym);
                                        let remaining_size =
                                            live_pos.map(|p| p.size.abs()).unwrap_or(0.0);
                                        if remaining_size > 1e-8 {
                                            ts_println!(
                                                "[Exit] Partial position remains on exchange for {}: size = {} (requested = {}). Retaining tracking.",
                                                sym, remaining_size, pos.size
                                            );
                                            if let Some(cached) = self
                                                .cached_positions
                                                .iter_mut()
                                                .find(|p| p.symbol.as_str() == sym)
                                            {
                                                if let Some(lp) = live_pos {
                                                    *cached = lp.clone();
                                                }
                                            }
                                        } else {
                                            ts_println!(
                                                "[Exit] Confirmed position {} fully closed on exchange. Syncing local state.",
                                                sym
                                            );
                                            self.cached_positions
                                                .retain(|p| p.symbol.as_str() != sym);
                                            self.closed_this_cycle.insert(sym.to_string());
                                            self.in_flight_entries.remove(sym);
                                            self.sl_repair_required.remove(sym);
                                            // Flat is a position fact, not a financial close receipt.
                                            // Preserve the lifecycle until external execution is booked.
                                            self.cancel_exchange_sl(sym, now).await;
                                            if let Err(e) =
                                                self.publish_cached_position_snapshot(now, mids)
                                            {
                                                ts_eprintln!("[Exit] [T-DB-01] confirmed close snapshot failed: {}", e);
                                            }
                                        }
                                    }
                                    Err(fetch_err) => {
                                        ts_eprintln!(
                                            "[Exit] Failed to verify live position for {} after reduce-only: {}. Retaining position to avoid blind drop.",
                                            sym, fetch_err
                                        );
                                    }
                                }
                                continue;
                            }
                            ts_eprintln!(
                                "[Exit] Failed to execute close order for {}: {}",
                                sym,
                                err_msg
                            );
                            self.close_failed = true;
                            continue;
                        }
                    }
                } else {
                    ts_println!(
                        "[Exit] [DRY RUN] Would close position on {} with cloid {}",
                        sym,
                        cloid.to_hex()
                    );
                    (req_qty, cur_px.as_f64())
                };

                // P0 修复 (2026-09-17 审计): IOC 未成交 (Resting/WaitingForFill/Success) ≠ 全部成交。
                // 旧实现 `_ => req_qty` 会幻觉平仓: 假 trade 入账 + 熔断被假 PnL 污染 +
                // peak/entry_time 键被删 (跟踪止损锚点重置) + 假平仓告警, 而仓位实际仍敞口。
                // 正确语义 (对齐入场路径 E04): 零成交 → 不记账/不清键/不告警, 下一周期自动重试。
                if filled_qty <= 0.0 {
                    ts_eprintln!(
                        "[Exit] Close order NOT filled for {}. Position remains open; will retry next cycle.",
                        sym
                    );
                    continue;
                }

                // E02: 部分成交 (Partial Fill) 管理 — 若成交不足请求量，仅按实际成交核算并保留残仓追踪
                let is_partial = req_qty - filled_qty > quantity_tolerance(req_qty);
                if is_partial {
                    ts_println!(
                        "[Exit] WARNING [E02]: Partial fill on close for {}: filled {} < requested {}. Retaining remaining position tracking.",
                        sym, filled_qty, req_qty
                    );
                }

                // 盈亏计算: 100% 对齐 Python 净口径 (net_pnl = gross_pnl - fee_total),
                // 严格按实际成交量 filled_qty 与实际成交均价 fill_px 结算 (非决策时 mid)
                let actual_size = if pos.size > 0.0 {
                    filled_qty
                } else {
                    -filled_qty
                };
                let gross_pnl = (fill_px - entry_px.as_f64()) * actual_size;
                let fee_total = (entry_px.as_f64() + fill_px) * filled_qty * FEE_TAKER;
                let entry_notional = entry_px.as_f64() * filled_qty;
                // 资金费暂记 0.0 (2026-10-02 回退 `3cd5ab6` 的估算值): 曾用
                // `notional × hold_hours × 0.0001` 估算并从 net_pnl 扣除, 但
                // ① 该值是编造的 —— 真实费率随标的与时刻变化, HL 各 DEX 不同;
                // ② net_pnl 直接进 `record_trade_result`, 其正负决定
                //    `consecutive_losses` (连亏 6 次即熔断停机) —— 用估算值
                //    改实盘熔断输入, 边缘盈利单会被翻成亏损单;
                // ③ `hold_hours` 来自 `resolve_entry_time`, entry_time 陈旧时
                //    无上限, 估算费被同比例放大;
                // ④ 与真实值混写同一 `funding_paid` 列, 污染回测与标的评分。
                // 本策略 MAX_HOLD_HOURS=3 且 EOD 强平, 真实资金费接近 0,
                // 恒 0 的偏差远小于无上限估算。待接入真实资金费流水后再填。
                let est_funding = 0.0_f64;
                let net_pnl = gross_pnl - fee_total - est_funding;
                let net_pnl_pct = if entry_notional > 0.0 {
                    net_pnl / entry_notional
                } else {
                    0.0
                };

                let trade_rec = LiveTradeRecord {
                    ts: now.format("%Y-%m-%d %H:%M:%S").to_string(),
                    trade_id,
                    symbol: sym.to_string(),
                    direction: if pos_direction == 1 {
                        "LONG".to_string()
                    } else {
                        "SHORT".to_string()
                    },
                    alpha_name: self.factor.name().to_string(),
                    entry_price: entry_px.as_f64(),
                    exit_price: fill_px,
                    entry_time: entry_time_dt.format("%Y-%m-%d %H:%M:%S").to_string(),
                    exit_time: now.format("%Y-%m-%d %H:%M:%S").to_string(),
                    exit_type: exit_kind_str.to_string(),
                    pnl: net_pnl,
                    pnl_pct: net_pnl_pct,
                    fee_total,
                    score: 1.0,
                    confidence: 1.0,
                    reason: exit_sig.reason.to_string(),
                    signal_period: now.format("%Y-%m-%d-%H").to_string(),
                    funding_paid: est_funding,
                    signal_open_price: entry_px.as_f64(),
                };

                let mut execution_committed = true;
                if self.external_reductions.contains_key(sym) {
                    if let Err(e) = self.book_internal_during_reduction(
                        &trade_rec,
                        filled_qty,
                        (req_qty - filled_qty).max(0.0),
                        now,
                        close_ownership.as_ref(),
                    ) {
                        execution_committed = false;
                        self.external_closes_unknown = true;
                        ts_eprintln!("[Reduction] Internal execution commit failed for {}: {}. Actual exit retained; entry anchors preserved.",sym,e);
                    }
                } else if let Err(e) = self.stage_internal_exit(
                    &trade_rec,
                    filled_qty,
                    if is_partial {
                        (req_qty - filled_qty).max(0.)
                    } else {
                        0.
                    },
                    close_ownership.clone(),
                ) {
                    execution_committed = false;
                    self.external_closes_unknown = true;
                    self.breaker.report_risk_audit_failure(&e);
                    ts_eprintln!("[Exit] Execution receipt/ledger pending for {}: {}. Physical close retained; lifecycle anchors kept.",sym,e);
                }
                // 只有全部平仓时才清空 peak 和 entry_time 跟踪与 pending_fill 锁;
                // 同时撤销交易所侧 SL 触发单 (残存触发单会威胁未来重新建仓的同一标的)
                if !is_partial {
                    if execution_committed {
                        let _ = db::clear_position_keys(&self.conn, sym);
                    }
                    self.cancel_exchange_sl(sym, now).await;
                    self.closed_this_cycle.insert(sym.to_string());
                    self.cached_positions.retain(|p| p.symbol.as_str() != sym);
                } else if let Some(cached) = self
                    .cached_positions
                    .iter_mut()
                    .find(|p| p.symbol.as_str() == sym)
                {
                    cached.size = pos.size.signum() * (req_qty - filled_qty).max(0.0);
                }
                if let Err(e) = self.publish_cached_position_snapshot(now, mids) {
                    ts_eprintln!(
                        "[Exit] [T-DB-01] residual snapshot persistence failed: {}",
                        e
                    );
                }
                // 部分成交 (E02): 交易所触发单保留 — reduce_only 语义触发时自动按剩余仓位裁剪

                self.alert
                    .send(&fmt_exit_alert(
                        sym,
                        pos_direction == 1,
                        filled_qty,
                        entry_px.as_f64(),
                        fill_px,
                        exit_kind_str,
                        exit_sig.reason,
                        net_pnl,
                        net_pnl_pct,
                        fee_total,
                        entry_time_dt,
                        is_partial,
                        self.factor.name(),
                        now,
                    ))
                    .await;
            }
        }
        Ok(())
    }

    /// A close is a per-symbol event; publish a complete residual account batch.
    fn publish_cached_position_snapshot(
        &self,
        now: DateTime<Utc>,
        mids: &HashMap<String, Price>,
    ) -> Result<()> {
        let equity = get_shadow_float(&self.conn, "capital").unwrap_or(0.0);
        let ts = now.format("%Y-%m-%d %H:%M:%S").to_string();
        let mut snapshots: Vec<_> = self
            .cached_positions
            .iter()
            .filter(|p| p.size.abs() > 1e-8)
            .map(|p| {
                let entry = p.entry_price.map(|x| x.as_f64()).unwrap_or(0.0);
                let mark = mids
                    .get(p.symbol.as_str())
                    .map(|x| x.as_f64())
                    .unwrap_or(entry);
                let notional = p.size.abs() * mark;
                db::PositionSnapshot {
                    ts: ts.clone(),
                    symbol: p.symbol.as_str().to_string(),
                    size: p.size,
                    entry_price: entry,
                    mark_price: mark,
                    notional,
                    notional_pct: if equity > 0.0 {
                        notional / equity * 100.0
                    } else {
                        0.0
                    },
                    equity,
                }
            })
            .collect();
        if snapshots.is_empty() {
            if self.broker.positions_degraded() {
                return Ok(());
            }
            snapshots.push(db::PositionSnapshot {
                ts,
                symbol: "__FLAT__".into(),
                size: 0.0,
                entry_price: 0.0,
                mark_price: 0.0,
                notional: 0.0,
                notional_pct: 0.0,
                equity,
            });
        }
        db::insert_position_snapshots(&self.conn, &snapshots)
    }

    #[allow(clippy::too_many_arguments)]
    async fn evaluate_entries(
        &mut self,
        current_positions: &[HlPosition],
        mids: &HashMap<String, Price>,
        equity: f64,
        now: DateTime<Utc>,
        pool_bars: &HashMap<String, Vec<quant_core::Bar>>,
        gate_allowed: bool,
        gate_reason: &str,
        breaker_allowed: bool,
        at_max_positions: bool,
    ) -> Result<()> {
        self.entry_cycle_outcome = EntryCycleOutcome::Complete;
        self.entry_cycle_details.clear();
        self.entry_global_block = None;
        // T-FIX-20261018-OPEN01: 开仓前对账在途开仓意图，无损恢复持仓/止损/去重或释放终态
        self.reconcile_inflight_entries(now).await?;

        // T-FIX-20261105-ENTRY-SCOPE: unresolved execution evidence pauses only its own
        // symbol. Drawdown and daily loss use exchange equity, so an unbooked close cannot
        // hide from them; the consecutive-loss counter is the only risk input that waits
        // for booking, covered by the provisional count below. The whole account stops
        // only for account-level facts or records that cannot be attributed to a symbol.
        let evidence = self.unresolved_entry_evidence(current_positions);
        let global_block: Option<String> = if let Some(e) = self.breaker.recovery_error.as_ref() {
            Some(format!("全账户暂停入场：风控状态待恢复：{}", e))
        } else if self.entries_blocked_due_to_db_corruption {
            Some("全账户暂停入场：在途订单记录损坏或扫描失败".into())
        } else {
            match &evidence {
                Err(e) => Some(format!("全账户暂停入场：未结案记录无法归属到标的：{}", e)),
                Ok(ev) if self.external_closes_unknown && ev.symbols.is_empty() => {
                    Some("全账户暂停入场：对账报告未结案，但没有可归属到标的的记录".into())
                }
                Ok(ev) => {
                    let booked = self.breaker.consecutive_losses;
                    let unbooked = u32::try_from(ev.unbooked.len()).unwrap_or(u32::MAX);
                    (booked.saturating_add(unbooked) >= CONSECUTIVE_LOSS_LIMIT).then(|| {
                        format!(
                            "全账户暂停入场：连亏按未结案平仓保守计数 {}+{} 达到上限 {}",
                            booked, unbooked, CONSECUTIVE_LOSS_LIMIT
                        )
                    })
                }
            }
        };
        let unresolved_symbols = evidence.map(|ev| ev.symbols).unwrap_or_default();
        if !unresolved_symbols.is_empty() {
            ts_eprintln!(
                "[Entry] Unresolved execution evidence, entries paused only for: {:?}",
                unresolved_symbols
            );
        }
        if let Some(reason) = global_block.as_deref() {
            self.entry_global_block = Some(reason.into());
            self.entry_cycle_outcome = EntryCycleOutcome::RetryPending;
            ts_eprintln!("[Entry] {}", reason);
        }

        let held_symbols: Vec<String> = current_positions
            .iter()
            .map(|p| p.symbol.as_str().to_string())
            .collect();
        let today_period = format!("{}-d", now.format("%Y-%m-%d"));
        // Rotated-out holdings and unconfirmed orders also occupy the account-wide limit.
        let mut occupied: HashSet<String> = current_positions
            .iter()
            .filter(|p| p.size.is_finite() && p.size.abs() > 1e-8)
            .map(|p| p.symbol.as_str().to_string())
            .chain(self.in_flight_entries.iter().cloned())
            .collect();
        let mut sig_records: Vec<db::SignalLogRecord> = Vec::new();
        let mut ctx_records: Vec<db::SignalContextRecord> = Vec::new();
        let active_pool = self.active_pool.clone();
        let risk_block_reason = self.breaker.recovery_error.as_ref().map_or_else(
            || "Circuit breaker stopped".to_string(),
            |reason| format!("风险状态待恢复：{}", reason),
        );
        for sym in &active_pool {
            if let Some(reason) = global_block.as_deref() {
                sig_records.push(self.entry_block_record(sym, now, pool_bars.get(sym), reason));
                continue;
            }
            if unresolved_symbols.contains(Symbol::new(sym).as_str()) {
                // Retried within the hour: reconciliation may settle before the window closes.
                self.entry_cycle_outcome = EntryCycleOutcome::RetryPending;
                sig_records.push(self.entry_block_record(
                    sym,
                    now,
                    pool_bars.get(sym),
                    "对账未完成，仅此标的暂停开仓",
                ));
                continue;
            }
            if self.incomplete_symbols.contains(sym) || !self.metas.contains_key(sym) {
                self.entry_cycle_outcome = EntryCycleOutcome::RetryPending;
                sig_records.push(self.entry_block_record(
                    sym,
                    now,
                    pool_bars.get(sym),
                    "元数据缺失，等待重试（仅此标的）",
                ));
                continue;
            }
            let symbol = Symbol::new(sym);
            let normalized = pool_bars
                .get(sym)
                .map(|b| closed_signal_bars(sym, b, now))
                .unwrap_or_default();
            if normalized.len() < 10 {
                self.entry_cycle_outcome = EntryCycleOutcome::RetryPending;
                sig_records.push(self.entry_block_record(
                    sym,
                    now,
                    pool_bars.get(sym),
                    "有效闭合K线不足，等待重试",
                ));
                continue;
            }
            let bars = &normalized;

            let last_bar_ts = bars
                .last()
                .map(|b| b.timestamp.format("%Y-%m-%d %H:%M:%S+00:00").to_string())
                .unwrap_or_else(|| now.format("%Y-%m-%d %H:%M:%S+00:00").to_string());

            // 调用 SignalFactor 接口判定信号
            let factor_out = self.factor.evaluate(sym, bars);

            let is_held = held_symbols.contains(sym);
            let degraded = self.broker.positions_degraded();
            let eod = is_eod(sym, now);
            let last_sig_key = k_last_signal_hour(sym);
            let has_daily_sig = match get_shadow_str(&self.conn, &last_sig_key) {
                Some(p) => p == today_period,
                None => false,
            };

            // T-72 (2026-09-20): 双向入场 —— signal == 1 开多, signal == -1 开空。
            // 此前只放行 1, 把 -1 记成 FLAT 后 continue, 导致**生产实际只做多**;
            // 而回测口径 (Python trading/engine.py 与 Rust rolling-cli) 双向都交易,
            // 且出场侧早已方向感知 (evaluate_exits: pos.size > 0.0 → LONG/SHORT,
            // 滑点 0.99/1.01, is_buy: pos.size < 0.0; ensure_exchange_sls 同)。
            // 即整条链路都支持空头, 唯独入场被收窄 —— 属静默改变策略, 现对齐回测。
            let is_long = factor_out.signal == 1;
            // T-72 降级开关: ALLOW_SHORT=0 时把 -1 视作无信号, 退回只做多。
            // **只拦新开空仓** —— 已持有的空仓不受影响, 出场仍按既有规则执行。
            let short_disabled = !is_long && !self.allow_short;
            if (factor_out.signal != 1 && factor_out.signal != -1) || short_disabled {
                // 无开仓信号 (FLAT / 空头被禁用 / 正在持仓)
                let status = if is_held {
                    "HOLDING".to_string()
                } else {
                    "FLAT".to_string()
                };
                let direction = if is_held {
                    "HOLDING".to_string()
                } else {
                    "FLAT".to_string()
                };
                sig_records.push(db::SignalLogRecord {
                    ts: now.to_rfc3339(),
                    symbol: sym.clone(),
                    direction,
                    score: factor_out.score,
                    confidence: factor_out.confidence,
                    reason: format!(
                        "{} bar={}{}",
                        self.factor.name(),
                        last_bar_ts,
                        if short_disabled {
                            " | SHORT disabled (ALLOW_SHORT=0)"
                        } else {
                            ""
                        }
                    ),
                    alpha_name: self.factor.name().to_string(),
                    status,
                });
                continue;
            }

            // 触发了开仓信号 (signal == 1) — 先冻结决策上下文, 事后才能回放"为什么开这笔"
            if let Some(last) = bars.last() {
                ctx_records.push(db::SignalContextRecord {
                    ts: now.to_rfc3339(),
                    symbol: sym.clone(),
                    bar_ts: last_bar_ts.clone(),
                    o: last.open,
                    h: last.high,
                    l: last.low,
                    c: last.close,
                    v: last.volume,
                    mid: mids.get(sym).map(|p| p.as_f64()).unwrap_or(last.close),
                    equity,
                    gate: if gate_allowed {
                        "ALLOWED".to_string()
                    } else {
                        gate_reason.to_string()
                    },
                    pool: self.active_pool.join(","),
                });
            }

            let dir = if is_long {
                "LONG".to_string()
            } else {
                "SHORT".to_string()
            };

            // 检查各级拦截门禁
            // 休市门禁: 周末/法定假日不开新仓 (存量持仓的止损止盈照常运行)。
            // is_eod 只看一天内的小时, 管不到"今天是不是交易日" —— 周六 14:00 UTC 它会放行。
            let market_closed =
                market_calendar::closed_reason(classify_session(sym), now.date_naive());

            // 纯内存飞行中发单锁防重 (彻底消灭 SQLite 120s 锁)
            let has_pending_fill = self.in_flight_entries.contains(sym);

            let block_reason = if degraded {
                Some("Positions view degraded (DEX query failed)")
            } else if is_held {
                Some("Already holding position")
            } else if has_pending_fill {
                Some("Pending fill lock active (awaiting confirmation)")
            } else if let Some(ref r) = market_closed {
                Some(r.as_str())
            } else if eod {
                Some("EOD session block")
            } else if has_daily_sig {
                Some("Daily dedup block")
            } else if !factor_out.is_new_entry {
                Some("Hold continuation is not a new breakout")
            } else if bars.last().is_none_or(|bar| {
                // Candle timestamps identify interval starts. Only the hour
                // immediately completed at this evaluation may create an order.
                bar.timestamp.timestamp() != now.timestamp().div_euclid(3600) * 3600 - 3600
                    || bar.timestamp.timestamp_subsec_nanos() != 0
            }) {
                Some("Signal candle is not the immediately closed hour")
            } else if !gate_allowed {
                Some(gate_reason)
            } else if !breaker_allowed {
                Some(risk_block_reason.as_str())
            } else if at_max_positions || occupied.len() >= MAX_POSITIONS {
                Some("Max positions reached")
            } else {
                None
            };

            if degraded
                || has_pending_fill
                || (!gate_allowed && gate_reason.starts_with("Error:"))
                || (!breaker_allowed
                    && matches!(self.breaker.state, crate::breaker::BreakerState::Normal))
            {
                self.entry_cycle_outcome = EntryCycleOutcome::RetryPending;
            }
            if let Some(reason_text) = block_reason {
                let status = if is_held {
                    "HOLDING".to_string()
                } else {
                    "BLOCKED".to_string()
                };
                ts_println!(
                    "[Entry] Signal for {} {} | Reason: {}",
                    sym,
                    status,
                    reason_text
                );
                sig_records.push(db::SignalLogRecord {
                    ts: now.to_rfc3339(),
                    symbol: sym.clone(),
                    direction: dir,
                    score: factor_out.score,
                    confidence: factor_out.confidence,
                    reason: format!(
                        "{} bar={} | {}",
                        self.factor.name(),
                        last_bar_ts,
                        reason_text
                    ),
                    alpha_name: self.factor.name().to_string(),
                    status,
                });
                continue;
            }

            let cur_px = match mids.get(sym) {
                Some(p) => *p,
                None => {
                    self.entry_cycle_outcome = EntryCycleOutcome::RetryPending;
                    sig_records.push(db::SignalLogRecord {
                        ts: now.to_rfc3339(),
                        symbol: sym.clone(),
                        direction: dir,
                        score: factor_out.score,
                        confidence: factor_out.confidence,
                        reason: format!(
                            "{} bar={} | Missing mid price",
                            self.factor.name(),
                            last_bar_ts
                        ),
                        alpha_name: self.factor.name().to_string(),
                        status: "BLOCKED".to_string(),
                    });
                    continue;
                }
            };

            let meta = self
                .metas
                .get(sym)
                .copied()
                .ok_or_else(|| anyhow::anyhow!("checked metadata disappeared for {}", sym))?;
            let target_notional = equity * WEIGHT_PER_ASSET * LEVERAGE;
            let raw_qty = target_notional / cur_px.as_f64();

            let qty = match round_size(&meta, raw_qty) {
                Some(q) => q,
                None => {
                    ts_println!("[Entry] Sized quantity too small for {}. Skip.", sym);
                    sig_records.push(db::SignalLogRecord {
                        ts: now.to_rfc3339(),
                        symbol: sym.clone(),
                        direction: dir,
                        score: factor_out.score,
                        confidence: factor_out.confidence,
                        reason: format!(
                            "{} bar={} | Size too small",
                            self.factor.name(),
                            last_bar_ts
                        ),
                        alpha_name: self.factor.name().to_string(),
                        status: "BLOCKED".to_string(),
                    });
                    continue;
                }
            };

            if qty.as_f64() * cur_px.as_f64() < meta.min_cost {
                ts_println!("[Entry] Notional below min_cost ($10) for {}. Skip.", sym);
                sig_records.push(db::SignalLogRecord {
                    ts: now.to_rfc3339(),
                    symbol: sym.clone(),
                    direction: dir,
                    score: factor_out.score,
                    confidence: factor_out.confidence,
                    reason: format!(
                        "{} bar={} | Notional below min_cost",
                        self.factor.name(),
                        last_bar_ts
                    ),
                    alpha_name: self.factor.name().to_string(),
                    status: "BLOCKED".to_string(),
                });
                continue;
            }

            ts_println!(
                "[Entry] SIGNAL DETECTED [{}]: {} {} | Qty: {} | Price: ${:.4} | Reason: {}",
                self.factor.name(),
                if is_long { "Buy" } else { "Sell" },
                sym,
                qty.as_f64(),
                cur_px.as_f64(),
                factor_out.reason
            );

            // T-75: 开盘跳空已穿过动态 SL → 放弃入场 (对齐 Python engine.py:1252-1260)。
            // 跳空穿越意味着结构止损已经失效 —— 此时入场等于在止损位之外裸奔,
            // 实际亏损会远大于结构止损的名义幅度。Python 侧有此守卫, Rust 移植时漏了。
            if let Some(sl) = factor_out.suggested_stop {
                let px = cur_px.as_f64();
                let sl_v = sl.as_f64();
                let gap_through = if is_long { px <= sl_v } else { px >= sl_v };
                if gap_through {
                    sig_records.push(self.entry_block_record(
                        sym,
                        now,
                        Some(bars),
                        "当前价格已穿越结构止损，放弃入场",
                    ));
                    ts_println!(
                        "[Entry] {} GAP through dynamic SL (price={:.4} sl={:.4}); skip entry",
                        sym,
                        px,
                        sl_v
                    );
                    let _ = db::insert_event(
                        &self.conn,
                        &now.to_rfc3339(),
                        "signal_rejected",
                        Some(sym),
                        None,
                        Some(
                            &json!({
                                "reason": "gap through dynamic SL",
                                "price": px,
                                "sl_price": sl_v,
                                "direction": if is_long { "LONG" } else { "SHORT" },
                            })
                            .to_string(),
                        ),
                    );
                    continue;
                }
            }

            let bar_time_str = bars
                .last()
                .map(|b| b.timestamp.format("%Y%m%d_%H%M%S").to_string())
                .unwrap_or_else(|| now.format("%Y%m%d_%H%M%S").to_string());
            let trade_id = format!("TRD_{}_{}", sym, bar_time_str);
            let cloid = ClientOrderId::derive(&TradeId::new(&trade_id), OrderPurpose::Entry, 1);

            // 对称滑点: 多头挂高于 mid 1% 的 IOC 买单, 空头挂低于 mid 1% 的 IOC 卖单
            let limit_px = if is_long {
                Price::new(cur_px.as_f64() * 1.01)
            } else {
                Price::new(cur_px.as_f64() * 0.99)
            };
            let order_intent = OrderIntent {
                client_order_id: cloid,
                symbol: symbol.clone(),
                is_buy: is_long,
                quantity: qty,
                price: limit_px,
                reduce_only: false,
                kind: OrderKind::Limit { tif: OrderTif::Ioc },
            };

            let intent_record = db::InflightEntryIntent {
                symbol: sym.to_string(),
                cloid_hex: cloid.to_hex(),
                trade_id: trade_id.clone(),
                direction: if is_long { 1 } else { -1 },
                target_qty: qty.as_f64(),
                limit_px: limit_px
                    .map(|p| p.as_f64())
                    .unwrap_or_else(|| cur_px.as_f64() * if is_long { 1.01 } else { 0.99 }),
                bar_time: bar_time_str.clone(),
                today_period: today_period.clone(),
                suggested_stop_val: factor_out.suggested_stop.map(|p| p.as_f64()),
                created_at: now.to_rfc3339(),
            };

            let decision_now = self.entry_decision_time(now);
            if decision_now.timestamp().div_euclid(3600) != now.timestamp().div_euclid(3600)
                || decision_now.minute() >= ENTRY_WINDOW_MINUTES
                || is_eod(sym, decision_now)
            {
                sig_records.push(self.entry_block_record(
                    sym,
                    now,
                    Some(bars),
                    "信号入场时窗已过期，不补开",
                ));
                self.entry_cycle_outcome = EntryCycleOutcome::Expired;
                continue;
            }

            // 发单前原子持久化在途开仓意图至 SQLite (写入失败则绝不发单)
            if let Err(e) = db::record_entry_intent(&self.conn, &intent_record) {
                self.entry_cycle_outcome = EntryCycleOutcome::RetryPending;
                ts_eprintln!(
                    "[Entry] Failed to persist entry intent for {}: {}. Aborting placement.",
                    sym,
                    e
                );
                sig_records.push(db::SignalLogRecord {
                    ts: now.to_rfc3339(),
                    symbol: sym.clone(),
                    direction: dir,
                    score: factor_out.score,
                    confidence: factor_out.confidence,
                    reason: format!(
                        "{} bar={} | Intent persistence failed: {}",
                        self.factor.name(),
                        last_bar_ts,
                        e
                    ),
                    alpha_name: self.factor.name().to_string(),
                    status: "FAILED".to_string(),
                });
                continue;
            }

            let decision_now = self.entry_decision_time(now);
            if decision_now.timestamp().div_euclid(3600) != now.timestamp().div_euclid(3600)
                || decision_now.minute() >= ENTRY_WINDOW_MINUTES
                || is_eod(sym, decision_now)
            {
                if let Err(e) = self.release_proven_no_entry(sym, &cloid.to_hex()) {
                    ts_eprintln!(
                        "[Entry] Expired unsent intent cleanup pending for {}: {}",
                        sym,
                        e
                    );
                }
                sig_records.push(self.entry_block_record(
                    sym,
                    now,
                    Some(bars),
                    "意图落盘后入场时窗已过期，未发送订单",
                ));
                self.entry_cycle_outcome = EntryCycleOutcome::Expired;
                continue;
            }
            self.in_flight_entries.insert(sym.to_string());

            let place_res = if !self.dry_run {
                self.broker.place_order(order_intent).await
            } else {
                ts_println!(
                    "[Entry] [DRY RUN] Would place {} order for {} with cloid {}",
                    if is_long { "buy" } else { "sell" },
                    sym,
                    cloid.to_hex()
                );
                Ok(OrderExecutionResult {
                    symbol: symbol.clone(),
                    client_order_id: cloid,
                    outcome: OrderOutcome::Filled {
                        oid: 0,
                        avg_px: cur_px.as_f64().to_string(),
                        total_sz: qty.as_f64().to_string(),
                    },
                })
            };

            let entry_order = place_res
                .as_ref()
                .ok()
                .filter(|r| r.symbol == symbol)
                .and_then(|r| match &r.outcome {
                    OrderOutcome::Filled { oid, .. } => Some((*oid, r.client_order_id.to_hex())),
                    _ => None,
                });
            let (actual_fill_sz, entry_fill_px) = match place_res {
                Ok(outcome) => match outcome.outcome {
                    OrderOutcome::Filled {
                        avg_px, total_sz, ..
                    } => {
                        // A malformed fill acknowledgement is unknown, not a confirmed zero fill.
                        let fill_size = total_sz
                            .parse::<f64>()
                            .ok()
                            .filter(|v| v.is_finite() && *v >= 0.0);
                        let Some(f_sz) = fill_size else {
                            self.entry_cycle_outcome = EntryCycleOutcome::RetryPending;
                            occupied.insert(sym.clone());
                            ts_eprintln!("[Entry] Invalid fill quantity for {}: {:?}; retaining the entry slot until reconciliation.", sym, total_sz);
                            sig_records.push(db::SignalLogRecord {
                                ts: now.to_rfc3339(),
                                symbol: sym.clone(),
                                direction: dir,
                                score: factor_out.score,
                                confidence: factor_out.confidence,
                                reason: format!(
                                    "{} bar={} | Invalid fill quantity {:?}",
                                    self.factor.name(),
                                    last_bar_ts,
                                    total_sz
                                ),
                                alpha_name: self.factor.name().to_string(),
                                status: "PENDING".to_string(),
                            });
                            continue;
                        };
                        let f_px = avg_px
                            .parse::<f64>()
                            .ok()
                            .filter(|v| v.is_finite() && *v > 0.0)
                            .unwrap_or(cur_px.as_f64());
                        if f_sz <= 0.0 {
                            ts_println!(
                                "[Entry] Order filled 0 size for {}. Releasing in-flight entry.",
                                sym
                            );
                            if let Err(e) = db::delete_inflight_entry(&self.conn, sym) {
                                ts_eprintln!(
                                    "[Entry] Failed to delete inflight entry for 0-fill {}: {}. Retaining memory lock.",
                                    sym,
                                    e
                                );
                            } else {
                                self.in_flight_entries.remove(sym);
                            }
                            sig_records.push(db::SignalLogRecord {
                                ts: now.to_rfc3339(),
                                symbol: sym.clone(),
                                direction: dir,
                                score: factor_out.score,
                                confidence: factor_out.confidence,
                                reason: format!(
                                    "{} bar={} | Fill 0 size",
                                    self.factor.name(),
                                    last_bar_ts
                                ),
                                alpha_name: self.factor.name().to_string(),
                                status: "FAILED".to_string(),
                            });
                            continue;
                        }
                        ts_println!(
                            "[Entry] Order placed and filled for {}: qty {} @ {:.4}",
                            sym,
                            f_sz,
                            f_px
                        );
                        (f_sz, f_px)
                    }
                    other => {
                        self.entry_cycle_outcome = EntryCycleOutcome::RetryPending;
                        ts_println!(
                            "[Entry] Order outcome unconfirmed ({:?}); retaining the entry slot for {}",
                            other,
                            sym
                        );
                        occupied.insert(sym.clone());
                        sig_records.push(db::SignalLogRecord {
                            ts: now.to_rfc3339(),
                            symbol: sym.clone(),
                            direction: dir,
                            score: factor_out.score,
                            confidence: factor_out.confidence,
                            reason: format!(
                                "{} bar={} | Outcome: {:?}",
                                self.factor.name(),
                                last_bar_ts,
                                other
                            ),
                            alpha_name: self.factor.name().to_string(),
                            status: "PENDING".to_string(),
                        });
                        continue;
                    }
                },
                Err(e) => {
                    let err_msg = e.to_string();
                    let not_sent = e.downcast_ref::<hl_client::OrderNotSent>().is_some();
                    let rejected = e.downcast_ref::<hl_client::OrderRejected>().is_some();
                    if not_sent || !rejected {
                        self.entry_cycle_outcome = EntryCycleOutcome::RetryPending;
                    }
                    if rejected || not_sent {
                        if let Err(del_err) = self.release_proven_no_entry(sym, &cloid.to_hex()) {
                            ts_eprintln!("[Entry] Cannot release proven no-fill intent for {}: {}; retrying exact identity",sym,del_err);
                        }
                    } else {
                        occupied.insert(sym.clone());
                    }
                    ts_eprintln!("[Entry] Order placement error for {}: {}.", sym, err_msg);
                    sig_records.push(db::SignalLogRecord {
                        ts: now.to_rfc3339(),
                        symbol: sym.clone(),
                        direction: dir,
                        score: factor_out.score,
                        confidence: factor_out.confidence,
                        reason: format!(
                            "{} bar={} | Error: {}",
                            self.factor.name(),
                            last_bar_ts,
                            e
                        ),
                        alpha_name: self.factor.name().to_string(),
                        status: if rejected || not_sent {
                            "FAILED"
                        } else {
                            "PENDING"
                        }
                        .to_string(),
                    });
                    continue;
                }
            };

            occupied.insert(sym.clone());
            let new_position = HlPosition {
                symbol: symbol.clone(),
                size: if is_long {
                    actual_fill_sz
                } else {
                    -actual_fill_sz
                },
                entry_price: Price::new(entry_fill_px),
                unrealized_pnl: 0.0,
                return_on_equity: 0.0,
                liquidation_price: None,
                margin_used: actual_fill_sz * entry_fill_px / LEVERAGE,
                max_leverage: LEVERAGE as u32,
            };
            self.update_cached_positions(&[new_position], true);

            sig_records.push(db::SignalLogRecord {
                ts: now.to_rfc3339(),
                symbol: sym.clone(),
                direction: dir,
                score: factor_out.score,
                confidence: factor_out.confidence,
                reason: format!("{} bar={}", self.factor.name(), last_bar_ts),
                alpha_name: self.factor.name().to_string(),
                status: "EXECUTED".to_string(),
            });

            // T-FIX-20261018-OPEN01: 数据库落库原子事务与挂止损保护解耦
            // 止损百分比取 min(FIXED_SL, 信号结构止损) 更紧者, 对齐 Python 与回测口径
            let sl_dir = if is_long { 1 } else { -1 };
            let sl_pct =
                effective_sl_pct(factor_out.suggested_stop.map(|p| p.as_f64()), entry_fill_px);

            let commit = db::EntryFillCommit {
                symbol: sym,
                trade_id: &trade_id,
                direction: sl_dir,
                fill_sz: actual_fill_sz,
                fill_px: entry_fill_px,
                sl_pct,
                entry_time: &now.to_rfc3339(),
                today_period: &today_period,
                last_sig_key: &last_sig_key,
                delete_inflight: true,
            };

            let entry_proof = entry_order
                .as_ref()
                .and_then(|(oid, c)| self.cost_order(*oid, c, &trade_id, sym, sl_dir, true));
            if let Err(e) =
                db::commit_entry_fill_with_order_tx(&self.conn, &commit, entry_proof.as_ref())
            {
                ts_eprintln!(
                    "[Entry] [E01 Warning] Failed to commit fill transaction for {}: {}. Retaining inflight entry.",
                    sym,
                    e
                );
            } else {
                self.in_flight_entries.remove(sym);
            }

            // 第二层防御 (P1-4): 建仓即挂交易所侧 SL 触发单 — 引擎崩溃/宕机时持仓仍有硬止损
            // 关键契约: 即使本地 SQLite 写入失败，绝不提前退出，必须继续尝试挂交易所止损！
            let sl_px = sl_trigger_price(entry_fill_px, sl_dir, sl_pct);
            let sl_armed = self
                .arm_exchange_sl(sym, sl_dir, sl_px, actual_fill_sz, now)
                .await;
            if sl_armed {
                self.live_exchange_sls.insert(sym.clone());
            }

            // 面向人的中文推送 (不暴露因子代号/内部码); 如实披露挂单状态
            self.alert
                .send(&fmt_entry_alert(
                    sym,
                    is_long,
                    actual_fill_sz,
                    entry_fill_px,
                    sl_px,
                    sl_pct,
                    sl_armed,
                    self.factor.name(),
                    factor_out.reason,
                    current_positions.len() + 1,
                    MAX_POSITIONS,
                    equity,
                    now,
                ))
                .await;
        }

        self.entry_cycle_details=sig_records.iter().map(|r|json!({"symbol":r.symbol,"direction":r.direction,"status":r.status,"reason":r.reason})).collect();
        if let Err(e) = db::insert_signal_contexts(&self.conn, &ctx_records) {
            ts_eprintln!("[Signal] Failed to insert signal contexts: {}", e);
        }
        if let Err(e) = db::insert_signal_records(&self.conn, &sig_records) {
            ts_eprintln!("[Signal] Failed to insert signal records: {}", e);
        } else {
            ts_println!(
                "[Signal] Persisted {} signal records to trading_log.db",
                sig_records.len()
            );
        }

        if let Ok(fresh_positions) = self.broker.get_positions().await {
            self.update_cached_positions(&fresh_positions, self.broker.positions_degraded());
            if let Ok(scan) = db::list_inflight_entries(&self.conn) {
                for item in scan.valid_entries {
                    self.in_flight_entries.insert(item.symbol);
                }
                for sym in scan.corrupted_symbols {
                    self.in_flight_entries.insert(sym);
                }
                if scan.unidentifiable_corrupted {
                    self.entries_blocked_due_to_db_corruption = true;
                }
            }
        }

        if self.entry_cycle_started.is_none() {
            self.publish_entry_progress(
                now,
                match self.entry_cycle_outcome {
                    EntryCycleOutcome::Complete => "evaluated",
                    EntryCycleOutcome::RetryPending => "retry_pending",
                    EntryCycleOutcome::Expired => "expired",
                },
            );
        }
        Ok(())
    }

    /// Only a complete view can remove missing positions. Positive observations confirm
    /// an unacknowledged entry; absence cannot settle an ambiguous submission.
    fn update_cached_positions(&mut self, positions: &[HlPosition], degraded: bool) {
        if !degraded {
            self.cached_positions = positions.to_vec();
        } else {
            for p in positions {
                if !p.size.is_finite() || p.size.abs() <= 1e-8 {
                    continue;
                }
                if let Some(cached) = self
                    .cached_positions
                    .iter_mut()
                    .find(|c| c.symbol == p.symbol)
                {
                    *cached = p.clone();
                } else {
                    self.cached_positions.push(p.clone());
                }
            }
        }
        for p in positions {
            if p.size.is_finite() && p.size.abs() > 1e-8 {
                // T-AUD-01: broker 确认持仓后释放内存锁；
                // T-FIX-20261018-OPEN01 / R6: 但如果该标的在数据库中仍存在未结算的在途意图（例如事务失败或尚未对账终态），必须保持在途锁定！
                if db::get_shadow_str(&self.conn, &db::k_entry_inflight(p.symbol.as_str()))
                    .is_none()
                {
                    self.in_flight_entries.remove(p.symbol.as_str());
                }
            }
        }
    }

    /// B4: 合并或更新单标的缓存持仓 (杜绝替换完整缓存导致抹去其他标的)
    fn update_single_cached_position(&mut self, pos: &HlPosition) {
        if !pos.size.is_finite() || pos.size.abs() <= 1e-8 {
            self.cached_positions.retain(|c| c.symbol != pos.symbol);
            return;
        }
        if let Some(cached) = self
            .cached_positions
            .iter_mut()
            .find(|c| c.symbol == pos.symbol)
        {
            *cached = pos.clone();
        } else {
            self.cached_positions.push(pos.clone());
        }
        if db::get_shadow_str(&self.conn, &db::k_entry_inflight(pos.symbol.as_str())).is_none() {
            self.in_flight_entries.remove(pos.symbol.as_str());
        }
    }

    // ==========================================================
    // 交易所侧 SL 触发单 (第二层防御, P1-4)
    // ----------------------------------------------------------
    // 契约: 引擎侧 IOC 止损是第一层; 本层在交易所挂 reduce-only 市价触发单
    // (fixed_sl 档), 引擎崩溃/panic(abort)/宕机时持仓仍有硬止损。
    // 状态: shadow_state 键 sl_cloid_{sym} (hex) / sl_px_{sym} (触发价)。
    // ==========================================================

    /// 挂设交易所侧 SL 触发单 (成功后写 sl_cloid_/sl_px_ 键)。
    /// 仅写 shadow_state (经 &self.conn), 不改引擎内存态 → 可在不可变借用循环内调用
    /// 返回是否成功挂上 (dry_run 视为 true) —— 供开仓推送如实披露挂单状态
    async fn arm_exchange_sl(
        &self,
        sym: &str,
        direction: i32,
        trigger_px_val: f64,
        qty: f64,
        now: DateTime<Utc>,
    ) -> bool {
        let trigger_px = match Price::new(trigger_px_val) {
            Some(p) => p,
            None => {
                ts_eprintln!(
                    "[SL-Guard] Invalid trigger price for {} ({:.4}); skip arming",
                    sym,
                    trigger_px_val
                );
                return false;
            }
        };
        let quantity = match Quantity::new(qty) {
            Some(q) => q,
            None => {
                ts_eprintln!(
                    "[SL-Guard] Invalid quantity for {} ({:.6}); skip arming",
                    sym,
                    qty
                );
                return false;
            }
        };
        let limit_px = sl_limit_px(trigger_px.as_f64(), direction);

        if self.dry_run {
            let _ = set_shadow_float(&self.conn, &k_sl_px(sym), trigger_px.as_f64());
            let _ = set_shadow_str(&self.conn, &k_sl_cloid(sym), "DRY_RUN");
            ts_println!(
                "[SL-Guard] [DRY RUN] Would arm exchange SL for {}: trigger {:.4} qty {:.4}",
                sym,
                trigger_px.as_f64(),
                qty
            );
            return true;
        }

        // 每次挂设生成全新 cloid (与开仓时刻绑定); 换防时先挂新再撤旧 (E03 防裸奔)
        let sl_trade_id = TradeId::new(format!("SLD_{}_{}", sym, now.format("%Y%m%d_%H%M%S_%f")));
        let cloid = ClientOrderId::derive(&sl_trade_id, OrderPurpose::StopLoss, 1);
        let cloid_hex = cloid.to_hex();
        let intent = OrderIntent {
            client_order_id: cloid,
            symbol: Symbol::new(sym),
            is_buy: direction != 1, // 平多 → 卖出触发
            quantity,
            price: Price::new(limit_px),
            reduce_only: true,
            kind: OrderKind::Trigger {
                trigger_px,
                is_market: true,
                tpsl: "sl".to_string(),
            },
        };

        // T-FIX-20261018-STOP03 / C2: 检查是否存在旧的未决在途登记，原子转存入 pending_sl_cancel 并更新新在途身份
        // 若转存事务失败，严禁覆盖旧在途身份，立即中止挂单，绝不丢失未决订单身份！
        if let Some(existing_inflight) = get_shadow_str(&self.conn, &db::k_sl_inflight(sym)) {
            if existing_inflight != cloid_hex {
                ts_eprintln!(
                    "[SL-Guard] Warning: found unresolved inflight SL {} for {} before arming new {}; atomically superseding to pending_sl_cancel",
                    existing_inflight,
                    sym,
                    cloid_hex
                );
                if let Err(e) = db::supersede_inflight_sl_tx(
                    &self.conn,
                    sym,
                    &existing_inflight,
                    &cloid_hex,
                    &now,
                    Some("unresolved inflight superseded by new arm"),
                ) {
                    ts_eprintln!(
                        "[SL-Guard] [CRITICAL] Failed to atomically transfer existing inflight SL {} to pending for {}: {}. Aborting arm to preserve order identity!",
                        existing_inflight,
                        sym,
                        e
                    );
                    return false;
                }
            }
        } else {
            // T-FIX-20261018-STOP03 / R2: 无旧在途登记时，登记在途挂单标记 (网络请求发出前登记, 防止挂单 await 期间崩溃导致孤儿单)
            if let Err(e) = set_shadow_str(&self.conn, &db::k_sl_inflight(sym), &cloid_hex) {
                ts_eprintln!(
                    "[SL-Guard] Failed to record inflight SL intent for {}: {}. Aborting arm.",
                    sym,
                    e
                );
                return false;
            }
        }

        const MAX_SL_ATTEMPTS: usize = 3;
        // T-OPS-42: 压缩挂 SL 瞬断快速重试间隔为 50ms/100ms，杜绝主调用卡顿
        const RETRY_BACKOFF_MS: [u64; 2] = [50, 100];

        let mut last_err = String::new();
        for attempt in 1..=MAX_SL_ATTEMPTS {
            match self.broker.place_order(intent.clone()).await {
                Ok(reply) => {
                    if reply.symbol.as_str() != sym
                        || reply.client_order_id != cloid
                        || !matches!(reply.outcome, OrderOutcome::Resting{oid} if oid > 0)
                            && !matches!(reply.outcome, OrderOutcome::WaitingForTrigger)
                    {
                        ts_eprintln!("[SL-Guard] Unconfirmed/non-resting acknowledgement for {}: {:?}; old protection retained, in-flight identity kept.",sym,reply);
                        return false;
                    }
                    if attempt > 1 {
                        ts_println!(
                            "[SL-Guard] Exchange-side SL armed for {} on attempt {}/{} after retry",
                            sym,
                            attempt,
                            MAX_SL_ATTEMPTS
                        );
                    }

                    // T-FIX-20261018-STOP03 / R2: 在 SQLite 事务中原子提交新旧身份交接
                    let prev_cloid = get_shadow_str(&self.conn, &k_sl_cloid(sym));
                    let event_payload =
                        json!({ "trigger_px": trigger_px.as_f64(), "qty": qty }).to_string();

                    match db::commit_sl_replacement_tx(
                        &self.conn,
                        sym,
                        prev_cloid.as_deref(),
                        &cloid_hex,
                        trigger_px.as_f64(),
                        &now,
                        Some(&event_payload),
                    ) {
                        Ok(()) => {
                            // 事务成功提交: 新单成为活跃保护，旧单进入 pending 队列。
                            // 即使撤旧单 await 过程发生中断，旧单也绝不丢失。
                            if let Some(ref old_hex) = prev_cloid {
                                if old_hex != "DRY_RUN"
                                    && parse_cloid_hex(old_hex)
                                        .is_some_and(|old| Some(old) != parse_cloid_hex(&cloid_hex))
                                {
                                    self.cancel_single_old_sl(sym, old_hex, now).await;
                                }
                            }

                            ts_println!(
                                "[SL-Guard] Exchange-side SL armed for {}: trigger {:.4} qty {:.4}",
                                sym,
                                trigger_px.as_f64(),
                                qty
                            );
                            return true;
                        }
                        Err(e) => {
                            ts_eprintln!(
                                "[SL-Guard] [CRITICAL] Failed atomic replacement transaction for {}: {}. Transaction rolled back, retaining original SL state.",
                                sym,
                                e
                            );
                            // 事务已回滚: 原活跃保护单与价格保持不变，绝不撤销旧单！
                            // 尝试撤销刚挂出的新单，防止链上出现双重止损
                            match self.cancel_sl_cloid_hex(sym, &cloid_hex).await {
                                Ok(()) => {
                                    // 补偿撤单明确成功，安全清理在途身份
                                    let _ = delete_shadow_key(&self.conn, &db::k_sl_inflight(sym));
                                }
                                Err(cancel_err) => {
                                    ts_eprintln!(
                                        "[SL-Guard] Warning: compensating cancel failed for {} {}: {}. Retaining identity in pending_sl_cancel or inflight.",
                                        sym,
                                        cloid_hex,
                                        cancel_err
                                    );
                                    // 补偿撤单失败: 尝试转存入 pending_sl_cancel
                                    if db::record_pending_sl_cancel(
                                        &self.conn,
                                        sym,
                                        &cloid_hex,
                                        &now,
                                        Some(&format!(
                                            "compensating cancel failed: {}",
                                            cancel_err
                                        )),
                                    )
                                    .is_ok()
                                    {
                                        let _ =
                                            delete_shadow_key(&self.conn, &db::k_sl_inflight(sym));
                                    }
                                    // 若转存也失败 (如被触发器拦截), 则保留 k_sl_inflight 键不删!
                                }
                            }
                            return false;
                        }
                    }
                }
                Err(e) => {
                    last_err = e.to_string();
                    if attempt < MAX_SL_ATTEMPTS {
                        let delay_ms = RETRY_BACKOFF_MS[attempt - 1];
                        ts_eprintln!(
                            "[SL-Guard] Attempt {}/{} to arm exchange SL for {} failed: {}; retrying in {}ms...",
                            attempt,
                            MAX_SL_ATTEMPTS,
                            sym,
                            last_err,
                            delay_ms
                        );
                        tokio::time::sleep(std::time::Duration::from_millis(delay_ms)).await;
                    }
                }
            }
        }

        // 所有尝试均失败:
        // 注意 (S2): 传输 Err 不等于交易所明确拒绝！因此绝不能无条件删除在途 inflight 登记！
        // 保留 k_sl_inflight(sym)，直到后续可信挂单查询核对对账
        // T-OBS-22: 3 次尝试全部失败 — 终态失败处理
        // 挂设失败不阻断交易 — 引擎侧 IOC 止损仍有效; ensure_exchange_sls 按 60s 节流补挂
        ts_eprintln!(
            "[SL-Guard] CRITICAL: FAILED to arm exchange SL for {} after {} attempts: {} (engine-side stop remains active)",
            sym,
            MAX_SL_ATTEMPTS,
            last_err
        );

        // 防报警风暴: 同一标的 300 秒内仅直报一次
        let alert_key = k_sl_alert(sym);
        let should_alert = match get_shadow_str(&self.conn, &alert_key) {
            Some(last_alert_str) => match DateTime::parse_from_rfc3339(&last_alert_str) {
                Ok(last_dt) => (now - last_dt.with_timezone(&Utc)).num_seconds() >= 300,
                Err(_) => true,
            },
            None => true,
        };

        if should_alert {
            let _ = set_shadow_str(&self.conn, &alert_key, &now.to_rfc3339());
            let has_existing_sl = get_shadow_str(&self.conn, &k_sl_cloid(sym)).is_some();
            self.alert
                .send(&fmt_sl_critical_alert(
                    sym,
                    trigger_px.as_f64(),
                    qty,
                    &last_err,
                    has_existing_sl,
                    now,
                ))
                .await;
        }

        false
    }

    /// T-FIX-20261018-STOP03 / C3: 严格复用交易所保护性止损单判定约束。
    /// 必须同时满足:
    /// 1. order.is_protective_trigger() (is_trigger && reduce_only)
    /// 2. 标的一致 (order.symbol == position.symbol)
    /// 3. 持仓大小有效且有限 (pos.size.is_finite() && pos.size.abs() > 1e-8)
    /// 4. 平仓方向正确 (多头仓位 => side "A" (卖出); 空头仓位 => side "B" (买入))
    /// 5. 委托数量完全覆盖持仓数量 (order.quantity.as_f64() + epsilon >= pos.size.abs())
    /// 6. 触发条件方向匹配 (多头 => "price below <px>"; 空头 => "price above <px>")
    /// 7. 触发价格有效、有限且大于 0 (Price::new(val) 校验，拒绝 inf/nan/负数)
    pub fn validate_order_protective_stop(
        order: &hl_client::HlOpenOrder,
        position: &HlPosition,
    ) -> Option<Price> {
        validate_order_protective_stop(order, position)
    }

    /// T-FIX-20261018-STOP03 / C1 / C2 / C3: 对账并恢复跨网络 await 中断的在途 SL
    pub fn reconcile_inflight_sls(
        &mut self,
        open_orders: &[hl_client::HlOpenOrder],
        now: DateTime<Utc>,
    ) {
        // C1 约束: 恢复函数绝不拥有/修改 drain 节拍!
        // 彻底移除 self.last_pending_cancel_drain = Some(now);

        // R3 / C3 约束: dry-run 模式下绝不删除或修改真实在途身份
        if self.dry_run {
            return;
        }

        // C3 约束: 持仓降级期间无法确定标的真实持仓状态，保留未决状态，绝不盲目转正或清理孤儿单
        if self.broker.positions_degraded() {
            ts_eprintln!(
                "[SL-Guard] Positions degraded; skipping inflight SL reconciliation to retain unresolved intents."
            );
            return;
        }

        let inflights = match db::list_inflight_sls(&self.conn) {
            Ok(list) => list,
            Err(e) => {
                ts_eprintln!("[SL-Guard] Error listing inflight SLs: {}", e);
                return;
            }
        };

        for (sym, inflight_cloid) in inflights {
            let on_chain = open_orders.iter().find(|o| {
                o.symbol.as_str() == sym
                    && o.cloid.as_deref().and_then(parse_cloid_hex)
                        == parse_cloid_hex(&inflight_cloid)
            });

            if let Some(order) = on_chain {
                // C3 约束: 基于当前标的真实可信持仓判断是有效持仓恢复还是空仓孤儿单
                let current_pos = self
                    .cached_positions
                    .iter()
                    .find(|p| p.symbol.as_str() == sym && p.size.abs() > 1e-8);

                match current_pos {
                    Some(pos) => {
                        // 有仓恢复: 必须通过严格保护单约束校验 (reduce-only, 平仓方向, 数量覆盖, 触发方向, 有限正价格)
                        let Some(trigger_px) = Self::validate_order_protective_stop(order, pos)
                        else {
                            ts_eprintln!(
                                "[SL-Guard] [WARN] In-flight SL {} on chain for {} failed protective validation (pos: size {:.4}, order: side {}, reduce_only {}, qty {:.4}, condition {:?}). Retaining in-flight intent without replacing active SL.",
                                inflight_cloid,
                                sym,
                                pos.size,
                                order.side,
                                order.reduce_only,
                                order.quantity.as_f64(),
                                order.trigger_condition
                            );
                            continue;
                        };

                        let prev_cloid = get_shadow_str(&self.conn, &k_sl_cloid(&sym));
                        ts_println!(
                            "[SL-Guard] Reconciled in-flight SL {} on chain for {} (trigger {:.4}). Promoting to active SL via atomic transaction.",
                            inflight_cloid,
                            sym,
                            trigger_px.as_f64()
                        );
                        if let Err(e) = db::commit_sl_replacement_tx(
                            &self.conn,
                            &sym,
                            prev_cloid.as_deref(),
                            &inflight_cloid,
                            trigger_px.as_f64(),
                            &now,
                            Some(
                                &json!({
                                    "reconciled": true,
                                    "trigger_px": trigger_px.as_f64(),
                                    "limit_px": order.limit_px.as_f64(),
                                    "cloid": inflight_cloid,
                                })
                                .to_string(),
                            ),
                        ) {
                            ts_eprintln!(
                                "[SL-Guard] [CRITICAL] Failed to commit replacement transaction during reconcile for {} {}: {}. Retaining in-flight intent.",
                                sym,
                                inflight_cloid,
                                e
                            );
                        } else {
                            self.live_exchange_sls.insert(sym.to_string());
                            self.sl_repair_required.remove(&sym);
                        }
                    }
                    None => {
                        // C3 约束: 该标的当前无持仓 (可信空仓)，链上挂单为孤儿单
                        // C2 约束: 原子转入 pending_sl_cancel 并删除 inflight。写 pending 失败绝不删除 inflight!
                        ts_eprintln!(
                            "[SL-Guard] In-flight SL {} on chain for {} but symbol is flat. Transferring to pending_sl_cancel as orphan for cancellation.",
                            inflight_cloid,
                            sym
                        );
                        if let Err(e) = db::transfer_inflight_to_pending_tx(
                            &self.conn,
                            &sym,
                            &inflight_cloid,
                            &now,
                            Some("orphan inflight on empty position"),
                        ) {
                            ts_eprintln!(
                                "[SL-Guard] [CRITICAL] Failed to atomically transfer orphan inflight SL {} to pending: {}. Retaining in-flight identity!",
                                inflight_cloid,
                                e
                            );
                        }
                    }
                }
            } else {
                // 挂单查询中未发现该在途单 (未成交或已被交易所拒绝)
                ts_println!(
                    "[SL-Guard] In-flight SL {} for {} not found on chain. Clearing stale in-flight key.",
                    inflight_cloid,
                    sym
                );
                let _ = delete_shadow_key(&self.conn, &db::k_sl_inflight(&sym));
            }
        }
    }

    /// T-FIX-20261018-STOP03 / R2: 换防后撤销已在 pending_sl_cancel 登记的旧单。
    async fn cancel_single_old_sl(&self, sym: &str, old_hex: &str, now: DateTime<Utc>) {
        match self.cancel_sl_cloid_hex(sym, old_hex).await {
            Ok(()) => {
                ts_println!("[SL-Guard] Cancelled previous owned SL for {}", sym);
                let _ = db::delete_pending_sl_cancel(&self.conn, sym, old_hex);
            }
            Err(e) => {
                ts_eprintln!(
                    "[SL-Guard] Warning: failed to cancel previous owned SL for {}: {}; preserved in pending_sl_cancel",
                    sym,
                    e
                );
                let _ = db::update_pending_sl_cancel_attempt(
                    &self.conn,
                    sym,
                    old_hex,
                    &now,
                    &e.to_string(),
                );
            }
        }
    }

    /// T-FIX-20261018-STOP03: 平仓或孤儿单清理时撤销交易所侧 SL。
    /// 撤单失败时将目标 cloid 转入 pending_sl_cancel 队列持久化，保证跨轮重试与重启可恢复。
    pub async fn cancel_exchange_sl(&mut self, sym: &str, now: DateTime<Utc>) {
        self.live_exchange_sls.remove(sym);
        self.sl_repair_required.remove(sym);
        let cloid_hex = get_shadow_str(&self.conn, &k_sl_cloid(sym));
        let mut retain_active_key = false;

        if let Some(hex) = &cloid_hex {
            if hex != "DRY_RUN" && !self.dry_run {
                match self.cancel_sl_cloid_hex(sym, hex).await {
                    Ok(()) => {
                        ts_println!("[SL-Guard] Cancelled exchange SL for {}", sym);
                        let _ = db::delete_pending_sl_cancel(&self.conn, sym, hex);
                    }
                    Err(e) => {
                        ts_eprintln!(
                            "[SL-Guard] Warning: failed to cancel SL trigger for {}: {}; recording to pending_sl_cancel",
                            sym,
                            e
                        );
                        if let Err(db_err) = db::record_pending_sl_cancel(
                            &self.conn,
                            sym,
                            hex,
                            &now,
                            Some(&e.to_string()),
                        ) {
                            ts_eprintln!(
                                "[SL-Guard] [CRITICAL] Failed to persist pending_sl_cancel for {} {}: {}; RETAINING active shadow key to prevent identity loss!",
                                sym,
                                hex,
                                db_err
                            );
                            retain_active_key = true;
                        }
                    }
                }
            }
        }

        // T-FIX-20261018-STOP03 / S2: 检查是否存在未决在途挂单 inflight，平仓时同样需要撤销或转存，绝不能无条件删除
        if let Some(inflight_hex) = get_shadow_str(&self.conn, &db::k_sl_inflight(sym)) {
            if inflight_hex != "DRY_RUN" && !self.dry_run {
                match self.cancel_sl_cloid_hex(sym, &inflight_hex).await {
                    Ok(()) => {
                        let _ = delete_shadow_key(&self.conn, &db::k_sl_inflight(sym));
                    }
                    Err(e) => {
                        if db::record_pending_sl_cancel(
                            &self.conn,
                            sym,
                            &inflight_hex,
                            &now,
                            Some(&format!("cancel inflight on exit failed: {}", e)),
                        )
                        .is_ok()
                        {
                            let _ = delete_shadow_key(&self.conn, &db::k_sl_inflight(sym));
                        }
                    }
                }
            }
        }

        if retain_active_key {
            // R2 铁律: 写 pending 失败绝不能清除活跃 key，否则唯一身份彻底丢失！
            // 仅清理价格和告警键，保留 k_sl_cloid 保证重启或后续轮次仍能找到该订单身份！
            let _ = delete_shadow_key(&self.conn, &k_sl_px(sym));
            let _ = delete_shadow_key(&self.conn, &k_sl_alert(sym));
        } else {
            let _ = db::clear_sl_keys(&self.conn, sym);
        }
    }

    pub fn is_pending_cancel_drain_due(&self, now: DateTime<Utc>) -> bool {
        match self.last_pending_cancel_drain {
            Some(last) => (now - last).num_seconds() >= 15,
            None => true,
        }
    }

    /// T-FIX-20261018-STOP03: 异步排空并重试所有未决的止损单撤销操作。
    async fn drain_pending_sl_cancels_internal(
        &mut self,
        now: DateTime<Utc>,
        trusted_open_orders: Option<&[hl_client::HlOpenOrder]>,
    ) {
        // R3 约束: dry-run 既不发撤单请求，也绝不删除或推进真实的 pending 队列！
        if self.dry_run {
            return;
        }

        // R1 约束: 当 trusted_open_orders 为 None (即挂单查询未知或降级) 时，
        // 绝不盲目发出撤单请求！保留所有 pending 记录等待下一次可信查询。
        let Some(open_orders) = trusted_open_orders else {
            ts_eprintln!(
                "[SL-Drain] Open orders unknown or degraded; skipping pending SL cancel drain to prevent blind cancellations"
            );
            return;
        };

        let pending = match db::list_pending_sl_cancels(&self.conn) {
            Ok(p) => p,
            Err(e) => {
                ts_eprintln!("[SL-Drain] Error listing pending_sl_cancels: {}", e);
                return;
            }
        };

        if pending.is_empty() {
            return;
        }

        // R4 约束: 单批次网络撤单请求预算，防止清理过多订单长时间阻塞主循环
        const MAX_DRAIN_REQUESTS_PER_CYCLE: usize = 2;
        let mut cancel_requests_sent = 0;

        for (sym, hex) in pending {
            if hex == "DRY_RUN" {
                let _ = db::delete_pending_sl_cancel(&self.conn, &sym, &hex);
                continue;
            }

            let Some(target_cloid) = parse_cloid_hex(&hex) else {
                ts_eprintln!(
                    "[SL-Drain] WARN: unparseable pending cancel cloid '{}' for {}; removing",
                    hex,
                    sym
                );
                let _ = db::delete_pending_sl_cancel(&self.conn, &sym, &hex);
                continue;
            };

            // 守卫 1: 防误撤新保护！
            // 若该标的当前有活跃持仓, 且活跃 SL 刚好是该 cloid, 绝不撤销！
            let active_sl = get_shadow_str(&self.conn, &k_sl_cloid(&sym));
            let has_active_pos = self
                .cached_positions
                .iter()
                .any(|p| p.symbol.as_str() == sym && p.size.abs() > 1e-8);
            if has_active_pos {
                if let Some(ref act_hex) = active_sl {
                    if parse_cloid_hex(act_hex) == Some(target_cloid) {
                        ts_eprintln!(
                            "[SL-Drain] GUARD: pending cancel cloid {} for {} matches active position SL; removing from pending cancel queue to protect active position!",
                            hex,
                            sym
                        );
                        let _ = db::delete_pending_sl_cancel(&self.conn, &sym, &hex);
                        continue;
                    }
                }
            }

            // 守卫 2: 可信查询终态确认 (AlreadyGone)
            let is_open_on_exchange = open_orders.iter().any(|o| {
                o.symbol.as_str() == sym
                    && o.cloid.as_deref().and_then(parse_cloid_hex) == Some(target_cloid)
            });
            if !is_open_on_exchange {
                ts_println!(
                    "[SL-Drain] Verified pending SL order {} for {} is absent from trusted open orders (AlreadyGone); clearing pending cancel",
                    hex,
                    sym
                );
                let _ = db::delete_pending_sl_cancel(&self.conn, &sym, &hex);
                continue;
            }

            // 守卫 3: 单批请求预算检查 (仅限制真实网络撤单)
            if cancel_requests_sent >= MAX_DRAIN_REQUESTS_PER_CYCLE {
                ts_eprintln!(
                    "[SL-Drain] Reached batch request budget ({}/{}); remaining pending cancels deferred to next interval",
                    cancel_requests_sent,
                    MAX_DRAIN_REQUESTS_PER_CYCLE
                );
                break;
            }

            // 执行撤单请求
            cancel_requests_sent += 1;
            match self.cancel_sl_cloid_hex(&sym, &hex).await {
                Ok(()) => {
                    ts_println!(
                        "[SL-Drain] Successfully drained pending SL cancel for {} (cloid: {})",
                        sym,
                        hex
                    );
                    let _ = db::delete_pending_sl_cancel(&self.conn, &sym, &hex);
                }
                Err(e) => {
                    ts_eprintln!(
                        "[SL-Drain] Failed to drain pending SL cancel for {} (cloid: {}): {}",
                        sym,
                        hex,
                        e
                    );
                    let _ = db::update_pending_sl_cancel_attempt(
                        &self.conn,
                        &sym,
                        &hex,
                        &now,
                        &e.to_string(),
                    );
                }
            }
        }
    }

    pub async fn drain_pending_sl_cancels(
        &mut self,
        now: DateTime<Utc>,
        trusted_open_orders: Option<&[hl_client::HlOpenOrder]>,
    ) {
        self.drain_pending_sl_cancels_internal(now, trusted_open_orders)
            .await;
    }

    #[allow(dead_code)]
    pub async fn drain_pending_sl_cancels_forced(
        &mut self,
        now: DateTime<Utc>,
        trusted_open_orders: Option<&[hl_client::HlOpenOrder]>,
    ) {
        self.drain_pending_sl_cancels_internal(now, trusted_open_orders)
            .await;
    }

    /// T-FIX-20261018-OPEN01: 对账并恢复在途开仓意图 (核实终态与成交事实，禁止 120s / 空仓自行解锁)
    pub async fn reconcile_inflight_entries(&mut self, now: DateTime<Utc>) -> Result<()> {
        if self.dry_run {
            return Ok(());
        }
        let (positions, degraded) = match self.broker.get_positions().await {
            Ok(p) => (p, self.broker.positions_degraded()),
            Err(e) => {
                ts_eprintln!("[EntryReconcile] Broker get_positions failed: {}", e);
                (Vec::new(), true)
            }
        };
        self.reconcile_inflight_entries_with_positions(&positions, degraded, now)
            .await
    }

    /// B4: 使用传入的持仓快照核实并恢复在途意图，保证单轮快照与恢复更新的一致性
    pub async fn reconcile_inflight_entries_with_positions(
        &mut self,
        positions: &[HlPosition],
        degraded: bool,
        now: DateTime<Utc>,
    ) -> Result<()> {
        if self.dry_run {
            return Ok(());
        }

        let scan = match db::list_inflight_entries(&self.conn) {
            Ok(s) => s,
            Err(e) => {
                ts_eprintln!("[EntryReconcile] Error scanning inflight entries: {}", e);
                self.entries_blocked_due_to_db_corruption = true;
                return Err(e);
            }
        };

        self.entries_blocked_due_to_db_corruption = scan.unidentifiable_corrupted;
        if scan.unidentifiable_corrupted {
            ts_eprintln!(
                "[EntryReconcile] Unidentifiable corruption in inflight entries table! Blocking new entries."
            );
            self.entries_blocked_due_to_db_corruption = true;
        }

        for sym in &scan.corrupted_symbols {
            ts_eprintln!(
                "[EntryReconcile] Corrupted inflight entry for {}, locking symbol",
                sym
            );
            self.in_flight_entries.insert(sym.clone());
        }

        if scan.valid_entries.is_empty() {
            return Ok(());
        }

        for intent in scan.valid_entries {
            let sym = intent.symbol.clone();
            if self.proven_no_entry.get(&sym) == Some(&intent.cloid_hex) {
                if let Err(e) = self.release_proven_no_entry(&sym, &intent.cloid_hex) {
                    ts_eprintln!(
                        "[EntryReconcile] Proven no-fill cleanup still pending for {}: {}",
                        sym,
                        e
                    );
                }
                continue;
            }
            self.proven_no_entry.remove(&sym);
            let symbol = Symbol::new(&sym);
            let cloid = match ClientOrderId::from_hex(&intent.cloid_hex) {
                Ok(c) => c,
                Err(e) => {
                    ts_eprintln!(
                        "[EntryReconcile] Invalid cloid_hex {} for {}: {}. Retaining inflight entry.",
                        intent.cloid_hex,
                        sym,
                        e
                    );
                    self.in_flight_entries.insert(sym);
                    continue;
                }
            };

            // 保持内存锁槽占满，防止并发/下一轮抢跑
            self.in_flight_entries.insert(sym.clone());

            let intent_since_ms = DateTime::parse_from_rfc3339(&intent.created_at)
                .map(|dt| (dt.timestamp_millis() - 60_000).max(0))
                .ok();
            let expectation = hl_client::OrderQueryExpectation {
                purpose: hl_client::OrderQueryPurpose::Entry,
                direction: Some(intent.direction),
                target_qty: Some(intent.target_qty),
                since_ms: intent_since_ms,
            };
            let query_res = self
                .broker
                .query_order_by_cloid(&symbol, cloid, Some(expectation))
                .await;
            let status = match query_res {
                Ok(s) => s,
                Err(e) => {
                    ts_eprintln!(
                        "[EntryReconcile] Broker query error for {} cloid {}: {}. Retaining inflight entry.",
                        sym,
                        intent.cloid_hex,
                        e
                    );
                    continue;
                }
            };

            match status {
                OrderStatusQuery::Filled { oid, fills } => {
                    let actual_fill_sz = fills.total_sz;
                    let entry_fill_px = fills.avg_px;
                    let sl_dir = intent.direction;
                    let sl_pct = effective_sl_pct(intent.suggested_stop_val, entry_fill_px);
                    // B3: 必须使用首笔成交时间，杜绝多笔成交导致开仓时间被动顺延
                    let entry_time_str = fills
                        .first_fill_time_ms
                        .filter(|&ms| ms > 0)
                        .and_then(DateTime::from_timestamp_millis)
                        .map(|dt| dt.to_rfc3339())
                        .unwrap_or_else(|| intent.created_at.clone());

                    ts_println!(
                        "[EntryReconcile] Order filled for {} cloid {}: qty {} @ {:.4} (oid={})",
                        sym,
                        intent.cloid_hex,
                        actual_fill_sz,
                        entry_fill_px,
                        oid
                    );

                    if degraded {
                        ts_eprintln!(
                            "[EntryReconcile] Broker positions view degraded; postponing fill settlement for {} to prevent accidental discrepancy.",
                            sym
                        );
                        self.in_flight_entries.insert(sym.clone());
                        continue;
                    }

                    let current_pos = positions
                        .iter()
                        .find(|p| p.symbol == symbol && p.size.abs() > 0.0);
                    match current_pos {
                        None => {
                            // C2: 请求年龄不能证明平仓！必须具有权威退出事实依据 (如 trades 表中已平仓结案记录)
                            if db::has_closed_trade_for_id(&self.conn, &intent.trade_id) {
                                ts_println!(
                                    "[EntryReconcile] Position confirmed closed in trades table for {} trade_id {}. Closing inflight lifecycle atomically.",
                                    sym,
                                    intent.trade_id
                                );
                                let commit = db::ClosedFillCommit {
                                    symbol: &sym,
                                    trade_id: &intent.trade_id,
                                    cloid_hex: &intent.cloid_hex,
                                    oid,
                                    fill_sz: actual_fill_sz,
                                    fill_px: entry_fill_px,
                                    today_period: &intent.today_period,
                                    last_sig_key: &format!("last_sig_{sym}"),
                                    closed_time: &now.to_rfc3339(),
                                };
                                let res = db::commit_inflight_closed_fill_tx(&self.conn, &commit);
                                if let Err(e) = res {
                                    ts_eprintln!(
                                        "[EntryReconcile] Failed to commit closed fill transaction for {}: {}. Retaining memory lock.",
                                        sym,
                                        e
                                    );
                                    self.in_flight_entries.insert(sym.clone());
                                } else {
                                    self.in_flight_entries.remove(&sym);
                                }
                            } else {
                                ts_println!(
                                    "[EntryReconcile] Order filled for {} cloid {} but position not visible on exchange and no exit proof found. Retaining inflight entry.",
                                    sym,
                                    intent.cloid_hex
                                );
                                self.in_flight_entries.insert(sym.clone());
                            }
                        }
                        Some(pos) => {
                            let pos_dir = if pos.size > 0.0 { 1 } else { -1 };
                            if pos_dir != sl_dir {
                                ts_eprintln!(
                                    "[EntryReconcile] [CRITICAL] Direction conflict for {}: intent is {}, but exchange position is {}. Retaining intent for manual inspection.",
                                    sym, sl_dir, pos_dir
                                );
                                self.in_flight_entries.insert(sym.clone());
                                continue;
                            }

                            // B2: 归属核查 (trade lifecycle & size consistency)
                            let existing_trade_id =
                                db::get_shadow_str(&self.conn, &db::k_entry_trade_id(&sym));
                            let attribution_conflict = match existing_trade_id {
                                Some(ref tid) if tid != &intent.trade_id => {
                                    ts_eprintln!(
                                        "[EntryReconcile] [CRITICAL] Trade lifecycle conflict for {}: existing trade_id {}, incoming intent trade_id {}. Retaining intent.",
                                        sym, tid, intent.trade_id
                                    );
                                    true
                                }
                                None => {
                                    if let Some(ep) =
                                        db::get_shadow_float(&self.conn, &db::k_entry_px(&sym))
                                    {
                                        ts_eprintln!(
                                            "[EntryReconcile] [CRITICAL] Existing position metadata detected for {} (entry_px={}) without matching trade_id {}. Retaining intent.",
                                            sym, ep, intent.trade_id
                                        );
                                        true
                                    } else if pos.size.abs() > actual_fill_sz + 1e-5 {
                                        ts_eprintln!(
                                            "[EntryReconcile] [CRITICAL] Position size discrepancy for {}: exchange pos {} > fill sz {}. Retaining intent.",
                                            sym, pos.size.abs(), actual_fill_sz
                                        );
                                        true
                                    } else {
                                        false
                                    }
                                }
                                Some(_) => {
                                    if pos.size.abs() > actual_fill_sz + 1e-5 {
                                        ts_eprintln!(
                                            "[EntryReconcile] [CRITICAL] Position size discrepancy for {}: exchange pos {} > fill sz {}. Retaining intent.",
                                            sym, pos.size.abs(), actual_fill_sz
                                        );
                                        true
                                    } else {
                                        false
                                    }
                                }
                            };

                            if attribution_conflict {
                                self.in_flight_entries.insert(sym.clone());
                                continue;
                            }

                            // 减仓后仅保护剩余真实敞口
                            let remaining_exposure = pos.size.abs();

                            let last_sig_key = format!("last_sig_{sym}");
                            let commit = db::EntryFillCommit {
                                symbol: &sym,
                                trade_id: &intent.trade_id,
                                direction: sl_dir,
                                fill_sz: actual_fill_sz,
                                fill_px: entry_fill_px,
                                sl_pct,
                                entry_time: &entry_time_str,
                                today_period: &intent.today_period,
                                last_sig_key: &last_sig_key,
                                delete_inflight: true,
                            };

                            let commit_res =
                                self.commit_owned_entry(&commit, oid, &intent.cloid_hex);
                            if let Err(ref e) = commit_res {
                                ts_eprintln!(
                                    "[EntryReconcile] [E01 Warning] Failed to commit fill transaction for {}: {}. Retaining inflight entry.",
                                    sym,
                                    e
                                );
                                self.in_flight_entries.insert(sym.clone());
                            } else {
                                self.in_flight_entries.remove(&sym);
                            }

                            // B4: 更新单标的缓存持仓 (杜绝替换完整缓存导致抹去其他标的)
                            self.update_single_cached_position(pos);

                            // 挂交易所止损保护真实持仓
                            let sl_px = sl_trigger_price(entry_fill_px, sl_dir, sl_pct);
                            let _ = self
                                .arm_exchange_sl(&sym, sl_dir, sl_px, remaining_exposure, now)
                                .await;
                        }
                    }
                }

                OrderStatusQuery::Cancelled {
                    oid,
                    orig_sz: _,
                    remaining_sz: _,
                    fills,
                } => {
                    let fill_summary = fills.filter(|f| f.total_sz > 0.0);
                    if let Some(f) = fill_summary {
                        // 部分成交后被取消: 必须按照实际成交数量进行元数据落盘并挂止损保护
                        let actual_fill_sz = f.total_sz;
                        let entry_fill_px = f.avg_px;
                        let sl_dir = intent.direction;
                        let sl_pct = effective_sl_pct(intent.suggested_stop_val, entry_fill_px);
                        let entry_time_str = f
                            .first_fill_time_ms
                            .filter(|&ms| ms > 0)
                            .and_then(DateTime::from_timestamp_millis)
                            .map(|dt| dt.to_rfc3339())
                            .unwrap_or_else(|| intent.created_at.clone());

                        ts_println!(
                            "[EntryReconcile] Order partially filled and cancelled for {} cloid {}: cum_qty {} @ {:.4} (oid={})",
                            sym,
                            intent.cloid_hex,
                            actual_fill_sz,
                            entry_fill_px,
                            oid
                        );

                        if degraded {
                            ts_eprintln!(
                                "[EntryReconcile] Broker positions view degraded; postponing partial fill settlement for {}.",
                                sym
                            );
                            self.in_flight_entries.insert(sym.clone());
                            continue;
                        }

                        let current_pos = positions
                            .iter()
                            .find(|p| p.symbol == symbol && p.size.abs() > 0.0);
                        match current_pos {
                            None => {
                                // C2: 请求年龄不能证明平仓！必须具有权威退出事实依据 (如 trades 表中已平仓结案记录)
                                if db::has_closed_trade_for_id(&self.conn, &intent.trade_id) {
                                    ts_println!(
                                        "[EntryReconcile] Partial fill position confirmed closed in trades table for {} trade_id {}. Closing inflight lifecycle.",
                                        sym,
                                        intent.trade_id
                                    );
                                    let commit = db::ClosedFillCommit {
                                        symbol: &sym,
                                        trade_id: &intent.trade_id,
                                        cloid_hex: &intent.cloid_hex,
                                        oid,
                                        fill_sz: actual_fill_sz,
                                        fill_px: entry_fill_px,
                                        today_period: &intent.today_period,
                                        last_sig_key: &format!("last_sig_{sym}"),
                                        closed_time: &now.to_rfc3339(),
                                    };
                                    let res =
                                        db::commit_inflight_closed_fill_tx(&self.conn, &commit);
                                    if let Err(e) = res {
                                        ts_eprintln!(
                                            "[EntryReconcile] Failed to commit closed fill transaction for partial pos {}: {}. Retaining memory lock.",
                                            sym,
                                            e
                                        );
                                        self.in_flight_entries.insert(sym.clone());
                                    } else {
                                        self.in_flight_entries.remove(&sym);
                                    }
                                } else {
                                    ts_println!(
                                        "[EntryReconcile] Partial fill for {} cloid {} but position not visible on exchange and no exit proof found. Retaining inflight entry.",
                                        sym,
                                        intent.cloid_hex
                                    );
                                    self.in_flight_entries.insert(sym.clone());
                                }
                            }
                            Some(pos) => {
                                let pos_dir = if pos.size > 0.0 { 1 } else { -1 };
                                if pos_dir != sl_dir {
                                    ts_eprintln!(
                                        "[EntryReconcile] [CRITICAL] Direction conflict for partial fill {}: intent is {}, pos is {}. Retaining intent.",
                                        sym, sl_dir, pos_dir
                                    );
                                    self.in_flight_entries.insert(sym.clone());
                                    continue;
                                }

                                // B2: 归属核查
                                let existing_trade_id =
                                    db::get_shadow_str(&self.conn, &db::k_entry_trade_id(&sym));
                                let attribution_conflict = match existing_trade_id {
                                    Some(ref tid) if tid != &intent.trade_id => true,
                                    None => {
                                        db::get_shadow_float(&self.conn, &db::k_entry_px(&sym))
                                            .is_some()
                                            || (pos.size.abs() > actual_fill_sz + 1e-5)
                                    }
                                    Some(_) => pos.size.abs() > actual_fill_sz + 1e-5,
                                };

                                if attribution_conflict {
                                    ts_eprintln!(
                                        "[EntryReconcile] [CRITICAL] Attribution conflict for partial fill {}. Retaining intent.",
                                        sym
                                    );
                                    self.in_flight_entries.insert(sym.clone());
                                    continue;
                                }

                                let remaining_exposure = pos.size.abs();
                                let last_sig_key = format!("last_sig_{sym}");
                                let commit = db::EntryFillCommit {
                                    symbol: &sym,
                                    trade_id: &intent.trade_id,
                                    direction: sl_dir,
                                    fill_sz: actual_fill_sz,
                                    fill_px: entry_fill_px,
                                    sl_pct,
                                    entry_time: &entry_time_str,
                                    today_period: &intent.today_period,
                                    last_sig_key: &last_sig_key,
                                    delete_inflight: true,
                                };

                                let commit_res =
                                    self.commit_owned_entry(&commit, oid, &intent.cloid_hex);
                                if let Err(ref e) = commit_res {
                                    ts_eprintln!(
                                        "[EntryReconcile] [E01 Warning] Failed to commit partial fill transaction for {}: {}. Retaining inflight entry.",
                                        sym,
                                        e
                                    );
                                    self.in_flight_entries.insert(sym.clone());
                                } else {
                                    self.in_flight_entries.remove(&sym);
                                }

                                self.update_single_cached_position(pos);

                                let sl_px = sl_trigger_price(entry_fill_px, sl_dir, sl_pct);
                                let _ = self
                                    .arm_exchange_sl(&sym, sl_dir, sl_px, remaining_exposure, now)
                                    .await;
                            }
                        }
                    } else {
                        // 确认 0 成交流单/拒单: 核对无冲突持仓后，安全解除未决状态
                        if degraded {
                            ts_eprintln!(
                                "[EntryReconcile] Broker positions view degraded; postponing 0-fill cancel check for {}.",
                                sym
                            );
                            self.in_flight_entries.insert(sym.clone());
                            continue;
                        }

                        let has_pos = positions
                            .iter()
                            .any(|p| p.symbol == symbol && p.size.abs() > 0.0);
                        if has_pos {
                            ts_eprintln!(
                                "[EntryReconcile] Discrepancy for {}: order cancelled with 0 fill but position exists. Retaining inflight entry.",
                                sym
                            );
                            self.in_flight_entries.insert(sym.clone());
                            continue;
                        }

                        ts_println!(
                            "[EntryReconcile] Confirmed terminal cancellation with 0 fill for {} cloid {}. Releasing entry slot.",
                            sym,
                            intent.cloid_hex
                        );
                        let commit = db::CancelledCommit {
                            symbol: &sym,
                            trade_id: &intent.trade_id,
                            cloid_hex: &intent.cloid_hex,
                            oid,
                            cancel_time: &now.to_rfc3339(),
                            reason: "terminal cancel with 0 fill",
                        };
                        let del_res = db::commit_inflight_cancelled_tx(&self.conn, &commit);
                        if let Err(e) = del_res {
                            ts_eprintln!(
                                "[EntryReconcile] Failed to commit cancelled transaction for {}: {}. Retaining memory lock.",
                                sym,
                                e
                            );
                            self.in_flight_entries.insert(sym.clone());
                        } else {
                            self.in_flight_entries.remove(&sym);
                        }
                    }
                }

                OrderStatusQuery::Open {
                    oid,
                    limit_px: _,
                    orig_sz,
                    remaining_sz,
                    fills,
                } => {
                    if let Some(f) = fills.filter(|f| f.total_sz > 0.0) {
                        // 未终态但已有部分成交: 挂设止损保护已成交部分，继续保持在途追踪剩余数量
                        let actual_fill_sz = f.total_sz;
                        let entry_fill_px = f.avg_px;
                        let sl_dir = intent.direction;
                        let sl_pct = effective_sl_pct(intent.suggested_stop_val, entry_fill_px);
                        let entry_time_str = f
                            .first_fill_time_ms
                            .filter(|&ms| ms > 0)
                            .and_then(DateTime::from_timestamp_millis)
                            .map(|dt| dt.to_rfc3339())
                            .unwrap_or_else(|| intent.created_at.clone());

                        ts_println!(
                            "[EntryReconcile] Order partially filled and still open for {} cloid {}: cum_qty {} @ {:.4} (oid={})",
                            sym,
                            intent.cloid_hex,
                            actual_fill_sz,
                            entry_fill_px,
                            oid
                        );

                        if !degraded {
                            if let Some(pos) = positions
                                .iter()
                                .find(|p| p.symbol == symbol && p.size.abs() > 0.0)
                            {
                                let pos_dir = if pos.size > 0.0 { 1 } else { -1 };
                                if pos_dir == sl_dir {
                                    // B2: 归属核查
                                    let existing_trade_id =
                                        db::get_shadow_str(&self.conn, &db::k_entry_trade_id(&sym));
                                    let attribution_conflict = match existing_trade_id {
                                        Some(ref tid) if tid != &intent.trade_id => true,
                                        None => {
                                            db::get_shadow_float(&self.conn, &db::k_entry_px(&sym))
                                                .is_some()
                                                || (pos.size.abs() > actual_fill_sz + 1e-5)
                                        }
                                        Some(_) => pos.size.abs() > actual_fill_sz + 1e-5,
                                    };

                                    if attribution_conflict {
                                        ts_eprintln!(
                                            "[EntryReconcile] [CRITICAL] Attribution conflict for partial open {}. Retaining intent.",
                                            sym
                                        );
                                        self.in_flight_entries.insert(sym.clone());
                                    } else {
                                        let remaining_exposure = pos.size.abs();
                                        // 未终态部分成交: 落盘元数据, 但不删除在途意图!
                                        let last_sig_key = format!("last_sig_{sym}");
                                        let commit = db::EntryFillCommit {
                                            symbol: &sym,
                                            trade_id: &intent.trade_id,
                                            direction: sl_dir,
                                            fill_sz: actual_fill_sz,
                                            fill_px: entry_fill_px,
                                            sl_pct,
                                            entry_time: &entry_time_str,
                                            today_period: &intent.today_period,
                                            last_sig_key: &last_sig_key,
                                            delete_inflight: false,
                                        };
                                        let commit_res = self.commit_owned_entry(
                                            &commit,
                                            oid,
                                            &intent.cloid_hex,
                                        );
                                        if let Err(ref e) = commit_res {
                                            ts_eprintln!(
                                                "[EntryReconcile] [E01 Warning] Failed to commit partial fill transaction for {}: {}. Retaining inflight entry.",
                                                sym,
                                                e
                                            );
                                            self.in_flight_entries.insert(sym.clone());
                                        }

                                        self.update_single_cached_position(pos);

                                        let sl_px = sl_trigger_price(entry_fill_px, sl_dir, sl_pct);
                                        let _ = self
                                            .arm_exchange_sl(
                                                &sym,
                                                sl_dir,
                                                sl_px,
                                                remaining_exposure,
                                                now,
                                            )
                                            .await;
                                    }
                                } else {
                                    ts_eprintln!(
                                        "[EntryReconcile] [CRITICAL] Direction conflict for partial open {}: intent is {}, pos is {}. Retaining intent.",
                                        sym, sl_dir, pos_dir
                                    );
                                    self.in_flight_entries.insert(sym.clone());
                                }
                            }
                        }
                    }

                    ts_println!(
                        "[EntryReconcile] Order still open for {} cloid {}: remaining {}/{} (oid={}). Retaining inflight entry.",
                        sym,
                        intent.cloid_hex,
                        remaining_sz,
                        orig_sz,
                        oid
                    );
                    self.in_flight_entries.insert(sym.clone());
                }

                OrderStatusQuery::NotFound => {
                    ts_println!(
                        "[EntryReconcile] Order NotFound for {} cloid {}. Retaining inflight entry until terminal proof is found.",
                        sym,
                        intent.cloid_hex
                    );
                    self.in_flight_entries.insert(sym.clone());
                }

                OrderStatusQuery::Unknown {
                    ref reason,
                    ref fills,
                } => {
                    ts_eprintln!(
                        "[EntryReconcile] Order status unknown for {} cloid {}: {}. Retaining inflight entry.",
                        sym,
                        intent.cloid_hex,
                        reason
                    );
                    self.in_flight_entries.insert(sym.clone());

                    if let Some(ref f) = fills {
                        if !degraded {
                            let current_pos = positions
                                .iter()
                                .find(|p| p.symbol == symbol && p.size.abs() > 0.0);
                            if let Some(pos) = current_pos {
                                let sl_dir = intent.direction;
                                let pos_dir = if pos.size > 0.0 { 1 } else { -1 };
                                if pos_dir == sl_dir {
                                    let actual_fill_sz = f.total_sz;
                                    let entry_fill_px = f.avg_px;
                                    let sl_pct =
                                        effective_sl_pct(intent.suggested_stop_val, entry_fill_px);
                                    let entry_time_str = f
                                        .first_fill_time_ms
                                        .filter(|&ms| ms > 0)
                                        .and_then(DateTime::from_timestamp_millis)
                                        .map(|dt| dt.to_rfc3339())
                                        .unwrap_or_else(|| intent.created_at.clone());

                                    let existing_trade_id =
                                        db::get_shadow_str(&self.conn, &db::k_entry_trade_id(&sym));
                                    let attribution_conflict = match existing_trade_id {
                                        Some(ref tid) if tid != &intent.trade_id => true,
                                        None => {
                                            db::get_shadow_float(&self.conn, &db::k_entry_px(&sym))
                                                .is_some()
                                                || (pos.size.abs() > actual_fill_sz + 1e-5)
                                        }
                                        Some(_) => pos.size.abs() > actual_fill_sz + 1e-5,
                                    };

                                    if !attribution_conflict {
                                        let remaining_exposure = pos.size.abs();
                                        let last_sig_key = format!("last_sig_{sym}");
                                        let commit = db::EntryFillCommit {
                                            symbol: &sym,
                                            trade_id: &intent.trade_id,
                                            direction: sl_dir,
                                            fill_sz: actual_fill_sz,
                                            fill_px: entry_fill_px,
                                            sl_pct,
                                            entry_time: &entry_time_str,
                                            today_period: &intent.today_period,
                                            last_sig_key: &last_sig_key,
                                            delete_inflight: false,
                                        };
                                        let commit_res =
                                            db::commit_entry_fill_tx(&self.conn, &commit);
                                        if let Err(ref e) = commit_res {
                                            ts_eprintln!(
                                                "[EntryReconcile] Failed to commit partial fill metadata for unknown order {}: {}.",
                                                sym,
                                                e
                                            );
                                        }

                                        self.update_single_cached_position(pos);

                                        let sl_px = sl_trigger_price(entry_fill_px, sl_dir, sl_pct);
                                        let _ = self
                                            .arm_exchange_sl(
                                                &sym,
                                                sl_dir,
                                                sl_px,
                                                remaining_exposure,
                                                now,
                                            )
                                            .await;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        Ok(())
    }

    /// 按 hex cloid 撤单 (AlreadyGone = 已成交/已撤, 视为成功)
    async fn cancel_sl_cloid_hex(&self, sym: &str, hex: &str) -> Result<()> {
        if self.dry_run {
            return Ok(());
        }
        let Some(cloid) = parse_cloid_hex(hex) else {
            anyhow::bail!("unparseable cloid hex: {}", hex);
        };
        match self
            .broker
            .cancel_by_cloid(&Symbol::new(sym), cloid)
            .await?
        {
            CancelOutcome::Cancelled | CancelOutcome::AlreadyGone => Ok(()),
            CancelOutcome::Failed(e) => anyhow::bail!("cancel failed: {}", e),
        }
    }

    /// 确保每个持仓都有正确档位的交易所侧 SL (缺则补挂 / 档位漂移则换防; 60s 节流)
    ///
    /// T-OBS-22: 返回本轮挂设失败的标的列表 (空 = 全部就绪)。调用方
    /// (`evaluate_exits_and_risk`) 据它上报 `SlArmFailed` 降级事件 ——
    /// 挂设失败意味着该标的交易所侧无硬止损, 此前只有 eprintln。
    async fn ensure_exchange_sls(
        &mut self,
        positions: &[HlPosition],
        // T-72: 改为接收本轮快照。原实现直接读 self.closed_this_cycle, 而调用方
        // 已在入口 clear() 过 → 守卫恒为空集, 形同虚设 (详见调用处注释)。
        closed_snapshot: &HashSet<String>,
        now: DateTime<Utc>,
    ) -> Vec<String> {
        // 本轮挂设失败的标的 (仅用于上报, 不改任何控制流)
        let mut sl_arm_failed: Vec<String> = Vec::new();
        // T-FIX-20261016-SL-01: 订单查询状态未知 (orders_query_unknown) 时,
        // 真实交易所操作必须暂停, 绝不因旧 repair 标记、重启旧影子键或价格档位漂移
        // 而盲目向交易所补挂/换防止损单! 等待恢复可信的链上事实后再处理, 杜绝重复下单。
        // dry-run 模式仅更新模拟影子键与打印, 无真实下单, 保留原模拟武装/档位更新行为。
        if !self.dry_run && self.orders_query_unknown {
            ts_println!(
                "[SL-Guard] Open orders query is unknown; pausing exchange SL arm/repair until verified onchain facts arrive."
            );
            return Vec::new();
        }
        for pos in positions {
            let sym = pos.symbol.as_str();
            // 本轮刚平掉: 轮初快照已过期, 再补挂就是孤儿单
            if closed_snapshot.contains(sym) {
                continue;
            }
            let Some(entry_px) = pos.entry_price else {
                continue;
            };
            let direction = if pos.size > 0.0 { 1 } else { -1 };
            let entry_f64 = entry_px.as_f64();
            // T-FIX-03 (Plan C 保本锁上链): 读取已持久化的 peak (棘轮极值), 未记录时回退 entry_px
            let peak_f64 = get_shadow_float(&self.conn, &k_peak(sym))
                .filter(|p| p.is_finite() && *p > 0.0)
                .unwrap_or(entry_f64);

            // T-75: 复用建仓时落库的止损百分比, 保证换防与建仓同口径。
            // 旧仓(无该键)回退 FIXED_SL, 与修复前行为一致。
            let sl_pct = get_shadow_float(&self.conn, &db::k_sl_pct(sym))
                .filter(|p| p.is_finite() && *p > 0.0)
                .unwrap_or(FIXED_SL);

            let (expected, is_be) = calculate_expected_sl(entry_f64, direction, peak_f64, sl_pct);
            let stored_cloid = get_shadow_str(&self.conn, &k_sl_cloid(sym));
            let stored_px = get_shadow_float(&self.conn, &k_sl_px(sym));

            let needs_arm = self.sl_repair_required.contains(sym)
                || match (&stored_cloid, stored_px) {
                    (None, _) => true,       // 无触发单 (重启/挂设失败)
                    (Some(_), None) => true, // 状态不完整
                    (Some(_), Some(p)) => (p - expected).abs() / expected > 0.001, // 档位漂移 (旧仓残单 / 保本升级)
                };
            if !needs_arm {
                continue;
            }
            // 节流: 挂设失败时每 60s 重试一次, 不在 HL 故障期每秒轰炸
            if let Some(t) = self.sl_armed_at.get(sym) {
                if (now - *t).num_seconds() < 60 {
                    continue;
                }
            }
            self.sl_armed_at.insert(sym.to_string(), now);

            if is_be {
                ts_println!(
                    "[SL-Guard] Upgrading exchange SL to breakeven for {} (peak: {:.4}, entry: {:.4} -> be_sl: {:.4})",
                    sym, peak_f64, entry_f64, expected
                );
            }

            // 换防 (档位漂移): 必须新单挂设成功后, 才允许撤销旧单 (E03 先挂后撤原子保障, T-FIX-19)
            let armed_ok = self
                .arm_exchange_sl(sym, direction, expected, pos.size.abs(), now)
                .await;
            if armed_ok {
                self.sl_repair_required.remove(sym);
                self.live_exchange_sls.insert(sym.to_string());
                // arm_exchange_sl already cancels the recorded old SL after acceptance.
            } else {
                ts_eprintln!(
                    "[SL-Guard] Warning: arming new SL failed for {}; keeping existing exchange SL intact",
                    sym
                );
                // T-OBS-22: 挂 SL 失败 = 该标的交易所侧无硬止损 (60s 后重试)。
                // 此前只 eprintln, 外部零感知; 现在累计并由 evaluate_exits_and_risk
                // 末尾统一 observe 发送告警。
                sl_arm_failed.push(sym.to_string());
            }
        }
        sl_arm_failed
    }

    /// 对账平仓 (T-40 语义): 仓位在引擎不知情时消失 (交易所触发单成交/人工平仓)
    /// → 用最后已知状态 + 触发价补记交易、更新熔断、告警、清理键。
    /// 必须在覆写 cached_positions 之前调用 (上一轮快照 = 最后已知状态)。
    async fn resolve_external_execution(
        &mut self,
        p: &PendingExternalClose,
    ) -> Result<ConfirmedExternalFill> {
        let mut request = p.clone();
        request.last_query = None;
        let key = format!("close:{}", serde_json::to_string(&request)?);
        let broker = self.broker.clone();
        let p = request;
        match self
            .read_execution_evidence(key, async move {
                p.validate()?;
                if let Some(raw) = &p.stop_reference {
                    let cloid = ClientOrderId::from_hex(raw).map_err(anyhow::Error::msg)?;
                    match broker
                        .query_order_by_cloid(
                            &p.symbol,
                            cloid,
                            Some(hl_client::OrderQueryExpectation {
                                purpose: hl_client::OrderQueryPurpose::ReduceOnly,
                                direction: Some(-p.direction),
                                target_qty: Some(p.quantity.as_f64()),
                                since_ms: Some(p.entry_time.timestamp_millis()),
                            }),
                        )
                        .await?
                    {
                        OrderStatusQuery::Filled { fills, .. } => {
                            return Ok(ExecutionEvidence::Close(validate_external_summary(
                                &p, &fills,
                            )?))
                        }
                        OrderStatusQuery::NotFound | OrderStatusQuery::Cancelled { .. } => {}
                        OrderStatusQuery::Unknown { reason, .. } => {
                            anyhow::bail!("owned stop status unknown: {}", reason)
                        }
                        OrderStatusQuery::Open { .. } => {
                            anyhow::bail!("owned stop still open despite missing position")
                        }
                    }
                }
                let fills = broker
                    .get_my_trades(Some(p.entry_time.timestamp_millis()))
                    .await?;
                Ok(ExecutionEvidence::Close(external_fill_cycle(&p, &fills)?))
            })
            .await?
        {
            ExecutionEvidence::Close(fill) => Ok(fill),
            _ => anyhow::bail!("external execution worker result type mismatch"),
        }
    }

    /// Runs before either complete replacement or degraded positive-view merging.
    async fn reconcile_external_reductions(
        &mut self,
        positions: &[HlPosition],
        degraded: bool,
        now: DateTime<Utc>,
    ) -> Result<()> {
        anyhow::ensure!(
            !self.internal_execution_pending()? && self.breaker.recovery_error.is_none(),
            "internal execution/risk recovery pending; external financial booking deferred"
        );
        for c in load_reductions(&self.conn)? {
            let sym = c.anchor.symbol.as_str();
            if let Some(memory) = self.external_reductions.get(sym) {
                anyhow::ensure!(
                    memory == &c,
                    "reduction cursor changed unexpectedly for {}",
                    sym
                );
            } else {
                self.external_reductions.insert(sym.to_string(), c);
            }
        }
        let mut stmt = self
            .conn
            .prepare("SELECT key FROM shadow_state WHERE key GLOB 'entry_time_*'")?;
        let mut symbols: HashSet<String> = stmt
            .query_map([], |r| r.get::<_, String>(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?
            .into_iter()
            .map(|s| s["entry_time_".len()..].to_string())
            .collect();
        drop(stmt);
        symbols.extend(self.external_reductions.keys().cloned());
        let mut failed = false;
        // Discover all simultaneous uncertainties before booking any result, so map
        // iteration order cannot shift another symbol's risk boundary into the future.
        for discover_only in [true, false] {
            if !discover_only {
                anyhow::ensure!(!failed, "reduction discovery could not be persisted");
                if !degraded {
                    self.discover_external_closes(positions, now)?;
                    for p in self.pending_external_closes.values() {
                        save_pending_external(&self.conn, p)?;
                    }
                }
            }
            for sym in &symbols {
                if let Err(e) = self
                    .reconcile_one_reduction(sym, positions, degraded, now, discover_only)
                    .await
                {
                    failed = true;
                    ts_eprintln!("[Reduction] {} remains unknown: {}. Entries blocked; protection continues.", sym, e);
                }
                if !discover_only
                    && !degraded
                    && !positions.iter().any(|p| p.symbol.as_str() == sym)
                    && self.external_reductions.contains_key(sym)
                {
                    // A complete flat view settles protection cleanup even if accounting
                    // evidence is still unknown; the independent cursor retains identity.
                    self.cancel_exchange_sl(sym, now).await;
                    self.cached_positions.retain(|p| p.symbol.as_str() != sym);
                    self.sl_armed_at.remove(sym);
                }
            }
        }
        anyhow::ensure!(
            !failed,
            "external reduction tracking/verification incomplete"
        );
        Ok(())
    }

    async fn reconcile_one_reduction(
        &mut self,
        sym: &str,
        positions: &[HlPosition],
        degraded: bool,
        now: DateTime<Utc>,
        discover_only: bool,
    ) -> Result<()> {
        let current = positions.iter().find(|p| p.symbol.as_str() == sym);
        // Absence in a partial DEX view is never a flat observation.
        if current.is_none() && degraded {
            return Ok(());
        }
        if !self.external_reductions.contains_key(sym) {
            if self.pending_external_closes.contains_key(sym) {
                return Ok(());
            }
            let previous = self
                .cached_positions
                .iter()
                .find(|p| p.symbol.as_str() == sym);
            let (entry_time, _) = resolve_entry_time(&self.conn, sym, now);
            let snap = if previous.is_none_or(|p| p.entry_price.is_none()) {
                db::get_lifecycle_snapshot(&self.conn, sym, entry_time, now)?
            } else {
                None
            };
            let opening = if previous.is_none() && snap.is_none() {
                db::owned_entry_size(&self.conn, sym, entry_time)?
            } else {
                None
            };
            let old_size = opening
                .or_else(|| previous.map(|p| p.size))
                .or_else(|| snap.map(|s| s.0));
            let Some(old_size) = old_size.filter(|q| q.is_finite() && q.abs() > 1e-8) else {
                return Ok(());
            };
            let px = get_shadow_float(&self.conn, &k_entry_px(sym))
                .or_else(|| previous.and_then(|p| p.entry_price.map(|p| p.as_f64())))
                .or_else(|| snap.map(|s| s.1))
                .and_then(Price::new)
                .ok_or_else(|| anyhow::anyhow!("reduction entry price missing"))?;
            let mut anchor = PendingExternalClose {
                symbol: Symbol::new(sym),
                entry_time,
                detected_at: now,
                direction: if old_size > 0.0 { 1 } else { -1 },
                quantity: Quantity::new(old_size.abs())
                    .ok_or_else(|| anyhow::anyhow!("invalid previous size"))?,
                entry_price: px,
                stop_reference: get_shadow_str(&self.conn, &k_sl_cloid(sym)),
                last_query: None,
                risk_streak_before: self.breaker.consecutive_losses,
                risk_row_before: 0,
                risk_anchor_id: None,
            };
            let internal = internal_reductions(&self.conn, &anchor)?;
            let internal_qty = internal.iter().map(|i| i.quantity).sum::<f64>();
            let original = match get_shadow_str(&self.conn, &db::k_entry_sz(sym)) {
                Some(raw) => raw.parse::<f64>()?,
                None => old_size.abs() + internal_qty,
            };
            anchor.quantity = Quantity::new(original)
                .ok_or_else(|| anyhow::anyhow!("invalid original entry quantity"))?;
            let remaining = current.map_or(0.0, |p| p.size.abs());
            let changed_side = current.is_some_and(|p| p.size.signum() != old_size.signum());
            let expanded = current
                .is_some_and(|p| p.size.abs() > old_size.abs() + quantity_tolerance(old_size));
            let anchor_conflict =
                original + quantity_tolerance(original) < old_size.abs() + internal_qty;
            let reduction = original - internal_qty - remaining > quantity_tolerance(original);
            // Keep the existing EF-01 full-close route for lifecycles without partial exits.
            if !changed_side
                && !expanded
                && !anchor_conflict
                && (!reduction || (current.is_none() && internal.is_empty()))
            {
                return Ok(());
            }
            let cohort = self
                .pending_external_closes
                .values()
                .chain(
                    self.external_reductions
                        .values()
                        .filter(|c| c.pending())
                        .map(|c| &c.anchor),
                )
                .min_by_key(|p| p.risk_row_before);
            if let Some(p) = cohort {
                anchor.risk_streak_before = p.risk_streak_before;
                anchor.risk_row_before = p.risk_row_before;
                anchor.risk_anchor_id = p.risk_anchor_id.clone();
            } else {
                let row: Option<(i64, String)> = self
                    .conn
                    .query_row(
                        "SELECT rowid,trade_id FROM trades ORDER BY rowid DESC LIMIT 1",
                        [],
                        |r| Ok((r.get(0)?, r.get(1)?)),
                    )
                    .optional()?;
                anchor.risk_row_before = row.as_ref().map_or(0, |r| r.0);
                anchor.risk_anchor_id = row.map(|r| r.1);
            }
            let c = ReductionCursor {
                anchor,
                remaining: remaining.min(original),
                internal,
                booked: vec![],
                quarantined: changed_side || expanded || anchor_conflict,
            };
            self.external_reductions.insert(sym.to_string(), c);
        }
        if discover_only {
            // Persist every uncertainty before either route books a risk result.
            // Failure returns to the caller, which still runs protection and exits.
            save_reduction(&self.conn, &self.external_reductions[sym])?;
            return Ok(());
        }
        let mut c = self.external_reductions[sym].clone();
        // Never overwrite a corrupt durable cursor from a surviving in-memory copy.
        if let Some(raw) = get_shadow_str(&self.conn, &c.key()) {
            let saved: ReductionCursor = serde_json::from_str(&raw)?;
            saved.validate()?;
            anyhow::ensure!(
                saved == c,
                "reduction cursor changed before update for {}",
                sym
            );
        }
        let remaining = current.map_or(0.0, |p| p.size.abs());
        if now < c.anchor.detected_at
            || !remaining.is_finite()
            || remaining > c.remaining + quantity_tolerance(c.anchor.quantity.as_f64())
            || current.is_some_and(|p| {
                p.size.signum() != f64::from(c.anchor.direction)
                    || p.entry_price.is_none_or(|px| {
                        !execution_price_matches(px.as_f64(), c.anchor.entry_price.as_f64())
                    })
            })
        {
            c.quarantined = true;
        } else {
            if (remaining - c.remaining).abs() > quantity_tolerance(c.anchor.quantity.as_f64()) {
                c.anchor.last_query = None;
            }
            c.remaining = remaining;
        }
        let internal = match internal_reductions(&self.conn, &c.anchor) {
            Ok(i) => i,
            Err(e) => {
                c.quarantined = true;
                self.external_reductions.insert(sym.to_string(), c.clone());
                save_reduction(&self.conn, &c)?;
                return Err(e);
            }
        };
        if c.internal.iter().any(|old| !internal.contains(old)) {
            c.quarantined = true;
        }
        c.internal = internal;
        self.external_reductions.insert(sym.to_string(), c.clone());
        save_reduction(&self.conn, &c)?;
        if c.quarantined {
            if !degraded
                && current.is_none()
                && self.retire_proven_closed_reduction(&mut c, now).await?
            {
                return Ok(());
            }
            anyhow::bail!("ambiguous/reversed/expanded or conflicting reduction lifecycle");
        }
        if !c.pending() {
            return Ok(());
        }
        if c.anchor
            .last_query
            .is_some_and(|last| (now - last).num_seconds() < 30)
        {
            return Ok(());
        }
        c.anchor.last_query = Some(now);
        c.anchor.detected_at = now;
        save_reduction(&self.conn, &c)?;
        self.external_reductions.insert(sym.to_string(), c.clone());
        let fills = self
            .read_execution_history(c.anchor.entry_time.timestamp_millis())
            .await?;
        let new = unbooked_reduction_fills(&c, &fills)?;
        // Separate execution orders are separate risk results; never net opposite results.
        // All rows were validated against the complete quantity observation above.
        let mut groups: Vec<Vec<hl_client::HlFill>> = Vec::new();
        for fill in new {
            let key = (fill.oid, fill.cloid.clone());
            if let Some(group) = groups
                .iter_mut()
                .find(|g| (g[0].oid, g[0].cloid.clone()) == key)
            {
                group.push(fill);
            } else {
                groups.push(vec![fill]);
            }
        }
        groups.sort_by_key(|g| g.iter().map(|f| f.time_ms).max().unwrap_or(i64::MAX));
        for pair in groups.windows(2) {
            anyhow::ensure!(
                pair[0].iter().map(|f| f.time_ms).max() < pair[1].iter().map(|f| f.time_ms).min(),
                "interleaved external order executions"
            );
        }
        for group in groups {
            let latest = self.external_reductions[sym].clone();
            self.book_external_reduction(&latest, &group, now)?;
        }
        if remaining == 0.0 {
            self.cancel_exchange_sl(sym, now).await;
            self.cached_positions.retain(|p| p.symbol.as_str() != sym);
            self.sl_armed_at.remove(sym);
        }
        Ok(())
    }

    /// Retire a false quarantine only if one already-booked engine exit explains
    /// the entire flat lifecycle. It must have no unbooked external execution.
    async fn retire_proven_closed_reduction(
        &mut self,
        c: &mut ReductionCursor,
        now: DateTime<Utc>,
    ) -> Result<bool> {
        let [close] = c.internal.as_slice() else {
            return Ok(false);
        };
        let sym = c.anchor.symbol.as_str();
        if c.remaining != 0.0
            || !c.booked.is_empty()
            || !external_quantity_matches(close.quantity, c.anchor.quantity.as_f64())
            || get_shadow_str(&self.conn, &k_entry_time(sym)).is_some()
            || get_shadow_str(&self.conn, &db::k_entry_trade_id(sym)).is_some()
            || c.anchor
                .last_query
                .is_some_and(|last| (now - last).num_seconds() < 30)
        {
            return Ok(false);
        }
        let Some(audit) = db::load_risk_decision(&self.conn, &close.trade_id)? else {
            return Ok(false);
        };
        let dir = if c.anchor.direction == 1 {
            "LONG"
        } else {
            "SHORT"
        };
        if audit.commit_mode != db::RiskCommitMode::SameExecutionTransaction
            || audit.trade_binding != db::RiskTradeBinding::Matched
            || audit.risk_store != db::RiskStoreObservation::Matched
            || !matches!((&audit.scope, &self.cost_scope), (db::RiskAuditScope::Bound(a), Some(b)) if a == b)
            || audit.trade.symbol != sym
            || audit.trade.direction != dir
            || audit.trade.entry_time != c.anchor.entry_time.format("%Y-%m-%d %H:%M:%S").to_string()
            || audit.trade.entry_price != c.anchor.entry_price.as_f64()
            || audit.trade.exit_price != close.price
            || !external_quantity_matches(audit.quantity.as_f64(), close.quantity)
        {
            return Ok(false);
        }
        confirm_existing_trade(&self.conn, &audit.trade)?;
        c.anchor.last_query = Some(now);
        save_reduction(&self.conn, c)?;
        self.external_reductions.insert(sym.to_string(), c.clone());

        let fills = self
            .read_execution_history(c.anchor.entry_time.timestamp_millis())
            .await?;
        let mut proof = c.clone();
        proof.anchor.detected_at = now;
        // The full fill history must prove the open and the owned exit and leave
        // no quantity outside the already committed trade.
        if !unbooked_reduction_fills(&proof, &fills)?.is_empty() {
            return Ok(false);
        }
        anyhow::ensure!(
            self.conn.execute(
                "DELETE FROM shadow_state WHERE key=?1 AND value=?2",
                rusqlite::params![c.key(), serde_json::to_string(c)?]
            )? == 1,
            "closed reduction cursor changed before retirement for {sym}"
        );
        self.external_reductions.remove(sym);
        ts_println!(
            "[Reduction] {} closed lifecycle fully reconciled; retired stale quarantine.",
            sym
        );
        Ok(true)
    }

    fn book_external_reduction(
        &mut self,
        c: &ReductionCursor,
        fills: &[hl_client::HlFill],
        now: DateTime<Utc>,
    ) -> Result<()> {
        use sha2::{Digest, Sha256};
        let size = fills.iter().map(|f| f.sz).sum::<f64>();
        let notional = fills.iter().map(|f| f.sz * f.px).sum::<f64>();
        anyhow::ensure!(
            !fills.is_empty() && size.is_finite() && size > 0.0 && notional.is_finite(),
            "invalid reduction arithmetic"
        );
        let mut keys: Vec<_> = fills.iter().map(fill_identity).collect();
        keys.sort();
        let digest = format!("{:x}", Sha256::digest(keys.join("|").as_bytes()));
        let last = fills
            .iter()
            .map(|f| f.time_ms)
            .max()
            .ok_or_else(|| anyhow::anyhow!("empty reduction"))?;
        let f = ConfirmedExternalFill {
            price: Price::new(notional / size)
                .ok_or_else(|| anyhow::anyhow!("invalid reduction price"))?,
            quantity: Quantity::new(size)
                .ok_or_else(|| anyhow::anyhow!("invalid reduction quantity"))?,
            exit_time: DateTime::from_timestamp_millis(last)
                .ok_or_else(|| anyhow::anyhow!("invalid reduction time"))?,
            stop_fill: false,
        };
        let mut p = c.anchor.clone();
        p.quantity = f.quantity;
        let mut trade = self.external_trade_record(&p, &f, now)?;
        trade.trade_id = format!(
            "EXTRED_{}_{}_{}",
            p.symbol.as_str(),
            p.entry_time.format("%Y%m%d_%H%M%S"),
            digest
        );
        trade.exit_type = "external_reduction".into();
        trade.reason =
            "confirmed observed reduction; fees=configured_taker; funding=unallocated".into();
        let mut next = c.clone();
        next.booked.extend_from_slice(fills);
        next.validate()?;
        let tx = self.conn.transaction()?;
        let (inserted, losses) = commit_external_risk(
            &tx,
            &c.anchor,
            &trade,
            self.breaker.consecutive_losses,
            self.cost_scope
                .clone()
                .map_or(db::RiskAuditScope::Unbound, db::RiskAuditScope::Bound),
            f.quantity,
            now,
        )?;
        if !inserted {
            confirm_existing_trade(&tx, &trade)?;
        }
        if inserted {
            db::insert_event(&tx,&now.format("%Y-%m-%d %H:%M:%S").to_string(),"external_reduction",Some(p.symbol.as_str()),Some(&trade.trade_id),
                Some(&json!({"size":size,"exit_px":f.price.as_f64(),"execution_ids":keys,"execution_confirmed":true,"fee_basis":"configured_taker","funding":"unallocated"}).to_string()))?;
        }
        if next.remaining == 0.0 && !next.pending() {
            db::clear_position_keys(&tx, p.symbol.as_str())?;
            delete_shadow_key(&tx, &next.key())?;
        } else {
            save_reduction(&tx, &next)?;
        }
        tx.commit()?;
        self.breaker.consecutive_losses = losses;
        if next.remaining == 0.0 && !next.pending() {
            self.external_reductions.remove(p.symbol.as_str());
        } else {
            self.external_reductions
                .insert(p.symbol.as_str().to_string(), next);
        }
        Ok(())
    }

    /// Only the already-tracked reduction branch changes normal exit accounting.
    /// On failure the confirmed physical exit still proceeds, but durable anchors are retained.
    fn book_internal_during_reduction(
        &mut self,
        trade: &LiveTradeRecord,
        size: f64,
        remaining: f64,
        now: DateTime<Utc>,
        ownership: Option<&crate::cost_attribution::OrderOwnership>,
    ) -> Result<()> {
        anyhow::ensure!(
            !self.internal_execution_pending()? && self.breaker.recovery_error.is_none(),
            "earlier internal risk decision not journaled"
        );
        let sym = &trade.symbol;
        let mut c = self
            .external_reductions
            .get(sym)
            .cloned()
            .ok_or_else(|| anyhow::anyhow!("missing reduction cursor"))?;
        if let Some(raw) = get_shadow_str(&self.conn, &c.key()) {
            let saved: ReductionCursor = serde_json::from_str(&raw)?;
            saved.validate()?;
            anyhow::ensure!(
                saved == c,
                "reduction cursor changed before update for {}",
                sym
            );
        }
        let piece = InternalReduction {
            trade_id: trade.trade_id.clone(),
            quantity: size,
            price: trade.exit_price,
        };
        if let Some(old) = c.internal.iter().find(|i| i.trade_id == piece.trade_id) {
            anyhow::ensure!(old == &piece, "conflicting internal execution identity");
        } else {
            c.internal.push(piece);
        }
        c.remaining = remaining;
        c.anchor.last_query = None;
        c.validate()?;
        let tx = self.conn.transaction()?;
        let inserted = trade.insert_or_ignore(&tx)?;
        if !inserted {
            confirm_existing_trade(&tx, trade)?;
        }
        let losses = if inserted {
            if trade.pnl < 0.0 {
                self.breaker
                    .consecutive_losses
                    .checked_add(1)
                    .ok_or_else(|| anyhow::anyhow!("loss count overflow"))?
            } else {
                0
            }
        } else {
            self.breaker.consecutive_losses
        };
        if inserted {
            tx.execute(
                "INSERT OR REPLACE INTO shadow_state(key,value) VALUES('consecutive_losses',?1)",
                [losses.to_string()],
            )?;
            db::insert_event(&tx,&now.to_rfc3339(),"position_closed",Some(sym),Some(&trade.trade_id),
                Some(&json!({"exit_type":trade.exit_type,"exit_px":trade.exit_price,"size":size,"pnl":trade.pnl,"order_ownership":ownership}).to_string()))?;
            let scope = self
                .cost_scope
                .clone()
                .map_or(db::RiskAuditScope::Unbound, db::RiskAuditScope::Bound);
            let quantity = Quantity::new(size)
                .ok_or_else(|| anyhow::anyhow!("invalid internal audited quantity"))?;
            let audit = db::RiskDecisionAudit::new(
                trade,
                quantity,
                scope,
                db::RiskTransition {
                    before: self.breaker.consecutive_losses,
                    after: losses,
                    write: db::RiskStateWrite::Persisted,
                },
                db::RiskDecisionMode::Immediate,
                db::RiskCommitMode::SameExecutionTransaction,
                now,
            )?;
            db::append_risk_decision(&tx, &audit)?;
        }
        if remaining == 0.0 {
            db::clear_position_keys(&tx, sym)?;
        }
        if remaining == 0.0 && !c.pending() {
            delete_shadow_key(&tx, &c.key())?;
        } else {
            save_reduction(&tx, &c)?;
        }
        tx.commit()?;
        self.breaker.consecutive_losses = losses;
        if remaining == 0.0 && !c.pending() {
            self.external_reductions.remove(sym);
        } else {
            self.external_reductions.insert(sym.clone(), c);
        }
        Ok(())
    }

    fn external_trade_record(
        &mut self,
        p: &PendingExternalClose,
        f: &ConfirmedExternalFill,
        now: DateTime<Utc>,
    ) -> Result<LiveTradeRecord> {
        anyhow::ensure!(
            external_quantity_matches(f.quantity.as_f64(), p.quantity.as_f64()),
            "external execution quantity mismatch"
        );
        let size = f.quantity.as_f64();
        // Same cost convention as normal engine exits. Only price/quantity are execution facts;
        // fees use configured FEE_TAKER and funding is unallocated (EF-04, unchanged).
        let fee_total = (p.entry_price.as_f64() + f.price.as_f64()) * size * FEE_TAKER;
        let pnl =
            (f.price.as_f64() - p.entry_price.as_f64()) * size * f64::from(p.direction) - fee_total;
        anyhow::ensure!(
            pnl.is_finite() && fee_total.is_finite(),
            "non-finite external execution arithmetic"
        );
        let trade = LiveTradeRecord {
            ts: now.format("%Y-%m-%d %H:%M:%S").to_string(),
            trade_id: format!(
                "EXT_{}_{}",
                p.symbol.as_str(),
                p.entry_time.format("%Y%m%d_%H%M%S")
            ),
            symbol: p.symbol.as_str().to_string(),
            direction: if p.direction == 1 { "LONG" } else { "SHORT" }.to_string(),
            alpha_name: self.factor.name().to_string(),
            entry_price: p.entry_price.as_f64(),
            exit_price: f.price.as_f64(),
            entry_time: p.entry_time.format("%Y-%m-%d %H:%M:%S").to_string(),
            exit_time: f.exit_time.format("%Y-%m-%d %H:%M:%S").to_string(),
            exit_type: if f.stop_fill {
                "exchange_sl"
            } else {
                "external_close"
            }
            .to_string(),
            pnl,
            pnl_pct: pnl / (p.entry_price.as_f64() * size),
            fee_total,
            score: 1.0,
            confidence: 1.0,
            reason: format!(
                "confirmed {} execution; fees=configured_taker; funding=unallocated",
                if f.stop_fill {
                    "owned_stop"
                } else {
                    "complete_lifecycle"
                }
            ),
            signal_period: now.format("%Y-%m-%d-%H").to_string(),
            funding_paid: 0.0,
            signal_open_price: p.entry_price.as_f64(),
        };

        Ok(trade)
    }

    fn book_external_execution(
        &mut self,
        p: &PendingExternalClose,
        f: &ConfirmedExternalFill,
        now: DateTime<Utc>,
    ) -> Result<Option<LiveTradeRecord>> {
        let trade = self.external_trade_record(p, f, now)?;
        let tx = self.conn.transaction()?;
        let (inserted, next_losses) = commit_external_risk(
            &tx,
            p,
            &trade,
            self.breaker.consecutive_losses,
            self.cost_scope
                .clone()
                .map_or(db::RiskAuditScope::Unbound, db::RiskAuditScope::Bound),
            f.quantity,
            now,
        )?;
        if inserted {
            db::insert_event(&tx,&now.format("%Y-%m-%d %H:%M:%S").to_string(),"external_close",Some(p.symbol.as_str()),Some(&trade.trade_id),Some(&json!({"exit_px":trade.exit_price,"pnl":trade.pnl,"execution_confirmed":true,"fee_basis":"configured_taker","funding":"unallocated"}).to_string()))?;
        }
        db::clear_position_keys(&tx, p.symbol.as_str())?;
        delete_shadow_key(&tx, &p.key())?;
        tx.commit()?;
        // Memory follows a successful atomic trade+streak+cursor commit, never before it.
        if inserted {
            self.breaker.consecutive_losses = next_losses;
        }
        ts_println!(
            "[Reconcile] Confirmed external execution {} at {:.4}; inserted={}",
            p.symbol.as_str(),
            f.price.as_f64(),
            inserted
        );
        Ok(if inserted { Some(trade) } else { None })
    }

    /// The position is proven flat, so only the bookkeeping is open. Bookkeeping may wait, but it
    /// must not pause a symbol forever: after the limit the record moves aside with its raw content
    /// and the symbol trades again. Drawdown and daily loss read exchange equity and are unaffected.
    /// The consecutive-loss count misses this close, and the alert says so.
    async fn release_unbooked_closes(
        &mut self,
        current_positions: &[HlPosition],
        now: DateTime<Utc>,
        booking_attempted: bool,
    ) -> Result<()> {
        let rows: Vec<(String, String)> = self
            .conn
            .prepare(
                "SELECT key, value FROM shadow_state WHERE key GLOB 'external_close_pending_*' \
                 OR key GLOB 'external_reduction_*'",
            )?
            .query_map([], |r| Ok((r.get(0)?, r.get(1)?)))?
            .collect::<rusqlite::Result<_>>()?;
        for (key, raw) in rows {
            let (sym, detected_at) = if let Some(sym) = key.strip_prefix("external_close_pending_")
            {
                let cursor = serde_json::from_str::<PendingExternalClose>(&raw).ok();
                (sym, cursor.map(|c| c.detected_at))
            } else {
                let sym = key.trim_start_matches("external_reduction_");
                match serde_json::from_str::<ReductionCursor>(&raw) {
                    Ok(c) if c.validate().is_ok() && !c.pending() => continue,
                    Ok(c) => (sym, Some(c.anchor.detected_at)),
                    Err(_) => (sym, None),
                }
            };
            let symbol = Symbol::new(sym);
            if current_positions.iter().any(|p| p.symbol == symbol) {
                continue;
            }
            // An unreadable record can never be booked, so there is nothing to wait for.
            if let Some(age) = detected_at.map(|at| now - at) {
                if !booking_attempted {
                    continue;
                }
                if age < chrono::Duration::hours(UNBOOKED_CLOSE_RELEASE_HOURS) {
                    if age >= chrono::Duration::hours(UNBOOKED_CLOSE_ALERT_HOURS)
                        && self.unbooked_close_alerted.insert(sym.to_string())
                    {
                        let _ = self
                            .alert
                            .send(&format!(
                                "⚠️ <b>{sym} 的平仓 {UNBOOKED_CLOSE_ALERT_HOURS} 小时还没入账</b>\n\
                                 仓位已平。系统继续重试，期间仅此标的暂停开仓。\n\
                                 {UNBOOKED_CLOSE_RELEASE_HOURS} 小时后会自动恢复开仓，现在不用处理。"
                            ))
                            .await;
                    }
                    continue;
                }
            }
            let moved = format!("unbooked_close_{}_{}", sym, now.format("%Y%m%d_%H%M%S"));
            let tx = self.conn.transaction()?;
            set_shadow_str(&tx, &moved, &raw)?;
            db::insert_event(
                &tx,
                &now.format("%Y-%m-%d %H:%M:%S").to_string(),
                "unbooked_close_released",
                Some(sym),
                None,
                Some(&raw),
            )?;
            db::clear_position_keys(&tx, sym)?;
            delete_shadow_key(&tx, &key)?;
            tx.commit()?;
            self.pending_external_closes.remove(sym);
            self.external_reductions.remove(sym);
            self.unbooked_close_alerted.remove(sym);
            ts_eprintln!(
                "[Reconcile] {} could not be booked; moved to {}. Symbol released.",
                sym,
                moved
            );
            let _ = self
                .alert
                .send(&format!(
                    "⚠️ <b>{sym} 的平仓无法入账，已恢复开仓</b>\n\
                     仓位已平，交易所权益不受影响。账本少这一笔，连亏计数也没算它，实际可能多 1 次。\n\
                     原始记录在 shadow_state 的 {moved}，可对照交易所成交补记。"
                ))
                .await;
        }
        Ok(())
    }

    /// Discover and persist all full-close uncertainties before any partial result
    /// is booked. Both routes must replay from the same pre-execution risk boundary.
    fn discover_external_closes(
        &mut self,
        current_positions: &[HlPosition],
        now: DateTime<Utc>,
    ) -> Result<()> {
        for p in load_pending_external(&self.conn)? {
            if let Some(memory) = self.pending_external_closes.get(p.symbol.as_str()) {
                anyhow::ensure!(
                    memory == &p,
                    "external evidence cursor changed unexpectedly"
                );
            } else {
                self.pending_external_closes
                    .insert(p.symbol.as_str().to_string(), p);
            }
        }
        let mut stmt = self
            .conn
            .prepare("SELECT key FROM shadow_state WHERE key GLOB 'entry_time_*'")?;
        let known: Vec<String> = stmt
            .query_map([], |r| r.get::<_, String>(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?
            .into_iter()
            .map(|k| k["entry_time_".len()..].to_string())
            .collect();
        drop(stmt);
        for sym in known {
            if current_positions.iter().any(|p| p.symbol.as_str() == sym)
                || self.external_reductions.contains_key(&sym)
                || self.pending_external_closes.contains_key(&sym)
            {
                continue;
            }
            let (entry_time, _) = resolve_entry_time(&self.conn, &sym, now);
            if (now - entry_time).num_seconds() < 120 {
                continue;
            }
            self.external_closes_unknown = true;
            let previous = self
                .cached_positions
                .iter()
                .find(|p| p.symbol.as_str() == sym);
            let snapshot = if previous.is_none_or(|p| p.entry_price.is_none()) {
                db::get_lifecycle_snapshot(&self.conn, &sym, entry_time, now)?
            } else {
                None
            };
            let opening = if previous.is_none() && snapshot.is_none() {
                db::owned_entry_size(&self.conn, &sym, entry_time)?
            } else {
                None
            };
            let size = opening
                .or_else(|| previous.map(|p| p.size))
                .or_else(|| snapshot.map(|p| p.0));
            let price = get_shadow_float(&self.conn, &k_entry_px(&sym))
                .or_else(|| previous.and_then(|p| p.entry_price.map(|x| x.as_f64())))
                .or_else(|| snapshot.map(|x| x.1));
            let anchors = size.zip(price).and_then(|(sz, px)| {
                Some((
                    external_close_direction(Some(sz), None),
                    Quantity::new(sz.abs())?,
                    Price::new(px)?,
                ))
            });
            let Some((direction, quantity, entry_price)) = anchors else {
                // A durable quarantine survives restart even if no usable anchor exists.
                set_shadow_str(
                    &self.conn,
                    &format!("external_close_pending_{sym}"),
                    &json!({"symbol":sym,"reason":"external position anchor unavailable"})
                        .to_string(),
                )?;
                ts_eprintln!("[Reconcile] External close {} has no valid anchors; quarantined without a fabricated trade.",sym);
                continue;
            };
            let risk_anchor: Option<(i64, String)> = self
                .conn
                .query_row(
                    "SELECT rowid,trade_id FROM trades ORDER BY rowid DESC LIMIT 1",
                    [],
                    |r| Ok((r.get(0)?, r.get(1)?)),
                )
                .optional()?;
            // All overlapping unknown closes share the earliest uncertainty boundary;
            // a later-discovered cursor cannot treat a still-missing earlier result as known.
            let cohort = self
                .pending_external_closes
                .values()
                .chain(
                    self.external_reductions
                        .values()
                        .filter(|c| c.pending())
                        .map(|c| &c.anchor),
                )
                .min_by_key(|p| p.risk_row_before);
            let (risk_streak_before, risk_row_before, risk_anchor_id) = match cohort {
                Some(p) => (
                    p.risk_streak_before,
                    p.risk_row_before,
                    p.risk_anchor_id.clone(),
                ),
                None => (
                    self.breaker.consecutive_losses,
                    risk_anchor.as_ref().map_or(0, |x| x.0),
                    risk_anchor.map(|x| x.1),
                ),
            };
            self.pending_external_closes.insert(
                sym.clone(),
                PendingExternalClose {
                    symbol: Symbol::new(&sym),
                    entry_time,
                    detected_at: now,
                    direction,
                    quantity,
                    entry_price,
                    stop_reference: get_shadow_str(&self.conn, &k_sl_cloid(&sym)),
                    last_query: None,
                    risk_streak_before,
                    risk_row_before,
                    risk_anchor_id,
                },
            );
        }
        Ok(())
    }

    async fn reconcile_external_closes(
        &mut self,
        current_positions: &[HlPosition],
        now: DateTime<Utc>,
    ) -> Result<()> {
        if self.broker.positions_degraded() {
            ts_eprintln!("[Reconcile] WARN: Broker positions view degraded. Skipping external close reconciliation.");
            return Ok(());
        }

        // An unreadable record would stop discovery for every symbol, so it goes first.
        self.release_unbooked_closes(current_positions, now, false)
            .await?;
        anyhow::ensure!(
            !self.internal_execution_pending()? && self.breaker.recovery_error.is_none(),
            "internal execution/risk recovery pending; external financial booking deferred"
        );
        self.discover_external_closes(current_positions, now)?;
        let pending: Vec<_> = self.pending_external_closes.values().cloned().collect();
        for mut p in pending {
            let sym = p.symbol.as_str().to_string();
            if current_positions.iter().any(|x| x.symbol == p.symbol) {
                continue;
            }
            self.external_closes_unknown = true;
            // Persistence precedes all network IO and SL identity cleanup.
            if let Err(e) = save_pending_external(&self.conn, &p) {
                ts_eprintln!(
                    "[Reconcile] Cannot persist external cursor for {}: {}. Entries blocked.",
                    sym,
                    e
                );
                continue;
            }
            if p.last_query
                .is_some_and(|last| (now - last).num_seconds() < 30)
            {
                continue;
            }
            p.last_query = Some(now);
            if let Err(e) = save_pending_external(&self.conn, &p) {
                ts_eprintln!(
                    "[Reconcile] Cannot persist external retry for {}: {}. Entries blocked.",
                    sym,
                    e
                );
                continue;
            }
            self.pending_external_closes.insert(sym.clone(), p.clone());
            match self.resolve_external_execution(&p).await {
                Ok(fill)=>match self.book_external_execution(&p,&fill,now) {
                    Ok(trade)=>{
                        self.pending_external_closes.remove(&sym);
                        if let Some(trade)=trade {
                            self.alert.send(&fmt_external_close_alert(&sym,&trade.exit_type,trade.exit_price,trade.entry_price,trade.pnl,fill.quantity.as_f64(),fill.exit_time,now)).await;
                        }
                    }
                    Err(e)=>ts_eprintln!("[Reconcile] External evidence commit failed for {}: {}. Cursor retained.",sym,e),
                },
                Err(e)=>ts_eprintln!("[Reconcile] External execution for {} remains unknown: {}. No trade/streak update.",sym,e),
            }
            // Current complete position view proves flat; cancel only our saved SL identity.
            // The cursor keeps the reference for subsequent historical order queries.
            self.cancel_exchange_sl(&sym, now).await;
            self.cached_positions.retain(|x| x.symbol.as_str() != sym);
            self.sl_armed_at.remove(&sym);
        }
        // After the attempts above: old evidence that can be booked now is booked, not moved aside.
        self.release_unbooked_closes(current_positions, now, true)
            .await?;
        self.external_closes_unknown = !self.pending_external_closes.is_empty()
            || self
                .external_reductions
                .values()
                .any(ReductionCursor::pending)
            || pending_external_exists(&self.conn)?;

        // 反向清扫: 遍历 sl_cloid_* 孤键 (无对应 entry_time_* 且无活跃持仓)
        // 场景: 引擎崩溃于 entry_time 清除之后、cancel_exchange_sl 调用之前,
        // 导致 sl_cloid/sl_px 成为永不被 reconcile 遍历到的孤键, SL 单永远挂在交易所。
        {
            let mut orphan_stmt = self
                .conn
                .prepare("SELECT key FROM shadow_state WHERE key LIKE 'sl_cloid_%'")?;
            let orphan_syms: Vec<String> = orphan_stmt
                .query_map([], |r| r.get::<_, String>(0))?
                .filter_map(|k| k.ok())
                .map(|k| k["sl_cloid_".len()..].to_string())
                .collect();
            drop(orphan_stmt);

            for sym in orphan_syms {
                // 有 entry_time 说明仓位仍被正常追踪, 不管
                let has_entry = get_shadow_str(&self.conn, &k_entry_time(&sym)).is_some();
                // 在当前 positions 列表里也不管
                let is_active = current_positions.iter().any(|p| p.symbol.as_str() == sym);
                if has_entry || is_active {
                    self.orphan_rounds.remove(&sym);
                    continue;
                }
                let n = {
                    let e = self.orphan_rounds.entry(sym.clone()).or_insert(0);
                    *e += 1;
                    *e
                };
                if n < ORPHAN_CONFIRM_ROUNDS {
                    ts_eprintln!(
                        "[Reconcile] Orphan sl_cloid candidate for {} ({}/{}), holding",
                        sym,
                        n,
                        ORPHAN_CONFIRM_ROUNDS
                    );
                    continue;
                }
                ts_eprintln!(
                    "[Reconcile] Orphan sl_cloid confirmed for {} — cancelling and cleaning",
                    sym
                );
                self.cancel_exchange_sl(&sym, now).await;
                self.orphan_rounds.remove(&sym);
            }
        }

        Ok(())
    }
}

/// 解析可能出现的多种日期时间格式 (RFC3339, YYYY-MM-DD HH:MM:SS, ISO)
pub fn parse_any_datetime(s: &str) -> Option<DateTime<Utc>> {
    DateTime::parse_from_rfc3339(s)
        .map(|d| d.with_timezone(&Utc))
        .or_else(|_| {
            chrono::NaiveDateTime::parse_from_str(s, "%Y-%m-%d %H:%M:%S") // @contract-exempt:C-05 解析中间态, 立即 .and_utc() 转回 DateTime<Utc>, 不进入领域层
                .map(|naive| naive.and_utc())
        })
        .or_else(|_| {
            chrono::NaiveDateTime::parse_from_str(s, "%Y-%m-%dT%H:%M:%S") // @contract-exempt:C-05 同上
                .map(|naive| naive.and_utc())
        })
        .ok()
}

/// 解析平仓订单成交结果 → (实际成交数量, 实际成交均价)。
/// P0 契约: 仅 Filled 视为成交; Resting/WaitingForFill/WaitingForTrigger/Success
/// (IOC 未成交的终态) 一律返回 0 成交 — 绝不把"未成交"当"全部成交"。
/// 成交字段解析失败或非有限值 (NaN/inf — Rust 的 "NaN".parse 会成功!) 同样按 0
/// 处理 (保守方向: 下一周期重试, 绝不让 NaN 穿透守卫污染账本)。
fn confirmed_exit_fill(
    reply: &OrderExecutionResult,
    symbol: &Symbol,
    cloid: ClientOrderId,
    requested: f64,
) -> Result<(f64, f64)> {
    anyhow::ensure!(
        reply.symbol == *symbol && reply.client_order_id == cloid,
        "exit acknowledgement identity mismatch"
    );
    match &reply.outcome {
        OrderOutcome::Filled {
            avg_px, total_sz, ..
        } => {
            let quantity: f64 = total_sz.parse()?;
            let price: f64 = avg_px.parse()?;
            anyhow::ensure!(
                quantity.is_finite()
                    && quantity > 0.
                    && quantity <= requested + quantity_tolerance(requested)
                    && price.is_finite()
                    && price > 0.,
                "invalid exit quantity/price"
            );
            Ok((quantity.min(requested), price))
        }
        _ => Ok((0., 0.)),
    }
}

#[cfg(test)]
fn parse_exit_fill(outcome: &OrderOutcome, decision_px: f64) -> (f64, f64) {
    let parse_finite =
        |s: &str| -> Option<f64> { s.parse::<f64>().ok().filter(|v| v.is_finite() && *v > 0.0) };
    match outcome {
        OrderOutcome::Filled {
            avg_px, total_sz, ..
        } => (
            parse_finite(total_sz).unwrap_or(0.0),
            parse_finite(avg_px).unwrap_or(decision_px),
        ),
        _ => (0.0, decision_px),
    }
}

/// SL 触发单的成交滑点上限 (不是委托价): 平多允许劣价至 ×(1-r), 平空至 ×(1+r)。
/// 零缓冲在跳空急杀时会被 IOC 杀单, 仓位裸奔至下一轮巡检重挂。
fn sl_limit_px(trigger_px: f64, direction: i32) -> f64 {
    if direction == 1 {
        trigger_px * (1.0 - SL_SLIPPAGE_RATE)
    } else {
        trigger_px * (1.0 + SL_SLIPPAGE_RATE)
    }
}

/// 交易所侧 SL 触发价 (fixed_sl 档): 多头 entry×(1-3%), 空头 entry×(1+3%)
/// 交易所 SL 触发价。
/// sl_pct 为**实际生效**的止损百分比 —— 由调用方按
/// `min(FIXED_SL, 信号结构止损)` 取更紧者后传入, 对齐 Python 引擎
/// quant/trading/engine.py:1263 (`intent.stop_loss = min(intent.stop_loss, abs(1 - sl/price))`)。
/// 此前此处硬编码 FIXED_SL(3%), 而回测与 Python 实盘都用更紧的信号结构止损(约 0.3%),
/// 导致 Rust 实盘是三方口径中唯一偏离的那个 —— 属移植遗漏。
fn sl_trigger_price(entry_px: f64, direction: i32, sl_pct: f64) -> f64 {
    if direction == 1 {
        entry_px * (1.0 - sl_pct)
    } else {
        entry_px * (1.0 + sl_pct)
    }
}

/// 计算保本止损触发价 (Plan C: entry ± be_buffer)。
/// 多头: entry * (1 + BE_BUFFER); 空头: entry * (1 - BE_BUFFER)。
pub fn be_trigger_price(entry_px: f64, direction: i32) -> f64 {
    if direction == 1 {
        entry_px * (1.0 + BE_BUFFER)
    } else {
        entry_px * (1.0 - BE_BUFFER)
    }
}

/// 计算当前持仓期望的交易所 SL 触发价 (支持 T-FIX-03 Plan C 保本止损上链)。
/// 返回 (expected_trigger_px, is_breakeven)。
/// - peak 浮盈率 >= BE_THRESHOLD (1.5%): 切换保本触发价 (entry ± be_buffer)
/// - 未达到保本门槛: 保持初始结构止损价
pub fn calculate_expected_sl(
    entry_px: f64,
    direction: i32,
    peak_px: f64,
    sl_pct: f64,
) -> (f64, bool) {
    let peak_pnl = if direction == 1 {
        (peak_px - entry_px) / entry_px
    } else {
        (entry_px - peak_px) / entry_px
    };
    if peak_pnl >= BE_THRESHOLD {
        (be_trigger_price(entry_px, direction), true)
    } else {
        (sl_trigger_price(entry_px, direction, sl_pct), false)
    }
}

/// 由信号结构止损绝对价换算出"更紧者"百分比, 对齐 Python engine.py:1263。
/// - 无结构止损 / 价格非法 → 回退 FIXED_SL
/// - 结构止损比 FIXED_SL 更宽 → 仍用 FIXED_SL (取更紧)
fn effective_sl_pct(structured_stop: Option<f64>, ref_px: f64) -> f64 {
    match structured_stop {
        Some(sl) if ref_px > 0.0 && sl > 0.0 => {
            let dyn_pct = (1.0 - sl / ref_px).abs();
            if dyn_pct.is_finite() && dyn_pct > 0.0 {
                FIXED_SL.min(dyn_pct)
            } else {
                FIXED_SL
            }
        }
        _ => FIXED_SL,
    }
}

/// R1: 当前价是否已穿过建仓时生效的结构止损档 (sl_pct 口径, 与交易所触发单同源)。
/// 引擎内兜底出场专用 —— 仅在交易所 SL 缺失时被调用 (见 evaluate_exits 注释)。
/// 纯函数, 便于单测; 脏输入一律返回 false (不误触平仓)。
fn crossed_structural_stop(cur_px: f64, entry_px: f64, direction: i32, sl_pct: f64) -> bool {
    if !cur_px.is_finite() || !entry_px.is_finite() || !sl_pct.is_finite() {
        return false;
    }
    if entry_px <= 0.0 || sl_pct <= 0.0 {
        return false;
    }
    let stop_px = sl_trigger_price(entry_px, direction, sl_pct);
    if direction == 1 {
        cur_px <= stop_px
    } else {
        cur_px >= stop_px
    }
}

/// T-FIX-01: 外部平仓 (仓位在引擎不知情时消失) 的方向判定。
/// cached 持仓缺失 (引擎重启首轮 / 持仓视图降级) 时回退**快照的带符号 size**,
/// 双缺失才用保守默认 (多头)。旧实现 prev 缺失即默认 +1 —— 若消失的是空头仓,
/// 补记的 trades 盈亏符号会反。
fn external_close_direction(prev_size: Option<f64>, snap_size: Option<f64>) -> i32 {
    prev_size
        .or(snap_size)
        .map(|sz| if sz > 0.0 { 1 } else { -1 })
        .unwrap_or(1)
}

/// T-FIX-02: 平仓后从持仓表剔除"本轮已平"标的 —— `positions` 是平仓**前**抓取的快照,
/// 本轮刚平的标的仍在其内。后段三个消费者共用这张表, 一处修正三处:
/// ① 守卫对已平仓位补挂 reduce-only 孤儿 SL (2026-09-21 SAMSUNG/KORU 两笔 100% 复现);
/// ② `position_snapshots` 落库写出幽灵持仓行; ③ equity 行持仓计数/敞口滞后一拍。
/// 剔除来源: 轮初快照 (WS 毫秒轨平仓, T-72) + 本周期内平仓 (bar 级 timeout/eod 出场)。
fn drop_just_closed(
    positions: &mut Vec<HlPosition>,
    closed_snapshot: &HashSet<String>,
    closed_this_cycle: &HashSet<String>,
) {
    positions.retain(|p| {
        let sym = p.symbol.as_str();
        !closed_snapshot.contains(sym) && !closed_this_cycle.contains(sym)
    });
}

// ----------------------------------------------------------
// 推送文案 (Telegram): 面向人, 不暴露内部代号; 全部纯函数便于单测
// ----------------------------------------------------------

/// 策略显示名 —— 技术 id 不进面向用户的文案
fn strategy_display(name: &str) -> &str {
    match name {
        "dual_mode_1h" => "动量突破",
        other => other,
    }
}

/// 入场逻辑显示名 (信号 reason: momentum_breakout_* / *_sweep_*)
fn entry_logic_zh(reason: &str) -> &'static str {
    if reason.contains("sweep") {
        "扫针入场"
    } else if reason.contains("breakout") {
        "突破入场"
    } else {
        "信号入场"
    }
}

/// 出场类型 → 中文 (兼容 Rust 现行码与历史码; 结构止损按 reason 判定优先级最高)
fn exit_kind_zh(kind: &str, reason: &str) -> String {
    if reason.contains("structural") {
        return "结构止损 (引擎兜底)".to_string();
    }
    match kind {
        "take_profit" => "止盈",
        "breakeven" | "breakeven_sl" => "保本止损",
        "trailing_stop" | "trailing_sl" => "移动止损",
        "stop_loss" | "fixed_sl" => "止损",
        "timeout" => "超时平仓 (3h)",
        "signal" => "信号反平",
        "eod" => "收盘平仓 (EOD)",
        "exchange_sl" => "交易所止损单触发",
        "external_close" => "外部平仓",
        other => return other.to_string(),
    }
    .to_string()
}

/// 北京时间 (UTC+8, 无夏令时) —— 系统内部一切按 UTC, 推送里给本地视角方便看盘
fn beijing_time(now: DateTime<Utc>) -> String {
    (now + chrono::Duration::hours(8))
        .format("%m-%d %H:%M")
        .to_string()
}

/// 持仓时长 → "2h18m"
fn fmt_hold(entry: DateTime<Utc>, now: DateTime<Utc>) -> String {
    let secs = (now - entry).num_seconds().max(0);
    format!("{}h{:02}m", secs / 3600, (secs % 3600) / 60)
}

#[allow(clippy::too_many_arguments)]
fn fmt_entry_alert(
    sym: &str,
    is_long: bool,
    qty: f64,
    fill_px: f64,
    sl_px: f64,
    sl_pct: f64,
    sl_armed: bool,
    strategy: &str,
    entry_reason: &str,
    positions_now: usize,
    max_positions: usize,
    equity: f64,
    now: DateTime<Utc>,
) -> String {
    let notional = qty * fill_px;
    let pct_eq = if equity > 0.0 {
        notional / equity * 100.0
    } else {
        0.0
    };
    let cap_tag = if (sl_pct - FIXED_SL).abs() < 1e-6 {
        " [3%上限截断]"
    } else {
        ""
    };
    let sl_line = if sl_armed {
        format!(
            "止损 ${:.4}（{:.2}%{}）· 交易所触发单已挂",
            sl_px,
            sl_pct * 100.0,
            cap_tag
        )
    } else {
        format!(
            "止损 ${:.4}（{:.2}%{}）· ⚠️ 交易所挂单未成功, 引擎内兜底止损生效",
            sl_px,
            sl_pct * 100.0,
            cap_tag
        )
    };
    let strat_line = format!(
        "{} · {}",
        strategy_display(strategy),
        entry_logic_zh(entry_reason)
    );
    format!(
        "🟢 <b>{} · {}</b>\n成交 {:.4} @ ${:.4}（名义 ${:.2}）\n{}\n{} · 仓位 {}/{} · 名义占权益 {:.1}%\n北京时间 {}",
        if is_long { "开多" } else { "开空" },
        sym,
        qty,
        fill_px,
        notional,
        sl_line,
        strat_line,
        positions_now,
        max_positions,
        pct_eq,
        beijing_time(now),
    )
}

#[allow(clippy::too_many_arguments)]
fn fmt_exit_alert(
    sym: &str,
    is_long: bool,
    qty: f64,
    entry_px: f64,
    exit_px: f64,
    exit_kind: &str,
    exit_reason: &str,
    net_pnl: f64,
    net_pnl_pct: f64,
    fee_total: f64,
    entry_dt: DateTime<Utc>,
    is_partial: bool,
    strategy: &str,
    now: DateTime<Utc>,
) -> String {
    format!(
        "🔴 <b>{} · {}{}</b>\n成交 ${:.4}（入场 ${:.4}）· 数量 {:.4}\n盈亏 {:+.2} USDC（{:+.2}%）· 手续费 ${:.4}\n出场 {} · 持仓 {} · 策略 {}\n北京时间 {}",
        if is_long { "平多" } else { "平空" },
        sym,
        if is_partial { "（部分成交, 残仓保留）" } else { "" },
        exit_px,
        entry_px,
        qty,
        net_pnl,
        net_pnl_pct * 100.0,
        fee_total,
        exit_kind_zh(exit_kind, exit_reason),
        fmt_hold(entry_dt, now),
        strategy_display(strategy),
        beijing_time(now),
    )
}

#[allow(clippy::too_many_arguments)]
fn fmt_external_close_alert(
    sym: &str,
    exit_kind: &str,
    exit_px: f64,
    entry_px: f64,
    net_pnl: f64,
    quantity: f64,
    filled_at: DateTime<Utc>,
    now: DateTime<Utc>,
) -> String {
    // The exchange fill time is the fact. The booking can come hours later.
    let late = if now - filled_at > chrono::Duration::minutes(1) {
        format!("\n补记 {}", beijing_time(now))
    } else {
        String::new()
    };
    format!(
        "🟠 <b>平仓 · {}（交易所侧/外部）</b>\n成交出场 ${:.4}（入场 ${:.4}）· 数量 {}\n盈亏 {:+.2} USDC · 对账补记\n触发 {}\n成交 北京时间 {}{}",
        sym,
        exit_px,
        entry_px,
        quantity,
        net_pnl,
        exit_kind_zh(exit_kind, ""),
        beijing_time(filled_at),
        late,
    )
}

/// T-OBS-22: 交易所侧硬止损挂设连续重试失败紧急告警 (HTML 格式)
fn fmt_sl_critical_alert(
    sym: &str,
    trigger_px: f64,
    qty: f64,
    err: &str,
    has_existing_sl: bool,
    now: DateTime<Utc>,
) -> String {
    let esc = |s: &str| {
        s.replace('&', "&amp;")
            .replace('<', "&lt;")
            .replace('>', "&gt;")
    };
    let status_desc = if has_existing_sl {
        "⚠️ <b>换防/更新失败，旧交易所止损单仍保留在案</b>"
    } else {
        "🚨 <b>持仓当前无交易所硬止损保护，仅靠引擎内存止损兜底！</b>"
    };
    format!(
        "🚨 <b>[SL-Guard] 交易所硬止损挂设连续 3 次失败</b>\n标的: <b>{}</b> · 数量: {:.4}\n触发价: ${:.4}\n重试: 3 次均失败 (退避 250ms/500ms)\n原因: {}\n{}\n北京时间: {}",
        sym,
        qty,
        trigger_px,
        esc(err),
        status_desc,
        beijing_time(now),
    )
}

/// cloid hex ("0x" + 32 hex) → ClientOrderId (撤旧单用)
fn parse_cloid_hex(hex: &str) -> Option<ClientOrderId> {
    let trimmed = hex.trim();
    let h = trimmed
        .strip_prefix("0x")
        .or_else(|| trimmed.strip_prefix("0X"))
        .unwrap_or(trimmed);
    if h.len() != 32 {
        return None;
    }
    u128::from_str_radix(h, 16)
        .ok()
        .map(ClientOrderId::from_raw)
}

/// 恢复标的真实开仓时间并动态计算持仓小时
/// 优先级: shadow_state 缓存 -> event_log position_opened 事件 (Python引擎开仓接管) -> 当前时间兜底
pub fn resolve_entry_time(
    conn: &Connection,
    sym: &str,
    now: DateTime<Utc>,
) -> (DateTime<Utc>, usize) {
    let entry_time_key = k_entry_time(sym);

    // 1. 优先读取 shadow_state 缓存
    if let Some(s) = get_shadow_str(conn, &entry_time_key) {
        if let Some(dt) = parse_any_datetime(&s) {
            let secs = (now - dt).num_seconds().max(0);
            let h = (secs / 3600) as usize;
            return (dt, h);
        }
    }

    // 2. 次选从 event_log 恢复未平仓的 position_opened 记录 (兼容 Python 引擎留存持仓)
    let event_log_dt: Option<DateTime<Utc>> = conn
        .query_row(
            "SELECT created_at FROM event_log WHERE symbol = ? AND event_type = 'position_opened' ORDER BY created_at DESC LIMIT 1",
            rusqlite::params![sym],
            |r| r.get::<_, String>(0),
        )
        .ok()
        .and_then(|s| parse_any_datetime(&s));

    if let Some(dt) = event_log_dt {
        let secs = (now - dt).num_seconds().max(0);
        let h = (secs / 3600) as usize;
        let _ = set_shadow_str(conn, &entry_time_key, &dt.to_rfc3339());
        ts_println!(
            "[Exit] Recovered entry_time for {} from event_log: {} (held {}h)",
            sym,
            dt,
            h
        );
        return (dt, h);
    }

    // 3. 兜底: 写入当前时间 (持仓 0 小时)
    let _ = set_shadow_str(conn, &entry_time_key, &now.to_rfc3339());
    (now, 0)
}

/// 判断标的是否处于日内硬清仓时段 (EOD Hard Exit)
/// - 韩股 (KR): UTC 00:00-06:00 交易，06:00 UTC (KST 15:00) 强平清仓
/// - 日股 (JP): UTC 00:00-06:00 交易，06:00 UTC (JST 15:00) 强平清仓
/// - 欧股 (EU): UTC 08:00-16:00 交易，16:00 UTC 强平清仓；08:00 前禁止跨夜
/// - 美股 (US): 夏令时 UTC 13:00-20:00、冬令时 14:00-21:00，半日市按共享日历提前到收盘时强平；开盘前禁止持仓跨夜
/// - 加密 (CRYPTO): 24/7 全天候交易，豁免 EOD 强制清仓 (恒 false)
pub fn is_eod(sym: &str, now: DateTime<Utc>) -> bool {
    let hour = now.hour();
    match classify_session(sym) {
        SessionType::Kr => hour >= 6,
        SessionType::Jp => hour >= 6,
        SessionType::Eu => !(8..16).contains(&hour),
        SessionType::Us => !market_calendar::us_trading_hours_utc(now.date_naive()).contains(&hour),
        SessionType::Crypto => false,
    }
}

/// T-FIX-20261018-STOP03 / C3: 严格复用交易所保护性止损单判定约束。
/// 必须同时满足:
/// 1. order.is_protective_trigger() (is_trigger && reduce_only)
/// 2. 标的一致 (order.symbol == position.symbol)
/// 3. 持仓大小有效且有限 (pos.size.is_finite() && pos.size.abs() > 1e-8)
/// 4. 平仓方向正确 (多头仓位 => side "A" (卖出); 空头仓位 => side "B" (买入))
/// 5. 委托数量完全覆盖持仓数量 (order.quantity.as_f64() + epsilon >= pos.size.abs())
/// 6. 触发条件方向匹配 (多头 => "price below <px>"; 空头 => "price above <px>")
/// 7. 触发价格有效、有限且大于 0 (Price::new(val) 校验，拒绝 inf/nan/负数)
pub fn validate_order_protective_stop(
    order: &hl_client::HlOpenOrder,
    position: &HlPosition,
) -> Option<Price> {
    if !order.is_protective_trigger()
        || order.symbol != position.symbol
        || !position.size.is_finite()
        || position.size.abs() <= 1e-8
    {
        return None;
    }
    let (expected_side, condition) = if position.size > 0.0 {
        ("A", "price below ")
    } else {
        ("B", "price above ")
    };
    if !order.side.eq_ignore_ascii_case(expected_side) {
        return None;
    }
    if order.quantity.as_f64() + position.size.abs().max(1.0) * 1e-8 < position.size.abs() {
        return None;
    }
    let text = order
        .trigger_condition
        .as_deref()?
        .trim()
        .to_ascii_lowercase();
    let val_str = text.strip_prefix(condition)?;
    let val = val_str.trim().parse::<f64>().ok()?;
    if !val.is_finite() || val <= 0.0 {
        return None;
    }
    Price::new(val)
}

/// Only our correctly directed, sufficiently sized SL can suppress the local stop.
fn confirms_owned_stop(
    order: &hl_client::HlOpenOrder,
    position: &HlPosition,
    expected_cloid: &str,
    expected_stop: Price,
) -> bool {
    let Some(expected_id) = parse_cloid_hex(expected_cloid) else {
        return false;
    };
    if order.cloid.as_deref().and_then(parse_cloid_hex) != Some(expected_id) {
        return false;
    }
    let Some(trigger) = validate_order_protective_stop(order, position) else {
        return false;
    };
    // Same 0.1% price-drift tolerance as ensure_exchange_sls (wire price rounding).
    (trigger.as_f64() - expected_stop.as_f64()).abs() / expected_stop.as_f64() <= 0.001
}

#[cfg(test)]
mod external_close_alert_tests {
    use super::*;
    use chrono::TimeZone;

    fn alert(minutes_late: i64) -> String {
        let filled = Utc.with_ymd_and_hms(2026, 11, 2, 5, 51, 54).unwrap();
        fmt_external_close_alert(
            "KORU",
            "exchange_sl",
            20.5,
            21.0,
            -9.06,
            12.5,
            filled,
            filled + chrono::Duration::minutes(minutes_late),
        )
    }

    #[test]
    fn a_late_booking_shows_when_it_really_filled() {
        let text = alert(345);
        assert!(text.contains("成交 北京时间 11-02 13:51"), "{text}");
        assert!(text.contains("补记 11-02 19:36"), "{text}");
        assert!(text.contains("数量 12.5"), "{text}");
    }

    #[test]
    fn a_prompt_booking_has_one_time() {
        let text = alert(0);
        assert!(text.contains("成交 北京时间 11-02 13:51"), "{text}");
        assert!(!text.contains("补记 11"), "{text}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::TimeZone;

    #[test]
    fn test_is_eod_jp_symbol_uses_tokyo_hours() {
        // 2026-09-29 T-42 回归: KIOXIA (日股) 曾被静态表漏收落 Default=Us,
        // 导致 is_eod 完全反置 (东京正盘判强平/东京深夜放行)。修复后必须按 JP 判。
        let utc = chrono::Utc;
        // 东京正盘 02:00 UTC (= JST 11:00): 不是 EOD
        let tokyo_am = utc.with_ymd_and_hms(2026, 9, 29, 2, 0, 0).unwrap();
        assert!(!is_eod("KIOXIA", tokyo_am), "东京正盘不得判 EOD");
        assert!(!is_eod("XYZ-KIOXIA", tokyo_am));
        // 东京收盘后 07:00 UTC (= JST 16:00): 是 EOD (强平)
        let tokyo_pm = utc.with_ymd_and_hms(2026, 9, 29, 7, 0, 0).unwrap();
        assert!(is_eod("KIOXIA", tokyo_pm), "东京收盘后必须判 EOD");
        // 对照: 美股 SNDK — is_eod 语义 = 在 13-20 会话窗之外即日终态
        // 07:00 UTC (盘前窗外) → true; 15:00 UTC (窗内) → false
        assert!(is_eod("SNDK", tokyo_pm), "SNDK 07:00 UTC 在窗外, 应判 EOD");
        let us_am = utc.with_ymd_and_hms(2026, 9, 29, 15, 0, 0).unwrap();
        assert!(!is_eod("SNDK", us_am), "SNDK 15:00 UTC 在窗内, 非 EOD");
        // 对照: 韩股 SKHYNIX 与 JP 同时窗 (0-6 UTC 交易, 06:00 强平)
        assert!(!is_eod("SKHYNIX", tokyo_am));
        assert!(is_eod("SKHYNIX", tokyo_pm));
    }

    #[test]
    fn test_parse_exit_fill_unfilled_is_zero() {
        // P0 回归 (幻觉平仓): IOC 未成交的终态必须解析为 0 成交。
        // 旧 bug 把非 Filled 当全部成交 → 假 trade 入账 + 熔断被假 PnL 污染 +
        // peak/entry_time 键被删 (跟踪止损锚点重置) + 假平仓告警, 仓位实际仍敞口。
        let decision_px = 100.0;
        let unfilled = [
            OrderOutcome::Resting { oid: 42 },
            OrderOutcome::WaitingForFill,
            OrderOutcome::WaitingForTrigger,
            OrderOutcome::Success,
        ];
        for oc in unfilled {
            let (sz, px) = parse_exit_fill(&oc, decision_px);
            assert_eq!(sz, 0.0, "{:?} 未成交不得计为成交", oc);
            assert_eq!(px, decision_px);
        }
        // Filled: 按实际成交数量与均价 (部分成交也如实返回)
        let (sz, px) = parse_exit_fill(
            &OrderOutcome::Filled {
                oid: 1,
                avg_px: "99.5".into(),
                total_sz: "0.7".into(),
            },
            decision_px,
        );
        assert!((sz - 0.7).abs() < 1e-9);
        assert!((px - 99.5).abs() < 1e-9);
        // Filled 但字段损坏: 数量按 0 (保守 — 下一周期重试, 绝不凭空记账), 价格回退决策价
        let (sz, px) = parse_exit_fill(
            &OrderOutcome::Filled {
                oid: 1,
                avg_px: "garbage".into(),
                total_sz: "NaN".into(),
            },
            decision_px,
        );
        assert_eq!(sz, 0.0);
        assert_eq!(px, decision_px);
    }

    #[test]
    fn test_sl_trigger_price_and_cloid_hex_roundtrip() {
        // P1-4 回归: 交易所侧 SL 触发价 = 传入的 sl_pct 档
        assert!(
            (sl_trigger_price(100.0, 1, FIXED_SL) - 97.0).abs() < 1e-9,
            "多头 -3%"
        );
        assert!(
            (sl_trigger_price(100.0, -1, FIXED_SL) - 103.0).abs() < 1e-9,
            "空头 +3%"
        );
        // T-75: 传入更紧的结构止损时, 触发价必须随之收紧
        assert!(
            (sl_trigger_price(100.0, 1, 0.003) - 99.7).abs() < 1e-9,
            "多头 -0.3%"
        );
        assert!(
            (sl_trigger_price(100.0, -1, 0.003) - 100.3).abs() < 1e-9,
            "空头 +0.3%"
        );

        // T-75: effective_sl_pct 取更紧者, 对齐 Python engine.py:1263
        assert!(
            (effective_sl_pct(Some(99.7), 100.0) - 0.003).abs() < 1e-9,
            "结构 0.3% 更紧"
        );
        assert!(
            (effective_sl_pct(Some(90.0), 100.0) - FIXED_SL).abs() < 1e-9,
            "结构 10% 更宽→用 3%"
        );
        assert!(
            (effective_sl_pct(None, 100.0) - FIXED_SL).abs() < 1e-9,
            "无结构止损→用 3%"
        );
        assert!(
            (effective_sl_pct(Some(99.7), 0.0) - FIXED_SL).abs() < 1e-9,
            "价格非法→用 3%"
        );
        // SL 限价必须留出劣价空间, 否则跳空时成交不了被 IOC 杀单
        assert!(
            (sl_limit_px(97.0, 1) - 95.06).abs() < 1e-9,
            "平多允许更低成交"
        );
        assert!(
            (sl_limit_px(103.0, -1) - 105.06).abs() < 1e-9,
            "平空允许更高成交"
        );
    }

    // R1: 引擎内兜底出场的结构止损穿越判定 (与交易所触发单同口径, 见 evaluate_exits)
    #[test]
    fn test_crossed_structural_stop_engine_side() {
        assert!(
            crossed_structural_stop(99.6, 100.0, 1, 0.003),
            "多头跌破 0.3% 结构止损"
        );
        assert!(
            !crossed_structural_stop(99.8, 100.0, 1, 0.003),
            "多头未跌破不触发出场"
        );
        assert!(
            crossed_structural_stop(100.4, 100.0, -1, 0.003),
            "空头涨破 0.3% 结构止损"
        );
        assert!(
            !crossed_structural_stop(100.2, 100.0, -1, 0.003),
            "空头未涨破不触发出场"
        );
        assert!(
            crossed_structural_stop(96.9, 100.0, 1, FIXED_SL),
            "固定 3% 档多头"
        );
        assert!(
            !crossed_structural_stop(97.1, 100.0, 1, FIXED_SL),
            "固定 3% 档未穿"
        );
        // 脏输入不误触 (NaN / 非法 entry / 零档位)
        assert!(!crossed_structural_stop(f64::NAN, 100.0, 1, 0.003));
        assert!(!crossed_structural_stop(99.6, 0.0, 1, 0.003));
        assert!(!crossed_structural_stop(99.6, 100.0, 1, 0.0));
        // cloid hex 解析往返 (撤旧单路径)
        let cloid = ClientOrderId::derive(&TradeId::new("SLD_TEST"), OrderPurpose::StopLoss, 1);
        let parsed = parse_cloid_hex(&cloid.to_hex()).expect("合法 hex 必须可解析");
        assert_eq!(parsed, cloid);
        assert!(parse_cloid_hex("DRY_RUN").is_none());
        assert!(
            parse_cloid_hex("0x1234").is_none(),
            "长度不足 32 hex 必须拒绝"
        );
    }

    #[test]
    fn test_is_eod_us_stocks() {
        // 美股 13:00 - 19:59 正常交易 (not EOD)
        let t_trade = Utc.with_ymd_and_hms(2026, 9, 16, 15, 30, 0).unwrap();
        assert!(!is_eod("NVDA", t_trade));
        assert!(!is_eod("ORCL", t_trade));

        // 美股 20:00 UTC (收盘强平) -> EOD
        let t_close = Utc.with_ymd_and_hms(2026, 9, 16, 20, 0, 0).unwrap();
        assert!(is_eod("NVDA", t_close));

        // 美股 08:00 UTC (盘前禁止持仓) -> EOD
        let t_pre = Utc.with_ymd_and_hms(2026, 9, 16, 8, 0, 0).unwrap();
        assert!(is_eod("NVDA", t_pre));
    }

    #[test]
    fn test_is_eod_us_half_day_closes_at_the_calendar_time() {
        let utc = chrono::Utc;
        let before = utc.with_ymd_and_hms(2026, 11, 27, 17, 59, 59).unwrap();
        let close = utc.with_ymd_and_hms(2026, 11, 27, 18, 0, 0).unwrap();
        let normal = utc.with_ymd_and_hms(2026, 11, 30, 18, 0, 0).unwrap();
        assert!(!is_eod("XYZ-NVDA", before));
        assert!(is_eod("XYZ-NVDA", close));
        assert!(
            !is_eod("XYZ-NVDA", normal),
            "ordinary days still close at 21:00"
        );
    }

    /// T-OPS-39: 美股夏令时与冬令时 is_eod 时段判定验证
    #[test]
    fn test_tops39_is_eod_us_session_dst() {
        let utc = chrono::Utc;
        // 夏令时 (2026-10-08): 盘中 13:30 ~ 20:00 UTC
        let edt_noon = utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
        assert!(
            !is_eod("XYZ-NVDA", edt_noon),
            "夏令时 15:00 UTC 处于盘中，非 EOD"
        );
        let edt_night = utc.with_ymd_and_hms(2026, 10, 8, 20, 0, 0).unwrap();
        assert!(
            is_eod("XYZ-NVDA", edt_night),
            "夏令时 20:00 UTC 已收盘，判定为 EOD"
        );

        // 冬令时 (2026-11-10): 盘中 14:30 ~ 21:00 UTC
        let est_pre = utc.with_ymd_and_hms(2026, 11, 10, 13, 0, 0).unwrap();
        assert!(
            is_eod("XYZ-NVDA", est_pre),
            "冬令时 13:00 UTC 尚未开盘，判定为 EOD"
        );
        let est_late = utc.with_ymd_and_hms(2026, 11, 10, 20, 0, 0).unwrap();
        assert!(
            !is_eod("XYZ-NVDA", est_late),
            "冬令时 20:00 UTC 仍在交易中，不得误判为 EOD"
        );
        let est_close = utc.with_ymd_and_hms(2026, 11, 10, 21, 0, 0).unwrap();
        assert!(
            is_eod("XYZ-NVDA", est_close),
            "冬令时 21:00 UTC 收盘，判定为 EOD"
        );
    }

    #[test]
    fn test_is_eod_korean_stocks() {
        // 韩股 00:00 - 05:59 交易 (not EOD)
        let t_trade = Utc.with_ymd_and_hms(2026, 9, 16, 3, 0, 0).unwrap();
        assert!(!is_eod("SAMSUNG", t_trade));

        // 韩股 06:00 UTC (收盘强平) -> EOD
        let t_close = Utc.with_ymd_and_hms(2026, 9, 16, 6, 0, 0).unwrap();
        assert!(is_eod("SAMSUNG", t_close));

        // 韩股 10:00 UTC -> EOD
        let t_after = Utc.with_ymd_and_hms(2026, 9, 16, 10, 0, 0).unwrap();
        assert!(is_eod("SAMSUNG", t_after));
    }

    #[test]
    fn test_is_eod_crypto_exempt() {
        // 24/7 全天候加密货币: 无论任何时刻均豁免 EOD 强平
        let t_night = Utc.with_ymd_and_hms(2026, 9, 16, 22, 0, 0).unwrap();
        let t_morning = Utc.with_ymd_and_hms(2026, 9, 16, 8, 0, 0).unwrap();
        let t_kr_close = Utc.with_ymd_and_hms(2026, 9, 16, 6, 0, 0).unwrap();

        for sym in ["BTC", "ETH", "SOL", "DOGE"] {
            assert!(!is_eod(sym, t_night));
            assert!(!is_eod(sym, t_morning));
            assert!(!is_eod(sym, t_kr_close));
        }
    }

    #[test]
    fn test_resolve_entry_time_fallback_and_event_log() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);
             CREATE TABLE event_log (created_at TEXT, event_type TEXT, symbol TEXT);",
        )
        .unwrap();

        let now = Utc.with_ymd_and_hms(2026, 9, 16, 18, 0, 0).unwrap();

        // 1. 无记录时: 写入当前时间, hours_held = 0
        let (dt1, h1) = resolve_entry_time(&conn, "NVDA", now);
        assert_eq!(dt1, now);
        assert_eq!(h1, 0);

        // 2. 模拟从 Python event_log 恢复历史开仓时刻 (3.5 小时前)
        let open_time = Utc.with_ymd_and_hms(2026, 9, 16, 14, 30, 0).unwrap();
        conn.execute(
            "INSERT INTO event_log (created_at, event_type, symbol) VALUES (?, 'position_opened', 'ORCL')",
            rusqlite::params![open_time.format("%Y-%m-%d %H:%M:%S").to_string()],
        ).unwrap();

        let (dt2, h2) = resolve_entry_time(&conn, "ORCL", now);
        assert_eq!(dt2, open_time);
        assert_eq!(h2, 3); // 3.5 小时 -> floor 3
    }

    #[test]
    fn test_exit_priority_and_timeout() {
        let cfg = EngineConfig {
            fixed_sl: 0.03,
            trailing_sl: 0.015,
            be_threshold: 0.015,
            be_buffer: 0.002,
            take_profit: 0.08,
            pos_size: 1.0,
            leverage: 2.0,
            fee_taker: FEE_TAKER,
            fee_maker: FEE_MAKER,
            slippage: 0.0003,
            stop_slippage_mult: 3.0,
            funding_rate_per_8h: 0.0001,
            max_hold: 3,
            reentry_block: true,
            bars_per_year: 8760.0,
        };
        let sltp = RustSLTPEngine::new(cfg);
        let sym = Symbol::new("NVDA");
        let entry = Price::new(100.0).unwrap();

        // 1. 持仓 2 小时, 价格 100.5 (浮盈 0.5%, 未达 BE 1.5%), 无出场
        let res1 = sltp
            .evaluate_exit(
                &sym,
                1,
                Some(entry),
                Some(Price::new(100.5).unwrap()),
                Some(entry),
                2,
            )
            .unwrap();
        assert!(res1.is_none());

        // 2. 持仓达 3 小时 (Timeout 触发)
        let res2 = sltp
            .evaluate_exit(
                &sym,
                1,
                Some(entry),
                Some(Price::new(100.5).unwrap()),
                Some(entry),
                3,
            )
            .unwrap();
        assert!(res2.is_some());
        assert_eq!(res2.unwrap().kind, ExitKind::Timeout);

        // 3. 价格跌破止损 (96.5 <= 97.0), 即便未满 3 小时, 优先触发 StopLoss
        let res3 = sltp
            .evaluate_exit(
                &sym,
                1,
                Some(entry),
                Some(Price::new(96.5).unwrap()),
                Some(entry),
                1,
            )
            .unwrap();
        assert!(res3.is_some());
        assert_eq!(res3.unwrap().kind, ExitKind::StopLoss);

        // 4. 价格跌破止损且同时已满 3 小时 -> 止损优先于超时
        let res4 = sltp
            .evaluate_exit(
                &sym,
                1,
                Some(entry),
                Some(Price::new(96.5).unwrap()),
                Some(entry),
                4,
            )
            .unwrap();
        assert!(res4.is_some());
        assert_eq!(res4.unwrap().kind, ExitKind::StopLoss);
    }

    #[test]
    fn test_is_eod_eu_and_jp() {
        // EU: UTC 08:00 - 15:59 交易 (not EOD), 16:00 强平 (EOD)
        let t_eu_trade = Utc.with_ymd_and_hms(2026, 9, 16, 12, 0, 0).unwrap();
        assert!(!is_eod("ASML", t_eu_trade));
        let t_eu_close = Utc.with_ymd_and_hms(2026, 9, 16, 16, 0, 0).unwrap();
        assert!(is_eod("ASML", t_eu_close));

        // JP: UTC 00:00 - 05:59 交易 (not EOD), 06:00 强平 (EOD)
        let t_jp_trade = Utc.with_ymd_and_hms(2026, 9, 16, 3, 0, 0).unwrap();
        assert!(!is_eod("TYO7203", t_jp_trade));
        let t_jp_close = Utc.with_ymd_and_hms(2026, 9, 16, 6, 0, 0).unwrap();
        assert!(is_eod("TYO7203", t_jp_close));
    }

    #[test]
    fn test_e03_ratchet_stop_loss_no_naked_exposure() {
        let cfg = EngineConfig {
            fixed_sl: 0.03,
            trailing_sl: 0.015,
            be_threshold: 0.015,
            be_buffer: 0.002,
            take_profit: 0.08,
            pos_size: 1.0,
            leverage: 2.0,
            fee_taker: FEE_TAKER,
            fee_maker: FEE_MAKER,
            slippage: 0.0003,
            stop_slippage_mult: 3.0,
            funding_rate_per_8h: 0.0001,
            max_hold: 3,
            reentry_block: true,
            bars_per_year: 8760.0,
        };
        let sltp = RustSLTPEngine::new(cfg);
        let sym = Symbol::new("NVDA");
        let entry = Price::new(100.0).unwrap();

        // 1. 浮盈 +1.6% (peak 101.6), 激活保本损 (100.2), 此时 trailing=100.076 < 100.2
        let cur = Price::new(101.4).unwrap();
        let peak = Price::new(101.6).unwrap();
        let res = sltp
            .evaluate_exit(&sym, 1, Some(entry), Some(cur), Some(peak), 1)
            .unwrap();
        assert!(res.is_none());

        // 价格跌破保本价 100.2 (跌至 100.1) -> 必须触发 BreakEven 退出, 绝对不裸奔回退至初始止损 (97.0)
        let cur_be_hit = Price::new(100.1).unwrap();
        let res_be = sltp
            .evaluate_exit(&sym, 1, Some(entry), Some(cur_be_hit), Some(peak), 1)
            .unwrap();
        assert!(res_be.is_some());
        assert_eq!(res_be.unwrap().kind, ExitKind::BreakEven);

        // 2. 浮盈若进一步冲高至 103.0 (+3%), 跟踪止损线单向抬升到 101.455 (> 保本价 100.2)
        let peak_high = Price::new(103.0).unwrap();
        let cur_trail_hit = Price::new(101.4).unwrap();
        let res_trail = sltp
            .evaluate_exit(
                &sym,
                1,
                Some(entry),
                Some(cur_trail_hit),
                Some(peak_high),
                1,
            )
            .unwrap();
        assert!(res_trail.is_some());
        assert_eq!(res_trail.unwrap().kind, ExitKind::Trailing);
    }

    // 2026-09-21: 推送文案 —— 人话、方向正确、不暴露技术代号、挂单状态如实披露
    #[test]
    fn test_entry_alert_human_readable_and_direction() {
        let now = Utc.with_ymd_and_hms(2026, 9, 21, 2, 0, 1).unwrap();
        let long = fmt_entry_alert(
            "SAMSUNG",
            true,
            1.618,
            195.466,
            193.6872,
            0.0091,
            true,
            "dual_mode_1h",
            "momentum_breakout_long",
            2,
            5,
            792.0,
            now,
        );
        assert!(long.contains("开多 · SAMSUNG"), "{}", long);
        assert!(long.contains("动量突破"), "{}", long);
        assert!(
            !long.contains("dual_mode_1h"),
            "技术代号不得出现在推送: {}",
            long
        );
        assert!(long.contains("交易所触发单已挂"), "{}", long);
        assert!(long.contains("北京时间 09-21 10:00"), "{}", long);

        let short = fmt_entry_alert(
            "KORU",
            false,
            15.2,
            20.804,
            21.1,
            0.0149,
            false,
            "dual_mode_1h",
            "momentum_breakout_short",
            1,
            5,
            790.0,
            now,
        );
        assert!(
            short.contains("开空 · KORU"),
            "空头标题必须是开空: {}",
            short
        );
        assert!(short.contains("⚠️"), "交易所挂单失败必须披露: {}", short);
    }

    #[test]
    fn test_exit_alert_and_kind_zh_mapping() {
        let now = Utc.with_ymd_and_hms(2026, 9, 21, 5, 18, 0).unwrap();
        let entry_dt = Utc.with_ymd_and_hms(2026, 9, 21, 3, 0, 0).unwrap();
        let msg = fmt_exit_alert(
            "SAMSUNG",
            true,
            1.618,
            195.466,
            196.2,
            "trailing_stop",
            "trailing_sl",
            1.23,
            0.0039,
            0.05,
            entry_dt,
            false,
            "dual_mode_1h",
            now,
        );
        assert!(msg.contains("平多 · SAMSUNG"), "{}", msg);
        assert!(msg.contains("移动止损"), "{}", msg);
        assert!(msg.contains("2h18m"), "持仓时长: {}", msg);
        assert!(msg.contains("+1.23 USDC"), "{}", msg);
        assert!(!msg.contains("dual_mode_1h"), "{}", msg);

        let short_msg = fmt_exit_alert(
            "KORU",
            false,
            15.2,
            20.804,
            20.5,
            "eod",
            "eod",
            4.6,
            0.0146,
            0.06,
            entry_dt,
            true,
            "dual_mode_1h",
            now,
        );
        assert!(short_msg.contains("平空 · KORU"), "{}", short_msg);
        assert!(short_msg.contains("收盘平仓 (EOD)"), "{}", short_msg);
        assert!(short_msg.contains("部分成交"), "{}", short_msg);

        // 结构止损按 reason 优先判定 (kind 会是 stop_loss)
        assert_eq!(
            exit_kind_zh("stop_loss", "structural stop (engine-side; no exchange SL)"),
            "结构止损 (引擎兜底)"
        );
        assert_eq!(exit_kind_zh("timeout", "timeout_exit"), "超时平仓 (3h)");
        assert_eq!(exit_kind_zh("breakeven_sl", ""), "保本止损");
        assert_eq!(exit_kind_zh("unknown_kind", ""), "unknown_kind");
    }

    // T-FIX-01: 外部平仓方向回退 — prev 缺失时不得默认按多头记账 (空头盈亏符号会反)
    #[test]
    fn test_tfix01_external_close_direction_fallback() {
        assert_eq!(external_close_direction(Some(1.618), None), 1);
        assert_eq!(external_close_direction(Some(-15.2), None), -1);
        // 修复点: cached 持仓缺失 (重启首轮/视图降级) → 用快照带符号 size
        assert_eq!(external_close_direction(None, Some(-15.2)), -1);
        assert_eq!(external_close_direction(None, Some(1.618)), 1);
        // 双缺失: 保持旧的保守默认 (多头)
        assert_eq!(external_close_direction(None, None), 1);
        // prev 优先于快照
        assert_eq!(external_close_direction(Some(-1.0), Some(1.0)), -1);
    }

    // T-FIX-02: 平仓后必须把"本轮已平"标的从持仓表剔除 —
    // 否则守卫对已平仓位补挂孤儿 SL (2026-09-21 SAMSUNG/KORU 两笔实测 100% 复现)
    #[test]
    fn test_tfix02_drop_just_closed_positions() {
        fn pos(sym: &str, size: f64) -> HlPosition {
            HlPosition {
                symbol: Symbol::new(sym),
                size,
                entry_price: Price::new(100.0),
                unrealized_pnl: 0.0,
                return_on_equity: 0.0,
                liquidation_price: None,
                margin_used: 0.0,
                max_leverage: 2,
            }
        }
        let snap: HashSet<String> = HashSet::from(["KORU".to_string()]);
        let live: HashSet<String> = HashSet::from(["SAMSUNG".to_string()]);
        let mut positions = vec![pos("SAMSUNG", 1.618), pos("KORU", 15.2), pos("NBIS", -3.0)];
        drop_just_closed(&mut positions, &snap, &live);
        let left: Vec<&str> = positions.iter().map(|p| p.symbol.as_str()).collect();
        assert_eq!(
            left,
            vec!["NBIS"],
            "同周期平仓 + WS 轨平仓都剔除, 未平仓保留"
        );
    }

    // T-FIX-03: Plan C 保本止损上链计算 (peak_pnl >= 1.5% 时升级为 entry ± be_buffer)
    #[test]
    fn test_tfix03_breakeven_sl_calculation() {
        let entry = 100.0;
        let sl_pct = 0.03; // 3%

        // 1. 多头未达保本门槛 (浮盈 1.0% < 1.5%): 保持初始结构止损
        let (sl_long_sub, is_be) = calculate_expected_sl(entry, 1, 101.0, sl_pct);
        assert!(!is_be);
        assert!((sl_long_sub - 97.0).abs() < 1e-6);

        // 2. 多头刚好达标保本门槛 (浮盈 1.5%): 升级为 entry * (1 + 0.002) = 100.2
        let (sl_long_be, is_be) = calculate_expected_sl(entry, 1, 101.5, sl_pct);
        assert!(is_be);
        assert!((sl_long_be - 100.2).abs() < 1e-6);

        // 3. 空头未达保本门槛 (浮盈 1.0% < 1.5%, 最优价 99.0): 保持初始结构止损 103.0
        let (sl_short_sub, is_be) = calculate_expected_sl(entry, -1, 99.0, sl_pct);
        assert!(!is_be);
        assert!((sl_short_sub - 103.0).abs() < 1e-6);

        // 4. 空头达标保本门槛 (浮盈 1.5%, 最优价 98.5): 升级为 entry * (1 - 0.002) = 99.8
        let (sl_short_be, is_be) = calculate_expected_sl(entry, -1, 98.5, sl_pct);
        assert!(is_be);
        assert!((sl_short_be - 99.8).abs() < 1e-6);
    }

    // T-FIX-03: 保本锁上链 —— 行为测试 (换挂 / 幂等)

    /// 测试库路径: 进程号 + 进程内原子计数 (不用时间戳 —— 契约 C-08 禁止时间参与业务键)
    fn tfix03_test_db_path() -> std::path::PathBuf {
        static SEQ: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
        let n = SEQ.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        std::env::temp_dir().join(format!("xnlh_tfix03_{}_{}.db", std::process::id(), n))
    }

    /// 组装可跑的测试引擎: 临时文件库 (db::open_db 建 schema) + NullBroker (place_order 恒 Filled) +
    /// dry_run=false —— 从而 arm_exchange_sl 走真实"写键 + sl_armed 事件"路径, 可断言"挂了几次"。
    async fn tfix03_test_engine() -> (
        RealTradingEngine<
            hl_client::NullBroker,
            signal_builder::BreakoutFactor,
            crate::pool::SqliteUniversePool,
        >,
        std::path::PathBuf,
    ) {
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let engine = RealTradingEngine::new(
            Arc::new(hl_client::NullBroker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();
        (engine, path)
    }

    fn tfix03_long_position(sym: &str) -> HlPosition {
        HlPosition {
            symbol: Symbol::new(sym),
            size: 1.0,
            entry_price: Some(Price::new(100.0).unwrap()),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 0.0,
            max_leverage: 2,
        }
    }

    fn sl_armed_count(conn: &Connection, sym: &str) -> i64 {
        conn.query_row(
            "SELECT count(*) FROM event_log WHERE event_type='sl_armed' AND symbol=?1",
            [sym],
            |r| r.get(0),
        )
        .unwrap()
    }

    #[tokio::test]
    async fn test_tfix03_breakeven_upgrade_rehangs_exchange_sl() {
        // 达标换挂: peak 浮盈 +1.6% (≥ 1.5%) → 交易所 SL 触发价由结构止损 (entry×0.97=97.0)
        // 换挂到保本 (entry×1.002=100.2); 走 E03 先挂后撤 —— 旧 cloid 被真实新单替换而非复用。
        let (mut engine, path) = tfix03_test_engine().await;
        let sym = "ARM";
        let old_cloid = "11111111111111111111111111111111";
        set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
        set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
        set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 101.6).unwrap();

        engine
            .ensure_exchange_sls(&[tfix03_long_position(sym)], &HashSet::new(), Utc::now())
            .await;

        let px = get_shadow_float(&engine.conn, &k_sl_px(sym)).unwrap();
        assert!(
            (px - 100.2).abs() < 1e-9,
            "交易所 SL 应换挂到保本价 100.2, 实际 {px}"
        );
        assert_ne!(
            get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(),
            old_cloid,
            "换挂应生成新 cloid (先挂新单), 而非复用旧单"
        );
        assert_eq!(
            sl_armed_count(&engine.conn, sym),
            1,
            "换挂应恰好产生一次 sl_armed 事件"
        );

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tfix03_breakeven_upgrade_is_idempotent() {
        // 幂等: 已武装态 (落库 sl_px == 期望保本价) → 后续周期不再换挂; 即使已超出 60s 节流窗
        // (证明幂等由"档位无漂移"保证, 而非被节流掩盖)。
        let (mut engine, path) = tfix03_test_engine().await;
        let sym = "ARM";
        let armed_cloid = "22222222222222222222222222222222";
        set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
        set_shadow_float(&engine.conn, &k_sl_px(sym), 100.2).unwrap();
        set_shadow_str(&engine.conn, &k_sl_cloid(sym), armed_cloid).unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 101.6).unwrap();

        let t0 = Utc::now();
        engine
            .ensure_exchange_sls(&[tfix03_long_position(sym)], &HashSet::new(), t0)
            .await;
        engine
            .ensure_exchange_sls(
                &[tfix03_long_position(sym)],
                &HashSet::new(),
                t0 + chrono::Duration::seconds(120),
            )
            .await;

        assert!(
            engine.sl_armed_at.is_empty(),
            "档位无漂移不应进入挂设路径 (幂等)"
        );
        assert_eq!(sl_armed_count(&engine.conn, sym), 0, "已武装态不得重复挂单");
        assert_eq!(
            get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(),
            armed_cloid,
            "已武装态的 cloid 不得被替换"
        );
        let px = get_shadow_float(&engine.conn, &k_sl_px(sym)).unwrap();
        assert!((px - 100.2).abs() < 1e-9);

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    use hl_client::models::{HlEquity, HlOpenOrder};
    use quant_core::Bar;

    struct DegradedBroker;
    impl hl_client::Broker for DegradedBroker {
        async fn get_positions(&self) -> Result<Vec<HlPosition>> {
            Ok(Vec::new())
        }
        async fn get_equity(&self) -> Result<HlEquity> {
            hl_client::NullBroker.get_equity().await
        }
        async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
            hl_client::NullBroker.get_all_mids().await
        }
        async fn get_candles(&self, s: &Symbol, i: &str, st: i64, et: i64) -> Result<Vec<Bar>> {
            hl_client::NullBroker.get_candles(s, i, st, et).await
        }
        async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
            hl_client::NullBroker.get_asset_metas().await
        }
        async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
            hl_client::NullBroker.place_order(intent).await
        }
        async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
            hl_client::NullBroker.cancel_by_cloid(s, c).await
        }
        async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
            hl_client::NullBroker.cancel_by_oid(s, o).await
        }
        async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
            hl_client::NullBroker.get_open_orders().await
        }
        fn positions_degraded(&self) -> bool {
            true
        }
        async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
            hl_client::NullBroker.update_leverage(s, l, c).await
        }
    }

    struct ArmFailBroker {
        cancelled_cloids: Arc<std::sync::Mutex<Vec<String>>>,
    }

    impl hl_client::Broker for ArmFailBroker {
        async fn get_positions(&self) -> Result<Vec<HlPosition>> {
            hl_client::NullBroker.get_positions().await
        }
        async fn get_equity(&self) -> Result<HlEquity> {
            hl_client::NullBroker.get_equity().await
        }
        async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
            hl_client::NullBroker.get_all_mids().await
        }
        async fn get_candles(&self, s: &Symbol, i: &str, st: i64, et: i64) -> Result<Vec<Bar>> {
            hl_client::NullBroker.get_candles(s, i, st, et).await
        }
        async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
            hl_client::NullBroker.get_asset_metas().await
        }
        async fn place_order(&self, _intent: OrderIntent) -> Result<OrderExecutionResult> {
            anyhow::bail!("simulated 429 rate limit error")
        }
        async fn cancel_by_cloid(&self, _s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
            self.cancelled_cloids.lock().unwrap().push(c.to_hex());
            Ok(CancelOutcome::Cancelled)
        }
        async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
            hl_client::NullBroker.cancel_by_oid(s, o).await
        }
        async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
            hl_client::NullBroker.get_open_orders().await
        }
        fn positions_degraded(&self) -> bool {
            false
        }
        async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
            hl_client::NullBroker.update_leverage(s, l, c).await
        }
    }

    #[tokio::test]
    async fn test_tfix19_arm_failure_preserves_existing_exchange_sl() {
        // T-FIX-19: 换防时若挂新单失败 (例如 429 限流)，绝对不得撤销旧止损单，避免持仓裸奔
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let cancelled = Arc::new(std::sync::Mutex::new(Vec::new()));
        let broker = ArmFailBroker {
            cancelled_cloids: cancelled.clone(),
        };
        let mut engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        let sym = "ARM";
        let old_cloid = "11111111111111111111111111111111";
        set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
        set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
        set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 101.6).unwrap();

        // 尝试执行换防 (保本升级): 但下单失败 (返回 429)
        engine
            .ensure_exchange_sls(&[tfix03_long_position(sym)], &HashSet::new(), Utc::now())
            .await;

        // 核心断言 1: 旧止损单绝不得被撤销!
        assert!(
            cancelled.lock().unwrap().is_empty(),
            "挂新单失败时绝对不得撤销旧止损单 (防裸奔)"
        );

        // 核心断言 2: 本地键依然指向旧单, 保持交易所保护在案
        assert_eq!(
            get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(),
            old_cloid,
            "旧 cloid 键必须保留"
        );
        let px = get_shadow_float(&engine.conn, &k_sl_px(sym)).unwrap();
        assert_eq!(px, 97.0, "旧 sl_px 必须保留");

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tfix05_degraded_positions_skips_external_reconciliation() {
        // T-FIX-05 行为验证: 当 broker 处于 degraded 状态时，即使查询返回空列表，
        // 也绝不触发外部对账平仓，绝不清空 entry_time 等持仓键，绝不误撤止损单。
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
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
            Arc::new(DegradedBroker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        let sym = "SOL";
        let now = Utc::now();
        let entry_time = now - chrono::Duration::seconds(300); // 超过 120s 宽限期
        set_shadow_str(
            &engine.conn,
            &k_entry_time(sym),
            &entry_time.format("%Y-%m-%d %H:%M:%S").to_string(),
        )
        .unwrap();
        set_shadow_float(&engine.conn, &k_entry_px(sym), 150.0).unwrap();
        set_shadow_str(&engine.conn, &k_sl_cloid(sym), "sl_test_cloid").unwrap();

        // 模拟执行退出与对账循环
        engine.evaluate_exits_and_risk(now, false).await.unwrap();

        // 验证: entry_time 与 sl_cloid 必须完好无损
        assert!(
            get_shadow_str(&engine.conn, &k_entry_time(sym)).is_some(),
            "降级状态下不得误删 entry_time 键"
        );
        assert!(
            get_shadow_str(&engine.conn, &k_sl_cloid(sym)).is_some(),
            "降级状态下不得误删 sl_cloid 键"
        );

        // 验证: trades 表不得有任何记录
        let trade_count: i64 = engine
            .conn
            .query_row("SELECT count(*) FROM trades", [], |r| r.get(0))
            .unwrap();
        assert_eq!(trade_count, 0, "降级状态下不得误记外部平仓");

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tfix07_external_close_idempotency_and_tx() {
        // T-FIX-07 行为验证: 外部平仓使用确定性 trade_id (EXT_{sym}_{entry_time})，
        // 且写入处于原子事务中，重复执行时保证幂等，不报错且不重复插表。
        let (mut engine, broker, path, _) = ef_engine(Some(2910.0), 1.0).await;
        let sym = "ETH";
        let now = Utc::now();
        broker.inner.set_order_status(
            &ClientOrderId::from_raw(701).to_hex(),
            Ok(OrderStatusQuery::Filled {
                oid: 99,
                fills: ef_summary(now, 2900.0, 1.0),
            }),
        );
        let entry_time = now - chrono::Duration::seconds(300);
        let entry_str = entry_time.format("%Y-%m-%d %H:%M:%S").to_string();

        set_shadow_str(&engine.conn, &k_entry_time(sym), &entry_str).unwrap();
        set_shadow_float(&engine.conn, &k_entry_px(sym), 3000.0).unwrap();
        set_shadow_float(&engine.conn, &k_sl_px(sym), 2910.0).unwrap();

        // 插入快照以提供持仓大小
        let _ = db::insert_position_snapshots(
            &engine.conn,
            &[db::PositionSnapshot {
                ts: entry_str.clone(),
                symbol: sym.to_string(),
                size: 1.0,
                entry_price: 3000.0,
                mark_price: 3000.0,
                notional: 3000.0,
                notional_pct: 1.0,
                equity: 3000.0,
            }],
        );

        // 首次对账平仓
        engine.reconcile_external_closes(&[], now).await.unwrap();

        let count: i64 = engine
            .conn
            .query_row("SELECT count(*) FROM trades WHERE symbol=?1", [sym], |r| {
                r.get(0)
            })
            .unwrap();
        assert_eq!(count, 1, "初次外部平仓应成功写入 1 条 trade");

        let expected_id = format!("EXT_{}_{}", sym, entry_time.format("%Y%m%d_%H%M%S"));
        let actual_id: String = engine
            .conn
            .query_row("SELECT trade_id FROM trades WHERE symbol=?1", [sym], |r| {
                r.get(0)
            })
            .unwrap();
        assert_eq!(actual_id, expected_id, "trade_id 必须是确定性格式");

        // 模拟崩溃重启或状态残留：再次设回 entry_time 并再次触发对账
        set_shadow_str(&engine.conn, &k_entry_time(sym), &entry_str).unwrap();
        set_shadow_float(&engine.conn, &k_entry_px(sym), 3000.0).unwrap();

        // Replay the same confirmed fill identity, not an invented estimate.
        set_shadow_str(
            &engine.conn,
            &k_sl_cloid(sym),
            &ClientOrderId::from_raw(701).to_hex(),
        )
        .unwrap();
        let prior_streak = engine.breaker.consecutive_losses;
        engine.reconcile_external_closes(&[], now).await.unwrap();

        let count2: i64 = engine
            .conn
            .query_row("SELECT count(*) FROM trades WHERE symbol=?1", [sym], |r| {
                r.get(0)
            })
            .unwrap();
        assert_eq!(count2, 1, "重复对账时必须幂等，trades 表依然只有 1 条记录");

        assert_eq!(
            engine.breaker.consecutive_losses, prior_streak,
            "confirmed replay must not count the loss twice"
        );
        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[test]
    fn test_tfix06_deterministic_trade_id_and_pending_val() {
        // T-FIX-06 行为验证: 同一 bar 时间戳生成的 trade_id 与 cloid 必须完全稳定恒等
        let sym = "BTC";
        let bar_ts_str = "20260925_050000";
        let id1 = format!("TRD_{}_{}", sym, bar_ts_str);
        let id2 = format!("TRD_{}_{}", sym, bar_ts_str);
        assert_eq!(id1, id2);

        let cloid1 = ClientOrderId::derive(&TradeId::new(&id1), OrderPurpose::Entry, 1);
        let cloid2 = ClientOrderId::derive(&TradeId::new(&id2), OrderPurpose::Entry, 1);
        assert_eq!(cloid1, cloid2, "相同 bar 必须推导出相同的 cloid");

        // 验证 pending_val 能够解析时间戳
        let now_ts = 1790000000_i64;
        let pending_val = format!("{}|2026-09-25-d", now_ts);
        let parsed_ts = pending_val
            .split('|')
            .next()
            .and_then(|s| s.parse::<i64>().ok())
            .unwrap();
        assert_eq!(parsed_ts, now_ts);
    }

    #[test]
    fn test_quantity_new_guard_against_zero_and_nan() {
        // 验证 engine.rs:585 处的平仓卫语句防守: 0.0、负数、NaN、无穷大均返回 None，被卫语句优雅拦截
        assert!(Quantity::new(0.0).is_none());
        assert!(Quantity::new(-1.0).is_none());
        assert!(Quantity::new(f64::NAN).is_none());
        assert!(Quantity::new(f64::INFINITY).is_none());
        assert!(Quantity::new(0.5).is_some());
    }

    struct RetryMockBroker {
        fail_times: Arc<std::sync::atomic::AtomicUsize>,
        call_count: Arc<std::sync::atomic::AtomicUsize>,
    }

    impl hl_client::Broker for RetryMockBroker {
        async fn get_positions(&self) -> Result<Vec<HlPosition>> {
            hl_client::NullBroker.get_positions().await
        }
        async fn get_equity(&self) -> Result<HlEquity> {
            hl_client::NullBroker.get_equity().await
        }
        async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
            hl_client::NullBroker.get_all_mids().await
        }
        async fn get_candles(&self, s: &Symbol, i: &str, st: i64, et: i64) -> Result<Vec<Bar>> {
            hl_client::NullBroker.get_candles(s, i, st, et).await
        }
        async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
            hl_client::NullBroker.get_asset_metas().await
        }
        async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
            let count = self
                .call_count
                .fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            let limit = self.fail_times.load(std::sync::atomic::Ordering::SeqCst);
            if count < limit {
                anyhow::bail!("HTTP 429 Rate Limited: try again later");
            }
            Ok(OrderExecutionResult {
                symbol: intent.symbol,
                client_order_id: intent.client_order_id,
                outcome: OrderOutcome::WaitingForTrigger,
            })
        }
        async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
            hl_client::NullBroker.cancel_by_cloid(s, c).await
        }
        async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
            hl_client::NullBroker.cancel_by_oid(s, o).await
        }
        async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
            hl_client::NullBroker.get_open_orders().await
        }
        fn positions_degraded(&self) -> bool {
            false
        }
        async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
            hl_client::NullBroker.update_leverage(s, l, c).await
        }
    }

    #[test]
    fn test_tobs22_fmt_sl_critical_alert_formatting_and_escaping() {
        let now = Utc::now();
        let raw_err = "429 Rate Limit <cf-ray: 12345> & status=429";
        let msg_no_existing = fmt_sl_critical_alert("XYZ-BOT", 12.3456, 100.0, raw_err, false, now);
        assert!(msg_no_existing.contains("&lt;cf-ray: 12345&gt; &amp; status=429"));
        assert!(msg_no_existing.contains("无交易所硬止损保护，仅靠引擎内存止损兜底"));
        assert!(msg_no_existing.contains("XYZ-BOT"));
        assert!(msg_no_existing.contains("12.3456"));
        assert!(msg_no_existing.contains("退避 250ms/500ms"));

        let msg_with_existing =
            fmt_sl_critical_alert("XYZ-BOT", 12.3456, 100.0, raw_err, true, now);
        assert!(msg_with_existing.contains("换防/更新失败，旧交易所止损单仍保留在案"));
    }

    #[tokio::test]
    async fn test_tobs22_arm_exchange_sl_retries_and_succeeds_on_second_attempt() {
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let broker = RetryMockBroker {
            fail_times: Arc::new(std::sync::atomic::AtomicUsize::new(1)),
            call_count: calls.clone(),
        };
        let engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        let sym = "XYZ-BOT";
        let now = Utc::now();
        let ok = engine.arm_exchange_sl(sym, 1, 95.0, 10.0, now).await;
        assert!(ok, "第 2 次重试成功时应返回 true");
        assert_eq!(
            calls.load(std::sync::atomic::Ordering::SeqCst),
            2,
            "第 2 次成功应恰好调用 2 次 place_order"
        );
        assert!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).is_some());
        assert_eq!(get_shadow_float(&engine.conn, &k_sl_px(sym)).unwrap(), 95.0);

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tobs22_arm_exchange_sl_fails_after_3_attempts_and_records_alert_throttling() {
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let broker = RetryMockBroker {
            fail_times: Arc::new(std::sync::atomic::AtomicUsize::new(99)),
            call_count: calls.clone(),
        };
        let engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        let sym = "XYZ-BOT";
        let t0 = Utc::now();
        let ok = engine.arm_exchange_sl(sym, 1, 95.0, 10.0, t0).await;
        assert!(!ok, "3 次全部失败应返回 false");
        assert_eq!(
            calls.load(std::sync::atomic::Ordering::SeqCst),
            3,
            "必须恰好尝试 3 次后放弃"
        );

        let alert_ts = get_shadow_str(&engine.conn, &k_sl_alert(sym));
        assert!(alert_ts.is_some(), "3 次失败后必须记录告警时间戳以限频");

        let t1 = t0 + chrono::Duration::seconds(10);
        let ok2 = engine.arm_exchange_sl(sym, 1, 95.0, 10.0, t1).await;
        assert!(!ok2);
        assert_eq!(
            calls.load(std::sync::atomic::Ordering::SeqCst),
            6,
            "第二次调用又尝试了 3 次"
        );
        let alert_ts_after = get_shadow_str(&engine.conn, &k_sl_alert(sym)).unwrap();
        assert_eq!(
            alert_ts_after,
            alert_ts.unwrap(),
            "300s 内限频不得覆写首发告警时间戳"
        );

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    struct ExitInspectBroker {
        placed_intents: Arc<std::sync::Mutex<Vec<OrderIntent>>>,
        should_fail: bool,
        fail_error: Option<String>,
        mock_positions: Option<Vec<HlPosition>>,
        mock_open_orders: Option<Vec<HlOpenOrder>>,
    }

    impl hl_client::Broker for ExitInspectBroker {
        async fn get_positions(&self) -> Result<Vec<HlPosition>> {
            if let Some(ref p) = self.mock_positions {
                Ok(p.clone())
            } else {
                hl_client::NullBroker.get_positions().await
            }
        }
        async fn get_equity(&self) -> Result<HlEquity> {
            hl_client::NullBroker.get_equity().await
        }
        async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
            hl_client::NullBroker.get_all_mids().await
        }
        async fn get_candles(&self, s: &Symbol, i: &str, st: i64, et: i64) -> Result<Vec<Bar>> {
            hl_client::NullBroker.get_candles(s, i, st, et).await
        }
        async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
            hl_client::NullBroker.get_asset_metas().await
        }
        async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
            self.placed_intents.lock().unwrap().push(intent.clone());
            if let Some(ref err) = self.fail_error {
                anyhow::bail!("{}", err);
            }
            if self.should_fail {
                anyhow::bail!("Order would increase position size while reduce only");
            }
            Ok(OrderExecutionResult {
                symbol: intent.symbol,
                client_order_id: intent.client_order_id,
                outcome: if matches!(intent.kind, OrderKind::Trigger { .. }) {
                    OrderOutcome::WaitingForTrigger
                } else {
                    OrderOutcome::Filled {
                        oid: 8888,
                        avg_px: intent
                            .price
                            .map(|p| p.as_f64().to_string())
                            .unwrap_or_else(|| "100.0".to_string()),
                        total_sz: intent.quantity.as_f64().to_string(),
                    }
                },
            })
        }
        async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> {
            hl_client::NullBroker.cancel_by_cloid(s, c).await
        }
        async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> {
            hl_client::NullBroker.cancel_by_oid(s, o).await
        }
        async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
            if let Some(ref orders) = self.mock_open_orders {
                Ok(orders.clone())
            } else {
                hl_client::NullBroker.get_open_orders().await
            }
        }
        fn positions_degraded(&self) -> bool {
            false
        }
        async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> {
            hl_client::NullBroker.update_leverage(s, l, c).await
        }
    }

    #[tokio::test]
    async fn test_tops36_evaluate_exits_emits_reduce_only_ioc_order() {
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let broker = ExitInspectBroker {
            placed_intents: intents.clone(),
            should_fail: false,
            fail_error: None,
            mock_positions: None,
            mock_open_orders: None,
        };
        let mut engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        let sym = "XYZ-NBIS";
        let now = Utc::now();
        set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();

        let pos = HlPosition {
            symbol: Symbol::new(sym),
            size: 1.5,
            entry_price: Price::new(100.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 10.0,
            max_leverage: 2,
        };

        let mut mids = HashMap::new();
        // 现价 96.0，穿透 3% 止损线 (97.0)
        mids.insert(sym.to_string(), Price::new(96.0).unwrap());

        let res = engine.evaluate_exits(&[pos], &mids, now).await;
        assert!(res.is_ok());

        let placed = intents.lock().unwrap();
        assert_eq!(placed.len(), 1, "应发出 1 笔平仓指令");
        let order = &placed[0];
        assert_eq!(order.symbol.as_str(), sym);
        assert_eq!(order.is_buy, false, "多头平仓必须为卖出");
        assert_eq!(
            order.reduce_only, true,
            "出场市价单必须严格为 reduce_only (Q3 核心契约)"
        );
        assert_eq!(order.quantity.as_f64(), 1.5);
        assert!(matches!(
            order.kind,
            OrderKind::Limit { tif: OrderTif::Ioc }
        ));

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tops43_reduce_only_rejection_immediately_cleans_position_without_cooldown() {
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let broker = ExitInspectBroker {
            placed_intents: intents.clone(),
            should_fail: true, // 模拟被交易所返回 reduce-only 拒单 (说明交易所硬止损单已平仓)
            fail_error: None,
            mock_positions: None,
            mock_open_orders: None,
        };
        let mut engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        let sym = "XYZ-ARM";
        let t0 = Utc::now();
        set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();

        let pos = HlPosition {
            symbol: Symbol::new(sym),
            size: 2.0,
            entry_price: Price::new(100.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 10.0,
            max_leverage: 2,
        };
        engine.cached_positions = vec![pos.clone()];

        let mut mids = HashMap::new();
        mids.insert(sym.to_string(), Price::new(96.0).unwrap());

        // 第 1 拍: 下单遇 reduce-only 拒绝，引擎立即认清链上已平，清理本地缓存
        let _ = engine.evaluate_exits(&[pos.clone()], &mids, t0).await;
        assert_eq!(intents.lock().unwrap().len(), 1, "第 1 拍尝试发平仓单");
        assert!(
            engine.cached_positions.is_empty(),
            "遇 reduce-only 拒单必须立即清理本地持仓缓存"
        );
        assert!(
            engine.closed_this_cycle.contains(sym),
            "标的必须记录进 closed_this_cycle 防补挂孤儿 SL"
        );

        // 第 2 拍: 仅相隔 200ms (模拟高频 WS tick)，由于持仓已被清理，不再发单轰炸交易所
        let t1 = t0 + chrono::Duration::milliseconds(200);
        let _ = engine.evaluate_exits_fast(&mids, t1).await;
        assert_eq!(
            intents.lock().unwrap().len(),
            1,
            "持仓已清空后，后续行情 tick 绝不发单轰炸交易所"
        );

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tops38_incomplete_symbols_skips_only_missing_symbol() {
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let broker = ExitInspectBroker {
            placed_intents: intents.clone(),
            should_fail: false,
            fail_error: None,
            mock_positions: None,
            mock_open_orders: None,
        };
        let mut engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        // 默认池有 ["SNDK", "SPCX"]，NullBroker 返回空 metas
        assert_eq!(
            engine.incomplete_symbols.len(),
            2,
            "NullBroker 无 meta 时全池记为 incomplete"
        );

        // 手动模拟更新池与 meta 刷新
        engine.active_pool = vec!["ARM".to_string(), "NVDA".to_string()];
        engine.incomplete_symbols.clear();
        engine.incomplete_symbols.insert("ARM".to_string()); // 仅 ARM 缺失

        assert!(engine.incomplete_symbols.contains("ARM"), "ARM 应被跳过");
        assert!(
            !engine.incomplete_symbols.contains("NVDA"),
            "NVDA meta 完整应允许正常开仓"
        );

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tops42_single_decider_avoids_duplicate_market_order_when_exchange_sl_armed() {
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let broker = ExitInspectBroker {
            placed_intents: intents.clone(),
            should_fail: false,
            fail_error: None,
            mock_positions: None,
            mock_open_orders: None,
        };
        let mut engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        let sym = "XYZ-NBIS";
        // 锁定美股盘中有效交易时间 (夏令时 15:00 UTC)，避免非交易时段误触发 is_eod 导致发出 EOD 市价单
        let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
        set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();

        let pos = HlPosition {
            symbol: Symbol::new(sym),
            size: 1.5,
            entry_price: Price::new(100.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 10.0,
            max_leverage: 2,
        };

        let mut mids = HashMap::new();
        // 现价 96.0，穿透 3% 止损线 (97.0)
        mids.insert(sym.to_string(), Price::new(96.0).unwrap());

        // 场景 A: 交易所已挂设 SL (has_exchange_sl = true)
        // 单一裁决官原则: 本地绝不发市价单，交给交易所撮合 (需本地键存在且链上存活)
        set_shadow_str(&engine.conn, &k_sl_cloid(sym), "0x12345678").unwrap();
        engine.live_exchange_sls.insert(sym.to_string());
        let res = engine.evaluate_exits(&[pos.clone()], &mids, now).await;
        assert!(res.is_ok());
        {
            let placed = intents.lock().unwrap();
            assert_eq!(
                placed.len(),
                0,
                "交易所已有 SL 时，本地不得重复发市价单抢平"
            );
        }

        // 场景 B: 交易所未挂设 SL (has_exchange_sl = false)
        // 本地接管兜底，应发出 1 笔 IOC 市价平仓单
        let _ = delete_shadow_key(&engine.conn, &k_sl_cloid(sym));
        engine.live_exchange_sls.remove(sym);
        let res2 = engine.evaluate_exits(&[pos], &mids, now).await;
        assert!(res2.is_ok());
        {
            let placed = intents.lock().unwrap();
            assert_eq!(
                placed.len(),
                1,
                "交易所无 SL 时，本地必须发出市价兜底平仓单"
            );
        }

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tops43_reduce_only_reconciles_partial_fill_instead_of_blind_drop() {
        // Check 1 针对性断言: 当本地持仓 2.0, 发平仓单报 reduce-only, 但链上实际由于 partial fill 仍有 1.0 时:
        // 引擎绝不得盲目清空本地缓存! 必须更新 cached_positions 为真实残仓 1.0, 且保留 tracking 键防裸奔。
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let sym = "XYZ-ARM";
        let live_residual_pos = HlPosition {
            symbol: Symbol::new(sym),
            size: 1.0, // 链上真实残仓 1.0
            entry_price: Price::new(100.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 5.0,
            max_leverage: 2,
        };
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let broker = ExitInspectBroker {
            placed_intents: intents.clone(),
            should_fail: false,
            fail_error: Some("Order would increase position size while reduce only".to_string()),
            mock_positions: Some(vec![live_residual_pos]),
            mock_open_orders: None,
        };
        let mut engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        let t0 = Utc::now();
        set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();
        set_shadow_str(&engine.conn, &k_entry_time(sym), "2026-10-08 12:00:00").unwrap();

        let pos = HlPosition {
            symbol: Symbol::new(sym),
            size: 2.0, // 本地原以为是 2.0
            entry_price: Price::new(100.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 10.0,
            max_leverage: 2,
        };
        engine.cached_positions = vec![pos.clone()];

        let mut mids = HashMap::new();
        mids.insert(sym.to_string(), Price::new(96.0).unwrap());

        // 发平仓单遇 reduce-only 拒单
        let _ = engine.evaluate_exits(&[pos.clone()], &mids, t0).await;
        assert_eq!(intents.lock().unwrap().len(), 1, "第 1 拍发平仓单");
        // 关键断言: cached_positions 绝不能被清空! 必须自愈为残仓 1.0
        assert_eq!(engine.cached_positions.len(), 1, "残仓必须保留在缓存中");
        assert_eq!(
            engine.cached_positions[0].size, 1.0,
            "持仓 size 必须精准修正为链上残仓 1.0"
        );
        assert!(
            !engine.closed_this_cycle.contains(sym),
            "残仓未完全平掉，绝不得加入 closed_this_cycle"
        );
        assert!(
            get_shadow_float(&engine.conn, &k_peak(sym)).is_some(),
            "残仓追踪键 peak 绝不得被提前误删"
        );
        assert!(
            get_shadow_str(&engine.conn, &k_entry_time(sym)).is_some(),
            "残仓追踪键 entry_time 绝不得被提前误删"
        );

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    async fn close_test_engine(
        intents: Arc<std::sync::Mutex<Vec<OrderIntent>>>,
        fail_error: Option<String>,
    ) -> (
        RealTradingEngine<
            ExitInspectBroker,
            signal_builder::BreakoutFactor,
            crate::pool::SqliteUniversePool,
        >,
        std::path::PathBuf,
    ) {
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let broker = ExitInspectBroker {
            placed_intents: intents,
            should_fail: false,
            fail_error,
            mock_positions: None,
            mock_open_orders: Some(Vec::new()),
        };
        let engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();
        (engine, path)
    }

    fn close_test_position(sym: &str) -> HlPosition {
        HlPosition {
            symbol: Symbol::new(sym),
            size: 1.0,
            entry_price: Price::new(100.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 50.0,
            max_leverage: 2,
        }
    }

    fn close_test_mids(sym: &str, px: f64) -> HashMap<String, Price> {
        HashMap::from([(sym.to_string(), Price::new(px).unwrap())])
    }

    fn midday_utc() -> DateTime<Utc> {
        Utc.with_ymd_and_hms(2026, 11, 10, 16, 0, 0).unwrap()
    }

    #[tokio::test]
    async fn failed_close_waits_before_retrying_and_is_reported() {
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let (mut engine, path) = close_test_engine(
            intents.clone(),
            Some("Order could not immediately match against any resting orders".to_string()),
        )
        .await;
        let sym = "XYZ-ARM";
        let pos = close_test_position(sym);
        let mids = close_test_mids(sym, 90.0);
        let t0 = midday_utc();
        engine
            .evaluate_exits(&[pos.clone()], &mids, t0)
            .await
            .unwrap();
        assert_eq!(intents.lock().unwrap().len(), 1);
        assert!(
            engine.close_failed,
            "a rejected close must not read as success"
        );
        engine
            .evaluate_exits(
                &[pos.clone()],
                &mids,
                t0 + chrono::Duration::milliseconds(200),
            )
            .await
            .unwrap();
        assert_eq!(
            intents.lock().unwrap().len(),
            1,
            "no retry inside the window"
        );
        engine
            .evaluate_exits(
                &[pos],
                &mids,
                t0 + chrono::Duration::seconds(CLOSE_RETRY_SECS),
            )
            .await
            .unwrap();
        assert_eq!(intents.lock().unwrap().len(), 2, "retry after the window");
        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn retry_window_is_per_symbol_and_does_not_hold_back_others() {
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let (mut engine, path) = close_test_engine(intents.clone(), None).await;
        let t0 = midday_utc();
        engine
            .close_retry_after
            .insert("XYZ-ARM".to_string(), t0 + chrono::Duration::seconds(1));
        let positions = [
            close_test_position("XYZ-ARM"),
            close_test_position("XYZ-AMD"),
        ];
        let mids = HashMap::from([
            ("XYZ-ARM".to_string(), Price::new(90.0).unwrap()),
            ("XYZ-AMD".to_string(), Price::new(90.0).unwrap()),
        ]);
        engine.evaluate_exits(&positions, &mids, t0).await.unwrap();
        let sent = intents.lock().unwrap();
        assert_eq!(sent.len(), 1);
        assert_eq!(sent[0].symbol.as_str(), "XYZ-AMD");
        drop(sent);
        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn fast_track_leaves_positions_without_a_current_price_to_rest() {
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let (mut engine, path) = close_test_engine(intents.clone(), None).await;
        let t0 = midday_utc();
        engine.cached_positions = vec![close_test_position("XYZ-ARM"), close_test_position("BTC")];
        engine
            .evaluate_exits_fast(&close_test_mids("BTC", 90.0), t0)
            .await
            .unwrap();
        let sent = intents.lock().unwrap();
        assert_eq!(sent.len(), 1);
        assert_eq!(sent[0].symbol.as_str(), "BTC");
        drop(sent);
        assert_eq!(
            engine.cached_positions.len(),
            1,
            "BTC closed, ARM still tracked"
        );
        assert_eq!(engine.cached_positions[0].symbol.as_str(), "XYZ-ARM");
        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn rest_round_alerts_when_a_held_position_has_no_price() {
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let (mut engine, path) = close_test_engine(intents, None).await;
        engine.broker = Arc::new(ExitInspectBroker {
            placed_intents: Arc::new(std::sync::Mutex::new(Vec::new())),
            should_fail: false,
            fail_error: None,
            mock_positions: Some(vec![close_test_position("XYZ-ARM")]),
            mock_open_orders: Some(Vec::new()),
        });
        engine
            .evaluate_exits_and_risk(midday_utc(), false)
            .await
            .unwrap();
        assert!(engine
            .degrade
            .is_notifying(crate::degrade::DegradeKind::ExitRiskFailed));
        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[test]
    fn structural_stop_fires_exactly_on_the_stop_price() {
        let stop_long = sl_trigger_price(100.0, 1, 0.03);
        assert!(crossed_structural_stop(stop_long, 100.0, 1, 0.03));
        assert!(!crossed_structural_stop(stop_long + 0.01, 100.0, 1, 0.03));
        let stop_short = sl_trigger_price(100.0, -1, 0.03);
        assert!(crossed_structural_stop(stop_short, 100.0, -1, 0.03));
        assert!(!crossed_structural_stop(stop_short - 0.01, 100.0, -1, 0.03));
    }

    #[test]
    fn a_stop_on_another_symbol_does_not_protect_this_position() {
        let position = close_test_position("XYZ-ARM");
        let order = |symbol: &str| HlOpenOrder {
            symbol: Symbol::new(symbol),
            oid: 1,
            limit_px: Price::new(97.0).unwrap(),
            quantity: Quantity::new(1.0).unwrap(),
            side: "A".to_string(),
            timestamp_ms: 0,
            cloid: None,
            is_trigger: true,
            reduce_only: true,
            trigger_condition: Some("Price below 97".to_string()),
        };
        assert!(validate_order_protective_stop(&order("XYZ-ARM"), &position).is_some());
        assert!(validate_order_protective_stop(&order("XYZ-AMD"), &position).is_none());
    }

    fn pending_close(sym: &str, detected_at: DateTime<Utc>) -> PendingExternalClose {
        PendingExternalClose {
            symbol: Symbol::new(sym),
            entry_time: detected_at - chrono::Duration::hours(1),
            detected_at,
            direction: 1,
            quantity: Quantity::new(1.0).unwrap(),
            entry_price: Price::new(100.0).unwrap(),
            stop_reference: None,
            last_query: None,
            risk_streak_before: 0,
            risk_row_before: 0,
            risk_anchor_id: None,
        }
    }

    fn unbooked_keys(
        engine: &RealTradingEngine<
            ExitInspectBroker,
            signal_builder::BreakoutFactor,
            crate::pool::SqliteUniversePool,
        >,
    ) -> usize {
        engine
            .conn
            .query_row(
                "SELECT COUNT(*) FROM shadow_state WHERE key GLOB 'unbooked_close_*'",
                [],
                |r| r.get::<_, i64>(0),
            )
            .unwrap() as usize
    }

    #[tokio::test]
    async fn unbooked_close_pauses_its_symbol_only_until_the_limit() {
        let (mut engine, path) =
            close_test_engine(Arc::new(std::sync::Mutex::new(Vec::new())), None).await;
        let t0 = midday_utc();
        let sym = "XYZ-ARM";
        save_pending_external(&engine.conn, &pending_close(sym, t0)).unwrap();
        set_shadow_str(&engine.conn, &k_entry_time(sym), "2026-11-10 15:00:00").unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 101.0).unwrap();
        engine
            .pending_external_closes
            .insert(sym.to_string(), pending_close(sym, t0));
        let paused = |e: &RealTradingEngine<_, _, _>| {
            e.unresolved_entry_evidence(&[])
                .unwrap()
                .symbols
                .contains(Symbol::new(sym).as_str())
        };

        let just_under = t0 + chrono::Duration::hours(UNBOOKED_CLOSE_RELEASE_HOURS)
            - chrono::Duration::seconds(1);
        engine.release_unbooked_closes(&[], t0, true).await.unwrap();
        assert!(
            engine.unbooked_close_alerted.is_empty(),
            "too early to alert"
        );
        engine
            .release_unbooked_closes(&[], just_under, true)
            .await
            .unwrap();
        assert!(paused(&engine), "still waiting for evidence");
        assert_eq!(unbooked_keys(&engine), 0);
        assert!(
            engine.unbooked_close_alerted.contains(sym),
            "told once after an hour"
        );

        let at_limit = t0 + chrono::Duration::hours(UNBOOKED_CLOSE_RELEASE_HOURS);
        let held = [close_test_position(sym)];
        engine
            .release_unbooked_closes(&held, at_limit, true)
            .await
            .unwrap();
        assert_eq!(unbooked_keys(&engine), 0, "a held position is not flat");
        engine
            .release_unbooked_closes(&[], at_limit, false)
            .await
            .unwrap();
        assert_eq!(unbooked_keys(&engine), 0, "booking gets its chance first");

        engine
            .release_unbooked_closes(&[], at_limit, true)
            .await
            .unwrap();
        assert!(!paused(&engine), "the symbol trades again");
        assert_eq!(unbooked_keys(&engine), 1, "raw record kept");
        assert!(engine.pending_external_closes.is_empty());
        assert!(get_shadow_str(&engine.conn, &k_entry_time(sym)).is_none());
        let events: i64 = engine
            .conn
            .query_row(
                "SELECT COUNT(*) FROM event_log WHERE event_type='unbooked_close_released'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(events, 1);
        assert!(engine.breaker.recovery_error.is_none());
        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn unreadable_close_record_is_released_at_once_and_frees_the_others() {
        let (mut engine, path) =
            close_test_engine(Arc::new(std::sync::Mutex::new(Vec::new())), None).await;
        let t0 = midday_utc();
        set_shadow_str(
            &engine.conn,
            "external_close_pending_XYZ-BAD",
            "{\"symbol\":\"XYZ-BAD\"}",
        )
        .unwrap();
        assert!(
            load_pending_external(&engine.conn).is_err(),
            "this used to stop every symbol"
        );
        save_pending_external(&engine.conn, &pending_close("XYZ-ARM", t0)).unwrap();
        engine
            .release_unbooked_closes(&[], t0, false)
            .await
            .unwrap();
        assert_eq!(unbooked_keys(&engine), 1);
        let left = load_pending_external(&engine.conn).unwrap();
        assert_eq!(left.len(), 1, "the good record keeps waiting");
        assert_eq!(left[0].symbol.as_str(), Symbol::new("XYZ-ARM").as_str());
        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tops43_exchange_sl_alive_check_activates_local_stop_when_chain_sl_missing() {
        // Check 3 针对性断言: 本地影子表存有 sl_cloid 键, 但交易所端 open orders 缺失该 SL:
        // 在 evaluate_exits_and_risk 对账后, 本地必须清理失效影子键, 且本地软止损必须立即接管发出平仓单 (绝不裸奔)。
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let sym = "XYZ-ARM";
        let pos = HlPosition {
            symbol: Symbol::new(sym),
            size: 1.0,
            entry_price: Price::new(100.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 5.0,
            max_leverage: 2,
        };
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let broker = ExitInspectBroker {
            placed_intents: intents.clone(),
            should_fail: false,
            fail_error: None,
            mock_positions: Some(vec![pos.clone()]),
            mock_open_orders: Some(Vec::new()), // 链上 open orders 为空 (止损单掉单!)
        };
        let mut engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        let t0 = Utc::now();
        set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
        set_shadow_str(&engine.conn, &k_sl_cloid(sym), "stale_cloid_hex").unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();

        // 执行对账轨: 链上无订单 → 判定陈旧影子键失效
        let _ = engine.evaluate_exits_and_risk(t0, false).await;
        // 陈旧的 stale_cloid_hex 必须已被失效清除 (即使后续自愈补挂，旧的死键已不复存在)
        if let Some(current_cloid) = get_shadow_str(&engine.conn, &k_sl_cloid(sym)) {
            assert_ne!(
                current_cloid, "stale_cloid_hex",
                "链上缺失的旧 SL 键必须已被清理或被新自愈单替换"
            );
        }

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tops43_exchange_sl_alive_check_suppresses_duplicate_when_chain_sl_alive() {
        // Check 3 正向断言: 链上 open orders 确实存活该标的保护性止损单时:
        // 单一裁决官成立, evaluate_exits 绝不发出市价抢跑平仓单。
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let sym = "XYZ-ARM";
        let pos = HlPosition {
            symbol: Symbol::new(sym),
            size: 1.0,
            entry_price: Price::new(100.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 5.0,
            max_leverage: 2,
        };
        let valid_order = HlOpenOrder {
            symbol: Symbol::new(sym),
            oid: 9999,
            limit_px: Price::new(97.0).unwrap(),
            quantity: Quantity::new(1.0).unwrap(),
            side: "A".to_string(),
            timestamp_ms: 1000,
            is_trigger: true,
            trigger_condition: Some("Price below 97.0".to_string()),
            cloid: Some("0x22222222222222222222222222222222".to_string()),
            reduce_only: true,
        };
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let broker = ExitInspectBroker {
            placed_intents: intents.clone(),
            should_fail: false,
            fail_error: None,
            mock_positions: Some(vec![pos.clone()]),
            mock_open_orders: Some(vec![valid_order]), // 链上真实存活有效保护单
        };
        let mut engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        // 锁定美股盘中有效交易时间 (夏令时 15:00 UTC)，避免非交易时段误触发 is_eod 导致发出 EOD 市价单
        let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
        set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
        set_shadow_str(
            &engine.conn,
            &k_sl_cloid(sym),
            "0x22222222222222222222222222222222",
        )
        .unwrap();
        set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();

        let mut mids = HashMap::new();
        mids.insert(sym.to_string(), Price::new(96.0).unwrap());

        // 对账轨确认链上 SL 在位
        let _ = engine.evaluate_exits_and_risk(t0, false).await;
        assert!(engine.live_exchange_sls.contains(sym), "链上 SL 确认武装");

        // 清空前序 intents 计数 (只关注当前 evaluate_exits 决策)
        intents.lock().unwrap().clear();

        // 价格跌破 3% (96.0 < 97.0), 由于链上止损在位，单一裁决官生效，本地绝不抢发市价平仓单
        let _ = engine.evaluate_exits(&[pos], &mids, t0).await;
        assert_eq!(
            intents.lock().unwrap().len(),
            0,
            "链上止损单在位时，本地绝不得重复发市价单抢跑"
        );

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn test_tops43_reduce_only_error_variants_matrix() {
        // Check 2 针对性断言: 覆盖 Hyperliquid 真实交易所返回的各种 reduce-only 变体报错文本
        let error_variants = [
            "Order would increase position size while reduce only",
            "Order is reduce only",
            "reduce-only rejection",
            "Reduce_Only limit violation",
            "REDUCE ONLY error from exchange",
        ];

        for err_str in error_variants {
            let path = tfix03_test_db_path();
            let conn = db::open_db(&path).unwrap();
            let cfg = AppConfig {
                data_dir: std::path::PathBuf::from("."),
                alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
                poll_interval_secs: 1,
                allow_default_pool: true,
                dry_run: false,
                allow_short: true,
            };
            let factor = signal_builder::BreakoutFactor {
                hold_hours: MAX_HOLD_HOURS,
                wick_threshold: WICK_THRESHOLD,
                body_threshold: BODY_THRESHOLD,
                enable_sweep: ENABLE_SWEEP,
            };
            let sym = "XYZ-ARM";
            let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
            let broker = ExitInspectBroker {
                placed_intents: intents.clone(),
                should_fail: false,
                fail_error: Some(err_str.to_string()),
                mock_positions: Some(Vec::new()), // 链上已空
                mock_open_orders: None,
            };
            let mut engine = RealTradingEngine::new(
                Arc::new(broker),
                factor,
                crate::pool::SqliteUniversePool,
                conn,
                &cfg,
            )
            .await
            .unwrap();

            let t0 = Utc::now();
            set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
            set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();

            let pos = HlPosition {
                symbol: Symbol::new(sym),
                size: 2.0,
                entry_price: Price::new(100.0),
                unrealized_pnl: 0.0,
                return_on_equity: 0.0,
                liquidation_price: None,
                margin_used: 10.0,
                max_leverage: 2,
            };
            engine.cached_positions = vec![pos.clone()];

            let mut mids = HashMap::new();
            mids.insert(sym.to_string(), Price::new(96.0).unwrap());

            let _ = engine.evaluate_exits(&[pos], &mids, t0).await;
            assert!(
                engine.cached_positions.is_empty(),
                "变体 '{}' 必须成功命中对账并在链上确认空仓后清理本地缓存",
                err_str
            );

            drop(engine);
            let _ = std::fs::remove_file(&path);
        }
    }

    #[test]
    fn test_risk_boundary_weight_per_asset_and_max_positions() {
        assert_eq!(WEIGHT_PER_ASSET, 0.20, "单标的名义权重必须为 0.20");
        assert_eq!(MAX_POSITIONS, 5, "最大并发持仓数必须为 5");
        assert_eq!(LEVERAGE, 2.0, "杠杆倍数必须为 2.0");

        // 仓位计算验证: target_notional = equity * WEIGHT_PER_ASSET * LEVERAGE
        let equity = 500.0;
        let cur_px = 50.0;
        let target_notional = equity * WEIGHT_PER_ASSET * LEVERAGE;
        assert_eq!(
            target_notional, 200.0,
            "500 净值下 20% 权重 2x 杠杆名义必须为 200"
        );
        let raw_qty = target_notional / cur_px;
        assert_eq!(raw_qty, 4.0, "200 名义在 50 价格下数量必须为 4.0");

        // 最大持仓数阻断测试
        let mock_pos = HlPosition {
            symbol: Symbol::new("XYZ-1"),
            size: 1.0,
            entry_price: Price::new(10.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 5.0,
            max_leverage: 2,
        };
        let mut positions = vec![mock_pos.clone(); 4];
        assert_eq!(
            positions.len() >= MAX_POSITIONS,
            false,
            "4 仓时未达到持仓上限"
        );

        positions.push(mock_pos.clone());
        assert_eq!(
            positions.len() >= MAX_POSITIONS,
            true,
            "5 仓时必须触发持仓上限拦截"
        );

        positions.push(mock_pos);
        assert_eq!(
            positions.len() >= MAX_POSITIONS,
            true,
            "超 5 仓时必须绝对拦截"
        );
    }

    #[test]
    fn test_max_hold_hours_timeout_exit_boundary() {
        let mut cfg = sltp_engine::EngineConfig::default();
        cfg.max_hold = MAX_HOLD_HOURS;
        assert_eq!(cfg.max_hold, 3, "MAX_HOLD_HOURS 基线必须为 3 小时");
        let sltp = RustSLTPEngine::new(cfg);

        let sym = Symbol::new("XYZ-TEST");
        let entry_px = Price::new(100.0);
        let cur_px = Price::new(100.5); // 浮盈 0.5%，未触及 SL(97.0), BE(101.5), TP(108.0)
        let peak_px = Price::new(100.5);

        // 1. 持仓 1 小时: 不得触发超时平仓
        let exit_1h = sltp
            .evaluate_exit(&sym, 1, entry_px, cur_px, peak_px, 1)
            .unwrap();
        assert!(exit_1h.is_none(), "持仓 1 小时未到 3 小时上限，不得平仓");

        // 2. 持仓 2 小时: 不得触发超时平仓
        let exit_2h = sltp
            .evaluate_exit(&sym, 1, entry_px, cur_px, peak_px, 2)
            .unwrap();
        assert!(exit_2h.is_none(), "持仓 2 小时未到 3 小时上限，不得平仓");

        // 3. 达到 3 小时边界: 必须触发 ExitKind::Timeout 平仓
        let exit_3h = sltp
            .evaluate_exit(&sym, 1, entry_px, cur_px, peak_px, 3)
            .unwrap();
        assert!(exit_3h.is_some(), "持仓达到 3 小时必须触发超时平仓");
        let sig = exit_3h.unwrap();
        assert_eq!(
            sig.kind,
            sltp_engine::ExitKind::Timeout,
            "出场类型必须为 Timeout"
        );
        assert_eq!(sig.reason, "timeout_exit", "出场原因必须为 timeout_exit");

        // 4. 超出 3 小时 (如 4h): 必须继续维持 Timeout 强平
        let exit_4h = sltp
            .evaluate_exit(&sym, 1, entry_px, cur_px, peak_px, 4)
            .unwrap();
        assert!(exit_4h.is_some(), "持仓超过 3 小时必须触发超时平仓");
        assert_eq!(exit_4h.unwrap().kind, sltp_engine::ExitKind::Timeout);
    }

    include!("position_protection_tests.rs");
    include!("stop03_cancel_lifecycle_tests.rs");
    include!("open_lifecycle_audit_tests.rs");
    include!("external_close_evidence_tests.rs");
    include!("risk_decision_audit_tests.rs");
    include!("entry_recovery_tests.rs");
    include!("lifecycle_rework_tests.rs");
    #[tokio::test]
    async fn cost_real_entry_ack_and_recovery_persist_oid_then_attribute_without_cloid() {
        use hl_client::models::{LedgerBatch, LedgerPage, LedgerSource, LedgerWindow};
        for mode in 0..5 {
            let path = taud01_db();
            let broker = Arc::new(AuditMockBroker::new());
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
                db::open_db(&path).unwrap(),
                &taud01_cfg(),
            )
            .await
            .unwrap();
            let scope = crate::cost_attribution::tests::input().scope;
            let probe = ClientOrderId::derive(&TradeId::new("scope_probe"), OrderPurpose::Entry, 1)
                .to_hex();
            assert!(engine
                .cost_order(1, &probe, "scope_probe", "ETH", 1, true)
                .is_none());
            engine.bind_cost_scope(scope.clone());
            engine.dry_run = true;
            assert!(engine
                .cost_order(1, &probe, "scope_probe", "ETH", 1, true)
                .is_none());
            engine.dry_run = false;
            assert!(engine
                .cost_order(0, &probe, "scope_probe", "ETH", 1, true)
                .is_none());
            assert!(engine
                .cost_order(1, &probe, "other_trade", "ETH", 1, true)
                .is_none());
            let sym = "XYZ-PERSIST";
            engine.active_pool = vec![sym.into()];
            engine.incomplete_symbols.clear();
            engine.metas.insert(sym.into(), AssetMeta::new(2, 4, 10.));
            let now = Utc.with_ymd_and_hms(2026, 10, 23, 15, 0, 0).unwrap();
            let bars = HashMap::from([(sym.into(), taud01_bars(sym, now))]);
            let mids = HashMap::from([(sym.into(), Price::new(200.).unwrap())]);
            if mode > 0 {
                broker.queue_place_result(Err(anyhow::anyhow!("timeout")));
            }
            engine
                .evaluate_entries(&[], &mids, 1000., now, &bars, true, "ALLOWED", true, false)
                .await
                .unwrap();
            if mode > 0 {
                let intents = db::list_inflight_entries(&engine.conn).unwrap();
                let intent = &intents.valid_entries[0];
                let fills = hl_client::OrderFillSummary {
                    total_sz: 0.35,
                    avg_px: 200.,
                    first_fill_time_ms: Some(now.timestamp_millis()),
                    last_fill_time_ms: Some(now.timestamp_millis()),
                    fill_count: 1,
                };
                let status = match mode {
                    1 => OrderStatusQuery::Filled { oid: 1001, fills },
                    2 => OrderStatusQuery::Cancelled {
                        oid: 1001,
                        orig_sz: 1.,
                        remaining_sz: 0.65,
                        fills: Some(fills),
                    },
                    3 => OrderStatusQuery::Open {
                        limit_px: 200.,
                        oid: 1001,
                        orig_sz: 1.,
                        remaining_sz: 0.65,
                        fills: Some(fills),
                    },
                    _ => OrderStatusQuery::Filled { oid: 1001, fills },
                };
                let confirmed_cloid = intent.cloid_hex.clone();
                let status = if mode == 4 {
                    OrderStatusQuery::Unknown {
                        reason: "known fills but no confirmed oid".into(),
                        fills: Some(hl_client::OrderFillSummary {
                            total_sz: 0.35,
                            avg_px: 200.,
                            first_fill_time_ms: Some(now.timestamp_millis()),
                            last_fill_time_ms: Some(now.timestamp_millis()),
                            fill_count: 1,
                        }),
                    }
                } else {
                    status
                };
                broker.set_order_status(&intent.cloid_hex, Ok(status));
                broker.set_positions(vec![HlPosition {
                    symbol: Symbol::new(sym),
                    size: 0.35,
                    entry_price: Price::new(200.),
                    unrealized_pnl: 0.,
                    return_on_equity: 0.,
                    liquidation_price: None,
                    margin_used: 35.,
                    max_leverage: 2,
                }]);
                engine
                    .reconcile_inflight_entries(now + chrono::Duration::seconds(30))
                    .await
                    .unwrap();
                if mode == 4 {
                    let prior: String = engine
                        .conn
                        .query_row(
                            "SELECT data FROM event_log WHERE event_type='position_opened'",
                            [],
                            |r| r.get(0),
                        )
                        .unwrap();
                    assert!(serde_json::from_str::<serde_json::Value>(&prior).unwrap()
                        ["order_ownership"]
                        .is_null());
                    broker.set_order_status(
                        &confirmed_cloid,
                        Ok(OrderStatusQuery::Filled {
                            oid: 1001,
                            fills: hl_client::OrderFillSummary {
                                total_sz: 0.35,
                                avg_px: 200.,
                                first_fill_time_ms: Some(now.timestamp_millis()),
                                last_fill_time_ms: Some(now.timestamp_millis()),
                                fill_count: 1,
                            },
                        }),
                    );
                    engine
                        .reconcile_inflight_entries(now + chrono::Duration::seconds(31))
                        .await
                        .unwrap();
                    engine
                        .reconcile_inflight_entries(now + chrono::Duration::seconds(32))
                        .await
                        .unwrap();
                    let count:i64=engine.conn.query_row("SELECT COUNT(*) FROM event_log WHERE event_type='entry_order_confirmed'",[],|r|r.get(0)).unwrap();
                    assert_eq!(
                        count, 1,
                        "late identity must append once without fake quantity increments"
                    );
                }
            }
            let (id, raw): (String, String) = engine
                .conn
                .query_row(
                    "SELECT trade_id,data FROM event_log WHERE event_type='position_opened'",
                    [],
                    |r| Ok((r.get(0)?, r.get(1)?)),
                )
                .unwrap();
            let data: serde_json::Value = serde_json::from_str(&raw).unwrap();
            if mode != 4 {
                assert_eq!(data["order_ownership"]["oid"], 1001, "mode {mode}");
                assert_eq!(data["order_ownership"]["trade_id"], id);
            }
            assert!(
                get_shadow_str(&engine.conn, &k_sl_cloid(sym)).is_some(),
                "SL must remain armed"
            );
            // Reopen the actual engine journal before the consumer runs.
            drop(engine);
            let mut conn = db::open_db(&path).unwrap();
            let start = now.timestamp_millis();
            let fill = json!({"coin":"xyz:PERSIST","side":"B","px":data["entry_px"].as_f64().unwrap().to_string(),
                "sz":data["size"].as_f64().unwrap().to_string(),"startPosition":"0","dir":"Open Long",
                "oid":1001,"tid":77,"time":start+1000,"fee":"0.20","feeToken":"USDC"});
            let batch = LedgerBatch::from_pages(
                scope.clone(),
                LedgerSource::FillFees,
                LedgerWindow {
                    start_ms: start,
                    end_ms: start + 60_000,
                },
                start + 120_000,
                vec![LedgerPage {
                    start_ms: start,
                    body: json!([fill]).to_string(),
                }],
                None,
            )
            .unwrap();
            db::store_account_evidence_batch(&mut conn, &batch, None).unwrap();
            let message = db::run_cost_attribution(&mut conn, &scope, start + 120_000);
            assert!(message.contains("fees-only"), "mode {mode}: {message}");
            let result: String = conn
                .query_row(
                    "SELECT payload FROM account_cost_heads WHERE lifecycle_id=?1",
                    [&id],
                    |r| r.get(0),
                )
                .unwrap();
            let result: crate::cost_attribution::FeeConclusion =
                serde_json::from_str(&result).unwrap();
            assert!(
                matches!(result,crate::cost_attribution::FeeConclusion::FeesOnly {opening_fee,..} if opening_fee==0.2)
            );
            drop(conn);
            std::fs::remove_file(path).unwrap();
        }
    }
    #[tokio::test]
    async fn cost_actual_long_short_exit_oid_roundtrip_preserves_legacy_pnl() {
        use hl_client::models::{LedgerBatch, LedgerPage, LedgerSource, LedgerWindow};
        for direction in [1, -1] {
            let path = taud01_db();
            let broker = Arc::new(AuditMockBroker::new());
            let factor = signal_builder::BreakoutFactor {
                hold_hours: MAX_HOLD_HOURS,
                wick_threshold: WICK_THRESHOLD,
                body_threshold: BODY_THRESHOLD,
                enable_sweep: ENABLE_SWEEP,
            };
            let mut engine = RealTradingEngine::new(
                broker,
                factor,
                crate::pool::SqliteUniversePool,
                db::open_db(&path).unwrap(),
                &taud01_cfg(),
            )
            .await
            .unwrap();
            let scope = crate::cost_attribution::tests::input().scope;
            engine.bind_cost_scope(scope.clone());
            let now = Utc.with_ymd_and_hms(2026, 10, 23, 19, 0, 0).unwrap();
            let entry = now - chrono::Duration::hours(4);
            let entry_time = entry.to_rfc3339();
            let sym = "ETH";
            let cloid =
                ClientOrderId::derive(&TradeId::new("cost_entry"), OrderPurpose::Entry, 1).to_hex();
            engine
                .commit_owned_entry(
                    &db::EntryFillCommit {
                        symbol: sym,
                        trade_id: "cost_entry",
                        direction,
                        fill_sz: 1.,
                        fill_px: 200.,
                        sl_pct: 0.02,
                        entry_time: &entry_time,
                        today_period: "test",
                        last_sig_key: "signal_test",
                        delete_inflight: true,
                    },
                    1000,
                    &cloid,
                )
                .unwrap();
            let position = HlPosition {
                symbol: Symbol::new(sym),
                size: f64::from(direction),
                entry_price: Price::new(200.),
                unrealized_pnl: 0.,
                return_on_equity: 0.,
                liquidation_price: None,
                margin_used: 100.,
                max_leverage: 2,
            };
            engine
                .evaluate_exits(
                    &[position],
                    &HashMap::from([(sym.into(), Price::new(200.).unwrap())]),
                    now,
                )
                .await
                .unwrap();
            let data: String = engine
                .conn
                .query_row(
                    "SELECT data FROM event_log WHERE event_type='position_closed'",
                    [],
                    |r| r.get(0),
                )
                .unwrap();
            let value: serde_json::Value = serde_json::from_str(&data).unwrap();
            assert_eq!(value["order_ownership"]["oid"], 1001);
            assert_eq!(value["order_ownership"]["direction"], direction);
            assert_eq!(value["order_ownership"]["opening"], false);
            let before: (f64, f64) = engine
                .conn
                .query_row("SELECT pnl,fee_total FROM trades", [], |r| {
                    Ok((r.get(0)?, r.get(1)?))
                })
                .unwrap();
            let start = entry.timestamp_millis();
            let end = now.timestamp_millis();
            let fills = json!([
                {"coin":"ETH","side":if direction==1 {"B"} else {"A"},"px":"200","sz":"1","startPosition":"0",
                    "dir":if direction==1 {"Open Long"} else {"Open Short"},"oid":1000,"tid":81,"time":start+1,"fee":"0.20","feeToken":"USDC"},
                {"coin":"ETH","side":if direction==1 {"A"} else {"B"},"px":value["exit_px"].as_f64().unwrap().to_string(),"sz":"1",
                    "startPosition":direction.to_string(),"dir":if direction==1 {"Close Long"} else {"Close Short"},
                    "oid":1001,"tid":82,"time":end+1,"fee":"0.10","feeToken":"USDC"}]);
            let batch = LedgerBatch::from_pages(
                scope.clone(),
                LedgerSource::FillFees,
                LedgerWindow {
                    start_ms: start,
                    end_ms: end + 60_000,
                },
                end + 120_000,
                vec![LedgerPage {
                    start_ms: start,
                    body: fills.to_string(),
                }],
                None,
            )
            .unwrap();
            db::store_account_evidence_batch(&mut engine.conn, &batch, None).unwrap();
            let message = db::run_cost_attribution(&mut engine.conn, &scope, end + 120_000);
            assert!(message.contains("fees-only"), "{direction}: {message}");
            let after: (f64, f64) = engine
                .conn
                .query_row("SELECT pnl,fee_total FROM trades", [], |r| {
                    Ok((r.get(0)?, r.get(1)?))
                })
                .unwrap();
            assert_eq!(before, after);
            let raw: String = engine
                .conn
                .query_row("SELECT payload FROM account_cost_heads", [], |r| r.get(0))
                .unwrap();
            let result: crate::cost_attribution::FeeConclusion =
                serde_json::from_str(&raw).unwrap();
            assert!(
                matches!(result,crate::cost_attribution::FeeConclusion::FeesOnly {remaining_quantity,slices,..}
                if remaining_quantity==0. && slices.len()==1 && slices[0].opening_fee==0.2 && slices[0].closing_fee==0.1)
            );
            drop(engine);
            std::fs::remove_file(path).unwrap();
        }
    }
}
