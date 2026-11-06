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
use rusqlite::{params, Connection, OpenFlags, OptionalExtension};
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

    /// 评估选股状态机与 Top-5 慢速轮换 (AssetScore v2 + 14D)
    Rotate {
        /// 轮换评估基准日期 (YYYY-MM-DD, 默认今天 UTC)
        #[arg(long)]
        date: Option<String>,

        /// 强制触发轮换 (忽略 14 天到期间隔)
        #[arg(long)]
        force: bool,

        /// universe.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db_universe: Option<PathBuf>,

        /// trading_log.db 路径 (写生产池用; 可选, 默认自动探测)
        #[arg(long)]
        db_trading: Option<PathBuf>,

        /// K 线库路径 (可选, 默认自动探测)
        #[arg(long)]
        db: Option<PathBuf>,

        /// 完整链路: 依次跑 refresh → evaluate → score → features, 最后再 rotate + 写池。
        /// 不带的场合只做轮换决策 (沿用库内已有的指标)。
        #[arg(long)]
        full: bool,

        /// 写入生产池 (将 Top 5 标的同步至 trading_log.db pool_symbols)
        #[arg(long)]
        write: bool,

        /// [兼容别名] 允许将 Rust 选股结果写入生产池 (等价于 --write)
        #[arg(long)]
        allow_deprecated_algo: bool,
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
    /// 选股日报 (生命周期分组 + 池状态 + 当日状态变化) — Python run_daily.step5 同源,
    /// 加 --push 发 Telegram 摘要 (全文约 50KB 超 Telegram 上限, 推送走摘要版)
    UniverseReport {
        /// 报告日期 (YYYY-MM-DD, 默认今天 UTC)
        #[arg(long)]
        date: Option<String>,

        /// 推送到 Telegram (摘要版)
        #[arg(long)]
        push: bool,

        /// universe.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db_universe: Option<PathBuf>,
    },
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
    /// Phase 0: 信号双端对账 — 用 Rust 实现跑 v2.0 开盘突破信号,
    /// 逐 bar 输出 {ts, signal, sl} 供与 Python 侧实现比对。
    /// 参数固定取生产口径 (hold_hours=3, wick=0.38, body=0.55, sweep=false)。
    SignalParity {
        /// hyperliquid_1h.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db: Option<PathBuf>,

        /// 逗号分隔的标的 (库内符号, 如 XYZ-SNDK,XYZ-KORU)
        #[arg(long)]
        symbols: String,

        /// 输出 JSON 路径
        #[arg(long)]
        out: PathBuf,
    },
    /// Phase 1: 计算并写入 context_features (ATR / EMA / 方向效率等上下文特征)。
    /// 与 Python quant/universe/context_features.py 同口径 (无前视, 30 天窗口)。
    Features {
        /// 评估日期 (YYYY-MM-DD, 默认今天 UTC)
        #[arg(long)]
        date: Option<String>,

        /// hyperliquid_1h.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db: Option<PathBuf>,

        /// universe.db 路径 (可选, 默认 /opt/xnlh/quant/universe/universe.db)
        #[arg(long)]
        db_universe: Option<PathBuf>,
    },
    /// 出场引擎双端对账: 用 Rust 信号 + Rust SLTPEngine 跑一遍回测,
    /// 连同「输入(bars/信号/止损价)」与「输出(逐笔交易)」一起写 JSON,
    /// 供 Python 侧以**完全相同的输入**跑 SLTPEngine 后逐笔比对。
    /// 目的: 隔离验证「出场引擎」是否同源 (信号同源已由 signal-parity 证明)。
    SltpParity {
        /// hyperliquid_1h.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db: Option<PathBuf>,

        /// 逗号分隔的标的
        #[arg(long)]
        symbols: String,

        /// 输出 JSON 路径
        #[arg(long)]
        out: PathBuf,
    },
    /// Phase 1: 质量评分 → 写 asset_scores (6 因子 + 趋势 + 生命周期 + 置信度)。
    /// 输入依赖 rolling_eval (需先跑 evaluate) 与 K 线库 (相关性用)。
    Score {
        /// 评估日期 (YYYY-MM-DD, 默认今天 UTC)
        #[arg(long)]
        date: Option<String>,

        /// hyperliquid_1h.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db: Option<PathBuf>,

        /// universe.db 路径 (可选, 默认 /opt/xnlh/quant/universe/universe.db)
        #[arg(long)]
        db_universe: Option<PathBuf>,
    },
    /// Phase 1: 滚动回测评估 → 写 rolling_eval (30D/60D/90D)。
    /// 输入: hyperliquid_1h.db 的 1H K 线; 信号用 signal-builder;
    /// 出场用 sltp-engine (两者均已通过对账门禁)。
    Evaluate {
        /// 评估日期 (YYYY-MM-DD, 默认今天 UTC)
        #[arg(long)]
        date: Option<String>,

        /// hyperliquid_1h.db 路径 (可选, 默认自动探测)
        #[arg(long)]
        db: Option<PathBuf>,

        /// universe.db 路径 (可选, 默认 /opt/xnlh/quant/universe/universe.db)
        #[arg(long)]
        db_universe: Option<PathBuf>,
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

async fn run_fills(since_days: i64, tolerance: i64, db_trading_opt: Option<PathBuf>) -> Result<()> {
    heartbeat::load_dotenv();
    let db_path = get_db_path("trading_log.db", db_trading_opt)?;
    let since_ms = (chrono::Utc::now() - chrono::Duration::days(since_days)).timestamp_millis();
    let client = hl_client::HlClient::from_env().await?;
    let fills = client.get_my_trades(Some(since_ms)).await?;
    println!("[Fills] 近 {} 天交易所成交 {} 笔", since_days, fills.len());

    let conn = Connection::open_with_flags(&db_path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let mut stmt = conn.prepare("SELECT symbol, ts FROM trades")?;
    let booked: Vec<(String, i64)> = stmt
        .query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))?
        .filter_map(|r| r.ok())
        .filter_map(|(sym, ts)| parse_ts_ms(&ts).map(|ms| (sym, ms)))
        .collect();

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

/// Phase 0: 信号双端对账 (Rust 侧)
///
/// 读 hyperliquid_1h.db 的 ohlcv_1h, 用 `signal-builder` 的 Rust 实现跑一遍
/// v2.0 开盘突破信号, 逐 bar 输出 `{ts, signal, sl}` 到 JSON, 供与 Python 侧
/// `quant/trading/signal_builder.py` 的输出做逐 bar 比对。
///
/// 参数固定取生产口径 (与 `quant/backtest/presets.py: BREAKOUT_V20_SIGNAL` 一致):
///   hold_hours=3, wick_threshold=0.38, body_threshold=0.55, enable_sweep=false
fn run_signal_parity(db_opt: Option<PathBuf>, symbols: &str, out: &PathBuf) -> Result<()> {
    let db_path = match db_opt {
        Some(p) => p,
        None => {
            let d = detect_data_dir()?;
            d.join("hyperliquid_1h.db")
        }
    };
    if !db_path.exists() {
        anyhow::bail!("K 线库不存在: {}", db_path.display());
    }
    let conn = Connection::open_with_flags(&db_path, OpenFlags::SQLITE_OPEN_READ_ONLY)
        .with_context(|| format!("无法只读打开: {}", db_path.display()))?;

    let mut result = serde_json::Map::new();
    for sym in symbols
        .split(',')
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
    {
        let mut stmt = conn.prepare(
            "SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=?1 ORDER BY ts",
        )?;
        let rows = stmt.query_map([sym], |r| {
            let ts: String = r.get(0)?;
            Ok((
                ts,
                r.get::<_, f64>(1)?,
                r.get::<_, f64>(2)?,
                r.get::<_, f64>(3)?,
                r.get::<_, f64>(4)?,
                r.get::<_, f64>(5).unwrap_or(0.0),
            ))
        })?;

        let mut bars: Vec<quant_core::Bar> = Vec::new();
        for r in rows {
            let (ts, o, h, l, c, v) = r?;
            let ts_dt = parse_bar_ts(&ts).with_context(|| format!("无法解析时间戳: {}", ts))?;
            bars.push(quant_core::Bar {
                symbol: sym.to_string(),
                timestamp: ts_dt,
                open: o,
                high: h,
                low: l,
                close: c,
                volume: v,
            });
        }

        let res = signal_builder::build_breakout_opening_signal(sym, &bars, 3, 0.38, 0.55, false);

        let mut arr = Vec::with_capacity(bars.len());
        for (i, b) in bars.iter().enumerate() {
            let sig = res.signals.get(i).copied().unwrap_or(0);
            let sl = res.sl_prices.get(i).copied().flatten();
            arr.push(serde_json::json!({
                "ts": b.timestamp.format("%Y-%m-%d %H:%M:%S").to_string(),
                "signal": sig,
                "sl": sl,
            }));
        }
        let n_sig = res.signals.iter().filter(|&&s| s != 0).count();
        println!("  {:<14} bars={:<6} 信号={}", sym, bars.len(), n_sig);
        result.insert(sym.to_string(), serde_json::Value::Array(arr));
    }

    let n = result.len();
    std::fs::write(
        out,
        serde_json::to_string_pretty(&serde_json::Value::Object(result))?,
    )?;
    println!("[SignalParity] 已写出 {} ({} 个标的)", out.display(), n);
    Ok(())
}

/// 出场引擎双端对账 (Rust 侧)
///
/// 输出 JSON 同时包含**输入**与**输出**, 让 Python 侧能用完全相同的输入
/// (bars / signal / sl_price) 跑自己的 SLTPEngine, 从而把差异精确定位到出场引擎本身。
///
/// 引擎参数固定取 Python `rolling_engine._run_backtest` 的实际口径:
///   BREAKOUT_V20 铺底, 再以 HL 费率覆盖 fee_taker=0.000086 / fee_maker=0.000029 / slippage=0.0002
fn run_sltp_parity(db_opt: Option<PathBuf>, symbols: &str, out: &PathBuf) -> Result<()> {
    let db_path = match db_opt {
        Some(p) => p,
        None => detect_data_dir()?.join("hyperliquid_1h.db"),
    };
    if !db_path.exists() {
        anyhow::bail!("K 线库不存在: {}", db_path.display());
    }
    let conn = Connection::open_with_flags(&db_path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;

    let cfg = sltp_engine::EngineConfig {
        fixed_sl: 0.03,
        trailing_sl: 0.015,
        be_threshold: 0.015,
        be_buffer: 0.002,
        take_profit: 0.08,
        pos_size: 1.0,
        leverage: 2.0,
        fee_taker: 0.000086,
        fee_maker: 0.000029,
        slippage: 0.0002,
        stop_slippage_mult: 3.0,
        funding_rate_per_8h: 0.0001,
        max_hold: 3,
        reentry_block: true,
        bars_per_year: 8760.0,
    };
    let engine = sltp_engine::RustSLTPEngine::new(cfg);

    let mut result = serde_json::Map::new();
    for sym in symbols
        .split(',')
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
    {
        let cands = symbol_candidates(sym);
        let placeholders = cands.iter().map(|_| "?").collect::<Vec<_>>().join(",");
        let sql = format!(
            "SELECT ts, open, high, low, close, volume FROM ohlcv_1h \
             WHERE symbol IN ({}) ORDER BY ts",
            placeholders
        );
        let mut stmt = conn.prepare(&sql)?;
        let params: Vec<rusqlite::types::Value> = cands
            .iter()
            .map(|c| rusqlite::types::Value::Text(c.clone()))
            .collect();
        let rows = stmt.query_map(rusqlite::params_from_iter(params), |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, f64>(1)?,
                r.get::<_, f64>(2)?,
                r.get::<_, f64>(3)?,
                r.get::<_, f64>(4)?,
                r.get::<_, f64>(5).unwrap_or(0.0),
            ))
        })?;

        let mut bars: Vec<quant_core::Bar> = Vec::new();
        for r in rows {
            let (ts, o, h, l, c, v) = r?;
            if let Some(dt) = parse_bar_ts(&ts) {
                // 与 Python _load_1h_data 一致: 按 ts 去重 (保留最后一条)
                if bars.last().map(|b| b.timestamp == dt).unwrap_or(false) {
                    bars.pop();
                }
                bars.push(quant_core::Bar {
                    symbol: sym.to_string(),
                    timestamp: dt,
                    open: o,
                    high: h,
                    low: l,
                    close: c,
                    volume: v,
                });
            }
        }
        if bars.len() < 10 {
            println!("  {:<14} bars={} 跳过", sym, bars.len());
            continue;
        }

        let sig = signal_builder::build_breakout_opening_signal(sym, &bars, 3, 0.38, 0.55, false);
        let (stats, trades, _equity) = engine.run(&bars, &sig.signals, &sig.sl_prices);

        let mut arr = Vec::new();
        for t in &trades {
            arr.push(serde_json::json!({
                "entry_time": t.entry_time.format("%Y-%m-%d %H:%M:%S").to_string(),
                "exit_time": t.exit_time.format("%Y-%m-%d %H:%M:%S").to_string(),
                "dir": t.direction,
                "entry_px": t.entry_price,
                "exit_px": t.exit_price,
                "net_pnl_pct": t.net_pnl_pct,
                "exit_reason": t.exit_reason,
                "bars_held": t.bars_held,
            }));
        }
        println!(
            "  {:<14} bars={:<6} 信号={:<4} 交易={}",
            sym,
            bars.len(),
            sig.signals.iter().filter(|&&s| s != 0).count(),
            trades.len()
        );

        result.insert(
            sym.to_string(),
            serde_json::json!({
                "ts": bars.iter().map(|b| b.timestamp.format("%Y-%m-%d %H:%M:%S").to_string()).collect::<Vec<_>>(),
                "open": bars.iter().map(|b| b.open).collect::<Vec<_>>(),
                "high": bars.iter().map(|b| b.high).collect::<Vec<_>>(),
                "low": bars.iter().map(|b| b.low).collect::<Vec<_>>(),
                "close": bars.iter().map(|b| b.close).collect::<Vec<_>>(),
                "volume": bars.iter().map(|b| b.volume).collect::<Vec<_>>(),
                "signal": sig.signals,
                "sl": sig.sl_prices,
                "trades": arr,
                "stats": {
                    "trades": stats.total_trades,
                    "win_rate": stats.win_rate,
                    "profit_factor": stats.profit_factor,
                    "total_return_pct": stats.total_return_pct,
                    "max_drawdown_pct": stats.max_drawdown_pct,
                    "sharpe_ratio": stats.sharpe_ratio,
                },
            }),
        );
    }

    let n = result.len();
    std::fs::write(
        out,
        serde_json::to_string(&serde_json::Value::Object(result))?,
    )?;
    println!("[SltpParity] 已写出 {} ({} 个标的)", out.display(), n);
    Ok(())
}

