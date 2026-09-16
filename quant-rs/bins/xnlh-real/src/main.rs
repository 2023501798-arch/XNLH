mod alert;
mod breaker;
mod config;
mod db;
mod engine;
mod gate;
mod lock;
mod pool;

use clap::Parser;
use config::{calculate_params_hash, AppConfig};
use engine::RealTradingEngine;
use hl_client::{Broker, HlClient, NullBroker};
use lock::ProcessLock;
use pool::SqliteUniversePool;
use signal_builder::{BreakoutFactor, SignalFactor};
use std::sync::Arc;
use std::time::Duration;
use tokio::time::sleep;

#[derive(Parser, Debug)]
#[command(name = "xnlh-real", about = "XNLH — 官方实盘执行引擎 (100% Rust)")]
struct Cli {
    /// 运行单周期后退出 (用于 CI 验证与调试)
    #[arg(long)]
    once: bool,

    /// 模拟执行 (不向 Hyperliquid 发送真实买卖报单)
    #[arg(long)]
    dry_run: bool,
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    println!("============================================================");
    println!("  XNLH Real Trading Engine (Rust Production Binary)");
    println!("============================================================");

    let param_hash = calculate_params_hash();
    println!("[Config] Single Source of Truth Param Hash: {}", param_hash);
    println!(
        "[Config] Baseline: body={:.2}, wick={:.2}, hold={}h | sl={:.1}%, be={:.1}%(buf={:.3}%), trail={:.1}%, tp={:.1}% | fee={:.6} | mdd={:.0}%, dl={:.0}%, consec={}, cool={}h",
        config::BODY_THRESHOLD, config::WICK_THRESHOLD, config::MAX_HOLD_HOURS,
        config::FIXED_SL * 100.0, config::BE_THRESHOLD * 100.0, config::BE_BUFFER * 100.0, config::TRAILING_SL * 100.0, config::TAKE_PROFIT * 100.0,
        config::FEE_TAKER, config::MAX_DRAWDOWN_LIMIT * 100.0, config::DAILY_LOSS_LIMIT * 100.0, config::CONSECUTIVE_LOSS_LIMIT, config::COOLDOWN_HOURS
    );

    let cli = Cli::parse();
    let mut app_cfg = AppConfig::load();
    if cli.dry_run {
        app_cfg.dry_run = true;
    }

    if app_cfg.dry_run {
        println!("[Mode] DRY RUN MODE ACTIVE (No orders will be placed)");
    } else {
        println!("[Mode] REAL LIVE PRODUCTION MODE");
    }

    let lock_path = app_cfg.data_dir.join("real_engine.lock");
    let _lock = match ProcessLock::acquire(&lock_path) {
        Ok(l) => {
            println!("[Lock] Acquired exclusive process lock: {}", lock_path.display());
            l
        }
        Err(e) => {
            eprintln!("[Lock] Fatal: {}", e);
            std::process::exit(1);
        }
    };

    let db_path = app_cfg.data_dir.join("trading_log.db");
    println!("[DB] Connecting to database: {}", db_path.display());
    let conn = db::open_db(&db_path)?;

    // 组装因子与选股池 (Trait 解耦)
    let factor = BreakoutFactor {
        hold_hours: config::MAX_HOLD_HOURS,
        wick_threshold: config::WICK_THRESHOLD,
        body_threshold: config::BODY_THRESHOLD,
        enable_sweep: config::ENABLE_SWEEP,
    };
    let pool = SqliteUniversePool;

    println!("[HL] Initializing Hyperliquid Client from environment...");
    match HlClient::from_env().await {
        Ok(hl) => {
            println!("[Engine] Assembling engine with Factor: {}, Broker: Hyperliquid", factor.name());
            let engine = RealTradingEngine::new(Arc::new(hl), factor, pool, conn, &app_cfg).await?;
            run_loop(engine, cli.once, app_cfg.poll_interval_secs).await?;
        }
        Err(e) => {
            if app_cfg.dry_run {
                println!("[HL] Notice: Credentials not found ({}), running with NullBroker in DRY-RUN mode.", e);
                println!("[Engine] Assembling engine with Factor: {}, Broker: NullBroker", factor.name());
                let engine = RealTradingEngine::new(Arc::new(NullBroker), factor, pool, conn, &app_cfg).await?;
                run_loop(engine, cli.once, app_cfg.poll_interval_secs).await?;
            } else {
                eprintln!("[HL] Fatal: Failed to initialize Hyperliquid client: {}", e);
                std::process::exit(1);
            }
        }
    }

    Ok(())
}

async fn run_loop<B: Broker, F: SignalFactor, P: pool::UniversePool>(
    mut engine: RealTradingEngine<B, F, P>,
    once: bool,
    poll_interval_secs: u64,
) -> anyhow::Result<()> {
    println!("[Loop] Engine successfully initialized. Entering main event loop.");

    loop {
        if let Err(e) = engine.run_cycle().await {
            eprintln!("[Cycle] Error during cycle: {}", e);
        }

        if once {
            println!("[Loop] Run-once flag active. Exiting.");
            break;
        }

        sleep(Duration::from_secs(poll_interval_secs)).await;
    }

    Ok(())
}
