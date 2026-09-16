use crate::alert::TelegramAlert;
use crate::breaker::BreakerMonitor;
use crate::config::*;
use crate::db::*;
use crate::gate::{check_breadth_gate, GateDecision};
use anyhow::{anyhow, Result};
use chrono::{DateTime, Utc};
use hl_client::{HlClient, HlPosition, OrderIntent, OrderKind, OrderTif};
use quant_core::ledger::{EquityRecord, LiveTradeRecord, PoolSymbolRecord};
use quant_core::{round_size, AssetMeta, ClientOrderId, OrderPurpose, Price, Quantity, Symbol, TradeId};
use rusqlite::Connection;
use signal_builder::build_breakout_opening_signal;
use sltp_engine::{EngineConfig, ExitKind, RustSLTPEngine};
use std::collections::HashMap;

pub struct RealTradingEngine {
    pub hl: HlClient,
    pub conn: Connection,
    pub breaker: BreakerMonitor,
    pub alert: TelegramAlert,
    pub sltp: RustSLTPEngine,
    pub metas: HashMap<String, AssetMeta>,
    pub active_pool: Vec<String>,
    pub dry_run: bool,
}

impl RealTradingEngine {
    pub async fn new(hl: HlClient, conn: Connection, cfg: &AppConfig) -> Result<Self> {
        let alert = TelegramAlert::from_env();

        // 1. 装载活跃池
        let mut active_pool = PoolSymbolRecord::load_active_symbols(&conn)?;
        if active_pool.is_empty() {
            if cfg.allow_default_pool {
                println!("[Engine] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1");
                active_pool = vec!["SNDK".to_string(), "SPCX".to_string()];
            } else {
                return Err(anyhow!("pool_symbols table is empty and XNLH_ALLOW_DEFAULT_POOL!=1! Refusing to start (fail-closed)"));
            }
        }
        println!("[Engine] Loaded {} active pool symbols: {:?}", active_pool.len(), active_pool);

        // 2. 加载资产元数据
        let mut metas = hl.get_asset_metas().await.unwrap_or_default();
        // 校验池内标的全部具备元数据
        for sym in &active_pool {
            if !metas.contains_key(sym) {
                // 默认兜底 AssetMeta
                metas.insert(sym.clone(), AssetMeta::new(2, 4, 10.0));
            }
        }

        // 3. 设置 2.0x 杠杆
        for sym in &active_pool {
            let symbol = Symbol::new(sym);
            if let Err(e) = hl.update_leverage(&symbol, LEVERAGE as u32, true).await {
                eprintln!("[Engine] Warning: failed to set 2x cross leverage on {}: {}", sym, e);
            }
        }

        // 4. 查询初始净值与装载断路器
        let equity_res = hl.get_equity().await?;
        let current_equity = equity_res.account_value;
        println!("[Engine] Initial Hyperliquid account equity: ${:.2}", current_equity);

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
            hl,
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

        // 1. 同步当前净值与记录快照
        let equity = self.hl.get_equity().await?;
        let current_equity = equity.account_value;
        let positions = self.hl.get_positions().await?;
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
        let mids = self.hl.get_all_mids().await.unwrap_or_default();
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

        // 5. 开仓判定与执行 (Mode B 纯放量突破)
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

            // 从 shadow_state 恢复或以当前价更新 peak
            let peak_key = format!("peak_{}", sym);
            let saved_peak = get_shadow_float(&self.conn, &peak_key);
            let peak_val = saved_peak.unwrap_or(entry_px.as_f64()).max(cur_px.as_f64());
            let peak_px = Price::new(peak_val).unwrap_or(entry_px);

            // 更新 peak 缓存
            let _ = set_shadow_float(&self.conn, &peak_key, peak_px.as_f64());

            let pos_direction = if pos.size > 0.0 { 1 } else { -1 };
            let hours_held = 1; // 简化持仓小时统计，或从 DB 查询

            match self.sltp.evaluate_exit(
                &pos.symbol,
                pos_direction,
                Some(entry_px),
                Some(cur_px),
                Some(peak_px),
                hours_held,
            ) {
                Ok(Some(exit_sig)) => {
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
                        let outcome = self.hl.place_order(order_intent).await?;
                        println!("[Exit] Close order executed for {}: {:?}", sym, outcome);
                    } else {
                        println!("[Exit] [DRY RUN] Would close position on {} with cloid {}", sym, cloid.to_hex());
                    }

                    // 记录平仓流水
                    let pnl = (cur_px.as_f64() - entry_px.as_f64()) * pos.size;
                    let pnl_pct = (cur_px.as_f64() / entry_px.as_f64() - 1.0) * (pos_direction as f64);
                    let trade_rec = LiveTradeRecord {
                        ts: now.format("%Y-%m-%d %H:%M:%S").to_string(),
                        trade_id,
                        symbol: sym.to_string(),
                        direction: if pos_direction == 1 { "LONG".to_string() } else { "SHORT".to_string() },
                        alpha_name: "dual_mode_1h".to_string(),
                        entry_price: entry_px.as_f64(),
                        exit_price: cur_px.as_f64(),
                        entry_time: now.format("%Y-%m-%d %H:%M:%S").to_string(),
                        exit_time: now.format("%Y-%m-%d %H:%M:%S").to_string(),
                        exit_type: exit_kind_str.to_string(),
                        pnl,
                        pnl_pct,
                        fee_total: cur_px.as_f64() * pos.size.abs() * 0.0005,
                        score: 1.0,
                        confidence: 1.0,
                        reason: exit_sig.reason.to_string(),
                        signal_period: now.format("%Y-%m-%d-%H").to_string(),
                        funding_paid: 0.0,
                        signal_open_price: entry_px.as_f64(),
                    };
                    let _ = trade_rec.insert(&self.conn);
                    let _ = self.breaker.record_trade_result(&self.conn, pnl);

                    // 清理 shadow_state peak 键
                    let _ = delete_shadow_key(&self.conn, &peak_key);

                    // 发送告警
                    self.alert.send(&format!(
                        "🔴 <b>实盘平仓</b>\n标的: {}\n退出类型: {}\nPnL: ${:.2} ({:.2}%)\n退出价: ${:.4}",
                        sym, exit_kind_str, pnl, pnl_pct * 100.0, cur_px.as_f64()
                    )).await;
                }
                Ok(None) => {}
                Err(e) => {
                    eprintln!("[Exit] Error evaluating exit for {}: {}", sym, e);
                }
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

            // 检查日桶去重
            let last_sig_key = format!("last_signal_hour_{}", sym);
            if let Some(last_period) = get_shadow_str(&self.conn, &last_sig_key) {
                if last_period == today_period {
                    continue; // 今日已开过仓，跳过
                }
            }

            // 从 HL 拉取最近 40 根 1H K 线
            let symbol = Symbol::new(sym);
            let end_ms = now.timestamp_millis();
            let start_ms = end_ms - (40 * 3600 * 1000);
            let bars = match self.hl.get_candles(&symbol, "1h", start_ms, end_ms).await {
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

            // Mode B 纯突破信号生成
            let res = build_breakout_opening_signal(
                sym,
                &bars,
                MAX_HOLD_HOURS,
                WICK_THRESHOLD,
                BODY_THRESHOLD,
                ENABLE_SWEEP,
            );

            let last_signal = res.signals.last().copied().unwrap_or(0);
            if last_signal == 1 {
                // 做多信号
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
                    "[Entry] SIGNAL DETECTED: Buy {} | Qty: {} | Price: ${:.4} | Notional: ${:.2}",
                    sym, qty.as_f64(), cur_px.as_f64(), qty.as_f64() * cur_px.as_f64()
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
                    let outcome = self.hl.place_order(order_intent).await?;
                    println!("[Entry] Order placed successfully for {}: {:?}", sym, outcome);
                } else {
                    println!("[Entry] [DRY RUN] Would place buy order for {} with cloid {}", sym, cloid.to_hex());
                }

                // 记录日桶去重与初始 peak
                let _ = set_shadow_str(&self.conn, &last_sig_key, &today_period);
                let _ = set_shadow_float(&self.conn, &format!("peak_{}", sym), cur_px.as_f64());

                // 发送 Telegram 告警
                self.alert.send(&format!(
                    "🟢 <b>实盘开多</b>\n标的: {}\n数量: {}\n价格: ${:.4}\n名义: ${:.2}",
                    sym, qty.as_f64(), cur_px.as_f64(), qty.as_f64() * cur_px.as_f64()
                )).await;
            }
        }
        Ok(())
    }
}
