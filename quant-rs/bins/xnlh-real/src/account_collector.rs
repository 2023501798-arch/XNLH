//! Low-priority evidence collection. No order, risk, equity or trade mutations.
use anyhow::{Context, Result};
use hl_client::client::ReadonlyLedgerContext;
use hl_client::models::{LedgerScope, LedgerSource, LedgerWindow};
use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Mutex,
};
use std::time::{Duration, Instant};

pub(crate) const HOUR_MS: i64 = 3_600_000;
pub(crate) const DAY_MS: i64 = 24 * HOUR_MS;
const LAG_MS: i64 = 60_000;
const JOB_INTERVAL: Duration = Duration::from_secs(300);
const COLLECTOR_RESTART_GAP: Duration = Duration::from_secs(300);
const COLLECTOR_ALERT_GAP: Duration = Duration::from_secs(3600);

pub(crate) fn should_collect(dry_run: bool, once: bool) -> bool {
    !dry_run && !once
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct CollectionState {
    pub scope: LedgerScope,
    pub source: LedgerSource,
    pub anchor_ms: i64,
    pub next_start_ms: i64,
    /// Historical contiguous query traversal, never financial coverage/finality.
    pub observed_through_ms: i64,
    pub replay_start_ms: i64,
    pub revision: u64,
    pub turn: u64,
    pub last_attempt_ms: i64,
    pub last_commit_token: String,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) enum CollectionLane {
    Fresh,
    Latest,
    Retry,
    Replay,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct CollectionPlan {
    pub window: LedgerWindow,
    pub lane: CollectionLane,
    pub planned_at_ms: i64,
}

impl CollectionState {
    pub(crate) fn initial(scope: LedgerScope, source: LedgerSource, now: i64) -> Result<Self> {
        anyhow::ensure!(
            now > DAY_MS + LAG_MS,
            "collector clock before initial window"
        );
        let anchor = now - DAY_MS;
        Ok(Self {
            scope,
            source,
            anchor_ms: anchor,
            next_start_ms: anchor,
            observed_through_ms: anchor,
            replay_start_ms: anchor,
            revision: 0,
            turn: 0,
            last_attempt_ms: 0,
            last_commit_token: String::new(),
        })
    }
    pub(crate) fn validate(&self, now: i64) -> Result<()> {
        self.scope.validate()?;
        anyhow::ensure!(self.scope.supported(), "unsupported collector scope");
        anyhow::ensure!(
            self.anchor_ms >= 0
                && self.anchor_ms <= self.next_start_ms
                && self.next_start_ms <= now
                && self.anchor_ms <= self.observed_through_ms
                && self.observed_through_ms <= self.next_start_ms
                && self.replay_start_ms >= self.anchor_ms
                && self.replay_start_ms <= now
                && self.last_attempt_ms >= 0
                && self.last_attempt_ms <= now
                && self.revision <= i64::MAX as u64
                && self.turn <= i64::MAX as u64,
            "corrupt/future collector state"
        );
        anyhow::ensure!(
            self.turn == self.revision
                && ((self.revision == 0
                    && self.last_attempt_ms == 0
                    && self.last_commit_token.is_empty())
                    || (self.revision > 0
                        && self.last_attempt_ms > 0
                        && self.last_commit_token.len() == 64
                        && self
                            .last_commit_token
                            .bytes()
                            .all(|b| b.is_ascii_hexdigit()))),
            "corrupt collector revision/token"
        );
        Ok(())
    }
    pub(crate) fn plan(&self, now: i64, retry: Option<LedgerWindow>) -> Result<CollectionPlan> {
        self.validate(now)?;
        let end = now
            .checked_sub(LAG_MS)
            .context("collector clock underflow")?;
        anyhow::ensure!(
            end >= self.next_start_ms,
            "collector wall clock moved backwards"
        );
        let (lane, window) = match self.turn % 4 {
            2 if retry.is_some() => (
                CollectionLane::Retry,
                retry.context("missing retry window")?,
            ),
            1 => (
                CollectionLane::Latest,
                LedgerWindow {
                    start_ms: self.anchor_ms.max(end - HOUR_MS),
                    end_ms: end,
                },
            ),
            3 => {
                let start = self.replay_start_ms.max(self.anchor_ms.max(end - DAY_MS));
                (
                    CollectionLane::Replay,
                    LedgerWindow {
                        start_ms: start,
                        end_ms: (start + HOUR_MS).min(end),
                    },
                )
            }
            _ if self.next_start_ms < end => (
                CollectionLane::Fresh,
                LedgerWindow {
                    start_ms: self.next_start_ms,
                    end_ms: (self.next_start_ms + HOUR_MS).min(end),
                },
            ),
            _ => (
                CollectionLane::Latest,
                LedgerWindow {
                    start_ms: self.anchor_ms.max(end - HOUR_MS),
                    end_ms: end,
                },
            ),
        };
        window.validate(now)?;
        anyhow::ensure!(
            window.start_ms >= self.anchor_ms
                && window.end_ms <= end
                && window.end_ms - window.start_ms <= HOUR_MS,
            "invalid collector plan window"
        );
        Ok(CollectionPlan {
            window,
            lane,
            planned_at_ms: now,
        })
    }
}

/// Drop cancels without joining a blocked HTTP/SQLite worker on the protection thread.
/// The process lock stays held by main; no second collector/service is started.
pub(crate) struct AccountCollector {
    context: ReadonlyLedgerContext,
    db_path: PathBuf,
    stop: Arc<AtomicBool>,
    thread: std::thread::JoinHandle<()>,
    health: Arc<Mutex<String>>,
    started: Instant,
    restart_gap: Duration,
    last_alert: Option<Instant>,
}
impl AccountCollector {
    pub(crate) fn start(context: ReadonlyLedgerContext, db_path: PathBuf) -> Result<Self> {
        let stop = Arc::new(AtomicBool::new(false));
        let health = Arc::new(Mutex::new("starting".to_string()));
        let thread = Self::spawn(
            context.clone(),
            db_path.clone(),
            stop.clone(),
            health.clone(),
        )?;
        Ok(Self {
            context,
            db_path,
            stop,
            thread,
            health,
            started: Instant::now(),
            restart_gap: COLLECTOR_RESTART_GAP,
            last_alert: None,
        })
    }
    fn spawn(
        context: ReadonlyLedgerContext,
        db_path: PathBuf,
        cancel: Arc<AtomicBool>,
        status: Arc<Mutex<String>>,
    ) -> Result<std::thread::JoinHandle<()>> {
        Ok(std::thread::Builder::new()
            .name("account-evidence".into())
            .spawn(move || {
                let result = run_worker(context, db_path, cancel, &status);
                if let Err(error) = result {
                    // No raw responses or signing material are logged by the worker.
                    if let Ok(mut h) = status.lock() {
                        *h = format!(
                            "stopped: {}",
                            error.to_string().chars().take(240).collect::<String>()
                        );
                    }
                }
            })?)
    }
    /// Called only at the existing 30s heartbeat cadence. Never wait for worker completion.
    /// A worker that exited is started again after a gap; returns an alert at most once an hour.
    pub(crate) fn observe(&mut self) -> Option<String> {
        if let Ok(state) = self.health.try_lock() {
            crate::ts_println!("[Collector] {}", state);
        }
        if !self.thread.is_finished() {
            return None;
        }
        crate::ts_eprintln!(
            "[Collector] ERROR: background collector exited; restarting after a gap"
        );
        let health = self
            .health
            .try_lock()
            .map(|h| h.clone())
            .unwrap_or_default();
        if self.started.elapsed() >= self.restart_gap {
            match Self::spawn(
                self.context.clone(),
                self.db_path.clone(),
                self.stop.clone(),
                self.health.clone(),
            ) {
                Ok(thread) => {
                    self.thread = thread;
                    self.started = Instant::now();
                }
                Err(e) => crate::ts_eprintln!("[Collector] restart failed: {}", e),
            }
        }
        if self
            .last_alert
            .is_some_and(|at| at.elapsed() < COLLECTOR_ALERT_GAP)
        {
            return None;
        }
        self.last_alert = Some(Instant::now());
        Some(format!(
            "⚠️ <b>成交流水采集线程退出</b>\n{}\n只影响费用和资金流水的记录，不影响交易和风控。系统会自动重启它；如果一直失败，每小时提醒一次。",
            health.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;")
        ))
    }
}
impl Drop for AccountCollector {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Release);
    }
}

