//! Symbol Registry — 慢速轮换七态状态机 (Rust 同源实现)
//! ========================================================
//! 对应 Python `quant/universe/registry.py` 与 `run_daily.py:step4_rotate`
//!
//! 七态流转:
//!   UNSEEN → QUALIFIED → SHADOW → PRODUCTION → DECAY → QUARANTINE → (back to QUALIFIED)
//!
//! 铁律与节流:
//!   - 生产池目标 5 标的 (Top 5)
//!   - 轮换周期 14 天 (rotation_days=14, 持久化于 universe.db:kv.last_rotation_date)
//!   - QUARANTINE / DECAY 受隔离保护绝不晋升
//!   - 现 PRODUCTION 跌出目标池降回 SHADOW; 目标池新标的晋升 PRODUCTION

use anyhow::{Context, Result};
use chrono::{DateTime, NaiveDate, Utc};
use rusqlite::{params, Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};

use crate::asset_score_v2::{compute_asset_scores, AssetScoreV2Config, ScoredAsset};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum SymbolState {
    Unseen,
    Qualified,
    Shadow,
    Production,
    Decay,
    Quarantine,
}

impl std::str::FromStr for SymbolState {
    type Err = std::convert::Infallible;

    fn from_str(s: &str) -> std::result::Result<Self, Self::Err> {
        Ok(match s.trim().to_uppercase().as_str() {
            "QUALIFIED" => Self::Qualified,
            "SHADOW" => Self::Shadow,
            "PRODUCTION" => Self::Production,
            "DECAY" => Self::Decay,
            "QUARANTINE" => Self::Quarantine,
            _ => Self::Unseen,
        })
    }
}

impl SymbolState {
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Unseen => "UNSEEN",
            Self::Qualified => "QUALIFIED",
            Self::Shadow => "SHADOW",
            Self::Production => "PRODUCTION",
            Self::Decay => "DECAY",
            Self::Quarantine => "QUARANTINE",
        }
    }

    pub fn parse_str(s: &str) -> Self {
        s.parse().unwrap_or(Self::Unseen)
    }

    pub fn is_promotable(&self) -> bool {
        !matches!(self, Self::Decay | Self::Quarantine)
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SymbolRegistryItem {
    pub symbol: String,
    pub state: SymbolState,
    pub state_since: Option<String>,
    pub status: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RotationChange {
    pub action: String,
    pub symbol_out: Option<String>,
    pub symbol_in: Option<String>,
    pub reason: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RotationReport {
    pub today: String,
    pub due: bool,
    pub elapsed_days: i64,
    pub last_rotation_date: Option<String>,
    pub target_pool: Vec<String>,
    pub production_before: Vec<String>,
    pub production_after: Vec<String>,
    pub changes: Vec<RotationChange>,
    pub converged: bool,
}

/// 从 universe.db 查询全部标的及其当前状态
pub fn get_all_symbols(conn: &Connection) -> Result<Vec<SymbolRegistryItem>> {
    let mut stmt =
        conn.prepare("SELECT symbol, state, state_since, status FROM symbols ORDER BY symbol")?;

    let rows = stmt.query_map([], |r| {
        let sym: String = r.get(0)?;
        let st_str: Option<String> = r.get(1)?;
        let since: Option<String> = r.get(2)?;
        let status: Option<String> = r.get(3)?;
        Ok(SymbolRegistryItem {
            symbol: sym,
            state: SymbolState::parse_str(st_str.as_deref().unwrap_or("UNSEEN")),
            state_since: since,
            status: status.unwrap_or_else(|| "TRADING".into()),
        })
    })?;

    let mut out = Vec::new();
    for r in rows {
        out.push(r?);
    }
    Ok(out)
}

/// 原子更新标的状态并记录审计日志
pub fn update_symbol_state(
    conn: &Connection,
    symbol: &str,
    new_state: SymbolState,
    reason: &str,
    now: DateTime<Utc>,
) -> Result<()> {
    let now_str = now.to_rfc3339();

    // 审计日志需要 from_state, 先取旧状态
    let from_state: Option<String> = conn
        .query_row("SELECT state FROM symbols WHERE symbol=?1", [symbol], |r| {
            r.get(0)
        })
        .ok();

    conn.execute(
        "UPDATE symbols SET state=?1, state_since=?2 WHERE symbol=?3",
        params![new_state.as_str(), now_str, symbol],
    )?;

    // 状态转移审计 —— 表名与字段对齐 Python `universe/db.py:100/165`。
    // 此前写的是**不存在的** `state_transitions` 表 (字段名也不同), 且错误被
    // `let _ =` 吞掉 → 状态机所有转移记录静默丢失 (表里 322 行全是 Python 时代留下的)。
    conn.execute(
        "CREATE TABLE IF NOT EXISTS state_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT, from_state TEXT, to_state TEXT, reason TEXT, timestamp TEXT
        )",
        [],
    )?;
    conn.execute(
        "INSERT INTO state_log (symbol, from_state, to_state, reason, timestamp)
         VALUES (?1, ?2, ?3, ?4, ?5)",
        params![
            symbol,
            from_state.unwrap_or_default(),
            new_state.as_str(),
            reason,
            now_str
        ],
    )?;

    Ok(())
}

/// Read the completion stamp without creating a database table.
fn has_rotation_kv(conn: &Connection) -> Result<bool> {
    Ok(conn.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='kv')",
        [],
        |r| r.get(0),
    )?)
}

pub fn get_last_rotation_date(conn: &Connection) -> Result<Option<String>> {
    if !has_rotation_kv(conn)? {
        return Ok(None);
    }

    let mut stmt = conn.prepare("SELECT v FROM kv WHERE k='last_rotation_date'")?;
    let mut rows = stmt.query([])?;
    if let Some(r) = rows.next()? {
        Ok(r.get(0)?)
    } else {
        Ok(None)
    }
}

pub fn set_last_rotation_date(conn: &Connection, date_str: &str) -> Result<()> {
    conn.execute(
        "INSERT OR REPLACE INTO kv (k, v) VALUES ('last_rotation_date', ?1)",
        params![date_str],
    )?;
    Ok(())
}

