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

#[must_use]
pub fn check_breadth_gate(conn: &Connection) -> Result<GateDecision, GateError> {
    let mut stmt = conn
        .prepare("SELECT value FROM shadow_state WHERE key = 'breadth_gate_state'")
        .map_err(|e| GateError::StateUnavailable(format!("DB query prepare failed: {}", e)))?;

    let mut rows = stmt
        .query([])
        .map_err(|e| GateError::StateUnavailable(format!("DB query execute failed: {}", e)))?;

    let raw_val: Option<String> = match rows.next() {
        Ok(Some(row)) => row.get(0).map_err(|e| {
            GateError::StateUnavailable(format!("Failed to read column 0: {}", e))
        })?,
        Ok(None) => None,
        Err(e) => return Err(GateError::StateUnavailable(format!("Cursor error: {}", e))),
    };

    let val = match raw_val {
        Some(v) => v,
        None => return Ok(GateDecision::Open),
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
