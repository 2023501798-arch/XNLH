use anyhow::{Context, Result};
use chrono::{DateTime, TimeZone, Timelike, Utc};
use clap::Parser;
use rusqlite::{params, Connection};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::Arc;
use std::time::Duration;
use tokio::sync::Semaphore;

const HL_INFO_URL: &str = "https://api.hyperliquid.xyz/info";
const DEFAULT_DB_PATH: &str = "quant/data/hyperliquid_1h.db";
const DEFAULT_META_PATH: &str = "quant/data/hl_meta.json";
const WATCH_HOURLY_ALIGN_MIN: u32 = 2; // 守护轮询整点对齐: 每小时第 2 分钟

#[derive(Parser, Debug)]
#[command(name = "hl-sync", about = "XNLH — Hyperliquid L1 官方高速增量数据管道")]
struct Args {
    /// SQLite 数据库路径
    #[arg(long, default_value = DEFAULT_DB_PATH)]
    db_path: PathBuf,

    /// 指定标的 (逗号分隔, 如: XYZ-SMSN,XYZ-NVDA,BTC), 不指定则按来源清单同步
    #[arg(long)]
    symbols: Option<String>,

    /// 元数据驱动发现: 从 hl_meta.json 提取全部在市标的 (is_delisted=false);
    /// 不带值时使用默认路径 quant/data/hl_meta.json
    #[arg(long, num_args = 0..=1, default_missing_value = DEFAULT_META_PATH)]
    from_meta: Option<PathBuf>,

    /// 常驻守护轮询: 每 N 秒一轮增量追平 (N 为 3600 整数倍时对齐每小时整点后第 2 分钟)
    #[arg(long)]
    watch: Option<u64>,

    /// 仅检查库内标的数据保鲜状态, 不执行网络下载
    #[arg(long)]
    check: bool,

    /// 回溯天数 (默认: 自动从库中最新时间增量续传并回看 24h 修补未完结 K 线;
    /// 若标的无数据则回溯 210 天)
    #[arg(long)]
    days: Option<i64>,

    /// 并发请求数 (尊重 HL 官方限频, 默认 4)
    #[arg(long, default_value_t = 4)]
    concurrency: usize,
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
struct HlCandle {
    t: i64,    // open time ms (API 另返回 T/s/i/o..n 等字段, 此处仅取所需)
    o: String, // open
    c: String, // close
    h: String, // high
    l: String, // low
    v: String, // volume
}

/// hl_meta.json (由 quant/hyperliquid/client.py 产出) 的最小解析结构
#[derive(Deserialize)]
struct MetaFile {
    #[serde(default)]
    symbols: BTreeMap<String, MetaEntry>,
}

#[derive(Deserialize)]
struct MetaEntry {
    #[serde(default)]
    api_name: Option<String>,
    #[serde(default)]
    is_delisted: bool,
}

/// 同步任务: db_sym 为库内标准名 (XYZ-NVDA), api_coin 为 API 原生名 (xyz:NVDA)
#[derive(Debug, Clone)]
struct SymbolTask {
    db_sym: String,
    api_coin: String,
}

/// 实测口径 (2026-09-06): candleSnapshot 的 coin 只认 API 原生名 —
/// "xyz:NVDA" 返回数据, 内部名 "XYZ-NVDA" 返回 null / HTTP 500。
/// 拉数必须走 api_coin, 落库必须走 db_sym, 二者经 hl_meta.json 映射, 与
/// quant/hyperliquid/client.py 的 internal_symbol() 物理同源。
fn load_meta_map(path: &PathBuf) -> Result<BTreeMap<String, String>> {
    let raw =
        std::fs::read_to_string(path).with_context(|| format!("读取元数据失败: {:?}", path))?;
    let meta: MetaFile =
        serde_json::from_str(&raw).with_context(|| format!("解析元数据 JSON 失败: {:?}", path))?;
    let mut map = BTreeMap::new();
    for (name, entry) in meta.symbols {
        if entry.is_delisted {
            continue;
        }
        let api = entry.api_name.unwrap_or_else(|| name.clone());
        map.insert(name, api);
    }
    Ok(map)
}

/// 出站端点校验: 仅 https; 拒绝 localhost 与 IP 字面量指向内网/保留地址
fn validate_endpoint(url: &str) -> Result<()> {
    let parsed: reqwest::Url = url.parse().context("HL 端点 URL 解析失败")?;
    if parsed.scheme() != "https" {
        anyhow::bail!("仅允许 https 端点, 实际: {}", parsed.scheme());
    }
    let host = parsed
        .host_str()
        .context("HL 端点 URL 缺少 host")?
        .to_lowercase();
    if host == "localhost" || host.ends_with(".localhost") {
        anyhow::bail!("禁止 localhost 端点: {}", host);
    }
    if let Ok(ip) = host.parse::<std::net::IpAddr>() {
        let forbidden = match ip {
            std::net::IpAddr::V4(v4) => {
                v4.is_loopback()
                    || v4.is_private()
                    || v4.is_link_local()
                    || v4.is_unspecified()
                    || v4.is_broadcast()
            }
            std::net::IpAddr::V6(v6) => {
                v6.is_loopback() || v6.is_unspecified() || v6.is_unicast_link_local()
            }
        };
        if forbidden {
            anyhow::bail!("禁止指向内网/保留地址: {}", host);
        }
    }
    Ok(())
}

fn init_db(conn: &Connection) -> Result<()> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS ohlcv_1h (
            symbol TEXT,
            ts TEXT,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            PRIMARY KEY (symbol, ts)
        );
        CREATE TABLE IF NOT EXISTS symbol_universe (
            symbol TEXT PRIMARY KEY,
            base_symbol TEXT,
            first_ts TEXT,
            last_ts TEXT,
            total_bars INTEGER,
            day_volume REAL,
            active INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_ohlcv_1h_sym_ts ON ohlcv_1h(symbol, ts);",
    )?;
    Ok(())
}