/// 解析 ohlcv_1h 的时间戳字符串 (兼容 "YYYY-MM-DD HH:MM:SS" 与 ISO T 格式)
fn parse_bar_ts(s: &str) -> Option<DateTime<Utc>> {
    let norm = s.replace('T', " ").trim().to_string();
    for fmt in [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S%.f",
        "%Y-%m-%d %H:%M",
    ] {
        if let Ok(nd) = NaiveDateTime::parse_from_str(&norm, fmt) {
            return Some(DateTime::<Utc>::from_naive_utc_and_offset(nd, Utc));
        }
    }
    None
}

/// Phase 1: 计算并写入 context_features (ATR 等上下文特征)
///
/// 与 Python `quant/universe/context_features.py: compute_context_features` 同口径:
///   - 只用 eval_date 之前的数据 (无前视)
///   - 窗口: 评估日前 30 天, 至少 50 根 bar
///   - 13 个字段逐个对齐 (含 er_24 有效性判定: 缺口 > 3 小时即无效)
fn run_features(
    date_opt: Option<String>,
    db_opt: Option<PathBuf>,
    db_universe_opt: Option<PathBuf>,
) -> Result<()> {
    let eval_date = match date_opt {
        Some(d) => d,
        None => Utc::now().format("%Y-%m-%d").to_string(),
    };
    let kline_db = match db_opt {
        Some(p) => p,
        None => detect_data_dir()?.join("hyperliquid_1h.db"),
    };
    let uni_db = match db_universe_opt {
        Some(p) => p,
        None => PathBuf::from("/opt/xnlh/quant/universe/universe.db"),
    };
    if !kline_db.exists() {
        anyhow::bail!("K 线库不存在: {}", kline_db.display());
    }

    // 时间窗: [eval_date - 30d, eval_date 00:00 UTC)
    let ed = NaiveDate::parse_from_str(&eval_date, "%Y-%m-%d")
        .with_context(|| format!("无法解析日期: {}", eval_date))?;
    let st = ed - chrono::Duration::days(30);
    let ed_str = format!("{} 00:00:00", ed.format("%Y-%m-%d"));
    let st_str = format!("{} 00:00:00", st.format("%Y-%m-%d"));

    // 标的清单: universe.db symbols 表
    let uni = Connection::open_with_flags(&uni_db, OpenFlags::SQLITE_OPEN_READ_WRITE)
        .with_context(|| format!("打开 universe 库失败: {}", uni_db.display()))?;
    uni.execute_batch(
        "CREATE TABLE IF NOT EXISTS context_features (
            symbol TEXT NOT NULL,
            eval_date TEXT NOT NULL,
            prev_day_ret REAL,
            ema_dist REAL,
            vol_surge REAL,
            atr_pct REAL,
            trend_strength REAL,
            er_24 REAL,
            er_valid INTEGER,
            er_window INTEGER,
            er_version TEXT,
            close_at_eval REAL,
            computed_at TEXT,
            PRIMARY KEY (symbol, eval_date)
        );
        CREATE INDEX IF NOT EXISTS idx_ctx_symbol ON context_features(symbol);
        CREATE INDEX IF NOT EXISTS idx_ctx_date ON context_features(eval_date);",
    )?;
    let symbols: Vec<String> = {
        let mut s = uni.prepare("SELECT symbol FROM symbols ORDER BY symbol")?;
        // 注意: MappedRows 借用 stmt, 必须先绑定再消费, 否则析构顺序报错 (E0597)
        let mut rows = s.query_map([], |r| r.get::<_, String>(0))?;
        let mut v = Vec::new();
        while let Some(row) = rows.next() {
            if let Ok(x) = row {
                v.push(x);
            }
        }
        v
    };

    let kconn = Connection::open_with_flags(&kline_db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;

    let mut saved = 0usize;
    let mut skipped = 0usize;
    for sym in &symbols {
        let cands = symbol_candidates(sym);
        let placeholders = cands.iter().map(|_| "?").collect::<Vec<_>>().join(",");
        let sql = format!(
            "SELECT ts, open, high, low, close, volume FROM ohlcv_1h \
             WHERE symbol IN ({}) AND ts < ? AND ts >= ? ORDER BY ts",
            placeholders
        );
        let mut stmt = kconn.prepare(&sql)?;
        let mut params: Vec<rusqlite::types::Value> = cands
            .iter()
            .map(|c| rusqlite::types::Value::Text(c.clone()))
            .collect();
        params.push(rusqlite::types::Value::Text(ed_str.clone()));
        params.push(rusqlite::types::Value::Text(st_str.clone()));

        let rows = stmt.query_map(rusqlite::params_from_iter(params), |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, f64>(1)?,
                r.get::<_, f64>(2)?,
                r.get::<_, f64>(3)?,
                r.get::<_, f64>(4)?,
                r.get::<_, f64>(5).unwrap_or(0.0),
            ))
        })?;

        let mut ts_ms: Vec<i64> = Vec::new();
        let mut opens: Vec<f64> = Vec::new();
        let mut highs: Vec<f64> = Vec::new();
        let mut lows: Vec<f64> = Vec::new();
        let mut closes: Vec<f64> = Vec::new();
        let mut vols: Vec<f64> = Vec::new();
        for r in rows {
            let (ts, o, h, l, c, v) = r?;
            match parse_bar_ts(&ts) {
                Some(dt) => ts_ms.push(dt.timestamp_millis()),
                None => continue,
            }
            opens.push(o);
            highs.push(h);
            lows.push(l);
            closes.push(c);
            vols.push(v);
        }
        if closes.len() < 50 || closes.is_empty() {
            skipped += 1;
            continue;
        }

        let n = closes.len();
        let last_close = closes[n - 1];

        // 1. prev_day_ret: 按 UTC 日期分组取当日最后 close, 再 pct_change
        let mut day_last: Vec<(String, f64)> = Vec::new();
        for i in 0..n {
            let d = ts_to_date_str(ts_ms[i]);
            match day_last.last_mut() {
                Some((pd, v)) if *pd == d => *v = closes[i],
                _ => day_last.push((d, closes[i])),
            }
        }
        let prev_day_ret = if day_last.len() >= 3 {
            let a = day_last[day_last.len() - 2].1;
            let b = day_last[day_last.len() - 1].1;
            if a > 0.0 {
                b / a - 1.0
            } else {
                0.0
            }
        } else {
            0.0
        };

        // 2 & 5. EMA21 / EMA9 (pandas ewm 口径)
        let ema21 = signal_builder::calc_pandas_ewm(&closes, 21);
        let ema9 = signal_builder::calc_pandas_ewm(&closes, 9);
        let e21 = ema21[n - 1];
        let e9 = ema9[n - 1];
        let ema_dist = if e21 > 0.0 {
            last_close / e21 - 1.0
        } else {
            0.0
        };
        let trend_strength = if last_close > 0.0 {
            (e9 - e21) / last_close
        } else {
            0.0
        };

        // 3. vol_surge: 最新量 / 前 20 bar 均量
        let w = n.min(20);
        let vol_ma: f64 = vols[n - w..n].iter().sum::<f64>() / w as f64;
        let vol_surge = if vol_ma > 0.0 {
            vols[n - 1] / (vol_ma + 1e-9)
        } else {
            1.0
        };

        // 4. atr_pct: ATR(14) / close
        let mut trs: Vec<f64> = Vec::with_capacity(n);
        for i in 0..n {
            let tr = if i == 0 {
                highs[i] - lows[i]
            } else {
                let pc = closes[i - 1];
                (highs[i] - lows[i])
                    .max((highs[i] - pc).abs())
                    .max((lows[i] - pc).abs())
            };
            trs.push(tr);
        }
        let aw = n.min(14);
        let atr: f64 = trs[n - aw..n].iter().sum::<f64>() / aw as f64;
        let atr_pct = if last_close > 0.0 {
            atr / last_close
        } else {
            0.0
        };

        // 6. er_24: 方向效率 (缺口 > 3 小时判无效)
        let er_window = 24usize;
        let (er_24, er_valid) = if n >= er_window + 1 {
            let s = n - (er_window + 1);
            let mut has_gap = false;
            for i in (s + 1)..n {
                if (ts_ms[i] - ts_ms[i - 1]) > 3 * 3600 * 1000 {
                    has_gap = true;
                    break;
                }
            }
            let num = (closes[n - 1] - closes[n - 1 - er_window]).abs();
            let mut den = 0.0f64;
            for j in (n - er_window)..n {
                den += (closes[j] - closes[j - 1]).abs();
            }
            if has_gap || den <= 0.0 || last_close <= 0.0 {
                (None, 0)
            } else {
                (Some(num / den), 1)
            }
        } else {
            (None, 0)
        };

        uni.execute(
            "INSERT OR REPLACE INTO context_features \
             (symbol, eval_date, prev_day_ret, ema_dist, vol_surge, atr_pct, \
              trend_strength, er_24, er_valid, er_window, er_version, \
              close_at_eval, computed_at) \
             VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13)",
            params![
                sym,
                eval_date,
                prev_day_ret,
                ema_dist,
                vol_surge,
                atr_pct,
                trend_strength,
                er_24,
                er_valid,
                er_window as i64,
                "v1.0",
                last_close,
                Utc::now().format("%Y-%m-%d %H:%M:%S").to_string(),
            ],
        )?;
        saved += 1;
    }

    println!(
        "[Features] eval_date={}  写入 {} 个标的, 跳过 {} 个 (数据不足)",
        eval_date, saved, skipped
    );
    Ok(())
}

