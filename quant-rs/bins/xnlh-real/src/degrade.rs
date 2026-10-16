//! T-OBS-19 / T-OBS-22 (2026-10-06): 引擎降级事件告警
//!
//! ## 背景
//!
//! 2026-10-06 12:15 选股周期只读核查中发现三类引擎降级事件**全部只有 `eprintln!`,
//! 没有任何 Telegram 推送**, 外部零感知:
//!
//! | 事件 | 实测量 | 出处 |
//! |---|---|---|
//! | `[Reconcile] WARN` 持仓视图降级 | 23 条/30 秒窗口 | `engine.rs:271` |
//! | `[Risk] Error` 出场风控评估失败 | 1 条 (含 429) | `main.rs:232` |
//! | `[SL-Guard] arming new SL failed` | 0 条 (空仓未触发) | `engine.rs:1712` |
//!
//! 其中 `[Risk] Error` 与 `[SL-Guard]` 失败的后果最重: 前者让该拍内**平仓对账 /
//! 软止损止盈 / 保本锁 / breaker 回撤与日损判定全部跳过**, 后者让该标的**交易所
//! 侧无硬止损** (每 60s 重试一次)。已挂在交易所的 SL 触发单不受影响。
//!
//! `preflight` 虽在盘前自检里报告 "持仓视图降级" (12:45 那次确有黄项), 但它只在
//! `45 12` / `45 0` 两个时点跑, **盘中发生降级无任何主动通知** (`T-OBS-24`)。
//!
//! ## 设计
//!
//! **事件聚合而非逐条推送**: 2026-10-06 实测 23 条相同 WARN 挤在 30 秒内。若逐条
//! 推送, 一次降级会产生 23 条 Telegram 消息, 把告警通道埋掉。故:
//!
//! - **触发**: 某类事件首次出现 (或距上次同事件告警超过 `RE_NOTIFY_SECS`) → 发一条;
//! - **恢复**: 该事件连续 `RECOVER_CLEAR_SECS` 不再出现 → 发一条恢复 ;
//! - **同类风暴**: `RE_NOTIFY_SECS` 内重复出现只累计计数, 不重复发。
//!
//! 三类事件共用一个状态机, 但独立计数/独立限频 —— 一个事件恢复不影响其他事件的限频。
//!
//! **不改 public API 的形状**: 引擎已有 `TelegramAlert` 与 breaker 的
//! `alert_persist_failure` 限频模式 (1 小时), 这里复用同一套 async spawn 写法,
//! 只是把"哪些事件该发"收拢到单一组件, 便于单测。

use crate::alert::TelegramAlert;
use crate::tslog::ts_println;
use chrono::{DateTime, Duration, Utc};
use std::collections::HashMap;

/// 同一事件重复告警的最小间隔 (秒)。降级风暴中 30 秒内可有 23 次, 只在
/// 首个与第 `RE_NOTIFY_SECS` 秒后各发一条, 中间的只累计计数。
const RE_NOTIFY_SECS: i64 = 300;

/// 判定"已恢复"所需的连续静默秒数。取 2 个主循环周期 (1s/拍) 的量级太低,
/// 选 60s: 足够排除"抖动式恢复"的误报, 又不至于降级结束后几小时才通知。
const RECOVER_CLEAR_SECS: i64 = 60;

/// 引擎降级事件的类别。
///
/// 三类对应三处代码位置, 严重度不同 (影响见模块注释):
///   - `PositionsDegraded` — 中: 外部平仓对账被跳过 (fail-closed 方向, 但人工平仓不被识别)
///   - `ExitRiskFailed` — 高: 该拍内软风控整拍停工 (含 breaker 回撤/日损判定)
///   - `SlArmFailed` — 高: 该标的交易所侧无硬止损, 每 60s 重试
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum DegradeKind {
    PositionsDegraded,
    ExitRiskFailed,
    SlArmFailed,
    SlQueryDegraded,
}

