//! 信号健康观测 (T-OBS-1/2) —— 读 `signals` 表按日聚合, 服务观察期与日常巡检。
//!
//! 三项能力:
//!   ① 频次与去重: 每标的每日非 FLAT 信号数 (>1 = 日桶去重失效, 引擎应保证每日至多一笔)
//!   ② 方向分布: LONG / SHORT 占比 (观察期核心指标)
//!   ③ 静默与单边检测 (以下两条是 Python `health.py` 两项检查未覆盖的真实缺口):
//!      - 窗口内全池零信号 → 数据新鲜但策略静默 (静默失效的强信号)
//!      - 有足量信号但某一方向为 0 → 方向静默丢失 (对照 DEC-20260920-01 事故形态:
//!        实盘曾把 `signal == -1` 记成 FLAT 丢弃, 空头信号 100% 消失而无任何告警)
//!
//! 不照搬 Python `check_signal_distribution`: 当前引擎非 FLAT 信号的 `score` 恒为 1.0,
//! 其"score 标准差 ≈ 1"的判据已退化无意义; `check_signal_frequency` 只查去重不查缺席,
//! 一半能力是真缺口。本模块按当前引擎口径重新实现。

use anyhow::Result;
use chrono::{DateTime, Utc};
use rusqlite::Connection;

/// 单日 × 单标的 × 单方向的信号计数 (来自 signals 表聚合)
#[derive(Debug, Clone, PartialEq)]
pub struct DailyCount {
    pub day: String,
    pub symbol: String,
    pub direction: String,
    pub n: i64,
}

/// 方向单边告警的最小样本门槛 (避免首日 1 笔信号即误报)
const MIN_N_FOR_DIRECTION_CHECK: i64 = 5;

#[derive(Debug, Default)]
pub struct SignalHealth {
    pub window_days: i64,
    pub pool_src: String,
    pub long_n: i64,
    pub short_n: i64,
    /// (symbol, long, short) — 按标的聚合, 已排序
    pub per_symbol: Vec<(String, i64, i64)>,
    pub silent_symbols: Vec<String>,
    pub last_day: Option<String>,
    pub problems: Vec<String>,
}

/// 读取 [since_day, now] 内所有**已执行信号**的按日计数。
///
/// 口径 = `status = 'EXECUTED'` —— 引擎只在信号通过全部门禁并实际下单时写该状态
/// (`engine.rs`: BLOCKED=被门禁拦 / FAILED=下单失败 / HOLDING=持仓中 / FLAT=无信号)。
/// 2026-09-20 实测校验: 云端全史 1110 行 signals 中 EXECUTED = 3 LONG + 4 SHORT,
/// 与 `trades` 表 7 笔真实成交逐笔吻合 —— 这是"信号真的发生"的唯一权威口径。
/// (此前误用 direction != FLAT 会把持仓期每小时一条的 HOLDING 记成信号, 产生假阳性。)
pub fn fetch_daily_counts(conn: &Connection, since_day: &str) -> Result<Vec<DailyCount>> {
    let mut stmt = conn.prepare(
        "SELECT substr(ts,1,10) AS d, symbol, direction, COUNT(*) \
         FROM signals WHERE ts >= ?1 AND status = 'EXECUTED' \
           AND direction IN ('LONG','SHORT') \
         GROUP BY d, symbol, direction ORDER BY d",
    )?;
    let rows = stmt
        .query_map([since_day], |r| {
            Ok(DailyCount {
                day: r.get(0)?,
                symbol: r.get(1)?,
                direction: r.get(2)?,
                n: r.get(3)?,
            })
        })?
        .filter_map(|r| r.ok())
        .collect();
    Ok(rows)
}

