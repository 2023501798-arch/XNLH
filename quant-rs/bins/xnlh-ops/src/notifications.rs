//! Notification delivery state is separate from trading and risk state.
use anyhow::Result;
use chrono::{DateTime, Utc};
use rusqlite::OpenFlags;
use rusqlite::{Connection, OptionalExtension, TransactionBehavior};
use std::cell::Cell;
use std::path::Path;
use std::time::Duration;

pub fn http_client() -> Result<reqwest::Client> {
    Ok(reqwest::Client::builder()
        .timeout(Duration::from_secs(10))
        .build()?)
}

pub async fn incident(
    data_dir: &Path,
    source: &str,
    incident: Option<(&str, &str)>,
    recovery: &str,
) -> Result<bool> {
    let http = http_client()?;
    let attempted = Cell::new(false);
    let result = async {
        let mut conn = Connection::open(data_dir.join("ops_notifications.db"))?;
        conn.busy_timeout(Duration::from_secs(15))?;
        update(&mut conn, source, incident, recovery, |text| {
            attempted.set(true);
            let http = &http;
            async move { super::heartbeat::send_telegram(http, &text).await }
        })
        .await
    }
    .await;
    if result.is_err() && !attempted.get() {
        if let Some((_, text)) = incident {
            // Delivery remains available when the deduplication store fails.
            super::heartbeat::send_telegram(&http, text).await;
        }
    }
    result
}

pub fn record_doctor_warning(data_dir: &Path) -> Result<()> {
    let conn = Connection::open(data_dir.join("ops_notifications.db"))?;
    conn.busy_timeout(Duration::from_secs(15))?;
    record_outcome(&conn, "doctor", true)
}

fn record_outcome(conn: &Connection, source: &str, active: bool) -> Result<()> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS check_outcomes(
            source TEXT PRIMARY KEY, checked_at INTEGER NOT NULL, active INTEGER NOT NULL
        )",
    )?;
    conn.execute(
        "INSERT INTO check_outcomes VALUES(?1,?2,?3)
         ON CONFLICT(source) DO UPDATE SET checked_at=excluded.checked_at,active=excluded.active",
        (source, Utc::now().timestamp(), active),
    )?;
    Ok(())
}

async fn update<F, Fut>(
    conn: &mut Connection,
    source: &str,
    incident: Option<(&str, &str)>,
    recovery: &str,
    send: F,
) -> Result<bool>
where
    F: FnOnce(String) -> Fut,
    Fut: std::future::Future<Output = bool>,
{
    // Serialize read, send and acknowledgement across overlapping cron runs.
    let tx = conn.transaction_with_behavior(TransactionBehavior::Immediate)?;
    tx.execute_batch(
        "CREATE TABLE IF NOT EXISTS active_incidents(
             source TEXT PRIMARY KEY, fingerprint TEXT NOT NULL
         )",
    )?;
    record_outcome(&tx, source, incident.is_some())?;
    let previous: Option<String> = tx
        .query_row(
            "SELECT fingerprint FROM active_incidents WHERE source=?1",
            [source],
            |r| r.get(0),
        )
        .optional()?;
    let mut delivered = true;
    match incident {
        Some((key, text)) if previous.as_deref() != Some(key) => {
            delivered = send(text.to_owned()).await;
            if delivered {
                tx.execute(
                    "INSERT INTO active_incidents VALUES(?1,?2)
                     ON CONFLICT(source) DO UPDATE SET fingerprint=excluded.fingerprint",
                    (source, key),
                )?;
            }
        }
        None if previous.is_some() => {
            delivered = send(recovery.to_owned()).await;
            if delivered {
                tx.execute("DELETE FROM active_incidents WHERE source=?1", [source])?;
            }
        }
        _ => {}
    }
    tx.commit()?;
    Ok(delivered)
}

pub fn digest_lines(conn: &Connection, db_path: &Path, day: &str, now: DateTime<Utc>) -> String {
    let signal_counts = conn.query_row(
        "SELECT COUNT(*),COALESCE(SUM(status='EXECUTED'),0)
         FROM signals WHERE substr(ts,1,10)=?1 AND direction IN ('LONG','SHORT')
           AND status IN ('EXECUTED','BLOCKED','FAILED')",
        [day],
        |row| Ok((row.get::<_, i64>(0)?, row.get::<_, i64>(1)?)),
    );
    let signals = match signal_counts {
        Ok((n, executed)) => format!("信号 {n} 条 · 已执行 {executed} 条"),
        Err(_) => "信号统计不可用".to_owned(),
    };
    let gate = super::report_shadow_value(conn, "breadth_gate_state")
        .ok()
        .and_then(|raw| serde_json::from_str::<serde_json::Value>(&raw).ok())
        .and_then(|gate| {
            let age = super::heartbeat::age_minutes(gate["asof"].as_str()?, now)?;
            (0.0..=super::heartbeat::BREADTH_GATE_MAX_AGE_MIN)
                .contains(&age)
                .then(|| match gate["state"].as_str() {
                    Some("ON") => "拦截新开仓",
                    Some("OFF") => "放行（仅广度）",
                    _ => "待核实",
                })
        })
        .unwrap_or("待核实");
    let root = db_path.parent().unwrap_or_else(|| Path::new("."));
    let heartbeat = super::heartbeat::load_state(&root.join("real_heartbeat_state.json"))
        .ok()
        .map(|state| {
            let age = now.timestamp() as f64 - state.last_ok;
            if state.fail_count > 0 {
                "有失败记录"
            } else if (0.0..=600.0).contains(&age) {
                "正常"
            } else {
                "待核实"
            }
        })
        .unwrap_or("待核实");
    let state = Connection::open_with_flags(
        root.join("ops_notifications.db"),
        OpenFlags::SQLITE_OPEN_READ_ONLY,
    )
    .ok();
    let check = |source: &str, max_age: i64| {
        let outcome = state.as_ref().and_then(|db| {
            db.query_row(
                "SELECT checked_at,active FROM check_outcomes WHERE source=?1",
                [source],
                |row| Ok((row.get::<_, i64>(0)?, row.get::<_, bool>(1)?)),
            )
            .ok()
        });
        match outcome {
            Some((time, active))
                if (0..=max_age).contains(&now.timestamp().saturating_sub(time)) =>
            {
                if active {
                    "有待处理项"
                } else {
                    "无待处理项"
                }
            }
            _ => "待核实",
        }
    };
    format!(
        "{signals}\n广度门禁 · {gate}\n心跳 {heartbeat} · 预检 {} · 体检 {} · 成交对账 {}",
        check("preflight", 18 * 3600),
        check("doctor", 2 * 3600),
        check("fills", 30 * 3600)
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;

    #[tokio::test]
    async fn only_delivered_transitions_change_incident_state() {
        let mut conn = Connection::open_in_memory().unwrap();
        let seen = RefCell::new(Vec::new());
        for (state, delivered) in [
            (None, true),
            (Some(("a", "first")), false),
            (Some(("a", "retry")), true),
            (Some(("a", "duplicate")), true),
            (Some(("b", "changed")), true),
            (None, false),
            (None, true),
            (None, true),
        ] {
            update(&mut conn, "preflight", state, "recovered", |text| {
                seen.borrow_mut().push(text);
                std::future::ready(delivered)
            })
            .await
            .unwrap();
        }
        assert_eq!(
            seen.into_inner(),
            ["first", "retry", "changed", "recovered", "recovered"]
        );
    }
}
