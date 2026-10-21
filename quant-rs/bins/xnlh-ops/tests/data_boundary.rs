//! These regressions launch the production CLI. Every child has a private cwd,
//! HOME and environment, and an isolated network namespace. No test forwards a
//! request to an exchange, reads host credentials, or modifies a real database.
use chrono::{Duration, Utc};
use rusqlite::{params, Connection};
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};

static NEXT_FIXTURE: AtomicU64 = AtomicU64::new(0);

struct Fixture {
    root: PathBuf,
}

impl Fixture {
    fn new() -> Self {
        let workspace = Path::new(env!("CARGO_MANIFEST_DIR"))
            .ancestors()
            .nth(3)
            .expect("xnlh-ops must be inside the workspace");
        let scratch = workspace.join("scratch");
        fs::create_dir_all(&scratch).expect("create scratch");
        let id = NEXT_FIXTURE.fetch_add(1, Ordering::Relaxed);
        let root = scratch.join(format!("rust-data-boundary-{}-{id}", std::process::id()));
        fs::create_dir(&root).expect("create exclusive private fixture");
        Self { root }
    }

    fn path(&self, relative: &str) -> PathBuf {
        self.root.join(relative)
    }

    fn report(&self, data_dir: Option<&str>, override_db: Option<&Path>) -> Output {
        let mut args = vec![
            "report".to_string(),
            "--date".to_string(),
            "2026-10-20".to_string(),
        ];
        if let Some(path) = override_db {
            args.extend([
                "--db-trading".to_string(),
                path.to_string_lossy().into_owned(),
            ]);
        }
        self.run(data_dir, &args)
    }

    fn heartbeat(&self, data_dir: Option<&str>, cli_dir: Option<&str>) -> Output {
        let mut args = vec![
            "heartbeat".to_string(),
            "--fail-threshold".to_string(),
            "99".to_string(),
        ];
        if let Some(path) = cli_dir {
            args.extend(["--data-dir".to_string(), path.to_string()]);
        }
        self.run(data_dir, &args)
    }

    fn run(&self, data_dir: Option<&str>, args: &[String]) -> Output {
        let mut cmd = Command::new("/usr/bin/unshare");
        cmd.args(["-Urnm", "--", env!("CARGO_BIN_EXE_xnlh-ops")])
            .args(args)
            .current_dir(&self.root)
            .env_clear()
            .env("PATH", "/usr/bin:/bin")
            .env("HOME", &self.root)
            .env("LANG", "C.UTF-8")
            // Presence suppresses heartbeat::load_dotenv; the empty value is
            // deliberately not a credential. Network remains unavailable too.
            .env("TELEGRAM_BOT_TOKEN", "");
        if let Some(dir) = data_dir {
            cmd.env("XNLH_DATA_DIR", dir);
        }
        let out = cmd.output().expect("run CLI in private Linux namespace");
        let stderr = String::from_utf8_lossy(&out.stderr);
        assert!(
            !stderr.contains("unshare failed"),
            "namespace unavailable: {stderr}"
        );
        out
    }

    fn legacy(&self) -> PathBuf {
        let path = self.path("data/trading_log.db");
        seed(&path, 2222.0, "LEGACY_B");
        path
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        // The exclusive directory was created under this worktree's scratch.
        // Never enumerate or remove anything outside that owned directory.
        if self
            .root
            .file_name()
            .is_some_and(|name| name.to_string_lossy().starts_with("rust-data-boundary-"))
        {
            let _ = fs::remove_dir_all(&self.root);
        }
    }
}

fn text(out: &Output) -> String {
    format!(
        "{}\n{}",
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    )
}

fn success(out: &Output) -> String {
    assert!(out.status.success(), "CLI failed: {}", text(out));
    text(out)
}

fn failure_without_normal_report(out: &Output) {
    let body = text(out);
    assert!(!out.status.success(), "invalid evidence accepted: {body}");
    assert!(
        !body.contains("风控: 正常"),
        "failure rendered normal: {body}"
    );
    assert!(
        !body.contains("持仓: 空仓"),
        "failure rendered flat: {body}"
    );
}

