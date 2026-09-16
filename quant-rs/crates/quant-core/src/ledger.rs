use rusqlite::{params, Connection, Result};
use serde::{Deserialize, Serialize};

/// 实盘已平仓交易记录 (对应 trades 表的 19 列契约)
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct LiveTradeRecord {
    pub ts: String,
    pub trade_id: String,
    pub symbol: String,
    pub direction: String,
    pub alpha_name: String,
    pub entry_price: f64,
    pub exit_price: f64,
    pub entry_time: String,
    pub exit_time: String,
    pub exit_type: String,
    pub pnl: f64,
    pub pnl_pct: f64,
    pub fee_total: f64,
    pub score: f64,
    pub confidence: f64,
    pub reason: String,
    pub signal_period: String,
    pub funding_paid: f64,
    pub signal_open_price: f64,
}

impl LiveTradeRecord {
    pub fn insert(&self, conn: &Connection) -> Result<()> {
        conn.execute(
            "INSERT INTO trades (
                ts, trade_id, symbol, direction, alpha_name,
                entry_price, exit_price, entry_time, exit_time, exit_type,
                pnl, pnl_pct, fee_total, score, confidence,
                reason, signal_period, funding_paid, signal_open_price
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            params![
                self.ts,
                self.trade_id,
                self.symbol,
                self.direction,
                self.alpha_name,
                self.entry_price,
                self.exit_price,
                self.entry_time,
                self.exit_time,
                self.exit_type,
                self.pnl,
                self.pnl_pct,
                self.fee_total,
                self.score,
                self.confidence,
                self.reason,
                self.signal_period,
                self.funding_paid,
                self.signal_open_price,
            ],
        )?;
        Ok(())
    }
}

/// 净值快照记录 (对应 equity 表)
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct EquityRecord {
    pub ts: String,
    pub equity: f64,
    pub capital: f64,
    pub positions: i64,
}

impl EquityRecord {
    pub fn insert(&self, conn: &Connection) -> Result<()> {
        conn.execute(
            "INSERT OR REPLACE INTO equity (ts, equity, capital, positions) VALUES (?, ?, ?, ?)",
            params![self.ts, self.equity, self.capital, self.positions],
        )?;
        Ok(())
    }
}

/// 资产池配置记录 (对应 pool_symbols 表)
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct PoolSymbolRecord {
    pub symbol: String,
    pub config: String,
    pub updated_at: String,
}

impl PoolSymbolRecord {
    pub fn load_active_symbols(conn: &Connection) -> Result<Vec<String>> {
        let mut stmt = conn.prepare("SELECT symbol FROM pool_symbols ORDER BY symbol")?;
        let rows = stmt.query_map([], |row| row.get(0))?;
        let mut symbols = Vec::new();
        for r in rows {
            symbols.push(r?);
        }
        Ok(symbols)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_live_trade_record_roundtrip() -> Result<()> {
        let conn = Connection::open_in_memory()?;
        conn.execute(
            "CREATE TABLE trades (
                ts TEXT, trade_id TEXT, symbol TEXT,
                direction TEXT, alpha_name TEXT,
                entry_price REAL, exit_price REAL,
                entry_time TEXT, exit_time TEXT,
                exit_type TEXT, pnl REAL, pnl_pct REAL,
                fee_total REAL, score REAL, confidence REAL,
                reason TEXT, signal_period TEXT,
                funding_paid REAL DEFAULT 0,
                signal_open_price REAL DEFAULT 0
            )",
            [],
        )?;

        let rec = LiveTradeRecord {
            ts: "2026-09-16T08:00:00Z".to_string(),
            trade_id: "T_NBIS_LONG_20260916_080000".to_string(),
            symbol: "NBIS".to_string(),
            direction: "LONG".to_string(),
            alpha_name: "dual_mode_1h".to_string(),
            entry_price: 214.0,
            exit_price: 215.91,
            entry_time: "2026-09-16T08:00:00Z".to_string(),
            exit_time: "2026-09-16T09:23:00Z".to_string(),
            exit_type: "take_profit".to_string(),
            pnl: 2.74,
            pnl_pct: 0.0087,
            fee_total: 0.05,
            score: 0.85,
            confidence: 0.9,
            reason: "momentum_breakout".to_string(),
            signal_period: "2026-09-16-08".to_string(),
            funding_paid: -0.001,
            signal_open_price: 213.5,
        };

        rec.insert(&conn)?;

        let mut stmt = conn.prepare("SELECT symbol, pnl, exit_type FROM trades WHERE trade_id = ?")?;
        let (sym, pnl, exit_type): (String, f64, String) = stmt.query_row([&rec.trade_id], |row| {
            Ok((row.get(0)?, row.get(1)?, row.get(2)?))
        })?;

        assert_eq!(sym, "NBIS");
        assert_eq!(pnl, 2.74);
        assert_eq!(exit_type, "take_profit");
        Ok(())
    }
}
