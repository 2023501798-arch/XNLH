use anyhow::{Context, Result};
use chrono::{DateTime, Utc};
use clap::Parser;
use portfolio_engine::{
    PortfolioBacktestEngine, PortfolioConfig, PortfolioResult, SymbolData, SymbolRules,
};
use quant_core::Bar;
use rusqlite::{Connection, OpenFlags};
use serde::Deserialize;
use signal_builder::build_breakout_opening_signal;
use std::collections::HashMap;
use std::io::{self, Read};
use std::path::PathBuf;

#[derive(Parser, Debug)]
#[command(name = "portfolio-cli", about = "XNLH 官方高性能组合级回测与风控引擎")]
struct Args {
    /// 直接从 JSON 载入完整测试数据 (供对账与测试使用, "-" 代表 stdin)
    #[arg(long)]
    input_json: Option<PathBuf>,

    /// 数据库路径 (默认从 SQLite 读取)
    #[arg(long, default_value = "quant/data/alpha_os.db")]
    db_path: PathBuf,

    /// 参与组合的标的 (逗号分隔, 如: SAMSUNG,KORU,ORCL)
    #[arg(long)]
    symbols: Option<String>,

    /// 标的权重 (逗号分隔, 如: 0.34,0.33,0.33, 不指定则等权)
    #[arg(long)]
    weights: Option<String>,

    #[arg(long, default_value_t = 500.0)]
    initial_capital: f64,

    /// 账户杠杆倍数 (实盘默认 2.0x)
    #[arg(long, default_value_t = 2.0)]
    leverage: f64,

    #[arg(long, default_value_t = 3)]
    max_positions: usize,

    // 以下默认值原为币安时代遗留值, 与生产预设 (BREAKOUT_V20) 不符,
    // 手动误用会跑出非生产口径曲线。已对齐:
    //   SL 5%→3% / trailing 4%→1.5% / TP 5%→8%
    //   taker 0.0005→0.000086 (HL VIP0) / maker 0.0002→0.000029 / 滑点 0.0005→0.0002
    #[arg(long, default_value_t = 0.03)]
    fixed_sl: f64,

    #[arg(long, default_value_t = 0.015)]
    trailing_sl: f64,

    #[arg(long, default_value_t = 0.08)]
    take_profit: f64,

    #[arg(long, default_value_t = 0.000086)]
    fee_taker: f64,

    #[arg(long, default_value_t = 0.000029)]
    fee_maker: f64,

    #[arg(long, default_value_t = 0.0002)]
    slippage: f64,

    #[arg(long, default_value_t = 3.0)]
    stop_slippage_mult: f64,

    #[arg(long, default_value_t = 0.0001)]
    funding_rate_per_8h: f64,

    #[arg(long, default_value_t = 3.0)]
    max_hold_hours: f64,

    #[arg(long, default_value_t = 1.0)]
    bar_hours: f64,

    #[arg(long, default_value_t = 0.10)]
    kill_switch_dd: f64,

    #[arg(long, default_value_t = 0.05)]
    kill_switch_daily_loss: f64,

    #[arg(long, default_value_t = 2)]
    kill_switch_cooldown_bars: usize,

    #[arg(long, default_value_t = 1460.0)]
    bars_per_year: f64,

    /// 开启日桶去重: 每标的每日仅限一笔新开仓 (与实盘一致)
    #[arg(long)]
    daily_bucket: bool,

    #[arg(long)]
    json: bool,
}

#[derive(Deserialize)]
struct InputJsonPayload {
    #[serde(default)]
    config: Option<PortfolioConfig>,
    #[serde(default)]
    rules: HashMap<String, SymbolRules>,
    symbol_order: Vec<String>,
    data: HashMap<String, JsonSymbolData>,
}

#[derive(Deserialize)]
struct JsonSymbolData {
    bars: Vec<Bar>,
    signals: Vec<i32>,
}

