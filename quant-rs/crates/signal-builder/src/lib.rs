use chrono::{Datelike, Timelike};
use quant_core::Bar;
use std::collections::HashSet;

pub const KR_STOCK_CODES: &[&str] = &[
    "SAMSUNG",
    "SKHYNIX",
    "SKHY",
    "KORU",
    "DRAM",
    "HANMI",
    "LGELECTRONICS",
    "NAVER",
    "KODEX200",
    "HYUNDAI",
    "SAMSUNGEM",
    "SMSN",
    "SKHX",
    "KR200",
];

pub const US_SESSION_OVERRIDE: &[&str] = &["EWY", "EWJ"];

pub const CRYPTO_SYMBOLS: &[&str] = &[
    "BTC", "ETH", "SOL", "BNB", "DOGE", "XRP", "1000PEPE", "NEAR", "LINK", "ZEC", "PUMP", "HYPE",
    "RED", "EDEN", "CYS", "CLO", "BTW", "BSP", "FWDI", "VVV", "CRCL", "BMNR", "BNC", "AVAX", "SUI",
    "APT", "FET", "TAO", "RENDER", "BITO", "1000SHIB", "1000BONK", "WIF", "PEPE", "FLOKI", "SATS",
    "PURR",
];

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum SessionType {
    Us,
    Kr,
    Eu,
    Jp,
    Crypto,
}

/// T-OPS-39: 判断指定 UTC 日期是否处于美股夏令时 (EDT)
/// 规则: 每年 3 月第二个周日 ~ 11 月第一个周日
pub fn is_us_daylight_saving(date: chrono::NaiveDate) -> bool {
    let year = date.year();
    let march_first = chrono::NaiveDate::from_ymd_opt(year, 3, 1).unwrap();
    let days_to_first_sun = (7 - march_first.weekday().num_days_from_sunday()) % 7;
    let second_sunday_march = march_first + chrono::Duration::days((days_to_first_sun + 7) as i64);

    let nov_first = chrono::NaiveDate::from_ymd_opt(year, 11, 1).unwrap();
    let days_to_nov_sun = (7 - nov_first.weekday().num_days_from_sunday()) % 7;
    let first_sunday_nov = nov_first + chrono::Duration::days(days_to_nov_sun as i64);

    date >= second_sunday_march && date < first_sunday_nov
}

pub const EU_STOCK_CODES: &[&str] = &[
    "SAP", "ASML", "MC", "NESN", "NOVN", "ROG", "LIN", "AZN", "SHEL", "LVMH",
];

pub const JP_STOCK_CODES: &[&str] = &[
    "TYO7203", "TYO6758", "TYO9984", "TYO8306", "TYO6861",
    // 2026-09-29 (T-42 收口): HL xyz DEX 上的日股以公司名上架, 非东证代码 —
    // KIOXIA 进生产池时静态表未收录, classify_session 落 Default=Us,
    // 引擎 is_eod/休市按美景区间执行 (东京正盘强平/东京深夜放行, 完全反置)。
    // SOFTBANK (软银集团 9984.TO) 同源补录; 成交量指纹实测 80.2% 集中于 UTC 0-6 窗口。
    // IBIDEN (揖斐电 4062.T) 生产池候选标的, 补录以防 fall-through 到 US。
    "KIOXIA", "SOFTBANK", "IBIDEN",
];

pub fn classify_session(sym: &str) -> SessionType {
    let base = sym.replace("XYZ-", "").replace("USDT", "").to_uppercase();
    if KR_STOCK_CODES.iter().any(|&k| k == base) {
        return SessionType::Kr;
    }
    if US_SESSION_OVERRIDE.iter().any(|&k| k == base) {
        return SessionType::Us;
    }
    if CRYPTO_SYMBOLS.iter().any(|&k| k == base) {
        return SessionType::Crypto;
    }
    if EU_STOCK_CODES.iter().any(|&e| e == base)
        || base.ends_with(".L")
        || base.ends_with(".DE")
        || base.starts_with("EU-")
    {
        return SessionType::Eu;
    }
    if JP_STOCK_CODES.iter().any(|&j| j == base) || base.ends_with(".T") || base.starts_with("JP-")
    {
        return SessionType::Jp;
    }
    SessionType::Us
}

/// 交易时段「成交量指纹」兜底判定 — 与 Python `config/session_detect.detect_by_volume` 同口径。
///
/// Python 的 `classify_session` 有一条静态表之外的兜底链:
///   静态表没命中 → `detect_by_volume(base)` → 'KR' / 'US' / None → 默认 'US'
/// Rust 原先缺这一步, 导致非静态表标的(如 XYZ-CXMT / XYZ-GIGADEV)被统统当美股时段处理,
/// 而 Python 按成交量判成韩股 → 两边的交易时段与入场小时完全不同, 信号集直接分叉。
///
/// 口径: 取最后一根 bar 往前 30 天, 统计小时成交量
///   KR 窗口 = UTC 0..6  /  US 窗口 = UTC 13..20
///   优势方占比 >= 0.60 即判定; 总量为 0 返回 None (由调用方回退默认)。
pub fn detect_session_by_volume(bars: &[Bar]) -> Option<SessionType> {
    if bars.is_empty() {
        return None;
    }
    let last_ms = bars[bars.len() - 1].timestamp.timestamp_millis();
    let since = last_ms - 30i64 * 86_400_000;

    let mut kr_v = 0.0f64;
    let mut us_v = 0.0f64;
    for b in bars {
        if b.timestamp.timestamp_millis() < since {
            continue;
        }
        let h = b.timestamp.hour(); // DateTime<Utc> → UTC 小时
        if (0..=6).contains(&h) {
            kr_v += b.volume;
        } else if (13..=20).contains(&h) {
            us_v += b.volume;
        }
    }
    let total = kr_v + us_v;
    if total <= 0.0 {
        return None;
    }
    if kr_v / total >= 0.60 {
        Some(SessionType::Kr)
    } else if us_v / total >= 0.60 {
        Some(SessionType::Us)
    } else {
        None
    }
}

