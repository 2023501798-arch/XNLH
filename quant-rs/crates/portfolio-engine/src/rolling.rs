use anyhow::{Context, Result};
use chrono::{DateTime, Duration, NaiveDate, NaiveDateTime, TimeZone, Utc};
use quant_core::{BacktestStats, Bar, Trade};
use rusqlite::Connection;
use serde::{Deserialize, Serialize};
use signal_builder::build_breakout_opening_signal;
use sltp_engine::{EngineConfig, RustSLTPEngine};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::path::Path;

/// Historical test fixture; enabled gates require caller-provided runtime windows.
#[cfg(test)]
const DEFAULT_BREADTH_GATE_JSON: &str = include_str!("../data/breadth_gate_windows.json");

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BreadthGateWindow {
    pub start: String,
    pub end: Option<String>,
    #[serde(default)]
    pub trigger: Option<String>,
    #[serde(default)]
    pub note: Option<String>,
}

impl BreadthGateWindow {
    pub fn contains(&self, dt: &DateTime<Utc>) -> bool {
        let d = dt.naive_utc().date();
        let Ok(start) = NaiveDate::parse_from_str(&self.start, "%Y-%m-%d") else {
            return false;
        };
        let end = self
            .end
            .as_deref()
            .map(|s| NaiveDate::parse_from_str(s, "%Y-%m-%d"));
        d >= start
            && match end {
                None => true,
                Some(Ok(end)) => d <= end,
                Some(Err(_)) => false,
            }
    }
}

// Retained only as an explicit historical fixture, never a runtime default.
#[cfg(test)]
pub fn load_breadth_gate_windows() -> Vec<BreadthGateWindow> {
    parse_breadth_gate_windows(DEFAULT_BREADTH_GATE_JSON).expect("invalid historical fixture")
}

pub fn parse_breadth_gate_windows(raw: &str) -> Result<Vec<BreadthGateWindow>> {
    let windows: Vec<BreadthGateWindow> = serde_json::from_str(raw)?;
    for window in &windows {
        let start = NaiveDate::parse_from_str(&window.start, "%Y-%m-%d")?;
        if let Some(end) = &window.end {
            let end = NaiveDate::parse_from_str(end, "%Y-%m-%d")?;
            anyhow::ensure!(end >= start, "breadth window ends before it starts");
        }
    }
    Ok(windows)
}

pub fn is_in_breadth_gate(dt: &DateTime<Utc>, windows: &[BreadthGateWindow]) -> bool {
    windows.iter().any(|w| w.contains(dt))
}

use crate::{PortfolioBacktestEngine, PortfolioConfig, SymbolData};

/// 单个标的在单个周期的表现明细
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SymbolPeriodStat {
    pub symbol: String,
    pub trades: usize,
    pub total_ret_pct: f64,
    pub win_rate_pct: f64,
}

/// 单个周期的回测汇总
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PeriodResult {
    pub period_id: usize,
    pub eval_date: String,
    pub start_ts: DateTime<Utc>,
    pub end_ts: DateTime<Utc>,
    pub pool: Vec<String>,
    pub traded_symbols: Vec<String>,
    pub new_in: Vec<String>,
    pub dropped: Vec<String>,
    pub week_ret: f64,
    pub equity_start: f64,
    pub equity_end: f64,
    pub total_trades: usize,
    pub symbol_stats: Vec<SymbolPeriodStat>,
}

fn default_strategy_id() -> String {
    "momentum_breakout_v20".to_string()
}

/// 全局滚动回测总报表
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RollingSummary {
    #[serde(default = "default_strategy_id")]
    pub strategy_id: String,
    pub initial_capital: f64,
    pub final_equity: f64,
    pub total_pnl: f64,
    pub total_ret_pct: f64,
    pub ann_ret_pct: f64,
    pub mdd_pct: f64,
    pub sharpe: f64,
    pub calmar: f64,
    pub n_periods: usize,
    pub n_pos_periods: usize,
    pub n_neg_periods: usize,
    pub total_trades: usize,
    pub symbols_used: usize,
    pub periods: Vec<PeriodResult>,
    pub equity_curve: Vec<f64>,
}