/// 纯函数: 由按日计数构建健康报告 (便于单测)
pub fn build(rows: &[DailyCount], symbols: &[String], window_days: i64) -> SignalHealth {
    let mut h = SignalHealth {
        window_days,
        ..Default::default()
    };
    h.per_symbol = symbols.iter().map(|s| (s.clone(), 0i64, 0i64)).collect();

    for r in rows {
        let slot = match h.per_symbol.iter_mut().find(|(s, _, _)| s == &r.symbol) {
            Some(e) => e,
            None => {
                h.per_symbol.push((r.symbol.clone(), 0, 0));
                h.per_symbol.last_mut().expect("just pushed")
            }
        };
        if r.direction == "LONG" {
            slot.1 += r.n;
            h.long_n += r.n;
        } else {
            slot.2 += r.n;
            h.short_n += r.n;
        }
        // 日桶去重: 引擎对同一标的同一日只应放行一笔信号
        if r.n > 1 {
            h.problems.push(format!(
                "{} {} 单日同向 {} 条 — 日桶去重可能失效",
                r.symbol, r.day, r.n
            ));
        }
    }

    h.per_symbol.sort();
    h.last_day = rows.iter().map(|r| r.day.clone()).max();
    h.silent_symbols = h
        .per_symbol
        .iter()
        .filter(|(_, l, s)| l + s == 0)
        .map(|(s, _, _)| s.clone())
        .collect();

    let total = h.long_n + h.short_n;
    if total == 0 {
        h.problems
            .push("窗口内全池零信号 — 数据新鲜但策略静默 (静默失效信号, 需人工确认)".to_string());
    } else if total >= MIN_N_FOR_DIRECTION_CHECK {
        if h.long_n == 0 {
            h.problems.push(format!(
                "有 {} 条信号但 LONG 为 0 — 方向静默丢失 (对照 DEC-20260920-01 事故形态)",
                total
            ));
        }
        if h.short_n == 0 {
            h.problems.push(format!(
                "有 {} 条信号但 SHORT 为 0 — 方向静默丢失 (对照 DEC-20260920-01 事故形态)",
                total
            ));
        }
    }
    h
}

/// 渲染为纯文本 (stdout 与 Telegram 共用)
/// 池来源技术标识 → 中文 (推送面向人, 不暴露表名/字段名)
fn pool_src_zh(src: &str) -> &str {
    match src {
        "pool_symbols" => "交易池表",
        "PRODUCTION" => "选股库 (兜底)",
        other => other,
    }
}

