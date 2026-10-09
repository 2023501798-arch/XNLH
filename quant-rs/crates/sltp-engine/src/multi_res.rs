use crate::guards::{CapacityCheckResult, MicrostructureGuardConfig};
use crate::{DetailedSimulationResult, DetailedTrade, EngineConfig};
use chrono::{TimeZone, Timelike, Utc};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

/// 双分辨率信号事件 (由粗粒度策略层产生，喂给高精撮合内核)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CoarseSignal {
    pub symbol: String,
    /// 粗粒度 Bar 闭合 UTC 时间戳 (毫秒)
    pub timestamp_ms: i64,
    /// 方向: 1 = Long, -1 = Short
    pub direction: i32,
    /// 触发时的参考价格
    pub ref_price: f64,
    /// 自定义硬止损价格 (若为 None 则使用 EngineConfig::fixed_sl)
    pub sl_price: Option<f64>,
    /// 自定义止盈价格 (若为 None 则使用 EngineConfig::take_profit)
    pub tp_price: Option<f64>,
    /// 最大允许持仓物理时长 (秒, 默认 3 小时 = 10800)
    pub max_holding_sec: u64,
    /// 订单预估名义规模或数量 (用于容量防线审计)
    pub order_qty: f64,
}

/// 细粒度推演 Bar (如 1m / 5m 高频切片)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FineBar {
    pub timestamp_ms: i64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume: f64,
}

#[derive(Debug, Clone)]
struct ActivePosition {
    symbol: String,
    direction: i32,
    entry_idx: usize,
    entry_time_ms: i64,
    entry_price: f64,
    pos_size: f64,
    leverage: f64,
    initial_sl: f64,
    effective_sl: f64,
    tp_price: f64,
    max_holding_sec: u64,
    peak_profit_pct: f64,
    max_adverse_pct: f64,
    funding_paid_pct: f64,
    last_funding_ts_ms: i64,
}

