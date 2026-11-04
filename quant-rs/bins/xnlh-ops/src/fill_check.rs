use anyhow::{ensure, Result};
use hl_client::models::{HlFill, LedgerScope};
use rusqlite::Connection;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, HashMap};

#[derive(Debug)]
pub struct CloseOrder<'a> {
    pub oid: u64,
    pub fills: Vec<&'a HlFill>,
}

impl CloseOrder<'_> {
    fn direction(&self) -> &str {
        self.fills[0].dir.strip_prefix("Close ").unwrap()
    }

    pub fn summary(&self) -> String {
        let last = self.fills.last().unwrap();
        let ts = chrono::DateTime::from_timestamp_millis(last.time_ms)
            .map(super::beijing_display)
            .unwrap_or_else(|| "时间不可用".to_owned());
        format!(
            "{} {} · 订单 {} · {} 条成交 · 数量 {}",
            ts,
            last.symbol.as_str(),
            self.oid,
            self.fills.len(),
            self.fills.iter().map(|f| f.sz).sum::<f64>()
        )
    }
}

pub fn close_orders(fills: &[HlFill]) -> Result<Vec<CloseOrder<'_>>> {
    let mut orders: BTreeMap<_, Vec<&HlFill>> = BTreeMap::new();
    let mut tids = HashMap::new();
    for fill in fills.iter().filter(|f| f.dir.starts_with("Close")) {
        ensure!(
            matches!(fill.dir.as_str(), "Close Long" | "Close Short")
                && fill.sz.is_finite()
                && fill.sz > 0.0
                && fill.px.is_finite()
                && fill.px > 0.0
                && fill.oid != 0
                && chrono::DateTime::from_timestamp_millis(fill.time_ms).is_some(),
            "平仓成交回报字段不可用"
        );
        if fill.tid != 0 {
            if let Some(prior) = tids.insert(fill.tid, fill) {
                ensure!(prior == fill, "同一成交 ID 的回报互相冲突");
                continue;
            }
        }
        let group = orders.entry(fill.oid).or_default();
        if let Some(first) = group.first() {
            ensure!(
                first.symbol == fill.symbol && first.dir == fill.dir,
                "同一订单的平仓标的或方向互相冲突"
            );
        }
        group.push(fill);
    }
    Ok(orders
        .into_iter()
        .map(|(oid, mut fills)| {
            fills.sort_by_key(|fill| fill.time_ms);
            CloseOrder { oid, fills }
        })
        .collect())
}

#[derive(Deserialize)]
struct Ownership {
    scope: LedgerScope,
    oid: u64,
    cloid: String,
    trade_id: String,
    symbol: String,
    direction: i32,
    opening: bool,
}

struct BookedClose {
    id: String,
    symbol: String,
    direction: String,
    time_ms: Option<i64>,
    price: f64,
    qty: Option<f64>,
    external: bool,
    ownership: Vec<Ownership>,
}

fn has_table(conn: &Connection, name: &str) -> rusqlite::Result<bool> {
    conn.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name=?1)",
        [name],
        |row| row.get(0),
    )
}

