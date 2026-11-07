use crate::alert::TelegramAlert;
use crate::config::{CONSECUTIVE_LOSS_LIMIT, COOLDOWN_HOURS, DAILY_LOSS_LIMIT, MAX_DRAWDOWN_LIMIT};
use crate::tslog::{ts_eprintln, ts_println};
use anyhow::Result;
use chrono::{DateTime, Duration, Utc};
use rusqlite::{params, Connection, OptionalExtension};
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
    /// Unknown persisted risk blocks entries, never engine startup/protection.
    pub recovery_error: Option<String>,
    /// No generic mirror may overtake an unjournaled execution decision.
    pub execution_journal_pending: bool,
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
    /// When the current run of trusted zeros began.
    pub zero_equity_since: Option<DateTime<Utc>>,
    /// 熔断触发时的 Telegram 告警通道 (P0 修复: 静默停摆不可接受)
    pub alert: Option<TelegramAlert>,
    /// 有待持久化的风控状态 (T-DB-01)。
    ///
    /// 熔断相关状态以**内存为准** —— DB 写失败不能让当期风控失效, 否则
    /// "DB 卡一下 → 熔断被跳过"比"重启丢恢复点"危险得多。但只活在内存意味着
    /// **引擎重启后恢复点丢失**: `load_or_init` 读不到 `kill_switch_stopped`
    /// 就会变回 Normal, 悄悄恢复交易; 冷却已过但 DB 未清则会反向锁死 12 小时;
    /// `peak_equity` 落库失败会让重启后基准回落, 回撤算出来偏小 → 熔断更难触发。
    ///
    /// 故设此标记: 落库失败时置位并保留, 下一周期 `check_and_update` 优先重试,
    /// 成功才清除。DB 只是短暂忙一下 (busy_timeout 3s 内通常自行恢复),
    /// 不必等到重启才暴露。同时推送 Telegram 告警 (事件极少, 噪音≈0)。
    pub pending_persist: bool,
    /// 上一次"持久化失败"Telegram 告警的时间 (1 小时限频, 避免 DB 长时间挂掉时刷屏)。
    pub last_persist_alert: Option<DateTime<Utc>>,
    /// 上一次持久化重试的时间 (退避用, 见 `PERSIST_RETRY_MIN_GAP`)。
    pub last_persist_attempt: Option<DateTime<Utc>>,
}

const DRAWDOWN_REASON: &str = "Max drawdown exceeded";

/// A 10% drawdown is a review checkpoint: the model or strategy may have stopped working. It stays
/// until a person resumes it with a reason, instead of re-tripping every cooldown.
fn is_review_checkpoint(reason: &str) -> bool {
    reason.starts_with(DRAWDOWN_REASON)
}

/// 连续多少个「可信的」非正权益周期才允许执行 FRESH-START 时代重置。
///
/// 真实清仓 (账户清零 → 重入金) 是持久状态, 连续周期必然满足; 瞬时取数异常
/// 通常只影响 1-2 个周期。取 3 是因为主循环权益落库节流为 30 秒
/// (`main.rs`: `need_record_equity`), 3 个周期 ≈ 90 秒 —— 足以覆盖单次
/// HTTP 429 的三次退避重试 (200/600/1500ms) 加缓存失效窗口, 又不会让真实
/// 清仓后的恢复等太久。
pub const ZERO_EQUITY_CONFIRM_CYCLES: u32 = 3;
/// A zero must also last this long. Cycles alone are not time: startup ran three in eleven seconds.
pub const ZERO_EQUITY_CONFIRM_SECS: i64 = 90;

