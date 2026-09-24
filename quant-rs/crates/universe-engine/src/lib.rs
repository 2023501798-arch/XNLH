//! XNLH Rust 原生选股引擎 (universe-engine)
//! =======================================
//! 对 Hyperliquid 全市场标的做内存内截面流动性过滤与策略打分, 产出 Top-N 动态资产池。
//!
//! 数据链: hyperliquid_1h.db (ohlcv_1h 大表) + hl_meta.json (分类元数据,
//! 由 quant/hyperliquid/client.py 产出) → Rayon 并行指标 → 加权综合评分 →
//! `UniverseSelectionResult` (可导出为 universe_hyperliquid.json 兼容配置)。
//!
//! 指标口径 (与工单 2.1 契约一致):
//!   - 流动性: 最近 24h 估算成交额 sum(close*volume); 零成交小时占比 >30% 硬门禁剔除
//!   - 波动率安全带: SMA-ATR(14)/Close 仅保留 0.5% ~ 4.0%
//!   - 动量: 72 小时价格位移收益率
//!   - 趋势效率: Kaufman ER, 72 根窗口 (与动量同窗; 工单式中的 close[0] 取窗口首根)
//!   - 综合得分 = rank(成交额)*0.4 + rank(动量)*0.4 + rank(效率)*0.2
//!
//! 铁律: 全程 UTC; SQL 参数绑定; 禁止 unwrap() 裸 panic (错误一律显式建模)。

use chrono::Utc;
use rayon::prelude::*;
use rusqlite::Connection;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::path::Path;

pub mod asset_score_v2;
pub mod registry;

pub const MAX_ZERO_VOL_RATIO: f64 = 0.30;
pub const ATR_MIN_PCT: f64 = 0.5;
pub const ATR_MAX_PCT: f64 = 4.0;
pub const MOMENTUM_WINDOW: usize = 72;
pub const ER_WINDOW: usize = 72;
pub const ATR_PERIOD: usize = 14;
/// 健康统计所需最少 bar 数 (覆盖动量窗口 + ATR 预热)
pub const MIN_BARS: usize = 96;
pub const RECENT_HOURS: i64 = 24;
pub const LOOKBACK_DAYS_DEFAULT: i64 = 30;
pub const TOP_DEFAULT: usize = 15;

