use rusqlite::Connection;
use serde::Deserialize;
use thiserror::Error;

#[derive(Debug, Error)]
pub enum GateError {
    #[error("gate state unavailable: {0}")]
    StateUnavailable(String),
}

#[derive(Debug, Clone, PartialEq)]
pub enum GateDecision {
    Open,
    Closed { reason: String },
}

#[derive(Deserialize, Debug)]
struct BreadthGatePayload {
    state: Option<String>,
    day: Option<String>,
    b_now: Option<f64>,
    drop_pp: Option<f64>,
}

pub fn check_breadth_gate(conn: &Connection) -> Result<GateDecision, GateError> {
    let mut stmt = conn
        .prepare("SELECT value FROM shadow_state WHERE key = 'breadth_gate_state'")
        .map_err(|e| GateError::StateUnavailable(format!("DB query prepare failed: {}", e)))?;

    let mut rows = stmt
        .query([])
        .map_err(|e| GateError::StateUnavailable(format!("DB query execute failed: {}", e)))?;

    let raw_val: Option<String> = match rows.next() {
        Ok(Some(row)) => row
            .get(0)
            .map_err(|e| GateError::StateUnavailable(format!("Failed to read column 0: {}", e)))?,
        Ok(None) => None,
        Err(e) => return Err(GateError::StateUnavailable(format!("Cursor error: {}", e))),
    };

    let val = match raw_val {
        Some(v) => v,
        None => {
            return Err(GateError::StateUnavailable(
                "breadth_gate_state key missing from shadow_state".to_string(),
            ))
        }
    };

    let payload: BreadthGatePayload = serde_json::from_str(&val).map_err(|e| {
        GateError::StateUnavailable(format!("Failed to parse breadth_gate_state JSON: {}", e))
    })?;

    if let Some(state) = payload.state {
        if state.eq_ignore_ascii_case("ON") {
            let reason = format!(
                "breadth gate ON (day: {}, b_now: {:?}, drop: {:?}pp)",
                payload.day.as_deref().unwrap_or("?"),
                payload.b_now,
                payload.drop_pp
            );
            return Ok(GateDecision::Closed { reason });
        }
        if !state.eq_ignore_ascii_case("OFF") {
            return Err(GateError::StateUnavailable(format!(
                "breadth_gate_state state={state} is not OFF"
            )));
        }
    } else {
        return Err(GateError::StateUnavailable(
            "breadth_gate_state has no state".to_string(),
        ));
    }

    // T-OBS-20 (2026-10-06): 数据过期检查 — 原实现只判 `state == "ON"`,
    // 其余一律 Open。若 `xnlh-ops breadth` 的 07:15 cron 连续几天不跑,
    // `breadth_gate_state` 键仍在、`state` 仍是旧 "OFF" → 引擎持续开门开仓,
    // 而大盘宽度可能早已恶化。`3cd5ab6` 的 fail-closed 只覆盖"数据缺失/损坏",
    // 不覆盖"数据过期"。
    //
    // 判据: payload 的 `day` (或 `asof` 的日期部分) 与当前 UTC 日期比较,
    // 超过 1 个自然日即视为 StateUnavailable (fail-closed, 与缺失同口径)。
    // "今天跑过即放行" 天然满足 — 同一天内重复判断不会因时刻差异误报。
    // 跨周末边界: 周五跑、周日读 = 相差 2 天 → 拦 (符合预期, 周末无新数据);
    // 周五跑、周六读 = 1 天 → 放行; 周一读 = 3 天 → 拦。
    let today = chrono::Utc::now().format("%Y-%m-%d").to_string();
    let payload_day = payload
        .day
        .as_deref()
        .map(|d| d.split('T').next().unwrap_or(d).trim().to_string())
        .filter(|d| !d.is_empty());

    match payload_day {
        None => {
            // day 缺失: 老版本 payload 或无该字段 — 无法判定新鲜度。
            // 保守方向视为过期 (与"数据缺失"同口径), 但它比缺失多一分可解释性。
            return Err(GateError::StateUnavailable(
                "breadth_gate_state has no day/asof field — cannot judge freshness \
                 (fail-closed, treating as stale)"
                    .to_string(),
            ));
        }
        Some(day) if day.as_str() == today.as_str() => {
            // 今天的数据, 放行
        }
        Some(day) => {
            let stale_days = chrono::NaiveDate::parse_from_str(&day, "%Y-%m-%d")
                .ok()
                .and_then(|d| {
                    chrono::NaiveDate::parse_from_str(&today, "%Y-%m-%d")
                        .ok()
                        .map(|t| (t - d).num_days())
                });
            match stale_days {
                Some(days) if days > 1 => {
                    return Err(GateError::StateUnavailable(format!(
                        "breadth_gate_state is stale: day={} vs today={} ({} days old, \
                         max 1) — fail-closed. Check whether the 07:15 UTC breadth cron \
                         is still running.",
                        day, today, days
                    )));
                }
                Some(days) if days < 0 => {
                    return Err(GateError::StateUnavailable(format!(
                        "breadth_gate_state day={day} is in the future (today={today})"
                    )));
                }
                Some(_) => { /* 相差 ≤1 天, 放行 (跨周末/单日延迟容错) */ }
                None => {
                    return Err(GateError::StateUnavailable(format!(
                        "breadth_gate_state day={} is not a parseable date (today={}) — \
                         fail-closed",
                        day, today
                    )));
                }
            }
        }
    }

    Ok(GateDecision::Open)
}

