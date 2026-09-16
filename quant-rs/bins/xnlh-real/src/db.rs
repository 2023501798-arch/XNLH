use anyhow::Result;
use rusqlite::{params, Connection};

pub fn open_db(path: &std::path::Path) -> Result<Connection> {
    let conn = Connection::open(path)?;
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT);
         CREATE TABLE IF NOT EXISTS pool_symbols (symbol TEXT PRIMARY KEY, config TEXT, updated_at TEXT);
         CREATE TABLE IF NOT EXISTS trades (
             ts TEXT, trade_id TEXT, symbol TEXT, direction TEXT, alpha_name TEXT,
             entry_price REAL, exit_price REAL, entry_time TEXT, exit_time TEXT, exit_type TEXT,
             pnl REAL, pnl_pct REAL, fee_total REAL, score REAL, confidence REAL,
             reason TEXT, signal_period TEXT, funding_paid REAL DEFAULT 0, signal_open_price REAL DEFAULT 0
         );
         CREATE TABLE IF NOT EXISTS equity (
             ts TEXT, equity REAL, capital REAL, positions INTEGER, PRIMARY KEY (ts)
         );
         CREATE TABLE IF NOT EXISTS position_snapshots (
             id INTEGER PRIMARY KEY AUTOINCREMENT,
             ts TEXT NOT NULL,
             symbol TEXT NOT NULL,
             size REAL NOT NULL,
             entry_price REAL NOT NULL,
             mark_price REAL NOT NULL,
             notional REAL NOT NULL,
             notional_pct REAL NOT NULL,
             equity REAL NOT NULL
         );
         CREATE TABLE IF NOT EXISTS event_log (
             id INTEGER PRIMARY KEY AUTOINCREMENT,
             event_type TEXT,
             symbol TEXT,
             trade_id TEXT,
             data TEXT,
             created_at TEXT
         );
         CREATE TABLE IF NOT EXISTS event_log_archive (
             id INTEGER,
             event_type TEXT,
             symbol TEXT,
             trade_id TEXT,
             data TEXT,
             created_at TEXT
         );",
    )?;
    Ok(conn)
}

pub fn get_shadow_float(conn: &Connection, key: &str) -> Option<f64> {
    conn.query_row(
        "SELECT value FROM shadow_state WHERE key = ?",
        params![key],
        |r| r.get::<_, String>(0),
    )
    .ok()
    .and_then(|s| s.parse().ok())
}

pub fn set_shadow_float(conn: &Connection, key: &str, val: f64) -> Result<()> {
    conn.execute(
        "INSERT OR REPLACE INTO shadow_state (key, value) VALUES (?, ?)",
        params![key, val.to_string()],
    )?;
    Ok(())
}

pub fn delete_shadow_key(conn: &Connection, key: &str) -> Result<()> {
    conn.execute("DELETE FROM shadow_state WHERE key = ?", params![key])?;
    Ok(())
}

pub fn get_shadow_str(conn: &Connection, key: &str) -> Option<String> {
    conn.query_row(
        "SELECT value FROM shadow_state WHERE key = ?",
        params![key],
        |r| r.get(0),
    )
    .ok()
}

pub fn set_shadow_str(conn: &Connection, key: &str, val: &str) -> Result<()> {
    conn.execute(
        "INSERT OR REPLACE INTO shadow_state (key, value) VALUES (?, ?)",
        params![key, val],
    )?;
    Ok(())
}

#[derive(Debug, Clone, PartialEq)]
pub struct PositionSnapshot {
    pub ts: String,
    pub symbol: String,
    pub size: f64,
    pub entry_price: f64,
    pub mark_price: f64,
    pub notional: f64,
    pub notional_pct: f64,
    pub equity: f64,
}

pub fn insert_position_snapshots(conn: &Connection, snapshots: &[PositionSnapshot]) -> Result<()> {
    for s in snapshots {
        conn.execute(
            "INSERT INTO position_snapshots (ts, symbol, size, entry_price, mark_price, notional, notional_pct, equity)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            params![
                s.ts,
                s.symbol,
                s.size,
                s.entry_price,
                s.mark_price,
                s.notional,
                s.notional_pct,
                s.equity
            ],
        )?;
    }
    Ok(())
}

/// 定期清理/归档 event_log 中过旧的高频事件 (如 > days_to_keep 天前)
pub fn archive_event_log(conn: &Connection, days_to_keep: i64) -> Result<usize> {
    let cutoff = chrono::Utc::now() - chrono::Duration::days(days_to_keep);
    let cutoff_str = cutoff.format("%Y-%m-%d %H:%M:%S").to_string();
    conn.execute(
        "INSERT INTO event_log_archive (id, event_type, symbol, trade_id, data, created_at)
         SELECT id, event_type, symbol, trade_id, data, created_at FROM event_log
         WHERE created_at < ?",
        params![cutoff_str],
    )?;
    let deleted = conn.execute(
        "DELETE FROM event_log WHERE created_at < ?",
        params![cutoff_str],
    )?;
    Ok(deleted)
}