fn run_worker(
    context: ReadonlyLedgerContext,
    path: PathBuf,
    stop: Arc<AtomicBool>,
    health: &Mutex<String>,
) -> Result<()> {
    run_worker_with_interval(context, path, stop, health, JOB_INTERVAL)
}

fn run_worker_with_interval(
    context: ReadonlyLedgerContext,
    path: PathBuf,
    stop: Arc<AtomicBool>,
    health: &Mutex<String>,
    interval: Duration,
) -> Result<()> {
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?;
    let http = runtime.block_on(async { reqwest::Client::builder().build() })?;
    // Never create a missing trading ledger or execute open_db's business maintenance.
    let mut conn =
        rusqlite::Connection::open_with_flags(path, rusqlite::OpenFlags::SQLITE_OPEN_READ_WRITE)?;
    conn.busy_timeout(Duration::from_millis(100))?;
    let scope = context.scope();
    crate::db::initialize_collection(&mut conn, &scope, chrono::Utc::now().timestamp_millis())?;
    let mut last_started = Instant::now(); // A restart never catches up missed ticks in a burst.
    loop {
        while last_started.elapsed() < interval {
            if stop.load(Ordering::Acquire) {
                return Ok(());
            }
            std::thread::sleep(Duration::from_millis(25));
        }
        if stop.load(Ordering::Acquire) {
            return Ok(());
        }
        last_started = Instant::now();
        let now = chrono::Utc::now().timestamp_millis();
        let mut states = [
            LedgerSource::FillFees,
            LedgerSource::Funding,
            LedgerSource::NonFunding,
        ]
        .into_iter()
        .map(|source| crate::db::load_collection_state(&conn, &scope, source, now))
        .collect::<Result<Vec<_>>>()?;
        states.sort_by_key(|s| s.last_attempt_ms);
        let state = &states[0];
        let retry = crate::db::oldest_collection_retry(&conn, &scope, state.source)?;
        let plan = state.plan(now, retry)?;
        let fetched = runtime.block_on(context.collect_background(
            &http,
            state.source,
            plan.window.clone(),
            stop.clone(),
        ));
        let (batch, error) = match fetched {
            Ok(b) => (Some(b), None),
            Err(e) => (
                None,
                Some(format!("{e:#}").chars().take(512).collect::<String>()),
            ),
        };
        let mut pending_since = Instant::now();
        loop {
            if stop.load(Ordering::Acquire) {
                return Ok(());
            } // Uncommitted plan resumes from its old state.
            match crate::db::commit_collection_attempt(
                &mut conn,
                state,
                &plan,
                batch.as_ref(),
                error.as_deref(),
            ) {
                Ok(next) => {
                    let incomplete = batch.as_ref().is_none_or(|b| {
                        b.traversal != hl_client::models::LedgerTraversal::QueryComplete
                    });
                    let issues = batch.as_ref().map_or(0, |b| b.issues.len());
                    let cost_status = if stop.load(Ordering::Acquire) {
                        "cancelled; costs unallocated".to_string()
                    } else {
                        crate::db::run_cost_attribution(
                            &mut conn,
                            &scope,
                            chrono::Utc::now().timestamp_millis(),
                        )
                    };
                    let principal_status = principal_observation_summary(
                        &conn,
                        &scope,
                        batch.as_ref(),
                        chrono::Utc::now().timestamp_millis(),
                    );
                    *health.lock().map_err(|_|anyhow::anyhow!("collector health lock poisoned"))?=
                        format!("source={} observed_ms={} incomplete={} issues={} (query traversal only); cost={}; principal={}",state.source.endpoint_type(),next.observed_through_ms,incomplete,issues,cost_status,principal_status);
                    break;
                }
                Err(e) if sqlite_busy(&e) => {
                    *health
                        .lock()
                        .map_err(|_| anyhow::anyhow!("collector health lock poisoned"))? = format!(
                        "database busy; retaining one batch; network paused; request_error={}",
                        error.as_deref().unwrap_or("none")
                    );
                    if pending_since.elapsed() > Duration::from_secs(300) {
                        crate::ts_eprintln!("[Collector] WARNING: write connection remains busy; no new evidence requests");
                        pending_since = Instant::now();
                    }
                    std::thread::sleep(Duration::from_millis(100));
                }
                Err(e) => return Err(e.context("collector commit failed; checkpoint unchanged")),
            }
        }
    }
}