fn get_known_symbols(conn: &Connection) -> Result<Vec<String>> {
    let mut stmt = conn
        .prepare("SELECT DISTINCT symbol FROM symbol_universe WHERE active = 1 ORDER BY symbol")
        .or_else(|_| conn.prepare("SELECT DISTINCT symbol FROM ohlcv_1h ORDER BY symbol"))?;

    let rows = stmt.query_map([], |row| row.get(0))?;
    let mut syms = Vec::new();
    for s in rows {
        syms.push(s?);
    }
    if syms.is_empty() {
        let mut stmt2 = conn.prepare("SELECT DISTINCT symbol FROM ohlcv_1h ORDER BY symbol")?;
        let rows2 = stmt2.query_map([], |row| row.get(0))?;
        for s in rows2 {
            syms.push(s?);
        }
    }
    Ok(syms)
}

fn get_symbol_max_ts(conn: &Connection, sym: &str) -> Result<Option<DateTime<Utc>>> {
    let mut stmt = conn.prepare("SELECT MAX(ts) FROM ohlcv_1h WHERE symbol = ?1")?;
    let mut rows = stmt.query([sym])?;
    if let Some(row) = rows.next()? {
        let val: Option<String> = row.get(0)?;
        if let Some(s) = val {
            if let Ok(ndt) = chrono::NaiveDateTime::parse_from_str(&s, "%Y-%m-%d %H:%M:%S") {
                return Ok(Some(ndt.and_utc()));
            }
        }
    }
    Ok(None)
}