fn seed(path: &Path, capital: f64, symbol: &str) {
    fs::create_dir_all(path.parent().expect("DB parent")).expect("create private DB parent");
    let conn = Connection::open(path).expect("open private DB");
    conn.execute_batch(
        "CREATE TABLE trades(ts TEXT, pnl REAL);
         CREATE TABLE shadow_state(key TEXT PRIMARY KEY, value TEXT);
         CREATE TABLE position_snapshots(ts TEXT, symbol TEXT, size REAL, entry_price REAL, mark_price REAL);
         CREATE TABLE pool_symbols(symbol TEXT, config TEXT);",
    ).expect("private schema");
    conn.execute(
        "INSERT INTO trades VALUES ('2026-10-20 00:00:00', 11.0)",
        [],
    )
    .unwrap();
    for (key, value) in [
        ("capital", capital.to_string()),
        ("day_start_equity", capital.to_string()),
        ("peak_equity", capital.to_string()),
        ("kill_switch_stopped", "0".to_string()),
        ("kill_switch_reason", "".to_string()),
    ] {
        conn.execute(
            "INSERT INTO shadow_state VALUES (?1, ?2)",
            params![key, value],
        )
        .unwrap();
    }
    conn.execute("INSERT INTO pool_symbols VALUES (?1, '{}')", [symbol])
        .unwrap();
    conn.execute(
        "INSERT INTO position_snapshots VALUES (?1, '__FLAT__', 0, 0, 0)",
        [Utc::now().format("%Y-%m-%d %H:%M:%S").to_string()],
    )
    .unwrap();
}

fn before(path: &Path) -> Vec<u8> {
    fs::read(path).expect("snapshot private file")
}

fn assert_same(path: &Path, original: &[u8]) {
    assert_eq!(
        fs::read(path).expect("read private file after CLI"),
        original,
        "read changed {}",
        path.display()
    );
}

#[test]
fn explicit_missing_directory_never_reads_legacy_or_creates_target() {
    let f = Fixture::new();
    let legacy = f.legacy();
    let old = before(&legacy);
    let selected = f.path("selected-missing");
    let out = f.report(selected.to_str(), None);
    failure_without_normal_report(&out);
    assert!(!text(&out).contains("权益 2222.00"), "legacy B leaked");
    assert!(!selected.exists(), "report created the selected directory");
    assert_same(&legacy, &old);
}

#[test]
fn selected_missing_zero_and_corrupt_database_never_render_healthy() {
    for state in ["missing", "zero", "corrupt"] {
        let f = Fixture::new();
        let legacy = f.legacy();
        let old = before(&legacy);
        let selected = f.path("selected");
        fs::create_dir(&selected).unwrap();
        let db = selected.join("trading_log.db");
        if state != "missing" {
            fs::write(
                &db,
                if state == "zero" {
                    b"".as_slice()
                } else {
                    b"broken SQLite".as_slice()
                },
            )
            .unwrap();
        }
        let selected_before = db.exists().then(|| before(&db));
        failure_without_normal_report(&f.report(selected.to_str(), None));
        assert_same(&legacy, &old);
        if let Some(original) = selected_before {
            assert_same(&db, &original);
        } else {
            assert!(!db.exists(), "report created missing DB");
        }
    }
}

#[test]
fn selected_database_and_cli_override_are_independent() {
    let f = Fixture::new();
    let legacy = f.legacy();
    let old = before(&legacy);
    let selected = f.path("selected/trading_log.db");
    seed(&selected, 1111.0, "SELECTED_A");
    let selected_before = before(&selected);
    let out = success(&f.report(selected.parent().unwrap().to_str(), None));
    assert!(out.contains("权益 1111.00"), "{out}");
    assert!(!out.contains("2222.00"), "legacy B leaked: {out}");
    assert!(
        out.contains("持仓: 空仓"),
        "valid fresh flat marker not recognized: {out}"
    );
    let override_db = f.path("override/trading_log.db");
    seed(&override_db, 3333.0, "OVERRIDE_C");
    let override_before = before(&override_db);
    for invalid_env in [
        f.path("missing-env").to_string_lossy().into_owned(),
        "   ".to_string(),
    ] {
        let out = success(&f.report(Some(&invalid_env), Some(&override_db)));
        assert!(out.contains("权益 3333.00"), "CLI override ignored: {out}");
    }
    assert_same(&legacy, &old);
    assert_same(&selected, &selected_before);
    assert_same(&override_db, &override_before);
}

