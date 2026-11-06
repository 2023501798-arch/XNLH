//! Exercise the actual CLI without exchange/network/host credentials.
use chrono::{Duration, Utc};
use rusqlite::{params, Connection};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};

static NEXT: AtomicU64 = AtomicU64::new(0);

struct Fixture {
    root: PathBuf,
}
impl Fixture {
    fn new() -> Self {
        let scratch = Path::new(env!("CARGO_MANIFEST_DIR"))
            .ancestors()
            .nth(3)
            .unwrap()
            .join("scratch");
        fs::create_dir_all(&scratch).unwrap();
        let root = scratch.join(format!(
            "pool-boundary-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&root).unwrap();
        let selected = root.join("selected");
        fs::create_dir(&selected).unwrap();
        let now = (Utc::now() - Duration::seconds(10))
            .format("%Y-%m-%d %H:%M:%S")
            .to_string();
        let conn = Connection::open(selected.join("trading_log.db")).unwrap();
        conn.execute_batch(
            "CREATE TABLE equity(ts TEXT); CREATE TABLE shadow_state(key TEXT,value TEXT);
            CREATE TABLE pool_symbols(symbol,config);
            CREATE TABLE signals(ts TEXT,symbol TEXT,direction TEXT,status TEXT);",
        )
        .unwrap();
        conn.execute("INSERT INTO equity VALUES(?1)", [&now])
            .unwrap();
        conn.execute(
            "INSERT INTO shadow_state VALUES('breadth_gate_state',?1)",
            [serde_json::json!({"asof":now,"day":&now[..10],"state":"OFF"}).to_string()],
        )
        .unwrap();
        let alpha = Connection::open(selected.join("alpha_os.db")).unwrap();
        alpha
            .execute_batch("CREATE TABLE ohlcv_1h(symbol TEXT,ts TEXT);")
            .unwrap();
        for symbol in ["LEGACY_ONLY", "SNDK", "SPCX"] {
            alpha
                .execute("INSERT INTO ohlcv_1h VALUES(?1,?2)", params![symbol, now])
                .unwrap();
        }
        let legacy = root.join("quant/universe");
        fs::create_dir_all(&legacy).unwrap();
        Connection::open(legacy.join("universe.db"))
            .unwrap()
            .execute_batch(
                "CREATE TABLE symbols(base_asset TEXT,state TEXT);
                INSERT INTO symbols VALUES('LEGACY_ONLY','PRODUCTION');",
            )
            .unwrap();
        Self { root }
    }
    fn conn(&self) -> Connection {
        Connection::open(self.root.join("selected/trading_log.db")).unwrap()
    }
    fn cli(&self, args: &[&str]) -> Output {
        Command::new("unshare")
            .args(["-Urnm", "--", env!("CARGO_BIN_EXE_xnlh-ops")])
            .args(args)
            .current_dir(&self.root)
            .env_clear()
            .env("PATH", "/usr/bin:/bin")
            .env("HOME", &self.root)
            .env("TELEGRAM_BOT_TOKEN", "")
            .env("XNLH_DATA_DIR", self.root.join("selected"))
            .output()
            .unwrap()
    }
    fn heartbeat(&self) -> Output {
        self.cli(&["heartbeat", "--fail-threshold", "99"])
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.root).unwrap();
    }
}
fn text(out: &Output) -> String {
    format!(
        "{}{}",
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    )
}

#[test]
fn uncertain_pool_never_becomes_healthy_using_legacy_or_default_bars() {
    for kind in [
        "missing",
        "broken",
        "empty",
        "inactive",
        "bad_json",
        "active_string",
        "active_null",
        "config_array",
        "bad_row",
        "conflicting_flags",
        "blank_symbol",
        "bad_config_type",
    ] {
        let f = Fixture::new();
        match kind {
            "missing" => {
                f.conn().execute_batch("DROP TABLE pool_symbols").unwrap();
            }
            "broken" => {
                f.conn()
                    .execute_batch("DROP TABLE pool_symbols; CREATE TABLE pool_symbols(bad TEXT)")
                    .unwrap();
            }
            "empty" => {}
            "conflicting_flags" => {
                f.conn()
                    .execute_batch(
                        r#"INSERT INTO pool_symbols VALUES('LEGACY_ONLY','{"active":false}');
                   INSERT INTO pool_symbols VALUES('LEGACY_ONLY','{"active":true}');"#,
                    )
                    .unwrap();
            }
            "blank_symbol" => {
                f.conn()
                    .execute_batch("INSERT INTO pool_symbols VALUES('   ','{}')")
                    .unwrap();
            }
            "bad_config_type" => {
                f.conn()
                    .execute_batch("INSERT INTO pool_symbols VALUES('LEGACY_ONLY',123)")
                    .unwrap();
            }

            "inactive" => {
                f.conn()
                    .execute(
                        "INSERT INTO pool_symbols VALUES('LEGACY_ONLY',?1)",
                        [r#"{"active":false}"#],
                    )
                    .unwrap();
            }
            "bad_row" => {
                f.conn().execute_batch("INSERT INTO pool_symbols VALUES('LEGACY_ONLY','{}');INSERT INTO pool_symbols VALUES(NULL,'{}');").unwrap();
            }
            _ => {
                let cfg = match kind {
                    "bad_json" => "BROKEN",
                    "active_string" => r#"{"active":"false"}"#,
                    "active_null" => r#"{"active":null}"#,
                    _ => "[]",
                };
                f.conn()
                    .execute("INSERT INTO pool_symbols VALUES('LEGACY_ONLY',?1)", [cfg])
                    .unwrap();
            }
        }
        let before = fs::read(f.root.join("selected/trading_log.db")).unwrap();
        for expected_count in [1, 2] {
            let output = f.heartbeat();
            let body = text(&output);
            assert!(!output.status.success(), "{kind}: {body}");
            assert!(body.contains("执行池不可确认"), "{kind}: {body}");
            assert!(!body.contains("[OK]"), "{kind}: {body}");
            let state: serde_json::Value = serde_json::from_slice(
                &fs::read(f.root.join("selected/real_heartbeat_state.json")).unwrap(),
            )
            .unwrap();
            assert_eq!(state["fail_count"], expected_count, "{kind}");
        }
        assert_eq!(
            fs::read(f.root.join("selected/trading_log.db")).unwrap(),
            before
        );
    }
}

#[test]
fn legitimate_legacy_configs_and_duplicates_remain_supported() {
    for config in [None, Some("{}"), Some(r#"{"active":true}"#)] {
        let f = Fixture::new();
        f.conn()
            .execute(
                "INSERT INTO pool_symbols VALUES('LEGACY_ONLY',?1)",
                [config],
            )
            .unwrap();
        f.conn()
            .execute(
                "INSERT INTO pool_symbols VALUES('LEGACY_ONLY',?1)",
                [config],
            )
            .unwrap();
        let result = f.heartbeat();
        assert!(result.status.success(), "{}", text(&result));
        assert!(text(&result).contains("[OK]"));
        assert!(text(&result).contains(r#"(pool_symbols): ["LEGACY_ONLY"]"#));
    }
}

#[test]
fn non_heartbeat_consumers_reject_unknown_pool_before_other_work() {
    for args in [vec!["preflight"], vec!["signals", "--json"]] {
        let f = Fixture::new();
        let result = f.cli(&args);
        assert!(!result.status.success(), "{}", text(&result));
        assert!(
            text(&result).contains("执行池不可确认"),
            "{}",
            text(&result)
        );
        assert!(!f.root.join("selected/real_heartbeat_state.json").exists());
    }
}

#[test]
fn repaired_pool_recovers_from_persisted_failure() {
    let f = Fixture::new();
    assert!(!f.heartbeat().status.success());
    f.conn()
        .execute_batch("INSERT INTO pool_symbols VALUES('LEGACY_ONLY','{}')")
        .unwrap();
    let result = f.heartbeat();
    assert!(result.status.success(), "{}", text(&result));
    let state: serde_json::Value = serde_json::from_slice(
        &fs::read(f.root.join("selected/real_heartbeat_state.json")).unwrap(),
    )
    .unwrap();
    assert_eq!(state["fail_count"], 0);
}

#[test]
fn signals_override_uses_pool_from_the_same_explicit_ledger() {
    let f = Fixture::new();
    let override_db = f.root.join("signals override #?.db");
    let conn = Connection::open(&override_db).unwrap();
    conn.execute_batch(
        "CREATE TABLE pool_symbols(symbol TEXT,config TEXT);
        INSERT INTO pool_symbols VALUES('OVERRIDE_ONLY','{}');
        CREATE TABLE signals(ts TEXT,symbol TEXT,direction TEXT,status TEXT);",
    )
    .unwrap();
    conn.execute(
        "INSERT INTO signals VALUES(?1,'OVERRIDE_ONLY','LONG','EXECUTED')",
        [Utc::now().format("%Y-%m-%d %H:%M:%S").to_string()],
    )
    .unwrap();
    let out = f.cli(&[
        "signals",
        "--db-trading",
        override_db.to_str().unwrap(),
        "--json",
    ]);
    assert!(out.status.success(), "{}", text(&out));
    let body: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(
        body["per_symbol"],
        serde_json::json!([{"symbol":"OVERRIDE_ONLY", "long":1, "short":0}])
    );
    conn.execute("DELETE FROM pool_symbols", []).unwrap();
    f.conn()
        .execute_batch("INSERT INTO pool_symbols VALUES('LEGACY_ONLY','{}')")
        .unwrap();
    let out = f.cli(&[
        "signals",
        "--db-trading",
        override_db.to_str().unwrap(),
        "--json",
    ]);
    assert!(!out.status.success(), "{}", text(&out));
    assert!(text(&out).contains("执行池不可确认"));
}

#[test]
fn rotation_preview_and_full_guard_leave_both_databases_unchanged() {
    let f = Fixture::new();
    let upath = f.root.join("selected/universe.db");
    let u = Connection::open(&upath).unwrap();
    u.execute_batch("CREATE TABLE symbols(symbol TEXT,state TEXT,state_since TEXT,status TEXT,base_asset TEXT);
        INSERT INTO symbols VALUES('XYZ-A','SHADOW','','ACTIVE','A'),('XYZ-B','PRODUCTION','','ACTIVE','B');
        CREATE TABLE asset_scores(symbol TEXT,eval_date TEXT,expectancy_30d REAL,pf_30d REAL);
        CREATE TABLE rolling_eval(symbol TEXT,eval_date TEXT,window TEXT,win_rate REAL,mdd REAL,expectancy REAL,pf REAL,trades INTEGER);
        CREATE TABLE context_features(symbol TEXT,eval_date TEXT,atr_pct REAL);").unwrap();
    for day in ["2026-11-01", "2026-11-02"] {
        for (sym, e, pf, wr) in [("XYZ-A", 2., 2., 0.8), ("XYZ-B", 0.2, 1.1, 0.4)] {
            u.execute(
                "INSERT INTO asset_scores VALUES(?1,?2,?3,?4)",
                params![sym, day, e, pf],
            )
            .unwrap();
            u.execute(
                "INSERT INTO rolling_eval VALUES(?1,?2,'30D',?3,1,?4,?5,20)",
                params![sym, day, wr, e, pf],
            )
            .unwrap();
        }
    }
    drop(u);
    let tpath = f.root.join("selected/trading_log.db");
    let before_u = fs::read(&upath).unwrap();
    let before_t = fs::read(&tpath).unwrap();
    let args = [
        "rotate",
        "--date",
        "2026-11-05",
        "--db-universe",
        upath.to_str().unwrap(),
        "--db-trading",
        tpath.to_str().unwrap(),
    ];
    let out = f.cli(&args);
    assert!(out.status.success(), "{}", text(&out));
    assert!(text(&out).contains("[PREVIEW]"));
    assert_eq!(fs::read(&upath).unwrap(), before_u);
    assert_eq!(fs::read(&tpath).unwrap(), before_t);
    let mut full = args.to_vec();
    full.push("--full");
    let out = f.cli(&full);
    assert!(!out.status.success());
    assert!(text(&out).contains("pass --write explicitly"));
    assert_eq!(fs::read(&upath).unwrap(), before_u);
    assert_eq!(fs::read(&tpath).unwrap(), before_t);
}
