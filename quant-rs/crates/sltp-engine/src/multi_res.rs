use crate::guards::{CapacityCheckResult, MicrostructureGuardConfig};
use crate::{DetailedSimulationResult, DetailedTrade, EngineConfig};
use chrono::{TimeZone, Utc};
use serde::{Deserialize, Serialize};

/// 双分辨率信号事件 (由粗粒度策略层产生，喂给高精撮合内核)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CoarseSignal {
    pub symbol: String,
    /// 粗粒度 Bar 闭合 UTC 时间戳 (毫秒)
    pub timestamp_ms: i64,
    /// 方向: 1 = Long, -1 = Short, 0 = Flat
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
    tp_price: Option<f64>,
    peak_price: f64,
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
/// 4. 同根细粒度 bar 内高低点先后仍不可知，采用 SL-first 保守仲裁。
pub fn run_dual_resolution_simulation(
    coarse_signals: &[CoarseSignal],
    fine_bars: &[FineBar],
    config: &EngineConfig,
    guards: &MicrostructureGuardConfig,
) -> DetailedSimulationResult {
    run_dual_resolution_simulation_with_permissions(coarse_signals, fine_bars, config, guards, &[])
}

/// Permissions align with fine execution bars, never with future coarse signals.
pub fn run_dual_resolution_simulation_with_permissions(
    coarse_signals: &[CoarseSignal],
    fine_bars: &[FineBar],
    config: &EngineConfig,
    guards: &MicrostructureGuardConfig,
    entry_permissions: &[bool],
) -> DetailedSimulationResult {
    let mut trades = Vec::new();
    let mut equity_curve = Vec::with_capacity(fine_bars.len());
    let mut realized_equity = 1.0;
    let mut active_pos: Option<ActivePosition> = None;
    let mut sig_idx = 0;
    let mut previous_direction = 0;

    for (fine_idx, bar) in fine_bars.iter().enumerate() {
        // Consume events even while invested. Old decisions must never queue up
        // to open positions after a later stop/timeout.
        let mut latest = None;
        let mut fresh_direction = false;
        while sig_idx < coarse_signals.len() {
            let signal = &coarse_signals[sig_idx];
            let executable =
                guards.calculate_executable_timestamp(signal.timestamp_ms as u64) as i64;
            if executable > bar.timestamp_ms {
                break;
            }
            fresh_direction = signal.direction != previous_direction;
            previous_direction = signal.direction;
            latest = Some(signal);
            sig_idx += 1;
        }
        // A newer coarse decision supersedes a delayed older event, even before
        // the newer decision's own execution delay has elapsed.
        if sig_idx < coarse_signals.len()
            && coarse_signals[sig_idx].timestamp_ms <= bar.timestamp_ms
        {
            latest = None;
        }

        let mut action_taken = false;
        if let Some(mut position) = active_pos.take() {
            let mut exit = None;
            if let Some(signal) = latest {
                if signal.direction != position.direction {
                    exit = Some((
                        market_price(bar.open, position.direction, config.slippage),
                        if signal.direction == 0 {
                            "signal_exit"
                        } else {
                            "signal_reversal"
                        },
                    ));
                    action_taken = signal.direction == 0;
                }
            }
            if exit.is_none() {
                charge_funding(&mut position, bar.timestamp_ms, config);
                exit = price_exit(&position, bar, config, guards);
                if exit.is_none()
                    && bar.timestamp_ms.saturating_sub(position.entry_time_ms) as u64
                        >= position.max_holding_sec.saturating_mul(1000)
                {
                    exit = Some((
                        market_price(bar.open, position.direction, config.slippage),
                        "timeout",
                    ));
                }
                action_taken = exit.is_some();
            }
            if let Some((price, reason)) = exit {
                settle(
                    position,
                    fine_idx,
                    bar.timestamp_ms,
                    price,
                    reason,
                    config,
                    &mut realized_equity,
                    &mut trades,
                );
            } else {
                active_pos = Some(position);
            }
        }

        if active_pos.is_none()
            && !action_taken
            && (entry_permissions.is_empty() || entry_permissions.get(fine_idx) == Some(&true))
        {
            if let Some(signal) = latest.filter(|signal| {
                signal.direction != 0 && (!config.reentry_block || fresh_direction)
            }) {
                // Capacity is a pre-trade guard: use only the previous CLOSED
                // fine bar's volume, never the volume of the bar being filled.
                let known_volume = fine_idx
                    .checked_sub(1)
                    .map(|idx| fine_bars[idx].volume)
                    .unwrap_or(0.0);
                if let CapacityCheckResult::Allowed { extra_slippage } =
                    guards.evaluate_capacity(signal.order_qty, known_volume)
                {
                    let direction = signal.direction;
                    let entry_price =
                        market_price(bar.open, -direction, config.slippage + extra_slippage);
                    let hard_stop = entry_price * (1.0 - direction as f64 * config.fixed_sl);
                    let stop = signal
                        .sl_price
                        .map(|sl| {
                            if config.fixed_sl <= 0.0 {
                                sl
                            } else if direction > 0 {
                                sl.max(hard_stop)
                            } else {
                                sl.min(hard_stop)
                            }
                        })
                        .unwrap_or(hard_stop);
                    let valid_stop = signal.sl_price.is_none()
                        || if direction > 0 {
                            bar.open > stop
                        } else {
                            bar.open < stop
                        };
                    if valid_stop {
                        let tp_price = signal.tp_price.or_else(|| {
                            (config.take_profit > 0.0).then_some(
                                entry_price * (1.0 + direction as f64 * config.take_profit),
                            )
                        });
                        active_pos = Some(ActivePosition {
                            symbol: signal.symbol.clone(),
                            direction,
                            entry_idx: fine_idx,
                            entry_time_ms: bar.timestamp_ms,
                            entry_price,
                            pos_size: config.pos_size,
                            leverage: config.leverage,
                            initial_sl: stop,
                            effective_sl: stop,
                            tp_price,
                            peak_price: entry_price,
                            max_holding_sec: signal.max_holding_sec,
                            peak_profit_pct: 0.0,
                            max_adverse_pct: 0.0,
                            funding_paid_pct: 0.0,
                            last_funding_ts_ms: bar.timestamp_ms,
                        });
                        if let Some(position) = active_pos.take() {
                            if let Some((price, reason)) =
                                price_exit(&position, bar, config, guards)
                            {
                                settle(
                                    position,
                                    fine_idx,
                                    bar.timestamp_ms,
                                    price,
                                    reason,
                                    config,
                                    &mut realized_equity,
                                    &mut trades,
                                );
                            } else {
                                active_pos = Some(position);
                            }
                        }
                    }
                }
            }
        }

        if let Some(mut position) = active_pos.take() {
            // Current high/low can tighten only the NEXT fine bar's stop.
            if position.direction > 0 {
                position.peak_price = position.peak_price.max(bar.high);
                position.peak_profit_pct = position
                    .peak_profit_pct
                    .max(bar.high / position.entry_price - 1.0);
                position.max_adverse_pct = position
                    .max_adverse_pct
                    .min(bar.low / position.entry_price - 1.0);
            } else {
                position.peak_price = position.peak_price.min(bar.low);
                position.peak_profit_pct = position
                    .peak_profit_pct
                    .max(1.0 - bar.low / position.entry_price);
                position.max_adverse_pct = position
                    .max_adverse_pct
                    .min(1.0 - bar.high / position.entry_price);
            }
            let (stop, _) = crate::ratchet_stop(
                config,
                position.direction,
                position.entry_price,
                position.peak_price,
                position.effective_sl,
            );
            position.effective_sl = stop;
            if fine_idx + 1 == fine_bars.len() {
                let exit_price = market_price(bar.close, position.direction, config.slippage);
                settle(
                    position,
                    fine_idx,
                    bar.timestamp_ms,
                    exit_price,
                    "end_of_data",
                    config,
                    &mut realized_equity,
                    &mut trades,
                );
                equity_curve.push(realized_equity);
            } else {
                let floating = (bar.close / position.entry_price - 1.0) * position.direction as f64
                    - config.fee_taker
                    - position.funding_paid_pct;
                equity_curve.push(
                    realized_equity * (1.0 + floating * position.leverage * position.pos_size),
                );
                active_pos = Some(position);
            }
        } else {
            equity_curve.push(realized_equity);
        }
    }
    let stats = crate::calculate_detailed_stats(config, &trades, &equity_curve);
    DetailedSimulationResult {
        stats,
        trades,
        equity_curve,
    }
}

