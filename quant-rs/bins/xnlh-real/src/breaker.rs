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
    /// 连续观测到「可信的」非正权益的周期数 — FRESH-START 时代重置的确认窗口。
    ///
    /// 单周期零权益**不足以**证明账户真的清零: 取数异常 (主 DEX 字段解析失败、
    /// 现货查询被 HTTP 429 打挂) 会静默产出 `account_value == 0.0` 并作为 Ok 返回,
    /// 而重置会清掉 peak_equity/连亏/熔断闩锁 —— 一次抖动即可永久改写风控基准。
    /// 见 `ZERO_EQUITY_CONFIRM_CYCLES`。
    pub zero_equity_cycles: u32,
    /// 熔断触发时的 Telegram 告警通道 (P0 修复: 静默停摆不可接受)
    pub alert: Option<TelegramAlert>,
}

/// 连续多少个「可信的」非正权益周期才允许执行 FRESH-START 时代重置。
///
/// 真实清仓 (账户清零 → 重入金) 是持久状态, 连续周期必然满足; 瞬时取数异常
/// 通常只影响 1-2 个周期。取 3 是因为主循环权益落库节流为 30 秒
/// (`main.rs`: `need_record_equity`), 3 个周期 ≈ 90 秒 —— 足以覆盖单次
/// HTTP 429 的三次退避重试 (200/600/1500ms) 加缓存失效窗口, 又不会让真实
/// 清仓后的恢复等太久。
pub const ZERO_EQUITY_CONFIRM_CYCLES: u32 = 3;

