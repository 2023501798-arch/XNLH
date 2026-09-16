use crate::alert::TelegramAlert;
use crate::breaker::BreakerMonitor;
use crate::config::*;
use crate::db::*;
use crate::gate::{check_breadth_gate, GateDecision};
use crate::pool::UniversePool;
use anyhow::Result;
use chrono::{DateTime, Timelike, Utc};
use hl_client::{Broker, HlPosition, OrderIntent, OrderKind, OrderTif};
use quant_core::ledger::{EquityRecord, LiveTradeRecord};
use quant_core::{round_size, AssetMeta, ClientOrderId, OrderPurpose, Price, Quantity, Symbol, TradeId};
use rusqlite::Connection;
use signal_builder::{is_korean_symbol, SignalFactor};
use sltp_engine::{EngineConfig, ExitKind, RustSLTPEngine};
use std::collections::HashMap;
use std::sync::Arc;

pub struct RealTradingEngine<B: Broker, F: SignalFactor, P: UniversePool> {
    pub broker: Arc<B>,
    pub factor: F,
    pub pool: P,
    pub conn: Connection,
    pub breaker: BreakerMonitor,
    pub alert: TelegramAlert,
    pub sltp: RustSLTPEngine,
    pub metas: HashMap<String, AssetMeta>,
    pub active_pool: Vec<String>,
    pub dry_run: bool,
}

impl<B: Broker, F: SignalFactor, P: UniversePool> RealTradingEngine<B, F, P> {
    pub async fn new(
        broker: Arc<B>,
        factor: F,
        pool: P,
        conn: Connection,
        cfg: &AppConfig,
    ) -> Result<Self> {
        let alert = TelegramAlert::from_env();

        // 1. 资产池接口装载标的
        let active_pool = pool.load_symbols(&conn, cfg.allow_default_pool)?;
        println!("[Engine] Loaded {} active pool symbols: {:?}", active_pool.len(), active_pool);

        // 2. 加载资产元数据
        let mut metas = broker.get_asset_metas().await.unwrap_or_default();
        for sym in &active_pool {
            if !metas.contains_key(sym) {
                metas.insert(sym.clone(), AssetMeta::new(2, 4, 10.0));
            }
        }

        // 3. 设置 2.0x 杠杆
        for sym in &active_pool {
            let symbol = Symbol::new(sym);
            if let Err(e) = broker.update_leverage(&symbol, LEVERAGE as u32, true).await {
                eprintln!("[Engine] Warning: failed to set 2x cross leverage on {}: {}", sym, e);
            }
        }

        // 4. 查询初始净值与装载断路器
        let equity_res = broker.get_equity().await?;
        let current_equity = equity_res.account_value;
        println!("[Engine] Initial account equity: ${:.2}", current_equity);

        let breaker = BreakerMonitor::load_or_init(&conn, current_equity)?;

        // 5. 初始化出场规则配置
        let sltp_cfg = EngineConfig {
            fixed_sl: FIXED_SL,
            trailing_sl: TRAILING_SL,
            be_threshold: BE_THRESHOLD,
            be_buffer: BE_BUFFER,
            take_profit: TAKE_PROFIT,
            pos_size: 1.0,
            leverage: LEVERAGE,
            fee_taker: 0.0005,
            fee_maker: 0.0002,
            slippage: 0.0003,
            stop_slippage_mult: 3.0,
            funding_rate_per_8h: 0.0001,
            max_hold: MAX_HOLD_HOURS,
            reentry_block: true,
            bars_per_year: 8760.0,
        };
        let sltp = RustSLTPEngine::new(sltp_cfg);

        Ok(Self {
            broker,
            factor,
            pool,
            conn,
            breaker,
            alert,
            sltp,
            metas,
            active_pool,
            dry_run: cfg.dry_run,
        })
    }