pub fn render(h: &SignalHealth, as_of: DateTime<Utc>) -> String {
    let total = h.long_n + h.short_n;
    let pct = |n: i64| {
        if total > 0 {
            format!("{:.1}%", 100.0 * n as f64 / total as f64)
        } else {
            "-".to_string()
        }
    };
    let mut out = String::new();
    out.push_str(&format!(
        "📡 信号健康观测 (窗口 {} 日, as of {})\n",
        h.window_days,
        as_of.format("%Y-%m-%d %H:%M UTC")
    ));
    out.push_str(&format!(
        "池来源: {} | 实际执行 (EXECUTED) 信号 {} 条\n",
        pool_src_zh(&h.pool_src),
        total
    ));
    out.push_str(&format!(
        "方向: LONG {} ({}) / SHORT {} ({})\n",
        h.long_n,
        pct(h.long_n),
        h.short_n,
        pct(h.short_n)
    ));
    match &h.last_day {
        Some(d) => out.push_str(&format!("最近信号日: {}\n", d)),
        None => out.push_str("最近信号日: 无\n"),
    }
    if !h.silent_symbols.is_empty() {
        out.push_str(&format!(
            "窗口内零信号标的 ({}): {}\n",
            h.silent_symbols.len(),
            h.silent_symbols.join(", ")
        ));
    }
    out.push_str("逐标的 (LONG/SHORT):\n");
    for (sym, l, s) in &h.per_symbol {
        out.push_str(&format!("  {:<10} {}/{}\n", sym, l, s));
    }
    if h.problems.is_empty() {
        out.push_str("✅ 无问题");
    } else {
        out.push_str(&format!("⚠ 问题 {} 项:\n", h.problems.len()));
        for p in &h.problems {
            out.push_str(&format!("  - {}\n", p));
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pool() -> Vec<String> {
        vec!["ARM".into(), "KORU".into(), "NBIS".into()]
    }

    #[test]
    fn test_normal_distribution_no_problems() {
        let rows = vec![
            DailyCount {
                day: "2026-09-18".into(),
                symbol: "ARM".into(),
                direction: "LONG".into(),
                n: 1,
            },
            DailyCount {
                day: "2026-09-18".into(),
                symbol: "NBIS".into(),
                direction: "SHORT".into(),
                n: 1,
            },
            DailyCount {
                day: "2026-09-19".into(),
                symbol: "KORU".into(),
                direction: "LONG".into(),
                n: 1,
            },
        ];
        let h = build(&rows, &pool(), 7);
        assert_eq!((h.long_n, h.short_n), (2, 1));
        assert_eq!(h.last_day.as_deref(), Some("2026-09-19"));
        assert_eq!(h.silent_symbols, Vec::<String>::new());
        assert!(h.problems.is_empty(), "{:?}", h.problems);
    }

    #[test]
    fn test_dedup_violation_flagged() {
        let rows = vec![DailyCount {
            day: "2026-09-19".into(),
            symbol: "ARM".into(),
            direction: "LONG".into(),
            n: 2,
        }];
        let h = build(&rows, &pool(), 7);
        assert!(
            h.problems.iter().any(|p| p.contains("日桶去重")),
            "{:?}",
            h.problems
        );
    }

    #[test]
    fn test_one_sided_direction_flagged() {
        // 6 条全 LONG, 0 条 SHORT → 命中单边告警 (>= MIN_N_FOR_DIRECTION_CHECK)
        let rows = vec![
            DailyCount {
                day: "2026-09-18".into(),
                symbol: "ARM".into(),
                direction: "LONG".into(),
                n: 1,
            },
            DailyCount {
                day: "2026-09-19".into(),
                symbol: "ARM".into(),
                direction: "LONG".into(),
                n: 1,
            },
            DailyCount {
                day: "2026-09-19".into(),
                symbol: "NBIS".into(),
                direction: "LONG".into(),
                n: 1,
            },
            DailyCount {
                day: "2026-09-19".into(),
                symbol: "KORU".into(),
                direction: "LONG".into(),
                n: 1,
            },
            DailyCount {
                day: "2026-09-20".into(),
                symbol: "ARM".into(),
                direction: "LONG".into(),
                n: 1,
            },
            DailyCount {
                day: "2026-09-20".into(),
                symbol: "NBIS".into(),
                direction: "LONG".into(),
                n: 1,
            },
        ];
        let h = build(&rows, &pool(), 7);
        assert!(
            h.problems.iter().any(|p| p.contains("SHORT 为 0")),
            "{:?}",
            h.problems
        );
    }

    #[test]
    fn test_small_sample_one_sided_not_flagged() {
        // 样本不足门槛: 3 条全 LONG 不报 (避免观察期首日误报)
        let rows = vec![DailyCount {
            day: "2026-09-20".into(),
            symbol: "ARM".into(),
            direction: "LONG".into(),
            n: 3,
        }];
        let h = build(&rows, &pool(), 7);
        assert!(
            !h.problems.iter().any(|p| p.contains("为 0")),
            "{:?}",
            h.problems
        );
    }

    #[test]
    fn test_all_silent_flagged() {
        let h = build(&[], &pool(), 7);
        assert_eq!(h.silent_symbols.len(), 3);
        assert!(
            h.problems.iter().any(|p| p.contains("全池零信号")),
            "{:?}",
            h.problems
        );
    }

    #[test]
    fn test_fetch_from_sqlite_roundtrip() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE signals (ts TEXT, symbol TEXT, direction TEXT, score REAL, confidence REAL, reason TEXT, alpha_name TEXT, status TEXT);
             INSERT INTO signals VALUES ('2026-09-18 15:00:00','ARM','LONG',1.0,0.8,'r','dual_mode_1h','EXECUTED');
             INSERT INTO signals VALUES ('2026-09-18 15:00:00','ARM','LONG',1.0,0.8,'r','dual_mode_1h','FAILED');
             INSERT INTO signals VALUES ('2026-09-18 15:00:00','ARM','FLAT',0.0,0.8,'r','dual_mode_1h','FLAT');
             INSERT INTO signals VALUES ('2026-09-18 16:00:00','ARM','LONG',1.0,0.8,'r','dual_mode_1h','HOLDING');
             INSERT INTO signals VALUES ('2026-09-19T16:00:00+00:00','NBIS','SHORT',1.0,0.8,'r','dual_mode_1h','EXECUTED');",
        ).unwrap();
        let rows = fetch_daily_counts(&conn, "2026-09-18").unwrap();
        // 仅 EXECUTED 计入; FAILED / FLAT / HOLDING 全部排除 (HOLDING 持仓期每小时一条)
        assert_eq!(rows.len(), 2, "{:?}", rows);
        assert!(rows
            .iter()
            .any(|r| r.day == "2026-09-19" && r.direction == "SHORT"));
        assert!(
            rows.iter().all(|r| r.n == 1),
            "同标的同日的非 EXECUTED 行不得计入: {:?}",
            rows
        );
    }
}
