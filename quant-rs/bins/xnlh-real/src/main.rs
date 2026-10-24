mod account_collector;
mod alert;
mod breaker;
mod config;
mod cost_attribution;
mod db;
mod degrade;
mod engine;
mod gate;
mod lock;
mod market_calendar;
mod pool;
mod tslog;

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

use crate::tslog::{ts_eprintln, ts_println};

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
    ts_println!("============================================================");
    ts_println!("  XNLH Real Trading Engine (Rust Production Binary)");
    ts_println!("============================================================");

    let param_hash = calculate_params_hash();
    ts_println!("[Config] Single Source of Truth Param Hash: {}", param_hash);
    // C-09 (2026-09-21): 参数哈希 fail-closed 断言 —— 与此前仅"打印不校验"不同,
    // 参数静默漂移 (改了常量没同步基准) 将直接拒绝启动, 部署前本地 smoke 即可拦截。
    if let Err(e) = config::assert_params_hash() {
        ts_eprintln!("[Config] FATAL: {}", e);
        std::process::exit(2);
    }
    ts_println!(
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
        ts_println!("[Mode] DRY RUN MODE ACTIVE (No orders will be placed)");
    } else {
        ts_println!("[Mode] REAL LIVE PRODUCTION MODE");
    }

    let _dry_run_directory = if app_cfg.dry_run {
        // @contract-exempt:C-08 dry-run-only temporary directory uniqueness; never an order/position id
        let path = std::env::temp_dir().join(format!(
            "xnlh-dry-run-{}-{}",
            std::process::id(),
            Utc::now().timestamp_nanos_opt().unwrap_or_default()
        ));
        std::fs::create_dir(&path)?;
        app_cfg.data_dir = path.clone();
        app_cfg.alpha_db_path = path.join("alpha_os.db");
        app_cfg.allow_default_pool = true;
        Some(DryRunDirectory(path))
    } else {
        None
    };

    let lock_path = app_cfg.data_dir.join("real_engine.lock");
    let _lock = match ProcessLock::acquire(&lock_path) {
        Ok(l) => {
            ts_println!(
                "[Lock] Acquired exclusive process lock: {}",
                lock_path.display()
            );
            l
        }
        Err(e) => {
            ts_eprintln!("[Lock] Fatal: {}", e);
            std::process::exit(1);
        }
    };

    let db_path = app_cfg.data_dir.join("trading_log.db");
    ts_println!("[DB] Connecting to database: {}", db_path.display());
    let conn = db::open_db(&db_path)?;

    // 组装因子与选股池 (Trait 解耦)
    let factor = BreakoutFactor {
        hold_hours: config::MAX_HOLD_HOURS,
        wick_threshold: config::WICK_THRESHOLD,
        body_threshold: config::BODY_THRESHOLD,
        enable_sweep: config::ENABLE_SWEEP,
    };
    let pool = SqliteUniversePool;

    if app_cfg.dry_run {
        // Offline means no credential lookup, HTTP/WS client, or exchange mutations.
        let engine =
            RealTradingEngine::new(Arc::new(NullBroker), factor, pool, conn, &app_cfg).await?;
        run_loop(engine, cli.once, app_cfg.poll_interval_secs, None).await?;
    } else {
        let hl = HlClient::from_env().await?;
        let collector = if account_collector::should_collect(app_cfg.dry_run, cli.once) {
            match hl.readonly_ledger_context() {
                Ok(context) => Some((context, db_path.clone())),
                Err(_) => {
                    ts_eprintln!("[Collector] unavailable: account scope unsupported");
                    None
                }
            }
        } else {
            None
        };
        let mut engine = RealTradingEngine::new(Arc::new(hl), factor, pool, conn, &app_cfg).await?;
        if let Some((context, _)) = &collector {
            engine.bind_cost_scope(context.scope().clone());
        }
        run_loop(engine, cli.once, app_cfg.poll_interval_secs, collector).await?;
    }

    Ok(())
}

struct DryRunDirectory(std::path::PathBuf);
impl Drop for DryRunDirectory {
    fn drop(&mut self) {
        if let Err(e) = std::fs::remove_dir_all(&self.0) {
            ts_eprintln!(
                "[Mode] dry-run directory cleanup failed ({}): {}",
                self.0.display(),
                e
            );
        }
    }
}