    pub async fn run_cycle(&mut self) -> Result<()> {
        let now = Utc::now();
        let now_str = now.format("%Y-%m-%d %H:%M:%S UTC").to_string();
        println!("\n[Cycle] === Heartbeat at {} ===", now_str);

        // 0. 动态检查选股池轮换 (UniversePool 接口)
        if let Ok(fresh_pool) = self.pool.load_symbols(&self.conn, false) {
            if !fresh_pool.is_empty() && fresh_pool != self.active_pool {
                println!(
                    "[Engine] Dynamic pool rotation detected: {:?} -> {:?}",
                    self.active_pool, fresh_pool
                );
                self.active_pool = fresh_pool;
            }
        }

        // 1. 同步当前净值与记录快照
        let equity = self.broker.get_equity().await?;
        let current_equity = equity.account_value;
        let positions = self.broker.get_positions().await?;
        let active_pos_count = positions.len();

        let eq_record = EquityRecord {
            ts: now.format("%Y-%m-%d %H:%M:%S").to_string(),
            equity: current_equity,
            capital: current_equity,
            positions: active_pos_count as i64,
        };
        let _ = eq_record.insert(&self.conn);
        let _ = set_shadow_float(&self.conn, "capital", current_equity);

        println!(
            "[Cycle] Equity: ${:.2} | Margin: ${:.2} | Open Positions: {}",
            current_equity, equity.total_margin_used, active_pos_count
        );

        // 2. 检查断路器熔断
        let breaker_allowed = self.breaker.check_and_update(&self.conn, current_equity, now)?;

        // 3. 出场判定与平仓执行 (持仓照管不受门禁影响, 独立执行)
        let mids = self.broker.get_all_mids().await.unwrap_or_default();
        self.evaluate_exits(&positions, &mids, now).await?;

        // 4. 安全门判定 (面包度硬门禁, fail-closed)
        let gate_res = check_breadth_gate(&self.conn);
        let gate_open = match gate_res {
            Ok(GateDecision::Open) => true,
            Ok(GateDecision::Closed { reason }) => {
                println!("[Gate] Breadth gate CLOSED: {}. Skip opening entries.", reason);
                false
            }
            Err(e) => {
                eprintln!("[Gate] Breadth gate check ERROR: {}. Fail-closed active.", e);
                false
            }
        };

        if !breaker_allowed {
            println!("[Breaker] Trading stopped by circuit breaker. Skip opening entries.");
            return Ok(());
        }

        if !gate_open {
            return Ok(());
        }

        // 5. 开仓判定与执行 (基于可插拔 SignalFactor 接口)
        if active_pos_count >= MAX_POSITIONS {
            println!("[Engine] Max concurrent positions ({}) reached. Skip opening.", MAX_POSITIONS);
            return Ok(());
        }

        self.evaluate_entries(&positions, &mids, current_equity, now).await?;

        Ok(())
    }