#[cfg(test)]
mod tests {
    use super::*;
    use rusqlite::Connection;

    fn setup_test_db() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute(
            "CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT)",
            [],
        )
        .unwrap();
        conn
    }

    #[test]
    fn test_missing_key_returns_err_fail_closed() {
        let conn = setup_test_db();
        let res = check_breadth_gate(&conn);
        assert!(res.is_err(), "missing key must return Err (fail-closed)");
        if let Err(GateError::StateUnavailable(msg)) = res {
            assert!(msg.contains("missing from shadow_state"));
        } else {
            panic!("unexpected error variant: {:?}", res);
        }
    }

    #[test]
    fn test_gate_off_returns_open() {
        // T-OBS-20: 用今天的日期而非硬编码 — 硬编码旧日期现在会被新鲜度判据拦下
        // (那正是新逻辑的目的), 本用例只验"OFF + 新鲜 = Open"这一条。
        let today = chrono::Utc::now().format("%Y-%m-%d").to_string();
        let conn = setup_test_db();
        conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?)",
            [format!(
                r#"{{"state":"OFF","day":"{}","b_now":0.65,"drop_pp":5.0}}"#,
                today
            )
            .as_str()],
        )
        .unwrap();
        let res = check_breadth_gate(&conn).unwrap();
        assert_eq!(res, GateDecision::Open);
    }

    #[test]
    fn test_gate_on_returns_closed() {
        let today = chrono::Utc::now().format("%Y-%m-%d").to_string();
        let conn = setup_test_db();
        conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?)",
            [format!(
                r#"{{"state":"ON","day":"{}","b_now":0.45,"drop_pp":-12.0}}"#,
                today
            )
            .as_str()],
        )
        .unwrap();
        let res = check_breadth_gate(&conn).unwrap();
        assert!(matches!(res, GateDecision::Closed { .. }));
    }

    #[test]
    fn test_only_a_current_off_opens() {
        let today = chrono::Utc::now().date_naive();
        let future = today + chrono::Duration::days(1);
        for payload in [
            format!(r#"{{"state":"FAIL","day":"{today}"}}"#),
            format!(r#"{{"state":"unknown","day":"{today}"}}"#),
            format!(r#"{{"state":null,"day":"{today}"}}"#),
            format!(r#"{{"day":"{today}"}}"#),
            format!(r#"{{"state":"OFF","day":"{future}"}}"#),
        ] {
            let conn = setup_test_db();
            conn.execute(
                "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?1)",
                [&payload],
            )
            .unwrap();
            assert!(check_breadth_gate(&conn).is_err(), "{payload}");
        }
    }

    #[test]
    fn test_invalid_json_returns_err() {
        let conn = setup_test_db();
        conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', 'invalid-json')",
            [],
        )
        .unwrap();
        let res = check_breadth_gate(&conn);
        assert!(res.is_err(), "malformed json must return Err (fail-closed)");
    }

    /// T-OBS-20: 辅助 — 造一个相对今天偏移 N 天的 payload。
    fn payload_with_day(offset_days: i64) -> String {
        let day = (chrono::Utc::now() - chrono::Duration::days(offset_days))
            .format("%Y-%m-%d")
            .to_string();
        format!(
            r#"{{"state":"OFF","day":"{}","b_now":0.65,"drop_pp":5.0}}"#,
            day
        )
    }

    fn insert_payload(conn: &Connection, payload: &str) {
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) \
             VALUES ('breadth_gate_state', ?)",
            [payload],
        )
        .unwrap();
    }

    #[test]
    fn test_tobs20_today_stale_off_opens() {
        let conn = setup_test_db();
        insert_payload(&conn, &payload_with_day(0));
        let res = check_breadth_gate(&conn).unwrap();
        assert_eq!(res, GateDecision::Open, "今天的数据必须放行");
    }

    #[test]
    fn test_tobs20_one_day_old_opens() {
        // 相差 1 天放行 — 覆盖"跨周末/单日延迟"容错 (周五跑、周六读)
        let conn = setup_test_db();
        insert_payload(&conn, &payload_with_day(1));
        let res = check_breadth_gate(&conn).unwrap();
        assert_eq!(res, GateDecision::Open, "相差 1 天应放行 (容错)");
    }

    #[test]
    fn test_tobs20_two_days_old_fails_closed() {
        // 核心用例: 旧 value + state=OFF → 原实现返回 Open, 现必须 Err
        let conn = setup_test_db();
        insert_payload(&conn, &payload_with_day(2));
        let res = check_breadth_gate(&conn);
        assert!(
            res.is_err(),
            "2 天前的数据必须 fail-closed — 这正是 T-OBS-20 要堵的洞"
        );
        if let Err(GateError::StateUnavailable(msg)) = res {
            assert!(msg.contains("stale"), "错误信息须说明是过期: {}", msg);
        } else {
            panic!("unexpected variant");
        }
    }

    #[test]
    fn test_tobs20_weekend_gap_fails_closed() {
        // 周五跑、周一读 = 3 天 → 拦 (周末无新数据, 属预期)
        let conn = setup_test_db();
        insert_payload(&conn, &payload_with_day(3));
        assert!(check_breadth_gate(&conn).is_err(), "跨周末 3 天必须拦");
    }

    #[test]
    fn test_tobs20_stale_but_on_still_closed() {
        // 过期但 state=ON → 仍应 Closed (ON 分支在过期检查之前, 拦截方向更安全)
        let day = (chrono::Utc::now() - chrono::Duration::days(5))
            .format("%Y-%m-%d")
            .to_string();
        let conn = setup_test_db();
        insert_payload(
            &conn,
            &format!(r#"{{"state":"ON","day":"{}","b_now":0.45}}"#, day),
        );
        let res = check_breadth_gate(&conn).unwrap();
        assert!(
            matches!(res, GateDecision::Closed { .. }),
            "过期但 ON 仍应拦截开仓 (安全方向)"
        );
    }

    #[test]
    fn test_tobs20_missing_day_fails_closed() {
        // 无 day 字段: 无法判定新鲜度 → fail-closed
        let conn = setup_test_db();
        insert_payload(&conn, r#"{"state":"OFF","b_now":0.65}"#);
        let res = check_breadth_gate(&conn);
        assert!(res.is_err(), "缺 day 字段必须 fail-closed");
    }

    #[test]
    fn test_tobs20_unparseable_day_fails_closed() {
        let conn = setup_test_db();
        insert_payload(&conn, r#"{"state":"OFF","day":"not-a-date"}"#);
        let res = check_breadth_gate(&conn);
        assert!(res.is_err(), "day 不可解析必须 fail-closed");
    }

    #[test]
    fn test_tobs20_asof_iso_t_prefix_tolerated() {
        // day 带 ISO T 时间戳 (如 asof 形态 "2026-10-06T11:00:00") 须按日期部分比较
        let today = chrono::Utc::now().format("%Y-%m-%d").to_string();
        let conn = setup_test_db();
        insert_payload(
            &conn,
            &format!(r#"{{"state":"OFF","day":"{}T11:00:00"}}"#, today),
        );
        let res = check_breadth_gate(&conn).unwrap();
        assert_eq!(res, GateDecision::Open, "T 前缀须被容忍");
    }
}
