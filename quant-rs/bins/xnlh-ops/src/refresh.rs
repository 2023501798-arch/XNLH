use anyhow::{Context, Result};
use chrono::{NaiveDateTime, TimeZone, Utc};
use rusqlite::{params, Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeSet, HashMap};
use std::path::{Path, PathBuf};
use std::time::Duration;

const HL_INFO_URL: &str = "https://api.hyperliquid.xyz/info";
const PAGE_SLEEP_MS: u64 = 250;
const IV_MS: i64 = 3_600_000;
const RETRY_WINDOW_MS: i64 = 200 * 3600 * 1000;

#[derive(Debug, Clone, PartialEq)]
pub struct RawCandle {
    pub ot: i64, // 开盘时间毫秒
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume: f64,
}

#[derive(Serialize)]
struct CandleReqBody<'a> {
    #[serde(rename = "type")]
    req_type: &'static str,
    req: CandleReq<'a>,
}

#[derive(Serialize)]
struct CandleReq<'a> {
    coin: &'a str,
    interval: &'static str,
    #[serde(rename = "startTime")]
    start_time: i64,
    #[serde(rename = "endTime")]
    end_time: i64,
}

#[derive(Deserialize, Debug, Clone)]
struct HlCandleRaw {
    t: i64,
    o: String,
    c: String,
    h: String,
    l: String,
    v: String,
}

#[derive(Deserialize)]
struct MetaFile {
    #[serde(default)]
    symbols: std::collections::BTreeMap<String, MetaEntry>,
    #[serde(default)]
    records: Vec<MetaRecord>,
}

#[derive(Deserialize)]
struct MetaEntry {
    #[serde(default)]
    name: Option<String>,
    #[serde(default)]
    api_name: Option<String>,
    #[serde(default)]
    category: Option<String>,
    #[serde(default)]
    is_delisted: bool,
}

#[derive(Deserialize)]
struct MetaRecord {
    #[serde(default)]
    name: String,
    #[serde(default)]
    api_name: Option<String>,
    #[serde(default)]
    category: Option<String>,
    #[serde(default)]
    is_delisted: bool,
}

pub fn to_hl_symbol(sym: &str) -> String {
    let upper = sym.trim().to_uppercase();
    if upper == "SAMSUNG" || upper == "SMSN" || upper == "SAMSUNGUSDT" || upper == "SMSNUSDT" {
        return "XYZ-SMSN".to_string();
    }
    if upper == "SKHYNIX" || upper == "SKHX" || upper == "SKHYNIXUSDT" || upper == "SKHXUSDT" {
        return "XYZ-SKHX".to_string();
    }
    if upper.starts_with("XYZ-") {
        return upper;
    }
    format!("XYZ-{}", upper.replace("USDT", ""))
}

pub fn is_tradifi_listed(sym: &str, tradifi: &BTreeSet<String>) -> bool {
    let upper = sym.trim().to_uppercase();
    let clean = upper.replace("USDT", "");
    if tradifi.contains(&upper)
        || tradifi.contains(&clean)
        || tradifi.contains(&format!("{}USDT", clean))
    {
        return true;
    }
    let hl_sym = to_hl_symbol(&clean);
    tradifi.contains(&hl_sym)
}

pub fn resolve_api_coin(sym: &str, api_name_map: &HashMap<String, String>) -> String {
    let upper = sym.trim().to_uppercase();
    if let Some(api) = api_name_map.get(&upper) {
        return api.clone();
    }
    let clean = upper.replace("USDT", "");
    if let Some(api) = api_name_map.get(&clean) {
        return api.clone();
    }
    let hl_sym = to_hl_symbol(&clean);
    if let Some(api) = api_name_map.get(&hl_sym) {
        return api.clone();
    }
    hl_client::client::resolve_hl_api_coin(&upper)
}