/// 解析各种可能的时间戳格式为 DateTime<Utc>
pub fn parse_ts_value(val: rusqlite::types::Value) -> Option<DateTime<Utc>> {
    match val {
        rusqlite::types::Value::Integer(i) => {
            // 毫秒时间戳
            DateTime::from_timestamp_millis(i)
        }
        rusqlite::types::Value::Text(s) => {
            // 尝试常见 ISO 格式
            if let Ok(dt) = DateTime::parse_from_rfc3339(&s) {
                return Some(dt.with_timezone(&Utc));
            }
            let s_clean = s.replace('T', " ");
            let s_part = if s_clean.len() >= 19 {
                &s_clean[..19]
            } else {
                &s_clean
            };
            if let Ok(naive) = NaiveDateTime::parse_from_str(s_part, "%Y-%m-%d %H:%M:%S") {
                return Some(Utc.from_utc_datetime(&naive));
            }
            None
        }
        _ => None,
    }
}

/// 从 SQLite 数据库装载标的 1H OHLCV
pub fn load_symbol_ohlcv(conn: &Connection, symbol: &str) -> Result<Vec<Bar>> {
    let sym_clean = symbol.replace("USDT", "");
    let sym_usdt = format!("{}USDT", sym_clean);

    // 1. 优先查 alpha_os.db / hyperliquid_1h.db 的 ohlcv_1h 表
    let has_ohlcv_1h: bool = conn
        .query_row(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='ohlcv_1h'",
            [],
            |r| r.get(0),
        )
        .unwrap_or(0)
        > 0;

    if has_ohlcv_1h {
        let mut stmt = conn.prepare(
            "SELECT ts, open, high, low, close, volume FROM ohlcv_1h \
             WHERE symbol IN (?1, ?2, ?3) ORDER BY ts ASC",
        )?;
        let rows = stmt.query_map([symbol, &sym_usdt, &sym_clean], |r| {
            let ts_val: rusqlite::types::Value = r.get(0)?;
            let open: f64 = r.get(1)?;
            let high: f64 = r.get(2)?;
            let low: f64 = r.get(3)?;
            let close: f64 = r.get(4)?;
            let volume: f64 = r.get(5)?;
            Ok((ts_val, open, high, low, close, volume))
        })?;

        let mut bars = Vec::new();
        for item in rows {
            let (ts_val, open, high, low, close, volume) = item?;
            if let Some(ts) = parse_ts_value(ts_val) {
                bars.push(Bar {
                    symbol: symbol.to_string(),
                    timestamp: ts,
                    open,
                    high,
                    low,
                    close,
                    volume,
                });
            }
        }
        if !bars.is_empty() {
            bars.sort_by_key(|b| b.timestamp);
            bars.dedup_by_key(|b| b.timestamp);
            return Ok(bars);
        }
    }

    // 2. 兜底 stock_perp.db 的 ohlcv 表
    let has_ohlcv: bool = conn
        .query_row(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='ohlcv'",
            [],
            |r| r.get(0),
        )
        .unwrap_or(0)
        > 0;

    if has_ohlcv {
        let mut stmt = conn.prepare(
            "SELECT ts, open, high, low, close, volume FROM ohlcv \
             WHERE symbol = ?1 AND interval = '1h' ORDER BY ts ASC",
        )?;
        let rows = stmt.query_map([symbol], |r| {
            let ts_val: rusqlite::types::Value = r.get(0)?;
            let open: f64 = r.get(1)?;
            let high: f64 = r.get(2)?;
            let low: f64 = r.get(3)?;
            let close: f64 = r.get(4)?;
            let volume: f64 = r.get(5)?;
            Ok((ts_val, open, high, low, close, volume))
        })?;

        let mut bars = Vec::new();
        for item in rows {
            let (ts_val, open, high, low, close, volume) = item?;
            if let Some(ts) = parse_ts_value(ts_val) {
                bars.push(Bar {
                    symbol: symbol.to_string(),
                    timestamp: ts,
                    open,
                    high,
                    low,
                    close,
                    volume,
                });
            }
        }
        if !bars.is_empty() {
            bars.sort_by_key(|b| b.timestamp);
            bars.dedup_by_key(|b| b.timestamp);
            return Ok(bars);
        }
    }

    Ok(Vec::new())
}