    async fn evaluate_exits(
        &mut self,
        positions: &[HlPosition],
        mids: &HashMap<String, Price>,
        now: DateTime<Utc>,
    ) -> Result<()> {
        for pos in positions {
            let sym = pos.symbol.as_str();
            let cur_px = match mids.get(sym) {
                Some(p) => *p,
                None => {
                    eprintln!("[Exit] No mid price found for {}. Skip exit check.", sym);
                    continue;
                }
            };

            let entry_px = match pos.entry_price {
                Some(p) => p,
                None => {
                    eprintln!("[Exit] Position {} has invalid entry price.", sym);
                    continue;
                }
            };

            let peak_key = format!("peak_{}", sym);
            let saved_peak = get_shadow_float(&self.conn, &peak_key);
            let peak_val = saved_peak.unwrap_or(entry_px.as_f64()).max(cur_px.as_f64());
            let peak_px = Price::new(peak_val).unwrap_or(entry_px);

            let _ = set_shadow_float(&self.conn, &peak_key, peak_px.as_f64());

            let pos_direction = if pos.size > 0.0 { 1 } else { -1 };

            // 恢复真实 entry_time 并动态计算持仓小时
            let entry_time_key = format!("entry_time_{}", sym);
            let (entry_time_dt, hours_held) = match get_shadow_str(&self.conn, &entry_time_key) {
                Some(s) => match DateTime::parse_from_rfc3339(&s) {
                    Ok(dt) => {
                        let utc_dt = dt.with_timezone(&Utc);
                        let secs = (now - utc_dt).num_seconds().max(0);
                        let h = (secs / 3600) as usize;
                        (utc_dt, h)
                    }
                    Err(_) => (now, 1),
                },
                None => {
                    let _ = set_shadow_str(&self.conn, &entry_time_key, &now.to_rfc3339());
                    (now, 0)
                }
            };

            // 出场优先级: EOD > StopLoss (Fixed/BE/Trailing) > TakeProfit (8%) > Timeout (3h)
            let exit_decision = if is_eod(sym, now) {
                Some(sltp_engine::ExitSignal {
                    kind: ExitKind::EndOfDay,
                    price: cur_px,
                    reason: "eod",
                    updated_peak: peak_px,
                    effective_stop: cur_px,
                })
            } else {
                match self.sltp.evaluate_exit(
                    &pos.symbol,
                    pos_direction,
                    Some(entry_px),
                    Some(cur_px),
                    Some(peak_px),
                    hours_held,
                ) {
                    Ok(sig) => sig,
                    Err(e) => {
                        eprintln!("[Exit] Error evaluating exit for {}: {}", sym, e);
                        None
                    }
                }
            };

            if let Some(exit_sig) = exit_decision {
                println!(
                    "[Exit] Triggered exit on {}: {:?} at ${:.4} (Reason: {})",
                    sym, exit_sig.kind, exit_sig.price.as_f64(), exit_sig.reason
                );

                let exit_kind_str = match exit_sig.kind {
                    ExitKind::TakeProfit => "take_profit",
                    ExitKind::BreakEven => "breakeven",
                    ExitKind::Trailing => "trailing_stop",
                    ExitKind::StopLoss => "stop_loss",
                    ExitKind::Timeout => "timeout",
                    ExitKind::Signal => "signal",
                    ExitKind::EndOfDay => "eod",
                };

                let trade_id = format!("TRD_{}_{}", sym, now.format("%Y%m%d_%H%M%S"));
                let cloid = ClientOrderId::derive(&TradeId::new(&trade_id), OrderPurpose::Reduce, 1);

                let close_qty = Quantity::new(pos.size.abs()).unwrap();
                let slippage_mult = if pos.size > 0.0 { 0.99 } else { 1.01 };
                let limit_px = Price::new(cur_px.as_f64() * slippage_mult);

                let order_intent = OrderIntent {
                    client_order_id: cloid,
                    symbol: pos.symbol.clone(),
                    is_buy: pos.size < 0.0,
                    quantity: close_qty,
                    price: limit_px,
                    reduce_only: true,
                    kind: OrderKind::Limit { tif: OrderTif::Ioc },
                };

                if !self.dry_run {
                    let outcome = self.broker.place_order(order_intent).await?;
                    println!("[Exit] Close order executed for {}: {:?}", sym, outcome);
                } else {
                    println!("[Exit] [DRY RUN] Would close position on {} with cloid {}", sym, cloid.to_hex());
                }

                let pnl = (cur_px.as_f64() - entry_px.as_f64()) * pos.size;
                let pnl_pct = (cur_px.as_f64() / entry_px.as_f64() - 1.0) * (pos_direction as f64);
                // 双边手续费 (开仓 + 平仓各 0.05%)
                let fee_total = (entry_px.as_f64() + cur_px.as_f64()) * pos.size.abs() * 0.0005;
                let net_pnl = pnl - fee_total;

                let trade_rec = LiveTradeRecord {
                    ts: now.format("%Y-%m-%d %H:%M:%S").to_string(),
                    trade_id,
                    symbol: sym.to_string(),
                    direction: if pos_direction == 1 { "LONG".to_string() } else { "SHORT".to_string() },
                    alpha_name: self.factor.name().to_string(),
                    entry_price: entry_px.as_f64(),
                    exit_price: cur_px.as_f64(),
                    entry_time: entry_time_dt.format("%Y-%m-%d %H:%M:%S").to_string(),
                    exit_time: now.format("%Y-%m-%d %H:%M:%S").to_string(),
                    exit_type: exit_kind_str.to_string(),
                    pnl,
                    pnl_pct,
                    fee_total,
                    score: 1.0,
                    confidence: 1.0,
                    reason: exit_sig.reason.to_string(),
                    signal_period: now.format("%Y-%m-%d-%H").to_string(),
                    funding_paid: 0.0,
                    signal_open_price: entry_px.as_f64(),
                };
                let _ = trade_rec.insert(&self.conn);
                // 按净 PnL 统计连亏
                let _ = self.breaker.record_trade_result(&self.conn, net_pnl);

                let _ = delete_shadow_key(&self.conn, &peak_key);
                let _ = delete_shadow_key(&self.conn, &entry_time_key);

                self.alert.send(&format!(
                    "🔴 <b>实盘平仓</b>\n标的: {}\n策略因子: {}\n退出类型: {}\nPnL: ${:.2} (净: ${:.2}, {:.2}%)\n退出价: ${:.4}",
                    sym, self.factor.name(), exit_kind_str, pnl, net_pnl, pnl_pct * 100.0, cur_px.as_f64()
                )).await;
            }
        }
        Ok(())
    }

