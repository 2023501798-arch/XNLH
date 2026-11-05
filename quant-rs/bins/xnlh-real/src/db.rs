use anyhow::Result;
use chrono::{DateTime, Timelike, Utc};
use quant_core::ClientOrderId;
use rusqlite::{params, Connection};
use serde::{Deserialize, Serialize};

use crate::ts_eprintln;

/// 所有 Rust 侧 SQLite 连接的 busy_timeout (毫秒)。
///
/// 为什么需要: rusqlite 默认 0 —— 遇锁**立即**返回 `SQLITE_BUSY` 而非等待。
/// 生产上 Python (`run_daily` 周二全宇宙保鲜) 与 Rust (`xnlh-real` 整点写池内
/// 5 标的) 会同时写 `alpha_os.db`; 默认值下 Rust 侧写入会直接失败, 而多数调用点
/// 用 `let _ =` 静默吞掉 → 表现为"记录悄悄少了"。
///
/// 为什么是 3000ms 而不是更长: 写库与下单/止损在同一线程, 阻塞会拖慢风控响应。
/// 3 秒足以覆盖 WAL 模式下的常规写冲突, 又不至于让风控循环明显停顿。
/// 真要长期持锁的是 Python 周二写入事务, 那个应由 T-DB-01 的分批缩短解决。
pub const BUSY_TIMEOUT_MS: u32 = 5000;

/// 给连接设置统一 busy_timeout (供 open_db 与 open_with_flags 等路径复用)。
pub fn open_with_busy_timeout(conn: Connection) -> Result<Connection> {
    conn.busy_timeout(std::time::Duration::from_millis(BUSY_TIMEOUT_MS as u64))?;
    Ok(conn)
}

/// 打开数据库并应用统一的 busy_timeout, 然后建表 (幂等)。
///
/// **新代码一律走这个函数**, 不要直接用 `Connection::open` ——
/// 否则又会漏掉 busy_timeout 设置。
pub fn open_db(path: &std::path::Path) -> Result<Connection> {
    let conn = open_with_busy_timeout(Connection::open(path)?)?;
    conn.execute_batch(
        "PRAGMA journal_mode=WAL;
         PRAGMA synchronous=NORMAL;
         CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT);
         CREATE TABLE IF NOT EXISTS pool_symbols (symbol TEXT PRIMARY KEY, config TEXT, updated_at TEXT);
         CREATE TABLE IF NOT EXISTS trades (
             ts TEXT, trade_id TEXT, symbol TEXT, direction TEXT, alpha_name TEXT,
             entry_price REAL, exit_price REAL, entry_time TEXT, exit_time TEXT, exit_type TEXT,
             pnl REAL, pnl_pct REAL, fee_total REAL, score REAL, confidence REAL,
             reason TEXT, signal_period TEXT, funding_paid REAL DEFAULT 0, signal_open_price REAL DEFAULT 0
         );
         CREATE UNIQUE INDEX IF NOT EXISTS idx_trades_trade_id ON trades(trade_id);
         CREATE TABLE IF NOT EXISTS equity (
             ts TEXT, equity REAL, capital REAL, positions INTEGER, PRIMARY KEY (ts)
         );
         CREATE TABLE IF NOT EXISTS position_snapshots (
             id INTEGER PRIMARY KEY AUTOINCREMENT,
             ts TEXT NOT NULL,
             symbol TEXT NOT NULL,
             size REAL NOT NULL,
             entry_price REAL NOT NULL,
             mark_price REAL NOT NULL,
             notional REAL NOT NULL,
             notional_pct REAL NOT NULL,
             equity REAL NOT NULL
         );
         CREATE INDEX IF NOT EXISTS idx_ps_ts ON position_snapshots(ts);
        -- event_log: 必须与 Python 权威定义 (quant/scripts/init_trading_db.py) 同构。
        -- 此前本表缺 timestamp 列, 而 insert_event 一直 INSERT 到 timestamp,
        -- 导致任何由本引擎初始化的库(本地/重建/dry-run)每次写入都因无此列而失败,
        -- 且调用方全是 let _ = 静默吞掉, 表现为事件表恒空。仅云端 Python 时代
        -- 建的库(有 timestamp)能写, 造成引擎开始写 event_log 在云端以外不成立。
        -- 注意: 本字符串内不得出现英文双引号, 否则会提前终止 Rust 字符串字面量。
        CREATE TABLE IF NOT EXISTS event_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            event_type TEXT,
            symbol TEXT,
            trade_id TEXT,
            data TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS event_log_archive (
            id INTEGER,
            timestamp TEXT,
            event_type TEXT,
            symbol TEXT,
            trade_id TEXT,
            data TEXT,
            created_at TEXT
        );
         CREATE TABLE IF NOT EXISTS signals (
             ts TEXT, symbol TEXT, direction TEXT,
             score REAL, confidence REAL, reason TEXT,
             alpha_name TEXT, status TEXT DEFAULT 'SIGNAL'
         );
         CREATE TABLE IF NOT EXISTS signal_context (
             ts TEXT, symbol TEXT, bar_ts TEXT,
             o REAL, h REAL, l REAL, c REAL, v REAL,
             mid REAL, equity REAL, gate TEXT, pool TEXT
         );",
    )?;
    Ok(conn)
}

/// Evidence-only storage is opt-in: open_db and the trading loop do not create/use these tables.
/// Kept together with its CAS checkpoint so a failed commit cannot claim a completed query.
#[allow(dead_code)] // First-batch API, intentionally not activated by the trading loop.
fn create_account_evidence_tables(conn: &Connection) -> Result<()> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS account_evidence_batches (
            scope TEXT NOT NULL, source TEXT NOT NULL, digest TEXT NOT NULL,
            payload TEXT NOT NULL, receipt TEXT NOT NULL, collected_at TEXT NOT NULL,
            PRIMARY KEY(scope, source, digest)
        );
        CREATE TABLE IF NOT EXISTS account_evidence_events (
            scope TEXT NOT NULL, source TEXT NOT NULL, event_id TEXT NOT NULL,
            event_time_ms INTEGER NOT NULL, payload TEXT NOT NULL, first_batch TEXT NOT NULL,
            PRIMARY KEY(scope, source, event_id)
        );
        CREATE TABLE IF NOT EXISTS account_evidence_checkpoints (
            scope TEXT NOT NULL, source TEXT NOT NULL, revision INTEGER NOT NULL,
            anchor_start_ms INTEGER NOT NULL, query_end_ms INTEGER,
            needs_revalidation INTEGER NOT NULL,
            PRIMARY KEY(scope, source)
        );",
    )?;
    Ok(())
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct AccountEvidenceCheckpoint {
    pub revision: u64,
    pub anchor_start_ms: i64,
    /// Finite queried window only, not proof of historical completeness or settlement finality.
    pub query_end_ms: Option<i64>,
    pub needs_revalidation: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct AccountEvidenceReceipt {
    pub revision: u64,
    pub inserted_events: usize,
    pub conflicting_ids: Vec<String>,
    pub cursor_advanced: bool,
    pub cursor_blocked_reason: Option<String>,
}

#[allow(dead_code)]
pub fn load_account_evidence_checkpoint(
    conn: &Connection,
    scope: &hl_client::models::LedgerScope,
    source: hl_client::models::LedgerSource,
) -> Result<Option<AccountEvidenceCheckpoint>> {
    use rusqlite::OptionalExtension;
    scope.validate()?;
    let exists: bool = conn.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='account_evidence_checkpoints')",
        [], |r| r.get(0),
    )?;
    if !exists {
        return Ok(None);
    }
    let key = serde_json::to_string(scope)?;
    let row: Option<(i64,i64,Option<i64>,bool)> = conn.query_row(
        "SELECT revision, anchor_start_ms, query_end_ms, needs_revalidation FROM account_evidence_checkpoints WHERE scope=?1 AND source=?2",
        params![key,source.endpoint_type()], |r| Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?)),
    ).optional()?;
    row.map(
        |(revision, anchor_start_ms, query_end_ms, needs_revalidation)| {
            anyhow::ensure!(
                revision > 0
                    && anchor_start_ms >= 0
                    && anchor_start_ms <= Utc::now().timestamp_millis()
                    && query_end_ms.is_none_or(
                        |end| end >= anchor_start_ms && end <= Utc::now().timestamp_millis()
                    ),
                "corrupt account evidence checkpoint"
            );
            Ok(AccountEvidenceCheckpoint {
                revision: revision as u64,
                anchor_start_ms,
                query_end_ms,
                needs_revalidation,
            })
        },
    )
    .transpose()
}

/// No trade/peak/capital/kill/entry keys are touched. Caller must explicitly own a write connection.
#[allow(dead_code)]
pub fn store_account_evidence_batch(
    conn: &mut Connection,
    batch: &hl_client::models::LedgerBatch,
    expected_revision: Option<u64>,
) -> Result<AccountEvidenceReceipt> {
    let prepared = prepare_account_evidence(batch)?;
    let tx = conn.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let receipt = store_account_evidence_in_tx(&tx, batch, expected_revision, &prepared)?;
    tx.commit()?;
    Ok(receipt)
}

struct PreparedAccountEvidence {
    scope: String,
    payload: String,
    digest: String,
    events: Vec<(String, i64, String)>,
}
fn prepare_account_evidence(
    batch: &hl_client::models::LedgerBatch,
) -> Result<PreparedAccountEvidence> {
    use sha2::{Digest, Sha256};
    batch.validate()?;
    anyhow::ensure!(
        batch.collected_at_ms <= Utc::now().timestamp_millis(),
        "future collection time"
    );
    let scope = serde_json::to_string(&batch.scope)?;
    let payload = serde_json::to_string(batch)?;
    let digest = format!("{:x}", Sha256::digest(payload.as_bytes()));
    let events = batch
        .records
        .iter()
        .filter_map(|r| r.event_id.as_ref().map(|id| (id, r)))
        .map(|(id, r)| Ok((id.clone(), r.time_ms, serde_json::to_string(r)?)))
        .collect::<Result<Vec<_>>>()?;
    Ok(PreparedAccountEvidence {
        scope,
        payload,
        digest,
        events,
    })
}
fn store_account_evidence_in_tx(
    tx: &Connection,
    batch: &hl_client::models::LedgerBatch,
    expected_revision: Option<u64>,
    prepared: &PreparedAccountEvidence,
) -> Result<AccountEvidenceReceipt> {
    use rusqlite::OptionalExtension;
    let scope = &prepared.scope;
    let source = batch.source.endpoint_type();
    let payload = &prepared.payload;
    let digest = &prepared.digest;
    create_account_evidence_tables(tx)?;
    let previous: Option<(String,String)> = tx.query_row(
        "SELECT payload,receipt FROM account_evidence_batches WHERE scope=?1 AND source=?2 AND digest=?3",
        params![scope,source,digest], |r| Ok((r.get(0)?,r.get(1)?)),
    ).optional()?;
    if let Some((original, receipt)) = previous {
        anyhow::ensure!(original == *payload, "account evidence digest conflict");
        return Ok(serde_json::from_str(&receipt)?);
    }
    let checkpoint = load_account_evidence_checkpoint(tx, &batch.scope, batch.source)?;
    anyhow::ensure!(
        checkpoint.as_ref().map(|c| c.revision) == expected_revision,
        "stale account evidence checkpoint: expected {expected_revision:?}"
    );
    let revision = expected_revision
        .unwrap_or(0)
        .checked_add(1)
        .filter(|v| *v <= i64::MAX as u64)
        .ok_or_else(|| anyhow::anyhow!("ledger revision overflow"))?;
    let mut inserted_events = 0;
    let mut conflicting_ids = Vec::new();
    for (id, time_ms, event) in &prepared.events {
        let prior: Option<String> = tx.query_row(
            "SELECT payload FROM account_evidence_events WHERE scope=?1 AND source=?2 AND event_id=?3",
            params![scope,source,id], |r|r.get(0),
        ).optional()?;
        match prior {
            Some(original) if original != *event => conflicting_ids.push(id.clone()),
            Some(_) => {}
            None => {
                tx.execute("INSERT INTO account_evidence_events (scope,source,event_id,event_time_ms,payload,first_batch) VALUES (?1,?2,?3,?4,?5,?6)",
                    params![scope,source,id,time_ms,event,digest])?;
                inserted_events += 1;
            }
        }
    }
    // A later empty/truncated response cannot erase an execution already seen in this window.
    if batch.cursor_eligible() && conflicting_ids.is_empty() {
        let ids: std::collections::HashSet<&str> = batch
            .records
            .iter()
            .filter_map(|record| record.event_id.as_deref())
            .collect();
        let mut stmt = tx.prepare("SELECT event_id FROM account_evidence_events WHERE scope=?1 AND source=?2 AND event_time_ms>=?3 AND event_time_ms<=?4 ORDER BY event_id")?;
        let known = stmt.query_map(
            params![scope, source, batch.window.start_ms, batch.window.end_ms],
            |row| row.get::<_, String>(0),
        )?;
        for id in known {
            let id = id?;
            if !ids.contains(id.as_str()) {
                conflicting_ids.push(id);
            }
        }
    }
    let anchor_start_ms = checkpoint
        .as_ref()
        .map_or(batch.window.start_ms, |c| c.anchor_start_ms);
    let old_end = checkpoint.as_ref().and_then(|c| c.query_end_ms);
    let boundary = old_end.unwrap_or(anchor_start_ms);
    let connected = batch.window.start_ms <= boundary && batch.window.end_ms >= boundary;
    let was_unverified = checkpoint.as_ref().is_some_and(|c| c.needs_revalidation);
    let covers_prior_window = batch.window.start_ms <= anchor_start_ms
        && old_end.is_none_or(|end| batch.window.end_ms >= end);
    let cursor_blocked_reason = if !batch.cursor_eligible() {
        Some(format!(
            "unverified window: {:?}; issues={:?}",
            batch.traversal, batch.issues
        ))
    } else if !conflicting_ids.is_empty() {
        Some("stable event conflict or previously observed execution missing".into())
    } else if !connected {
        Some("query gap or historical-only window; checkpoint not advanced".into())
    } else if was_unverified && !covers_prior_window {
        Some("prior query coverage requires revalidation from its anchor".into())
    } else {
        None
    };
    let new_end = if cursor_blocked_reason.is_none() {
        Some(batch.window.end_ms)
    } else {
        old_end
    };
    // Preserve the old high-water mark as history, but never expose it as currently verified
    // after overlapping damaged/contradictory evidence. A narrow later window cannot wash it clean.
    let damages_prior = old_end
        .is_some_and(|end| batch.window.start_ms <= end && batch.window.end_ms >= anchor_start_ms)
        && (!batch.cursor_eligible() || !conflicting_ids.is_empty());
    let needs_revalidation = if cursor_blocked_reason.is_none() {
        false
    } else {
        was_unverified || damages_prior
    };
    let receipt = AccountEvidenceReceipt {
        revision,
        inserted_events,
        conflicting_ids,
        cursor_advanced: new_end != old_end,
        cursor_blocked_reason,
    };
    let collected_at = DateTime::from_timestamp_millis(batch.collected_at_ms)
        .ok_or_else(|| anyhow::anyhow!("invalid collection time"))?
        .format("%Y-%m-%d %H:%M:%S")
        .to_string();
    tx.execute("INSERT INTO account_evidence_batches (scope,source,digest,payload,receipt,collected_at) VALUES (?1,?2,?3,?4,?5,?6)",
        params![scope,source,digest,payload,serde_json::to_string(&receipt)?,collected_at])?;
    if let Some(expected) = expected_revision {
        let changed=tx.execute("UPDATE account_evidence_checkpoints SET revision=?1,query_end_ms=?2,needs_revalidation=?6 WHERE scope=?3 AND source=?4 AND revision=?5",
            params![revision as i64,new_end,scope,source,expected as i64,needs_revalidation])?;
        anyhow::ensure!(
            changed == 1,
            "concurrent account evidence checkpoint changed"
        );
    } else {
        tx.execute("INSERT INTO account_evidence_checkpoints (scope,source,revision,anchor_start_ms,query_end_ms,needs_revalidation) VALUES (?1,?2,?3,?4,?5,?6)",
            params![scope,source,revision as i64,anchor_start_ms,new_end,needs_revalidation])?;
    }
    Ok(receipt)
}

// Collection scheduling describes query traversal only. Never read these rows as cost/risk coverage.
pub(crate) fn initialize_collection(
    conn: &mut Connection,
    scope: &hl_client::models::LedgerScope,
    now: i64,
) -> Result<()> {
    use crate::account_collector::CollectionState;
    scope.validate()?;
    anyhow::ensure!(scope.supported(), "unsupported collector scope");
    let tx = conn.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    create_account_evidence_tables(&tx)?;
    tx.execute_batch(
        "CREATE TABLE IF NOT EXISTS account_evidence_collection_state (
        scope TEXT NOT NULL, source TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(scope,source));
        CREATE TABLE IF NOT EXISTS account_evidence_collection_jobs (
        scope TEXT NOT NULL, source TEXT NOT NULL, lane TEXT NOT NULL,
        start_ms INTEGER NOT NULL,end_ms INTEGER NOT NULL,
        traversed INTEGER NOT NULL, latest_complete INTEGER NOT NULL,
        last_attempt_ms INTEGER NOT NULL, attempts INTEGER NOT NULL, batch_digest TEXT NOT NULL,
        PRIMARY KEY(scope,source,lane,start_ms,end_ms));",
    )?;
    let key = serde_json::to_string(scope)?;
    for source in [
        hl_client::models::LedgerSource::FillFees,
        hl_client::models::LedgerSource::Funding,
        hl_client::models::LedgerSource::NonFunding,
    ] {
        let state = CollectionState::initial(scope.clone(), source, now)?;
        tx.execute("INSERT OR IGNORE INTO account_evidence_collection_state(scope,source,payload) VALUES (?1,?2,?3)",
            params![key,source.endpoint_type(),serde_json::to_string(&state)?])?;
        load_collection_state(&tx, scope, source, now)?;
    }
    tx.commit()?;
    Ok(())
}
pub(crate) fn load_collection_state(
    conn: &Connection,
    scope: &hl_client::models::LedgerScope,
    source: hl_client::models::LedgerSource,
    now: i64,
) -> Result<crate::account_collector::CollectionState> {
    let raw: String = conn.query_row(
        "SELECT payload FROM account_evidence_collection_state WHERE scope=?1 AND source=?2",
        params![serde_json::to_string(scope)?, source.endpoint_type()],
        |r| r.get(0),
    )?;
    let state: crate::account_collector::CollectionState = serde_json::from_str(&raw)?;
    anyhow::ensure!(
        state.scope == *scope && state.source == source,
        "collector row scope mismatch"
    );
    state.validate(now)?;
    Ok(state)
}
pub(crate) fn oldest_collection_retry(
    conn: &Connection,
    scope: &hl_client::models::LedgerScope,
    source: hl_client::models::LedgerSource,
) -> Result<Option<hl_client::models::LedgerWindow>> {
    use rusqlite::OptionalExtension;
    Ok(conn.query_row("SELECT start_ms,end_ms FROM account_evidence_collection_jobs WHERE scope=?1 AND source=?2 AND latest_complete=0 ORDER BY last_attempt_ms,start_ms LIMIT 1",
        params![serde_json::to_string(scope)?,source.endpoint_type()],|r|Ok(hl_client::models::LedgerWindow{start_ms:r.get(0)?,end_ms:r.get(1)?})).optional()?)
}
pub(crate) fn commit_collection_attempt(
    conn: &mut Connection,
    state: &crate::account_collector::CollectionState,
    plan: &crate::account_collector::CollectionPlan,
    batch: Option<&hl_client::models::LedgerBatch>,
    error: Option<&str>,
) -> Result<crate::account_collector::CollectionState> {
    use crate::account_collector::{CollectionLane, DAY_MS};
    use hl_client::models::{LedgerBatch, LedgerFetchFailure, LedgerTraversal};
    use sha2::{Digest, Sha256};
    anyhow::ensure!(
        batch.is_some() != error.is_some(),
        "collection requires one batch or request error"
    );
    let failed;
    let b = match batch {
        Some(b) => b,
        None => {
            failed = LedgerBatch::from_pages(
                state.scope.clone(),
                state.source,
                plan.window.clone(),
                Utc::now().timestamp_millis(),
                vec![],
                Some(LedgerFetchFailure::Request(
                    error.unwrap_or("request unavailable").to_string(),
                )),
            )?;
            &failed
        }
    };
    let prepared = prepare_account_evidence(b)?;
    anyhow::ensure!(
        b.source == state.source
            && b.window == plan.window
            && b.scope.network == state.scope.network
            && b.scope.origin == state.scope.origin
            && b.scope.account == state.scope.account,
        "collection batch source/account/window mismatch"
    );
    anyhow::ensure!(
        plan.planned_at_ms <= b.collected_at_ms,
        "collection precedes plan"
    );
    let token = format!(
        "{:x}",
        Sha256::digest(serde_json::to_vec(&(state, plan, batch, error))?)
    );
    let digest = &prepared.digest;
    let tx = conn.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let current = load_collection_state(
        &tx,
        &state.scope,
        state.source,
        Utc::now().timestamp_millis(),
    )?;
    if current.last_commit_token == token {
        return Ok(current);
    }
    anyhow::ensure!(current == *state, "collector scheduling state changed");
    let retry = oldest_collection_retry(&tx, &state.scope, state.source)?;
    anyhow::ensure!(
        state.plan(plan.planned_at_ms, retry)? == *plan,
        "collector plan differs from persisted scheduling state"
    );
    let prior = load_account_evidence_checkpoint(&tx, &b.scope, b.source)?;
    store_account_evidence_in_tx(&tx, b, prior.map(|c| c.revision), &prepared)?;
    let complete = b.scope == state.scope && b.traversal == LedgerTraversal::QueryComplete;
    let key = serde_json::to_string(&state.scope)?;
    let source = state.source.endpoint_type();
    tx.execute("INSERT INTO account_evidence_collection_jobs(scope,source,lane,start_ms,end_ms,traversed,latest_complete,last_attempt_ms,attempts,batch_digest)
        VALUES (?1,?2,?3,?4,?5,?6,?6,?7,1,?8)
        ON CONFLICT(scope,source,lane,start_ms,end_ms) DO UPDATE SET
        traversed=MAX(traversed,excluded.traversed),latest_complete=excluded.latest_complete,
        last_attempt_ms=excluded.last_attempt_ms,attempts=attempts+1,batch_digest=excluded.batch_digest",
        params![key,source,format!("{:?}",plan.lane),plan.window.start_ms,plan.window.end_ms,complete,plan.planned_at_ms,digest])?;
    // A successful retry of an exact window resolves its pending scheduling jobs in every lane.
    // Previous raw failed batches remain append-only evidence; financial checkpoint rules still apply.
    if complete {
        tx.execute("UPDATE account_evidence_collection_jobs SET latest_complete=1,traversed=1 WHERE scope=?1 AND source=?2 AND start_ms=?3 AND end_ms=?4",
            params![key,source,plan.window.start_ms,plan.window.end_ms])?;
    }
    let mut next = state.clone();
    next.revision = state
        .revision
        .checked_add(1)
        .filter(|v| *v <= i64::MAX as u64)
        .ok_or_else(|| anyhow::anyhow!("collector revision overflow"))?;
    next.turn = state
        .turn
        .checked_add(1)
        .filter(|v| *v <= i64::MAX as u64)
        .ok_or_else(|| anyhow::anyhow!("collector turn overflow"))?;
    next.last_attempt_ms = plan.planned_at_ms;
    next.last_commit_token = token;
    if plan.lane == CollectionLane::Fresh {
        next.next_start_ms = plan.window.end_ms;
    }
    if plan.lane == CollectionLane::Replay {
        next.replay_start_ms = if plan.window.end_ms >= plan.planned_at_ms - 60_000 {
            state.anchor_ms.max(plan.planned_at_ms - 60_000 - DAY_MS)
        } else {
            plan.window.end_ms
        };
    }
    let mut observed = state.anchor_ms;
    {
        let mut stmt=tx.prepare("SELECT start_ms,end_ms FROM account_evidence_collection_jobs WHERE scope=?1 AND source=?2 AND traversed=1 ORDER BY start_ms,end_ms")?;
        let rows = stmt.query_map(params![key, source], |r| {
            Ok((r.get::<_, i64>(0)?, r.get::<_, i64>(1)?))
        })?;
        for row in rows {
            let (start, end) = row?;
            anyhow::ensure!(
                start >= state.anchor_ms && start <= end && end <= plan.planned_at_ms,
                "corrupt collector job"
            );
            if start > observed {
                break;
            }
            observed = observed.max(end);
        }
    }
    // A recent lane can connect farther ahead; this is query history, never verified financial coverage.
    next.observed_through_ms = observed;
    next.next_start_ms = next.next_start_ms.max(observed);
    next.validate(Utc::now().timestamp_millis())?;
    let changed=tx.execute("UPDATE account_evidence_collection_state SET payload=?1 WHERE scope=?2 AND source=?3 AND payload=?4",
        params![serde_json::to_string(&next)?,key,source,serde_json::to_string(state)?])?;
    anyhow::ensure!(changed == 1, "collector state CAS failed");
    tx.commit()?;
    Ok(next)
}