impl DegradeKind {
    /// 事件标识 (日志/告警文案与单测共用的稳定 key)。
    pub fn key(self) -> &'static str {
        match self {
            DegradeKind::PositionsDegraded => "positions_degraded",
            DegradeKind::ExitRiskFailed => "exit_risk_failed",
            DegradeKind::SlArmFailed => "sl_arm_failed",
            DegradeKind::SlQueryDegraded => "sl_query_degraded",
        }
    }

    /// 人类可读标题 (中文, 与仓库其他告警文案一致)。
    pub fn title(self) -> &'static str {
        match self {
            DegradeKind::PositionsDegraded => "持仓视图降级",
            DegradeKind::ExitRiskFailed => "出场风控评估失败",
            DegradeKind::SlArmFailed => "交易所侧止损挂设失败",
            DegradeKind::SlQueryDegraded => "止损查询降级 (状态未知)",
        }
    }

    /// 风险说明 (必须写清"发生了什么 / 什么仍受保护 / 该做什么")。
    ///
    /// 措辞纪律: 只说代码已证实的行为, 不做推测性安抚。
    /// 已挂在交易所的 SL 触发单不受影响 — 这是 2026-10-06 代码核实结论
    /// (`arm_exchange_sl` 走 `place_order`, 只有视图本身拿不到时才被连带跳过)。
    pub fn impact(self) -> &'static str {
        match self {
            DegradeKind::PositionsDegraded => {
                "外部平仓对账已暂停: 期间<b>人工在交易所平仓不会被引擎识别</b>, \
                 引擎仍认为持仓在, 下一周期可能给已平掉的仓位补挂交易所 SL。 \
                 已挂在交易所的止损单不受影响。"
            }
            DegradeKind::ExitRiskFailed => {
                "该拍内 <b>平仓对账 / 软止损止盈 / 保本锁 / 熔断回撤与日损判定全部跳过</b>, \
                 equity 也不落库。已挂在交易所的止损单不受影响。 \
                 下一拍 (1 秒后) 自动重试。"
            }
            DegradeKind::SlArmFailed => {
                "该标的<b>交易所侧无硬止损</b>, 仅剩引擎侧软止损。 \
                 系统每 60 秒重试一次。若同时进入限流风暴, 最长 60 秒无硬止损。"
            }
            DegradeKind::SlQueryDegraded => {
                "订单查询失败导致交易所止损存活状态未知。已暂停已有仓位补挂换防; \
                 若价格破位, 本地软止损正常执行平仓兜底。"
            }
        }
    }
}

/// 单类事件的聚合状态。
#[derive(Debug, Clone)]
struct EventState {
    /// 当前是否处于"已发过告警且尚未恢复"的状态。
    notifying: bool,
    /// 上次发送告警的时刻 (用于 `RE_NOTIFY_SECS` 限频)。
    last_notified: Option<DateTime<Utc>>,
    /// 上次见到该事件的时刻 (用于判定恢复)。
    last_seen: Option<DateTime<Utc>>,
    /// 自上次告警起累计的事件次数 (告警文案里带上, 便于判断风暴规模)。
    count_since_notify: u32,
    /// 恢复通知是否已发 (避免重复发恢复)。
    recovered_notified: bool,
}

impl EventState {
    fn new() -> Self {
        Self {
            notifying: false,
            last_notified: None,
            last_seen: None,
            count_since_notify: 0,
            recovered_notified: true,
        }
    }
}

/// 降级事件告警聚合器。
///
/// 用法: 引擎在每个风控周期调用 [`DegradeNotifier::observe`] 上报本轮见到的事件
/// (可一次多个), 组件内部决定发触发/限频/恢复。无事件时传空切片即可判定恢复。
pub struct DegradeNotifier {
    alert: Option<TelegramAlert>,
    states: HashMap<DegradeKind, EventState>,
}

impl DegradeNotifier {
    pub fn new(alert: Option<TelegramAlert>) -> Self {
        Self {
            alert,
            states: HashMap::new(),
        }
    }

    /// 构造无告警通道的实例 (单测 / DRY-RUN 用)。
    #[cfg(test)]
    pub fn disabled() -> Self {
        Self::new(None)
    }

    fn state_mut(&mut self, kind: DegradeKind) -> &mut EventState {
        self.states.entry(kind).or_insert_with(EventState::new)
    }

