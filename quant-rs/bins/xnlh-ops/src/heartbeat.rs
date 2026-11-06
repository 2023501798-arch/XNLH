use anyhow::{Context, Result};
use chrono::{DateTime, NaiveDate, NaiveDateTime, TimeZone, Utc};
use rusqlite::{Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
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

pub fn load_state(path: &Path) -> Result<HeartbeatState> {
    // 检查目录项本身的元数据（不跟随符号链接），严格区分真正不存在与异常路径
    let sym_meta = match std::fs::symlink_metadata(path) {
        Ok(m) => m,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
            // 真实首次冷启动：文件/目录项完全不存在
            return Ok(HeartbeatState::default());
        }
        Err(e) => {
            anyhow::bail!("无法查询状态文件元数据 ({}): {}", path.display(), e);
        }
    };

    // 目录项已存在：若是符号链接，检查其是否可解析为合法普通文件
    let target_path = if sym_meta.file_type().is_symlink() {
        let canonical = match std::fs::canonicalize(path) {
            Ok(p) => p,
            Err(e) => {
                anyhow::bail!(
                    "状态文件为异常符号链接（悬空或循环）({}): {}",
                    path.display(),
                    e
                );
            }
        };
        let target_meta = match std::fs::metadata(&canonical) {
            Ok(m) => m,
            Err(e) => {
                anyhow::bail!(
                    "无法获取状态文件链接目标元数据 ({} -> {}): {}",
                    path.display(),
                    canonical.display(),
                    e
                );
            }
        };
        if !target_meta.is_file() {
            anyhow::bail!(
                "状态文件链接目标不是普通文件 ({} -> {})",
                path.display(),
                canonical.display()
            );
        }
        canonical
    } else if sym_meta.is_dir() {
        anyhow::bail!("状态文件路径为目录而非普通文件: {}", path.display());
    } else if !sym_meta.is_file() {
        anyhow::bail!("状态文件路径不是普通文件: {}", path.display());
    } else {
        path.to_path_buf()
    };

    let content = std::fs::read_to_string(&target_path)
        .with_context(|| format!("读取状态文件失败: {}", target_path.display()))?;
    if content.trim().is_empty() {
        anyhow::bail!("状态文件为空: {}", target_path.display());
    }
    let st = serde_json::from_str::<HeartbeatState>(&content)
        .with_context(|| format!("状态文件反序列化失败: {}", target_path.display()))?;
    Ok(st)
}

pub fn save_state(path: &Path, state: &HeartbeatState) -> Result<()> {
    save_state_with_renamer(path, state, |from, to| std::fs::rename(from, to))
}

pub fn save_state_with_renamer<F>(path: &Path, state: &HeartbeatState, renamer: F) -> Result<()>
where
    F: FnOnce(&Path, &Path) -> std::io::Result<()>,
{
    // 若 path 自身是合法符号链接，解析出真实目标路径，使原子替换作用于目标文件，避免破坏符号链接
    let target_path = if let Ok(sym_meta) = std::fs::symlink_metadata(path) {
        if sym_meta.file_type().is_symlink() {
            let canonical = std::fs::canonicalize(path).with_context(|| {
                format!("状态文件符号链接无法解析到真实目标: {}", path.display())
            })?;
            let target_meta = std::fs::metadata(&canonical).with_context(|| {
                format!(
                    "无法获取状态文件符号链接目标元数据: {}",
                    canonical.display()
                )
            })?;
            if !target_meta.is_file() {
                anyhow::bail!("状态文件符号链接目标不是普通文件: {}", canonical.display());
            }
            canonical
        } else if sym_meta.is_dir() {
            anyhow::bail!("状态文件路径为目录而非普通文件: {}", path.display());
        } else {
            path.to_path_buf()
        }
    } else {
        path.to_path_buf()
    };

    let parent = target_path.parent().unwrap_or_else(|| Path::new("."));
    if !parent.as_os_str().is_empty() {
        std::fs::create_dir_all(parent)
            .with_context(|| format!("创建状态文件父目录失败: {}", parent.display()))?;
    }
    let s = serde_json::to_string(state).with_context(|| "序列化 HeartbeatState 失败")?;

    let pid = std::process::id();
    let nonce = Utc::now().timestamp_nanos_opt().unwrap_or(0);
    let tmp_path = parent.join(format!(
        ".{}.tmp.{}.{}",
        target_path
            .file_name()
            .and_then(|f| f.to_str())
            .unwrap_or("state"),
        pid,
        nonce
    ));

    use std::io::Write;
    let write_res = (|| -> Result<()> {
        let mut f = std::fs::File::create(&tmp_path)
            .with_context(|| format!("创建临时状态文件失败: {}", tmp_path.display()))?;
        f.write_all(s.as_bytes())
            .with_context(|| format!("写入临时状态文件失败: {}", tmp_path.display()))?;
        f.sync_all()
            .with_context(|| format!("同步临时状态文件失败: {}", tmp_path.display()))?;
        Ok(())
    })();

    if let Err(e) = write_res {
        let _ = std::fs::remove_file(&tmp_path);
        return Err(e);
    }

    if let Err(e) = renamer(&tmp_path, &target_path) {
        let _ = std::fs::remove_file(&tmp_path);
        return Err(e).with_context(|| {
            format!(
                "原子重命名替换状态文件失败: {} -> {}",
                tmp_path.display(),
                target_path.display()
            )
        });
    }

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
    match send_telegram_request(client, &url, &chat, text).await {
        Ok(()) => true,
        Err(message) => {
            println!("[WARN] {}", message);
            false
        }
    }
}

// Shared HTTP implementation; production URL stays fixed above, tests use loopback only.
async fn send_telegram_request(
    client: &reqwest::Client,
    url: &str,
    chat: &str,
    text: &str,
) -> std::result::Result<(), String> {
    let body = serde_json::json!({
        "chat_id": chat,
        "text": text,
        "parse_mode": "HTML"
    });
    match client
        .post(url)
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
                        return Ok(());
                    }
                }
            }
            Err(format!("telegram rejected: HTTP {}", status))
        }
        Err(e) => {
            // Telegram embeds the bot token in the URL; never print that URL on failure.
            Err(format!("telegram send failed: {}", e.without_url()))
        }
    }
}

pub(crate) fn telegram_html(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
}

/// Only a valid execution-pool table proves which symbols this ledger monitors.
/// Universe candidates and code defaults cannot certify an unavailable execution pool.
pub fn resolve_pool_symbols(data_dir: &Path) -> Result<(Vec<String>, &'static str)> {
    resolve_pool_symbols_in_db(&data_dir.join("trading_log.db"))
}