// Optional cost sidecar: heads are the current conclusion; revisions are immutable audit history.
// Neither table is an equity/trade result and funding remains unallocated.
fn initialize_cost_tables(conn: &Connection) -> Result<()> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS account_cost_heads(
            scope TEXT NOT NULL,lifecycle_id TEXT NOT NULL,revision INTEGER NOT NULL,
            input_digest TEXT NOT NULL,payload TEXT NOT NULL,last_attempt_ms INTEGER NOT NULL,
            PRIMARY KEY(scope,lifecycle_id));
         CREATE TABLE IF NOT EXISTS account_cost_revisions(
            scope TEXT NOT NULL,lifecycle_id TEXT NOT NULL,revision INTEGER NOT NULL,
            input_digest TEXT NOT NULL,payload TEXT NOT NULL,created_at TEXT NOT NULL,
            PRIMARY KEY(scope,lifecycle_id,revision));
         CREATE TABLE IF NOT EXISTS account_cost_claims(
            scope TEXT NOT NULL,event_id TEXT NOT NULL,lifecycle_id TEXT NOT NULL,
            PRIMARY KEY(scope,event_id));",
    )?;
    Ok(())
}
struct CostWork {
    input: crate::cost_attribution::CostInput,
    expected_revision: i64,
    data_version: i64,
    digest: String,
    attempted_at_ms: i64,
}
/// Bound the bytes fetched from SQLite as well as the number of context rows.
fn cost_rows(
    conn: &Connection,
    sql: &str,
    args: &[&dyn rusqlite::ToSql],
    budget: &mut usize,
) -> Result<Vec<Vec<String>>> {
    use crate::cost_attribution::{MAX_CONTEXT_BYTES, MAX_LIFECYCLE_ROWS};
    let mut stmt = conn.prepare(sql)?;
    let count = stmt.column_count();
    let mut rows = stmt.query(args)?;
    let mut out = Vec::new();
    while let Some(row) = rows.next()? {
        anyhow::ensure!(
            out.len() < MAX_LIFECYCLE_ROWS,
            "cost context row limit; deferred"
        );
        let mut item = Vec::new();
        for col in 0..count {
            let value = row.get_ref(col)?;
            let text = value
                .as_str()
                .map_err(|_| anyhow::anyhow!("missing/oversized cost context field; deferred"))?;
            *budget = budget
                .checked_add(text.len())
                .ok_or_else(|| anyhow::anyhow!("cost byte overflow"))?;
            anyhow::ensure!(
                *budget <= MAX_CONTEXT_BYTES,
                "cost context byte limit; deferred"
            );
            item.push(text.to_owned());
        }
        out.push(item);
    }
    Ok(out)
}
/// Do not migrate legacy archives or treat insertion time as execution time.
fn cost_journal_sql(conn: &Connection) -> Result<String> {
    let mut stmt = conn.prepare("PRAGMA table_info(event_log_archive)")?;
    let columns = stmt
        .query_map([], |row| row.get::<_, String>(1))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let has_timestamp = columns.iter().any(|c| c.eq_ignore_ascii_case("timestamp"));
    let event_time = if has_timestamp { "timestamp" } else { "NULL" };
    // created_at is only a discovery hint. It never enters CostInput as an event time.
    Ok(format!(
        "SELECT id,timestamp,event_type,symbol,trade_id,data,
        COALESCE(timestamp,created_at) AS discovery_time FROM event_log
        UNION ALL SELECT id,{event_time} AS timestamp,event_type,symbol,trade_id,data,
        COALESCE({event_time},created_at) AS discovery_time FROM event_log_archive"
    ))
}
fn data_version(conn: &Connection) -> Result<i64> {
    Ok(conn.query_row("PRAGMA data_version", [], |r| r.get(0))?)
}
fn prepare_cost_work(
    conn: &mut Connection,
    scope: &hl_client::models::LedgerScope,
    now: i64,
) -> Result<CostWork> {
    use crate::cost_attribution::*;
    use hl_client::models::{LedgerBatch, LedgerSource};
    use rusqlite::OptionalExtension;
    use sha2::{Digest, Sha256};
    scope.validate()?;
    anyhow::ensure!(
        scope.supported() && now > 86_400_000,
        "invalid cost scope/clock"
    );
    initialize_cost_tables(conn)?;
    let key = serde_json::to_string(scope)?;
    let before = data_version(conn)?;
    let tx = conn.transaction()?;
    let journal = cost_journal_sql(&tx)?;
    // Fair scheduling: an unresolved lifecycle cannot starve other recent engine lifecycles.
    let candidate:Option<(String,i64)>=tx.query_row(
        &format!("SELECT e.trade_id,COALESCE(h.revision,0) FROM ({journal}) e
            LEFT JOIN account_cost_heads h ON h.scope=?1 AND h.lifecycle_id=e.trade_id
            WHERE e.event_type='position_opened' AND e.trade_id IS NOT NULL AND length(e.trade_id)<=256
            AND (h.lifecycle_id IS NOT NULL OR julianday(e.discovery_time)>=julianday(?2/1000.0,'unixepoch') OR julianday(e.discovery_time) IS NULL)
            ORDER BY COALESCE(h.last_attempt_ms,0),e.id LIMIT 1"),
        params![key,now-86_400_000],|r|Ok((r.get(0)?,r.get(1)?))).optional()?;
    let (lifecycle_id, expected_revision) = if let Some(pair) = candidate {
        pair
    } else {
        let revision=tx.query_row("SELECT revision FROM account_cost_heads WHERE scope=?1 AND lifecycle_id='$account_unallocated'",
            [&key],|r|r.get(0)).optional()?.unwrap_or(0);
        ("$account_unallocated".into(), revision)
    };
    anyhow::ensure!(expected_revision >= 0, "corrupt cost revision");
    let mut input = CostInput {
        scope: scope.clone(),
        lifecycle_id: lifecycle_id.clone(),
        symbol: String::new(),
        direction: 0,
        entry_time_ms: 0,
        open_quantity: 0.,
        through_ms: now - 60_000,
        exits: vec![],
        ownership: vec![],
        batches: vec![],
        unavailable: None,
    };
    let result = (|| -> Result<()> {
        anyhow::ensure!(
            lifecycle_id != "$account_unallocated",
            "no uniquely owned lifecycle; account costs/funding unallocated"
        );
        let cap = MAX_CONTEXT_BYTES as i64;
        let mut budget = 0;
        let rows=cost_rows(&tx,&format!(
            "SELECT COALESCE(timestamp,''),symbol,event_type,CASE WHEN length(CAST(data AS BLOB))<=?2 THEN data END
             FROM ({journal}) WHERE trade_id=?1 AND event_type IN ('position_opened','position_fill_increment') ORDER BY id"),
             &[&lifecycle_id,&cap],&mut budget)?;
        anyhow::ensure!(!rows.is_empty(), "opening lifecycle journal absent");
        let first = &rows[0];
        anyhow::ensure!(
            first[2] == "position_opened",
            "opening journal starts with increment"
        );
        anyhow::ensure!(
            !first[0].is_empty(),
            "original event timestamp unavailable; legacy archive time unknown"
        );
        input.entry_time_ms = timestamp_ms(&first[0])?;
        input.symbol = first[1].clone();
        anyhow::ensure!(
            input.entry_time_ms <= input.through_ms,
            "opening still within evidence safety lag"
        );
        let mut opened = false;
        for row in rows {
            anyhow::ensure!(
                !row[0].is_empty(),
                "original event timestamp unavailable; legacy archive time unknown"
            );
            anyhow::ensure!(
                row[1] == input.symbol && timestamp_ms(&row[0])? == input.entry_time_ms,
                "conflicting lifecycle time/symbol"
            );
            let value: serde_json::Value = serde_json::from_str(&row[3])?;
            if let Some(proof) = value.get("order_ownership").filter(|v| !v.is_null()) {
                let proof: crate::cost_attribution::OrderOwnership =
                    serde_json::from_value(proof.clone())?;
                anyhow::ensure!(
                    proof.opening && proof.trade_id == lifecycle_id,
                    "opening journal ownership mismatch"
                );
                input.ownership.push(proof);
            }
            let direction = value
                .get("direction")
                .and_then(|x| x.as_i64())
                .filter(|x| matches!(x, -1 | 1))
                .ok_or_else(|| anyhow::anyhow!("invalid opening direction"))?
                as i32;
            anyhow::ensure!(
                input.direction == 0 || input.direction == direction,
                "conflicting opening direction"
            );
            input.direction = direction;
            let field = if row[2] == "position_opened" {
                anyhow::ensure!(!opened, "ambiguous duplicate opening lifecycle");
                opened = true;
                "size"
            } else {
                "cum_size"
            };
            let size = value
                .get(field)
                .and_then(|x| x.as_f64())
                .filter(|x| x.is_finite() && *x > 0.)
                .ok_or_else(|| anyhow::anyhow!("invalid committed opening quantity"))?;
            anyhow::ensure!(
                size >= input.open_quantity,
                "opening cumulative quantity regressed"
            );
            input.open_quantity = size;
        }
        let confirmations = cost_rows(
            &tx,
            &format!(
                "SELECT CASE WHEN length(CAST(data AS BLOB))<=?2 THEN data END FROM ({journal})
             WHERE trade_id=?1 AND event_type='entry_order_confirmed' ORDER BY id"
            ),
            &[&lifecycle_id, &cap],
            &mut budget,
        )?;
        for row in confirmations {
            let value: serde_json::Value = serde_json::from_str(&row[0])?;
            let proof: crate::cost_attribution::OrderOwnership =
                serde_json::from_value(value["order_ownership"].clone())?;
            anyhow::ensure!(
                proof.opening && proof.trade_id == lifecycle_id,
                "late opening ownership mismatch"
            );
            input.ownership.push(proof);
        }
        let sec = chrono::DateTime::from_timestamp_millis(input.entry_time_ms)
            .ok_or_else(|| anyhow::anyhow!("invalid entry timestamp"))?
            .format("%Y-%m-%d %H:%M:%S")
            .to_string();
        let twins:i64=tx.query_row(&format!("SELECT COUNT(DISTINCT trade_id) FROM ({journal})
            WHERE event_type='position_opened' AND symbol=?1 AND strftime('%Y-%m-%d %H:%M:%S',timestamp)=?2"),
            params![input.symbol,sec],|r|r.get(0))?;
        anyhow::ensure!(twins == 1, "same-second lifecycle ownership is ambiguous");
        let exits=cost_rows(&tx,
            "SELECT trade_id,entry_time,exit_time,direction,CAST(exit_price AS TEXT)
             FROM trades WHERE symbol=?1 AND strftime('%Y-%m-%d %H:%M:%S',entry_time)=?2 ORDER BY rowid",
            &[&input.symbol,&sec],&mut budget)?;
        for row in exits {
            let exit_time_ms = timestamp_ms(&row[2])?;
            if exit_time_ms > input.through_ms {
                continue;
            }
            let evidence=cost_rows(&tx,&format!("SELECT CASE WHEN length(CAST(data AS BLOB))<=?3 THEN data END
                FROM ({journal}) WHERE event_type='position_closed' AND trade_id=?1 AND symbol=?2 ORDER BY id"),
                &[&row[0],&input.symbol,&cap],&mut budget)?;
            anyhow::ensure!(
                evidence.len() == 1,
                "exit has no unique engine quantity evidence; external/legacy cost unallocated"
            );
            let value: serde_json::Value = serde_json::from_str(&evidence[0][0])?;
            if let Some(proof) = value.get("order_ownership").filter(|v| !v.is_null()) {
                let proof: crate::cost_attribution::OrderOwnership =
                    serde_json::from_value(proof.clone())?;
                anyhow::ensure!(
                    !proof.opening && proof.trade_id == row[0],
                    "exit journal ownership mismatch"
                );
                input.ownership.push(proof);
            }
            let quantity = value
                .get("size")
                .and_then(|x| x.as_f64())
                .filter(|x| x.is_finite() && *x > 0.)
                .ok_or_else(|| anyhow::anyhow!("exit quantity absent"))?;
            let price: f64 = row[4].parse()?;
            anyhow::ensure!(
                value.get("exit_px").and_then(|x| x.as_f64()) == Some(price),
                "exit event/trade price mismatch"
            );
            input.exits.push(ExitEvidence {
                trade_id: row[0].clone(),
                entry_time_ms: timestamp_ms(&row[1])?,
                exit_time_ms,
                quantity: quant_core::Quantity::new(quantity)
                    .ok_or_else(|| anyhow::anyhow!("invalid cost exit quantity"))?,
                price: quant_core::Price::new(price)
                    .ok_or_else(|| anyhow::anyhow!("invalid cost exit price"))?,
                direction: match row[3].as_str() {
                    "LONG" => 1,
                    "SHORT" => -1,
                    _ => anyhow::bail!("invalid exit direction"),
                },
            });
        }
        // Retained jobs remain eligible after discovery's 24h horizon. A proven-flat head
        // bounds rechecks to that lifecycle; later unrelated account traffic is not its input.
        let old_payload: Option<String> = tx
            .query_row(
                "SELECT payload FROM account_cost_heads WHERE scope=?1 AND lifecycle_id=?2",
                params![key, lifecycle_id],
                |r| r.get(0),
            )
            .optional()?;
        if let Some(payload) = old_payload {
            if let FeeConclusion::FeesOnly {
                opened_quantity,
                remaining_quantity: 0.,
                through_ms,
                ..
            } = serde_json::from_str::<FeeConclusion>(&payload)?
            {
                if opened_quantity.is_finite()
                    && opened_quantity > 0.
                    && (opened_quantity - input.open_quantity).abs() <= opened_quantity * 1e-12
                    && through_ms >= input.entry_time_ms
                    && through_ms <= input.through_ms
                    && input.exits.iter().all(|e| e.exit_time_ms <= through_ms)
                {
                    input.through_ms = through_ms;
                }
            }
        }
        let mut stmt=tx.prepare("SELECT rowid,digest,
            CASE WHEN length(CAST(payload AS BLOB))<=?4 THEN payload END,
            CASE WHEN length(CAST(receipt AS BLOB))<=?4 THEN receipt END
            FROM account_evidence_batches WHERE scope=?1 AND source=?2
            AND (NOT json_valid(payload) OR
                (json_extract(payload,'$.window.end_ms')>=?3 AND json_extract(payload,'$.window.start_ms')<=?5))
            ORDER BY rowid LIMIT 129")?;
        let mut rows = stmt.query(params![
            key,
            LedgerSource::FillFees.endpoint_type(),
            input.entry_time_ms,
            cap,
            input.through_ms
        ])?;
        let mut record_count = 0usize;
        while let Some(row) = rows.next()? {
            anyhow::ensure!(
                input.batches.len() < MAX_BATCHES,
                "cost batch limit; deferred lifecycle"
            );
            let payload: String = row
                .get(2)
                .map_err(|_| anyhow::anyhow!("oversized evidence payload; deferred lifecycle"))?;
            let receipt: String = row
                .get(3)
                .map_err(|_| anyhow::anyhow!("oversized evidence receipt; deferred lifecycle"))?;
            budget = budget
                .checked_add(payload.len() + receipt.len())
                .ok_or_else(|| anyhow::anyhow!("cost input overflow"))?;
            anyhow::ensure!(
                budget <= MAX_CONTEXT_BYTES,
                "cost evidence byte limit; deferred lifecycle"
            );
            let digest: String = row.get(1)?;
            anyhow::ensure!(
                format!("{:x}", Sha256::digest(payload.as_bytes())) == digest,
                "cost source digest mismatch"
            );
            let batch: LedgerBatch = serde_json::from_str(&payload)?;
            anyhow::ensure!(
                batch.collected_at_ms <= now,
                "future cost evidence collection time"
            );
            let receipt: AccountEvidenceReceipt = serde_json::from_str(&receipt)?;
            record_count = record_count
                .checked_add(batch.records.len())
                .ok_or_else(|| anyhow::anyhow!("cost record count overflow"))?;
            anyhow::ensure!(
                record_count <= MAX_RECORDS,
                "cost record limit; deferred lifecycle"
            );
            input.batches.push(ObservedBatch {
                order: row.get(0)?,
                batch,
                conflicting_ids: receipt.conflicting_ids,
            });
        }
        Ok(())
    })();
    if let Err(error) = result {
        input.unavailable = Some(error.to_string().chars().take(512).collect());
        input.batches.clear(); // Unknown context never retains an oversized working set.
    }
    if input.unavailable.is_none() {
        if let FeeConclusion::FeesOnly {
            remaining_quantity: 0.,
            through_ms,
            ..
        } = evaluate(&input)
        {
            input.through_ms = through_ms;
            input
                .batches
                .retain(|b| b.batch.window.start_ms <= through_ms);
        }
    }
    tx.commit()?;
    let after = data_version(conn)?;
    anyhow::ensure!(
        before == after,
        "cost source changed during read; retry without consuming"
    );
    let digest = format!("{:x}", Sha256::digest(serde_json::to_vec(&input)?));
    Ok(CostWork {
        input,
        expected_revision,
        data_version: after,
        digest,
        attempted_at_ms: now,
    })
}
fn commit_cost_work(
    conn: &mut Connection,
    work: &CostWork,
    mut result: crate::cost_attribution::FeeConclusion,
) -> Result<String> {
    use crate::cost_attribution::FeeConclusion;
    use rusqlite::OptionalExtension;
    let key = serde_json::to_string(&work.input.scope)?;
    let tx = conn.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    anyhow::ensure!(
        data_version(&tx)? == work.data_version,
        "cost source changed before commit; retry without consuming"
    );
    let prior:Option<(i64,String,String)>=tx.query_row(
        "SELECT revision,input_digest,payload FROM account_cost_heads WHERE scope=?1 AND lifecycle_id=?2",
        params![key,work.input.lifecycle_id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?))).optional()?;
    anyhow::ensure!(
        prior.as_ref().map_or(0, |p| p.0) == work.expected_revision,
        "stale cost revision"
    );
    if let Some((_, digest, payload)) = &prior {
        if digest == &work.digest {
            tx.execute("UPDATE account_cost_heads SET last_attempt_ms=?3 WHERE scope=?1 AND lifecycle_id=?2",
                params![key,work.input.lifecycle_id,work.attempted_at_ms])?;
            let _: FeeConclusion = serde_json::from_str(payload)?;
            tx.commit()?;
            return Ok(cost_report_summary(conn, &work.input));
        }
    }
    // Claims are lifecycle ownership tombstones, not additive fee ledger rows.
    // A partial close consumes a fraction inside one head, never the same event in another head.
    if let FeeConclusion::FeesOnly {
        claimed_fill_ids, ..
    } = &result
    {
        for event in claimed_fill_ids {
            let owner: Option<String> = tx
                .query_row(
                    "SELECT lifecycle_id FROM account_cost_claims WHERE scope=?1 AND event_id=?2",
                    params![key, event],
                    |r| r.get(0),
                )
                .optional()?;
            if owner
                .as_ref()
                .is_some_and(|id| id != &work.input.lifecycle_id)
            {
                result = FeeConclusion::Unallocated {
                    reason: "fill identity already owned by another lifecycle".into(),
                };
                break;
            }
        }
    }
    let payload = serde_json::to_string(&result)?;
    let revision = work
        .expected_revision
        .checked_add(1)
        .ok_or_else(|| anyhow::anyhow!("cost revision overflow"))?;
    let created = DateTime::from_timestamp_millis(work.attempted_at_ms)
        .ok_or_else(|| anyhow::anyhow!("invalid cost commit clock"))?
        .format("%Y-%m-%d %H:%M:%S")
        .to_string();
    if let FeeConclusion::FeesOnly {
        claimed_fill_ids, ..
    } = &result
    {
        for event in claimed_fill_ids {
            tx.execute("INSERT OR IGNORE INTO account_cost_claims(scope,event_id,lifecycle_id) VALUES (?1,?2,?3)",
                params![key,event,work.input.lifecycle_id])?;
        }
    }
    tx.execute("INSERT INTO account_cost_revisions(scope,lifecycle_id,revision,input_digest,payload,created_at) VALUES (?1,?2,?3,?4,?5,?6)",
        params![key,work.input.lifecycle_id,revision,work.digest,payload,created])?;
    tx.execute("INSERT INTO account_cost_heads(scope,lifecycle_id,revision,input_digest,payload,last_attempt_ms) VALUES (?1,?2,?3,?4,?5,?6)
        ON CONFLICT(scope,lifecycle_id) DO UPDATE SET revision=excluded.revision,input_digest=excluded.input_digest,
        payload=excluded.payload,last_attempt_ms=excluded.last_attempt_ms",
        params![key,work.input.lifecycle_id,revision,work.digest,payload,work.attempted_at_ms])?;
    tx.commit()?;
    Ok(cost_report_summary(conn, &work.input))
}

/// One SELECT binds the head and immutable audit revision in the same SQLite snapshot.
/// Never initialize tables, alter a cursor or re-evaluate the caller's stored conclusion here.
pub(crate) fn read_cost_evidence(
    conn: &Connection,
    scope: &hl_client::models::LedgerScope,
    lifecycle_id: &str,
) -> crate::cost_attribution::CostEvidenceRead {
    use crate::cost_attribution::{
        CostEvidenceMissing, CostEvidenceRead, CostEvidenceSnapshot, MAX_CONTEXT_BYTES,
    };
    let read = || -> anyhow::Result<CostEvidenceRead> {
        scope.validate()?;
        anyhow::ensure!(
            scope.supported() && !lifecycle_id.trim().is_empty() && lifecycle_id.len() <= 256,
            "invalid cost evidence query scope/lifecycle"
        );
        let tables:i64=conn.query_row("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('account_cost_heads','account_cost_revisions')",[],|r|r.get(0))?;
        if tables == 0 {
            return Ok(CostEvidenceRead::Missing(CostEvidenceMissing::TablesAbsent));
        }
        anyhow::ensure!(tables == 2, "incomplete cost evidence schema");
        let key = serde_json::to_string(scope)?;
        let mut stmt=conn.prepare(
            "SELECT h.revision,CASE WHEN length(CAST(h.input_digest AS BLOB))=64 THEN h.input_digest END,
            CASE WHEN length(CAST(h.payload AS BLOB))<=?3 THEN h.payload END,
            CASE WHEN r.input_digest=h.input_digest AND r.payload=h.payload THEN 1 ELSE 0 END
            FROM account_cost_heads h LEFT JOIN account_cost_revisions r
            ON r.scope=h.scope AND r.lifecycle_id=h.lifecycle_id AND r.revision=h.revision
            WHERE h.scope=?1 AND h.lifecycle_id=?2 LIMIT 2")?;
        let mut rows = stmt.query(params![key, lifecycle_id, MAX_CONTEXT_BYTES as i64])?;
        let Some(row) = rows.next()? else {
            return Ok(CostEvidenceRead::Missing(CostEvidenceMissing::HeadAbsent));
        };
        let revision: i64 = row.get(0)?;
        let digest: String = row.get(1)?;
        let payload: String = row.get(2)?;
        let matched: i64 = row.get(3)?;
        anyhow::ensure!(rows.next()?.is_none(), "ambiguous cost head/audit revision");
        anyhow::ensure!(
            matched == 1,
            "head has no identical immutable audit revision"
        );
        Ok(CostEvidenceRead::Recorded(Box::new(
            CostEvidenceSnapshot::from_record(scope, lifecycle_id, revision, &digest, &payload)?,
        )))
    };
    match read() {
        Ok(value) => value,
        Err(error) => CostEvidenceRead::Unverifiable {
            reason: format!("cost evidence read: {error}")
                .chars()
                .take(512)
                .collect(),
        },
    }
}
/// Read both projections in one snapshot, without DDL, rebooking or risk writes.
fn read_cost_comparison(
    conn: &Connection,
    input: &crate::cost_attribution::CostInput,
) -> (
    crate::cost_attribution::CostEvidenceRead,
    crate::cost_attribution::RiskFeeComparisonRead,
) {
    use crate::cost_attribution::{
        CostEvidenceRead, DecisionFeeComparisonItem, FeeComparisonContext, RiskFeeComparisonRead,
        MAX_CONTEXT_BYTES,
    };
    let read = |conn: &Connection| {
        let cost = read_cost_evidence(conn, &input.scope, &input.lifecycle_id);
        let compare = || -> Result<RiskFeeComparisonRead> {
            let CostEvidenceRead::Recorded(snapshot) = &cost else {
                anyhow::bail!("cost evidence missing or unverifiable")
            };
            let context = FeeComparisonContext::new(input, snapshot)?;
            let mut bytes = 0usize;
            let mut items = Vec::new();
            let table: bool = conn.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='risk_decision_audit')", [], |r| r.get(0))?;
            for slice in context.slices() {
                let outcome = (|| -> Result<_> {
                    if table {
                        let mut query = conn.prepare("SELECT length(CAST(payload AS BLOB)) FROM risk_decision_audit WHERE trade_id=?1 LIMIT 2")?;
                        let mut rows = query.query([&slice.exit_trade_id])?;
                        let len = rows.next()?.map(|row| row.get::<_, i64>(0)).transpose()?;
                        anyhow::ensure!(rows.next()?.is_none(), "ambiguous risk decision rows");
                        if let Some(len) = len {
                            let len = usize::try_from(len)?;
                            bytes = bytes
                                .checked_add(len)
                                .ok_or_else(|| anyhow::anyhow!("comparison byte overflow"))?;
                            anyhow::ensure!(
                                bytes <= MAX_CONTEXT_BYTES,
                                "comparison audit byte budget exceeded"
                            );
                        }
                    }
                    let audit = load_risk_decision(conn, &slice.exit_trade_id)?
                        .ok_or_else(|| anyhow::anyhow!("missing risk decision"))?;
                    anyhow::ensure!(
                        bind_risk_trade(conn, &audit.trade) == RiskTradeBinding::Matched,
                        "comparison current trade binding mismatch"
                    );
                    context.compare(&audit)
                })();
                items.push(match outcome {
                    Ok(value) => DecisionFeeComparisonItem::Compared(Box::new(value)),
                    Err(error) => DecisionFeeComparisonItem::Unavailable {
                        exit_trade_id: slice.exit_trade_id.clone(),
                        reason: error.to_string().chars().take(512).collect(),
                    },
                });
            }
            Ok(RiskFeeComparisonRead::Recorded {
                identity: snapshot.identity().clone(),
                items,
            })
        };
        let comparison = compare().unwrap_or_else(RiskFeeComparisonRead::unavailable);
        (cost, comparison)
    };
    if !conn.is_autocommit() {
        return read(conn);
    }
    let unavailable = |error: anyhow::Error| {
        (
            CostEvidenceRead::Unverifiable {
                reason: format!("comparison read snapshot: {error}")
                    .chars()
                    .take(512)
                    .collect(),
            },
            RiskFeeComparisonRead::unavailable(error),
        )
    };
    match conn.unchecked_transaction() {
        Ok(tx) => {
            let result = read(&tx);
            match tx.commit() {
                Ok(()) => result,
                Err(error) => unavailable(error.into()),
            }
        }
        Err(error) => unavailable(error.into()),
    }
}
fn cost_report_summary(conn: &Connection, input: &crate::cost_attribution::CostInput) -> String {
    let (cost, comparison) = read_cost_comparison(conn, input);
    format!(
        "{}; {}",
        cost_summary(&cost),
        crate::cost_attribution::risk_fee_comparison_summary(&comparison)
    )
}

fn cost_summary(result: &crate::cost_attribution::CostEvidenceRead) -> String {
    use crate::cost_attribution::{CostEvidenceRead, FeeConclusion};
    match result {
        CostEvidenceRead::Missing(reason)=>format!("cost evidence missing: {reason:?}; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged"),
        CostEvidenceRead::Unverifiable{reason}=>format!("cost evidence unverifiable: {reason}; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged"),
        CostEvidenceRead::Recorded(snapshot)=>{
            let id=snapshot.identity();
            let evidence=match snapshot.fees(){
                FeeConclusion::Unallocated{reason}=>format!("unallocated: {reason}"),
                FeeConclusion::FeesOnly{slices,through_ms,..}=>format!("fees-only slices={} through_ms={through_ms}",slices.len()),
            };
            format!("{evidence}; revision={} input_digest={}; as-recorded only; {}",id.revision,id.input_digest,snapshot.limits_summary())
        }
    }
}
/// A sidecar failure is visible but cannot abort evidence collection or a trading protection cycle.
pub(crate) fn run_cost_attribution(
    conn: &mut Connection,
    scope: &hl_client::models::LedgerScope,
    now: i64,
) -> String {
    match prepare_cost_work(conn, scope, now).and_then(|work| {
        let result = crate::cost_attribution::evaluate(&work.input);
        commit_cost_work(conn, &work, result)
    }) {
        Ok(status) => status,
        Err(error) => format!(
            "unavailable/retry: {}; funding unallocated; old PnL/risk unchanged",
            error.to_string().chars().take(240).collect::<String>()
        ),
    }
}

#[derive(Debug, Clone)]
pub struct SignalLogRecord {
    pub ts: String,
    pub symbol: String,
    pub direction: String,
    pub score: f64,
    pub confidence: f64,
    pub reason: String,
    pub alpha_name: String,
    pub status: String, // @contract-exempt:C-03 信号日志报表字段 (EXECUTED/FLAT/FAILED...), 非订单状态机
}

/// 信号产生瞬间的决策上下文 (借鉴 Python snapshot.py) —
/// signals 表只存评分与结论, 事后无法回答"当时为什么开这笔"。
#[derive(Debug, Clone)]
pub struct SignalContextRecord {
    pub ts: String,
    pub symbol: String,
    pub bar_ts: String,
    pub o: f64,
    pub h: f64,
    pub l: f64,
    pub c: f64,
    pub v: f64,
    pub mid: f64,
    pub equity: f64,
    pub gate: String,
    pub pool: String,
}

pub fn insert_signal_contexts(conn: &Connection, records: &[SignalContextRecord]) -> Result<()> {
    if records.is_empty() {
        return Ok(());
    }
    let mut stmt = conn.prepare_cached(
        "INSERT INTO signal_context (ts, symbol, bar_ts, o, h, l, c, v, mid, equity, gate, pool) \
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12)",
    )?;
    for r in records {
        stmt.execute(params![
            r.ts, r.symbol, r.bar_ts, r.o, r.h, r.l, r.c, r.v, r.mid, r.equity, r.gate, r.pool
        ])?;
    }
    Ok(())
}

pub fn insert_signal_records(conn: &Connection, records: &[SignalLogRecord]) -> Result<()> {
    if records.is_empty() {
        return Ok(());
    }
    let mut stmt = conn.prepare_cached(
        "INSERT INTO signals (ts, symbol, direction, score, confidence, reason, alpha_name, status)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
    )?;
    for r in records {
        stmt.execute(params![
            r.ts,
            r.symbol,
            r.direction,
            r.score,
            r.confidence,
            r.reason,
            r.alpha_name,
            r.status,
        ])?;
    }
    Ok(())
}

// ============================================================
// shadow_state 键名注册表 — 全部键名的唯一注册处
// 引擎代码禁止再手写 format!("sl_cloid_{}", sym) 之类的裸字符串键:
// 拼写错误即静默状态丢失, 而孤儿止损单正是这么来的。
// ============================================================
pub fn k_sl_px(sym: &str) -> String {
    format!("sl_px_{sym}")
}
pub fn k_sl_cloid(sym: &str) -> String {
    format!("sl_cloid_{sym}")
}
/// T-FIX-20261018-STOP03 / R2: 换防或挂设在途止损单 key (网络请求发出前登记, 防止挂单 await 期间崩溃导致孤儿单)
pub fn k_sl_inflight(sym: &str) -> String {
    format!("sl_inflight_{sym}")
}
/// T-FIX-20261018-STOP03: 待清理撤销的止损单 key (独立存储，防止多轮换防互相覆盖)
pub fn k_pending_sl_cancel(sym: &str, cloid_hex: &str) -> String {
    format!("pending_sl_cancel_{}_{}", sym, cloid_hex)
}
/// T-OBS-22: 交易所侧 SL 连续失败告警的上次触发时间 (RFC3339 字符串, 300s 标的级限频防风暴)
pub fn k_sl_alert(sym: &str) -> String {
    format!("sl_alert_{sym}")
}
pub fn k_entry_time(sym: &str) -> String {
    format!("entry_time_{sym}")
}
pub fn k_entry_px(sym: &str) -> String {
    format!("entry_px_{sym}")
}

/// T-75: 建仓时实际生效的止损百分比 (min(FIXED_SL, 信号结构止损))。
/// 持久化是为了让"换防/重挂 SL"复用同一口径 —— 否则换防会退回固定 3%,
/// 与建仓时挂的紧止损不一致 (对齐 Python 引擎 stop_{sym} 的持久化做法)。
pub fn k_sl_pct(sym: &str) -> String {
    format!("sl_pct_{sym}")
}
pub fn k_pending_fill(sym: &str) -> String {
    format!("pending_fill_{sym}")
}
pub fn k_peak(sym: &str) -> String {
    format!("peak_{sym}")
}
pub fn k_last_signal_hour(sym: &str) -> String {
    format!("last_signal_hour_{sym}")
}
pub fn k_entry_trade_id(sym: &str) -> String {
    format!("entry_trade_id_{sym}")
}
pub fn k_entry_sz(sym: &str) -> String {
    format!("entry_sz_{sym}")
}

/// 清掉一个标的的全部持仓跟踪键 (平仓成功时调用)
pub fn clear_position_keys(conn: &Connection, sym: &str) -> Result<()> {
    for k in [
        k_peak(sym),
        k_entry_time(sym),
        k_entry_px(sym),
        k_sl_pct(sym),
        k_pending_fill(sym),
        k_entry_trade_id(sym),
        k_entry_sz(sym),
    ] {
        delete_shadow_key(conn, &k)?;
    }
    Ok(())
}

/// 清掉交易所侧 SL 的本地键 (撤单后调用，仅清理 active 键，inflight 由其专属对账生命周期管理)
pub fn clear_sl_keys(conn: &Connection, sym: &str) -> Result<()> {
    for k in [k_sl_cloid(sym), k_sl_px(sym), k_sl_alert(sym)] {
        delete_shadow_key(conn, &k)?;
    }
    Ok(())
}

/// T-FIX-20261018-STOP03: 记录撤销失败/未决的止损单到 shadow_state 进行持久化追踪
pub fn record_pending_sl_cancel(
    conn: &Connection,
    sym: &str,
    cloid_hex: &str,
    now: &DateTime<Utc>,
    err_msg: Option<&str>,
) -> Result<()> {
    let key = k_pending_sl_cancel(sym, cloid_hex);
    let val = serde_json::json!({
        "symbol": sym,
        "cloid_hex": cloid_hex,
        "created_at": now.to_rfc3339(),
        "attempts": 1,
        "last_attempt_at": now.to_rfc3339(),
        "last_error": err_msg,
    });
    set_shadow_str(conn, &key, &val.to_string())
}

/// T-FIX-20261018-STOP03 / R2: 在 SQLite 事务内记录待清理止损单 (支持换防原子交接)
pub fn record_pending_sl_cancel_tx(
    tx: &Connection,
    sym: &str,
    cloid_hex: &str,
    now: &DateTime<Utc>,
    err_msg: Option<&str>,
) -> Result<()> {
    let key = k_pending_sl_cancel(sym, cloid_hex);
    let val = serde_json::json!({
        "symbol": sym,
        "cloid_hex": cloid_hex,
        "created_at": now.to_rfc3339(),
        "attempts": 0,
        "last_attempt_at": now.to_rfc3339(),
        "last_error": err_msg,
    });
    set_shadow_str(tx, &key, &val.to_string())
}

/// T-FIX-20261018-STOP03 / R2: 换防交接原子事务
/// 严格在一个显式 SQLite 事务中完成:
/// 1. 若旧单存在且与新单不同，将旧单记入 pending_sl_cancel 待撤队列；
/// 2. 更新 k_sl_cloid 为新单；
/// 3. 更新 k_sl_px 为新价格；
/// 4. 清除 k_sl_inflight 在途标记；
/// 5. 清除 k_sl_alert 告警标记；
/// 6. 写入 sl_armed 事件日志。
///
/// 若其中任何一步失败，整个事务 ROLLBACK，保留原活跃保护单，绝不撤旧单、绝不丢失任何身份。
pub fn commit_sl_replacement_tx(
    conn: &Connection,
    sym: &str,
    old_cloid: Option<&str>,
    new_cloid: &str,
    new_px: f64,
    now: &DateTime<Utc>,
    event_payload: Option<&str>,
) -> Result<()> {
    conn.execute_batch("BEGIN IMMEDIATE;")?;

    let res = (|| -> Result<()> {
        if let Some(old) = old_cloid {
            if old != "DRY_RUN" && old != new_cloid {
                record_pending_sl_cancel_tx(
                    conn,
                    sym,
                    old,
                    now,
                    Some("replacement: atomic handover to pending queue"),
                )?;
            }
        }

        set_shadow_str(conn, &k_sl_cloid(sym), new_cloid)?;
        set_shadow_float(conn, &k_sl_px(sym), new_px)?;
        delete_shadow_key(conn, &k_sl_inflight(sym))?;
        delete_shadow_key(conn, &k_sl_alert(sym))?;

        if let Some(payload) = event_payload {
            insert_event(
                conn,
                &now.to_rfc3339(),
                "sl_armed",
                Some(sym),
                None,
                Some(payload),
            )?;
        }
        Ok(())
    })();

    match res {
        Ok(()) => {
            conn.execute_batch("COMMIT;")?;
            Ok(())
        }
        Err(e) => {
            let _ = conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

/// T-FIX-20261018-STOP03 / C2: 原子转存并替换在途订单身份
/// 当再次 arm_exchange_sl 遇到此前未决的 inflight SL 时，必须在同一 IMMEDIATE 事务中：
/// 1. 将 old_inflight 写入 pending_sl_cancel 队列；
/// 2. 将 k_sl_inflight 更新为 new_inflight。
///
/// 若写入 pending 失败，整个事务 ROLLBACK，保留原 old_inflight，绝不被新登记覆盖。
pub fn supersede_inflight_sl_tx(
    conn: &Connection,
    sym: &str,
    old_inflight: &str,
    new_inflight: &str,
    now: &DateTime<Utc>,
    reason: Option<&str>,
) -> Result<()> {
    conn.execute_batch("BEGIN IMMEDIATE;")?;

    let res = (|| -> Result<()> {
        if old_inflight != "DRY_RUN" && old_inflight != new_inflight {
            record_pending_sl_cancel_tx(
                conn,
                sym,
                old_inflight,
                now,
                reason.or(Some("unresolved inflight superseded by new arm")),
            )?;
        }
        set_shadow_str(conn, &k_sl_inflight(sym), new_inflight)?;
        Ok(())
    })();

    match res {
        Ok(()) => {
            conn.execute_batch("COMMIT;")?;
            Ok(())
        }
        Err(e) => {
            let _ = conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

/// T-FIX-20261018-STOP03 / C2: 原子转存孤儿在途单至 pending_sl_cancel 并删除 inflight 键
/// 当空仓或孤儿对账发现链上挂单时，必须在同一 IMMEDIATE 事务中：
/// 1. 将 inflight_cloid 写入 pending_sl_cancel 队列；
/// 2. 删除 k_sl_inflight。
///
/// 若写入 pending 失败，整个事务 ROLLBACK，保留原 k_sl_inflight 身份，绝不丢单。
pub fn transfer_inflight_to_pending_tx(
    conn: &Connection,
    sym: &str,
    inflight_cloid: &str,
    now: &DateTime<Utc>,
    reason: Option<&str>,
) -> Result<()> {
    conn.execute_batch("BEGIN IMMEDIATE;")?;

    let res = (|| -> Result<()> {
        if inflight_cloid != "DRY_RUN" {
            record_pending_sl_cancel_tx(
                conn,
                sym,
                inflight_cloid,
                now,
                reason.or(Some("orphan inflight on empty position")),
            )?;
        }
        delete_shadow_key(conn, &k_sl_inflight(sym))?;
        Ok(())
    })();

    match res {
        Ok(()) => {
            conn.execute_batch("COMMIT;")?;
            Ok(())
        }
        Err(e) => {
            let _ = conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

/// T-FIX-20261018-STOP03 / R2: 列出所有在途挂单意图 [(symbol, cloid_hex)]
pub fn list_inflight_sls(conn: &Connection) -> Result<Vec<(String, String)>> {
    let mut stmt =
        conn.prepare("SELECT key, value FROM shadow_state WHERE key LIKE 'sl_inflight_%'")?;
    let rows = stmt.query_map([], |r| {
        let key: String = r.get(0)?;
        let val: String = r.get(1)?;
        Ok((key, val))
    })?;
    let mut list = Vec::new();
    for row in rows {
        let (key, val) = row?;
        if let Some(sym) = key.strip_prefix("sl_inflight_") {
            list.push((sym.to_string(), val));
        }
    }
    Ok(list)
}

/// T-FIX-20261018-STOP03 / S3: 检查是否存在任何未决的在途挂单意图
pub fn has_inflight_sls(conn: &Connection) -> bool {
    let mut stmt =
        match conn.prepare("SELECT 1 FROM shadow_state WHERE key LIKE 'sl_inflight_%' LIMIT 1") {
            Ok(s) => s,
            Err(_) => return false,
        };
    stmt.exists([]).unwrap_or(false)
}

/// T-FIX-20261018-STOP03: 更新待撤销止损单的重试次数与错误信息
pub fn update_pending_sl_cancel_attempt(
    conn: &Connection,
    sym: &str,
    cloid_hex: &str,
    now: &DateTime<Utc>,
    err_msg: &str,
) -> Result<()> {
    let key = k_pending_sl_cancel(sym, cloid_hex);
    let mut attempts = 1;
    let mut created_at = now.to_rfc3339();
    if let Some(existing_val) = get_shadow_str(conn, &key) {
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(&existing_val) {
            attempts = v.get("attempts").and_then(|a| a.as_u64()).unwrap_or(0) + 1;
            if let Some(c) = v.get("created_at").and_then(|c| c.as_str()) {
                created_at = c.to_string();
            }
        }
    }
    let val = serde_json::json!({
        "symbol": sym,
        "cloid_hex": cloid_hex,
        "created_at": created_at,
        "attempts": attempts,
        "last_attempt_at": now.to_rfc3339(),
        "last_error": err_msg,
    });
    set_shadow_str(conn, &key, &val.to_string())
}

/// T-FIX-20261018-STOP03: 撤销成功或确认终态后，从 shadow_state 物理删除待清理记录
pub fn delete_pending_sl_cancel(conn: &Connection, sym: &str, cloid_hex: &str) -> Result<()> {
    let key = k_pending_sl_cancel(sym, cloid_hex);
    delete_shadow_key(conn, &key)
}

/// T-FIX-20261018-OPEN01: 开仓在途意图持久化强类型契约
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct InflightEntryIntent {
    pub symbol: String,
    pub cloid_hex: String,
    pub trade_id: String,
    pub direction: i32, // 1 for Long, -1 for Short
    pub target_qty: f64,
    pub limit_px: f64,
    pub bar_time: String,
    pub today_period: String,
    pub suggested_stop_val: Option<f64>,
    pub created_at: String, // UTC RFC3339
}

impl InflightEntryIntent {
    /// R5 / C4: 坏意图语义严苛校验 (必填身份、trade_id、方向、有限正数、UTC、建议止损)
    pub fn validate(&self) -> Result<()> {
        if self.symbol.trim().is_empty() {
            anyhow::bail!("symbol is empty");
        }
        if self.trade_id.trim().is_empty() {
            anyhow::bail!("trade_id is empty");
        }
        ClientOrderId::from_hex(&self.cloid_hex)
            .map_err(|e| anyhow::anyhow!("invalid cloid_hex {}: {}", self.cloid_hex, e))?;
        if self.direction != 1 && self.direction != -1 {
            anyhow::bail!("invalid direction {}", self.direction);
        }
        if !self.target_qty.is_finite() || self.target_qty <= 0.0 {
            anyhow::bail!("invalid target_qty {}", self.target_qty);
        }
        if !self.limit_px.is_finite() || self.limit_px <= 0.0 {
            anyhow::bail!("invalid limit_px {}", self.limit_px);
        }
        if self.bar_time.trim().is_empty() {
            anyhow::bail!("bar_time is empty");
        }
        if self.today_period.trim().is_empty() {
            anyhow::bail!("today_period is empty");
        }
        if let Some(stop) = self.suggested_stop_val {
            if !stop.is_finite() || stop <= 0.0 {
                anyhow::bail!("invalid suggested_stop_val {}", stop);
            }
        }
        chrono::DateTime::parse_from_rfc3339(&self.created_at)
            .map_err(|e| anyhow::anyhow!("invalid created_at {}: {}", self.created_at, e))?;
        Ok(())
    }
}

pub fn k_entry_inflight(sym: &str) -> String {
    format!("entry_inflight_{sym}")
}

/// 发单前原子持久化开仓意图至 shadow_state
pub fn record_entry_intent(conn: &Connection, intent: &InflightEntryIntent) -> Result<()> {
    intent.validate()?;
    let key = k_entry_inflight(&intent.symbol);
    let val = serde_json::to_string(intent)?;
    set_shadow_str(conn, &key, &val)
}

/// 获取单个标的的在途开仓意图
#[allow(dead_code)]
pub fn get_inflight_entry(conn: &Connection, sym: &str) -> Result<Option<InflightEntryIntent>> {
    let key = k_entry_inflight(sym);
    match get_shadow_str(conn, &key) {
        Some(val_str) => {
            let parsed = serde_json::from_str::<InflightEntryIntent>(&val_str).map_err(|e| {
                anyhow::anyhow!("Failed to parse inflight entry for {}: {}", sym, e)
            })?;
            parsed.validate()?;
            Ok(Some(parsed))
        }
        None => Ok(None),
    }
}

/// 在途意图扫描结果 (R5: fail-closed 契约)
#[derive(Debug, Clone, PartialEq)]
pub struct InflightScanResult {
    /// 经过严格校验的有效在途意图
    pub valid_entries: Vec<InflightEntryIntent>,
    /// 可明确标的但负载损坏的标的列表（必须在内存锁槽锁定）
    pub corrupted_symbols: Vec<String>,
    /// 存在无法明确标的的损坏行或读取失败（必须全局阻止新开仓）
    pub unidentifiable_corrupted: bool,
}

/// 列出所有在途开仓意图 (R5: 逐行校验字段完整性与有效性)
pub fn list_inflight_entries(conn: &Connection) -> Result<InflightScanResult> {
    let mut stmt =
        conn.prepare("SELECT key, value FROM shadow_state WHERE key LIKE 'entry_inflight_%'")?;
    let mut valid_entries = Vec::new();
    let mut corrupted_symbols = Vec::new();
    let mut unidentifiable_corrupted = false;

    let rows = stmt.query_map([], |r| {
        let key: String = r.get(0)?;
        let val: String = r.get(1)?;
        Ok((key, val))
    })?;

    for row in rows {
        let (key, val_str) = match row {
            Ok(kv) => kv,
            Err(e) => {
                ts_eprintln!("[DB] Failed to read inflight row from shadow_state: {}", e);
                unidentifiable_corrupted = true;
                continue;
            }
        };

        let sym_from_key = key
            .strip_prefix("entry_inflight_")
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty());

        let parsed: Result<InflightEntryIntent, _> = serde_json::from_str(&val_str);
        match parsed {
            Ok(intent) => {
                // R5 / C4: 严格验证 key-symbol 绑定与全体必填强校验
                let valid_sym = sym_from_key.as_deref() == Some(&intent.symbol);

                if valid_sym && intent.validate().is_ok() {
                    valid_entries.push(intent);
                } else {
                    ts_eprintln!(
                        "[DB] Validation failed for inflight entry key {}: fail-closed lock engaged.",
                        key
                    );
                    if let Some(s) = sym_from_key {
                        corrupted_symbols.push(s);
                    } else {
                        unidentifiable_corrupted = true;
                    }
                }
            }
            Err(e) => {
                ts_eprintln!(
                    "[DB] Failed to parse inflight JSON for key {}: {}. Fail-closed lock engaged.",
                    key,
                    e
                );
                if let Some(s) = sym_from_key {
                    corrupted_symbols.push(s);
                } else {
                    unidentifiable_corrupted = true;
                }
            }
        }
    }

    Ok(InflightScanResult {
        valid_entries,
        corrupted_symbols,
        unidentifiable_corrupted,
    })
}

/// 物理删除在途开仓意图
pub fn delete_inflight_entry(conn: &Connection, sym: &str) -> Result<()> {
    delete_shadow_key(conn, &k_entry_inflight(sym))
}

/// Release only the exact intent proven to have no execution; never delete a replacement.
pub fn delete_inflight_entry_if_cloid(conn: &Connection, sym: &str, cloid: &str) -> Result<bool> {
    let deleted = conn.execute(
        "DELETE FROM shadow_state WHERE key=?1 AND json_extract(value,'$.cloid_hex')=?2",
        params![k_entry_inflight(sym), cloid],
    )?;
    Ok(deleted == 1 || get_inflight_entry(conn, sym)?.is_none())
}

/// 开仓成交落盘数据封装
pub struct EntryFillCommit<'a> {
    pub symbol: &'a str,
    pub trade_id: &'a str,
    pub direction: i32,
    pub fill_sz: f64,
    pub fill_px: f64,
    pub sl_pct: f64,
    pub entry_time: &'a str,
    pub today_period: &'a str,
    pub last_sig_key: &'a str,
    pub delete_inflight: bool,
}

/// T-FIX-20261018-OPEN01: 开仓成交落盘原子事务
/// 严格在一个显式 IMMEDIATE 事务中完成：
/// 1. 更新 last_sig 信号周期去重；
/// 2. 更新 k_last_signal_hour 去重；
/// 3. 更新 k_peak: R6 保护已有峰值，多头取 max(peak, fill_px)，空头取 min(peak, fill_px)；
/// 4. 更新 k_entry_time: 若已存在则不覆盖，保护已有生命周期时间；
/// 5. 更新 k_entry_px: 若已存在则不覆盖；
/// 6. 更新 k_sl_pct 为真实结构止损；
/// 7. 根据 delete_inflight 决定是否删除在途意图（部分成交保留意图）；
/// 8. 幂等插入 event_log 中的 position_opened 事件（相同 trade_id 不重复，错误严谨传播）。
pub fn commit_entry_fill_tx(conn: &Connection, commit: &EntryFillCommit) -> Result<()> {
    commit_entry_fill_with_order_tx(conn, commit, None)
}

pub(crate) fn commit_entry_fill_with_order_tx(
    conn: &Connection,
    commit: &EntryFillCommit,
    ownership: Option<&crate::cost_attribution::OrderOwnership>,
) -> Result<()> {
    conn.execute_batch("BEGIN IMMEDIATE;")?;

    let res = (|| -> Result<()> {
        set_shadow_str(conn, commit.last_sig_key, commit.today_period)?;
        set_shadow_str(
            conn,
            &k_last_signal_hour(commit.symbol),
            commit.today_period,
        )?;

        // R6: Peak 保护 —— 绝不覆盖回退已有推进的 peak
        // R6 / B3: Peak 保护 —— 绝不覆盖回退已有推进的 peak
        let existing_peak = get_shadow_float(conn, &k_peak(commit.symbol));
        let new_peak = match existing_peak {
            Some(curr) => {
                if commit.direction > 0 {
                    curr.max(commit.fill_px)
                } else {
                    curr.min(commit.fill_px)
                }
            }
            None => commit.fill_px,
        };
        set_shadow_float(conn, &k_peak(commit.symbol), new_peak)?;

        // B2 / B3 / C4: 生命周期与 trade_id 绑定核查、成交数量单调递增保证
        let existing_trade_id = get_shadow_str(conn, &k_entry_trade_id(commit.symbol));
        let prev_fill_sz = get_shadow_float(conn, &k_entry_sz(commit.symbol)).unwrap_or(0.0);

        match existing_trade_id {
            Some(ref tid) if tid == commit.trade_id => {
                // 不接受倒退的累计量或覆盖已推进的首笔时间/均价
                if commit.fill_sz < prev_fill_sz - 1e-7 {
                    anyhow::bail!(
                        "reverted cumulative fill size for {}: prev {}, incoming {}",
                        commit.symbol,
                        prev_fill_sz,
                        commit.fill_sz
                    );
                }
                // 仅当累计成交量实质增加时，才更新加权均价与对应 sl_pct
                if commit.fill_sz > prev_fill_sz + 1e-7 {
                    set_shadow_float(conn, &k_entry_px(commit.symbol), commit.fill_px)?;
                    set_shadow_float(conn, &k_sl_pct(commit.symbol), commit.sl_pct)?;
                    set_shadow_float(conn, &k_entry_sz(commit.symbol), commit.fill_sz)?;
                }
            }
            Some(ref tid) => {
                // 异生命周期/冲突仓位: 绝不覆盖另仓参数！
                anyhow::bail!(
                    "trade lifecycle conflict for {}: existing trade {}, incoming trade {}",
                    commit.symbol,
                    tid,
                    commit.trade_id
                );
            }
            None => {
                // 首次落盘: 记录 trade_id、首笔成交 entry_time、成交均价 entry_px 与对应 sl_pct 及累计成交量
                set_shadow_str(conn, &k_entry_trade_id(commit.symbol), commit.trade_id)?;
                set_shadow_str(conn, &k_entry_time(commit.symbol), commit.entry_time)?;
                set_shadow_float(conn, &k_entry_px(commit.symbol), commit.fill_px)?;
                set_shadow_float(conn, &k_sl_pct(commit.symbol), commit.sl_pct)?;
                set_shadow_float(conn, &k_entry_sz(commit.symbol), commit.fill_sz)?;
            }
        }

        // C4: 删除在途意图前核对归属
        if commit.delete_inflight {
            if let Some(cur_intent) = get_inflight_entry(conn, commit.symbol)? {
                if cur_intent.trade_id != commit.trade_id {
                    anyhow::bail!(
                        "inflight entry intent replaced for {}: expected trade_id {}, found {}",
                        commit.symbol,
                        commit.trade_id,
                        cur_intent.trade_id
                    );
                }
            }
            delete_shadow_key(conn, &k_entry_inflight(commit.symbol))?;
        }

        // B3 / C4: 记录/更新事件 —— 仅在有实质成交增量时写入，杜绝伪增量刷屏
        let exists: i64 = conn.query_row(
            "SELECT COUNT(*) FROM event_log WHERE event_type = 'position_opened' AND trade_id = ?1;",
            params![commit.trade_id],
            |row| row.get(0),
        )?;

        if exists == 0 {
            let payload = serde_json::json!({
                "entry_px": commit.fill_px,
                "size": commit.fill_sz,
                "direction": commit.direction,
                "order_ownership": ownership,
            });
            insert_event(
                conn,
                commit.entry_time,
                "position_opened",
                Some(commit.symbol),
                Some(commit.trade_id),
                Some(&payload.to_string()),
            )?;
        } else if commit.fill_sz > prev_fill_sz + 1e-7 {
            let payload = serde_json::json!({
                "cum_entry_px": commit.fill_px,
                "cum_size": commit.fill_sz,
                "direction": commit.direction,
                "order_ownership": ownership,
            });
            insert_event(
                conn,
                commit.entry_time,
                "position_fill_increment",
                Some(commit.symbol),
                Some(commit.trade_id),
                Some(&payload.to_string()),
            )?;
        }
        if exists > 0 && commit.fill_sz <= prev_fill_sz + 1e-7 {
            if let Some(proof) = ownership {
                let proof_value = serde_json::to_value(proof)?;
                let mut stmt=conn.prepare("SELECT data FROM event_log WHERE trade_id=?1 AND event_type IN
                    ('position_opened','position_fill_increment','entry_order_confirmed') ORDER BY id LIMIT 257")?;
                let previous = stmt
                    .query_map([commit.trade_id], |r| r.get::<_, Option<String>>(0))?
                    .collect::<rusqlite::Result<Vec<_>>>()?;
                let already_saved = previous.iter().flatten().any(|raw| {
                    serde_json::from_str::<serde_json::Value>(raw)
                        .ok()
                        .and_then(|v| v.get("order_ownership").cloned())
                        .as_ref()
                        == Some(&proof_value)
                });
                if !already_saved && previous.len() <= crate::cost_attribution::MAX_LIFECYCLE_ROWS {
                    insert_event(
                        conn,
                        commit.entry_time,
                        "entry_order_confirmed",
                        Some(commit.symbol),
                        Some(commit.trade_id),
                        Some(&serde_json::json!({"order_ownership":proof}).to_string()),
                    )?;
                }
            }
        }
        Ok(())
    })();

    match res {
        Ok(()) => {
            if let Err(e) = conn.execute_batch("COMMIT;") {
                let _ = conn.execute_batch("ROLLBACK;");
                return Err(e.into());
            }
            Ok(())
        }
        Err(e) => {
            let _ = conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

pub struct ClosedFillCommit<'a> {
    pub symbol: &'a str,
    pub trade_id: &'a str,
    pub cloid_hex: &'a str,
    pub oid: u64,
    pub fill_sz: f64,
    pub fill_px: f64,
    pub today_period: &'a str,
    pub last_sig_key: &'a str,
    pub closed_time: &'a str,
}

/// B4: 已成交但在恢复前已平仓的原子落盘事务 (去重、审计与清理同事务保证)
pub fn commit_inflight_closed_fill_tx(conn: &Connection, commit: &ClosedFillCommit) -> Result<()> {
    conn.execute_batch("BEGIN IMMEDIATE;")?;
    let res = (|| -> Result<()> {
        // C4: 核对在途意图归属，防止并发旧任务误删新意图
        if let Some(cur_intent) = get_inflight_entry(conn, commit.symbol)? {
            if cur_intent.trade_id != commit.trade_id || cur_intent.cloid_hex != commit.cloid_hex {
                anyhow::bail!(
                    "inflight entry intent conflict for {}: expected trade_id {} cloid {}, found trade_id {} cloid {}",
                    commit.symbol,
                    commit.trade_id,
                    commit.cloid_hex,
                    cur_intent.trade_id,
                    cur_intent.cloid_hex
                );
            }
            delete_shadow_key(conn, &k_entry_inflight(commit.symbol))?;
        }

        // C4: 核对 entry_trade_id 归属再清理
        if let Some(existing_tid) = get_shadow_str(conn, &k_entry_trade_id(commit.symbol)) {
            if existing_tid != commit.trade_id {
                anyhow::bail!(
                    "trade lifecycle conflict for {}: existing trade_id {}, commit trade_id {}",
                    commit.symbol,
                    existing_tid,
                    commit.trade_id
                );
            }
            clear_position_keys(conn, commit.symbol)?;
        }

        set_shadow_str(conn, commit.last_sig_key, commit.today_period)?;
        set_shadow_str(
            conn,
            &k_last_signal_hour(commit.symbol),
            commit.today_period,
        )?;

        let payload = serde_json::json!({
            "cloid": commit.cloid_hex,
            "oid": commit.oid,
            "fill_sz": commit.fill_sz,
            "fill_px": commit.fill_px,
        });
        insert_event(
            conn,
            commit.closed_time,
            "entry_fill_already_closed",
            Some(commit.symbol),
            Some(commit.trade_id),
            Some(&payload.to_string()),
        )?;
        Ok(())
    })();

    match res {
        Ok(()) => {
            if let Err(e) = conn.execute_batch("COMMIT;") {
                let _ = conn.execute_batch("ROLLBACK;");
                return Err(e.into());
            }
            Ok(())
        }
        Err(e) => {
            let _ = conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

pub struct CancelledCommit<'a> {
    pub symbol: &'a str,
    pub trade_id: &'a str,
    pub cloid_hex: &'a str,
    pub oid: u64,
    pub cancel_time: &'a str,
    pub reason: &'a str,
}

/// B4: 终态取消 (0 成交) 的原子落盘事务 (审计与删除同事务保证)
pub fn commit_inflight_cancelled_tx(conn: &Connection, commit: &CancelledCommit) -> Result<()> {
    conn.execute_batch("BEGIN IMMEDIATE;")?;
    let res = (|| -> Result<()> {
        // C4: 核对在途意图归属
        if let Some(cur_intent) = get_inflight_entry(conn, commit.symbol)? {
            if cur_intent.trade_id != commit.trade_id || cur_intent.cloid_hex != commit.cloid_hex {
                anyhow::bail!(
                    "inflight entry intent conflict for {}: expected trade_id {} cloid {}, found trade_id {} cloid {}",
                    commit.symbol,
                    commit.trade_id,
                    commit.cloid_hex,
                    cur_intent.trade_id,
                    cur_intent.cloid_hex
                );
            }
            delete_shadow_key(conn, &k_entry_inflight(commit.symbol))?;
        }

        // C4: 取消路径核对 entry_trade_id 归属
        if let Some(existing_tid) = get_shadow_str(conn, &k_entry_trade_id(commit.symbol)) {
            if existing_tid != commit.trade_id {
                anyhow::bail!(
                    "trade lifecycle conflict for {}: existing trade_id {}, cancelled trade_id {}",
                    commit.symbol,
                    existing_tid,
                    commit.trade_id
                );
            }
            clear_position_keys(conn, commit.symbol)?;
        }

        let payload = serde_json::json!({
            "reason": commit.reason,
            "cloid": commit.cloid_hex,
            "oid": commit.oid,
        });
        insert_event(
            conn,
            commit.cancel_time,
            "entry_cancelled",
            Some(commit.symbol),
            Some(commit.trade_id),
            Some(&payload.to_string()),
        )?;
        Ok(())
    })();

    match res {
        Ok(()) => {
            if let Err(e) = conn.execute_batch("COMMIT;") {
                let _ = conn.execute_batch("ROLLBACK;");
                return Err(e.into());
            }
            Ok(())
        }
        Err(e) => {
            let _ = conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

/// C2: 检查 trades 表中是否存在该 trade_id 的已平仓结案记录 (权威退出事实依据)
pub fn has_closed_trade_for_id(conn: &Connection, trade_id: &str) -> bool {
    conn.query_row(
        "SELECT 1 FROM trades WHERE trade_id = ?1 LIMIT 1;",
        params![trade_id],
        |_| Ok(()),
    )
    .is_ok()
}

struct PendingOrderSortItem {
    sym: String,
    cloid_hex: String,
    attempts: u64,
    last_attempt_at: String,
    key: String,
}

/// T-FIX-20261018-STOP03 / R4b: 列出当前所有未决待清理的止损单 [(symbol, cloid_hex)]
/// 严格执行公平调度 (Fair Scheduling): 优先尝试 attempts 较少或最近最少尝试的订单,
/// 避免队首持续失败导致后续订单永久饥饿。
pub fn list_pending_sl_cancels(conn: &Connection) -> Result<Vec<(String, String)>> {
    let mut stmt =
        conn.prepare("SELECT key, value FROM shadow_state WHERE key LIKE 'pending_sl_cancel_%'")?;
    let rows = stmt.query_map([], |r| {
        let key: String = r.get(0)?;
        let val: String = r.get(1)?;
        Ok((key, val))
    })?;
    let mut items = Vec::new();
    for row in rows {
        let (key, val) = row?;
        let mut sym_opt = None;
        let mut cloid_opt = None;
        let mut attempts = 0;
        let mut last_attempt_at = String::new();

        if let Ok(v) = serde_json::from_str::<serde_json::Value>(&val) {
            sym_opt = v
                .get("symbol")
                .and_then(|s| s.as_str())
                .map(|s| s.to_string());
            cloid_opt = v
                .get("cloid_hex")
                .and_then(|c| c.as_str())
                .map(|s| s.to_string());
            attempts = v.get("attempts").and_then(|a| a.as_u64()).unwrap_or(0);
            if let Some(la) = v.get("last_attempt_at").and_then(|s| s.as_str()) {
                last_attempt_at = la.to_string();
            }
        }
        if sym_opt.is_none() || cloid_opt.is_none() {
            if let Some(rest) = key.strip_prefix("pending_sl_cancel_") {
                if let Some((s, c)) = rest.split_once('_') {
                    sym_opt = Some(s.to_string());
                    cloid_opt = Some(c.to_string());
                }
            }
        }
        if let (Some(sym), Some(cloid_hex)) = (sym_opt, cloid_opt) {
            items.push(PendingOrderSortItem {
                sym,
                cloid_hex,
                attempts,
                last_attempt_at,
                key,
            });
        }
    }

    // 公平调度排序: attempts 升序 -> last_attempt_at 升序 -> key 升序
    items.sort_by(|a, b| {
        a.attempts
            .cmp(&b.attempts)
            .then_with(|| a.last_attempt_at.cmp(&b.last_attempt_at))
            .then_with(|| a.key.cmp(&b.key))
    });

    Ok(items.into_iter().map(|it| (it.sym, it.cloid_hex)).collect())
}

/// T-FIX-20261018-STOP03: 快速检查是否存在待清理的止损单
pub fn has_pending_sl_cancels(conn: &Connection) -> bool {
    conn.query_row(
        "SELECT 1 FROM shadow_state WHERE key LIKE 'pending_sl_cancel_%' LIMIT 1",
        [],
        |_| Ok(()),
    )
    .is_ok()
}

/// 写一条事件。调用方一律用 `let _ =` —— 事件写入失败绝不能影响交易。
pub fn insert_event(
    conn: &Connection,
    ts: &str,
    event_type: &str,
    symbol: Option<&str>,
    trade_id: Option<&str>,
    data: Option<&str>,
) -> Result<()> {
    conn.execute(
        "INSERT INTO event_log (timestamp, event_type, trade_id, symbol, data) VALUES (?1, ?2, ?3, ?4, ?5)",
        params![ts, event_type, trade_id, symbol, data],
    )?;
    Ok(())
}

pub fn get_shadow_float(conn: &Connection, key: &str) -> Option<f64> {
    conn.query_row(
        "SELECT value FROM shadow_state WHERE key = ?",
        params![key],
        |r| r.get::<_, String>(0),
    )
    .ok()
    .and_then(|s| s.parse().ok())
}

pub fn set_shadow_float(conn: &Connection, key: &str, val: f64) -> Result<()> {
    conn.execute(
        "INSERT OR REPLACE INTO shadow_state (key, value) VALUES (?, ?)",
        params![key, val.to_string()],
    )?;
    Ok(())
}

pub fn delete_shadow_key(conn: &Connection, key: &str) -> Result<()> {
    conn.execute("DELETE FROM shadow_state WHERE key = ?", params![key])?;
    Ok(())
}

pub fn get_shadow_str(conn: &Connection, key: &str) -> Option<String> {
    conn.query_row(
        "SELECT value FROM shadow_state WHERE key = ?",
        params![key],
        |r| r.get(0),
    )
    .ok()
}

pub fn set_shadow_str(conn: &Connection, key: &str, val: &str) -> Result<()> {
    conn.execute(
        "INSERT OR REPLACE INTO shadow_state (key, value) VALUES (?, ?)",
        params![key, val],
    )?;
    Ok(())
}

#[derive(Debug, Clone, PartialEq)]
pub struct PositionSnapshot {
    pub ts: String,
    pub symbol: String,
    pub size: f64,
    pub entry_price: f64,
    pub mark_price: f64,
    pub notional: f64,
    pub notional_pct: f64,
    pub equity: f64,
}

pub fn insert_position_snapshots(conn: &Connection, snapshots: &[PositionSnapshot]) -> Result<()> {
    let Some(first) = snapshots.first() else {
        return Ok(());
    };
    anyhow::ensure!(
        snapshots.iter().all(|s| s.ts == first.ts),
        "snapshot batch must have one UTC timestamp"
    );
    let tx = conn.unchecked_transaction()?;
    // Consumers read MAX(ts). A later batch in the same second replaces the whole batch.
    tx.execute("DELETE FROM position_snapshots WHERE ts = ?", [&first.ts])?;
    for s in snapshots {
        tx.execute(
            "INSERT INTO position_snapshots (ts, symbol, size, entry_price, mark_price, notional, notional_pct, equity)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            params![
                s.ts,
                s.symbol,
                s.size,
                s.entry_price,
                s.mark_price,
                s.notional,
                s.notional_pct,
                s.equity
            ],
        )?;
    }
    tx.commit()?;
    Ok(())
}

/// 定期清理/归档 event_log 中过旧的高频事件 (如 > days_to_keep 天前)
pub fn archive_event_log(conn: &Connection, days_to_keep: i64) -> Result<usize> {
    let cutoff = chrono::Utc::now() - chrono::Duration::days(days_to_keep);
    let cutoff_str = cutoff.format("%Y-%m-%d %H:%M:%S").to_string();
    conn.execute(
        "INSERT INTO event_log_archive (id, event_type, symbol, trade_id, data, created_at)
         SELECT id, event_type, symbol, trade_id, data, created_at FROM event_log
         WHERE created_at < ?",
        params![cutoff_str],
    )?;
    let deleted = conn.execute(
        "DELETE FROM event_log WHERE created_at < ?",
        params![cutoff_str],
    )?;
    Ok(deleted)
}

/// Latest snapshot of the current lifecycle, accepting legacy and RFC3339 UTC rows.
pub fn get_lifecycle_snapshot(
    conn: &Connection,
    sym: &str,
    entered_at: chrono::DateTime<chrono::Utc>,
    now: chrono::DateTime<chrono::Utc>,
) -> Result<Option<(f64, f64)>> {
    use rusqlite::OptionalExtension;
    Ok(conn
        .query_row(
            "SELECT size, entry_price FROM position_snapshots
         WHERE symbol = ?1 AND ts >= ?4 AND julianday(ts) BETWEEN julianday(?2) AND julianday(?3)
         ORDER BY julianday(ts) DESC, id DESC LIMIT 1",
            params![
                sym,
                entered_at.to_rfc3339(),
                now.to_rfc3339(),
                entered_at.date_naive().to_string()
            ],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )
        .optional()?)
}

/// An engine-owned fill is the initial position baseline until its first snapshot.
pub fn owned_entry_size(
    conn: &Connection,
    sym: &str,
    entered_at: chrono::DateTime<chrono::Utc>,
) -> Result<Option<f64>> {
    let Some(id) = get_shadow_str(conn, &k_entry_trade_id(sym)) else {
        return Ok(None);
    };
    let (count, payload): (i64, Option<String>) = conn.query_row(
        "SELECT COUNT(*), MIN(data) FROM event_log
         WHERE symbol=?1 AND trade_id=?2 AND event_type='position_opened'
           AND julianday(timestamp)=julianday(?3)",
        params![sym, id, entered_at.to_rfc3339()],
        |r| Ok((r.get(0)?, r.get(1)?)),
    )?;
    anyhow::ensure!(
        count == 1,
        "missing or ambiguous opening evidence for {sym}"
    );
    let data: serde_json::Value = serde_json::from_str(
        payload
            .as_deref()
            .ok_or_else(|| anyhow::anyhow!("opening event payload missing for {sym}"))?,
    )?;
    let direction = data["direction"]
        .as_i64()
        .filter(|d| matches!(d, 1 | -1))
        .ok_or_else(|| anyhow::anyhow!("invalid opening direction for {sym}"))?;
    let quantity = get_shadow_str(conn, &k_entry_sz(sym))
        .and_then(|raw| raw.parse::<f64>().ok())
        .and_then(quant_core::Quantity::new)
        .ok_or_else(|| anyhow::anyhow!("invalid opening quantity for {sym}"))?;
    Ok(Some(direction as f64 * quantity.as_f64()))
}

/// 定期清理 position_snapshots 中过旧的历史快照 (如 > days_to_keep 天前)
pub fn cleanup_position_snapshots(conn: &Connection, days_to_keep: i64) -> Result<usize> {
    let cutoff = chrono::Utc::now() - chrono::Duration::days(days_to_keep);
    cleanup_position_snapshots_before(conn, cutoff)
}

fn cleanup_position_snapshots_before(
    conn: &Connection,
    cutoff: chrono::DateTime<chrono::Utc>,
) -> Result<usize> {
    let cutoff_str = cutoff.to_rfc3339();
    // Historical rows use both space-separated UTC and RFC3339. Compare instants,
    // not text; unparseable timestamps yield NULL and are retained for inspection.
    let deleted = conn.execute(
        "DELETE FROM position_snapshots WHERE julianday(ts) < julianday(?)",
        params![cutoff_str],
    )?;
    Ok(deleted)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn retention_fixture(timestamps: &[&str]) -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        open_db_with_conn(&conn).unwrap();
        for (i, timestamp) in timestamps.iter().enumerate() {
            conn.execute(
                "INSERT INTO position_snapshots
                 (ts, symbol, size, entry_price, mark_price, notional, notional_pct, equity)
                 VALUES (?, ?, 1.0, 10.0, 10.0, 10.0, 0.02, 500.0)",
                params![timestamp, format!("RETENTION_{i}")],
            )
            .unwrap();
        }
        conn
    }

    fn retained_timestamps(conn: &Connection) -> Vec<String> {
        conn.prepare("SELECT ts FROM position_snapshots ORDER BY id")
            .unwrap()
            .query_map([], |row| row.get(0))
            .unwrap()
            .collect::<rusqlite::Result<Vec<_>>>()
            .unwrap()
    }

    #[test]
    fn test_snapshot_retention_same_day_newer_snapshot_survives() {
        let conn = retention_fixture(&[
            "2026-09-22 07:45:47",
            "2026-09-22 07:45:49",
            "2026-09-22 23:59:59",
        ]);
        let cutoff = chrono::DateTime::parse_from_rfc3339("2026-09-22T07:45:48Z")
            .unwrap()
            .with_timezone(&chrono::Utc);
        assert_eq!(cleanup_position_snapshots_before(&conn, cutoff).unwrap(), 1);
        assert_eq!(
            retained_timestamps(&conn),
            ["2026-09-22 07:45:49", "2026-09-22 23:59:59"]
        );
    }

    #[test]
    fn test_snapshot_retention_exact_cutoff_and_mixed_utc_formats() {
        let inputs = [
            "2026-09-22 07:45:47",
            "2026-09-22 07:45:48",
            "2026-09-22 07:45:49",
            "2026-09-22T07:45:47Z",
            "2026-09-22T07:45:48Z",
            "2026-09-22T07:45:49Z",
            "2026-09-22T07:45:47+00:00",
            "2026-09-22T07:45:48+00:00",
            "2026-09-22T07:45:49+00:00",
        ];
        let conn = retention_fixture(&inputs);
        let cutoff = chrono::DateTime::parse_from_rfc3339("2026-09-22T07:45:48Z")
            .unwrap()
            .with_timezone(&chrono::Utc);
        assert_eq!(cleanup_position_snapshots_before(&conn, cutoff).unwrap(), 3);
        let expected: Vec<String> = inputs
            .iter()
            .enumerate()
            .filter(|(i, _)| i % 3 != 0)
            .map(|(_, s)| s.to_string())
            .collect();
        assert_eq!(retained_timestamps(&conn), expected);
        // Repeated startup maintenance must not remove additional retained rows.
        assert_eq!(cleanup_position_snapshots_before(&conn, cutoff).unwrap(), 0);
    }

    #[test]
    fn test_snapshot_retention_millisecond_cutoff_is_strict() {
        let inputs = [
            "2026-09-22 07:45:48.124",
            "2026-09-22 07:45:48.125",
            "2026-09-22 07:45:48.126",
            "2026-09-22T07:45:48.124+00:00",
            "2026-09-22T07:45:48.125+00:00",
            "2026-09-22T07:45:48.126+00:00",
        ];
        let conn = retention_fixture(&inputs);
        let cutoff = chrono::DateTime::parse_from_rfc3339("2026-09-22T07:45:48.125Z")
            .unwrap()
            .with_timezone(&chrono::Utc);
        assert_eq!(cleanup_position_snapshots_before(&conn, cutoff).unwrap(), 2);
        assert_eq!(
            retained_timestamps(&conn),
            [inputs[1], inputs[2], inputs[4], inputs[5]]
        );
    }

    #[test]
    fn test_snapshot_retention_unparseable_and_future_values_are_not_deleted() {
        let inputs = ["", "not-a-timestamp", "2026-09-23 00:00:00"];
        let conn = retention_fixture(&inputs);
        let cutoff = chrono::DateTime::parse_from_rfc3339("2026-09-22T07:45:48Z")
            .unwrap()
            .with_timezone(&chrono::Utc);
        assert_eq!(cleanup_position_snapshots_before(&conn, cutoff).unwrap(), 0);
        assert_eq!(retained_timestamps(&conn), inputs);
    }

    #[test]
    fn test_snapshot_retention_public_entry_honors_custom_days_and_other_tables() {
        let now = chrono::Utc::now();
        let old = (now - chrono::Duration::days(2))
            .format("%Y-%m-%d %H:%M:%S")
            .to_string();
        let recent = (now - chrono::Duration::hours(12)).to_rfc3339();
        let conn = retention_fixture(&[&old, &recent]);
        conn.execute(
            "INSERT INTO shadow_state(key, value) VALUES ('retention_sentinel', 'unchanged')",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO event_log(event_type, symbol, data, created_at)
             VALUES ('retention_sentinel', 'TEST', '{}', ?)",
            [&old],
        )
        .unwrap();
        assert_eq!(cleanup_position_snapshots(&conn, 1).unwrap(), 1);
        assert_eq!(retained_timestamps(&conn), [recent]);
        assert_eq!(
            conn.query_row(
                "SELECT value FROM shadow_state WHERE key = 'retention_sentinel'",
                [],
                |row| row.get::<_, String>(0)
            )
            .unwrap(),
            "unchanged"
        );
        assert_eq!(
            conn.query_row("SELECT COUNT(*) FROM event_log", [], |row| row
                .get::<_, i64>(0))
                .unwrap(),
            1
        );
    }

    #[test]
    fn test_position_snapshots_and_archive() {
        let conn = Connection::open_in_memory().unwrap();
        open_db_with_conn(&conn).unwrap();

        let now = chrono::Utc::now();
        // 新数据: 1 小时前 (明确处于 30 天保留窗口内)
        let recent_ts = (now - chrono::Duration::hours(1))
            .format("%Y-%m-%d %H:%M:%S")
            .to_string();
        // 过旧数据: 60 天前 (明确远离 30 天过期边界)
        let old_ts_rfc = (now - chrono::Duration::days(60)).to_rfc3339();
        let old_ts_std = (now - chrono::Duration::days(60))
            .format("%Y-%m-%d %H:%M:%S")
            .to_string();

        let snaps = vec![PositionSnapshot {
            ts: recent_ts.clone(),
            symbol: "SNDK".to_string(),
            size: 2.5,
            entry_price: 100.0,
            mark_price: 102.0,
            notional: 255.0,
            notional_pct: 0.51,
            equity: 500.0,
        }];
        insert_position_snapshots(&conn, &snaps).unwrap();

        let count: i64 = conn
            .query_row("SELECT count(*) FROM position_snapshots", [], |r| r.get(0))
            .unwrap();
        assert_eq!(count, 1);

        // 插入过旧快照并清理
        conn.execute(
            "INSERT INTO position_snapshots (ts, symbol, size, entry_price, mark_price, notional, notional_pct, equity)
             VALUES (?, 'OLD', 1.0, 10.0, 10.0, 10.0, 0.02, 500.0)",
            params![old_ts_rfc],
        )
        .unwrap();
        let cleaned = cleanup_position_snapshots(&conn, 30).unwrap();
        assert_eq!(cleaned, 1);
        let count_after: i64 = conn
            .query_row("SELECT count(*) FROM position_snapshots", [], |r| r.get(0))
            .unwrap();
        assert_eq!(count_after, 1);

        // 插入测试 event_log (一条旧的，一条新的)
        conn.execute(
            "INSERT INTO event_log (event_type, symbol, trade_id, data, created_at)
             VALUES ('capital_updated', 'SNDK', 'T1', '{}', ?)",
            params![old_ts_std],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO event_log (event_type, symbol, trade_id, data, created_at)
             VALUES ('capital_updated', 'SNDK', 'T2', '{}', ?)",
            params![recent_ts],
        )
        .unwrap();

        let archived = archive_event_log(&conn, 30).unwrap();
        assert_eq!(archived, 1);

        let remaining: i64 = conn
            .query_row("SELECT count(*) FROM event_log", [], |r| r.get(0))
            .unwrap();
        assert_eq!(remaining, 1);

        let archived_count: i64 = conn
            .query_row("SELECT count(*) FROM event_log_archive", [], |r| r.get(0))
            .unwrap();
        assert_eq!(archived_count, 1);
    }

    #[test]
    fn test_save_candles_to_alpha_os() {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let db_path = std::env::temp_dir().join(format!("test_alpha_os_{}.db", nanos));

        let dt = chrono::Utc::now();
        let bars = vec![
            quant_core::Bar {
                symbol: "AAPL".to_string(),
                timestamp: dt,
                open: 150.0,
                high: 155.0,
                low: 149.0,
                close: 153.0,
                volume: 1000.0,
            },
            quant_core::Bar {
                symbol: "AAPL".to_string(),
                timestamp: dt,
                open: 150.0,
                high: 155.0,
                low: 149.0,
                close: 154.0, // Update
                volume: 1200.0,
            },
        ];

        let count = save_candles_to_alpha_os(&db_path, &bars).unwrap();
        assert_eq!(count, 2);

        let conn = Connection::open(&db_path).unwrap();
        let (close, volume): (f64, f64) = conn
            .query_row(
                "SELECT close, volume FROM ohlcv_1h WHERE symbol = 'AAPL'",
                [],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .unwrap();
        assert_eq!(close, 154.0);
        assert_eq!(volume, 1200.0);
        let _ = std::fs::remove_file(&db_path);
    }

    fn open_db_with_conn(conn: &Connection) -> Result<()> {
        conn.execute_batch(
            "CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT);
             CREATE TABLE IF NOT EXISTS pool_symbols (symbol TEXT PRIMARY KEY, config TEXT, updated_at TEXT);
             CREATE TABLE IF NOT EXISTS trades (
                 ts TEXT, trade_id TEXT, symbol TEXT, direction TEXT, alpha_name TEXT,
                 entry_price REAL, exit_price REAL, entry_time TEXT, exit_time TEXT, exit_type TEXT,
                 pnl REAL, pnl_pct REAL, fee_total REAL, score REAL, confidence REAL,
                 reason TEXT, signal_period TEXT, funding_paid REAL DEFAULT 0, signal_open_price REAL DEFAULT 0
             );
             CREATE UNIQUE INDEX IF NOT EXISTS idx_trades_trade_id ON trades(trade_id);
             CREATE TABLE IF NOT EXISTS equity (
                 ts TEXT, equity REAL, capital REAL, positions INTEGER, PRIMARY KEY (ts)
             );
             CREATE TABLE IF NOT EXISTS position_snapshots (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 ts TEXT NOT NULL,
                 symbol TEXT NOT NULL,
                 size REAL NOT NULL,
                 entry_price REAL NOT NULL,
                 mark_price REAL NOT NULL,
                 notional REAL NOT NULL,
                 notional_pct REAL NOT NULL,
                 equity REAL NOT NULL
             );
             CREATE TABLE IF NOT EXISTS event_log (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 event_type TEXT,
                 symbol TEXT,
                 trade_id TEXT,
                 data TEXT,
                 created_at TEXT
             );
             CREATE TABLE IF NOT EXISTS event_log_archive (
                 id INTEGER,
                 event_type TEXT,
                 symbol TEXT,
                 trade_id TEXT,
                 data TEXT,
                 created_at TEXT
             );",
        )?;
        Ok(())
    }
}

pub fn save_candles_to_alpha_os(
    alpha_db_path: &std::path::Path,
    bars: &[quant_core::Bar],
) -> Result<usize> {
    if bars.is_empty() {
        return Ok(0);
    }
    // T-DB-01: 这是 xnlh-real 整点写 alpha_os.db 的路径, 而 Python `run_daily`
    // 周二会对同一个库做全宇宙保鲜写入 —— 正是两 Rust/Python 写-写争用的所在。
    // 原先裸 Connection::open (busy_timeout=0) 会让这里的写入在锁竞争中直接失败。
    let mut conn = open_with_busy_timeout(Connection::open(alpha_db_path)?)?;
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS ohlcv_1h (
            ts TEXT,
            symbol TEXT,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            PRIMARY KEY (ts, symbol)
        );
        CREATE INDEX IF NOT EXISTS idx_ohlcv_1h_sym_ts ON ohlcv_1h (symbol, ts);
        CREATE TABLE IF NOT EXISTS feed_sync_meta (
            symbol TEXT PRIMARY KEY,
            last_bar_ts TEXT,
            synced_at TEXT,
            bars_count INTEGER
        );",
    )?;

    let now_sync_str = chrono::Utc::now().format("%Y-%m-%d %H:%M:%S").to_string();
    let tx = conn.transaction()?;
    let mut count = 0;
    let mut latest_bar_by_sym: std::collections::HashMap<String, String> =
        std::collections::HashMap::new();
    {
        let mut stmt = tx.prepare_cached(
            "INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume)
             VALUES (?, ?, ?, ?, ?, ?, ?)",
        )?;
        for bar in bars {
            let ts_str = bar.timestamp.format("%Y-%m-%d %H:%M:%S").to_string();
            stmt.execute(params![
                ts_str, bar.symbol, bar.open, bar.high, bar.low, bar.close, bar.volume
            ])?;
            count += 1;

            let entry = latest_bar_by_sym
                .entry(bar.symbol.clone())
                .or_insert_with(|| ts_str.clone());
            if ts_str > *entry {
                *entry = ts_str;
            }
        }

        let mut meta_stmt = tx.prepare_cached(
            "INSERT OR REPLACE INTO feed_sync_meta (symbol, last_bar_ts, synced_at, bars_count)
             VALUES (?, ?, ?, ?)",
        )?;
        for (sym, last_ts) in latest_bar_by_sym {
            meta_stmt.execute(params![sym, last_ts, now_sync_str, count])?;
        }
    }
    tx.commit()?;
    Ok(count)
}

#[cfg(test)]
mod signal_context_tests {
    use super::*;

    fn ctx_conn() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE signal_context (ts TEXT, symbol TEXT, bar_ts TEXT, o REAL, h REAL, \
             l REAL, c REAL, v REAL, mid REAL, equity REAL, gate TEXT, pool TEXT);",
        )
        .unwrap();
        conn
    }

    #[test]
    fn test_insert_signal_context_roundtrip() {
        let conn = ctx_conn();
        let rec = SignalContextRecord {
            ts: "t".into(),
            symbol: "NBIS".into(),
            bar_ts: "b".into(),
            o: 1.0,
            h: 2.0,
            l: 0.5,
            c: 1.5,
            v: 100.0,
            mid: 1.55,
            equity: 790.0,
            gate: "ALLOWED".into(),
            pool: "NBIS,ORCL".into(),
        };
        insert_signal_contexts(&conn, &[rec]).unwrap();
        let (sym, mid, gate): (String, f64, String) = conn
            .query_row("SELECT symbol, mid, gate FROM signal_context", [], |r| {
                Ok((r.get(0)?, r.get(1)?, r.get(2)?))
            })
            .unwrap();
        assert_eq!(sym, "NBIS");
        assert!((mid - 1.55).abs() < 1e-9);
        assert_eq!(gate, "ALLOWED");
    }

    #[test]
    fn test_insert_signal_context_empty_is_noop() {
        let conn = ctx_conn();
        insert_signal_contexts(&conn, &[]).unwrap();
        let n: i64 = conn
            .query_row("SELECT COUNT(*) FROM signal_context", [], |r| r.get(0))
            .unwrap();
        assert_eq!(n, 0);
    }
}

#[cfg(test)]
mod key_registry_tests {
    use super::*;

    #[test]
    fn test_shadow_key_registry() {
        assert_eq!(k_sl_cloid("NBIS"), "sl_cloid_NBIS");
        assert_eq!(k_sl_px("NBIS"), "sl_px_NBIS");
        assert_eq!(k_sl_alert("NBIS"), "sl_alert_NBIS");
        assert_eq!(k_entry_time("NBIS"), "entry_time_NBIS");
        assert_eq!(k_entry_px("NBIS"), "entry_px_NBIS");
        assert_eq!(k_pending_fill("NBIS"), "pending_fill_NBIS");
        assert_eq!(k_peak("NBIS"), "peak_NBIS");
        assert_eq!(k_last_signal_hour("NBIS"), "last_signal_hour_NBIS");
    }

    #[test]
    fn test_clear_position_and_sl_keys() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
            .unwrap();

        set_shadow_float(&conn, &k_peak("X"), 1.0).unwrap();
        set_shadow_str(&conn, &k_entry_time("X"), "t").unwrap();
        set_shadow_float(&conn, &k_entry_px("X"), 2.0).unwrap();
        set_shadow_str(&conn, &k_pending_fill("X"), "p").unwrap();
        set_shadow_str(&conn, &k_sl_cloid("X"), "0x").unwrap();
        set_shadow_float(&conn, &k_sl_px("X"), 3.0).unwrap();
        set_shadow_str(&conn, &k_sl_alert("X"), "alert_time").unwrap();

        clear_position_keys(&conn, "X").unwrap();
        assert!(get_shadow_float(&conn, &k_peak("X")).is_none());
        assert!(get_shadow_str(&conn, &k_entry_time("X")).is_none());
        assert!(get_shadow_float(&conn, &k_entry_px("X")).is_none());
        assert!(get_shadow_str(&conn, &k_pending_fill("X")).is_none());
        // SL 键属另一族, 清持仓不应连带清掉
        assert!(get_shadow_str(&conn, &k_sl_cloid("X")).is_some());
        assert!(get_shadow_str(&conn, &k_sl_alert("X")).is_some());

        clear_sl_keys(&conn, "X").unwrap();
        assert!(get_shadow_str(&conn, &k_sl_cloid("X")).is_none());
        assert!(get_shadow_float(&conn, &k_sl_px("X")).is_none());
        assert!(get_shadow_str(&conn, &k_sl_alert("X")).is_none());
    }

    #[test]
    fn test_pending_sl_cancel_lifecycle() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
            .unwrap();

        assert!(!has_pending_sl_cancels(&conn));
        let now = Utc::now();

        record_pending_sl_cancel(&conn, "XYZ", "0x1111", &now, Some("network timeout")).unwrap();
        assert!(has_pending_sl_cancels(&conn));

        let cancels = list_pending_sl_cancels(&conn).unwrap();
        assert_eq!(cancels.len(), 1);
        assert_eq!(cancels[0], ("XYZ".to_string(), "0x1111".to_string()));

        // 追加第二个标的待清理
        record_pending_sl_cancel(&conn, "ABC", "0x2222", &now, Some("rate limit")).unwrap();
        let cancels2 = list_pending_sl_cancels(&conn).unwrap();
        assert_eq!(cancels2.len(), 2);

        // 更新重试状态
        update_pending_sl_cancel_attempt(&conn, "XYZ", "0x1111", &now, "second fail").unwrap();
        let val_str = get_shadow_str(&conn, &k_pending_sl_cancel("XYZ", "0x1111")).unwrap();
        let v: serde_json::Value = serde_json::from_str(&val_str).unwrap();
        assert_eq!(v["attempts"].as_u64(), Some(2));
        assert_eq!(v["last_error"].as_str(), Some("second fail"));

        // 删除第一条
        delete_pending_sl_cancel(&conn, "XYZ", "0x1111").unwrap();
        let cancels3 = list_pending_sl_cancels(&conn).unwrap();
        assert_eq!(cancels3.len(), 1);
        assert_eq!(cancels3[0], ("ABC".to_string(), "0x2222".to_string()));

        // 删除第二条
        delete_pending_sl_cancel(&conn, "ABC", "0x2222").unwrap();
        assert!(!has_pending_sl_cancels(&conn));
    }

    #[test]
    fn test_open_db_enforces_wal_journal_mode() {
        static SEQ: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
        let n = SEQ.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        let temp_dir = std::env::temp_dir();
        let db_path = temp_dir.join(format!("test_wal_{}_{}.db", std::process::id(), n));
        let conn = open_db(&db_path).unwrap();

        let mode: String = conn
            .query_row("PRAGMA journal_mode;", [], |r| r.get(0))
            .unwrap();
        assert_eq!(mode.to_uppercase(), "WAL", "open_db 必须显式激活 WAL 模式");

        drop(conn);
        let _ = std::fs::remove_file(&db_path);
    }
}

#[cfg(test)]
mod account_evidence_tests {
    use super::*;
    use hl_client::models::*;

    fn scope() -> LedgerScope {
        LedgerScope {
            network: "testnet".into(),
            origin: "http://127.0.0.1:12345".into(),
            account: "0x0000000000000000000000000000000000000001".into(),
            abstraction: serde_json::json!("unifiedAccount"),
        }
    }
    fn fill(tid: u64, time_ms: i64) -> serde_json::Value {
        serde_json::json!({"coin":"xyz:SMSN","side":"B","px":"100","sz":"0.35",
            "time":time_ms,"oid":123,"tid":tid,"fee":"-0.001","feeToken":"USDC","builderFee":"0.0005"})
    }
    fn batch(start_ms: i64, end_ms: i64, rows: Vec<serde_json::Value>) -> LedgerBatch {
        LedgerBatch::from_pages(
            scope(),
            LedgerSource::FillFees,
            LedgerWindow { start_ms, end_ms },
            10000,
            vec![LedgerPage {
                start_ms,
                body: serde_json::to_string(&rows).unwrap(),
            }],
            None,
        )
        .unwrap()
    }

    #[test]
    fn ledger_db_atomic_commit_restart_idempotency_cas_and_legacy_state() {
        let mut conn = open_db(std::path::Path::new(":memory:")).unwrap();
        conn.execute(
            "INSERT INTO shadow_state VALUES ('peak_equity','805.651642')",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO trades(trade_id,pnl) VALUES ('existing',123.0)",
            [],
        )
        .unwrap();
        let b = batch(100, 1000, vec![fill(1, 500)]);
        let first = store_account_evidence_batch(&mut conn, &b, None).unwrap();
        assert_eq!(first.revision, 1);
        assert_eq!(first.inserted_events, 1);
        assert!(first.cursor_advanced);
        let saved = serde_json::to_string(&b).unwrap();
        let restart: LedgerBatch = serde_json::from_str(&saved).unwrap();
        assert_eq!(
            store_account_evidence_batch(&mut conn, &restart, None).unwrap(),
            first
        );
        let next = batch(1000, 2000, vec![fill(2, 1500)]);
        assert!(store_account_evidence_batch(&mut conn, &next, None).is_err());
        assert!(store_account_evidence_batch(&mut conn, &next, Some(0)).is_err());
        let second = store_account_evidence_batch(&mut conn, &next, Some(1)).unwrap();
        assert_eq!(second.revision, 2);
        assert_eq!(
            load_account_evidence_checkpoint(&conn, &b.scope, b.source)
                .unwrap()
                .unwrap()
                .query_end_ms,
            Some(2000)
        );
        let peak: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='peak_equity'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(peak, "805.651642");
        assert_eq!(
            conn.query_row(
                "SELECT pnl FROM trades WHERE trade_id='existing'",
                [],
                |r| r.get::<_, f64>(0)
            )
            .unwrap(),
            123.0
        );
        assert_eq!(
            conn.query_row("SELECT COUNT(*) FROM account_evidence_events", [], |r| r
                .get::<_, i64>(0))
                .unwrap(),
            2
        );
    }

    #[test]
    fn ledger_db_failure_rolls_back_events_receipts_and_checkpoint() {
        let mut conn = open_db(std::path::Path::new(":memory:")).unwrap();
        let first = batch(100, 1000, vec![fill(1, 500)]);
        store_account_evidence_batch(&mut conn, &first, None).unwrap();
        conn.execute_batch("CREATE TRIGGER fail_ledger_checkpoint BEFORE UPDATE ON account_evidence_checkpoints BEGIN SELECT RAISE(ABORT,'private injected disk write failure'); END;").unwrap();
        let next = batch(1000, 2000, vec![fill(2, 1500), fill(3, 1600)]);
        assert!(store_account_evidence_batch(&mut conn, &next, Some(1)).is_err());
        for table in ["account_evidence_events", "account_evidence_batches"] {
            assert_eq!(
                conn.query_row(&format!("SELECT COUNT(*) FROM {table}"), [], |r| r
                    .get::<_, i64>(0))
                    .unwrap(),
                1
            );
        }
        assert_eq!(
            load_account_evidence_checkpoint(&conn, &first.scope, first.source)
                .unwrap()
                .unwrap()
                .revision,
            1
        );
        conn.execute_batch("DROP TRIGGER fail_ledger_checkpoint;")
            .unwrap();
        assert_eq!(
            store_account_evidence_batch(&mut conn, &next, Some(1))
                .unwrap()
                .inserted_events,
            2
        );
    }

    #[test]
    fn ledger_db_incomplete_gap_conflict_and_forged_coverage_never_advance() {
        let mut conn = open_db(std::path::Path::new(":memory:")).unwrap();
        let first = batch(100, 1000, vec![fill(1, 500)]);
        store_account_evidence_batch(&mut conn, &first, None).unwrap();
        let mut missing = fill(2, 1500);
        missing.as_object_mut().unwrap().remove("fee");
        let incomplete = batch(1000, 2000, vec![missing]);
        assert!(
            !store_account_evidence_batch(&mut conn, &incomplete, Some(1))
                .unwrap()
                .cursor_advanced
        );
        let gap = batch(2001, 3000, vec![fill(3, 2500)]);
        assert!(
            !store_account_evidence_batch(&mut conn, &gap, Some(2))
                .unwrap()
                .cursor_advanced
        );
        let mut conflict = fill(1, 500);
        conflict["fee"] = serde_json::json!("99");
        let bad = batch(100, 4000, vec![conflict]);
        let receipt = store_account_evidence_batch(&mut conn, &bad, Some(3)).unwrap();
        assert_eq!(receipt.conflicting_ids, vec!["tid:1"]);
        assert!(!receipt.cursor_advanced);
        let stored: String = conn
            .query_row(
                "SELECT payload FROM account_evidence_events WHERE event_id='tid:1'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(
            serde_json::from_str::<LedgerRecord>(&stored)
                .unwrap()
                .amount
                .unwrap()
                .raw(),
            "-0.001"
        );
        let mut forged = incomplete;
        forged.issues.clear();
        assert!(store_account_evidence_batch(&mut conn, &forged, Some(4)).is_err());
        assert_eq!(
            load_account_evidence_checkpoint(&conn, &first.scope, first.source)
                .unwrap()
                .unwrap()
                .query_end_ms,
            Some(1000)
        );
    }

    #[tokio::test]
    async fn ledger_http_to_sqlite_real_pipeline_survives_reopen() {
        use tokio::io::{AsyncReadExt, AsyncWriteExt};
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}/info", listener.local_addr().unwrap());
        let server = tokio::spawn(async move {
            for index in 0..2 {
                let (mut socket, _) = listener.accept().await.unwrap();
                let mut request = Vec::new();
                let (offset, length) = loop {
                    let mut bytes = [0u8; 2048];
                    let n = socket.read(&mut bytes).await.unwrap();
                    assert!(n > 0);
                    request.extend_from_slice(&bytes[..n]);
                    if let Some(end) = request.windows(4).position(|w| w == b"\r\n\r\n") {
                        let headers = String::from_utf8_lossy(&request[..end]);
                        let length = headers
                            .lines()
                            .find_map(|line| {
                                let (key, value) = line.split_once(':')?;
                                key.eq_ignore_ascii_case("content-length")
                                    .then(|| value.trim().parse::<usize>().unwrap())
                            })
                            .unwrap();
                        break (end + 4, length);
                    }
                };
                while request.len() < offset + length {
                    let mut bytes = [0u8; 2048];
                    let n = socket.read(&mut bytes).await.unwrap();
                    assert!(n > 0);
                    request.extend_from_slice(&bytes[..n]);
                }
                let input: serde_json::Value =
                    serde_json::from_slice(&request[offset..offset + length]).unwrap();
                assert_eq!(input["user"], "0x0000000000000000000000000000000000000001");
                let body = if index == 0 {
                    assert_eq!(input["type"], "userAbstraction");
                    serde_json::json!("unifiedAccount")
                } else {
                    assert_eq!(input["type"], "userFillsByTime");
                    assert_eq!(input["endTime"], 1000);
                    serde_json::json!([fill(22, 500)])
                }
                .to_string();
                let output=format!("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",body.len(),body);
                socket.write_all(output.as_bytes()).await.unwrap();
            }
        });
        let client = reqwest::Client::builder().no_proxy().build().unwrap();
        let batch = hl_client::client::read_account_evidence(
            &client,
            &url,
            "testnet",
            "0x0000000000000000000000000000000000000001",
            LedgerSource::FillFees,
            LedgerWindow {
                start_ms: 100,
                end_ms: 1000,
            },
        )
        .await
        .unwrap();
        server.await.unwrap();
        assert!(batch.cursor_eligible(), "{:?}", batch.traversal);
        let root = std::env::temp_dir().join(format!("xnlh-ledger-{}", std::process::id()));
        std::fs::create_dir_all(&root).unwrap();
        let path = root.join("ledger.db");
        let mut conn = open_db(&path).unwrap();
        let receipt = store_account_evidence_batch(&mut conn, &batch, None).unwrap();
        drop(conn);
        let mut conn = open_db(&path).unwrap();
        let checkpoint = load_account_evidence_checkpoint(&conn, &batch.scope, batch.source)
            .unwrap()
            .unwrap();
        assert_eq!(checkpoint.revision, 1);
        assert_eq!(checkpoint.query_end_ms, Some(1000));
        assert_eq!(
            store_account_evidence_batch(&mut conn, &batch, None).unwrap(),
            receipt
        );
        assert_eq!(
            conn.query_row("SELECT COUNT(*) FROM account_evidence_events", [], |r| r
                .get::<_, i64>(0))
                .unwrap(),
            1
        );
        drop(conn);
        std::fs::remove_file(&path).unwrap();
        std::fs::remove_dir(&root).unwrap();
    }

    #[test]
    fn ledger_db_real_connection_lock_and_stale_writer_do_not_commit() {
        let root = std::env::temp_dir().join(format!("xnlh-ledger-lock-{}", std::process::id()));
        std::fs::create_dir_all(&root).unwrap();
        let path = root.join("private.db");
        let mut a = open_db(&path).unwrap();
        let first = batch(100, 1000, vec![fill(1, 500)]);
        store_account_evidence_batch(&mut a, &first, None).unwrap();
        let mut b = open_db(&path).unwrap();
        b.busy_timeout(std::time::Duration::ZERO).unwrap();
        let lock = a
            .transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)
            .unwrap();
        let next = batch(1000, 2000, vec![fill(2, 1500)]);
        assert!(store_account_evidence_batch(&mut b, &next, Some(1)).is_err());
        lock.commit().unwrap();
        store_account_evidence_batch(&mut a, &next, Some(1)).unwrap();
        let late = batch(2000, 3000, vec![fill(3, 2500)]);
        assert!(store_account_evidence_batch(&mut b, &late, Some(1)).is_err());
        assert_eq!(
            load_account_evidence_checkpoint(&b, &first.scope, first.source)
                .unwrap()
                .unwrap()
                .revision,
            2
        );
        drop(a);
        drop(b);
        std::fs::remove_file(path).unwrap();
        std::fs::remove_dir(root).unwrap();
    }

    #[test]
    fn ledger_db_late_damage_requires_full_revalidation_and_scope_isolation() {
        let mut c = open_db(std::path::Path::new(":memory:")).unwrap();
        let first = batch(100, 1000, vec![fill(1, 500)]);
        store_account_evidence_batch(&mut c, &first, None).unwrap();
        let mut raw = fill(2, 700);
        raw["fee"] = serde_json::json!("NaN");
        let damaged = batch(500, 900, vec![raw]);
        store_account_evidence_batch(&mut c, &damaged, Some(1)).unwrap();
        let state = load_account_evidence_checkpoint(&c, &first.scope, first.source)
            .unwrap()
            .unwrap();
        assert_eq!(state.query_end_ms, Some(1000));
        assert!(state.needs_revalidation);
        let next = batch(1000, 2000, vec![fill(3, 1500)]);
        let receipt = store_account_evidence_batch(&mut c, &next, Some(2)).unwrap();
        assert!(!receipt.cursor_advanced);
        assert!(receipt
            .cursor_blocked_reason
            .unwrap()
            .contains("requires revalidation"));
        let full = batch(100, 2000, vec![fill(1, 500), fill(3, 1500)]);
        assert!(
            store_account_evidence_batch(&mut c, &full, Some(3))
                .unwrap()
                .cursor_advanced
        );
        assert!(
            !load_account_evidence_checkpoint(&c, &first.scope, first.source)
                .unwrap()
                .unwrap()
                .needs_revalidation
        );
        let mut other = first.clone();
        other.scope.account = "0x0000000000000000000000000000000000000002".into();
        store_account_evidence_batch(&mut c, &other, None).unwrap();
        assert_eq!(
            load_account_evidence_checkpoint(&c, &other.scope, other.source)
                .unwrap()
                .unwrap()
                .revision,
            1
        );
        let mut unsupported = other.clone();
        unsupported.scope.abstraction = serde_json::json!("new-mode");
        assert!(store_account_evidence_batch(&mut c, &unsupported, None).is_err());
        // cannot forge derived status
    }

    #[test]
    fn ledger_db_later_empty_response_cannot_erase_known_execution() {
        let mut c = open_db(std::path::Path::new(":memory:")).unwrap();
        let first = batch(100, 1000, vec![fill(1, 500)]);
        store_account_evidence_batch(&mut c, &first, None).unwrap();
        let empty = batch(100, 1000, vec![]);
        let receipt = store_account_evidence_batch(&mut c, &empty, Some(1)).unwrap();
        assert_eq!(receipt.conflicting_ids, vec!["tid:1"]);
        assert!(receipt.cursor_blocked_reason.is_some());
        assert!(
            load_account_evidence_checkpoint(&c, &first.scope, first.source)
                .unwrap()
                .unwrap()
                .needs_revalidation
        );
        let restored = store_account_evidence_batch(&mut c, &first, None).unwrap();
        assert_eq!(restored.revision, 1); // historical replay receipt is not a new successful reconciliation
        assert!(
            load_account_evidence_checkpoint(&c, &first.scope, first.source)
                .unwrap()
                .unwrap()
                .needs_revalidation
        );
    }
}

#[cfg(test)]
mod cost_sidecar_tests {
    use super::*;
    use crate::cost_attribution::{self, CostInput, FeeConclusion, ObservedBatch};
    use hl_client::models::{LedgerBatch, LedgerPage, LedgerSource, LedgerWindow};
    use serde_json::{json, Value};

    fn fixture(conn: &mut Connection) -> (CostInput, i64) {
        let now = Utc::now().timestamp_millis();
        let base = (now - 120_000) / 1000 * 1000;
        let mut input = cost_attribution::tests::complete();
        input.entry_time_ms += base;
        input.through_ms += base;
        for e in &mut input.exits {
            e.entry_time_ms += base;
            e.exit_time_ms += base;
        }
        let mut raw: Vec<Value> =
            serde_json::from_str(&input.batches[0].batch.pages[0].body).unwrap();
        for fill in &mut raw {
            fill["time"] = json!(fill["time"].as_i64().unwrap() + base);
        }
        input.batches = vec![ObservedBatch {
            order: 1,
            batch: LedgerBatch::from_pages(
                input.scope.clone(),
                LedgerSource::FillFees,
                LedgerWindow {
                    start_ms: base + 1000,
                    end_ms: base + 9000,
                },
                base + 10000,
                vec![LedgerPage {
                    start_ms: base + 1000,
                    body: serde_json::to_string(&raw).unwrap(),
                }],
                None,
            )
            .unwrap(),
            conflicting_ids: vec![],
        }];
        let time = DateTime::from_timestamp_millis(input.entry_time_ms)
            .unwrap()
            .to_rfc3339();
        commit_entry_fill_tx(
            conn,
            &EntryFillCommit {
                symbol: "CRWV",
                trade_id: &input.lifecycle_id,
                direction: 1,
                fill_sz: 2.,
                fill_px: 100.,
                sl_pct: 0.02,
                entry_time: &time,
                today_period: "test",
                last_sig_key: "signal_test",
                delete_inflight: true,
            },
        )
        .unwrap();
        for exit in &input.exits {
            let entry = DateTime::from_timestamp_millis(exit.entry_time_ms)
                .unwrap()
                .format("%Y-%m-%d %H:%M:%S")
                .to_string();
            let end = DateTime::from_timestamp_millis(exit.exit_time_ms)
                .unwrap()
                .format("%Y-%m-%d %H:%M:%S")
                .to_string();
            quant_core::ledger::LiveTradeRecord {
                ts: end.clone(),
                trade_id: exit.trade_id.clone(),
                symbol: "CRWV".into(),
                direction: "LONG".into(),
                alpha_name: "fixture".into(),
                entry_price: 100.,
                exit_price: exit.price.as_f64(),
                entry_time: entry,
                exit_time: end.clone(),
                exit_type: "timeout".into(),
                pnl: 1.,
                pnl_pct: 0.01,
                fee_total: 999.,
                score: 1.,
                confidence: 1.,
                reason: "legacy fee must not change".into(),
                signal_period: "test".into(),
                funding_paid: 0.,
                signal_open_price: 100.,
            }
            .insert(conn)
            .unwrap();
            insert_event(
                conn,
                &end,
                "position_closed",
                Some("CRWV"),
                Some(&exit.trade_id),
                Some(&json!({"size":exit.quantity,"exit_px":exit.price}).to_string()),
            )
            .unwrap();
        }
        store_account_evidence_batch(conn, &input.batches[0].batch, None).unwrap();
        (input, now)
    }
    fn conn() -> Connection {
        open_db(std::path::Path::new(":memory:")).unwrap()
    }
    fn head(c: &Connection) -> FeeConclusion {
        let raw: String = c
            .query_row(
                "SELECT payload FROM account_cost_heads WHERE lifecycle_id='TRD_OPEN'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        serde_json::from_str(&raw).unwrap()
    }
    fn count(c: &Connection, table: &str) -> i64 {
        c.query_row(&format!("SELECT COUNT(*) FROM {table}"), [], |r| r.get(0))
            .unwrap()
    }
    fn business(c: &Connection) -> String {
        let mut all = Vec::new();
        for table in [
            "shadow_state",
            "trades",
            "event_log",
            "pool_symbols",
            "equity",
            "position_snapshots",
        ] {
            let mut q = c
                .prepare(&format!("SELECT * FROM {table} ORDER BY rowid"))
                .unwrap();
            let n = q.column_count();
            all.push(
                q.query_map([], |r| {
                    Ok((0..n)
                        .map(|i| format!("{:?}", r.get_ref(i).unwrap()))
                        .collect::<Vec<_>>())
                })
                .unwrap()
                .collect::<rusqlite::Result<Vec<_>>>()
                .unwrap(),
            );
        }
        serde_json::to_string(&all).unwrap()
    }
    fn pnl_fixture_in(mut c: Connection, rebate: bool, short: bool) -> (Connection, CostWork, i64) {
        let (mut input, now) = fixture(&mut c);
        input.direction = if short { -1 } else { 1 };
        input.exits[0].price =
            quant_core::Price::new(100. + 0.05 * f64::from(input.direction)).unwrap();
        let b = &input.batches[0].batch;
        let mut raw: Vec<Value> = serde_json::from_str(&b.pages[0].body).unwrap();
        raw[0]["fee"] = json!(if rebate { "-0.20" } else { "0.20" });
        for (index, fill) in raw.iter_mut().enumerate() {
            let opening = index == 0;
            fill["side"] = json!(if opening == !short { "B" } else { "A" });
            fill["dir"] = json!(match (opening, short) {
                (true, false) => "Open Long",
                (true, true) => "Open Short",
                (false, false) => "Close Long",
                (false, true) => "Close Short",
            });
            fill["startPosition"] = json!(format!(
                "{}",
                [0., 2., 1.5][index] * f64::from(input.direction)
            ));
            if !opening {
                fill["px"] = json!(input.exits[index - 1].price.as_f64().to_string());
            }
        }
        let batch = LedgerBatch::from_pages(
            input.scope.clone(),
            LedgerSource::FillFees,
            b.window.clone(),
            b.collected_at_ms,
            vec![LedgerPage {
                start_ms: b.window.start_ms,
                body: serde_json::to_string(&raw).unwrap(),
            }],
            None,
        )
        .unwrap();
        // Finish construction of this private source before any head/decision is created.
        c.execute_batch("DELETE FROM account_evidence_batches;DELETE FROM account_evidence_events;DELETE FROM account_evidence_checkpoints;").unwrap();
        store_account_evidence_batch(&mut c, &batch, None).unwrap();
        let opened: String = c
            .query_row(
                "SELECT data FROM event_log WHERE event_type='position_opened'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        let mut opened: Value = serde_json::from_str(&opened).unwrap();
        opened["direction"] = json!(input.direction);
        c.execute(
            "UPDATE event_log SET data=?1 WHERE event_type='position_opened'",
            [opened.to_string()],
        )
        .unwrap();
        let mut losses = 0;
        for exit in &input.exits {
            let entry = DateTime::from_timestamp_millis(exit.entry_time_ms)
                .unwrap()
                .format("%Y-%m-%d %H:%M:%S")
                .to_string();
            let end = DateTime::from_timestamp_millis(exit.exit_time_ms)
                .unwrap()
                .format("%Y-%m-%d %H:%M:%S")
                .to_string();
            let gross =
                (exit.price.as_f64() - 100.) * exit.quantity.as_f64() * f64::from(input.direction);
            let fee =
                (100. + exit.price.as_f64()) * exit.quantity.as_f64() * crate::config::FEE_TAKER;
            let net = gross - fee;
            let trade = quant_core::ledger::LiveTradeRecord {
                ts: end.clone(),
                trade_id: exit.trade_id.clone(),
                symbol: "CRWV".into(),
                direction: if short { "SHORT" } else { "LONG" }.into(),
                alpha_name: "fixture".into(),
                entry_price: 100.,
                exit_price: exit.price.as_f64(),
                entry_time: entry,
                exit_time: end,
                exit_type: "timeout".into(),
                pnl: net,
                pnl_pct: net / (100. * exit.quantity.as_f64()),
                fee_total: fee,
                score: 1.,
                confidence: 1.,
                reason: "legacy fee must not change".into(),
                signal_period: "test".into(),
                funding_paid: 0.,
                signal_open_price: 100.,
            };
            c.execute("UPDATE trades SET direction=?2,exit_price=?3,pnl=?4,pnl_pct=?5,fee_total=?6 WHERE trade_id=?1",
                params![trade.trade_id,trade.direction,trade.exit_price,trade.pnl,trade.pnl_pct,trade.fee_total]).unwrap();
            c.execute(
                "UPDATE event_log SET data=?2 WHERE event_type='position_closed' AND trade_id=?1",
                params![
                    trade.trade_id,
                    json!({"size":exit.quantity,"exit_px":exit.price}).to_string()
                ],
            )
            .unwrap();
            let next = if net < 0. { losses + 1 } else { 0 };
            set_shadow_str(&c, "consecutive_losses", &next.to_string()).unwrap();
            let audit = RiskDecisionAudit::new(
                &trade,
                exit.quantity,
                RiskAuditScope::Bound(input.scope.clone()),
                RiskTransition {
                    before: losses,
                    after: next,
                    write: RiskStateWrite::Persisted,
                },
                RiskDecisionMode::Immediate,
                RiskCommitMode::LegacySeparateWrites,
                DateTime::from_timestamp_millis(now).unwrap(),
            )
            .unwrap();
            store_risk_decision(&c, &audit).unwrap();
            losses = next;
        }
        let work = prepare_cost_work(&mut c, &input.scope, now).unwrap();
        assert!(
            work.input.unavailable.is_none(),
            "{:?}",
            work.input.unavailable
        );
        (c, work, now)
    }
    fn pnl_items(
        conn: &Connection,
        input: &crate::cost_attribution::CostInput,
    ) -> Vec<crate::cost_attribution::DecisionFeeComparisonItem> {
        let (_, report) = read_cost_comparison(conn, input);
        match report {
            crate::cost_attribution::RiskFeeComparisonRead::Recorded { items, .. } => items,
            other => panic!("{other:?}"),
        }
    }
    fn pnl_all_tables(c: &Connection) -> String {
        let names = c
            .prepare("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
            .unwrap()
            .query_map([], |r| r.get::<_, String>(0))
            .unwrap()
            .collect::<rusqlite::Result<Vec<_>>>()
            .unwrap();
        let mut all = Vec::new();
        for name in names {
            let mut q = c
                .prepare(&format!(
                    "SELECT * FROM \"{}\" ORDER BY rowid",
                    name.replace('"', "\"\"")
                ))
                .unwrap();
            let n = q.column_count();
            let rows = q
                .query_map([], |r| {
                    Ok((0..n)
                        .map(|i| format!("{:?}", r.get_ref(i).unwrap()))
                        .collect::<Vec<_>>())
                })
                .unwrap()
                .collect::<rusqlite::Result<Vec<_>>>()
                .unwrap();
            all.push((name, rows));
        }
        serde_json::to_string(&all).unwrap()
    }
    #[test]
    fn pnl_comparison_real_producer_handles_partial_long_short_and_rebates() {
        use crate::cost_attribution::DecisionFeeComparisonItem;
        for (rebate, short) in [(false, false), (true, false), (false, true), (true, true)] {
            let (mut c, work, _) = pnl_fixture_in(conn(), rebate, short);
            let original = business(&c);
            let summary = commit_cost_work(
                &mut c,
                &work,
                crate::cost_attribution::evaluate(&work.input),
            )
            .unwrap();
            assert!(
                summary.contains("risk comparison")
                    && summary.contains("compared=2")
                    && summary.contains("loss_sign_changes=1"),
                "{summary}"
            );
            assert!(
                summary.contains("decision_net")
                    && summary.contains("fee_adjusted_pnl_excluding_funding"),
                "{summary}"
            );
            let before = pnl_all_tables(&c);
            let result = pnl_items(&c, &work.input);
            assert_eq!(result.len(), 2);
            for (index, item) in result.into_iter().enumerate() {
                let DecisionFeeComparisonItem::Compared(v) = item else {
                    panic!("{item:?}")
                };
                assert_eq!(v.quantity.as_f64(), [0.5, 1.5][index]);
                assert!(
                    (f64::from(v.allocated_opening_fee)
                        - [0.05, 0.15][index] * if rebate { -1. } else { 1. })
                    .abs()
                        < 1e-12
                );
                assert_eq!(
                    v.loss_sign_changed,
                    if rebate { index == 1 } else { index == 0 }
                );
                assert_eq!(v.risk_use, crate::cost_attribution::CostRiskUse::Ineligible);
                assert_eq!(
                    v.funding,
                    crate::cost_attribution::FundingEvidence::NotAttributed
                );
                assert_eq!(
                    v.settlement,
                    crate::cost_attribution::SettlementEvidence::Unproven
                );
            }
            assert_eq!(business(&c), original);
            assert_eq!(pnl_all_tables(&c), before);
            let retry =
                prepare_cost_work(&mut c, &work.input.scope, work.attempted_at_ms + 1).unwrap();
            let summary = commit_cost_work(
                &mut c,
                &retry,
                crate::cost_attribution::evaluate(&retry.input),
            )
            .unwrap();
            assert!(summary.contains("compared=2"), "{summary}");
            assert_eq!(count(&c, "account_cost_revisions"), 1);
        }
    }
    #[test]
    fn pnl_comparison_context_and_current_trade_mismatch_never_pass() {
        use crate::cost_attribution::{DecisionFeeComparisonItem, RiskFeeComparisonRead};
        let (mut c, work, _) = pnl_fixture_in(conn(), false, false);
        commit_cost_work(
            &mut c,
            &work,
            crate::cost_attribution::evaluate(&work.input),
        )
        .unwrap();
        for mutation in [
            "scope",
            "lifecycle",
            "direction",
            "quantity",
            "price",
            "time",
        ] {
            let mut input = work.input.clone();
            match mutation {
                "scope" => {
                    input.scope.account = "0x0000000000000000000000000000000000000002".into()
                }
                "lifecycle" => input.lifecycle_id = "OTHER".into(),
                "direction" => input.direction = -1,
                "quantity" => input.open_quantity = 9.,
                "price" => input.exits[0].price = quant_core::Price::new(999.).unwrap(),
                _ => input.entry_time_ms += 1000,
            }
            assert!(
                matches!(
                    read_cost_comparison(&c, &input).1,
                    RiskFeeComparisonRead::Unavailable { .. }
                ),
                "{mutation}"
            );
        }
        c.execute(
            "UPDATE trades SET reason='later edit' WHERE trade_id='TRD_CLOSE1'",
            [],
        )
        .unwrap();
        let items = pnl_items(&c, &work.input);
        assert!(
            matches!(&items[0],DecisionFeeComparisonItem::Unavailable{reason,..} if reason.contains("current trade binding"))
        );
        assert!(matches!(&items[1], DecisionFeeComparisonItem::Compared(_)));
    }
    #[test]
    fn pnl_comparison_revision_retraction_does_not_reuse_old_results() {
        use crate::cost_attribution::RiskFeeComparisonRead;
        let (mut c, work, now) = pnl_fixture_in(conn(), false, false);
        run_cost_attribution(&mut c, &work.input.scope, now);
        assert_eq!(pnl_items(&c, &work.input).len(), 2);
        let old = business(&c);
        let b = &work.input.batches[0].batch;
        let mut raw: Vec<Value> = serde_json::from_str(&b.pages[0].body).unwrap();
        raw[0]["fee"] = json!("0.99");
        let changed = LedgerBatch::from_pages(
            work.input.scope.clone(),
            LedgerSource::FillFees,
            b.window.clone(),
            b.collected_at_ms + 1000,
            vec![LedgerPage {
                start_ms: b.window.start_ms,
                body: serde_json::to_string(&raw).unwrap(),
            }],
            None,
        )
        .unwrap();
        store_account_evidence_batch(&mut c, &changed, Some(1)).unwrap();
        let summary = run_cost_attribution(&mut c, &work.input.scope, now + 1);
        assert!(summary.contains("risk comparison unavailable"), "{summary}");
        assert!(matches!(
            read_cost_comparison(&c, &work.input).1,
            RiskFeeComparisonRead::Unavailable { .. }
        ));
        assert_eq!(business(&c), old);
        assert_eq!(count(&c, "account_cost_revisions"), 2);
    }
    fn pnl_replace_audit(c: &Connection, id: &str, mutate: impl FnOnce(&mut Value)) {
        use sha2::Digest;
        let raw: String = c
            .query_row(
                "SELECT payload FROM risk_decision_audit WHERE trade_id=?1",
                [id],
                |r| r.get(0),
            )
            .unwrap();
        let mut value: Value = serde_json::from_str(&raw).unwrap();
        mutate(&mut value);
        let raw = value.to_string();
        let digest = format!("{:x}", sha2::Sha256::digest(raw.as_bytes()));
        c.execute(
            "UPDATE risk_decision_audit SET payload=?2,sha256=?3 WHERE trade_id=?1",
            params![id, raw, digest],
        )
        .unwrap();
    }
    #[test]
    fn pnl_comparison_preserves_memory_only_and_replayed_decision_metadata() {
        use crate::cost_attribution::{ComparisonDecisionMode, DecisionFeeComparisonItem};
        let (mut c, work, _) = pnl_fixture_in(conn(), false, false);
        commit_cost_work(
            &mut c,
            &work,
            crate::cost_attribution::evaluate(&work.input),
        )
        .unwrap();
        pnl_replace_audit(&c, "TRD_CLOSE2", |v| {
            v["transition"]["write"] = json!({"MemoryOnly":{"error":"private failure fixture"}});
            v["risk_store"] = json!({"Different":{"raw":"0"}});
        });
        let items = pnl_items(&c, &work.input);
        let DecisionFeeComparisonItem::Compared(v) = &items[1] else {
            panic!("{:?}", items[1])
        };
        assert!(matches!(
            v.transition.write,
            RiskStateWrite::MemoryOnly { .. }
        ));
        assert!(!v.risk_store_matched_at_decision);
        assert_eq!(v.transition.after, 1);
        assert_eq!(v.decision_mode, ComparisonDecisionMode::Immediate);
        let original = load_risk_decision(&c, "TRD_CLOSE1").unwrap().unwrap();
        let net = original.trade.pnl;
        let time = original.trade.exit_time;
        pnl_replace_audit(&c, "TRD_CLOSE1", |v| {
            v["mode"] = json!({"ExecutionTailReplay":{
            "anchor_row":0,"anchor_id":null,"anchor_losses":0,"before":[],
            "after":[{"row_id":1,"trade_id":"TRD_CLOSE1","exit_time_utc":time,"net_pnl":net}]}})
        });
        let items = pnl_items(&c, &work.input);
        let DecisionFeeComparisonItem::Compared(v) = &items[0] else {
            panic!("{:?}", items[0])
        };
        assert!(matches!(
            v.decision_mode,
            ComparisonDecisionMode::ExecutionTailReplay {
                before_rows: 0,
                after_rows: 1,
                ..
            }
        ));
    }
    #[test]
    fn pnl_comparison_corrupt_unbound_and_mismatched_decisions_remain_unknown() {
        use crate::cost_attribution::DecisionFeeComparisonItem;
        for kind in [
            "unbound",
            "other_scope",
            "other_dex",
            "direction",
            "quantity",
            "price",
            "time",
            "nan",
            "version",
            "digest",
            "missing",
        ] {
            let (mut c, work, _) = pnl_fixture_in(conn(), false, false);
            commit_cost_work(
                &mut c,
                &work,
                crate::cost_attribution::evaluate(&work.input),
            )
            .unwrap();
            if kind == "missing" {
                c.execute(
                    "DELETE FROM risk_decision_audit WHERE trade_id='TRD_CLOSE1'",
                    [],
                )
                .unwrap();
            } else if kind == "digest" {
                c.execute(
                    "UPDATE risk_decision_audit SET sha256='bad' WHERE trade_id='TRD_CLOSE1'",
                    [],
                )
                .unwrap();
            } else {
                pnl_replace_audit(&c, "TRD_CLOSE1", |v| match kind {
                    "unbound" => v["scope"] = json!("Unbound"),
                    "other_scope" => {
                        v["scope"]["Bound"]["account"] =
                            json!("0x0000000000000000000000000000000000000002")
                    }
                    "other_dex" => v["trade"]["symbol"] = json!("flx:CRWV"),
                    "direction" => v["trade"]["direction"] = json!("SHORT"),
                    "quantity" => v["quantity"] = json!(99),
                    "price" => v["trade"]["entry_price"] = json!(999),
                    "time" => v["trade"]["exit_time"] = json!("2000-01-01 00:00:00"),
                    "nan" => v["gross_pnl"] = json!("NaN"),
                    _ => v["version"] = json!(99),
                });
            }
            let before = pnl_all_tables(&c);
            let items = pnl_items(&c, &work.input);
            assert!(
                matches!(&items[0], DecisionFeeComparisonItem::Unavailable { .. }),
                "{kind}"
            );
            assert!(
                matches!(&items[1], DecisionFeeComparisonItem::Compared(_)),
                "{kind}"
            );
            assert_eq!(pnl_all_tables(&c), before);
        }
    }
    #[test]
    fn pnl_comparison_valid_but_wrong_execution_cannot_borrow_a_fee_slice() {
        use crate::cost_attribution::DecisionFeeComparisonItem;
        for kind in [
            "quantity",
            "opening_price",
            "exit_price",
            "direction",
            "dex",
            "entry_time",
            "exit_time",
        ] {
            let (mut c, work, _) = pnl_fixture_in(conn(), false, false);
            commit_cost_work(
                &mut c,
                &work,
                crate::cost_attribution::evaluate(&work.input),
            )
            .unwrap();
            let old = load_risk_decision(&c, "TRD_CLOSE1").unwrap().unwrap();
            let mut trade = old.trade;
            let mut qty = old.quantity;
            match kind {
                "quantity" => qty = quant_core::Quantity::new(0.25).unwrap(),
                "opening_price" => trade.entry_price = 99.,
                "exit_price" => trade.exit_price = 101.,
                "direction" => trade.direction = "SHORT".into(),
                "dex" => trade.symbol = "flx:CRWV".into(),
                "entry_time" => {
                    trade.entry_time = (old.decided_at - chrono::Duration::hours(1))
                        .format("%Y-%m-%d %H:%M:%S")
                        .to_string()
                }
                _ => {
                    trade.exit_time =
                        DateTime::from_timestamp_millis(work.input.exits[0].exit_time_ms - 1000)
                            .unwrap()
                            .format("%Y-%m-%d %H:%M:%S")
                            .to_string()
                }
            }
            let gross = (trade.exit_price - trade.entry_price)
                * qty.as_f64()
                * if trade.direction == "LONG" { 1. } else { -1. };
            trade.fee_total =
                (trade.entry_price + trade.exit_price) * qty.as_f64() * crate::config::FEE_TAKER;
            trade.pnl = gross - trade.fee_total;
            trade.pnl_pct = trade.pnl / (trade.entry_price * qty.as_f64());
            c.execute("DELETE FROM trades WHERE trade_id=?1", [&trade.trade_id])
                .unwrap();
            trade.insert(&c).unwrap();
            c.execute(
                "DELETE FROM risk_decision_audit WHERE trade_id=?1",
                [&trade.trade_id],
            )
            .unwrap();
            let after = if trade.pnl < 0. { 1 } else { 0 };
            set_shadow_str(&c, "consecutive_losses", &after.to_string()).unwrap();
            let audit = RiskDecisionAudit::new(
                &trade,
                qty,
                old.scope,
                RiskTransition {
                    before: 0,
                    after,
                    write: RiskStateWrite::Persisted,
                },
                RiskDecisionMode::Immediate,
                RiskCommitMode::LegacySeparateWrites,
                old.decided_at,
            )
            .unwrap();
            store_risk_decision(&c, &audit).unwrap();
            assert_eq!(bind_risk_trade(&c, &trade), RiskTradeBinding::Matched);
            let items = pnl_items(&c, &work.input);
            assert!(
                matches!(&items[0],DecisionFeeComparisonItem::Unavailable{reason,..} if reason.contains("comparison")),
                "{kind}: {:?}",
                items[0]
            );
        }
    }
    #[test]
    fn pnl_comparison_valid_head_payload_still_needs_exact_evaluated_input() {
        use crate::cost_attribution::RiskFeeComparisonRead;
        let (mut c, work, _) = pnl_fixture_in(conn(), false, false);
        commit_cost_work(
            &mut c,
            &work,
            crate::cost_attribution::evaluate(&work.input),
        )
        .unwrap();
        let mut raw: Value = serde_json::to_value(head(&c)).unwrap();
        raw["opening_fee"] = json!(0.4);
        raw["slices"][0]["opening_fee"] = json!(0.1);
        raw["slices"][1]["opening_fee"] = json!(0.3);
        let raw = raw.to_string();
        c.execute("UPDATE account_cost_heads SET payload=?1", [&raw])
            .unwrap();
        c.execute("UPDATE account_cost_revisions SET payload=?1", [&raw])
            .unwrap();
        assert!(matches!(
            read_cost_evidence(&c, &work.input.scope, &work.input.lifecycle_id),
            crate::cost_attribution::CostEvidenceRead::Recorded(_)
        ));
        assert!(
            matches!(read_cost_comparison(&c,&work.input).1,RiskFeeComparisonRead::Unavailable{reason} if reason.contains("evaluated input"))
        );
    }
    #[test]
    fn pnl_comparison_readonly_wal_snapshot_and_restart_preserve_versions() {
        use crate::cost_attribution::{DecisionFeeComparisonItem, RiskFeeComparisonRead};
        let path = std::env::temp_dir().join(format!(
            "pnl_comparison_{}_{}.db",
            std::process::id(),
            Utc::now().timestamp_nanos_opt().unwrap()
        ));
        let (mut c, work, _) = pnl_fixture_in(open_db(&path).unwrap(), false, false);
        c.pragma_update(None, "journal_mode", "WAL").unwrap();
        commit_cost_work(
            &mut c,
            &work,
            crate::cost_attribution::evaluate(&work.input),
        )
        .unwrap();
        drop(c);
        let c =
            Connection::open_with_flags(&path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let tx = c.unchecked_transaction().unwrap();
        tx.query_row("SELECT COUNT(*) FROM account_cost_heads", [], |r| {
            r.get::<_, i64>(0)
        })
        .unwrap();
        let writer = Connection::open(&path).unwrap();
        writer.execute_batch("BEGIN IMMEDIATE;INSERT INTO account_cost_revisions(scope,lifecycle_id,revision,input_digest,payload,created_at) SELECT scope,lifecycle_id,2,input_digest,payload,'2026-10-25 00:00:00' FROM account_cost_heads;UPDATE account_cost_heads SET revision=2;UPDATE trades SET reason='concurrent change' WHERE trade_id='TRD_CLOSE1';COMMIT;").unwrap();
        let (_, old) = read_cost_comparison(&tx, &work.input);
        let RiskFeeComparisonRead::Recorded { identity, items } = old else {
            panic!("{old:?}")
        };
        assert_eq!(identity.revision, 1);
        assert!(items
            .iter()
            .all(|v| matches!(v, DecisionFeeComparisonItem::Compared(_))));
        assert!(!c.is_autocommit(), "reader must not end caller transaction");
        tx.commit().unwrap();
        let before = pnl_all_tables(&c);
        let bytes = std::fs::read(&path).unwrap();
        let (_, new) = read_cost_comparison(&c, &work.input);
        let RiskFeeComparisonRead::Recorded { identity, items } = new else {
            panic!("{new:?}")
        };
        assert_eq!(identity.revision, 2);
        assert!(matches!(
            &items[0],
            DecisionFeeComparisonItem::Unavailable { .. }
        ));
        assert!(matches!(&items[1], DecisionFeeComparisonItem::Compared(_)));
        assert!(c.is_autocommit());
        assert_eq!(pnl_all_tables(&c), before);
        assert_eq!(std::fs::read(&path).unwrap(), bytes);
        drop(writer);
        drop(c);
        let _ = std::fs::remove_file(&path);
        for suffix in ["-wal", "-shm"] {
            let _ = std::fs::remove_file(format!("{}{suffix}", path.display()));
        }
    }
    #[test]
    fn pnl_comparison_oversized_audits_fail_before_payload_materialization() {
        use crate::cost_attribution::DecisionFeeComparisonItem;
        let (mut c, work, _) = pnl_fixture_in(conn(), false, false);
        commit_cost_work(
            &mut c,
            &work,
            crate::cost_attribution::evaluate(&work.input),
        )
        .unwrap();
        c.execute("UPDATE risk_decision_audit SET payload=zeroblob(9*1024*1024) WHERE trade_id='TRD_CLOSE1'",[]).unwrap();
        let items = pnl_items(&c, &work.input);
        assert!(items.iter().all(|v|matches!(v,DecisionFeeComparisonItem::Unavailable{reason,..} if reason.contains("budget"))));
    }

    #[test]
    fn pnl_comparison_damaged_audit_schema_rejects_duplicate_decisions() {
        use crate::cost_attribution::DecisionFeeComparisonItem;
        let (mut c, work, _) = pnl_fixture_in(conn(), false, false);
        commit_cost_work(
            &mut c,
            &work,
            crate::cost_attribution::evaluate(&work.input),
        )
        .unwrap();
        c.execute_batch("CREATE TABLE audit_copy AS SELECT * FROM risk_decision_audit;DROP TABLE risk_decision_audit;ALTER TABLE audit_copy RENAME TO risk_decision_audit;INSERT INTO risk_decision_audit SELECT * FROM risk_decision_audit WHERE trade_id='TRD_CLOSE1';").unwrap();
        let items = pnl_items(&c, &work.input);
        assert!(
            matches!(&items[0],DecisionFeeComparisonItem::Unavailable{reason,..} if reason.contains("ambiguous")),
            "{:?}",
            items[0]
        );
        assert!(matches!(&items[1], DecisionFeeComparisonItem::Compared(_)));
    }

    #[test]
    fn pnl_comparison_absent_legacy_tables_stay_absent_and_readonly() {
        let c = conn();
        let input = crate::cost_attribution::tests::input();
        let before = pnl_all_tables(&c);
        let text = cost_report_summary(&c, &input);
        assert!(text.contains("risk comparison unavailable"));
        assert_eq!(pnl_all_tables(&c), before);
        assert!(c.is_autocommit());
        assert_eq!(
            c.query_row(
                "SELECT COUNT(*) FROM sqlite_master WHERE name='risk_decision_audit'",
                [],
                |r| r.get::<_, i64>(0)
            )
            .unwrap(),
            0
        );
    }

    #[test]
    fn pnl_comparison_real_summary_exposes_missing_original_decision() {
        let mut c = conn();
        let (input, now) = fixture(&mut c);
        let before = business(&c);
        let summary = run_cost_attribution(&mut c, &input.scope, now);
        assert!(summary.contains("fees-only"), "{summary}");
        assert!(
            summary.contains("risk comparison") && summary.contains("missing risk decision"),
            "{summary}"
        );
        assert_eq!(business(&c), before);
        let after = business(&c);
        let summary = run_cost_attribution(&mut c, &input.scope, now + 1);
        assert!(summary.contains("risk comparison"), "{summary}");
        assert_eq!(business(&c), after);
    }

    #[test]
    fn cost_sqlite_real_entry_trade_evidence_to_head_and_replay() {
        let mut c = conn();
        let (input, now) = fixture(&mut c);
        let before = business(&c);
        let work = prepare_cost_work(&mut c, &input.scope, now).unwrap();
        assert!(
            work.input.unavailable.is_none(),
            "{:?}",
            work.input.unavailable
        );
        let result = cost_attribution::evaluate(&work.input);
        assert!(
            matches!(result, FeeConclusion::FeesOnly { .. }),
            "{result:?}"
        );
        assert!(commit_cost_work(&mut c, &work, result.clone())
            .unwrap()
            .contains("fees-only"));
        assert_eq!(head(&c), result);
        assert_eq!(count(&c, "account_cost_claims"), 3);
        // Lost reply: same source snapshot can be retried only with its current CAS revision.
        let mut replay = prepare_cost_work(&mut c, &input.scope, now).unwrap();
        assert_eq!(replay.digest, work.digest);
        assert!(
            commit_cost_work(&mut c, &replay, cost_attribution::evaluate(&replay.input)).is_ok()
        );
        assert_eq!(count(&c, "account_cost_revisions"), 1);
        assert_eq!(business(&c), before);
        replay.expected_revision = 0;
        assert!(commit_cost_work(&mut c, &replay, result).is_err());
    }
    #[test]
    fn cost_sqlite_failed_sidecar_keeps_raw_evidence_and_rolls_back_all_cost_writes() {
        let mut c = conn();
        let (input, now) = fixture(&mut c);
        let before = business(&c);
        initialize_cost_tables(&c).unwrap();
        c.execute_batch("CREATE TRIGGER fail_cost BEFORE INSERT ON account_cost_revisions BEGIN SELECT RAISE(ABORT,'cost failure'); END;").unwrap();
        assert!(run_cost_attribution(&mut c, &input.scope, now).contains("unavailable/retry"));
        assert_eq!(count(&c, "account_evidence_batches"), 1);
        assert_eq!(count(&c, "account_cost_claims"), 0);
        assert_eq!(count(&c, "account_cost_heads"), 0);
        assert_eq!(count(&c, "account_cost_revisions"), 0);
        assert_eq!(business(&c), before);
        c.execute_batch("DROP TRIGGER fail_cost").unwrap();
        assert!(run_cost_attribution(&mut c, &input.scope, now).contains("fees-only"));
    }
    #[test]
    fn cost_sqlite_conflicting_fee_retracts_current_conclusion_without_erasing_audit() {
        let mut c = conn();
        let (input, now) = fixture(&mut c);
        assert!(run_cost_attribution(&mut c, &input.scope, now).contains("fees-only"));
        let old = head(&c);
        let b = &input.batches[0].batch;
        let mut raw: Vec<Value> = serde_json::from_str(&b.pages[0].body).unwrap();
        raw[1]["fee"] = json!("0.99");
        let changed = LedgerBatch::from_pages(
            input.scope.clone(),
            LedgerSource::FillFees,
            b.window.clone(),
            b.collected_at_ms + 1000,
            vec![LedgerPage {
                start_ms: b.window.start_ms,
                body: serde_json::to_string(&raw).unwrap(),
            }],
            None,
        )
        .unwrap();
        store_account_evidence_batch(&mut c, &changed, Some(1)).unwrap();
        assert!(run_cost_attribution(&mut c, &input.scope, now + 1).contains("unallocated"));
        assert!(matches!(head(&c), FeeConclusion::Unallocated { .. }));
        assert_eq!(count(&c, "account_cost_revisions"), 2);
        let previous: String = c
            .query_row(
                "SELECT payload FROM account_cost_revisions WHERE revision=1",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(
            serde_json::from_str::<FeeConclusion>(&previous).unwrap(),
            old
        );
        assert_eq!(count(&c, "account_cost_claims"), 3); // ownership tombstones survive loss of trust
    }
    #[test]
    fn cost_sqlite_missing_quantity_and_same_second_reopen_are_not_guessed() {
        for twins in [false, true] {
            let mut c = conn();
            let (input, now) = fixture(&mut c);
            if twins {
                let row: (String, String) = c
                    .query_row(
                        "SELECT timestamp,data FROM event_log WHERE event_type='position_opened'",
                        [],
                        |r| Ok((r.get(0)?, r.get(1)?)),
                    )
                    .unwrap();
                insert_event(
                    &c,
                    &row.0,
                    "position_opened",
                    Some("CRWV"),
                    Some("TRD_SECOND"),
                    Some(&row.1),
                )
                .unwrap();
            } else {
                c.execute(
                    "DELETE FROM event_log WHERE event_type='position_closed'",
                    [],
                )
                .unwrap();
            }
            assert!(run_cost_attribution(&mut c, &input.scope, now).contains("unallocated"));
            assert_eq!(count(&c, "account_cost_claims"), 0);
        }
    }
    #[test]
    fn cost_sqlite_overlarge_context_is_deferred_not_zero_or_consumed() {
        let mut c = conn();
        let (input, now) = fixture(&mut c);
        c.execute(
            "UPDATE event_log SET data=?1 WHERE event_type='position_opened'",
            ["x".repeat(cost_attribution::MAX_CONTEXT_BYTES + 1)],
        )
        .unwrap();
        let message = run_cost_attribution(&mut c, &input.scope, now);
        assert!(
            message.contains("unallocated") && message.contains("deferred"),
            "{message}"
        );
        assert_eq!(count(&c, "account_cost_claims"), 0);
    }
    #[test]
    fn cost_sqlite_fair_scheduler_keeps_unknown_lifecycle_from_starving_next() {
        let mut c = conn();
        let (input, now) = fixture(&mut c);
        c.execute(
            "UPDATE event_log SET data='{}' WHERE event_type='position_opened'",
            [],
        )
        .unwrap();
        let timestamp = DateTime::from_timestamp_millis(input.entry_time_ms + 1000)
            .unwrap()
            .to_rfc3339();
        insert_event(
            &c,
            &timestamp,
            "position_opened",
            Some("BTC"),
            Some("TRD_NEXT"),
            Some("{}"),
        )
        .unwrap();
        run_cost_attribution(&mut c, &input.scope, now);
        run_cost_attribution(&mut c, &input.scope, now + 1);
        assert_eq!(count(&c, "account_cost_heads"), 2);
    }
    #[test]
    fn cost_sqlite_account_without_owned_lifecycle_stays_unknown() {
        let mut c = conn();
        let input = cost_attribution::tests::input();
        let message = run_cost_attribution(&mut c, &input.scope, Utc::now().timestamp_millis());
        assert!(
            message.contains("no uniquely owned lifecycle")
                && message.contains("funding unallocated")
        );
        assert_eq!(count(&c, "account_cost_claims"), 0);
    }
    #[test]
    fn cost_sqlite_late_close_adds_revision_and_conserves_remaining_opening_fee() {
        let mut c = conn();
        let (input, _) = fixture(&mut c);
        let full = &input.batches[0].batch;
        let raw: Vec<Value> = serde_json::from_str(&full.pages[0].body).unwrap();
        c.execute_batch("DELETE FROM account_evidence_batches; DELETE FROM account_evidence_events; DELETE FROM account_evidence_checkpoints;").unwrap();
        let first = LedgerBatch::from_pages(
            input.scope.clone(),
            LedgerSource::FillFees,
            LedgerWindow {
                start_ms: full.window.start_ms,
                end_ms: full.window.start_ms + 4000,
            },
            full.collected_at_ms,
            vec![LedgerPage {
                start_ms: full.window.start_ms,
                body: serde_json::to_string(&raw[..2]).unwrap(),
            }],
            None,
        )
        .unwrap();
        store_account_evidence_batch(&mut c, &first, None).unwrap();
        let first_now = full.window.start_ms + 64_000;
        assert!(run_cost_attribution(&mut c, &input.scope, first_now).contains("fees-only"));
        let FeeConclusion::FeesOnly {
            remaining_quantity,
            remaining_opening_fee,
            ..
        } = head(&c)
        else {
            panic!("partial lifecycle");
        };
        assert_eq!(remaining_quantity, 1.5);
        assert!((remaining_opening_fee - 0.15).abs() < 1e-12);
        store_account_evidence_batch(&mut c, full, Some(1)).unwrap();
        assert!(run_cost_attribution(&mut c, &input.scope, first_now + 5000).contains("fees-only"));
        let FeeConclusion::FeesOnly {
            remaining_quantity,
            remaining_opening_fee,
            slices,
            ..
        } = head(&c)
        else {
            panic!("late close");
        };
        assert_eq!(remaining_quantity, 0.);
        assert_eq!(remaining_opening_fee, 0.);
        assert_eq!(slices.len(), 2);
        assert_eq!(count(&c, "account_cost_revisions"), 2);
    }
    struct DiskCost(std::path::PathBuf);
    impl DiskCost {
        fn new() -> Self {
            static NEXT: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
            loop {
                let n = NEXT.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                let p = std::env::temp_dir()
                    .join(format!("xnlh-cost-restart-{}-{n}", std::process::id()));
                match std::fs::create_dir(&p) {
                    Ok(()) => return Self(p),
                    Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                    Err(e) => panic!("private cost fixture directory: {e}"),
                }
            }
        }
    }
    impl Drop for DiskCost {
        fn drop(&mut self) {
            std::fs::remove_dir_all(&self.0).unwrap();
        }
    }
    #[test]
    fn cost_sqlite_restart_replays_idempotently_and_concurrent_source_write_invalidates_work() {
        let dir = DiskCost::new();
        let path = dir.0.join("private.db");
        let mut c = open_db(&path).unwrap();
        let (input, now) = fixture(&mut c);
        assert!(run_cost_attribution(&mut c, &input.scope, now).contains("fees-only"));
        let expected = head(&c);
        drop(c);
        let mut c = open_db(&path).unwrap();
        assert!(run_cost_attribution(&mut c, &input.scope, now).contains("fees-only"));
        assert_eq!(head(&c), expected);
        assert_eq!(count(&c, "account_cost_revisions"), 1);
        let work = prepare_cost_work(&mut c, &input.scope, now).unwrap();
        let other = Connection::open(&path).unwrap();
        other
            .execute(
                "INSERT INTO shadow_state VALUES ('source_changed','yes')",
                [],
            )
            .unwrap();
        let result = cost_attribution::evaluate(&work.input);
        assert!(commit_cost_work(&mut c, &work, result).is_err());
        assert_eq!(count(&c, "account_cost_revisions"), 1);
        drop(other);
        drop(c);
    }
    #[test]
    fn cost_sqlite_cross_lifecycle_claim_conflict_is_unknown_and_does_not_steal() {
        let mut c = conn();
        let (input, now) = fixture(&mut c);
        initialize_cost_tables(&c).unwrap();
        let key = serde_json::to_string(&input.scope).unwrap();
        c.execute(
            "INSERT INTO account_cost_claims VALUES (?1,'tid:1','TRD_OTHER')",
            [&key],
        )
        .unwrap();
        assert!(run_cost_attribution(&mut c, &input.scope, now).contains("already owned"));
        assert!(matches!(head(&c), FeeConclusion::Unallocated { .. }));
        assert_eq!(count(&c, "account_cost_claims"), 1);
        let owner: String = c
            .query_row(
                "SELECT lifecycle_id FROM account_cost_claims WHERE event_id='tid:1'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(owner, "TRD_OTHER");
    }

    #[test]
    fn cost_sqlite_retained_closed_job_still_revalidates_after_discovery_horizon() {
        let mut c = conn();
        let (input, now) = fixture(&mut c);
        assert!(run_cost_attribution(&mut c, &input.scope, now).contains("fees-only"));
        let original = head(&c);
        assert!(
            run_cost_attribution(&mut c, &input.scope, now + 25 * 3_600_000).contains("fees-only")
        );
        assert_eq!(head(&c), original);
        assert_eq!(count(&c, "account_cost_revisions"), 1);
    }
    #[test]
    fn cost_sqlite_future_collection_time_is_not_accepted_after_clock_regression() {
        use sha2::{Digest, Sha256};
        let mut c = conn();
        let (input, now) = fixture(&mut c);
        let mut future = input.batches[0].batch.clone();
        future.collected_at_ms = now + 86_400_000;
        assert!(store_account_evidence_batch(&mut c, &future, Some(1)).is_err());
        // Simulate a previously valid collection becoming future after a wall-clock regression.
        let payload = serde_json::to_string(&future).unwrap();
        let digest = format!("{:x}", Sha256::digest(payload.as_bytes()));
        c.execute(
            "UPDATE account_evidence_batches SET payload=?1,digest=?2",
            params![payload, digest],
        )
        .unwrap();
        let message = run_cost_attribution(&mut c, &input.scope, now);
        assert!(message.contains("future cost evidence"), "{message}");
        assert_eq!(count(&c, "account_cost_claims"), 0);
    }
    #[test]
    fn cost_oid_journal_roundtrip_replay_and_atomic_rollback() {
        let mut c = conn();
        let (mut i, now) = fixture(&mut c);
        // Replace only the private fixture with official no-cloid payloads and journal proofs.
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
            let proof = cost_attribution::OrderOwnership::confirmed(
                &i.scope,
                r["oid"].as_u64().unwrap(),
                r["cloid"].as_str().unwrap(),
                &id,
                &i.symbol,
                1,
                opening,
            )
            .unwrap();
            let data: String = c
                .query_row("SELECT data FROM event_log WHERE trade_id=?1", [&id], |r| {
                    r.get(0)
                })
                .unwrap();
            let mut data: Value = serde_json::from_str(&data).unwrap();
            data["order_ownership"] = serde_json::to_value(proof).unwrap();
            c.execute(
                "UPDATE event_log SET data=?1 WHERE trade_id=?2",
                params![data.to_string(), id],
            )
            .unwrap();
            r.as_object_mut().unwrap().remove("cloid");
        }
        c.execute_batch("DELETE FROM account_evidence_events; DELETE FROM account_evidence_batches; DELETE FROM account_evidence_checkpoints;").unwrap();
        let b = &i.batches[0].batch;
        i.batches[0].batch = LedgerBatch::from_pages(
            i.scope.clone(),
            b.source,
            b.window.clone(),
            b.collected_at_ms,
            vec![LedgerPage {
                start_ms: b.window.start_ms,
                body: serde_json::to_string(&raw).unwrap(),
            }],
            None,
        )
        .unwrap();
        store_account_evidence_batch(&mut c, &i.batches[0].batch, None).unwrap();
        assert!(run_cost_attribution(&mut c, &i.scope, now).contains("fees-only"));
        let first = head(&c);
        assert!(run_cost_attribution(&mut c, &i.scope, now + 1).contains("fees-only"));
        assert_eq!(head(&c), first);
        assert_eq!(count(&c, "account_cost_revisions"), 1);
        // The extra identity is part of the existing entry transaction, never a later write.
        c.execute_batch("DELETE FROM event_log; DELETE FROM shadow_state;
            CREATE TRIGGER fail_owned_event BEFORE INSERT ON event_log BEGIN SELECT RAISE(ABORT,'injected journal failure'); END;").unwrap();
        let cloid = cost_attribution::tests::cloid("rollback", quant_core::OrderPurpose::Entry);
        let proof = cost_attribution::OrderOwnership::confirmed(
            &i.scope, 99, &cloid, "rollback", "CRWV", 1, true,
        )
        .unwrap();
        assert!(commit_entry_fill_with_order_tx(
            &c,
            &EntryFillCommit {
                symbol: "CRWV",
                trade_id: "rollback",
                direction: 1,
                fill_sz: 2.,
                fill_px: 100.,
                sl_pct: 0.02,
                entry_time: "2026-10-24T00:00:00Z",
                today_period: "test",
                last_sig_key: "signal_test",
                delete_inflight: true,
            },
            Some(&proof)
        )
        .is_err());
        assert_eq!(count(&c, "shadow_state"), 0);
        assert_eq!(count(&c, "event_log"), 0);
    }
    // Actual production archive DDL: deliberately no event timestamp column.
    fn legacy_archive(c: &Connection) {
        c.execute_batch("DROP TABLE event_log_archive;
            CREATE TABLE event_log_archive(id INTEGER,event_type TEXT,symbol TEXT,trade_id TEXT,data TEXT,created_at TEXT);").unwrap();
    }
    #[test]
    fn cost_legacy_archive_does_not_poison_current_lifecycle_or_rewrite_old_schema() {
        let mut c = conn();
        legacy_archive(&c);
        c.execute("INSERT INTO event_log_archive VALUES(5515,'position_opened','CRWV','OLD_ARCHIVED',?1,'2020-01-01 00:00:00')",
            [json!({"entry_px":100.,"size":2.,"direction":1}).to_string()]).unwrap();
        let old: Vec<String> = c
            .prepare("PRAGMA table_info(event_log_archive)")
            .unwrap()
            .query_map([], |r| r.get(1))
            .unwrap()
            .collect::<rusqlite::Result<_>>()
            .unwrap();
        let (i, now) = fixture(&mut c);
        let message = run_cost_attribution(&mut c, &i.scope, now);
        assert!(message.contains("fees-only"), "{message}");
        assert!(
            matches!(head(&c),FeeConclusion::FeesOnly {remaining_quantity,..} if remaining_quantity==0.)
        );
        let columns: Vec<String> = c
            .prepare("PRAGMA table_info(event_log_archive)")
            .unwrap()
            .query_map([], |r| r.get(1))
            .unwrap()
            .collect::<rusqlite::Result<_>>()
            .unwrap();
        assert_eq!(
            old, columns,
            "legacy table must not be migrated by a read adapter"
        );
        assert_eq!(count(&c, "event_log_archive"), 1);
        assert_eq!(
            count(&c, "account_cost_heads"),
            1,
            "old archive rows must not become new discovery jobs"
        );
        assert_eq!(count(&c, "account_cost_claims"), 3);
    }
    #[test]
    fn cost_legacy_archive_empty_account_records_unknown_instead_of_query_failure() {
        let mut c = conn();
        legacy_archive(&c);
        let scope = cost_attribution::tests::input().scope;
        let message = run_cost_attribution(&mut c, &scope, Utc::now().timestamp_millis());
        assert!(message.starts_with("unallocated:"), "{message}");
        assert_eq!(count(&c, "account_cost_heads"), 1);
        assert_eq!(count(&c, "account_cost_claims"), 0);
    }
    #[test]
    fn cost_legacy_archive_missing_event_time_retracts_head_without_using_created_at() {
        let mut c = conn();
        let (i, now) = fixture(&mut c);
        assert!(run_cost_attribution(&mut c, &i.scope, now).contains("fees-only"));
        let claims = count(&c, "account_cost_claims");
        legacy_archive(&c);
        c.execute("INSERT INTO event_log_archive(id,event_type,symbol,trade_id,data,created_at)
            SELECT id,event_type,symbol,trade_id,data,'2020-01-01 00:00:00' FROM event_log WHERE event_type='position_opened'",[]).unwrap();
        c.execute(
            "DELETE FROM event_log WHERE event_type='position_opened'",
            [],
        )
        .unwrap();
        let message = run_cost_attribution(&mut c, &i.scope, now + 1);
        assert!(message.starts_with("unallocated:"), "{message}");
        assert!(
            matches!(head(&c),FeeConclusion::Unallocated {reason} if reason.contains("original event timestamp"))
        );
        assert_eq!(
            count(&c, "account_cost_claims"),
            claims,
            "retraction must retain ownership tombstones"
        );
        assert_eq!(count(&c, "account_cost_revisions"), 2);
        assert!(run_cost_attribution(&mut c, &i.scope, now + 1).contains("unallocated"));
        assert_eq!(
            count(&c, "account_cost_revisions"),
            2,
            "same missing evidence must replay idempotently"
        );
    }
    #[test]
    fn cost_modern_archive_with_exact_time_preserves_valid_attribution() {
        let mut c = conn();
        let (i, now) = fixture(&mut c);
        c.execute(
            "INSERT INTO event_log_archive(id,timestamp,event_type,symbol,trade_id,data,created_at)
            SELECT id,timestamp,event_type,symbol,trade_id,data,created_at FROM event_log",
            [],
        )
        .unwrap();
        c.execute("DELETE FROM event_log", []).unwrap();
        let message = run_cost_attribution(&mut c, &i.scope, now);
        assert!(message.contains("fees-only"), "{message}");
        assert!(
            matches!(head(&c),FeeConclusion::FeesOnly {remaining_quantity,..} if remaining_quantity==0.)
        );
    }
    // Read the real persisted head, never a second hand-written fee evaluator.
    fn trust_snapshot(
        c: &Connection,
        i: &CostInput,
    ) -> crate::cost_attribution::CostEvidenceSnapshot {
        match read_cost_evidence(c, &i.scope, &i.lifecycle_id) {
            crate::cost_attribution::CostEvidenceRead::Recorded(snapshot) => *snapshot,
            other => panic!("expected recorded cost evidence: {other:?}"),
        }
    }
    #[test]
    fn cost_trust_missing_schema_and_head_are_read_only_and_never_zero_cost() {
        use crate::cost_attribution::{CostEvidenceMissing, CostEvidenceRead};
        let c = Connection::open_in_memory().unwrap();
        let scope = cost_attribution::tests::complete().scope;
        let tables = |c: &Connection| {
            c.query_row("SELECT COUNT(*) FROM sqlite_master", [], |r| {
                r.get::<_, i64>(0)
            })
            .unwrap()
        };
        let before = tables(&c);
        assert_eq!(
            read_cost_evidence(&c, &scope, "missing"),
            CostEvidenceRead::Missing(CostEvidenceMissing::TablesAbsent)
        );
        assert_eq!(tables(&c), before);
        initialize_cost_tables(&c).unwrap();
        assert_eq!(
            read_cost_evidence(&c, &scope, "missing"),
            CostEvidenceRead::Missing(CostEvidenceMissing::HeadAbsent)
        );
        assert_eq!(count(&c, "account_cost_heads"), 0);
        let mut unsupported = scope;
        unsupported.abstraction = json!("new-account-mode");
        assert!(matches!(
            read_cost_evidence(&c, &unsupported, "missing"),
            CostEvidenceRead::Unverifiable { .. }
        ));
    }
    #[test]
    fn cost_trust_real_head_is_version_bound_fee_only_and_never_risk_eligible() {
        use crate::cost_attribution::{
            CostEvidenceMissing, CostEvidenceRead, CostRiskUse, FundingEvidence, SettlementEvidence,
        };
        let mut c = conn();
        let (i, now) = fixture(&mut c);
        let message = run_cost_attribution(&mut c, &i.scope, now);
        assert!(
            message.contains("fees-only")
                && message.contains("settlement unproven")
                && message.contains("risk-ineligible"),
            "{message}"
        );
        let before = business(&c);
        let revisions = count(&c, "account_cost_revisions");
        let s = trust_snapshot(&c, &i);
        assert_eq!(s.identity().scope, i.scope);
        assert_eq!(s.identity().lifecycle_id, i.lifecycle_id);
        assert_eq!(s.identity().revision, 1);
        assert_eq!(s.identity().input_digest.len(), 64);
        assert_eq!(s.fees(), &head(&c));
        assert_eq!(s.funding(), FundingEvidence::NotAttributed);
        assert_eq!(s.settlement(), SettlementEvidence::Unproven);
        assert_eq!(s.risk_use(), CostRiskUse::Ineligible);
        assert_eq!(
            read_cost_evidence(&c, &i.scope, "another-lifecycle"),
            CostEvidenceRead::Missing(CostEvidenceMissing::HeadAbsent)
        );
        let mut other = i.scope.clone();
        other.account = "0x0000000000000000000000000000000000000002".into();
        assert_eq!(
            read_cost_evidence(&c, &other, &i.lifecycle_id),
            CostEvidenceRead::Missing(CostEvidenceMissing::HeadAbsent)
        );
        assert_eq!(business(&c), before);
        assert_eq!(count(&c, "account_cost_revisions"), revisions);
    }
    #[test]
    fn cost_trust_unallocated_retraction_replaces_read_result_without_erasing_history() {
        let mut c = conn();
        let (i, now) = fixture(&mut c);
        run_cost_attribution(&mut c, &i.scope, now);
        assert!(matches!(
            trust_snapshot(&c, &i).fees(),
            FeeConclusion::FeesOnly { .. }
        ));
        let b = &i.batches[0].batch;
        let mut raw: Vec<Value> = serde_json::from_str(&b.pages[0].body).unwrap();
        raw[1]["fee"] = json!("0.99");
        let changed = LedgerBatch::from_pages(
            i.scope.clone(),
            LedgerSource::FillFees,
            b.window.clone(),
            b.collected_at_ms + 1000,
            vec![LedgerPage {
                start_ms: b.window.start_ms,
                body: serde_json::to_string(&raw).unwrap(),
            }],
            None,
        )
        .unwrap();
        store_account_evidence_batch(&mut c, &changed, Some(1)).unwrap();
        run_cost_attribution(&mut c, &i.scope, now + 1);
        let s = trust_snapshot(&c, &i);
        assert_eq!(s.identity().revision, 2);
        assert!(matches!(s.fees(), FeeConclusion::Unallocated { .. }));
        assert_eq!(count(&c, "account_cost_revisions"), 2);
        assert_eq!(count(&c, "account_cost_claims"), 3);
    }
    #[test]
    fn cost_trust_rejects_corrupt_payload_metadata_and_unmatched_audit_revision() {
        use crate::cost_attribution::CostEvidenceRead;
        for kind in [
            "bad_json",
            "unknown_status",
            "unknown_version",
            "extra_trust_field",
            "negative_quantity",
            "bad_conservation",
            "duplicate_claim",
            "bad_digest",
            "zero_revision",
            "audit_mismatch",
            "missing_audit",
            "nonfinite",
            "blank_reason",
            "duplicate_json_field",
            "noncanonical_claim",
            "invalid_time_range",
        ] {
            let mut c = conn();
            let (i, now) = fixture(&mut c);
            run_cost_attribution(&mut c, &i.scope, now);
            let raw: String = c
                .query_row("SELECT payload FROM account_cost_heads", [], |r| r.get(0))
                .unwrap();
            let mut v: Value = serde_json::from_str(&raw).unwrap();
            match kind {
                "bad_json" => {}
                "unknown_status" => v["status"] = json!("Settled"),
                "unknown_version" => v["version"] = json!(2),
                "extra_trust_field" => v["risk_eligible"] = json!(true),
                "negative_quantity" => v["remaining_quantity"] = json!(-1.0),
                "bad_conservation" => v["remaining_opening_fee"] = json!(999.0),
                "duplicate_claim" => {
                    let id = v["claimed_fill_ids"][0].clone();
                    v["claimed_fill_ids"].as_array_mut().unwrap().push(id);
                }
                "blank_reason" => v = json!({"status":"Unallocated","reason":" "}),
                "noncanonical_claim" => v["claimed_fill_ids"][0] = json!("tid:01"),
                "invalid_time_range" => v["through_ms"] = json!(i64::MAX),
                _ => {}
            }
            let payload = match kind {
                "bad_json" => "{".to_string(),
                "nonfinite" => {
                    let finite = v["opening_fee"].to_string();
                    raw.replacen(
                        &format!("\"opening_fee\":{finite}"),
                        "\"opening_fee\":1e999",
                        1,
                    )
                }
                "duplicate_json_field" => raw.replacen("{", "{\"status\":\"FeesOnly\",", 1),
                _ => v.to_string(),
            };
            c.execute("UPDATE account_cost_heads SET payload=?1", [&payload])
                .unwrap();
            c.execute("UPDATE account_cost_revisions SET payload=?1", [&payload])
                .unwrap();
            match kind {
                "bad_digest" => {
                    c.execute_batch("UPDATE account_cost_heads SET input_digest='bad';UPDATE account_cost_revisions SET input_digest='bad';").unwrap();
                }
                "zero_revision" => {
                    c.execute_batch("UPDATE account_cost_heads SET revision=0;UPDATE account_cost_revisions SET revision=0;").unwrap();
                }
                "audit_mismatch" => {
                    c.execute("UPDATE account_cost_revisions SET payload='{}'", [])
                        .unwrap();
                }
                "missing_audit" => {
                    c.execute("DELETE FROM account_cost_revisions", []).unwrap();
                }
                _ => {}
            }
            let before = business(&c);
            let n = count(&c, "account_cost_claims");
            assert!(
                matches!(
                    read_cost_evidence(&c, &i.scope, &i.lifecycle_id),
                    CostEvidenceRead::Unverifiable { .. }
                ),
                "{kind}"
            );
            assert_eq!(business(&c), before);
            assert_eq!(count(&c, "account_cost_claims"), n);
        }
    }
    #[test]
    fn cost_trust_disk_read_preserves_file_and_honors_existing_sqlite_snapshot() {
        let dir = DiskCost::new();
        let path = dir.0.join("cost.db");
        let mut c = open_db(&path).unwrap();
        let (i, now) = fixture(&mut c);
        run_cost_attribution(&mut c, &i.scope, now);
        drop(c);
        use sha2::{Digest, Sha256};
        let before = Sha256::digest(std::fs::read(&path).unwrap());
        let ro =
            Connection::open_with_flags(&path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        assert_eq!(trust_snapshot(&ro, &i).identity().revision, 1);
        drop(ro);
        assert_eq!(Sha256::digest(std::fs::read(&path).unwrap()), before);
        let c = Connection::open(&path).unwrap();
        c.pragma_update(None, "journal_mode", "WAL").unwrap();
        let reader =
            Connection::open_with_flags(&path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        reader.execute_batch("BEGIN").unwrap();
        let old = trust_snapshot(&reader, &i);
        c.execute_batch("BEGIN IMMEDIATE;INSERT INTO account_cost_revisions SELECT scope,lifecycle_id,2,input_digest,'{\"status\":\"Unallocated\",\"reason\":\"new revision\"}',created_at FROM account_cost_revisions WHERE revision=1;UPDATE account_cost_heads SET revision=2,payload='{\"status\":\"Unallocated\",\"reason\":\"new revision\"}';COMMIT;").unwrap();
        assert_eq!(trust_snapshot(&reader, &i), old);
        reader.execute_batch("COMMIT").unwrap();
        let new = trust_snapshot(&reader, &i);
        assert_eq!(new.identity().revision, 2);
        assert!(matches!(new.fees(), FeeConclusion::Unallocated { .. }));
    }
    #[test]
    fn cost_trust_legacy_zero_fees_and_rebates_remain_observations() {
        use crate::cost_attribution::{CostRiskUse, FundingEvidence, SettlementEvidence};
        for fee in [0.0, -0.25] {
            let mut c = conn();
            let (i, now) = fixture(&mut c);
            run_cost_attribution(&mut c, &i.scope, now);
            let mut old = head(&c);
            if let FeeConclusion::FeesOnly {
                opened_quantity,
                remaining_quantity,
                opening_fee,
                remaining_opening_fee,
                slices,
                ..
            } = &mut old
            {
                *opening_fee = fee;
                *remaining_opening_fee = fee * (*remaining_quantity / *opened_quantity);
                for slice in slices {
                    slice.opening_fee = fee * (slice.quantity.as_f64() / *opened_quantity);
                    slice.closing_fee = fee;
                }
            } else {
                panic!("fixture did not produce fees");
            }
            let payload = serde_json::to_string(&old).unwrap(); // No new version/flags in legacy payload.
            c.execute("UPDATE account_cost_heads SET payload=?1", [&payload])
                .unwrap();
            c.execute("UPDATE account_cost_revisions SET payload=?1", [&payload])
                .unwrap();
            let snapshot = trust_snapshot(&c, &i);
            assert_eq!(snapshot.fees(), &old);
            assert_eq!(snapshot.risk_use(), CostRiskUse::Ineligible);
            assert_eq!(snapshot.settlement(), SettlementEvidence::Unproven);
            assert_eq!(snapshot.funding(), FundingEvidence::NotAttributed);
        }
    }
    #[test]
    fn cost_trust_incomplete_schema_oversized_payload_and_bad_view_are_explicit() {
        use crate::cost_attribution::{CostEvidenceRead, MAX_CONTEXT_BYTES};
        let c = Connection::open_in_memory().unwrap();
        let scope = cost_attribution::tests::complete().scope;
        c.execute_batch("CREATE TABLE account_cost_heads(scope TEXT)")
            .unwrap();
        assert!(matches!(
            read_cost_evidence(&c, &scope, "id"),
            CostEvidenceRead::Unverifiable { .. }
        ));
        let mut c = conn();
        let (i, now) = fixture(&mut c);
        run_cost_attribution(&mut c, &i.scope, now);
        let payload = " ".repeat(MAX_CONTEXT_BYTES + 1);
        c.execute("UPDATE account_cost_heads SET payload=?1", [&payload])
            .unwrap();
        c.execute("UPDATE account_cost_revisions SET payload=?1", [&payload])
            .unwrap();
        assert!(matches!(
            read_cost_evidence(&c, &i.scope, &i.lifecycle_id),
            CostEvidenceRead::Unverifiable { .. }
        ));
        // A replaced/corrupt schema must not turn into a zero-cost or normal head.
        c.execute_batch("DROP TABLE account_cost_heads; CREATE VIEW account_cost_heads AS SELECT * FROM no_such_source;").unwrap();
        assert!(matches!(
            read_cost_evidence(&c, &i.scope, &i.lifecycle_id),
            CostEvidenceRead::Unverifiable { .. }
        ));
    }
    #[test]
    fn cost_trust_duplicate_rows_in_damaged_schema_never_pick_first() {
        use crate::cost_attribution::CostEvidenceRead;
        for table in ["account_cost_heads", "account_cost_revisions"] {
            let mut c = conn();
            let (i, now) = fixture(&mut c);
            run_cost_attribution(&mut c, &i.scope, now);
            c.execute_batch(&format!("CREATE TABLE broken_copy AS SELECT * FROM {table};DROP TABLE {table};ALTER TABLE broken_copy RENAME TO {table};INSERT INTO {table} SELECT * FROM {table};")).unwrap();
            assert!(
                matches!(
                    read_cost_evidence(&c, &i.scope, &i.lifecycle_id),
                    CostEvidenceRead::Unverifiable { .. }
                ),
                "ambiguous {table}"
            );
        }
    }
}

/// Signed finite money used only in an immutable decision DTO, never a new risk input.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(try_from = "f64", into = "f64")]
pub(crate) struct RiskAuditAmount(f64);
impl TryFrom<f64> for RiskAuditAmount {
    type Error = anyhow::Error;
    fn try_from(value: f64) -> Result<Self> {
        anyhow::ensure!(value.is_finite(), "non-finite risk audit amount");
        Ok(Self(value))
    }
}
impl From<RiskAuditAmount> for f64 {
    fn from(v: RiskAuditAmount) -> Self {
        v.0
    }
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(crate) enum RiskAuditScope {
    Bound(hl_client::models::LedgerScope),
    Unbound,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(crate) enum RiskStateWrite {
    Persisted,
    MemoryOnly { error: String },
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RiskTransition {
    pub before: u32,
    pub after: u32,
    pub write: RiskStateWrite,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RiskReplayStep {
    pub row_id: i64,
    pub trade_id: String,
    pub exit_time_utc: String,
    pub net_pnl: RiskAuditAmount,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(crate) enum RiskDecisionMode {
    Immediate,
    ExecutionTailReplay {
        anchor_row: i64,
        anchor_id: Option<String>,
        anchor_losses: u32,
        before: Vec<RiskReplayStep>,
        after: Vec<RiskReplayStep>,
    },
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(crate) enum RiskCommitMode {
    LegacySeparateWrites,
    SameExecutionTransaction,
}
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub(crate) enum RiskCostInput {
    ConfiguredTakerFundingUnallocatedV1,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(crate) enum RiskTradeBinding {
    NotChecked,
    Matched,
    Unavailable { reason: String },
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(crate) enum RiskStoreObservation {
    Matched,
    Different { raw: String },
    Missing,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RiskDecisionAudit {
    pub version: u32,
    #[serde(
        serialize_with = "serialize_risk_audit_utc",
        deserialize_with = "deserialize_risk_audit_utc"
    )]
    pub decided_at: DateTime<Utc>,
    pub scope: RiskAuditScope,
    pub trade: quant_core::ledger::LiveTradeRecord,
    pub quantity: quant_core::Quantity,
    pub gross_pnl: RiskAuditAmount,
    pub configured_fee_rate: RiskAuditAmount,
    pub parameter_hash: String,
    pub cost_input: RiskCostInput,
    pub transition: RiskTransition,
    pub mode: RiskDecisionMode,
    pub commit_mode: RiskCommitMode,
    pub trade_binding: RiskTradeBinding,
    pub risk_store: RiskStoreObservation,
}
fn serialize_risk_audit_utc<S: serde::Serializer>(
    t: &DateTime<Utc>,
    s: S,
) -> std::result::Result<S::Ok, S::Error> {
    s.serialize_str(&t.format("%Y-%m-%d %H:%M:%S").to_string())
}
fn deserialize_risk_audit_utc<'de, D: serde::Deserializer<'de>>(
    d: D,
) -> std::result::Result<DateTime<Utc>, D::Error> {
    let raw = String::deserialize(d)?;
    risk_audit_time(&raw).map_err(serde::de::Error::custom)
}
fn risk_audit_time(raw: &str) -> Result<DateTime<Utc>> {
    let t =
        DateTime::parse_from_rfc3339(&format!("{}Z", raw.replace(' ', "T")))?.with_timezone(&Utc);
    anyhow::ensure!(
        t.format("%Y-%m-%d %H:%M:%S").to_string() == raw,
        "risk audit time is not canonical UTC"
    );
    Ok(t)
}
impl RiskDecisionAudit {
    pub(crate) fn new(
        trade: &quant_core::ledger::LiveTradeRecord,
        quantity: quant_core::Quantity,
        scope: RiskAuditScope,
        transition: RiskTransition,
        mode: RiskDecisionMode,
        commit_mode: RiskCommitMode,
        now: DateTime<Utc>,
    ) -> Result<Self> {
        let direction = match trade.direction.as_str() {
            "LONG" => 1.0,
            "SHORT" => -1.0,
            _ => anyhow::bail!("unknown risk direction"),
        };
        let value = Self {
            version: 1,
            decided_at: now
                .with_nanosecond(0)
                .ok_or_else(|| anyhow::anyhow!("invalid decision time"))?,
            scope,
            trade: trade.clone(),
            quantity,
            gross_pnl: RiskAuditAmount::try_from(
                (trade.exit_price - trade.entry_price) * quantity.as_f64() * direction,
            )?,
            configured_fee_rate: RiskAuditAmount::try_from(crate::config::FEE_TAKER)?,
            parameter_hash: crate::config::calculate_params_hash(),
            cost_input: RiskCostInput::ConfiguredTakerFundingUnallocatedV1,
            transition,
            mode,
            commit_mode,
            trade_binding: RiskTradeBinding::NotChecked,
            risk_store: RiskStoreObservation::Missing,
        };
        value.validate()?;
        Ok(value)
    }
    pub(crate) fn validate(&self) -> Result<()> {
        anyhow::ensure!(self.version == 1, "unsupported risk audit version");
        anyhow::ensure!(
            !self.trade.trade_id.trim().is_empty() && !self.trade.symbol.trim().is_empty(),
            "missing risk execution identity"
        );
        anyhow::ensure!(
            self.parameter_hash.len() == 64
                && self.parameter_hash.bytes().all(|b| b.is_ascii_hexdigit()),
            "invalid risk parameter hash"
        );
        anyhow::ensure!(
            quant_core::Quantity::new(self.quantity.as_f64()).is_some(),
            "invalid risk quantity"
        );
        anyhow::ensure!(
            quant_core::Price::new(self.trade.entry_price).is_some()
                && quant_core::Price::new(self.trade.exit_price).is_some(),
            "invalid risk execution price"
        );
        for n in [
            self.trade.pnl,
            self.trade.pnl_pct,
            self.trade.fee_total,
            self.trade.funding_paid,
            self.trade.score,
            self.trade.confidence,
            self.trade.signal_open_price,
        ] {
            anyhow::ensure!(n.is_finite(), "non-finite risk trade snapshot")
        }
        anyhow::ensure!(
            self.trade.funding_paid == 0.0,
            "unsupported non-legacy funding input"
        );
        anyhow::ensure!(self.configured_fee_rate.0 > 0.0, "invalid risk fee rate");
        for t in [
            &self.trade.ts,
            &self.trade.entry_time,
            &self.trade.exit_time,
        ] {
            risk_audit_time(t)?;
        }
        anyhow::ensure!(
            self.trade.entry_time <= self.trade.exit_time,
            "risk trade time order"
        );
        if let RiskAuditScope::Bound(scope) = &self.scope {
            scope.validate()?;
            anyhow::ensure!(scope.supported(), "unsupported risk scope")
        }
        anyhow::ensure!(
            risk_audit_time(&self.trade.exit_time)? <= self.decided_at,
            "decision predates execution"
        );
        let direction = match self.trade.direction.as_str() {
            "LONG" => 1.0,
            "SHORT" => -1.0,
            _ => anyhow::bail!("invalid audited direction"),
        };
        let gross = self.gross_pnl.0;
        let actual_gross =
            (self.trade.exit_price - self.trade.entry_price) * self.quantity.as_f64() * direction;
        let expected_fee = (self.trade.entry_price + self.trade.exit_price)
            * self.quantity.as_f64()
            * self.configured_fee_rate.0;
        let tolerance =
            64.0 * f64::EPSILON * 1.0_f64.max(gross.abs()).max(self.trade.fee_total.abs());
        anyhow::ensure!(
            (gross - actual_gross).abs() <= tolerance
                && (self.trade.fee_total - expected_fee).abs() <= tolerance,
            "audited quantity/price/fee basis mismatch"
        );
        if self.mode == RiskDecisionMode::Immediate {
            let expected = if self.trade.pnl < 0.0 {
                self.transition
                    .before
                    .checked_add(1)
                    .ok_or_else(|| anyhow::anyhow!("audited loss overflow"))?
            } else {
                0
            };
            anyhow::ensure!(
                self.transition.after == expected,
                "audited immediate transition mismatch"
            );
        }
        let expected = gross - self.trade.fee_total;
        anyhow::ensure!(
            (expected - self.trade.pnl).abs()
                <= 64.0 * f64::EPSILON * 1.0_f64.max(gross.abs()).max(self.trade.fee_total.abs()),
            "risk net does not match captured cost basis"
        );
        if let RiskDecisionMode::ExecutionTailReplay {
            anchor_row,
            anchor_id,
            anchor_losses,
            before,
            after,
        } = &self.mode
        {
            anyhow::ensure!(
                *anchor_row >= 0 && ((*anchor_row == 0) == anchor_id.is_none()),
                "invalid risk replay anchor"
            );
            for step in before.iter().chain(after) {
                anyhow::ensure!(
                    step.row_id > *anchor_row && !step.trade_id.trim().is_empty(),
                    "invalid risk replay step"
                );
                risk_audit_time(&step.exit_time_utc)?;
            }
            anyhow::ensure!(
                after
                    .iter()
                    .filter(|s| s.trade_id == self.trade.trade_id)
                    .count()
                    == 1
                    && after.iter().any(|s| s.trade_id == self.trade.trade_id
                        && s.exit_time_utc == self.trade.exit_time
                        && s.net_pnl.0 == self.trade.pnl),
                "new execution missing or mismatched in risk replay"
            );
            let replay = |steps: &[RiskReplayStep]| -> Result<u32> {
                let mut losses = *anchor_losses;
                let mut ids = std::collections::HashSet::new();
                let mut previous = None;
                for step in steps {
                    anyhow::ensure!(ids.insert(step.row_id), "duplicate audited replay row");
                    let ordering = (&step.exit_time_utc, step.row_id);
                    anyhow::ensure!(
                        previous.is_none_or(|p| p < ordering),
                        "unordered audited replay"
                    );
                    previous = Some(ordering);
                    losses = if step.net_pnl.0 < 0.0 {
                        losses
                            .checked_add(1)
                            .ok_or_else(|| anyhow::anyhow!("audited replay overflow"))?
                    } else {
                        0
                    };
                }
                Ok(losses)
            };
            anyhow::ensure!(
                replay(before)? == self.transition.before
                    && replay(after)? == self.transition.after,
                "audited replay transition mismatch"
            );
            anyhow::ensure!(
                after.len() == before.len() + 1 && before.iter().all(|b| after.contains(b)),
                "audited replay changed prior facts"
            );
        }
        Ok(())
    }
}
/// Read-only lookup; old trades have no reconstructed decision evidence.
pub(crate) fn load_risk_decision(
    conn: &Connection,
    trade_id: &str,
) -> Result<Option<RiskDecisionAudit>> {
    use rusqlite::OptionalExtension;
    let present:bool=conn.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='risk_decision_audit')",[],|r|r.get(0))?;
    if !present {
        return Ok(None);
    }
    let raw: Option<(Option<String>, String)> = conn
        .query_row(
            "SELECT CASE WHEN length(CAST(payload AS BLOB))<=1048576 THEN payload END,sha256 FROM risk_decision_audit WHERE trade_id=?1",
            [trade_id],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )
        .optional()?;
    let Some((payload, digest)) = raw else {
        return Ok(None);
    };
    let payload =
        payload.ok_or_else(|| anyhow::anyhow!("oversized or null risk audit snapshot"))?;
    anyhow::ensure!(
        payload.len() <= 1024 * 1024,
        "oversized risk audit snapshot"
    );
    use sha2::Digest;
    anyhow::ensure!(
        format!("{:x}", sha2::Sha256::digest(payload.as_bytes())) == digest,
        "risk audit digest mismatch"
    );
    let audit: RiskDecisionAudit = serde_json::from_str(&payload)?;
    audit.validate()?;
    anyhow::ensure!(
        audit.trade.trade_id == trade_id,
        "risk audit key/payload mismatch"
    );
    Ok(Some(audit))
}
fn bind_risk_trade(conn: &Connection, t: &quant_core::ledger::LiveTradeRecord) -> RiskTradeBinding {
    let result:rusqlite::Result<(i64,i64)>=conn.query_row("SELECT COUNT(*),COALESCE(SUM(ts=?2 AND symbol=?3 AND direction=?4 AND alpha_name=?5 AND entry_price=?6 AND exit_price=?7 AND entry_time=?8 AND exit_time=?9 AND exit_type=?10 AND pnl=?11 AND pnl_pct=?12 AND fee_total=?13 AND score=?14 AND confidence=?15 AND reason=?16 AND signal_period=?17 AND funding_paid=?18 AND signal_open_price=?19),0) FROM trades WHERE trade_id=?1",
 params![t.trade_id,t.ts,t.symbol,t.direction,t.alpha_name,t.entry_price,t.exit_price,t.entry_time,t.exit_time,t.exit_type,t.pnl,t.pnl_pct,t.fee_total,t.score,t.confidence,t.reason,t.signal_period,t.funding_paid,t.signal_open_price],|r|Ok((r.get(0)?,r.get(1)?)));
    match result {
        Ok((1, 1)) => RiskTradeBinding::Matched,
        Ok((count, matched)) => RiskTradeBinding::Unavailable {
            reason: format!("trade rows={count}, exact matches={matched}"),
        },
        Err(e) => RiskTradeBinding::Unavailable {
            reason: e.to_string(),
        },
    }
}
/// Caller owns the transaction; external rollback also removes the audit.
pub(crate) fn append_risk_decision(tx: &Connection, audit: &RiskDecisionAudit) -> Result<()> {
    use rusqlite::OptionalExtension;
    use sha2::Digest;
    anyhow::ensure!(!tx.is_autocommit(), "risk audit requires a transaction");
    let mut snapshot = audit.clone();
    snapshot.validate()?;
    if let Some(existing) = load_risk_decision(tx, &snapshot.trade.trade_id)? {
        snapshot.trade_binding = existing.trade_binding.clone();
        snapshot.risk_store = existing.risk_store.clone();
        anyhow::ensure!(existing == snapshot, "conflicting immutable risk decision");
        return Ok(());
    }
    snapshot.trade_binding = bind_risk_trade(tx, &snapshot.trade);
    let raw: Option<String> = tx
        .query_row(
            "SELECT value FROM shadow_state WHERE key='consecutive_losses'",
            [],
            |r| r.get(0),
        )
        .optional()?;
    snapshot.risk_store = match raw {
        Some(s) if s.parse::<u32>().ok() == Some(snapshot.transition.after) => {
            RiskStoreObservation::Matched
        }
        Some(raw) => RiskStoreObservation::Different { raw },
        None => RiskStoreObservation::Missing,
    };
    if snapshot.commit_mode == RiskCommitMode::SameExecutionTransaction {
        anyhow::ensure!(
            snapshot.trade_binding == RiskTradeBinding::Matched
                && snapshot.risk_store == RiskStoreObservation::Matched,
            "atomic risk audit binding mismatch"
        )
    }
    let payload = serde_json::to_string(&snapshot)?;
    anyhow::ensure!(
        payload.len() <= 1024 * 1024,
        "oversized risk decision audit"
    );
    tx.execute_batch("CREATE TABLE IF NOT EXISTS risk_decision_audit(trade_id TEXT PRIMARY KEY NOT NULL,payload TEXT NOT NULL,sha256 TEXT NOT NULL)")?;

    tx.execute(
        "INSERT INTO risk_decision_audit(trade_id,payload,sha256) VALUES(?1,?2,?3)",
        params![
            snapshot.trade.trade_id,
            payload,
            format!("{:x}", sha2::Sha256::digest(payload.as_bytes()))
        ],
    )?;
    Ok(())
}
#[cfg(test)]
pub(crate) fn store_risk_decision(conn: &Connection, audit: &RiskDecisionAudit) -> Result<()> {
    let tx = conn.unchecked_transaction()?;
    append_risk_decision(&tx, audit)?;
    tx.commit()?;
    Ok(())
}

/// Exact-batch observation projection; deliberately has no principal total or NAV fields.
#[derive(Debug)]
pub(crate) struct PrincipalBatchAssessment {
    pub batch_digest: String,
    pub window: hl_client::models::LedgerWindow,
    pub collected_at_ms: i64,
    pub candidates: Vec<hl_client::models::PrincipalCandidate>,
}
pub(crate) fn read_principal_candidates(
    conn: &Connection,
    scope: &hl_client::models::LedgerScope,
    expected: &hl_client::models::LedgerBatch,
    now: i64,
) -> Result<PrincipalBatchAssessment> {
    use hl_client::models::{LedgerBatch, LedgerSource};
    use sha2::{Digest, Sha256};
    scope.validate()?;
    anyhow::ensure!(scope.supported(), "principal scope unsupported");
    expected.validate()?;
    anyhow::ensure!(
        expected.scope == *scope && expected.source == LedgerSource::NonFunding,
        "principal scope/source mismatch"
    );
    anyhow::ensure!(
        expected.collected_at_ms <= now,
        "future principal observation"
    );
    let encoded = serde_json::to_string(expected)?;
    anyhow::ensure!(
        encoded.len() <= 8 * 1024 * 1024,
        "principal batch byte budget exceeded"
    );
    let digest = format!("{:x}", Sha256::digest(encoded.as_bytes()));
    let read = |conn: &Connection| -> Result<PrincipalBatchAssessment> {
        let mut query = conn.prepare(
            "SELECT CASE WHEN length(CAST(payload AS BLOB))<=8388608 THEN payload END,
            CASE WHEN length(CAST(receipt AS BLOB))<=65536 THEN receipt END
            FROM account_evidence_batches WHERE scope=?1 AND source=?2 AND digest=?3 LIMIT 2",
        )?;
        let mut rows = query.query(params![
            serde_json::to_string(scope)?,
            LedgerSource::NonFunding.endpoint_type(),
            digest
        ])?;
        let row = rows
            .next()?
            .ok_or_else(|| anyhow::anyhow!("principal committed batch missing"))?;
        let payload: String = row
            .get(0)
            .map_err(|_| anyhow::anyhow!("principal stored payload invalid/oversized"))?;
        let raw_receipt: String = row
            .get(1)
            .map_err(|_| anyhow::anyhow!("principal receipt invalid/oversized"))?;
        anyhow::ensure!(rows.next()?.is_none(), "ambiguous principal batch rows");
        anyhow::ensure!(
            payload == encoded && format!("{:x}", Sha256::digest(payload.as_bytes())) == digest,
            "principal batch digest/content mismatch"
        );
        let batch: LedgerBatch = serde_json::from_str(&payload)?;
        let receipt: AccountEvidenceReceipt = serde_json::from_str(&raw_receipt)?;
        anyhow::ensure!(
            receipt.revision > 0
                && receipt.revision <= i64::MAX as u64
                && receipt.conflicting_ids.is_empty(),
            "principal receipt conflict/invalid revision"
        );
        anyhow::ensure!(
            receipt.inserted_events == 0 && (!receipt.cursor_advanced || batch.cursor_eligible()),
            "principal receipt contradicts observation-only evidence"
        );
        let candidates = batch.principal_candidates()?;
        Ok(PrincipalBatchAssessment {
            batch_digest: digest.clone(),
            window: batch.window,
            collected_at_ms: batch.collected_at_ms,
            candidates,
        })
    };
    if !conn.is_autocommit() {
        return read(conn);
    }
    let tx = conn.unchecked_transaction()?;
    let result = read(&tx);
    // Own only this read snapshot; never commit/rollback the caller's transaction.
    tx.commit()?;
    result
}

#[cfg(test)]
mod principal_projection_tests {
    use super::*;
    use hl_client::models::*;
    use serde_json::json;
    fn scope() -> LedgerScope {
        LedgerScope {
            network: "testnet".into(),
            origin: "http://127.0.0.1:1".into(),
            account: "0x0000000000000000000000000000000000000001".into(),
            abstraction: json!("unifiedAccount"),
        }
    }
    fn batch() -> LedgerBatch {
        LedgerBatch::from_pages(scope(),LedgerSource::NonFunding,LedgerWindow {start_ms:0,end_ms:1000},2000,vec![LedgerPage {start_ms:0,body:json!([{"time":500,"hash":"h","delta":{"type":"withdraw","usdc":"100","fee":"1"}}]).to_string()}],None).unwrap()
    }
    fn setup() -> (Connection, LedgerBatch) {
        let mut c = Connection::open_in_memory().unwrap();
        let b = batch();
        store_account_evidence_batch(&mut c, &b, None).unwrap();
        c.execute_batch("CREATE TABLE shadow_state(key TEXT PRIMARY KEY,value TEXT);INSERT INTO shadow_state VALUES('kill_switch_stopped','1'),('consecutive_losses','5'),('capital','785');").unwrap();
        (c, b)
    }
    #[test]
    fn principal_projection_real_store_read_retry_never_writes_risk_or_event() {
        let (mut c, b) = setup();
        let before = c
            .query_row("SELECT total_changes()", [], |r| r.get::<_, i64>(0))
            .unwrap();
        let r = read_principal_candidates(&c, &scope(), &b, 3000).unwrap();
        assert_eq!(r.candidates.len(), 1);
        assert_eq!(r.candidates[0].kind, PrincipalCandidateKind::Withdrawal);
        assert!(!r.candidates[0].risk_eligible());
        assert_eq!(r.candidates[0].fee.as_ref().unwrap().raw(), "1");
        assert_eq!(
            c.query_row("SELECT total_changes()", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            before
        );
        assert!(c.is_autocommit());
        assert_eq!(
            read_principal_candidates(&c, &scope(), &b, 3000)
                .unwrap()
                .batch_digest,
            r.batch_digest
        );
        assert_eq!(
            c.query_row("SELECT total_changes()", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            before
        );
        let receipt = store_account_evidence_batch(&mut c, &b, None).unwrap();
        assert_eq!(receipt.inserted_events, 0);
        assert_eq!(
            c.query_row("SELECT COUNT(*) FROM account_evidence_batches", [], |r| r
                .get::<_, i64>(
                0
            ))
            .unwrap(),
            1
        );
        assert_eq!(
            c.query_row("SELECT COUNT(*) FROM account_evidence_events", [], |r| r
                .get::<_, i64>(0))
                .unwrap(),
            0
        );
        assert_eq!(
            get_shadow_str(&c, "kill_switch_stopped").as_deref(),
            Some("1")
        );
        assert_eq!(
            get_shadow_str(&c, "consecutive_losses").as_deref(),
            Some("5")
        );
        assert_eq!(get_shadow_str(&c, "capital").as_deref(), Some("785"));
    }
    #[test]
    fn principal_projection_rejects_scope_future_missing_and_corrupt_evidence() {
        let (c, b) = setup();
        let mut other = scope();
        other.account = "0x0000000000000000000000000000000000000002".into();
        assert!(read_principal_candidates(&c, &other, &b, 3000).is_err());
        assert!(read_principal_candidates(&c, &scope(), &b, 1999).is_err());
        for update in ["UPDATE account_evidence_batches SET digest='wrong'","UPDATE account_evidence_batches SET payload='{}'","UPDATE account_evidence_batches SET receipt='{}'","UPDATE account_evidence_batches SET receipt=json_set(receipt,'$.cursor_advanced',json('true'))","UPDATE account_evidence_batches SET receipt=json_set(receipt,'$.conflicting_ids',json('[\"conflict\"]'))"] {
            let (c,b)=setup();c.execute_batch(update).unwrap();assert!(read_principal_candidates(&c,&scope(),&b,3000).is_err(),"{update}");
        }
    }
    #[test]
    fn principal_projection_missing_or_oversized_tables_never_fallback_or_create() {
        let c = Connection::open_in_memory().unwrap();
        let b = batch();
        assert!(read_principal_candidates(&c, &scope(), &b, 3000).is_err());
        assert_eq!(
            c.query_row(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table'",
                [],
                |r| r.get::<_, i64>(0)
            )
            .unwrap(),
            0
        );
        let (c, b) = setup();
        c.execute_batch("UPDATE account_evidence_batches SET payload=zeroblob(8388609)")
            .unwrap();
        assert!(read_principal_candidates(&c, &scope(), &b, 3000).is_err());
        let (c, b) = setup();
        c.execute_batch("UPDATE account_evidence_batches SET receipt=zeroblob(65537)")
            .unwrap();
        assert!(read_principal_candidates(&c, &scope(), &b, 3000).is_err());
    }
    #[test]
    fn principal_projection_duplicate_rows_and_caller_transactions_preserved() {
        let (c, b) = setup();
        let tx = c.unchecked_transaction().unwrap();
        assert!(read_principal_candidates(&tx, &scope(), &b, 3000).is_ok());
        assert!(!c.is_autocommit());
        tx.execute_batch("UPDATE account_evidence_batches SET receipt='{}'")
            .unwrap();
        assert!(read_principal_candidates(&tx, &scope(), &b, 3000).is_err());
        assert!(!c.is_autocommit());
        tx.rollback().unwrap();
        assert!(read_principal_candidates(&c, &scope(), &b, 3000).is_ok());
        c.execute_batch("ALTER TABLE account_evidence_batches RENAME TO evidence_saved;CREATE TABLE account_evidence_batches AS SELECT * FROM evidence_saved;INSERT INTO account_evidence_batches SELECT * FROM evidence_saved;").unwrap();
        assert!(read_principal_candidates(&c, &scope(), &b, 3000).is_err());
    }
    #[test]
    fn principal_projection_readonly_restart_and_wal_keep_exact_snapshot() {
        let path =
            std::env::temp_dir().join(format!("principal-candidate-wal-{}.db", std::process::id()));
        let mut writer = Connection::open(&path).unwrap();
        writer.execute_batch("PRAGMA journal_mode=WAL;").unwrap();
        let b = batch();
        store_account_evidence_batch(&mut writer, &b, None).unwrap();
        let reader =
            Connection::open_with_flags(&path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let tx = reader.unchecked_transaction().unwrap();
        let old = read_principal_candidates(&tx, &scope(), &b, 3000)
            .unwrap()
            .batch_digest;
        writer
            .execute_batch("UPDATE account_evidence_batches SET receipt='{}'")
            .unwrap();
        assert_eq!(
            read_principal_candidates(&tx, &scope(), &b, 3000)
                .unwrap()
                .batch_digest,
            old
        );
        tx.commit().unwrap();
        assert!(read_principal_candidates(&reader, &scope(), &b, 3000).is_err());
        drop(reader);
        drop(writer);
        let reopened =
            Connection::open_with_flags(&path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        assert!(read_principal_candidates(&reopened, &scope(), &b, 3000).is_err());
        drop(reopened);
        std::fs::remove_file(path).unwrap();
    }
}
