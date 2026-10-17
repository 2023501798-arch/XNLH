use anyhow::{Context, Result};
use quant_core::ClientOrderId;
use rusqlite::{params, Connection, OpenFlags};
use serde::Deserialize;
use std::collections::{BTreeSet, HashMap};
use std::path::Path;

#[derive(Deserialize, Debug, Clone)]
pub struct RawPosition {
    pub coin: String,
    pub szi: String,
    #[serde(rename = "entryPx")]
    pub entry_px: Option<String>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct LocalPosition {
    pub symbol: String,
    pub quantity: f64,
    pub entry_price: f64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProtectionStatus {
    /// 充分有效保护，且 CLOID 与本地预期一致，归属已证实
    OwnedMatch,
    /// 充分有效保护，但本地缺少凭据或 CLOID 未提供，归属未知
    UnknownAttribution,
    /// 明确缺少保护（无合格止损单、覆盖不足、方向错误、条件错误等）
    MissingProtection,
}

#[derive(Debug, Clone, PartialEq)]
pub struct PositionProtectionReport {
    pub symbol: String,
    pub position_size: f64,
    pub status: ProtectionStatus,
    pub matched_order_oid: Option<u64>,
    pub matched_cloid: Option<String>,
    pub trigger_px: Option<f64>,
    pub detail: String,
}

#[derive(Debug, Default, Clone, PartialEq)]
pub struct ReconcileSummary {
    pub local_position_count: usize,
    pub chain_position_count: usize,
    pub position_mismatch: bool,
    pub missing_protection_count: usize,
    pub unknown_attribution_count: usize,
    pub owned_match_count: usize,
    pub unexpected_orders_count: usize,
    pub positions_degraded: bool,
    pub query_failed: bool,
    pub errors: Vec<String>,
}

impl ReconcileSummary {
    pub fn is_all_clean(&self) -> bool {
        !self.query_failed
            && !self.positions_degraded
            && !self.position_mismatch
            && self.missing_protection_count == 0
            && self.unknown_attribution_count == 0
            && self.unexpected_orders_count == 0
            && self.errors.is_empty()
    }

    pub fn error_summary(&self) -> String {
        let mut parts = Vec::new();
        if self.query_failed {
            parts.push("链上数据查询失败".to_string());
        }
        if self.positions_degraded {
            parts.push("持仓数据降级(DEX查询不完整)".to_string());
        }
        if self.position_mismatch {
            parts.push("链上与本地持仓不匹配".to_string());
        }
        if self.missing_protection_count > 0 {
            parts.push(format!(
                "存在 {} 笔持仓缺少有效止损",
                self.missing_protection_count
            ));
        }
        if self.unknown_attribution_count > 0 {
            parts.push(format!(
                "存在 {} 笔止损单归属未知",
                self.unknown_attribution_count
            ));
        }
        if self.unexpected_orders_count > 0 {
            parts.push(format!(
                "存在 {} 笔未归因/滞留挂单",
                self.unexpected_orders_count
            ));
        }
        if !self.errors.is_empty() {
            parts.extend(self.errors.clone());
        }
        if parts.is_empty() {
            "全部正常".to_string()
        } else {
            parts.join("; ")
        }
    }
}

pub fn normalize_symbol(s: &str) -> String {
    let upper = s.trim().to_uppercase();
    let clean = upper
        .trim_start_matches("XYZ:")
        .trim_start_matches("xyz:")
        .replace("XYZ-", "")
        .replace("USDT", "");
    if clean == "SMSN" {
        return "SAMSUNG".to_string();
    }
    if clean == "SKHX" {
        return "SKHYNIX".to_string();
    }
    clean
}

/// 解析 128-bit hex CLOID（与 engine.rs / quant_core 保持物理同源一致）
pub fn parse_cloid_hex(hex: &str) -> Option<ClientOrderId> {
    let trimmed = hex.trim();
    let h = trimmed
        .strip_prefix("0x")
        .or_else(|| trimmed.strip_prefix("0X"))
        .unwrap_or(trimmed);
    if h.len() != 32 {
        return None;
    }
    u128::from_str_radix(h, 16)
        .ok()
        .map(ClientOrderId::from_raw)
}

pub fn resolve_user_address() -> Option<String> {
    for key in [
        "HL_MASTER_ADDRESS",
        "HL_ACCOUNT_ADDRESS",
        "HL_WALLET_ADDRESS",
        "WALLET_ADDRESS",
    ] {
        if let Ok(val) = std::env::var(key) {
            let clean = val.trim();
            if clean.starts_with("0x") && clean.len() == 42 {
                return Some(clean.to_string());
            }
        }
    }
    None
}

/// 以严格只读模式打开 SQLite 数据库，若文件不存在则报错阻断，绝不隐式新建 0 字节文件
pub fn open_trading_db_readonly(path: &Path) -> Result<Connection> {
    Connection::open_with_flags(
        path,
        OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX,
    )
    .with_context(|| format!("无法以只读模式打开交易数据库: {}", path.display()))
}

pub fn query_local_positions(conn: &Connection) -> Result<Vec<LocalPosition>> {
    let mut stmt = conn.prepare(
        "SELECT symbol, size, entry_price
         FROM position_snapshots
         WHERE ts = (SELECT MAX(ts) FROM position_snapshots)
           AND symbol <> '__FLAT__'",
    )?;
    let rows = stmt.query_map([], |row| {
        let sym: String = row.get(0)?;
        let size: f64 = row.get(1)?;
        let ep: Option<f64> = row.get(2)?;
        Ok((sym, size, ep))
    })?;

    let mut list = Vec::new();
    for r in rows {
        let (sym, size, ep) = r?;
        if !size.is_finite() {
            anyhow::bail!("本地持仓快照中标的 {} 的持仓数量为非有限值: {}", sym, size);
        }
        if size.abs() > 1e-6 {
            list.push(LocalPosition {
                symbol: sym,
                quantity: size,
                entry_price: ep.unwrap_or(0.0),
            });
        }
    }
    Ok(list)
}

pub fn query_shadow_sl_keys(
    conn: &Connection,
) -> Result<(HashMap<String, String>, HashMap<String, f64>)> {
    let mut cloids = HashMap::new();
    let mut prices = HashMap::new();

    let table_exists: bool = conn
        .query_row(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='shadow_state'",
            [],
            |r| r.get::<_, i64>(0),
        )
        .map(|c| c > 0)
        .unwrap_or(false);

    if !table_exists {
        return Ok((cloids, prices));
    }

    let mut st = conn.prepare("SELECT key, value FROM shadow_state WHERE key LIKE 'sl_%'")?;
    let rows = st.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))?;
    for r in rows {
        let (k, v) = r?;
        if let Some(sym) = k.strip_prefix("sl_cloid_") {
            cloids.insert(normalize_symbol(sym), v.clone());
            cloids.insert(sym.to_string(), v);
        } else if let Some(sym) = k.strip_prefix("sl_px_") {
            let norm = normalize_symbol(sym);
            match v.parse::<f64>() {
                Ok(px) if px.is_finite() && px > 0.0 => {
                    prices.insert(norm, px);
                    prices.insert(sym.to_string(), px);
                }
                _ => {
                    // 非法数字、零、负数、NaN/Inf: 记录为 -1.0 明确标记无效凭据，禁止充当合法基准价格
                    prices.insert(norm, -1.0);
                    prices.insert(sym.to_string(), -1.0);
                }
            }
        }
    }
    Ok((cloids, prices))
}

pub fn reconcile_positions_diff(
    local_positions: &[LocalPosition],
    on_chain_positions: &[RawPosition],
) -> (Vec<String>, bool) {
    let mut alerts = Vec::new();
    let mut has_mismatch = false;

    let mut local_map: HashMap<String, &LocalPosition> = HashMap::new();
    for lp in local_positions {
        let norm = normalize_symbol(&lp.symbol);
        local_map.insert(norm, lp);
    }

    let mut chain_map: HashMap<String, (&RawPosition, f64)> = HashMap::new();
    for cp in on_chain_positions {
        let norm = normalize_symbol(&cp.coin);
        let sz = match cp.szi.parse::<f64>() {
            Ok(v) if v.is_finite() => v,
            _ => {
                has_mismatch = true;
                alerts.push(format!(
                    "[ALERT] 链上持仓数量非法/无法解析为有限浮点数: {} | 原始值: {}",
                    norm, cp.szi
                ));
                continue;
            }
        };
        if sz.abs() > 1e-6 {
            chain_map.insert(norm, (cp, sz));
        }
    }

    // 1. 核对链上持仓 vs 本地持仓
    for (coin_norm, (cp, chain_sz)) in &chain_map {
        let chain_sz = *chain_sz;
        match local_map.get(coin_norm) {
            Some(lp) => {
                if chain_sz.signum() != lp.quantity.signum() {
                    has_mismatch = true;
                    alerts.push(format!(
                        "[ALERT] 持仓方向不一致: {} | 链上: {:+.4} vs 本地: {:+.4}",
                        coin_norm, chain_sz, lp.quantity
                    ));
                }
                let diff = (chain_sz.abs() - lp.quantity.abs()).abs();
                if diff > 1e-4 {
                    has_mismatch = true;
                    alerts.push(format!(
                        "[ALERT] 持仓数量不一致: {} | 链上: {:.4} vs 本地: {:.4} (差异: {:.4})",
                        coin_norm, chain_sz, lp.quantity, diff
                    ));
                }
                if let Some(ep_str) = &cp.entry_px {
                    match ep_str.parse::<f64>() {
                        Ok(ep) if ep.is_finite() => {
                            if ep > 0.0 && lp.entry_price > 0.0 {
                                let ep_diff = (ep - lp.entry_price).abs() / lp.entry_price;
                                if ep_diff > 0.01 {
                                    has_mismatch = true;
                                    alerts.push(format!(
                                        "[ALERT] 成本价不一致: {} | 链上: ${:.4} vs 本地: ${:.4} (偏差 {:.2}%)",
                                        coin_norm, ep, lp.entry_price, ep_diff * 100.0
                                    ));
                                }
                            }
                        }
                        _ => {
                            has_mismatch = true;
                            alerts.push(format!(
                                "[ALERT] 链上持仓开仓价非法/无法解析为有限浮点数: {} | 原始值: {}",
                                coin_norm, ep_str
                            ));
                        }
                    }
                }
            }
            None => {
                has_mismatch = true;
                alerts.push(format!(
                    "[ALERT] 链上残仓 (本地无持仓记录): {} | 链上持仓量: {:.4}",
                    coin_norm, chain_sz
                ));
            }
        }
    }

    // 2. 核对本地持仓但链上无仓位 (幽灵仓)
    for (norm, lp) in &local_map {
        if !chain_map.contains_key(norm) {
            has_mismatch = true;
            alerts.push(format!(
                "[ALERT] 本地幽灵仓 (链上无对应仓位): {} | 本地记录量: {:.4}",
                lp.symbol, lp.quantity
            ));
        }
    }

    (alerts, has_mismatch)
}