/// 组装同步计划: --symbols > --from-meta > 库内已知标的 (不再硬编码任何清单)
fn build_symbol_plan(
    args: &Args,
    conn: &Connection,
    meta: Option<&BTreeMap<String, String>>,
) -> Result<Vec<SymbolTask>> {
    if let Some(explicit) = &args.symbols {
        let mut tasks = Vec::new();
        for raw in explicit.split(',') {
            let sym = raw.trim();
            if sym.is_empty() {
                continue;
            }
            if let Some(map) = meta {
                match map.get(sym) {
                    Some(api) => tasks.push(SymbolTask {
                        db_sym: sym.to_string(),
                        api_coin: api.clone(),
                    }),
                    None => eprintln!(
                        "  [跳过] {} 不在元数据内 (已退市或拼写有误), 元数据不含该标的",
                        sym
                    ),
                }
            } else {
                tasks.push(SymbolTask {
                    db_sym: sym.to_string(),
                    api_coin: sym.to_string(),
                });
            }
        }
        return Ok(tasks);
    }

    if let Some(map) = meta {
        return Ok(map
            .iter()
            .map(|(db_sym, api_coin)| SymbolTask {
                db_sym: db_sym.clone(),
                api_coin: api_coin.clone(),
            })
            .collect());
    }

    let list = get_known_symbols(conn)?;
    if list.is_empty() {
        anyhow::bail!(
            "库内无标的且未指定 --from-meta (默认 {:?}); \
             请先运行 quant/hyperliquid/client.py 生成元数据后以 --from-meta 发现标的",
            DEFAULT_META_PATH
        );
    }
    Ok(list
        .into_iter()
        .map(|s| SymbolTask {
            db_sym: s.clone(),
            api_coin: s,
        })
        .collect())
}

fn run_check(conn: &Connection) -> Result<()> {
    println!("{}", "=".repeat(95));
    println!("  XNLH — Hyperliquid L1 数据库保鲜检查 (ohlcv_1h)");
    println!("{}", "=".repeat(95));

    let mut stmt = conn.prepare(
        "SELECT symbol, COUNT(*) as cnt, MIN(ts) as min_t, MAX(ts) as max_t
         FROM ohlcv_1h
         GROUP BY symbol
         ORDER BY symbol",
    )?;

    let mut rows = stmt.query([])?;
    let mut count = 0;
    let now = Utc::now();
    let mut stale_count = 0;

    println!(
        "  {:<15} {:>10}   {:<20} {:<20} {:>10}",
        "标的代码", "K线总数", "最早时间 (UTC)", "最新时间 (UTC)", "新鲜度 (小时)"
    );
    println!("  {}", "-".repeat(90));

    while let Some(row) = rows.next()? {
        count += 1;
        let sym: String = row.get(0)?;
        let cnt: i64 = row.get(1)?;
        let min_t: String = row.get(2)?;
        let max_t: String = row.get(3)?;

        let age_hours =
            if let Ok(ndt) = chrono::NaiveDateTime::parse_from_str(&max_t, "%Y-%m-%d %H:%M:%S") {
                let dt = ndt.and_utc();
                (now - dt).num_hours()
            } else {
                -1
            };

        let stale_tag = if age_hours > 36 {
            stale_count += 1;
            format!("{}h ⚠️", age_hours)
        } else {
            format!("{}h", age_hours)
        };

        if count <= 20 || count > 95 {
            println!(
                "  {:<15} {:>10}   {:<20} {:<20} {:>10}",
                sym, cnt, min_t, max_t, stale_tag
            );
        } else if count == 21 {
            println!("  ... [省略中间标的] ...");
        }
    }

    println!("{}", "=".repeat(95));
    println!(
        "  统计结果: 共 {} 标的, 数据陈旧 (>36h) 标的数: {}",
        count, stale_count
    );
    println!("{}", "=".repeat(95));
    Ok(())
}

/// 守护轮询用的紧凑保鲜摘要: (标的总数, 陈旧数, 最陈旧前 5)
#[allow(clippy::type_complexity)]
fn freshness_summary(conn: &Connection) -> Result<(i64, i64, Vec<(String, i64)>)> {
    let mut stmt = conn.prepare("SELECT symbol, MAX(ts) FROM ohlcv_1h GROUP BY symbol")?;
    let mut rows = stmt.query([])?;
    let now = Utc::now();
    let mut ages: Vec<(String, i64)> = Vec::new();
    while let Some(row) = rows.next()? {
        let sym: String = row.get(0)?;
        let max_t: Option<String> = row.get(1)?;
        let age = max_t
            .and_then(|s| chrono::NaiveDateTime::parse_from_str(&s, "%Y-%m-%d %H:%M:%S").ok())
            .map(|ndt| (now - ndt.and_utc()).num_hours())
            .unwrap_or(i64::MAX);
        ages.push((sym, age));
    }
    ages.sort_by_key(|(_, a)| -*a);
    let stale = ages.iter().filter(|(_, a)| *a > 36).count() as i64;
    let worst = ages.into_iter().take(5).collect();
    Ok((stale_total(conn)?, stale, worst))
}

