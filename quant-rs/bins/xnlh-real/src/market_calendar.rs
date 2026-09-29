//! 市场休市日历 —— 拦截正股法定休市日与周末的**全新开仓**
//!
//! 对齐 Python 蓝本: `quant/config/market_calendar.py`(假日表) +
//! `quant/trading/engine.py` 的 Holiday Guard(2026-09-04)。
//!
//! **为什么需要**: 加密股票永续在正股休市期是"死水无量" —— 盘口极薄,
//! 假信号多且滑点极大, 而持仓要等到下个交易日才能处理。
//!
//! **语义**(对齐 Python): 只拦全新开仓; 存量持仓的止损/止盈/移动止损照常运行。
//!
//! 与 `is_eod` 的分工: `is_eod` 只看**一天内的小时**(盘中/盘后),
//! 本模块看**是不是交易日**(周末/假日) —— 两者互补, 缺一不可。
//! 例: 周六 14:00 UTC, `is_eod` 对美股返回 false(在 13-20 点窗内), 必须由本模块拦下。

use chrono::{Datelike, NaiveDate, Weekday};
use signal_builder::SessionType;

/// 2026 美股法定休市日 (NYSE/NASDAQ)
const US_HOLIDAYS_2026: &[(u32, u32, &str)] = &[
    (1, 1, "New Year's Day"),
    (1, 19, "Martin Luther King Jr. Day"),
    (2, 16, "Presidents' Day"),
    (4, 3, "Good Friday"),
    (5, 25, "Memorial Day"),
    (6, 19, "Juneteenth"),
    (7, 3, "Independence Day observed"),
    (9, 7, "Labor Day"),
    (11, 26, "Thanksgiving Day"),
    (12, 25, "Christmas Day"),
];

/// 2026 韩股 (KRX) 法定休市日
const KR_HOLIDAYS_2026: &[(u32, u32, &str)] = &[
    (1, 1, "New Year's Day"),
    (2, 16, "Seollal Eve"),
    (2, 17, "Seollal"),
    (2, 18, "Seollal"),
    (3, 2, "Independence Movement Day observed"),
    (5, 5, "Children's Day"),
    (5, 25, "Buddha's Birthday"),
    (9, 24, "Chuseok Eve"),
    (9, 25, "Chuseok"),
    (9, 26, "Chuseok"),
    (10, 9, "Hangul Day"),
    (12, 25, "Christmas Day"),
    (12, 31, "Year-end Market Closing"),
];

/// 2026 日股 (TSE 东京交易所) 法定休市日
/// 2026-09-29 补录 (T-42 收口): KIOXIA 进生产池, JP 不再借美股表兜底。
/// 星期规则已用 Python 核准 (成人/海/敬老=当月第 N 个周一; 5/3 周日 -> 5/6 振替);
/// 春分 3/20、秋分 9/23 为 2026 年公布值。
const JP_HOLIDAYS_2026: &[(u32, u32, &str)] = &[
    (1, 1, "New Year's Day"),
    (1, 12, "Coming of Age Day"),
    (2, 11, "National Foundation Day"),
    (2, 23, "Emperor's Birthday"),
    (3, 20, "Vernal Equinox Day"),
    (4, 29, "Showa Day"),
    (5, 3, "Constitution Memorial Day"),
    (5, 4, "Greenery Day"),
    (5, 5, "Children's Day"),
    (5, 6, "Substitute Holiday"),
    (7, 20, "Marine Day"),
    (8, 11, "Mountain Day"),
    (9, 21, "Respect for the Aged Day"),
    (9, 22, "Citizens' Holiday"),
    (9, 23, "Autumnal Equinox Day"),
    (10, 12, "Sports Day"),
    (11, 3, "Culture Day"),
    (11, 23, "Labour Thanksgiving Day"),
    (12, 31, "Year-end Final Trading Day"),
];

/// 是否休市; `None` = 可正常开仓。
/// 返回原因字符串用于写入 signals 表的 BLOCKED 记录。
pub fn closed_reason(session: SessionType, date: NaiveDate) -> Option<String> {
    // 加密 24/7, 无休市概念
    if session == SessionType::Crypto {
        return None;
    }

    // 周末: 美股/韩股/欧股/日股均休市
    if matches!(date.weekday(), Weekday::Sat | Weekday::Sun) {
        return Some(format!("Weekend ({})", date.format("%a")));
    }

    let (m, d) = (date.month(), date.day());
    // 2026-09-29 (T-42 收口): KIOXIA 入池后 JP 有真实标的, 启用东证假日表。
    // EU 仍无标的, 暂借美股表 (待有该市场标的时补表)。
    let table: &[(u32, u32, &str)] = match session {
        SessionType::Kr => KR_HOLIDAYS_2026,
        SessionType::Jp => JP_HOLIDAYS_2026,
        _ => US_HOLIDAYS_2026,
    };

    table
        .iter()
        .find(|(hm, hd, _)| *hm == m && *hd == d)
        .map(|(_, _, name)| format!("Market holiday ({})", name))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn d(y: i32, m: u32, day: u32) -> NaiveDate {
        NaiveDate::from_ymd_opt(y, m, day).unwrap()
    }

    #[test]
    fn test_weekend_blocked_for_stocks() {
        // 2026-09-19 是周六, 2026-09-20 是周日
        assert!(closed_reason(SessionType::Us, d(2026, 9, 19)).is_some());
        assert!(closed_reason(SessionType::Kr, d(2026, 9, 20)).is_some());
    }

    #[test]
    fn test_crypto_never_blocked() {
        assert!(closed_reason(SessionType::Crypto, d(2026, 9, 19)).is_none());
    }

    #[test]
    fn test_us_holiday_blocked_kr_not_affected() {
        // 2026-11-26 感恩节: 美股休市, 韩股正常
        assert!(closed_reason(SessionType::Us, d(2026, 11, 26)).is_some());
        assert!(closed_reason(SessionType::Kr, d(2026, 11, 26)).is_none());
    }

    #[test]
    fn test_kr_holiday_blocked_us_not_affected() {
        // 2026-10-09 韩文节: 韩股休市, 美股正常
        assert!(closed_reason(SessionType::Kr, d(2026, 10, 9)).is_some());
        assert!(closed_reason(SessionType::Us, d(2026, 10, 9)).is_none());
    }
    #[test]
    fn test_jp_holiday_blocked_us_not_affected() {
        // 2026-09-29 T-42 回归: 东证假日必须拦 JP、放行 US
        // 9/22 国民の休日 (夹在敬老 9/21 与秋分 9/23 之间)
        assert!(closed_reason(SessionType::Jp, d(2026, 9, 22)).is_some());
        assert!(closed_reason(SessionType::Us, d(2026, 9, 22)).is_none());
        // 5/6 振替休日 (5/3 宪法纪念日为周日)
        assert!(closed_reason(SessionType::Jp, d(2026, 5, 6)).is_some());
        // 美国假日不得误伤日股: 感恩节 11/26 东京正常交易
        assert!(closed_reason(SessionType::Jp, d(2026, 11, 26)).is_none());
        assert!(closed_reason(SessionType::Jp, d(2026, 9, 24)).is_none());
    }

    #[test]
    fn test_normal_weekday_allows_entry() {
        // 2026-09-21 周一, 非假日
        assert!(closed_reason(SessionType::Us, d(2026, 9, 21)).is_none());
        assert!(closed_reason(SessionType::Kr, d(2026, 9, 21)).is_none());
    }
}
