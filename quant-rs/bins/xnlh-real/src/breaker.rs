use crate::config::{COOLDOWN_HOURS, CONSECUTIVE_LOSS_LIMIT, DAILY_LOSS_LIMIT, MAX_DRAWDOWN_LIMIT};
use anyhow::Result;
use chrono::{DateTime, Duration, Utc};
use rusqlite::{params, Connection};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub enum BreakerState {
    Normal,
    Tripped {
        reason: String,
        stopped_at: DateTime<Utc>,
    },
}

pub struct BreakerMonitor {
    pub state: BreakerState,
    pub peak_equity: f64,
    pub consecutive_losses: u32,
    pub day_start_equity: f64,
    pub current_day: String,
}

impl BreakerMonitor {
    pub fn load_or_init(conn: &Connection, current_equity: f64) -> Result<Self> {
        let is_stopped: i64 = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'kill_switch_stopped'",
                [],
                |r| r.get::<_, String>(0),
            )
            .ok()
            .and_then(|s| s.parse().ok())
            .unwrap_or(0);

        let stop_reason: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'kill_switch_reason'",
                [],
                |r| r.get(0),
            )
            .unwrap_or_default();

        let stopped_at: Option<DateTime<Utc>> = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'stopped_at'",
                [],
                |r| r.get::<_, String>(0),
            )
            .ok()
            .and_then(|s| DateTime::parse_from_rfc3339(&s).ok().map(|d| d.with_timezone(&Utc)));

        let peak_equity: f64 = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'peak_equity'",
                [],
                |r| r.get::<_, String>(0),
            )
            .ok()
            .and_then(|s| s.parse().ok())
            .filter(|&v: &f64| v.is_finite() && v > 0.0)
            .unwrap_or(current_equity);

        let consecutive_losses: u32 = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'consecutive_losses'",
                [],
                |r| r.get::<_, String>(0),
            )
            .ok()
            .and_then(|s| s.parse().ok())
            .unwrap_or(0);

        let now = Utc::now();
        let state = if is_stopped == 1 {
            BreakerState::Tripped {
                reason: stop_reason,
                stopped_at: stopped_at.unwrap_or(now),
            }
        } else {
            BreakerState::Normal
        };

        Ok(Self {
            state,
            peak_equity: peak_equity.max(current_equity),
            consecutive_losses,
            day_start_equity: current_equity,
            current_day: now.format("%Y-%m-%d").to_string(),
        })
    }

    pub fn check_and_update(
        &mut self,
        conn: &Connection,
        current_equity: f64,
        now: DateTime<Utc>,
    ) -> Result<bool> {
        if !current_equity.is_finite() || current_equity <= 0.0 {
            return Ok(false);
        }

        let today = now.format("%Y-%m-%d").to_string();
        if today != self.current_day {
            self.current_day = today;
            self.day_start_equity = current_equity;
        }

        if current_equity > self.peak_equity {
            self.peak_equity = current_equity;
            let _ = conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', ?)",
                params![self.peak_equity.to_string()],
            );
        }

        if let BreakerState::Tripped { stopped_at, ref reason } = self.state {
            if now - stopped_at > Duration::hours(COOLDOWN_HOURS) {
                println!("[Breaker] Cooldown expired (was tripped for: {}). Resetting to Normal.", reason);
                self.state = BreakerState::Normal;
                let _ = conn.execute("INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '0')", []);
                let _ = conn.execute("INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', '')", []);
            } else {
                return Ok(false);
            }
        }

        let dd = (self.peak_equity - current_equity) / self.peak_equity;
        if dd >= MAX_DRAWDOWN_LIMIT {
            let reason = format!("Max drawdown exceeded ({:.2}% >= {:.2}%)", dd * 100.0, MAX_DRAWDOWN_LIMIT * 100.0);
            self.trip(conn, reason, now)?;
            return Ok(false);
        }

        if self.day_start_equity > 0.0 {
            let daily_loss = (self.day_start_equity - current_equity) / self.day_start_equity;
            if daily_loss >= DAILY_LOSS_LIMIT {
                let reason = format!("Daily loss limit exceeded ({:.2}% >= {:.2}%)", daily_loss * 100.0, DAILY_LOSS_LIMIT * 100.0);
                self.trip(conn, reason, now)?;
                return Ok(false);
            }
        }

        if self.consecutive_losses >= CONSECUTIVE_LOSS_LIMIT {
            let reason = format!("Consecutive loss limit reached ({} >= {})", self.consecutive_losses, CONSECUTIVE_LOSS_LIMIT);
            self.trip(conn, reason, now)?;
            return Ok(false);
        }

        Ok(true)
    }

    pub fn trip(&mut self, conn: &Connection, reason: String, now: DateTime<Utc>) -> Result<()> {
        println!("[Breaker] TRIPPED! Reason: {}", reason);
        self.state = BreakerState::Tripped {
            reason: reason.clone(),
            stopped_at: now,
        };
        let _ = conn.execute("INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '1')", []);
        let _ = conn.execute("INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', ?)", params![reason]);
        let _ = conn.execute("INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('stopped_at', ?)", params![now.to_rfc3339()]);
        Ok(())
    }

    pub fn record_trade_result(&mut self, conn: &Connection, pnl: f64) -> Result<()> {
        if pnl < 0.0 {
            self.consecutive_losses += 1;
        } else {
            self.consecutive_losses = 0;
        }
        let _ = conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('consecutive_losses', ?)",
            params![self.consecutive_losses.to_string()],
        );
        Ok(())
    }
}
