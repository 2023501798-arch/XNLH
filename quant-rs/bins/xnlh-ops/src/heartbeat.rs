use anyhow::{Context, Result};
use chrono::{DateTime, NaiveDate, NaiveDateTime, TimeZone, Utc};
use rusqlite::{Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::time::Duration;

/// 1H K 线容差: 60 分钟(K 线自身跨度) + 60 分钟(等待下根收盘) + 30 分钟(网络重试与调度容差) = 150 分钟。
/// 原 90 分钟在每小时后半段 (:35~:55) 会将上一小时合规 K 线误判为 stale 导致假警。
pub const BAR_MAX_AGE_MIN: f64 = 150.0;
pub const EQUITY_MAX_AGE_MIN: f64 = 10.0;
/// 面包度门禁容差: 每日 07:15 UTC 调度一次, 36 小时容纳一次正常调度 + 12h 缓冲。
pub const BREADTH_GATE_MAX_AGE_MIN: f64 = 36.0 * 60.0; // 2160 分钟
#[allow(dead_code)]
pub const DEFAULT_FAIL_THRESHOLD: u32 = 3;
pub const ALERT_COOLDOWN_S: f64 = 900.0;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct HeartbeatState {
    #[serde(default)]
    pub fail_count: u32,
    #[serde(default)]
    pub last_alert: f64,
    #[serde(default)]
    pub last_ok: f64,
    #[serde(default)]
    pub last_daily_ping: Option<String>,
}

impl Default for HeartbeatState {
    fn default() -> Self {
        Self {
            fail_count: 0,
            last_alert: 0.0,
            last_ok: 0.0,
            last_daily_ping: None,
        }
    }
}

pub fn parse_any_datetime(s: &str) -> Option<DateTime<Utc>> {
    DateTime::parse_from_rfc3339(s)
        .map(|dt| dt.with_timezone(&Utc))
        .or_else(|_| {
            NaiveDateTime::parse_from_str(s, "%Y-%m-%d %H:%M:%S")
                .map(|dt| Utc.from_utc_datetime(&dt))
        })
        .or_else(|_| {
            NaiveDateTime::parse_from_str(s, "%Y-%m-%dT%H:%M:%S")
                .map(|dt| Utc.from_utc_datetime(&dt))
        })
        .or_else(|_| {
            NaiveDate::parse_from_str(s, "%Y-%m-%d")
                .map(|d| Utc.from_utc_datetime(&d.and_hms_opt(0, 0, 0).unwrap()))
        })
        .ok()
}

pub fn age_minutes(ts_str: &str, now: DateTime<Utc>) -> Option<f64> {
    let dt = parse_any_datetime(ts_str)?;
    Some((now - dt).num_seconds() as f64 / 60.0)
}

pub fn load_state(path: &Path) -> HeartbeatState {
    if path.exists() {
        if let Ok(content) = std::fs::read_to_string(path) {
            if let Ok(st) = serde_json::from_str::<HeartbeatState>(&content) {
                return st;
            }
        }
    }
    HeartbeatState::default()
}

pub fn save_state(path: &Path, state: &HeartbeatState) -> Result<()> {
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let s = serde_json::to_string(state)?;
    std::fs::write(path, s)?;
    Ok(())
}

pub fn load_dotenv() {
    if std::env::var("TELEGRAM_BOT_TOKEN").is_ok() {
        return;
    }
    let candidates = [
        PathBuf::from("/opt/xnlh/.env"),
        PathBuf::from(".env"),
        PathBuf::from("../.env"),
    ];
    for p in &candidates {
        if !p.exists() {
            continue;
        }
        if let Ok(content) = std::fs::read_to_string(p) {
            for line in content.lines() {
                let line = line.trim();
                if line.is_empty() || line.starts_with('#') {
                    continue;
                }
                if let Some((k, v)) = line.split_once('=') {
                    let k = k.trim();
                    let v = v.trim().trim_matches('"').trim_matches('\'');
                    if std::env::var(k).is_err() {
                        std::env::set_var(k, v);
                    }
                }
            }
            if std::env::var("TELEGRAM_BOT_TOKEN").is_ok() {
                return;
            }
        }
    }
}

pub async fn send_telegram(client: &reqwest::Client, text: &str) -> bool {
    let token = std::env::var("TELEGRAM_BOT_TOKEN").unwrap_or_default();
    let chat = std::env::var("TELEGRAM_CHAT_ID").unwrap_or_default();
    if token.is_empty() || chat.is_empty() {
        println!("[WARN] telegram not configured, alert skipped");
        return false;
    }
    let url = format!("https://api.telegram.org/bot{}/sendMessage", token);
    let body = serde_json::json!({
        "chat_id": chat,
        "text": text,
        "parse_mode": "HTML"
    });
    match client
        .post(&url)
        .json(&body)
        .timeout(Duration::from_secs(10))
        .send()
        .await
    {
        Ok(resp) => {
            let status = resp.status();
            if status.is_success() {
                if let Ok(val) = resp.json::<serde_json::Value>().await {
                    if val.get("ok").and_then(|v| v.as_bool()).unwrap_or(false) {
                        return true;
                    }
                }
            }
            println!("[WARN] telegram rejected: HTTP {}", status);
            false
        }
        Err(e) => {
            println!("[WARN] telegram send failed: {}", e);
            false
        }
    }
}

/// 活跃交易池动态解析 (三级回退):
/// 1. trading_log.db pool_symbols 表 (config JSON 的 active 字段过滤)
/// 2. universe.db symbols WHERE state='PRODUCTION' (base_asset 列)
/// 3. 代码默认 ['SNDK', 'SPCX']
pub fn resolve_pool_symbols(data_dir: &Path) -> (Vec<String>, &'static str) {
    let trading_db = data_dir.join("trading_log.db");
    if trading_db.exists() {
        if let Ok(conn) = Connection::open(&trading_db) {
            if let Ok(mut stmt) = conn.prepare("SELECT symbol, config FROM pool_symbols") {
                if let Ok(rows) = stmt.query_map([], |r| {
                    let sym: String = r.get(0)?;
                    let cfg: Option<String> = r.get(1)?;
                    Ok((sym, cfg))
                }) {
                    let mut syms = Vec::new();
                    let mut seen = HashSet::new();
                    for item in rows.flatten() {
                        let (s, cfg) = item;
                        let active = cfg
                            .as_deref()
                            .and_then(|c| serde_json::from_str::<serde_json::Value>(c).ok())
                            .and_then(|v| v.get("active").and_then(|a| a.as_bool()))
                            .unwrap_or(true);
                        if active && seen.insert(s.clone()) {
                            syms.push(s);
                        }
                    }
                    if !syms.is_empty() {
                        return (syms, "pool_symbols");
                    }
                }
            }
        }
    }

    let udb_candidates = [
        data_dir.join("universe.db"),
        data_dir.join("universe_hl.db"),
        PathBuf::from("quant/universe/universe.db"),
        PathBuf::from("../quant/universe/universe.db"),
    ];
    for udb in &udb_candidates {
        if udb.exists() {
            if let Ok(conn) = Connection::open(udb) {
                if let Ok(mut stmt) =
                    conn.prepare("SELECT base_asset FROM symbols WHERE state = 'PRODUCTION'")
                {
                    if let Ok(rows) = stmt.query_map([], |r| r.get::<_, String>(0)) {
                        let mut syms = Vec::new();
                        let mut seen = HashSet::new();
                        for s in rows.flatten() {
                            if !s.is_empty() && seen.insert(s.clone()) {
                                syms.push(s);
                            }
                        }
                        if !syms.is_empty() {
                            return (syms, "PRODUCTION");
                        }
                    }
                }
            }
        }
    }

    (vec!["SNDK".to_string(), "SPCX".to_string()], "code-default")
}

/// 双信号存活与新鲜度判定:
/// 1. alpha_os.db: 池内每个标的最新 1H bar 距今 <= `BAR_MAX_AGE_MIN`(150 分钟, 见文件头说明)
/// 2. trading_log.db: equity 表 MAX(ts) 距今 <= `EQUITY_MAX_AGE_MIN`(10 分钟)
pub fn check_signals(
    alpha_db: &Path,
    trading_db: &Path,
    symbols: &[String],
    now: DateTime<Utc>,
) -> Vec<String> {
    let mut problems = Vec::new();

    // 信号 1: alpha_os.db 池内标的最新 bar
    if !alpha_db.exists() {
        problems.push("alpha_os.db not found".to_string());
    } else if let Ok(conn) = Connection::open(alpha_db) {
        for sym in symbols {
            let res: Result<Option<String>, _> = conn
                .query_row(
                    "SELECT ts FROM ohlcv_1h WHERE symbol = ?1 ORDER BY ts DESC LIMIT 1",
                    rusqlite::params![sym],
                    |r| r.get(0),
                )
                .optional();

            match res {
                Ok(Some(ts_str)) => match age_minutes(&ts_str, now) {
                    Some(age) => {
                        if age > BAR_MAX_AGE_MIN {
                            problems.push(format!("{}: bar stale {:.0}min", sym, age));
                        }
                    }
                    None => {
                        problems.push(format!("{}: parse ts error '{}'", sym, ts_str));
                    }
                },
                _ => {
                    problems.push(format!("{}: no bars", sym));
                }
            }
        }
    } else {
        problems.push("cannot open alpha_os.db".to_string());
    }

    // 信号 2: trading_log.db equity MAX(ts)
    if !trading_db.exists() {
        problems.push("trading_log.db not found".to_string());
    } else if let Ok(conn) = Connection::open(trading_db) {
        let res: Result<Option<String>, _> = conn
            .query_row("SELECT MAX(ts) FROM equity", [], |r| r.get(0))
            .optional();

        match res {
            Ok(Some(ts_str)) if !ts_str.is_empty() => match age_minutes(&ts_str, now) {
                Some(age) => {
                    if age > EQUITY_MAX_AGE_MIN {
                        problems.push(format!("engine equity stale {:.0}min", age));
                    }
                }
                None => {
                    problems.push(format!("equity parse ts error '{}'", ts_str));
                }
            },
            _ => {
                problems.push("equity: no rows".to_string());
            }
        }

        // 信号 3: trading_log.db shadow_state breadth_gate_state (T-OPS-24)
        let bg_res: Result<Option<String>, _> = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'breadth_gate_state'",
                [],
                |r| r.get(0),
            )
            .optional();

        match bg_res {
            Ok(Some(raw)) if !raw.is_empty() => {
                let asof = serde_json::from_str::<serde_json::Value>(&raw)
                    .ok()
                    .and_then(|v| {
                        v.get("asof")
                            .and_then(|s| s.as_str())
                            .map(ToString::to_string)
                    });
                match asof {
                    Some(asof_str) => match age_minutes(&asof_str, now) {
                        Some(age) => {
                            if age > BREADTH_GATE_MAX_AGE_MIN {
                                problems
                                    .push(format!("breadth_gate_state stale {:.1}h", age / 60.0));
                            }
                        }
                        None => {
                            problems.push(format!(
                                "breadth_gate_state parse asof error '{}'",
                                asof_str
                            ));
                        }
                    },
                    None => {
                        problems.push("breadth_gate_state missing asof".to_string());
                    }
                }
            }
            Ok(_) => {
                problems.push("breadth_gate_state: not found in shadow_state".to_string());
            }
            Err(e) => {
                problems.push(format!("query shadow_state error: {}", e));
            }
        }
    } else {
        problems.push("cannot open trading_log.db".to_string());
    }

    problems
}

