use crate::tslog::ts_println;
use anyhow::{anyhow, Result};
use quant_core::ledger::PoolSymbolRecord;
use rusqlite::Connection;

pub trait UniversePool: Send + Sync {
    fn load_symbols(&self, conn: &Connection, allow_default: bool) -> Result<Vec<String>>;
}

#[derive(Default, Clone)]
pub struct SqliteUniversePool;

impl UniversePool for SqliteUniversePool {
    fn load_symbols(&self, conn: &Connection, allow_default: bool) -> Result<Vec<String>> {
        let active = PoolSymbolRecord::load_active_symbols(conn)?;
        if active.is_empty() {
            if allow_default {
                ts_println!("[Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1");
                Ok(vec!["SNDK".to_string(), "SPCX".to_string()])
            } else {
                Err(anyhow!("pool_symbols table is empty and XNLH_ALLOW_DEFAULT_POOL!=1! Refusing to start (fail-closed)"))
            }
        } else {
            Ok(active)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn set_pool(path: &std::path::Path, syms: &[&str]) {
        let conn = Connection::open(path).unwrap();
        conn.execute_batch(
            "CREATE TABLE IF NOT EXISTS pool_symbols (
                symbol TEXT PRIMARY KEY, config TEXT, updated_at TEXT);",
        )
        .unwrap();
        conn.execute("DELETE FROM pool_symbols", []).unwrap();
        for s in syms {
            conn.execute("INSERT INTO pool_symbols (symbol) VALUES (?1)", [s])
                .unwrap();
        }
    }

    /// 池热切换的底层契约: 引擎持有的长连接必须能读到桥接进程 (另一连接)
    /// 刚提交的池变更; 空池必须 fail-closed 拒绝, 不得静默退化为默认池。
    #[test]
    fn test_load_symbols_sees_cross_connection_updates() {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = std::env::temp_dir().join(format!("xnlh_pool_swap_{}", nanos));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("trading_log.db");

        set_pool(&path, &["ARM", "KORU"]);
        let conn = Connection::open(&path).unwrap(); // 引擎侧长连接
        let pool = SqliteUniversePool;

        assert_eq!(
            pool.load_symbols(&conn, false).unwrap(),
            vec!["ARM".to_string(), "KORU".to_string()]
        );

        // 桥接进程改池后, 同一长连接应立即读到新池 (无需重连/重启)
        set_pool(&path, &["NBIS", "SNDK"]);
        assert_eq!(
            pool.load_symbols(&conn, false).unwrap(),
            vec!["NBIS".to_string(), "SNDK".to_string()]
        );

        // 空池: 默认 fail-closed; 仅显式 allow_default 才退化 (测试/兜底场景)
        set_pool(&path, &[]);
        assert!(pool.load_symbols(&conn, false).is_err());
        assert_eq!(
            pool.load_symbols(&conn, true).unwrap(),
            vec!["SNDK".to_string(), "SPCX".to_string()]
        );

        std::fs::remove_dir_all(&dir).ok();
    }
}