    async fn evaluate_entries(
        &mut self,
        current_positions: &[HlPosition],
        mids: &HashMap<String, Price>,
        equity: f64,
        now: DateTime<Utc>,
    ) -> Result<()> {
        let held_symbols: Vec<String> = current_positions.iter().map(|p| p.symbol.as_str().to_string()).collect();
        let today_period = format!("{}-d", now.format("%Y-%m-%d"));

        for sym in &self.active_pool {
            if held_symbols.contains(sym) {
                continue;
            }

            // EOD 时段禁止开仓
            if is_eod(sym, now) {
                continue;
            }

            let last_sig_key = format!("last_signal_hour_{}", sym);
            if let Some(last_period) = get_shadow_str(&self.conn, &last_sig_key) {
                if last_period == today_period {
                    continue;
                }
            }

            let symbol = Symbol::new(sym);
            let end_ms = now.timestamp_millis();
            let start_ms = end_ms - (40 * 3600 * 1000);
            let bars = match self.broker.get_candles(&symbol, "1h", start_ms, end_ms).await {
                Ok(b) if b.len() >= 10 => b,
                Ok(_) => {
                    println!("[Entry] Insufficient candles for {}. Skip.", sym);
                    continue;
                }
                Err(e) => {
                    eprintln!("[Entry] Failed to fetch candles for {}: {}", sym, e);
                    continue;
                }
            };

            // 调用 SignalFactor 接口判定信号
            let factor_out = self.factor.evaluate(sym, &bars);

            if factor_out.signal == 1 {
                let cur_px = match mids.get(sym) {
                    Some(p) => *p,
                    None => continue,
                };

                let meta = self.metas.get(sym).copied().unwrap_or(AssetMeta::new(2, 4, 10.0));
                let target_notional = equity * WEIGHT_PER_ASSET * LEVERAGE;
                let raw_qty = target_notional / cur_px.as_f64();

                let qty = match round_size(&meta, raw_qty) {
                    Some(q) => q,
                    None => {
                        println!("[Entry] Sized quantity too small for {}. Skip.", sym);
                        continue;
                    }
                };

                if qty.as_f64() * cur_px.as_f64() < meta.min_cost {
                    println!("[Entry] Notional below min_cost ($10) for {}. Skip.", sym);
                    continue;
                }

                println!(
                    "[Entry] SIGNAL DETECTED [{}]: Buy {} | Qty: {} | Price: ${:.4} | Reason: {}",
                    self.factor.name(), sym, qty.as_f64(), cur_px.as_f64(), factor_out.reason
                );

                let trade_id = format!("TRD_{}_{}", sym, now.format("%Y%m%d_%H%M%S"));
                let cloid = ClientOrderId::derive(&TradeId::new(&trade_id), OrderPurpose::Entry, 1);

                let buy_limit_px = Price::new(cur_px.as_f64() * 1.01);
                let order_intent = OrderIntent {
                    client_order_id: cloid,
                    symbol: symbol.clone(),
                    is_buy: true,
                    quantity: qty,
                    price: buy_limit_px,
                    reduce_only: false,
                    kind: OrderKind::Limit { tif: OrderTif::Ioc },
                };

                if !self.dry_run {
                    let outcome = self.broker.place_order(order_intent).await?;
                    println!("[Entry] Order placed successfully for {}: {:?}", sym, outcome);
                } else {
                    println!("[Entry] [DRY RUN] Would place buy order for {} with cloid {}", sym, cloid.to_hex());
                }

                let _ = set_shadow_str(&self.conn, &last_sig_key, &today_period);
                let _ = set_shadow_float(&self.conn, &format!("peak_{}", sym), cur_px.as_f64());
                let _ = set_shadow_str(&self.conn, &format!("entry_time_{}", sym), &now.to_rfc3339());

                self.alert.send(&format!(
                    "🟢 <b>实盘开多</b>\n标的: {}\n策略因子: {}\n数量: {}\n价格: ${:.4}\n名义: ${:.2}",
                    sym, self.factor.name(), qty.as_f64(), cur_px.as_f64(), qty.as_f64() * cur_px.as_f64()
                )).await;
            }
        }
        Ok(())
    }
}