impl BreakerMonitor {
    /// 从 `shadow_state` 恢复风控基准; 无持久化值时以 `current_equity` 起算。
    ///
    /// `equity_trusted=false` 表示启动时这次权益取数不可信 (主 DEX 字段解析失败 /
    /// 现货 USDC 查询失败或字段非法)。此时**绝不**用该值初始化 peak/日损锚点,
    /// 也不写 `daily_anchor_day`/`day_start_equity`:
    ///   1. 不可信零值会把 `day_start_equity=0` 落库, 而日损检查只在锚点 >0 时执行
    ///      → 当日 5% 日损闸门静默失效;
    ///   2. 不可信正值 (漏掉 HIP-3 DEX 保证金与浮亏的半口径值) 会污染峰值与日损基准。
    ///
    /// 保守策略: 保留既有持久化基准; 若两者都无, 则留 0 让后续 `check_and_update`
    /// 持续 fail-closed 禁止开仓, 直到取数恢复。
    pub fn load_or_init(
        conn: &Connection,
        current_equity: f64,
        equity_trusted: bool,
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
            // 取数不可信时**不回退到 current_equity**: 那会把半口径值/静默 0.0
            // 固化成基线。留 0.0, 由后续可信周期在 check_and_update 中建立。
            .unwrap_or(if equity_trusted { current_equity } else { 0.0 });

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
        // 取数不可信时不建立也不覆写日损锚点, 且不推进 `daily_anchor_day` ——
        // 否则 UTC 换日后首次启动遇到不可信零值会把 `day_start_equity=0` 落库,
        // 而日损检查 `if self.day_start_equity > 0.0` 会跳过 → 当日 5% 日损闸门
        // 静失效 (reviewer 2026-09-30 指出)。保持旧锚点, 等首个可信周期重算。
        let day_start_equity = if equity_trusted {
            if same_day {
                saved_day_start.unwrap_or(current_equity)
            } else {
                current_equity
            }
        } else {
            saved_day_start.unwrap_or(0.0)
        };
        if equity_trusted && (!same_day || saved_day_start.is_none()) {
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
            // 不可信权益不得抬升 peak (半口径值会低估回撤, 静默 0.0 会被
            // `.max()` 无视但语义上仍是污染); 只有可信值参与。
            peak_equity: if equity_trusted {
                peak_equity.max(current_equity)
            } else {
                peak_equity
            },
            consecutive_losses,
            day_start_equity,
            current_day: today,
            // 不持久化: 重启即从 0 开始重新确认。真实清仓会持续多个周期,
            // 不会因重启丢失判定; 瞬时抖动则本就不该跨重启累计。
            zero_equity_cycles: 0,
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
    ///
    /// ⚠ 调用方必须先确认权益为 0 是**真实的**(`equity_trusted`)且已持续
    /// `ZERO_EQUITY_CONFIRM_CYCLES` 个周期。直接对单个不可信的零值调用会把
    /// 一次取数抖动升级为永久性风控基准改写, 见 `check_and_update`。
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
        self.zero_equity_cycles = 0;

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

    /// 单周期风控更新。`equity_trusted=false` 表示这次权益取数本身不可信
    /// (主 DEX 字段解析失败 / 现货查询被 429 打挂), 此时 `current_equity`
    /// 可能是静默产出的 0.0, 也可能是退化到主 DEX 的部分口径值 ——
    /// **两者都不得用于风险放行**。
    ///
    /// 返回 false = 禁止开仓 (对不可信权益一律 fail-closed)。
    pub fn check_and_update(
        &mut self,
        conn: &Connection,
        current_equity: f64,
        now: DateTime<Utc>,
        equity_trusted: bool,
    ) -> Result<bool> {
        // 闸门① (取数证据): 不可信权益既不放行开仓, 也不参与任何风控判定 ——
        // 包括回撤/日损计算与归零判定。正值但不可信 (现货查询失败、退回主 DEX
        // 部分口径) 时若照常计算, 会漏掉 HIP-3 DEX 的保证金与浮亏, 风控判据
        // 建立在低估的权益上; 这类周期一律拦下开仓, 等取数恢复。
        if !equity_trusted {
            self.zero_equity_cycles = 0;
            eprintln!(
                "[Breaker] Equity {:.2} not trusted (取数降级) — fail-closed: 禁止开仓, \
                 不做回撤/归零判定, 保持既有风控基准",
                current_equity
            );
            return Ok(false);
        }

        if !current_equity.is_finite() || current_equity <= 0.0 {
            // 权益归零 = 清零/重入金时代边界, 必须先做时代重置再谈回撤 ——
            // 否则旧时代 peak 会把零权益算成 -100% 回撤误挂熔断, 入金后继续拦开仓。
            //
            // 闸门② (共识): 零权益必须连续 `ZERO_EQUITY_CONFIRM_CYCLES` 个周期才重置。
            // 取数异常即便偶发产出可信零值 (主 DEX 与现货都成功返回但内容为空),
            // 也很难连续命中; 真实清仓则是持久状态。
            self.zero_equity_cycles = self.zero_equity_cycles.saturating_add(1);
            if self.zero_equity_cycles < ZERO_EQUITY_CONFIRM_CYCLES {
                eprintln!(
                    "[Breaker] Trusted zero/negative equity {:.2} ({}/{}) — 待连续确认后再做时代重置",
                    current_equity,
                    self.zero_equity_cycles,
                    ZERO_EQUITY_CONFIRM_CYCLES
                );
                return Ok(false);
            }
            self.apply_fresh_start(conn, "equity<=0 observed in cycle")?;
            return Ok(false);
        }

        // 正常权益: 归零确认窗口复位
        self.zero_equity_cycles = 0;

        let today = now.format("%Y-%m-%d").to_string();
        if today != self.current_day {
            // 新交易日锚点: 默认以本期权益起算; 但若 min(旧锚点, 现权益) 更小则取更小者 ——
            // 防止跨日前一次取数抖动把锚点抬高从而放大当日亏损余额。
            self.current_day = today.clone();
            self.day_start_equity = if self.day_start_equity > 0.0 {
                self.day_start_equity.min(current_equity)
            } else {
                current_equity
            };
            // 新交易日锚点持久化 (重启不洗白)
            let _ = conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('day_start_equity', ?)",
                params![self.day_start_equity.to_string()],
            );
            let _ = conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('daily_anchor_day', ?)",
                params![today],
            );
        } else if self.day_start_equity <= 0.0 {
            // 启动时取数不可信导致锚点为 0 (reviewer 2026-09-30 指出的路径):
            // 首个可信周期立即补建锚点, 避免日损闸门在当天持续失效。
            self.day_start_equity = current_equity;
            let _ = conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('day_start_equity', ?)",
                params![self.day_start_equity.to_string()],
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
        let mut m = BreakerMonitor::load_or_init(&conn, 100.0, true, None).unwrap();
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
        let m2 = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        assert_eq!(m2.peak_equity, 500.0, "重入金后 peak 应等于新权益");
        assert_eq!(m2.state, BreakerState::Normal, "熔断闩锁应已清除");
    }

    #[test]
    fn test_fresh_start_noop_when_already_clean() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 100.0, true, None).unwrap();
        m.peak_equity = 0.0;
        m.consecutive_losses = 0;
        m.state = BreakerState::Normal;
        assert!(
            !m.apply_fresh_start(&conn, "test").unwrap(),
            "已是干净状态不应重复写"
        );
    }

    /// 2026-09-29 云端实证回归: 瞬时权益归零不得改写风控基准。
    ///
    /// 事故形态: 生产端一次 `Equity: $0` (紧邻 HTTP 429) 驱动 FRESH-START reset,
    /// `peak_equity` 由 805.65 → 0, 而 `load_or_init` 的 `filter(v > 0.0)` 会跳过
    /// 0 值 → 峰值基准永久改写为新权益 785.76。同一次抖动还清了熔断闩锁。
    #[test]
    fn test_untrusted_zero_equity_does_not_reset_risk_baseline() {
        let conn = mkconn();
        // load_or_init 只读不写 peak_equity, 先播种以便验证持久层未被污染
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', '805.65')",
            [],
        )
        .unwrap();
        let mut m = BreakerMonitor::load_or_init(&conn, 805.65, true, None).unwrap();
        m.peak_equity = 805.65;
        m.consecutive_losses = 2;

        // 不可信零权益: 连续多周期都不得重置 (闸门 ①: 取数证据)
        for _ in 0..(ZERO_EQUITY_CONFIRM_CYCLES + 2) {
            let allowed = m.check_and_update(&conn, 0.0, Utc::now(), false).unwrap();
            assert!(!allowed, "不可信零权益应禁止开仓");
        }
        assert_eq!(
            m.peak_equity, 805.65,
            "不可信零权益不得清 peak_equity (风控基准必须保持)"
        );
        assert_eq!(m.consecutive_losses, 2, "不可信零权益不得清连亏计数");
        assert_eq!(m.zero_equity_cycles, 0, "不可信零值不应累计确认窗口");

        // 持久化层同样未被污染
        let persisted: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'peak_equity'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_ne!(persisted, "0", "shadow_state.peak_equity 不得被写成 0");
    }

    /// 闸门 ②: 可信零权益须连续 `ZERO_EQUITY_CONFIRM_CYCLES` 个周期才重置。
    #[test]
    fn test_trusted_zero_equity_requires_confirmation_window() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 805.65, true, None).unwrap();
        m.peak_equity = 805.65;

        // 前 N-1 个周期: 只累计, 不动基准
        for i in 1..ZERO_EQUITY_CONFIRM_CYCLES {
            let allowed = m.check_and_update(&conn, 0.0, Utc::now(), true).unwrap();
            assert!(!allowed);
            assert_eq!(m.zero_equity_cycles, i);
            assert_eq!(m.peak_equity, 805.65, "确认窗口未满不得清 peak");
        }

        // 第 N 个周期: 执行重置
        let allowed = m.check_and_update(&conn, 0.0, Utc::now(), true).unwrap();
        assert!(!allowed, "即便重置也仍应禁止开仓");
        assert_eq!(m.peak_equity, 0.0, "确认窗口满后应执行时代重置");
        assert_eq!(m.zero_equity_cycles, 0, "重置后确认窗口应复位");
    }

    /// 单周期可信零权益之后紧跟正常权益: 确认窗口必须复位, 不得跨抖动累积。
    #[test]
    fn test_zero_equity_window_resets_on_recovery() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 805.65, true, None).unwrap();
        m.peak_equity = 805.65;

        // 取数抖动两次 (可信零值) 后恢复正常
        for _ in 0..2 {
            m.check_and_update(&conn, 0.0, Utc::now(), true).unwrap();
        }
        assert_eq!(m.peak_equity, 805.65, "抖动未满窗口不得重置");
        assert_eq!(m.zero_equity_cycles, 2);

        // 权益恢复到 810 (高于既有 peak): 确认窗口复位, peak 按单调律抬升
        m.check_and_update(&conn, 810.0, Utc::now(), true).unwrap();
        assert_eq!(m.zero_equity_cycles, 0, "恢复正常权益应复位确认窗口");
        assert_eq!(m.peak_equity, 810.0, "正常权益应抬升 peak");

        // 之后再来一次单周期零值, 不该直接触发重置
        m.check_and_update(&conn, 0.0, Utc::now(), true).unwrap();
        assert_eq!(m.zero_equity_cycles, 1);
        assert_eq!(m.peak_equity, 810.0, "窗口已复位, 单周期零值不得重置");
    }

    /// 审查补充 (2026-09-30): 正值但不可信也必须 fail-closed。
    ///
    /// 场景: 现货 USDC 查询被 429 打挂 → `equity_trusted=false`, 但主 DEX
    /// `account_value` 解析出正值 → `account_val` 退回主 DEX 值。旧实现只在
    /// `equity <= 0` 分支检查可信标记, 于是这个"半口径"正值会照常参与回撤/日损
    /// 计算并返回 `true` 放行开仓 —— 风控判据建立在低估的权益上 (漏掉 HIP-3
    /// DEX 的保证金与浮亏), 与"不可信权益不得用于风险放行"矛盾。
    #[test]
    fn test_positive_but_untrusted_equity_fails_closed() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        m.peak_equity = 500.0;

        // 正值但不可信: 禁止开仓
        let allowed = m.check_and_update(&conn, 480.0, Utc::now(), false).unwrap();
        assert!(!allowed, "正值但不可信必须 fail-closed 禁止开仓");

        // 风控基准不得被半口径值改写 (peak 仍是 500, 未被 480 拉低或用 480 更新)
        assert_eq!(m.peak_equity, 500.0, "不可信权益不得改写 peak_equity");

        // 恢复可信且正常 → 立即放行
        let allowed = m.check_and_update(&conn, 480.0, Utc::now(), true).unwrap();
        assert!(allowed, "取数恢复后应正常放行");
    }

    /// 审查补充 (2026-09-30): 合法零余额必须可信, 否则真实清仓永远无法重置。
    ///
    /// 场景: 账户真的提光 → 主 DEX `account_value` 为 "0", 现货查询成功但
    /// USDC 条目缺失或 total==0。若把"未找到正数 USDC"当作查询失败, 则
    /// `equity_trusted=false`, 该权益永远进不了归零确认窗口 —— 旧时代 peak 与
    /// 熔断闩锁永久残留, 入金后新资金 < 旧峰值×90% 会被秒熔断。
    #[test]
    fn test_legal_zero_balance_is_trusted_and_can_reset() {
        let conn = mkconn();
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', '805.65')",
            [],
        )
        .unwrap();
        let mut m = BreakerMonitor::load_or_init(&conn, 0.0, true, None).unwrap();
        m.peak_equity = 805.65;

        // 合法零余额: 可信 → 连续 N 周期后必须完成时代重置
        for _ in 0..ZERO_EQUITY_CONFIRM_CYCLES {
            m.check_and_update(&conn, 0.0, Utc::now(), true).unwrap();
        }
        assert_eq!(
            m.peak_equity, 0.0,
            "可信零余额满窗口后必须重置 (否则真实清仓后无法恢复)"
        );
        let persisted: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'peak_equity'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(persisted, "0", "重置后 peak_equity 必须持久化为 0");
    }

    /// 审查补充 (2026-09-30 P1-2): 启动时不可信权益不得初始化风控基准。
    ///
    /// 场景: UTC 换日后首次启动, 取数降级 → `equity_trusted=false`。旧实现把
    /// `current_equity` (可能是静默 0.0 或半口径正值) 直接用于建立日损锚点并
    /// 落库 `daily_anchor_day`。若该值为 0, 日损检查 `if day_start_equity > 0.0`
    /// 恒假 → 当日 5% 日损闸门静默失效。
    #[test]
    fn test_untrusted_startup_does_not_seed_risk_baseline() {
        let conn = mkconn();
        // 不可信零权益启动
        let m = BreakerMonitor::load_or_init(&conn, 0.0, false, None).unwrap();

        assert_eq!(m.peak_equity, 0.0, "不可信零值不得成为峰值基准");
        assert_eq!(
            m.day_start_equity, 0.0,
            "不可信零值不得成为日损锚点 (否则日损闸门恒假失效)"
        );

        // 关键: 不得落库 daily_anchor_day —— 否则跨日重启后"今天"的锚点被冻结成 0
        let anchor_day: Option<String> = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'daily_anchor_day'",
                [],
                |r| r.get(0),
            )
            .ok();
        assert_eq!(
            anchor_day, None,
            "不可信权益不得推进 daily_anchor_day (否则当日日损闸门失效)"
        );
        let day_start: Option<String> = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'day_start_equity'",
                [],
                |r| r.get(0),
            )
            .ok();
        assert_eq!(day_start, None, "不可信权益不得写 day_start_equity");
    }

    /// 审查补充 (2026-09-30 P1-2): 启动不可信后, 首个可信周期必须补建锚点。
    ///
    /// 否则 `day_start_equity` 停在 0, 当天日损闸门一直失效 (负值路径已被上面
    /// 的测试钉住, 这里验证恢复路径)。
    #[test]
    fn test_trusted_cycle_rebuilds_anchor_after_untrusted_startup() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 0.0, false, None).unwrap();

        // 首个可信周期: 以当期权益补建日损锚点
        let allowed = m.check_and_update(&conn, 500.0, Utc::now(), true).unwrap();
        assert!(allowed, "取数恢复且权益正常应放行");
        assert_eq!(m.day_start_equity, 500.0, "可信周期必须补建日损锚点");
        assert_eq!(m.peak_equity, 500.0, "可信周期必须建立峰值基准");

        let persisted: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'day_start_equity'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(persisted, "500", "补建的日损锚点必须持久化");
    }

    /// 审查补充 (2026-09-30 P1-1): 正权益 + 现货无 USDC 余额的组合。
    ///
    /// 现货口径确认为 0 (响应无 USDC 条目 = 账户没钱) 时, 必须把权益定为 0 而
    /// 不是保留主 DEX 的正值 —— 否则断路器把主 DEX 部分权益当完整权益, 既低估
    /// 持仓风险又让真实清仓看起来还有钱。
    #[test]
    fn test_spot_zero_with_positive_main_dex_is_legal_zero() {
        // 该场景的取值逻辑在 hl-client 内, 此处验证 breaker 对"权益=0 且可信"
        // 的处理: 必须能走完确认窗口并重置, 而不是卡在不可信分支。
        let conn = mkconn();
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', '805.65')",
            [],
        )
        .unwrap();
        let mut m = BreakerMonitor::load_or_init(&conn, 0.0, true, None).unwrap();
        m.peak_equity = 805.65;
        m.day_start_equity = 805.65;

        // 现货零 + 可信 → 确认窗口推进 (不是不可信分支的立即返回)
        m.check_and_update(&conn, 0.0, Utc::now(), true).unwrap();
        assert_eq!(m.zero_equity_cycles, 1, "可信零值必须计入确认窗口");
    }

    #[test]
    fn test_consecutive_loss_cooldown_resets_counter() {
        // P0 回归 (冷却死锁): 冷却到期必须同时清零连亏计数。
        // 旧行为: 到期 → Normal → 立即被连亏检查重新 trip → 无限循环/永久停摆。
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 100.0, true, None).unwrap();
        m.consecutive_losses = 6;
        let stopped_at = Utc::now() - Duration::hours(COOLDOWN_HOURS + 1);
        m.state = BreakerState::Tripped {
            reason: "Consecutive loss limit reached (6 >= 6)".to_string(),
            stopped_at,
        };
        let now = Utc::now();
        let allowed = m.check_and_update(&conn, 100.0, now, true).unwrap();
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
        let mut m = BreakerMonitor::load_or_init(&conn, 100.0, true, None).unwrap();
        m.state = BreakerState::Tripped {
            reason: "test".to_string(),
            stopped_at: Utc::now() - Duration::hours(1), // 冷却 12h 未到
        };
        assert!(!m.check_and_update(&conn, 100.0, Utc::now(), true).unwrap());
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
        let m = BreakerMonitor::load_or_init(&conn, 96.0, true, None).unwrap();
        assert!(
            (m.day_start_equity - 100.0).abs() < 1e-9,
            "锚点必须取持久化值 100, 而非现值 96"
        );
        // 当日剩余限额 = 5% of 100 = 95; 再跌到 94.9 应触发日损熔断
        let mut m = m;
        assert!(
            !m.check_and_update(&conn, 94.9, now, true).unwrap(),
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
        let m = BreakerMonitor::load_or_init(&conn, 90.0, true, None).unwrap();
        assert!(
            (m.day_start_equity - 90.0).abs() < 1e-9,
            "新交易日必须重新锚定现值"
        );
    }

    #[test]
    fn test_consecutive_trip_and_persistence() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 100.0, true, None).unwrap();
        for _ in 0..6 {
            m.record_trade_result(&conn, -1.0).unwrap();
        }
        assert!(
            !m.check_and_update(&conn, 100.0, Utc::now(), true).unwrap(),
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
        let mut m = BreakerMonitor::load_or_init(&conn, 107.9, true, None).unwrap();
        let now = Utc.with_ymd_and_hms(2026, 9, 17, 12, 0, 0).unwrap();
        assert!(!m.check_and_update(&conn, 107.9, now, true).unwrap());
    }
}
