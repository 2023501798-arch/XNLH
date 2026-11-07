#![allow(
    clippy::too_many_arguments,
    clippy::type_complexity,
    clippy::while_let_on_iterator,
    clippy::manual_clamp,
    clippy::collapsible_match,
    clippy::double_ended_iterator_last,
    clippy::print_literal,
    clippy::needless_borrows_for_generic_args,
    clippy::doc_lazy_continuation,
    clippy::int_plus_one
)]

use anyhow::{Context, Result};
use chrono::{DateTime, NaiveDate, NaiveDateTime, Utc};
use clap::{Parser, Subcommand};
use rusqlite::{params, Connection, OptionalExtension};
use std::collections::{HashMap, HashSet};
use std::path::PathBuf;

mod breadth;
mod heartbeat;
mod preflight;
mod reconcile;
mod refresh;
mod signals;

#[derive(Parser, Debug)]
#[command(
    name = "xnlh-ops",
    about = "XNLH — 纯 Rust 生产运维、门禁与系统体检工具"
)]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand, Debug)]
enum Commands {
    /// 判定大盘面包度门禁 (Breadth Gate: 与 check_breadth.py 逐比特同源)
    Breadth {
        /// 检查日期 (YYYY-MM-DD, 默认最新 bar 日期)
        #[arg(long)]
        date: Option<String>,

        /// 判定后原子写入 trading_log.db shadow_state (FAIL 不写 = fail-closed)
        #[arg(long)]
        write: bool,

        /// 判定前增量拉新全宇宙 1H K 线 (P1-2 实装)
        #[arg(long)]
        refresh: bool,

        /// 排除波动率后百分比 (默认 0.30, 0=不排除)
        #[arg(long, default_value_t = breadth::EXCLUDE_LOW_VOL_PCT)]
        exclude_low_vol: f64,

        /// 包含纯 Crypto 标的 (默认排除)
        #[arg(long)]
        include_crypto: bool,

        /// 不做 HL HIP-2 宇宙对齐 (单测/合成宇宙路径)
        #[arg(long)]
        no_align_universe: bool,

        /// 打印历史全部触发/恢复周期 (验证用)
        #[arg(long)]
        history: bool,

        /// 导出全序列 TSV: 日期/B/n_elig/7日高点 (对账工具用)
        #[arg(long)]
        dump_series: bool,

        /// hl_meta.json 路径 (默认自动探测)
        #[arg(long)]
        hl_meta: Option<PathBuf>,

        /// 以 JSON 输出判定结果 (对账工具用)
        #[arg(long)]
        json: bool,

        /// alpha_os 数据库路径 (可选, 默认自动探测)
        #[arg(long)]
        db_alpha: Option<PathBuf>,

        /// trading_log 数据库路径 (可选, 默认自动探测)
        #[arg(long)]
        db_trading: Option<PathBuf>,
    },

    /// 实盘引擎存活与数据新鲜度心跳巡检
    Heartbeat {
        /// 连续故障判定阈值
        #[arg(long, default_value_t = 3)]
        fail_threshold: u32,

        /// 数据路径 (可选, 默认自动探测)
        #[arg(long)]
        data_dir: Option<PathBuf>,
    },

    /// 实盘最近交易与已平仓盈亏对账
    Reconcile {
        /// 打印最近 N 笔交易
        #[arg(long, default_value_t = 20)]
        limit: usize,

        /// trading_log.db 路径
        #[arg(long)]
        db_trading: Option<PathBuf>,
    },

    /// 列出交易所上的全部挂单; 加 --execute 才真撤 (紧急清场用)
    CancelAll {
        /// 真的撤单 (不带则只列不撤)
        #[arg(long)]
        execute: bool,
    },
    /// 全面体检: 交易所实况 vs 引擎状态交叉比对 (只读, 不修改任何东西)
    Doctor {
        /// 有问题时以非零退出码结束 (供 cron/监控使用)
        #[arg(long)]
        strict: bool,

        /// trading_log.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db_trading: Option<PathBuf>,
    },
    /// 生成当日交易报告 (成交/盈亏/持仓/权益/风控), 加 --push 发 Telegram
    Report {
        /// 报告日期 (YYYY-MM-DD, 默认今天 UTC)
        #[arg(long)]
        date: Option<String>,

        /// 推送到 Telegram
        #[arg(long)]
        push: bool,

        /// trading_log.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db_trading: Option<PathBuf>,
    },
    /// 从标准输入读一条消息发到 Telegram。Python 的告警都走这里
    Notify,
    /// 拉取交易所成交回报, 与 DB trades 表对账 (找漏记的平仓)
    Fills {
        /// 回溯天数
        #[arg(long, default_value_t = 7)]
        since_days: i64,

        /// 与 DB 记录的时间匹配容差 (秒)
        #[arg(long, default_value_t = 120)]
        tolerance: i64,

        /// trading_log.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db_trading: Option<PathBuf>,
    },

    /// 信号健康观测: 频次/日桶去重/方向分布/静默与单边检测 (T-OBS-1/2)
    Signals {
        /// 观测窗口天数
        #[arg(long, default_value_t = 7)]
        days: i64,

        /// Telegram 推送观测报告
        #[arg(long)]
        push: bool,

        /// 以 JSON 输出 (对账/自动化用)
        #[arg(long)]
        json: bool,

        /// trading_log.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db_trading: Option<PathBuf>,
    },

    /// 盘前自检门禁 (T-OBS-4): 时钟/磁盘/服务/引擎活性/日志/门禁/信号链路/账户可达。
    /// 任一红 → 退出码 1; `--push` 时推 Telegram。开盘前跑 (建议 00:45 与 12:45 UTC)。
    Preflight {
        /// Telegram 推送自检报告
        #[arg(long)]
        push: bool,
    },

    /// 主网空放冒烟 (T-OBS-5): 远端 post-only 限价单 + 远端触发单, 挂后立即撤销 ——
    /// 用与引擎完全相同的 HlClient 路径证明下单/SL 挂单链路可用 (零成交风险)。
    SmokeOrder {
        /// 标的 (建议取现役池内 xyz-dex 标的, 如 SNDK)
        #[arg(long, default_value = "SNDK")]
        symbol: String,

        /// 真正下单 (不带则只打印计划)
        #[arg(long)]
        execute: bool,
    },
    /// Phase 1: 增量拉新选股用的 K 线库 (hyperliquid_1h.db)。
    /// 复用 refresh 模块的 candleSnapshot 拉取与增量写入逻辑
    /// (与 Python quant/universe/data_refresh.py 同数据源同口径)。
    Refresh {
        /// hyperliquid_1h.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db: Option<PathBuf>,

        /// hl_meta.json 路径 (可选, 默认自动探测)
        #[arg(long)]
        hl_meta: Option<PathBuf>,
    },
}