fn load_booked(conn: &Connection) -> Result<Vec<BookedClose>> {
    let mut stmt = conn
        .prepare("SELECT trade_id,symbol,direction,exit_time,exit_price,exit_type FROM trades")?;
    let mut booked = stmt
        .query_map([], |r| {
            Ok(BookedClose {
                id: r.get(0)?,
                symbol: r.get(1)?,
                direction: r.get(2)?,
                time_ms: r
                    .get::<_, Option<String>>(3)?
                    .as_deref()
                    .and_then(super::parse_ts_ms),
                price: r.get(4)?,
                qty: None,
                external: matches!(
                    r.get::<_, Option<String>>(5)?.as_deref(),
                    Some("external_close" | "exchange_sl")
                ),
                ownership: Vec::new(),
            })
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let ids: HashMap<_, _> = booked
        .iter()
        .enumerate()
        .map(|(i, trade)| (trade.id.clone(), i))
        .collect();

    if has_table(conn, "risk_decision_audit")? {
        let mut stmt = conn.prepare(
            "SELECT trade_id,payload,sha256 FROM risk_decision_audit WHERE length(CAST(payload AS BLOB))<=1048576",
        )?;
        let mut rows = stmt.query([])?;
        while let Some(row) = rows.next()? {
            let id: String = row.get(0)?;
            let Some(&i) = ids.get(&id) else { continue };
            let raw: String = row.get(1)?;
            let digest: String = row.get(2)?;
            if format!("{:x}", Sha256::digest(raw.as_bytes())) != digest {
                continue;
            }
            let Ok(payload) = serde_json::from_str::<serde_json::Value>(&raw) else {
                continue;
            };
            let trade = &mut booked[i];
            if payload["trade"]["trade_id"].as_str() == Some(id.as_str())
                && payload["trade"]["symbol"].as_str() == Some(trade.symbol.as_str())
                && payload["trade"]["direction"].as_str() == Some(trade.direction.as_str())
                && payload["trade"]["exit_price"].as_f64() == Some(trade.price)
                && payload["trade"]["exit_time"]
                    .as_str()
                    .and_then(super::parse_ts_ms)
                    == trade.time_ms
            {
                trade.qty = payload["quantity"].as_f64().filter(|qty| *qty > 0.0);
            }
        }
    }
    for table in ["event_log", "event_log_archive"] {
        if !has_table(conn, table)? {
            continue;
        }
        let mut stmt = conn.prepare(&format!(
            "SELECT trade_id,symbol,data FROM {table} WHERE event_type='position_closed' AND data IS NOT NULL"
        ))?;
        let mut rows = stmt.query([])?;
        while let Some(row) = rows.next()? {
            let Some(id) = row.get::<_, Option<String>>(0)? else {
                continue;
            };
            let Some(&i) = ids.get(&id) else { continue };
            let trade = &mut booked[i];
            if row.get::<_, Option<String>>(1)?.as_deref() != Some(&trade.symbol) {
                continue;
            }
            let Ok(payload) = serde_json::from_str::<serde_json::Value>(&row.get::<_, String>(2)?)
            else {
                continue;
            };
            let qty = payload["size"].as_f64().filter(|qty| *qty > 0.0);
            trade.qty = trade.qty.or(qty);
            if let Ok(proof) =
                serde_json::from_value::<Ownership>(payload["order_ownership"].clone())
            {
                trade.ownership.push(proof);
            }
        }
    }
    Ok(booked)
}

pub fn matched_orders(
    conn: &Connection,
    orders: &[CloseOrder<'_>],
    scope: Option<&LedgerScope>,
    tolerance_ms: i64,
) -> Result<Vec<bool>> {
    let booked = load_booked(conn)?;
    let candidates: Vec<Vec<usize>> = orders
        .iter()
        .map(|order| {
            let last = order.fills.last().unwrap();
            let direction = order.direction();
            let quantity = order.fills.iter().map(|f| f.sz).sum::<f64>();
            let price = order.fills.iter().map(|f| f.sz * f.px).sum::<f64>() / quantity;
            let same_market = |trade: &BookedClose| {
                trade.symbol == last.symbol.as_str()
                    && trade.direction.eq_ignore_ascii_case(direction)
            };
            let exact: Vec<_> = booked
                .iter()
                .enumerate()
                .filter(|(_, trade)| {
                    same_market(trade)
                        && matches_amount(trade, quantity, price)
                        && trade.ownership.iter().any(|proof| {
                            !proof.opening
                                && proof.oid == order.oid
                                && proof.trade_id == trade.id
                                && proof.symbol == trade.symbol
                                && proof.direction == if direction == "Long" { 1 } else { -1 }
                                && scope.is_some_and(|scope| {
                                    proof.scope.account == scope.account
                                        && proof.scope.network == scope.network
                                        && proof.scope.origin == scope.origin
                                })
                                && order.fills.iter().all(|fill| {
                                    fill.cloid.as_ref().is_none_or(|id| id == &proof.cloid)
                                })
                        })
                })
                .map(|(i, _)| i)
                .collect();
            if !exact.is_empty() {
                return exact;
            }
            booked
                .iter()
                .enumerate()
                .filter(|(_, trade)| {
                    same_market(trade)
                        && trade.ownership.is_empty()
                        && trade
                            .time_ms
                            .is_some_and(|time| time.abs_diff(last.time_ms) <= tolerance_ms as u64)
                        && matches_amount(trade, quantity, price)
                })
                .map(|(i, _)| i)
                .collect()
        })
        .collect();
    let mut usage = HashMap::new();
    for i in candidates.iter().flatten() {
        *usage.entry(*i).or_insert(0usize) += 1;
    }
    let mut matched: Vec<_> = candidates
        .iter()
        .map(|ids| matches!(ids.as_slice(), [i] if usage[i] == 1))
        .collect();
    // An external lifecycle can be recorded as one close even when it spans
    // several exchange orders. Only accept the entire unique compatible set.
    let mut composites = Vec::new();
    for (i, trade) in booked.iter().enumerate() {
        let Some(time) = trade.time_ms else { continue };
        if !trade.external || !trade.ownership.is_empty() || usage.contains_key(&i) {
            continue;
        }
        let nearby: Vec<_> = orders
            .iter()
            .enumerate()
            .filter(|(j, order)| {
                candidates[*j].is_empty()
                    && trade.symbol == order.fills[0].symbol.as_str()
                    && trade.direction.eq_ignore_ascii_case(order.direction())
                    && order
                        .fills
                        .iter()
                        .all(|fill| time.abs_diff(fill.time_ms) <= tolerance_ms as u64)
            })
            .collect();
        if nearby.len() < 2 {
            continue;
        }
        let quantity = nearby
            .iter()
            .flat_map(|(_, order)| &order.fills)
            .map(|fill| fill.sz)
            .sum::<f64>();
        let value = nearby
            .iter()
            .flat_map(|(_, order)| &order.fills)
            .map(|fill| fill.sz * fill.px)
            .sum::<f64>();
        if matches_amount(trade, quantity, value / quantity) {
            composites.push(nearby.into_iter().map(|(j, _)| j).collect::<Vec<_>>());
        }
    }
    let mut uses = HashMap::new();
    for j in composites.iter().flatten() {
        *uses.entry(*j).or_insert(0usize) += 1;
    }
    for group in composites {
        if group.iter().all(|j| uses[j] == 1) {
            for j in group {
                matched[j] = true;
            }
        }
    }
    Ok(matched)
}

fn matches_amount(trade: &BookedClose, quantity: f64, price: f64) -> bool {
    quantity.is_finite()
        && price.is_finite()
        && (trade.price - price).abs() <= price * 1e-6
        && trade
            .qty
            .is_some_and(|qty| (qty - quantity).abs() <= qty * 1e-6)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fill(oid: u64, tid: u64, sz: f64) -> HlFill {
        HlFill {
            symbol: quant_core::Symbol::new("KORU"),
            side: "A".into(),
            px: 11.944,
            sz,
            time_ms: super::super::parse_ts_ms("2026-11-02 05:51:54").unwrap(),
            fee: 0.01,
            closed_pnl: 0.0,
            dir: "Close Long".into(),
            oid,
            tid,
            cloid: None,
        }
    }

    #[test]
    fn delayed_booking_matches_aggregate_execution_and_leaves_other_order_open() {
        let db = Connection::open_in_memory().unwrap();
        db.execute_batch("
            CREATE TABLE trades(trade_id TEXT,symbol TEXT,direction TEXT,exit_time TEXT,exit_price REAL,ts TEXT,exit_type TEXT);
            INSERT INTO trades VALUES('EXT_KORU','KORU','LONG','2026-11-02 05:51:54',11.944,'2026-11-02 11:36:01','external_close');
            CREATE TABLE risk_decision_audit(trade_id TEXT,payload TEXT,sha256 TEXT);
        ").unwrap();
        let payload = serde_json::json!({
            "quantity": 25.5, "trade": {"trade_id":"EXT_KORU","symbol":"KORU","direction":"LONG",
            "exit_price":11.944,"exit_time":"2026-11-02 05:51:54"}
        })
        .to_string();
        db.execute(
            "INSERT INTO risk_decision_audit VALUES('EXT_KORU',?1,?2)",
            (
                &payload,
                format!("{:x}", Sha256::digest(payload.as_bytes())),
            ),
        )
        .unwrap();
        let split = [fill(10, 1, 13.2), fill(11, 2, 12.3)];
        assert_eq!(
            matched_orders(&db, &close_orders(&split).unwrap(), None, 120000).unwrap(),
            [true, true]
        );
        let fills = [
            fill(10, 1, 13.2),
            fill(10, 1, 13.2),
            fill(10, 2, 12.3),
            fill(11, 3, 1.0),
        ];
        let orders = close_orders(&fills).unwrap();
        assert_eq!(orders[0].fills.len(), 2);
        assert_eq!(
            matched_orders(&db, &orders, None, 120000).unwrap(),
            [true, false]
        );
        db.execute("UPDATE trades SET exit_time=NULL", []).unwrap();
        assert_eq!(
            matched_orders(&db, &orders, None, 120000).unwrap(),
            [false, false]
        );
    }
}