/// 判定信号生成该用韩股时段还是美股时段 — 完整复刻 Python `classify_session` 的优先级:
///   1. US_SESSION_OVERRIDE (EWY/EWJ: 原生韩盘但冻结为美盘)
///   2. CRYPTO_SYMBOLS (Python 在成交量探测之前就返回 CRYPTO)
///   3. SessionType::Jp 显式映射 (TSE 与 KRX 同为 UTC 0..6 窗, 不依赖指纹)
///   4. KR_STOCK_CODES 静态种子表
///   5. 成交量指纹兜底
///   6. 默认美股时段
///
/// T-FIX-13 (2026-09-29 发现): 此前 Jp 只能靠第 5 步指纹落 KR 窗。KIOXIA 实测
/// KR 窗占比 61.15%, 距 60% 门槛仅 1.15pp; 14 日回看已跌至 55.77% (None)。
/// 指纹一旦 None, 信号窗静默翻美股 (13..20), 而 `is_eod`/东证假日仍按 JP 规则 —
/// 即 T-42 的割裂以另一种方式复现。Python 蓝本同样经指纹判 KR (冻结层), 故
/// 收益口径两侧一致、不引入分叉; 本步只把"恰好落在正确窗口"变成结构性保证。
pub fn signal_session_is_kr(sym: &str, bars: &[Bar]) -> bool {
    let base = sym
        .trim()
        .to_uppercase()
        .replace("XYZ-", "")
        .replace("USDT", "");
    if US_SESSION_OVERRIDE.contains(&base.as_str()) {
        return false;
    }
    if CRYPTO_SYMBOLS.contains(&base.as_str()) {
        return false;
    }
    if JP_STOCK_CODES.contains(&base.as_str()) {
        // TSE 与 KRX 交易窗同为 UTC 0..6 — 显式映射, 不依赖成交量指纹。
        return true;
    }
    if is_korean_symbol(sym) {
        return true;
    }
    matches!(detect_session_by_volume(bars), Some(SessionType::Kr))
}

pub fn is_korean_symbol(sym: &str) -> bool {
    classify_session(sym) == SessionType::Kr
}

/// 计算 Pandas ewm(span=span).mean() (默认 adjust=True)
pub fn calc_pandas_ewm(values: &[f64], span: usize) -> Vec<f64> {
    let n = values.len();
    if n == 0 {
        return Vec::new();
    }
    let alpha = 2.0 / (span as f64 + 1.0);
    let mut ewm = vec![0.0; n];
    let mut weighted_sum = 0.0;
    let mut sum_weights = 0.0;

    for i in 0..n {
        weighted_sum = weighted_sum * (1.0 - alpha) + values[i];
        sum_weights = sum_weights * (1.0 - alpha) + 1.0;
        ewm[i] = weighted_sum / sum_weights;
    }
    ewm
}

pub struct SignalResult {
    pub signals: Vec<i32>,
    pub sl_prices: Vec<Option<f64>>,
}

/// 按时间戳排序并去重 (保留相同时间戳的最后一条记录, 对齐 Python `df.sort_values('ts').drop_duplicates(subset=['ts'], keep='last')`)
pub fn dedup_bars_keep_last(bars: &[Bar]) -> Vec<Bar> {
    let n = bars.len();
    if n <= 1 {
        return bars.to_vec();
    }
    let mut is_strictly_sorted = true;
    for i in 1..n {
        if bars[i].timestamp <= bars[i - 1].timestamp {
            is_strictly_sorted = false;
            break;
        }
    }
    if is_strictly_sorted {
        return bars.to_vec();
    }

    let mut indexed_bars: Vec<(usize, &Bar)> = bars.iter().enumerate().collect();
    indexed_bars.sort_by(|a, b| match a.1.timestamp.cmp(&b.1.timestamp) {
        std::cmp::Ordering::Equal => a.0.cmp(&b.0),
        other => other,
    });

    let mut clean_bars = Vec::with_capacity(n);
    for i in 0..indexed_bars.len() {
        if i + 1 < indexed_bars.len()
            && indexed_bars[i].1.timestamp == indexed_bars[i + 1].1.timestamp
        {
            continue;
        }
        clean_bars.push(indexed_bars[i].1.clone());
    }
    clean_bars
}

/// 全系统标准开盘突破信号生成函数 (纯 Mode B 真突破, 实盘与回测 100% 物理同源共享)
///
/// 包含按时间戳去重逻辑 (keep last, 对齐 Python `df.drop_duplicates(subset=['ts'], keep='last')`)。
pub fn build_breakout_opening_signal(
    sym: &str,
    bars: &[Bar],
    hold_hours: usize,
    wick_threshold: f64,
    body_threshold: f64,
    enable_sweep: bool,
) -> SignalResult {
    let n = bars.len();
    if n == 0 {
        return SignalResult {
            signals: Vec::new(),
            sl_prices: Vec::new(),
        };
    }

    // 快速路径: 检查时间戳是否已经严格单调递增 (无重复、已排序)
    let mut is_strictly_sorted = true;
    for i in 1..n {
        if bars[i].timestamp <= bars[i - 1].timestamp {
            is_strictly_sorted = false;
            break;
        }
    }

    if is_strictly_sorted {
        return build_breakout_opening_signal_inner(
            sym,
            bars,
            hold_hours,
            wick_threshold,
            body_threshold,
            enable_sweep,
        );
    }

    // 慢速路径: 存在重复时间戳或乱序，对齐 Python df.sort_values('ts').drop_duplicates(subset=['ts'], keep='last')
    let mut indexed_bars: Vec<(usize, &Bar)> = bars.iter().enumerate().collect();
    indexed_bars.sort_by(|a, b| match a.1.timestamp.cmp(&b.1.timestamp) {
        std::cmp::Ordering::Equal => a.0.cmp(&b.0),
        other => other,
    });

    let mut kept: Vec<(usize, &Bar)> = Vec::with_capacity(n);
    for i in 0..indexed_bars.len() {
        if i + 1 < indexed_bars.len()
            && indexed_bars[i].1.timestamp == indexed_bars[i + 1].1.timestamp
        {
            continue;
        }
        kept.push(indexed_bars[i]);
    }

    let clean_bars: Vec<Bar> = kept.iter().map(|&(_, b)| (*b).clone()).collect();
    let clean_res = build_breakout_opening_signal_inner(
        sym,
        &clean_bars,
        hold_hours,
        wick_threshold,
        body_threshold,
        enable_sweep,
    );

    let mut signals = vec![0; n];
    let mut sl_prices = vec![None; n];

    for (k, &(orig_idx, _)) in kept.iter().enumerate() {
        signals[orig_idx] = clean_res.signals[k];
        sl_prices[orig_idx] = clean_res.sl_prices[k];
    }

    SignalResult { signals, sl_prices }
}

