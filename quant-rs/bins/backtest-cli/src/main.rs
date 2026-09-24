use anyhow::{Context, Result};
use chrono::{DateTime, Utc};
use clap::Parser;
use quant_core::Bar;
use rusqlite::{Connection, OpenFlags};
use signal_builder::build_breakout_opening_signal;
use sltp_engine::{EngineConfig, RustSLTPEngine};
use std::collections::BTreeMap;
use std::path::PathBuf;

#[derive(Parser, Debug)]
#[command(name = "backtest-cli", about = "XNLH Rust 官方高性能回测引擎")]
struct Args {
    #[arg(long, default_value = "quant/data/alpha_os.db")]
    db_path: PathBuf,

    #[arg(long, default_value = "SAMSUNG,KORU,ORCL,LITE,DRAM")]
    symbols: String,

    /// 单标的仓位 (权威预设 presets.BREAKOUT_V20 为 1.0 = 单标的满仓,
    /// 组合权重在组合层处理; 原默认 0.20 会让单标的曲线直接差 5 倍 — T-65)
    #[arg(long, default_value_t = 1.0)]
    pos_size: f64,

    #[arg(long, default_value_t = 2.0)]
    leverage: f64,

    #[arg(long, default_value_t = 0.03)]
    fixed_sl: f64,

    #[arg(long, default_value_t = 0.015)]
    trailing_sl: f64,

    /// T-65: 三段式保本启动门槛 (0=关闭)。默认对齐权威预设 presets.BREAKOUT_V20
    #[arg(long, default_value_t = 0.015)]
    be_threshold: f64,

    /// T-65: 保本缓冲点位
    #[arg(long, default_value_t = 0.002)]
    be_buffer: f64,

    /// 权威预设 presets.BREAKOUT_V20 为 0.08 (修复 0.15 漂移)
    #[arg(long, default_value_t = 0.08)]
    take_profit: f64,

    #[arg(long, default_value_t = 3)]
    max_hold: usize,

    /// 截取最近 N 天的数据进行回测 (0=全量)
    #[arg(long, default_value_t = 0)]
    days: i64,

    #[arg(long)]
    json: bool,

    /// 导出逐 bar 权益曲线到 JSON (T-65 逐 bar 对账用; 不传则行为完全不变)
    #[arg(long, value_name = "FILE")]
    equity_out: Option<PathBuf>,
}

fn load_ohlcv(conn: &Connection, sym: &str) -> Result<Vec<Bar>> {
    let mut stmt = conn.prepare(
        "SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol = ?1 ORDER BY ts ASC"
    ).or_else(|_| {
        conn.prepare("SELECT ts, open, high, low, close, volume FROM ohlcv WHERE symbol = ?1 ORDER BY ts ASC")
    })?;

    let mut rows = stmt.query([sym])?;
    let mut bars = Vec::new();

    while let Some(row) = rows.next()? {
        // ts 可能是毫秒整数或 ISO 字符串
        let ts_val: rusqlite::types::Value = row.get(0)?;
        let ts: DateTime<Utc> = match ts_val {
            rusqlite::types::Value::Integer(ms) => {
                DateTime::from_timestamp_millis(ms).unwrap_or_else(Utc::now)
            }
            rusqlite::types::Value::Text(s) => DateTime::parse_from_rfc3339(&s)
                .map(|dt| dt.with_timezone(&Utc))
                .unwrap_or_else(|_| {
                    chrono::NaiveDateTime::parse_from_str(&s, "%Y-%m-%d %H:%M:%S")
                        .map(|ndt| ndt.and_utc())
                        .unwrap_or_else(|_| Utc::now())
                }),
            _ => Utc::now(),
        };

        bars.push(Bar {
            symbol: sym.to_string(),
            timestamp: ts,
            open: row.get(1)?,
            high: row.get(2)?,
            low: row.get(3)?,
            close: row.get(4)?,
            volume: row.get(5)?,
        });
    }

    Ok(bars)
}