/// 生产心跳执行入口
pub async fn run_heartbeat(fail_threshold: u32, data_dir_override: Option<PathBuf>) -> Result<()> {
    load_dotenv();

    let data_dir = data_dir_override.unwrap_or_else(|| {
        if let Ok(dir) = std::env::var("XNLH_DATA_DIR") {
            let p = PathBuf::from(dir);
            if p.exists() {
                return p;
            }
        }
        if PathBuf::from("data").exists() {
            return PathBuf::from("data");
        }
        if PathBuf::from("quant/data").exists() {
            return PathBuf::from("quant/data");
        }
        PathBuf::from("data")
    });

    let state_file = data_dir.join("real_heartbeat_state.json");
    let alpha_db = data_dir.join("alpha_os.db");
    let trading_db = data_dir.join("trading_log.db");

    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(10))
        .build()
        .context("创建 reqwest 客户端失败")?;

    let now = Utc::now();
    let now_secs = now.timestamp() as f64;

    run_heartbeat_internal(
        &data_dir,
        &state_file,
        &alpha_db,
        &trading_db,
        fail_threshold,
        now,
        now_secs,
        |msg| {
            let client = client.clone();
            let msg = msg.to_string();
            async move { send_telegram(&client, &msg).await }
        },
    )
    .await?;
    Ok(())
}

