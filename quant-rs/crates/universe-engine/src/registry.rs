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
use rusqlite::{params, Connection};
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
    let _ = conn.execute(
        "CREATE TABLE IF NOT EXISTS state_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT, from_state TEXT, to_state TEXT, reason TEXT, timestamp TEXT
        )",
        [],
    );
    let _ = conn.execute(
        "INSERT INTO state_log (symbol, from_state, to_state, reason, timestamp)
         VALUES (?1, ?2, ?3, ?4, ?5)",
        params![
            symbol,
            from_state.unwrap_or_default(),
            new_state.as_str(),
            reason,
            now_str
        ],
    );

    Ok(())
}

/// 确保 kv 表存在并读取 last_rotation_date
pub fn get_last_rotation_date(conn: &Connection) -> Result<Option<String>> {
    conn.execute(
        "CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)",
        [],
    )?;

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

/// 执行状态机轮换 (对应 Python _check_rotation + step4_rotate)
pub fn run_rotation(
    conn: &Connection,
    today_date: NaiveDate,
    force: bool,
    vol_percentile_map: Option<&HashMap<String, f64>>,
) -> Result<RotationReport> {
    let cfg = AssetScoreV2Config::default();
    let today_str = today_date.format("%Y-%m-%d").to_string();
    let last_date_str = get_last_rotation_date(conn)?;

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

    let now_utc = Utc::now();
    let mut changes = Vec::new();

    // 1. 现生产 ∉ 目标池 → 降回 SHADOW
    for sym in &prod_before {
        if !target_set.contains(sym.as_str()) {
            update_symbol_state(
                conn,
                sym,
                SymbolState::Shadow,
                &format!("v2轮换: 跌出目标池 Top{}", cfg.production_pool_size),
                now_utc,
            )?;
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
    let after_symbols = get_all_symbols(conn)?;
    let prod_after: Vec<String> = after_symbols
        .iter()
        .filter(|s| s.state == SymbolState::Production)
        .map(|s| s.symbol.clone())
        .collect();

    let after_set: HashSet<&str> = prod_after.iter().map(|s| s.as_str()).collect();
    let converged = after_set == target_set;

    if converged {
        set_last_rotation_date(conn, &today_str)?;
        println!(
            "  [ROTATION] ✅ 生产池与 v2 目标池收敛一致, 更新 last_rotation_date={}",
            today_str
        );
    } else {
        eprintln!(
            "  [ROTATION] ⚠ 未完全收敛 (目标 {} 个 vs 实际 {} 个)",
            target_set.len(),
            after_set.len()
        );
    }

    Ok(RotationReport {
        today: today_str,
        due: true,
        elapsed_days: elapsed,
        last_rotation_date: last_date_str,
        target_pool: target_syms,
        production_before: prod_before,
        production_after: prod_after,
        changes,
        converged,
    })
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
}