pub fn parse_tradifi_meta(content: &str) -> Result<(BTreeSet<String>, HashMap<String, String>)> {
    let meta: MetaFile = serde_json::from_str(content).context("解析 hl_meta.json 失败")?;
    let mut tradifi = BTreeSet::new();
    let mut api_map = HashMap::new();

    // 跨交易所别名预注入
    api_map.insert("SAMSUNG".to_string(), "xyz:SMSN".to_string());
    api_map.insert("SMSN".to_string(), "xyz:SMSN".to_string());
    api_map.insert("XYZ-SMSN".to_string(), "xyz:SMSN".to_string());
    api_map.insert("SKHYNIX".to_string(), "xyz:SKHX".to_string());
    api_map.insert("SKHX".to_string(), "xyz:SKHX".to_string());
    api_map.insert("XYZ-SKHX".to_string(), "xyz:SKHX".to_string());

    if !meta.symbols.is_empty() {
        for (key, entry) in meta.symbols {
            if entry.is_delisted {
                continue;
            }
            let is_stock =
                entry.category.as_deref() == Some("hip2_stock") || key.starts_with("XYZ-");
            if is_stock {
                let name = entry.name.unwrap_or_else(|| key.clone());
                let api = entry.api_name.unwrap_or_else(|| {
                    if key.starts_with("XYZ-") {
                        format!("xyz:{}", key.trim_start_matches("XYZ-"))
                    } else {
                        key.clone()
                    }
                });

                tradifi.insert(key.clone());
                tradifi.insert(name.clone());

                let clean = key.replace("XYZ-", "").replace("USDT", "");
                api_map.insert(key.clone(), api.clone());
                api_map.insert(name.clone(), api.clone());
                api_map.insert(clean.clone(), api.clone());
                api_map.insert(format!("{}USDT", clean), api.clone());
            }
        }
    } else {
        for rec in meta.records {
            if rec.is_delisted {
                continue;
            }
            let is_stock =
                rec.category.as_deref() == Some("hip2_stock") || rec.name.starts_with("XYZ-");
            if is_stock {
                let key = rec.name.clone();
                let api = rec.api_name.unwrap_or_else(|| {
                    if key.starts_with("XYZ-") {
                        format!("xyz:{}", key.trim_start_matches("XYZ-"))
                    } else {
                        key.clone()
                    }
                });

                tradifi.insert(key.clone());
                let clean = key.replace("XYZ-", "").replace("USDT", "");
                api_map.insert(key.clone(), api.clone());
                api_map.insert(clean.clone(), api.clone());
                api_map.insert(format!("{}USDT", clean), api.clone());
            }
        }
    }

    Ok((tradifi, api_map))
}

pub fn resolve_hl_meta_path(db_path: &Path, hl_meta_override: Option<&Path>) -> Option<PathBuf> {
    if let Some(p) = hl_meta_override {
        if p.exists() {
            return Some(p.to_path_buf());
        }
    }
    if let Some(parent) = db_path.parent() {
        let p = parent.join("hl_meta.json");
        if p.exists() {
            return Some(p);
        }
    }
    let p_quant = PathBuf::from("quant/data/hl_meta.json");
    if p_quant.exists() {
        return Some(p_quant);
    }
    let p_data = PathBuf::from("data/hl_meta.json");
    if p_data.exists() {
        return Some(p_data);
    }
    None
}