const PENDING_ROTATION_KEY: &str = "rust_rotation_bridge_pending_v1";

fn validate_pending(conn: &Connection, report: &RotationReport) -> Result<()> {
    anyhow::ensure!(
        report.due && report.converged && !report.production_after.is_empty(),
        "invalid pending rotation decision"
    );
    NaiveDate::parse_from_str(&report.today, "%Y-%m-%d")?;
    let mut target = report.target_pool.clone();
    target.sort();
    target.dedup();
    let actual: Vec<_> = get_all_symbols(conn)?
        .into_iter()
        .filter(|s| s.state == SymbolState::Production)
        .map(|s| s.symbol)
        .collect();
    anyhow::ensure!(
        target == report.production_after && actual == report.production_after,
        "pending rotation pool changed; refusing to bridge a different decision"
    );
    anyhow::ensure!(
        get_last_rotation_date(conn)? == report.last_rotation_date,
        "rotation completion baseline changed"
    );
    Ok(())
}

/// Commit a frozen registry decision; the trading-pool caller must acknowledge it later.
pub fn run_rotation(
    conn: &Connection,
    today_date: NaiveDate,
    force: bool,
    vol_percentile_map: Option<&HashMap<String, f64>>,
) -> Result<RotationReport> {
    let tx = conn.unchecked_transaction()?;
    tx.execute(
        "CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY,v TEXT)",
        [],
    )?;
    let report = run_rotation_inner(&tx, today_date, force, vol_percentile_map, true)?;
    tx.commit()?;
    Ok(report)
}

/// Pure database reads: no preview transaction writes or schema creation.
pub fn preview_rotation(
    conn: &Connection,
    today_date: NaiveDate,
    force: bool,
    vol_percentile_map: Option<&HashMap<String, f64>>,
) -> Result<RotationReport> {
    run_rotation_inner(conn, today_date, force, vol_percentile_map, false)
}

/// Called only after the exact trading-pool transaction has succeeded.
pub fn complete_rotation_bridge(conn: &Connection, report: &RotationReport) -> Result<()> {
    let tx = conn.unchecked_transaction()?;
    validate_pending(&tx, report)?;
    let raw: String = tx.query_row(
        "SELECT v FROM kv WHERE k=?1",
        [PENDING_ROTATION_KEY],
        |row| row.get(0),
    )?;
    anyhow::ensure!(
        raw == serde_json::to_string(report)?,
        "pending rotation identity changed"
    );
    set_last_rotation_date(&tx, &report.today)?;
    tx.execute("DELETE FROM kv WHERE k=?1", [PENDING_ROTATION_KEY])?;
    tx.commit()?;
    Ok(())
}

/// 执行状态机轮换 (对应 Python _check_rotation + step4_rotate)
fn run_rotation_inner(
    conn: &Connection,
    today_date: NaiveDate,
    force: bool,
    vol_percentile_map: Option<&HashMap<String, f64>>,
    apply: bool,
) -> Result<RotationReport> {
    let cfg = AssetScoreV2Config::default();
    let today_str = today_date.format("%Y-%m-%d").to_string();
    let last_date_str = get_last_rotation_date(conn)?;
    let pending: Option<String> = if has_rotation_kv(conn)? {
        conn.query_row("SELECT v FROM kv WHERE k=?1", [PENDING_ROTATION_KEY], |r| {
            r.get(0)
        })
        .optional()?
    } else {
        None
    };
    if let Some(raw) = pending {
        let report: RotationReport = serde_json::from_str(&raw)?;
        validate_pending(conn, &report)?;
        anyhow::ensure!(
            NaiveDate::parse_from_str(&report.today, "%Y-%m-%d")? <= today_date,
            "pending rotation date is in the future"
        );
        println!("  [ROTATION] Pending bridge: retry the frozen decision without rescoring");
        return Ok(report);
    }

    let mut elapsed = 9999;
    if let Some(ref l_str) = last_date_str {
        if let Ok(d) = NaiveDate::parse_from_str(l_str, "%Y-%m-%d") {
            elapsed = (today_date - d).num_days();
        }
    }

    let due = force || (elapsed >= cfg.rotation_days);
    let all_symbols = get_all_symbols(conn)?;
    let states_map: HashMap<String, SymbolState> = all_symbols
        .iter()
        .map(|s| (s.symbol.clone(), s.state))
        .collect();

    let prod_before: Vec<String> = all_symbols
        .iter()
        .filter(|s| s.state == SymbolState::Production)
        .map(|s| s.symbol.clone())
        .collect();

    if !due {
        return Ok(RotationReport {
            today: today_str,
            due: false,
            elapsed_days: elapsed,
            last_rotation_date: last_date_str,
            target_pool: Vec::new(),
            production_before: prod_before.clone(),
            production_after: prod_before,
            changes: Vec::new(),
            converged: false,
        });
    }

    // 计算三层 AssetScore 选股 (候选池 pool_size = 50)
    let mut v2_cfg = cfg.clone();
    v2_cfg.pool_size = 50;
    let scored_assets =
        compute_asset_scores(conn, &today_str, None, Some(&v2_cfg), vol_percentile_map)
            .context("v2 选股计算失败")?;

    // 剔除处于 DECAY 或 QUARANTINE 的标的
    let eligible: Vec<&ScoredAsset> = scored_assets
        .iter()
        .filter(|a| {
            let st = states_map
                .get(&a.symbol)
                .copied()
                .unwrap_or(SymbolState::Unseen);
            st.is_promotable()
        })
        .collect();

    let target_assets = eligible
        .into_iter()
        .take(cfg.production_pool_size)
        .collect::<Vec<_>>();
    let target_syms: Vec<String> = target_assets.iter().map(|a| a.symbol.clone()).collect();
    let target_set: HashSet<&str> = target_syms.iter().map(|s| s.as_str()).collect();

    anyhow::ensure!(
        !target_syms.is_empty(),
        "empty rotation target; existing production pool retained"
    );
    let now_utc = Utc::now();
    let mut changes = Vec::new();

    // 1. 现生产 ∉ 目标池 → 降回 SHADOW
    for sym in &prod_before {
        if !target_set.contains(sym.as_str()) {
            if apply {
                update_symbol_state(
                    conn,
                    sym,
                    SymbolState::Shadow,
                    &format!("v2轮换: 跌出目标池 Top{}", cfg.production_pool_size),
                    now_utc,
                )?;
            }
            changes.push(RotationChange {
                action: "replace_out".to_string(),
                symbol_out: Some(sym.clone()),
                symbol_in: None,
                reason: format!("v2轮换跌出 Top{}", cfg.production_pool_size),
            });
            println!("  [ROTATION] {} PRODUCTION → SHADOW (跌出目标池)", sym);
        }
    }

    // 2. 目标池中非生产者 → 晋升 PRODUCTION (排除 non-promotable)
    for asset in &target_assets {
        let sym = &asset.symbol;
        let st = states_map.get(sym).copied().unwrap_or(SymbolState::Unseen);
        if st.is_promotable() && st != SymbolState::Production {
            if apply {
                update_symbol_state(
                    conn,
                    sym,
                    SymbolState::Production,
                    &format!(
                        "v2轮换: 进入目标池 Top{} (L_score={:.1})",
                        cfg.production_pool_size, asset.l_score
                    ),
                    now_utc,
                )?;
            }
            changes.push(RotationChange {
                action: "promote_in".to_string(),
                symbol_out: None,
                symbol_in: Some(sym.clone()),
                reason: format!(
                    "v2轮换进入 Top{} (L_score={:.1})",
                    cfg.production_pool_size, asset.l_score
                ),
            });
            println!(
                "  [ROTATION] {} {:?} → PRODUCTION (L_score={:.1})",
                sym, st, asset.l_score
            );
        }
    }

    // 3. 复核收敛性
    let prod_after: Vec<String> = if apply {
        get_all_symbols(conn)?
            .into_iter()
            .filter(|s| s.state == SymbolState::Production)
            .map(|s| s.symbol)
            .collect()
    } else {
        let mut proposed = target_syms.clone();
        proposed.sort();
        proposed
    };

    let after_set: HashSet<&str> = prod_after.iter().map(|s| s.as_str()).collect();
    let converged = after_set == target_set;

    if converged {
        println!(
            "  [ROTATION] Registry converged; waiting for the trading pool commit before stamping"
        );
    } else {
        eprintln!(
            "  [ROTATION] ⚠ 未完全收敛 (目标 {} 个 vs 实际 {} 个)",
            target_set.len(),
            after_set.len()
        );
    }

    let report = RotationReport {
        today: today_str,
        due: true,
        elapsed_days: elapsed,
        last_rotation_date: last_date_str,
        target_pool: target_syms,
        production_before: prod_before,
        production_after: prod_after,
        changes,
        converged,
    };
    if converged && apply {
        conn.execute(
            "INSERT INTO kv(k,v) VALUES(?1,?2)",
            params![PENDING_ROTATION_KEY, serde_json::to_string(&report)?],
        )?;
    }
    Ok(report)
}