/// 单标的单周期回测切片数据
pub struct SymbolWindowBacktest {
    pub stats: BacktestStats,
    pub trades: Vec<Trade>,
    pub eq: Vec<f64>,
    pub timestamps: Vec<DateTime<Utc>>,
    pub bars: Vec<Bar>,
    pub signals: Vec<i32>,
}

/// 单标的窗口切片回测 (含 200 bar EMA warmup，严格防前视)
pub fn backtest_symbol_window(
    symbol: &str,
    all_bars: &[Bar],
    start_ts: DateTime<Utc>,
    end_ts: DateTime<Utc>,
    engine_cfg: &EngineConfig,
) -> Option<SymbolWindowBacktest> {
    // 1. 提取回测窗口数据 [start_ts, end_ts)
    let window_bars: Vec<Bar> = all_bars
        .iter()
        .filter(|b| b.timestamp >= start_ts && b.timestamp < end_ts)
        .cloned()
        .collect();
    if window_bars.len() < 24 {
        return None;
    }

    // 2. Warmup: start_ts 之前的 200 根 bar
    let warmup_bars: Vec<Bar> = all_bars
        .iter()
        .filter(|b| b.timestamp < start_ts)
        .cloned()
        .collect();
    let warmup_count = warmup_bars.len().min(200);
    if warmup_count < 50 {
        return None;
    }
    let warmup_slice = &warmup_bars[warmup_bars.len() - warmup_count..];

    // 3. 拼接 warmup + window
    let mut full_bars = Vec::with_capacity(warmup_count + window_bars.len());
    full_bars.extend_from_slice(warmup_slice);
    full_bars.extend_from_slice(&window_bars);

    // 4. 生成开盘真突破信号 (hold_hours=3, wick=0.38, body=0.55, 纯 Mode B)
    //    enable_sweep=false 与 presets.BREAKOUT_V20_SIGNAL 默认口径保持一致。
    let base_sym = symbol.replace("USDT", "");
    let sig_res = build_breakout_opening_signal(&base_sym, &full_bars, 3, 0.38, 0.55, false);
    if sig_res.signals.len() < 10 {
        return None;
    }

    // 5. 严格切取回测窗口数据与信号 (warmup 信号丢弃，仅起 EMA 预热作用)
    let mut sliced_bars = Vec::with_capacity(window_bars.len());
    let mut sliced_signals = Vec::with_capacity(window_bars.len());
    let mut sliced_sl = Vec::with_capacity(window_bars.len());
    let mut sliced_ts = Vec::with_capacity(window_bars.len());

    for (i, bar) in full_bars.iter().enumerate() {
        if bar.timestamp >= start_ts && bar.timestamp < end_ts {
            sliced_bars.push(bar.clone());
            sliced_signals.push(sig_res.signals[i]);
            sliced_sl.push(sig_res.sl_prices[i]);
            sliced_ts.push(bar.timestamp);
        }
    }

    if sliced_bars.len() < 10 {
        return None;
    }

    // 6. 执行 RustSLTPEngine 回测
    let engine = RustSLTPEngine::new(engine_cfg.clone());
    let (stats, trades, eq) = engine.run(&sliced_bars, &sliced_signals, &sliced_sl);
    if eq.len() < 2 {
        return None;
    }

    Some(SymbolWindowBacktest {
        stats,
        trades,
        eq,
        timestamps: sliced_ts,
        bars: sliced_bars,
        signals: sliced_signals,
    })
}