/// 直连 Hyperliquid 官方 candleSnapshot API 拉取 K 线 (带指数退避重试)
pub async fn fetch_candles_hl(
    client: &reqwest::Client,
    api_coin: &str,
    start_ms: i64,
    end_ms: i64,
) -> Result<Vec<RawCandle>> {
    let body = CandleReqBody {
        req_type: "candleSnapshot",
        req: CandleReq {
            coin: api_coin,
            interval: "1h",
            start_time: start_ms,
            end_time: end_ms,
        },
    };

    let mut retries = 0;
    let max_retries = 3;

    loop {
        let resp = client
            .post(HL_INFO_URL)
            .header("Content-Type", "application/json")
            .json(&body)
            .send()
            .await;

        match resp {
            Ok(res) => {
                let status = res.status();
                if status.is_success() {
                    let raw: Vec<HlCandleRaw> = res.json().await.context("解析 K 线 JSON 失败")?;
                    let mut candles = Vec::with_capacity(raw.len());
                    for c in raw {
                        let open: f64 = match c.o.parse() {
                            Ok(v) => v,
                            Err(_) => continue,
                        };
                        let high: f64 = match c.h.parse() {
                            Ok(v) => v,
                            Err(_) => continue,
                        };
                        let low: f64 = match c.l.parse() {
                            Ok(v) => v,
                            Err(_) => continue,
                        };
                        let close: f64 = match c.c.parse() {
                            Ok(v) => v,
                            Err(_) => continue,
                        };
                        let volume: f64 = match c.v.parse() {
                            Ok(v) => v,
                            Err(_) => continue,
                        };

                        // 校验口径与 Python FeedWatcher.fetch_candles 一致
                        if c.t < 0 || c.t > end_ms {
                            continue;
                        }
                        if !open.is_finite()
                            || !high.is_finite()
                            || !low.is_finite()
                            || !close.is_finite()
                            || !volume.is_finite()
                        {
                            continue;
                        }
                        if open <= 0.0 || high <= 0.0 || low <= 0.0 || close <= 0.0 || volume < 0.0
                        {
                            continue;
                        }
                        let min_oc = open.min(close);
                        let max_oc = open.max(close);
                        if low > min_oc || high < max_oc || high < low {
                            continue;
                        }

                        candles.push(RawCandle {
                            ot: c.t,
                            open,
                            high,
                            low,
                            close,
                            volume,
                        });
                    }
                    candles.sort_by_key(|k| k.ot);
                    return Ok(candles);
                } else if status.as_u16() == 429 {
                    retries += 1;
                    if retries > max_retries {
                        anyhow::bail!("标的 {} 命中限频 429, 重试耗尽", api_coin);
                    }
                    tokio::time::sleep(Duration::from_millis(500 * (1 << retries))).await;
                } else if status.as_u16() == 400 || status.as_u16() == 404 || status.as_u16() == 500
                {
                    anyhow::bail!("API 返回 HTTP {} for {}", status, api_coin);
                } else {
                    let text = res.text().await.unwrap_or_default();
                    anyhow::bail!("API 返回错误 {}: {}", status, text);
                }
            }
            Err(e) => {
                retries += 1;
                if retries > max_retries {
                    return Err(e).context(format!("标的 {} 网络请求失败", api_coin));
                }
                tokio::time::sleep(Duration::from_millis(300 * retries as u64)).await;
            }
        }
    }
}

/// 生产拉新入口: 增量拉新 alpha_os.db ohlcv_1h 全宇宙
/// New bars, failed (symbol, error) pairs, and how many symbols were attempted.
pub type RefreshOutcome = (usize, Vec<(String, String)>, usize);

pub async fn refresh_alpha_os(
    db_path: &Path,
    hl_meta_path: Option<&Path>,
    verbose: bool,
) -> Result<RefreshOutcome> {
    let mut conn = Connection::open(db_path)
        .with_context(|| format!("打开 alpha_os 数据库失败: {}", db_path.display()))?;
    conn.busy_timeout(Duration::from_secs(30))?;
    let _ = conn.execute_batch("PRAGMA journal_mode=WAL;");

    let meta_file = resolve_hl_meta_path(db_path, hl_meta_path);
    let (tradifi, api_map) = if let Some(mp) = meta_file {
        match std::fs::read_to_string(&mp) {
            Ok(content) => parse_tradifi_meta(&content).unwrap_or_default(),
            Err(_) => (BTreeSet::new(), HashMap::new()),
        }
    } else {
        (BTreeSet::new(), HashMap::new())
    };

    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(10))
        .build()
        .context("创建 reqwest 客户端失败")?;

    let now_ms = Utc::now().timestamp_millis();

    refresh_alpha_os_on_conn(
        &mut conn,
        &tradifi,
        &api_map,
        verbose,
        now_ms,
        |coin, start_ms, end_ms| {
            let client = client.clone();
            async move { fetch_candles_hl(&client, &coin, start_ms, end_ms).await }
        },
    )
    .await
}