#[test]
fn invalid_explicit_directories_fail_without_legacy_fallback() {
    for kind in ["empty", "spaces", "file"] {
        let f = Fixture::new();
        let legacy = f.legacy();
        let old = before(&legacy);
        let file = f.path("not-a-directory");
        fs::write(&file, "file marker").unwrap();
        let value = match kind {
            "empty" => "",
            "spaces" => "   ",
            _ => file.to_str().unwrap(),
        };
        let out = f.report(Some(value), None);
        failure_without_normal_report(&out);
        assert!(
            text(&out).contains("XNLH_DATA_DIR"),
            "directory error lacks source: {}",
            text(&out)
        );
        assert_same(&legacy, &old);
    }
}

#[test]
fn unset_environment_preserves_data_then_quant_data_discovery() {
    let f = Fixture::new();
    let legacy = f.legacy();
    let quant_db = f.path("quant/data/trading_log.db");
    seed(&quant_db, 4444.0, "QUANT_D");
    let quant_before = before(&quant_db);
    let out = success(&f.report(None, None));
    assert!(
        out.contains("权益 2222.00"),
        "data precedence changed: {out}"
    );
    fs::remove_file(&legacy).unwrap();
    let out = success(&f.report(None, None));
    assert!(
        out.contains("权益 4444.00"),
        "quant/data fallback changed: {out}"
    );
    assert_same(&quant_db, &quant_before);
}

#[test]
fn relative_explicit_directory_stays_relative_to_private_cwd() {
    let f = Fixture::new();
    f.legacy();
    let selected = f.path("relative/trading_log.db");
    seed(&selected, 1111.0, "SELECTED_A");
    let original = before(&selected);
    let out = success(&f.report(Some("relative"), None));
    assert!(
        out.contains("权益 1111.00"),
        "relative selection changed: {out}"
    );
    assert_same(&selected, &original);
}

#[test]
fn heartbeat_missing_environment_directory_writes_only_selected_state() {
    let f = Fixture::new();
    let legacy = f.legacy();
    let old_db = before(&legacy);
    let old_state = f.path("data/real_heartbeat_state.json");
    let old_state_bytes =
        br#"{"fail_count":7,"last_alert":0.0,"last_ok":0.0,"last_daily_ping":null}"#;
    fs::write(&old_state, old_state_bytes).unwrap();
    let selected = f.path("selected-missing");
    let out = f.heartbeat(selected.to_str(), None);
    assert!(
        !out.status.success(),
        "missing inputs should fail heartbeat"
    );
    assert!(
        selected.join("real_heartbeat_state.json").exists(),
        "selected state missing: {}",
        text(&out)
    );
    assert_same(&old_state, old_state_bytes);
    assert_same(&legacy, &old_db);
}

#[test]
fn heartbeat_cli_directory_wins_and_empty_cli_is_rejected() {
    let f = Fixture::new();
    f.legacy();
    let selected = f.path("cli-selected");
    let out = f.heartbeat(Some("   "), selected.to_str());
    assert!(
        !out.status.success(),
        "missing DB inputs should fail heartbeat"
    );
    assert!(
        selected.join("real_heartbeat_state.json").exists(),
        "CLI directory ignored: {}",
        text(&out)
    );
    assert!(
        !f.path("data/real_heartbeat_state.json").exists(),
        "state escaped to B"
    );
    let out = f.heartbeat(Some("   "), Some(""));
    assert!(!out.status.success(), "empty CLI directory accepted");
    assert!(
        !f.path("real_heartbeat_state.json").exists(),
        "empty CLI wrote cwd state"
    );
}

#[test]
fn real_zero_equity_and_fresh_flat_snapshot_remain_valid() {
    let f = Fixture::new();
    let db = f.path("selected/trading_log.db");
    seed(&db, 0.0, "ZERO_A");
    let original = before(&db);
    let out = success(&f.report(db.parent().unwrap().to_str(), None));
    assert!(out.contains("权益 0.00"), "real zero was discarded: {out}");
    assert!(
        out.contains("持仓: 空仓"),
        "verified flat was discarded: {out}"
    );
    assert!(
        !out.contains("NaN") && !out.contains("inf"),
        "invalid derived percentage: {out}"
    );
    assert_same(&db, &original);
}