/// 执行滚动回测主函数
///
/// mode: "benchmark" (对齐官方 rolling_backtest +9.07% 基线) 或 "portfolio" (接入真实共享保证金引擎)
#[allow(clippy::too_many_arguments)]
pub fn run_rolling_backtest(
    db_path: &Path,
    pools_map: &BTreeMap<String, Vec<String>>,
    pool_size: usize,
    forward_days: i64,
    initial_capital: f64,
    mode: &str,
    daily_bucket: bool,
    breadth_gate: bool,
) -> Result<RollingSummary> {
    run_rolling_backtest_with_config(
        db_path,
        pools_map,
        pool_size,
        forward_days,
        initial_capital,
        mode,
        daily_bucket,
        breadth_gate,
        None,
        None,
        None,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn run_rolling_backtest_with_config(
    db_path: &Path,
    pools_map: &BTreeMap<String, Vec<String>>,
    pool_size: usize,
    forward_days: i64,
    initial_capital: f64,
    mode: &str,
    daily_bucket: bool,
    breadth_gate: bool,
    fee_taker: Option<f64>,
    fee_maker: Option<f64>,
    breadth_windows: Option<&[BreadthGateWindow]>,
) -> Result<RollingSummary> {
    run_rolling_backtest_with_strategy(
        db_path,
        pools_map,
        pool_size,
        forward_days,
        initial_capital,
        mode,
        daily_bucket,
        breadth_gate,
        fee_taker,
        fee_maker,
        breadth_windows,
        None,
    )
}

/// T-19: 策略适配选股评估插件化接口 (Universe Evaluator Decoupling)
#[allow(clippy::too_many_arguments)]
pub fn run_rolling_backtest_with_strategy(
    db_path: &Path,
    pools_map: &BTreeMap<String, Vec<String>>,
    pool_size: usize,
    forward_days: i64,
    initial_capital: f64,
    mode: &str,
    daily_bucket: bool,
    breadth_gate: bool,
    fee_taker: Option<f64>,
    fee_maker: Option<f64>,
    breadth_windows: Option<&[BreadthGateWindow]>,
    strategy_id: Option<&str>,
) -> Result<RollingSummary> {
    let strat_id = strategy_id.unwrap_or("momentum_breakout_v20").to_string();
    anyhow::ensure!(
        pool_size > 0 && forward_days > 0,
        "pool and days must be positive"
    );
    anyhow::ensure!(
        initial_capital.is_finite() && initial_capital > 0.0,
        "capital must be finite and positive"
    );
    anyhow::ensure!(
        matches!(mode, "benchmark" | "portfolio"),
        "unknown backtest mode"
    );
    anyhow::ensure!(!breadth_gate || breadth_windows.is_some(),
        "breadth gate requires explicit runtime windows; use the Python bridge or --breadth-windows");
    let breadth_windows = breadth_windows.unwrap_or(&[]);
    let conn = Connection::open_with_flags(db_path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
        .with_context(|| format!("无法只读打开 SQLite 数据库: {:?}", db_path))?;

    // 1. 贪心间隔过滤 (U-1 规范: 相邻 eval_date 必须 >= forward_days)
    let mut eval_dates_all: Vec<String> = pools_map.keys().cloned().collect();
    eval_dates_all.sort();

    let mut eval_dates: Vec<String> = Vec::new();
    let mut last_kept_dt: Option<DateTime<Utc>> = None;

    for ed_str in &eval_dates_all {
        let naive =
            NaiveDateTime::parse_from_str(&format!("{} 00:00:00", ed_str), "%Y-%m-%d %H:%M:%S")?;
        let ed_dt = Utc.from_utc_datetime(&naive);

        if let Some(last) = last_kept_dt {
            let diff_days = (ed_dt - last).num_days();
            if diff_days < forward_days {
                continue;
            }
        }
        eval_dates.push(ed_str.clone());
        last_kept_dt = Some(ed_dt);
    }

    eprintln!(
        "  [U-1] 贪心间隔过滤: 保留 {}/{} 期 (min_gap={}d)",
        eval_dates.len(),
        eval_dates_all.len(),
        forward_days
    );

    // 2. 预加载涉及标的的 OHLCV
    let mut all_needed_symbols: HashSet<String> = HashSet::new();
    for ed in &eval_dates {
        if let Some(syms) = pools_map.get(ed) {
            for s in syms.iter().take(pool_size) {
                all_needed_symbols.insert(s.clone());
            }
        }
    }

    let mut ohlcv_cache: HashMap<String, Vec<Bar>> = HashMap::new();
    for s in &all_needed_symbols {
        let bars = load_symbol_ohlcv(&conn, s)?;
        if !bars.is_empty() {
            ohlcv_cache.insert(s.clone(), bars);
        }
    }

    // 3. 逐期执行滚动回测
    let mut current_equity = initial_capital;
    let mut period_results: Vec<PeriodResult> = Vec::new();
    let mut all_bar_equity: Vec<f64> = Vec::new();
    let mut previous_pool: HashSet<String> = HashSet::new();
    let mut all_used_symbols: HashSet<String> = HashSet::new();

    let engine_cfg = EngineConfig {
        fixed_sl: 0.03,
        trailing_sl: 0.015,
        // T-65: 三段式保本 —— Python 蓝本 presets.BREAKOUT_V20 默认启用 (0.015 / 0.002);
        // 此处此前缺失 (Rust 只有纯 trailing), 是滚动组合层收益差的根因。已对齐权威值。
        be_threshold: 0.015,
        be_buffer: 0.002,
        take_profit: 0.08,
        pos_size: 1.0,

        leverage: 2.0,
        fee_taker: fee_taker.unwrap_or(0.0005),
        fee_maker: fee_maker.unwrap_or(0.0002),
        slippage: 0.0003,
        stop_slippage_mult: 3.0,
        funding_rate_per_8h: 0.0001,
        max_hold: 3,
        bars_per_year: 8760.0,
        reentry_block: true,
    };

    for (period_idx, ed_str) in eval_dates.iter().enumerate() {
        let naive =
            NaiveDateTime::parse_from_str(&format!("{} 00:00:00", ed_str), "%Y-%m-%d %H:%M:%S")?;
        let start_ts = Utc.from_utc_datetime(&naive);
        let end_ts = start_ts + Duration::days(forward_days);

        let candidate_pool = match pools_map.get(ed_str) {
            Some(p) => p.clone(),
            None => Vec::new(),
        };
        let active_pool: Vec<String> = candidate_pool.into_iter().take(pool_size).collect();

        // T-63 (2026-09-15): 原判据 `active_pool.len() < pool_size` 会在候选池
        // 暂时缺员时让整期退出回测 (如 2026-09-12 割接日仅选出 2 标的), 而 Python
        // 蓝本 (rolling_backtest.py) 只跳过「回测结果为空」的期 —— 两侧口径不一致
        // 导致 compare_rolling_rust_py 报「周期数不匹配: Python=7 / Rust=6」。
        // 实盘口径为「池里有几个信号就做几个」(max_positions=5 是上限而非下限),
        // 故对齐 Python: 仅候选池为空时才跳过。
        if active_pool.is_empty() {
            eprintln!(
                "  Period {} ({}) [V2]: 候选池为空, 跳过",
                period_idx + 1,
                ed_str
            );
            continue;
        }

        // === 面包度门禁检测 (Breadth Gate: 见顶急坠态在轮换日空仓拦截) ===
        let matched_window = breadth_windows.iter().find(|w| w.contains(&start_ts));
        if breadth_gate && matched_window.is_some() {
            let trig_str = matched_window
                .and_then(|w| w.trigger.as_deref())
                .unwrap_or("Trigger Active");
            eprintln!(
                "  P{:2} {} [{}] | [BREADTH GATE] 门禁生效拦截 (Trigger {}) | 0 traded | week_ret=+0.00% trades=0 equity={:.2}U",
                period_idx + 1,
                ed_str,
                if mode == "portfolio" { "PORTFOLIO" } else { "V2" },
                trig_str,
                current_equity
            );
            period_results.push(PeriodResult {
                period_id: period_idx + 1,
                eval_date: ed_str.clone(),
                start_ts,
                end_ts,
                pool: active_pool,
                traded_symbols: Vec::new(),
                new_in: Vec::new(),
                dropped: Vec::new(),
                week_ret: 0.0,
                equity_start: current_equity,
                equity_end: current_equity,
                total_trades: 0,
                symbol_stats: Vec::new(),
            });
            all_bar_equity.push(current_equity);
            continue;
        }

        // 收集本期所有标的回测切片
        let mut sym_results = Vec::new();
        for s in &active_pool {
            if let Some(bars) = ohlcv_cache.get(s) {
                if let Some(res) = backtest_symbol_window(s, bars, start_ts, end_ts, &engine_cfg) {
                    sym_results.push((s.clone(), res));
                }
            }
        }

        if sym_results.is_empty() {
            eprintln!("  Period {} ({}): 无有效回测，跳过", period_idx + 1, ed_str);
            continue;
        }

        let traded_symbols: Vec<String> = sym_results.iter().map(|(s, _)| s.clone()).collect();
        for s in &traded_symbols {
            all_used_symbols.insert(s.clone());
        }

        let curr_set: HashSet<String> = traded_symbols.iter().cloned().collect();
        let mut new_in: Vec<String> = curr_set.difference(&previous_pool).cloned().collect();
        new_in.sort();
        let mut dropped: Vec<String> = previous_pool.difference(&curr_set).cloned().collect();
        dropped.sort();
        previous_pool = curr_set;

        let equity_start = current_equity;
        let week_ret: f64;
        let total_trades: usize;
        let mut symbol_stats = Vec::new();

        if mode == "portfolio" {
            // === 模式 B: 全真组合引擎模式 (共享保证金 + 日桶去重 + 10% MDD 熔断) ===
            let mut port_data: HashMap<String, SymbolData> = HashMap::new();
            for (sym, res) in &sym_results {
                port_data.insert(
                    sym.clone(),
                    SymbolData {
                        bars: &res.bars,
                        signals: &res.signals,
                    },
                );
            }

            let mut weights = HashMap::new();
            let w = 1.0 / (pool_size as f64);
            for s in &traded_symbols {
                weights.insert(s.clone(), w);
            }

            let port_cfg = PortfolioConfig {
                initial_capital: current_equity,
                weights,
                leverage: engine_cfg.leverage,
                fixed_sl: 0.03,
                trailing_sl: 0.015,
                take_profit: 0.08,
                fee_taker: 0.0005,

                fee_maker: 0.0002,
                slippage: 0.0003,
                stop_slippage_mult: 3.0,
                funding_rate_per_8h: 0.0001,
                max_hold_hours: 3.0,
                bar_hours: 1.0,
                max_positions: pool_size,
                sweep_last_position: true,
                sweep_reserve: 0.98,
                kill_switch_dd: 0.10,
                kill_switch_daily_loss: 0.05,
                kill_switch_cooldown_bars: 2,
                bars_per_year: 8760.0,
                daily_bucket,
            };

            let port_engine = PortfolioBacktestEngine::new(port_cfg);
            let port_res = port_engine.run(&traded_symbols, &port_data);

            let equity_end = port_res.equity.last().copied().unwrap_or(current_equity);
            week_ret = (equity_end / current_equity) - 1.0;
            current_equity = equity_end;
            total_trades = port_res.trades.len();

            all_bar_equity.extend_from_slice(&port_res.equity);
        } else {
            // === 模式 A: 基准等权对账模式 (100% 还原 Python rolling_backtest.py 固定资金分仓) ===
            let (ret, bar_eqs, stats) =
                match aggregate_benchmark_sleeves(&sym_results, pool_size, equity_start) {
                    Some(res) => res,
                    None => continue,
                };
            week_ret = ret;
            current_equity = equity_start * (1.0 + week_ret);
            symbol_stats = stats;
            total_trades = sym_results
                .iter()
                .map(|(_, res)| res.stats.total_trades)
                .sum();

            all_bar_equity.extend_from_slice(&bar_eqs);
        }

        eprintln!(
            "  P {:2} {} [V2] | {:2} avail, {:2} traded | {}",
            period_idx + 1,
            ed_str,
            active_pool.len(),
            traded_symbols.len(),
            traded_symbols.join(", ")
        );
        eprintln!(
            "       week_ret={:+.2}% trades={} equity={:.2}U",
            week_ret * 100.0,
            total_trades,
            current_equity
        );
        if !new_in.is_empty() || !dropped.is_empty() {
            eprintln!("       change: +{:?} -{:?}", new_in, dropped);
        }

        period_results.push(PeriodResult {
            period_id: period_idx + 1,
            eval_date: ed_str.clone(),
            start_ts,
            end_ts,
            pool: active_pool,
            traded_symbols,
            new_in,
            dropped,
            week_ret,
            equity_start,
            equity_end: current_equity,
            total_trades,
            symbol_stats,
        });
    }

    if period_results.is_empty() {
        anyhow::bail!("回测未产生任何有效周期结果");
    }

    // 4. 汇总整体统计
    let final_equity = current_equity;
    let total_pnl = final_equity - initial_capital;
    let total_ret_pct = (total_pnl / initial_capital) * 100.0;

    // MDD 计算 (逐 bar 盯市)
    let mut peak = initial_capital;
    let mut max_dd = 0.0f64;
    for &eq in &all_bar_equity {
        if eq > peak {
            peak = eq;
        } else if peak > 0.0 {
            let dd = (peak - eq) / peak;
            if dd > max_dd {
                max_dd = dd;
            }
        }
    }
    let mdd_pct = -max_dd * 100.0;

    // Sharpe & 年化计算 (U-1 规范: 年化频率按实际平均间隔)
    let n_periods = period_results.len();
    let n_pos = period_results.iter().filter(|p| p.week_ret > 0.0).count();
    let n_neg = period_results.iter().filter(|p| p.week_ret <= 0.0).count();
    let total_trades_all = period_results.iter().map(|p| p.total_trades).sum();

    let log_rets: Vec<f64> = period_results
        .iter()
        .map(|p| (p.equity_end / p.equity_start).ln())
        .collect();

    let mean_gap_days = if n_periods >= 2 {
        let mut sum_gaps = 0i64;
        for i in 0..n_periods - 1 {
            sum_gaps += (period_results[i + 1].start_ts - period_results[i].start_ts).num_days();
        }
        (sum_gaps as f64) / ((n_periods - 1) as f64)
    } else {
        forward_days as f64
    };

    let periods_per_year = 365.0 / mean_gap_days.max(1e-9);
    let ann_ret = if final_equity > 0.0 && n_periods > 0 {
        (final_equity / initial_capital).powf(periods_per_year / (n_periods as f64)) - 1.0
    } else {
        -1.0
    };

    let mean_log_ret = log_rets.iter().sum::<f64>() / (log_rets.len() as f64);
    let var = if log_rets.len() > 1 {
        log_rets
            .iter()
            .map(|r| (r - mean_log_ret).powi(2))
            .sum::<f64>()
            / ((log_rets.len() - 1) as f64)
    } else {
        0.0
    };
    let vol = var.sqrt() * periods_per_year.sqrt();
    let sharpe = if vol > 0.0 {
        (ann_ret - 0.02) / vol
    } else {
        0.0
    };
    let calmar = if max_dd > 0.0 { ann_ret / max_dd } else { 0.0 };

    Ok(RollingSummary {
        strategy_id: strat_id,
        initial_capital,
        final_equity,
        total_pnl,
        total_ret_pct,
        ann_ret_pct: ann_ret * 100.0,
        mdd_pct,
        sharpe,
        calmar,
        n_periods,
        n_pos_periods: n_pos,
        n_neg_periods: n_neg,
        total_trades: total_trades_all,
        symbols_used: all_used_symbols.len(),
        periods: period_results,
        equity_curve: all_bar_equity,
    })
}

/// T-BT-03: Benchmark 模式固定资金分仓聚合 (与 Python rolling_backtest.py 对齐)
///
/// 核心因果与账本不变量:
/// 1. 联合时间轴 (Union Timeline): 标的异步/分段开盘不截断整体时间轴，消除 intersection 丢收益缺陷；
/// 2. 固定资金分仓 (Fixed Capital Sleeves): 每标的分配初始 1/N 资金，期间不发生隐式再平衡；
/// 3. 前向填充与现金保持: 未开盘或缺席标的对应资金保持 1.0 (现金)，开盘后按最新净值前向填充 (ffill)。
pub(crate) fn aggregate_benchmark_sleeves(
    sym_results: &[(String, SymbolWindowBacktest)],
    pool_size: usize,
    equity_start: f64,
) -> Option<(f64, Vec<f64>, Vec<SymbolPeriodStat>)> {
    let mut union_ts_set: BTreeSet<DateTime<Utc>> = BTreeSet::new();
    for (_, res) in sym_results {
        for ts in &res.timestamps {
            union_ts_set.insert(*ts);
        }
    }

    if union_ts_set.len() < 5 {
        return None;
    }

    let union_ts: Vec<DateTime<Utc>> = union_ts_set.into_iter().collect();
    let n_bars = union_ts.len();
    let weight = 1.0 / (pool_size as f64);
    let mut portfolio_curve = vec![1.0f64; n_bars];
    let mut symbol_stats = Vec::new();

    for (sym, res) in sym_results {
        symbol_stats.push(SymbolPeriodStat {
            symbol: sym.clone(),
            trades: res.stats.total_trades,
            total_ret_pct: res.stats.total_return_pct,
            win_rate_pct: res.stats.win_rate,
        });

        let ts_map: HashMap<DateTime<Utc>, f64> = res
            .timestamps
            .iter()
            .cloned()
            .zip(res.eq.iter().cloned())
            .collect();

        let mut last_val: Option<f64> = None;
        for (b_idx, t) in union_ts.iter().enumerate() {
            let cur_val = match ts_map.get(t) {
                Some(&v) => {
                    last_val = Some(v);
                    v
                }
                None => last_val.unwrap_or(1.0),
            };
            portfolio_curve[b_idx] += weight * (cur_val - 1.0);
        }
    }

    let final_mult = *portfolio_curve.last().unwrap_or(&1.0);
    let week_ret = final_mult - 1.0;
    let bar_eqs: Vec<f64> = portfolio_curve.iter().map(|&m| equity_start * m).collect();

    Some((week_ret, bar_eqs, symbol_stats))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_benchmark_fixed_capital_sleeve_and_union_ts() {
        let t0 = Utc.with_ymd_and_hms(2026, 6, 1, 0, 0, 0).unwrap();
        let t1 = Utc.with_ymd_and_hms(2026, 6, 1, 1, 0, 0).unwrap();
        let t2 = Utc.with_ymd_and_hms(2026, 6, 1, 2, 0, 0).unwrap();
        let t3 = Utc.with_ymd_and_hms(2026, 6, 1, 3, 0, 0).unwrap();
        let t4 = Utc.with_ymd_and_hms(2026, 6, 1, 4, 0, 0).unwrap();
        let t5 = Utc.with_ymd_and_hms(2026, 6, 1, 5, 0, 0).unwrap();

        let res_a = SymbolWindowBacktest {
            bars: vec![],
            signals: vec![],
            trades: vec![],
            eq: vec![1.0, 1.05, 1.10, 1.15, 1.20],
            timestamps: vec![t0, t1, t2, t3, t4],
            stats: BacktestStats::default(),
        };

        let res_b = SymbolWindowBacktest {
            bars: vec![],
            signals: vec![],
            trades: vec![],
            eq: vec![1.0, 1.0, 1.0, 1.0, 1.0],
            timestamps: vec![t1, t2, t3, t4, t5],
            stats: BacktestStats::default(),
        };

        let sym_results = vec![("A".to_string(), res_a), ("B".to_string(), res_b)];

        let (ret2, bar_eqs2, _) = aggregate_benchmark_sleeves(&sym_results, 2, 100.0).unwrap();
        assert_eq!(bar_eqs2.len(), 6, "Union should span all 6 timestamps");
        assert!(
            (ret2 - 0.10).abs() < 1e-12,
            "50%/50% sleeve return should be exactly +10%"
        );
        assert!((bar_eqs2.last().unwrap() - 110.0).abs() < 1e-12);

        let (ret4, bar_eqs4, _) = aggregate_benchmark_sleeves(&sym_results, 4, 100.0).unwrap();
        assert!(
            (ret4 - 0.05).abs() < 1e-12,
            "Sleeve with cash component return should be +5%"
        );
        assert!((bar_eqs4.last().unwrap() - 105.0).abs() < 1e-12);
    }

    #[test]
    fn test_load_breadth_gate_windows_and_matching() {
        let windows = load_breadth_gate_windows();
        assert_eq!(windows.len(), 2, "历史回测应加载 2 个急坠态门禁窗口");
        assert_eq!(windows[0].start, "2026-05-15");
        assert_eq!(windows[1].start, "2026-08-18");

        // Cycle 1 命中
        let dt_in_c1 = Utc.with_ymd_and_hms(2026, 5, 18, 0, 0, 0).unwrap();
        assert!(is_in_breadth_gate(&dt_in_c1, &windows));

        // 窗口外放行
        let dt_out = Utc.with_ymd_and_hms(2026, 6, 1, 0, 0, 0).unwrap();
        assert!(!is_in_breadth_gate(&dt_out, &windows));

        // Cycle 2 命中
        let dt_in_c2 = Utc.with_ymd_and_hms(2026, 8, 20, 0, 0, 0).unwrap();
        assert!(is_in_breadth_gate(&dt_in_c2, &windows));
    }
}