// ============================================================
// 轮换收尾三件套 — Python run_daily 同源移植 (T-OPS-06 接管前置, 2026-09-29)
//   1. 未收敛告警     : run_daily.step4_rotate 的 Telegram error (防池子静默冻结)
//   2. 面包度门禁镜像 : step46_breadth_gate 的 universe.db kv 写入 + 周报推送
//   3. 选股日报       : step5_report → universe/report.py
// 背景: rotate 未上 cron 前这三步由 Python run_daily 兜底; xnlh-ops rotate 一旦接管,
//   缺失即等于生产行为回退 (无告警 / 门禁 kv 断更 / 日报消失) — 故在此补齐。
// ============================================================

/// 未收敛告警文案 (Telegram HTML)。
/// Python step4_rotate: 未收敛 → 不盖章 + TelegramAlert().error。
/// Rust registry::run_rotation 此前只 eprintln, 无告警通道 → 补齐。
pub fn rotation_alert_message(rep: &RotationReport) -> String {
    let fmt = |v: &[String]| {
        if v.is_empty() {
            "-".to_string()
        } else {
            v.join(", ")
        }
    };
    format!(
        "🚨 <b>选股轮换未收敛</b> ({date})
\
         生产池(前): {before}
\
         v2 目标池: {target}
\
         生产池(后): {after}
\
         调整项: {n} 项
\
         已跳过盖章 (不写 last_rotation_date), 防止静默冻结; 选股 cron 为周频, \
         下次自动尝试 = 下周二 12:15 UTC, 如需立即重试请手动运行 rotate --force。",
        date = rep.today,
        before = fmt(&rep.production_before),
        target = fmt(&rep.target_pool),
        after = fmt(&rep.production_after),
        n = rep.changes.len(),
    )
}

/// 面包度门禁镜像结果
#[derive(Debug, Clone, PartialEq)]
pub enum BreadthMirrorOutcome {
    /// 已把引擎侧状态镜像进 universe.db kv (state != FAIL)
    Mirrored { state: String, day: Option<String> },
    /// fail-closed: 未覆盖 kv (引擎侧无状态 / 判定 FAIL)
    Skipped { reason: String },
}