/// Phase 1: 滚动回测评估 → 写 rolling_eval
///
/// 与 Python `quant/universe/rolling_engine.py: evaluate_symbol` 同口径:
///   - 信号在**全量** bar 上生成 (需要 warmup), 再按窗口切片回测
///   - 窗口: 末根 bar 往前推 30 / 60 / 90 天
///   - 窗口内 bar 数 < 10 → 记为 0 值
///   - 引擎参数: BREAKOUT_V20 铺底 + HL 费率覆盖 (与 sltp-parity 一致)
///
/// 已知缺口: Rust `Trade` 不含 mae / mfe, 该两列写 NULL (Python 侧有值)。
fn run_evaluate(
    date_opt: Option<String>,
    db_opt: Option<PathBuf>,
    db_universe_opt: Option<PathBuf>,
) -> Result<()> {
    let eval_date = match date_opt {
        Some(d) => d,
        None => Utc::now().format("%Y-%m-%d").to_string(),
    };
    let kline_db = match db_opt {
        Some(p) => p,
        None => detect_data_dir()?.join("hyperliquid_1h.db"),
    };
    let uni_db = match db_universe_opt {
        Some(p) => p,
        None => PathBuf::from("/opt/xnlh/quant/universe/universe.db"),
    };
    if !kline_db.exists() {
        anyhow::bail!("K 线库不存在: {}", kline_db.display());
    }

    let uni = Connection::open_with_flags(&uni_db, OpenFlags::SQLITE_OPEN_READ_WRITE)
        .with_context(|| format!("打开 universe 库失败: {}", uni_db.display()))?;
    uni.execute_batch(
        "CREATE TABLE IF NOT EXISTS rolling_eval (
            symbol TEXT, eval_date TEXT, window TEXT,
            trades INTEGER, pf REAL, expectancy REAL, win_rate REAL,
            mdd REAL, mae REAL, mfe REAL, signal_count INTEGER,
            decay_score REAL, total_return REAL, sharpe REAL,
            PRIMARY KEY (symbol, eval_date, window)
        );",
    )?;
    let symbols: Vec<String> = {
        let mut s = uni.prepare("SELECT symbol FROM symbols ORDER BY symbol")?;
        let mut rows = s.query_map([], |r| r.get::<_, String>(0))?;
        let mut v = Vec::new();
        while let Some(r) = rows.next() {
            if let Ok(x) = r {
                v.push(x);
            }
        }
        v
    };

    let cfg = sltp_engine::EngineConfig {
        fixed_sl: 0.03,
        trailing_sl: 0.015,
        be_threshold: 0.015,
        be_buffer: 0.002,
        take_profit: 0.08,
        pos_size: 1.0,
        leverage: 2.0,
        fee_taker: 0.000086,
        fee_maker: 0.000029,
        slippage: 0.0002,
        stop_slippage_mult: 3.0,
        funding_rate_per_8h: 0.0001,
        max_hold: 3,
        reentry_block: true,
        bars_per_year: 8760.0,
    };
    let engine = sltp_engine::RustSLTPEngine::new(cfg);
    let kconn = Connection::open_with_flags(&kline_db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;

    let mut n_sym = 0usize;
    let mut n_eval = 0usize;
    for sym in &symbols {
        let cands = symbol_candidates(sym);
        let placeholders = cands.iter().map(|_| "?").collect::<Vec<_>>().join(",");
        let max_ts = format!("{} 23:59:59", eval_date);
        let sql = format!(
            "SELECT ts, open, high, low, close, volume FROM ohlcv_1h \
             WHERE symbol IN ({}) AND ts <= ? ORDER BY ts",
            placeholders
        );
        let mut stmt = kconn.prepare(&sql)?;
        let mut params: Vec<rusqlite::types::Value> = cands
            .iter()
            .map(|c| rusqlite::types::Value::Text(c.clone()))
            .collect();
        params.push(rusqlite::types::Value::Text(max_ts));
        let rows = stmt.query_map(rusqlite::params_from_iter(params), |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, f64>(1)?,
                r.get::<_, f64>(2)?,
                r.get::<_, f64>(3)?,
                r.get::<_, f64>(4)?,
                r.get::<_, f64>(5).unwrap_or(0.0),
            ))
        })?;

        let mut bars: Vec<quant_core::Bar> = Vec::new();
        for r in rows {
            let (ts, o, h, l, c, v) = r?;
            if let Some(dt) = parse_bar_ts(&ts) {
                if bars.last().map(|b| b.timestamp == dt).unwrap_or(false) {
                    bars.pop(); // 与 Python 一致: ts 去重保留最后
                }
                bars.push(quant_core::Bar {
                    symbol: sym.to_string(),
                    timestamp: dt,
                    open: o,
                    high: h,
                    low: l,
                    close: c,
                    volume: v,
                });
            }
        }
        if bars.len() < 10 {
            continue;
        }

        // 信号在全量上生成 (warmup)
        let sig = signal_builder::build_breakout_opening_signal(sym, &bars, 3, 0.38, 0.55, false);
        let last_ms = bars[bars.len() - 1].timestamp.timestamp_millis();

        let mut wrote = false;
        for days in [30i64, 60, 90] {
            let cutoff = last_ms - days * 86_400_000;
            let start = match bars
                .iter()
                .position(|b| b.timestamp.timestamp_millis() >= cutoff)
            {
                Some(i) => i,
                None => bars.len(),
            };
            if bars.len() - start < 10 {
                uni.execute(
                    "INSERT OR REPLACE INTO rolling_eval \
                     (symbol, eval_date, window, trades, pf, expectancy, win_rate, \
                      mdd, mae, mfe, signal_count, decay_score, total_return, sharpe) \
                     VALUES (?1,?2,?3,0,0,0,0,0,NULL,NULL,0,0,0,0)",
                    params![sym, eval_date, format!("{}D", days)],
                )?;
                n_eval += 1;
                continue;
            }
            let wb = &bars[start..];
            let ws = &sig.signals[start..];
            let wl = &sig.sl_prices[start..];
            let (stats, trades, equity) = engine.run(wb, ws, wl);

            // expectancy: Python = mean(net * pos_size * leverage) * 100
            let expectancy = if trades.is_empty() {
                0.0
            } else {
                let mean_net: f64 =
                    trades.iter().map(|t| t.net_pnl_pct).sum::<f64>() / trades.len() as f64;
                mean_net * 1.0 * 2.0 * 100.0
            };
            // decay_score: 前半段 vs 后半段的收益率斜率比 (与 Python 同式)
            let decay = {
                let half = wb.len() / 2;
                let mut d = 0.0;
                if half > 20 && trades.len() >= 4 && half < equity.len() {
                    let a0 = equity[0];
                    let a1 = equity[half - 1];
                    let b0 = equity[half];
                    let b1 = equity[equity.len() - 1];
                    let s_old = if a0 != 0.0 { a1 / a0 - 1.0 } else { 0.0 };
                    let s_new = if b0 != 0.0 { b1 / b0 - 1.0 } else { 0.0 };
                    if s_old.abs() > 1e-6 {
                        d = (s_new - s_old) / s_old.abs();
                    } else if s_new > 0.0 {
                        d = 0.5;
                    }
                }
                d
            };
            let n_sig_win = ws.iter().filter(|&&s| s != 0).count() as i64;

            uni.execute(
                "INSERT OR REPLACE INTO rolling_eval \
                 (symbol, eval_date, window, trades, pf, expectancy, win_rate, \
                  mdd, mae, mfe, signal_count, decay_score, total_return, sharpe) \
                 VALUES (?1,?2,?3,?4,?5,?6,?7,?8,NULL,NULL,?9,?10,?11,?12)",
                params![
                    sym,
                    eval_date,
                    format!("{}D", days),
                    stats.total_trades as i64,
                    stats.profit_factor,
                    expectancy,
                    stats.win_rate,
                    stats.max_drawdown_pct,
                    n_sig_win,
                    decay,
                    stats.total_return_pct,
                    stats.sharpe_ratio,
                ],
            )?;
            n_eval += 1;
            wrote = true;
        }
        if wrote {
            n_sym += 1;
        }
    }

    println!(
        "[Evaluate] eval_date={}  写入 {} 个标的 / {} 条窗口记录",
        eval_date, n_sym, n_eval
    );
    Ok(())
}