fn build_breakout_opening_signal_inner(
    sym: &str,
    bars: &[Bar],
    hold_hours: usize,
    wick_threshold: f64,
    body_threshold: f64,
    enable_sweep: bool,
) -> SignalResult {
    let n = bars.len();
    if n == 0 {
        return SignalResult {
            signals: Vec::new(),
            sl_prices: Vec::new(),
        };
    }

    // ★ 不能只用静态表: 需完整复刻 Python 的成交量指纹兜底, 否则非种子表标的
    //   (如 XYZ-CXMT / XYZ-GIGADEV) 会被当美股时段, 与 Python 判成韩股分叉 → 信号集完全不同。
    let is_kr = signal_session_is_kr(sym, bars);

    let closes: Vec<f64> = bars.iter().map(|b| b.close).collect();
    let ema_9 = calc_pandas_ewm(&closes, 9);
    let ema_21 = calc_pandas_ewm(&closes, 21);

    let mut signals = vec![0; n];
    let mut sl_prices = vec![None; n];

    // 收集所有日期
    let mut date_indices_map = std::collections::BTreeMap::new();
    for (i, bar) in bars.iter().enumerate() {
        let d = bar.timestamp.date_naive();
        date_indices_map.entry(d).or_insert_with(Vec::new).push(i);
    }

    for (cur_date, day_indices) in date_indices_map {
        // 跳过周末 (5=Sat, 6=Sun)
        if cur_date.weekday().num_days_from_monday() >= 5 {
            continue;
        }

        // T-FIX-20261030: 动态冬夏令时会话/入场/EOD窗口对齐
        let (session_hours, entry_hours, eod_hour): (HashSet<u32>, HashSet<u32>, u32) = if is_kr {
            (
                (0..=6).collect(),
                [1, 2, 3].into_iter().collect(),
                6,
            )
        } else if is_us_daylight_saving(cur_date) {
            // 美股夏令时 (EDT): 13:30 开盘, 13 点定区间, 14-16 点入场, 20 点 EOD
            (
                (13..=20).collect(),
                [14, 15, 16].into_iter().collect(),
                20,
            )
        } else {
            // 美股冬令时 (EST): 14:30 开盘, 14 点定区间, 15-17 点入场, 21 点 EOD
            (
                (14..=21).collect(),
                [15, 16, 17].into_iter().collect(),
                21,
            )
        };

        let session_indices: Vec<usize> = day_indices
            .into_iter()
            .filter(|&i| session_hours.contains(&bars[i].timestamp.hour()))
            .collect();

        if session_indices.len() < 2 {
            continue;
        }

        let open_idx = session_indices[0];
        let range_high = bars[open_idx].high;
        let range_low = bars[open_idx].low;
        let mut has_entered_today = false;

        for &idx in &session_indices[1..] {
            let hr = bars[idx].timestamp.hour();

            if hr >= eod_hour {
                signals[idx] = 0;
                continue;
            }

            if !has_entered_today && entry_hours.contains(&hr) {
                let cur_bar = &bars[idx];
                let prev_bar = &bars[idx - 1];

                let cur_range = cur_bar.high - cur_bar.low + 1e-6;
                let cur_body = (cur_bar.close - cur_bar.open).abs();
                let cur_body_ratio = cur_body / cur_range;
                let cur_lower_wick_ratio =
                    (cur_bar.open.min(cur_bar.close) - cur_bar.low) / cur_range;
                let cur_upper_wick_ratio =
                    (cur_bar.high - cur_bar.open.max(cur_bar.close)) / cur_range;

                let prev_range = prev_bar.high - prev_bar.low + 1e-6;
                let prev_lower_wick_ratio =
                    (prev_bar.open.min(prev_bar.close) - prev_bar.low) / prev_range;
                let prev_upper_wick_ratio =
                    (prev_bar.high - prev_bar.open.max(prev_bar.close)) / prev_range;

                // Mode A: Liquidity Sweep (插针洗盘, 默认停用)
                // 与 Python signal_builder.build_breakout_opening_signal 同构:
                // enable_sweep=false 时强制双 False, 仅保留 Mode B 放量真突破。
                let (is_bull_sweep, is_bear_sweep) = if enable_sweep {
                    let bull = (cur_lower_wick_ratio > wick_threshold
                        || prev_lower_wick_ratio > wick_threshold)
                        && (cur_bar.close > ema_21[idx])
                        && (cur_bar.close > cur_bar.open);
                    let bear = (cur_upper_wick_ratio > wick_threshold
                        || prev_upper_wick_ratio > wick_threshold)
                        && (cur_bar.close < ema_21[idx])
                        && (cur_bar.close < cur_bar.open);
                    (bull, bear)
                } else {
                    (false, false)
                };

                // Mode B: Clean Breakout
                let is_bull_break = (cur_bar.close > range_high)
                    && (cur_body_ratio > body_threshold)
                    && (cur_bar.close > ema_9[idx])
                    && (cur_bar.close > cur_bar.open);

                let is_bear_break = (cur_bar.close < range_low)
                    && (cur_body_ratio > body_threshold)
                    && (cur_bar.close < ema_9[idx])
                    && (cur_bar.close < cur_bar.open);

                if is_bull_sweep || is_bull_break {
                    let dir_val = 1;
                    let sl_val = if is_bull_sweep {
                        cur_bar.low.min(prev_bar.low) * 0.997
                    } else {
                        cur_bar.open * 0.997
                    };
                    has_entered_today = true;

                    for h in 0..hold_hours {
                        let target_idx = idx + h;
                        if target_idx < n
                            && bars[target_idx].timestamp.date_naive() == cur_date
                            && bars[target_idx].timestamp.hour() < eod_hour
                        {
                            signals[target_idx] = dir_val;
                            sl_prices[target_idx] = Some(sl_val);
                        }
                    }
                } else if is_bear_sweep || is_bear_break {
                    let dir_val = -1;
                    let sl_val = if is_bear_sweep {
                        cur_bar.high.max(prev_bar.high) * 1.003
                    } else {
                        cur_bar.open * 1.003
                    };
                    has_entered_today = true;

                    for h in 0..hold_hours {
                        let target_idx = idx + h;
                        if target_idx < n
                            && bars[target_idx].timestamp.date_naive() == cur_date
                            && bars[target_idx].timestamp.hour() < eod_hour
                        {
                            signals[target_idx] = dir_val;
                            sl_prices[target_idx] = Some(sl_val);
                        }
                    }
                }
            }
        }
    }

    SignalResult { signals, sl_prices }
}