fn stale_total(conn: &Connection) -> Result<i64> {
    conn.query_row("SELECT COUNT(DISTINCT symbol) FROM ohlcv_1h", [], |r| {
        r.get(0)
    })
    .map_err(Into::into)
}

async fn fetch_candles_range(
    client: &reqwest::Client,
    coin: &str,
    start_ms: i64,
    end_ms: i64,
) -> Result<Vec<HlCandle>> {
    let body = CandleReqBody {
        req_type: "candleSnapshot",
        req: CandleReq {
            coin,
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
                if res.status().is_success() {
                    let candles: Vec<HlCandle> = res.json().await.context("解析 K 线 JSON 失败")?;
                    return Ok(candles);
                } else if res.status().as_u16() == 429 {
                    retries += 1;
                    tokio::time::sleep(Duration::from_millis(500 * (1 << retries))).await;
                    if retries > max_retries {
                        anyhow::bail!("标的 {} 命中限频 429, 重试耗尽", coin);
                    }
                } else {
                    let status = res.status();
                    let text = res.text().await.unwrap_or_default();
                    anyhow::bail!("API 返回错误 {}: {}", status, text);
                }
            }
            Err(e) => {
                retries += 1;
                if retries > max_retries {
                    return Err(e).context(format!("标的 {} 网络请求失败", coin));
                }
                tokio::time::sleep(Duration::from_millis(300 * retries)).await;
            }
        }
    }
}

async fn sync_symbol(
    client: reqwest::Client,
    db_path: PathBuf,
    task: SymbolTask,
    days_override: Option<i64>,
    semaphore: Arc<Semaphore>,
) -> Result<(usize, String)> {
    let _permit = semaphore.acquire().await.unwrap();

    let now = Utc::now();
    let now_ms = now.timestamp_millis();

    let start_ms = {
        let conn = Connection::open(&db_path)?;
        let max_t = get_symbol_max_ts(&conn, &task.db_sym)?;
        match max_t {
            // 已有数据: 从 MAX(ts) - 24h 起增量追平 (回看窗口修补未完结小时 K 线)
            Some(dt) => (dt - chrono::Duration::hours(24)).timestamp_millis(),
            None => {
                let d = days_override.unwrap_or(210);
                (now - chrono::Duration::days(d)).timestamp_millis()
            }
        }
    };

    let mut cur_start = start_ms;
    let mut total_inserted = 0;
    let chunk_ms = 1000 * 3600 * 1000;

    while cur_start < now_ms {
        let cur_end = (cur_start + chunk_ms).min(now_ms);
        let candles = fetch_candles_range(&client, &task.api_coin, cur_start, cur_end).await?;

        if candles.is_empty() {
            break;
        }

        let last_candle_t = candles.last().unwrap().t;

        {
            let mut conn = Connection::open(&db_path)?;
            let tx = conn.transaction()?;

            {
                // PRIMARY KEY (symbol, ts) + INSERT OR REPLACE => 绝对幂等, 不重复不断层
                let mut insert_stmt = tx.prepare_cached(
                    "INSERT OR REPLACE INTO ohlcv_1h (symbol, ts, open, high, low, close, volume)
                     VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
                )?;

                for c in &candles {
                    let dt = Utc.timestamp_millis_opt(c.t).single().unwrap_or(now);
                    let ts_str = dt.format("%Y-%m-%d %H:%M:%S").to_string();
                    let o: f64 = c.o.parse().unwrap_or(0.0);
                    let h: f64 = c.h.parse().unwrap_or(0.0);
                    let l: f64 = c.l.parse().unwrap_or(0.0);
                    let cl: f64 = c.c.parse().unwrap_or(0.0);
                    let v: f64 = c.v.parse().unwrap_or(0.0);

                    insert_stmt.execute(params![&task.db_sym, &ts_str, o, h, l, cl, v])?;
                }
            }

            {
                let summary_data = {
                    let mut summary_stmt = tx.prepare_cached(
                        "SELECT MIN(ts), MAX(ts), COUNT(*) FROM ohlcv_1h WHERE symbol = ?1",
                    )?;
                    let mut srows = summary_stmt.query([&task.db_sym])?;
                    if let Some(srow) = srows.next()? {
                        let first_t: Option<String> = srow.get(0)?;
                        let last_t: Option<String> = srow.get(1)?;
                        let cnt: i64 = srow.get(2)?;
                        Some((first_t, last_t, cnt))
                    } else {
                        None
                    }
                };

                if let Some((first_t, last_t, cnt)) = summary_data {
                    let base_sym = task.db_sym.replace("XYZ-", "").replace("USDT", "");
                    tx.execute(
                        "INSERT OR REPLACE INTO symbol_universe
                         (symbol, base_symbol, first_ts, last_ts, total_bars, active)
                         VALUES (?1, ?2, ?3, ?4, ?5, 1)",
                        params![&task.db_sym, &base_sym, first_t, last_t, cnt],
                    )?;
                }
            }

            tx.commit()?;
        }

        total_inserted += candles.len();

        if last_candle_t <= cur_start {
            break;
        }
        cur_start = last_candle_t + 3600 * 1000;
        tokio::time::sleep(Duration::from_millis(50)).await;
    }

    Ok((total_inserted, task.db_sym))
}