// ==========================================
// 辅助函数: 数据库路径探测
// (与 quant/config/paths.py 同源: XNLH_DATA_DIR > 根级 data/ > quant/data/ —
//  T-69 教训: quant/data 是部署残副本, 根级 data/ 才是主库, 顺序不可颠倒)
// ==========================================
fn has_valid_db(dir: &std::path::Path) -> bool {
    let Ok(entries) = dir.read_dir() else {
        return false;
    };
    entries.filter_map(|e| e.ok()).any(|e| {
        let p = e.path();
        p.extension().map(|x| x == "db").unwrap_or(false)
            && p.is_file()
            && p.metadata().map(|m| m.len() > 1024).unwrap_or(false)
    })
}

// A selected directory is a contract even before a writer initializes it.
// Missing paths are valid selections; invalid paths must not trigger discovery.
fn validate_selected_dir(path: PathBuf, source: &str) -> Result<PathBuf> {
    if path.as_os_str().to_string_lossy().trim().is_empty()
        || path.as_os_str().as_encoded_bytes().contains(&0)
    {
        anyhow::bail!("{} 必须为非空且不含 NUL 的目录路径", source);
    }
    let path = if path.is_absolute() {
        path
    } else {
        std::env::current_dir()
            .context("无法获取当前目录")?
            .join(path)
    };
    match std::fs::metadata(&path) {
        Ok(meta) if !meta.is_dir() => anyhow::bail!("{} 不是目录: {}", source, path.display()),
        Ok(_) => {}
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
        Err(e) => {
            return Err(e).with_context(|| format!("无法检查 {}: {}", source, path.display()))
        }
    }
    Ok(path)
}

fn configured_data_dir() -> Result<Option<PathBuf>> {
    std::env::var_os("XNLH_DATA_DIR")
        .map(|value| validate_selected_dir(PathBuf::from(value), "XNLH_DATA_DIR"))
        .transpose()
}

fn detect_data_dir() -> Result<PathBuf> {
    if let Some(path) = configured_data_dir()? {
        return Ok(path);
    }
    if has_valid_db(std::path::Path::new("data")) {
        return Ok(PathBuf::from("data"));
    }
    if has_valid_db(std::path::Path::new("quant/data")) {
        return Ok(PathBuf::from("quant/data"));
    }
    Ok(PathBuf::from("data"))
}

fn get_db_path(name: &str, override_path: Option<PathBuf>) -> Result<PathBuf> {
    if let Some(path) = override_path {
        if path.as_os_str().to_string_lossy().trim().is_empty()
            || path.as_os_str().as_encoded_bytes().contains(&0)
        {
            anyhow::bail!("{} 的显式数据库路径无效", name);
        }
        return Ok(path);
    }
    Ok(detect_data_dir()?.join(name))
}

// ==========================================
// 子模块 1: 面包度门禁 (Breadth Gate)
// ==========================================