/// Phase 1: 质量评分 → 写 asset_scores
///
/// 与 Python `quant/universe/quality_scorer.py: compute_quality_score` 同口径:
///   6 个因子加权 → quality_score
///   + 线性趋势 G_t(最近 5 次历史 + 当前) → lifecycle (7 态)
///   + confidence (交易数/覆盖天数/inf PF/单笔占比)
///   final_score = quality_score * confidence
///
/// 这是 Rust 侧唯一零基础的模块 (universe-engine 里没有对应实现), 且是硬卡点:
/// `compute_long_term_raw` 直接读 asset_scores, 缺它则一层无候选。
fn run_score(
    date_opt: Option<String>,
    db_opt: Option<PathBuf>,
    db_universe_opt: Option<PathBuf>,
) -> Result<()> {
    let eval_date = match date_opt {
        Some(d) => d,
        None => Utc::now().format("%Y-%m-%d").to_string(),
    };
    let kline_db = match db_opt {
        Some(p) => p,
        None => detect_data_dir()?.join("hyperliquid_1h.db"),
    };
    let uni_db = match db_universe_opt {
        Some(p) => p,
        None => PathBuf::from("/opt/xnlh/quant/universe/universe.db"),
    };

    let uni = Connection::open_with_flags(&uni_db, OpenFlags::SQLITE_OPEN_READ_WRITE)
        .with_context(|| format!("打开 universe 库失败: {}", uni_db.display()))?;
    uni.execute_batch(
        "CREATE TABLE IF NOT EXISTS asset_scores (
            symbol TEXT, eval_date TEXT,
            pf_30d REAL, pf_60d REAL, pf_90d REAL,
            expectancy_30d REAL, expectancy_60d REAL, expectancy_90d REAL,
            stability REAL, mae_30d REAL, mfe_30d REAL, decay_score REAL, correlation REAL,
            pf_norm REAL, expectancy_norm REAL, stability_norm REAL, recent_alpha_norm REAL,
            mfe_mae_norm REAL, diversification_norm REAL,
            quality_score REAL, quality_trend REAL, trend_scores TEXT,
            lifecycle TEXT, lifecycle_reason TEXT, confidence REAL, confidence_reason TEXT,
            final_score REAL, state TEXT, score_breakdown TEXT,
            PRIMARY KEY (symbol, eval_date)
        );",
    )?;

    let symbols: Vec<String> = {
        let mut s = uni.prepare("SELECT symbol FROM symbols ORDER BY symbol")?;
        let mut rows = s.query_map([], |r| r.get::<_, String>(0))?;
        let mut v = Vec::new();
        while let Some(r) = rows.next() {
            if let Ok(x) = r {
                v.push(x);
            }
        }
        v
    };
    let prod_syms: Vec<String> = {
        let mut s = uni.prepare("SELECT symbol FROM symbols WHERE state='PRODUCTION'")?;
        let mut rows = s.query_map([], |r| r.get::<_, String>(0))?;
        let mut v = Vec::new();
        while let Some(r) = rows.next() {
            if let Ok(x) = r {
                v.push(x);
            }
        }
        v
    };

    // 相关性需要价格序列: 预加载生产池成员的 close 序列 (按 ts 对齐用)
    let kconn = if kline_db.exists() {
        Some(Connection::open_with_flags(
            &kline_db,
            OpenFlags::SQLITE_OPEN_READ_ONLY,
        )?)
    } else {
        None
    };
    let mut prod_series: Vec<Vec<(i64, f64)>> = Vec::new();
    if let Some(ref kc) = kconn {
        for ps in &prod_syms {
            prod_series.push(load_close_series(kc, ps)?);
        }
    }

    let mut n = 0usize;
    for sym in &symbols {
        // 取该 eval_date 的 30/60/90D 回测结果
        let evals: Vec<(String, f64, f64, i64, f64, f64, f64)> = {
            let mut s = uni.prepare(
                "SELECT window, pf, expectancy, trades, mae, mfe, decay_score \
                 FROM rolling_eval WHERE symbol=?1 AND eval_date=?2",
            )?;
            let mut rows = s.query_map(rusqlite::params![sym, eval_date], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, f64>(1).unwrap_or(0.0),
                    r.get::<_, f64>(2).unwrap_or(0.0),
                    r.get::<_, i64>(3).unwrap_or(0),
                    r.get::<_, f64>(4).unwrap_or(0.0),
                    r.get::<_, f64>(5).unwrap_or(0.0),
                    r.get::<_, f64>(6).unwrap_or(0.0),
                ))
            })?;
            let mut v = Vec::new();
            while let Some(r) = rows.next() {
                if let Ok(x) = r {
                    v.push(x);
                }
            }
            v
        };
        if evals.is_empty() {
            continue;
        }
        let get = |w: &str| evals.iter().find(|e| e.0 == w);
        let e30 = get("30D");
        let pf_30 = e30.map(|e| e.1).unwrap_or(0.0);
        let pf_60 = get("60D").map(|e| e.1).unwrap_or(0.0);
        let pf_90 = get("90D").map(|e| e.1).unwrap_or(0.0);
        let exp_30 = e30.map(|e| e.2).unwrap_or(0.0);
        let exp_60 = get("60D").map(|e| e.2).unwrap_or(0.0);
        let exp_90 = get("90D").map(|e| e.2).unwrap_or(0.0);
        let mae_30 = e30.map(|e| e.4).unwrap_or(0.0);
        let mfe_30 = e30.map(|e| e.5).unwrap_or(0.0);
        let decay = e30.map(|e| e.6).unwrap_or(0.0);

        // 因子 1: PF (30D 有交易且 PF=0 必须保持 0 分, 不回退 60D)
        let e30_trades = e30.map(|e| e.3).unwrap_or(0);
        let pf_primary = if e30_trades > 0 && pf_30 == 0.0 {
            0.0
        } else if pf_30 > 0.0 && pf_30 < 999.0 {
            pf_30
        } else if pf_60 > 0.0 {
            pf_60
        } else {
            0.0
        };
        let pf_norm = norm100(pf_primary, 0.5, 2.5);
        let exp_norm = norm100(exp_30, -0.5, 2.0);

        // 因子 3: Stability (3 窗口一致度)
        let stability = if evals.len() >= 3 {
            let pfs: Vec<f64> = evals.iter().map(|e| e.1).collect();
            let exps: Vec<f64> = evals.iter().map(|e| e.2).collect();
            let n = pfs.len() as f64;
            let above = pfs.iter().filter(|&&p| p > 1.0).count() as f64;
            let below = pfs.iter().filter(|&&p| p < 1.0).count() as f64;
            let dir_c = above.max(below) / n;
            let mean = pfs.iter().sum::<f64>() / n;
            let var = pfs.iter().map(|p| (p - mean).powi(2)).sum::<f64>() / n; // ddof=0, numpy 口径
            let cv = if mean != 0.0 { var.sqrt() / mean } else { 1.0 };
            let num_s = (1.0 - cv).max(0.0);
            let ep = exps.iter().filter(|&&e| e > 0.0).count() as f64;
            let en = exps.iter().filter(|&&e| e < 0.0).count() as f64;
            let exp_c = ep.max(en) / exps.len() as f64;
            0.4 * dir_c + 0.3 * num_s + 0.3 * exp_c
        } else {
            0.0
        };
        let stability_norm = norm100(stability, 0.0, 1.0);
        let recent_alpha_norm = norm100(decay, -1.0, 1.0);

        // 因子 5: MFE/MAE
        let mfe_mae_ratio = if mae_30 != 0.0 {
            (mfe_30 / mae_30).abs()
        } else if mfe_30 > 0.0 {
            3.0
        } else {
            0.0
        };
        let mfe_mae_norm = norm100(mfe_mae_ratio, 0.0, 3.0);

        // 因子 6: Diversification (与生产池成员的最大 |相关系数|)
        let correlation = match kconn {
            Some(ref kc) => {
                let target = load_close_series(kc, sym)?;
                if target.is_empty() {
                    0.0
                } else {
                    let t_ret = pct_change(&target);
                    let mut max_c = 0.0f64;
                    for ps in &prod_series {
                        if ps.len() < 10 {
                            continue;
                        }
                        let p_ret = pct_change(ps);
                        if let Some(c) = pearson_on_common(&t_ret, &p_ret) {
                            if c.abs() > max_c {
                                max_c = c.abs();
                            }
                        }
                    }
                    max_c
                }
            }
            None => 0.0,
        };
        let diversification_norm = norm100(1.0 - correlation, 0.0, 1.0);

        let quality_score = 0.25 * pf_norm
            + 0.20 * exp_norm
            + 0.20 * stability_norm
            + 0.15 * recent_alpha_norm
            + 0.10 * mfe_mae_norm
            + 0.10 * diversification_norm;

        // Quality Trend: 最近 5 次历史 quality_score + 当前, 线性回归斜率
        let hist: Vec<f64> = {
            // ★ 必须复刻 Python db.get_score_history: **没有** eval_date < 过滤。
            //   Python 是 `WHERE symbol=? ORDER BY eval_date DESC LIMIT ?` —— 当天已存在的行
            //   也会被算进历史, 于是序列末尾会出现"当天分 + 当前分"两个相同点。
            //   实测三种取法对照 (Python 存储值): AAPL 0.37 / AAOI 2.12 / AMAT 5.07
            //     不过滤: 0.3800 / 2.1229 / 5.0657  ← 全部吻合
            //     过滤  : -0.0057 / -3.0943 / 1.5000 ← 全部偏离
            let mut s = uni.prepare(
                "SELECT quality_score FROM asset_scores WHERE symbol=?1 \
                 ORDER BY eval_date DESC LIMIT 5",
            )?;
            let mut rows = s.query_map([sym], |r| r.get::<_, f64>(0))?;
            let mut v = Vec::new();
            while let Some(r) = rows.next() {
                if let Ok(x) = r {
                    v.push(x);
                }
            }
            v.reverse();
            v
        };
        let mut scores: Vec<f64> = hist.clone();
        scores.push(quality_score);
        let quality_trend = linear_slope(&scores);
        let trend_str = scores
            .iter()
            .map(|s| format!("{:.0}", s))
            .collect::<Vec<_>>()
            .join("→");

        // 评估次数 (用于 NEW 判定)
        let n_evals: i64 = {
            let mut s =
                uni.prepare("SELECT COUNT(DISTINCT eval_date) FROM asset_scores WHERE symbol=?1")?;
            let mut rows = s.query_map([sym], |r| r.get::<_, i64>(0))?;
            rows.next().and_then(|r| r.ok()).unwrap_or(0)
        };

        // Lifecycle
        let (lifecycle, lifecycle_reason) =
            classify_lifecycle(quality_score, quality_trend, n_evals.max(1) as usize);

        // Confidence
        let (confidence, confidence_reason) = calc_confidence(e30.map(|e| e.3).unwrap_or(0), pf_30);
        // T-75: 用银行家舍入对齐 Python quality_scorer.py:422 round(q*c, 1)。
        // f64::round() 是半值远离零, 精确半分(如 12.25)会比 Python 多 0.1。
        let final_score = (quality_score * confidence * 10.0).round_ties_even() / 10.0;

        let breakdown = format!(
            "PF={:.2}→{:.0}(25%) Exp={:+.2}%→{:.0}(20%) Stab={:.2}→{:.0}(20%) \
             Alpha={:+.2}→{:.0}(15%) MFE/MAE={:.2}→{:.0}(10%) Div={:.2}→{:.0}(10%)",
            pf_primary,
            pf_norm,
            exp_30,
            exp_norm,
            stability,
            stability_norm,
            decay,
            recent_alpha_norm,
            mfe_mae_ratio,
            mfe_mae_norm,
            1.0 - correlation,
            diversification_norm
        );

        uni.execute(
            "INSERT OR REPLACE INTO asset_scores (symbol, eval_date, \
             pf_30d, pf_60d, pf_90d, expectancy_30d, expectancy_60d, expectancy_90d, \
             stability, mae_30d, mfe_30d, decay_score, correlation, \
             pf_norm, expectancy_norm, stability_norm, recent_alpha_norm, \
             mfe_mae_norm, diversification_norm, \
             quality_score, quality_trend, trend_scores, \
             lifecycle, lifecycle_reason, confidence, confidence_reason, \
             final_score, state, score_breakdown) \
             VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17,?18,?19, \
                     ?20,?21,?22,?23,?24,?25,?26,?27,?28,?29)",
            params![
                sym,
                eval_date,
                pf_30,
                pf_60,
                pf_90,
                exp_30,
                exp_60,
                exp_90,
                stability,
                mae_30,
                mfe_30,
                decay,
                correlation,
                pf_norm,
                exp_norm,
                stability_norm,
                recent_alpha_norm,
                mfe_mae_norm,
                diversification_norm,
                (quality_score * 10.0).round() / 10.0,
                (quality_trend * 100.0).round() / 100.0,
                trend_str,
                lifecycle,
                lifecycle_reason,
                confidence,
                confidence_reason,
                final_score,
                "ACTIVE",
                breakdown,
            ],
        )?;
        n += 1;
    }

    println!(
        "[Score] eval_date={}  写入 {} 个标的的 asset_scores",
        eval_date, n
    );
    Ok(())
}