fn market_price(price: f64, direction: i32, slippage: f64) -> f64 {
    price * (1.0 - direction as f64 * slippage)
}

fn charge_funding(position: &mut ActivePosition, timestamp_ms: i64, config: &EngineConfig) {
    let interval_ms = 8 * 3600 * 1000;
    let count =
        timestamp_ms.div_euclid(interval_ms) - position.last_funding_ts_ms.div_euclid(interval_ms);
    position.funding_paid_pct += count.max(0) as f64 * config.funding_rate_per_8h;
    position.last_funding_ts_ms = timestamp_ms;
}

fn price_exit(
    position: &ActivePosition,
    bar: &FineBar,
    config: &EngineConfig,
    guards: &MicrostructureGuardConfig,
) -> Option<(f64, &'static str)> {
    let long = position.direction > 0;
    let sl_active = config.fixed_sl > 0.0 || config.trailing_sl > 0.0;
    let sl_hit = sl_active
        && if long {
            bar.low <= position.effective_sl
        } else {
            bar.high >= position.effective_sl
        };
    if sl_hit {
        let gap = if long {
            bar.open < position.effective_sl
        } else {
            bar.open > position.effective_sl
        };
        let multiplier = if gap {
            guards.gap_slippage_multiplier
        } else {
            config.stop_slippage_mult
        };
        let price = market_price(
            if gap { bar.open } else { position.effective_sl },
            position.direction,
            config.slippage * multiplier,
        );
        let tightened =
            (position.effective_sl - position.initial_sl) * position.direction as f64 > 1e-12;
        return Some((
            price,
            if tightened {
                "TRAILING_STOP"
            } else {
                "STOP_LOSS"
            },
        ));
    }
    if let Some(tp) = position.tp_price {
        if if long { bar.high >= tp } else { bar.low <= tp } {
            return Some((
                market_price(tp, position.direction, config.slippage),
                "TAKE_PROFIT",
            ));
        }
    }
    None
}