/// 把引擎侧 breadth_gate_state (trading_log.db shadow_state, 由 xnlh-ops breadth --write
/// 每日 07:15 写入; 引擎 gate.rs 每周期读取的正是这个键) 镜像到 universe.db kv —
/// 对应 Python step46_breadth_gate 的 kv 写入 + breadth_gate_judged_at 时间戳。
/// fail-closed: 引擎侧无状态或判定 FAIL 时不覆盖 kv (Python 同款语义)。
pub fn mirror_breadth_gate_state(
    universe_conn: &Connection,
    trading_conn: &Connection,
    now: DateTime<Utc>,
) -> Result<BreadthMirrorOutcome> {
    let raw: Option<String> = trading_conn
        .query_row(
            "SELECT value FROM shadow_state WHERE key='breadth_gate_state'",
            [],
            |r| r.get(0),
        )
        .ok();
    let raw = match raw {
        Some(v) if !v.trim().is_empty() => v,
        _ => {
            return Ok(BreadthMirrorOutcome::Skipped {
                reason: "引擎侧无 breadth_gate_state (breadth --write 未跑过?)".to_string(),
            })
        }
    };
    let parsed: serde_json::Value = serde_json::from_str(&raw)
        .context("breadth_gate_state JSON 解析失败 (shadow_state 内容损坏?)")?;
    let state = parsed
        .get("state")
        .and_then(|s| s.as_str())
        .unwrap_or("")
        .to_string();
    if state.is_empty() || state == "FAIL" {
        return Ok(BreadthMirrorOutcome::Skipped {
            reason: format!(
                "门禁状态 = {} — fail-closed, 不覆盖 universe.db kv",
                if state.is_empty() { "缺失" } else { "FAIL" }
            ),
        });
    }
    let day = parsed
        .get("day")
        .and_then(|d| d.as_str())
        .map(|s| s.to_string());
    universe_conn.execute(
        "INSERT OR REPLACE INTO kv (k, v) VALUES ('breadth_gate_state', ?1)",
        params![&raw],
    )?;
    universe_conn.execute(
        "INSERT OR REPLACE INTO kv (k, v) VALUES ('breadth_gate_judged_at', ?1)",
        params![now.to_rfc3339()],
    )?;
    Ok(BreadthMirrorOutcome::Mirrored { state, day })
}

/// 面包度门禁周报文案 (Telegram HTML) — 对应 Python step46 的推送格式。
/// 入参为引擎侧 breadth_gate_state JSON 原文字符串 (与 universe.db kv 同款)。
pub fn breadth_gate_weekly_message(state_json: &str) -> String {
    let v: serde_json::Value = match serde_json::from_str(state_json) {
        Ok(v) => v,
        Err(_) => return "📊 <b>面包度门禁周二判定</b>\n状态解析失败 — 请人工检查".to_string(),
    };
    let s = |key: &str| -> String {
        v.get(key)
            .and_then(|x| x.as_str())
            .unwrap_or("-")
            .to_string()
    };
    let pct = |key: &str| match v.get(key).and_then(|x| x.as_f64()) {
        Some(x) => format!("{:.0}%", x * 100.0),
        None => "-".to_string(),
    };
    let state = s("state");
    let drop_pp = match v.get("drop_pp").and_then(|x| x.as_f64()) {
        Some(x) => format!("{:+.0}pp", x),
        None => "-".to_string(),
    };
    let mut lines = vec![
        "📊 <b>面包度门禁周二判定</b>".to_string(),
        format!("检查日: {} (数据截止 {})", s("day"), s("asof")),
        format!(
            "B_now = {} (7天前 {}, 变化 {})",
            pct("b_now"),
            pct("b_ref_7d"),
            drop_pp
        ),
        format!(
            "状态: <b>{}</b>",
            if state == "ON" {
                "🚨 ON (开仓窗关)"
            } else {
                "✅ OFF (开仓窗正常)"
            }
        ),
    ];
    if let Some(c) = v.get("cycle") {
        let trigger = c.get("trigger").and_then(|x| x.as_str()).unwrap_or("-");
        let min_b = match c.get("min_b").and_then(|x| x.as_f64()) {
            Some(b) => format!("{:.0}%", b * 100.0),
            None => "-".to_string(),
        };
        lines.push(format!(
            "活跃周期: 自 {} 触发 (周期最低 B={})",
            trigger, min_b
        ));
    }
    if v.get("needs_human")
        .and_then(|x| x.as_bool())
        .unwrap_or(false)
    {
        lines.push("⚠ <b>活跃超 7 天无恢复 — \"门禁只保一次\" 到期, 需人工重判</b>".to_string());
    }
    lines.join("\n")
}

/// 选股日报分组计数 (对应 Python save_daily_report 的列)
#[derive(Debug, Clone, Default, PartialEq)]
pub struct DailyReportCounts {
    pub production: usize,
    pub shadow: usize,
    /// Python report.py 从未写入该键 (恒 0) — 保留同源行为, 不顺手"修正"
    pub watch: usize,
    pub decay: usize,
    pub quarantine: usize,
}

struct LatestScore {
    quality_score: f64,
    quality_trend: f64,
    lifecycle: String,
    trend_scores: String,
    lifecycle_reason: String,
    score_breakdown: String,
}

struct LatestEval30 {
    pf: f64,
    expectancy: f64,
    trades: i64,
    win_rate: f64,
}