#[test]
fn report_missing_tables_and_bad_required_fields_fail_closed() {
    for table in ["trades", "shadow_state", "position_snapshots"] {
        let f = Fixture::new();
        let db = f.path("selected/trading_log.db");
        seed(&db, 1111.0, "SELECTED_A");
        Connection::open(&db)
            .unwrap()
            .execute(&format!("DROP TABLE {table}"), [])
            .unwrap();
        let original = before(&db);
        failure_without_normal_report(&f.report(db.parent().unwrap().to_str(), None));
        assert_same(&db, &original);
    }
    for key in [
        "capital",
        "day_start_equity",
        "peak_equity",
        "kill_switch_stopped",
    ] {
        let f = Fixture::new();
        let db = f.path("selected/trading_log.db");
        seed(&db, 1111.0, "SELECTED_A");
        Connection::open(&db)
            .unwrap()
            .execute("DELETE FROM shadow_state WHERE key=?1", [key])
            .unwrap();
        failure_without_normal_report(&f.report(db.parent().unwrap().to_str(), None));
    }
    for (key, value) in [
        ("capital", "invalid"),
        ("capital", "NaN"),
        ("capital", "inf"),
        ("day_start_equity", "-inf"),
        ("peak_equity", "NaN"),
        ("kill_switch_stopped", "false"),
        ("kill_switch_stopped", "2"),
    ] {
        let f = Fixture::new();
        let db = f.path("selected/trading_log.db");
        seed(&db, 1111.0, "SELECTED_A");
        Connection::open(&db)
            .unwrap()
            .execute(
                "UPDATE shadow_state SET value=?1 WHERE key=?2",
                params![value, key],
            )
            .unwrap();
        let original = before(&db);
        failure_without_normal_report(&f.report(db.parent().unwrap().to_str(), None));
        assert_same(&db, &original);
    }
}

#[test]
fn absent_stale_future_and_malformed_snapshots_are_unknown_not_flat() {
    for state in ["absent", "stale", "future", "malformed"] {
        let f = Fixture::new();
        let db = f.path("selected/trading_log.db");
        seed(&db, 1111.0, "SELECTED_A");
        let conn = Connection::open(&db).unwrap();
        if state == "absent" {
            conn.execute("DELETE FROM position_snapshots", []).unwrap();
        } else {
            let timestamp = match state {
                "stale" => (Utc::now() - Duration::hours(1))
                    .format("%Y-%m-%d %H:%M:%S")
                    .to_string(),
                "future" => (Utc::now() + Duration::hours(1))
                    .format("%Y-%m-%d %H:%M:%S")
                    .to_string(),
                _ => "malformed time".to_string(),
            };
            conn.execute("UPDATE position_snapshots SET ts=?1", [timestamp])
                .unwrap();
        }
        drop(conn);
        let original = before(&db);
        let out = text(&f.report(db.parent().unwrap().to_str(), None));
        assert!(
            out.contains("未知"),
            "missing snapshot not identified: {out}"
        );
        assert!(!out.contains("持仓: 空仓"), "unverified flat: {out}");
        assert_same(&db, &original);
    }
}

#[test]
fn nonzero_positions_and_conflicting_flat_batch_are_distinguished() {
    let f = Fixture::new();
    let db = f.path("selected/trading_log.db");
    seed(&db, 1111.0, "SELECTED_A");
    let conn = Connection::open(&db).unwrap();
    conn.execute(
        "UPDATE position_snapshots SET symbol='CRWV',size=0.5,entry_price=100,mark_price=101",
        [],
    )
    .unwrap();
    drop(conn);
    let out = success(&f.report(db.parent().unwrap().to_str(), None));
    assert!(
        out.contains("CRWV") && !out.contains("持仓: 空仓"),
        "real position lost: {out}"
    );
    let conn = Connection::open(&db).unwrap();
    let ts: String = conn
        .query_row("SELECT ts FROM position_snapshots LIMIT 1", [], |row| {
            row.get(0)
        })
        .unwrap();
    conn.execute(
        "INSERT INTO position_snapshots VALUES (?1,'__FLAT__',0,0,0)",
        [ts],
    )
    .unwrap();
    drop(conn);
    let out = f.report(db.parent().unwrap().to_str(), None);
    let body = text(&out);
    assert!(
        !body.contains("持仓: 空仓"),
        "conflicting snapshot marked flat: {body}"
    );
    assert!(
        !out.status.success() || body.contains("未知"),
        "conflicting batch accepted without uncertainty: {body}"
    );
}

