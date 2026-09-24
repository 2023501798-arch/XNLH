use crate::alert::TelegramAlert;
use crate::config::{CONSECUTIVE_LOSS_LIMIT, COOLDOWN_HOURS, DAILY_LOSS_LIMIT, MAX_DRAWDOWN_LIMIT};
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
    /// 熔断触发时的 Telegram 告警通道 (P0 修复: 静默停摆不可接受)
    pub alert: Option<TelegramAlert>,
}

impl BreakerMonitor {
    pub fn load_or_init(
        conn: &Connection,
        current_equity: f64,
        alert: Option<TelegramAlert>,
    ) -> Result<Self> {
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
            .and_then(|s| {
                DateTime::parse_from_rfc3339(&s)
                    .ok()
                    .map(|d| d.with_timezone(&Utc))
            });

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

        // P1 修复 (日损线重启洗白): 当日起始净值持久化恢复。
        // 旧实现重启即以现值重算 day_start_equity — 上午亏 4% 后重启, 当日 5% 限额形同虚设。
        let today = now.format("%Y-%m-%d").to_string();
        let saved_anchor_day: Option<String> = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'daily_anchor_day'",
                [],
                |r| r.get(0),
            )
            .ok();
        let saved_day_start: Option<f64> = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'day_start_equity'",
                [],
                |r| r.get::<_, String>(0),
            )
            .ok()
            .and_then(|s| s.parse().ok())
            .filter(|v: &f64| v.is_finite() && *v > 0.0);
        let same_day = saved_anchor_day.as_deref() == Some(today.as_str());
        let day_start_equity = if same_day {
            saved_day_start.unwrap_or(current_equity)
        } else {
            current_equity
        };
        if !same_day || saved_day_start.is_none() {
            let _ = conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('day_start_equity', ?)",
                params![day_start_equity.to_string()],
            );
            let _ = conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('daily_anchor_day', ?)",
                params![today],
            );
        }

        Ok(Self {
            state,
            peak_equity: peak_equity.max(current_equity),
            consecutive_losses,
            day_start_equity,
            current_day: today,
            alert,
        })
    }

    /// 未注资时代重置 —— 对齐 Python `drawdown_monitor.py:170 apply_fresh_start`。
    ///
    /// **账户清零 → 重入金**的时代边界。旧资金时代的 `peak_equity` 若跨清零残留,
    /// 会造成两类"信号出现但永不下单":
    ///   a) 零权益周期: `drawdown = peak/peak = 100% > 10%` → 当场熔断;
    ///   b) 重入金后: 新资金 < 旧峰值×90% → 每周期秒触发熔断 (冷却一过即复发)。
    ///
    /// 权益为 0 时无仓可护, 重置 peak/连亏/闩锁**不放松任何在险约束**。
    /// 返回 true 表示确实做了重置。
    pub fn apply_fresh_start(&mut self, conn: &Connection, reason: &str) -> Result<bool> {
        // 已是干净状态则不做无谓写 (对齐 Python 的提前返回)
        if self.peak_equity <= 0.0
            && self.consecutive_losses == 0
            && self.state == BreakerState::Normal
        {
            return Ok(false);
        }

        eprintln!(
            "[Breaker] FRESH-START reset ({}): peak {:.2}->0, consecutive_losses {}->0, kill_switch ->Normal",
            reason, self.peak_equity, self.consecutive_losses
        );

        self.peak_equity = 0.0;
        self.consecutive_losses = 0;
        self.state = BreakerState::Normal;

        // peak 写 0 而非删除: load_or_init 的 filter(v > 0.0) 会跳过它,
        // 于是重入金后 peak 从新权益重新起算
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', '0')",
            [],
        )?;
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('consecutive_losses', '0')",
            [],
        )?;
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '0')",
            [],
        )?;
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', '')",
            [],
        )?;
        conn.execute("DELETE FROM shadow_state WHERE key = 'stopped_at'", [])?;

        Ok(true)
    }

    pub fn check_and_update(
        &mut self,
        conn: &Connection,
        current_equity: f64,
        now: DateTime<Utc>,
    ) -> Result<bool> {
        if !current_equity.is_finite() || current_equity <= 0.0 {
            // 权益归零 = 清零/重入金时代边界, 必须先做时代重置再谈回撤 ——
            // 否则旧时代 peak 会把零权益算成 -100% 回撤误挂熔断, 入金后继续拦开仓。
            self.apply_fresh_start(conn, "equity<=0 observed in cycle")?;
            return Ok(false);
        }

        let today = now.format("%Y-%m-%d").to_string();
        if today != self.current_day {
            self.current_day = today.clone();
            self.day_start_equity = current_equity;
            // 新交易日锚点持久化 (重启不洗白)
            let _ = conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('day_start_equity', ?)",
                params![self.day_start_equity.to_string()],
            );
            let _ = conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('daily_anchor_day', ?)",
                params![today],
            );
        }

        if current_equity > self.peak_equity {
            self.peak_equity = current_equity;
            let _ = conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', ?)",
                params![self.peak_equity.to_string()],
            );
        }

        if let BreakerState::Tripped {
            stopped_at,
            ref reason,
        } = self.state
        {
            if now - stopped_at > Duration::hours(COOLDOWN_HOURS) {
                println!(
                    "[Breaker] Cooldown expired (was tripped for: {}). Resetting to Normal.",
                    reason
                );
                self.state = BreakerState::Normal;
                // P0 修复 (冷却死锁): 冷却到期 = 全量重置。旧实现不清零 consecutive_losses,
                // 冷却一过立即被下方连亏检查重新 trip (stopped_at 刷新, 冷却重计) → 无限循环;
                // 若触发时无持仓, 无盈利交易可解锁 → 引擎永久停摆且静默。
                self.consecutive_losses = 0;
                let _ = conn.execute(
                    "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '0')",
                    [],
                );
                let _ = conn.execute(
                    "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', '')",
                    [],
                );
                let _ = conn.execute(
                    "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('consecutive_losses', '0')",
                    [],
                );
            } else {
                return Ok(false);
            }
        }

        let dd = (self.peak_equity - current_equity) / self.peak_equity;
        if dd >= MAX_DRAWDOWN_LIMIT {
            let reason = format!(
                "Max drawdown exceeded ({:.2}% >= {:.2}%)",
                dd * 100.0,
                MAX_DRAWDOWN_LIMIT * 100.0
            );
            self.trip(conn, reason, now)?;
            return Ok(false);
        }

        if self.day_start_equity > 0.0 {
            let daily_loss = (self.day_start_equity - current_equity) / self.day_start_equity;
            if daily_loss >= DAILY_LOSS_LIMIT {
                let reason = format!(
                    "Daily loss limit exceeded ({:.2}% >= {:.2}%)",
                    daily_loss * 100.0,
                    DAILY_LOSS_LIMIT * 100.0
                );
                self.trip(conn, reason, now)?;
                return Ok(false);
            }
        }

        if self.consecutive_losses >= CONSECUTIVE_LOSS_LIMIT {
            let reason = format!(
                "Consecutive loss limit reached ({} >= {})",
                self.consecutive_losses, CONSECUTIVE_LOSS_LIMIT
            );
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
        let _ = conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '1')",
            [],
        );
        let _ = conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', ?)",
            params![reason],
        );
        let _ = conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('stopped_at', ?)",
            params![now.to_rfc3339()],
        );

        // P0 修复 (静默停摆): 熔断必须推送 Telegram — 收不到这条消息本身就是告警
        if let Some(alert) = self.alert.clone() {
            let msg = format!(
                "🛑 <b>风控熔断触发</b>\n原因: {}\n处置: 停止开新仓（存量持仓照常按规则出场）\n时间: {} UTC\n冷却 {}h 后自动恢复",
                reason,
                now.format("%Y-%m-%d %H:%M:%S"),
                COOLDOWN_HOURS
            );
            if tokio::runtime::Handle::try_current().is_ok() {
                tokio::spawn(async move {
                    alert.send(&msg).await;
                });
            }
        }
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

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::TimeZone;

    fn mkconn() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
            .unwrap();
        conn
    }

    #[test]
    fn test_fresh_start_clears_stale_peak_and_latch() {
        // P0 对齐 Python drawdown_monitor.py:170:
        // 账户清零→重入金 若不清旧时代 peak, 新资金 < 旧峰值×90% →
        // 每周期秒触发熔断, 冷却一过即复发 → "信号出现但永不下单"。
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 100.0, None).unwrap();
        m.peak_equity = 790.0;
        m.consecutive_losses = 3;
        m.state = BreakerState::Tripped {
            reason: "Max drawdown exceeded".to_string(),
            stopped_at: Utc::now(),
        };

        let did = m.apply_fresh_start(&conn, "unfunded at startup").unwrap();
        assert!(did, "有残留状态时应执行重置");
        assert_eq!(m.peak_equity, 0.0);
        assert_eq!(m.consecutive_losses, 0);
        assert_eq!(m.state, BreakerState::Normal);

        // 持久化生效: 重新加载后 peak 从新权益起算 (旧 790 不再残留)
        let m2 = BreakerMonitor::load_or_init(&conn, 500.0, None).unwrap();
        assert_eq!(m2.peak_equity, 500.0, "重入金后 peak 应等于新权益");
        assert_eq!(m2.state, BreakerState::Normal, "熔断闩锁应已清除");
    }

    #[test]
    fn test_fresh_start_noop_when_already_clean() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 100.0, None).unwrap();
        m.peak_equity = 0.0;
        m.consecutive_losses = 0;
        m.state = BreakerState::Normal;
        assert!(
            !m.apply_fresh_start(&conn, "test").unwrap(),
            "已是干净状态不应重复写"
        );
    }

    #[test]
    fn test_consecutive_loss_cooldown_resets_counter() {
        // P0 回归 (冷却死锁): 冷却到期必须同时清零连亏计数。
        // 旧行为: 到期 → Normal → 立即被连亏检查重新 trip → 无限循环/永久停摆。
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 100.0, None).unwrap();
        m.consecutive_losses = 6;
        let stopped_at = Utc::now() - Duration::hours(COOLDOWN_HOURS + 1);
        m.state = BreakerState::Tripped {
            reason: "Consecutive loss limit reached (6 >= 6)".to_string(),
            stopped_at,
        };
        let now = Utc::now();
        let allowed = m.check_and_update(&conn, 100.0, now).unwrap();
        assert!(allowed, "冷却到期 + 连亏清零 → 必须恢复正常");
        assert_eq!(m.consecutive_losses, 0, "连亏计数必须随冷却一起清零");
        // 持久化同步清零
        let saved: i64 = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'consecutive_losses'",
                [],
                |r| r.get::<_, String>(0),
            )
            .unwrap()
            .parse()
            .unwrap();
        assert_eq!(saved, 0);
    }

    #[test]
    fn test_cooldown_not_expired_stays_tripped() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 100.0, None).unwrap();
        m.state = BreakerState::Tripped {
            reason: "test".to_string(),
            stopped_at: Utc::now() - Duration::hours(1), // 冷却 12h 未到
        };
        assert!(!m.check_and_update(&conn, 100.0, Utc::now()).unwrap());
    }

    #[test]
    fn test_daily_anchor_survives_restart() {
        // P1 回归 (重启洗白): 当日已亏 4% 后重启, day_start_equity 必须恢复旧锚点
        let conn = mkconn();
        let now = Utc::now();
        let today = now.format("%Y-%m-%d").to_string();
        conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES ('daily_anchor_day', ?)",
            params![today],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES ('day_start_equity', '100.0')",
            [],
        )
        .unwrap();
        // 重启时净值已跌到 96 (当日 -4%)
        let m = BreakerMonitor::load_or_init(&conn, 96.0, None).unwrap();
        assert!(
            (m.day_start_equity - 100.0).abs() < 1e-9,
            "锚点必须取持久化值 100, 而非现值 96"
        );
        // 当日剩余限额 = 5% of 100 = 95; 再跌到 94.9 应触发日损熔断
        let mut m = m;
        assert!(
            !m.check_and_update(&conn, 94.9, now).unwrap(),
            "-5.1% vs 当日锚点应触发日损线"
        );
    }

    #[test]
    fn test_daily_anchor_rolls_over_new_day() {
        let conn = mkconn();
        // 昨天的锚点 + 昨天日期 → 今天重启应锚定现值
        let yesterday = (Utc::now() - Duration::days(1))
            .format("%Y-%m-%d")
            .to_string();
        conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES ('daily_anchor_day', ?)",
            params![yesterday],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES ('day_start_equity', '50.0')",
            [],
        )
        .unwrap();
        let m = BreakerMonitor::load_or_init(&conn, 90.0, None).unwrap();
        assert!(
            (m.day_start_equity - 90.0).abs() < 1e-9,
            "新交易日必须重新锚定现值"
        );
    }

    #[test]
    fn test_consecutive_trip_and_persistence() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 100.0, None).unwrap();
        for _ in 0..6 {
            m.record_trade_result(&conn, -1.0).unwrap();
        }
        assert!(
            !m.check_and_update(&conn, 100.0, Utc::now()).unwrap(),
            "6 连亏必须 trip"
        );
        let stopped: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'kill_switch_stopped'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(stopped, "1");
        // 盈利交易清零计数
        m.record_trade_result(&conn, 5.0).unwrap();
        assert_eq!(m.consecutive_losses, 0);
    }

    #[test]
    fn test_mdd_trip_uses_persisted_peak() {
        let conn = mkconn();
        conn.execute(
            "INSERT INTO shadow_state (key, value) VALUES ('peak_equity', '120.0')",
            [],
        )
        .unwrap();
        // 重启后净值 107.9: 回撤 (120-107.9)/120 = 10.08% ≥ 10% → trip
        let mut m = BreakerMonitor::load_or_init(&conn, 107.9, None).unwrap();
        let now = Utc.with_ymd_and_hms(2026, 9, 17, 12, 0, 0).unwrap();
        assert!(!m.check_and_update(&conn, 107.9, now).unwrap());
    }
}
