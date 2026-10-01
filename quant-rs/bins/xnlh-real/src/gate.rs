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
    fn test_gate_on_returns_closed() {
        let conn = setup_test_db();
        conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?)",
            [r#"{"state":"ON","day":"2026-10-02","b_now":0.45,"drop_pp":-12.0}"#],
        )
        .unwrap();
        let res = check_breadth_gate(&conn).unwrap();
        assert!(matches!(res, GateDecision::Closed { .. }));
    }

    #[test]
    fn test_gate_off_returns_open() {
        let conn = setup_test_db();
        conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES ('breadth_gate_state', ?)",
            [r#"{"state":"OFF","day":"2026-10-02","b_now":0.65,"drop_pp":5.0}"#],
        )
        .unwrap();
        let res = check_breadth_gate(&conn).unwrap();
        assert_eq!(res, GateDecision::Open);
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
}