/// 执行双分辨率多周期推演引擎
///
/// 机制:
/// 1. 粗粒度信号在 `timestamp_ms` 产生，结合 `execution_lag_ms` 判定生效时刻；
/// 2. 细粒度行情序列追踪 High/Low，精确判定保本抬升 (Break-even)、Trailing SL 与止盈；
/// 3. 容量超限按策略拒单或附加冲击滑点；
/// 4. 彻底消除单根宽幅 Bar 内部高低点不可知问题。
pub fn run_dual_resolution_simulation(
    coarse_signals: &[CoarseSignal],
    fine_bars: &[FineBar],
    config: &EngineConfig,
    guards: &MicrostructureGuardConfig,
) -> DetailedSimulationResult {
    let mut trades: Vec<DetailedTrade> = Vec::new();
    let mut equity_curve: Vec<f64> = Vec::with_capacity(fine_bars.len());
    let mut current_equity = 1.0;

    if fine_bars.is_empty() {
        return DetailedSimulationResult {
            stats: HashMap::new(),
            trades,
            equity_curve,
        };
    }

    let mut sig_idx = 0;
    let mut active_pos: Option<ActivePosition> = None;

    for (fine_idx, bar) in fine_bars.iter().enumerate() {
        let bar_ts = bar.timestamp_ms;

        // =====================================================================
        // 1. 无持仓时：检查是否有满足执行时延的信号并尝试建仓
        // =====================================================================
        if active_pos.is_none() && sig_idx < coarse_signals.len() {
            let sig = &coarse_signals[sig_idx];
            let executable_ts = guards.calculate_executable_timestamp(sig.timestamp_ms as u64) as i64;

            if bar_ts >= executable_ts {
                sig_idx += 1;

                // 盘口容量微观防线审计
                let cap_eval = guards.evaluate_capacity(sig.order_qty, bar.volume);
                match cap_eval {
                    CapacityCheckResult::Rejected { .. } => {
                        // 容量超限拒单，不建仓
                    }
                    CapacityCheckResult::Allowed { extra_slippage } => {
                        // 允许建仓：入场价以当前细粒度 Bar 开盘价为基准，计入滑点
                        let total_slip = config.slippage + extra_slippage;
                        let entry_price = if sig.direction > 0 {
                            bar.open * (1.0 + total_slip)
                        } else {
                            bar.open * (1.0 - total_slip)
                        };

                        let initial_sl = if let Some(sl) = sig.sl_price {
                            sl
                        } else if sig.direction > 0 {
                            entry_price * (1.0 - config.fixed_sl)
                        } else {
                            entry_price * (1.0 + config.fixed_sl)
                        };

                        let tp_price = if let Some(tp) = sig.tp_price {
                            tp
                        } else if sig.direction > 0 {
                            entry_price * (1.0 + config.take_profit)
                        } else {
                            entry_price * (1.0 - config.take_profit)
                        };

                        active_pos = Some(ActivePosition {
                            symbol: sig.symbol.clone(),
                            direction: sig.direction,
                            entry_idx: fine_idx,
                            entry_time_ms: bar_ts,
                            entry_price,
                            pos_size: config.pos_size,
                            leverage: config.leverage,
                            initial_sl,
                            effective_sl: initial_sl,
                            tp_price,
                            max_holding_sec: sig.max_holding_sec,
                            peak_profit_pct: 0.0,
                            max_adverse_pct: 0.0,
                            funding_paid_pct: 0.0,
                            last_funding_ts_ms: bar_ts,
                        });
                    }
                }
            }
        }

        // =====================================================================
        // 2. 有持仓时：高精度细粒度 Bar 状态追踪与出场仲裁
        // =====================================================================
        if let Some(mut pos) = active_pos.take() {
            let holding_sec = ((bar_ts - pos.entry_time_ms) / 1000).max(0) as u64;

            // 资金费率按 UTC 8 小时绝对周期结算 (防越界与 panic)
            let last_dt = Utc.timestamp_millis_opt(pos.last_funding_ts_ms).single().unwrap_or_default();
            let curr_dt = Utc.timestamp_millis_opt(bar_ts).single().unwrap_or_default();
            if last_dt.hour() / 8 != curr_dt.hour() / 8 || last_dt.date_naive() != curr_dt.date_naive() {
                pos.funding_paid_pct += config.funding_rate_per_8h;
                pos.last_funding_ts_ms = bar_ts;
            }

            // 出场触发条件仲裁 (基于进入当前 Bar 时已生效的止损/止盈阈值)
            let mut exit_triggered = false;
            let mut exit_price = 0.0;
            let mut exit_reason = "HOLD";

            let sl_hit = if pos.direction > 0 {
                bar.low <= pos.effective_sl
            } else {
                bar.high >= pos.effective_sl
            };

            let tp_hit = if pos.direction > 0 {
                bar.high >= pos.tp_price
            } else {
                bar.low <= pos.tp_price
            };

            // 最不利 SL-First 仲裁防线
            if sl_hit {
                exit_triggered = true;
                // 跳空劣价判定
                let gap_mult = if guards.gap_slippage_multiplier.is_finite() && guards.gap_slippage_multiplier >= 1.0 {
                    guards.gap_slippage_multiplier
                } else {
                    3.0
                };

                if pos.direction > 0 {
                    if bar.open < pos.effective_sl {
                        // 开盘跳空击穿止损线，按开盘价加倍滑点劣价成交
                        let gap_slip = config.slippage * gap_mult;
                        exit_price = bar.open * (1.0 - gap_slip);
                    } else {
                        exit_price = pos.effective_sl * (1.0 - config.slippage);
                    }
                } else if bar.open > pos.effective_sl {
                    let gap_slip = config.slippage * gap_mult;
                    exit_price = bar.open * (1.0 + gap_slip);
                } else {
                    exit_price = pos.effective_sl * (1.0 + config.slippage);
                }

                // 区分跟踪止损与保本/硬止损 (多空严格对称)
                let is_trailing = if pos.direction > 0 {
                    pos.effective_sl > pos.entry_price
                } else {
                    pos.effective_sl < pos.entry_price
                };

                exit_reason = if is_trailing {
                    "TRAILING_STOP"
                } else if (pos.effective_sl - pos.entry_price).abs() / pos.entry_price <= config.be_buffer * 1.5 {
                    "BREAKEVEN_STOP"
                } else {
                    "STOP_LOSS"
                };
            } else if tp_hit {
                exit_triggered = true;
                exit_price = if pos.direction > 0 {
                    pos.tp_price * (1.0 - config.slippage)
                } else {
                    pos.tp_price * (1.0 + config.slippage)
                };
                exit_reason = "TAKE_PROFIT";
            } else if holding_sec >= pos.max_holding_sec {
                exit_triggered = true;
                exit_price = if pos.direction > 0 {
                    bar.close * (1.0 - config.slippage)
                } else {
                    bar.close * (1.0 + config.slippage)
                };
                exit_reason = "TIME_EXPIRED";
            }

            // 若未出场，当前 Bar 存活：更新浮盈极值并抬升止损 (生效于后续时段)
            if !exit_triggered {
                if pos.direction > 0 {
                    let mfe = (bar.high - pos.entry_price) / pos.entry_price;
                    let mae = (bar.low - pos.entry_price) / pos.entry_price;
                    if mfe > pos.peak_profit_pct {
                        pos.peak_profit_pct = mfe;
                    }
                    if mae < pos.max_adverse_pct {
                        pos.max_adverse_pct = mae;
                    }
                } else {
                    let mfe = (pos.entry_price - bar.low) / pos.entry_price;
                    let mae = (pos.entry_price - bar.high) / pos.entry_price;
                    if mfe > pos.peak_profit_pct {
                        pos.peak_profit_pct = mfe;
                    }
                    if mae < pos.max_adverse_pct {
                        pos.max_adverse_pct = mae;
                    }
                }

                // 保本抬升与跟踪止损动态刷新 (单调向有利方向收紧)
                if config.be_threshold > 0.0 && pos.peak_profit_pct >= config.be_threshold {
                    let be_sl = if pos.direction > 0 {
                        pos.entry_price * (1.0 + config.be_buffer)
                    } else {
                        pos.entry_price * (1.0 - config.be_buffer)
                    };
                    if pos.direction > 0 {
                        pos.effective_sl = pos.effective_sl.max(be_sl);
                    } else {
                        pos.effective_sl = pos.effective_sl.min(be_sl);
                    }
                }

                if config.trailing_sl > 0.0 && pos.peak_profit_pct > 0.0 {
                    let trail_sl = if pos.direction > 0 {
                        pos.entry_price * (1.0 + pos.peak_profit_pct - config.trailing_sl)
                    } else {
                        pos.entry_price * (1.0 - pos.peak_profit_pct + config.trailing_sl)
                    };
                    if pos.direction > 0 {
                        pos.effective_sl = pos.effective_sl.max(trail_sl);
                    } else {
                        pos.effective_sl = pos.effective_sl.min(trail_sl);
                    }
                }
            }

            if exit_triggered {
                let gross_return = if pos.entry_price > 0.0 && pos.entry_price.is_finite() {
                    let raw = if pos.direction > 0 {
                        (exit_price - pos.entry_price) / pos.entry_price
                    } else {
                        (pos.entry_price - exit_price) / pos.entry_price
                    };
                    if raw.is_finite() { raw } else { 0.0 }
                } else {
                    0.0
                };

                let fee_total = config.fee_taker * 2.0;
                let raw_net = gross_return - fee_total - pos.funding_paid_pct;
                let net_return = if raw_net.is_finite() { raw_net } else { 0.0 };
                let raw_cap = net_return * pos.leverage * pos.pos_size;
                let capital_return = if raw_cap.is_finite() { raw_cap } else { 0.0 };

                if (1.0 + capital_return).is_finite() && (1.0 + capital_return) > 0.0 {
                    current_equity *= 1.0 + capital_return;
                }

                let entry_dt = Utc.timestamp_millis_opt(pos.entry_time_ms).single().unwrap_or_default();
                let exit_dt = Utc.timestamp_millis_opt(bar_ts).single().unwrap_or_default();

                trades.push(DetailedTrade {
                    symbol: pos.symbol,
                    entry_idx: pos.entry_idx,
                    exit_idx: fine_idx,
                    direction: pos.direction,
                    pos: pos.direction,
                    entry_time: entry_dt,
                    exit_time: exit_dt,
                    entry_price: pos.entry_price,
                    exit_price,
                    exit_type: exit_reason.to_string(),
                    exit_reason: exit_reason.to_string(),
                    gross_return,
                    fee_total,
                    fee_paid: fee_total,
                    funding_paid: pos.funding_paid_pct,
                    net_return,
                    capital_return,
                    return_val: capital_return,
                    pos_size: pos.pos_size,
                    leverage: pos.leverage,
                    bars_held: fine_idx.saturating_sub(pos.entry_idx),
                    mae: pos.max_adverse_pct,
                    mfe: pos.peak_profit_pct,
                    initial_stop: pos.initial_sl,
                    pnl_pct: net_return,
                });
            } else {
                active_pos = Some(pos);
            }
        }

        equity_curve.push(current_equity);
    }

    let stats = crate::calculate_detailed_stats(config, &trades, &equity_curve);
    DetailedSimulationResult {
        stats,
        trades,
        equity_curve,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_dual_resolution_trailing_exit() {
        let config = EngineConfig {
            fixed_sl: 0.03,
            trailing_sl: 0.015,
            be_threshold: 0.015,
            be_buffer: 0.002,
            take_profit: 0.08,
            slippage: 0.0,
            fee_taker: 0.0,
            ..Default::default()
        };
        let guards = MicrostructureGuardConfig::default();

        let coarse_signals = vec![CoarseSignal {
            symbol: "BTC-USDT".to_string(),
            timestamp_ms: 1000,
            direction: 1,
            ref_price: 100.0,
            sl_price: None,
            tp_price: None,
            max_holding_sec: 10800,
            order_qty: 10.0,
        }];

        // 构造细粒度 1m Bar 流：入场后价格拉升到 104 (+4% 触发保本和移动止损)，随后回调至 102.4 击穿移动止损线
        let fine_bars = vec![
            FineBar { timestamp_ms: 1000, open: 100.0, high: 100.5, low: 99.8, close: 100.2, volume: 1000.0 },
            FineBar { timestamp_ms: 2000, open: 100.2, high: 102.0, low: 100.0, close: 101.8, volume: 1000.0 },
            FineBar { timestamp_ms: 3000, open: 101.8, high: 104.0, low: 101.5, close: 103.5, volume: 1000.0 }, // 触及 peak +4%
            FineBar { timestamp_ms: 4000, open: 103.5, high: 103.6, low: 102.0, close: 102.2, volume: 1000.0 }, // 跌破 104 - 1.5% = 102.44
        ];

        let result = run_dual_resolution_simulation(&coarse_signals, &fine_bars, &config, &guards);
        assert_eq!(result.trades.len(), 1);
        let trade = &result.trades[0];
        assert_eq!(trade.exit_type, "TRAILING_STOP");
        assert!(trade.net_return > 0.02);
    }

    #[test]
    fn test_dual_resolution_short_trailing_exit() {
        let config = EngineConfig {
            fixed_sl: 0.03,
            trailing_sl: 0.015,
            be_threshold: 0.015,
            be_buffer: 0.002,
            take_profit: 0.08,
            slippage: 0.0,
            fee_taker: 0.0,
            ..Default::default()
        };
        let guards = MicrostructureGuardConfig::default();

        let coarse_signals = vec![CoarseSignal {
            symbol: "ETH-USDT".to_string(),
            timestamp_ms: 1000,
            direction: -1, // 做空
            ref_price: 100.0,
            sl_price: None,
            tp_price: None,
            max_holding_sec: 10800,
            order_qty: 10.0,
        }];

        // 做空细粒度 Bar 流：开盘 100 做空，价格下跌到 96 (+4% 浮盈触发保本与向下收紧移动止损)，随后反弹到 97.6 向上击穿移动止损线
        let fine_bars = vec![
            FineBar { timestamp_ms: 1000, open: 100.0, high: 100.2, low: 99.5, close: 99.8, volume: 1000.0 },
            FineBar { timestamp_ms: 2000, open: 99.8, high: 100.0, low: 98.0, close: 98.2, volume: 1000.0 },
            FineBar { timestamp_ms: 3000, open: 98.2, high: 98.5, low: 96.0, close: 96.5, volume: 1000.0 }, // 触及最低 96 (-4%)
            FineBar { timestamp_ms: 4000, open: 96.5, high: 98.0, low: 96.4, close: 97.8, volume: 1000.0 }, // 反弹冲破 96 + 1.5% = 97.44
        ];

        let result = run_dual_resolution_simulation(&coarse_signals, &fine_bars, &config, &guards);
        assert_eq!(result.trades.len(), 1);
        let trade = &result.trades[0];
        assert_eq!(trade.exit_type, "TRAILING_STOP");
        assert!(trade.net_return > 0.02);
    }
}
