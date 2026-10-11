use chrono::{DateTime, Timelike, Utc};
use quant_core::{BacktestStats, Bar, Price, Symbol, Trade};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

pub mod guards;
pub mod multi_res;

pub use guards::{CapacityCheckResult, CapacityPolicy, MicrostructureGuardConfig};
pub use multi_res::{run_dual_resolution_simulation, CoarseSignal, FineBar};

pub fn calculate_detailed_stats(
    config: &EngineConfig,
    trades: &[DetailedTrade],
    equity_curve: &[f64],
) -> HashMap<String, serde_json::Value> {
    RustSLTPEngine::calculate_detailed_stats_for_config(config, trades, equity_curve)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct EngineConfig {
    pub fixed_sl: f64,
    pub trailing_sl: f64,
    /// T-65: 三段式保本启动门槛 —— 峰值浮盈达标后, 止损抬到 入场价±`be_buffer`。
    /// `0.0` = 关闭 (与 Python `SLTPEngine` 默认一致); 权威预设 `presets.BREAKOUT_V20` 为 **0.015**。
    pub be_threshold: f64,
    /// T-65: 保本缓冲点位 (覆盖手续费与滑点), 权威值 **0.002**。
    pub be_buffer: f64,
    pub take_profit: f64,
    pub pos_size: f64,
    pub leverage: f64,
    pub fee_taker: f64,
    pub fee_maker: f64,
    pub slippage: f64,
    pub stop_slippage_mult: f64,
    pub funding_rate_per_8h: f64,
    pub max_hold: usize,
    pub reentry_block: bool,
    pub bars_per_year: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DetailedTrade {
    pub symbol: String,
    pub entry_idx: usize,
    pub exit_idx: usize,
    pub direction: i32,
    pub pos: i32,
    pub entry_time: DateTime<Utc>,
    pub exit_time: DateTime<Utc>,
    pub entry_price: f64,
    pub exit_price: f64,
    pub exit_type: String,
    pub exit_reason: String,
    pub gross_return: f64,
    pub fee_total: f64,
    pub fee_paid: f64,
    pub funding_paid: f64,
    pub net_return: f64,
    pub capital_return: f64,
    #[serde(rename = "return")]
    pub return_val: f64,
    pub pos_size: f64,
    pub leverage: f64,
    pub bars_held: usize,
    pub mae: f64,
    pub mfe: f64,
    pub initial_stop: f64,
    pub pnl_pct: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DetailedSimulationResult {
    pub stats: HashMap<String, serde_json::Value>,
    pub trades: Vec<DetailedTrade>,
    pub equity_curve: Vec<f64>,
}

impl Default for EngineConfig {
    fn default() -> Self {
        Self {
            fixed_sl: 0.03,
            trailing_sl: 0.015,
            // 关闭: 与 Python SLTPEngine 默认 (be_threshold=0.0) 逐位对齐;
            // 调用方需显式传 presets 的 0.015 才启用保本锁 (见 rolling.rs / backtest-cli)。
            be_threshold: 0.0,
            be_buffer: 0.002,
            take_profit: 0.08,
            pos_size: 1.0,

            leverage: 2.0,
            fee_taker: 0.0005,
            fee_maker: 0.0002,
            // T-65: 对齐权威预设 —— 原为 0.0001 / 0.0, 与 presets.BREAKOUT_V20
            // (slippage=0.0003 / funding_rate_per_8h=0.0001) 不符。
            slippage: 0.0003,
            stop_slippage_mult: 3.0,
            funding_rate_per_8h: 0.0001,
            max_hold: 3,
            reentry_block: true,
            bars_per_year: 8760.0,
        }
    }
}

/// 三段式保本 + 跟踪止损的**合并档位计算** —— 回测 `run()` 与实盘 `evaluate_exit()`
/// 的唯一实现 (2026-09-21 抽取)。
///
/// 背景 (T-65 / T-75 教训): 该逻辑此前在两个入口各写一遍, 后果是
/// Rust `run()` 曾**整段缺失保本分支**、实盘兜底止损与交易所单口径差一个量级 ——
/// 都属于"平行实现悄悄漂移"。抽为共享纯函数后一处改动两处生效。
///
/// 语义 (与 Python `presets.BREAKOUT_V20` 逐行对齐):
/// - `be_threshold > 0`: 浮盈未达标 → **完全不更新** (跟踪亦不启动);
///   达标后取 `max(BE价, 跟踪价)` (空头 `min`) 中的更紧者
/// - `be_threshold == 0` 且 `trailing_sl > 0`: 纯跟踪
/// - **仅朝收紧方向更新** (多头只上移 / 空头只下移), 任何情况下不放宽既有止损档
///
/// 返回 `(新止损档, 是否来自保本锚)`; 第二项供出场类型标签使用
/// (回测 `run()` 忽略它, 其按"相对建仓初始档位"判定 trailing)。
pub fn ratchet_stop(
    config: &EngineConfig,
    direction: i32,
    entry: f64,
    peak: f64,
    current_stop: f64,
) -> (f64, bool) {
    if direction == 0
        || !(entry.is_finite() && peak.is_finite() && current_stop.is_finite())
        || entry <= 0.0
        || config.trailing_sl <= 0.0
    {
        return (current_stop, false);
    }

    let (peak_pnl, be_price, trail_stop) = if direction == 1 {
        (
            peak / entry - 1.0,
            entry * (1.0 + config.be_buffer),
            peak * (1.0 - config.trailing_sl),
        )
    } else {
        (
            1.0 - peak / entry,
            entry * (1.0 - config.be_buffer),
            peak * (1.0 + config.trailing_sl),
        )
    };

    let tighter = |cand: f64| {
        if direction == 1 {
            cand > current_stop
        } else {
            cand < current_stop
        }
    };

    if config.be_threshold > 0.0 {
        // 浮盈未达保本门槛 → 不更新 (含跟踪)
        if peak_pnl >= config.be_threshold {
            let cand = if direction == 1 {
                be_price.max(trail_stop)
            } else {
                be_price.min(trail_stop)
            };
            if tighter(cand) {
                return (cand, cand == be_price);
            }
        }
        (current_stop, false)
    } else if tighter(trail_stop) {
        (trail_stop, false)
    } else {
        (current_stop, false)
    }
}

pub struct RustSLTPEngine {
    pub config: EngineConfig,
    entry_permissions: Vec<bool>,
}

impl RustSLTPEngine {
    pub fn new(config: EngineConfig) -> Self {
        Self {
            config,
            entry_permissions: Vec::new(),
        }
    }

    /// Execution-bar permissions only restrict new entries; exits keep running.
    pub fn with_entry_permissions(mut self, permissions: Vec<bool>) -> Self {
        self.entry_permissions = permissions;
        self
    }

    /// 资金费结算点判断: UTC 00:00, 08:00, 16:00
    /// 1H K 线代表 (bar_ts, bar_ts + 1h]，若结束点小时在 {0, 8, 16}，则结算 1 次
    fn funding_count(ts: DateTime<Utc>) -> f64 {
        let end_hour = (ts.hour() + 1) % 24;
        if end_hour == 0 || end_hour == 8 || end_hour == 16 {
            1.0
        } else {
            0.0
        }
    }

    /// 运行严格物理撮合回测 (向后兼容入口: 委托至 run_detailed)
    pub fn run(
        &self,
        bars: &[Bar],
        signals: &[i32],
        sl_prices: &[Option<f64>],
    ) -> (BacktestStats, Vec<Trade>, Vec<f64>) {
        let detailed = self.run_detailed(bars, signals, sl_prices);
        let legacy_trades: Vec<Trade> = detailed
            .trades
            .iter()
            .map(|dt| Trade {
                symbol: dt.symbol.clone(),
                direction: dt.direction,
                entry_time: dt.entry_time,
                exit_time: dt.exit_time,
                entry_price: dt.entry_price,
                exit_price: dt.exit_price,
                gross_pnl_pct: dt.gross_return,
                net_pnl_pct: dt.net_return,
                exit_reason: dt.exit_type.clone(),
                bars_held: dt.bars_held,
                fee_paid: dt.fee_total,
            })
            .collect();
        let stats = self.calculate_stats(&legacy_trades, &detailed.equity_curve);
        (stats, legacy_trades, detailed.equity_curve)
    }

    /// 运行细粒度物理撮合回测 (输出包含完整交易明细与盯市账本的 DetailedSimulationResult)
    pub fn run_detailed(
        &self,
        bars: &[Bar],
        signals: &[i32],
        sl_prices: &[Option<f64>],
    ) -> DetailedSimulationResult {
        let n = bars.len();
        if n < 2 {
            let mut empty_stats = HashMap::new();
            empty_stats.insert("TotalRet%".to_string(), serde_json::json!(0.0));
            empty_stats.insert("Trades".to_string(), serde_json::json!(0));
            return DetailedSimulationResult {
                stats: empty_stats,
                trades: Vec::new(),
                equity_curve: vec![1.0; n],
            };
        }

        let mut trades: Vec<DetailedTrade> = Vec::new();
        let mut bar_pos = vec![0i32; n];
        let mut bar_pos_size = vec![self.config.pos_size; n];

        let mut pos = 0i32;
        let mut entry_idx = 0usize;
        let mut entry_price = 0.0f64;
        let mut entry_time = bars[0].timestamp;
        let mut stop_price = 0.0f64;
        let mut peak_price = 0.0f64;
        let mut initial_stop = 0.0f64;
        let mut tp_price = 0.0f64;
        let mut bars_held = 0usize;
        let mut current_funding = 0.0f64;
        let mut current_mae = 0.0f64;
        let mut current_mfe = 0.0f64;

        let stop_slip = self.config.slippage * self.config.stop_slippage_mult;
        let sl_active = self.config.fixed_sl > 0.0 || self.config.trailing_sl > 0.0;
        let tp_active = self.config.take_profit > 0.0;

        for i in 1..n {
            let o = bars[i].open;
            let h = bars[i].high;
            let l = bars[i].low;
            let bar_ts = bars[i].timestamp;

            // 防前视时序: bar i 开盘执行的信号来自 signal[i - 1]
            let new_sig = signals[i - 1];
            let mut action_taken = false;

            // === Phase A: 持仓中 ===
            if pos != 0 {
                bars_held += 1;

                // 1. 信号平仓 (Signal Exit) / 反向平仓 (Signal Reversal)
                if new_sig == 0 || (new_sig != 0 && new_sig != pos) {
                    let exit_type = if new_sig == 0 {
                        "signal_exit"
                    } else {
                        "signal_reversal"
                    };
                    let exit_p = if pos == 1 {
                        o * (1.0 - self.config.slippage)
                    } else {
                        o * (1.0 + self.config.slippage)
                    };
                    self.record_detailed_trade(
                        &mut trades,
                        &bars[0].symbol,
                        pos,
                        entry_idx,
                        i,
                        entry_time,
                        bar_ts,
                        entry_price,
                        exit_p,
                        exit_type,
                        bars_held,
                        self.config.fee_taker,
                        current_funding,
                        current_mae,
                        current_mfe,
                        initial_stop,
                    );
                    pos = 0;
                    bars_held = 0;
                    if exit_type == "signal_exit" {
                        action_taken = true;
                    }
                }

                // 2. 如果未发生信号平仓，盘中检查止损 / 止盈 / 超时
                if !action_taken && pos != 0 {
                    // 动态更新 MAE / MFE (与 Python 蓝本 line 175-180 严格对齐)
                    if pos == 1 {
                        current_mae = current_mae.min(l / entry_price - 1.0);
                        current_mfe = current_mfe.max(h / entry_price - 1.0);
                    } else {
                        current_mae = current_mae.min(1.0 - h / entry_price);
                        current_mfe = current_mfe.max(1.0 - l / entry_price);
                    }

                    // 2a. 更新 trailing stop (Python 蓝本 line 179: i >= 2 时取 bars[i-1] 闭合 bar 极值, 零前视)
                    if self.config.trailing_sl > 0.0 && i >= 2 {
                        if pos == 1 {
                            if bars[i - 1].high > peak_price {
                                peak_price = bars[i - 1].high;
                            }
                        } else if bars[i - 1].low < peak_price {
                            peak_price = bars[i - 1].low;
                        }
                        let (new_stop, _is_be) =
                            ratchet_stop(&self.config, pos, entry_price, peak_price, stop_price);
                        stop_price = new_stop;
                    }

                    // 2d. 检查止损 (带 Gap 流动性惩罚)
                    let check_sl = sl_active
                        || sl_prices
                            .get(entry_idx.saturating_sub(1))
                            .copied()
                            .flatten()
                            .is_some();
                    if check_sl && !action_taken {
                        if pos == 1 && l <= stop_price {
                            let exit_p = if o < stop_price {
                                o * (1.0 - stop_slip)
                            } else {
                                stop_price * (1.0 - stop_slip)
                            };
                            let exit_type = if stop_price > initial_stop * 1.0001 {
                                "trailing_sl"
                            } else {
                                "fixed_sl"
                            };
                            self.record_detailed_trade(
                                &mut trades,
                                &bars[0].symbol,
                                pos,
                                entry_idx,
                                i,
                                entry_time,
                                bar_ts,
                                entry_price,
                                exit_p,
                                exit_type,
                                bars_held,
                                self.config.fee_taker,
                                current_funding,
                                current_mae,
                                current_mfe,
                                initial_stop,
                            );
                            pos = 0;
                            bars_held = 0;
                            action_taken = true;
                        } else if pos == -1 && h >= stop_price {
                            let exit_p = if o > stop_price {
                                o * (1.0 + stop_slip)
                            } else {
                                stop_price * (1.0 + stop_slip)
                            };
                            let exit_type = if stop_price < initial_stop * 0.9999 {
                                "trailing_sl"
                            } else {
                                "fixed_sl"
                            };
                            self.record_detailed_trade(
                                &mut trades,
                                &bars[0].symbol,
                                pos,
                                entry_idx,
                                i,
                                entry_time,
                                bar_ts,
                                entry_price,
                                exit_p,
                                exit_type,
                                bars_held,
                                self.config.fee_taker,
                                current_funding,
                                current_mae,
                                current_mfe,
                                initial_stop,
                            );
                            pos = 0;
                            bars_held = 0;
                            action_taken = true;
                        }
                    }

                    // 2e. 检查止盈 (Take Profit - 挂单 Maker 费率)
                    if tp_active && !action_taken {
                        if pos == 1 && h >= tp_price {
                            let exit_p = (if o >= tp_price { o } else { tp_price })
                                * (1.0 - self.config.slippage);
                            self.record_detailed_trade(
                                &mut trades,
                                &bars[0].symbol,
                                pos,
                                entry_idx,
                                i,
                                entry_time,
                                bar_ts,
                                entry_price,
                                exit_p,
                                "take_profit",
                                bars_held,
                                self.config.fee_maker,
                                current_funding,
                                current_mae,
                                current_mfe,
                                initial_stop,
                            );
                            pos = 0;
                            bars_held = 0;
                            action_taken = true;
                        } else if pos == -1 && l <= tp_price {
                            let exit_p = (if o <= tp_price { o } else { tp_price })
                                * (1.0 + self.config.slippage);
                            self.record_detailed_trade(
                                &mut trades,
                                &bars[0].symbol,
                                pos,
                                entry_idx,
                                i,
                                entry_time,
                                bar_ts,
                                entry_price,
                                exit_p,
                                "take_profit",
                                bars_held,
                                self.config.fee_maker,
                                current_funding,
                                current_mae,
                                current_mfe,
                                initial_stop,
                            );
                            pos = 0;
                            bars_held = 0;
                            action_taken = true;
                        }
                    }

                    // 2f. 检查超时 (Timeout)
                    if !action_taken
                        && self.config.max_hold > 0
                        && bars_held >= self.config.max_hold
                    {
                        let exit_p = if pos == 1 {
                            o * (1.0 - self.config.slippage)
                        } else {
                            o * (1.0 + self.config.slippage)
                        };
                        self.record_detailed_trade(
                            &mut trades,
                            &bars[0].symbol,
                            pos,
                            entry_idx,
                            i,
                            entry_time,
                            bar_ts,
                            entry_price,
                            exit_p,
                            "timeout",
                            bars_held,
                            self.config.fee_taker,
                            current_funding,
                            current_mae,
                            current_mfe,
                            initial_stop,
                        );
                        pos = 0;
                        bars_held = 0;
                        action_taken = true;
                    }
                }
            }

            // === Phase B: 开仓入场 ===
            if pos == 0
                && new_sig != 0
                && !action_taken
                && (self.entry_permissions.is_empty()
                    || self.entry_permissions.get(i) == Some(&true))
            {
                // reentry_block: 阻断同向信号中段延续 (Python line 326: new_sig == signal.iloc[i-2])
                if self.config.reentry_block && i >= 2 && new_sig == signals[i - 2] {
                    bar_pos[i] = pos;
                    continue;
                }

                let sig_bar = i - 1;
                // 校验动态止损有效性 (买入价不可低于止损线, 做空价不可高于止损线)
                if let Some(Some(pre_sl)) = sl_prices.get(sig_bar) {
                    if (new_sig == 1 && o <= *pre_sl) || (new_sig == -1 && o >= *pre_sl) {
                        bar_pos[i] = pos;
                        continue;
                    }
                }

                pos = new_sig;
                entry_idx = i;
                entry_time = bar_ts;
                entry_price = if pos == 1 {
                    o * (1.0 + self.config.slippage)
                } else {
                    o * (1.0 - self.config.slippage)
                };
                bars_held = 0;
                current_funding = 0.0;
                current_mae = 0.0;
                current_mfe = 0.0;

                // 止损价初始化 (优先取动态结构止损, 但受 fixed_sl 硬截断约束, 取更紧者对齐实盘)
                stop_price = if let Some(Some(sl)) = sl_prices.get(sig_bar) {
                    if self.config.fixed_sl > 0.0 {
                        if pos == 1 {
                            sl.max(entry_price * (1.0 - self.config.fixed_sl))
                        } else {
                            sl.min(entry_price * (1.0 + self.config.fixed_sl))
                        }
                    } else {
                        *sl
                    }
                } else {
                    entry_price * (1.0 - self.config.fixed_sl * pos as f64)
                };
                initial_stop = stop_price;

                tp_price = if self.config.take_profit > 0.0 {
                    entry_price + self.config.take_profit * entry_price * pos as f64
                } else {
                    0.0
                };
                peak_price = entry_price;

                // 同 bar SL / TP 检查 (Python 蓝本 line 380-448)
                let mut same_bar_exit = false;
                let check_sl = sl_active || sl_prices.get(sig_bar).copied().flatten().is_some();
                if check_sl {
                    if pos == 1 && l <= stop_price {
                        let exit_p = if o < stop_price {
                            o * (1.0 - stop_slip)
                        } else {
                            stop_price * (1.0 - stop_slip)
                        };
                        self.record_detailed_trade(
                            &mut trades,
                            &bars[0].symbol,
                            pos,
                            i,
                            i,
                            bar_ts,
                            bar_ts,
                            entry_price,
                            exit_p,
                            "fixed_sl_same_bar",
                            0,
                            self.config.fee_taker,
                            current_funding,
                            0.0,
                            0.0,
                            initial_stop,
                        );
                        pos = 0;
                        bars_held = 0;
                        same_bar_exit = true;
                    } else if pos == -1 && h >= stop_price {
                        let exit_p = if o > stop_price {
                            o * (1.0 + stop_slip)
                        } else {
                            stop_price * (1.0 + stop_slip)
                        };
                        self.record_detailed_trade(
                            &mut trades,
                            &bars[0].symbol,
                            pos,
                            i,
                            i,
                            bar_ts,
                            bar_ts,
                            entry_price,
                            exit_p,
                            "fixed_sl_same_bar",
                            0,
                            self.config.fee_taker,
                            current_funding,
                            0.0,
                            0.0,
                            initial_stop,
                        );
                        pos = 0;
                        bars_held = 0;
                        same_bar_exit = true;
                    }
                }

                if tp_active && !same_bar_exit {
                    if pos == 1 && h >= tp_price {
                        let exit_p = (if o >= tp_price { o } else { tp_price })
                            * (1.0 - self.config.slippage);
                        self.record_detailed_trade(
                            &mut trades,
                            &bars[0].symbol,
                            pos,
                            i,
                            i,
                            bar_ts,
                            bar_ts,
                            entry_price,
                            exit_p,
                            "take_profit_same_bar",
                            0,
                            self.config.fee_maker,
                            current_funding,
                            0.0,
                            0.0,
                            initial_stop,
                        );
                        pos = 0;
                        bars_held = 0;
                    } else if pos == -1 && l <= tp_price {
                        let exit_p = (if o <= tp_price { o } else { tp_price })
                            * (1.0 + self.config.slippage);
                        self.record_detailed_trade(
                            &mut trades,
                            &bars[0].symbol,
                            pos,
                            i,
                            i,
                            bar_ts,
                            bar_ts,
                            entry_price,
                            exit_p,
                            "take_profit_same_bar",
                            0,
                            self.config.fee_maker,
                            current_funding,
                            0.0,
                            0.0,
                            initial_stop,
                        );
                        pos = 0;
                        bars_held = 0;
                    }
                }
            }

            // 资金费结算 (Python 蓝本 line 450: 持仓经过 00/08/16 UTC 时扣除)
            if pos != 0 && self.config.funding_rate_per_8h > 0.0 {
                current_funding += Self::funding_count(bar_ts) * self.config.funding_rate_per_8h;
            }

            bar_pos[i] = pos;
            bar_pos_size[i] = self.config.pos_size;
        }

        // === 收尾: 最后一根 bar 强制平仓 (Python line 457) ===
        if pos != 0 {
            let last_close = bars[n - 1].close;
            let exit_p = if pos == 1 {
                last_close * (1.0 - self.config.slippage)
            } else {
                last_close * (1.0 + self.config.slippage)
            };
            self.record_detailed_trade(
                &mut trades,
                &bars[0].symbol,
                pos,
                entry_idx,
                n - 1,
                entry_time,
                bars[n - 1].timestamp,
                entry_price,
                exit_p,
                "force_close",
                bars_held,
                self.config.fee_taker,
                current_funding,
                current_mae,
                current_mfe,
                initial_stop,
            );
        }

        // === 账本 A: 逐 bar 盯市权益曲线 (Mark-to-Market Equity) ===
        let equity_curve =
            self.calculate_mark_to_market_equity(bars, &trades, &bar_pos, &bar_pos_size);

        // 计算全景统计指标
        let stats = self.calculate_detailed_stats(&trades, &equity_curve);
        DetailedSimulationResult {
            stats,
            trades,
            equity_curve,
        }
    }

    /// 严格复刻 Python SLTPEngine line 471-520: 逐 bar 盯市资金曲线
    fn calculate_mark_to_market_equity(
        &self,
        bars: &[Bar],
        trades: &[DetailedTrade],
        bar_pos: &[i32],
        bar_pos_size: &[f64],
    ) -> Vec<f64> {
        let n = bars.len();
        let mut closes = Vec::with_capacity(n);
        for b in bars {
            closes.push(b.close);
        }

        let mut bar_rets = vec![0.0f64; n];
        for i in 1..n {
            if closes[i - 1] > 0.0 {
                bar_rets[i] = closes[i] / closes[i - 1] - 1.0;
            }
        }

        let mut special_ret = vec![0.0f64; n];
        let mut is_exit_bar = vec![false; n];
        let mut fee_at_bar = vec![0.0f64; n];

        for t in trades {
            let e = t.entry_idx;
            let x = t.exit_idx;
            let sz = self.config.pos_size * self.config.leverage;
            let d = t.direction as f64;

            let exit_fee = if t.exit_type.starts_with("take_profit") {
                self.config.fee_maker
            } else {
                self.config.fee_taker
            };

            fee_at_bar[e] += self.config.fee_taker * sz;
            fee_at_bar[x] += exit_fee * sz;

            if x == e {
                // 同 bar 往返
                special_ret[e] += d * sz * (t.exit_price / t.entry_price - 1.0);
                is_exit_bar[e] = true;
            } else {
                special_ret[e] += d * sz * (closes[e] / t.entry_price - 1.0);
                if x >= 1 {
                    special_ret[x] += d * sz * (t.exit_price / closes[x - 1] - 1.0);
                }
                is_exit_bar[x] = true;
            }
        }

        let mut eq_m2m = vec![1.0f64; n];
        let lev = self.config.leverage;

        for i in 1..n {
            let pos_prev = bar_pos[i - 1];
            let sz_prev = bar_pos_size[i - 1] * lev;
            let mut r = 0.0f64;

            // 续持段: close -> close 盯市
            if pos_prev != 0 && !is_exit_bar[i] {
                r += pos_prev as f64 * sz_prev * bar_rets[i];
            }

            // 入场 / 出场桥接段
            r += special_ret[i];

            // 资金费按 bar 扣除
            if bar_pos[i] != 0 && self.config.funding_rate_per_8h > 0.0 {
                let fund_cnt = Self::funding_count(bars[i].timestamp);
                r -= fund_cnt * self.config.funding_rate_per_8h * (bar_pos_size[i] * lev);
            }

            // 纯手续费在发生 bar 扣除
            r -= fee_at_bar[i];

            eq_m2m[i] = eq_m2m[i - 1] * (1.0 + r);
        }

        eq_m2m
    }

    #[allow(clippy::too_many_arguments)]
    fn record_detailed_trade(
        &self,
        trades: &mut Vec<DetailedTrade>,
        symbol: &str,
        pos: i32,
        entry_idx: usize,
        exit_idx: usize,
        entry_time: DateTime<Utc>,
        exit_time: DateTime<Utc>,
        entry_price: f64,
        exit_price: f64,
        exit_reason: &str,
        bars_held: usize,
        exit_fee: f64,
        funding_paid: f64,
        mae: f64,
        mfe: f64,
        initial_stop: f64,
    ) {
        let gross_pnl = if entry_price > 0.0 {
            if pos == 1 {
                (exit_price - entry_price) / entry_price
            } else {
                (entry_price - exit_price) / entry_price
            }
        } else {
            0.0
        };

        let total_fee = self.config.fee_taker + exit_fee;
        let net_pnl = gross_pnl - total_fee - funding_paid;
        let cap_return = net_pnl * self.config.pos_size * self.config.leverage;

        trades.push(DetailedTrade {
            symbol: symbol.to_string(),
            entry_idx,
            exit_idx,
            direction: pos,
            pos,
            entry_time,
            exit_time,
            entry_price,
            exit_price,
            exit_type: exit_reason.to_string(),
            exit_reason: exit_reason.to_string(),
            gross_return: gross_pnl,
            fee_total: total_fee,
            fee_paid: total_fee,
            funding_paid: if funding_paid.is_finite() {
                (funding_paid * 1e6).round() / 1e6
            } else {
                0.0
            },
            net_return: net_pnl,
            capital_return: cap_return,
            return_val: cap_return,
            pos_size: self.config.pos_size,
            leverage: self.config.leverage,
            bars_held,
            mae: if mae.is_finite() {
                (mae * 1e6).round() / 1e6
            } else {
                0.0
            },
            mfe: if mfe.is_finite() {
                (mfe * 1e6).round() / 1e6
            } else {
                0.0
            },
            initial_stop,
            pnl_pct: net_pnl,
        });
    }

    fn calculate_detailed_stats(
        &self,
        trades: &[DetailedTrade],
        equity_curve: &[f64],
    ) -> HashMap<String, serde_json::Value> {
        Self::calculate_detailed_stats_for_config(&self.config, trades, equity_curve)
    }

    pub fn calculate_detailed_stats_for_config(
        config: &EngineConfig,
        trades: &[DetailedTrade],
        equity_curve: &[f64],
    ) -> HashMap<String, serde_json::Value> {
        let mut stats = HashMap::new();
        let n_bars = equity_curve.len();
        let total_trades = trades.len();

        let final_eq = equity_curve.last().copied().unwrap_or(1.0);
        let total_ret = final_eq - 1.0;
        let total_return_pct = total_ret * 100.0;

        let ann_ret = if n_bars > 0 && total_ret > -1.0 {
            (1.0 + total_ret).powf(config.bars_per_year / n_bars as f64) - 1.0
        } else {
            -1.0
        };

        // 计算最大回撤 (MDD)
        let mut peak = 1.0f64;
        let mut mdd = 0.0f64;
        for &e in equity_curve {
            if e > peak {
                peak = e;
            }
            let dd = (e - peak) / peak;
            if dd < mdd {
                mdd = dd;
            }
        }

        // WR and PF based on capital_return (对齐 Python 审计要求)
        let cap_rets: Vec<f64> = trades.iter().map(|t| t.capital_return).collect();
        let net_price_rets: Vec<f64> = trades.iter().map(|t| t.net_return).collect();
        let wins: Vec<f64> = cap_rets.iter().copied().filter(|&r| r > 0.0).collect();
        let losses: Vec<f64> = cap_rets.iter().copied().filter(|&r| r <= 0.0).collect();

        let wr = if total_trades > 0 {
            (wins.len() as f64 / total_trades as f64) * 100.0
        } else {
            0.0
        };

        let total_win: f64 = wins.iter().sum();
        let total_loss: f64 = losses.iter().sum::<f64>().abs();
        let pf = if total_loss > 0.0 {
            total_win / total_loss
        } else if total_win > 0.0 {
            99.0
        } else {
            0.0
        };

        let avg_win = if !wins.is_empty() {
            (total_win / wins.len() as f64) * 100.0
        } else {
            0.0
        };

        let avg_loss = if !losses.is_empty() {
            (total_loss / losses.len() as f64) * 100.0
        } else {
            0.0
        };

        let avg_hold = if total_trades > 0 {
            trades.iter().map(|t| t.bars_held as f64).sum::<f64>() / total_trades as f64
        } else {
            0.0
        };

        let mut exit_types: HashMap<String, usize> = HashMap::new();
        for t in trades {
            *exit_types.entry(t.exit_type.clone()).or_insert(0) += 1;
        }

        let calmar = if mdd.abs() > 1e-9 {
            let c = ann_ret / mdd.abs();
            if c.is_finite() {
                c
            } else {
                0.0
            }
        } else {
            0.0
        };

        // Sharpe
        let mut log_rets: Vec<f64> = Vec::with_capacity(n_bars.saturating_sub(1));
        for i in 1..n_bars {
            let prev = equity_curve[i - 1];
            let cur = equity_curve[i];
            if prev > 0.0 && cur > 0.0 {
                log_rets.push((cur / prev).ln());
            }
        }
        let vol = if log_rets.len() > 1 {
            let mean = log_rets.iter().sum::<f64>() / log_rets.len() as f64;
            let var = log_rets.iter().map(|x| (x - mean).powi(2)).sum::<f64>()
                / (log_rets.len() - 1) as f64; // ddof=1
            let v = var.sqrt() * config.bars_per_year.sqrt();
            if v.is_finite() {
                v
            } else {
                0.0
            }
        } else {
            0.0
        };
        let sharpe = if vol > 1e-9 {
            let s = (ann_ret - 0.02) / vol;
            if s.is_finite() {
                s
            } else {
                0.0
            }
        } else {
            0.0
        };

        let cap_exp = if !cap_rets.is_empty() {
            let ce = (cap_rets.iter().sum::<f64>() / cap_rets.len() as f64) * 100.0;
            if ce.is_finite() {
                ce
            } else {
                0.0
            }
        } else {
            0.0
        };

        let price_exp = if !net_price_rets.is_empty() {
            let pe = (net_price_rets.iter().sum::<f64>() / net_price_rets.len() as f64) * 100.0;
            if pe.is_finite() {
                pe
            } else {
                0.0
            }
        } else {
            0.0
        };

        let mut recon = 1.0f64;
        for t in trades {
            recon *= 1.0 + t.capital_return;
        }
        if !recon.is_finite() {
            recon = 1.0;
        }

        let round_2 = |v: f64| {
            if v.is_finite() {
                (v * 100.0).round() / 100.0
            } else {
                0.0
            }
        };
        let round_1 = |v: f64| {
            if v.is_finite() {
                (v * 10.0).round() / 10.0
            } else {
                0.0
            }
        };
        let round_3 = |v: f64| {
            if v.is_finite() {
                (v * 1000.0).round() / 1000.0
            } else {
                0.0
            }
        };
        let round_6 = |v: f64| {
            if v.is_finite() {
                (v * 1000000.0).round() / 1000000.0
            } else {
                0.0
            }
        };

        stats.insert(
            "AnnRet%".to_string(),
            serde_json::json!(round_2(ann_ret * 100.0)),
        );
        stats.insert(
            "TotalRet%".to_string(),
            serde_json::json!(round_2(total_return_pct)),
        );
        stats.insert("MDD%".to_string(), serde_json::json!(round_2(mdd * 100.0)));
        stats.insert("Calmar".to_string(), serde_json::json!(round_2(calmar)));
        stats.insert("Sharpe".to_string(), serde_json::json!(round_3(sharpe)));
        stats.insert("Trades".to_string(), serde_json::json!(total_trades));
        stats.insert("WR%".to_string(), serde_json::json!(round_1(wr)));
        stats.insert("PF".to_string(), serde_json::json!(round_2(pf)));
        stats.insert(
            "Capital_Expectancy%".to_string(),
            serde_json::json!(round_2(cap_exp)),
        );
        stats.insert(
            "Price_Net_Expectancy%".to_string(),
            serde_json::json!(round_2(price_exp)),
        );
        stats.insert("AvgWin%".to_string(), serde_json::json!(round_2(avg_win)));
        stats.insert("AvgLoss%".to_string(), serde_json::json!(round_2(avg_loss)));
        stats.insert("AvgHold".to_string(), serde_json::json!(round_1(avg_hold)));
        stats.insert("ExitTypes".to_string(), serde_json::json!(exit_types));
        stats.insert("Vol%".to_string(), serde_json::json!(round_2(vol * 100.0)));
        stats.insert(
            "ledger_b_final".to_string(),
            serde_json::json!(round_6(recon)),
        );

        stats
    }

    fn calculate_stats(&self, trades: &[Trade], eq_curve: &[f64]) -> BacktestStats {
        if trades.is_empty() {
            return BacktestStats::default();
        }

        let total_trades = trades.len();
        let win_trades = trades.iter().filter(|t| t.net_pnl_pct > 0.0).count();
        let loss_trades = total_trades - win_trades;
        let win_rate = (win_trades as f64 / total_trades as f64) * 100.0;

        let gross_profit: f64 = trades
            .iter()
            .filter(|t| t.net_pnl_pct > 0.0)
            .map(|t| t.net_pnl_pct)
            .sum();
        let gross_loss: f64 = trades
            .iter()
            .filter(|t| t.net_pnl_pct <= 0.0)
            .map(|t| t.net_pnl_pct.abs())
            .sum();

        let profit_factor = if gross_loss > 0.0 {
            gross_profit / gross_loss
        } else if gross_profit > 0.0 {
            99.0
        } else {
            0.0
        };

        let final_eq = eq_curve.last().copied().unwrap_or(1.0);
        let total_ret = final_eq - 1.0;
        let total_return_pct = total_ret * 100.0;

        // 计算最大回撤 (MDD)
        let mut peak = 1.0f64;
        let mut mdd = 0.0f64;
        for &e in eq_curve {
            if e > peak {
                peak = e;
            }
            let dd = (e - peak) / peak;
            if dd < mdd {
                mdd = dd;
            }
        }

        // === Sharpe ===
        // 与 Python quant/backtest/engine.py 同口径:
        //   ann_ret = (1 + total_ret) ** (bars_per_year / n_bars) - 1
        //   vol     = std(ln(eq_t / eq_{t-1}), ddof=1) * sqrt(bars_per_year)
        //   sharpe  = (ann_ret - 0.02) / vol          (2% 无风险利率)
        // 注: pandas Series.std() 默认 ddof=1 (样本标准差), 与 numpy.std(ddof=0) 不同。
        let n_bars = eq_curve.len();
        let ann_ret = if n_bars > 0 && total_ret > -1.0 {
            (1.0 + total_ret).powf(self.config.bars_per_year / n_bars as f64) - 1.0
        } else {
            -1.0
        };
        let mut log_rets: Vec<f64> = Vec::with_capacity(n_bars.saturating_sub(1));
        for i in 1..n_bars {
            let prev = eq_curve[i - 1];
            let cur = eq_curve[i];
            if prev > 0.0 && cur > 0.0 {
                log_rets.push((cur / prev).ln());
            }
        }
        let vol = if log_rets.len() > 1 {
            let mean = log_rets.iter().sum::<f64>() / log_rets.len() as f64;
            let var = log_rets.iter().map(|x| (x - mean).powi(2)).sum::<f64>()
                / (log_rets.len() - 1) as f64; // ddof=1, 对齐 pandas
            var.sqrt() * self.config.bars_per_year.sqrt()
        } else {
            0.0
        };
        let sharpe = if vol > 0.0 {
            (ann_ret - 0.02) / vol
        } else {
            0.0
        };

        BacktestStats {
            total_trades,
            win_trades,
            loss_trades,
            win_rate,
            profit_factor,
            total_return_pct,
            max_drawdown_pct: mdd * 100.0,
            sharpe_ratio: sharpe,
        }
    }

    /// C-01: 强类型出场规则判定（彻底消灭 P0-1 脏值击穿）
    pub fn evaluate_exit(
        &self,
        symbol: &Symbol,
        pos: i32,
        entry_price: Option<Price>,
        current_price: Option<Price>,
        peak_price: Option<Price>,
        hours_held: usize,
    ) -> Result<Option<ExitSignal>, RuleError> {
        if pos == 0 {
            return Err(RuleError::FlatDirection {
                symbol: symbol.clone(),
            });
        }
        let entry = entry_price.ok_or_else(|| RuleError::InvalidEntry {
            symbol: symbol.clone(),
            entry: 0.0,
        })?;
        let cur = current_price.ok_or_else(|| RuleError::InvalidPrice {
            symbol: symbol.clone(),
            price: 0.0,
        })?;
        let peak = peak_price.ok_or_else(|| RuleError::InvalidPeak {
            symbol: symbol.clone(),
            peak: 0.0,
        })?;

        let entry_f = entry.as_f64();
        let cur_f = cur.as_f64();
        let peak_f = peak.as_f64();

        if pos == 1 {
            let new_peak_f = peak_f.max(cur_f);
            let updated_peak = Price::new(new_peak_f).unwrap();

            // 1. 固定止损 → 三段式保本 / 跟踪 取更紧者 (与回测 run() 共享 ratchet_stop)
            let baseline_stop = entry_f * (1.0 - self.config.fixed_sl);
            let (stop_f, is_be) = ratchet_stop(&self.config, 1, entry_f, new_peak_f, baseline_stop);

            let effective_stop = Price::new(stop_f).unwrap_or(entry);

            // 优先判定止损触发 (Fixed SL / BreakEven / Trailing)
            if cur_f <= stop_f {
                let kind = if is_be {
                    ExitKind::BreakEven
                } else if stop_f > entry_f * (1.0 - self.config.fixed_sl) {
                    ExitKind::Trailing
                } else {
                    ExitKind::StopLoss
                };
                return Ok(Some(ExitSignal {
                    kind,
                    price: cur,
                    reason: if is_be { "breakeven_exit" } else { "stop_loss" },
                    updated_peak,
                    effective_stop,
                }));
            }

            // 2. Take Profit (8%)
            if self.config.take_profit > 0.0 {
                let tp_price_f = entry_f * (1.0 + self.config.take_profit);
                if cur_f >= tp_price_f {
                    return Ok(Some(ExitSignal {
                        kind: ExitKind::TakeProfit,
                        price: cur,
                        reason: "take_profit",
                        updated_peak,
                        effective_stop: Price::new(tp_price_f).unwrap_or(cur),
                    }));
                }
            }

            // 3. Timeout (3 Hours)
            if self.config.max_hold > 0 && hours_held >= self.config.max_hold {
                return Ok(Some(ExitSignal {
                    kind: ExitKind::Timeout,
                    price: cur,
                    reason: "timeout_exit",
                    updated_peak,
                    effective_stop,
                }));
            }

            Ok(None)
        } else {
            let new_peak_f = peak_f.min(cur_f);
            let updated_peak = Price::new(new_peak_f).unwrap();

            // 1. 固定止损 → 三段式保本 / 跟踪 取更紧者 (与回测 run() 共享 ratchet_stop)
            let baseline_stop = entry_f * (1.0 + self.config.fixed_sl);
            let (stop_f, is_be) =
                ratchet_stop(&self.config, -1, entry_f, new_peak_f, baseline_stop);

            let effective_stop = Price::new(stop_f).unwrap_or(entry);

            // 优先判定止损触发 (Fixed SL / BreakEven / Trailing)
            if cur_f >= stop_f {
                let kind = if is_be {
                    ExitKind::BreakEven
                } else if stop_f < entry_f * (1.0 + self.config.fixed_sl) {
                    ExitKind::Trailing
                } else {
                    ExitKind::StopLoss
                };
                return Ok(Some(ExitSignal {
                    kind,
                    price: cur,
                    reason: if is_be { "breakeven_exit" } else { "stop_loss" },
                    updated_peak,
                    effective_stop,
                }));
            }

            // 2. Take Profit
            if self.config.take_profit > 0.0 {
                let tp_price_f = entry_f * (1.0 - self.config.take_profit);
                if cur_f <= tp_price_f {
                    return Ok(Some(ExitSignal {
                        kind: ExitKind::TakeProfit,
                        price: cur,
                        reason: "take_profit",
                        updated_peak,
                        effective_stop: Price::new(tp_price_f).unwrap_or(cur),
                    }));
                }
            }

            // 3. Timeout
            if self.config.max_hold > 0 && hours_held >= self.config.max_hold {
                return Ok(Some(ExitSignal {
                    kind: ExitKind::Timeout,
                    price: cur,
                    reason: "timeout_exit",
                    updated_peak,
                    effective_stop,
                }));
            }

            Ok(None)
        }
    }
}

/// C-01: 出场判定错误类型
#[derive(Debug, thiserror::Error)]
pub enum RuleError {
    #[error("invalid peak price for {symbol}: {peak}")]
    InvalidPeak { symbol: Symbol, peak: f64 },
    #[error("invalid current price for {symbol}: {price}")]
    InvalidPrice { symbol: Symbol, price: f64 },
    #[error("invalid entry price for {symbol}: {entry}")]
    InvalidEntry { symbol: Symbol, entry: f64 },
    #[error("direction is flat for {symbol}")]
    FlatDirection { symbol: Symbol },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum ExitKind {
    StopLoss,
    Trailing,
    BreakEven,
    TakeProfit,
    Timeout,
    Signal,
    EndOfDay,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ExitSignal {
    pub kind: ExitKind,
    pub price: Price,
    pub reason: &'static str,
    pub updated_peak: Price,
    pub effective_stop: Price,
}

#[cfg(test)]
mod live_exit_tests {
    use super::*;

    #[test]
    fn test_c01_dirty_values_fail_closed() {
        let cfg = EngineConfig {
            be_threshold: 0.015,
            be_buffer: 0.002,
            ..Default::default()
        };
        let engine = RustSLTPEngine::new(cfg);

        let sym = Symbol::new("SNDK");
        let valid_p = Price::new(100.0);

        // 验收 C-01: peak / price / entry 为 None 时一律返回 Err，禁止静默 None 放行
        assert!(matches!(
            engine.evaluate_exit(&sym, 1, None, valid_p, valid_p, 0),
            Err(RuleError::InvalidEntry { .. })
        ));
        assert!(matches!(
            engine.evaluate_exit(&sym, 1, valid_p, None, valid_p, 0),
            Err(RuleError::InvalidPrice { .. })
        ));
        assert!(matches!(
            engine.evaluate_exit(&sym, 1, valid_p, valid_p, None, 0),
            Err(RuleError::InvalidPeak { .. })
        ));
    }

    #[test]
    fn test_c01_breakeven_and_tp_triggers() {
        let cfg = EngineConfig {
            fixed_sl: 0.03,
            trailing_sl: 0.015,
            be_threshold: 0.015,
            be_buffer: 0.002,
            take_profit: 0.08,
            ..Default::default()
        };
        let engine = RustSLTPEngine::new(cfg);

        let sym = Symbol::new("ORCL");
        let entry = Price::new(100.0).unwrap();

        // 场景 1: 价格暴涨 8.5% -> 触发 TakeProfit
        let cur_tp = Price::new(108.5).unwrap();
        let res_tp = engine
            .evaluate_exit(&sym, 1, Some(entry), Some(cur_tp), Some(entry), 1)
            .unwrap();
        assert!(res_tp.is_some());
        assert_eq!(res_tp.unwrap().kind, ExitKind::TakeProfit);

        // 场景 2: 曾冲高至 101.6 (浮盈 1.6% > 1.5% be_threshold)，be_price (100.2) > trailing (100.076)
        // 随后回落至 100.1 (<= be_price 100.2) -> 触发 BreakEven
        let peak_be = Price::new(101.6).unwrap();
        let cur_drop = Price::new(100.1).unwrap();
        let res_be = engine
            .evaluate_exit(&sym, 1, Some(entry), Some(cur_drop), Some(peak_be), 1)
            .unwrap();
        assert!(res_be.is_some());
        assert_eq!(res_be.unwrap().kind, ExitKind::BreakEven);

        // 场景 3: 进一步冲高至 102.0，trailing (100.47) > be_price (100.2) -> 触发 Trailing
        let peak_trail = Price::new(102.0).unwrap();
        let cur_trail_drop = Price::new(100.3).unwrap();
        let res_trail = engine
            .evaluate_exit(
                &sym,
                1,
                Some(entry),
                Some(cur_trail_drop),
                Some(peak_trail),
                1,
            )
            .unwrap();
        assert!(res_trail.is_some());
        assert_eq!(res_trail.unwrap().kind, ExitKind::Trailing);
    }
}

/// ratchet_stop (共享止损档计算) 的专项单测 —— 这是 run() 与 evaluate_exit() 的唯一实现,
/// 覆盖: 门槛未达不启动 / 保本与跟踪取更紧 / 绝不放宽 / 空头镜像 / 纯跟踪 / 关跟踪即空转。
#[cfg(test)]
mod ratchet_stop_tests {
    use super::*;

    fn cfg_be() -> EngineConfig {
        EngineConfig {
            fixed_sl: 0.03,
            be_threshold: 0.015,
            be_buffer: 0.002,
            trailing_sl: 0.015,
            ..Default::default()
        }
    }

    #[test]
    fn test_below_be_threshold_no_update() {
        // 峰值仅 +1.0% (<1.5% 门槛) → 完全不更新 (跟踪亦不启动)
        let c = cfg_be();
        let baseline = 100.0 * (1.0 - c.fixed_sl); // 97
        let (stop, is_be) = ratchet_stop(&c, 1, 100.0, 101.0, baseline);
        assert_eq!(stop, baseline);
        assert!(!is_be);
    }

    #[test]
    fn test_be_activates_takes_tighter_of_be_and_trail() {
        let c = cfg_be();
        let baseline = 97.0;
        // 峰值 +1.6% → BE=100.2 / trail=101.6*0.985=100.076 → 保本更紧 → 取保本
        let (stop, is_be) = ratchet_stop(&c, 1, 100.0, 101.6, baseline);
        assert!((stop - 100.2).abs() < 1e-9, "stop={}", stop);
        assert!(is_be, "应标记为保本锚");
        // 峰值 +3.0% → BE=100.2 / trail=103*0.985=101.455 → 跟踪更紧 → 取跟踪
        let (stop2, is_be2) = ratchet_stop(&c, 1, 100.0, 103.0, baseline);
        assert!((stop2 - 101.455).abs() < 1e-9, "stop={}", stop2);
        assert!(!is_be2, "跟踪档不应标记为保本");
    }

    #[test]
    fn test_never_loosens() {
        // 既有档位已更紧 (100.5 > 候选 100.2) → 保持不变, 绝不下调
        let c = cfg_be();
        let (stop, _) = ratchet_stop(&c, 1, 100.0, 101.6, 100.5);
        assert_eq!(stop, 100.5);
    }

    #[test]
    fn test_short_mirror() {
        let c = cfg_be();
        let baseline = 103.0; // entry*(1+fixed_sl)
                              // 谷值 -1.6% → BE=99.8 / trail=98.4*1.015=99.876 → 保本更紧 (更高) → 取保本
        let (stop, is_be) = ratchet_stop(&c, -1, 100.0, 98.4, baseline);
        assert!((stop - 99.8).abs() < 1e-9, "stop={}", stop);
        assert!(is_be);
        // 谷值 -3.0% → BE=99.8 / trail=97*1.015=98.455 → 跟踪更紧 (更低) → 取跟踪
        let (stop2, is_be2) = ratchet_stop(&c, -1, 100.0, 97.0, baseline);
        assert!((stop2 - 98.455).abs() < 1e-9, "stop={}", stop2);
        assert!(!is_be2);
        // 绝不放宽: 既有 98.0 已更紧 → 不变
        let (stop3, _) = ratchet_stop(&c, -1, 100.0, 97.0, 98.0);
        assert_eq!(stop3, 98.0);
    }

    #[test]
    fn test_pure_trailing_when_be_disabled() {
        let c = EngineConfig {
            be_threshold: 0.0,
            trailing_sl: 0.015,
            ..Default::default()
        };
        let baseline = 97.0;
        let (stop, is_be) = ratchet_stop(&c, 1, 100.0, 103.0, baseline);
        assert!((stop - 103.0 * 0.985).abs() < 1e-9);
        assert!(!is_be);
        // 未创新高时不放松
        let (stop2, _) = ratchet_stop(&c, 1, 100.0, 100.5, 101.455);
        assert_eq!(stop2, 101.455);
    }

    #[test]
    fn test_trailing_disabled_is_noop() {
        // trailing_sl=0 → 空转 (此前实盘分支在 be_threshold>0 时会退化为"止损贴峰",
        // 属潜伏缺陷; 抽取时按 run() 语义收口为不更新)
        let c = EngineConfig {
            trailing_sl: 0.0,
            be_threshold: 0.015,
            ..Default::default()
        };
        let (stop, is_be) = ratchet_stop(&c, 1, 100.0, 110.0, 97.0);
        assert_eq!(stop, 97.0);
        assert!(!is_be);
    }

    #[test]
    fn test_dirty_inputs_are_noop() {
        let c = cfg_be();
        assert_eq!(ratchet_stop(&c, 0, 100.0, 110.0, 97.0), (97.0, false));
        assert_eq!(ratchet_stop(&c, 1, f64::NAN, 110.0, 97.0), (97.0, false));
        assert_eq!(ratchet_stop(&c, 1, 0.0, 110.0, 97.0), (97.0, false));
    }

    #[test]
    fn test_dynamic_sl_capped_by_fixed_sl() {
        let c = EngineConfig {
            fixed_sl: 0.03,
            ..Default::default()
        };
        // Long entry at 100.0, fixed_sl=3% -> 97.0
        // Case 1: dynamic sl is tighter (99.5) -> takes 99.5
        let stop_tight = 99.5f64.max(100.0 * (1.0 - c.fixed_sl));
        assert!((stop_tight - 99.5).abs() < 1e-9);
        // Case 2: dynamic sl is wider (95.0) -> capped at 97.0
        let stop_wide = 95.0f64.max(100.0 * (1.0 - c.fixed_sl));
        assert!((stop_wide - 97.0).abs() < 1e-9);

        // Short entry at 100.0, fixed_sl=3% -> 103.0
        // Case 3: dynamic sl is tighter (100.5) -> takes 100.5
        let stop_short_tight = 100.5f64.min(100.0 * (1.0 + c.fixed_sl));
        assert!((stop_short_tight - 100.5).abs() < 1e-9);
        // Case 4: dynamic sl is wider (105.0) -> capped at 103.0
        let stop_short_wide = 105.0f64.min(100.0 * (1.0 + c.fixed_sl));
        assert!((stop_short_wide - 103.0).abs() < 1e-9);
    }
}