async fn run_breadth(args: &BreadthArgs) -> Result<()> {
    let alpha_db_path = get_db_path("alpha_os.db", args.db_alpha.clone())?;
    let trading_db_path = get_db_path("trading_log.db", args.db_trading.clone())?;

    let mut refresh_error = None;
    if args.refresh {
        println!("================================================================");
        println!("  --refresh 增量拉新全宇宙 alpha_os 数据 (HL candleSnapshot)");
        println!("================================================================");
        match refresh::refresh_alpha_os(&alpha_db_path, args.hl_meta.as_deref(), true).await {
            Ok((n_new, failed, attempted)) => {
                println!(
                    "  [REFRESH] alpha_os 新增 {} 根 K 线, 失败标的: {}/{}",
                    n_new,
                    failed.len(),
                    attempted
                );
                refresh_error = breadth::refresh_problem(attempted, failed.len());
            }
            Err(e) => {
                println!("  [WARN] refresh_alpha_os 异常: {}", e);
                refresh_error = Some(format!("全宇宙刷新异常: {e}"));
            }
        }
    }

    let day = match &args.date {
        Some(s) => Some(
            NaiveDate::parse_from_str(s, "%Y-%m-%d")
                .with_context(|| format!("非法 --date 格式 (需 YYYY-MM-DD): {}", s))?,
        ),
        None => None,
    };
    let opts = breadth::JudgeOptions {
        day,
        exclude_low_vol_pct: args.exclude_low_vol,
        exclude_crypto: !args.include_crypto,
        align_universe: !args.no_align_universe,
        hl_meta_path: args.hl_meta.clone(),
    };

    if args.dump_series {
        let series = breadth::breadth_series(&alpha_db_path, &opts)?;
        println!("date\tb\tn_elig\tref_7d");
        for (d, b, n, r) in series {
            println!(
                "{}\t{:.4}\t{}\t{}",
                d.format("%Y-%m-%d"),
                b,
                n,
                r.map(|x| format!("{:.4}", x))
                    .unwrap_or_else(|| "NA".into())
            );
        }
        return Ok(());
    }

    if args.history {
        let cycles = breadth::breadth_history(&alpha_db_path, &opts)?;
        println!("================================================================");
        println!("  面包度门禁历史周期 (触发 → 恢复)");
        println!("================================================================");
        if cycles.is_empty() {
            println!("  历史无触发");
        }
        for c in &cycles {
            let below = c.below_30.as_deref().unwrap_or("未跌破30%");
            let resume = c.resume.as_deref().unwrap_or("— (持续中)");
            println!(
                "  触发 {}  |  跌破30%: {}  |  恢复开仓: {}  |  周期最低 B={:.0}%",
                c.trigger,
                below,
                resume,
                c.min_b * 100.0
            );
        }
        println!("================================================================");
        return Ok(());
    }

    let res = breadth::judge_breadth(&alpha_db_path, &opts)?;

    if args.json {
        println!("{}", serde_json::to_string_pretty(&res)?);
        return Ok(());
    }

    println!("================================================================");
    println!("  [xnlh-ops breadth] 面包度见顶拐点门禁 (与 check_breadth.py 同源)");
    println!("================================================================");

    if let Some(reason) = breadth::not_judged_reason(refresh_error, &res) {
        println!("  [FAIL] 面包度不可判: {reason} — 不写库 (fail-closed, 保留现有状态)");
        if args.write {
            heartbeat::load_dotenv();
            let msg = breadth::format_gate_not_updated_message(&reason);
            if !heartbeat::send_telegram(&reqwest::Client::new(), &msg).await {
                eprintln!("  [WARN] Telegram 门禁未更新通知发送失败或未配置");
            }
            anyhow::bail!("breadth gate not updated: {reason}");
        }
        return Ok(());
    }

    let day = res.day.as_deref().unwrap_or("?");
    let b_now = res.b_now.unwrap_or(0.0);
    let b_ref = res.b_ref_7d.unwrap_or(0.0);
    let drop = res.drop_pp.unwrap_or(0.0);

    println!(
        "  数据截止: {} | 检查日: {} | 合格标的: {} 只",
        res.asof.as_deref().unwrap_or("?"),
        day,
        res.n_elig
    );
    println!(
        "  B_now = {:.0}%   (7 日内高点 {:.0}%, 回撤 {:+.0}pp)",
        b_now * 100.0,
        b_ref * 100.0,
        drop
    );
    println!(
        "  条件①  B_now >= 45%        : {}",
        if b_now >= breadth::B_TREND {
            '✓'
        } else {
            '✗'
        }
    );
    println!(
        "  条件②  7日内回撤 <= -10pp  : {}",
        if drop <= -10.0 { '✓' } else { '✗' }
    );
    println!(
        "  条件③  B_now <= 55% (depth): {}",
        if b_now <= breadth::B_DEEP {
            '✓'
        } else {
            '✗'
        }
    );
    println!("  当日新触发: {}", res.new_trigger);
    println!("-");
    println!(
        "  门禁状态: 【{}】 ({})",
        res.state,
        if res.state == "ON" {
            "拦截开仓"
        } else {
            "正常放行"
        }
    );

    if let Some(c) = &res.cycle {
        println!(
            "    活跃周期: 自 {} 触发, 周期最低 B={:.0}%",
            c.trigger,
            c.min_b * 100.0
        );
        if let Some(b) = &c.below_30 {
            println!("      首次跌破 30%: {}", b);
        }
        if let Some(r) = &c.resume {
            println!("      恢复开仓日:   {}", r);
        }
        if res.needs_human {
            println!("      ⚠ 活跃已超 7 天无恢复 — 需人工重判 (门禁只保一次)");
        }
    }

    if args.write {
        println!("\n  正在将状态落库至 {} ...", trading_db_path.display());
        let trading_conn = Connection::open(&trading_db_path).with_context(|| {
            format!("打开 trading_log 数据库失败: {}", trading_db_path.display())
        })?;
        // T-DB-01: rusqlite 默认 busy_timeout=0, 遇锁立即 SQLITE_BUSY 而非等待。
        // `breadth --write` 会与 xnlh-real 的整点写/equity 落库争同一库。
        // 3 秒足够覆盖 WAL 下的常规写冲突。
        trading_conn.busy_timeout(std::time::Duration::from_millis(3000))?;
        trading_conn.execute(
            "CREATE TABLE IF NOT EXISTS shadow_state (
                key TEXT PRIMARY KEY,
                value TEXT
            )",
            [],
        )?;

        // T-OPS-24: 检查状态翻转 (在写入覆盖前读取旧状态, 首次无历史状态不误报)
        let prev_val: Option<String> = trading_conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'breadth_gate_state'",
                [],
                |r| r.get(0),
            )
            .optional()
            .unwrap_or(None);

        let prev_state = prev_val.and_then(|val| {
            serde_json::from_str::<serde_json::Value>(&val)
                .ok()
                .and_then(|v| {
                    v.get("state")
                        .and_then(|s| s.as_str())
                        .map(ToString::to_string)
                })
        });

        let json_val = serde_json::to_string(&res)?;
        trading_conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES (?1, ?2)
             ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            params!["breadth_gate_state", json_val],
        )?;

        println!("  [OK] 已写入 shadow_state 键 'breadth_gate_state' (引擎下周期生效)");

        if breadth::should_alert_breadth_flip(prev_state.as_deref(), &res.state) {
            let prev = prev_state.as_deref().unwrap_or("UNKNOWN");
            println!(
                "  🔔 检测到门禁状态翻转: {} -> {}，正在推送 Telegram 通知...",
                prev, res.state
            );
            heartbeat::load_dotenv();
            let client = reqwest::Client::new();
            let msg = breadth::format_breadth_flip_message(prev, &res);
            if heartbeat::send_telegram(&client, &msg).await {
                println!("  [OK] Telegram 翻转通知已送达");
            } else {
                eprintln!("  [WARN] Telegram 翻转通知发送失败或未配置 (已落库)");
            }
        }
    }

    Ok(())
}

/// Breadth 子命令参数 (独立结构体, 便于 run_breadth 借用)
#[derive(Debug, Default)]
struct BreadthArgs {
    date: Option<String>,
    write: bool,
    refresh: bool,
    exclude_low_vol: f64,
    include_crypto: bool,
    no_align_universe: bool,
    history: bool,
    dump_series: bool,
    hl_meta: Option<PathBuf>,
    json: bool,
    db_alpha: Option<PathBuf>,
    db_trading: Option<PathBuf>,
}

// ==========================================
// 子模块 2: 实盘心跳 (Heartbeat) — 与 heartbeat_real.py 同源
// ==========================================
async fn run_heartbeat(fail_threshold: u32, data_dir_opt: Option<PathBuf>) -> Result<()> {
    heartbeat::run_heartbeat(fail_threshold, data_dir_opt).await
}

// ==========================================
// 子模块 3: 对账清单 (Reconcile) — 与 compare_trades.py / reconcile 同源
// ==========================================
/// 列出 / 撤掉交易所上全部 DEX 的挂单。需要 HL 凭证环境变量 (与 xnlh-real 同源)。
async fn run_cancel_all(execute: bool) -> Result<()> {
    // 2026-09-21: 补 dotenv 自加载 —— 紧急清场工具此前依赖外部已导出的环境变量,
    // 手工直跑报 "HL_AGENT_PRIVATE_KEY environment variable is required" 直接失效。
    heartbeat::load_dotenv();
    let client = hl_client::HlClient::from_env().await?;
    let orders = client.get_open_orders().await?;
    if orders.is_empty() {
        println!("[CancelAll] 交易所上无挂单");
        return Ok(());
    }
    println!("[CancelAll] 当前挂单 {} 笔:", orders.len());
    for o in &orders {
        println!(
            "  {:<8} oid={:<14} side={} px={:<10} sz={:<8} trigger={} cond={:<20} cloid={}",
            o.symbol.as_str(),
            o.oid,
            o.side,
            o.limit_px.as_f64(),
            o.quantity.as_f64(),
            o.is_trigger,
            o.trigger_condition.as_deref().unwrap_or("-"),
            o.cloid.as_deref().unwrap_or("(none)")
        );
    }
    if !execute {
        println!("[CancelAll] 只读模式 — 加 --execute 才真撤");
        return Ok(());
    }
    let (ok, failed) = client.cancel_all_orders().await?;
    println!("[CancelAll] 撤单完成: 成功 {} 失败 {}", ok, failed);
    if failed > 0 {
        anyhow::bail!("{} 笔撤单失败", failed);
    }
    Ok(())
}