/// 0~100 归一化 (与 Python _normalize 同式, 含 clamp)
fn norm100(v: f64, low: f64, high: f64) -> f64 {
    if high == low {
        return 50.0;
    }
    let x = (v - low) / (high - low) * 100.0;
    x.max(0.0).min(100.0)
}

/// 等权线性回归斜率 (x = 0..n-1)
fn linear_slope(y: &[f64]) -> f64 {
    let n = y.len();
    if n < 2 {
        return 0.0;
    }
    let nf = n as f64;
    let mx = (nf - 1.0) / 2.0;
    let my = y.iter().sum::<f64>() / nf;
    let mut num = 0.0f64;
    let mut den = 0.0f64;
    for (i, &v) in y.iter().enumerate() {
        let dx = i as f64 - mx;
        num += dx * (v - my);
        den += dx * dx;
    }
    if den == 0.0 {
        0.0
    } else {
        num / den
    }
}

/// 生命周期 7 态分类 (严格复刻 Python _classify_lifecycle 的判定顺序)
fn classify_lifecycle(q: f64, g: f64, n_evals: usize) -> (&'static str, String) {
    if n_evals < 2 {
        return (
            "NEW",
            format!(
                "Q={:.0} evals={}(<2) → 数据不足, 新标的/WARM-UP",
                q, n_evals
            ),
        );
    }
    let is_high = q >= 65.0;
    let is_mid = (45.0..65.0).contains(&q);
    let is_low = q < 45.0;
    let is_strong_up = g >= 3.0;
    let is_up = g >= 1.0;
    let is_flat = -3.0 < g && g < 1.0;
    let is_down = g <= -3.0;
    let r = |s: &'static str, d: &str| (s, format!("Q={:.0} G={:+.1} → {}", q, g, d));

    if is_high && (is_strong_up || is_up) {
        return r("RISING", "高分+上升=最强状态");
    }
    if is_high && is_flat {
        return r("MATURE", "高分+平坦=成熟稳定");
    }
    if is_high && is_down {
        return r("DECAYING", "高分+下降=优势减弱");
    }
    if is_mid && (is_strong_up || is_up) {
        return r("RISING", "中分+上升=候选进入区");
    }
    if is_mid && is_flat {
        return r("MATURE", "中分+平坦=稳定");
    }
    if is_mid && is_down {
        return r("DECAYING", "中分+下降=走弱");
    }
    if is_low && (is_up || is_strong_up) {
        return r("EMERGING", "低分但改善=涌现");
    }
    if is_low && (is_flat || is_down) {
        return r("WEAK", "低分+恶化=淘汰");
    }
    r("WEAK", "默认弱")
}

/// 置信度 (4 个扣减因子, 与 Python _calc_confidence 同式)
fn calc_confidence(n_trades: i64, pf: f64) -> (f64, String) {
    let mut c = 1.0f64;
    let mut reasons: Vec<String> = Vec::new();
    if n_trades < 10 {
        c *= 0.6;
        reasons.push(format!("交易数{}<10", n_trades));
    } else if n_trades < 30 {
        let ratio = (n_trades - 10) as f64 / 20.0;
        c *= 0.6 + 0.4 * ratio;
    }
    // 30D 窗口覆盖 30 天 >= min_days(30), 不触发
    if pf > 999.0 || pf.is_infinite() {
        c *= 0.7; // 1.0 - inf_pf_penalty(0.3)
        reasons.push("PF=inf(全赢无亏)".to_string());
    }
    c = c.max(0.3).min(1.0);
    let reason = if reasons.is_empty() {
        "充分置信".to_string()
    } else {
        reasons.join("; ")
    };
    ((c * 100.0).round() / 100.0, reason)
}

/// 加载某标的的 (ts_ms, close) 序列 —— **不做 ts 去重**
///
/// Python `_calc_correlation._get_sym_rows` 直接按候选名查库后 `ORDER BY ts` 返回,
/// 而库里同一标的常以 `XYZ-XXX` 与 `XXX` 两种名字各存一份 → **ts 序列天然含重复**。
/// Python 后续 `set_index('ts')` + `join(how='inner')` 在重复索引上会产生笛卡尔积,
/// 这与"先去重再算"的结果不同 (实测 XYZ-AAOI: 去重 0.619 vs Python 0.470)。
/// 要与 Python 对齐就必须原样保留重复项。
fn load_close_series(conn: &Connection, sym: &str) -> Result<Vec<(i64, f64)>> {
    let cands = symbol_candidates(sym);
    let placeholders = cands.iter().map(|_| "?").collect::<Vec<_>>().join(",");
    let sql = format!(
        "SELECT ts, close FROM ohlcv_1h WHERE symbol IN ({}) ORDER BY ts",
        placeholders
    );
    let mut stmt = conn.prepare(&sql)?;
    let params: Vec<rusqlite::types::Value> = cands
        .iter()
        .map(|c| rusqlite::types::Value::Text(c.clone()))
        .collect();
    let rows = stmt.query_map(rusqlite::params_from_iter(params), |r| {
        Ok((r.get::<_, String>(0)?, r.get::<_, f64>(1)?))
    })?;
    let mut v = Vec::new();
    for r in rows {
        let (ts, c) = r?;
        if let Some(dt) = parse_bar_ts(&ts) {
            // 不去重: 复刻 Python 的原始序列 (见函数文档)
            v.push((dt.timestamp_millis(), c));
        }
    }
    Ok(v)
}

/// 收益率序列 (对齐 Python: close.pct_change() 后 dropna)
fn pct_change(series: &[(i64, f64)]) -> Vec<(i64, f64)> {
    let mut out = Vec::with_capacity(series.len().saturating_sub(1));
    for i in 1..series.len() {
        if series[i - 1].1 != 0.0 {
            out.push((series[i].0, series[i].1 / series[i - 1].1 - 1.0));
        }
    }
    out
}

/// 按 ts 内连接后求 Pearson 相关 (对齐 Python inner join + dropna)
fn pearson_on_common(a: &[(i64, f64)], b: &[(i64, f64)]) -> Option<f64> {
    use std::collections::HashMap;
    // 按 ts 分组但**保留重复** → 复刻 pandas 在重复索引上 join 的笛卡尔积行为
    let mut am: HashMap<i64, Vec<f64>> = HashMap::new();
    for (ts, r) in a {
        am.entry(*ts).or_default().push(*r);
    }
    let mut bm: HashMap<i64, Vec<f64>> = HashMap::new();
    for (ts, r) in b {
        bm.entry(*ts).or_default().push(*r);
    }
    let mut xs = Vec::new();
    let mut ys = Vec::new();
    for (ts, av) in &am {
        if let Some(bv) = bm.get(ts) {
            for x in av {
                for y in bv {
                    xs.push(*x);
                    ys.push(*y);
                }
            }
        }
    }
    if xs.len() < 10 {
        return None;
    }
    let n = xs.len() as f64;
    let mx = xs.iter().sum::<f64>() / n;
    let my = ys.iter().sum::<f64>() / n;
    let mut num = 0.0f64;
    let mut dx2 = 0.0f64;
    let mut dy2 = 0.0f64;
    for i in 0..xs.len() {
        let dx = xs[i] - mx;
        let dy = ys[i] - my;
        num += dx * dy;
        dx2 += dx * dx;
        dy2 += dy * dy;
    }
    if dx2 <= 0.0 || dy2 <= 0.0 {
        return None;
    }
    Some(num / (dx2.sqrt() * dy2.sqrt()))
}

/// ohlcv_1h 的 symbol 候选 (对齐 Python _load_ohlcv 的四种写法)
fn symbol_candidates(sym: &str) -> Vec<String> {
    let upper = sym.trim().to_uppercase();
    let clean = upper.replace("USDT", "");
    let hl = refresh::to_hl_symbol(&clean);
    // ★ 必须走别名反解 (SMSN→SAMSUNG / SKHX→SKHYNIX), 不能简单剥 "XYZ-" 前缀 —
    //   否则候选里少了长名, 会漏掉库内以长名存储的另一批 bar (实测 SMSN 差 8.85%)
    let base = hl_client::client::from_hl_api_coin(&hl);
    let mut v = vec![hl, upper, base.clone(), format!("{}USDT", base)];
    v.sort();
    v.dedup();
    v
}

/// 毫秒时间戳 -> UTC 日期字符串 (YYYY-MM-DD)
fn ts_to_date_str(ms: i64) -> String {
    chrono::DateTime::<Utc>::from_timestamp_millis(ms)
        .map(|d| d.format("%Y-%m-%d").to_string())
        .unwrap_or_default()
}

async fn run_reconcile(limit: usize, db_trading_opt: Option<PathBuf>) -> Result<()> {
    let db_path = get_db_path("trading_log.db", db_trading_opt)?;
    reconcile::run_reconcile(limit, &db_path).await
}

// ==========================================
// 子模块 4: 选股状态机与慢速轮换 (Rotate)
// ==========================================
/// Registry decision -> trading pool -> completion stamp; retries use the same decision.
fn rotate_and_bridge(
    universe: &Connection,
    trading: &mut Connection,
    day: NaiveDate,
    force: bool,
    volumes: Option<&HashMap<String, f64>>,
) -> Result<universe_engine::registry::RotationReport> {
    let report = universe_engine::registry::run_rotation(universe, day, force, volumes)?;
    if report.due && report.converged {
        sync_pool_symbols(universe, trading, &report.production_after)?;
        universe_engine::registry::complete_rotation_bridge(universe, &report)?;
    }
    Ok(report)
}

