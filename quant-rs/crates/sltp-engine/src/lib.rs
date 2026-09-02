use chrono::{DateTime, Utc};
use quant_core::{BacktestStats, Bar, Trade};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EngineConfig {
    pub fixed_sl: f64,
    pub trailing_sl: f64,
    pub take_profit: f64,
    pub pos_size: f64,
    pub leverage: f64,
    pub fee_taker: f64,
    pub fee_maker: f64,
    pub slippage: f64,
    pub stop_slippage_mult: f64,
    pub max_hold: usize,
    pub reentry_block: bool,
}

impl Default for EngineConfig {
    fn default() -> Self {
        Self {
            fixed_sl: 0.03,
            trailing_sl: 0.015,
            take_profit: 0.15,
            pos_size: 0.20,
            leverage: 2.0,
            fee_taker: 0.0005,
            fee_maker: 0.0002,
            slippage: 0.0001,
            stop_slippage_mult: 3.0,
            max_hold: 3,
            reentry_block: true,
        }
    }
}

pub struct RustSLTPEngine {
    pub config: EngineConfig,
}

impl RustSLTPEngine {
    pub fn new(config: EngineConfig) -> Self {
        Self { config }
    }

    /// 运行严格物理撮合回测
    /// bars: 历史 K 线
    /// signals: 信号列表 (0, 1, -1)，在 bar i 产生的信号于 bar i+1 开盘执行 (零前视)
    /// sl_prices: 对应的策略动态结构止损价
    pub fn run(
        &self,
        bars: &[Bar],
        signals: &[i32],
        sl_prices: &[Option<f64>],
    ) -> (BacktestStats, Vec<Trade>, Vec<f64>) {
        let n = bars.len();
        if n < 2 {
            return (BacktestStats::default(), Vec::new(), vec![1.0; n]);
        }

        let mut trades = Vec::new();
        let mut equity_curve = vec![1.0; n];

        let mut pos = 0; // 当前持仓方向 (1, -1, 0)
        let mut entry_idx = 0;
        let mut entry_price = 0.0;
        let mut entry_time = Utc::now();
        let mut stop_price = 0.0;
        let mut peak_price = 0.0;
        let mut initial_stop = 0.0;
        let mut bars_held = 0;

        let stop_slip = self.config.slippage * self.config.stop_slippage_mult;

        for i in 1..n {
            let o = bars[i].open;
            let h = bars[i].high;
            let l = bars[i].low;
            let c = bars[i].close;
            let bar_ts = bars[i].timestamp;

            // 防前视时序: bar i 开盘执行的信号来自 signal[i - 1]
            let new_sig = signals[i - 1];
            let mut action_taken = false;

            // === Phase A: 持仓管理与出场 ===
            if pos != 0 {
                bars_held += 1;

                // 1. 更新移动止损
                if self.config.trailing_sl > 0.0 {
                    if pos == 1 && h > peak_price {
                        peak_price = h;
                        let new_trailing_stop = peak_price * (1.0 - self.config.trailing_sl);
                        if new_trailing_stop > stop_price {
                            stop_price = new_trailing_stop;
                        }
                    } else if pos == -1 && l < peak_price {
                        peak_price = l;
                        let new_trailing_stop = peak_price * (1.0 + self.config.trailing_sl);
                        if new_trailing_stop < stop_price {
                            stop_price = new_trailing_stop;
                        }
                    }
                }

                // 2. 检查反向信号强平 (Signal Flip)
                if new_sig != 0 && new_sig != pos && !action_taken {
                    let exit_p = if pos == 1 {
                        o * (1.0 - self.config.slippage)
                    } else {
                        o * (1.0 + self.config.slippage)
                    };
                    self.record_trade(
                        &mut trades,
                        &bars[0].symbol,
                        pos,
                        entry_idx,
                        i,
                        entry_time,
                        bar_ts,
                        entry_price,
                        exit_p,
                        "signal_flip",
                        bars_held,
                        self.config.fee_taker,
                    );
                    pos = 0;
                    bars_held = 0;
                    action_taken = true;
                }

                // 3. 检查止损 (SL-first 优先级)
                if pos != 0 && !action_taken {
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
                        self.record_trade(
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
                        self.record_trade(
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
                        );
                        pos = 0;
                        bars_held = 0;
                        action_taken = true;
                    }
                }

                // 4. 检查止盈 (Take Profit)
                if pos != 0 && !action_taken && self.config.take_profit > 0.0 {
                    let tp_price = if pos == 1 {
                        entry_price * (1.0 + self.config.take_profit)
                    } else {
                        entry_price * (1.0 - self.config.take_profit)
                    };

                    if pos == 1 && h >= tp_price {
                        let exit_p = if o >= tp_price { o } else { tp_price } * (1.0 - self.config.slippage);
                        self.record_trade(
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
                        );
                        pos = 0;
                        bars_held = 0;
                        action_taken = true;
                    } else if pos == -1 && l <= tp_price {
                        let exit_p = if o <= tp_price { o } else { tp_price } * (1.0 + self.config.slippage);
                        self.record_trade(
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
                        );
                        pos = 0;
                        bars_held = 0;
                        action_taken = true;
                    }
                }

                // 5. 检查超时平仓 (Timeout)
                if pos != 0 && !action_taken && self.config.max_hold > 0 && bars_held >= self.config.max_hold {
                    let exit_p = if pos == 1 {
                        o * (1.0 - self.config.slippage)
                    } else {
                        o * (1.0 + self.config.slippage)
                    };
                    self.record_trade(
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
                    );
                    pos = 0;
                    bars_held = 0;
                    action_taken = true;
                }
            }

            // === Phase B: 开仓入场 ===
            if pos == 0 && new_sig != 0 && !action_taken {
                // reentry_block: 阻断同向信号中段延续
                if self.config.reentry_block && i >= 2 && new_sig == signals[i - 2] {
                    continue;
                }

                let sig_bar = i - 1;
                // 校验动态止损有效性
                if let Some(pre_sl) = sl_prices[sig_bar] {
                    if (new_sig == 1 && o <= pre_sl) || (new_sig == -1 && o >= pre_sl) {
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

                // 计算止损价
                stop_price = if let Some(sl) = sl_prices[sig_bar] {
                    sl
                } else {
                    entry_price * (1.0 - self.config.fixed_sl * pos as f64)
                };

                peak_price = entry_price;
                initial_stop = stop_price;
            }
        }

        // 计算总净值曲线 (复利拼接)
        let mut eq = 1.0;
        let mut peak_eq = 1.0;
        let mut mdd = 0.0;

        for t in &trades {
            let cap_ret = t.net_pnl_pct * self.config.pos_size * self.config.leverage;
            eq *= 1.0 + cap_ret;
            if eq > peak_eq {
                peak_eq = eq;
            }
            let dd = (eq - peak_eq) / peak_eq;
            if dd < mdd {
                mdd = dd;
            }
        }

        let stats = self.calculate_stats(&trades, eq, mdd);
        (stats, trades, equity_curve)
    }

    fn record_trade(
        &self,
        trades: &mut Vec<Trade>,
        symbol: &str,
        pos: i32,
        _entry_idx: usize,
        _exit_idx: usize,
        entry_time: DateTime<Utc>,
        exit_time: DateTime<Utc>,
        entry_price: f64,
        exit_price: f64,
        exit_reason: &str,
        bars_held: usize,
        exit_fee: f64,
    ) {
        let gross_pnl = if pos == 1 {
            (exit_price - entry_price) / entry_price
        } else {
            (entry_price - exit_price) / entry_price
        };

        let total_fee = self.config.fee_taker + exit_fee;
        let net_pnl = gross_pnl - total_fee;

        trades.push(Trade {
            symbol: symbol.to_string(),
            direction: pos,
            entry_time,
            exit_time,
            entry_price,
            exit_price,
            gross_pnl_pct: gross_pnl,
            net_pnl_pct: net_pnl,
            exit_reason: exit_reason.to_string(),
            bars_held,
            fee_paid: total_fee,
        });
    }

    fn calculate_stats(&self, trades: &[Trade], final_eq: f64, mdd: f64) -> BacktestStats {
        if trades.is_empty() {
            return BacktestStats::default();
        }

        let total_trades = trades.len();
        let win_trades = trades.iter().filter(|t| t.net_pnl_pct > 0.0).count();
        let loss_trades = total_trades - win_trades;
        let win_rate = (win_trades as f64 / total_trades as f64) * 100.0;

        let gross_profit: f64 = trades.iter().filter(|t| t.net_pnl_pct > 0.0).map(|t| t.net_pnl_pct).sum();
        let gross_loss: f64 = trades.iter().filter(|t| t.net_pnl_pct <= 0.0).map(|t| t.net_pnl_pct.abs()).sum();

        let profit_factor = if gross_loss > 0.0 {
            gross_profit / gross_loss
        } else if gross_profit > 0.0 {
            99.0
        } else {
            0.0
        };

        let total_return_pct = (final_eq - 1.0) * 100.0;

        BacktestStats {
            total_trades,
            win_trades,
            loss_trades,
            win_rate,
            profit_factor,
            total_return_pct,
            max_drawdown_pct: mdd * 100.0,
            sharpe_ratio: 0.0, // 由外层结合年化收益计算
        }
    }
}