/// Telegram 用 HTML 模式, 必须转义否则尖括号/& 会被当作标签导致发送失败
fn escape_html(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
}

fn report_shadow_value(conn: &Connection, key: &str) -> Result<String> {
    conn.query_row("SELECT value FROM shadow_state WHERE key=?1", [key], |r| {
        r.get(0)
    })
    .with_context(|| format!("日报必需字段 {} 缺失或不可读", key))
}

fn report_shadow_number(conn: &Connection, key: &str) -> Result<f64> {
    let raw = report_shadow_value(conn, key)?;
    let value: f64 = raw
        .parse()
        .with_context(|| format!("日报字段 {} 不是有效数值", key))?;
    if !value.is_finite() {
        anyhow::bail!("日报字段 {} 不是有限数值", key);
    }
    Ok(value)
}

enum ReportPositions {
    Unknown(String),
    Flat,
    Held(Vec<String>),
}

impl ReportPositions {
    fn render(&self) -> String {
        match self {
            Self::Unknown(reason) => format!("持仓: 未知 ({})", reason),
            Self::Flat => "持仓: 空仓".to_owned(),
            Self::Held(lines) => format!("持仓 {} 个:\n{}", lines.len(), lines.join("\n")),
        }
    }
}

fn report_positions(conn: &Connection, now: DateTime<Utc>) -> Result<ReportPositions> {
    let latest: Option<String> = conn
        .query_row("SELECT MAX(ts) FROM position_snapshots", [], |row| {
            row.get(0)
        })
        .context("日报读取持仓快照失败")?;
    let Some(ts) = latest else {
        return Ok(ReportPositions::Unknown("没有快照记录".to_owned()));
    };
    // A date-only value must not acquire invented midnight precision.
    // Position snapshots have one canonical, second-resolution UTC format.
    let parsed = NaiveDateTime::parse_from_str(&ts, "%Y-%m-%d %H:%M:%S")
        .ok()
        .filter(|value| value.format("%Y-%m-%d %H:%M:%S").to_string() == ts);
    let Some(at) = parsed.map(|value| value.and_utc()) else {
        return Ok(ReportPositions::Unknown("快照时间格式无效".to_owned()));
    };
    if at > now {
        return Ok(ReportPositions::Unknown("快照时间来自未来".to_owned()));
    }
    if now.signed_duration_since(at) >= chrono::Duration::minutes(5) {
        return Ok(ReportPositions::Unknown("最新快照已过期".to_owned()));
    }
    let mut stmt = conn
        .prepare("SELECT symbol, size, entry_price, mark_price FROM position_snapshots WHERE ts=?1")
        .context("日报准备持仓快照读取失败")?;
    let rows = stmt.query_map([ts], |r| {
        Ok((
            r.get::<_, String>(0)?,
            r.get::<_, f64>(1)?,
            r.get::<_, f64>(2)?,
            r.get::<_, f64>(3)?,
        ))
    })?;
    let mut lines = Vec::new();
    let mut flat_count = 0;
    let mut zero_count = 0;
    let mut seen = HashSet::new();
    for row in rows {
        let (symbol, size, entry, mark) = row.context("日报持仓行损坏")?;
        if symbol.trim().is_empty() || !size.is_finite() || !entry.is_finite() || !mark.is_finite()
        {
            anyhow::bail!("日报持仓 {} 含无效标的或非有限数值", symbol);
        }
        if !seen.insert(symbol.clone()) {
            anyhow::bail!("日报同一批次持仓标的重复: {}", symbol);
        }
        if symbol == "__FLAT__" {
            if size != 0.0 {
                anyhow::bail!("日报__FLAT__快照数量不为0");
            }
            flat_count += 1;
            continue;
        }
        if size.abs() <= 1e-8 {
            zero_count += 1;
            continue;
        }
        if entry <= 0.0 || mark <= 0.0 {
            anyhow::bail!("日报持仓 {} 的价格无效", symbol);
        }
        let pnl_pct = size.signum() * (mark / entry - 1.0) * 100.0;
        if !pnl_pct.is_finite() {
            anyhow::bail!("日报持仓 {} 的价格比例无效", symbol);
        }
        lines.push(format!(
            "  {} {:<6} 开{} 现{} {:+.2}%",
            if size > 0.0 { "多" } else { "空" },
            symbol,
            entry,
            mark,
            pnl_pct
        ));
    }
    if flat_count > 0 {
        if !lines.is_empty() || zero_count > 0 {
            anyhow::bail!("日报持仓快照同时包含__FLAT__和其他持仓记录");
        }
        return Ok(ReportPositions::Flat);
    }
    if zero_count > 0 || lines.is_empty() {
        return Ok(ReportPositions::Unknown(
            "缺少有效持仓或__FLAT__标记".to_owned(),
        ));
    }
    Ok(ReportPositions::Held(lines))
}