#[test]
fn malformed_position_values_never_become_flat_or_healthy() {
    for value in [f64::INFINITY, f64::NEG_INFINITY, f64::NAN] {
        let f = Fixture::new();
        let db = f.path("selected/trading_log.db");
        seed(&db, 1111.0, "SELECTED_A");
        Connection::open(&db).unwrap().execute("UPDATE position_snapshots SET symbol='CRWV',size=?1,entry_price=100,mark_price=101",[value]).unwrap();
        failure_without_normal_report(&f.report(db.parent().unwrap().to_str(), None));
    }
}

fn fixture_files(root: &Path) -> BTreeMap<PathBuf, Vec<u8>> {
    fn collect(base: &Path, current: &Path, files: &mut BTreeMap<PathBuf, Vec<u8>>) {
        for entry in fs::read_dir(current).expect("enumerate private fixture") {
            let entry = entry.expect("private directory entry");
            let path = entry.path();
            if entry.file_type().expect("private file type").is_dir() {
                collect(base, &path, files);
            } else {
                files.insert(
                    path.strip_prefix(base)
                        .expect("owned fixture path")
                        .to_path_buf(),
                    fs::read(path).expect("snapshot private fixture file"),
                );
            }
        }
    }
    let mut files = BTreeMap::new();
    collect(root, root, &mut files);
    files
}

#[test]
fn all_default_path_consumers_reject_invalid_directory_before_side_effects() {
    // These are invalid-input short-circuit tests, not execution/validation of
    // rotation, refresh, parity algorithms or real exchange/notification calls.
    for command in [
        "breadth",
        "features",
        "evaluate",
        "score",
        "rotate",
        "refresh",
        "universe-report",
        "doctor",
        "fills",
        "preflight",
        "signals",
        "signal-parity",
        "sltp-parity",
    ] {
        for invalid_kind in ["file", "spaces"] {
            let f = Fixture::new();
            f.legacy();
            let invalid_file = f.path("not-a-directory");
            fs::write(&invalid_file, b"private invalid directory marker").unwrap();
            let selected = if invalid_kind == "file" {
                invalid_file.to_string_lossy().into_owned()
            } else {
                "   ".to_string()
            };
            let universe = f.path("uncreated-target/universe.db");
            let output = f.path("uncreated-output/parity.json");
            let mut args = vec![command.to_string()];
            match command {
                "features" | "evaluate" | "score" => {
                    args.extend([
                        "--db-universe".to_string(),
                        universe.to_string_lossy().into_owned(),
                    ]);
                }
                "rotate" => {
                    args.extend([
                        "--full".to_string(),
                        "--db-universe".to_string(),
                        universe.to_string_lossy().into_owned(),
                    ]);
                }
                "signal-parity" | "sltp-parity" => {
                    args.extend([
                        "--symbols".to_string(),
                        "XYZ-CRWV".to_string(),
                        "--out".to_string(),
                        output.to_string_lossy().into_owned(),
                    ]);
                }
                _ => {}
            }
            let original = fixture_files(&f.root);
            let out = f.run(Some(&selected), &args);
            let body = text(&out);
            assert!(
                !out.status.success(),
                "{command}/{invalid_kind} accepted an invalid directory: {body}"
            );
            assert!(
                body.contains("XNLH_DATA_DIR"),
                "{command}/{invalid_kind} did not stop at directory validation: {body}"
            );
            assert_eq!(
                fixture_files(&f.root),
                original,
                "{command}/{invalid_kind} created/modified a file before rejecting the directory"
            );
            assert!(!universe.exists(), "{command} created universe DB");
            assert!(!output.exists(), "{command} created parity output");
            assert!(
                !f.path("data/real_heartbeat_state.json").exists(),
                "{command} created a heartbeat state"
            );
        }
    }
}