/// T-DB-01: 风控状态持久化重试的最小间隔。
///
/// 为什么需要退避: 重试挂在 `check_and_update` 入口, 而写库与下单/止损在同一
/// 线程。DB 长时间被占时若无退避, 每个 30 秒周期都会白等一次 busy_timeout (3s)
/// —— 风控循环被持续拖慢, 且重复尝试几乎不可能成功。
///
/// 为什么是 45 秒而不是 1 小时: 退避只用于避免"持续性故障下反复无谓重试",
/// 不能长到把想堵的缺口又打开 —— trip 落库因一次短暂锁失败后, 若整整一小时
/// 才重试, 这一小时内引擎重启照样丢熔断闩锁。45 秒 > 一个 30 秒周期 (确保
/// 不会连续两周期都撞锁), 又远小于"重启窗口"的量级。
/// (原先设成 1 小时是误与告警限频同值, 已修正。)
pub const PERSIST_RETRY_MIN_GAP: Duration = Duration::seconds(45);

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
        match Self::load_checked(conn, current_equity, equity_trusted, alert.clone()) {
            Ok(value) => Ok(value),
            Err(error) => {
                ts_eprintln!("[Breaker] Risk recovery unavailable: {}. Entries disabled; position protection remains active.",error);
                Ok(Self {
                    state: BreakerState::Normal,
                    recovery_error: Some(error.to_string()),
                    execution_journal_pending: false,
                    peak_equity: 0.,
                    consecutive_losses: 0,
                    day_start_equity: 0.,
                    current_day: String::new(),
                    zero_equity_cycles: 0,
                    zero_equity_since: None,
                    alert,
                    pending_persist: false,
                    last_persist_alert: None,
                    last_persist_attempt: None,
                })
            }
        }
    }

    fn validate_saved_state(conn: &Connection) -> Result<()> {
        for key in [
            "kill_switch_stopped",
            "consecutive_losses",
            "peak_equity",
            "day_start_equity",
            "daily_anchor_day",
            "stopped_at",
        ] {
            let raw: Option<String> = conn
                .query_row("SELECT value FROM shadow_state WHERE key=?1", [key], |r| {
                    r.get(0)
                })
                .optional()?;
            let Some(raw) = raw else {
                continue;
            };
            let valid = match key {
                "kill_switch_stopped" => matches!(raw.as_str(), "0" | "1"),
                "consecutive_losses" => raw.parse::<u32>().is_ok(),
                "peak_equity" | "day_start_equity" => {
                    raw.parse::<f64>().is_ok_and(|v| v.is_finite() && v >= 0.)
                }
                "daily_anchor_day" => chrono::NaiveDate::parse_from_str(&raw, "%Y-%m-%d")
                    .is_ok_and(|d| d.format("%Y-%m-%d").to_string() == raw),
                "stopped_at" => DateTime::parse_from_rfc3339(&raw).is_ok(),
                _ => false,
            };
            anyhow::ensure!(valid, "invalid persisted risk field {}", key);
        }
        Ok(())
    }

    fn load_checked(
        conn: &Connection,
        current_equity: f64,
        equity_trusted: bool,
        alert: Option<TelegramAlert>,
    ) -> Result<Self> {
        Self::validate_saved_state(conn)?;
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
        let mut pending_persist = false;
        if equity_trusted && (!same_day || saved_day_start.is_none()) {
            let persist = (|| -> Result<()> {
                let tx = conn.unchecked_transaction()?;
                tx.execute("INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('day_start_equity', ?)",
                           params![day_start_equity.to_string()])?;
                tx.execute("INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('daily_anchor_day', ?)",
                           params![today])?;
                tx.commit()?;
                Ok(())
            })();
            if let Err(e) = persist {
                pending_persist = true;
                ts_eprintln!(
                    "[Breaker] [T-DB-01] initial daily anchor persistence failed: {}",
                    e
                );
            }
        }

        Ok(Self {
            state,
            recovery_error: None,
            execution_journal_pending: false,
            // 不可信权益不得抬升 peak (半口径值会低估回撤, 静默 0.0 会被
            // `.max()` 无视但语义上仍是污染); 只有可信值参与。
            peak_equity: if equity_trusted {
                peak_equity.max(current_equity)
            } else {
                peak_equity
            },
            consecutive_losses,
            day_start_equity,
            current_day: if equity_trusted {
                today
            } else {
                saved_anchor_day.unwrap_or_default()
            },
            // 不持久化: 重启即从 0 开始重新确认。真实清仓会持续多个周期,
            // 不会因重启丢失判定; 瞬时抖动则本就不该跨重启累计。
            zero_equity_cycles: 0,
            zero_equity_since: None,
            // T-DB-01: 不持久化。重启即重新开始累积; 若上一周期落库失败,
            // 本轮会因内存状态与 DB 不一致而被 retry_pending_persist 捕获。
            pending_persist,
            last_persist_alert: None,
            last_persist_attempt: None,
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
        let keep_review = matches!(&self.state, BreakerState::Tripped { reason, .. } if is_review_checkpoint(reason));
        // 已是干净状态则不做无谓写 (对齐 Python 的提前返回)
        if self.peak_equity <= 0.0
            && self.consecutive_losses == 0
            && (self.state == BreakerState::Normal || keep_review)
            && self.day_start_equity <= 0.0
        {
            return Ok(false);
        }

        ts_eprintln!(
            "[Breaker] FRESH-START reset ({}): peak {:.2}->0, consecutive_losses {}->0, review checkpoint kept: {}",
            reason, self.peak_equity, self.consecutive_losses, keep_review
        );
        self.spawn_alert(format!(
            "⚠️ <b>风控基准已重置</b>\n权益连续读到零，判定账户已清空。\n峰值 {:.2} → 0，连亏 {} → 0。{}\n如果账户其实有钱，请先停引擎，再查钱包地址和账本备份。",
            self.peak_equity,
            self.consecutive_losses,
            if keep_review { "\n复盘节点保留，仍需人工恢复。" } else { "" }
        ));

        self.peak_equity = 0.0;
        self.consecutive_losses = 0;
        if !keep_review {
            self.state = BreakerState::Normal;
        }
        self.zero_equity_cycles = 0;
        self.zero_equity_since = None;
        self.day_start_equity = 0.0;
        self.current_day.clear();
        self.pending_persist = true;

        // T-DB-01: 四个键放进**同一个事务** —— 原先各自 `let _ =`, 可能写进一半
        // (例如只清了 kill_switch_stopped 而 stopped_at 仍在), 重启后读到半截状态
        // 比读不到更糟。要么全成功, 要么全不写 (内存状态仍已生效)。
        {
            let tx = conn.unchecked_transaction()?;
            // peak 写 0 而非删除: load_or_init 的 filter(v > 0.0) 会跳过它,
            // 于是重入金后 peak 从新权益重新起算
            tx.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', '0')",
                [],
            )?;
            tx.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('consecutive_losses', '0')",
                [],
            )?;
            if !keep_review {
                tx.execute(
                    "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '0')",
                    [],
                )?;
                tx.execute(
                    "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', '')",
                    [],
                )?;
                tx.execute("DELETE FROM shadow_state WHERE key = 'stopped_at'", [])?;
            }
            tx.execute(
                "DELETE FROM shadow_state WHERE key IN ('daily_anchor_day', 'day_start_equity')",
                [],
            )?;
            tx.commit()?;
            self.pending_persist = false;
        }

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
        if self.recovery_error.is_some() {
            match Self::load_checked(conn, current_equity, equity_trusted, self.alert.clone()) {
                Ok(recovered) => {
                    let journal_pending = self.execution_journal_pending;
                    *self = recovered;
                    self.execution_journal_pending = journal_pending;
                    ts_println!("[Breaker] Persisted risk recovery verified.");
                }
                Err(error) => {
                    self.recovery_error = Some(error.to_string());
                    ts_eprintln!("[Breaker] Persisted risk still unavailable: {}", error);
                    return Ok(false);
                }
            }
        }
        if self.execution_journal_pending {
            ts_eprintln!(
                "[Breaker] Execution decision journal pending; entries paused, mirrors retained."
            );
            return Ok(false);
        }
        // T-DB-01: 先补上一次失败的持久化。放在最前面, 让 DB 短暂忙一下后
        // 尽快恢复副本, 而不是等到重启才暴露丢恢复点。
        self.retry_pending_persist(conn);
        // Commands are independent of mirror keys, so persistence retries cannot erase them.
        // A deferred untrip must never wash out an unpersisted internal trip.
        match self.consume_control_request(conn, now, current_equity, equity_trusted) {
            Ok(true) => {}
            Ok(false) => return Ok(false),
            Err(e) => {
                ts_eprintln!(
                    "[Breaker] control request unavailable/invalid: {} — entries blocked",
                    e
                );
                return Ok(false);
            }
        }

        // 闸门① (取数证据): 不可信权益既不放行开仓, 也不参与任何风控判定 ——
        // 包括回撤/日损计算与归零判定。正值但不可信 (现货查询失败、退回主 DEX
        // 部分口径) 时若照常计算, 会漏掉 HIP-3 DEX 的保证金与浮亏, 风控判据
        // 建立在低估的权益上; 这类周期一律拦下开仓, 等取数恢复。
        if !equity_trusted {
            self.zero_equity_cycles = 0;
            self.zero_equity_since = None;
            ts_eprintln!(
                "[Breaker] Equity {:.2} not trusted (取数降级) — fail-closed: 禁止开仓, \
                 不做回撤/归零判定, 保持既有风控基准",
                current_equity
            );
            return Ok(false);
        }

        if !current_equity.is_finite() {
            self.zero_equity_cycles = 0;
            self.zero_equity_since = None;
            return Ok(false);
        }
        if current_equity <= 0.0 {
            // 权益归零 = 清零/重入金时代边界, 必须先做时代重置再谈回撤 ——
            // 否则旧时代 peak 会把零权益算成 -100% 回撤误挂熔断, 入金后继续拦开仓。
            //
            // 闸门② (共识): 零权益必须连续 `ZERO_EQUITY_CONFIRM_CYCLES` 个周期才重置。
            // 取数异常即便偶发产出可信零值 (主 DEX 与现货都成功返回但内容为空),
            // 也很难连续命中; 真实清仓则是持久状态。
            self.zero_equity_cycles = self.zero_equity_cycles.saturating_add(1);
            let since = *self.zero_equity_since.get_or_insert(now);
            if self.zero_equity_cycles < ZERO_EQUITY_CONFIRM_CYCLES
                || now - since < Duration::seconds(ZERO_EQUITY_CONFIRM_SECS)
            {
                ts_eprintln!(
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
        self.zero_equity_since = None;

        let today = now.format("%Y-%m-%d").to_string();
        if today != self.current_day || self.day_start_equity <= 0.0 {
            // The first trusted equity of this UTC day establishes its own loss anchor.
            // A prior profitable day's lower anchor must not dilute today's losses.
            self.current_day = today;
            self.day_start_equity = current_equity;
            if let Err(e) = self.persist_breaker_state(conn) {
                self.pending_persist = true;
                ts_eprintln!("[Breaker] [T-DB-01] daily anchor persistence failed: {}", e);
                self.alert_persist_failure("daily anchor", &e);
            }
        }

        if current_equity > self.peak_equity {
            self.peak_equity = current_equity;
            // T-DB-01: peak_equity 落库失败**不只是丢监控数据** —— 重启后
            // `load_or_init` 的 `filter(v > 0.0)` 会退回到旧值 (或 current_equity),
            // 基准偏低 → 同样跌幅算出的回撤百分比偏小 → 熔断更不容易触发。
            // 这是偏**宽松、不安全**的方向, 故失败必须可见 + 可重试。
            if let Err(e) = conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', ?)",
                params![self.peak_equity.to_string()],
            ) {
                self.pending_persist = true;
                ts_eprintln!(
                    "[Breaker] [T-DB-01] peak_equity 持久化失败 (内存已生效, 下周期重试): {}",
                    e
                );
                self.alert_persist_failure("peak_equity (回撤基准)", &e);
            }
        }

        if let BreakerState::Tripped {
            stopped_at,
            ref reason,
        } = self.state
        {
            if !is_review_checkpoint(reason) && now - stopped_at > Duration::hours(COOLDOWN_HOURS) {
                ts_println!(
                    "[Breaker] Cooldown expired (was tripped for: {}). Resetting to Normal.",
                    reason
                );
                self.state = BreakerState::Normal;
                // P0 修复 (冷却死锁): 冷却到期 = 全量重置。旧实现不清零 consecutive_losses,
                // 冷却一过立即被下方连亏检查重新 trip (stopped_at 刷新, 冷却重计) → 无限循环;
                // 若触发时无持仓, 无盈利交易可解锁 → 引擎永久停摆且静默。
                self.consecutive_losses = 0;
                // T-DB-01: 单事务 + 失败置位。这条路径的失败方向是**反向锁死**:
                // 内存已判"冷却已过", DB 却没清 → 引擎重启后又读回"熔断中",
                // 于是被强行再锁 12 小时 (且可能循环)。
                let persist = (|| -> Result<()> {
                    let tx = conn.unchecked_transaction()?;
                    tx.execute(
                        "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '0')",
                        [],
                    )?;
                    tx.execute(
                        "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', '')",
                        [],
                    )?;
                    tx.execute(
                        "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('consecutive_losses', '0')",
                        [],
                    )?;
                    tx.execute("DELETE FROM shadow_state WHERE key = 'stopped_at'", [])?;
                    tx.commit()?;
                    Ok(())
                })();
                if let Err(e) = persist {
                    self.pending_persist = true;
                    ts_eprintln!(
                        "[Breaker] [T-DB-01] 冷却重置持久化失败 (内存已生效, 下周期重试): {}",
                        e
                    );
                    self.alert_persist_failure("冷却重置 (反向锁死风险)", &e);
                }
            } else {
                return Ok(false);
            }
        }

        let dd = (self.peak_equity - current_equity) / self.peak_equity;
        if dd >= MAX_DRAWDOWN_LIMIT {
            let reason = format!(
                "{} ({:.2}% >= {:.2}%)",
                DRAWDOWN_REASON,
                dd * 100.0,
                MAX_DRAWDOWN_LIMIT * 100.0
            );
            self.trip(conn, reason, now);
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
                self.trip(conn, reason, now);
                return Ok(false);
            }
        }

        if self.consecutive_losses >= CONSECUTIVE_LOSS_LIMIT {
            let reason = format!(
                "Consecutive loss limit reached ({} >= {})",
                self.consecutive_losses, CONSECUTIVE_LOSS_LIMIT
            );
            self.trip(conn, reason, now);
            return Ok(false);
        }

        Ok(true)
    }

    /// 触发熔断。内存状态**必定**生效; DB 持久化失败时不向上抛 (调用方用 `?`
    /// 会让整轮风控检查中断), 而是置 `pending_persist` 由下一周期重试。
    pub fn trip(&mut self, conn: &Connection, reason: String, now: DateTime<Utc>) {
        ts_println!("[Breaker] TRIPPED! Reason: {}", reason);
        self.state = BreakerState::Tripped {
            reason: reason.clone(),
            stopped_at: now,
        };
        // T-DB-01: 三个键放进同一个事务。原先各自 `let _ =` 静默吞错, 可能
        // 写进一半 (只有标志没有时间/reason), 重启后读到半截熔断状态。内存
        // `state` 上面已置位 (当期风控不受影响), 这里只负责持久化。
        let persist = (|| -> Result<()> {
            let tx = conn.unchecked_transaction()?;
            tx.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '1')",
                [],
            )?;
            tx.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', ?)",
                params![reason],
            )?;
            tx.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('stopped_at', ?)",
                params![now.to_rfc3339()],
            )?;
            tx.commit()?;
            Ok(())
        })();
        if let Err(e) = persist {
            self.pending_persist = true;
            ts_eprintln!(
                "[Breaker] [T-DB-01] 熔断状态持久化失败 (内存已生效, 下周期重试): {}",
                e
            );
            self.alert_persist_failure("熔断状态", &e);
        }

        // P0 修复 (静默停摆): 熔断必须推送 Telegram — 收不到这条消息本身就是告警
        let msg = if is_review_checkpoint(&reason) {
            format!(
                "🛑 <b>回撤到复盘节点</b>\n原因: {}\n已停止开新仓，已有持仓照常出场。不会自动恢复。\n回撤偏大，请复盘模型现状和策略是否失效。\n确认后运行: python3 quant/scripts/control.py resume-review --reason \"原因\" --confirm，回撤基准会重设为当时权益。\n时间: {} UTC",
                reason,
                now.format("%Y-%m-%d %H:%M:%S")
            )
        } else {
            format!(
                "🛑 <b>风控熔断触发</b>\n原因: {}\n处置: 停止开新仓（存量持仓照常按规则出场）\n时间: {} UTC\n冷却: {} 小时后自动恢复",
                reason,
                now.format("%Y-%m-%d %H:%M:%S"),
                COOLDOWN_HOURS
            )
        };
        self.spawn_alert(msg);
    }

    fn spawn_alert(&self, msg: String) {
        if let Some(alert) = self.alert.clone() {
            if tokio::runtime::Handle::try_current().is_ok() {
                tokio::spawn(async move {
                    alert.send(&msg).await;
                });
            }
        }
    }

    /// T-DB-01: 风控状态持久化失败的 Telegram 告警 (限频, 避免刷屏)。
    ///
    /// 事件极少发生 (DB 连续多周期不可写才会重复), 但仍加 1 小时限频 ——
    /// DB 长时间挂掉时每 30 秒一条会把告警通道埋掉。
    fn alert_persist_failure(&mut self, what: &str, err: impl std::fmt::Display) {
        let now = Utc::now();
        if let Some(last) = self.last_persist_alert {
            if now - last < Duration::hours(1) {
                return;
            }
        }
        self.last_persist_alert = Some(now);
        if let Some(alert) = self.alert.clone() {
            // 本地转义 (与 xnlh-ops 的 escape_html 同口径; 那两个 crate 不共享)
            let esc = |s: &str| {
                s.replace('&', "&amp;")
                    .replace('<', "&lt;")
                    .replace('>', "&gt;")
            };
            let msg = format!(
                "⚠️ <b>风控状态持久化失败</b>\n对象: {}\n错误: {}\n\
                 内存状态已生效 (当期风控正常), 但<b>引擎重启会丢失恢复点</b>。\n\
                 请检查磁盘/SQLite 是否可写; 若持续失败, 重启前务必人工确认熔断状态。",
                esc(what),
                esc(&format!("{}", err))
            );
            if tokio::runtime::Handle::try_current().is_ok() {
                tokio::spawn(async move {
                    alert.send(&msg).await;
                });
            }
        }
    }

    /// T-DB-01: 重试上一次失败的风控状态持久化。由 `check_and_update` 每周期调用。
    ///
    /// 内存状态为准, 这里只补 DB 副本。成功则清标记。
    ///
    /// **退避**: 失败后至少间隔 `PERSIST_RETRY_MIN_GAP` (45 秒) 才再试。否则 DB
    /// 长时间被占时, 每个 30 秒周期都会白等一次 busy_timeout (3s) —— 而写库与
    /// 下单/止损在同一线程, 等于把风控循环持续拖慢, 且几乎不可能成功。
    ///
    /// **首次重试不延迟**: `last_persist_attempt` 只在本函数内记录, 原始失败
    /// 写入 (`trip` / peak / 冷却路径) 不记它。因此第一次失败后的第一次重试
    /// 就发生在下一个 `check_and_update` 周期, 之后才开始受退避约束。
    pub fn retry_pending_persist(&mut self, conn: &Connection) {
        if !self.pending_persist {
            return;
        }
        if let Some(last) = self.last_persist_attempt {
            if Utc::now() - last < PERSIST_RETRY_MIN_GAP {
                return;
            }
        }
        self.last_persist_attempt = Some(Utc::now());
        let r = self.persist_breaker_state(conn);
        match r {
            Ok(()) => {
                self.pending_persist = false;
                self.last_persist_attempt = None;
                ts_println!("[Breaker] [T-DB-01] 风控状态持久化重试成功, 已清除待持久化标记");
            }
            Err(e) => {
                ts_eprintln!(
                    "[Breaker] [T-DB-01] 风控状态持久化重试仍失败 (内存已生效, 退避后再试): {}",
                    e
                );
                self.alert_persist_failure("风控状态重试", &e);
            }
        }
    }

    /// 把当前熔断/风控基准写进 shadow_state (单事务)。`retry_pending_persist` 用。
    fn persist_breaker_state(&self, conn: &Connection) -> Result<()> {
        self.persist_state_and_ack(conn, None, None)
    }

    fn persist_state_and_ack(
        &self,
        conn: &Connection,
        ack: Option<&str>,
        review_resume: Option<&str>,
    ) -> Result<()> {
        anyhow::ensure!(
            self.recovery_error.is_none() && !self.execution_journal_pending,
            "risk state recovery/execution journal incomplete"
        );
        let tx = conn.unchecked_transaction()?;
        tx.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', ?)",
            params![self.peak_equity.max(0.0).to_string()],
        )?;
        tx.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('consecutive_losses', ?)",
            params![self.consecutive_losses.to_string()],
        )?;
        match &self.state {
            BreakerState::Normal => {
                tx.execute(
                    "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '0')",
                    [],
                )?;
                tx.execute(
                    "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', '')",
                    [],
                )?;
                tx.execute("DELETE FROM shadow_state WHERE key = 'stopped_at'", [])?;
            }
            BreakerState::Tripped { reason, stopped_at } => {
                tx.execute(
                    "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '1')",
                    [],
                )?;
                tx.execute(
                    "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', ?)",
                    params![reason],
                )?;
                tx.execute(
                    "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('stopped_at', ?)",
                    params![stopped_at.to_rfc3339()],
                )?;
            }
        }
        if self.day_start_equity > 0.0 {
            tx.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('day_start_equity', ?)",
                params![self.day_start_equity.to_string()],
            )?;
            tx.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('daily_anchor_day', ?)",
                params![self.current_day],
            )?;
        } else {
            tx.execute(
                "DELETE FROM shadow_state WHERE key IN ('day_start_equity', 'daily_anchor_day')",
                [],
            )?;
        }
        if let Some(id) = ack {
            tx.execute("INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('breaker_control_ack', ?)", [id])?;
        }
        if let Some(record) = review_resume {
            tx.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('review_resume_last', ?)",
                [record],
            )?;
            crate::db::insert_event(
                &tx,
                &Utc::now().format("%Y-%m-%d %H:%M:%S").to_string(),
                "review_resume",
                None,
                None,
                Some(record),
            )?;
        }
        tx.commit()?;
        Ok(())
    }

    /// An acknowledgement means the command was adopted, never that risk/gate permits entry.
    fn consume_control_request(
        &mut self,
        conn: &Connection,
        now: DateTime<Utc>,
        current_equity: f64,
        equity_trusted: bool,
    ) -> Result<bool> {
        #[derive(Deserialize)]
        struct Request {
            id: String,
            action: String,
            reason: String,
        }
        let payload: Option<String> = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='breaker_control_request'",
                [],
                |r| r.get(0),
            )
            .optional()?;
        let Some(payload) = payload else {
            return Ok(true);
        };
        let request: Request = serde_json::from_str(&payload)?;
        anyhow::ensure!(!request.id.is_empty(), "empty breaker control request id");
        let ack: Option<String> = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='breaker_control_ack'",
                [],
                |r| r.get(0),
            )
            .optional()?;
        if ack.as_deref() == Some(&request.id) {
            return Ok(true);
        }
        let latched = matches!(&self.state, BreakerState::Tripped { reason, .. } if is_review_checkpoint(reason));
        let before_resume = (self.peak_equity, self.state.clone());
        let mut review_resume = None;
        match request.action.as_str() {
            "resume_review" => {
                anyhow::ensure!(
                    !request.reason.trim().is_empty(),
                    "review resume needs a reason"
                );
                if self.pending_persist
                    || !equity_trusted
                    || !current_equity.is_finite()
                    || current_equity <= 0.0
                {
                    ts_eprintln!(
                        "[Breaker] review resume {} deferred: needs trusted equity and persisted state",
                        request.id
                    );
                    return Ok(false);
                }
                if latched {
                    review_resume = Some(
                        serde_json::json!({
                            "old_peak": self.peak_equity,
                            "new_baseline": current_equity,
                            "at": now.to_rfc3339(),
                            "reason": request.reason,
                            "request": request.id,
                        })
                        .to_string(),
                    );
                    self.peak_equity = current_equity;
                    self.state = BreakerState::Normal;
                } else {
                    ts_eprintln!(
                        "[Breaker] review resume {} ignored: no review checkpoint active",
                        request.id
                    );
                }
            }
            "untrip" if latched => {
                ts_eprintln!(
                    "[Breaker] untrip {} ignored: a drawdown review checkpoint needs resume-review with a reason",
                    request.id
                );
                self.spawn_alert("⚠️ untrip 不会解除回撤复盘节点。请用 python3 quant/scripts/control.py resume-review --reason \"原因\" --confirm。".to_string());
            }
            "trip" => {
                self.state = BreakerState::Tripped {
                    reason: format!("manual ops trip: {}", request.reason),
                    stopped_at: now,
                };
            }
            "untrip" => {
                if self.pending_persist {
                    ts_eprintln!(
                        "[Breaker] untrip {} deferred: internal state persistence pending",
                        request.id
                    );
                    return Ok(false);
                }
                self.state = BreakerState::Normal;
            }
            action => anyhow::bail!("invalid breaker control action: {}", action),
        }
        // Persist mirror state and acknowledgement atomically. Retry errors remain fail-closed.
        if let Err(e) =
            self.persist_state_and_ack(conn, Some(&request.id), review_resume.as_deref())
        {
            if review_resume.is_some() {
                // A resume takes effect only with its audit record. Undo, and the unacknowledged
                // request runs whole next cycle. A generic retry would resume with no record.
                (self.peak_equity, self.state) = before_resume;
            } else {
                self.pending_persist = true;
            }
            self.alert_persist_failure("control acknowledgement", &e);
            return Ok(false);
        }
        if let Some(record) = review_resume {
            self.spawn_alert(format!("✅ <b>已从回撤复盘节点恢复</b>\n{record}"));
        }
        ts_println!(
            "[Breaker] adopted control request {} ({})",
            request.id,
            request.action
        );
        Ok(true)
    }

    #[cfg(test)]
    pub(crate) fn record_trade_result_with_basis(
        &mut self,
        conn: &Connection,
        pnl: f64,
    ) -> Result<crate::db::RiskTransition> {
        let before = self.consecutive_losses;
        if pnl < 0.0 {
            self.consecutive_losses += 1;
        } else {
            self.consecutive_losses = 0;
        }
        let write = if let Err(e) = conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('consecutive_losses', ?)",
            params![self.consecutive_losses.to_string()],
        ) {
            self.pending_persist = true;
            ts_eprintln!(
                "[Breaker] [T-DB-01] consecutive_losses 持久化失败 (内存已生效, 下周期重试): {}",
                e
            );
            self.alert_persist_failure("consecutive_losses", &e);
            crate::db::RiskStateWrite::MemoryOnly {
                error: e.to_string(),
            }
        } else {
            crate::db::RiskStateWrite::Persisted
        };
        Ok(crate::db::RiskTransition {
            before,
            after: self.consecutive_losses,
            write,
        })
    }
    #[cfg(test)]
    pub fn record_trade_result(&mut self, conn: &Connection, pnl: f64) -> Result<()> {
        self.record_trade_result_with_basis(conn, pnl).map(|_| ())
    }
    pub(crate) fn report_risk_audit_failure(&self, err: impl std::fmt::Display) {
        ts_eprintln!("[RiskAudit] decision evidence unavailable: {}", err);
        if let Some(alert) = self.alert.clone() {
            let reason = err
                .to_string()
                .replace('&', "&amp;")
                .replace('<', "&lt;")
                .replace('>', "&gt;");
            let msg=format!("⚠️ <b>风险决定依据未留存</b>\n错误: {}\n现有风险处理保持原路径；不能据此推断成交或连亏落盘成功/失败，请核查SQLite。",reason);
            if tokio::runtime::Handle::try_current().is_ok() {
                tokio::spawn(async move {
                    alert.send(&msg).await;
                });
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::TimeZone;

    /// Enough trusted zero reads, spread over enough time, to count as a real zero.
    fn confirm_zero(m: &mut BreakerMonitor, conn: &Connection) {
        let start = Utc::now();
        for i in 0..i64::from(ZERO_EQUITY_CONFIRM_CYCLES) {
            let now = start + Duration::seconds(i * (ZERO_EQUITY_CONFIRM_SECS + 1));
            assert!(!m.check_and_update(conn, 0.0, now, true).unwrap());
        }
    }

    fn mkconn() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
            .unwrap();
        conn
    }

    #[test]
    fn audit_daily_loss_after_profitable_previous_day() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 1000.0, true, None).unwrap();
        let today = Utc::now();
        assert!(m.check_and_update(&conn, 1200.0, today, true).unwrap());
        let tomorrow = today + Duration::days(1);
        assert!(m.check_and_update(&conn, 1200.0, tomorrow, true).unwrap());
        assert!(!m.check_and_update(&conn, 1100.0, tomorrow, true).unwrap());
        assert_eq!(m.day_start_equity, 1200.0);
    }

    #[test]
    fn audit_prior_day_anchor_after_untrusted_restart() {
        let conn = mkconn();
        let yesterday = (Utc::now() - Duration::days(1))
            .format("%Y-%m-%d")
            .to_string();
        conn.execute(
            "INSERT INTO shadow_state VALUES ('daily_anchor_day', ?)",
            [&yesterday],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO shadow_state VALUES ('day_start_equity', '1000')",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO shadow_state VALUES ('peak_equity', '1200')",
            [],
        )
        .unwrap();
        let mut m = BreakerMonitor::load_or_init(&conn, 0.0, false, None).unwrap();
        assert!(!m.check_and_update(&conn, 0.0, Utc::now(), false).unwrap());
        assert!(m.check_and_update(&conn, 1200.0, Utc::now(), true).unwrap());
        assert!(!m.check_and_update(&conn, 1100.0, Utc::now(), true).unwrap());
    }

    #[test]
    fn audit_fresh_start_redeposit_same_day() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 1000.0, true, None).unwrap();
        confirm_zero(&mut m, &conn);
        let mut restarted = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        assert!(restarted
            .check_and_update(&conn, 500.0, Utc::now(), true)
            .unwrap());
        assert_eq!(restarted.day_start_equity, 500.0);
        assert!(!restarted
            .check_and_update(&conn, 474.0, Utc::now(), true)
            .unwrap());
    }

    #[test]
    fn audit_ops_trip_write_lock_retains_request_and_retries_ack_atomically() {
        let path = std::env::temp_dir().join(format!("taud03-control-{}.db", uuid::Uuid::new_v4())); // @contract-exempt:C-08 isolated test DB filename, not a trading id
        let conn = Connection::open(&path).unwrap();
        conn.execute_batch("CREATE TABLE shadow_state(key TEXT PRIMARY KEY,value TEXT)")
            .unwrap();
        let mut m = BreakerMonitor::load_or_init(&conn, 1000.0, true, None).unwrap();
        ops_request(&conn, "locked-trip", "trip");
        let other = Connection::open(&path).unwrap();
        let lock = other.unchecked_transaction().unwrap();
        lock.execute(
            "INSERT OR REPLACE INTO shadow_state VALUES ('test-lock','1')",
            [],
        )
        .unwrap();
        assert!(!m.check_and_update(&conn, 1000.0, Utc::now(), true).unwrap());
        assert!(matches!(m.state, BreakerState::Tripped { .. }));
        assert!(m.pending_persist);
        assert!(conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='breaker_control_ack'",
                [],
                |r| r.get::<_, String>(0)
            )
            .is_err());
        lock.commit().unwrap();
        assert!(!m.check_and_update(&conn, 1000.0, Utc::now(), true).unwrap());
        assert_eq!(
            conn.query_row(
                "SELECT value FROM shadow_state WHERE key='breaker_control_ack'",
                [],
                |r| r.get::<_, String>(0)
            )
            .unwrap(),
            "locked-trip"
        );
        let state = m.state.clone();
        assert!(!m
            .check_and_update(&conn, 1000.0, Utc::now() + Duration::minutes(1), true)
            .unwrap());
        assert_eq!(
            m.state, state,
            "duplicate command must not restart cooldown"
        );
        drop(other);
        drop(conn);
        let _ = std::fs::remove_file(path);
    }
    fn ops_request(conn: &Connection, id: &str, action: &str) {
        let payload = serde_json::json!({"id": id, "action": action, "reason": "audit"});
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state VALUES ('breaker_control_request', ?)",
            [payload.to_string()],
        )
        .unwrap();
    }

    #[test]
    fn audit_ops_control_is_adopted_and_not_replayed_on_restart() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 1000.0, true, None).unwrap();
        ops_request(&conn, "trip-1", "trip");
        assert!(!m.check_and_update(&conn, 1000.0, Utc::now(), true).unwrap());
        assert!(matches!(m.state, BreakerState::Tripped { .. }));
        let ack: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='breaker_control_ack'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(ack, "trip-1");
        ops_request(&conn, "untrip-2", "untrip");
        assert!(m.check_and_update(&conn, 1000.0, Utc::now(), true).unwrap());
        m.trip(&conn, "later internal trip".into(), Utc::now());
        let mut restarted = BreakerMonitor::load_or_init(&conn, 1000.0, true, None).unwrap();
        assert!(!restarted
            .check_and_update(&conn, 1000.0, Utc::now(), true)
            .unwrap());
        // Already consumed untrip cannot erase a later internal trip after restart.
        assert!(matches!(restarted.state, BreakerState::Tripped { .. }));
    }

    #[test]
    fn audit_ops_untrip_cannot_bypass_real_loss_or_pending_trip() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 1000.0, true, None).unwrap();
        m.trip(&conn, "internal".into(), Utc::now());
        m.pending_persist = true;
        m.last_persist_attempt = Some(Utc::now());
        ops_request(&conn, "deferred", "untrip");
        assert!(!m.check_and_update(&conn, 1000.0, Utc::now(), true).unwrap());
        assert!(matches!(m.state, BreakerState::Tripped { .. }));
        assert!(conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='breaker_control_ack'",
                [],
                |r| r.get::<_, String>(0)
            )
            .is_err());
        m.last_persist_attempt = None;
        assert!(!m.check_and_update(&conn, 949.0, Utc::now(), true).unwrap());
        assert!(matches!(m.state, BreakerState::Tripped { .. }));
        // New command was adopted, but the unchanged 5% risk limit immediately re-trips.
        assert_eq!(
            conn.query_row(
                "SELECT value FROM shadow_state WHERE key='breaker_control_ack'",
                [],
                |r| r.get::<_, String>(0)
            )
            .unwrap(),
            "deferred"
        );
    }

    #[test]
    fn audit_malformed_control_blocks_entries_without_breaker_error() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 1000.0, true, None).unwrap();
        conn.execute(
            "INSERT INTO shadow_state VALUES ('breaker_control_request', 'bad-json')",
            [],
        )
        .unwrap();
        assert!(!m.check_and_update(&conn, 1000.0, Utc::now(), true).unwrap());
    }

    // ==================== T-DB-01 回归 ====================

    /// 写锁被占用时 `trip()` 必须: ① 内存状态仍生效 (当期风控不失效);
    /// ② 不向上抛 (否则整轮风控检查中断); ③ 置 `pending_persist`;
    /// ④ 锁释放后 `retry_pending_persist` 能补写成功并清标记。
    ///
    /// 注: 必须用**文件库 + 独立连接**才是真实锁竞争。同一连接的未提交事务
    /// 只会报 "cannot start a transaction within a transaction" (嵌套冲突),
    /// 那测的是另一回事。
    #[test]
    fn test_trip_persist_retries_after_write_lock_released() {
        let dir = std::env::temp_dir().join(format!("xnlh_trip_test_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let db = dir.join("t.db");
        {
            let c = rusqlite::Connection::open(&db).unwrap();
            c.execute_batch("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
                .unwrap();
        }
        let conn = rusqlite::Connection::open(&db).unwrap();
        let other = rusqlite::Connection::open(&db).unwrap();
        let holder = other.unchecked_transaction().unwrap();
        holder
            .execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', '500')",
                [],
            )
            .unwrap();

        let mut m = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        m.peak_equity = 500.0;

        // 锁被占: trip 不得 panic/抛错, 内存状态必须生效
        m.trip(&conn, "test trip".to_string(), Utc::now());
        assert!(
            matches!(m.state, BreakerState::Tripped { .. }),
            "DB 写失败也必须让内存熔断生效 — 当期风控不能因 DB 故障失效"
        );
        assert!(m.pending_persist, "持久化失败必须置待持久化标记");

        // 释放写锁后, 下一周期重试应补写成功
        holder.commit().unwrap();
        m.retry_pending_persist(&conn);
        assert!(!m.pending_persist, "重试成功后必须清除标记");

        // DB 里必须能读到完整熔断状态 (三个键齐备, 不是半截)
        let stopped = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='kill_switch_stopped'",
                [],
                |r| r.get::<_, String>(0),
            )
            .unwrap();
        assert_eq!(stopped, "1");
        assert!(conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='kill_switch_reason'",
                [],
                |r| r.get::<_, String>(0),
            )
            .is_ok());
        assert!(conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='stopped_at'",
                [],
                |r| r.get::<_, String>(0),
            )
            .is_ok());
        drop(other);
        drop(conn);
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 模拟"DB 写失败后引擎重启": 内存熔断丢失, 新实例必须从 DB 恢复熔断态,
    /// 而不是悄悄变回 Normal 恢复交易。
    #[test]
    fn test_restart_after_persist_failure_does_not_silently_reset_breaker() {
        let dir = std::env::temp_dir().join(format!("xnlh_restart_test_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let db = dir.join("t.db");
        {
            let c = rusqlite::Connection::open(&db).unwrap();
            c.execute_batch("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
                .unwrap();
        }
        let conn = rusqlite::Connection::open(&db).unwrap();

        // 正常路径 (DB 可写) — 作为对照: 重启后必须恢复熔断
        let mut m = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        m.peak_equity = 500.0;
        m.trip(&conn, "drawdown".to_string(), Utc::now());
        let m2 = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        assert!(
            matches!(m2.state, BreakerState::Tripped { .. }),
            "DB 已持久化时, 重启后必须恢复熔断态 (否则等于悄悄解锁)"
        );

        // 失败路径: trip 时 DB 写不进去 → 内存标记 + 重试成功后 DB 补齐
        let other = rusqlite::Connection::open(&db).unwrap();
        let holder = other.unchecked_transaction().unwrap();
        holder
            .execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '0')",
                [],
            )
            .unwrap();
        m.trip(&conn, "drawdown2".to_string(), Utc::now());
        holder.commit().unwrap();
        m.retry_pending_persist(&conn);

        // 重试后 DB 必须已反映熔断, 重启才不会丢
        let m3 = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        assert!(
            matches!(m3.state, BreakerState::Tripped { .. }),
            "重试补写后, 重启仍必须恢复熔断态"
        );
        drop(other);
        drop(conn);
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// peak_equity 落库失败时: 内存 peak 仍生效, 且待持久化标记被置位。
    ///
    /// 这条判据的意义: 重启后 peak 回落 → 回撤算出来偏小 → 熔断更难触发,
    /// 是偏**宽松、不安全**的方向, 必须让失败可见且可重试。
    ///
    /// 注: 必须用**文件库 + 独立连接**才能模拟真实锁竞争 —— 同一内存库的
    /// 未提交事务不会阻塞自己 (SQLite 单连接下锁是可重入的)。
    #[test]
    fn test_peak_persist_failure_marks_pending() {
        let dir = std::env::temp_dir().join(format!("xnlh_peak_test_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let db = dir.join("t.db");
        {
            let c = rusqlite::Connection::open(&db).unwrap();
            c.execute_batch("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
                .unwrap();
        }
        let conn = rusqlite::Connection::open(&db).unwrap();
        // Initialise the daily anchor before taking the write lock: this test isolates peak persistence.
        let mut m = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        // 另一个连接持有写事务 → 对 conn 而言锁被占
        let other = rusqlite::Connection::open(&db).unwrap();
        let holder = other.unchecked_transaction().unwrap();
        holder
            .execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', '500')",
                [],
            )
            .unwrap();

        m.peak_equity = 500.0;

        // 权益涨到 600 → 尝试抬升 peak, 但写锁被占
        let _ = m.check_and_update(&conn, 600.0, Utc::now(), true);
        assert_eq!(m.peak_equity, 600.0, "内存 peak 必须立即抬升");
        assert!(
            m.pending_persist,
            "peak 落库失败必须置待持久化标记 (重启后回落会让熔断偏松)"
        );

        holder.commit().unwrap();
        m.retry_pending_persist(&conn);
        assert!(!m.pending_persist);
        let persisted = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='peak_equity'",
                [],
                |r| r.get::<_, String>(0),
            )
            .unwrap();
        assert_eq!(persisted, "600", "重试后 DB 中的 peak 必须补齐");
        drop(other);
        drop(conn);
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// T-DB-01: 重试必须有退避 —— 否则 DB 长时间被占时, 每个 30 秒周期都会
    /// 白等一次 busy_timeout, 把同线程的下单/止损一起拖慢。
    ///
    /// 同时验证"**首次重试不延迟**": `last_persist_attempt` 只在
    /// `retry_pending_persist` 内记录, 原始失败写入不记它, 所以第一次失败后的
    /// 第一次重试就在下一周期进行 (不被退避推迟)。
    #[test]
    fn test_persist_retry_has_backoff_and_first_retry_is_immediate() {
        let dir = std::env::temp_dir().join(format!("xnlh_backoff_test_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let db = dir.join("t.db");
        {
            let c = rusqlite::Connection::open(&db).unwrap();
            c.execute_batch("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
                .unwrap();
        }
        let conn = rusqlite::Connection::open(&db).unwrap();
        // 长时间占锁 (持有事务, 模拟持续性故障)
        let other = rusqlite::Connection::open(&db).unwrap();
        let holder = other.unchecked_transaction().unwrap();
        holder
            .execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', '1')",
                [],
            )
            .unwrap();

        let mut m = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        m.peak_equity = 500.0;
        m.trip(&conn, "x".to_string(), Utc::now());
        assert!(m.pending_persist);

        // ★ 首次重试不得被推迟: 原始失败写入不记 attempt 时间
        assert!(
            m.last_persist_attempt.is_none(),
            "原始失败写入不得记录重试时间 — 否则第一次重试也会被退避推迟"
        );
        m.retry_pending_persist(&conn);
        assert!(m.pending_persist, "锁仍被占, 应保持待持久化");
        assert!(
            m.last_persist_attempt.is_some(),
            "第一次重试必须真正发生 (记录 attempt 时间)"
        );

        // 退避窗口内的第二次: 必须直接跳过 (不再触碰 DB)
        let before = m.last_persist_attempt;
        m.retry_pending_persist(&conn);
        assert_eq!(
            m.last_persist_attempt, before,
            "退避窗口内不得再次尝试 — 否则每个周期都白等 busy_timeout"
        );

        holder.commit().unwrap();
        drop(other);
        drop(conn);
        let _ = std::fs::remove_dir_all(&dir);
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
            reason: "Daily loss limit exceeded".to_string(),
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
        m.day_start_equity = 0.0;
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

        // 第 N 个周期且已持续足够久: 执行重置
        let later = Utc::now() + Duration::seconds(ZERO_EQUITY_CONFIRM_SECS + 1);
        let allowed = m.check_and_update(&conn, 0.0, later, true).unwrap();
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
        confirm_zero(&mut m, &conn);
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

    fn resume_request(conn: &Connection, id: &str, reason: &str) {
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('breaker_control_request', ?1)",
            [serde_json::json!({"id": id, "action": "resume_review", "reason": reason}).to_string()],
        )
        .unwrap();
    }

    fn with_event_log(conn: &Connection) {
        conn.execute_batch(
            "CREATE TABLE IF NOT EXISTS event_log (timestamp TEXT, event_type TEXT, trade_id TEXT, symbol TEXT, data TEXT);",
        )
        .unwrap();
    }

    fn drawdown_tripped(conn: &Connection) -> BreakerMonitor {
        let mut m = BreakerMonitor::load_or_init(conn, 1000.0, true, None).unwrap();
        let now = Utc::now();
        assert!(!m.check_and_update(conn, 890.0, now, true).unwrap());
        assert!(
            matches!(&m.state, BreakerState::Tripped { reason, .. } if is_review_checkpoint(reason))
        );
        m
    }

    #[test]
    fn drawdown_checkpoint_never_clears_by_time_and_does_not_retrip() {
        let conn = mkconn();
        let mut m = drawdown_tripped(&conn);
        let before = m.state.clone();
        let later = Utc::now() + Duration::hours(COOLDOWN_HOURS * 10);
        assert!(!m.check_and_update(&conn, 890.0, later, true).unwrap());
        assert_eq!(
            m.state, before,
            "same trip, no new alert and no new stop time"
        );
        assert!(
            !m.check_and_update(&conn, 1200.0, later, true).unwrap(),
            "recovery alone does not resume"
        );
        let mut restarted = BreakerMonitor::load_or_init(&conn, 890.0, true, None).unwrap();
        assert!(
            !restarted
                .check_and_update(&conn, 890.0, later, true)
                .unwrap(),
            "survives restart"
        );
    }

    #[test]
    fn quick_zero_reads_cannot_reset_the_baseline() {
        // Startup ran three cycles in eleven seconds, against one cached exchange response.
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 805.65, true, None).unwrap();
        let start = Utc::now();
        for i in 0..10 {
            let now = start + Duration::seconds(i * ZERO_EQUITY_CONFIRM_SECS / 10);
            assert!(!m.check_and_update(&conn, 0.0, now, true).unwrap());
        }
        assert_eq!(m.peak_equity, 805.65, "not long enough");
        let now = start + Duration::seconds(ZERO_EQUITY_CONFIRM_SECS);
        assert!(!m.check_and_update(&conn, 0.0, now, true).unwrap());
        assert_eq!(m.peak_equity, 0.0, "long enough");
    }

    #[test]
    fn a_recovery_restarts_the_zero_equity_clock() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 805.65, true, None).unwrap();
        let start = Utc::now();
        for i in 0..3 {
            m.check_and_update(&conn, 0.0, start + Duration::seconds(i), true)
                .unwrap();
        }
        m.check_and_update(&conn, 805.65, start + Duration::seconds(10), true)
            .unwrap();
        for i in 0..3 {
            let now = start + Duration::seconds(ZERO_EQUITY_CONFIRM_SECS + 20 + i);
            m.check_and_update(&conn, 0.0, now, true).unwrap();
        }
        assert_eq!(m.peak_equity, 805.65);
    }

    #[test]
    fn zero_equity_keeps_the_review_checkpoint() {
        let conn = mkconn();
        with_event_log(&conn);
        let mut m = drawdown_tripped(&conn);
        let before = m.state.clone();
        confirm_zero(&mut m, &conn);
        assert_eq!(m.state, before, "only a person resumes a review checkpoint");
        assert_eq!(m.peak_equity, 0.0, "the old funds' baseline does go");

        // New funds arrive after a restart: still stopped, and the 500 is not measured against 1000.
        let later = Utc::now() + Duration::hours(COOLDOWN_HOURS * 10);
        let mut restarted = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        assert_eq!(restarted.state, before);
        assert!(!restarted
            .check_and_update(&conn, 500.0, later, true)
            .unwrap());
        assert_eq!(restarted.state, before, "no new trip either");

        resume_request(&conn, "r1", "复盘完成");
        assert!(restarted
            .check_and_update(&conn, 500.0, later, true)
            .unwrap());
        assert_eq!(restarted.state, BreakerState::Normal);
    }

    #[test]
    fn a_clean_ledger_at_a_checkpoint_is_not_reset_twice() {
        let conn = mkconn();
        let mut m = drawdown_tripped(&conn);
        assert!(m.apply_fresh_start(&conn, "first").unwrap());
        assert!(!m.apply_fresh_start(&conn, "second").unwrap());
    }

    #[test]
    fn zero_equity_clears_other_breakers() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 1000.0, true, None).unwrap();
        m.trip(
            &conn,
            "Consecutive loss limit reached (6 >= 6)".into(),
            Utc::now(),
        );
        confirm_zero(&mut m, &conn);
        assert_eq!(m.state, BreakerState::Normal);
        let restarted = BreakerMonitor::load_or_init(&conn, 500.0, true, None).unwrap();
        assert_eq!(restarted.state, BreakerState::Normal);
    }

    #[test]
    fn a_failed_review_resume_changes_nothing_and_retries_whole() {
        let conn = mkconn();
        with_event_log(&conn);
        let mut m = drawdown_tripped(&conn);
        let before = m.state.clone();
        m.day_start_equity = 890.0;
        resume_request(&conn, "r1", "复盘完成");
        conn.execute_batch(
            "CREATE TRIGGER no_audit BEFORE INSERT ON event_log BEGIN SELECT RAISE(ABORT, 'disk'); END;",
        )
        .unwrap();

        assert!(!m.check_and_update(&conn, 890.0, Utc::now(), true).unwrap());
        assert_eq!(m.state, before, "still stopped");
        assert_eq!(m.peak_equity, 1000.0, "memory matches the ledger");
        assert!(!m.pending_persist, "nothing is waiting to be written");
        let scalar = |sql: &str| -> i64 { conn.query_row(sql, [], |r| r.get(0)).unwrap() };
        assert_eq!(
            scalar("SELECT COUNT(*) FROM shadow_state WHERE key='breaker_control_ack'"),
            0
        );

        conn.execute_batch("DROP TRIGGER no_audit;").unwrap();
        assert!(m.check_and_update(&conn, 890.0, Utc::now(), true).unwrap());
        assert_eq!(m.state, BreakerState::Normal);
        assert_eq!(m.peak_equity, 890.0);
        assert_eq!(
            scalar("SELECT COUNT(*) FROM event_log WHERE event_type='review_resume'"),
            1
        );
        assert_eq!(
            scalar("SELECT COUNT(*) FROM shadow_state WHERE key='review_resume_last'"),
            1
        );
        assert_eq!(
            scalar("SELECT COUNT(*) FROM shadow_state WHERE key='breaker_control_ack'"),
            1
        );
    }

    #[test]
    fn other_breakers_still_cool_down() {
        let conn = mkconn();
        let mut m = BreakerMonitor::load_or_init(&conn, 1000.0, true, None).unwrap();
        m.trip(
            &conn,
            "Daily loss limit exceeded (6.00% >= 5.00%)".into(),
            Utc::now() - Duration::hours(COOLDOWN_HOURS + 1),
        );
        assert!(m.check_and_update(&conn, 1000.0, Utc::now(), true).unwrap());
    }

    #[test]
    fn review_resume_resets_baseline_and_records_it() {
        let conn = mkconn();
        with_event_log(&conn);
        let mut m = drawdown_tripped(&conn);
        // A later day, so the daily loss limit is not what this test sees.
        m.day_start_equity = 890.0;
        resume_request(&conn, "r1", "复盘完成，模型正常");
        assert!(
            m.check_and_update(&conn, 890.0, Utc::now(), true).unwrap(),
            "entries allowed again"
        );
        assert_eq!(m.state, BreakerState::Normal);
        assert_eq!(m.peak_equity, 890.0);
        let saved: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='review_resume_last'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        let record: serde_json::Value = serde_json::from_str(&saved).unwrap();
        assert_eq!(record["old_peak"], 1000.0);
        assert_eq!(record["new_baseline"], 890.0);
        assert_eq!(record["reason"], "复盘完成，模型正常");
        assert!(record["at"].is_string());
        let events: i64 = conn
            .query_row(
                "SELECT COUNT(*) FROM event_log WHERE event_type='review_resume'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(events, 1);
        let ack: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='breaker_control_ack'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(ack, "r1");
        let peak: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='peak_equity'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(peak.parse::<f64>().unwrap(), 890.0);
        // The next 10% is measured from the new baseline.
        assert!(!m.check_and_update(&conn, 800.0, Utc::now(), true).unwrap());
        assert!(
            matches!(&m.state, BreakerState::Tripped { reason, .. } if is_review_checkpoint(reason))
        );
    }

    #[test]
    fn review_resume_waits_for_trusted_equity_and_needs_a_reason() {
        let conn = mkconn();
        with_event_log(&conn);
        let mut m = drawdown_tripped(&conn);
        resume_request(&conn, "r1", "ok");
        assert!(!m.check_and_update(&conn, 500.0, Utc::now(), false).unwrap());
        assert_eq!(
            m.peak_equity, 1000.0,
            "untrusted equity never becomes a baseline"
        );
        assert!(matches!(m.state, BreakerState::Tripped { .. }));
        resume_request(&conn, "r2", "   ");
        assert!(!m.check_and_update(&conn, 890.0, Utc::now(), true).unwrap());
        assert_eq!(m.peak_equity, 1000.0);
        assert!(matches!(m.state, BreakerState::Tripped { .. }));
    }

    #[test]
    fn review_resume_without_a_checkpoint_changes_nothing() {
        let conn = mkconn();
        with_event_log(&conn);
        let mut m = BreakerMonitor::load_or_init(&conn, 1000.0, true, None).unwrap();
        resume_request(&conn, "r1", "misuse");
        assert!(m.check_and_update(&conn, 960.0, Utc::now(), true).unwrap());
        assert_eq!(m.peak_equity, 1000.0, "must not wipe a live drawdown");
        let other: Option<String> = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key='review_resume_last'",
                [],
                |r| r.get(0),
            )
            .optional()
            .unwrap();
        assert!(other.is_none());
    }

    #[test]
    fn untrip_does_not_clear_the_review_checkpoint() {
        let conn = mkconn();
        let mut m = drawdown_tripped(&conn);
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('breaker_control_request', ?1)",
            [serde_json::json!({"id": "u1", "action": "untrip", "reason": ""}).to_string()],
        )
        .unwrap();
        assert!(!m.check_and_update(&conn, 1000.0, Utc::now(), true).unwrap());
        assert!(matches!(m.state, BreakerState::Tripped { .. }));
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

    #[test]
    fn test_consecutive_losses_persist_failure_marks_pending() {
        let dir = std::env::temp_dir().join(format!("xnlh_consec_test_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let db = dir.join("c.db");
        {
            let conn0 = Connection::open(&db).unwrap();
            conn0
                .execute_batch("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
                .unwrap();
        }

        let conn_read = Connection::open(&db).unwrap();
        let mut m = BreakerMonitor::load_or_init(&conn_read, 100.0, true, None).unwrap();
        assert!(!m.pending_persist);

        // 用独立连接持排他写锁，阻塞 record_trade_result 的写入
        let locker = Connection::open(&db).unwrap();
        locker.execute_batch("BEGIN EXCLUSIVE;").unwrap();

        m.record_trade_result(&conn_read, -5.0).unwrap();
        assert_eq!(m.consecutive_losses, 1);
        assert!(
            m.pending_persist,
            "failed write to shadow_state must mark pending_persist=true"
        );

        // 释放锁后，retry_pending_persist 应能写成功并清空 pending_persist
        locker.execute_batch("COMMIT;").unwrap();
        m.retry_pending_persist(&conn_read);
        assert!(!m.pending_persist);

        let val: String = conn_read
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'consecutive_losses'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(val, "1");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn test_daily_loss_limit_reverse_and_boundary() {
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

        // 1. 正常边界: 日损 4.9% (< 5.0% DAILY_LOSS_LIMIT), 必须正常放行 (Ok(true)) 且保持 Normal 状态
        let mut m = BreakerMonitor::load_or_init(&conn, 95.1, true, None).unwrap();
        assert_eq!(m.state, BreakerState::Normal);
        let allow = m.check_and_update(&conn, 95.1, now, true).unwrap();
        assert!(allow, "日损 4.9% 未达到 5% 限额，必须允许交易");
        assert_eq!(m.state, BreakerState::Normal, "状态必须维持 Normal");

        // 2. 恰好触碰 5.0% 边界: (100.0 - 95.0) / 100.0 = 5.0% == 5.0%, 必须触发熔断 (Ok(false))
        let mut m2 = BreakerMonitor::load_or_init(&conn, 95.0, true, None).unwrap();
        let allow2 = m2.check_and_update(&conn, 95.0, now, true).unwrap();
        assert!(!allow2, "日损恰好 5.0% 必须拦截交易");
        match &m2.state {
            BreakerState::Tripped { reason, .. } => {
                assert!(
                    reason.contains("Daily loss limit exceeded"),
                    "熔断原因必须包含 Daily loss limit exceeded: {}",
                    reason
                );
            }
            _ => panic!("日损 5.0% 状态必须为 Tripped"),
        }

        // 3. 超出边界: 日损 5.1% (94.9), 必须明确拦截并落库 kill_switch_stopped = 1
        let mut m3 = BreakerMonitor::load_or_init(&conn, 94.9, true, None).unwrap();
        let allow3 = m3.check_and_update(&conn, 94.9, now, true).unwrap();
        assert!(!allow3, "日损 5.1% 必须拦截交易");
        let stopped: String = conn
            .query_row(
                "SELECT value FROM shadow_state WHERE key = 'kill_switch_stopped'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(
            stopped, "1",
            "日损触发后 kill_switch_stopped 必须持久化为 1"
        );
    }
}