/// 把轮换后的目标池写入 `trading_log.db` 的 `pool_symbols` —— 引擎读池的**唯一来源**
/// (`quant-core::ledger::PoolSymbolRecord::load_active_symbols`)。
///
/// 对齐 Python `trading/pool_bridge.py:138 sync_pool`, 关键在**单事务整体重写**:
/// 旧实现逐标的 commit 后才淘汰, 中途崩溃会残留新旧并集 → 已淘汰标的带旧权重复活交易
/// (权重总和可超 1.0)。这里 DELETE + 重插 + 行数校验全在一个事务内, 任一步失败即回滚。
///
/// 精度字段仅为面板展示 (`app.py` 读 config); **引擎不读它们** ——
/// Rust 侧从交易所 meta 直接取 (`AssetMeta::new(sz_decimals, ...)`)。
fn sync_pool_symbols(
    universe_conn: &Connection,
    trading_conn: &mut Connection,
    pool: &[String],
) -> Result<()> {
    if pool.is_empty() {
        anyhow::bail!("目标池为空 — 拒绝写入 (fail-closed, 保留旧池)");
    }
    let n = pool.len();
    let now_str = Utc::now().format("%Y-%m-%d %H:%M:%S").to_string();

    let tx = trading_conn.transaction()?;
    tx.execute("DELETE FROM pool_symbols", [])?;

    for (i, sym) in pool.iter().enumerate() {
        // ★ 命名转换: universe.symbols 用 `XYZ-SMSN` 这类带 DEX 前缀的 symbol,
        // 而 pool_symbols 用的是 base_asset (`SAMSUNG`) —— 两者不只是去前缀,
        // 还有别名映射 (SMSN→SAMSUNG)。直接写 symbol 会让引擎读到不存在的标的。
        let (pool_sym, step, min_qty, min_cost, prec): (String, f64, f64, f64, i64) = universe_conn
            .query_row(
                "SELECT COALESCE(base_asset, symbol), COALESCE(step_size,0.01), \
                     COALESCE(min_qty,0.01), COALESCE(min_cost,10.0), \
                     COALESCE(price_precision,2) FROM symbols WHERE symbol=?1",
                [sym],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?)),
            )
            .unwrap_or_else(|_| {
                // 无 base_asset 时退化为去 XYZ- 前缀 (仍优于原样写入)
                (
                    sym.strip_prefix("XYZ-").unwrap_or(sym).to_string(),
                    0.01,
                    0.01,
                    10.0,
                    2,
                )
            });

        // 权重 1/n, 最后一个补差 (对齐 Python, 避免浮点累加后总和不为 1)
        let each = (1.0 / n as f64 * 10000.0).round() / 10000.0;
        let w = if i == n - 1 {
            ((1.0 - each * (n as f64 - 1.0)) * 10000.0).round() / 10000.0
        } else {
            each
        };

        let cfg = format!(
            "{{\"min_cost\": {}, \"min_qty\": {}, \"price_precision\": {}, \
             \"step_size\": {}, \"weight\": {}}}",
            min_cost, min_qty, prec, step, w
        );
        tx.execute(
            "INSERT INTO pool_symbols (symbol, config, updated_at) VALUES (?1, ?2, ?3)",
            params![pool_sym, cfg, now_str],
        )?;
    }

    let cnt: i64 = tx.query_row("SELECT COUNT(*) FROM pool_symbols", [], |r| r.get(0))?;
    if cnt != n as i64 {
        anyhow::bail!("池写入校验失败: 期望 {} 行, 实际 {} — 已回滚", n, cnt);
    }
    tx.commit()?;
    println!(
        "  [Pool] 已写入生产池 {} 个标的 (单事务整体重写): {:?}",
        n, pool
    );
    Ok(())
}

/// Phase 2: 轮换决策 (+ 可选全链)
///
/// `--full` 时严格按 Python `run_daily` 的步骤顺序先补数据再轮换:
///   refresh(拉K线) → evaluate(回测→rolling_eval) → score(评分→asset_scores)
///   → features(ATR→context_features) → rotate(状态机+轮换) → 写池
///
/// 顺序不可颠倒: score 依赖 evaluate 的 rolling_eval;
/// rotate 依赖 asset_scores(一层) 与 context_features(三层链式重排)。
async fn run_rotate(
    date_opt: Option<String>,
    force: bool,
    db_universe_opt: Option<PathBuf>,
    db_trading_opt: Option<PathBuf>,
    db_opt: Option<PathBuf>,
    full: bool,
    write: bool,
    allow_deprecated_algo: bool,
) -> Result<()> {
    let should_write = write || allow_deprecated_algo;

    heartbeat::load_dotenv();
    let trading_path = get_db_path("trading_log.db", db_trading_opt.clone())?;
    let kline_path = get_db_path("hyperliquid_1h.db", db_opt.clone())?;
    let u_path = match db_universe_opt {
        Some(path) => path,
        None => {
            let project = PathBuf::from("quant/universe/universe.db");
            if project.exists() {
                project
            } else {
                get_db_path("universe.db", None)?
            }
        }
    };
    anyhow::ensure!(
        !full || should_write,
        "rotate --full writes data; pass --write explicitly"
    );
    if full {
        let eval_date = match date_opt.clone() {
            Some(d) => d,
            None => Utc::now().format("%Y-%m-%d").to_string(),
        };
        let kline_db = kline_path.clone();
        let uni_db = u_path.clone();
        println!("[Rotate --full] eval_date={}", eval_date);
        println!("  步骤 1/5 refresh  (K线 → {})", kline_db.display());
        let (n_new, failed, _) = refresh::refresh_alpha_os(&kline_db, None, true).await?;
        println!(
            "  步骤 1/5 refresh  新增 {} 根, 失败 {} 个标的",
            n_new,
            failed.len()
        );
        println!("  步骤 2/5 evaluate (→ rolling_eval)");
        run_evaluate(
            Some(eval_date.clone()),
            Some(kline_db.clone()),
            Some(uni_db.clone()),
        )?;
        println!("  步骤 3/5 score    (→ asset_scores)");
        run_score(
            Some(eval_date.clone()),
            Some(kline_db.clone()),
            Some(uni_db.clone()),
        )?;
        println!("  步骤 4/5 features (→ context_features)");
        run_features(
            Some(eval_date.clone()),
            Some(kline_db.clone()),
            Some(uni_db.clone()),
        )?;
        println!("  步骤 5/5 rotate");
    }
    let flags = if should_write {
        OpenFlags::SQLITE_OPEN_READ_WRITE
    } else {
        OpenFlags::SQLITE_OPEN_READ_ONLY
    };
    let conn = Connection::open_with_flags(&u_path, flags)
        .with_context(|| format!("未找到选股数据库: {}", u_path.display()))?;
    let today_date = match date_opt {
        Some(s) => NaiveDate::parse_from_str(&s, "%Y-%m-%d")
            .with_context(|| format!("非法日期格式: {}", s))?,
        None => chrono::Utc::now().date_naive(),
    };
    let eval_date_str = today_date.format("%Y-%m-%d").to_string();

    // 2026-09-29: 24H 成交额百分位映射 (与 Python asset_score_v2.run_scoring 同源口径)。
    // 修复前此处传 None, 流动性门禁对全部符号失效 (min_volume_percentile=50 形同虚设)。
    let kline_db = if db_opt.is_some() || kline_path.exists() {
        Some(kline_path)
    } else {
        None
    };
    let mut vol_map = match kline_db.as_ref() {
        Some(p) => {
            let kc = Connection::open_with_flags(p, OpenFlags::SQLITE_OPEN_READ_ONLY)
                .with_context(|| format!("打开 K 线库失败: {}", p.display()))?;
            Some(universe_engine::asset_score_v2::build_vol_percentile_map(
                &kc,
                &eval_date_str,
            )?)
        }
        None => None,
    };
    // 2026-09-29 第二层: HL 短代码别名补注册 (universe.symbols.base_asset 是库侧
    // 名字, 如 XYZ-SKHX -> SKHYNIX)。不补则这批符号门禁被跳过 (实测 17/119)。
    if let Some(ref mut m) = vol_map {
        let mut stmt = conn
            .prepare("SELECT symbol, base_asset FROM symbols")
            .context("读取 symbols 别名表失败")?;
        let rows = stmt
            .query_map([], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, Option<String>>(1)?))
            })
            .context("查询 symbols 别名表失败")?;
        let mut alias_rows: Vec<(String, Option<String>)> = Vec::new();
        for row in rows {
            alias_rows.push(row?);
        }
        let n_before = m.len();
        universe_engine::asset_score_v2::extend_vol_map_with_aliases(m, &alias_rows);
        println!(
            "  [gate] 别名补注册: +{} 键 (宇宙名 <- 库侧名)",
            m.len() - n_before
        );
    }

    match vol_map.as_ref() {
        Some(m) => println!(
            "  [gate] 24H 成交额映射: {} 键 (min_volume_percentile=50.0)",
            m.len()
        ),
        None => println!("  [gate] WARN: 未找到 K 线库, 成交额门禁本次不生效 (fail-open)"),
    }

    println!("================================================================");
    println!("  [xnlh-ops rotate] 选股状态机与慢速轮换 (AssetScore v2 + 14D)");
    println!("================================================================");
    let rep = if should_write {
        let mut trading =
            Connection::open_with_flags(&trading_path, OpenFlags::SQLITE_OPEN_READ_WRITE)
                .with_context(|| format!("无法打开交易库: {}", trading_path.display()))?;
        rotate_and_bridge(&conn, &mut trading, today_date, force, vol_map.as_ref())?
    } else {
        universe_engine::registry::preview_rotation(&conn, today_date, force, vol_map.as_ref())?
    };
    println!(
        "  评估日期: {} | 轮换到期: {} | 距上次: {} 天",
        rep.today, rep.due, rep.elapsed_days
    );
    println!("  当前生产池 (前): {:?}", rep.production_before);
    if rep.due {
        println!("  v2 目标池: {:?}", rep.target_pool);
        println!("  生产池调整 (后): {:?}", rep.production_after);
        println!("  动作明细: {} 项调整", rep.changes.len());
        println!(
            "  状态机收敛: {}",
            if rep.converged { "✅ 是" } else { "⚠ 否" }
        );

        if should_write && rep.converged {
            println!("  [OK] 已提交交易池并更新轮换日期。");
        }
    } else {
        println!("  [INFO] 未到 14 天轮换期，生产池保持不变。使用 --force 可强制触发。");
    }

    if !should_write {
        println!("  [PREVIEW] 只读演练：状态、交易池、轮换日期和通知均未提交。");
        return Ok(());
    }
    finalize_rotation(&conn, &trading_path, &rep, &eval_date_str).await?;
    anyhow::ensure!(
        !rep.due || rep.converged,
        "rotation did not converge; no pool completion stamp"
    );
    Ok(())
}