/// 执行一轮完整同步, 返回 (成功数, 失败数, 写入 K 线数)
async fn run_sync_round(
    client: &reqwest::Client,
    db_path: &PathBuf,
    tasks: Vec<SymbolTask>,
    days: Option<i64>,
    concurrency: usize,
    quiet: bool,
) -> Result<(usize, usize, usize)> {
    if !quiet {
        println!("{}", "=".repeat(95));
        println!("  [数据库]: {:?}", db_path);
        println!("  [同步标的数]: {}", tasks.len());
        println!("  [并发工作者]: {}", concurrency);
        println!("{}", "=".repeat(95));
    }

    let semaphore = Arc::new(Semaphore::new(concurrency));
    let mut handles = Vec::new();

    for task in tasks {
        let client_cloned = client.clone();
        let db_cloned = db_path.clone();
        let sem_cloned = semaphore.clone();
        handles.push(tokio::spawn(async move {
            sync_symbol(client_cloned, db_cloned, task, days, sem_cloned).await
        }));
    }

    let mut success = 0usize;
    let mut failed = 0usize;
    let mut total_bars = 0usize;

    for h in handles {
        match h.await {
            Ok(Ok((bars, sym))) => {
                success += 1;
                total_bars += bars;
                if !quiet {
                    println!("  [✓ 成功] {:<15} 增量入库 {:>5} 根 1H K线", sym, bars);
                }
            }
            Ok(Err(e)) => {
                failed += 1;
                eprintln!("  [✗ 失败] {}", e);
            }
            Err(e) => {
                failed += 1;
                eprintln!("  [✗ 任务崩溃] {:?}", e);
            }
        }
    }
    Ok((success, failed, total_bars))
}

/// 守护轮询的休眠终点: 3600 整数倍 → 对齐下一个整点后第 2 分钟; 否则固定间隔
#[allow(clippy::manual_is_multiple_of)]
fn next_round_delay(interval_secs: u64) -> Duration {
    if interval_secs % 3600 == 0 {
        let now = Utc::now();
        let secs_into_hour = (now.minute() as u64) * 60 + now.second() as u64;
        let anchor = WATCH_HOURLY_ALIGN_MIN as u64 * 60;
        let delta = if secs_into_hour >= anchor {
            3600 - secs_into_hour + anchor
        } else {
            anchor - secs_into_hour
        };
        Duration::from_secs(delta)
    } else {
        Duration::from_secs(interval_secs)
    }
}