    /// 上报本轮观测到的事件。
    ///
    /// - `seen` 非空 → 对该类事件做"触发或限频累计";
    /// - `seen` 为空的类 → 检查是否连续静默够久, 是则发恢复通知。
    ///
    /// **必须在 tokio 运行时内调用** (内部 spawn 发送); 无运行时时退化为只累计不发。
    pub fn observe(&mut self, seen: &[DegradeKind]) {
        let now = Utc::now();
        let has_runtime = tokio::runtime::Handle::try_current().is_ok();

        // 1. 上报的事件: 触发或累计
        for kind in seen {
            let kind = *kind;
            let st = self.state_mut(kind);
            st.last_seen = Some(now);
            st.recovered_notified = false;
            st.count_since_notify = st.count_since_notify.saturating_add(1);

            let should_notify = match st.last_notified {
                None => true,
                Some(last) => now - last >= Duration::seconds(RE_NOTIFY_SECS),
            };
            if should_notify {
                let count = st.count_since_notify;
                st.last_notified = Some(now);
                st.count_since_notify = 0;
                st.notifying = true;
                self.dispatch(kind, false, count, has_runtime);
            }
        }

        // 2. 未上报的事件: 判定恢复
        let kinds = [
            DegradeKind::PositionsDegraded,
            DegradeKind::ExitRiskFailed,
            DegradeKind::SlArmFailed,
            DegradeKind::SlQueryDegraded,
        ];
        for kind in kinds {
            if seen.contains(&kind) {
                continue;
            }
            let st = self.state_mut(kind);
            if !st.notifying || st.recovered_notified {
                continue;
            }
            let quiet_long_enough = match st.last_seen {
                Some(last) => now - last >= Duration::seconds(RECOVER_CLEAR_SECS),
                None => false, // 从未发生过, 无从恢复
            };
            if quiet_long_enough {
                st.notifying = false;
                st.recovered_notified = true;
                st.count_since_notify = 0;
                self.dispatch(kind, true, 0, has_runtime);
            }
        }
    }

    /// 组装并 (可能) 发送一条告警 / 恢复通知。
    fn dispatch(&self, kind: DegradeKind, recovered: bool, count: u32, has_runtime: bool) {
        let Some(alert) = self.alert.clone() else {
            return;
        };
        let msg = if recovered {
            format!(
                "✅ <b>{}已恢复</b>\n事件: {}\n已连续静默 {} 秒。",
                kind.title(),
                kind.key(),
                RECOVER_CLEAR_SECS
            )
        } else {
            let count_line = if count > 1 {
                format!("\n近 {} 次事件 (限频聚合, 未逐条推送)", count)
            } else {
                String::new()
            };
            format!(
                "⚠️ <b>{}</b>\n事件: {}{}\n{}\n\
                 已挂在交易所的止损单不受影响; 下一拍自动重试。",
                kind.title(),
                kind.key(),
                count_line,
                kind.impact()
            )
        };
        ts_println!(
            "[DegradeNotifier] {} ({}){}",
            if recovered { "recovered" } else { "alert" },
            kind.key(),
            if count > 1 {
                format!(" x{}", count)
            } else {
                String::new()
            }
        );
        if has_runtime {
            tokio::spawn(async move {
                alert.send(&msg).await;
            });
        }
    }

    /// 当前是否仍在告警状态 (单测/健康检查用)。
    #[cfg(test)]
    pub fn is_notifying(&self, kind: DegradeKind) -> bool {
        self.states.get(&kind).map(|s| s.notifying).unwrap_or(false)
    }