/// The explicit signals ledger override must also determine the monitored pool.
pub fn resolve_pool_symbols_in_db(trading_db: &Path) -> Result<(Vec<String>, &'static str)> {
    let read_pool = || -> Result<Vec<String>> {
        let conn =
            Connection::open_with_flags(trading_db, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
                .with_context(|| {
                    format!("cannot read execution ledger {}", trading_db.display())
                })?;
        let mut stmt = conn.prepare("SELECT symbol, config FROM pool_symbols")?;
        let mut rows = stmt.query([])?;
        let mut symbols = Vec::new();
        let mut seen = std::collections::HashMap::new();
        while let Some(row) = rows.next()? {
            let symbol: String = row.get(0)?;
            anyhow::ensure!(
                !symbol.trim().is_empty()
                    && symbol.trim() == symbol
                    && !symbol.chars().any(char::is_control),
                "invalid execution-pool symbol"
            );
            let config: Option<String> = row.get(1)?;
            // NULL and objects without active are legal legacy rows. An explicit
            // active value must be boolean; invalid JSON is evidence failure.
            let active = match config {
                None => true,
                Some(raw) => {
                    let value: serde_json::Value =
                        serde_json::from_str(&raw).context("invalid execution-pool config JSON")?;
                    let object = value
                        .as_object()
                        .context("execution-pool config must be an object")?;
                    match object.get("active") {
                        None => true,
                        Some(serde_json::Value::Bool(active)) => *active,
                        Some(_) => anyhow::bail!("execution-pool active must be boolean"),
                    }
                }
            };
            if let Some(previous) = seen.insert(symbol.clone(), active) {
                anyhow::ensure!(
                    previous == active,
                    "conflicting execution-pool active flags"
                );
                continue;
            }
            if active {
                symbols.push(symbol);
            }
        }
        anyhow::ensure!(
            !symbols.is_empty(),
            "execution pool is empty or fully inactive"
        );
        Ok(symbols)
    };
    read_pool()
        .map(|symbols| (symbols, "pool_symbols"))
        .context("执行池不可确认 (pool_symbols)")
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
                        if age < 0.0 {
                            problems.push(format!(
                                "{}: bar timestamp in future ({:.1}min ahead)",
                                sym, -age
                            ));
                        } else if age > BAR_MAX_AGE_MIN {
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
                    if age < 0.0 {
                        problems.push(format!(
                            "engine equity timestamp in future ({:.1}min ahead)",
                            -age
                        ));
                    } else if age > EQUITY_MAX_AGE_MIN {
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
                let parsed = serde_json::from_str::<serde_json::Value>(&raw).ok();
                let field = |name: &str| {
                    parsed
                        .as_ref()
                        .and_then(|v| v.get(name))
                        .and_then(|s| s.as_str())
                        .map(ToString::to_string)
                };
                // Same evidence the engine's gate needs, or heartbeat says OK while entries are blocked.
                if !field("state").is_some_and(|s| matches!(s.as_str(), "ON" | "OFF")) {
                    problems.push("breadth_gate_state has no valid state".to_string());
                }
                if field("day").is_none() {
                    problems.push("breadth_gate_state missing day".to_string());
                }
                let asof = field("asof");
                match asof {
                    Some(asof_str) => match age_minutes(&asof_str, now) {
                        Some(age) => {
                            if age < 0.0 {
                                problems.push(format!(
                                    "breadth_gate_state asof in future ({:.1}h ahead)",
                                    -age / 60.0
                                ));
                            } else if age > BREADTH_GATE_MAX_AGE_MIN {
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

    let data_dir = match data_dir_override {
        Some(path) => crate::validate_selected_dir(path, "--data-dir")?,
        None => match crate::configured_data_dir()? {
            Some(path) => path,
            // Keep heartbeat's legacy existence-based discovery independent
            // from main's valid-database discovery when no directory is set.
            None => {
                if PathBuf::from("data").exists() {
                    PathBuf::from("data")
                } else if PathBuf::from("quant/data").exists() {
                    PathBuf::from("quant/data")
                } else {
                    PathBuf::from("data")
                }
            }
        },
    };

    let state_file = data_dir.join("real_heartbeat_state.json");
    let alpha_db = data_dir.join("alpha_os.db");
    let trading_db = data_dir.join("trading_log.db");

    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(10))
        .build()
        .context("创建 reqwest 客户端失败")?;

    let now = Utc::now();
    let now_secs = now.timestamp() as f64;

    let problems = run_heartbeat_internal(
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

    if !problems.is_empty() {
        anyhow::bail!(
            "heartbeat check failed ({} problems): {}",
            problems.len(),
            problems.join("; ")
        );
    }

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
    // Only counters live in this file. Losing them costs at most a repeated alert; stopping here
    // would silence every check, so set the bad file aside and keep monitoring.
    let (mut state, state_problem) = match load_state(state_file) {
        Ok(st) => (st, None),
        Err(e) => {
            let mut problem = format!("状态文件损坏或不可读，已按初始状态继续: {:#}", e);
            if std::fs::symlink_metadata(state_file).is_ok_and(|m| m.is_file()) {
                let corrupt_bak = state_file
                    .with_extension(format!("corrupt.{}.json", now.format("%Y%m%d_%H%M%S_%f")));
                if let Err(copy_err) = std::fs::copy(state_file, &corrupt_bak) {
                    problem.push_str(&format!("；备份现场失败: {}", copy_err));
                }
            }
            eprintln!("[FAIL] {}", problem);
            sender(&format!(
                "⚠️ <b>xnlh 心跳状态文件损坏</b>\n{}",
                telegram_html(&problem)
            ))
            .await;
            (HeartbeatState::default(), Some(problem))
        }
    };
    let (symbols, pool_src, mut problems) = match resolve_pool_symbols(data_dir) {
        Ok((symbols, source)) => (symbols, source, Vec::new()),
        Err(error) => (Vec::new(), "unknown", vec![format!("{:#}", error)]),
    };
    println!("[heartbeat] 监控池 ({}): {:?}", pool_src, symbols);

    // Keep unknown-pool failures inside the existing persist/retry/cooldown flow.
    problems.extend(check_signals(alpha_db, trading_db, &symbols, now));

    if problems.is_empty() {
        state.fail_count = 0;
        state.last_ok = now_secs;
        let today = now.format("%Y-%m-%d").to_string();
        if state.last_daily_ping.as_deref() != Some(&today) {
            let ping_msg = format!(
                "✅ <b>xnlh 每日报平安</b> {} UTC\n引擎存活 · 数据新鲜 · 监控池({}): {}",
                today,
                pool_src,
                telegram_html(&symbols.join(", "))
            );
            if sender(&ping_msg).await {
                state.last_daily_ping = Some(today);
                println!("[telegram] daily ping sent");
            }
        }
        save_state(state_file, &state)?;
        println!("[OK] {}", now.format("%Y-%m-%d %H:%M:%S"));
        return Ok(state_problem.into_iter().collect());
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
                .map(|p| format!("· {}", telegram_html(p)))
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
    problems.extend(state_problem);
    Ok(problems)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::Arc;

    struct DeliveryFixture {
        dir: PathBuf,
        alpha: PathBuf,
        trading: PathBuf,
        state: PathBuf,
    }

    impl DeliveryFixture {
        fn new(symbol: &str) -> Self {
            static NEXT_FIXTURE: AtomicUsize = AtomicUsize::new(0);
            let root = Path::new(env!("CARGO_MANIFEST_DIR"))
                .ancestors()
                .nth(3)
                .unwrap()
                .join("scratch");
            let dir = root.join(format!(
                "delivery-{}-{}-{}",
                std::process::id(),
                Utc::now().timestamp_nanos_opt().unwrap(),
                NEXT_FIXTURE.fetch_add(1, Ordering::SeqCst)
            ));
            std::fs::create_dir_all(&root).unwrap();
            std::fs::create_dir(&dir).unwrap();
            let alpha = mk_alpha_db(&dir);
            let trading = mk_trading_db(&dir);
            Connection::open(&trading)
                .unwrap()
                .execute(
                    "INSERT INTO pool_symbols VALUES (?1, '{}', '2026-10-20')",
                    [symbol],
                )
                .unwrap();
            let state = dir.join("state.json");
            Self {
                dir,
                alpha,
                trading,
                state,
            }
        }

        fn healthy(&self, symbol: &str, now: DateTime<Utc>) {
            let ts = now.format("%Y-%m-%d %H:%M:%S").to_string();
            Connection::open(&self.alpha)
                .unwrap()
                .execute(
                    "INSERT INTO ohlcv_1h VALUES (?1, ?2, 1, 1, 1, 1, 1)",
                    rusqlite::params![ts, symbol],
                )
                .unwrap();
            let conn = Connection::open(&self.trading).unwrap();
            conn.execute(
                "INSERT INTO equity (ts,total_equity) VALUES (?1,500)",
                [&ts],
            )
            .unwrap();
            conn.execute(
                "INSERT OR REPLACE INTO shadow_state VALUES ('breadth_gate_state',?1)",
                [serde_json::json!({"asof":ts,"day":&ts[..10],"state":"OFF"}).to_string()],
            )
            .unwrap();
        }
    }

    impl Drop for DeliveryFixture {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.dir);
        }
    }

    // Exercise the production HTTP implementation without env mutation or public network access.
    async fn delivery_http_fixture(
        status: &str,
        body: &str,
        stall: bool,
    ) -> (String, tokio::task::JoinHandle<serde_json::Value>) {
        use tokio::io::{AsyncReadExt, AsyncWriteExt};
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!(
            "http://{}/botLOCAL_ONLY_SENTINEL/sendMessage",
            listener.local_addr().unwrap()
        );
        let response=format!("HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",body.len());
        let server = tokio::spawn(async move {
            let (mut socket, _) = listener.accept().await.unwrap();
            let mut buf = Vec::new();
            let (offset, length) = loop {
                let mut chunk = [0u8; 2048];
                let count = socket.read(&mut chunk).await.unwrap();
                assert!(
                    count > 0 && buf.len() < 65536,
                    "incomplete HTTP fixture request"
                );
                buf.extend_from_slice(&chunk[..count]);
                if let Some(i) = buf.windows(4).position(|w| w == b"\r\n\r\n") {
                    let header = String::from_utf8_lossy(&buf[..i]);
                    assert!(header.starts_with("POST /botLOCAL_ONLY_SENTINEL/sendMessage HTTP/1.1"));
                    let length = header
                        .lines()
                        .find_map(|line| {
                            let (key, value) = line.split_once(':')?;
                            key.eq_ignore_ascii_case("content-length")
                                .then(|| value.trim().parse::<usize>().unwrap())
                        })
                        .unwrap();
                    if buf.len() >= i + 4 + length {
                        break (i + 4, length);
                    }
                }
            };
            let payload = serde_json::from_slice(&buf[offset..offset + length]).unwrap();
            if stall {
                tokio::time::sleep(Duration::from_secs(60)).await;
            }
            socket.write_all(response.as_bytes()).await.unwrap();
            payload
        });
        (url, server)
    }

    #[tokio::test]
    async fn test_delivery_http_response_contract() {
        let client = reqwest::Client::builder().no_proxy().build().unwrap();
        for (status, body, sent) in [
            ("200 OK", r#"{"ok":true,"result":{"message_id":1}}"#, true),
            (
                "200 OK",
                r#"{"ok":false,"description":"LOCAL_ONLY_SENTINEL"}"#,
                false,
            ),
            ("200 OK", r#"{"ok":"true"}"#, false),
            ("200 OK", r#"{}"#, false),
            ("200 OK", "{broken", false),
            ("200 OK", "", false),
            (
                "429 Too Many Requests",
                r#"{"ok":false,"parameters":{"retry_after":30}}"#,
                false,
            ),
            ("500 Internal Server Error", r#"{"ok":true}"#, false),
        ] {
            let (url, server) = delivery_http_fixture(status, body, false).await;
            let result =
                send_telegram_request(&client, &url, "offline-chat", "<b>offline</b>").await;
            assert_eq!(result.is_ok(), sent, "{status} {body}");
            if let Err(error) = result {
                assert!(!error.contains("LOCAL_ONLY_SENTINEL"));
            }
            let payload = server.await.unwrap();
            assert_eq!(payload["chat_id"], "offline-chat");
            assert_eq!(payload["parse_mode"], "HTML");
            assert_eq!(payload["text"], "<b>offline</b>");
        }
    }

    #[tokio::test]
    async fn test_delivery_http_timeout_is_failure() {
        let client = reqwest::Client::builder().no_proxy().build().unwrap();
        let (url, server) = delivery_http_fixture("200 OK", r#"{"ok":true}"#, true).await;
        let result = send_telegram_request(&client, &url, "offline-chat", "timeout").await;
        server.abort();
        let error = result.unwrap_err();
        assert!(error.contains("telegram send failed"));
        assert!(!error.contains("LOCAL_ONLY_SENTINEL"));
    }

    #[tokio::test]
    async fn test_delivery_failed_http_retries_after_disk_reload_without_false_cooldown() {
        let fixture = DeliveryFixture::new("NVDA");
        let client = reqwest::Client::builder().no_proxy().build().unwrap();
        let start = Utc::now();
        let old_alert = start.timestamp() as f64 - 2000.0;
        save_state(
            &fixture.state,
            &HeartbeatState {
                fail_count: 2,
                last_alert: old_alert,
                ..HeartbeatState::default()
            },
        )
        .unwrap();
        for (step, status, body, success) in [
            (0, "429 Too Many Requests", r#"{"ok":false}"#, false),
            (1, "200 OK", r#"{"ok":false}"#, false),
            (2, "200 OK", "{broken", false),
            (3, "200 OK", r#"{"ok":true}"#, true),
        ] {
            let now = start + chrono::Duration::minutes(step * 5);
            let (url, server) = delivery_http_fixture(status, body, false).await;
            let client = client.clone();
            let problems = run_heartbeat_internal(
                &fixture.dir,
                &fixture.state,
                &fixture.alpha,
                &fixture.trading,
                3,
                now,
                now.timestamp() as f64,
                move |text| {
                    let (client, url, text) = (client.clone(), url.clone(), text.to_string());
                    async move {
                        send_telegram_request(&client, &url, "offline-chat", &text)
                            .await
                            .is_ok()
                    }
                },
            )
            .await
            .unwrap();
            assert!(!problems.is_empty());
            server.await.unwrap();
            // Each call reloads the actual on-disk JSON; no state object is carried between runs.
            let state = load_state(&fixture.state).unwrap();
            assert_eq!(
                state.fail_count,
                3 + step as u32,
                "state path {:?}, raw {:?}",
                fixture.state,
                std::fs::read_to_string(&fixture.state)
            );
            assert_eq!(
                state.last_alert,
                if success {
                    now.timestamp() as f64
                } else {
                    old_alert
                }
            );
        }
        let now = start + chrono::Duration::minutes(20);
        run_heartbeat_internal(
            &fixture.dir,
            &fixture.state,
            &fixture.alpha,
            &fixture.trading,
            3,
            now,
            now.timestamp() as f64,
            |_| async { panic!("Successful delivery cooldown lost after disk reload") },
        )
        .await
        .unwrap();
        assert_eq!(load_state(&fixture.state).unwrap().fail_count, 7);
    }

    #[tokio::test]
    async fn test_delivery_daily_failure_retry_and_existing_recovery_policy() {
        let fixture = DeliveryFixture::new("<NVDA&>");
        let now = Utc::now();
        fixture.healthy("<NVDA&>", now);
        save_state(
            &fixture.state,
            &HeartbeatState {
                fail_count: 4,
                ..HeartbeatState::default()
            },
        )
        .unwrap();
        for success in [false, true] {
            let problems = run_heartbeat_internal(
                &fixture.dir,
                &fixture.state,
                &fixture.alpha,
                &fixture.trading,
                3,
                now,
                now.timestamp() as f64,
                |message| {
                    assert!(message.contains("&lt;NVDA&amp;&gt;"));
                    async move { success }
                },
            )
            .await
            .unwrap();
            assert!(problems.is_empty());
            let state = load_state(&fixture.state).unwrap();
            assert_eq!(state.fail_count, 0);
            assert_eq!(state.last_daily_ping.is_some(), success);
            assert_eq!(state.last_ok, now.timestamp() as f64);
        }
        let mut state = load_state(&fixture.state).unwrap();
        state.fail_count = 5;
        save_state(&fixture.state, &state).unwrap();
        assert_eq!(
            load_state(&fixture.state).unwrap(),
            state,
            "state save/reload at {:?}",
            fixture.state
        );
        run_heartbeat_internal(
            &fixture.dir,
            &fixture.state,
            &fixture.alpha,
            &fixture.trading,
            3,
            now,
            now.timestamp() as f64,
            |message| {
                let message = message.to_string();
                async move { panic!("Unexpected notification after recovery: {message}") }
            },
        )
        .await
        .unwrap();
        assert_eq!(load_state(&fixture.state).unwrap().fail_count, 0);
    }

    #[tokio::test]
    async fn test_delivery_transport_does_not_expose_bot_token() {
        let client = reqwest::Client::builder().no_proxy().build().unwrap();
        let fake_token = "123456:LOCAL_ONLY_SENTINEL";
        let error = send_telegram_request(
            &client,
            &format!("http://127.0.0.1:0/bot{fake_token}/sendMessage"),
            "offline-chat",
            "offline-test",
        )
        .await
        .unwrap_err();
        assert!(error.contains("telegram send failed"));
        assert!(
            !error.contains(fake_token),
            "token leaked in diagnostic: {error}"
        );
    }

    #[tokio::test]
    async fn test_delivery_heartbeat_escapes_dynamic_html() {
        let fixture = DeliveryFixture::new("<BAD&symbol>");
        let now = Utc::now();
        let problems = run_heartbeat_internal(
            &fixture.dir,
            &fixture.state,
            &fixture.alpha,
            &fixture.trading,
            1,
            now,
            now.timestamp() as f64,
            |message| {
                assert!(message.contains("<b>xnlh-real 异常</b>"));
                assert!(
                    message.contains("&lt;BAD&amp;symbol&gt;: no bars"),
                    "unsafe HTML: {message}"
                );
                async { true }
            },
        )
        .await
        .unwrap();
        assert!(!problems.is_empty());
    }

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

    #[tokio::test]
    async fn test_unknown_pool_preserves_failure_delivery_retry_and_recovery() {
        let fixture = DeliveryFixture::new("SNDK");
        let now = Utc::now();
        fixture.healthy("SNDK", now);
        Connection::open(&fixture.trading)
            .unwrap()
            .execute("DELETE FROM pool_symbols", [])
            .unwrap();
        let calls = Arc::new(AtomicUsize::new(0));
        for n in 1..=4 {
            let counter = calls.clone();
            let problems = run_heartbeat_internal(
                &fixture.dir,
                &fixture.state,
                &fixture.alpha,
                &fixture.trading,
                3,
                now,
                now.timestamp() as f64,
                move |_| {
                    counter.fetch_add(1, Ordering::SeqCst);
                    async move { n == 4 }
                },
            )
            .await
            .unwrap();
            assert!(problems.iter().any(|p| p.contains("执行池不可确认")));
            let state = load_state(&fixture.state).unwrap();
            assert_eq!(state.fail_count, n);
            if n < 4 {
                assert_eq!(state.last_alert, 0.0);
            }
        }
        assert_eq!(
            calls.load(Ordering::SeqCst),
            2,
            "third send fails; fourth retries"
        );
        let alert = load_state(&fixture.state).unwrap().last_alert;
        let problems = run_heartbeat_internal(
            &fixture.dir,
            &fixture.state,
            &fixture.alpha,
            &fixture.trading,
            3,
            now + chrono::Duration::seconds(60),
            now.timestamp() as f64 + 60.0,
            |_| async {
                panic!("cooldown must suppress duplicate delivery");
            },
        )
        .await
        .unwrap();
        assert!(!problems.is_empty());
        assert_eq!(load_state(&fixture.state).unwrap().last_alert, alert);
        Connection::open(&fixture.trading)
            .unwrap()
            .execute(
                "INSERT INTO pool_symbols VALUES('SNDK','{}','2026-10-21')",
                [],
            )
            .unwrap();
        let problems = run_heartbeat_internal(
            &fixture.dir,
            &fixture.state,
            &fixture.alpha,
            &fixture.trading,
            3,
            now + chrono::Duration::seconds(61),
            now.timestamp() as f64 + 61.0,
            |_| async { true },
        )
        .await
        .unwrap();
        assert!(problems.is_empty());
        let state = load_state(&fixture.state).unwrap();
        assert_eq!(state.fail_count, 0);
        assert_eq!(state.last_alert, alert);
    }

    #[test]
    fn test_pool_symbols_requires_execution_evidence() {
        let temp_dir = std::env::temp_dir().join(format!(
            "xnlh_hb_test_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&temp_dir).unwrap();

        // Missing evidence is unknown, and a readonly probe must not create a DB.
        assert!(resolve_pool_symbols(&temp_dir).is_err());
        assert!(!temp_dir.join("trading_log.db").exists());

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

        let (syms2, src2) = resolve_pool_symbols(&temp_dir).unwrap();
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
                rusqlite::params![r#"{"day":"2026-09-17","asof":"2026-09-17 11:00:00","state":"OFF","b_now":0.65}"#],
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
        assert_eq!(load_state(&state_file).unwrap().fail_count, 1);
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
        assert_eq!(load_state(&state_file).unwrap().fail_count, 2);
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
        assert_eq!(load_state(&state_file).unwrap().fail_count, 3);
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
        assert_eq!(load_state(&state_file).unwrap().fail_count, 4);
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
        Connection::open(&trading_db)
            .unwrap()
            .execute_batch(
                "INSERT INTO pool_symbols VALUES('SNDK','{}','2026-09-17');
             INSERT INTO pool_symbols VALUES('SPCX','{}','2026-09-17');",
            )
            .unwrap();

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
                rusqlite::params![r#"{"day":"2026-09-17","asof":"2026-09-17 11:00:00","state":"OFF","b_now":0.65}"#],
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

        let st = load_state(&state_file).unwrap();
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

    #[test]
    fn test_future_and_boundary_timestamps_per_source() {
        let temp_dir = std::env::temp_dir().join(format!(
            "xnlh_hb_future_boundary_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&temp_dir).unwrap();

        let alpha_db = mk_alpha_db(&temp_dir);
        let trading_db = mk_trading_db(&temp_dir);

        let now = Utc.from_utc_datetime(
            &NaiveDateTime::parse_from_str("2026-09-17 12:00:00", "%Y-%m-%d %H:%M:%S").unwrap(),
        );

        let set_valid_equity = |conn: &Connection| {
            conn.execute("DELETE FROM equity", []).unwrap();
            conn.execute(
                "INSERT INTO equity (ts, total_equity) VALUES ('2026-09-17 11:55:00', 500.0)",
                [],
            )
            .unwrap();
        };
        let set_valid_gate = |conn: &Connection| {
            conn.execute(
                "DELETE FROM shadow_state WHERE key = 'breadth_gate_state'",
                [],
            )
            .unwrap();
            conn.execute(
                "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?1)",
                rusqlite::params![r#"{"day":"2026-09-17","asof":"2026-09-17 11:00:00","state":"OFF","b_now":0.65}"#],
            )
            .unwrap();
        };
        let set_valid_bar = |conn: &Connection| {
            conn.execute("DELETE FROM ohlcv_1h", []).unwrap();
            conn.execute(
                "INSERT INTO ohlcv_1h VALUES ('2026-09-17 11:30:00', 'NVDA', 100.0, 101.0, 99.0, 100.0, 100.0)",
                [],
            ).unwrap();
        };

        let a_conn = Connection::open(&alpha_db).unwrap();
        let t_conn = Connection::open(&trading_db).unwrap();

        // --- 1. Bar 时间源专项测试 ---
        set_valid_equity(&t_conn);
        set_valid_gate(&t_conn);

        // 1a. 未来 Bar (+2h)
        a_conn.execute("DELETE FROM ohlcv_1h", []).unwrap();
        a_conn.execute(
            "INSERT INTO ohlcv_1h VALUES ('2026-09-17 14:00:00', 'NVDA', 100.0, 101.0, 99.0, 100.0, 100.0)",
            [],
        ).unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert_eq!(
            probs.len(),
            1,
            "未来 Bar 必须有且仅有 1 个告警: {:?}",
            probs
        );
        assert!(probs[0].contains("NVDA: bar timestamp in future"));

        // 1b. 等于 now 的 Bar (合法新鲜边界)
        a_conn.execute("DELETE FROM ohlcv_1h", []).unwrap();
        a_conn.execute(
            "INSERT INTO ohlcv_1h VALUES ('2026-09-17 12:00:00', 'NVDA', 100.0, 101.0, 99.0, 100.0, 100.0)",
            [],
        ).unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert!(
            probs.is_empty(),
            "等于 now 的 Bar 必须被判定为正常: {:?}",
            probs
        );

        // 1c. 超出现役阈值的陈旧 Bar (160min > 150min)
        a_conn.execute("DELETE FROM ohlcv_1h", []).unwrap();
        a_conn.execute(
            "INSERT INTO ohlcv_1h VALUES ('2026-09-17 09:20:00', 'NVDA', 100.0, 101.0, 99.0, 100.0, 100.0)",
            [],
        ).unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert_eq!(probs.len(), 1);
        assert!(probs[0].contains("NVDA: bar stale"));

        // 1d. 非法无法解析的 Bar
        a_conn.execute("DELETE FROM ohlcv_1h", []).unwrap();
        a_conn.execute(
            "INSERT INTO ohlcv_1h VALUES ('corrupt-date', 'NVDA', 100.0, 101.0, 99.0, 100.0, 100.0)",
            [],
        ).unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert_eq!(probs.len(), 1);
        assert!(probs[0].contains("parse ts error"));

        // --- 2. Equity 时间源专项测试 ---
        set_valid_bar(&a_conn);
        set_valid_gate(&t_conn);

        // 2a. 未来 Equity (+2h)
        t_conn.execute("DELETE FROM equity", []).unwrap();
        t_conn
            .execute(
                "INSERT INTO equity (ts, total_equity) VALUES ('2026-09-17 14:00:00', 500.0)",
                [],
            )
            .unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert_eq!(probs.len(), 1);
        assert!(probs[0].contains("engine equity timestamp in future"));

        // 2b. 等于 now 的 Equity (合法新鲜边界)
        t_conn.execute("DELETE FROM equity", []).unwrap();
        t_conn
            .execute(
                "INSERT INTO equity (ts, total_equity) VALUES ('2026-09-17 12:00:00', 500.0)",
                [],
            )
            .unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert!(
            probs.is_empty(),
            "等于 now 的 Equity 必须被判定为正常: {:?}",
            probs
        );

        // 2c. 超出现役阈值的陈旧 Equity (15min > 10min)
        t_conn.execute("DELETE FROM equity", []).unwrap();
        t_conn
            .execute(
                "INSERT INTO equity (ts, total_equity) VALUES ('2026-09-17 11:45:00', 500.0)",
                [],
            )
            .unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert_eq!(probs.len(), 1);
        assert!(probs[0].contains("engine equity stale"));

        // 2d. 非法无法解析的 Equity
        t_conn.execute("DELETE FROM equity", []).unwrap();
        t_conn
            .execute(
                "INSERT INTO equity (ts, total_equity) VALUES ('bad-equity-ts', 500.0)",
                [],
            )
            .unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert_eq!(probs.len(), 1);
        assert!(probs[0].contains("equity parse ts error"));

        // --- 3. Breadth Gate 时间源专项测试 ---
        set_valid_bar(&a_conn);
        set_valid_equity(&t_conn);

        // 3a. 未来 Gate (+2h)
        t_conn
            .execute(
                "DELETE FROM shadow_state WHERE key = 'breadth_gate_state'",
                [],
            )
            .unwrap();
        t_conn
            .execute(
                "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?1)",
                rusqlite::params![r#"{"day":"2026-09-17","asof":"2026-09-17 14:00:00","state":"OFF","b_now":0.65}"#],
            )
            .unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert_eq!(probs.len(), 1);
        assert!(probs[0].contains("breadth_gate_state asof in future"));

        // 3b. 等于 now 的 Gate (合法新鲜边界)
        t_conn
            .execute(
                "DELETE FROM shadow_state WHERE key = 'breadth_gate_state'",
                [],
            )
            .unwrap();
        t_conn
            .execute(
                "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?1)",
                rusqlite::params![r#"{"day":"2026-09-17","asof":"2026-09-17 12:00:00","state":"OFF","b_now":0.65}"#],
            )
            .unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert!(
            probs.is_empty(),
            "等于 now 的 Gate 必须被判定为正常: {:?}",
            probs
        );

        // 3c. 超出现役阈值的陈旧 Gate (37h > 36h)
        t_conn
            .execute(
                "DELETE FROM shadow_state WHERE key = 'breadth_gate_state'",
                [],
            )
            .unwrap();
        t_conn
            .execute(
                "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?1)",
                rusqlite::params![r#"{"day":"2026-09-17","asof":"2026-09-15 22:00:00","state":"OFF","b_now":0.65}"#],
            )
            .unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert_eq!(probs.len(), 1);
        assert!(probs[0].contains("breadth_gate_state stale"));

        // 3d. 非法无法解析的 Gate asof
        t_conn
            .execute(
                "DELETE FROM shadow_state WHERE key = 'breadth_gate_state'",
                [],
            )
            .unwrap();
        t_conn
            .execute(
                "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?1)",
                rusqlite::params![
                    r#"{"day":"2026-09-17","asof":"bad-asof-date","state":"OFF","b_now":0.65}"#
                ],
            )
            .unwrap();
        let probs = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert_eq!(probs.len(), 1);
        assert!(probs[0].contains("breadth_gate_state parse asof error"));

        // --- 4. 三源均新鲜合格 -> 全绿无告警 ---
        set_valid_bar(&a_conn);
        set_valid_equity(&t_conn);
        set_valid_gate(&t_conn);
        let probs_all_ok = check_signals(&alpha_db, &trading_db, &["NVDA".to_string()], now);
        assert!(
            probs_all_ok.is_empty(),
            "三源均新鲜时必须无任何告警: {:?}",
            probs_all_ok
        );

        let _ = std::fs::remove_dir_all(&temp_dir);
    }

    #[test]
    fn gate_json_the_engine_would_refuse_is_a_problem() {
        let dir = std::env::temp_dir().join(format!(
            "xnlh_hb_gate_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let alpha = mk_alpha_db(&dir);
        let trading = mk_trading_db(&dir);
        let now = Utc::now();
        let stamp = now.format("%Y-%m-%d %H:%M:%S").to_string();
        let conn = Connection::open(&trading).unwrap();
        for (payload, needle) in [
            (
                serde_json::json!({"asof":stamp,"state":"OFF"}),
                Some("missing day"),
            ),
            (
                serde_json::json!({"asof":stamp,"day":&stamp[..10]}),
                Some("no valid state"),
            ),
            (
                serde_json::json!({"asof":stamp,"day":&stamp[..10],"state":"FAIL"}),
                Some("no valid state"),
            ),
            (
                serde_json::json!({"asof":stamp,"day":&stamp[..10],"state":"OFF"}),
                None,
            ),
        ] {
            conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?1)",
                [payload.to_string()],
            )
            .unwrap();
            let problems = check_signals(&alpha, &trading, &[], now);
            let gate: Vec<_> = problems
                .iter()
                .filter(|p| p.contains("breadth_gate_state"))
                .collect();
            match needle {
                Some(text) => assert!(gate.iter().any(|p| p.contains(text)), "{problems:?}"),
                None => assert!(gate.is_empty(), "{problems:?}"),
            }
        }
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[tokio::test]
    async fn test_corrupt_state_handling_and_backup() {
        let temp_dir = std::env::temp_dir().join(format!(
            "xnlh_hb_corrupt_suite_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&temp_dir).unwrap();

        let state_file = temp_dir.join("real_heartbeat_state.json");
        let alpha_db = mk_alpha_db(&temp_dir);
        let trading_db = mk_trading_db(&temp_dir);

        let now = Utc::now();
        let now_s = now.timestamp() as f64;

        // 1. 首次运行不存在 -> 正常返回 default 状态
        assert!(!state_file.exists());
        let fresh_st = load_state(&state_file).unwrap();
        assert_eq!(fresh_st, HeartbeatState::default());

        // 2. 正常旧完整 JSON 兼容
        let valid_json =
            r#"{"fail_count":2,"last_alert":100.0,"last_ok":200.0,"last_daily_ping":"2026-09-17"}"#;
        std::fs::write(&state_file, valid_json).unwrap();
        let loaded = load_state(&state_file).unwrap();
        assert_eq!(loaded.fail_count, 2);
        assert_eq!(loaded.last_alert, 100.0);
        assert_eq!(loaded.last_ok, 200.0);
        assert_eq!(loaded.last_daily_ping.as_deref(), Some("2026-09-17"));

        // 3. 残缺坏 JSON -> load_state 返回 Err
        std::fs::write(&state_file, r#"{"fail_count": "#).unwrap();
        assert!(load_state(&state_file).is_err(), "残缺 JSON 必须报错");

        // 损坏时照常检查、立即告警、备份原件并重建
        let sent = std::sync::Arc::new(std::sync::Mutex::new(Vec::<String>::new()));
        let capture = sent.clone();
        let problems = run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_s,
            move |msg| {
                capture.lock().unwrap().push(msg.to_string());
                async { true }
            },
        )
        .await
        .unwrap();
        assert!(
            problems.iter().any(|p| p.contains("状态文件损坏")),
            "{problems:?}"
        );
        assert!(
            problems.len() > 1,
            "the data checks must still have run: {problems:?}"
        );
        assert!(sent.lock().unwrap()[0].contains("心跳状态文件损坏"));
        let backups = || {
            std::fs::read_dir(&temp_dir)
                .unwrap()
                .filter_map(|e| e.ok())
                .filter(|e| e.file_name().to_string_lossy().contains("corrupt"))
                .count()
        };
        assert_eq!(backups(), 1, "must keep the bad file once");
        assert_eq!(
            load_state(&state_file).unwrap().fail_count,
            1,
            "state rebuilt"
        );

        // 下一轮状态已恢复，不再重复告警或备份
        sent.lock().unwrap().clear();
        let capture = sent.clone();
        run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_s + 60.0,
            move |msg| {
                capture.lock().unwrap().push(msg.to_string());
                async { true }
            },
        )
        .await
        .unwrap();
        assert!(sent.lock().unwrap().is_empty());
        assert_eq!(backups(), 1);
        assert_eq!(
            load_state(&state_file).unwrap().fail_count,
            2,
            "counting resumed"
        );

        // 4. 0 字节文件
        std::fs::write(&state_file, b"").unwrap();
        assert!(load_state(&state_file).is_err(), "0 字节文件必须报错");

        // 5. 字段类型错误
        std::fs::write(&state_file, r#"{"fail_count": "string_not_int"}"#).unwrap();
        assert!(load_state(&state_file).is_err(), "字段类型错误必须报错");

        // 6. 路径为目录而非文件
        let dir_state = temp_dir.join("dir_state");
        std::fs::create_dir_all(&dir_state).unwrap();
        assert!(load_state(&dir_state).is_err(), "状态文件为目录时必须报错");

        // 7. 符号链接异常 (Unix 特有)
        #[cfg(unix)]
        {
            let dangling = temp_dir.join("dangling_probe.json");
            std::os::unix::fs::symlink("non_existent_file.json", &dangling).unwrap();
            assert!(load_state(&dangling).is_err(), "悬空符号链接必须报错");

            let loop_sym = temp_dir.join("loop_probe.json");
            std::os::unix::fs::symlink(&loop_sym, &loop_sym).unwrap();
            assert!(load_state(&loop_sym).is_err(), "自循环符号链接必须报错");
        }

        // 8. 损坏状态文件备份失败场景 (Unix): 只读目录下备份 copy 失败，明确诊断并附带上下文
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let ro_sub = temp_dir.join("ro_sub_corrupt");
            std::fs::create_dir_all(&ro_sub).unwrap();
            let ro_state = ro_sub.join("real_heartbeat_state.json");
            std::fs::write(&ro_state, b"bad json content").unwrap();

            // 设为只读 0o555，禁止在目录下生成新的 .corrupt 文件
            std::fs::set_permissions(&ro_sub, std::fs::Permissions::from_mode(0o555)).unwrap();

            let ro_alert = std::sync::Arc::new(std::sync::Mutex::new(Vec::<String>::new()));
            let capture = ro_alert.clone();
            let run_res_ro = run_heartbeat_internal(
                &ro_sub,
                &ro_state,
                &alpha_db,
                &trading_db,
                3,
                now,
                now_s,
                move |msg| {
                    capture.lock().unwrap().push(msg.to_string());
                    async { true }
                },
            )
            .await;

            // 恢复权限核验
            std::fs::set_permissions(&ro_sub, std::fs::Permissions::from_mode(0o755)).unwrap();

            let err_msg = format!("{:#}", run_res_ro.err().unwrap());
            assert!(
                err_msg.contains("创建临时状态文件失败"),
                "the state still could not be saved: {}",
                err_msg
            );
            assert!(
                ro_alert.lock().unwrap()[0].contains("备份现场失败"),
                "the alert must still go out and say the backup failed"
            );
        }

        let _ = std::fs::remove_dir_all(&temp_dir);
    }

    #[test]
    fn test_atomic_save_state_failures_and_cleanup() {
        let temp_dir = std::env::temp_dir().join(format!(
            "xnlh_hb_atomic_save_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&temp_dir).unwrap();
        let state_file = temp_dir.join("real_heartbeat_state.json");

        let state = HeartbeatState {
            fail_count: 5,
            last_alert: 12345.0,
            last_ok: 67890.0,
            last_daily_ping: Some("2026-09-17".to_string()),
        };

        // 1. 成功原子保存与读取验证
        save_state(&state_file, &state).unwrap();
        let loaded = load_state(&state_file).unwrap();
        assert_eq!(loaded, state);

        // 验证目录中没有遗留任何临时文件
        let entries = std::fs::read_dir(&temp_dir).unwrap();
        for entry in entries.flatten() {
            let name = entry.file_name().to_string_lossy().to_string();
            assert!(
                !name.contains(".tmp"),
                "保存成功后不得遗留临时文件: {}",
                name
            );
        }

        // 2. 注入 rename 失败场景：原状态文件保持未清空、临时文件被清除
        let old_state = HeartbeatState {
            fail_count: 77,
            last_alert: 111.0,
            last_ok: 222.0,
            last_daily_ping: None,
        };
        save_state(&state_file, &old_state).unwrap();

        let new_state = HeartbeatState {
            fail_count: 0,
            last_alert: 0.0,
            last_ok: 999.0,
            last_daily_ping: None,
        };
        let rename_err = save_state_with_renamer(&state_file, &new_state, |_, _| {
            Err(std::io::Error::new(
                std::io::ErrorKind::PermissionDenied,
                "injected rename failure",
            ))
        });
        assert!(rename_err.is_err(), "注入 rename 失败必须返回 Err");
        let reloaded = load_state(&state_file).unwrap();
        assert_eq!(
            reloaded.fail_count, 77,
            "rename 失败时旧状态文件必须完整保留未被提前覆盖或清空"
        );
        assert_eq!(reloaded.last_ok, 222.0);

        // 验证 rename 失败后临时文件被清理
        let entries2 = std::fs::read_dir(&temp_dir).unwrap();
        for entry in entries2.flatten() {
            let name = entry.file_name().to_string_lossy().to_string();
            assert!(
                !name.contains(".tmp"),
                "rename 失败后必须清理临时文件: {}",
                name
            );
        }

        // 3. 目录权限受限失败场景 (Unix)
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let ro_dir = temp_dir.join("ro_dir");
            std::fs::create_dir_all(&ro_dir).unwrap();
            let ro_state_file = ro_dir.join("real_heartbeat_state.json");
            save_state(&ro_state_file, &old_state).unwrap();

            // 设置目录权限为 0o555 (只读不可写新文件)
            std::fs::set_permissions(&ro_dir, std::fs::Permissions::from_mode(0o555)).unwrap();
            let ro_save_err = save_state(&ro_state_file, &new_state);
            assert!(ro_save_err.is_err(), "只读目录写入必须返回 Err");

            // 恢复权限核验现场
            std::fs::set_permissions(&ro_dir, std::fs::Permissions::from_mode(0o755)).unwrap();
            let ro_reloaded = load_state(&ro_state_file).unwrap();
            assert_eq!(
                ro_reloaded.fail_count, 77,
                "写临时文件失败旧状态必须完整保留"
            );
        }

        // 4. 路径为目录时原子写报错
        let dir_target = temp_dir.join("dir_target");
        std::fs::create_dir_all(&dir_target).unwrap();
        assert!(
            save_state(&dir_target, &new_state).is_err(),
            "状态文件路径为目录时必须返回 Err"
        );

        let _ = std::fs::remove_dir_all(&temp_dir);
    }

    fn mk_healthy_dbs(dir: &Path) {
        let alpha_db = mk_alpha_db(dir);
        let trading_db = mk_trading_db(dir);

        let now_str = Utc::now().format("%Y-%m-%d %H:%M:%S").to_string();
        let a_conn = Connection::open(&alpha_db).unwrap();
        a_conn
            .execute(
                "INSERT INTO ohlcv_1h VALUES (?1, 'SNDK', 100.0, 101.0, 99.0, 100.0, 100.0)",
                rusqlite::params![&now_str],
            )
            .unwrap();
        a_conn
            .execute(
                "INSERT INTO ohlcv_1h VALUES (?1, 'SPCX', 100.0, 101.0, 99.0, 100.0, 100.0)",
                rusqlite::params![&now_str],
            )
            .unwrap();

        let t_conn = Connection::open(&trading_db).unwrap();
        t_conn
            .execute(
                "INSERT INTO equity (ts, total_equity) VALUES (?1, 500.0)",
                rusqlite::params![&now_str],
            )
            .unwrap();
        t_conn
            .execute(
                "INSERT INTO pool_symbols (symbol, config, updated_at) VALUES ('SNDK', '{\"active\":true}', ?1)",
                rusqlite::params![&now_str],
            )
            .unwrap();
        t_conn
            .execute(
                "INSERT INTO pool_symbols (symbol, config, updated_at) VALUES ('SPCX', '{\"active\":true}', ?1)",
                rusqlite::params![&now_str],
            )
            .unwrap();
        t_conn
            .execute(
                "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?1)",
                rusqlite::params![format!(
                    r#"{{"day":"{}","asof":"{}","state":"OFF","b_now":0.65}}"#,
                    &now_str[..10],
                    now_str
                )],
            )
            .unwrap();
    }

    fn get_xnlh_ops_bin() -> PathBuf {
        if let Ok(p) = std::env::var("CARGO_BIN_EXE_xnlh-ops") {
            let pb = PathBuf::from(p);
            if pb.exists() {
                return pb;
            }
        }
        if let Ok(p) = std::env::var("XNLH_OPS_BIN") {
            let pb = PathBuf::from(p);
            if pb.exists() {
                return pb;
            }
        }
        if let Ok(cur) = std::env::current_exe() {
            if let Some(deps) = cur.parent() {
                if let Some(target) = deps.parent() {
                    let bin = target.join(if cfg!(windows) {
                        "xnlh-ops.exe"
                    } else {
                        "xnlh-ops"
                    });
                    if bin.exists() {
                        return bin;
                    }
                }
            }
        }
        for candidate in [
            "quant-rs/target/debug/xnlh-ops",
            "quant-rs/target/release/xnlh-ops",
            "target/debug/xnlh-ops",
            "target/release/xnlh-ops",
            "../target/debug/xnlh-ops",
            "../target/release/xnlh-ops",
            "../../target/debug/xnlh-ops",
            "../../target/release/xnlh-ops",
        ] {
            let pb = PathBuf::from(candidate);
            if pb.exists() {
                return pb.canonicalize().unwrap_or(pb);
            }
        }
        panic!("无法定位 xnlh-ops 可执行文件用于 CLI 子进程测试");
    }

    #[tokio::test]
    async fn test_run_heartbeat_internal_mock_sender() {
        let temp_dir = std::env::temp_dir().join(format!(
            "xnlh_hb_internal_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&temp_dir).unwrap();

        let state_file = temp_dir.join("real_heartbeat_state.json");
        let alpha_db = temp_dir.join("alpha_os.db");
        let trading_db = temp_dir.join("trading_log.db");

        let now = Utc::now();
        let now_secs = now.timestamp() as f64;

        // 场景 1: 缺库 -> 返回 problems
        let probs = run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_secs,
            |_| async { false }, // 纯假 sender，不走真实网络或 dotenv
        )
        .await
        .unwrap();
        assert!(!probs.is_empty(), "缺库必须产生 problems");

        // 场景 2: 建立全量健康数据 -> problems 为空
        mk_healthy_dbs(&temp_dir);
        // The rows above carry the current second; an earlier clock would read them as future.
        let now = Utc::now();
        let now_secs = now.timestamp() as f64;
        let probs_ok = run_heartbeat_internal(
            &temp_dir,
            &state_file,
            &alpha_db,
            &trading_db,
            3,
            now,
            now_secs,
            |_| async { false },
        )
        .await
        .unwrap();
        assert!(probs_ok.is_empty(), "健康库 problems 必须为空");

        let _ = std::fs::remove_dir_all(&temp_dir);
    }

    #[test]
    fn test_cli_heartbeat_exit_codes_and_symlinks() {
        let bin = get_xnlh_ops_bin();
        assert!(
            bin.exists(),
            "xnlh-ops 可执行文件必须存在: {}",
            bin.display()
        );

        let base_dir = std::env::temp_dir().join(format!(
            "xnlh_hb_cli_suite_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&base_dir).unwrap();

        // 子场景 1: 缺库 -> 真实 CLI 进程退出码 1, stdout 包含 [FAIL 1], 无 [OK]
        {
            let d = base_dir.join("missing_db");
            std::fs::create_dir_all(&d).unwrap();
            let mut cmd = std::process::Command::new(&bin);
            cmd.arg("heartbeat")
                .arg("--data-dir")
                .arg(&d)
                .current_dir(&d)
                .env("TELEGRAM_BOT_TOKEN", "")
                .env("TELEGRAM_CHAT_ID", "")
                .env("XNLH_DATA_DIR", &d);
            let out = cmd.output().expect("执行 xnlh-ops 失败");
            assert_eq!(out.status.code(), Some(1), "缺库必须返回非零退出码 1");
            let stdout = String::from_utf8_lossy(&out.stdout);
            assert!(stdout.contains("[FAIL 1]"), "stdout 必须包含 [FAIL 1]");
            assert!(!stdout.contains("[OK]"), "stdout 绝对不能输出 [OK]");
            let st = load_state(&d.join("real_heartbeat_state.json")).unwrap();
            assert_eq!(st.fail_count, 1);
        }

        // 子场景 2: 循环符号链接 (cyclic symlink) -> 连续两次执行必须非零, 保持符号链接, 无 [OK]
        #[cfg(unix)]
        {
            let d = base_dir.join("loop_symlink");
            std::fs::create_dir_all(&d).unwrap();
            mk_healthy_dbs(&d);
            let state_file = d.join("real_heartbeat_state.json");
            std::os::unix::fs::symlink(&state_file, &state_file).unwrap();
            assert!(std::fs::symlink_metadata(&state_file)
                .unwrap()
                .file_type()
                .is_symlink());

            for run in 1..=2 {
                let mut cmd = std::process::Command::new(&bin);
                cmd.arg("heartbeat")
                    .arg("--data-dir")
                    .arg(&d)
                    .current_dir(&d)
                    .env("TELEGRAM_BOT_TOKEN", "")
                    .env("TELEGRAM_CHAT_ID", "")
                    .env("XNLH_DATA_DIR", &d);
                let out = cmd.output().expect("执行 xnlh-ops 失败");
                assert_eq!(
                    out.status.code(),
                    Some(1),
                    "循环链接第 {} 次运行必须退出码 1",
                    run
                );
                let stdout = String::from_utf8_lossy(&out.stdout);
                let stderr = String::from_utf8_lossy(&out.stderr);
                assert!(
                    !stdout.contains("[OK]"),
                    "循环链接第 {} 次运行绝不能输出 [OK]",
                    run
                );
                assert!(
                    stderr.contains("异常符号链接") || stderr.contains("循环"),
                    "stderr 必须报告异常符号链接: {}",
                    stderr
                );
                assert!(
                    std::fs::symlink_metadata(&state_file)
                        .unwrap()
                        .file_type()
                        .is_symlink(),
                    "循环链接原件绝不能被替换为普通文件"
                );
            }
        }

        // 子场景 3: 悬空符号链接 (dangling symlink) -> 连续两次执行必须非零, 保持符号链接, 无 [OK]
        #[cfg(unix)]
        {
            let d = base_dir.join("dangling_symlink");
            std::fs::create_dir_all(&d).unwrap();
            mk_healthy_dbs(&d);
            let state_file = d.join("real_heartbeat_state.json");
            std::os::unix::fs::symlink("non_existent_target.json", &state_file).unwrap();
            assert!(std::fs::symlink_metadata(&state_file)
                .unwrap()
                .file_type()
                .is_symlink());

            for run in 1..=2 {
                let mut cmd = std::process::Command::new(&bin);
                cmd.arg("heartbeat")
                    .arg("--data-dir")
                    .arg(&d)
                    .current_dir(&d)
                    .env("TELEGRAM_BOT_TOKEN", "")
                    .env("TELEGRAM_CHAT_ID", "")
                    .env("XNLH_DATA_DIR", &d);
                let out = cmd.output().expect("执行 xnlh-ops 失败");
                assert_eq!(
                    out.status.code(),
                    Some(1),
                    "悬空链接第 {} 次运行必须退出码 1",
                    run
                );
                let stdout = String::from_utf8_lossy(&out.stdout);
                let stderr = String::from_utf8_lossy(&out.stderr);
                assert!(
                    !stdout.contains("[OK]"),
                    "悬空链接第 {} 次运行绝不能输出 [OK]",
                    run
                );
                assert!(
                    stderr.contains("异常符号链接") || stderr.contains("悬空"),
                    "stderr 必须报告异常符号链接: {}",
                    stderr
                );
                assert!(
                    std::fs::symlink_metadata(&state_file)
                        .unwrap()
                        .file_type()
                        .is_symlink(),
                    "悬空链接原件绝不能被替换为普通文件"
                );
            }
        }

        // 子场景 4: 合法符号链接正常原子更新 -> 退出码 0, 输出 [OK], 保持符号链接指向, 真实目标更新
        #[cfg(unix)]
        {
            let d = base_dir.join("valid_symlink");
            std::fs::create_dir_all(&d).unwrap();
            mk_healthy_dbs(&d);
            let real_target = d.join("actual_target_state.json");
            let init_state = HeartbeatState {
                fail_count: 3,
                last_alert: 0.0,
                last_ok: 100.0,
                last_daily_ping: None,
            };
            save_state(&real_target, &init_state).unwrap();

            let state_file = d.join("real_heartbeat_state.json");
            std::os::unix::fs::symlink("actual_target_state.json", &state_file).unwrap();
            assert!(std::fs::symlink_metadata(&state_file)
                .unwrap()
                .file_type()
                .is_symlink());

            let mut cmd = std::process::Command::new(&bin);
            cmd.arg("heartbeat")
                .arg("--data-dir")
                .arg(&d)
                .current_dir(&d)
                .env("TELEGRAM_BOT_TOKEN", "")
                .env("TELEGRAM_CHAT_ID", "")
                .env("XNLH_DATA_DIR", &d);
            let out = cmd.output().expect("执行 xnlh-ops 失败");
            assert_eq!(
                out.status.code(),
                Some(0),
                "合法符号链接全绿必须返回退出码 0"
            );
            let stdout = String::from_utf8_lossy(&out.stdout);
            assert!(stdout.contains("[OK]"), "stdout 必须包含 [OK]");
            // 符号链接自身未被 unlink 替换
            assert!(
                std::fs::symlink_metadata(&state_file)
                    .unwrap()
                    .file_type()
                    .is_symlink(),
                "合法符号链接必须保持为符号链接"
            );
            // 真实目标文件被原子更新
            let updated = load_state(&real_target).unwrap();
            assert_eq!(
                updated.fail_count, 0,
                "真实目标文件中的 fail_count 必须被重置为 0"
            );
            assert!(
                updated.last_ok > 100.0,
                "真实目标文件中的 last_ok 必须被更新"
            );
        }

        // 子场景 5: 全量新鲜健康数据 (普通状态文件) -> exit code 0, stdout 输出 [OK]
        {
            let d = base_dir.join("healthy_normal");
            std::fs::create_dir_all(&d).unwrap();
            mk_healthy_dbs(&d);
            let mut cmd = std::process::Command::new(&bin);
            cmd.arg("heartbeat")
                .arg("--data-dir")
                .arg(&d)
                .current_dir(&d)
                .env("TELEGRAM_BOT_TOKEN", "")
                .env("TELEGRAM_CHAT_ID", "")
                .env("XNLH_DATA_DIR", &d);
            let out = cmd.output().expect("执行 xnlh-ops 失败");
            assert_eq!(out.status.code(), Some(0), "健康数据普通文件必须退出码 0");
            let stdout = String::from_utf8_lossy(&out.stdout);
            assert!(stdout.contains("[OK]"), "stdout 必须包含 [OK]");
            let st = load_state(&d.join("real_heartbeat_state.json")).unwrap();
            assert_eq!(st.fail_count, 0);
        }

        let _ = std::fs::remove_dir_all(&base_dir);
    }
}