/// 从远端持仓反向核查有效止损保护（对齐 engine.rs confirms_owned_stop 契约）
pub fn audit_position_protections(
    on_chain_positions: &[hl_client::HlPosition],
    open_orders: &[hl_client::HlOpenOrder],
    engine_sl_cloids: &HashMap<String, String>,
    engine_sl_prices: &HashMap<String, f64>,
) -> (Vec<PositionProtectionReport>, BTreeSet<u64>) {
    let mut reports = Vec::new();
    let mut protected_order_oids = BTreeSet::new();

    for pos in on_chain_positions {
        let size = pos.size;
        // 拒绝非有限值 (NaN / Inf)
        if !size.is_finite() {
            reports.push(PositionProtectionReport {
                symbol: pos.symbol.as_str().to_string(),
                position_size: size,
                status: ProtectionStatus::MissingProtection,
                matched_order_oid: None,
                matched_cloid: None,
                trigger_px: None,
                detail: "[ALERT] 持仓数量为非有限值 (NaN/Inf)".to_string(),
            });
            continue;
        }

        // 过滤空仓 (阈值 1e-8，小额持仓如 1e-6 仍然必须受保护)
        if size.abs() <= 1e-8 {
            continue;
        }

        let norm_pos_sym = normalize_symbol(pos.symbol.as_str());
        let expected_cloid = engine_sl_cloids
            .get(&norm_pos_sym)
            .or_else(|| engine_sl_cloids.get(pos.symbol.as_str()));
        let expected_sl_px = engine_sl_prices
            .get(&norm_pos_sym)
            .or_else(|| engine_sl_prices.get(pos.symbol.as_str()))
            .copied();

        // 平仓方向与触发条件前缀 (对齐 engine.rs:2838)
        let (expected_side, expected_condition_prefix) = if size > 0.0 {
            ("A", "price below ")
        } else {
            ("B", "price above ")
        };

        let mut best_candidate: Option<(&hl_client::HlOpenOrder, f64, bool)> = None;

        for o in open_orders {
            let norm_ord_sym = normalize_symbol(o.symbol.as_str());
            if norm_ord_sym != norm_pos_sym {
                continue;
            }
            if !o.is_protective_trigger() {
                continue;
            }
            if !o.side.eq_ignore_ascii_case(expected_side) {
                continue;
            }

            // 正向解析触发条件
            let cond_text = o
                .trigger_condition
                .as_deref()
                .unwrap_or("")
                .trim()
                .to_ascii_lowercase();
            let Some(rest) = cond_text.strip_prefix(expected_condition_prefix) else {
                continue;
            };
            let Ok(trigger_px) = rest.trim().parse::<f64>() else {
                continue;
            };
            if !trigger_px.is_finite() || trigger_px <= 0.0 {
                continue;
            }

            // 数量覆盖检查 (允许减仓后挂单数量偏大，epsilon = max(|size|, 1.0) * 1e-8)
            let epsilon = size.abs().max(1.0) * 1e-8;
            if o.quantity.as_f64() + epsilon < size.abs() {
                continue;
            }

            // CLOID 匹配度检查
            let cloid_matched = match (expected_cloid, o.cloid.as_deref()) {
                (Some(exp), Some(act)) => {
                    parse_cloid_hex(exp).is_some_and(|exp_id| parse_cloid_hex(act) == Some(exp_id))
                }
                _ => false,
            };

            // 优选 CLOID 精确匹配的订单
            match &best_candidate {
                None => {
                    best_candidate = Some((o, trigger_px, cloid_matched));
                }
                Some((_, _, prev_matched)) => {
                    if !*prev_matched && cloid_matched {
                        best_candidate = Some((o, trigger_px, cloid_matched));
                    }
                }
            }
        }

        match best_candidate {
            Some((ord, trigger_px, cloid_matched)) => {
                protected_order_oids.insert(ord.oid);
                if cloid_matched {
                    match expected_sl_px {
                        Some(exp_px) if exp_px.is_finite() && exp_px > 0.0 => {
                            let rel_diff = (trigger_px - exp_px).abs() / exp_px;
                            if rel_diff <= 0.001 {
                                reports.push(PositionProtectionReport {
                                    symbol: norm_pos_sym.clone(),
                                    position_size: size,
                                    status: ProtectionStatus::OwnedMatch,
                                    matched_order_oid: Some(ord.oid),
                                    matched_cloid: ord.cloid.clone(),
                                    trigger_px: Some(trigger_px),
                                    detail: format!(
                                        "[OK] 有效止损保护 (CLOID 与本地一致): 触发价 ${:.4}, 挂单量 {:.4} (oid {})",
                                        trigger_px,
                                        ord.quantity.as_f64(),
                                        ord.oid
                                    ),
                                });
                            } else {
                                reports.push(PositionProtectionReport {
                                    symbol: norm_pos_sym.clone(),
                                    position_size: size,
                                    status: ProtectionStatus::UnknownAttribution,
                                    matched_order_oid: Some(ord.oid),
                                    matched_cloid: ord.cloid.clone(),
                                    trigger_px: Some(trigger_px),
                                    detail: format!(
                                        "[ALERT] 保护单触发价与本地预期偏离超 0.1%: 链上 ${:.4} vs 本地 ${:.4} (oid {})",
                                        trigger_px, exp_px, ord.oid
                                    ),
                                });
                            }
                        }
                        Some(_) => {
                            reports.push(PositionProtectionReport {
                                symbol: norm_pos_sym.clone(),
                                position_size: size,
                                status: ProtectionStatus::UnknownAttribution,
                                matched_order_oid: Some(ord.oid),
                                matched_cloid: ord.cloid.clone(),
                                trigger_px: Some(trigger_px),
                                detail: format!(
                                    "[ALERT] 本地止损价记录无效或非正有限值: 触发价 ${:.4} (oid {}) 无法核验基准价格",
                                    trigger_px, ord.oid
                                ),
                            });
                        }
                        None => {
                            reports.push(PositionProtectionReport {
                                symbol: norm_pos_sym.clone(),
                                position_size: size,
                                status: ProtectionStatus::UnknownAttribution,
                                matched_order_oid: Some(ord.oid),
                                matched_cloid: ord.cloid.clone(),
                                trigger_px: Some(trigger_px),
                                detail: format!(
                                    "[WARN] 存在有效挂单 (oid {}) 且 CLOID 吻合，但本地缺少基准止损价凭据 (sl_px): 归属未知",
                                    ord.oid
                                ),
                            });
                        }
                    }
                } else {
                    reports.push(PositionProtectionReport {
                        symbol: norm_pos_sym.clone(),
                        position_size: size,
                        status: ProtectionStatus::UnknownAttribution,
                        matched_order_oid: Some(ord.oid),
                        matched_cloid: ord.cloid.clone(),
                        trigger_px: Some(trigger_px),
                        detail: format!(
                            "[WARN] 存在有效止损但归属未知 (缺本地键或 CLOID 不匹配): 触发价 ${:.4}, 挂单量 {:.4} (oid {})",
                            trigger_px,
                            ord.quantity.as_f64(),
                            ord.oid
                        ),
                    });
                }
            }
            None => {
                reports.push(PositionProtectionReport {
                    symbol: norm_pos_sym.clone(),
                    position_size: size,
                    status: ProtectionStatus::MissingProtection,
                    matched_order_oid: None,
                    matched_cloid: None,
                    trigger_px: None,
                    detail: format!(
                        "[ALERT] 缺有效止损保护: 持仓量 {:+.4} 无匹配的 {} 保护单",
                        size, expected_side
                    ),
                });
            }
        }
    }

    (reports, protected_order_oids)
}