/// 生成选股日报 — 对应 Python universe/report.py:generate_daily_report
/// (生命周期分组 + 池状态分组 + 当日状态变化 + 轮换参数), 并落库 daily_reports。
/// 返回 (文本, 分组计数)。
pub fn generate_daily_report(conn: &Connection, date: &str) -> Result<(String, DailyReportCounts)> {
    // --- 1. 基础数据 (与 Python get_all_symbols / get_latest_scores / get_latest_eval 同口径) ---
    let mut syms: Vec<(String, String)> = Vec::new();
    {
        let mut stmt = conn.prepare("SELECT symbol, state FROM symbols ORDER BY symbol")?;
        let rows = stmt.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))?;
        for r in rows {
            syms.push(r?);
        }
    }

    let mut scores: HashMap<String, LatestScore> = HashMap::new();
    {
        let mut stmt = conn.prepare(
            "SELECT symbol, quality_score, quality_trend, lifecycle, trend_scores, \
                    lifecycle_reason, score_breakdown \
             FROM asset_scores \
             WHERE (symbol, eval_date) IN ( \
                 SELECT symbol, MAX(eval_date) FROM asset_scores GROUP BY symbol)",
        )?;
        let rows = stmt.query_map([], |r| {
            Ok((
                r.get::<_, String>(0)?,
                LatestScore {
                    quality_score: r.get::<_, Option<f64>>(1)?.unwrap_or(0.0),
                    quality_trend: r.get::<_, Option<f64>>(2)?.unwrap_or(0.0),
                    lifecycle: r
                        .get::<_, Option<String>>(3)?
                        .unwrap_or_else(|| "UNKNOWN".into()),
                    trend_scores: r.get::<_, Option<String>>(4)?.unwrap_or_default(),
                    lifecycle_reason: r.get::<_, Option<String>>(5)?.unwrap_or_default(),
                    score_breakdown: r.get::<_, Option<String>>(6)?.unwrap_or_default(),
                },
            ))
        })?;
        for r in rows {
            let (sym, sc) = r?;
            scores.insert(sym, sc);
        }
    }

    let mut evals30: HashMap<String, LatestEval30> = HashMap::new();
    {
        let mut stmt = conn.prepare(
            "SELECT r.symbol, r.pf, r.expectancy, r.trades, r.win_rate \
             FROM rolling_eval r \
             WHERE r.window='30D' AND r.eval_date=( \
                 SELECT MAX(eval_date) FROM rolling_eval r2 WHERE r2.symbol=r.symbol)",
        )?;
        let rows = stmt.query_map([], |r| {
            Ok((
                r.get::<_, String>(0)?,
                LatestEval30 {
                    pf: r.get::<_, Option<f64>>(1)?.unwrap_or(0.0),
                    expectancy: r.get::<_, Option<f64>>(2)?.unwrap_or(0.0),
                    trades: r.get::<_, Option<i64>>(3)?.unwrap_or(0),
                    win_rate: r.get::<_, Option<f64>>(4)?.unwrap_or(0.0),
                },
            ))
        })?;
        for r in rows {
            let (sym, ev) = r?;
            evals30.insert(sym, ev);
        }
    }

    // --- 2. 行渲染 (与 Python _format_symbol_line 同格式) ---
    let symbol_line = |symbol: &str| -> String {
        let stock = symbol.replace("USDT", "");
        let (q, g, lc, trend_str, breakdown) = match scores.get(symbol) {
            Some(s) => (
                s.quality_score,
                s.quality_trend,
                s.lifecycle.clone(),
                s.trend_scores.clone(),
                s.score_breakdown.clone(),
            ),
            None => (0.0, 0.0, "???".to_string(), String::new(), String::new()),
        };
        let stats = match evals30.get(symbol) {
            Some(e) => format!(
                "PF={:.2} Exp={:+.2}% T={} WR={:.0}%",
                e.pf, e.expectancy, e.trades, e.win_rate
            ),
            None => "no data".to_string(),
        };
        let breakdown_short: String = breakdown.chars().take(70).collect();
        format!(
            "  {:<16} Q={:>5.1}  G={:>+5.1}  [{:<8}]  Scores: {:<30}  {}  [{}]",
            stock, q, g, lc, trend_str, stats, breakdown_short
        )
    };

    // --- 3. 生命周期分组 (Python lifecycle_groups 同序) ---
    let mut groups: Vec<(String, Vec<String>)> = vec![
        ("RISING".into(), vec![]),
        ("MATURE".into(), vec![]),
        ("EMERGING".into(), vec![]),
        ("DECAYING".into(), vec![]),
        ("WEAK".into(), vec![]),
        ("UNKNOWN".into(), vec![]),
    ];
    for (sym, _st) in &syms {
        let lc = match scores.get(sym) {
            Some(s) if !s.lifecycle.is_empty() => s.lifecycle.clone(),
            _ => "UNKNOWN".to_string(),
        };
        match groups.iter_mut().find(|(k, _)| *k == lc) {
            Some((_, v)) => v.push(sym.clone()),
            // Python 对未知 lifecycle 会新建分组, 但 emoji 字典查不到会 KeyError;
            // Rust 侧选择不崩 (已知差异, 见 T-OPS-07 登记)
            None => groups.push((lc, vec![sym.clone()])),
        }
    }
    for (_, v) in groups.iter_mut() {
        v.sort_by(|a, b| {
            let sa = scores.get(a).map(|s| s.quality_score).unwrap_or(0.0);
            let sb = scores.get(b).map(|s| s.quality_score).unwrap_or(0.0);
            sb.partial_cmp(&sa).unwrap_or(std::cmp::Ordering::Equal)
        });
    }

    // --- 4. 拼装正文 ---
    let bar = "=".repeat(90);
    let thin = "─".repeat(90);
    let mut lines: Vec<String> = Vec::new();
    lines.push(bar.clone());
    lines.push(format!("  DAILY UNIVERSE REPORT v2 — {}", date));
    lines.push(format!(
        "  Total symbols: {}  |  Frozen Strategy + Adaptive Universe",
        syms.len()
    ));
    lines.push(bar.clone());

    lines.push(format!("\n{}", thin));
    lines.push("  ASSET LIFECYCLE MATRIX".to_string());
    lines.push(thin.clone());
    lines.push("    Quality Score".to_string());
    lines.push("        High ↑     ② Mature/Rising    ① Decaying".to_string());
    lines.push("        Mid  │   ⭐ RISING / Emerging    Decaying/Weak".to_string());
    lines.push("        Low  ↓   Emerging              Weak".to_string());
    lines.push(format!("               {}→ Trend", "─".repeat(20)));
    lines.push("               Negative          Positive".to_string());

    for (lc, members) in &groups {
        if members.is_empty() {
            continue;
        }
        let emoji = match lc.as_str() {
            "RISING" => "⭐",
            "MATURE" => "✓",
            "EMERGING" => "↗",
            "DECAYING" => "↘",
            "WEAK" => "✗",
            _ => "?",
        };
        lines.push(format!("\n  {} {} ({}):", emoji, lc, members.len()));
        for sym in members {
            lines.push(symbol_line(sym));
            if let Some(s) = scores.get(sym) {
                if !s.lifecycle_reason.is_empty() {
                    lines.push(format!("                    └─ {}", s.lifecycle_reason));
                }
            }
        }
    }

    lines.push(format!("\n{}", thin));
    lines.push("  POOL STATUS".to_string());
    lines.push(thin.clone());

    let mut counts = DailyReportCounts::default();
    for state in [
        "PRODUCTION",
        "SHADOW",
        "QUALIFIED",
        "UNSEEN",
        "DECAY",
        "QUARANTINE",
    ] {
        let members: Vec<&String> = syms
            .iter()
            .filter(|(_, st)| st == state)
            .map(|(s, _)| s)
            .collect();
        if members.is_empty() {
            continue;
        }
        match state {
            "PRODUCTION" => counts.production = members.len(),
            "SHADOW" => counts.shadow = members.len(),
            "DECAY" => counts.decay = members.len(),
            "QUARANTINE" => counts.quarantine = members.len(),
            _ => {}
        }
        lines.push(format!("\n  {} ({}):", state, members.len()));
        let mut sorted = members.clone();
        sorted.sort_by(|a, b| {
            let sa = scores.get(*a).map(|s| s.quality_score).unwrap_or(0.0);
            let sb = scores.get(*b).map(|s| s.quality_score).unwrap_or(0.0);
            sb.partial_cmp(&sa).unwrap_or(std::cmp::Ordering::Equal)
        });
        for sym in sorted {
            lines.push(symbol_line(sym));
        }
    }

    lines.push(format!("\n{}", thin));
    lines.push("  RECENT STATE CHANGES:".to_string());
    lines.push(thin.clone());
    {
        let mut stmt = conn.prepare(
            "SELECT symbol, from_state, to_state, reason FROM state_log \
             WHERE id IN (SELECT MAX(id) FROM state_log GROUP BY symbol) \
               AND substr(timestamp,1,10)=?1 \
             ORDER BY timestamp",
        )?;
        let rows = stmt.query_map([date], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, Option<String>>(1)?.unwrap_or_else(|| "-".into()),
                r.get::<_, Option<String>>(2)?.unwrap_or_else(|| "-".into()),
                r.get::<_, Option<String>>(3)?.unwrap_or_default(),
            ))
        })?;
        let mut n_changes = 0usize;
        for r in rows {
            let (sym, from, to, reason) = r?;
            let stock = sym.replace("USDT", "");
            lines.push(format!("  {:<16} {} → {}  ({})", stock, from, to, reason));
            n_changes += 1;
        }
        if n_changes == 0 {
            lines.push("  (no changes today)".to_string());
        }
    }

    lines.push(format!("\n{}", thin));
    lines.push("  ROTATION PARAMETERS:".to_string());
    lines.push(thin.clone());
    lines.push("  Eval frequency: weekly".to_string());
    lines.push("  Replacement margin: +10 points".to_string());
    lines.push("  Consecutive confirm: 2 evals".to_string());
    lines.push("  Exit score floor: 45".to_string());
    lines.push(
        "  Lifecycle priority: RISING > MATURE > EMERGING > NEW > DECAYING > WEAK > QUARANTINE"
            .to_string(),
    );

    lines.push(format!("\n{}", bar));
    let content = lines.join("\n");

    // --- 5. 落库 (与 Python save_daily_report 同表同列) ---
    conn.execute(
        "CREATE TABLE IF NOT EXISTS daily_reports ( \
            report_date TEXT PRIMARY KEY, content TEXT, production_count INTEGER, \
            shadow_count INTEGER, watch_count INTEGER, decay_count INTEGER, \
            quarantine_count INTEGER)",
        [],
    )?;
    conn.execute(
        "INSERT OR REPLACE INTO daily_reports \
            (report_date, content, production_count, shadow_count, watch_count, \
             decay_count, quarantine_count) \
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
        params![
            date,
            &content,
            counts.production as i64,
            counts.shadow as i64,
            counts.watch as i64,
            counts.decay as i64,
            counts.quarantine as i64,
        ],
    )?;

    Ok((content, counts))
}