/// 判断标的是否处于日内硬清仓时段 (EOD Hard Exit)
/// - 韩股: UTC 00:00-06:00 交易，06:00 UTC (KST 15:00) 强平清仓
/// - 美股: UTC 13:00-20:00 交易，20:00 UTC (美股收盘) 强平清仓；13:00 前禁止持仓跨夜
pub fn is_eod(sym: &str, now: DateTime<Utc>) -> bool {
    let hour = now.hour();
    if is_korean_symbol(sym) {
        hour >= 6
    } else {
        hour >= 20 || hour < 13
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::TimeZone;

    #[test]
    fn test_is_eod_us_stocks() {
        // 美股 13:00 - 19:59 正常交易 (not EOD)
        let t_trade = Utc.with_ymd_and_hms(2026, 9, 16, 15, 30, 0).unwrap();
        assert!(!is_eod("NVDA", t_trade));
        assert!(!is_eod("ORCL", t_trade));

        // 美股 20:00 UTC (收盘强平) -> EOD
        let t_close = Utc.with_ymd_and_hms(2026, 9, 16, 20, 0, 0).unwrap();
        assert!(is_eod("NVDA", t_close));

        // 美股 08:00 UTC (盘前禁止持仓) -> EOD
        let t_pre = Utc.with_ymd_and_hms(2026, 9, 16, 8, 0, 0).unwrap();
        assert!(is_eod("NVDA", t_pre));
    }

    #[test]
    fn test_is_eod_korean_stocks() {
        // 韩股 00:00 - 05:59 交易 (not EOD)
        let t_trade = Utc.with_ymd_and_hms(2026, 9, 16, 3, 0, 0).unwrap();
        assert!(!is_eod("SAMSUNG", t_trade));

        // 韩股 06:00 UTC (收盘强平) -> EOD
        let t_close = Utc.with_ymd_and_hms(2026, 9, 16, 6, 0, 0).unwrap();
        assert!(is_eod("SAMSUNG", t_close));

        // 韩股 10:00 UTC -> EOD
        let t_after = Utc.with_ymd_and_hms(2026, 9, 16, 10, 0, 0).unwrap();
        assert!(is_eod("SAMSUNG", t_after));
    }

    #[test]
    fn test_exit_priority_and_timeout() {
        let cfg = EngineConfig {
            fixed_sl: 0.03,
            trailing_sl: 0.015,
            be_threshold: 0.015,
            be_buffer: 0.002,
            take_profit: 0.08,
            pos_size: 1.0,
            leverage: 2.0,
            fee_taker: 0.0005,
            fee_maker: 0.0002,
            slippage: 0.0003,
            stop_slippage_mult: 3.0,
            funding_rate_per_8h: 0.0001,
            max_hold: 3,
            reentry_block: true,
            bars_per_year: 8760.0,
        };
        let sltp = RustSLTPEngine::new(cfg);
        let sym = Symbol::new("NVDA");
        let entry = Price::new(100.0).unwrap();

        // 1. 持仓 2 小时, 价格 100.5 (浮盈 0.5%, 未达 BE 1.5%), 无出场
        let res1 = sltp.evaluate_exit(&sym, 1, Some(entry), Some(Price::new(100.5).unwrap()), Some(entry), 2).unwrap();
        assert!(res1.is_none());

        // 2. 持仓达 3 小时 (Timeout 触发)
        let res2 = sltp.evaluate_exit(&sym, 1, Some(entry), Some(Price::new(100.5).unwrap()), Some(entry), 3).unwrap();
        assert!(res2.is_some());
        assert_eq!(res2.unwrap().kind, ExitKind::Timeout);

        // 3. 价格跌破止损 (96.5 <= 97.0), 即便未满 3 小时, 优先触发 StopLoss
        let res3 = sltp.evaluate_exit(&sym, 1, Some(entry), Some(Price::new(96.5).unwrap()), Some(entry), 1).unwrap();
        assert!(res3.is_some());
        assert_eq!(res3.unwrap().kind, ExitKind::StopLoss);

        // 4. 价格跌破止损且同时已满 3 小时 -> 止损优先于超时
        let res4 = sltp.evaluate_exit(&sym, 1, Some(entry), Some(Price::new(96.5).unwrap()), Some(entry), 4).unwrap();
        assert!(res4.is_some());
        assert_eq!(res4.unwrap().kind, ExitKind::StopLoss);
    }
}
