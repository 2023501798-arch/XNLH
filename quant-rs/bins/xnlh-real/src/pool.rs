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
                println!("[Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1");
                Ok(vec!["SNDK".to_string(), "SPCX".to_string()])
            } else {
                Err(anyhow!("pool_symbols table is empty and XNLH_ALLOW_DEFAULT_POOL!=1! Refusing to start (fail-closed)"))
            }
        } else {
            Ok(active)
        }
    }
}