/// 轮换收尾三件套 — Python run_daily 同源移植 (T-OPS-06 接管前置, 2026-09-29)
///   1. 未收敛 → Telegram 告警 (Python step4_rotate 的 fail-safe 告警; Rust 原先只有 eprintln)
///   2. 面包度门禁 kv 镜像 + 周报推送 (Python step46_breadth_gate)
///   3. 选股日报 (Python step5_report → universe/report.py; 落库 daily_reports)
/// 任一步失败都不阻断轮换主体 (告警类失败本身也必须能被看见)。
async fn finalize_rotation(
    universe_conn: &rusqlite::Connection,
    trading_db_path: &std::path::Path,
    rep: &universe_engine::registry::RotationReport,
    eval_date: &str,
) -> anyhow::Result<()> {
    use universe_engine::registry::{self, BreadthMirrorOutcome};
    let http = reqwest::Client::new();

    // ---- 1. 未收敛告警 (Python: 未收敛 → 不盖章 + TelegramAlert().error) ----
    if rep.due && !rep.converged {
        eprintln!(
            "  [ROTATION] ⚠ 未完全收敛 (目标 {} 个 vs 实际 {} 个)",
            rep.target_pool.len(),
            rep.production_after.len()
        );
        let msg = registry::rotation_alert_message(rep);
        println!("  [ALERT] {}", msg.replace('\n', " | "));
        if heartbeat::send_telegram(&http, &msg).await {
            println!("  [ALERT] Telegram 告警已推送");
        } else {
            eprintln!(
                "  [ALERT] Telegram 推送失败 (未配置 token/chat?) — 告警仅落日志, 请人工复核"
            );
        }
    }

    // ---- 2. 面包度门禁 kv 镜像 + 周报 (Python step46_breadth_gate) ----
    // 引擎读的是 trading_log.db shadow_state (由 breadth --write 每日 07:15 写);
    // 这里同步的是 universe.db kv (看板/研究口径) + 周二周报推送。
    match rusqlite::Connection::open_with_flags(
        trading_db_path,
        rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY,
    ) {
        Ok(trading_conn) => {
            let state_json: String = trading_conn
                .query_row(
                    "SELECT value FROM shadow_state WHERE key='breadth_gate_state'",
                    [],
                    |r| r.get(0),
                )
                .unwrap_or_default();
            match registry::mirror_breadth_gate_state(
                universe_conn,
                &trading_conn,
                chrono::Utc::now(),
            ) {
                Ok(BreadthMirrorOutcome::Mirrored { state, day }) => {
                    println!(
                        "  [Breadth] 门禁状态已镜像至 universe.db kv ({} @ {})",
                        state,
                        day.as_deref().unwrap_or("-")
                    );
                    let msg = registry::breadth_gate_weekly_message(&state_json);
                    println!("{}", msg);
                    if !heartbeat::send_telegram(&http, &msg).await {
                        eprintln!("  [Breadth] Telegram 周报推送失败 (未配置 token/chat?)");
                    }
                }
                Ok(BreadthMirrorOutcome::Skipped { reason }) => {
                    println!("  [Breadth] 跳过镜像 (fail-closed): {}", reason);
                }
                Err(e) => {
                    eprintln!(
                        "  [Breadth] 镜像失败: {:#} — universe.db kv 保留上周状态 (引擎不受影响)",
                        e
                    );
                    let alert = format!(
                        "🚨 <b>面包度门禁 kv 镜像失败</b>: {} — universe.db kv 保留上周状态, 人工检查",
                        escape_html(&format!("{:#}", e))
                    );
                    let _ = heartbeat::send_telegram(&http, &alert).await;
                }
            }
        }
        Err(e) => {
            eprintln!(
                "  [Breadth] 打开 trading_log.db 失败 ({}), 跳过门禁镜像: {:#}",
                trading_db_path.display(),
                e
            );
        }
    }

    // ---- 3. 选股日报 (Python step5_report) ----
    match registry::generate_daily_report(universe_conn, eval_date) {
        Ok((content, counts)) => {
            println!("{}", content);
            println!(
                "  [Report] 已落库 daily_reports (production={} shadow={} decay={} quarantine={})",
                counts.production, counts.shadow, counts.decay, counts.quarantine
            );
        }
        Err(e) => {
            eprintln!("  [Report] 选股日报生成失败 (不阻断轮换主体): {:#}", e);
        }
    }
    Ok(())
}