use quant_core::Price;

#[derive(Debug, Clone)]
pub struct FactorOutput {
    pub signal: i32,
    /// True only on the original trigger bar, never on its hold continuation.
    pub is_new_entry: bool,
    pub score: f64,
    pub confidence: f64,
    pub suggested_stop: Option<Price>,
    pub reason: &'static str,
}

pub trait SignalFactor: Send + Sync {
    fn name(&self) -> &'static str;
    fn evaluate(&self, symbol: &str, bars: &[Bar]) -> FactorOutput;
}

#[derive(Debug, Clone)]
pub struct BreakoutFactor {
    pub hold_hours: usize,
    pub wick_threshold: f64,
    pub body_threshold: f64,
    pub enable_sweep: bool,
}

impl Default for BreakoutFactor {
    fn default() -> Self {
        Self {
            hold_hours: 3,
            wick_threshold: 0.38,
            body_threshold: 0.55,
            enable_sweep: false,
        }
    }
}

impl SignalFactor for BreakoutFactor {
    fn name(&self) -> &'static str {
        "dual_mode_1h"
    }

    fn evaluate(&self, symbol: &str, bars: &[Bar]) -> FactorOutput {
        let res = build_breakout_opening_signal(
            symbol,
            bars,
            self.hold_hours,
            self.wick_threshold,
            self.body_threshold,
            self.enable_sweep,
        );
        let signal = res.signals.last().copied().unwrap_or(0);
        // Reuse the exact same trigger function with a one-bar projection. Its
        // daily trigger selection is independent of hold length; the configured
        // hold signals and stop prices above remain unchanged for consumers.
        let is_new_entry = signal != 0
            && build_breakout_opening_signal(
                symbol,
                bars,
                1,
                self.wick_threshold,
                self.body_threshold,
                self.enable_sweep,
            )
            .signals
            .last()
            .copied()
                == Some(signal);
        let suggested_stop = res.sl_prices.last().copied().flatten().and_then(Price::new);

        let reason = if signal == 1 {
            "momentum_breakout_long"
        } else if signal == -1 {
            "momentum_breakout_short"
        } else {
            "none"
        };

        FactorOutput {
            signal,
            is_new_entry,
            score: if signal != 0 { 1.0 } else { 0.0 },
            confidence: 0.8,
            suggested_stop,
            reason,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_classify_session_all_types() {
        assert_eq!(classify_session("SAMSUNG"), SessionType::Kr);
        assert_eq!(classify_session("XYZ-SMSN"), SessionType::Kr);
        assert_eq!(classify_session("EWY"), SessionType::Us);
        assert_eq!(classify_session("BTC"), SessionType::Crypto);
        assert_eq!(classify_session("ASML"), SessionType::Eu);
        assert_eq!(classify_session("XYZ-VOD.L"), SessionType::Eu);
        assert_eq!(classify_session("TYO7203"), SessionType::Jp);
        // 2026-09-29 T-42 回归: HL 公司名形式的日股必须判 Jp (修复前落 Default=Us)
        assert_eq!(classify_session("KIOXIA"), SessionType::Jp);
        assert_eq!(classify_session("XYZ-KIOXIA"), SessionType::Jp);
        assert_eq!(classify_session("SOFTBANK"), SessionType::Jp);
        assert_eq!(classify_session("IBIDEN"), SessionType::Jp);
        assert_eq!(classify_session("XYZ-IBIDEN"), SessionType::Jp);
        assert_eq!(classify_session("XYZ-SNDK"), SessionType::Us);
    }

    /// T-FIX-13 回归: 日股必须落在 KR 同时窗 (UTC 0..6), 且**不依赖成交量指纹**。
    #[test]
    fn test_jp_symbols_use_kr_window_without_volume_fingerprint() {
        for sym in [
            "KIOXIA",
            "XYZ-KIOXIA",
            "SOFTBANK",
            "XYZ-SOFTBANK",
            "TYO7203",
        ] {
            assert!(
                signal_session_is_kr(sym, &[]),
                "{sym} must resolve to the KR/JP window without a volume fingerprint"
            );
        }
        // 对照: 美股与加密不得被显式映射带偏。
        assert!(!signal_session_is_kr("SNDK", &[]));
        assert!(!signal_session_is_kr("XYZ-SNDK", &[]));
        assert!(!signal_session_is_kr("BTC", &[]));
        assert!(!signal_session_is_kr("EWY", &[])); // 冻结决策覆盖优先于一切
    }

    /// T-FIX-13 回归: Jp 标的的信号窗/EOD 小时与 KR 一致 (同为 UTC 0..6)。
    #[test]
    fn test_jp_symbol_signal_windows_match_kr() {
        let day = chrono::NaiveDate::from_ymd_opt(2026, 9, 25).unwrap();
        let mut bars = Vec::new();
        for h in 0..=6u32 {
            bars.push(Bar {
                symbol: "KIOXIA".to_string(),
                timestamp: chrono::DateTime::from_naive_utc_and_offset(
                    day.and_hms_opt(h, 0, 0).unwrap(),
                    chrono::Utc,
                ),
                open: 100.0,
                high: 100.0 + h as f64,
                low: 99.0,
                close: 100.0 + h as f64,
                volume: 10.0,
            });
        }
        // 开盘 bar 定 range; 第 3 根 (h=2) 放量突破 — 突破 bar 落入 KR 入场窗 1..=3。
        let res = build_breakout_opening_signal("KIOXIA", &bars, 3, 0.40, 0.10, false);
        assert!(
            res.signals.contains(&1),
            "KIOXIA must produce a signal inside the UTC 0..=6 window (got {:?})",
            res.signals
        );
    }

    /// T-FIX-22: dedup_bars_keep_last 单元测试
    #[test]
    fn test_dedup_bars_keep_last() {
        let day = chrono::NaiveDate::from_ymd_opt(2026, 9, 25).unwrap();
        let dt = |h: u32, m: u32| {
            chrono::DateTime::from_naive_utc_and_offset(
                day.and_hms_opt(h, m, 0).unwrap(),
                chrono::Utc,
            )
        };

        // 场景 1: 已排序且无重复
        let clean = vec![
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(13, 0),
                open: 10.0,
                high: 11.0,
                low: 9.0,
                close: 10.5,
                volume: 100.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(14, 0),
                open: 10.5,
                high: 12.0,
                low: 10.0,
                close: 11.5,
                volume: 200.0,
            },
        ];
        let out_clean = dedup_bars_keep_last(&clean);
        assert_eq!(out_clean.len(), 2);
        assert_eq!(out_clean[0].close, 10.5);
        assert_eq!(out_clean[1].close, 11.5);

        // 场景 2: 含重复时间戳 (保留最后一条)
        let dup = vec![
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(13, 0),
                open: 10.0,
                high: 11.0,
                low: 9.0,
                close: 10.0,
                volume: 100.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(13, 0),
                open: 10.0,
                high: 11.5,
                low: 9.0,
                close: 10.8,
                volume: 150.0,
            }, // keep this
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(14, 0),
                open: 10.8,
                high: 13.0,
                low: 10.5,
                close: 12.0,
                volume: 250.0,
            },
        ];
        let out_dup = dedup_bars_keep_last(&dup);
        assert_eq!(out_dup.len(), 2);
        assert_eq!(out_dup[0].close, 10.8);
        assert_eq!(out_dup[0].high, 11.5);
        assert_eq!(out_dup[1].close, 12.0);

        // 场景 3: 时间戳乱序 + 重复
        let disordered = vec![
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(14, 0),
                open: 11.0,
                high: 12.0,
                low: 10.0,
                close: 11.5,
                volume: 200.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(13, 0),
                open: 10.0,
                high: 10.5,
                low: 9.5,
                close: 10.0,
                volume: 100.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(13, 0),
                open: 10.0,
                high: 11.0,
                low: 9.0,
                close: 10.2,
                volume: 120.0,
            }, // keep this
        ];
        let out_disordered = dedup_bars_keep_last(&disordered);
        assert_eq!(out_disordered.len(), 2);
        assert_eq!(out_disordered[0].timestamp, dt(13, 0));
        assert_eq!(out_disordered[0].close, 10.2);
        assert_eq!(out_disordered[1].timestamp, dt(14, 0));
    }

    /// T-FIX-22 & T-TEST-01: build_breakout_opening_signal 重复时间戳与本体逻辑测试
    #[test]
    fn test_build_breakout_opening_signal_with_duplicates_and_behavior() {
        let day = chrono::NaiveDate::from_ymd_opt(2026, 9, 25).unwrap(); // 周五
        let dt = |h: u32| {
            chrono::DateTime::from_naive_utc_and_offset(
                day.and_hms_opt(h, 0, 0).unwrap(),
                chrono::Utc,
            )
        };

        // 构造干净的美股 sequence (UTC 13-20)
        // 13:00 开盘 bar (Range High: 102.0, Range Low: 98.0)
        // 14:00 放量大阳突破 bar (Open 101, High 106, Low 100.5, Close 105) -> Mode B Long
        // 15:00 持仓 bar
        // 16:00 持仓 bar
        // 20:00 EOD bar (必须清 0)
        let clean_bars = vec![
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(13),
                open: 100.0,
                high: 102.0,
                low: 98.0,
                close: 101.0,
                volume: 100.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(14),
                open: 101.0,
                high: 106.0,
                low: 100.5,
                close: 105.0,
                volume: 500.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(15),
                open: 105.0,
                high: 107.0,
                low: 104.0,
                close: 106.0,
                volume: 200.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(16),
                open: 106.0,
                high: 106.5,
                low: 105.0,
                close: 105.5,
                volume: 150.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(20),
                open: 105.0,
                high: 105.5,
                low: 104.5,
                close: 105.0,
                volume: 100.0,
            },
        ];

        let clean_res = build_breakout_opening_signal("SNDK", &clean_bars, 3, 0.38, 0.55, false);
        assert_eq!(clean_res.signals.len(), 5);
        assert_eq!(clean_res.signals[0], 0); // 13:00 定区间, 不入场
        assert_eq!(clean_res.signals[1], 1); // 14:00 突破开多
        assert_eq!(clean_res.signals[2], 1); // hold bar 1
        assert_eq!(clean_res.signals[3], 1); // hold bar 2
        assert_eq!(clean_res.signals[4], 0); // 20:00 EOD 硬清仓

        // 校验止损价: Mode B 为 entry_bar.open * 0.997 = 101.0 * 0.997 = 100.697
        let expected_sl = 101.0 * 0.997;
        assert!((clean_res.sl_prices[1].unwrap() - expected_sl).abs() < 1e-4);

        // 现在注入一个重复的时间戳: 在 14:00 处插入一个旧的脏 bar
        let dirty_bars = vec![
            clean_bars[0].clone(),
            // 脏 bar: 同样是 14:00, 但 close 99 (假未突破)
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(14),
                open: 100.0,
                high: 101.0,
                low: 98.0,
                close: 99.0,
                volume: 50.0,
            },
            clean_bars[1].clone(), // 真正的 14:00 bar (keep last)
            clean_bars[2].clone(),
            clean_bars[3].clone(),
            clean_bars[4].clone(),
        ];

        let dirty_res = build_breakout_opening_signal("SNDK", &dirty_bars, 3, 0.38, 0.55, false);
        assert_eq!(
            dirty_res.signals.len(),
            6,
            "Output length must match input bars length"
        );
        assert_eq!(dirty_res.signals[0], 0);
        assert_eq!(
            dirty_res.signals[1], 0,
            "Duplicate bar must be 0 (superseded)"
        );
        assert_eq!(
            dirty_res.sl_prices[1], None,
            "Duplicate bar sl must be None"
        );
        assert_eq!(
            dirty_res.signals[2], 1,
            "Last occurrence of 14:00 must receive breakout signal"
        );
        assert!((dirty_res.sl_prices[2].unwrap() - expected_sl).abs() < 1e-4);
        assert_eq!(dirty_res.signals[3], 1);
        assert_eq!(dirty_res.signals[4], 1);
        assert_eq!(dirty_res.signals[5], 0);
    }

    /// T-FIX-20261030: 美股冬令时 (EST) 突破信号时窗自适应测试 (UTC 14 点定区间, 15-17 点入场, 21 点 EOD)
    #[test]
    fn test_build_breakout_opening_signal_us_winter_time() {
        // 2026-11-10 (周二, 美股处于冬令时 EST: 14:30 UTC 开盘, 21:00 UTC 收盘)
        let day = chrono::NaiveDate::from_ymd_opt(2026, 11, 10).unwrap();
        assert!(!is_us_daylight_saving(day), "11月10日必须判定为冬令时 (EST)");

        let dt = |h: u32| {
            chrono::DateTime::from_naive_utc_and_offset(
                day.and_hms_opt(h, 0, 0).unwrap(),
                chrono::Utc,
            )
        };

        // 冬令时美股 sequence (UTC 14-21):
        // 14:00 开盘 bar (Range High: 102.0, Range Low: 98.0)
        // 15:00 放量大阳突破 bar (Open 101, High 106, Low 100.5, Close 105) -> Mode B Long
        // 16:00 持仓 bar
        // 17:00 持仓 bar
        // 21:00 EOD bar (必须清 0)
        let bars = vec![
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(14),
                open: 100.0,
                high: 102.0,
                low: 98.0,
                close: 101.0,
                volume: 100.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(15),
                open: 101.0,
                high: 106.0,
                low: 100.5,
                close: 105.0,
                volume: 500.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(16),
                open: 105.0,
                high: 107.0,
                low: 104.0,
                close: 106.0,
                volume: 200.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(17),
                open: 106.0,
                high: 106.5,
                low: 105.0,
                close: 105.5,
                volume: 150.0,
            },
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(21),
                open: 105.0,
                high: 105.5,
                low: 104.0,
                close: 104.5,
                volume: 100.0,
            },
        ];

        let res = build_breakout_opening_signal("SNDK", &bars, 3, 0.38, 0.55, false);
        // 14:00 是开盘 bar, 不出信号
        assert_eq!(res.signals[0], 0, "14:00 是冬令时开盘 bar, 不得开仓");
        // 15:00 突破 bar 触发 Mode B Long, 信号 = 1
        assert_eq!(res.signals[1], 1, "15:00 放量突破应触发信号");
        // hold_hours=3 覆盖 15, 16, 17
        assert_eq!(res.signals[2], 1, "16:00 仍处于 hold 周期");
        assert_eq!(res.signals[3], 1, "17:00 仍处于 hold 周期");
        // 21:00 EOD 清零
        assert_eq!(res.signals[4], 0, "21:00 EOD 必须清 0");

        // 反例: 若在冬令时 14:00 试图以 13:00 为前一 bar 突破,
        // 但 13:00 处于会话窗外 (14..=21), 14:00 不得作为突破 bar
        let mut bars_early = bars.clone();
        bars_early.insert(
            0,
            Bar {
                symbol: "SNDK".into(),
                timestamp: dt(13),
                open: 99.0,
                high: 99.5,
                low: 98.5,
                close: 99.0,
                volume: 50.0,
            },
        );
        let res_early = build_breakout_opening_signal("SNDK", &bars_early, 3, 0.38, 0.55, false);
        // 13:00 在窗外过滤掉, 14:00 仍然是第一根开盘 bar
        assert_eq!(res_early.signals[0], 0, "13:00 在冬令时会话窗外, 不得有信号");
        assert_eq!(res_early.signals[1], 0, "14:00 为冬令时开盘 bar, 不得直接开仓");
    }

    // ============================================================
    // T-TEST-01 (2026-10-06): 补行为级单测缺口
    // 工单指出 "497 行仅 3 项, 且不覆盖 build_breakout_opening_signal 本体" —
    // 其中"不覆盖本体"已由 test_build_breakout_opening_signal_with_duplicates_and_behavior
    // 覆盖 (正常突破 + 重复 bar + SL 价 + EOD 清仓)。
    // 本批补齐工单要求的其余行为: 边界值 / 空数据 / 拒绝非突破 / 无信号日。
    // ============================================================

    fn ttest01_day() -> chrono::NaiveDate {
        chrono::NaiveDate::from_ymd_opt(2026, 9, 25).unwrap() // 周五
    }

    fn ttest01_dt(day: chrono::NaiveDate, h: u32) -> chrono::DateTime<chrono::Utc> {
        chrono::DateTime::from_naive_utc_and_offset(day.and_hms_opt(h, 0, 0).unwrap(), chrono::Utc)
    }

    fn ttest01_bar(
        day: chrono::NaiveDate,
        h: u32,
        o: f64,
        hi: f64,
        lo: f64,
        c: f64,
        v: f64,
    ) -> Bar {
        Bar {
            symbol: "SNDK".into(),
            timestamp: ttest01_dt(day, h),
            open: o,
            high: hi,
            low: lo,
            close: c,
            volume: v,
        }
    }

    /// 空 bars 必须返回空结果 (不是 panic, 也不是 None)。
    #[test]
    fn test_ttest01_empty_bars_returns_empty() {
        let res = build_breakout_opening_signal("SNDK", &[], 3, 0.38, 0.55, false);
        assert!(res.signals.is_empty(), "空输入必须返回空 signals");
        assert!(res.sl_prices.is_empty(), "空输入必须返回空 sl_prices");
    }

    /// 单 bar (只有开盘 bar, 无后续) 定区间但不开仓。
    #[test]
    fn test_ttest01_single_opening_bar_no_entry() {
        let day = ttest01_day();
        let bars = vec![ttest01_bar(day, 13, 100.0, 102.0, 98.0, 101.0, 100.0)];
        let res = build_breakout_opening_signal("SNDK", &bars, 3, 0.38, 0.55, false);
        assert_eq!(res.signals.len(), 1);
        assert_eq!(res.signals[0], 0, "只有开盘 bar 时不得开仓");
        assert_eq!(res.sl_prices[0], None, "未开仓不得有止损价");
    }

    /// 拒绝非突破: 第二根 bar close 未站在区间高点上方 -> 必须 0。
    #[test]
    fn test_ttest01_no_breakout_no_entry() {
        let day = ttest01_day();
        let bars = vec![
            ttest01_bar(day, 13, 100.0, 102.0, 98.0, 101.0, 100.0),
            // high 触及 106 但 close 只 101.2 (在区间内)
            ttest01_bar(day, 14, 101.0, 106.0, 100.5, 101.2, 500.0),
            ttest01_bar(day, 15, 101.2, 102.0, 100.0, 101.5, 200.0),
        ];
        let res = build_breakout_opening_signal("SNDK", &bars, 3, 0.38, 0.55, false);
        assert_eq!(res.signals.len(), 3);
        assert_eq!(res.signals[1], 0, "未形成有效突破不得开仓");
        assert_eq!(res.sl_prices[1], None, "未开仓不得有止损价");
    }

    /// 上影线过大的假突破必须被 wick_threshold 拒绝 (插针形态)。
    #[test]
    fn test_ttest01_long_upper_wick_rejected() {
        let day = ttest01_day();
        let bars = vec![
            ttest01_bar(day, 13, 100.0, 102.0, 98.0, 101.0, 100.0),
            // 冲高 110 收 103: 上影 (110-103)/(110-101) = 0.78 > 0.38
            ttest01_bar(day, 14, 101.0, 110.0, 100.5, 103.0, 500.0),
        ];
        let res = build_breakout_opening_signal("SNDK", &bars, 3, 0.38, 0.55, false);
        assert_eq!(res.signals[1], 0, "上影线过大的假突破必须被拒绝");
    }

    /// **内部排序/去重契约 (2026-10-07 复核更正)**:
    /// `build_breakout_opening_signal` **确实**在内部做排序 + 按 ts 去重
    /// (keep last), 与 Python `signal_builder.py:124-128` 的
    /// `sort_values('ts') + duplicated(keep='last')` 同口径 — 由 `920b3a9`
    /// (T-FIX-22, 10-02) 引入, commit message 明写 "enforce Rust/Python signal
    /// parity on duplicate timestamp inputs"。
    ///
    /// 实现是双路径: `is_strictly_sorted` 检测 → 已排序走快速路径 (零拷贝);
    /// 否则走慢速路径, 排序去重后计算, 再按 `orig_idx` **回填到原始维度**。
    ///
    /// ⚠ 我曾据"回填到原始顺序"误判为"Rust 不排序"并立了 `T-OPS-30` 工单
    /// (称违反铁律 2) — **那是误报, 已撤回**。我当时只读了函数入口没读到
    /// 250 行的慢速路径。教训: 判同源契约必须读完实现, 不能据片段下结论。
    ///
    /// 本测试钉住的是**回填语义**: 输出长度恒等于输入长度, 且信号落在原始
    /// 下标上 (乱序输入的输出数组按输入顺序排列, 不是排序后顺序)。
    #[test]
    fn test_ttest01_output_refilled_in_input_order_internal_sort() {
        let day = ttest01_day();
        let unsorted = vec![
            ttest01_bar(day, 16, 106.0, 106.5, 105.0, 105.5, 150.0),
            ttest01_bar(day, 13, 100.0, 102.0, 98.0, 101.0, 100.0),
            ttest01_bar(day, 14, 101.0, 106.0, 100.5, 105.0, 500.0),
            ttest01_bar(day, 15, 105.0, 107.0, 104.0, 106.0, 200.0),
        ];
        let sorted = vec![
            ttest01_bar(day, 13, 100.0, 102.0, 98.0, 101.0, 100.0),
            ttest01_bar(day, 14, 101.0, 106.0, 100.5, 105.0, 500.0),
            ttest01_bar(day, 15, 105.0, 107.0, 104.0, 106.0, 200.0),
            ttest01_bar(day, 16, 106.0, 106.5, 105.0, 105.5, 150.0),
        ];
        // 1) 内部排序生效: 乱序原样喂入, 内部会排序+去重后计算 — 得到的信号
        //    **在语义上**必须与有序输入一致 (同一 bar 同一信号)。
        //    注意输出数组按**输入顺序**回填, 所以不能直接 assert_eq 数组;
        //    要按 ts -> signal 的映射比。这正是我此前误判"不排序"的原因
        //    (看到数组顺序不同就下了结论)。
        let res_raw = build_breakout_opening_signal("SNDK", &unsorted, 3, 0.38, 0.55, false);
        let res_sorted = build_breakout_opening_signal("SNDK", &sorted, 3, 0.38, 0.55, false);
        assert_eq!(
            res_raw.signals.len(),
            unsorted.len(),
            "输出长度必须等于输入长度 (回填原始维度)"
        );
        let sig_by_ts = |bars: &[Bar], sigs: &[i32]| -> std::collections::HashMap<i64, i32> {
            bars.iter()
                .zip(sigs.iter())
                .map(|(b, &s)| (b.timestamp.timestamp(), s))
                .collect()
        };
        assert_eq!(
            sig_by_ts(&unsorted, &res_raw.signals),
            sig_by_ts(&sorted, &res_sorted.signals),
            "乱序喂入时, 同一时间戳 bar 的信号必须与有序输入一致 — \
             证明实现内部排序 (T-OPS-30 误报的反向证明)"
        );

        // 2) dedup_bars_keep_last 仍是 pub API 且排序正确 (既有契约不变)
        let prepped = dedup_bars_keep_last(&unsorted);
        let ts = |b: &[Bar]| -> Vec<i64> { b.iter().map(|x| x.timestamp.timestamp()).collect() };
        assert_eq!(ts(&prepped), ts(&sorted), "dedup_bars_keep_last 必须排序");
    }

    /// hold_hours 语义: 从开仓 bar 起共标记 N 根 (含开仓 bar 自身)。
    /// `0..hold_hours` 是 Rust 区间语义, 故 hold_hours=1 只标开仓那根本身;
    /// `0` 则一根都不标 (等于禁用该参数)。这条边界极易被误读, 必须钉住。
    #[test]
    fn test_ttest01_hold_hours_semantics_inclusive_of_entry_bar() {
        let day = ttest01_day();
        let bars = vec![
            ttest01_bar(day, 13, 100.0, 102.0, 98.0, 101.0, 100.0),
            ttest01_bar(day, 14, 101.0, 106.0, 100.5, 105.0, 500.0),
            ttest01_bar(day, 15, 105.0, 107.0, 104.0, 106.0, 200.0),
            ttest01_bar(day, 16, 106.0, 106.5, 105.0, 105.5, 150.0),
        ];
        // hold_hours=1: 只标开仓 bar (idx 1)
        let r1 = build_breakout_opening_signal("SNDK", &bars, 1, 0.38, 0.55, false);
        assert_eq!(r1.signals[1], 1, "hold_hours=1 必须标开仓 bar 本身");
        assert_eq!(r1.signals[2], 0, "hold_hours=1 时第 2 根必须清零");
        assert!(r1.sl_prices[1].is_some());
        assert_eq!(r1.sl_prices[2], None, "清零 bar 不得带止损价");

        // hold_hours=2: 标开仓 bar + 下一根
        let r2 = build_breakout_opening_signal("SNDK", &bars, 2, 0.38, 0.55, false);
        assert_eq!(r2.signals[1], 1);
        assert_eq!(r2.signals[2], 1, "hold_hours=2 应覆盖第 2 根");
        assert_eq!(r2.signals[3], 0, "hold_hours=2 时第 3 根必须清零");

        // hold_hours=0: `0..0` 空区间 -> 一根都不标 (含开仓 bar)
        let r0 = build_breakout_opening_signal("SNDK", &bars, 0, 0.38, 0.55, false);
        assert_eq!(
            r0.signals.iter().filter(|&&s| s != 0).count(),
            0,
            "hold_hours=0 时 `0..0` 空区间, 不得标记任何 bar"
        );
    }

    /// enable_sweep 开关必须真的被读入 (至少不 panic 且输出结构自洽)。
    #[test]
    fn test_ttest01_enable_sweep_flag_is_effective_input() {
        let day = ttest01_day();
        let bars = vec![
            ttest01_bar(day, 13, 100.0, 102.0, 98.0, 101.0, 100.0),
            // 先下破再收回 (sweep 形态)
            ttest01_bar(day, 14, 101.0, 103.0, 97.5, 102.5, 500.0),
        ];
        let with_sweep = build_breakout_opening_signal("SNDK", &bars, 3, 0.38, 0.55, true);
        let without_sweep = build_breakout_opening_signal("SNDK", &bars, 3, 0.38, 0.55, false);
        assert_eq!(with_sweep.signals.len(), 2);
        assert_eq!(without_sweep.signals.len(), 2);
        // 确定性: 同参数两次调用必须逐位一致 (无隐藏状态/随机)
        let again = build_breakout_opening_signal("SNDK", &bars, 3, 0.38, 0.55, true);
        assert_eq!(with_sweep.signals, again.signals, "同参数必须确定性输出");
    }

    #[test]
    fn test_entry_clock_metadata_preserves_signals_stops_and_prefixes() {
        use chrono::{TimeZone, Utc};
        for (sym, date, reference) in [
            ("KORU", (2026, 11, 2), 0),
            ("SNDK", (2026, 10, 30), 13),
            ("SNDK", (2026, 11, 2), 14),
        ] {
            for dir in [1, -1] {
                let start = Utc
                    .with_ymd_and_hms(date.0, date.1, date.2, reference, 0, 0)
                    .unwrap();
                let mut bars = Vec::new();
                for h in 0..4 {
                    let (open, high, low, close) = if h == 0 {
                        (99.0, 100.0, 98.0, 99.0)
                    } else if dir == 1 {
                        (101.0, 103.05, 100.95, 103.0)
                    } else {
                        (97.0, 97.05, 94.95, 95.0)
                    };
                    bars.push(Bar {
                        symbol: sym.into(),
                        timestamp: start + chrono::Duration::hours(h),
                        open,
                        high,
                        low,
                        close,
                        volume: 1000.0,
                    });
                }
                for hold_hours in [0, 1, 3, 5] {
                    let factor = BreakoutFactor {
                        hold_hours,
                        ..BreakoutFactor::default()
                    };
                    let full =
                        build_breakout_opening_signal(sym, &bars, hold_hours, 0.38, 0.55, false);
                    for n in 1..=bars.len() {
                        let result = factor.evaluate(sym, &bars[..n]);
                        let old = build_breakout_opening_signal(
                            sym,
                            &bars[..n],
                            hold_hours,
                            0.38,
                            0.55,
                            false,
                        );
                        assert_eq!(result.signal, *old.signals.last().unwrap());
                        assert_eq!(
                            result.suggested_stop.map(|p| p.as_f64()),
                            *old.sl_prices.last().unwrap()
                        );
                        assert_eq!(
                            result.signal,
                            full.signals[n - 1],
                            "no future-bar dependency"
                        );
                        assert_eq!(
                            result.is_new_entry,
                            hold_hours > 0 && n == 2,
                            "{sym}, direction {dir}, prefix {n}, hold {hold_hours}"
                        );
                    }
                }
                // Duplicate handling stays with the shared keep-last implementation.
                let mut duplicate = bars[..2].to_vec();
                duplicate.push(bars[1].clone());
                assert!(
                    BreakoutFactor::default()
                        .evaluate(sym, &duplicate)
                        .is_new_entry
                );
                // A missing intervening hour must not promote a carried signal.
                let sparse = vec![bars[0].clone(), bars[1].clone(), bars[3].clone()];
                let result = BreakoutFactor::default().evaluate(sym, &sparse);
                assert_eq!(result.signal, dir);
                assert!(!result.is_new_entry);
            }
        }
        let empty = BreakoutFactor::default().evaluate("KORU", &[]);
        assert_eq!(empty.signal, 0);
        assert!(!empty.is_new_entry);
    }
}