#[allow(clippy::too_many_arguments)]
fn settle(
    position: ActivePosition,
    exit_idx: usize,
    timestamp_ms: i64,
    exit_price: f64,
    reason: &str,
    config: &EngineConfig,
    realized_equity: &mut f64,
    trades: &mut Vec<DetailedTrade>,
) {
    let gross_return = (exit_price / position.entry_price - 1.0) * position.direction as f64;
    let exit_fee = if reason == "TAKE_PROFIT" {
        config.fee_maker
    } else {
        config.fee_taker
    };
    let fee_total = config.fee_taker + exit_fee;
    let net_return = gross_return - fee_total - position.funding_paid_pct;
    let capital_return = net_return * position.leverage * position.pos_size;
    // Keep the loss in the ledger, including insolvency; never silently retain
    // the old equity when the multiplier becomes non-positive.
    *realized_equity *= 1.0 + capital_return;
    trades.push(DetailedTrade {
        symbol: position.symbol,
        entry_idx: position.entry_idx,
        exit_idx,
        direction: position.direction,
        pos: position.direction,
        entry_time: Utc
            .timestamp_millis_opt(position.entry_time_ms)
            .single()
            .expect("validated UTC timestamp"),
        exit_time: Utc
            .timestamp_millis_opt(timestamp_ms)
            .single()
            .expect("validated UTC timestamp"),
        entry_price: position.entry_price,
        exit_price,
        exit_type: reason.into(),
        exit_reason: reason.into(),
        gross_return,
        fee_total,
        fee_paid: fee_total,
        funding_paid: position.funding_paid_pct,
        net_return,
        capital_return,
        return_val: capital_return,
        pos_size: position.pos_size,
        leverage: position.leverage,
        bars_held: exit_idx.saturating_sub(position.entry_idx),
        mae: position.max_adverse_pct,
        mfe: position.peak_profit_pct,
        initial_stop: position.initial_sl,
        pnl_pct: net_return,
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    fn signal(timestamp_ms: i64, direction: i32) -> CoarseSignal {
        CoarseSignal {
            symbol: "A".into(),
            timestamp_ms,
            direction,
            ref_price: 100.0,
            sl_price: None,
            tp_price: None,
            max_holding_sec: 3600,
            order_qty: 1.0,
        }
    }

    fn flat_bar(timestamp_ms: i64, price: f64) -> FineBar {
        FineBar {
            timestamp_ms,
            open: price,
            high: price + 0.01,
            low: price - 0.01,
            close: price,
            volume: 1000.0,
        }
    }

    fn no_cost_config() -> EngineConfig {
        EngineConfig {
            fixed_sl: 0.5,
            trailing_sl: 0.0,
            be_threshold: 0.0,
            take_profit: 0.5,
            slippage: 0.0,
            fee_taker: 0.0,
            fee_maker: 0.0,
            funding_rate_per_8h: 0.0,
            ..Default::default()
        }
    }

    #[test]
    fn consumes_signals_while_invested_without_replaying_them() {
        let signals = vec![
            signal(3_600_000, 1),
            signal(7_200_000, 1),
            signal(10_800_000, 1),
            signal(14_400_000, 0),
        ];
        let bars: Vec<_> = (0..8)
            .map(|idx| flat_bar((idx + 1) * 3_600_000, 100.0))
            .collect();
        let result = run_dual_resolution_simulation(
            &signals,
            &bars,
            &no_cost_config(),
            &MicrostructureGuardConfig::default(),
        );
        assert_eq!(result.trades.len(), 1);
        assert_eq!(result.trades[0].exit_type, "timeout");
    }

    #[test]
    fn marks_drawdown_and_terminal_equity_matches_trade_ledger() {
        let mut signal = signal(3_600_000, 1);
        signal.max_holding_sec = 100_000;
        let bars = vec![
            flat_bar(3_600_000, 100.0),
            flat_bar(7_200_000, 99.0),
            flat_bar(10_800_000, 98.0),
        ];
        let result = run_dual_resolution_simulation(
            &[signal],
            &bars,
            &no_cost_config(),
            &MicrostructureGuardConfig::default(),
        );
        assert_eq!(result.trades.len(), 1);
        assert!(result.equity_curve[1] < 1.0);
        assert_eq!(result.trades[0].exit_type, "end_of_data");
        assert!((result.equity_curve[2] - (1.0 + result.trades[0].capital_return)).abs() < 1e-12);
    }

    #[test]
    fn flat_and_reversal_events_close_at_next_executable_open() {
        let mut long = signal(3_600_000, 1);
        long.max_holding_sec = 100_000;
        let mut short = signal(7_200_000, -1);
        short.max_holding_sec = 100_000;
        let signals = vec![long, short, signal(10_800_000, 0)];
        let bars = vec![
            flat_bar(3_600_000, 100.0),
            flat_bar(7_200_000, 101.0),
            flat_bar(10_800_000, 100.0),
        ];
        let result = run_dual_resolution_simulation(
            &signals,
            &bars,
            &no_cost_config(),
            &MicrostructureGuardConfig::default(),
        );
        assert_eq!(result.trades.len(), 2);
        assert_eq!(result.trades[0].exit_type, "signal_reversal");
        assert_eq!(result.trades[1].exit_type, "signal_exit");
        let expected = result
            .trades
            .iter()
            .fold(1.0, |equity, trade| equity * (1.0 + trade.capital_return));
        assert!((result.equity_curve[2] - expected).abs() < 1e-12);
    }

    #[test]
    fn charges_entry_taker_and_tp_maker_fees() {
        let mut config = no_cost_config();
        config.take_profit = 0.02;
        config.fee_taker = 0.001;
        config.fee_maker = 0.0002;
        let bars = vec![
            flat_bar(3_600_000, 100.0),
            FineBar {
                high: 103.0,
                ..flat_bar(7_200_000, 101.0)
            },
        ];
        let result = run_dual_resolution_simulation(
            &[signal(3_600_000, 1)],
            &bars,
            &config,
            &MicrostructureGuardConfig::default(),
        );
        assert!((result.trades[0].fee_total - 0.0012).abs() < 1e-12);
        assert!(result.equity_curve[0] < 1.0);
    }

    #[test]
    fn capacity_guard_does_not_use_future_fine_bar_volume() {
        let guards = MicrostructureGuardConfig {
            capacity_policy: crate::CapacityPolicy::Reject,
            ..Default::default()
        };
        let mut signal = signal(7_200_000, 1);
        signal.order_qty = 100.0;
        let bars = vec![
            FineBar {
                volume: 1.0,
                ..flat_bar(3_600_000, 100.0)
            },
            FineBar {
                volume: 1_000_000.0,
                ..flat_bar(7_200_000, 100.0)
            },
        ];
        let result = run_dual_resolution_simulation(&[signal], &bars, &no_cost_config(), &guards);
        assert!(result.trades.is_empty());
    }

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
            FineBar {
                timestamp_ms: 1000,
                open: 100.0,
                high: 100.5,
                low: 99.8,
                close: 100.2,
                volume: 1000.0,
            },
            FineBar {
                timestamp_ms: 2000,
                open: 100.2,
                high: 102.0,
                low: 100.0,
                close: 101.8,
                volume: 1000.0,
            },
            FineBar {
                timestamp_ms: 3000,
                open: 101.8,
                high: 104.0,
                low: 101.5,
                close: 103.5,
                volume: 1000.0,
            }, // 触及 peak +4%
            FineBar {
                timestamp_ms: 4000,
                open: 103.5,
                high: 103.6,
                low: 102.0,
                close: 102.2,
                volume: 1000.0,
            }, // 跌破 104 - 1.5% = 102.44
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
            FineBar {
                timestamp_ms: 1000,
                open: 100.0,
                high: 100.2,
                low: 99.5,
                close: 99.8,
                volume: 1000.0,
            },
            FineBar {
                timestamp_ms: 2000,
                open: 99.8,
                high: 100.0,
                low: 98.0,
                close: 98.2,
                volume: 1000.0,
            },
            FineBar {
                timestamp_ms: 3000,
                open: 98.2,
                high: 98.5,
                low: 96.0,
                close: 96.5,
                volume: 1000.0,
            }, // 触及最低 96 (-4%)
            FineBar {
                timestamp_ms: 4000,
                open: 96.5,
                high: 98.0,
                low: 96.4,
                close: 97.8,
                volume: 1000.0,
            }, // 反弹冲破 96 + 1.5% = 97.44
        ];

        let result = run_dual_resolution_simulation(&coarse_signals, &fine_bars, &config, &guards);
        assert_eq!(result.trades.len(), 1);
        let trade = &result.trades[0];
        assert_eq!(trade.exit_type, "TRAILING_STOP");
        assert!(trade.net_return > 0.02);
    }
}