/// 核心拉新算法: 支持连接与 fetcher 注入 (单测/离线对账用)
pub async fn refresh_alpha_os_on_conn<F, Fut>(
    conn: &mut Connection,
    tradifi: &BTreeSet<String>,
    api_name_map: &HashMap<String, String>,
    verbose: bool,
    now_ms: i64,
    fetcher: F,
) -> Result<RefreshOutcome>
where
    F: Fn(String, i64, i64) -> Fut,
    Fut: std::future::Future<Output = Result<Vec<RawCandle>>>,
{
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS ohlcv_1h (
            ts TEXT, symbol TEXT, open REAL, high REAL, low REAL,
            close REAL, volume REAL, PRIMARY KEY (ts, symbol)
        );
        CREATE INDEX IF NOT EXISTS idx_ohlcv_1h_sym_ts ON ohlcv_1h(symbol, ts);",
    )?;

    let db_syms: Vec<String> = {
        let mut sym_stmt = conn.prepare("SELECT DISTINCT symbol FROM ohlcv_1h ORDER BY symbol")?;
        let rows = sym_stmt.query_map([], |r| r.get(0))?;
        let res: Vec<String> = rows.filter_map(|r| r.ok()).collect();
        res
    };

    let db_empty = db_syms.is_empty();
    let syms: Vec<String>;

    if db_empty {
        if tradifi.is_empty() {
            anyhow::bail!("Hyperliquid 在市标的清单为空 — 视为获取失败 (fail-closed)");
        }
        let mut list: Vec<String> = tradifi.iter().cloned().collect();
        list.sort();
        if verbose {
            println!(
                "  [alpha_os] 空库首建: exchangeInfo TRADIFI {} 标的",
                list.len()
            );
        }
        syms = list;
    } else {
        if !tradifi.is_empty() {
            syms = db_syms
                .into_iter()
                .filter(|s| is_tradifi_listed(s, tradifi))
                .collect();
            if syms.is_empty() {
                if verbose {
                    println!("  [alpha_os] 库内标的均不在 HL 在市清单 — 本期跳过刷新");
                }
                return Ok((0, Vec::new(), 0));
            }
        } else {
            syms = db_syms;
        }
    }

    let mut total_new = 0;
    let mut failed = Vec::new();

    for (idx, sym) in syms.iter().enumerate() {
        let i = idx + 1;
        match process_one_symbol(
            conn,
            sym,
            api_name_map,
            now_ms,
            IV_MS,
            RETRY_WINDOW_MS,
            &fetcher,
        )
        .await
        {
            Ok(inserted) => {
                total_new += inserted;
            }
            Err(e) => {
                failed.push((sym.clone(), e.to_string()));
            }
        }

        if verbose && (i % 30 == 0 || i == syms.len()) {
            println!(
                "  [alpha_os] {}/{} 标的, 累计新增 {} 根",
                i,
                syms.len(),
                total_new
            );
        }

        tokio::time::sleep(Duration::from_millis(PAGE_SLEEP_MS)).await;
    }

    if !failed.is_empty() && verbose {
        let preview = failed
            .iter()
            .take(5)
            .map(|(s, e)| format!("('{}', '{}')", s, error_preview(e)))
            .collect::<Vec<_>>()
            .join(", ");
        println!(
            "  [alpha_os] WARNING: {} 标的拉取失败: [{}]",
            failed.len(),
            preview
        );
    }

    Ok((total_new, failed, syms.len()))
}