/// 当日交易报告 — 让每天的交易情况主动找你, 而不是你自己去查库
async fn run_report(
    date_opt: Option<String>,
    push: bool,
    db_trading_opt: Option<PathBuf>,
) -> Result<()> {
    heartbeat::load_dotenv();
    let day = date_opt.unwrap_or_else(|| chrono::Utc::now().format("%Y-%m-%d").to_string());
    let db_path = get_db_path("trading_log.db", db_trading_opt)?;
    let db_conn = Connection::open_with_flags(&db_path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
        .with_context(|| format!("无法只读打开日报数据库: {}", db_path.display()))?;

    // All report facts belong to one read snapshot; release it before output
    // or an optional notification so a network wait never holds the snapshot.
    let conn = db_conn
        .unchecked_transaction()
        .context("无法建立日报只读快照")?;

    // A successful empty query is different from a failed/malformed query.
    let (n, sum_pnl, wins, bad_pnl): (i64, f64, i64, i64) = conn.query_row(
        "SELECT COUNT(*), COALESCE(SUM(pnl),0), COALESCE(SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END),0), \
         COALESCE(SUM(CASE WHEN typeof(pnl) IN ('integer','real') THEN 0 ELSE 1 END),0) \
         FROM trades WHERE substr(ts,1,10)=?1",
        [&day], |r| Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?)),
    ).with_context(|| format!("日报读取成交失败: {}",db_path.display()))?;
    if bad_pnl > 0 || !sum_pnl.is_finite() {
        anyhow::bail!("日报成交盈亏包含无效数值");
    }
    let capital = report_shadow_number(&conn, "capital")?;
    let day_start = report_shadow_number(&conn, "day_start_equity")?;
    let peak = report_shadow_number(&conn, "peak_equity")?;
    let stopped = match report_shadow_value(&conn, "kill_switch_stopped")?.as_str() {
        "0" => false,
        "1" => true,
        other => anyhow::bail!("日报熔断状态无效: {}", other),
    };
    let reason = if stopped {
        report_shadow_value(&conn, "kill_switch_reason")?
    } else {
        String::new()
    };
    let positions = report_positions(&conn, Utc::now())
        .with_context(|| format!("日报持仓证据无效: {}", db_path.display()))?;
    conn.commit().context("无法结束日报只读快照")?;
    let percent = |delta: f64, base: f64| {
        let value = delta / base * 100.0;
        if base > 0.0 && value.is_finite() {
            format!("{:+.2}%", value)
        } else {
            "未知(基准不可用)".to_owned()
        }
    };
    let day_change = percent(capital - day_start, day_start);
    let drawdown = percent(peak - capital, peak);
    let win_rate = if n > 0 {
        wins as f64 / n as f64 * 100.0
    } else {
        0.0
    };
    let equity_line = format!(
        "权益 {:.2} (当日 {} / 回撤 {})",
        capital, day_change, drawdown
    );
    let position_text = positions.render();
    println!("[Report] {} 交易日", day);
    println!(
        "  成交 {} 笔  胜率 {:.0}%  已实现 {:+.4}",
        n, win_rate, sum_pnl
    );
    println!("  {}", equity_line);
    if stopped {
        println!("  熔断中: {}", reason);
    } else {
        println!("  风控: 正常");
    }
    println!("  {}", position_text);

    if push {
        let mut msg = format!(
            "\u{1F4C8} <b>交易日报 {}</b>（UTC 日）\n成交 {} 笔 · 胜率 {:.0}% · 已实现 {:+.2} USDC\n{}\n风控: {}\n北京时间 {}",
            day,
            n,
            win_rate,
            sum_pnl,
            equity_line,
            if stopped {
                format!("熔断中 ({})", reason)
            } else {
                "正常".to_string()
            },
            (chrono::Utc::now() + chrono::Duration::hours(8)).format("%m-%d %H:%M")
        );
        msg.push('\n');
        msg.push_str(&escape_html(&position_text));
        let http = reqwest::Client::new();
        heartbeat::send_telegram(&http, &msg).await;
    }
    Ok(())
}

const AGENT_EXPIRY_WARN_DAYS: i64 = 30;

/// Reduce-only trigger on the closing side, covering the whole position.
fn order_protects_position(
    order: &hl_client::HlOpenOrder,
    position: &hl_client::HlPosition,
) -> bool {
    order.symbol == position.symbol
        && order.is_protective_trigger()
        && order.side == if position.size > 0.0 { "A" } else { "B" }
        && order.quantity.as_f64() + 1e-8 >= position.size.abs()
}