/// 兼容旧签名的订单分类器（内部对齐新安全契约）
#[allow(dead_code)]
pub fn classify_open_orders(
    orders: &[hl_client::HlOpenOrder],
    held_symbols: &BTreeSet<String>,
    engine_sl_cloids: &HashMap<String, String>,
) -> (Vec<String>, Vec<String>) {
    let mut expected = Vec::new();
    let mut unexpected = Vec::new();
    for o in orders {
        let norm = normalize_symbol(o.symbol.as_str());
        let line = format!(
            "{} {} {} @ {} (oid {})",
            norm,
            o.side,
            o.quantity.as_f64(),
            o.limit_px.as_f64(),
            o.oid
        );
        match engine_sl_cloids.get(&norm) {
            Some(stored) => {
                let cloid_matched = o
                    .cloid
                    .as_deref()
                    .and_then(parse_cloid_hex)
                    .is_some_and(|act| parse_cloid_hex(stored) == Some(act));
                if cloid_matched {
                    expected.push(format!("[OK] 预期止损单 (cloid 与本地键一致): {}", line));
                } else {
                    let short: String = stored.chars().take(12).collect();
                    unexpected.push(format!(
                        "[ALERT] 保护单 cloid 与本地键不符 (本地 {} vs 挂单 {}): {}",
                        short,
                        o.cloid.as_deref().unwrap_or("(none)"),
                        line
                    ));
                }
            }
            None => {
                if o.is_protective_trigger() && held_symbols.contains(&norm) {
                    unexpected.push(format!(
                        "[WARN] 保护性触发单 (本地无 cloid 键, 归属未知): {}",
                        line
                    ));
                } else {
                    unexpected.push(format!("[ALERT] 未归因/滞留挂单: {}", line));
                }
            }
        }
    }
    (expected, unexpected)
}

/// 对账只读查询 Broker 接口契约
#[allow(async_fn_in_trait)]
pub trait ReconcileBroker: Send + Sync {
    async fn get_positions(&self) -> Result<Vec<hl_client::HlPosition>>;
    async fn get_open_orders(&self) -> Result<Vec<hl_client::HlOpenOrder>>;
    fn positions_degraded(&self) -> bool;
}

impl<T: hl_client::Broker + ?Sized> ReconcileBroker for T {
    async fn get_positions(&self) -> Result<Vec<hl_client::HlPosition>> {
        hl_client::Broker::get_positions(self).await
    }
    async fn get_open_orders(&self) -> Result<Vec<hl_client::HlOpenOrder>> {
        hl_client::Broker::get_open_orders(self).await
    }
    fn positions_degraded(&self) -> bool {
        hl_client::Broker::positions_degraded(self)
    }
}

/// 核心对账编排逻辑（支持注入只读 Broker 与输出重定向，100% 离线可测）
pub async fn run_reconcile_with_broker<B: ReconcileBroker, W: std::io::Write>(
    limit: usize,
    trading_db_path: &Path,
    broker: &B,
    user_address: &str,
    out: &mut W,
) -> Result<ReconcileSummary> {
    let mut summary = ReconcileSummary::default();

    writeln!(
        out,
        "================================================================"
    )?;
    writeln!(out, "  [xnlh-ops reconcile] 实盘状态对账与链上一致性核查")?;
    writeln!(
        out,
        "================================================================"
    )?;

    // 1. 只读打开交易数据库
    let conn = open_trading_db_readonly(trading_db_path)?;

    // 2. 读取本地持仓与本地 SL 键
    let local_positions = query_local_positions(&conn)?;
    let (engine_sl_cloids, engine_sl_prices) = query_shadow_sl_keys(&conn)?;
    summary.local_position_count = local_positions.len();

    writeln!(out, "  --- 1. 持仓与挂单核对 ---")?;
    writeln!(out, "  本地记录活跃持仓: {} 笔", local_positions.len())?;
    for lp in &local_positions {
        writeln!(
            out,
            "    · 本地持仓: {:<10} 数量: {:<10.4} 成本价: ${:.4}",
            lp.symbol, lp.quantity, lp.entry_price
        )?;
    }

    writeln!(
        out,
        "  正在查询 Hyperliquid 链上状态 (用户: {})...",
        user_address
    )?;

    // 3. 查询链上持仓 (先查询，后读取本轮降级标记)
    let hl_positions = match broker.get_positions().await {
        Ok(pos) => pos,
        Err(e) => {
            summary.query_failed = true;
            summary.errors.push(format!("链上持仓查询失败: {:#}", e));
            writeln!(out, "  [FAIL] 链上持仓查询失败: {:#}", e)?;
            return Ok(summary);
        }
    };

    // 4. 查询完成后读取本轮降级标记 (Fail-Closed: 取数不完整拒绝断言正常)
    if broker.positions_degraded() {
        summary.positions_degraded = true;
        summary
            .errors
            .push("持仓数据降级: 至少一个 DEX 查询失败，远端持仓事实不完整".to_string());
        writeln!(
            out,
            "  [FAIL] 持仓数据降级: 至少一个 DEX 查询失败，远端持仓事实不完整拒绝视为全部正常"
        )?;
        return Ok(summary);
    }

    let mut on_chain_raw = Vec::new();
    for p in &hl_positions {
        if p.size.abs() > 1e-8 {
            let ep = p.entry_price.map(|v| v.as_f64()).unwrap_or(0.0);
            writeln!(
                out,
                "    · 链上持仓: {:<10} 数量: {:<10.4} 开仓均价: ${:.4} 浮盈: ${:.4}",
                p.symbol.as_str(),
                p.size,
                ep,
                p.unrealized_pnl
            )?;
            on_chain_raw.push(RawPosition {
                coin: p.symbol.as_str().to_string(),
                szi: p.size.to_string(),
                entry_px: Some(ep.to_string()),
            });
        }
    }
    summary.chain_position_count = on_chain_raw.len();

    // 5. 核对链上 vs 本地持仓差异
    let (pos_alerts, has_pos_mismatch) = reconcile_positions_diff(&local_positions, &on_chain_raw);
    if has_pos_mismatch {
        summary.position_mismatch = true;
        for a in &pos_alerts {
            writeln!(out, "  {}", a)?;
            summary.errors.push(a.clone());
        }
    } else {
        writeln!(
            out,
            "  [PASS] 链上持仓与本地 position_snapshots 100% 对齐，无异常残仓。"
        )?;
    }

    // 6. 查询链上挂单
    let orders = match broker.get_open_orders().await {
        Ok(ords) => ords,
        Err(e) => {
            summary.query_failed = true;
            summary.errors.push(format!("链上挂单查询失败: {:#}", e));
            writeln!(out, "  [FAIL] 链上挂单查询失败: {:#}", e)?;
            return Ok(summary);
        }
    };

    // 7. 从远端持仓反查有效止损保护 (核心修复)
    let (protection_reports, protected_order_oids) =
        audit_position_protections(&hl_positions, &orders, &engine_sl_cloids, &engine_sl_prices);

    for r in &protection_reports {
        match r.status {
            ProtectionStatus::OwnedMatch => {
                summary.owned_match_count += 1;
                writeln!(out, "  {} · {}", r.symbol, r.detail)?;
            }
            ProtectionStatus::UnknownAttribution => {
                summary.unknown_attribution_count += 1;
                writeln!(out, "  {} · {}", r.symbol, r.detail)?;
                summary.errors.push(format!("{}: {}", r.symbol, r.detail));
            }
            ProtectionStatus::MissingProtection => {
                summary.missing_protection_count += 1;
                writeln!(out, "  {} · {}", r.symbol, r.detail)?;
                summary.errors.push(format!("{}: {}", r.symbol, r.detail));
            }
        }
    }

    // 8. 检查剩余挂单（未归因/滞留挂单）
    for o in &orders {
        if protected_order_oids.contains(&o.oid) {
            continue;
        }
        let norm = normalize_symbol(o.symbol.as_str());
        let line = format!(
            "{} {} {} @ {} (oid {}, cond: {})",
            norm,
            o.side,
            o.quantity.as_f64(),
            o.limit_px.as_f64(),
            o.oid,
            o.trigger_condition.as_deref().unwrap_or("-")
        );
        summary.unexpected_orders_count += 1;
        writeln!(out, "  [ALERT] 未归因/滞留挂单: {}", line)?;
        summary
            .errors
            .push(format!("[ALERT] 未归因/滞留挂单: {}", line));
    }

    if orders.is_empty() {
        if summary.chain_position_count == 0 {
            writeln!(out, "  [PASS] 链上账户空仓且无任何挂单。")?;
        } else {
            writeln!(out, "  [ALERT] 链上有活跃持仓，但挂单列表完全为空！")?;
        }
    } else if summary.unexpected_orders_count > 0 {
        writeln!(
            out,
            "  ⚠ 存在未归因挂单 — 人工核对是否孤儿止损/残留限价单。"
        )?;
    }

    // 9. 平仓成交汇总 (保留现有功能)
    writeln!(out, "\n  --- 2. 最近 {} 笔平仓成交明细 ---", limit)?;
    let trades_exist: bool = conn
        .query_row(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='trades'",
            [],
            |r| r.get::<_, i64>(0),
        )
        .map(|c| c > 0)
        .unwrap_or(false);

    if !trades_exist {
        writeln!(out, "  trades 表不存在，无成交记录。")?;
    } else {
        let mut stmt = conn.prepare(
            "SELECT symbol, direction, entry_price, exit_price, pnl, fee_total, exit_type, exit_time
             FROM trades
             WHERE exit_price IS NOT NULL
             ORDER BY rowid DESC
             LIMIT ?1",
        )?;

        let rows = stmt.query_map(params![limit as i64], |row| {
            Ok((
                row.get::<_, String>(0)?,
                row.get::<_, String>(1)?,
                row.get::<_, f64>(2)?,
                row.get::<_, f64>(3)?,
                row.get::<_, f64>(4)?,
                row.get::<_, f64>(5)?,
                row.get::<_, Option<String>>(6)?,
                row.get::<_, Option<String>>(7)?,
            ))
        })?;

        let mut total_pnl = 0.0;
        let mut wins = 0;
        let mut losses = 0;

        writeln!(
            out,
            "{:<8} {:<5} {:<10} {:<10} {:<10} {:<8} {:<16} 平仓时间",
            "标的", "方向", "开仓价", "平仓价", "盈亏(U)", "手续费", "出场定因"
        )?;
        writeln!(out, "{}", "-".repeat(88))?;

        for r in rows {
            let (sym, side, ep, xp, pnl, fee, reason, xt) = r?;
            total_pnl += pnl;
            if pnl > 0.0 {
                wins += 1;
            } else {
                losses += 1;
            }

            writeln!(
                out,
                "{:<8} {:<5} {:<10.4} {:<10.4} {:<+10.2} {:<8.4} {:<16} {}",
                sym,
                side,
                ep,
                xp,
                pnl,
                fee,
                reason.unwrap_or_else(|| "--".to_string()),
                xt.unwrap_or_else(|| "--".to_string())
            )?;
        }

        let total = wins + losses;
        let win_rate = if total > 0 {
            (wins as f64 / total as f64) * 100.0
        } else {
            0.0
        };

        writeln!(out, "{}", "=".repeat(88))?;
        writeln!(
            out,
            "  样本总笔数: {} 笔 | 胜场: {} | 负场: {} | 胜率: {:.1}%",
            total, wins, losses, win_rate
        )?;
        writeln!(out, "  区间累计净盈亏: {:+.2} USDC", total_pnl)?;
    }

    Ok(summary)
}

