mod alert;
mod breaker;
mod config;
mod db;
mod engine;
mod gate;
mod lock;
mod pool;

use chrono::{Timelike, Utc};
use clap::Parser;
use config::{calculate_params_hash, AppConfig};
use engine::RealTradingEngine;
use hl_client::{Broker, HlClient, NullBroker};
use lock::ProcessLock;
use pool::SqliteUniversePool;
use signal_builder::{BreakoutFactor, SignalFactor};
use std::sync::Arc;
use std::time::{Duration, Instant};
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
    _poll_interval_secs: u64,
) -> anyhow::Result<()> {
    println!("[Loop] Engine successfully initialized. Entering event-driven dual-track loop.");

    // 0. 启动时强制执行一次完整周期 (保证 boot 即同步 alpha_os.db K 线并校验状态)
    let boot_time = Utc::now();
    println!("[Boot] Running initial cycle to synchronize candles and check state at {}", boot_time.format("%Y-%m-%d %H:%M:%S UTC"));
    if let Err(e) = engine.run_cycle().await {
        eprintln!("[Boot] Initial cycle warning: {}", e);
    }

    if once {
        println!("[Loop] Run-once flag active. Exiting.");
        return Ok(());
    }

    let mut last_hour_synced = boot_time.hour();
    let mut last_equity_record = Instant::now();

    // 常驻事件循环: 2 秒极速出场风控 + UTC 整点精准唤醒落库与入场
    loop {
        let now = Utc::now();
        let need_record_equity = last_equity_record.elapsed() >= Duration::from_secs(30);

        // 1. 高频出场风控 (2s 巡检, 有持仓打穿止损/止盈线毫秒级平仓)
        if let Err(e) = engine.evaluate_exits_and_risk(now, need_record_equity).await {
            eprintln!("[Risk] Error during exit risk evaluation: {}", e);
        }
        if need_record_equity {
            last_equity_record = Instant::now();
        }

        // 2. UTC 整点精准事件驱动 (整点 00:01 ~ 00:30 秒内触发，且本小时未执行过)
        let current_hour = now.hour();
        if current_hour != last_hour_synced && now.minute() == 0 && now.second() >= 1 {
            println!(
                "\n[Hourly Trigger] Hour boundary reached: {} (UTC). Syncing candles & evaluating entries.",
                now.format("%Y-%m-%d %H:%M:%S")
            );
            last_hour_synced = current_hour;
            if let Err(e) = engine.sync_candles_and_evaluate_entries(now).await {
                eprintln!("[Hourly Trigger] Error during hourly cycle: {}", e);
            }
        }

        sleep(Duration::from_secs(2)).await;
    }
}