/// Telegram 推送版选股日报摘要 — 全文约 50KB 远超 Telegram 4096 字符上限,
/// 只保留头部 / 生命周期分组行 / POOL STATUS / RECENT STATE CHANGES, 超长即截断。
pub fn universe_report_push_message(content: &str, counts: &DailyReportCounts) -> String {
    let mut out: Vec<String> = Vec::new();
    let mut keep = false;
    for line in content.lines() {
        let t = line.trim();
        let is_group_header = t.ends_with("):")
            && (t.contains("RISING")
                || t.contains("MATURE")
                || t.contains("EMERGING")
                || t.contains("DECAYING")
                || t.contains("WEAK")
                || t.contains("UNKNOWN")
                || t.starts_with("PRODUCTION")
                || t.starts_with("SHADOW")
                || t.starts_with("QUALIFIED")
                || t.starts_with("UNSEEN")
                || t.starts_with("DECAY")
                || t.starts_with("QUARANTINE"));
        // 头部 / 分组行恒留; POOL STATUS 与 RECENT STATE CHANGES 两个小节整段留
        // (clippy::if_same_then_else: 两个分支同为 push, 合并为单个布尔判定)
        let take = t.starts_with("DAILY UNIVERSE REPORT")
            || t.starts_with("Total symbols")
            || t.starts_with("POOL STATUS")
            || t.starts_with("RECENT STATE CHANGES")
            || is_group_header
            || (keep && !t.is_empty() && !t.starts_with("===") && !t.starts_with("──"));
        if take {
            out.push(line.to_string());
        }
        if t.starts_with("POOL STATUS") || t.starts_with("RECENT STATE CHANGES") {
            keep = true;
        }
        if t.starts_with("ROTATION PARAMETERS") {
            keep = false;
        }
        if out.join("\n").chars().count() > 3200 {
            out.push("…(已截断, 全文见 universe.db daily_reports)".to_string());
            break;
        }
    }
    let counts_line = format!(
        "[计数] production={} shadow={} decay={} quarantine={}",
        counts.production, counts.shadow, counts.decay, counts.quarantine
    );
    // HTML 转义会放大长度 (& < > 各 +4/+3/+3 字符), 必须按转义后的最终长度收敛,
    // 否则 Telegram 4096 上限仍会被撑破; 计数行永远保留 (只截正文行)。
    let render = |body: &[String]| -> String {
        let mut full = body.join("\n");
        if !full.is_empty() {
            full.push('\n');
        }
        full.push_str(&counts_line);
        format!("<pre>{}</pre>", html_escape(&full))
    };
    let mut msg = render(&out);
    while msg.chars().count() > 4000 && out.len() > 1 {
        out.pop();
        msg = render(&out);
    }
    msg
}

