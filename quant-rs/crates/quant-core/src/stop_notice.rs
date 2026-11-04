//! Short-lived coalescing for identical missing-stop alerts across processes.
use chrono::Utc;
use rusqlite::{params, Connection, OptionalExtension};
use sha2::{Digest, Sha256};
use std::future::Future;
use std::path::Path;
use std::time::{Duration, Instant};

const LEASE_MS: i64 = 15_000;
const DELIVERED_MS: i64 = 300_000;

/// Only complete position and recipient identities can share a delivery receipt.
pub fn key(
    scope: [&str; 3],
    symbol: &str,
    entry_time: &str,
    direction: i32,
    qty: f64,
    token: &str,
    chat: &str,
) -> Option<String> {
    if scope.iter().any(|value| value.is_empty())
        || symbol.is_empty()
        || !matches!(direction, -1 | 1)
        || !(qty.is_finite() && qty > 0.0)
        || token.is_empty()
        || chat.is_empty()
    {
        return None;
    }
    let entered = chrono::DateTime::parse_from_rfc3339(entry_time)
        .map(|ts| ts.timestamp_millis())
        .or_else(|_| {
            chrono::NaiveDateTime::parse_from_str(entry_time, "%Y-%m-%d %H:%M:%S")
                .map(|ts| ts.and_utc().timestamp_millis())
        })
        .ok()?;
    let values = (
        scope,
        symbol,
        entered,
        direction,
        qty.to_bits(),
        token,
        chat,
    );
    let bytes = serde_json::to_vec(&values).ok()?;
    Some(format!("{:x}", Sha256::digest(bytes)))
}

enum Claim {
    Granted,
    InProgress,
    Delivered,
}

fn claim(conn: &Connection, key: &str, now: i64) -> rusqlite::Result<Claim> {
    if conn.execute(
        "INSERT INTO stop_deliveries VALUES (?1, ?2, ?3, 0)
         ON CONFLICT(key) DO UPDATE SET started=excluded.started,expires=excluded.expires,delivered=0
         WHERE stop_deliveries.expires<=excluded.started",
        params![key, now, now + LEASE_MS],
    )? == 1
    {
        return Ok(Claim::Granted);
    }
    let delivered: Option<bool> = conn
        .query_row(
            "SELECT delivered FROM stop_deliveries WHERE key=?1",
            [key],
            |row| row.get(0),
        )
        .optional()?;
    Ok(if delivered == Some(true) {
        Claim::Delivered
    } else {
        Claim::InProgress
    })
}

fn finish(
    conn: &Connection,
    key: &str,
    started: i64,
    now: i64,
    delivered: bool,
) -> rusqlite::Result<()> {
    if delivered {
        conn.execute(
            "UPDATE stop_deliveries SET delivered=1, expires=?3 WHERE key=?1 AND started=?2",
            params![key, started, now + DELIVERED_MS],
        )?;
    } else {
        conn.execute(
            "DELETE FROM stop_deliveries WHERE key=?1 AND started=?2",
            params![key, started],
        )?;
    }
    Ok(())
}

fn open(data_dir: &Path) -> rusqlite::Result<Connection> {
    let conn = Connection::open(data_dir.join("ops_stop_notices.db"))?;
    conn.busy_timeout(Duration::from_millis(100))?;
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS stop_deliveries(
            key TEXT PRIMARY KEY, started INTEGER NOT NULL,
            expires INTEGER NOT NULL, delivered INTEGER NOT NULL
         )",
    )?;
    Ok(conn)
}

/// Returns true when Telegram accepted this alert or an equivalent alert recently.
/// An unavailable store falls back to delivery. A lease is committed before
/// waiting on Telegram, so there is no open write transaction across the await.
pub async fn send<F, Fut>(data_dir: &Path, key: &str, sender: F) -> bool
where
    F: FnOnce() -> Fut,
    Fut: Future<Output = bool>,
{
    let Ok(conn) = open(data_dir) else {
        return sender().await;
    };
    let waiting = Instant::now();
    let started = loop {
        let now = Utc::now().timestamp_millis();
        match claim(&conn, key, now) {
            Ok(Claim::Granted) => break now,
            Ok(Claim::Delivered) => return true,
            Ok(Claim::InProgress) if waiting.elapsed() < Duration::from_secs(16) => {
                tokio::time::sleep(Duration::from_millis(150)).await;
            }
            _ => return sender().await,
        }
    };
    let delivered = sender().await;
    let now = Utc::now().timestamp_millis();
    if finish(&conn, key, started, now, delivered).is_ok() {
        let _ = conn.execute("DELETE FROM stop_deliveries WHERE expires<=?1", [now]);
    }
    delivered
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shared_claim_retries_failure_and_expires_success() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch("CREATE TABLE stop_deliveries(key TEXT PRIMARY KEY,started INTEGER,expires INTEGER,delivered INTEGER)").unwrap();
        assert!(matches!(
            claim(&conn, "position", 100).unwrap(),
            Claim::Granted
        ));
        assert!(matches!(
            claim(&conn, "position", 101).unwrap(),
            Claim::InProgress
        ));
        finish(&conn, "position", 100, 102, false).unwrap();
        assert!(matches!(
            claim(&conn, "position", 103).unwrap(),
            Claim::Granted
        ));
        finish(&conn, "position", 103, 104, true).unwrap();
        assert!(matches!(
            claim(&conn, "position", 105).unwrap(),
            Claim::Delivered
        ));
        assert!(matches!(
            claim(&conn, "position", 104 + DELIVERED_MS).unwrap(),
            Claim::Granted
        ));
    }

    #[tokio::test]
    async fn independent_senders_share_receipt_and_retry_failed_delivery() {
        use std::sync::atomic::{AtomicUsize, Ordering};
        let path = std::env::temp_dir().join(format!("xnlh-stop-notices-{}", uuid::Uuid::new_v4()));
        std::fs::create_dir(&path).unwrap();
        let attempts = AtomicUsize::new(0);
        for fail_first in [false, true] {
            let key = if fail_first { "failure" } else { "success" };
            let first = send(&path, key, || async {
                attempts.fetch_add(1, Ordering::Relaxed);
                tokio::time::sleep(Duration::from_millis(30)).await;
                !fail_first
            });
            let second = send(&path, key, || async {
                attempts.fetch_add(1, Ordering::Relaxed);
                true
            });
            let (first, second) = tokio::join!(first, second);
            assert_eq!(first, !fail_first);
            assert!(second);
        }
        assert_eq!(attempts.load(Ordering::Relaxed), 3);
        std::fs::remove_file(path.join("ops_stop_notices.db")).unwrap();
        std::fs::remove_dir(&path).unwrap();
    }

    #[test]
    fn position_and_recipient_must_both_match() {
        let a = |time, qty, chat| {
            key(
                ["mainnet", "origin", "acct"],
                "KORU",
                time,
                1,
                qty,
                "test",
                chat,
            )
        };
        let first = a("2026-11-04 02:00:00", 2.0, "chat");
        assert!(first.is_some());
        assert_eq!(first, a("2026-11-04T02:00:00Z", 2.0, "chat"));
        assert_ne!(first, a("2026-11-04 02:00:01", 2.0, "chat"));
        assert_ne!(first, a("2026-11-04 02:00:00", 1.0, "chat"));
        assert_ne!(first, a("2026-11-04 02:00:00", 2.0, "different"));
        assert!(a("", 2.0, "chat").is_none());
    }
}