/// 只读体检: 交易所实况与引擎状态交叉比对。返回问题数 (0 = 全部正常)。
/// heartbeat 只看本地 DB 新鲜度, 本命令补上"两边是否一致"这个真正的风险面。
async fn run_doctor(db_trading_opt: Option<PathBuf>) -> Result<usize> {
    heartbeat::load_dotenv();
    let db_path = get_db_path("trading_log.db", db_trading_opt)?;
    let mut issues: Vec<String> = Vec::new();
    macro_rules! ok {
        ($($arg:tt)*) => { println!("  [OK]   {}", format!($($arg)*)); };
    }
    macro_rules! warn {
        ($($arg:tt)*) => {{
            let s = format!($($arg)*);
            issues.push(s.clone());
            println!("  [WARN] {}", s);
        }};
    }

    let client = hl_client::HlClient::from_env().await?;
    let positions = client.get_positions().await?;
    let orders = client.get_open_orders().await?;

    let conn = Connection::open_with_flags(&db_path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let keys_with = |prefix: &str| -> HashSet<String> {
        let mut out = HashSet::new();
        if let Ok(mut st) = conn.prepare("SELECT key FROM shadow_state WHERE key LIKE ?1") {
            let pat = format!("{}%", prefix);
            if let Ok(rows) = st.query_map([pat], |r| r.get::<_, String>(0)) {
                for k in rows.flatten() {
                    out.insert(k[prefix.len()..].to_string());
                }
            }
        }
        out
    };
    let entry_keys = keys_with("entry_time_");
    let sl_keys = keys_with("sl_cloid_");
    // SL 归属凭据: 本地 sl_cloid_{sym} 的实际值 —— 与交易所挂单的 cloid 精确对账
    let sl_cloids: HashMap<String, String> = {
        let mut out = HashMap::new();
        if let Ok(mut st) =
            conn.prepare("SELECT key, value FROM shadow_state WHERE key LIKE 'sl_cloid_%'")
        {
            if let Ok(rows) =
                st.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))
            {
                for (k, v) in rows.flatten() {
                    out.insert(k["sl_cloid_".len()..].to_string(), v);
                }
            }
        }
        out
    };
    let live: HashSet<&str> = positions.iter().map(|p| p.symbol.as_str()).collect();

    let mut problems = 0usize;

    println!("[Doctor] ==== 1. 持仓跟踪 ({} 个) ====", positions.len());
    // 部分 DEX 查询失败时持仓视图不完整, 后续所有"OK"都不可信 — 必须先声明
    if client.positions_degraded() {
        warn!("持仓视图不完整 — 有 DEX 查询失败, 下列检查结果不可信");
        problems += 1;
    }
    for p in &positions {
        let sym = p.symbol.as_str();
        if entry_keys.contains(sym) {
            ok!("{:<8} 引擎在跟踪", sym);
        } else {
            warn!("{:<8} 引擎未跟踪 — 出场/保本/记账全部失效", sym);
            problems += 1;
        }
    }
    for sym in &entry_keys {
        if !live.contains(sym.as_str()) {
            warn!("{:<8} 引擎仍在跟踪但交易所已无仓", sym);
            problems += 1;
        }
    }
    if positions.is_empty() && entry_keys.is_empty() {
        ok!("空仓, 无跟踪键");
    }

    println!("\n[Doctor] ==== 2. 止损保护 ====");
    for p in &positions {
        let sym = p.symbol.as_str();
        // 归属判据: 优先用本地 sl_cloid 与交易所挂单 cloid 精确匹配;
        // 本地无键时退回"保护单"谓词 (触发 + reduce-only)。
        // (旧判据 `tpsl == Some("sl")` 恒假 —— HL 响应无该字段, 此处曾对全部持仓误报裸奔)
        let armed = orders.iter().any(|o| {
            order_protects_position(o, p)
                && sl_cloids
                    .get(sym)
                    .is_none_or(|c| o.cloid.as_deref() == Some(c.as_str()))
        });
        if armed {
            ok!("{:<8} 交易所有 SL 挂单", sym);
        } else {
            warn!(
                "{:<8} 交易所无 SL 挂单 (本地键:{}) — 引擎挂掉则裸奔",
                sym,
                if sl_keys.contains(sym) { "有" } else { "无" }
            );
            problems += 1;
        }
    }
    if positions.is_empty() {
        ok!("空仓, 无需保护");
    }

    println!("\n[Doctor] ==== 3. 孤儿止损单 ====");
    let mut found = 0;
    for o in &orders {
        // 保护单谓词 (触发 + reduce-only); 旧判据 tpsl=="sl" 恒假 → 孤儿检测曾整体失效
        if o.is_protective_trigger() && !live.contains(o.symbol.as_str()) {
            warn!(
                "{:<8} 有 SL 挂单 (oid {}) 但无持仓",
                o.symbol.as_str(),
                o.oid
            );
            found += 1;
        }
    }
    if found == 0 {
        ok!("无孤儿止损单");
    } else {
        problems += found;
    }

    println!("\n[Doctor] ==== 4. 状态键残留 ====");
    found = 0;
    for sym in &sl_keys {
        if !live.contains(sym.as_str()) {
            warn!("{:<8} 有 sl_cloid 键但无持仓", sym);
            found += 1;
        }
    }
    if found == 0 {
        ok!("无残留键");
    } else {
        problems += found;
    }

    println!("\n[Doctor] ==== 5. 风控与数据新鲜度 ====");
    let stopped: String = conn
        .query_row(
            "SELECT COALESCE(value,'0') FROM shadow_state WHERE key='kill_switch_stopped'",
            [],
            |r| r.get(0),
        )
        .unwrap_or_else(|_| "0".to_string());
    if stopped == "1" {
        let reason: String = conn
            .query_row(
                "SELECT COALESCE(value,'') FROM shadow_state WHERE key='kill_switch_reason'",
                [],
                |r| r.get(0),
            )
            .unwrap_or_default();
        warn!("熔断中: {}", reason);
        problems += 1;
    } else {
        ok!("未熔断");
    }

    // 持仓快照: 引擎每周期写 (空仓也写 __FLAT__), 30 秒节流 —— 比 equity 更敏感的停摆指标
    let last_snap: Option<String> = conn
        .query_row("SELECT MAX(ts) FROM position_snapshots", [], |r| r.get(0))
        .optional()?;
    match last_snap {
        Some(ts) => match parse_ts_ms(&ts) {
            Some(ms) => {
                let age_min = (chrono::Utc::now().timestamp_millis() - ms) as f64 / 60000.0;
                if age_min > 3.0 {
                    warn!("持仓快照已 {} 分钟未更新 (引擎可能停摆)", age_min as i64);
                    problems += 1;
                } else {
                    ok!("持仓快照 {} 分钟前更新", age_min as i64);
                }
            }
            None => {
                warn!("持仓快照时间戳无法解析: {}", ts);
                problems += 1;
            }
        },
        None => {
            warn!("position_snapshots 无数据 (引擎从未写入过)");
            problems += 1;
        }
    }

    let last_eq: Option<String> = conn
        .query_row("SELECT MAX(ts) FROM equity", [], |r| r.get(0))
        .optional()?;
    match last_eq {
        Some(ts) => match parse_ts_ms(&ts) {
            Some(ms) => {
                let age_min = (chrono::Utc::now().timestamp_millis() - ms) as f64 / 60000.0;
                if age_min > 10.0 {
                    warn!("equity 已 {} 分钟未更新 (引擎可能停摆)", age_min as i64);
                    problems += 1;
                } else {
                    ok!("equity {} 分钟前更新", age_min as i64);
                }
            }
            None => {
                warn!("equity 时间戳无法解析: {}", ts);
                problems += 1;
            }
        },
        None => {
            warn!("equity 表为空");
            problems += 1;
        }
    }

    println!("\n[Doctor] ==== 代理钱包到期 ====");
    match client.agent_wallet_valid_until_ms().await {
        Ok(Some(valid_until)) => {
            let days = (valid_until - Utc::now().timestamp_millis()) / 86_400_000;
            if days <= AGENT_EXPIRY_WARN_DAYS {
                warn!(
                    "代理钱包还有 {} 天到期，到期后引擎无法下单。无持仓时用新名字和新地址轮换",
                    days
                );
                problems += 1;
            } else {
                ok!("代理钱包还有 {} 天到期", days);
            }
        }
        Ok(None) => println!("  [INFO] 交易所未列出当前代理钱包，无法确认到期日"),
        Err(e) => println!("  [INFO] 查询代理钱包到期日失败: {}", e),
    }

    println!("\n[Doctor] 共发现 {} 个问题", problems);
    if problems > 0 {
        let body: String = issues
            .iter()
            .map(|s| format!("• {}", s))
            .collect::<Vec<_>>()
            .join("\n");
        let msg = format!(
            "\u{1FA7A} <b>系统体检发现 {} 个问题</b>\n{}",
            problems,
            escape_html(&body)
        );
        let http = reqwest::Client::new();
        heartbeat::send_telegram(&http, &msg).await;
    }
    Ok(problems)
}

/// trades 表的 ts 有两种格式 (Rust 引擎的 "Y-m-d H:M:S" 与旧 Python 的 RFC3339)
fn parse_ts_ms(s: &str) -> Option<i64> {
    if let Ok(n) = chrono::NaiveDateTime::parse_from_str(s, "%Y-%m-%d %H:%M:%S") {
        return Some(n.and_utc().timestamp_millis());
    }
    if let Ok(n) = chrono::NaiveDateTime::parse_from_str(s, "%Y-%m-%dT%H:%M:%S%.f") {
        return Some(n.and_utc().timestamp_millis());
    }
    chrono::DateTime::parse_from_rfc3339(s)
        .ok()
        .map(|d| d.timestamp_millis())
}

/// 以交易所成交回报为准, 找出 trades 表漏记的平仓。
/// 盘前自检门禁 (T-OBS-4): 静态检查 (时钟/磁盘/服务/引擎活性/日志/门禁/信号链路)
/// + 账户可达 (鉴权只读), 渲染并可选推送 Telegram。返回红色项数 (0 = 可交易)。
async fn run_preflight(push: bool) -> Result<usize> {
    heartbeat::load_dotenv();
    let data_dir = detect_data_dir()?;
    let trading_db = get_db_path("trading_log.db", None)?;
    let alpha_db = get_db_path("alpha_os.db", None)?;
    let (symbols, _src) = heartbeat::resolve_pool_symbols(&data_dir)?;
    let now = Utc::now();

    let mut checks = preflight::static_checks(&data_dir, &trading_db, &alpha_db, &symbols, now);
    checks.push(preflight::account_check().await);

    let text = preflight::render(&checks, now);
    println!("{}", text);
    if push {
        let http = reqwest::Client::new();
        heartbeat::send_telegram(&http, &text).await;
    }
    Ok(preflight::fail_count(&checks))
}