fn html_escape(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_symbol_state_promotable() {
        assert!(SymbolState::Unseen.is_promotable());
        assert!(SymbolState::Qualified.is_promotable());
        assert!(SymbolState::Shadow.is_promotable());
        assert!(SymbolState::Production.is_promotable());
        assert!(!SymbolState::Decay.is_promotable());
        assert!(!SymbolState::Quarantine.is_promotable());
    }

    #[test]
    fn test_update_symbol_state_writes_state_log() {
        // P0 回归: 此前 INSERT 的是**不存在的** state_transitions 表 (字段名也不同),
        // 且错误被 `let _ =` 吞掉 → 状态机所有转移记录静默丢失。
        // 现须落到 Python 同款 state_log (含 from_state)。
        let conn = rusqlite::Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE symbols (symbol TEXT PRIMARY KEY, state TEXT, state_since TEXT, \
             status TEXT);",
        )
        .unwrap();
        conn.execute(
            "INSERT INTO symbols VALUES ('XYZ-ARM', 'SHADOW', '', 'ACTIVE')",
            [],
        )
        .unwrap();

        update_symbol_state(
            &conn,
            "XYZ-ARM",
            SymbolState::Production,
            "v2 目标池入选",
            Utc::now(),
        )
        .unwrap();

        let (from, to, reason): (String, String, String) = conn
            .query_row(
                "SELECT from_state, to_state, reason FROM state_log",
                [],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
            )
            .unwrap();
        assert_eq!(from, "SHADOW", "from_state 应为转移前的状态");
        assert_eq!(to, "PRODUCTION");
        assert_eq!(reason, "v2 目标池入选");

        // 且 symbols 表本身也要更新
        let st: String = conn
            .query_row(
                "SELECT state FROM symbols WHERE symbol='XYZ-ARM'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(st, "PRODUCTION");
    }

    #[test]
    fn test_rotation_alert_message_contains_key_fields() {
        let rep = RotationReport {
            today: "2026-09-29".into(),
            due: true,
            elapsed_days: 14,
            last_rotation_date: Some("2026-09-15".into()),
            target_pool: vec!["XYZ-A".into(), "XYZ-B".into()],
            production_before: vec!["XYZ-C".into()],
            production_after: vec!["XYZ-A".into()],
            changes: vec![],
            converged: false,
        };
        let msg = rotation_alert_message(&rep);
        assert!(msg.contains("选股轮换未收敛"), "msg={}", msg);
        assert!(msg.contains("2026-09-29"));
        assert!(msg.contains("生产池(前): XYZ-C"));
        assert!(msg.contains("v2 目标池: XYZ-A, XYZ-B"));
        assert!(msg.contains("rotate --force"));
    }

    #[test]
    fn test_mirror_breadth_gate_state_mirror_and_fail_closed() {
        let uni = rusqlite::Connection::open_in_memory().unwrap();
        uni.execute_batch("CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT);")
            .unwrap();
        let trading = rusqlite::Connection::open_in_memory().unwrap();
        trading
            .execute_batch("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
            .unwrap();

        // 引擎侧无状态 → Skipped
        let out = mirror_breadth_gate_state(&uni, &trading, Utc::now()).unwrap();
        assert!(
            matches!(out, BreadthMirrorOutcome::Skipped { .. }),
            "{:?}",
            out
        );

        // FAIL → fail-closed, 不覆盖 kv
        trading
            .execute(
                "INSERT INTO shadow_state VALUES ('breadth_gate_state', ?1)",
                params![r#"{"state":"FAIL","reason":"insufficient data"}"#],
            )
            .unwrap();
        let out = mirror_breadth_gate_state(&uni, &trading, Utc::now()).unwrap();
        assert!(matches!(out, BreadthMirrorOutcome::Skipped { .. }));
        let kv_n: i64 = uni
            .query_row(
                "SELECT COUNT(*) FROM kv WHERE k='breadth_gate_state'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(kv_n, 0, "FAIL 不得覆盖 kv");

        // ON → 镜像 + judged_at 时间戳
        trading
            .execute(
                "INSERT OR REPLACE INTO shadow_state VALUES ('breadth_gate_state', ?1)",
                params![r#"{"state":"ON","day":"2026-09-29","b_now":0.4857,"drop_pp":-20.0}"#],
            )
            .unwrap();
        let out = mirror_breadth_gate_state(&uni, &trading, Utc::now()).unwrap();
        assert_eq!(
            out,
            BreadthMirrorOutcome::Mirrored {
                state: "ON".into(),
                day: Some("2026-09-29".into())
            }
        );
        let (has_state, has_judged): (i64, i64) = uni
            .query_row(
                "SELECT (SELECT COUNT(*) FROM kv WHERE k='breadth_gate_state'),                         (SELECT COUNT(*) FROM kv WHERE k='breadth_gate_judged_at')",
                [],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .unwrap();
        assert_eq!((has_state, has_judged), (1, 1));
    }

    #[test]
    fn test_breadth_gate_weekly_message_on_off_and_needs_human() {
        let json = r#"{"state":"ON","day":"2026-09-29","asof":"2026-09-29 12:00:00","b_now":0.4857,"b_ref_7d":0.6857,"drop_pp":-20.0,"new_trigger":true,"needs_human":true,"cycle":{"trigger":"2026-09-29","min_b":0.4857}}"#;
        let msg = breadth_gate_weekly_message(json);
        assert!(msg.contains("面包度门禁周二判定"), "{}", msg);
        assert!(msg.contains("检查日: 2026-09-29 (数据截止 2026-09-29 12:00:00)"));
        assert!(msg.contains("B_now = 49% (7天前 69%, 变化 -20pp)"));
        assert!(msg.contains("🚨 ON (开仓窗关)"));
        assert!(msg.contains("活跃周期: 自 2026-09-29 触发 (周期最低 B=49%)"));
        assert!(msg.contains("门禁只保一次"));

        let msg2 = breadth_gate_weekly_message(
            r#"{"state":"OFF","day":"2026-09-29","b_now":0.6,"b_ref_7d":0.62,"drop_pp":-2.0,"needs_human":false}"#,
        );
        assert!(msg2.contains("✅ OFF (开仓窗正常)"));
        assert!(!msg2.contains("活跃周期"));
        assert!(!msg2.contains("门禁只保一次"));
    }

    #[test]
    fn test_generate_daily_report_matches_python_shape() {
        let conn = rusqlite::Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE symbols (symbol TEXT PRIMARY KEY, state TEXT, state_since TEXT, status TEXT);
             CREATE TABLE asset_scores (symbol TEXT, eval_date TEXT, quality_score REAL,
                 quality_trend REAL, lifecycle TEXT, trend_scores TEXT, lifecycle_reason TEXT,
                 score_breakdown TEXT, final_score REAL, pf_30d REAL, expectancy_30d REAL,
                 decay_score REAL);
             CREATE TABLE rolling_eval (symbol TEXT, eval_date TEXT, window TEXT, trades INTEGER,
                 signal_count INTEGER, pf REAL, expectancy REAL, win_rate REAL, mdd REAL,
                 total_return REAL);
             CREATE TABLE state_log (id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT,
                 from_state TEXT, to_state TEXT, reason TEXT, timestamp TEXT);
             CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT);",
        )
        .unwrap();
        conn.execute(
            "INSERT INTO symbols VALUES ('XYZ-ARM','PRODUCTION','','ACTIVE')",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO symbols VALUES ('XYZ-NBIS','SHADOW','','ACTIVE')",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO symbols VALUES ('XYZ-KIOXIA','PRODUCTION','','ACTIVE')",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO asset_scores VALUES ('XYZ-ARM','2026-09-29',70.0,1.2,'RISING',             '70→71→72','中分+上升=候选','PF=0.77→14(25%)',70.0,0.77,-0.4,-1.0)",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO asset_scores VALUES ('XYZ-KIOXIA','2026-09-29',60.0,0.5,'EMERGING',             '60→60→61','低分+上升=涌现','PF=0.96→24(25%)',60.0,0.96,-0.03,0.0)",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO rolling_eval VALUES ('XYZ-ARM','2026-09-29','30D',8,10,0.77,-0.4,50.0,-5.0,1.0)",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO state_log (symbol, from_state, to_state, reason, timestamp)              VALUES ('XYZ-NBIS','UNIVERSE','PRODUCTION','v2轮换: 进入目标池 Top5 (L_score=77.2)',                     '2026-09-29T13:36:05.006829+00:00')",
            [],
        )
        .unwrap();

        let (content, counts) = generate_daily_report(&conn, "2026-09-29").unwrap();
        assert!(content.contains("DAILY UNIVERSE REPORT v2 — 2026-09-29"));
        assert!(content.contains("Total symbols: 3"));
        assert!(content.contains("⭐ RISING (1):"));
        assert!(content.contains("PRODUCTION (2):"));
        assert!(content.contains("SHADOW (1):"));
        // 分隔 = 16 字宽左对齐 + 1 个空格 (与 Python f"  {stock:<16s} {from} → {to}" 一致)
        assert!(
            content.contains("XYZ-NBIS         UNIVERSE → PRODUCTION"),
            "{}",
            content
        );
        assert!(content.contains(
            "Lifecycle priority: RISING > MATURE > EMERGING > NEW > DECAYING > WEAK > QUARANTINE"
        ));
        // 行格式与 Python _format_symbol_line 逐字段一致
        assert!(
            content.contains("Q= 70.0  G= +1.2  [RISING  ]"),
            "{}",
            content
        );
        assert!(content.contains("PF=0.77 Exp=-0.40% T=8 WR=50%"));
        assert_eq!(counts.production, 2);
        assert_eq!(counts.shadow, 1);
        assert_eq!(counts.watch, 0, "Python 同源: watch 恒 0");
        let n: i64 = conn
            .query_row(
                "SELECT COUNT(*) FROM daily_reports WHERE report_date='2026-09-29'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(n, 1, "须落库 daily_reports");
    }

    #[test]
    fn test_universe_report_push_message_truncates_and_escapes() {
        let mut content = String::from(
            "==========================================================================================\n             \x20 DAILY UNIVERSE REPORT v2 — 2026-09-29\n             \x20 Total symbols: 119  |  Frozen Strategy + Adaptive Universe\n             ------------------------------------------------------------------------------------------\n             \x20 POOL STATUS\n             ------------------------------------------------------------------------------------------\n             \x20 PRODUCTION (5):\n             \x20 XYZ-ARM          Q= 17.8  G= -4.2  [WEAK     ]  Scores: x  PF=0.77 Exp=-0.40% T=8 WR=50%\n             ------------------------------------------------------------------------------------------\n             \x20 RECENT STATE CHANGES:\n             ------------------------------------------------------------------------------------------\n             \x20 XYZ-NBIS         UNIVERSE → PRODUCTION  (v2轮换: 进入目标池 Top5 (L_score=77.2))\n",
        );
        // 追加大量噪声行 (含待转义尖括号) 验证截断
        for i in 0..500 {
            content.push_str(&format!("  noise {} <tag>\n", i));
        }
        content.push_str("ROTATION PARAMETERS:\n");
        let counts = DailyReportCounts {
            production: 5,
            shadow: 14,
            watch: 0,
            decay: 0,
            quarantine: 1,
        };
        let msg = universe_report_push_message(&content, &counts);
        assert!(msg.starts_with("<pre>"));
        assert!(msg.contains("&lt;tag&gt;"), "HTML 须转义");
        assert!(msg.contains("production=5 shadow=14 decay=0 quarantine=1"));
        assert!(
            msg.chars().count() < 4096,
            "Telegram 上限 4096, 实际 {}",
            msg.chars().count()
        );
    }
}