/// 选股日报子命令 — Python universe/report.py 同源; --push 发 Telegram 摘要
async fn run_universe_report(
    date_opt: Option<String>,
    push: bool,
    db_universe_opt: Option<PathBuf>,
) -> Result<()> {
    heartbeat::load_dotenv();
    let day = date_opt.unwrap_or_else(|| chrono::Utc::now().format("%Y-%m-%d").to_string());
    let u_path = if let Some(p) = db_universe_opt {
        p
    } else {
        let p1 = PathBuf::from("quant/universe/universe.db");
        if p1.exists() {
            p1
        } else {
            detect_data_dir()?.join("universe.db")
        }
    };
    let conn = Connection::open(&u_path)
        .with_context(|| format!("未找到选股数据库: {}", u_path.display()))?;
    let (content, counts) = universe_engine::registry::generate_daily_report(&conn, &day)?;
    println!("{}", content);
    println!(
        "  [Report] production={} shadow={} decay={} quarantine={}",
        counts.production, counts.shadow, counts.decay, counts.quarantine
    );
    if push {
        let http = reqwest::Client::new();
        let msg = universe_engine::registry::universe_report_push_message(&content, &counts);
        if heartbeat::send_telegram(&http, &msg).await {
            println!("  [Report] Telegram 摘要已推送");
        } else {
            eprintln!("  [Report] Telegram 推送失败 (未配置 token/chat?)");
        }
    }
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
        Commands::Heartbeat {
            fail_threshold,
            data_dir,
        } => {
            run_heartbeat(fail_threshold, data_dir).await?;
        }
        Commands::Reconcile { limit, db_trading } => {
            run_reconcile(limit, db_trading).await?;
        }
        Commands::Rotate {
            date,
            force,
            db_universe,
            db_trading,
            db,
            full,
            write,
            allow_deprecated_algo,
        } => {
            run_rotate(
                date,
                force,
                db_universe,
                db_trading,
                db,
                full,
                write,
                allow_deprecated_algo,
            )
            .await?;
        }
        Commands::CancelAll { execute } => {
            run_cancel_all(execute).await?;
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
        Commands::SignalParity { db, symbols, out } => {
            run_signal_parity(db, &symbols, &out)?;
        }
        Commands::Features {
            date,
            db,
            db_universe,
        } => {
            run_features(date, db, db_universe)?;
        }
        Commands::Score {
            date,
            db,
            db_universe,
        } => {
            run_score(date, db, db_universe)?;
        }
        Commands::Evaluate {
            date,
            db,
            db_universe,
        } => {
            run_evaluate(date, db, db_universe)?;
        }
        Commands::SltpParity { db, symbols, out } => {
            run_sltp_parity(db, &symbols, &out)?;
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
        Commands::UniverseReport {
            date,
            push,
            db_universe,
        } => {
            run_universe_report(date, push, db_universe).await?;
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
mod pool_sync_tests {
    use super::*;

    /// (symbol, base_asset, step_size, min_qty, min_cost, price_precision)
    fn setup(universe_rows: &[(&str, &str, f64, f64, f64, i64)]) -> (Connection, Connection) {
        let u = Connection::open_in_memory().unwrap();
        u.execute_batch(
            "CREATE TABLE symbols (symbol TEXT PRIMARY KEY, base_asset TEXT, step_size REAL, \
             min_qty REAL, min_cost REAL, price_precision INTEGER);",
        )
        .unwrap();
        for (sym, base, step, mq, mc, prec) in universe_rows {
            u.execute(
                "INSERT INTO symbols VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
                params![sym, base, step, mq, mc, prec],
            )
            .unwrap();
        }
        let t = Connection::open_in_memory().unwrap();
        t.execute_batch(
            "CREATE TABLE pool_symbols (symbol TEXT PRIMARY KEY, config TEXT, updated_at TEXT);",
        )
        .unwrap();
        (u, t)
    }

    fn rotation_fixture() -> (Connection, Connection) {
        let (u, t) = setup(&[
            ("XYZ-A", "A", 0.01, 0.01, 10., 2),
            ("XYZ-B", "B", 0.01, 0.01, 10., 2),
        ]);
        u.execute_batch("ALTER TABLE symbols ADD COLUMN state TEXT;
            ALTER TABLE symbols ADD COLUMN state_since TEXT;
            ALTER TABLE symbols ADD COLUMN status TEXT;
            UPDATE symbols SET state='SHADOW',state_since='',status='ACTIVE';
            UPDATE symbols SET state='PRODUCTION' WHERE symbol='XYZ-B';
            CREATE TABLE asset_scores(symbol TEXT,eval_date TEXT,expectancy_30d REAL,pf_30d REAL);
            CREATE TABLE rolling_eval(symbol TEXT,eval_date TEXT,window TEXT,win_rate REAL,mdd REAL,expectancy REAL,pf REAL,trades INTEGER);
            CREATE TABLE context_features(symbol TEXT,eval_date TEXT,atr_pct REAL);").unwrap();
        for date in ["2026-11-01", "2026-11-02"] {
            for (sym, e, pf, wr) in [("XYZ-A", 2., 2., 0.8), ("XYZ-B", 0.2, 1.1, 0.4)] {
                u.execute(
                    "INSERT INTO asset_scores VALUES(?1,?2,?3,?4)",
                    params![sym, date, e, pf],
                )
                .unwrap();
                u.execute(
                    "INSERT INTO rolling_eval VALUES(?1,?2,'30D',?3,1,?4,?5,20)",
                    params![sym, date, wr, e, pf],
                )
                .unwrap();
            }
        }
        t.execute("INSERT INTO pool_symbols VALUES('OLD','{}',NULL)", [])
            .unwrap();
        (u, t)
    }

    #[test]
    fn data_clock_rotation_preview_works_on_a_readonly_connection() {
        let (u, _t) = rotation_fixture();
        u.execute_batch("PRAGMA query_only=ON").unwrap();
        let report = universe_engine::registry::preview_rotation(
            &u,
            NaiveDate::from_ymd_opt(2026, 11, 5).unwrap(),
            false,
            None,
        )
        .unwrap();
        assert!(report.due && report.converged);
        assert_eq!(
            u.query_row("SELECT state FROM symbols WHERE symbol='XYZ-B'", [], |r| {
                r.get::<_, String>(0)
            })
            .unwrap(),
            "PRODUCTION"
        );
        assert!(universe_engine::registry::get_last_rotation_date(&u)
            .unwrap()
            .is_none());
    }

    #[test]
    fn data_clock_rotation_bridge_retry_uses_the_frozen_decision() {
        let (u, mut t) = rotation_fixture();
        let day = NaiveDate::from_ymd_opt(2026, 11, 5).unwrap();
        t.execute_batch("CREATE TRIGGER reject_new_pool BEFORE INSERT ON pool_symbols BEGIN SELECT RAISE(ABORT,'bridge unavailable'); END;").unwrap();
        assert!(rotate_and_bridge(&u, &mut t, day, false, None).is_err());
        assert!(universe_engine::registry::get_last_rotation_date(&u)
            .unwrap()
            .is_none());
        assert_eq!(
            t.query_row("SELECT symbol FROM pool_symbols", [], |r| r
                .get::<_, String>(0))
                .unwrap(),
            "OLD"
        );
        let transitions: i64 = u
            .query_row("SELECT COUNT(*) FROM state_log", [], |r| r.get(0))
            .unwrap();
        u.execute_batch("DROP TABLE asset_scores").unwrap(); // Retry must not rescore changed inputs.
        t.execute_batch("DROP TRIGGER reject_new_pool").unwrap();
        let report = rotate_and_bridge(&u, &mut t, day.succ_opt().unwrap(), false, None).unwrap();
        assert_eq!(report.today, "2026-11-05");
        assert_eq!(
            t.query_row("SELECT symbol FROM pool_symbols", [], |r| r
                .get::<_, String>(0))
                .unwrap(),
            "A"
        );
        assert_eq!(
            u.query_row("SELECT COUNT(*) FROM state_log", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            transitions
        );
        assert_eq!(
            universe_engine::registry::get_last_rotation_date(&u)
                .unwrap()
                .as_deref(),
            Some("2026-11-05")
        );
        assert!(
            !universe_engine::registry::run_rotation(&u, day.succ_opt().unwrap(), false, None)
                .unwrap()
                .due
        );
    }
    #[test]
    fn data_clock_rotation_crash_after_bridge_before_stamp_is_retryable() {
        let (u, mut t) = rotation_fixture();
        let day = NaiveDate::from_ymd_opt(2026, 11, 5).unwrap();
        u.execute_batch(
            "CREATE TABLE kv(k TEXT PRIMARY KEY,v TEXT);
            CREATE TRIGGER reject_stamp BEFORE INSERT ON kv WHEN NEW.k='last_rotation_date'
            BEGIN SELECT RAISE(ABORT,'stamp unavailable'); END;",
        )
        .unwrap();
        assert!(rotate_and_bridge(&u, &mut t, day, false, None).is_err());
        assert_eq!(
            t.query_row("SELECT symbol FROM pool_symbols", [], |r| r
                .get::<_, String>(0))
                .unwrap(),
            "A"
        );
        assert!(universe_engine::registry::get_last_rotation_date(&u)
            .unwrap()
            .is_none());
        assert_eq!(
            u.query_row(
                "SELECT COUNT(*) FROM kv WHERE k='rust_rotation_bridge_pending_v1'",
                [],
                |r| r.get::<_, i64>(0)
            )
            .unwrap(),
            1
        );
        u.execute_batch("DROP TRIGGER reject_stamp; DROP TABLE asset_scores;")
            .unwrap();
        rotate_and_bridge(&u, &mut t, day, false, None).unwrap();
        assert_eq!(
            u.query_row(
                "SELECT COUNT(*) FROM kv WHERE k='rust_rotation_bridge_pending_v1'",
                [],
                |r| r.get::<_, i64>(0)
            )
            .unwrap(),
            0
        );
        assert_eq!(
            u.query_row("SELECT COUNT(*) FROM state_log", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            2
        );
    }
    #[test]
    fn data_clock_rotation_audit_failure_rolls_back_the_registry_decision() {
        let (u, _t) = rotation_fixture();
        u.execute_batch("CREATE TABLE state_log(id INTEGER PRIMARY KEY,symbol TEXT,from_state TEXT,to_state TEXT,reason TEXT,timestamp TEXT);
            CREATE TRIGGER reject_audit BEFORE INSERT ON state_log BEGIN SELECT RAISE(ABORT,'audit unavailable'); END;").unwrap();
        assert!(universe_engine::registry::run_rotation(
            &u,
            NaiveDate::from_ymd_opt(2026, 11, 5).unwrap(),
            false,
            None
        )
        .is_err());
        assert_eq!(
            u.query_row("SELECT state FROM symbols WHERE symbol='XYZ-B'", [], |r| {
                r.get::<_, String>(0)
            })
            .unwrap(),
            "PRODUCTION"
        );
        assert_eq!(
            u.query_row("SELECT state FROM symbols WHERE symbol='XYZ-A'", [], |r| {
                r.get::<_, String>(0)
            })
            .unwrap(),
            "SHADOW"
        );
        assert!(universe_engine::registry::get_last_rotation_date(&u)
            .unwrap()
            .is_none());
    }
    #[test]
    fn data_clock_rotation_pending_drift_is_not_silently_completed() {
        let (u, mut t) = rotation_fixture();
        let day = NaiveDate::from_ymd_opt(2026, 11, 5).unwrap();
        let report = universe_engine::registry::run_rotation(&u, day, false, None).unwrap();
        u.execute(
            "UPDATE symbols SET state='PRODUCTION' WHERE symbol='XYZ-B'",
            [],
        )
        .unwrap();
        assert!(rotate_and_bridge(&u, &mut t, day, false, None).is_err());
        assert!(universe_engine::registry::complete_rotation_bridge(&u, &report).is_err());
        assert_eq!(
            t.query_row("SELECT symbol FROM pool_symbols", [], |r| r
                .get::<_, String>(0))
                .unwrap(),
            "OLD"
        );
    }
    #[test]
    fn data_clock_rotation_empty_target_keeps_the_existing_pool() {
        let (u, _t) = rotation_fixture();
        u.execute("DELETE FROM asset_scores", []).unwrap();
        assert!(universe_engine::registry::run_rotation(
            &u,
            NaiveDate::from_ymd_opt(2026, 11, 5).unwrap(),
            false,
            None
        )
        .is_err());
        assert_eq!(
            u.query_row("SELECT state FROM symbols WHERE symbol='XYZ-B'", [], |r| {
                r.get::<_, String>(0)
            })
            .unwrap(),
            "PRODUCTION"
        );
        assert!(universe_engine::registry::get_last_rotation_date(&u)
            .unwrap()
            .is_none());
    }
    #[test]
    fn data_clock_rotation_must_not_stamp_before_trading_pool_commit() {
        let (u, mut t) = rotation_fixture();
        let day = NaiveDate::from_ymd_opt(2026, 11, 5).unwrap();
        let report = universe_engine::registry::run_rotation(&u, day, false, None).unwrap();
        assert!(report.converged);
        assert_eq!(report.production_after, vec!["XYZ-A".to_string()]);
        t.execute_batch("CREATE TRIGGER reject_new_pool BEFORE INSERT ON pool_symbols BEGIN SELECT RAISE(ABORT,'injected bridge failure'); END;").unwrap();
        assert!(sync_pool_symbols(&u, &mut t, &report.production_after).is_err());
        assert_eq!(
            t.query_row("SELECT symbol FROM pool_symbols", [], |r| r
                .get::<_, String>(0))
                .unwrap(),
            "OLD"
        );
        assert!(
            universe_engine::registry::get_last_rotation_date(&u)
                .unwrap()
                .is_none(),
            "bridge failure must leave the rotation due, rather than freeze it for 14 days"
        );
    }

    #[test]
    fn test_sync_pool_converts_xyz_symbol_to_base_asset() {
        // ★ 关键转换: universe 侧是 `XYZ-SMSN`, pool_symbols 侧必须是 `SAMSUNG`
        // (不只是去前缀, 还有别名映射)。写错格式引擎会读不到标的。
        let (u, mut t) = setup(&[
            ("XYZ-SMSN", "SAMSUNG", 0.001, 0.001, 10.0, 3),
            ("XYZ-KORU", "KORU", 0.1, 0.1, 10.0, 5),
        ]);
        let pool = vec!["XYZ-SMSN".to_string(), "XYZ-KORU".to_string()];
        sync_pool_symbols(&u, &mut t, &pool).unwrap();

        let syms: Vec<String> = t
            .prepare("SELECT symbol FROM pool_symbols ORDER BY symbol")
            .unwrap()
            .query_map([], |r| r.get(0))
            .unwrap()
            .map(|x| x.unwrap())
            .collect();
        assert_eq!(syms, vec!["KORU".to_string(), "SAMSUNG".to_string()]);
    }

    #[test]
    fn test_sync_pool_writes_all_with_equal_weights() {
        let (u, mut t) = setup(&[
            ("XYZ-NBIS", "NBIS", 0.01, 0.01, 10.0, 4),
            ("XYZ-ORCL", "ORCL", 0.001, 0.001, 10.0, 3),
        ]);
        let pool = vec!["XYZ-NBIS".to_string(), "XYZ-ORCL".to_string()];
        sync_pool_symbols(&u, &mut t, &pool).unwrap();

        let n: i64 = t
            .query_row("SELECT COUNT(*) FROM pool_symbols", [], |r| r.get(0))
            .unwrap();
        assert_eq!(n, 2);
        let cfg: String = t
            .query_row(
                "SELECT config FROM pool_symbols WHERE symbol='NBIS'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert!(
            cfg.contains("\"weight\": 0.5"),
            "权重应为 1/2, 实得: {}",
            cfg
        );
    }

    #[test]
    fn test_sync_pool_rewrite_leaves_no_residue() {
        // P0 回归: Python 注释明载 —— 旧实现逐标的 commit 后才淘汰, 中途崩溃会残留
        // 新旧并集 → 已淘汰标的带旧权重复活交易 (权重总和可超 1.0)。
        // 整体重写后必须一行不剩。
        let (u, mut t) = setup(&[
            ("XYZ-A", "A", 0.01, 0.01, 10.0, 2),
            ("XYZ-B", "B", 0.01, 0.01, 10.0, 2),
            ("XYZ-C", "C", 0.01, 0.01, 10.0, 2),
            ("XYZ-D", "D", 0.01, 0.01, 10.0, 2),
            ("XYZ-E", "E", 0.01, 0.01, 10.0, 2),
        ]);
        let five: Vec<String> = ["XYZ-A", "XYZ-B", "XYZ-C", "XYZ-D", "XYZ-E"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        sync_pool_symbols(&u, &mut t, &five).unwrap();
        let n5: i64 = t
            .query_row("SELECT COUNT(*) FROM pool_symbols", [], |r| r.get(0))
            .unwrap();
        assert_eq!(n5, 5);

        let three: Vec<String> = ["XYZ-A", "XYZ-B", "XYZ-C"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        sync_pool_symbols(&u, &mut t, &three).unwrap();
        let n3: i64 = t
            .query_row("SELECT COUNT(*) FROM pool_symbols", [], |r| r.get(0))
            .unwrap();
        assert_eq!(n3, 3, "重写后应只剩 3 行");
        let d: i64 = t
            .query_row(
                "SELECT COUNT(*) FROM pool_symbols WHERE symbol='D'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(d, 0, "已淘汰标的 D 不得残留");
    }

    #[test]
    fn test_sync_pool_rejects_empty_pool() {
        let (u, mut t) = setup(&[("XYZ-A", "A", 0.01, 0.01, 10.0, 2)]);
        assert!(
            sync_pool_symbols(&u, &mut t, &[]).is_err(),
            "空池必须 fail-closed, 保留旧池"
        );
    }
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