#[allow(clippy::manual_is_multiple_of)]
async fn watch_loop(
    args: &Args,
    meta: Option<BTreeMap<String, String>>,
    interval_secs: u64,
) -> Result<()> {
    println!("{}", "=".repeat(95));
    println!(
        "  hl-sync 守护模式启动: 每 {}s 一轮增量追平{}",
        interval_secs,
        if interval_secs % 3600 == 0 {
            " (对齐整点后第 2 分钟)"
        } else {
            ""
        }
    );
    println!("  Ctrl+C 优雅退出");
    println!("{}", "=".repeat(95));

    let conn = Connection::open(&args.db_path)?;
    let tasks = build_symbol_plan(args, &conn, meta.as_ref())?;
    drop(conn);
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(15))
        .build()?;

    let mut round = 0u64;
    loop {
        round += 1;
        let round_start = std::time::Instant::now();
        let (success, failed, bars) = run_sync_round(
            &client,
            &args.db_path,
            tasks.clone(),
            args.days,
            args.concurrency,
            true,
        )
        .await?;

        let conn = Connection::open(&args.db_path)?;
        let (total, stale, worst) = freshness_summary(&conn)?;
        drop(conn);

        let worst_str = worst
            .iter()
            .map(|(s, h)| format!("{} {}h", s, h))
            .collect::<Vec<_>>()
            .join(", ");
        println!(
            "[round {:>3}] {} 成功 {}/失败 {} | 写入 {} 根 | 库内 {} 标的 (陈旧>36h: {}) | 最陈旧: {} | 耗时 {:.1}s",
            round,
            Utc::now().format("%Y-%m-%dT%H:%M:%SZ"),
            success,
            failed,
            bars,
            total,
            stale,
            worst_str,
            round_start.elapsed().as_secs_f64()
        );

        tokio::select! {
            _ = tokio::signal::ctrl_c() => {
                println!("[watch] 收到 Ctrl+C, 守护进程优雅退出");
                return Ok(());
            }
            _ = tokio::time::sleep(next_round_delay(interval_secs)) => {}
        }
    }
}

#[tokio::main]
async fn main() -> Result<()> {
    let args = Args::parse();
    validate_endpoint(HL_INFO_URL)?;

    if let Some(parent) = args.db_path.parent() {
        std::fs::create_dir_all(parent).ok();
    }
    {
        let conn = Connection::open(&args.db_path)
            .context(format!("打开数据库失败: {:?}", args.db_path))?;
        init_db(&conn)?;

        if args.check {
            run_check(&conn)?;
            return Ok(());
        }
    }

    let meta = match &args.from_meta {
        Some(path) => {
            let map = load_meta_map(path)?;
            println!(
                "[元数据] {:?}: 在市标的 {} 只 (is_delisted=false)",
                path,
                map.len()
            );
            Some(map)
        }
        None => None,
    };

    if let Some(interval_secs) = args.watch {
        return watch_loop(&args, meta, interval_secs).await;
    }

    let conn = Connection::open(&args.db_path)?;
    let tasks = build_symbol_plan(&args, &conn, meta.as_ref())?;
    drop(conn);

    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(15))
        .build()?;

    let start_instant = std::time::Instant::now();
    let (success, failed, total_bars) = run_sync_round(
        &client,
        &args.db_path,
        tasks,
        args.days,
        args.concurrency,
        false,
    )
    .await?;

    let elapsed = start_instant.elapsed();
    println!("{}", "=".repeat(95));
    println!(
        "  🎉 同步完成! 成功: {} / 失败: {} | 累计写入 {} 根 K 线 | 总耗时: {:.2}s",
        success,
        failed,
        total_bars,
        elapsed.as_secs_f64()
    );
    println!("{}", "=".repeat(95));

    let conn_after = Connection::open(&args.db_path)?;
    run_check(&conn_after)?;

    Ok(())
}