async fn process_one_symbol<F, Fut>(
    conn: &mut Connection,
    sym: &str,
    api_name_map: &HashMap<String, String>,
    now_ms: i64,
    iv_ms: i64,
    retry_window_ms: i64,
    fetcher: &F,
) -> Result<usize>
where
    F: Fn(String, i64, i64) -> Fut,
    Fut: std::future::Future<Output = Result<Vec<RawCandle>>>,
{
    let last_str: Option<String> = conn
        .query_row(
            "SELECT MAX(ts) FROM ohlcv_1h WHERE symbol = ?1",
            params![sym],
            |r| r.get(0),
        )
        .optional()?
        .flatten();

    let last_ms = last_str.as_deref().and_then(|s| {
        NaiveDateTime::parse_from_str(s, "%Y-%m-%d %H:%M:%S")
            .ok()
            .map(|dt| Utc.from_utc_datetime(&dt).timestamp_millis())
    });

    let api_coin = resolve_api_coin(sym, api_name_map);
    let start_ms = now_ms - retry_window_ms;
    let end_ms = now_ms;

    let candles = fetcher(api_coin, start_ms, end_ms).await?;

    let mut new_rows = Vec::new();
    for k in candles {
        let ot = k.ot;
        if ot + iv_ms > now_ms {
            // forming bar 不入库
            continue;
        }
        if let Some(lms) = last_ms {
            if ot < lms - retry_window_ms {
                continue;
            }
        }
        let dt = match Utc.timestamp_millis_opt(ot) {
            chrono::LocalResult::Single(dt) => dt,
            _ => continue,
        };
        let ts_str = dt.format("%Y-%m-%d %H:%M:%S").to_string();
        new_rows.push((
            ts_str,
            sym.to_string(),
            k.open,
            k.high,
            k.low,
            k.close,
            k.volume,
        ));
    }

    if new_rows.is_empty() {
        return Ok(0);
    }

    let min_ts = new_rows.iter().map(|r| &r.0).min().unwrap();
    let max_ts = new_rows.iter().map(|r| &r.0).max().unwrap();

    let existing: BTreeSet<String> = {
        let mut stmt =
            conn.prepare("SELECT ts FROM ohlcv_1h WHERE symbol = ?1 AND ts >= ?2 AND ts <= ?3")?;
        let rows = stmt.query_map(params![sym, min_ts, max_ts], |r| r.get(0))?;
        rows.filter_map(|r| r.ok()).collect()
    };

    let new_ts_set: BTreeSet<String> = new_rows.iter().map(|r| r.0.clone()).collect();
    let inserted = new_ts_set.difference(&existing).count();

    // 逐标的一个事务 commit; 失败自动回滚
    let tx = conn.transaction()?;
    {
        let mut ins_stmt = tx.prepare(
            "INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
        )?;
        for r in &new_rows {
            ins_stmt.execute(params![r.0, r.1, r.2, r.3, r.4, r.5, r.6])?;
        }
    }
    tx.commit()?;

    Ok(inserted)
}

