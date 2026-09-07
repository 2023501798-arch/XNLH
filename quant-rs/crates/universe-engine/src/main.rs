//! universe-engine CLI — 控制台直跑选拔榜单
//! 用法: cargo run --release -p universe-engine -- --db quant/data/hyperliquid_1h.db --top 15

use anyhow::{Context, Result};
use clap::Parser;
use std::path::PathBuf;
use std::time::Instant;
use universe_engine::{
    load_lookback, load_meta_categories, select_universe, write_json, LOOKBACK_DAYS_DEFAULT,
    TOP_DEFAULT,
};

const DEFAULT_DB_PATH: &str = "quant/data/hyperliquid_1h.db";
const DEFAULT_META_PATH: &str = "quant/data/hl_meta.json";

#[derive(Parser, Debug)]
#[command(
    name = "universe-engine",
    about = "XNLH — Rust 原生选股引擎 (截面流动性过滤 + 双模态策略打分 → Top N 资产池)"
)]
struct Args {
    /// SQLite K 线数据库路径
    #[arg(long, default_value = DEFAULT_DB_PATH)]
    db: PathBuf,

    /// 元数据文件 (hl_meta.json, 提供标的分类与在市白名单)
    #[arg(long, default_value = DEFAULT_META_PATH)]
    meta: PathBuf,

    /// 资产池容量 (Top N)
    #[arg(long, default_value_t = TOP_DEFAULT)]
    top: usize,

    /// 回看天数 (1H bars)
    #[arg(long, default_value_t = LOOKBACK_DAYS_DEFAULT)]
    days: i64,

    /// 可选: 结果导出为 universe_hyperliquid.json 兼容配置的输出路径
    #[arg(long)]
    output: Option<PathBuf>,
}

fn run(args: &Args) -> Result<()> {
    let t0 = Instant::now();
    let meta = load_meta_categories(&args.meta)
        .with_context(|| format!("加载元数据失败: {:?}", args.meta))?;
    println!(
        "[meta] {:?}: 在市标的 {} 只 (is_delisted=false)",
        args.meta,
        meta.len()
    );

    let series = load_lookback(&args.db, &meta, args.days)
        .with_context(|| format!("装载 K 线失败: {:?}", args.db))?;
    println!(
        "[load] {:?}: 装载 {} 标的近 {} 天 1H K 线 ({:.1}ms)",
        args.db,
        series.len(),
        args.days,
        t0.elapsed().as_secs_f64() * 1000.0
    );

    let t1 = Instant::now();
    let result = select_universe(series, args.top);
    let compute_ms = t1.elapsed().as_secs_f64() * 1000.0;

    println!("{}", "=".repeat(96));
    println!(
        "  XNLH universe-engine 选拔榜  [{}]  扫描 {} | 门禁剔除 {} | 入池 {}",
        result.selection_utc,
        result.scanned,
        result.gated.len(),
        result.pool.len()
    );
    println!("{}", "=".repeat(96));
    println!(
        "  {:<4} {:<14} {:<12} {:>14} {:>8} {:>9} {:>7} {:>7}",
        "#", "标的", "类别", "成交额/24h", "ATR%", "动量72h", "ER", "综合分"
    );
    println!("  {}", "-".repeat(92));
    for (i, e) in result.pool.iter().enumerate() {
        println!(
            "  {:<4} {:<14} {:<12} {:>14.0} {:>7.2} {:>8.2}% {:>7.3} {:>7.4}",
            i + 1,
            e.symbol,
            e.category,
            e.metrics.usd_24h,
            e.metrics.atr_pct,
            e.metrics.momentum_72h * 100.0,
            e.metrics.efficiency_ratio,
            e.score
        );
    }
    if !result.gated.is_empty() {
        println!("  -- 门禁剔除明细 (前 12 / 共 {}) --", result.gated.len());
        for (sym, reason) in result.gated.iter().take(12) {
            println!("     {:<14} {}", sym, reason);
        }
    }
    println!("{}", "=".repeat(96));
    println!("  指标计算耗时: {:.1}ms (Rayon 并行)", compute_ms);

    if let Some(out) = &args.output {
        write_json(&result, out, 5)
            .with_context(|| format!("写出配置失败: {:?}", out))?;
        println!("  配置已写出: {:?} (universe_hyperliquid.json 兼容)", out);
    }
    Ok(())
}

fn main() -> std::process::ExitCode {
    let args = Args::parse();
    match run(&args) {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("FATAL: {e:#}");
            std::process::ExitCode::FAILURE
        }
    }
}