    /// 仅限单测: 手动将指定事件的 last_seen 前移若干秒, 用于精确测试静默恢复判定
    #[cfg(test)]
    pub fn age_event_for_test(&mut self, kind: DegradeKind, seconds: i64) {
        let st = self.state_mut(kind);
        st.last_seen = Some(Utc::now() - Duration::seconds(seconds));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_kind_metadata_stable() {
        // key/title/impact 是告警文案与下游解析的稳定契约, 不得随重构改动
        assert_eq!(DegradeKind::PositionsDegraded.key(), "positions_degraded");
        assert_eq!(DegradeKind::ExitRiskFailed.key(), "exit_risk_failed");
        assert_eq!(DegradeKind::SlArmFailed.key(), "sl_arm_failed");
        assert_eq!(DegradeKind::SlQueryDegraded.key(), "sl_query_degraded");
        for k in [
            DegradeKind::PositionsDegraded,
            DegradeKind::ExitRiskFailed,
            DegradeKind::SlArmFailed,
            DegradeKind::SlQueryDegraded,
        ] {
            assert!(!k.title().is_empty());
            assert!(!k.impact().is_empty());
        }
        // 前两类的 impact 必须写明"已挂在交易所的止损单不受影响" (2026-10-06 代码
        // 核实结论)。SlArmFailed 不适用 — 它正是"没挂上", 无单可保护。
        for k in [DegradeKind::PositionsDegraded, DegradeKind::ExitRiskFailed] {
            assert!(
                k.impact().contains("已挂在交易所"),
                "{:?} 的 impact 缺少安全边界说明",
                k
            );
        }
        assert!(
            DegradeKind::SlArmFailed.impact().contains("无硬止损"),
            "SlArmFailed 的 impact 必须点明无硬止损"
        );
        assert!(
            DegradeKind::SlQueryDegraded
                .impact()
                .contains("订单查询失败导致交易所止损存活状态未知"),
            "SlQueryDegraded 的 impact 必须点明查询失败状态未知"
        );
    }

    /// T-OBS-22: 同一事件的连续风暴必须只发一条 (限频), 而不是逐条推送。
    /// 2026-10-06 实测 23 条相同 WARN 挤在 30 秒内 — 逐条推送会埋掉告警通道。
    #[test]
    fn test_storm_dedup_within_window() {
        let mut n = DegradeNotifier::disabled();
        let k = DegradeKind::ExitRiskFailed;

        // 前 3 次上报: 首次必发, 后续在 RE_NOTIFY_SECS 内应被限频
        for _ in 0..3 {
            n.observe(&[k]);
        }
        assert!(n.is_notifying(k), "首次上报后应进入告警状态");

        // 内部状态: 已发过一次, 累计数被清零
        let st = n.states.get(&k).unwrap();
        assert!(st.last_notified.is_some(), "应记录上次告警时刻");
        assert_eq!(st.count_since_notify, 2, "限频窗口内应累计 2 次");
    }

    /// T-OBS-19: 三类事件必须独立计数 — 一个恢复不影响其他的限频状态。
    ///
    /// 注: `observe` 的恢复判定会对三类 kind 全部 `state_mut` 建条目
    /// (未上报的要查"是否该发恢复"), 所以"未上报的事件也可能有状态条目"。
    /// 真正的独立性判据是 `notifying` 与计数互不干扰, 而非条目是否存在。
    #[test]
    fn test_independent_kind_states() {
        let mut n = DegradeNotifier::disabled();
        n.observe(&[DegradeKind::PositionsDegraded]);
        n.observe(&[DegradeKind::ExitRiskFailed]);

        // 两个都进入告警状态, 且各自的 last_seen 刚更新
        assert!(n.is_notifying(DegradeKind::PositionsDegraded));
        assert!(n.is_notifying(DegradeKind::ExitRiskFailed));
        // 第三个从未被上报, 不得处于告警状态 (恢复判定看到 last_seen=None 会跳过)
        assert!(
            !n.is_notifying(DegradeKind::SlArmFailed),
            "未上报的事件不得处于告警状态"
        );

        // 只上报一个, 另一个的计数不应被清零 (独立限频)
        n.observe(&[DegradeKind::PositionsDegraded]);
        assert_eq!(
            n.states[&DegradeKind::ExitRiskFailed].count_since_notify,
            0,
            "未上报的 ExitRiskFailed 计数不应被改动"
        );
        assert_eq!(
            n.states[&DegradeKind::PositionsDegraded].count_since_notify,
            1,
            "PositionsDegraded 限频窗口内应累计"
        );
    }

    /// 恢复判定: 静默不足 RECOVER_CLEAR_SECS 不得发恢复 (防抖动式恢复误报)。
    #[test]
    fn test_recovery_requires_quiet_period() {
        let mut n = DegradeNotifier::disabled();
        let k = DegradeKind::SlArmFailed;
        n.observe(&[k]);
        assert!(n.is_notifying(k));

        // 立即空跑一次: 静默时长为 0, 不应恢复
        n.observe(&[]);
        assert!(n.is_notifying(k), "静默不足阈值不得恢复");
    }

    /// 多次事件后恢复: 恢复后 `notifying` 归 false, 且再上报可重新触发。
    #[test]
    fn test_re_notrigger_after_recovery() {
        let mut n = DegradeNotifier::disabled();
        let k = DegradeKind::ExitRiskFailed;

        n.observe(&[k]);
        // 手动把 last_seen 推到 RECOVER_CLEAR_SECS 之前, 模拟长时间静默
        n.state_mut(k).last_seen = Some(Utc::now() - Duration::seconds(RECOVER_CLEAR_SECS + 1));
        n.observe(&[]);
        assert!(!n.is_notifying(k), "静默足够后应恢复");

        // 恢复后再次上报, 应重新进入告警 (last_notified 已过期则直接发)
        n.state_mut(k).last_notified = Some(Utc::now() - Duration::seconds(RE_NOTIFY_SECS + 1));
        n.observe(&[k]);
        assert!(n.is_notifying(k), "恢复后再次出事必须能重新告警");
    }
}
