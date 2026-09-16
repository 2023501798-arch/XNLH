mod alert;
mod breaker;
mod config;
mod db;
mod engine;
mod gate;
mod lock;

use clap::Parser;
use config::{calculate_params_hash, AppConfig};
use engine::RealTradingEngine;
use hl_client::HlClient;
use lock::ProcessLock;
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

    // 1. C-09: 计算并断言参数单一事实源哈希
    let param_hash = calculate_params_hash();
    println!("[Config] Single Source of Truth Param Hash: {}", param_hash);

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

    // 2. 进程排他锁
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

    // 3. 打开 SQLite 数据库
    let db_path = app_cfg.data_dir.join("trading_log.db");
    println!("[DB] Connecting to database: {}", db_path.display());
    let conn = db::open_db(&db_path)?;

    // 4. 初始化 Hyperliquid 官方客户端
    println!("[HL] Initializing Hyperliquid Client from environment...");
    let hl = match HlClient::from_env().await {
        Ok(c) => c,
        Err(e) => {
            eprintln!("[HL] Fatal: Failed to initialize Hyperliquid client: {}", e);
            std::process::exit(1);
        }
    };

    // 5. 组装交易引擎
    let mut engine = RealTradingEngine::new(hl, conn, &app_cfg).await?;

    println!("[Loop] Engine successfully initialized. Entering main event loop.");

    // 6. 心跳循环
    loop {
        if let Err(e) = engine.run_cycle().await {
            eprintln!("[Cycle] Error during cycle: {}", e);
        }

        if cli.once {
            println!("[Loop] Run-once flag active. Exiting.");
            break;
        }

        sleep(Duration::from_secs(app_cfg.poll_interval_secs)).await;
    }

    Ok(())
}
