use anyhow::{Context, Result};
use rusqlite::{params, Connection};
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

/// 挂单归因: 引擎自挂的 SL 用 **cloid 与本地键精确匹配** 认定 (HL 响应无 "sl"/"tp"
/// 分类字段, 旧 `tpsl == Some("sl")` 判据恒假 —— 2026-09-21 云端实证); 本地无键时
/// 退回"保护单谓词 (触发+reduce-only) + 标的在持仓"软认定; 其余一律告警。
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
                if o.cloid.as_deref() == Some(stored.as_str()) {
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
                    expected.push(format!(
                        "[OK] 保护性触发单 (本地无 cloid 键, 建议核对): {}",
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

#[derive(Debug, Clone, PartialEq)]
pub struct LocalPosition {
    pub symbol: String,
    pub quantity: f64,
    pub entry_price: f64,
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

pub fn query_local_positions(conn: &Connection) -> Result<Vec<LocalPosition>> {
    // T-75: 原读 shadow_positions (Python 引擎写的, Rust 不写, 表里不存在) → 恒空,
    // 配上恒空的链上查询 = 永远 [PASS] 假绿灯。改读引擎实写的 position_snapshots。
    // 2026-09-21: 再修"逐标的取最新行"—— 平仓标的的残留快照会被误报幽灵仓
    // (09-18 NBIS 平仓后实测)。改为取**最新一批**(同一 ts 的整批, 与面板
    // engine_positions 同口径): 批次语义 = 引擎最近一次采样的全部活跃持仓,
    // 空仓时引擎写 __FLAT__ 哨兵行, 因此残留行天然被排除。
    let mut stmt = conn.prepare(
        "SELECT symbol, size, entry_price
         FROM position_snapshots
         WHERE ts = (SELECT MAX(ts) FROM position_snapshots)
           AND symbol <> '__FLAT__'
           AND ABS(size) > 1e-6",
    )?;
    let rows = stmt.query_map([], |row| {
        Ok(LocalPosition {
            symbol: row.get(0)?,
            quantity: row.get(1)?,
            entry_price: row.get::<_, Option<f64>>(2)?.unwrap_or(0.0),
        })
    })?;

    let mut list = Vec::new();
    for r in rows.flatten() {
        list.push(r);
    }
    Ok(list)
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

    let mut chain_map: HashMap<String, &RawPosition> = HashMap::new();
    for cp in on_chain_positions {
        let sz: f64 = cp.szi.parse().unwrap_or(0.0);
        if sz.abs() > 1e-6 {
            let norm = normalize_symbol(&cp.coin);
            chain_map.insert(norm, cp);
        }
    }

    // 1. 核对链上持仓 vs 本地持仓
    for (coin_norm, cp) in &chain_map {
        let chain_sz: f64 = cp.szi.parse().unwrap_or(0.0);
        match local_map.get(coin_norm) {
            Some(lp) => {
                // R3: 此前只比 abs(size) —— 本地空仓对链上同量多仓 (方向反了) 也判"对齐"
                // 静默通过。szi 与 quantity 都是带符号量, 方向必须同比。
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
                // R3/R5: 成本价核对 (RawPosition.entry_px 此前写入后无人读取)。
                // 本地快照的 entry_price 来自上一轮 clearinghouseState, 链上是即时值;
                // 正常应一致, 偏差 >1% 说明一侧陈旧或仓位被换过。容差放到 1% 是因为
                // 快照是周期采样, 跳市/搬仓会带来合理漂移, 不宜按精确值报。
                if let Some(ep_str) = &cp.entry_px {
                    if let Ok(ep) = ep_str.parse::<f64>() {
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

pub async fn run_reconcile(limit: usize, trading_db_path: &Path) -> Result<()> {
    crate::heartbeat::load_dotenv();

    let conn = Connection::open(trading_db_path)
        .with_context(|| format!("未找到交易数据库: {}", trading_db_path.display()))?;

    println!("================================================================");
    println!("  [xnlh-ops reconcile] 实盘状态对账与链上一致性核查");
    println!("================================================================");

    // 1. 持仓核对 (本地 shadow_positions vs 链上 clearingHouseState)
    let local_positions = query_local_positions(&conn)?;
    let user_addr = resolve_user_address();

    println!("  --- 1. 持仓与挂单核对 ---");
    println!("  本地记录活跃持仓: {} 笔", local_positions.len());
    for lp in &local_positions {
        println!(
            "    · 本地持仓: {:<10} 数量: {:<10.4} 成本价: ${:.4}",
            lp.symbol, lp.quantity, lp.entry_price
        );
    }

    if let Some(user) = user_addr {
        println!("  正在查询 Hyperliquid 链上状态 (用户: {})...", user);

        // T-75: 原手写 clearinghouseState 不带 dex, 只查主 DEX; 生产池全在 xyz → 链上恒空。
        // 改用 HlClient::get_positions() (client.rs:520), 已聚合主 DEX + xyz。
        let client = match hl_client::HlConfig::from_env() {
            Ok(cfg) => match hl_client::HlClient::new(cfg).await {
                Ok(c) => Some(c),
                Err(e) => {
                    println!("  [WARN] 初始化 HlClient 失败: {:#}", e);
                    None
                }
            },
            Err(e) => {
                println!("  [WARN] 读取 HL 配置失败: {:#}", e);
                None
            }
        };

        // 归因集合 = 本地快照 ∪ 链上持仓 (一侧查询失败时另一侧兜底)
        let mut held_symbols: BTreeSet<String> = local_positions
            .iter()
            .map(|lp| normalize_symbol(&lp.symbol))
            .collect();

        // 引擎自挂 SL 的本地凭据: sl_cloid_{sym} → cloid hex
        let engine_sl_cloids: HashMap<String, String> = {
            let mut out = HashMap::new();
            if let Ok(mut st) =
                conn.prepare("SELECT key, value FROM shadow_state WHERE key LIKE 'sl_cloid_%'")
            {
                if let Ok(rows) =
                    st.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))
                {
                    for (k, v) in rows.flatten() {
                        out.insert(k["sl_cloid_".len()..].to_string(), v);
                    }
                }
            }
            out
        };

        match client {
            Some(client) => {
                match client.get_positions().await {
                    Ok(hl_positions) => {
                        let mut on_chain_raw = Vec::new();
                        for p in hl_positions {
                            if p.size.abs() > 1e-6 {
                                let ep = p.entry_price.map(|v| v.as_f64()).unwrap_or(0.0);
                                println!(
                                    "    · 链上持仓: {:<10} 数量: {:<10.4} 开仓均价: ${:.4} 浮盈: ${:.4}",
                                    p.symbol.as_str(), p.size, ep, p.unrealized_pnl
                                );
                                on_chain_raw.push(RawPosition {
                                    coin: p.symbol.as_str().to_string(),
                                    szi: p.size.to_string(),
                                    entry_px: Some(ep.to_string()),
                                });
                            }
                        }

                        let (alerts, has_mismatch) =
                            reconcile_positions_diff(&local_positions, &on_chain_raw);
                        if has_mismatch {
                            for a in &alerts {
                                println!("  {}", a);
                            }
                        } else {
                            println!("  [PASS] 链上持仓与本地 position_snapshots 100% 对齐，无异常残仓。");
                        }
                        for p in &on_chain_raw {
                            held_symbols.insert(normalize_symbol(&p.coin));
                        }
                    }
                    Err(e) => println!("  [WARN] 链上持仓查询失败: {:#}", e),
                }

                // 挂单核对: 必须走 HlClient::get_open_orders (聚合主 DEX + 全部 builder DEX)。
                // 原手写 openOrders 只查主 DEX, 而生产池全在 xyz → 恒空 → "[PASS] 无滞留挂单"
                // 是与持仓同型的假绿灯 (2026-09-21 云端实证: xyz 上的 SL 触发单在原查询里
                // 完全不可见)。预期挂单 = 持仓标的的 reduce-only SL 触发单, 其余一律告警。
                match client.get_open_orders().await {
                    Ok(orders) => {
                        if orders.is_empty() {
                            println!("  [PASS] 链上无任何挂单 (全 DEX 已扫)。");
                        }
                        let (expected, unexpected) =
                            classify_open_orders(&orders, &held_symbols, &engine_sl_cloids);
                        for l in &expected {
                            println!("  {}", l);
                        }
                        for l in &unexpected {
                            println!("  {}", l);
                        }
                        if !unexpected.is_empty() {
                            println!("  ⚠ 存在未归因挂单 — 人工核对是否孤儿止损/残留限价单。");
                        }
                    }
                    Err(e) => println!("  [WARN] 链上挂单查询失败: {:#}", e),
                }
            }
            None => println!("  [WARN] 链上查询不可用 (凭据未配置)"),
        }
    } else {
        println!("  [INFO] 未配置 HL_MASTER_ADDRESS / WALLET_ADDRESS，跳过链上实时比对。");
    }

    // 2. 现有 trades 表逐笔平仓成交汇总 (保留现有功能)
    println!("\n  --- 2. 最近 {} 笔平仓成交明细 ---", limit);

    let trades_exist: bool = conn
        .query_row(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='trades'",
            [],
            |r| r.get::<_, i64>(0),
        )
        .map(|c| c > 0)
        .unwrap_or(false);

    if !trades_exist {
        println!("  trades 表不存在，无成交记录。");
        return Ok(());
    }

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

    println!(
        "{:<8} {:<5} {:<10} {:<10} {:<10} {:<8} {:<16} {}",
        "标的", "方向", "开仓价", "平仓价", "盈亏(U)", "手续费", "出场定因", "平仓时间"
    );
    println!("{}", "-".repeat(88));

    for r in rows {
        let (sym, side, ep, xp, pnl, fee, reason, xt) = r?;
        total_pnl += pnl;
        if pnl > 0.0 {
            wins += 1;
        } else {
            losses += 1;
        }

        println!(
            "{:<8} {:<5} {:<10.4} {:<10.4} {:<+10.2} {:<8.4} {:<16} {}",
            sym,
            side,
            ep,
            xp,
            pnl,
            fee,
            reason.unwrap_or_else(|| "--".to_string()),
            xt.unwrap_or_else(|| "--".to_string())
        );
    }

    let total = wins + losses;
    let win_rate = if total > 0 {
        (wins as f64 / total as f64) * 100.0
    } else {
        0.0
    };

    println!("{}", "=".repeat(88));
    println!(
        "  样本总笔数: {} 笔 | 胜场: {} | 负场: {} | 胜率: {:.1}%",
        total, wins, losses, win_rate
    );
    println!("  区间累计净盈亏: {:+.2} USDC", total_pnl);

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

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

    // R3: 方向反了但数量一致 —— 旧实现只比 abs(size), 这种会静默判"对齐"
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

    // R3: 成本价偏差 >1% 要报 (容差内不报)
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
        let (local, chain) = mk("115.4"); // 偏差 0.35% < 1% 容差
        let (alerts, mismatch) = reconcile_positions_diff(&local, &chain);
        assert!(!mismatch, "容差内不应报警: {:?}", alerts);

        let (local, chain) = mk("118.0"); // 偏差 2.6% > 1% 容差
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

    fn mk_order(
        sym: &str,
        is_trigger: bool,
        reduce_only: bool,
        cloid: Option<&str>,
    ) -> hl_client::HlOpenOrder {
        hl_client::HlOpenOrder {
            symbol: quant_core::Symbol::new(sym),
            oid: 1,
            limit_px: quant_core::Price::new(100.0).unwrap(),
            quantity: quant_core::Quantity::new(1.0).unwrap(),
            side: "A".to_string(),
            timestamp_ms: 0,
            is_trigger,
            trigger_condition: is_trigger.then(|| "Price below 100.0".to_string()),
            cloid: cloid.map(|s| s.to_string()),
            reduce_only,
        }
    }

    // 2026-09-21: 挂单归因 —— cloid 精确匹配 / 无本地键的持仓保护单软认定 / 其余告警
    #[test]
    fn test_classify_open_orders_expected_vs_unattributed() {
        let held: BTreeSet<String> = ["SAMSUNG".to_string(), "KORU".to_string()]
            .into_iter()
            .collect();
        let mut cloids: HashMap<String, String> = HashMap::new();
        cloids.insert("SAMSUNG".to_string(), "0xaaa".to_string());
        let orders = vec![
            mk_order("XYZ-SMSN", true, true, Some("0xaaa")), // cloid 与本地键一致 → 预期
            mk_order("KORU", true, true, None),              // 保护单 + 持仓 (本地无键) → 软认定
            mk_order("XYZ-NBIS", true, true, Some("0xbbb")), // 保护单但无持仓 → 孤儿
            mk_order("XYZ-ARM", false, false, None),         // 普通限价单 → 未归因
        ];
        let (expected, unexpected) = classify_open_orders(&orders, &held, &cloids);
        assert_eq!(expected.len(), 2, "{:?}", expected);
        assert!(
            expected.iter().any(|l| l.contains("SAMSUNG")),
            "{:?}",
            expected
        );
        assert!(
            expected.iter().any(|l| l.contains("KORU")),
            "{:?}",
            expected
        );
        assert_eq!(unexpected.len(), 2, "{:?}", unexpected);
        assert!(
            unexpected.iter().any(|l| l.contains("NBIS")),
            "{:?}",
            unexpected
        );
        assert!(
            unexpected.iter().any(|l| l.contains("ARM")),
            "{:?}",
            unexpected
        );
    }

    // 本地有 cloid 键但挂单 cloid 不符 → 必须告警 (而非静默)
    #[test]
    fn test_classify_open_orders_cloid_mismatch_alerted() {
        let held: BTreeSet<String> = ["SAMSUNG".to_string()].into_iter().collect();
        let mut cloids: HashMap<String, String> = HashMap::new();
        cloids.insert("SAMSUNG".to_string(), "0xaaa".to_string());
        let orders = vec![mk_order("XYZ-SMSN", true, true, Some("0xccc"))];
        let (expected, unexpected) = classify_open_orders(&orders, &held, &cloids);
        assert!(expected.is_empty(), "{:?}", expected);
        assert_eq!(unexpected.len(), 1, "{:?}", unexpected);
        assert!(unexpected[0].contains("cloid"), "{:?}", unexpected);
    }

    // 2026-09-21: 本地持仓必须取最新一批 —— 平仓标的残留行不得误报幽灵仓 (09-18 NBIS 实测)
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

        // 最新一批只含 SAMSUNG —— NBIS 残留行 (平仓标的) 不得出现
        let local = query_local_positions(&conn).unwrap();
        assert_eq!(local.len(), 1, "{:?}", local);
        assert_eq!(local[0].symbol, "SAMSUNG");

        // 空仓哨兵批 → 本地持仓为空
        conn.execute(
            "INSERT INTO position_snapshots VALUES ('2026-09-21 03:00:00', '__FLAT__', 0.0, 0.0)",
            [],
        )
        .unwrap();
        assert!(query_local_positions(&conn).unwrap().is_empty());

        // 空表不报错
        let empty = Connection::open_in_memory().unwrap();
        empty
            .execute_batch(
                "CREATE TABLE position_snapshots (
                    ts TEXT NOT NULL, symbol TEXT NOT NULL,
                    size REAL NOT NULL, entry_price REAL);",
            )
            .unwrap();
        assert!(query_local_positions(&empty).unwrap().is_empty());
    }
}
