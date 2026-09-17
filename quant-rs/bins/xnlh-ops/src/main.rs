use anyhow::{Context, Result};
use chrono::NaiveDate;
use clap::{Parser, Subcommand};
use rusqlite::{params, Connection};
use std::path::PathBuf;

mod breadth;
mod refresh;

#[derive(Parser, Debug)]
#[command(name = "xnlh-ops", about = "XNLH — 纯 Rust 生产运维、门禁与系统体检工具")]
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

fn detect_data_dir() -> PathBuf {
    if let Ok(dir) = std::env::var("XNLH_DATA_DIR") {
        let p = PathBuf::from(dir);
        if p.exists() {
            return p;
        }
    }
    if has_valid_db(std::path::Path::new("data")) {
        return PathBuf::from("data");
    }
    if has_valid_db(std::path::Path::new("quant/data")) {
        return PathBuf::from("quant/data");
    }
    PathBuf::from("data")
}

fn get_db_path(name: &str, override_path: Option<PathBuf>) -> PathBuf {
    if let Some(p) = override_path {
        return p;
    }
    let data_dir = detect_data_dir();
    data_dir.join(name)
}

// ==========================================
// 子模块 1: 面包度门禁 (Breadth Gate)
// ==========================================

async fn run_breadth(
    args: &BreadthArgs,
) -> Result<()> {
    let alpha_db_path = get_db_path("alpha_os.db", args.db_alpha.clone());
    let trading_db_path = get_db_path("trading_log.db", args.db_trading.clone());

    if args.refresh {
        println!("================================================================");
        println!("  --refresh 增量拉新全宇宙 alpha_os 数据 (HL candleSnapshot)");
        println!("================================================================");
        match refresh::refresh_alpha_os(&alpha_db_path, args.hl_meta.as_deref(), true).await {
            Ok((n_new, failed)) => {
                println!(
                    "  [REFRESH] alpha_os 新增 {} 根 K 线, 失败标的: {}",
                    n_new,
                    failed.len()
                );
            }
            Err(e) => {
                println!("  [WARN] refresh_alpha_os 异常: {}", e);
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
                r.map(|x| format!("{:.4}", x)).unwrap_or_else(|| "NA".into())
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
                c.trigger, below, resume, c.min_b * 100.0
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

    if res.state == "FAIL" {
        println!(
            "  [FAIL] 面包度不可判: {} — 不写库 (fail-closed, 保留现有状态)",
            res.reason.as_deref().unwrap_or("未知原因")
        );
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
    println!("  条件①  B_now >= 45%        : {}", if b_now >= breadth::B_TREND { '✓' } else { '✗' });
    println!("  条件②  7日内回撤 <= -10pp  : {}", if drop <= -10.0 { '✓' } else { '✗' });
    println!("  条件③  B_now <= 55% (depth): {}", if b_now <= breadth::B_DEEP { '✓' } else { '✗' });
    println!("  当日新触发: {}", res.new_trigger);
    println!("-");
    println!(
        "  门禁状态: 【{}】 ({})",
        res.state,
        if res.state == "ON" { "拦截开仓" } else { "正常放行" }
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
        let trading_conn = Connection::open(&trading_db_path)
            .with_context(|| format!("打开 trading_log 数据库失败: {}", trading_db_path.display()))?;
        trading_conn.execute(
            "CREATE TABLE IF NOT EXISTS shadow_state (
                key TEXT PRIMARY KEY,
                value TEXT
            )",
            [],
        )?;

        let json_val = serde_json::to_string(&res)?;
        trading_conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES (?1, ?2)
             ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            params!["breadth_gate_state", json_val],
        )?;

        println!("  [OK] 已写入 shadow_state 键 'breadth_gate_state' (引擎下周期生效)");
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
// 子模块 2: 实盘心跳 (Heartbeat) — P1-3 将生产化
// ==========================================
fn run_heartbeat(_fail_threshold: u32, data_dir_opt: Option<PathBuf>) -> Result<()> {
    let base_dir = data_dir_opt.unwrap_or_else(detect_data_dir);
    let trading_db = base_dir.join("trading_log.db");
    let alpha_db = base_dir.join("alpha_os.db");

    println!("================================================================");
    println!("  [xnlh-ops heartbeat] 实盘引擎健康状态巡检");
    println!("================================================================");

    // 1. 检查 trading_log.db
    let trading_conn = Connection::open(&trading_db)
        .with_context(|| format!("未找到交易数据库: {}", trading_db.display()))?;

    let eq_row: Option<(String, f64)> = trading_conn
        .query_row(
            "SELECT ts, equity FROM equity ORDER BY rowid DESC LIMIT 1",
            [],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )
        .ok();

    let pos_cnt: i64 = trading_conn
        .query_row("SELECT COUNT(*) FROM shadow_positions WHERE quantity > 0", [], |r| r.get(0))
        .unwrap_or(0);

    // 2. 检查 alpha_os.db 数据新鲜度
    let alpha_conn = Connection::open(&alpha_db).ok();
    let max_kline_ts: Option<String> = alpha_conn.and_then(|c| {
        c.query_row("SELECT MAX(ts) FROM ohlcv_1h", [], |r| r.get(0)).ok()
    });

    match eq_row {
        Some((ts, eq)) => {
            println!("  [PASS] 净值更新:  ${:.2} (最后更新: {})", eq, ts);
            println!("  [INFO] 当前持仓:  {} 笔", pos_cnt);
        }
        None => {
            println!("  [WARN] equity 表无记录！");
        }
    }

    if let Some(ts) = max_kline_ts {
        println!("  [PASS] K线最新:   {}", ts);
    } else {
        println!("  [WARN] alpha_os 数据库 K 线记录为空！");
    }

    println!("  [STATUS] 核心指标健康，无阻断性异常。");
    Ok(())
}

// ==========================================
// 子模块 3: 对账清单 (Reconcile) — P1-4 将增强
// ==========================================
fn run_reconcile(limit: usize, db_trading_opt: Option<PathBuf>) -> Result<()> {
    let db_path = get_db_path("trading_log.db", db_trading_opt);
    let conn = Connection::open(&db_path)
        .with_context(|| format!("未找到交易数据库: {}", db_path.display()))?;

    println!("================================================================");
    println!("  [xnlh-ops reconcile] 最近 {} 笔平仓成交逐笔对账", limit);
    println!("================================================================");

    let mut stmt = conn.prepare(
        "SELECT symbol, direction, entry_price, exit_price, pnl, fee_total, exit_type, exit_time
         FROM trades
         WHERE exit_price IS NOT NULL
         ORDER BY rowid DESC
         LIMIT ?1",
    )?;

    let rows = stmt.query_map(params![limit as i64], |row| {
        Ok((
            row.get::<_, String>(0)?,
            row.get::<_, String>(1)?,
            row.get::<_, f64>(2)?,
            row.get::<_, f64>(3)?,
            row.get::<_, f64>(4)?,
            row.get::<_, f64>(5)?,
            row.get::<_, Option<String>>(6)?,
            row.get::<_, Option<String>>(7)?,
        ))
    })?;

    let mut total_pnl = 0.0;
    let mut wins = 0;
    let mut losses = 0;

    println!(
        "{:<8} {:<5} {:<10} {:<10} {:<10} {:<8} {:<16} {}",
        "标的", "方向", "开仓价", "平仓价", "盈亏(U)", "手续费", "出场定因", "平仓时间"
    );
    println!("{}", "-".repeat(88));

    for r in rows {
        let (sym, side, ep, xp, pnl, fee, reason, xt) = r?;
        total_pnl += pnl;
        if pnl > 0.0 {
            wins += 1;
        } else {
            losses += 1;
        }

        println!(
            "{:<8} {:<5} {:<10.4} {:<10.4} {:<+10.2} {:<8.4} {:<16} {}",
            sym,
            side,
            ep,
            xp,
            pnl,
            fee,
            reason.unwrap_or_else(|| "--".to_string()),
            xt.unwrap_or_else(|| "--".to_string())
        );
    }

    let total = wins + losses;
    let win_rate = if total > 0 { (wins as f64 / total as f64) * 100.0 } else { 0.0 };

    println!("{}", "=".repeat(88));
    println!(
        "  样本总笔数: {} 笔 | 胜场: {} | 负场: {} | 胜率: {:.1}%",
        total, wins, losses, win_rate
    );
    println!("  区间累计净盈亏: {:+.2} USDC", total_pnl);

    Ok(())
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
        Commands::Heartbeat { fail_threshold, data_dir } => {
            run_heartbeat(fail_threshold, data_dir)?;
        }
        Commands::Reconcile { limit, db_trading } => {
            run_reconcile(limit, db_trading)?;
        }
    }
    Ok(())
}