fn load_ohlcv_from_db(conn: &Connection, sym: &str) -> Result<Vec<Bar>> {
    let mut stmt = conn
        .prepare(
            "SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol = ?1 ORDER BY ts ASC",
        )
        .or_else(|_| {
            conn.prepare(
                "SELECT ts, open, high, low, close, volume FROM ohlcv WHERE symbol = ?1 ORDER BY ts ASC",
            )
        })?;

    let mut rows = stmt.query([sym])?;
    let mut bars = Vec::new();

    while let Some(row) = rows.next()? {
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

fn run_from_json(path: PathBuf) -> Result<PortfolioResult> {
    let raw = if path.to_str() == Some("-") {
        let mut buf = String::new();
        io::stdin().read_to_string(&mut buf)?;
        buf
    } else {
        std::fs::read_to_string(&path).with_context(|| format!("读取输入 JSON 失败: {:?}", path))?
    };

    let payload: InputJsonPayload =
        serde_json::from_str(&raw).with_context(|| "解析 InputJsonPayload 失败")?;

    let config = payload.config.unwrap_or_default();
    let engine = PortfolioBacktestEngine::new(config).with_rules(payload.rules);

    let mut data_map = HashMap::new();
    for (sym, sdata) in payload.data.iter() {
        data_map.insert(
            sym.clone(),
            SymbolData {
                bars: &sdata.bars,
                signals: &sdata.signals,
            },
        );
    }

    let res = engine.run(&payload.symbol_order, &data_map);
    Ok(res)
}

fn main() -> Result<()> {
    let args = Args::parse();

    if let Some(path) = args.input_json {
        let res = run_from_json(path)?;
        println!("{}", serde_json::to_string_pretty(&res)?);
        return Ok(());
    }

    let sym_str = args
        .symbols
        .unwrap_or_else(|| "SAMSUNG,KORU,ORCL".to_string());
    let symbols: Vec<String> = sym_str.split(',').map(|s| s.trim().to_string()).collect();

    let weights_vec: Vec<f64> = if let Some(w_str) = args.weights {
        w_str
            .split(',')
            .filter_map(|s| s.trim().parse::<f64>().ok())
            .collect()
    } else {
        let eq_w = 1.0 / symbols.len() as f64;
        vec![eq_w; symbols.len()]
    };

    let mut weights = HashMap::new();
    for (i, sym) in symbols.iter().enumerate() {
        let w = weights_vec.get(i).copied().unwrap_or(0.0);
        weights.insert(sym.clone(), w);
    }

    let conn = Connection::open_with_flags(
        &args.db_path,
        OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX,
    )
    .with_context(|| format!("无法打开数据库: {:?}", args.db_path))?;

    let mut all_bars = HashMap::new();
    let mut all_signals = HashMap::new();

    for sym in &symbols {
        let bars = load_ohlcv_from_db(&conn, sym)?;
        if bars.len() < 50 {
            eprintln!("警告: {} 数据不足 50 根，跳过", sym);
            continue;
        }
        // 纯 Mode B (enable_sweep=false), 与 Python presets 默认口径对齐
        let sig_res = build_breakout_opening_signal(sym, &bars, 3, 0.38, 0.55, false);
        all_bars.insert(sym.clone(), bars);
        all_signals.insert(sym.clone(), sig_res.signals);
    }

    let mut data_map = HashMap::new();
    for sym in &symbols {
        if let (Some(b), Some(s)) = (all_bars.get(sym), all_signals.get(sym)) {
            data_map.insert(
                sym.clone(),
                SymbolData {
                    bars: b,
                    signals: s,
                },
            );
        }
    }

    let config = PortfolioConfig {
        initial_capital: args.initial_capital,
        weights,
        leverage: args.leverage,
        fixed_sl: args.fixed_sl,
        trailing_sl: args.trailing_sl,
        take_profit: args.take_profit,
        fee_taker: args.fee_taker,
        fee_maker: args.fee_maker,
        slippage: args.slippage,
        stop_slippage_mult: args.stop_slippage_mult,
        funding_rate_per_8h: args.funding_rate_per_8h,
        max_hold_hours: args.max_hold_hours,
        bar_hours: args.bar_hours,
        max_positions: args.max_positions,
        sweep_last_position: true,
        sweep_reserve: 0.98,
        kill_switch_dd: args.kill_switch_dd,
        kill_switch_daily_loss: args.kill_switch_daily_loss,
        kill_switch_cooldown_bars: args.kill_switch_cooldown_bars,
        bars_per_year: args.bars_per_year,
        daily_bucket: args.daily_bucket,
    };

    let engine = PortfolioBacktestEngine::new(config);
    let res = engine.run(&symbols, &data_map);

    if args.json {
        println!("{}", serde_json::to_string_pretty(&res)?);
    } else {
        println!("===============================================================");
        println!("  XNLH 官方组合回测与风控结果 (Portfolio Engine)");
        println!("===============================================================");
        println!(
            "  初始资金: ${:.2}  |  最终净值: ${:.2}",
            args.initial_capital,
            res.equity.last().copied().unwrap_or(0.0)
        );
        println!(
            "  总收益率: {:+.2}%  |  年化收益: {:+.2}%",
            res.stats.total_ret_pct, res.stats.ann_ret_pct
        );
        println!(
            "  最大回撤: {:.2}%   |  夏普比率: {:.3}  |  Calmar: {:.2}",
            res.stats.mdd_pct, res.stats.sharpe, res.stats.calmar
        );
        println!(
            "  总交易数: {} 笔    |  胜率: {:.1}%    |  Profit Factor: {:.2}",
            res.stats.trades, res.stats.wr_pct, res.stats.pf
        );
        println!(
            "  单笔均盈: {:+.2}%  |  单笔均亏: {:+.2}%  |  平均持仓: {:.1} bars",
            res.stats.avg_win_pct, res.stats.avg_loss_pct, res.stats.avg_hold
        );
        println!(
            "  风控熔断: {} 次触发 |  冷冻周期: {} bars",
            res.kill_switch.triggers, res.kill_switch.halted_bars
        );
        println!("  出场统计: {:?}", res.stats.exit_types);
        println!("===============================================================");
    }

    Ok(())
}