fn principal_observation_summary(
    conn: &rusqlite::Connection,
    scope: &LedgerScope,
    batch: Option<&hl_client::models::LedgerBatch>,
    now: i64,
) -> String {
    let Some(batch) = batch else {
        return "unavailable: current collection failed; risk_eligible=false; NAV inactive".into();
    };
    if batch.source != LedgerSource::NonFunding {
        return "not evaluated: this tick is not non-funding; risk_eligible=false; NAV inactive"
            .into();
    }
    match crate::db::read_principal_candidates(conn, scope, batch, now) {
        Ok(assessment) => {
            let mut kinds = std::collections::BTreeMap::new();
            let mut directions = std::collections::BTreeMap::new();
            let mut assets = std::collections::BTreeMap::new();
            let mut gaps = std::collections::BTreeSet::new();
            for candidate in &assessment.candidates {
                *kinds
                    .entry(format!("{:?}", candidate.kind))
                    .or_insert(0usize) += 1;
                *directions
                    .entry(format!("{:?}", candidate.direction))
                    .or_insert(0usize) += 1;
                *assets
                    .entry(format!("{:?}", candidate.asset))
                    .or_insert(0usize) += 1;
                for gap in &candidate.gaps {
                    gaps.insert(format!("{gap:?}"));
                }
                debug_assert!(!candidate.risk_eligible());
            }
            format!("observations={} kinds={} directions={} assets={} gaps={} batch={} window={}..{} collected_ms={}; counts are observations, not unique events; no financial coverage/totals; risk_eligible=false; NAV inactive",
                assessment.candidates.len(),serde_json::json!(kinds),serde_json::json!(directions),serde_json::json!(assets),serde_json::json!(gaps),assessment.batch_digest,assessment.window.start_ms,assessment.window.end_ms,assessment.collected_at_ms)
        }
        Err(error) => format!(
            "unavailable: {}; risk_eligible=false; NAV inactive",
            serde_json::json!(error.to_string().chars().take(256).collect::<String>())
        ),
    }
}

