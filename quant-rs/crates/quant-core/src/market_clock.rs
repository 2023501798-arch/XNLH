//! Offline generated cash-market calendar; no engine/strategy policy or I/O.
use chrono::{NaiveDate, NaiveDateTime};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, sync::OnceLock};

const RAW: &str = include_str!("../../../../quant/config/market_calendar.sessions.json");

#[derive(Debug, Deserialize, PartialEq, Eq)]
pub struct Session {
    pub trading_day: bool,
    pub reason: String,
    pub open_utc: Option<String>,
    pub close_utc: Option<String>,
    pub regular_close_utc: Option<String>,
}

#[derive(Deserialize)]
struct Calendar {
    schema: u32,
    version: String,
    start: NaiveDate,
    end: NaiveDate,
    rules_sha256: String,
    days: BTreeMap<String, BTreeMap<NaiveDate, Session>>,
}

fn calendar() -> Result<&'static Calendar, String> {
    static TABLE: OnceLock<Result<Calendar, String>> = OnceLock::new();
    TABLE
        .get_or_init(|| {
            let table: Calendar = serde_json::from_str(RAW).map_err(|e| e.to_string())?;
            if table.schema != 1
                || table.start > table.end
                || table.version.is_empty()
                || table.rules_sha256.len() != 64
            {
                return Err("invalid calendar metadata".into());
            }
            Ok(table)
        })
        .as_ref()
        .map_err(Clone::clone)
}

pub fn fingerprint() -> String {
    format!("{:x}", Sha256::digest(RAW.as_bytes()))
}
pub fn version() -> Result<&'static str, String> {
    Ok(&calendar()?.version)
}

pub fn lookup(market: &str, day: NaiveDate) -> Result<&'static Session, String> {
    let table = calendar()?;
    if day < table.start || day > table.end {
        return Err("calendar date outside coverage".into());
    }
    let row = table
        .days
        .get(market)
        .and_then(|days| days.get(&day))
        .ok_or_else(|| "unknown market or missing calendar day".to_string())?;
    if row.reason.is_empty() {
        return Err("calendar reason missing".into());
    }
    match (&row.open_utc, &row.close_utc, &row.regular_close_utc) {
        (Some(a), Some(b), Some(c)) if row.trading_day => {
            let parse = |s: &str| {
                NaiveDateTime::parse_from_str(s, "%Y-%m-%d %H:%M:%S").map_err(|e| e.to_string())
            };
            let (a, b, c) = (parse(a)?, parse(b)?, parse(c)?);
            if !(a < b && b <= c) || [a, b, c].iter().any(|t| t.date() != day) {
                return Err("invalid session interval".into());
            }
        }
        (None, None, None) if !row.trading_day => (),
        _ => return Err("session fields contradict trading_day".into()),
    }
    Ok(row)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn all_generated_rows_are_valid() {
        assert_eq!(
            RAW.as_bytes(),
            std::fs::read(concat!(
                env!("CARGO_MANIFEST_DIR"),
                "/../../../quant/config/market_calendar.sessions.json"
            ))
            .unwrap()
        );
        println!("calendar_sha256={}", fingerprint());
        let table = calendar().unwrap();
        for market in ["US", "KR"] {
            let mut day = table.start;
            loop {
                lookup(market, day).unwrap();
                if day == table.end {
                    break;
                }
                day = day.succ_opt().unwrap();
            }
        }
        assert!(lookup("US", NaiveDate::from_ymd_opt(2028, 1, 1).unwrap()).is_err());
        assert!(lookup("unknown", table.start).is_err());
    }
    #[test]
    fn boundaries_match_cash_calendar() {
        let day = |s| NaiveDate::parse_from_str(s, "%Y-%m-%d").unwrap();
        assert_eq!(
            lookup("US", day("2026-10-30")).unwrap().open_utc.as_deref(),
            Some("2026-10-30 13:30:00")
        );
        assert_eq!(
            lookup("US", day("2026-11-02")).unwrap().open_utc.as_deref(),
            Some("2026-11-02 14:30:00")
        );
        assert_eq!(
            lookup("US", day("2026-11-27"))
                .unwrap()
                .close_utc
                .as_deref(),
            Some("2026-11-27 18:00:00")
        );
        assert!(!lookup("US", day("2026-11-26")).unwrap().trading_day);
        assert!(!lookup("US", day("2026-10-31")).unwrap().trading_day);
        assert!(lookup("US", day("2027-01-04")).unwrap().trading_day);
        assert_eq!(fingerprint().len(), 64);
    }
}