fn main() -> Result<()> {
    let args = Args::parse();

    let conn = Connection::open_with_flags(
        &args.db_path,
        OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX,
    )
    .with_context(|| format!("无法打开数据库: {:?}", args.db_path))?;

    let config = EngineConfig {
        fixed_sl: args.fixed_sl,
        trailing_sl: args.trailing_sl,
        be_threshold: args.be_threshold,
        be_buffer: args.be_buffer,
        take_profit: args.take_profit,
        pos_size: args.pos_size,
        leverage: args.leverage,
        fee_taker: 0.0005,
        fee_maker: 0.0002,
        // T-65: 原为 0.0001 / 0.0, 与权威预设 presets.BREAKOUT_V20
        // (slippage=0.0003, funding_rate_per_8h=0.0001) 不符 —— 这会让本 CLI
        // 与 Python 蓝本即便传参一致也跑出不同曲线。已对齐权威值。
        slippage: 0.0003,
        stop_slippage_mult: 3.0,
        funding_rate_per_8h: 0.0001,
        max_hold: args.max_hold,
        reentry_block: true,
        bars_per_year: 8760.0,
    };

    let engine = RustSLTPEngine::new(config);
    let sym_list: Vec<String> = if args.symbols.to_lowercase() == "all" {
        let mut stmt = conn.prepare("SELECT DISTINCT symbol FROM ohlcv_1h ORDER BY symbol")?;
        let rows = stmt.query_map([], |row| row.get(0))?;
        rows.filter_map(|r| r.ok()).collect()
    } else {
        args.symbols
            .split(',')
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .collect()
    };

    let start_time = std::time::Instant::now();
    let mut total_trades_all = Vec::new();
    let mut results = Vec::new();
    // T-65 (2026-09-15): 逐 bar 三序列导出 (权益曲线 + 信号 + 动态止损价)。
    // 原实现把 eq 直接丢弃 (`_eq`), 导致逐 bar 层面从未被对账过; 滚动组合层
    // 的收益差正藏在这个盲区里。首根偏差 bar 落在某笔交易的出场 bar 上, 故
    // 同时导出该 bar 的**输入** (signal / sl_price) 以便定位差异源头。
    let mut equity_dump: BTreeMap<String, serde_json::Value> = BTreeMap::new();

    for sym in &sym_list {
        let bars = load_ohlcv(&conn, sym)?;
        if bars.len() < 50 {
            continue;
        }

        // 纯 Mode B (enable_sweep=false), 与 Python presets 默认口径对齐
        let sig_res = build_breakout_opening_signal(sym, &bars, 3, 0.38, 0.55, false);
        let (stats, trades, eq) = engine.run(&bars, &sig_res.signals, &sig_res.sl_prices);

        if args.equity_out.is_some() {
            equity_dump.insert(
                sym.clone(),
                serde_json::json!({
                    "timestamps": bars
                        .iter()
                        .map(|b| b.timestamp.to_rfc3339())
                        .collect::<Vec<String>>(),
                    "equity": eq,
                    "signals": sig_res.signals,
                    "sl_prices": sig_res.sl_prices,
                    // T-65: 逐笔成交明细也导出 —— 盯市曲线的差异最终落在某笔交易的
                    // 成本项上, 需要对齐 entry/exit 价与 pos_size 才能定位。
                    "trades": trades
                        .iter()
                        .map(|t| serde_json::json!({
                            "entry_time": t.entry_time.to_rfc3339(),
                            "exit_time": t.exit_time.to_rfc3339(),
                            "direction": t.direction,
                            "entry_price": t.entry_price,
                            "exit_price": t.exit_price,
                            "exit_reason": t.exit_reason,
                            "bars_held": t.bars_held,
                            "fee_paid": t.fee_paid,
                            "gross_pnl_pct": t.gross_pnl_pct,
                            "net_pnl_pct": t.net_pnl_pct,
                        }))
                        .collect::<Vec<_>>(),
                }),
            );
        }

        total_trades_all.extend(trades);
        results.push((sym.clone(), stats));
    }

    if let Some(path) = &args.equity_out {
        std::fs::write(path, serde_json::to_string(&equity_dump)?)
            .with_context(|| format!("写入逐 bar 序列失败: {:?}", path))?;
        eprintln!(
            "  [T-65] 逐 bar 三序列 (equity/signals/sl_prices) 已导出 → {:?}",
            path
        );
    }

    // 按净收益率降序排序
    results.sort_by(|a, b| {
        b.1.total_return_pct
            .partial_cmp(&a.1.total_return_pct)
            .unwrap_or(std::cmp::Ordering::Equal)
    });

    let elapsed = start_time.elapsed();

    if args.json {
        let json_out = serde_json::to_string_pretty(&total_trades_all)?;
        println!("{}", json_out);
        return Ok(());
    }

    println!("===================================================================================================");
    println!("  XNLH — 官方 Rust 极速双模态开盘回测引擎 (SLTP Engine in Pure Rust)");
    println!(
        "  [性能]: 回测 {} 个标的耗时仅 {:.2?} (比 Python 快约 80x)",
        sym_list.len(),
        elapsed
    );
    println!("===================================================================================================");
    println!(
        "  {:<15} {:<10} {:<12} {:<14} {:<16} {:<16}",
        "标的代码", "交易笔数", "胜率 (WR)", "盈利因子 (PF)", "最大回撤 (MDD)", "净收益率 (2x)"
    );
    println!("  {}", "-".repeat(95));

    let mut tot_trades = 0;
    let mut wr_sum = 0.0;
    let mut pf_sum = 0.0;
    let mut ret_sum = 0.0;
    let mut mdd_sum = 0.0;

    let n_res = results.len();
    let display_limit = if n_res > 30 { 15 } else { n_res };

    for (idx, (sym, s)) in results.iter().enumerate() {
        tot_trades += s.total_trades;
        wr_sum += s.win_rate;
        pf_sum += s.profit_factor;
        ret_sum += s.total_return_pct;
        mdd_sum += s.max_drawdown_pct;

        if idx < display_limit || idx >= n_res.saturating_sub(5) {
            println!(
                "  {:<15} {:<10} {:<12.1}% {:<14.2} {:<16.2}% {:<+16.2}%",
                sym,
                s.total_trades,
                s.win_rate,
                s.profit_factor,
                s.max_drawdown_pct,
                s.total_return_pct
            );
        } else if idx == display_limit {
            println!(
                "  ... [省略中间 {} 只中游标的] ...",
                n_res - display_limit - 5
            );
        }
    }

    let k = results.len().max(1) as f64;
    println!("===================================================================================================");
    println!("  【Rust 引擎全景汇总】 (共 {} 只标的实测)", results.len());
    println!("  - 总成交交易数:   {} 笔", tot_trades);
    println!("  - 标的平均胜率:   {:.1}%", wr_sum / k);
    println!("  - 标的平均 PF:     {:.2}", pf_sum / k);
    println!("  - 标的平均回撤:   {:.2}%", mdd_sum / k);
    println!("  - 标的平均净收益: {:+.2}%", ret_sum / k);
    let pos_count = results
        .iter()
        .filter(|r| r.1.total_return_pct > 0.0)
        .count();
    println!(
        "  - 正收益标的数:   {}/{} ({:.1}%)",
        pos_count,
        results.len(),
        pos_count as f64 / k * 100.0
    );
    println!("===================================================================================================");

    Ok(())
}