/// 信号健康观测 (T-OBS-1/2): 读 signals 表按日聚合, 输出频次/日桶去重/方向分布/
/// 静默与单边检测。只读; `--push` 时经 Telegram 推送同一份文本。
/// 动机: 2026-09-20 审计发现实盘曾把 `signal == -1` 静默记成 FLAT 丢弃 (空头信号
/// 100% 消失且无任何告警) —— 本命令的单边检测就是该事故形态的回归探针。
async fn run_signals(
    days: i64,
    push: bool,
    json: bool,
    db_trading_opt: Option<PathBuf>,
) -> Result<()> {
    heartbeat::load_dotenv();
    let db_path = get_db_path("trading_log.db", db_trading_opt)?;
    let (symbols, pool_src) = heartbeat::resolve_pool_symbols_in_db(&db_path)?;
    let conn = Connection::open_with_flags(&db_path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let since_day = (Utc::now() - chrono::Duration::days(days))
        .format("%Y-%m-%d")
        .to_string();
    let rows = signals::fetch_daily_counts(&conn, &since_day)?;

    let mut health = signals::build(&rows, &symbols, days);
    health.pool_src = pool_src.to_string();

    let text = signals::render(&health, Utc::now());
    if json {
        let per: Vec<_> = health
            .per_symbol
            .iter()
            .map(|(s, l, sh)| serde_json::json!({"symbol": s, "long": l, "short": sh}))
            .collect();
        println!(
            "{}",
            serde_json::json!({
                "window_days": health.window_days,
                "since": since_day,
                "pool_source": health.pool_src,
                "long": health.long_n,
                "short": health.short_n,
                "last_signal_day": health.last_day,
                "silent_symbols": health.silent_symbols,
                "per_symbol": per,
                "problems": health.problems,
            })
        );
    } else {
        println!("{}", text);
    }

    if push {
        let http = reqwest::Client::new();
        heartbeat::send_telegram(&http, &text).await;
    }
    Ok(())
}

/// A trade's `ts` is when it was booked, which for an external close can be hours after the fill.
/// `exit_time` is the fill itself, so it is what an exchange fill must be matched against.
fn booked_close_times(conn: &Connection) -> Result<Vec<(String, i64)>> {
    let mut stmt =
        conn.prepare("SELECT symbol, exit_time FROM trades WHERE exit_time IS NOT NULL")?;
    let rows = stmt
        .query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))?
        .filter_map(|r| r.ok())
        .filter_map(|(sym, at)| parse_ts_ms(&at).map(|ms| (sym, ms)))
        .collect();
    Ok(rows)
}