/// First 50 characters. A byte slice here panics on a multi-byte character and stops breadth.
fn error_preview(error: &str) -> String {
    error.chars().take(50).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn error_preview_is_safe_on_multibyte_text() {
        let text = format!("x{}", "错".repeat(60));
        assert_eq!(error_preview(&text).chars().count(), 50);
        assert_eq!(error_preview("short"), "short");
    }

    fn init_test_db() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE ohlcv_1h (
                ts TEXT, symbol TEXT, open REAL, high REAL, low REAL,
                close REAL, volume REAL, PRIMARY KEY (ts, symbol)
            );
            CREATE INDEX idx_ohlcv_1h_sym_ts ON ohlcv_1h(symbol, ts);",
        )
        .unwrap();
        conn
    }

    fn make_candle(ot: i64, price: f64) -> RawCandle {
        RawCandle {
            ot,
            open: price,
            high: price + 1.0,
            low: price - 1.0,
            close: price + 0.5,
            volume: 1000.0,
        }
    }

    // 1. 单测: forming bar (当前未闭合 K 线) 必须被剔除
    #[tokio::test]
    async fn test_forming_bar_exclusion() {
        let mut conn = init_test_db();
        // 插入基准标的
        conn.execute(
            "INSERT INTO ohlcv_1h VALUES ('2026-09-17 10:00:00', 'AAPL', 150.0, 151.0, 149.0, 150.5, 1000.0)",
            [],
        )
        .unwrap();

        let tradifi = BTreeSet::from(["XYZ-AAPL".to_string()]);
        let api_map = HashMap::new();

        // 设定当前时间为 2026-09-17 12:30:00 UTC (1789648200000)
        let now_dt =
            NaiveDateTime::parse_from_str("2026-09-17 12:30:00", "%Y-%m-%d %H:%M:%S").unwrap();
        let now_ms = Utc.from_utc_datetime(&now_dt).timestamp_millis();

        // 11:00:00 bar (闭合): ot = 11:00:00, ot + 3600s = 12:00:00 <= now -> 保留
        let ot_closed = Utc
            .from_utc_datetime(
                &NaiveDateTime::parse_from_str("2026-09-17 11:00:00", "%Y-%m-%d %H:%M:%S").unwrap(),
            )
            .timestamp_millis();

        // 12:00:00 bar (forming): ot = 12:00:00, ot + 3600s = 13:00:00 > now -> 剔除
        let ot_forming = Utc
            .from_utc_datetime(
                &NaiveDateTime::parse_from_str("2026-09-17 12:00:00", "%Y-%m-%d %H:%M:%S").unwrap(),
            )
            .timestamp_millis();

        let candles = vec![
            make_candle(ot_closed, 151.0),
            make_candle(ot_forming, 152.0),
        ];

        let (inserted, failed, _) = refresh_alpha_os_on_conn(
            &mut conn,
            &tradifi,
            &api_map,
            false,
            now_ms,
            |_coin, _s, _e| {
                let c = candles.clone();
                async move { Ok(c) }
            },
        )
        .await
        .unwrap();

        assert_eq!(inserted, 1, "只应新增 1 根闭合 K 线");
        assert!(failed.is_empty());

        let count: i64 = conn
            .query_row(
                "SELECT COUNT(*) FROM ohlcv_1h WHERE symbol='AAPL' AND ts='2026-09-17 12:00:00'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(count, 0, "forming bar 严禁入库");

        let count_closed: i64 = conn
            .query_row(
                "SELECT COUNT(*) FROM ohlcv_1h WHERE symbol='AAPL' AND ts='2026-09-17 11:00:00'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(count_closed, 1, "闭合 K 线必须正确落库");
    }

    // 2. 单测: 200h 有界补窗下限 (ot < last_ms - 200h 必须剔除)
    #[tokio::test]
    async fn test_200h_lower_bound() {
        let mut conn = init_test_db();
        // 库内已有 2026-09-17 12:00:00 的数据
        let base_dt =
            NaiveDateTime::parse_from_str("2026-09-17 12:00:00", "%Y-%m-%d %H:%M:%S").unwrap();
        let base_ms = Utc.from_utc_datetime(&base_dt).timestamp_millis();
        conn.execute(
            "INSERT INTO ohlcv_1h VALUES ('2026-09-17 12:00:00', 'AAPL', 150.0, 151.0, 149.0, 150.5, 1000.0)",
            [],
        )
        .unwrap();

        let tradifi = BTreeSet::from(["XYZ-AAPL".to_string()]);
        let api_map = HashMap::new();

        let now_ms = base_ms + 3600 * 1000 * 2; // 当前时间为 14:00

        // 250 小时前的过旧 bar (应该剔除)
        let ot_too_old = base_ms - 250 * 3600 * 1000;
        // 50 小时前的数据洞 (在 200h 窗口内, 应该修补)
        let ot_valid_repair = base_ms - 50 * 3600 * 1000;
        // 1 小时后的新 bar (应该落库)
        let ot_new = base_ms + 3600 * 1000;

        let candles = vec![
            make_candle(ot_too_old, 140.0),
            make_candle(ot_valid_repair, 145.0),
            make_candle(ot_new, 152.0),
        ];

        let (inserted, failed, _) = refresh_alpha_os_on_conn(
            &mut conn,
            &tradifi,
            &api_map,
            false,
            now_ms,
            |_coin, _s, _e| {
                let c = candles.clone();
                async move { Ok(c) }
            },
        )
        .await
        .unwrap();

        assert_eq!(inserted, 2, "应修补 1 根并新增 1 根, 剔除 250h 之外的 1 根");
        assert!(failed.is_empty());

        let too_old_dt = Utc
            .timestamp_millis_opt(ot_too_old)
            .unwrap()
            .format("%Y-%m-%d %H:%M:%S")
            .to_string();
        let count_too_old: i64 = conn
            .query_row(
                "SELECT COUNT(*) FROM ohlcv_1h WHERE ts=?1",
                params![too_old_dt],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(count_too_old, 0, "超限过旧数据严禁入库");
    }

    // 3. 单测: 真新增计数 (覆盖已存在数据不重复计入 total_new)
    #[tokio::test]
    async fn test_true_new_counting() {
        let mut conn = init_test_db();
        let dt1 = "2026-09-17 01:00:00";
        let dt2 = "2026-09-17 02:00:00";
        conn.execute(
            "INSERT INTO ohlcv_1h VALUES (?1, 'AAPL', 100.0, 101.0, 99.0, 100.5, 100.0)",
            params![dt1],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO ohlcv_1h VALUES (?1, 'AAPL', 101.0, 102.0, 100.0, 101.5, 100.0)",
            params![dt2],
        )
        .unwrap();

        let tradifi = BTreeSet::from(["XYZ-AAPL".to_string()]);
        let api_map = HashMap::new();

        let t1 = Utc
            .from_utc_datetime(&NaiveDateTime::parse_from_str(dt1, "%Y-%m-%d %H:%M:%S").unwrap())
            .timestamp_millis();
        let t2 = Utc
            .from_utc_datetime(&NaiveDateTime::parse_from_str(dt2, "%Y-%m-%d %H:%M:%S").unwrap())
            .timestamp_millis();
        let t3 = Utc
            .from_utc_datetime(
                &NaiveDateTime::parse_from_str("2026-09-17 03:00:00", "%Y-%m-%d %H:%M:%S").unwrap(),
            )
            .timestamp_millis();

        let now_ms = t3 + 3600 * 1000 * 2;

        let candles = vec![
            make_candle(t1, 100.2), // 更新覆盖
            make_candle(t2, 101.2), // 更新覆盖
            make_candle(t3, 102.0), // 真正新增
        ];

        let (inserted, failed, _) = refresh_alpha_os_on_conn(
            &mut conn,
            &tradifi,
            &api_map,
            false,
            now_ms,
            |_coin, _s, _e| {
                let c = candles.clone();
                async move { Ok(c) }
            },
        )
        .await
        .unwrap();

        assert_eq!(inserted, 1, "真正新增根数必须为 1, 覆盖的 2 根不得虚增");
        assert!(failed.is_empty());
    }

    // 4. 单测: 白名单过滤与空集跳过
    #[tokio::test]
    async fn test_tradifi_whitelist_filter_and_empty_skip() {
        let mut conn = init_test_db();
        // 库内有 AAPL 与 BTC, ADA
        conn.execute("INSERT INTO ohlcv_1h VALUES ('2026-09-17 01:00:00', 'AAPL', 100.0, 101.0, 99.0, 100.0, 10.0)", []).unwrap();
        conn.execute("INSERT INTO ohlcv_1h VALUES ('2026-09-17 01:00:00', 'BTC', 60000.0, 60100.0, 59900.0, 60000.0, 10.0)", []).unwrap();

        let tradifi = BTreeSet::from(["XYZ-AAPL".to_string()]);
        let api_map = HashMap::new();

        let now_ms = Utc::now().timestamp_millis();

        // 仅 AAPL 应该被请求
        let (inserted, failed, _) = refresh_alpha_os_on_conn(
            &mut conn,
            &tradifi,
            &api_map,
            false,
            now_ms,
            |coin, _s, _e| {
                assert!(coin.contains("AAPL"), "严禁向非在市/非股票标的 发起请求");
                async move { Ok(vec![]) }
            },
        )
        .await
        .unwrap();

        assert_eq!(inserted, 0);
        assert!(failed.is_empty());

        // 情况 2: 库内标的过滤后全为空
        let mut conn_crypto = init_test_db();
        conn_crypto.execute("INSERT INTO ohlcv_1h VALUES ('2026-09-17 01:00:00', 'BTC', 60000.0, 60100.0, 59900.0, 60000.0, 10.0)", []).unwrap();
        let (inserted, failed, _) = refresh_alpha_os_on_conn(
            &mut conn_crypto,
            &tradifi,
            &api_map,
            false,
            now_ms,
            |_coin, _s, _e| async move { panic!("不应发起任何网络请求") },
        )
        .await
        .unwrap();

        assert_eq!(inserted, 0);
        assert!(failed.is_empty());
    }

    // 5. 单测: 标的拉取失败独立隔离与事务回滚
    #[tokio::test]
    async fn test_failed_symbol_rollback() {
        let mut conn = init_test_db();
        conn.execute("INSERT INTO ohlcv_1h VALUES ('2026-09-17 01:00:00', 'AAPL', 100.0, 101.0, 99.0, 100.0, 10.0)", []).unwrap();
        conn.execute("INSERT INTO ohlcv_1h VALUES ('2026-09-17 01:00:00', 'NVDA', 200.0, 201.0, 199.0, 200.0, 10.0)", []).unwrap();

        let tradifi = BTreeSet::from(["XYZ-AAPL".to_string(), "XYZ-NVDA".to_string()]);
        let api_map = HashMap::new();

        let t2 = Utc
            .from_utc_datetime(
                &NaiveDateTime::parse_from_str("2026-09-17 02:00:00", "%Y-%m-%d %H:%M:%S").unwrap(),
            )
            .timestamp_millis();
        let now_ms = t2 + 3600 * 1000 * 2;

        let (inserted, failed, _) = refresh_alpha_os_on_conn(
            &mut conn,
            &tradifi,
            &api_map,
            false,
            now_ms,
            |coin, _s, _e| async move {
                if coin.contains("AAPL") {
                    Ok(vec![make_candle(t2, 101.0)])
                } else {
                    anyhow::bail!("NVDA 模拟网络连接断开")
                }
            },
        )
        .await
        .unwrap();

        assert_eq!(inserted, 1, "AAPL 必须成功落库");
        assert_eq!(failed.len(), 1, "NVDA 必须被记入 failed 列表");
        assert_eq!(failed[0].0, "NVDA");

        // 验证 NVDA 未被写入半吊子数据
        let nvda_count: i64 = conn
            .query_row(
                "SELECT COUNT(*) FROM ohlcv_1h WHERE symbol='NVDA'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(nvda_count, 1, "NVDA 失败后数据必须保持原有状态, 不被污染");
    }

    // 6. 单测: hl_meta.json 解析器
    #[test]
    fn test_parse_tradifi_meta() {
        let json_str = r#"{
            "symbols": {
                "BTC": {"name": "BTC", "api_name": "BTC", "category": "crypto", "is_delisted": false},
                "XYZ-AAPL": {"name": "XYZ-AAPL", "api_name": "xyz:AAPL", "category": "hip2_stock", "is_delisted": false},
                "XYZ-OLD": {"name": "XYZ-OLD", "api_name": "xyz:OLD", "category": "hip2_stock", "is_delisted": true},
                "XYZ-SMSN": {"name": "XYZ-SMSN", "api_name": "xyz:SMSN", "category": "hip2_stock", "is_delisted": false}
            }
        }"#;

        let (tradifi, api_map) = parse_tradifi_meta(json_str).unwrap();

        assert!(tradifi.contains("XYZ-AAPL"));
        assert!(tradifi.contains("XYZ-SMSN"));
        assert!(!tradifi.contains("BTC"), "crypto 不在 tradifi 清单中");
        assert!(!tradifi.contains("XYZ-OLD"), "退市标的不在 tradifi 清单中");

        assert_eq!(resolve_api_coin("AAPL", &api_map), "xyz:AAPL");
        assert_eq!(resolve_api_coin("SAMSUNG", &api_map), "xyz:SMSN");
        assert_eq!(resolve_api_coin("SMSN", &api_map), "xyz:SMSN");
        assert_eq!(resolve_api_coin("XYZ-SMSN", &api_map), "xyz:SMSN");
    }
}