/// 定期清理 position_snapshots 中过旧的历史快照 (如 > days_to_keep 天前)
pub fn cleanup_position_snapshots(conn: &Connection, days_to_keep: i64) -> Result<usize> {
    let cutoff = chrono::Utc::now() - chrono::Duration::days(days_to_keep);
    let cutoff_str = cutoff.to_rfc3339();
    let deleted = conn.execute(
        "DELETE FROM position_snapshots WHERE ts < ?",
        params![cutoff_str],
    )?;
    Ok(deleted)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_position_snapshots_and_archive() {
        let conn = Connection::open_in_memory().unwrap();
        open_db_with_conn(&conn).unwrap();

        let snaps = vec![PositionSnapshot {
            ts: "2026-09-16 20:00:00".to_string(),
            symbol: "SNDK".to_string(),
            size: 2.5,
            entry_price: 100.0,
            mark_price: 102.0,
            notional: 255.0,
            notional_pct: 0.51,
            equity: 500.0,
        }];
        insert_position_snapshots(&conn, &snaps).unwrap();

        let count: i64 = conn
            .query_row("SELECT count(*) FROM position_snapshots", [], |r| r.get(0))
            .unwrap();
        assert_eq!(count, 1);

        // 插入过旧快照并清理
        conn.execute(
            "INSERT INTO position_snapshots (ts, symbol, size, entry_price, mark_price, notional, notional_pct, equity)
             VALUES ('2026-01-01T00:00:00Z', 'OLD', 1.0, 10.0, 10.0, 10.0, 0.02, 500.0)",
            [],
        )
        .unwrap();
        let cleaned = cleanup_position_snapshots(&conn, 30).unwrap();
        assert_eq!(cleaned, 1);
        let count_after: i64 = conn
            .query_row("SELECT count(*) FROM position_snapshots", [], |r| r.get(0))
            .unwrap();
        assert_eq!(count_after, 1);

        // 插入测试 event_log (一条旧的，一条新的)
        conn.execute(
            "INSERT INTO event_log (event_type, symbol, trade_id, data, created_at)
             VALUES ('capital_updated', 'SNDK', 'T1', '{}', '2026-01-01 00:00:00')",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO event_log (event_type, symbol, trade_id, data, created_at)
             VALUES ('capital_updated', 'SNDK', 'T2', '{}', '2026-09-16 20:00:00')",
            [],
        )
        .unwrap();

        let archived = archive_event_log(&conn, 30).unwrap();
        assert_eq!(archived, 1);

        let remaining: i64 = conn
            .query_row("SELECT count(*) FROM event_log", [], |r| r.get(0))
            .unwrap();
        assert_eq!(remaining, 1);

        let archived_count: i64 = conn
            .query_row("SELECT count(*) FROM event_log_archive", [], |r| r.get(0))
            .unwrap();
        assert_eq!(archived_count, 1);
    }

    fn open_db_with_conn(conn: &Connection) -> Result<()> {
        conn.execute_batch(
            "CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT);
             CREATE TABLE IF NOT EXISTS pool_symbols (symbol TEXT PRIMARY KEY, config TEXT, updated_at TEXT);
             CREATE TABLE IF NOT EXISTS trades (
                 ts TEXT, trade_id TEXT, symbol TEXT, direction TEXT, alpha_name TEXT,
                 entry_price REAL, exit_price REAL, entry_time TEXT, exit_time TEXT, exit_type TEXT,
                 pnl REAL, pnl_pct REAL, fee_total REAL, score REAL, confidence REAL,
                 reason TEXT, signal_period TEXT, funding_paid REAL DEFAULT 0, signal_open_price REAL DEFAULT 0
             );
             CREATE TABLE IF NOT EXISTS equity (
                 ts TEXT, equity REAL, capital REAL, positions INTEGER, PRIMARY KEY (ts)
             );
             CREATE TABLE IF NOT EXISTS position_snapshots (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 ts TEXT NOT NULL,
                 symbol TEXT NOT NULL,
                 size REAL NOT NULL,
                 entry_price REAL NOT NULL,
                 mark_price REAL NOT NULL,
                 notional REAL NOT NULL,
                 notional_pct REAL NOT NULL,
                 equity REAL NOT NULL
             );
             CREATE TABLE IF NOT EXISTS event_log (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 event_type TEXT,
                 symbol TEXT,
                 trade_id TEXT,
                 data TEXT,
                 created_at TEXT
             );
             CREATE TABLE IF NOT EXISTS event_log_archive (
                 id INTEGER,
                 event_type TEXT,
                 symbol TEXT,
                 trade_id TEXT,
                 data TEXT,
                 created_at TEXT
             );",
        )?;
        Ok(())
    }
}
