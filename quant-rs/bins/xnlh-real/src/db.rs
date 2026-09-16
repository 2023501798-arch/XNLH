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