fn sqlite_busy(error: &anyhow::Error) -> bool {
    error.chain().any(|e| matches!(e.downcast_ref::<rusqlite::Error>(),
        Some(rusqlite::Error::SqliteFailure(f,_)) if matches!(f.code,rusqlite::ErrorCode::DatabaseBusy|rusqlite::ErrorCode::DatabaseLocked)))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exited_collector_alerts_once_and_is_restarted_after_the_gap() {
        let context = ReadonlyLedgerContext::new(
            "http://127.0.0.1:1/info",
            "testnet",
            "0x0000000000000000000000000000000000000001",
            Arc::new(Mutex::new(None)),
        )
        .unwrap();
        // A database that cannot be opened makes the worker exit at once.
        let mut worker =
            AccountCollector::start(context, PathBuf::from("/nonexistent/xnlh/none.db")).unwrap();
        let until = Instant::now() + Duration::from_secs(5);
        while !worker.thread.is_finished() {
            assert!(Instant::now() < until);
            std::thread::sleep(Duration::from_millis(5));
        }
        worker.restart_gap = Duration::from_secs(3600);
        let first_started = worker.started;
        let alert = worker.observe().expect("the first exit is reported");
        assert!(alert.contains("不影响交易和风控"), "{alert}");
        assert!(worker.observe().is_none(), "at most once an hour");
        assert_eq!(worker.started, first_started, "not before the gap");

        worker.restart_gap = Duration::ZERO;
        assert!(worker.observe().is_none());
        assert!(worker.started > first_started, "started again");
    }
    use hl_client::models::*;
    use rusqlite::Connection;

    fn scope() -> LedgerScope {
        LedgerScope {
            network: "testnet".into(),
            origin: "http://127.0.0.1:1".into(),
            account: "0x0000000000000000000000000000000000000001".into(),
            abstraction: serde_json::json!("unifiedAccount"),
        }
    }
    fn batch(source: LedgerSource, start: i64, end: i64, raw: serde_json::Value) -> LedgerBatch {
        LedgerBatch::from_pages(
            scope(),
            source,
            LedgerWindow {
                start_ms: start,
                end_ms: end,
            },
            200_000_000,
            vec![LedgerPage {
                start_ms: start,
                body: raw.to_string(),
            }],
            None,
        )
        .unwrap()
    }
    fn setup() -> Connection {
        let mut c = Connection::open_in_memory().unwrap();
        crate::db::initialize_collection(&mut c, &scope(), 200_000_000).unwrap();
        c
    }
    #[test]
    fn collector_unknown_funding_moves_observation_not_evidence() {
        let mut c = setup();
        let s = crate::db::load_collection_state(&c, &scope(), LedgerSource::Funding, 200_000_000)
            .unwrap();
        let p = s.plan(200_000_000, None).unwrap();
        let b = batch(
            s.source,
            p.window.start_ms,
            p.window.end_ms,
            serde_json::json!([
                {"time":p.window.start_ms+1,"hash":"unproven","delta":{"type":"funding","coin":"xyz:SMSN","usdc":"-0.01","szi":"1","fundingRate":"0.001"}}
            ]),
        );
        assert!(!b.cursor_eligible());
        let n = crate::db::commit_collection_attempt(&mut c, &s, &p, Some(&b), None).unwrap();
        assert_eq!(n.observed_through_ms, p.window.end_ms);
        assert_eq!(
            crate::db::load_account_evidence_checkpoint(&c, &scope(), s.source)
                .unwrap()
                .unwrap()
                .query_end_ms,
            None
        );
    }
    #[test]
    fn collector_transaction_failure_does_not_advance_or_lose_batch() {
        let mut c = setup();
        let s = crate::db::load_collection_state(&c, &scope(), LedgerSource::FillFees, 200_000_000)
            .unwrap();
        let p = s.plan(200_000_000, None).unwrap();
        let b = batch(
            s.source,
            p.window.start_ms,
            p.window.end_ms,
            serde_json::json!([]),
        );
        c.execute_batch("CREATE TRIGGER collector_fail BEFORE UPDATE ON account_evidence_collection_state BEGIN SELECT RAISE(ABORT,'injected failure'); END;").unwrap();
        assert!(crate::db::commit_collection_attempt(&mut c, &s, &p, Some(&b), None).is_err());
        assert_eq!(
            crate::db::load_collection_state(&c, &scope(), s.source, 200_000_000).unwrap(),
            s
        );
        assert_eq!(
            c.query_row("SELECT COUNT(*) FROM account_evidence_batches", [], |r| r
                .get::<_, i64>(
                0
            ))
            .unwrap(),
            0
        );
        c.execute_batch("DROP TRIGGER collector_fail").unwrap();
        let n = crate::db::commit_collection_attempt(&mut c, &s, &p, Some(&b), None).unwrap();
        assert_eq!(
            crate::db::commit_collection_attempt(&mut c, &s, &p, Some(&b), None).unwrap(),
            n
        );
    }
    #[test]
    fn collector_failure_gap_cannot_be_washed_by_later_window() {
        let mut c = setup();
        let s = crate::db::load_collection_state(&c, &scope(), LedgerSource::FillFees, 200_000_000)
            .unwrap();
        let p = s.plan(200_000_000, None).unwrap();
        let n =
            crate::db::commit_collection_attempt(&mut c, &s, &p, None, Some("HTTP 429")).unwrap();
        assert_eq!(n.observed_through_ms, s.anchor_ms);
        let mut after = n.clone();
        after.turn = 4;
        assert!(after.plan(200_000_000, None).is_err());
    }

    #[test]
    fn collector_plan_rejects_future_state_and_disables_dry_or_once() {
        let c = setup();
        let s = crate::db::load_collection_state(&c, &scope(), LedgerSource::FillFees, 200_000_000)
            .unwrap();
        assert!(s.plan(s.anchor_ms - 1, None).is_err());
        assert!(!should_collect(true, false));
        assert!(!should_collect(false, true));
        assert!(should_collect(false, false));
    }
    #[test]
    fn collector_real_gap_then_retry_preserves_unknown_cost_boundary() {
        let mut c = setup();
        let source = LedgerSource::FillFees;
        let mut s = crate::db::load_collection_state(&c, &scope(), source, 200_000_000).unwrap();
        for turn in 0..4 {
            let retry = crate::db::oldest_collection_retry(&c, &scope(), source).unwrap();
            let p = s.plan(200_000_000, retry).unwrap();
            let b = batch(
                source,
                p.window.start_ms,
                p.window.end_ms,
                serde_json::json!([]),
            );
            s = if turn == 0 || turn == 2 {
                crate::db::commit_collection_attempt(&mut c, &s, &p, None, Some("429")).unwrap()
            } else {
                crate::db::commit_collection_attempt(&mut c, &s, &p, Some(&b), None).unwrap()
            };
            if turn < 3 {
                assert_eq!(s.observed_through_ms, s.anchor_ms);
            }
        }
        assert_eq!(s.observed_through_ms, s.anchor_ms + HOUR_MS);
        // A replay success resolves that exact old failed window. Newer gaps remain explicit.
        assert!(crate::db::oldest_collection_retry(&c, &scope(), source)
            .unwrap()
            .is_none());
    }
    #[test]
    fn collector_scope_and_corrupt_state_are_not_silently_reset() {
        let mut c = setup();
        let src = LedgerSource::FillFees;
        let old = crate::db::load_collection_state(&c, &scope(), src, 200_000_000).unwrap();
        let mut other = scope();
        other.account = "0x0000000000000000000000000000000000000002".into();
        crate::db::initialize_collection(&mut c, &other, 201_000_000).unwrap();
        assert_eq!(
            crate::db::load_collection_state(&c, &scope(), src, 201_000_000).unwrap(),
            old
        );
        c.execute(
            "UPDATE account_evidence_collection_state SET payload='{}' WHERE scope=?1",
            [serde_json::to_string(&scope()).unwrap()],
        )
        .unwrap();
        assert!(crate::db::initialize_collection(&mut c, &scope(), 202_000_000).is_err());
        assert!(crate::db::load_collection_state(&c, &scope(), src, 202_000_000).is_err());
    }
    #[test]
    fn collector_nonfunding_and_mode_changes_never_grant_financial_coverage() {
        let mut c = setup();
        let src = LedgerSource::NonFunding;
        let s = crate::db::load_collection_state(&c, &scope(), src, 200_000_000).unwrap();
        let p = s.plan(200_000_000, None).unwrap();
        let b = batch(
            src,
            p.window.start_ms,
            p.window.end_ms,
            serde_json::json!([
                {"time":p.window.start_ms,"hash":"same-hash","delta":{"type":"deposit","usdc":"123"}}
            ]),
        );
        assert_eq!(b.traversal, LedgerTraversal::QueryComplete);
        let next = crate::db::commit_collection_attempt(&mut c, &s, &p, Some(&b), None).unwrap();
        assert_eq!(next.observed_through_ms, p.window.end_ms);
        assert_eq!(
            c.query_row("SELECT COUNT(*) FROM account_evidence_events", [], |r| r
                .get::<_, i64>(0))
                .unwrap(),
            0
        );
        let mut unsupported = scope();
        unsupported.abstraction = serde_json::json!("new-mode");
        let p = next.plan(200_000_000, None).unwrap();
        let b = LedgerBatch::from_pages(
            unsupported,
            src,
            p.window.clone(),
            200_000_000,
            vec![],
            None,
        )
        .unwrap();
        let n = crate::db::commit_collection_attempt(&mut c, &next, &p, Some(&b), None).unwrap();
        assert_eq!(n.observed_through_ms, next.observed_through_ms);
    }
    struct PrivateDir(PathBuf);
    impl PrivateDir {
        fn new() -> Self {
            static NEXT_DIR: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
            let p = std::env::temp_dir().join(format!(
                "xnlh-collector-{}-{}",
                std::process::id(),
                NEXT_DIR.fetch_add(1, Ordering::SeqCst)
            ));
            std::fs::create_dir(&p).unwrap();
            Self(p)
        }
    }
    impl Drop for PrivateDir {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }

    // Blocking local HTTP fixture, independent of the trading Tokio executor.
    struct InfoFixture {
        url: String,
        stop: Arc<AtomicBool>,
        calls: Arc<std::sync::atomic::AtomicUsize>,
        received: std::sync::mpsc::Receiver<String>,
        release: Arc<AtomicBool>,
        thread: Option<std::thread::JoinHandle<()>>,
    }
    impl InfoFixture {
        fn new(slow: bool) -> Self {
            Self::with_nonfunding(slow, false)
        }
        fn with_nonfunding(slow: bool, nonempty: bool) -> Self {
            Self::with_hold(slow, nonempty, false)
        }
        fn with_ledger_hold() -> Self {
            Self::with_hold(false, false, true)
        }
        fn with_hold(slow: bool, nonempty: bool, ledger_only: bool) -> Self {
            use std::io::{Read, Write};
            let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            listener.set_nonblocking(true).unwrap();
            let url = format!("http://{}/info", listener.local_addr().unwrap());
            let stop = Arc::new(AtomicBool::new(false));
            let quit = stop.clone();
            let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
            let count = calls.clone();
            let release = Arc::new(AtomicBool::new(!slow));
            let allow = release.clone();
            let (tx, received) = std::sync::mpsc::channel();
            let thread = std::thread::spawn(move || {
                while !quit.load(Ordering::Acquire) {
                    let (mut sock, _) = match listener.accept() {
                        Ok(s) => s,
                        Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => {
                            std::thread::sleep(Duration::from_millis(2));
                            continue;
                        }
                        Err(_) => break,
                    };
                    sock.set_read_timeout(Some(Duration::from_secs(1))).unwrap();
                    let mut buf = Vec::new();
                    let mut tmp = [0; 4096];
                    let body = loop {
                        let n = match sock.read(&mut tmp) {
                            Ok(0) | Err(_) => break None,
                            Ok(n) => n,
                        };
                        buf.extend_from_slice(&tmp[..n]);
                        if let Some(i) = buf.windows(4).position(|v| v == b"\r\n\r\n") {
                            let head = String::from_utf8_lossy(&buf[..i]);
                            let len = head
                                .lines()
                                .find_map(|l| {
                                    l.to_ascii_lowercase()
                                        .strip_prefix("content-length:")
                                        .and_then(|v| v.trim().parse::<usize>().ok())
                                })
                                .unwrap_or(0);
                            if buf.len() >= i + 4 + len {
                                break serde_json::from_slice::<serde_json::Value>(
                                    &buf[i + 4..i + 4 + len],
                                )
                                .ok();
                            }
                        }
                    };
                    let Some(body) = body else { continue };
                    count.fetch_add(1, Ordering::SeqCst);
                    let request_type = body["type"].as_str().unwrap_or("unknown").to_string();
                    let _ = tx.send(request_type.clone());
                    // The controlled hold applies to ledger I/O, not scope discovery.
                    while (!ledger_only || request_type != "userAbstraction")
                        && !allow.load(Ordering::Acquire)
                        && !quit.load(Ordering::Acquire)
                    {
                        std::thread::sleep(Duration::from_millis(2));
                    }
                    let out = if body["type"] == "userAbstraction" {
                        "\"unifiedAccount\"".to_string()
                    } else if nonempty && body["type"] == "userNonFundingLedgerUpdates" {
                        serde_json::json!([{"time":body["startTime"],"hash":"principal-fixture",
                            "delta":{"type":"withdraw","usdc":"100","fee":"1"}}])
                        .to_string()
                    } else {
                        "[]".to_string()
                    };
                    let response = format!(
                        "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                        out.len(),
                        out
                    );
                    let _ = sock.write_all(response.as_bytes());
                }
            });
            Self {
                url,
                stop,
                calls,
                received,
                release,
                thread: Some(thread),
            }
        }
        fn context(&self) -> ReadonlyLedgerContext {
            ReadonlyLedgerContext::new(
                &self.url,
                "testnet",
                &scope().account,
                Arc::new(Mutex::new(None)),
            )
            .unwrap()
        }
    }
    impl Drop for InfoFixture {
        fn drop(&mut self) {
            self.stop.store(true, Ordering::Release);
            self.release.store(true, Ordering::Release);
            if let Some(t) = self.thread.take() {
                t.join().unwrap();
            }
        }
    }

    #[tokio::test(flavor = "current_thread")]
    async fn collector_real_worker_slow_http_does_not_occupy_trading_executor_or_db_lock() {
        let dir = PrivateDir::new();
        let path = dir.0.join("trading.db");
        let c = crate::db::open_db(&path).unwrap();
        let server = InfoFixture::new(true);
        let ctx = server.context();
        let stop = Arc::new(AtomicBool::new(false));
        let quit = stop.clone();
        let health = Arc::new(Mutex::new(String::new()));
        let status = health.clone();
        let worker = std::thread::spawn(move || {
            run_worker_with_interval(ctx, path, quit, &status, Duration::from_millis(1))
        });
        server
            .received
            .recv_timeout(Duration::from_secs(3))
            .unwrap();
        // This is the real production worker entry; no replicated collection loop.
        for _ in 0..5 {
            tokio::time::sleep(Duration::from_millis(10)).await;
            c.execute(
                "INSERT OR REPLACE INTO shadow_state VALUES ('test_protection_tick','protected')",
                [],
            )
            .unwrap();
        }
        let cfg = crate::config::AppConfig {
            data_dir: dir.0.clone(),
            alpha_db_path: dir.0.join("alpha.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: true,
            allow_short: true,
        };
        let mut engine = crate::engine::RealTradingEngine::new(
            Arc::new(hl_client::NullBroker),
            signal_builder::BreakoutFactor {
                hold_hours: crate::config::MAX_HOLD_HOURS,
                wick_threshold: crate::config::WICK_THRESHOLD,
                body_threshold: crate::config::BODY_THRESHOLD,
                enable_sweep: crate::config::ENABLE_SWEEP,
            },
            crate::pool::SqliteUniversePool,
            c,
            &cfg,
        )
        .await
        .unwrap();
        tokio::time::timeout(
            Duration::from_secs(1),
            engine.evaluate_exits_and_risk(chrono::Utc::now(), true),
        )
        .await
        .unwrap()
        .unwrap();
        let then = Instant::now();
        stop.store(true, Ordering::Release);
        worker.join().unwrap().unwrap();
        assert!(then.elapsed() < Duration::from_secs(1));
        assert_eq!(server.calls.load(Ordering::SeqCst), 1);
    }
    #[test]
    fn collector_real_worker_busy_db_retains_batch_and_stops_network_until_release() {
        let dir = PrivateDir::new();
        let path = dir.0.join("trading.db");
        let mut lock = crate::db::open_db(&path).unwrap();
        let server = InfoFixture::with_ledger_hold();
        let ctx = server.context();
        let scope = ctx.scope();
        crate::db::initialize_collection(&mut lock, &scope, chrono::Utc::now().timestamp_millis())
            .unwrap();
        // Block only after the worker begins HTTP; otherwise initialization correctly refuses a busy DB.
        server.release.store(false, Ordering::Release);
        let stop = Arc::new(AtomicBool::new(false));
        let quit = stop.clone();
        let health = Arc::new(Mutex::new(String::new()));
        let status = health.clone();
        let worker = std::thread::spawn(move || {
            run_worker_with_interval(ctx, path, quit, &status, Duration::from_millis(1))
        });
        let mut observed_requests = Vec::new();
        let wait_until = Instant::now() + Duration::from_secs(3);
        loop {
            let kind = server
                .received
                .recv_timeout(wait_until.saturating_duration_since(Instant::now()))
                .unwrap();
            observed_requests.push(kind.clone());
            if kind != "userAbstraction" {
                assert!([
                    LedgerSource::FillFees,
                    LedgerSource::Funding,
                    LedgerSource::NonFunding
                ]
                .iter()
                .any(|source| source.endpoint_type() == kind));
                break;
            }
        }
        // Scope discovery may have retried before the first held ledger request.
        // The contract is no additional HTTP once that batch waits for SQLite.
        let paused_calls = server.calls.load(Ordering::SeqCst);
        assert_eq!(observed_requests.len(), paused_calls);
        assert_eq!(
            observed_requests
                .iter()
                .filter(|kind| kind.as_str() != "userAbstraction")
                .count(),
            1
        );
        // An earlier window may already be stored; what matters is the held batch below.
        let stored = |conn: &rusqlite::Connection| {
            conn.query_row("SELECT COUNT(*) FROM account_evidence_batches", [], |r| {
                r.get::<_, i64>(0)
            })
            .unwrap()
        };
        let stored_before_hold = stored(&lock);
        lock.execute_batch("BEGIN IMMEDIATE").unwrap();
        server.release.store(true, Ordering::Release);
        let until = Instant::now() + Duration::from_secs(3);
        while !health.lock().unwrap().contains("database busy") {
            assert!(Instant::now() < until);
            std::thread::sleep(Duration::from_millis(5));
        }
        observed_requests.extend(server.received.try_iter());
        assert_eq!(
            server.calls.load(Ordering::SeqCst),
            paused_calls,
            "requests={observed_requests:?}; {}",
            health.lock().unwrap()
        );
        std::thread::sleep(Duration::from_millis(150));
        assert_eq!(
            server.calls.load(Ordering::SeqCst),
            paused_calls,
            "{}",
            health.lock().unwrap()
        );
        assert_eq!(stored(&lock), stored_before_hold);
        lock.execute_batch("COMMIT").unwrap();
        let until = Instant::now() + Duration::from_secs(3);
        while !health.lock().unwrap().contains("observed_ms=") {
            assert!(Instant::now() < until);
            std::thread::sleep(Duration::from_millis(5));
        }
        stop.store(true, Ordering::Release);
        worker.join().unwrap().unwrap();
        assert!(stored(&lock) > stored_before_hold);
    }
    #[test]
    fn collector_restart_preserves_anchor_and_cas_rejects_old_writer() {
        let dir = PrivateDir::new();
        let path = dir.0.join("ledger.db");
        let mut a = Connection::open(&path).unwrap();
        crate::db::initialize_collection(&mut a, &scope(), 200_000_000).unwrap();
        let s = crate::db::load_collection_state(&a, &scope(), LedgerSource::FillFees, 200_000_000)
            .unwrap();
        let p = s.plan(200_000_000, None).unwrap();
        let b = batch(
            s.source,
            p.window.start_ms,
            p.window.end_ms,
            serde_json::json!([]),
        );
        let n = crate::db::commit_collection_attempt(&mut a, &s, &p, Some(&b), None).unwrap();
        drop(a);
        let mut reopened = Connection::open(&path).unwrap();
        crate::db::initialize_collection(&mut reopened, &scope(), 210_000_000).unwrap();
        assert_eq!(
            crate::db::load_collection_state(&reopened, &scope(), s.source, 210_000_000).unwrap(),
            n
        );
        assert_eq!(
            crate::db::commit_collection_attempt(&mut reopened, &s, &p, Some(&b), None).unwrap(),
            n
        );
        let changed = batch(
            s.source,
            p.window.start_ms,
            p.window.end_ms,
            serde_json::json!([{}]),
        );
        assert!(
            crate::db::commit_collection_attempt(&mut reopened, &s, &p, Some(&changed), None)
                .is_err()
        );
    }
    #[tokio::test(flavor = "current_thread")]
    async fn collector_run_once_real_loop_never_starts_a_supplied_collector() {
        let dir = PrivateDir::new();
        let db_path = dir.0.join("trading.db");
        let conn = crate::db::open_db(&db_path).unwrap();
        let cfg = crate::config::AppConfig {
            data_dir: dir.0.clone(),
            alpha_db_path: dir.0.join("alpha.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: true,
            allow_short: true,
        };
        let engine = crate::engine::RealTradingEngine::new(
            Arc::new(hl_client::NullBroker),
            signal_builder::BreakoutFactor {
                hold_hours: crate::config::MAX_HOLD_HOURS,
                wick_threshold: crate::config::WICK_THRESHOLD,
                body_threshold: crate::config::BODY_THRESHOLD,
                enable_sweep: crate::config::ENABLE_SWEEP,
            },
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();
        let server = InfoFixture::new(false);
        crate::run_loop(engine, true, 1, Some((server.context(), db_path)))
            .await
            .unwrap();
        assert_eq!(server.calls.load(Ordering::SeqCst), 0);
    }
    #[test]
    fn collector_cost_failure_does_not_stop_three_source_http_and_evidence_commits() {
        let dir = PrivateDir::new();
        let path = dir.0.join("trading.db");
        let mut c = crate::db::open_db(&path).unwrap();
        let server = InfoFixture::new(false);
        let ctx = server.context();
        let scope = ctx.scope();
        crate::db::run_cost_attribution(&mut c, &scope, chrono::Utc::now().timestamp_millis());
        c.execute_batch("CREATE TRIGGER fail_cost BEFORE INSERT ON account_cost_revisions BEGIN SELECT RAISE(ABORT,'sidecar fail'); END;").unwrap();
        let stop = Arc::new(AtomicBool::new(false));
        let quit = stop.clone();
        let health = Arc::new(Mutex::new(String::new()));
        let status = health.clone();
        let worker = std::thread::spawn(move || {
            run_worker_with_interval(ctx, path, quit, &status, Duration::from_millis(5))
        });
        let deadline = Instant::now() + Duration::from_secs(5);
        loop {
            let sources: i64 = c
                .query_row(
                    "SELECT COUNT(DISTINCT source) FROM account_evidence_batches",
                    [],
                    |r| r.get(0),
                )
                .unwrap_or(0);
            if sources == 3 && health.lock().unwrap().contains("cost=unavailable/retry") {
                break;
            }
            assert!(Instant::now() < deadline, "{}", health.lock().unwrap());
            std::thread::sleep(Duration::from_millis(5));
        }
        let observed_failure = health.lock().unwrap().clone();
        stop.store(true, Ordering::Release);
        worker.join().unwrap().unwrap();
        // Cancellation may legitimately publish "cancelled" after the failure was observed.
        assert!(observed_failure.contains("cost=unavailable/retry"));
        let receipts: i64 = c
            .query_row("SELECT COUNT(*) FROM account_evidence_batches", [], |r| {
                r.get(0)
            })
            .unwrap();
        assert!(receipts >= 3);
        assert!(
            server.calls.load(Ordering::SeqCst) <= 2 * (receipts as usize + 1),
            "sidecar must add no HTTP calls"
        );
        let revisions: i64 = c
            .query_row("SELECT COUNT(*) FROM account_cost_revisions", [], |r| {
                r.get(0)
            })
            .unwrap();
        assert_eq!(
            revisions, 1,
            "failing sidecar must not consume revision/checkpoint"
        );
    }
    #[test]
    fn principal_real_worker_reports_candidate_boundary() {
        let dir = PrivateDir::new();
        let path = dir.0.join("principal.db");
        let c = crate::db::open_db(&path).unwrap();
        let server = InfoFixture::with_nonfunding(false, true);
        let ctx = server.context();
        let stop = Arc::new(AtomicBool::new(false));
        let quit = stop.clone();
        let health = Arc::new(Mutex::new(String::new()));
        let status = health.clone();
        let worker = std::thread::spawn(move || {
            run_worker_with_interval(ctx, path, quit, &status, Duration::from_millis(20))
        });
        let until = Instant::now() + Duration::from_secs(5);
        let mut observed = String::new();
        while Instant::now() < until {
            observed = health.lock().unwrap().clone();
            if observed.contains("source=userNonFundingLedgerUpdates")
                && observed.contains("observations=1")
            {
                break;
            }
            std::thread::sleep(Duration::from_millis(2));
        }
        stop.store(true, Ordering::Release);
        worker.join().unwrap().unwrap();
        assert!(
            observed.contains("source=userNonFundingLedgerUpdates"),
            "{observed}"
        );
        assert!(
            observed.contains("principal="),
            "missing principal boundary: {observed}"
        );
        assert!(observed.contains("risk_eligible=false"), "{observed}");
        assert!(observed.contains("NAV inactive"), "{observed}");
        assert!(observed.contains("observations=1"), "{observed}");
        assert!(
            observed.contains("WithdrawalAmountFeeRelationUnproven"),
            "{observed}"
        );
        assert_eq!(
            c.query_row("SELECT COUNT(*) FROM trades", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            0
        );
    }

    #[test]
    fn principal_summary_uses_exact_persisted_batch_and_never_masks_new_failures() {
        let mut c = setup();
        let state =
            crate::db::load_collection_state(&c, &scope(), LedgerSource::NonFunding, 200_000_000)
                .unwrap();
        let plan = state.plan(200_000_000, None).unwrap();
        let b = batch(
            state.source,
            plan.window.start_ms,
            plan.window.end_ms,
            serde_json::json!([
                {"time":plan.window.start_ms+1,"hash":"same","delta":{"type":"withdraw","usdc":"100","fee":"1"}}
            ]),
        );
        let _ =
            crate::db::commit_collection_attempt(&mut c, &state, &plan, Some(&b), None).unwrap();
        let before = c
            .query_row("SELECT total_changes()", [], |r| r.get::<_, i64>(0))
            .unwrap();
        let summary = principal_observation_summary(&c, &scope(), Some(&b), 200_000_000);
        assert!(summary.contains("observations=1"), "{summary}");
        assert!(summary.contains("WithdrawalAmountFeeRelationUnproven"));
        assert!(summary.contains("risk_eligible=false"));
        assert_eq!(
            c.query_row("SELECT total_changes()", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            before
        );
        let failed = LedgerBatch::from_pages(
            scope(),
            state.source,
            plan.window.clone(),
            200_000_000,
            vec![],
            Some(LedgerFetchFailure::Http(429)),
        )
        .unwrap();
        let summary = principal_observation_summary(&c, &scope(), Some(&failed), 200_000_000);
        assert!(summary.contains("unavailable"));
        assert!(!summary.contains("observations=1"));
        assert!(
            principal_observation_summary(&c, &scope(), None, 200_000_000)
                .contains("current collection failed")
        );
        c.execute_batch("UPDATE account_evidence_batches SET receipt='{}'")
            .unwrap();
        let summary = principal_observation_summary(&c, &scope(), Some(&b), 200_000_000);
        assert!(summary.contains("unavailable"));
        assert!(!summary.contains('\n'));
        assert!(!summary.contains("observations=1"));
    }
}