async fn run_fills(since_days: i64, tolerance: i64, db_trading_opt: Option<PathBuf>) -> Result<()> {
    heartbeat::load_dotenv();
    let db_path = get_db_path("trading_log.db", db_trading_opt)?;
    let since_ms = (chrono::Utc::now() - chrono::Duration::days(since_days)).timestamp_millis();
    let client = hl_client::HlClient::from_env().await?;
    let fills = client.get_my_trades(Some(since_ms)).await?;
    println!("[Fills] 近 {} 天交易所成交 {} 笔", since_days, fills.len());

    let conn = Connection::open_with_flags(&db_path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let booked = booked_close_times(&conn)?;

    let tol_ms = tolerance * 1000;
    let mut missing = 0usize;
    let mut missing_lines: Vec<String> = Vec::new();
    for f in &fills {
        if !f.dir.contains("Close") {
            continue;
        }
        let hit = booked
            .iter()
            .any(|(sym, ms)| sym == f.symbol.as_str() && (ms - f.time_ms).abs() <= tol_ms);
        let ts = chrono::DateTime::from_timestamp_millis(f.time_ms)
            .map(|d| d.format("%Y-%m-%d %H:%M:%S").to_string())
            .unwrap_or_else(|| f.time_ms.to_string());
        if hit {
            println!(
                "  {}  {:<6} {} sz={:<8} pnl={:<9} [已记账]",
                ts,
                f.symbol.as_str(),
                f.dir,
                f.sz,
                f.closed_pnl
            );
        } else {
            missing += 1;
            let line = format!(
                "{} {} sz={} pnl={:.4}",
                ts,
                f.symbol.as_str(),
                f.sz,
                f.closed_pnl
            );
            missing_lines.push(line.clone());
            println!("  {}  [漏记]", line);
        }
    }
    println!("[Fills] 平仓漏记 {} 笔 (容差 {}s)", missing, tolerance);
    if missing > 0 {
        let lost: f64 = fills
            .iter()
            .filter(|f| f.dir.contains("Close"))
            .filter(|f| {
                !booked
                    .iter()
                    .any(|(sym, ms)| sym == f.symbol.as_str() && (ms - f.time_ms).abs() <= tol_ms)
            })
            .map(|f| f.closed_pnl)
            .sum();
        let msg = format!(
            "\u{1F4CA} <b>成交对账: {} 笔平仓漏记</b>\n合计 pnl {:.4} USDC\n{}",
            missing,
            lost,
            escape_html(&missing_lines.join("\n"))
        );
        let http = reqwest::Client::new();
        heartbeat::send_telegram(&http, &msg).await;
    }
    Ok(())
}

async fn run_reconcile(limit: usize, db_trading_opt: Option<PathBuf>) -> Result<()> {
    let db_path = get_db_path("trading_log.db", db_trading_opt)?;
    reconcile::run_reconcile(limit, &db_path).await
}

#[tokio::main]
async fn main() -> Result<()> {
    let cli = Cli::parse();
    match cli.command {
        Commands::Breadth {
            date,
            write,
            refresh,
            exclude_low_vol,
            include_crypto,
            no_align_universe,
            history,
            dump_series,
            hl_meta,
            json,
            db_alpha,
            db_trading,
        } => {
            let args = BreadthArgs {
                date,
                write,
                refresh,
                exclude_low_vol,
                include_crypto,
                no_align_universe,
                history,
                dump_series,
                hl_meta,
                json,
                db_alpha,
                db_trading,
            };
            run_breadth(&args).await?;
        }
        Commands::Heartbeat {
            fail_threshold,
            data_dir,
        } => {
            run_heartbeat(fail_threshold, data_dir).await?;
        }
        Commands::Reconcile { limit, db_trading } => {
            run_reconcile(limit, db_trading).await?;
        }
        Commands::CancelAll { execute } => {
            run_cancel_all(execute).await?;
        }
        Commands::Notify => {
            let mut text = String::new();
            std::io::Read::read_to_string(&mut std::io::stdin(), &mut text)?;
            anyhow::ensure!(!text.trim().is_empty(), "notify: empty message");
            heartbeat::load_dotenv();
            anyhow::ensure!(
                heartbeat::send_telegram(&reqwest::Client::new(), &text).await,
                "notify: not delivered"
            );
        }
        Commands::Fills {
            since_days,
            tolerance,
            db_trading,
        } => {
            run_fills(since_days, tolerance, db_trading).await?;
        }
        Commands::Signals {
            days,
            push,
            json,
            db_trading,
        } => {
            run_signals(days, push, json, db_trading).await?;
        }
        Commands::Preflight { push } => {
            let fails = run_preflight(push).await?;
            if fails > 0 {
                std::process::exit(1);
            }
        }
        Commands::SmokeOrder { symbol, execute } => {
            let problems = preflight::run_smoke(&symbol, execute).await?;
            if problems > 0 {
                std::process::exit(1);
            }
        }
        Commands::Refresh { db, hl_meta } => {
            let db_path = match db {
                Some(p) => p,
                None => detect_data_dir()?.join("hyperliquid_1h.db"),
            };
            println!("[Refresh] 目标库: {}", db_path.display());
            let (n, failed, _) =
                refresh::refresh_alpha_os(&db_path, hl_meta.as_deref(), true).await?;
            println!("[Refresh] 新增 {} 根 K 线; 失败 {} 个标的", n, failed.len());
            for (s, e) in failed.iter().take(5) {
                println!("   FAIL {} — {}", s, e);
            }
        }
        Commands::Report {
            date,
            push,
            db_trading,
        } => {
            run_report(date, push, db_trading).await?;
        }
        Commands::Doctor { strict, db_trading } => {
            let problems = match run_doctor(db_trading).await {
                Ok(problems) => problems,
                Err(error) => {
                    heartbeat::load_dotenv();
                    let msg = format!(
                        "\u{1FA7A} <b>系统体检没有跑完</b>\n{}",
                        escape_html(&format!("{error:#}"))
                    );
                    heartbeat::send_telegram(&reqwest::Client::new(), &msg).await;
                    return Err(error);
                }
            };
            if strict && problems > 0 {
                std::process::exit(1);
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod report_snapshot_time_tests {
    use super::*;

    #[test]
    fn doctor_counts_only_orders_that_really_protect() {
        let position = |size: f64| hl_client::HlPosition {
            symbol: quant_core::Symbol::new("ARM"),
            size,
            entry_price: quant_core::Price::new(100.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 50.0,
            max_leverage: 2,
        };
        let order =
            |symbol: &str, side: &str, qty: f64, reduce_only: bool| hl_client::HlOpenOrder {
                symbol: quant_core::Symbol::new(symbol),
                oid: 1,
                limit_px: quant_core::Price::new(97.0).unwrap(),
                quantity: quant_core::Quantity::new(qty).unwrap(),
                side: side.to_string(),
                timestamp_ms: 0,
                is_trigger: true,
                trigger_condition: None,
                cloid: None,
                reduce_only,
            };
        assert!(order_protects_position(
            &order("ARM", "A", 1.0, true),
            &position(1.0)
        ));
        assert!(order_protects_position(
            &order("ARM", "B", 1.0, true),
            &position(-1.0)
        ));
        assert!(
            !order_protects_position(&order("ARM", "B", 1.0, true), &position(1.0)),
            "wrong side"
        );
        assert!(
            !order_protects_position(&order("ARM", "A", 0.1, true), &position(1.0)),
            "too small"
        );
        assert!(
            !order_protects_position(&order("ARM", "A", 1.0, false), &position(1.0)),
            "not reduce-only"
        );
        assert!(
            !order_protects_position(&order("AMD", "A", 1.0, true), &position(1.0)),
            "other symbol"
        );
    }

    #[test]
    fn report_percent_follows_position_direction() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch("CREATE TABLE position_snapshots(ts TEXT,symbol TEXT,size REAL,entry_price REAL,mark_price REAL)").unwrap();
        let now = DateTime::parse_from_rfc3339("2026-10-21T12:00:00Z")
            .unwrap()
            .with_timezone(&Utc);
        conn.execute_batch(
            "INSERT INTO position_snapshots VALUES('2026-10-21 11:59:00','ARM',-1,100,90);
             INSERT INTO position_snapshots VALUES('2026-10-21 11:59:00','AMD',1,100,90);",
        )
        .unwrap();
        let ReportPositions::Held(lines) = report_positions(&conn, now).unwrap() else {
            panic!("expected positions");
        };
        let text = lines.join("\n");
        assert!(
            text.contains("空 ARM") && text.contains("+10.00%"),
            "{text}"
        );
        assert!(
            text.contains("多 AMD") && text.contains("-10.00%"),
            "{text}"
        );
    }

    #[test]
    fn incomplete_timestamp_cannot_confirm_flat_near_midnight() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch("CREATE TABLE position_snapshots(ts TEXT,symbol TEXT,size REAL,entry_price REAL,mark_price REAL)").unwrap();
        let now = DateTime::parse_from_rfc3339("2026-10-21T00:01:00Z")
            .unwrap()
            .with_timezone(&Utc);
        for (stamp, flat) in [
            ("2026-10-21", false),
            ("2026-10-21 00:00:59", true),
            ("2026-10-21T00:00:59", false),
            ("2026-10-21 00:00:59Z", false),
            ("2026-10-21 00:01:01", false),
            ("2026-10-20 23:56:00", false),
            ("2026-13-21 00:00:59", false),
        ] {
            conn.execute("DELETE FROM position_snapshots", []).unwrap();
            conn.execute(
                "INSERT INTO position_snapshots VALUES(?1,'__FLAT__',0,0,0)",
                [stamp],
            )
            .unwrap();
            let state = report_positions(&conn, now).unwrap();
            assert_eq!(
                matches!(state, ReportPositions::Flat),
                flat,
                "timestamp={stamp}"
            );
            if !flat {
                assert!(matches!(state, ReportPositions::Unknown(_)));
            }
        }
    }
}

#[cfg(test)]
mod booked_close_tests {
    use super::*;

    #[test]
    fn late_booked_closes_match_on_the_fill_time() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE trades (symbol TEXT, ts TEXT, exit_time TEXT);
             INSERT INTO trades VALUES ('KORU', '2026-11-02 11:36:01', '2026-11-02 05:51:54');
             INSERT INTO trades VALUES ('OPEN', '2026-11-02 11:36:01', NULL);",
        )
        .unwrap();
        let filled = parse_ts_ms("2026-11-02 05:51:54").unwrap();
        assert_eq!(
            booked_close_times(&conn).unwrap(),
            vec![("KORU".to_string(), filled)]
        );
    }
}
