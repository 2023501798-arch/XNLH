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

/// 2027 美股法定休市日 (NYSE/NASDAQ) (T-DOC-06 / rust M1)
const US_HOLIDAYS_2027: &[(u32, u32, &str)] = &[
    (1, 1, "New Year's Day"),
    (1, 18, "Martin Luther King Jr. Day"),
    (2, 15, "Presidents' Day"),
    (3, 26, "Good Friday"),
    (5, 31, "Memorial Day"),
    (6, 18, "Juneteenth observed"),
    (7, 5, "Independence Day observed"),
    (9, 6, "Labor Day"),
    (11, 25, "Thanksgiving Day"),
    (12, 24, "Christmas Day observed"),
];

/// 2027 韩股 (KRX) 法定休市日
const KR_HOLIDAYS_2027: &[(u32, u32, &str)] = &[
    (1, 1, "New Year's Day"),
    (2, 8, "Seollal"),
    (2, 9, "Seollal Substitute Holiday"),
    (3, 1, "Independence Movement Day"),
    (5, 5, "Children's Day"),
    (5, 13, "Buddha's Birthday"),
    (8, 16, "Liberation Day observed"),
    (9, 14, "Chuseok Eve"),
    (9, 15, "Chuseok"),
    (9, 16, "Chuseok翌日"),
    (10, 4, "National Foundation Day observed"),
    (10, 11, "Hangul Day observed"),
    (12, 31, "Year-end Market Closing"),
];

/// 2027 日股 (TSE 东京交易所) 法定休市日
const JP_HOLIDAYS_2027: &[(u32, u32, &str)] = &[
    (1, 1, "New Year's Day"),
    (1, 11, "Coming of Age Day"),
    (2, 11, "National Foundation Day"),
    (2, 23, "Emperor's Birthday"),
    (3, 22, "Vernal Equinox Day observed"),
    (4, 29, "Showa Day"),
    (5, 3, "Constitution Memorial Day"),
    (5, 4, "Greenery Day"),
    (5, 5, "Children's Day"),
    (7, 19, "Marine Day"),
    (8, 11, "Mountain Day"),
    (9, 20, "Respect for the Aged Day"),
    (9, 23, "Autumnal Equinox Day"),
    (10, 11, "Sports Day"),
    (11, 3, "Culture Day"),
    (11, 23, "Labour Thanksgiving Day"),
    (12, 31, "Year-end Final Trading Day"),
];

/// T-OPS-39: 判断指定 UTC 日期是否处于美股夏令时 (EDT)
/// 物理同源重定向至 signal_builder::is_us_daylight_saving
pub use signal_builder::is_us_daylight_saving;

/// T-OPS-39: 返回美股常规交易时段对应的 UTC 小时区间 (包含盘中，不含收盘后)
/// EDT (夏令时): 13:30 ~ 20:00 UTC，对应小时 13..20 (13,14,15,16,17,18,19)
/// EST (冬令时): 14:30 ~ 21:00 UTC，对应小时 14..21 (14,15,16,17,18,19,20)
pub fn us_trading_hours_utc(date: NaiveDate) -> std::ops::Range<u32> {
    if is_us_daylight_saving(date) {
        13..20
    } else {
        14..21
    }
}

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

    let (y, m, d) = (date.year(), date.month(), date.day());
    // 2026-09-29 (T-42 收口): KIOXIA 入池后 JP 有真实标的, 启用东证假日表。
    // EU 仍无标的, 暂借美股表 (待有该市场标的时补表)。
    // T-DOC-06: 区分 2026 与 2027 年份，杜绝 2027-01-01 起休市拦截失效
    let table: &[(u32, u32, &str)] = match (session, y) {
        (SessionType::Kr, 2027) => KR_HOLIDAYS_2027,
        (SessionType::Kr, _) => KR_HOLIDAYS_2026,
        (SessionType::Jp, 2027) => JP_HOLIDAYS_2027,
        (SessionType::Jp, _) => JP_HOLIDAYS_2026,
        (_, 2027) => US_HOLIDAYS_2027,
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
    fn data_clock_current_us_kr_holidays_match_the_shared_artifact() {
        let mut day = NaiveDate::from_ymd_opt(2026, 1, 1).unwrap();
        while day.year() <= 2027 {
            for (market, session) in [("US", SessionType::Us), ("KR", SessionType::Kr)] {
                let shared = quant_core::market_clock::lookup(market, day).unwrap();
                assert_eq!(
                    closed_reason(session, day).is_none(),
                    shared.trading_day,
                    "{market} {day}"
                );
            }
            day = day.succ_opt().unwrap();
        }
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

    /// T-DOC-06: 2027 年度法定假日拦截与非对称测试
    #[test]
    fn test_holidays_2027() {
        // 1. 元旦 2027-01-01 (周五): 全体休市
        assert!(closed_reason(SessionType::Us, d(2027, 1, 1)).is_some());
        assert!(closed_reason(SessionType::Kr, d(2027, 1, 1)).is_some());
        assert!(closed_reason(SessionType::Jp, d(2027, 1, 1)).is_some());

        // 2. 美股 MLK Day 2027-01-18 (周一): 美股休市, 韩股/日股正常
        assert!(closed_reason(SessionType::Us, d(2027, 1, 18)).is_some());
        assert!(closed_reason(SessionType::Kr, d(2027, 1, 18)).is_none());
        assert!(closed_reason(SessionType::Jp, d(2027, 1, 18)).is_none());

        // 3. 韩股三一节 2027-03-01 (周一): 韩股休市, 美股正常
        assert!(closed_reason(SessionType::Kr, d(2027, 3, 1)).is_some());
        assert!(closed_reason(SessionType::Us, d(2027, 3, 1)).is_none());

        // 4. 日股成人日 2027-01-11 (周一): 日股休市, 美股正常
        assert!(closed_reason(SessionType::Jp, d(2027, 1, 11)).is_some());
        assert!(closed_reason(SessionType::Us, d(2027, 1, 11)).is_none());
    }

    /// T-OPS-39: 美股冬令时/夏令时交易时段判定验证
    #[test]
    fn test_tops39_us_daylight_saving_and_trading_hours() {
        // 2026 夏令时: 2026-03-08 开始，2026-11-01 结束
        assert!(
            !is_us_daylight_saving(d(2026, 3, 7)),
            "夏令时前一天为冬令时"
        );
        assert!(
            is_us_daylight_saving(d(2026, 3, 8)),
            "3 月第二个周日进入夏令时"
        );
        assert!(is_us_daylight_saving(d(2026, 10, 8)), "10 月处于夏令时");
        assert!(
            !is_us_daylight_saving(d(2026, 11, 1)),
            "11 月第一个周日切回冬令时"
        );
        assert!(!is_us_daylight_saving(d(2026, 12, 15)), "12 月处于冬令时");

        // 时段区间
        assert_eq!(
            us_trading_hours_utc(d(2026, 10, 8)),
            13..20,
            "夏令时盘中 UTC 13..20"
        );
        assert_eq!(
            us_trading_hours_utc(d(2026, 11, 10)),
            14..21,
            "冬令时盘中 UTC 14..21"
        );
    }
}