pub async fn run_heartbeat_internal<F, Fut>(
    data_dir: &Path,
    state_file: &Path,
    alpha_db: &Path,
    trading_db: &Path,
    fail_threshold: u32,
    now: DateTime<Utc>,
    now_secs: f64,
    sender: F,
) -> Result<Vec<String>>
where
    F: Fn(&str) -> Fut,
    Fut: std::future::Future<Output = bool>,
{
    let mut state = load_state(state_file);
    let (symbols, pool_src) = resolve_pool_symbols(data_dir);
    println!("[heartbeat] 监控池 ({}): {:?}", pool_src, symbols);

    let problems = check_signals(alpha_db, trading_db, &symbols, now);

    if problems.is_empty() {
        state.fail_count = 0;
        state.last_ok = now_secs;
        let today = now.format("%Y-%m-%d").to_string();
        if state.last_daily_ping.as_deref() != Some(&today) {
            let ping_msg = format!(
                "✅ <b>xnlh 每日报平安</b> {} UTC\n引擎存活 · 数据新鲜 · 监控池({}): {}",
                today,
                pool_src,
                symbols.join(", ")
            );
            if sender(&ping_msg).await {
                state.last_daily_ping = Some(today);
                println!("[telegram] daily ping sent");
            }
        }
        save_state(state_file, &state)?;
        println!("[OK] {}", now.format("%Y-%m-%d %H:%M:%S"));
        return Ok(Vec::new());
    }

    state.fail_count += 1;
    let downtime = if state.last_ok > 0.0 {
        ((now_secs - state.last_ok) / 60.0).max(0.0) as i64
    } else {
        0
    };

    if state.fail_count >= fail_threshold && (now_secs - state.last_alert > ALERT_COOLDOWN_S) {
        let alert_msg = format!(
            "🚨 <b>xnlh-real 异常</b>\n{}\n连续失败 {} 次 / 疑似宕机 {} 分钟",
            problems
                .iter()
                .map(|p| format!("· {}", p))
                .collect::<Vec<_>>()
                .join("\n"),
            state.fail_count,
            downtime
        );
        if sender(&alert_msg).await {
            state.last_alert = now_secs;
        }
    }

    save_state(state_file, &state)?;
    println!("[FAIL {}] {}", state.fail_count, problems.join("; "));
    Ok(problems)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::Arc;

    fn mk_alpha_db(dir: &Path) -> PathBuf {
        let p = dir.join("alpha_os.db");
        let conn = Connection::open(&p).unwrap();
        conn.execute_batch(
            "CREATE TABLE ohlcv_1h (
                ts TEXT, symbol TEXT, open REAL, high REAL, low REAL,
                close REAL, volume REAL, PRIMARY KEY (ts, symbol)
            );",
        )
        .unwrap();
        p
    }

    fn mk_trading_db(dir: &Path) -> PathBuf {
        let p = dir.join("trading_log.db");
        let conn = Connection::open(&p).unwrap();
        conn.execute_batch(
            "CREATE TABLE equity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT, total_equity REAL
            );
            CREATE TABLE pool_symbols (
                symbol TEXT PRIMARY KEY,
                config TEXT,
                updated_at TEXT
            );
            CREATE TABLE shadow_state (
                key TEXT PRIMARY KEY,
                value TEXT
            );",
        )
        .unwrap();
        p
    }

    #[test]
    fn test_pool_symbols_fallback() {
        let temp_dir = std::env::temp_dir().join(format!(
            "xnlh_hb_test_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&temp_dir).unwrap();

        // 1. 空目录 -> code-default
        let (syms, src) = resolve_pool_symbols(&temp_dir);
        assert_eq!(src, "code-default");
        assert_eq!(syms, vec!["SNDK", "SPCX"]);

        // 2. trading_log.db pool_symbols 存在
        let trading_db = mk_trading_db(&temp_dir);
        let conn = Connection::open(&trading_db).unwrap();
        conn.execute(
            "INSERT INTO pool_symbols VALUES ('NVDA', '{\"active\": true}', '2026-09-17')",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO pool_symbols VALUES ('AAPL', '{\"active\": false}', '2026-09-17')",
            [],
        )
        .unwrap();

        let (syms2, src2) = resolve_pool_symbols(&temp_dir);
        assert_eq!(src2, "pool_symbols");
        assert_eq!(syms2, vec!["NVDA"], "active=false 必须被过滤");

        let _ = std::fs::remove_dir_all(&temp_dir);
    }

    #[tokio::test]
    async fn test_double_signal_evaluation() {
        let temp_dir = std::env::temp_dir().join(format!(
            "xnlh_hb_sig_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&temp_dir).unwrap();

        let alpha_db = mk_alpha_db(&temp_dir);
        let trading_db = mk_trading_db(&temp_dir);

        let now = Utc.from_utc_datetime(
            &NaiveDateTime::parse_from_str("2026-09-17 12:00:00", "%Y-%m-%d %H:%M:%S").unwrap(),
        );

        // 1. 均为空 -> 三项均报错 (bar, equity, breadth_gate_state)
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert_eq!(probs.len(), 3);
        assert!(probs[0].contains("NVDA: no bars"));
        assert!(probs[1].contains("equity: no rows"));
        assert!(probs[2].contains("breadth_gate_state: not found"));

        // 2. 插入新鲜数据
        let a_conn = Connection::open(&alpha_db).unwrap();
        a_conn.execute(
            "INSERT INTO ohlcv_1h VALUES ('2026-09-17 11:30:00', 'NVDA', 100.0, 101.0, 99.0, 100.0, 100.0)",
            [],
        ).unwrap();

        let t_conn = Connection::open(&trading_db).unwrap();
        t_conn
            .execute(
                "INSERT INTO equity (ts, total_equity) VALUES ('2026-09-17 11:55:00', 500.0)",
                [],
            )
            .unwrap();
        t_conn
            .execute(
                "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?1)",
                rusqlite::params![r#"{"asof":"2026-09-17 11:00:00","state":"OFF","b_now":0.65}"#],
            )
            .unwrap();

        let probs_ok = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert!(probs_ok.is_empty(), "新鲜数据应无告警: {:?}", probs_ok);

        // 3. 数据陈旧 (K 线 > 150min, equity > 10min, 但门禁在 36h 内仍有效)
        let later = now + chrono::Duration::minutes(160);
        let probs_stale = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], later);
        assert_eq!(probs_stale.len(), 2);
        assert!(probs_stale[0].contains("bar stale"));
        assert!(probs_stale[1].contains("equity stale"));

        // 4. 门禁陈旧 (> 36h)
        let much_later = now + chrono::Duration::hours(37);
        let probs_gate_stale =
            check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], much_later);
        assert_eq!(probs_gate_stale.len(), 3);
        assert!(probs_gate_stale[2].contains("breadth_gate_state stale 38.0h"));

        let _ = std::fs::remove_dir_all(&temp_dir);
    }

    #[tokio::test]
    async fn test_alert_threshold_and_cooldown() {
        let temp_dir = std::env::temp_dir().join(format!(
            "xnlh_hb_alert_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&temp_dir).unwrap();

        let state_file = temp_dir.join("real_heartbeat_state.json");
        let alpha_db = mk_alpha_db(&temp_dir);
        let trading_db = mk_trading_db(&temp_dir);

        let sent_count = Arc::new(AtomicUsize::new(0));

        let now = Utc::now();
        let now_s = now.timestamp() as f64;

        // 第 1 次故障 (fail_count=1, 不发告警)
        let sc = sent_count.clone();
        run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_s,
            |_| {
                sc.fetch_add(1, Ordering::SeqCst);
                async { true }
            },
        )
        .await
        .unwrap();
        assert_eq!(load_state(&state_file).fail_count, 1);
        assert_eq!(sent_count.load(Ordering::SeqCst), 0);

        // 第 2 次故障 (fail_count=2, 不发告警)
        let sc = sent_count.clone();
        run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_s + 60.0,
            |_| {
                sc.fetch_add(1, Ordering::SeqCst);
                async { true }
            },
        )
        .await
        .unwrap();
        assert_eq!(load_state(&state_file).fail_count, 2);
        assert_eq!(sent_count.load(Ordering::SeqCst), 0);

        // 第 3 次故障 (fail_count=3 >= 3, 触发告警)
        let sc = sent_count.clone();
        run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_s + 120.0,
            |_| {
                sc.fetch_add(1, Ordering::SeqCst);
                async { true }
            },
        )
        .await
        .unwrap();
        assert_eq!(load_state(&state_file).fail_count, 3);
        assert_eq!(sent_count.load(Ordering::SeqCst), 1, "第 3 次必须触发告警");

        // 第 4 次故障 (fail_count=4, 处于 900s 冷却期内, 不得重发)
        let sc = sent_count.clone();
        run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_s + 300.0,
            |_| {
                sc.fetch_add(1, Ordering::SeqCst);
                async { true }
            },
        )
        .await
        .unwrap();
        assert_eq!(load_state(&state_file).fail_count, 4);
        assert_eq!(sent_count.load(Ordering::SeqCst), 1, "冷却期内严禁重复轰炸");

        // 第 5 次故障 (950s 后超过冷却期, 允许再次告警)
        let sc = sent_count.clone();
        run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_s + 1200.0,
            |_| {
                sc.fetch_add(1, Ordering::SeqCst);
                async { true }
            },
        )
        .await
        .unwrap();
        assert_eq!(
            sent_count.load(Ordering::SeqCst),
            2,
            "冷却过期后必须正常补告警"
        );

        let _ = std::fs::remove_dir_all(&temp_dir);
    }

    #[tokio::test]
    async fn test_daily_ping_and_fail_reset() {
        let temp_dir = std::env::temp_dir().join(format!(
            "xnlh_hb_ping_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&temp_dir).unwrap();

        let state_file = temp_dir.join("real_heartbeat_state.json");
        let alpha_db = mk_alpha_db(&temp_dir);
        let trading_db = mk_trading_db(&temp_dir);

        // 插入新鲜数据
        let a_conn = Connection::open(&alpha_db).unwrap();
        a_conn.execute(
            "INSERT INTO ohlcv_1h VALUES ('2026-09-17 11:30:00', 'SNDK', 100.0, 101.0, 99.0, 100.0, 100.0)",
            [],
        ).unwrap();
        a_conn.execute(
            "INSERT INTO ohlcv_1h VALUES ('2026-09-17 11:30:00', 'SPCX', 100.0, 101.0, 99.0, 100.0, 100.0)",
            [],
        ).unwrap();
        let t_conn = Connection::open(&trading_db).unwrap();
        t_conn
            .execute(
                "INSERT INTO equity (ts, total_equity) VALUES ('2026-09-17 11:55:00', 500.0)",
                [],
            )
            .unwrap();
        t_conn
            .execute(
                "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?1)",
                rusqlite::params![r#"{"asof":"2026-09-17 11:00:00","state":"OFF","b_now":0.65}"#],
            )
            .unwrap();

        let now = Utc.from_utc_datetime(
            &NaiveDateTime::parse_from_str("2026-09-17 12:00:00", "%Y-%m-%d %H:%M:%S").unwrap(),
        );
        let now_s = now.timestamp() as f64;

        // 预设 fail_count=2
        save_state(
            &state_file,
            &HeartbeatState {
                fail_count: 2,
                last_alert: 0.0,
                last_ok: 0.0,
                last_daily_ping: None,
            },
        )
        .unwrap();

        let sent_count = Arc::new(AtomicUsize::new(0));
        let sc = sent_count.clone();

        // 首次成功 -> fail_count 清零, 触发每日报平安
        run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_s,
            |_| {
                sc.fetch_add(1, Ordering::SeqCst);
                async { true }
            },
        )
        .await
        .unwrap();

        let st = load_state(&state_file);
        assert_eq!(st.fail_count, 0, "成功时必须清零 fail_count");
        assert_eq!(st.last_daily_ping.as_deref(), Some("2026-09-17"));
        assert_eq!(
            sent_count.load(Ordering::SeqCst),
            1,
            "当日首次成功必须发报平安"
        );

        // 同一天再次成功 -> 不得重复发报平安
        let sc = sent_count.clone();
        run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_s + 300.0,
            |_| {
                sc.fetch_add(1, Ordering::SeqCst);
                async { true }
            },
        )
        .await
        .unwrap();
        assert_eq!(
            sent_count.load(Ordering::SeqCst),
            1,
            "同一 UTC 日内不得重复报平安"
        );

        let _ = std::fs::remove_dir_all(&temp_dir);
    }
}