/// 生产实际调用的对账结果判定与错误出口转换
pub fn evaluate_reconcile_result(summary: &ReconcileSummary) -> Result<()> {
    if !summary.is_all_clean() {
        anyhow::bail!("对账核查未通过: {}", summary.error_summary());
    }
    Ok(())
}

/// 生产命令行入口
pub async fn run_reconcile(limit: usize, trading_db_path: &Path) -> Result<()> {
    crate::heartbeat::load_dotenv();

    let user_addr = resolve_user_address().ok_or_else(|| {
        anyhow::anyhow!("未配置 HL_MASTER_ADDRESS / WALLET_ADDRESS，无法进行对账")
    })?;

    let cfg = hl_client::HlConfig::from_env().context("读取 Hyperliquid 配置失败")?;
    let client = hl_client::HlClient::new(cfg)
        .await
        .context("初始化 HlClient 失败")?;

    let mut stdout = std::io::stdout();
    let summary =
        run_reconcile_with_broker(limit, trading_db_path, &client, &user_addr, &mut stdout).await?;

    evaluate_reconcile_result(&summary)?;

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use quant_core::{AssetMeta, Bar, Price, Quantity, Symbol};
    use std::sync::atomic::{AtomicBool, Ordering};

    #[test]
    fn test_normalize_symbol() {
        assert_eq!(normalize_symbol("xyz:NVDA"), "NVDA");
        assert_eq!(normalize_symbol("XYZ-NVDA"), "NVDA");
        assert_eq!(normalize_symbol("AAPLUSDT"), "AAPL");
        assert_eq!(normalize_symbol("xyz:SMSN"), "SAMSUNG");
        assert_eq!(normalize_symbol("XYZ-SMSN"), "SAMSUNG");
        assert_eq!(normalize_symbol("SMSN"), "SAMSUNG");
        assert_eq!(normalize_symbol("xyz:SKHX"), "SKHYNIX");
    }

    #[test]
    fn test_parse_cloid_hex_valid_and_invalid() {
        assert!(parse_cloid_hex("0x0123456789abcdef0123456789abcdef").is_some());
        assert!(parse_cloid_hex("0123456789abcdef0123456789abcdef").is_some());
        assert!(parse_cloid_hex("0x1234").is_none());
        assert!(parse_cloid_hex("DRY_RUN").is_none());
    }

    #[test]
    fn test_reconcile_positions_diff_matching() {
        let local = vec![LocalPosition {
            symbol: "NVDA".to_string(),
            quantity: 10.0,
            entry_price: 115.0,
        }];
        let chain = vec![RawPosition {
            coin: "xyz:NVDA".to_string(),
            szi: "10.0".to_string(),
            entry_px: Some("115.0".to_string()),
        }];

        let (alerts, mismatch) = reconcile_positions_diff(&local, &chain);
        assert!(!mismatch, "完全一致不应报警: {:?}", alerts);
        assert!(alerts.is_empty());
    }

    #[test]
    fn test_reconcile_positions_direction_mismatch() {
        let local = vec![LocalPosition {
            symbol: "NVDA".to_string(),
            quantity: -10.0,
            entry_price: 115.0,
        }];
        let chain = vec![RawPosition {
            coin: "xyz:NVDA".to_string(),
            szi: "10.0".to_string(),
            entry_px: Some("115.0".to_string()),
        }];

        let (alerts, mismatch) = reconcile_positions_diff(&local, &chain);
        assert!(mismatch, "方向不一致必须报警");
        assert!(
            alerts.iter().any(|a| a.contains("持仓方向不一致")),
            "{:?}",
            alerts
        );
    }

    #[test]
    fn test_reconcile_positions_entry_price_mismatch() {
        let mk = |ep: &str| {
            (
                vec![LocalPosition {
                    symbol: "NVDA".to_string(),
                    quantity: 10.0,
                    entry_price: 115.0,
                }],
                vec![RawPosition {
                    coin: "xyz:NVDA".to_string(),
                    szi: "10.0".to_string(),
                    entry_px: Some(ep.to_string()),
                }],
            )
        };
        let (local, chain) = mk("115.4");
        let (alerts, mismatch) = reconcile_positions_diff(&local, &chain);
        assert!(!mismatch, "容差内不应报警: {:?}", alerts);

        let (local, chain) = mk("118.0");
        let (alerts, mismatch) = reconcile_positions_diff(&local, &chain);
        assert!(mismatch, "成本价偏差超限必须报警");
        assert!(
            alerts.iter().any(|a| a.contains("成本价不一致")),
            "{:?}",
            alerts
        );
    }

    #[test]
    fn test_reconcile_positions_residual_and_ghost() {
        let local = vec![LocalPosition {
            symbol: "AAPL".to_string(),
            quantity: 5.0,
            entry_price: 200.0,
        }];
        let chain = vec![RawPosition {
            coin: "xyz:NVDA".to_string(),
            szi: "10.0".to_string(),
            entry_px: Some("115.0".to_string()),
        }];

        let (alerts, mismatch) = reconcile_positions_diff(&local, &chain);
        assert!(mismatch);
        assert_eq!(alerts.len(), 2);
        assert!(alerts
            .iter()
            .any(|a| a.contains("链上残仓") && a.contains("NVDA")));
        assert!(alerts
            .iter()
            .any(|a| a.contains("本地幽灵仓") && a.contains("AAPL")));
    }

    fn mk_pos(sym: &str, size: f64) -> hl_client::HlPosition {
        hl_client::HlPosition {
            symbol: Symbol::new(sym),
            size,
            entry_price: Some(Price::new(100.0).unwrap()),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 0.0,
            max_leverage: 1,
        }
    }

    fn mk_order_full(
        sym: &str,
        side: &str,
        qty: f64,
        is_trigger: bool,
        reduce_only: bool,
        cond: Option<&str>,
        cloid: Option<&str>,
        oid: u64,
    ) -> hl_client::HlOpenOrder {
        hl_client::HlOpenOrder {
            symbol: Symbol::new(sym),
            oid,
            limit_px: Price::new(100.0).unwrap(),
            quantity: Quantity::new(qty).unwrap(),
            side: side.to_string(),
            timestamp_ms: 0,
            is_trigger,
            trigger_condition: cond.map(|s| s.to_string()),
            cloid: cloid.map(|s| s.to_string()),
            reduce_only,
        }
    }

    // 1. 多头有仓有有效 SL 且 CLOID 吻合 -> OwnedMatch
    #[test]
    fn test_audit_protection_long_owned_match() {
        let positions = vec![mk_pos("XYZ-SMSN", 10.0)];
        let valid_cloid = "0x0123456789abcdef0123456789abcdef";
        let orders = vec![mk_order_full(
            "SAMSUNG",
            "A",
            10.0,
            true,
            true,
            Some("Price below 97.0"),
            Some(valid_cloid),
            101,
        )];
        let mut cloids = HashMap::new();
        cloids.insert("SAMSUNG".to_string(), valid_cloid.to_string());
        let mut prices = HashMap::new();
        prices.insert("SAMSUNG".to_string(), 97.0);

        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &cloids, &prices);
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::OwnedMatch);
        assert_eq!(reports[0].matched_order_oid, Some(101));
        assert!(used_oids.contains(&101));
    }

    // 2. 空头有仓有有效 SL 且 CLOID 吻合 -> OwnedMatch
    #[test]
    fn test_audit_protection_short_owned_match() {
        let positions = vec![mk_pos("KORU", -5.0)];
        let valid_cloid = "0x11112222333344445555666677778888";
        let orders = vec![mk_order_full(
            "KORU",
            "B",
            5.0,
            true,
            true,
            Some("Price above 103.0"),
            Some(valid_cloid),
            102,
        )];
        let mut cloids = HashMap::new();
        cloids.insert("KORU".to_string(), valid_cloid.to_string());
        let mut prices = HashMap::new();
        prices.insert("KORU".to_string(), 103.0);

        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &cloids, &prices);
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::OwnedMatch);
        assert_eq!(reports[0].matched_order_oid, Some(102));
        assert!(used_oids.contains(&102));
    }

    // 3. 有仓无单 -> MissingProtection
    #[test]
    fn test_audit_protection_missing_orders() {
        let positions = vec![mk_pos("SAMSUNG", 10.0)];
        let orders = vec![];
        let cloids = HashMap::new();
        let prices = HashMap::new();

        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &cloids, &prices);
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::MissingProtection);
        assert!(reports[0].detail.contains("缺有效止损保护"));
        assert!(used_oids.is_empty());
    }

    // 4. 错误方向（多头配了 B 买单，或空头配了 A 卖单） -> MissingProtection
    #[test]
    fn test_audit_protection_wrong_side() {
        let positions = vec![mk_pos("SAMSUNG", 10.0)];
        // 错误配了 B (买单)
        let orders = vec![mk_order_full(
            "SAMSUNG",
            "B",
            10.0,
            true,
            true,
            Some("Price below 97.0"),
            None,
            103,
        )];
        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &HashMap::new(), &HashMap::new());
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::MissingProtection);
        assert!(used_oids.is_empty());
    }

    // 5. 错误触发条件（多头配了 Price above，或空头配了 Price below，或非正数价格） -> MissingProtection
    #[test]
    fn test_audit_protection_wrong_condition() {
        let positions = vec![mk_pos("SAMSUNG", 10.0)];
        let orders = vec![mk_order_full(
            "SAMSUNG",
            "A",
            10.0,
            true,
            true,
            Some("Price above 150.0"),
            None,
            104,
        )];
        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &HashMap::new(), &HashMap::new());
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::MissingProtection);
        assert!(used_oids.is_empty());
    }

    // 6. 挂单数量覆盖不足 (差 1e-4) -> MissingProtection
    #[test]
    fn test_audit_protection_undercovered() {
        let positions = vec![mk_pos("SAMSUNG", 10.0)];
        let orders = vec![mk_order_full(
            "SAMSUNG",
            "A",
            9.99, // 不足 10.0
            true,
            true,
            Some("Price below 97.0"),
            None,
            105,
        )];
        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &HashMap::new(), &HashMap::new());
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::MissingProtection);
        assert!(used_oids.is_empty());
    }

    // 7. 减仓后挂单数量偏大 -> 允许充分覆盖
    #[test]
    fn test_audit_protection_oversized_accepted() {
        let positions = vec![mk_pos("SAMSUNG", 5.0)];
        let valid_cloid = "0x0123456789abcdef0123456789abcdef";
        let orders = vec![mk_order_full(
            "SAMSUNG",
            "A",
            10.0, // 原为 10.0 仓位，减仓后现仓 5.0，挂单尚未下调
            true,
            true,
            Some("Price below 97.0"),
            Some(valid_cloid),
            106,
        )];
        let mut cloids = HashMap::new();
        cloids.insert("SAMSUNG".to_string(), valid_cloid.to_string());
        let mut prices = HashMap::new();
        prices.insert("SAMSUNG".to_string(), 97.0);
        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &cloids, &prices);
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::OwnedMatch);
        assert!(used_oids.contains(&106));
    }

    // 8. 微小持仓 (0.0001) -> 必须受保护
    #[test]
    fn test_audit_protection_tiny_position() {
        let positions = vec![mk_pos("SAMSUNG", 0.0001)];
        let orders = vec![];
        let (reports, _) =
            audit_position_protections(&positions, &orders, &HashMap::new(), &HashMap::new());
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::MissingProtection);
    }

    // 9. 持仓非有限值 (NaN/Inf) -> 必须拒绝
    #[test]
    fn test_audit_protection_nan_inf_rejected() {
        let positions = vec![mk_pos("SAMSUNG", f64::NAN)];
        let (reports, _) =
            audit_position_protections(&positions, &[], &HashMap::new(), &HashMap::new());
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::MissingProtection);
        assert!(reports[0].detail.contains("非有限值"));
    }

    // 10. 保护有效但 CLOID 不匹配 -> UnknownAttribution
    #[test]
    fn test_audit_protection_cloid_mismatch_unknown_attribution() {
        let positions = vec![mk_pos("SAMSUNG", 10.0)];
        let orders = vec![mk_order_full(
            "SAMSUNG",
            "A",
            10.0,
            true,
            true,
            Some("Price below 97.0"),
            Some("0x99999999999999999999999999999999"), // 外部挂单
            107,
        )];
        let mut cloids = HashMap::new();
        cloids.insert(
            "SAMSUNG".to_string(),
            "0x0123456789abcdef0123456789abcdef".to_string(),
        );

        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &cloids, &HashMap::new());
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::UnknownAttribution);
        assert!(used_oids.contains(&107));
    }

    // 11. 触发价与本地预期偏离超 0.1% -> 报警
    #[test]
    fn test_audit_protection_price_drift_exceeded() {
        let positions = vec![mk_pos("SAMSUNG", 10.0)];
        let valid_cloid = "0x0123456789abcdef0123456789abcdef";
        let orders = vec![mk_order_full(
            "SAMSUNG",
            "A",
            10.0,
            true,
            true,
            Some("Price below 95.0"), // 本地预期 97.0，偏离 (97-95)/97 = 2.06% > 0.1%
            Some(valid_cloid),
            108,
        )];
        let mut cloids = HashMap::new();
        cloids.insert("SAMSUNG".to_string(), valid_cloid.to_string());
        let mut prices = HashMap::new();
        prices.insert("SAMSUNG".to_string(), 97.0);

        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &cloids, &prices);
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::UnknownAttribution);
        assert!(reports[0].detail.contains("偏离超 0.1%"));
        assert!(used_oids.contains(&108));
    }

    // ============================================================
    // MockReconcileBroker: 纯只读模拟，任何写方法若被调用必须 panic
    // ============================================================
    struct MockReconcileBroker {
        positions: Result<Vec<hl_client::HlPosition>>,
        orders: Result<Vec<hl_client::HlOpenOrder>>,
        degraded: AtomicBool,
    }

    impl MockReconcileBroker {
        fn new(
            positions: Vec<hl_client::HlPosition>,
            orders: Vec<hl_client::HlOpenOrder>,
            degraded: bool,
        ) -> Self {
            Self {
                positions: Ok(positions),
                orders: Ok(orders),
                degraded: AtomicBool::new(degraded),
            }
        }

        fn with_pos_err(msg: &str) -> Self {
            Self {
                positions: Err(anyhow::anyhow!("{}", msg)),
                orders: Ok(vec![]),
                degraded: AtomicBool::new(false),
            }
        }

        fn with_orders_err(msg: &str) -> Self {
            Self {
                positions: Ok(vec![]),
                orders: Err(anyhow::anyhow!("{}", msg)),
                degraded: AtomicBool::new(false),
            }
        }
    }

    impl hl_client::Broker for MockReconcileBroker {
        async fn get_equity(&self) -> Result<hl_client::HlEquity> {
            panic!("Reconcile must be read-only! get_equity should not be called");
        }
        async fn get_positions(&self) -> Result<Vec<hl_client::HlPosition>> {
            match &self.positions {
                Ok(p) => Ok(p.clone()),
                Err(e) => Err(anyhow::anyhow!("{}", e)),
            }
        }
        async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
            panic!("Reconcile must be read-only! get_all_mids should not be called");
        }
        async fn get_candles(
            &self,
            _symbol: &Symbol,
            _interval: &str,
            _start: i64,
            _end: i64,
        ) -> Result<Vec<Bar>> {
            panic!("Reconcile must be read-only! get_candles should not be called");
        }
        async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
            panic!("Reconcile must be read-only! get_asset_metas should not be called");
        }
        async fn place_order(
            &self,
            _intent: hl_client::OrderIntent,
        ) -> Result<hl_client::OrderExecutionResult> {
            panic!("Reconcile must be read-only! place_order is strictly forbidden!");
        }
        async fn cancel_by_cloid(
            &self,
            _symbol: &Symbol,
            _cloid: ClientOrderId,
        ) -> Result<hl_client::CancelOutcome> {
            panic!("Reconcile must be read-only! cancel_by_cloid is strictly forbidden!");
        }
        async fn cancel_by_oid(
            &self,
            _symbol: &Symbol,
            _oid: u64,
        ) -> Result<hl_client::CancelOutcome> {
            panic!("Reconcile must be read-only! cancel_by_oid is strictly forbidden!");
        }
        async fn get_open_orders(&self) -> Result<Vec<hl_client::HlOpenOrder>> {
            match &self.orders {
                Ok(o) => Ok(o.clone()),
                Err(e) => Err(anyhow::anyhow!("{}", e)),
            }
        }
        fn positions_degraded(&self) -> bool {
            self.degraded.load(Ordering::SeqCst)
        }
        async fn update_leverage(
            &self,
            _symbol: &Symbol,
            _leverage: u32,
            _is_cross: bool,
        ) -> Result<()> {
            panic!("Reconcile must be read-only! update_leverage is strictly forbidden!");
        }
    }

    struct TestDir {
        path: std::path::PathBuf,
    }

    impl TestDir {
        fn new(prefix: &str) -> Self {
            let unique = format!(
                "{}_{}_{}_{}",
                prefix,
                std::process::id(),
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap()
                    .as_nanos(),
                std::thread::current().name().unwrap_or("t")
            );
            let path = std::env::temp_dir().join(unique);
            std::fs::create_dir_all(&path).unwrap();
            Self { path }
        }

        fn path(&self) -> &std::path::Path {
            &self.path
        }
    }

    impl Drop for TestDir {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.path);
        }
    }

    fn setup_test_db(dir: &TestDir) -> std::path::PathBuf {
        let db_path = dir.path().join("trading_log.db");
        let conn = Connection::open(&db_path).unwrap();
        conn.execute_batch(
            "CREATE TABLE position_snapshots (
                ts TEXT NOT NULL, symbol TEXT NOT NULL,
                size REAL NOT NULL, entry_price REAL);
             CREATE TABLE shadow_state (
                key TEXT PRIMARY KEY, value TEXT NOT NULL);
             CREATE TABLE trades (
                symbol TEXT, direction TEXT, entry_price REAL, exit_price REAL,
                pnl REAL, fee_total REAL, exit_type TEXT, exit_time TEXT);",
        )
        .unwrap();
        db_path
    }

    // 12. 真实全链路编排：空仓无单正常通过
    #[tokio::test]
    async fn test_orchestration_flat_clean_passes() {
        let tmp = TestDir::new("xnlh_ops_test");
        let db_path = setup_test_db(&tmp);
        let broker = MockReconcileBroker::new(vec![], vec![], false);
        let mut out = Vec::new();

        let res = run_reconcile_with_broker(
            20,
            &db_path,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out,
        )
        .await
        .unwrap();

        assert!(res.is_all_clean());
        let text = String::from_utf8_lossy(&out);
        assert!(text.contains("[PASS] 链上账户空仓且无任何挂单"));
    }

    // 13. 真实全链路编排：有仓有吻合 SL 正常通过
    #[tokio::test]
    async fn test_orchestration_owned_matches_passes() {
        let tmp = TestDir::new("xnlh_ops_test");
        let db_path = setup_test_db(&tmp);
        let valid_cloid = "0x0123456789abcdef0123456789abcdef";

        // 本地写入对应快照与 shadow_state
        {
            let conn = Connection::open(&db_path).unwrap();
            conn.execute(
                "INSERT INTO position_snapshots VALUES ('2026-10-17 12:00:00', 'SAMSUNG', 10.0, 100.0)",
                [],
            )
            .unwrap();
            conn.execute(
                "INSERT INTO shadow_state VALUES ('sl_cloid_SAMSUNG', ?1)",
                [valid_cloid],
            )
            .unwrap();
            conn.execute(
                "INSERT INTO shadow_state VALUES ('sl_px_SAMSUNG', '97.0')",
                [],
            )
            .unwrap();
        }

        let positions = vec![mk_pos("XYZ-SMSN", 10.0)];
        let orders = vec![mk_order_full(
            "SAMSUNG",
            "A",
            10.0,
            true,
            true,
            Some("Price below 97.0"),
            Some(valid_cloid),
            201,
        )];
        let broker = MockReconcileBroker::new(positions, orders, false);
        let mut out = Vec::new();

        let res = run_reconcile_with_broker(
            20,
            &db_path,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out,
        )
        .await
        .unwrap();

        assert!(res.is_all_clean(), "{:?}", res.error_summary());
        assert_eq!(res.owned_match_count, 1);
        let text = String::from_utf8_lossy(&out);
        assert!(text.contains("[OK] 有效止损保护 (CLOID 与本地一致)"));
    }

    // 14. 真实全链路编排：有仓缺止损 -> 必须失败阻断！
    #[tokio::test]
    async fn test_orchestration_missing_sl_fails() {
        let tmp = TestDir::new("xnlh_ops_test");
        let db_path = setup_test_db(&tmp);
        {
            let conn = Connection::open(&db_path).unwrap();
            conn.execute(
                "INSERT INTO position_snapshots VALUES ('2026-10-17 12:00:00', 'SAMSUNG', 10.0, 100.0)",
                [],
            )
            .unwrap();
        }

        let positions = vec![mk_pos("XYZ-SMSN", 10.0)];
        let orders = vec![]; // 缺单！
        let broker = MockReconcileBroker::new(positions, orders, false);
        let mut out = Vec::new();

        let res = run_reconcile_with_broker(
            20,
            &db_path,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out,
        )
        .await
        .unwrap();

        assert!(!res.is_all_clean());
        assert_eq!(res.missing_protection_count, 1);
        let text = String::from_utf8_lossy(&out);
        assert!(text.contains("[ALERT] 缺有效止损保护"));
        assert!(text.contains("[ALERT] 链上有活跃持仓，但挂单列表完全为空！"));
    }

    // 15. 真实全链路编排：DEX 掉线 (degraded) -> 必须失败阻断！
    #[tokio::test]
    async fn test_orchestration_degraded_fails() {
        let tmp = TestDir::new("xnlh_ops_test");
        let db_path = setup_test_db(&tmp);
        let broker = MockReconcileBroker::new(vec![], vec![], true); // degraded = true
        let mut out = Vec::new();

        let res = run_reconcile_with_broker(
            20,
            &db_path,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out,
        )
        .await
        .unwrap();

        assert!(!res.is_all_clean());
        assert!(res.positions_degraded);
        let text = String::from_utf8_lossy(&out);
        assert!(text.contains("[FAIL] 持仓数据降级"));
    }

    // 16. 真实全链路编排：链上持仓查询 Err -> 必须记录失败阻断！
    #[tokio::test]
    async fn test_orchestration_query_err_fails() {
        let tmp = TestDir::new("xnlh_ops_test");
        let db_path = setup_test_db(&tmp);
        let broker = MockReconcileBroker::with_pos_err("network connection reset");
        let mut out = Vec::new();

        let res = run_reconcile_with_broker(
            20,
            &db_path,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out,
        )
        .await
        .unwrap();

        assert!(!res.is_all_clean());
        assert!(res.query_failed);
        let text = String::from_utf8_lossy(&out);
        assert!(text.contains("[FAIL] 链上持仓查询失败"));
    }

    // 17. 真实全链路编排：挂单查询 Err -> 必须记录失败阻断！
    #[tokio::test]
    async fn test_orchestration_orders_query_err_fails() {
        let tmp = TestDir::new("xnlh_ops_test");
        let db_path = setup_test_db(&tmp);
        let broker = MockReconcileBroker::with_orders_err("rate limit exceeded");
        let mut out = Vec::new();

        let res = run_reconcile_with_broker(
            20,
            &db_path,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out,
        )
        .await
        .unwrap();

        assert!(!res.is_all_clean());
        assert!(res.query_failed);
        let text = String::from_utf8_lossy(&out);
        assert!(text.contains("[FAIL] 链上挂单查询失败"));
    }

    // 18. 数据库不存在时，只读模式打开必须报错，严禁静默新建 0 字节文件
    #[test]
    fn test_open_trading_db_readonly_non_existent_fails() {
        let tmp = TestDir::new("xnlh_ops_test");
        let missing_path = tmp.path().join("does_not_exist.db");
        let res = open_trading_db_readonly(&missing_path);
        assert!(res.is_err());
        assert!(!missing_path.exists(), "只读模式绝不能自动创建文件");
    }

    // 19. position_snapshots 最新批次取法回归测试
    #[test]
    fn test_query_local_positions_uses_latest_batch() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE position_snapshots (
                ts TEXT NOT NULL, symbol TEXT NOT NULL,
                size REAL NOT NULL, entry_price REAL);
             INSERT INTO position_snapshots VALUES ('2026-09-18 18:59:39', 'NBIS', 1.43, 220.63);
             INSERT INTO position_snapshots VALUES ('2026-09-21 02:36:08', 'SAMSUNG', 1.618, 195.466);",
        )
        .unwrap();

        let local = query_local_positions(&conn).unwrap();
        assert_eq!(local.len(), 1, "{:?}", local);
        assert_eq!(local[0].symbol, "SAMSUNG");

        conn.execute(
            "INSERT INTO position_snapshots VALUES ('2026-09-21 03:00:00', '__FLAT__', 0.0, 0.0)",
            [],
        )
        .unwrap();
        assert!(query_local_positions(&conn).unwrap().is_empty());
    }

    // 20. 空头有仓无单 -> MissingProtection
    #[test]
    fn test_audit_protection_short_missing_orders() {
        let positions = vec![mk_pos("KORU", -5.0)];
        let orders = vec![];
        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &HashMap::new(), &HashMap::new());
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::MissingProtection);
        assert!(reports[0].detail.contains("缺有效止损保护"));
        assert!(used_oids.is_empty());
    }

    // 21. 空头配了错误方向 (配了 A 卖单而非 B 买单) -> MissingProtection
    #[test]
    fn test_audit_protection_short_wrong_side() {
        let positions = vec![mk_pos("KORU", -5.0)];
        let orders = vec![mk_order_full(
            "KORU",
            "A", // 错误方向
            5.0,
            true,
            true,
            Some("Price above 103.0"),
            None,
            301,
        )];
        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &HashMap::new(), &HashMap::new());
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::MissingProtection);
        assert!(used_oids.is_empty());
    }

    // 22. 空头配了错误触发条件 (配了 Price below 而非 Price above) -> MissingProtection
    #[test]
    fn test_audit_protection_short_wrong_condition() {
        let positions = vec![mk_pos("KORU", -5.0)];
        let orders = vec![mk_order_full(
            "KORU",
            "B",
            5.0,
            true,
            true,
            Some("Price below 95.0"), // 错误条件
            None,
            302,
        )];
        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &HashMap::new(), &HashMap::new());
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::MissingProtection);
        assert!(used_oids.is_empty());
    }

    // 23. 同 CLOID 但方向或条件错误的坏订单 -> 绝不能被认定为有效保护，持仓报 MissingProtection
    #[test]
    fn test_audit_protection_same_cloid_bad_side_or_cond_fails() {
        let positions = vec![mk_pos("SAMSUNG", 10.0)];
        let valid_cloid = "0x0123456789abcdef0123456789abcdef";
        // 虽然 cloid 与本地键完全相同，但方向是 B (买)，且条件是 Price above
        let orders = vec![mk_order_full(
            "SAMSUNG",
            "B",
            10.0,
            true,
            true,
            Some("Price above 110.0"),
            Some(valid_cloid),
            303,
        )];
        let mut cloids = HashMap::new();
        cloids.insert("SAMSUNG".to_string(), valid_cloid.to_string());

        let (reports, used_oids) =
            audit_position_protections(&positions, &orders, &cloids, &HashMap::new());
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0].status, ProtectionStatus::MissingProtection);
        assert!(
            used_oids.is_empty(),
            "坏订单绝不可被加入 protected_order_oids"
        );
    }

    // 24. 标的命名空间与别名规范：SMSN 与 SAMSUNG 互认，SKHX 与 SKHYNIX 互认，无关标的不混淆
    #[test]
    fn test_audit_protection_alias_and_namespace_matching() {
        // SMSN vs SAMSUNG
        let pos_smsn = vec![mk_pos("XYZ-SMSN", 10.0)];
        let ord_samsung = vec![mk_order_full(
            "SAMSUNG",
            "A",
            10.0,
            true,
            true,
            Some("Price below 97.0"),
            None,
            401,
        )];
        let (rep1, oids1) =
            audit_position_protections(&pos_smsn, &ord_samsung, &HashMap::new(), &HashMap::new());
        assert_eq!(rep1.len(), 1);
        assert_eq!(rep1[0].status, ProtectionStatus::UnknownAttribution);
        assert!(oids1.contains(&401));

        // SKHX vs SKHYNIX
        let pos_skhx = vec![mk_pos("SKHX", 5.0)];
        let ord_skhynix = vec![mk_order_full(
            "XYZ-SKHYNIX",
            "A",
            5.0,
            true,
            true,
            Some("Price below 150.0"),
            None,
            402,
        )];
        let (rep2, oids2) =
            audit_position_protections(&pos_skhx, &ord_skhynix, &HashMap::new(), &HashMap::new());
        assert_eq!(rep2.len(), 1);
        assert_eq!(rep2[0].status, ProtectionStatus::UnknownAttribution);
        assert!(oids2.contains(&402));

        // 无关标的不匹配 (SAMSUNG vs BTC)
        let pos_other = vec![mk_pos("BTC", 1.0)];
        let (rep3, oids3) =
            audit_position_protections(&pos_other, &ord_samsung, &HashMap::new(), &HashMap::new());
        assert_eq!(rep3.len(), 1);
        assert_eq!(rep3[0].status, ProtectionStatus::MissingProtection);
        assert!(oids3.is_empty());
    }

    // 25. 兼容旧签名的 classify_open_orders 测试
    #[test]
    fn test_classify_open_orders_compat() {
        let valid_cloid = "0x0123456789abcdef0123456789abcdef";
        let orders = vec![
            mk_order_full(
                "SAMSUNG",
                "A",
                10.0,
                true,
                true,
                Some("Price below 97.0"),
                Some(valid_cloid),
                501,
            ),
            mk_order_full(
                "SAMSUNG",
                "A",
                10.0,
                true,
                true,
                Some("Price below 97.0"),
                Some("0x99999999999999999999999999999999"),
                502,
            ),
        ];
        let mut held = BTreeSet::new();
        held.insert("SAMSUNG".to_string());
        let mut cloids = HashMap::new();
        cloids.insert("SAMSUNG".to_string(), valid_cloid.to_string());

        let (expected, unexpected) = classify_open_orders(&orders, &held, &cloids);
        assert_eq!(expected.len(), 1);
        assert!(expected[0].contains("预期止损单"));
        assert_eq!(unexpected.len(), 1);
        assert!(unexpected[0].contains("[ALERT] 保护单 cloid 与本地键不符"));
    }

    // 26. RawPosition 非法/NaN/Inf/无法解析 阻断对账并产生警报
    #[test]
    fn test_reconcile_positions_diff_nan_inf_unparsable() {
        let local = vec![LocalPosition {
            symbol: "SAMSUNG".to_string(),
            quantity: 10.0,
            entry_price: 100.0,
        }];

        // szi 为无法解析的字符串
        let chain_unparsable = vec![RawPosition {
            coin: "SAMSUNG".to_string(),
            szi: "not-a-number".to_string(),
            entry_px: Some("100.0".to_string()),
        }];
        let (alerts, mismatch) = reconcile_positions_diff(&local, &chain_unparsable);
        assert!(mismatch);
        assert!(alerts.iter().any(|a| a.contains("无法解析为有限浮点数")));

        // szi 为 NaN
        let chain_nan = vec![RawPosition {
            coin: "SAMSUNG".to_string(),
            szi: "NaN".to_string(),
            entry_px: Some("100.0".to_string()),
        }];
        let (alerts, mismatch) = reconcile_positions_diff(&local, &chain_nan);
        assert!(mismatch);
        assert!(alerts.iter().any(|a| a.contains("无法解析为有限浮点数")));
    }

    // 27. SQLite 损坏行 (数据损坏) 必须立即抛错 Err，严禁 flatten 吞错成空仓
    #[test]
    fn test_query_local_positions_corrupted_row_fails() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE position_snapshots (
                ts TEXT NOT NULL, symbol TEXT NOT NULL,
                size REAL NOT NULL, entry_price REAL);
             INSERT INTO position_snapshots VALUES ('2026-10-17 12:00:00', 'SAMSUNG', 'corrupted_not_a_real', 100.0);",
        )
        .unwrap();

        let res = query_local_positions(&conn);
        assert!(res.is_err(), "遇到损坏行必须传播 Err，不得静默跳过");
    }

    // 28. 全链路编排：远端有持仓、本地无仓（残仓），且无单 -> 必须报警并阻断
    #[tokio::test]
    async fn test_orchestration_chain_has_pos_local_flat_fails() {
        let tmp = TestDir::new("xnlh_ops_test");
        let db_path = setup_test_db(&tmp);
        // 本地空仓 (__FLAT__)
        {
            let conn = Connection::open(&db_path).unwrap();
            conn.execute(
                "INSERT INTO position_snapshots VALUES ('2026-10-17 12:00:00', '__FLAT__', 0.0, 0.0)",
                [],
            )
            .unwrap();
        }

        let positions = vec![mk_pos("XYZ-SMSN", 10.0)];
        let orders = vec![];
        let broker = MockReconcileBroker::new(positions, orders, false);
        let mut out = Vec::new();

        let res = run_reconcile_with_broker(
            20,
            &db_path,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out,
        )
        .await
        .unwrap();

        assert!(!res.is_all_clean());
        assert!(res.position_mismatch);
        assert_eq!(res.missing_protection_count, 1);
        let text = String::from_utf8_lossy(&out);
        assert!(text.contains("[ALERT] 链上残仓 (本地无持仓记录)"));
        assert!(text.contains("[ALERT] 缺有效止损保护"));
    }

    // 29. 全链路编排：远端无仓但有挂单（孤儿单） -> 必须作为未归因挂单阻断
    #[tokio::test]
    async fn test_orchestration_orphan_orders_fails() {
        let tmp = TestDir::new("xnlh_ops_test");
        let db_path = setup_test_db(&tmp);

        let positions = vec![]; // 空仓
        let orders = vec![mk_order_full(
            "SAMSUNG",
            "A",
            10.0,
            true,
            true,
            Some("Price below 97.0"),
            None,
            601,
        )]; // 孤儿单！
        let broker = MockReconcileBroker::new(positions, orders, false);
        let mut out = Vec::new();

        let res = run_reconcile_with_broker(
            20,
            &db_path,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out,
        )
        .await
        .unwrap();

        assert!(!res.is_all_clean());
        assert_eq!(res.unexpected_orders_count, 1);
        let text = String::from_utf8_lossy(&out);
        assert!(text.contains("[ALERT] 未归因/滞留挂单"));
    }

    // 30. 全链路编排：未知/失败之后新一轮完整恢复可正常通过
    #[tokio::test]
    async fn test_orchestration_recovery_after_failure() {
        let tmp = TestDir::new("xnlh_ops_test");
        let db_path = setup_test_db(&tmp);
        let valid_cloid = "0x0123456789abcdef0123456789abcdef";

        {
            let conn = Connection::open(&db_path).unwrap();
            conn.execute(
                "INSERT INTO position_snapshots VALUES ('2026-10-17 12:00:00', 'SAMSUNG', 10.0, 100.0)",
                [],
            )
            .unwrap();
            conn.execute(
                "INSERT INTO shadow_state VALUES ('sl_cloid_SAMSUNG', ?1)",
                [valid_cloid],
            )
            .unwrap();
            conn.execute(
                "INSERT INTO shadow_state VALUES ('sl_px_SAMSUNG', '97.0')",
                [],
            )
            .unwrap();
        }

        // 第 1 轮：缺单，失败
        let broker_bad = MockReconcileBroker::new(vec![mk_pos("SAMSUNG", 10.0)], vec![], false);
        let mut out1 = Vec::new();
        let res1 = run_reconcile_with_broker(
            20,
            &db_path,
            &broker_bad,
            "0x1111111111111111111111111111111111111111",
            &mut out1,
        )
        .await
        .unwrap();
        assert!(!res1.is_all_clean());

        // 第 2 轮：补齐正确有效保护单，同 DB 恢复通过
        let orders_good = vec![mk_order_full(
            "SAMSUNG",
            "A",
            10.0,
            true,
            true,
            Some("Price below 97.0"),
            Some(valid_cloid),
            701,
        )];
        let broker_good =
            MockReconcileBroker::new(vec![mk_pos("SAMSUNG", 10.0)], orders_good, false);
        let mut out2 = Vec::new();
        let res2 = run_reconcile_with_broker(
            20,
            &db_path,
            &broker_good,
            "0x1111111111111111111111111111111111111111",
            &mut out2,
        )
        .await
        .unwrap();
        assert!(res2.is_all_clean(), "{:?}", res2.error_summary());
        assert_eq!(res2.owned_match_count, 1);
    }

    // 31. R1 修复验证：查询过程中发生 DEX 掉线 (false -> true)，必须被捕获阻断；下一轮恢复 (true -> false)
    struct DynamicDegradedBroker {
        positions: Vec<hl_client::HlPosition>,
        orders: Vec<hl_client::HlOpenOrder>,
        degraded: std::sync::Arc<AtomicBool>,
        flip_on_query: std::sync::Arc<AtomicBool>,
    }

    impl ReconcileBroker for DynamicDegradedBroker {
        async fn get_positions(&self) -> Result<Vec<hl_client::HlPosition>> {
            if self.flip_on_query.load(Ordering::SeqCst) {
                // 模拟查询中途某 DEX 失败，原子标志翻转为 true 并返回空集合
                self.degraded.store(true, Ordering::SeqCst);
                return Ok(vec![]);
            }
            Ok(self.positions.clone())
        }
        async fn get_open_orders(&self) -> Result<Vec<hl_client::HlOpenOrder>> {
            Ok(self.orders.clone())
        }
        fn positions_degraded(&self) -> bool {
            self.degraded.load(Ordering::SeqCst)
        }
    }

    #[tokio::test]
    async fn test_degraded_during_fetch_and_recovery() {
        let tmp = TestDir::new("xnlh_ops_dyn_deg");
        let db = setup_test_db(&tmp);
        let degraded = std::sync::Arc::new(AtomicBool::new(false));
        let flip = std::sync::Arc::new(AtomicBool::new(true));

        let broker = DynamicDegradedBroker {
            positions: vec![],
            orders: vec![],
            degraded: degraded.clone(),
            flip_on_query: flip.clone(),
        };

        // 第 1 轮：查询前 degraded=false，但在 get_positions 中翻转为 true
        let mut out1 = Vec::new();
        let r1 = run_reconcile_with_broker(
            20,
            &db,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out1,
        )
        .await
        .unwrap();

        assert!(broker.positions_degraded());
        assert!(!r1.is_all_clean(), "查询中途降级必须判定为不通过");
        assert!(r1.positions_degraded);
        let text1 = String::from_utf8_lossy(&out1);
        assert!(text1.contains("[FAIL] 持仓数据降级"));
        assert!(!text1.contains("[PASS] 链上账户空仓且无任何挂单"));

        // 第 2 轮：同一 broker 恢复为正常 (flip=false, degraded=false)
        flip.store(false, Ordering::SeqCst);
        degraded.store(false, Ordering::SeqCst);
        let mut out2 = Vec::new();
        let r2 = run_reconcile_with_broker(
            20,
            &db,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out2,
        )
        .await
        .unwrap();

        assert!(!broker.positions_degraded());
        assert!(r2.is_all_clean(), "恢复后必须判定为通过");
        assert!(!r2.positions_degraded);
        let text2 = String::from_utf8_lossy(&out2);
        assert!(text2.contains("[PASS] 链上账户空仓且无任何挂单"));
    }

    // 32. R2 修复验证：缺失、非数字、非正数、NaN/Inf 本地止损价绝不能判定为 OwnedMatch，必须为 UnknownAttribution
    #[tokio::test]
    async fn test_missing_or_bad_stop_price_rejects_owned_match() {
        let invalid_cases = vec![
            None,
            Some("not-a-price"),
            Some("-97.0"),
            Some("0.0"),
            Some("NaN"),
            Some("inf"),
        ];

        let cloid = "0x0123456789abcdef0123456789abcdef";

        for bad_px in invalid_cases {
            let tmp = TestDir::new("xnlh_ops_bad_px");
            let db = setup_test_db(&tmp);
            {
                let conn = Connection::open(&db).unwrap();
                conn.execute(
                    "INSERT INTO position_snapshots VALUES ('2026-10-17 12:00:00','SAMSUNG',10.0,100.0)",
                    [],
                )
                .unwrap();
                conn.execute(
                    "INSERT INTO shadow_state VALUES ('sl_cloid_SAMSUNG', ?1)",
                    [cloid],
                )
                .unwrap();
                if let Some(px_str) = bad_px {
                    conn.execute(
                        "INSERT INTO shadow_state VALUES ('sl_px_SAMSUNG', ?1)",
                        [px_str],
                    )
                    .unwrap();
                }
            }

            let broker = MockReconcileBroker::new(
                vec![mk_pos("SAMSUNG", 10.0)],
                vec![mk_order_full(
                    "SAMSUNG",
                    "A",
                    10.0,
                    true,
                    true,
                    Some("Price below 97.0"),
                    Some(cloid),
                    888,
                )],
                false,
            );

            let mut out = Vec::new();
            let r = run_reconcile_with_broker(
                20,
                &db,
                &broker,
                "0x1111111111111111111111111111111111111111",
                &mut out,
            )
            .await
            .unwrap();

            assert!(
                !r.is_all_clean(),
                "bad_px={:?} 时绝不能判定全部正常",
                bad_px
            );
            assert_eq!(
                r.owned_match_count, 0,
                "bad_px={:?} 时绝不能计入 owned_match_count",
                bad_px
            );
            assert_eq!(
                r.unknown_attribution_count, 1,
                "bad_px={:?} 时必须归入 unknown_attribution_count",
                bad_px
            );
        }

        // 正向对照组：合法正数价格 97.0 且在容差内 -> OwnedMatch
        {
            let tmp = TestDir::new("xnlh_ops_good_px");
            let db = setup_test_db(&tmp);
            {
                let conn = Connection::open(&db).unwrap();
                conn.execute(
                    "INSERT INTO position_snapshots VALUES ('2026-10-17 12:00:00','SAMSUNG',10.0,100.0)",
                    [],
                )
                .unwrap();
                conn.execute(
                    "INSERT INTO shadow_state VALUES ('sl_cloid_SAMSUNG', ?1)",
                    [cloid],
                )
                .unwrap();
                conn.execute(
                    "INSERT INTO shadow_state VALUES ('sl_px_SAMSUNG', '97.0')",
                    [],
                )
                .unwrap();
            }

            let broker = MockReconcileBroker::new(
                vec![mk_pos("SAMSUNG", 10.0)],
                vec![mk_order_full(
                    "SAMSUNG",
                    "A",
                    10.0,
                    true,
                    true,
                    Some("Price below 97.0"),
                    Some(cloid),
                    889,
                )],
                false,
            );

            let mut out = Vec::new();
            let r = run_reconcile_with_broker(
                20,
                &db,
                &broker,
                "0x1111111111111111111111111111111111111111",
                &mut out,
            )
            .await
            .unwrap();

            assert!(r.is_all_clean(), "合法价格必须全部通过");
            assert_eq!(r.owned_match_count, 1);
            assert_eq!(r.unknown_attribution_count, 0);
        }
    }

    // 33. R3 修复验证：evaluate_reconcile_result 命令出口转换行为测试
    #[test]
    fn test_evaluate_reconcile_result_behavior() {
        // 场景 1: 完全正常 -> Ok(())
        let clean = ReconcileSummary {
            owned_match_count: 1,
            ..Default::default()
        };
        assert!(evaluate_reconcile_result(&clean).is_ok());

        // 场景 2: 缺止损保护 -> Err 且包含错误细节
        let missing = ReconcileSummary {
            missing_protection_count: 1,
            ..Default::default()
        };
        let err1 = evaluate_reconcile_result(&missing).unwrap_err();
        assert!(err1.to_string().contains("存在 1 笔持仓缺少有效止损"));

        // 场景 3: 归属未知 -> Err 且包含归属未知
        let unknown = ReconcileSummary {
            unknown_attribution_count: 2,
            ..Default::default()
        };
        let err2 = evaluate_reconcile_result(&unknown).unwrap_err();
        assert!(err2.to_string().contains("存在 2 笔止损单归属未知"));

        // 场景 4: DEX 降级 -> Err
        let deg = ReconcileSummary {
            positions_degraded: true,
            errors: vec!["持仓数据降级".to_string()],
            ..Default::default()
        };
        let err3 = evaluate_reconcile_result(&deg).unwrap_err();
        assert!(err3.to_string().contains("持仓数据降级"));

        // 场景 5: 查询失败 -> Err
        let q_err = ReconcileSummary {
            query_failed: true,
            errors: vec!["网络超时".to_string()],
            ..Default::default()
        };
        let err4 = evaluate_reconcile_result(&q_err).unwrap_err();
        assert!(err4.to_string().contains("网络超时"));

        // 场景 6: 滞留挂单 -> Err
        let unexp = ReconcileSummary {
            unexpected_orders_count: 1,
            ..Default::default()
        };
        let err5 = evaluate_reconcile_result(&unexp).unwrap_err();
        assert!(err5.to_string().contains("存在 1 笔未归因/滞留挂单"));
    }

    // 34. R3 边界回归：缺少 trades 表分支绝不能掩盖前置保护与对账错误
    #[tokio::test]
    async fn test_missing_trades_table_does_not_mask_error() {
        let tmp = TestDir::new("xnlh_ops_no_trades");
        let db = tmp.path().join("no_trades.db");
        // 仅建 position_snapshots，不建 trades 表
        {
            let conn = Connection::open(&db).unwrap();
            conn.execute_batch(
                "CREATE TABLE position_snapshots (
                    ts TEXT NOT NULL, symbol TEXT NOT NULL,
                    size REAL NOT NULL, entry_price REAL);
                 INSERT INTO position_snapshots VALUES ('2026-10-17 12:00:00','SAMSUNG',10.0,100.0);",
            )
            .unwrap();
        }

        // 有仓无单（严重缺陷）
        let broker = MockReconcileBroker::new(vec![mk_pos("SAMSUNG", 10.0)], vec![], false);
        let mut out = Vec::new();
        let summary = run_reconcile_with_broker(
            20,
            &db,
            &broker,
            "0x1111111111111111111111111111111111111111",
            &mut out,
        )
        .await
        .unwrap();

        // 验证 summary 保持缺保护报警
        assert!(!summary.is_all_clean());
        assert_eq!(summary.missing_protection_count, 1);

        // 验证生产出口判定返回 Err，绝不被 trades 表缺失的空分支覆盖
        let err = evaluate_reconcile_result(&summary).unwrap_err();
        assert!(err.to_string().contains("存在 1 笔持仓缺少有效止损"));
    }
}