async fn run_loop<B: Broker, F: SignalFactor, P: pool::UniversePool>(
    mut engine: RealTradingEngine<B, F, P>,
    once: bool,
    // T-72: 此前形参名为 _poll_interval_secs (未使用), 循环硬编码 1s ——
    // POLL_INTERVAL_SECS 是个**死配置**, 改环境变量毫无效果。现真正接入。
    // 注意: 这是 1s REST 轨的周期, 而该轨是 WS 失活时出场的**兜底**轨,
    // 把它调大会直接放大出场延迟, 故仅允许 >=1s 并对过大值告警。
    poll_interval_secs: u64,
    collector: Option<(hl_client::client::ReadonlyLedgerContext, std::path::PathBuf)>,
) -> anyhow::Result<()> {
    let poll_interval_secs = poll_interval_secs.max(1);
    ts_println!("[Loop] Engine successfully initialized. Entering event-driven dual-track loop.");
    ts_println!(
        "[Loop] REST 兜底轨周期: {}s (POLL_INTERVAL_SECS)",
        poll_interval_secs
    );
    if poll_interval_secs > 5 {
        ts_eprintln!(
            "[Loop] ⚠ POLL_INTERVAL_SECS={}s 偏大: 该轨是 WS 失活时的出场兜底, \
             周期越大出场延迟越高 (默认 1s)。确认这是有意的。",
            poll_interval_secs
        );
    }

    // 0. 启动时强制执行一次完整周期 (保证 boot 即同步 alpha_os.db K 线并校验状态)
    let boot_time = Utc::now();
    ts_println!(
        "[Boot] Running initial cycle to synchronize candles and check state at {}",
        boot_time.format("%Y-%m-%d %H:%M:%S UTC")
    );
    if let Err(e) = engine.run_cycle().await {
        ts_eprintln!("[Boot] Initial cycle warning: {}", e);
    }

    if once {
        ts_println!("[Loop] Run-once flag active. Exiting.");
        return Ok(());
    }

    let mut collector = collector.and_then(|(context, path)| {
        match account_collector::AccountCollector::start(context, path) {
            Ok(worker) => Some(worker),
            Err(e) => {
                ts_eprintln!("[Collector] ERROR: cannot start collection: {}", e);
                None
            }
        }
    });
    let mut last_hour_synced = boot_time.hour();
    let mut last_hourly_attempt: Option<Instant> = None;
    let mut last_reconcile = Instant::now();
    let mut last_equity_record = Instant::now();

    // 订阅 WebSocket 实时全市场价格流 (0 毫秒人为休眠，全双工事件驱动)
    let mut price_stream = engine.broker.subscribe_mids();
    if price_stream.is_some() {
        ts_println!(
            "[Loop] WebSocket live stream connected. Event-driven 0ms exit monitoring ACTIVE."
        );
    }
    // WS 失活可观测性: 流静默 >5 分钟告警 (出场仍由 1s REST 轨兜底, 但延迟劣化必须可见)
    let mut last_ws_event = Instant::now();
    let mut last_ws_warn = Instant::now();

    let mut sync_interval = tokio::time::interval(Duration::from_secs(poll_interval_secs));
    sync_interval.tick().await;

    // 常驻事件驱动双轨循环: WS 行情毫秒级出场 + 1s 周期同步与整点触发
    loop {
        tokio::select! {
            // 分支 1: WebSocket 收到实时价格事件 (毫秒级响应，有持仓瞬时出场判定)
            res = async {
                match &mut price_stream {
                    Some(rx) => {
                        if rx.changed().await.is_ok() {
                            let mids = rx.borrow().clone();
                            Some(mids)
                        } else {
                            tokio::time::sleep(Duration::from_millis(500)).await;
                            None
                        }
                    }
                    None => {
                        std::future::pending::<Option<std::sync::Arc<std::collections::HashMap<String, quant_core::Price>>>>().await
                    }
                }
            } => {
                if let Some(mids) = res {
                    last_ws_event = Instant::now();
                    if engine.has_active_positions() {
                        let now = Utc::now();
                        if let Err(e) = engine.evaluate_exits_fast(&mids, now).await {
                            ts_eprintln!("[Fast Exit] Error during WS exit check: {}", e);
                            // T-OBS-22: WS 毫秒轨是平仓评估的高频通道 (cached_positions
                            // + 最新 mid), 失败意味着该拍软止损/止盈不评估 —— 与 1s 轨
                            // 的 ExitRiskFailed 同源同后果, 一并上报。
                            engine.report_exit_risk_failure();
                        }
                    }
                }
            }

            // 分支 2: 定期同步、整点触发与权益落库 (1 秒轻量调度)
            _ = sync_interval.tick() => {
                let now = Utc::now();
                let need_record_equity = last_equity_record.elapsed() >= Duration::from_secs(30);
                if need_record_equity {
                    if let Some(worker)=collector.as_mut() { worker.observe(); }
                }
                let has_pos = engine.has_active_positions();
                let need_reconcile = need_record_equity
                    || (has_pos && last_reconcile.elapsed() >= Duration::from_secs(5))
                    || last_reconcile.elapsed() >= Duration::from_secs(30);

                // WS 失活告警 (5 分钟静默, 同样每 5 分钟最多提醒一次)
                if price_stream.is_some()
                    && last_ws_event.elapsed() >= Duration::from_secs(300)
                    && last_ws_warn.elapsed() >= Duration::from_secs(300)
                {
                    ts_eprintln!(
                        "[Loop] WARNING: WebSocket mids stream silent for {}s — fast-exit track degraded; REST track remains active",
                        last_ws_event.elapsed().as_secs()
                    );
                    last_ws_warn = Instant::now();
                }

                // 1. 低频对账与风险评估 (无仓 30s / 有仓 5s 节拍, 消除每秒盲目 REST 扫描堵死 WS 的严重瓶颈)
                if need_reconcile {
                    last_reconcile = Instant::now();
                    if let Err(e) = engine.evaluate_exits_and_risk(now, need_record_equity).await {
                        ts_eprintln!("[Risk] Error during exit risk evaluation: {}", e);
                        // T-OBS-22: 该拍内平仓对账/软止损止盈/保本锁/熔断判定全部跳过,
                        // equity 也不落库。此前只有 eprintln, 外部零感知 —— 直接上报,
                        // 因为这里是错误提前返回点, engine 内的统一 observe 不会被执行到。
                        engine.report_exit_risk_failure();
                    }
                    if need_record_equity {
                        last_equity_record = Instant::now();
                    }
                }

                // 2. UTC 整点精准事件驱动 (整点后 ≥1 秒的任意时刻触发，且本小时未执行过)。
                // P1 修复 (整点窗口单次性): 旧条件 minute()==0 若被 >59s 的慢调用阻塞错过,
                // 该小时同步+入场评估整小时缺失且无兜底; 现在错过 00 分窗口会在本小时
                // 任意后续时刻自愈触发 (晚触发只损失及时性, 不损失整小时窗口)。
                let current_hour = now.hour();
                let in_window = now.minute() < 15 && (now.minute() > 0 || now.second() >= 1);
                let can_retry = match last_hourly_attempt {
                    Some(last) => last.elapsed() >= Duration::from_secs(15),
                    None => true,
                };

                if current_hour != last_hour_synced && in_window && can_retry {
                    ts_println!(
                        "\n[Hourly Trigger] Hour boundary reached: {} (UTC). Syncing candles & evaluating entries.",
                        now.format("%Y-%m-%d %H:%M:%S")
                    );
                    last_hourly_attempt = Some(Instant::now());
                    match engine.sync_candles_and_evaluate_entries(now).await {
                        Ok(()) => {
                            last_hour_synced = current_hour;
                            last_hourly_attempt = None;
                        }
                        Err(e) => {
                            ts_eprintln!(
                                "[Hourly Trigger] Error during hourly cycle (will retry in 15s): {}",
                                e
                            );
                        }
                    }
                } else if current_hour != last_hour_synced && now.minute() >= 15 {
                    // 超过 15 分钟窗口放弃本轮重试，推进时钟避免后续周期无谓触发
                    last_hour_synced = current_hour;
                    last_hourly_attempt = None;
                }
            }
        }
    }
}
