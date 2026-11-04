use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};

pub mod market_clock;
pub mod stop_notice;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Bar {
    pub symbol: String,
    pub timestamp: DateTime<Utc>,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume: f64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum Direction {
    Long = 1,
    Flat = 0,
    Short = -1,
}

impl From<i32> for Direction {
    fn from(val: i32) -> Self {
        match val {
            1 => Direction::Long,
            -1 => Direction::Short,
            _ => Direction::Flat,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Trade {
    pub symbol: String,
    pub direction: i32,
    pub entry_time: DateTime<Utc>,
    pub exit_time: DateTime<Utc>,
    pub entry_price: f64,
    pub exit_price: f64,
    pub gross_pnl_pct: f64,
    pub net_pnl_pct: f64,
    pub exit_reason: String,
    pub bars_held: usize,
    pub fee_paid: f64,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct BacktestStats {
    pub total_trades: usize,
    pub win_trades: usize,
    pub loss_trades: usize,
    pub win_rate: f64,
    pub profit_factor: f64,
    pub total_return_pct: f64,
    pub max_drawdown_pct: f64,
    pub sharpe_ratio: f64,
}

pub mod ledger;
pub mod types;
pub use ledger::*;
pub use types::*;
