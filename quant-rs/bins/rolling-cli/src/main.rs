use anyhow::{Context, Result};
use clap::Parser;
use portfolio_engine::rolling::{
    parse_breadth_gate_windows, run_rolling_backtest_with_strategy, RollingSummary,
};
use serde::Deserialize;
use std::collections::BTreeMap;
use std::fs::File;
use std::io::BufReader;
use std::path::{Path, PathBuf};
use std::time::Instant;

#[derive(Parser, Debug)]
#[command(
    name = "rolling-cli",
    about = "XNLH — 工业级动态滚动选股闭环回测引擎 (14天无前视窗口 + 组合引擎串联)"
)]
struct Args {
    /// K 线数据库路径 (默认 alpha_os.db)
    #[arg(long, default_value = "quant/data/alpha_os.db")]
    db: PathBuf,

    /// 选股池配置 JSON 路径 (默认 universe_rolling_v2.json)
    #[arg(long, default_value = "quant/data/universe_rolling_v2.json")]
    pools: PathBuf,

    /// 生产池容量 (Top N)
    #[arg(long, default_value_t = 5)]
    pool: usize,

    /// 每期回测窗口天数
    #[arg(long, default_value_t = 14)]
    days: i64,

    /// 起始本金 (U)
    #[arg(long, default_value_t = 500.0)]
    capital: f64,

    /// 回测模式: benchmark (对齐官方 +9.07% 基线) 或 portfolio (接入真实共享保证金引擎)
    #[arg(long, default_value = "benchmark")]
    mode: String,

    /// 评估策略标识 (Universe Evaluator 插件化解耦)
    #[arg(long, default_value = "momentum_breakout_v20")]
    strategy: String,

    /// 组合模式下开启实盘同源日桶去重 (每标的单日仅限开仓一笔)
    #[arg(long)]
    daily_bucket: bool,

    /// 开启面包度见顶拐点门禁过滤 (在门禁生效周期自动空仓避险)
    #[arg(long)]
    breadth_gate: bool,

    /// Explicit versioned window snapshot; required with --breadth-gate.
    #[arg(long)]
    breadth_windows: Option<PathBuf>,

    /// 以 JSON 格式输出完整总结
    #[arg(long)]
    json: bool,
}

#[derive(Deserialize)]
#[serde(untagged)]
enum PoolItem {
    Simple(String),
    Detailed { symbol: String },
}

fn load_pools_json(path: &Path) -> Result<BTreeMap<String, Vec<String>>> {
    let file = File::open(path).with_context(|| format!("无法读取选股池 JSON: {:?}", path))?;
    let reader = BufReader::new(file);
    let raw: BTreeMap<String, Vec<PoolItem>> = serde_json::from_reader(reader)?;

    let mut out = BTreeMap::new();
    for (date, items) in raw {
        let syms: Vec<String> = items
            .into_iter()
            .map(|item| match item {
                PoolItem::Simple(s) => s,
                PoolItem::Detailed { symbol } => symbol,
            })
            .collect();
        out.insert(date, syms);
    }
    Ok(out)
}

fn print_report(summary: &RollingSummary, pool_size: usize, forward_days: i64, mode: &str) {
    println!();
    println!("{}", "=".repeat(100));
    println!("  Rolling Backtest Report (Rust Supercomputing Core)");
    println!(
        "  Mode: {} | Strategy: {} | Pool: Top {} | Window: {}D | v2.0 (SL 3%, Trail 1.5%, TP 8%, 2x, reentry_block)",
        mode.to_uppercase(),
        summary.strategy_id,
        pool_size,
        forward_days
    );
    println!("{}", "=".repeat(100));

    println!("\n  Initial Capital:     {:.2}U", summary.initial_capital);
    println!("  Final Equity:        {:.2}U", summary.final_equity);
    println!("  Total PnL:           {:+.2}U", summary.total_pnl);
    println!("  Total Return:        {:+.2}%", summary.total_ret_pct);
    println!("  Annualized Return:   {:+.2}%", summary.ann_ret_pct);
    println!("  Max Drawdown:        {:.2}%", summary.mdd_pct);
    println!("  Sharpe:              {:.3}", summary.sharpe);
    println!("  Calmar:              {:.2}", summary.calmar);
    println!("  Periods:             {}", summary.n_periods);
    println!(
        "  Win/Lose Periods:    {}/{}",
        summary.n_pos_periods, summary.n_neg_periods
    );
    println!("  Total Trades:        {}", summary.total_trades);
    println!("  Symbols Used:        {}", summary.symbols_used);

    println!("\n  Period Details:");
    println!(
        "    {:>3} {:12} {:>8} {:>10} {:>6} {:>6} {:>20} {:>20}",
        "P", "Date", "WeekRet", "Equity", "Assets", "Trades", "New", "Dropped"
    );
    println!("    {}", "-".repeat(95));
    for p in &summary.periods {
        let new_str = if p.new_in.is_empty() {
            "-".to_string()
        } else {
            p.new_in
                .iter()
                .take(3)
                .cloned()
                .collect::<Vec<_>>()
                .join(",")
        };
        let drop_str = if p.dropped.is_empty() {
            "-".to_string()
        } else {
            p.dropped
                .iter()
                .take(3)
                .cloned()
                .collect::<Vec<_>>()
                .join(",")
        };
        println!(
            "    {:3} {:12} {:+7.2}% {:10.2}U {:6} {:6} {:20} {:20}",
            p.period_id,
            p.eval_date,
            p.week_ret * 100.0,
            p.equity_end,
            p.traded_symbols.len(),
            p.total_trades,
            new_str,
            drop_str
        );
    }
    println!("{}", "=".repeat(100));
}

fn main() -> Result<()> {
    let args = Args::parse();
    let t0 = Instant::now();

    if !args.json {
        println!("{}", "=".repeat(100));
        println!("  Standard Rolling Backtest (Rust Engine — No Look-Ahead)");
        println!(
            "  Mode:      {} (Pool Top {}, Window {}D, {}U, 2x leverage)",
            args.mode.to_uppercase(),
            args.pool,
            args.days,
            args.capital
        );
        println!("  Data DB:   {:?}", args.db);
        println!("  Pools JSON: {:?}", args.pools);
        if args.daily_bucket {
            println!("  Daily Bucket: ON (每标的单日仅限一笔开仓)");
        }
        if args.breadth_gate {
            println!("  Breadth Gate: ON (见顶急坠期自动空仓避险)");
        }
        println!("{}", "=".repeat(100));
    }

    let pools = load_pools_json(&args.pools)?;

    let windows = args
        .breadth_windows
        .as_ref()
        .map(|path| -> Result<_> { parse_breadth_gate_windows(&std::fs::read_to_string(path)?) })
        .transpose()?;
    let summary = run_rolling_backtest_with_strategy(
        &args.db,
        &pools,
        args.pool,
        args.days,
        args.capital,
        &args.mode,
        args.daily_bucket,
        args.breadth_gate,
        None,
        None,
        windows.as_deref(),
        Some(&args.strategy),
    )?;

    let elapsed = t0.elapsed();

    if args.json {
        let json_str = serde_json::to_string_pretty(&summary)?;
        println!("{}", json_str);
    } else {
        print_report(&summary, args.pool, args.days, &args.mode);
        println!(
            "  [性能] 全流程回测执行耗时: {:.2}ms",
            elapsed.as_secs_f64() * 1000.0
        );
    }

    Ok(())
}