#[derive(thiserror::Error, Debug)]
pub enum UniverseError {
    #[error("数据库错误: {0}")]
    Db(#[from] rusqlite::Error),
    #[error("IO 错误: {0}")]
    Io(#[from] std::io::Error),
    #[error("JSON 解析错误: {0}")]
    Json(#[from] serde_json::Error),
    #[error("{0}")]
    Other(String),
}

#[derive(Debug, Clone)]
pub struct Bar {
    pub ts_ms: i64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume: f64,
}

#[derive(Debug, Clone)]
pub struct SymbolSeries {
    pub symbol: String,
    pub category: String,
    pub bars: Vec<Bar>,
}

/// hl_meta.json 最小解析结构 (与 client.py 快照 schema 对齐)
#[derive(Deserialize)]
struct MetaFile {
    #[serde(default)]
    symbols: BTreeMap<String, MetaEntry>,
}

#[derive(Deserialize)]
struct MetaEntry {
    #[serde(default)]
    category: Option<String>,
    #[serde(rename = "is_delisted", default)]
    is_delisted: bool,
}

pub fn load_meta_categories(path: &Path) -> Result<BTreeMap<String, String>, UniverseError> {
    let raw = std::fs::read_to_string(path)?;
    let meta: MetaFile = serde_json::from_str(&raw)?;
    let mut out = BTreeMap::new();
    for (name, entry) in meta.symbols {
        if !entry.is_delisted {
            out.insert(name, entry.category.unwrap_or_else(|| "unknown".into()));
        }
    }
    Ok(out)
}

/// 定长 UTC 时间戳 "YYYY-MM-DD HH:MM:SS" (字节切片) → 毫秒。
/// 走 rusqlite ValueRef 零拷贝借用路径, ~50ns/行, 全程零分配
/// (对比: SQLite strftime ~4µs/行, NaiveDateTime::parse ~1µs/行)。
fn parse_ts_bytes(b: &[u8]) -> Option<i64> {
    if b.len() != 19 {
        return None;
    }
    let digits = |r: std::ops::Range<usize>| -> Option<i64> {
        b[r].iter().try_fold(0i64, |acc, &c| {
            if c.is_ascii_digit() {
                Some(acc * 10 + (c - b'0') as i64)
            } else {
                None
            }
        })
    };
    let year = digits(0..4)?;
    let month = digits(5..7)?;
    let day = digits(8..10)?;
    let hour = digits(11..13)?;
    let min = digits(14..16)?;
    let sec = digits(17..19)?;
    if !(1..=12).contains(&month) || !(1..=31).contains(&day) {
        return None;
    }
    // Howard Hinnant days_from_civil (proleptic Gregorian)
    let y = if month <= 2 { year - 1 } else { year };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let mp = (month + 9) % 12;
    let doy = (153 * mp + 2) / 5 + day - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    let days = era * 146_097 + doe - 719_468;
    Some((((days * 24 + hour) * 60 + min) * 60 + sec) * 1000)
}

/// 按 symbol 逐个走 (symbol, ts) 索引区间扫描装载近 N 天 K 线。
/// ts 经 ValueRef 零拷贝 + 字节级解析为毫秒 — 每行 6 个数值,
/// 实测整程 (装载 22 万行) 数百毫秒内。
pub fn load_lookback(
    db_path: &Path,
    meta: &BTreeMap<String, String>,
    days: i64,
) -> Result<Vec<SymbolSeries>, UniverseError> {
    use rusqlite::types::{Type, ValueRef};

    let conn = Connection::open_with_flags(db_path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let cutoff = (Utc::now() - chrono::Duration::days(days))
        .format("%Y-%m-%d %H:00:00")
        .to_string();
    let mut stmt = conn.prepare_cached(
        "SELECT ts, open, high, low, close, volume
         FROM ohlcv_1h WHERE symbol = ?1 AND ts >= ?2 ORDER BY ts",
    )?;

    let mut series = Vec::with_capacity(meta.len());
    for (symbol, category) in meta {
        let rows = stmt.query_map([symbol.as_str(), cutoff.as_str()], |row| {
            let ts_ms = match row.get_ref(0)? {
                ValueRef::Text(b) => parse_ts_bytes(b).ok_or_else(|| {
                    rusqlite::Error::FromSqlConversionFailure(
                        0,
                        Type::Text,
                        format!("时间戳解析失败: {}", String::from_utf8_lossy(b)).into(),
                    )
                })?,
                other => {
                    return Err(rusqlite::Error::InvalidColumnType(
                        0,
                        "ts".into(),
                        other.data_type(),
                    ))
                }
            };
            Ok((
                ts_ms,
                row.get::<_, f64>(1)?,
                row.get::<_, f64>(2)?,
                row.get::<_, f64>(3)?,
                row.get::<_, f64>(4)?,
                row.get::<_, f64>(5)?,
            ))
        })?;
        let mut bars = Vec::new();
        for row in rows {
            let (ts_ms, open, high, low, close, volume) = row?;
            bars.push(Bar {
                ts_ms,
                open,
                high,
                low,
                close,
                volume,
            });
        }
        if !bars.is_empty() {
            series.push(SymbolSeries {
                symbol: symbol.clone(),
                category: category.clone(),
                bars,
            });
        }
    }
    Ok(series)
}

// ---- 纯指标函数 (可单测, 不触 IO) ----

/// SMA-ATR(period) / 最新收盘 * 100; bar 数不足 period+1 返回 None
pub fn atr_pct(bars: &[Bar], period: usize) -> Option<f64> {
    if bars.len() < period + 1 {
        return None;
    }
    let trs: Vec<f64> = bars
        .windows(2)
        .map(|w| {
            let prev_close = w[0].close;
            let cur = &w[1];
            (cur.high - cur.low)
                .max((cur.high - prev_close).abs())
                .max((cur.low - prev_close).abs())
        })
        .collect();
    let tail = &trs[trs.len() - period..];
    let atr = tail.iter().sum::<f64>() / period as f64;
    let last_close = bars.last()?.close;
    if last_close == 0.0 {
        return None;
    }
    Some(atr / last_close * 100.0)
}

/// 72 小时价格位移收益率 (close[-1] - close[-window]) / close[-window]
pub fn momentum(bars: &[Bar], window: usize) -> Option<f64> {
    if bars.len() < window + 1 {
        return None;
    }
    let last = bars.last()?.close;
    let base = bars[bars.len() - 1 - window].close;
    if base == 0.0 {
        return None;
    }
    Some((last - base) / base)
}

/// Kaufman 效率比: |净位移| / |路径总和|, 单调序列=1, 来回震荡=0; 路径为 0 记 0
pub fn efficiency_ratio(bars: &[Bar], window: usize) -> Option<f64> {
    if bars.len() < window + 1 {
        return None;
    }
    let seg = &bars[bars.len() - 1 - window..];
    let net = (seg.last()?.close - seg.first()?.close).abs();
    let path: f64 = seg
        .windows(2)
        .map(|w| (w[1].close - w[0].close).abs())
        .sum();
    if path == 0.0 {
        return Some(0.0);
    }
    Some(net / path)
}

/// 最近 hours 小时窗口的估算成交额 (USD) 与平均小时成交量
fn recent_liquidity(bars: &[Bar], hours: i64) -> Option<(f64, f64)> {
    let last = bars.last()?;
    let cutoff = last.ts_ms - (hours - 1) * 3600 * 1000;
    let win: Vec<&Bar> = bars.iter().filter(|b| b.ts_ms >= cutoff).collect();
    if win.is_empty() {
        return None;
    }
    let usd: f64 = win.iter().map(|b| b.close * b.volume).sum();
    let avg_vol = win.iter().map(|b| b.volume).sum::<f64>() / win.len() as f64;
    Some((usd, avg_vol))
}

/// 全装载窗口 (默认 30 天) 的零成交小时占比
pub fn zero_vol_ratio(bars: &[Bar]) -> f64 {
    if bars.is_empty() {
        return 1.0;
    }
    let zeros = bars.iter().filter(|b| b.volume == 0.0).count();
    zeros as f64 / bars.len() as f64
}

#[derive(Debug, Clone)]
pub struct MetricsSnapshot {
    pub usd_24h: f64,
    pub avg_hourly_vol: f64,
    pub zero_vol_ratio: f64,
    pub atr_pct: f64,
    pub momentum_72h: f64,
    pub efficiency_ratio: f64,
}

#[derive(Debug, Clone)]
pub enum GateReject {
    InsufficientBars(usize),
    ZeroVolRatio(f64),
    AtrOutOfRange(f64),
    NonPositivePrice,
}

impl GateReject {
    pub fn reason(&self) -> String {
        match self {
            GateReject::InsufficientBars(n) => format!("K线不足 ({n} < {MIN_BARS})"),
            GateReject::ZeroVolRatio(r) => {
                format!(
                    "零成交占比 {:.1}% > {:.0}%",
                    r * 100.0,
                    MAX_ZERO_VOL_RATIO * 100.0
                )
            }
            GateReject::AtrOutOfRange(a) => format!(
                "ATR% {:.2} 越界 [{:.1}, {:.1}]",
                a, ATR_MIN_PCT, ATR_MAX_PCT
            ),
            GateReject::NonPositivePrice => "非正价格".into(),
        }
    }
}

/// 单标的全部指标 + 门禁; 通过返回快照, 不合格返回剔除原因
pub fn compute_metrics(series: &SymbolSeries) -> Result<MetricsSnapshot, GateReject> {
    if series.bars.len() < MIN_BARS {
        return Err(GateReject::InsufficientBars(series.bars.len()));
    }
    let zv = zero_vol_ratio(&series.bars);
    if zv > MAX_ZERO_VOL_RATIO {
        return Err(GateReject::ZeroVolRatio(zv));
    }
    let atr =
        atr_pct(&series.bars, ATR_PERIOD).ok_or(GateReject::InsufficientBars(series.bars.len()))?;
    if !(ATR_MIN_PCT..=ATR_MAX_PCT).contains(&atr) {
        return Err(GateReject::AtrOutOfRange(atr));
    }
    let mom = momentum(&series.bars, MOMENTUM_WINDOW)
        .ok_or(GateReject::InsufficientBars(series.bars.len()))?;
    let er = efficiency_ratio(&series.bars, ER_WINDOW)
        .ok_or(GateReject::InsufficientBars(series.bars.len()))?;
    if series.bars.last().map(|b| b.close).unwrap_or(0.0) <= 0.0 {
        return Err(GateReject::NonPositivePrice);
    }
    let (usd_24h, avg_hourly_vol) =
        recent_liquidity(&series.bars, RECENT_HOURS).ok_or(GateReject::NonPositivePrice)?;
    Ok(MetricsSnapshot {
        usd_24h,
        avg_hourly_vol,
        zero_vol_ratio: zv,
        atr_pct: atr,
        momentum_72h: mom,
        efficiency_ratio: er,
    })
}

/// 截面百分位排名 (升序, 值越大排名越接近 1.0); 同值按标的字典序破平, 保证确定性
pub fn percentile_ranks(pairs: &[(String, f64)]) -> BTreeMap<String, f64> {
    let n = pairs.len();
    let mut sorted = pairs.to_vec();
    sorted.sort_by(|a, b| {
        a.1.partial_cmp(&b.1)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then(a.0.cmp(&b.0))
    });
    let mut out = BTreeMap::new();
    for (i, (sym, _)) in sorted.iter().enumerate() {
        let rank = if n > 1 {
            i as f64 / (n - 1) as f64
        } else {
            1.0
        };
        out.insert(sym.clone(), rank);
    }
    out
}

#[derive(Debug, Clone)]
pub struct PoolEntry {
    pub symbol: String,
    pub category: String,
    pub score: f64,
    pub rank_usd: f64,
    pub rank_mom: f64,
    pub rank_er: f64,
    pub metrics: MetricsSnapshot,
}

#[derive(Debug, Clone)]
pub struct UniverseSelectionResult {
    pub selection_utc: String,
    pub scanned: usize,
    pub gated: Vec<(String, String)>,
    pub pool: Vec<PoolEntry>,
}

pub const WEIGHT_USD: f64 = 0.4;
pub const WEIGHT_MOM: f64 = 0.4;
pub const WEIGHT_ER: f64 = 0.2;

/// 截面选拔: Rayon 并行算指标 → 门禁 → 三榜百分位 → 加权合成 → Top N
pub fn select_universe(series: Vec<SymbolSeries>, top: usize) -> UniverseSelectionResult {
    let scanned = series.len();
    let computed: Vec<(SymbolSeries, Result<MetricsSnapshot, GateReject>)> = series
        .into_par_iter()
        .map(|s| {
            let m = compute_metrics(&s);
            (s, m)
        })
        .collect();

    let mut gated = Vec::new();
    let mut passed: Vec<(SymbolSeries, MetricsSnapshot)> = Vec::new();
    for (s, m) in computed {
        match m {
            Ok(m) => passed.push((s, m)),
            Err(r) => gated.push((s.symbol, r.reason())),
        }
    }

    let rank_usd = percentile_ranks(
        &passed
            .iter()
            .map(|(s, m)| (s.symbol.clone(), m.usd_24h))
            .collect::<Vec<_>>(),
    );
    let rank_mom = percentile_ranks(
        &passed
            .iter()
            .map(|(s, m)| (s.symbol.clone(), m.momentum_72h))
            .collect::<Vec<_>>(),
    );
    let rank_er = percentile_ranks(
        &passed
            .iter()
            .map(|(s, m)| (s.symbol.clone(), m.efficiency_ratio))
            .collect::<Vec<_>>(),
    );

    let mut pool: Vec<PoolEntry> = passed
        .into_iter()
        .map(|(s, m)| {
            let ru = rank_usd.get(&s.symbol).copied().unwrap_or(0.0);
            let rm = rank_mom.get(&s.symbol).copied().unwrap_or(0.0);
            let re = rank_er.get(&s.symbol).copied().unwrap_or(0.0);
            PoolEntry {
                symbol: s.symbol,
                category: s.category,
                score: WEIGHT_USD * ru + WEIGHT_MOM * rm + WEIGHT_ER * re,
                rank_usd: ru,
                rank_mom: rm,
                rank_er: re,
                metrics: m,
            }
        })
        .collect();

    pool.sort_by(|a, b| {
        b.score
            .partial_cmp(&a.score)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then(
                b.metrics
                    .usd_24h
                    .partial_cmp(&a.metrics.usd_24h)
                    .unwrap_or(std::cmp::Ordering::Equal),
            )
            .then(a.symbol.cmp(&b.symbol))
    });
    pool.truncate(top);

    UniverseSelectionResult {
        selection_utc: Utc::now().format("%Y-%m-%dT%H:%M:%SZ").to_string(),
        scanned,
        gated,
        pool,
    }
}

/// 导出为 universe_hyperliquid.json 兼容配置 (字段为既有 schema 的超集)
pub fn export_json(
    result: &UniverseSelectionResult,
    max_active_positions: usize,
) -> serde_json::Value {
    let metadata: serde_json::Map<String, serde_json::Value> = result
        .pool
        .iter()
        .map(|e| {
            (
                e.symbol.clone(),
                serde_json::json!({
                    "category": e.category,
                    "avg_hourly_vol": e.metrics.avg_hourly_vol,
                    "est_daily_usd_vol": e.metrics.usd_24h,
                    "atr_pct": e.metrics.atr_pct,
                    "momentum_72h": e.metrics.momentum_72h,
                    "efficiency_ratio": e.metrics.efficiency_ratio,
                    "score": e.score,
                }),
            )
        })
        .collect();
    serde_json::json!({
        "exchange": "hyperliquid",
        "engine": "universe-engine (rust)",
        "update_time_utc": result.selection_utc,
        "pool_size": result.pool.len(),
        "max_active_positions": max_active_positions,
        "symbols": result.pool.iter().map(|e| e.symbol.clone()).collect::<Vec<_>>(),
        "metadata": serde_json::Value::Object(metadata),
    })
}

pub fn write_json(
    result: &UniverseSelectionResult,
    path: &Path,
    max_active_positions: usize,
) -> Result<(), UniverseError> {
    let payload = export_json(result, max_active_positions);
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    std::fs::write(path, serde_json::to_string_pretty(&payload)? + "\n")?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bar(ts_ms: i64, high: f64, low: f64, close: f64, volume: f64) -> Bar {
        Bar {
            ts_ms,
            open: close,
            high,
            low,
            close,
            volume,
        }
    }

    fn hourly_bars(closes: &[f64]) -> Vec<Bar> {
        let t0 = 1_788_000_000_000i64; // 任意 UTC 毫秒锚点
        closes
            .iter()
            .enumerate()
            .map(|(i, &c)| {
                let spread = c * 0.001;
                bar(t0 + i as i64 * 3_600_000, c + spread, c - spread, c, 100.0)
            })
            .collect()
    }

    #[test]
    fn atr_constant_range_is_price_relative() {
        // 每根 bar high-low 恒为 2.0, prev_close 恰为区间端点 → TR 恒 2.0
        let mut bars = Vec::new();
        let t0 = 1_788_000_000_000i64;
        for i in 0..20 {
            let c = 100.0;
            bars.push(bar(t0 + i as i64 * 3_600_000, c + 1.0, c - 1.0, c, 1.0));
        }
        let atr = atr_pct(&bars, 14).expect("atr");
        assert!((atr - 2.0 / 100.0 * 100.0).abs() < 1e-9);
        assert_eq!(atr, 2.0);
    }

    #[test]
    fn atr_insufficient_bars_returns_none() {
        let bars = hourly_bars(&[100.0; ATR_PERIOD]);
        assert!(atr_pct(&bars, ATR_PERIOD).is_none());
    }

    #[test]
    fn momentum_linear_rise() {
        // 73 根收盘从 100 线性升到 110 → 72h 动量 = 0.10
        let closes: Vec<f64> = (0..=72).map(|i| 100.0 + i as f64 * 10.0 / 72.0).collect();
        let mom = momentum(&hourly_bars(&closes), 72).expect("momentum");
        assert!((mom - 0.10).abs() < 1e-9);
    }

    #[test]
    fn momentum_insufficient_bars_returns_none() {
        let closes = vec![100.0; MOMENTUM_WINDOW];
        assert!(momentum(&hourly_bars(&closes), MOMENTUM_WINDOW).is_none());
    }

    #[test]
    fn efficiency_ratio_monotonic_is_one_flat_is_zero() {
        let rising: Vec<f64> = (0..=ER_WINDOW).map(|i| 100.0 + i as f64).collect();
        let er_up = efficiency_ratio(&hourly_bars(&rising), ER_WINDOW).expect("er");
        assert!((er_up - 1.0).abs() < 1e-9);

        // 来回震荡: 净位移 0 → ER 0
        let zigzag: Vec<f64> = (0..=ER_WINDOW)
            .map(|i| if i % 2 == 0 { 100.0 } else { 101.0 })
            .collect();
        let er_zz = efficiency_ratio(&hourly_bars(&zigzag), ER_WINDOW).expect("er");
        assert!(er_zz.abs() < 1e-9);
    }

    #[test]
    fn zero_vol_ratio_counts_zeros() {
        let mut bars = hourly_bars(&[100.0; 10]);
        bars[0].volume = 0.0;
        bars[1].volume = 0.0;
        assert!((zero_vol_ratio(&bars) - 0.2).abs() < 1e-9);
    }

    #[test]
    fn gate_rejects_zero_vol_and_atr_band() {
        let mut bars = hourly_bars(&vec![100.0; MIN_BARS + 1]);
        for b in bars.iter_mut().take((MIN_BARS as f64 * 0.5) as usize) {
            b.volume = 0.0; // 50% 零成交 → 拒
        }
        assert!(matches!(
            compute_metrics(&series_of(bars)),
            Err(GateReject::ZeroVolRatio(_))
        ));

        // 高波越界: 每根 ±3% 震荡 → ATR% ≈ 3.0 (>4.0 需要更大, 取 5%)
        let mut bars = hourly_bars(&vec![100.0; MIN_BARS + 1]);
        for b in bars.iter_mut() {
            b.high = b.close * 1.05;
            b.low = b.close * 0.95;
        }
        assert!(matches!(
            compute_metrics(&series_of(bars)),
            Err(GateReject::AtrOutOfRange(_))
        ));
    }

    #[test]
    fn parse_ts_bytes_matches_chrono() {
        for s in [
            "2026-09-06 14:00:00",
            "1970-01-01 00:00:00",
            "2024-02-29 23:59:59",
            "2000-01-01 12:34:56",
            "2026-01-01 00:00:00",
        ] {
            let expected = chrono::NaiveDateTime::parse_from_str(s, "%Y-%m-%d %H:%M:%S")
                .expect("chrono 基准解析")
                .and_utc()
                .timestamp_millis();
            assert_eq!(
                parse_ts_bytes(s.as_bytes()),
                Some(expected),
                "对拍失败: {s}"
            );
        }
        assert_eq!(parse_ts_bytes(b"bad"), None);
        assert_eq!(parse_ts_bytes(b"2026-13-01 00:00:00"), None);
    }

    #[test]
    fn percentile_ranks_ascending_and_deterministic() {
        let pairs = vec![("A".into(), 10.0), ("B".into(), 20.0), ("C".into(), 30.0)];
        let ranks = percentile_ranks(&pairs);
        assert_eq!(ranks["A"], 0.0);
        assert_eq!(ranks["B"], 0.5);
        assert_eq!(ranks["C"], 1.0);
    }

    #[test]
    fn export_json_matches_pool_config_schema() {
        let closes: Vec<f64> = (0..MIN_BARS + 1).map(|i| 100.0 + i as f64 * 0.1).collect();
        let mut bars = hourly_bars(&closes);
        for b in bars.iter_mut() {
            b.high = b.close * 1.01;
            b.low = b.close * 0.99;
            b.volume = 1000.0;
        }
        let result = select_universe(vec![series_of(bars)], 15);
        let payload = export_json(&result, 5);
        for key in [
            "exchange",
            "update_time_utc",
            "pool_size",
            "max_active_positions",
            "symbols",
            "metadata",
        ] {
            assert!(payload.get(key).is_some(), "缺少键 {key}");
        }
        assert_eq!(payload["pool_size"], 1);
    }

    fn series_of(bars: Vec<Bar>) -> SymbolSeries {
        SymbolSeries {
            symbol: "TEST-SYM".into(),
            category: "crypto".into(),
            bars,
        }
    }

    #[test]
    fn test_extract_trade_er24_features() {
        let mut bars = Vec::new();
        // 构造单调上涨的 30 根 K 线 (ER 接近 1.0)
        for i in 0..30 {
            bars.push(Bar {
                ts_ms: (i as i64 + 1) * 3600 * 1000,
                open: 100.0 + i as f64,
                high: 101.0 + i as f64,
                low: 99.5 + i as f64,
                close: 100.5 + i as f64,
                volume: 100.0,
            });
        }
        let mut map = std::collections::HashMap::new();
        map.insert("TEST-SYM".to_string(), bars);

        let trades = vec![
            ("TEST-SYM".to_string(), 28 * 3600 * 1000, 0.08), // 大赢家
            ("TEST-SYM".to_string(), 29 * 3600 * 1000, -0.03), // 止损
        ];

        let (feats, report) = extract_trade_er24_features(&trades, &map);
        assert_eq!(feats.len(), 2);
        assert_eq!(report.total_trades, 2);
        assert!(feats[0].is_big_winner);
        assert!(feats[0].er24 > 0.8);
    }
}

/// T-18: 历史交易 ER(24) 效率比特征关联记录
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TradeErFeature {
    pub symbol: String,
    pub entry_ts_ms: i64,
    pub pnl_pct: f64,
    pub er24: f64,
    pub is_winner: bool,
    pub is_big_winner: bool, // pnl >= 5%
}

/// T-18: ER(24) 效率比与收益/大赢家分布统计报告
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Er24AnalysisReport {
    pub total_trades: usize,
    pub high_er_count: usize,
    pub high_er_win_rate: f64,
    pub low_er_count: usize,
    pub low_er_win_rate: f64,
    pub big_winner_avg_er: f64,
    pub loss_avg_er: f64,
}

pub fn extract_trade_er24_features(
    trades: &[(String, i64, f64)], // (symbol, entry_ts_ms, pnl_pct)
    bars_by_symbol: &std::collections::HashMap<String, Vec<Bar>>,
) -> (Vec<TradeErFeature>, Er24AnalysisReport) {
    const TRADE_ER_WINDOW: usize = 24;
    let mut features = Vec::new();
    for (sym, entry_ts, pnl) in trades {
        if let Some(bars) = bars_by_symbol.get(sym) {
            // 筛选开仓时刻之前的历史 bar (用于计算 24 周期 ER)
            let past_bars: Vec<Bar> = bars
                .iter()
                .filter(|b| b.ts_ms <= *entry_ts)
                .cloned()
                .collect();
            if past_bars.len() > TRADE_ER_WINDOW {
                if let Some(er) = efficiency_ratio(&past_bars, TRADE_ER_WINDOW) {
                    features.push(TradeErFeature {
                        symbol: sym.clone(),
                        entry_ts_ms: *entry_ts,
                        pnl_pct: *pnl,
                        er24: er,
                        is_winner: *pnl > 0.0,
                        is_big_winner: *pnl >= 0.05,
                    });
                }
            }
        }
    }

    let total = features.len();
    if total == 0 {
        return (
            features,
            Er24AnalysisReport {
                total_trades: 0,
                high_er_count: 0,
                high_er_win_rate: 0.0,
                low_er_count: 0,
                low_er_win_rate: 0.0,
                big_winner_avg_er: 0.0,
                loss_avg_er: 0.0,
            },
        );
    }

    let threshold = 0.40;
    let high_er: Vec<&TradeErFeature> = features.iter().filter(|f| f.er24 >= threshold).collect();
    let low_er: Vec<&TradeErFeature> = features.iter().filter(|f| f.er24 < threshold).collect();

    let high_win = high_er.iter().filter(|f| f.is_winner).count();
    let low_win = low_er.iter().filter(|f| f.is_winner).count();

    let big_winners: Vec<&TradeErFeature> = features.iter().filter(|f| f.is_big_winner).collect();
    let losses: Vec<&TradeErFeature> = features.iter().filter(|f| !f.is_winner).collect();

    let big_winner_avg_er = if !big_winners.is_empty() {
        big_winners.iter().map(|f| f.er24).sum::<f64>() / big_winners.len() as f64
    } else {
        0.0
    };

    let loss_avg_er = if !losses.is_empty() {
        losses.iter().map(|f| f.er24).sum::<f64>() / losses.len() as f64
    } else {
        0.0
    };

    let report = Er24AnalysisReport {
        total_trades: total,
        high_er_count: high_er.len(),
        high_er_win_rate: if !high_er.is_empty() {
            high_win as f64 / high_er.len() as f64
        } else {
            0.0
        },
        low_er_count: low_er.len(),
        low_er_win_rate: if !low_er.is_empty() {
            low_win as f64 / low_er.len() as f64
        } else {
            0.0
        },
        big_winner_avg_er,
        loss_avg_er,
    };

    (features, report)
}
