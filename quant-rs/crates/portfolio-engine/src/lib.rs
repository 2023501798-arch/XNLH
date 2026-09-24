use chrono::{DateTime, Datelike, Duration, TimeZone, Utc};
use quant_core::Bar;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

pub mod rolling;
pub use rolling::*;

/// 标的交易过滤器规则 (精度与最小下单门禁)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SymbolRules {
    pub step_size: f64,
    pub min_qty: f64,
    pub min_cost: f64,
    pub price_precision: usize,
}

impl Default for SymbolRules {
    fn default() -> Self {
        Self {
            step_size: 0.001,
            min_qty: 0.001,
            min_cost: 5.0,
            price_precision: 4,
        }
    }
}

impl SymbolRules {
    /// 从 Hyperliquid szDecimals 构建规则
    pub fn from_hl_sz_decimals(sz_decimals: u32) -> Self {
        let step = 10f64.powi(-(sz_decimals as i32));
        let price_prec = (6i32 - sz_decimals as i32).max(0) as usize;
        Self {
            step_size: step,
            min_qty: step,
            min_cost: 10.0, // Hyperliquid 默认最小订单金额 $10
            price_precision: price_prec,
        }
    }

    /// 币安 TradFi / Equity 默认规则
    pub fn binance_tradifi() -> Self {
        Self {
            step_size: 0.01,
            min_qty: 0.01,
            min_cost: 5.0,
            price_precision: 2,
        }
    }
}

fn default_leverage() -> f64 {
    2.0
}

/// 组合回测配置 (完全对齐 quant/backtest/portfolio_engine.py)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PortfolioConfig {
    pub initial_capital: f64,
    pub weights: HashMap<String, f64>,
    /// 账户杠杆倍数 (实盘默认 2.0x, weight 语义为保证金预算占比)
    #[serde(default = "default_leverage")]
    pub leverage: f64,
    pub fixed_sl: f64,
    pub trailing_sl: f64,
    pub take_profit: f64,
    pub fee_taker: f64,
    pub fee_maker: f64,
    pub slippage: f64,
    pub stop_slippage_mult: f64,
    pub funding_rate_per_8h: f64,
    pub max_hold_hours: f64,
    pub bar_hours: f64,
    pub max_positions: usize,
    pub sweep_last_position: bool,
    pub sweep_reserve: f64,
    pub kill_switch_dd: f64,
    pub kill_switch_daily_loss: f64,
    pub kill_switch_cooldown_bars: usize,
    pub bars_per_year: f64,
    /// 日桶去重开关: 开启时每标的每个 UTC 日历日仅限开仓一笔 (与实盘 trading/engine.py 物理同源)
    #[serde(default)]
    pub daily_bucket: bool,
}

impl Default for PortfolioConfig {
    fn default() -> Self {
        Self {
            initial_capital: 500.0,
            weights: HashMap::new(),
            leverage: 2.0,
            fixed_sl: 0.05,
            trailing_sl: 0.04,
            take_profit: 0.05,
            fee_taker: 0.0005,
            fee_maker: 0.0002,
            slippage: 0.0005,
            stop_slippage_mult: 3.0,
            funding_rate_per_8h: 0.0001,
            max_hold_hours: 24.0,
            bar_hours: 6.0,
            max_positions: 3,
            sweep_last_position: true,
            sweep_reserve: 0.98,
            kill_switch_dd: 0.10,
            kill_switch_daily_loss: 0.05,
            kill_switch_cooldown_bars: 2,
            bars_per_year: 1460.0,
            daily_bucket: false,
        }
    }
}

/// 组合级逐笔交易记录
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PortfolioTrade {
    pub symbol: String,
    pub direction: i32,
    pub entry_idx: usize,
    pub exit_idx: usize,
    pub entry_price: f64,
    pub exit_price: f64,
    pub exit_type: String,
    pub bars_held: usize,
    pub gross_return: f64,
    pub fee_total: f64,
    pub funding_paid: f64,
    pub net_return: f64,
    pub capital_return: f64,
    pub r#return: f64,
    pub pos_size: f64,
    pub leverage: f64,
    pub mae: f64,
    pub mfe: f64,
    pub initial_stop: f64,
}

/// 活跃持仓状态
#[derive(Debug, Clone)]
struct ActivePosition {
    dir: i32,
    qty: f64,
    locked: f64,
    notional: f64,
    entry_fee: f64,
    entry_price: f64,
    entry_ts: DateTime<Utc>,
    entry_idx: usize,
    entry_equity: f64,
    stop: f64,
    initial_stop: f64,
    tp: Option<f64>,
    peak: f64,
    prev_h: f64,
    prev_l: f64,
    bars_held: usize,
    last_close: f64,
}

/// 风控熔断统计
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct KillSwitchInfo {
    pub triggers: usize,
    pub halted_bars: usize,
}

/// 组合绩效统计
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct PortfolioStats {
    pub ann_ret_pct: f64,
    pub total_ret_pct: f64,
    pub mdd_pct: f64,
    pub calmar: f64,
    pub sharpe: f64,
    pub trades: usize,
    pub wr_pct: f64,
    pub pf: f64,
    pub capital_expectancy_pct: f64,
    pub price_net_expectancy_pct: f64,
    pub avg_win_pct: f64,
    pub avg_loss_pct: f64,
    pub avg_hold: f64,
    pub exit_types: HashMap<String, usize>,
    pub vol_pct: f64,
}

/// 组合回测结果
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PortfolioResult {
    pub stats: PortfolioStats,
    pub trades: Vec<PortfolioTrade>,
    pub equity_ts: Vec<DateTime<Utc>>,
    pub equity: Vec<f64>,
    pub kill_switch: KillSwitchInfo,
}

/// 标的输入数据 (K 线时序 + 信号时序)
pub struct SymbolData<'a> {
    pub bars: &'a [Bar],
    pub signals: &'a [i32],
}

pub struct PortfolioBacktestEngine {
    pub config: PortfolioConfig,
    pub symbol_rules: HashMap<String, SymbolRules>,
}

impl PortfolioBacktestEngine {
    pub fn new(config: PortfolioConfig) -> Self {
        Self {
            config,
            symbol_rules: HashMap::new(),
        }
    }

    pub fn with_rules(mut self, rules: HashMap<String, SymbolRules>) -> Self {
        self.symbol_rules = rules;
        self
    }

    /// 统计 (t0, t1] 区间内的 8h 资金费结算点 (UTC 00:00, 08:00, 16:00) 个数
    pub fn funding_between(
        t0: DateTime<Utc>,
        t1: DateTime<Utc>,
        funding_rate_per_8h: f64,
    ) -> usize {
        if funding_rate_per_8h <= 0.0 || t0 >= t1 {
            return 0;
        }
        let mut count = 0;
        // t0.normalize() -> 当日 00:00:00 UTC
        let mut day = Utc
            .with_ymd_and_hms(t0.year(), t0.month(), t0.day(), 0, 0, 0)
            .unwrap();

        while day <= t1 {
            for hh in [0, 8, 16] {
                let cand = day + Duration::hours(hh);
                if cand > t0 && cand <= t1 {
                    count += 1;
                }
            }
            day += Duration::days(1);
        }
        count
    }

    /// 运行组合回测 (完全复刻 Python PortfolioBacktestEngine::run)
    pub fn run(
        &self,
        symbol_order: &[String],
        data: &HashMap<String, SymbolData>,
    ) -> PortfolioResult {
        let max_hold = (self.config.max_hold_hours / self.config.bar_hours).round() as usize;
        let max_hold = max_hold.max(1);
        let stop_slip = self.config.slippage * self.config.stop_slippage_mult;

        // 1. 建立各标的 ts -> row 索引
        let mut sym_rows: HashMap<String, HashMap<DateTime<Utc>, usize>> = HashMap::new();
        let mut timeline_set = std::collections::BTreeSet::new();

        for (sym, sdata) in data.iter() {
            let mut map = HashMap::with_capacity(sdata.bars.len());
            for (idx, b) in sdata.bars.iter().enumerate() {
                map.insert(b.timestamp, idx);
                timeline_set.insert(b.timestamp);
            }
            sym_rows.insert(sym.clone(), map);
        }

        let timeline: Vec<DateTime<Utc>> = timeline_set.into_iter().collect();
        let n = timeline.len();
        if n == 0 {
            return PortfolioResult {
                stats: PortfolioStats::default(),
                trades: Vec::new(),
                equity_ts: Vec::new(),
                equity: Vec::new(),
                kill_switch: KillSwitchInfo::default(),
            };
        }

        let mut cash = self.config.initial_capital;
        // 维持插入顺序的活跃仓位列表
        let mut positions: Vec<(String, ActivePosition)> = Vec::new();
        let mut trades: Vec<PortfolioTrade> = Vec::new();
        let mut equity_ts: Vec<DateTime<Utc>> = Vec::with_capacity(n);
        let mut equity_vals: Vec<f64> = Vec::with_capacity(n);

        let mut peak_equity = self.config.initial_capital;
        let mut day_start_equity = self.config.initial_capital;
        let mut current_day: Option<chrono::NaiveDate> = None;
        let mut halted_until_idx: i64 = -1;
        let mut ks_triggers: usize = 0;
        let mut ks_halted_bars: usize = 0;
        let mut last_entry_date: HashMap<String, chrono::NaiveDate> = HashMap::new();

        // 辅助闭包: 计算当前时刻已知权益 (开盘决策用: close[row - 1])
        let mark_equity_known =
            |pos_list: &[(String, ActivePosition)], cur_cash: f64, cur_ts: DateTime<Utc>| -> f64 {
                let mut eq = cur_cash;
                for (sym, p) in pos_list.iter() {
                    let row = sym_rows.get(sym).and_then(|m| m.get(&cur_ts).copied());
                    let px = match row {
                        Some(r) if r > 0 => data.get(sym).unwrap().bars[r - 1].close,
                        Some(0) => p.entry_price,
                        _ => p.last_close,
                    };
                    let upnl = if p.dir == 1 {
                        (px - p.entry_price) * p.qty
                    } else {
                        (p.entry_price - px) * p.qty
                    };
                    eq += p.locked + upnl;
                }
                eq
            };

        // 辅助闭包: 计算当前时刻收盘盯市权益 (收盘净值用: close[row])
        let mark_equity =
            |pos_list: &[(String, ActivePosition)], cur_cash: f64, cur_ts: DateTime<Utc>| -> f64 {
                let mut eq = cur_cash;
                for (sym, p) in pos_list.iter() {
                    let row = sym_rows.get(sym).and_then(|m| m.get(&cur_ts).copied());
                    let px = match row {
                        Some(r) => data.get(sym).unwrap().bars[r].close,
                        None => p.last_close,
                    };
                    let upnl = if p.dir == 1 {
                        (px - p.entry_price) * p.qty
                    } else {
                        (p.entry_price - px) * p.qty
                    };
                    eq += p.locked + upnl;
                }
                eq
            };

        // 主时序遍历
        for (idx, &ts) in timeline.iter().enumerate() {
            let ts_date = ts.date_naive();
            if current_day.is_none() || current_day != Some(ts_date) {
                current_day = Some(ts_date);
                day_start_equity = mark_equity_known(&positions, cash, ts);
            }

            let equity = mark_equity_known(&positions, cash, ts);

            // B6-2: Kill Switch (与实盘 DrawdownMonitor 一致)
            peak_equity = peak_equity.max(equity);
            let dd = if peak_equity > 0.0 {
                (peak_equity - equity) / peak_equity
            } else {
                0.0
            };
            let daily_pnl = if day_start_equity > 0.0 {
                equity / day_start_equity - 1.0
            } else {
                0.0
            };

            let mut was_halted = (idx as i64) <= halted_until_idx;
            if !was_halted
                && (dd > self.config.kill_switch_dd
                    || daily_pnl <= -self.config.kill_switch_daily_loss)
            {
                halted_until_idx = idx as i64 + self.config.kill_switch_cooldown_bars as i64;
                was_halted = true;
                ks_triggers += 1;
                // B6-FIX: 触发后重置 peak 为当前权益，避免无限循环锁死
                peak_equity = equity;
            }
            if was_halted {
                ks_halted_bars += 1;
            }

            // 持仓管理: trailing peak 更新 + 出场检查
            let mut remaining_positions = Vec::with_capacity(positions.len());

            for (sym, mut p) in positions.into_iter() {
                let sdata = match data.get(&sym) {
                    Some(d) => d,
                    None => {
                        remaining_positions.push((sym, p));
                        continue;
                    }
                };
                let row = match sym_rows.get(&sym).and_then(|m| m.get(&ts).copied()) {
                    Some(r) => r,
                    None => {
                        remaining_positions.push((sym, p));
                        continue;
                    }
                };

                let bar = &sdata.bars[row];
                let o = bar.open;
                let h = bar.high;
                let l = bar.low;
                let c = bar.close;

                let raw_sig = if row > 0 { sdata.signals[row - 1] } else { 0 };
                let sig = raw_sig;
                p.bars_held += 1;
                p.last_close = c;

                let mut exit_price = None;
                let mut exit_type = None;
                let mut fee_exit = self.config.fee_taker;

                // 1. 信号出场 / 反转 (优先级最高: 开盘时刻执行)
                if sig == 0 || sig == -p.dir {
                    exit_price = Some(if p.dir == 1 {
                        o * (1.0 - self.config.slippage)
                    } else {
                        o * (1.0 + self.config.slippage)
                    });
                    exit_type = Some(if sig == 0 {
                        "signal_exit".to_string()
                    } else {
                        "signal_reversal".to_string()
                    });
                } else {
                    // 2. 盘中追踪 trailing stop、止损、止盈、超时
                    if p.dir == 1 {
                        p.peak = p.peak.max(p.prev_h);
                        p.stop = p.stop.max(p.peak * (1.0 - self.config.trailing_sl));
                    } else {
                        p.peak = p.peak.min(p.prev_l);
                        p.stop = p.stop.min(p.peak * (1.0 + self.config.trailing_sl));
                    }
                    p.prev_h = h;
                    p.prev_l = l;

                    if p.dir == 1 && l <= p.stop {
                        exit_price = Some(if o < p.stop {
                            o * (1.0 - stop_slip)
                        } else {
                            p.stop * (1.0 - stop_slip)
                        });
                        exit_type = Some(if p.stop > p.initial_stop * 1.0001 {
                            "trailing_sl".to_string()
                        } else {
                            "fixed_sl".to_string()
                        });
                    } else if p.dir == -1 && h >= p.stop {
                        exit_price = Some(if o > p.stop {
                            o * (1.0 + stop_slip)
                        } else {
                            p.stop * (1.0 + stop_slip)
                        });
                        exit_type = Some(if p.stop < p.initial_stop * 0.9999 {
                            "trailing_sl".to_string()
                        } else {
                            "fixed_sl".to_string()
                        });
                    } else if p.dir == 1
                        && self.config.take_profit > 0.0
                        && h >= p.tp.unwrap_or(f64::MAX)
                    {
                        let tp = p.tp.unwrap();
                        exit_price =
                            Some((if o >= tp { o } else { tp }) * (1.0 - self.config.slippage));
                        exit_type = Some("take_profit".to_string());
                        fee_exit = self.config.fee_maker;
                    } else if p.dir == -1
                        && self.config.take_profit > 0.0
                        && l <= p.tp.unwrap_or(f64::MIN)
                    {
                        let tp = p.tp.unwrap();
                        exit_price =
                            Some((if o <= tp { o } else { tp }) * (1.0 + self.config.slippage));
                        exit_type = Some("take_profit".to_string());
                        fee_exit = self.config.fee_maker;
                    } else if p.bars_held >= max_hold {
                        exit_price = Some(if p.dir == 1 {
                            o * (1.0 - self.config.slippage)
                        } else {
                            o * (1.0 + self.config.slippage)
                        });
                        exit_type = Some("timeout".to_string());
                    }
                }

                if let (Some(ep), Some(et)) = (exit_price, exit_type) {
                    // 执行平仓
                    let upnl = if p.dir == 1 {
                        (ep - p.entry_price) * p.qty
                    } else {
                        (p.entry_price - ep) * p.qty
                    };
                    let exit_notional = p.qty * ep;
                    let fee_exit_val = exit_notional * fee_exit;
                    let fee_total = self.config.fee_taker + fee_exit;
                    let funding_count =
                        Self::funding_between(p.entry_ts, ts, self.config.funding_rate_per_8h);
                    let funding_fee =
                        p.notional * (funding_count as f64) * self.config.funding_rate_per_8h;
                    let net_pnl = upnl - p.entry_fee - fee_exit_val - funding_fee;
                    cash += p.locked + upnl - fee_exit_val - funding_fee;

                    let entry_eq = if p.entry_equity > 0.0 {
                        p.entry_equity
                    } else {
                        self.config.initial_capital
                    };
                    let cap_ret = if entry_eq > 0.0 {
                        net_pnl / entry_eq
                    } else {
                        0.0
                    };

                    trades.push(PortfolioTrade {
                        symbol: sym.clone(),
                        direction: p.dir,
                        entry_idx: p.entry_idx,
                        exit_idx: idx,
                        entry_price: p.entry_price,
                        exit_price: ep,
                        exit_type: et,
                        bars_held: p.bars_held,
                        gross_return: if p.notional > 0.0 {
                            upnl / p.notional
                        } else {
                            0.0
                        },
                        fee_total,
                        funding_paid: (funding_fee * 1e6).round() / 1e6,
                        net_return: if p.notional > 0.0 {
                            net_pnl / p.notional
                        } else {
                            0.0
                        },
                        capital_return: cap_ret,
                        r#return: cap_ret,
                        pos_size: if entry_eq > 0.0 {
                            p.notional / entry_eq
                        } else {
                            0.0
                        },
                        leverage: self.config.leverage,
                        mae: 0.0,
                        mfe: 0.0,
                        initial_stop: p.initial_stop,
                    });
                } else {
                    remaining_positions.push((sym, p));
                }
            }

            positions = remaining_positions;

            // 入场 (kill switch 期间禁止新开仓)
            if !was_halted {
                for sym in symbol_order.iter() {
                    let has_pos = positions.iter().any(|(s, _)| s == sym);
                    if has_pos || positions.len() >= self.config.max_positions {
                        continue;
                    }

                    // 日桶去重 (Daily Bucket Deduplication, 与实盘 trading/engine.py _is_dedup_blocked 物理同源)
                    if self.config.daily_bucket {
                        if let Some(&last_date) = last_entry_date.get(sym) {
                            if last_date == ts_date {
                                continue;
                            }
                        }
                    }

                    let sdata = match data.get(sym) {
                        Some(d) => d,
                        None => continue,
                    };
                    let row = match sym_rows.get(sym).and_then(|m| m.get(&ts).copied()) {
                        Some(r) => r,
                        None => continue,
                    };

                    let raw_sig = if row > 0 { sdata.signals[row - 1] } else { 0 };
                    let sig = raw_sig;
                    if sig == 0 {
                        continue;
                    }

                    let bar = &sdata.bars[row];
                    let o = bar.open;

                    let equity_now = mark_equity_known(&positions, cash, ts);
                    let weight = self.config.weights.get(sym).copied().unwrap_or(0.0);
                    let target_notional = equity_now * weight * self.config.leverage;
                    let free_margin = cash;
                    let max_notional =
                        free_margin * self.config.leverage * self.config.sweep_reserve;
                    let value = target_notional.min(max_notional);
                    if value <= 0.0 {
                        continue;
                    }

                    let entry_price = if sig == 1 {
                        o * (1.0 + self.config.slippage)
                    } else {
                        o * (1.0 - self.config.slippage)
                    };

                    let rules = self.symbol_rules.get(sym).cloned().unwrap_or_default();
                    let raw_qty = (value / entry_price / rules.step_size).floor() * rules.step_size;
                    let qty = (raw_qty * 1e8).round() / 1e8;

                    if qty < rules.min_qty || qty * entry_price < rules.min_cost {
                        continue;
                    }

                    let notional = qty * entry_price;
                    let margin = notional / self.config.leverage;
                    let entry_fee = notional * self.config.fee_taker;
                    if margin + entry_fee > cash {
                        continue;
                    }

                    cash -= margin + entry_fee;
                    let stop_price = entry_price * (1.0 - self.config.fixed_sl * sig as f64);
                    let tp = if self.config.take_profit > 0.0 {
                        Some(entry_price + self.config.take_profit * entry_price * sig as f64)
                    } else {
                        None
                    };

                    positions.push((
                        sym.clone(),
                        ActivePosition {
                            dir: sig,
                            qty,
                            locked: margin,
                            notional,
                            entry_fee,
                            entry_price,
                            entry_ts: ts,
                            entry_idx: idx,
                            entry_equity: equity_now,
                            stop: stop_price,
                            initial_stop: stop_price,
                            tp,
                            peak: entry_price,
                            prev_h: bar.high,
                            prev_l: bar.low,
                            bars_held: 0,
                            last_close: bar.close,
                        },
                    ));

                    if self.config.daily_bucket {
                        last_entry_date.insert(sym.clone(), ts_date);
                    }
                }
            }

            equity_ts.push(ts);
            equity_vals.push(mark_equity(&positions, cash, ts));
        }

        // 收尾: 强制平仓
        let last_ts = *timeline.last().unwrap();
        for (sym, p) in positions.into_iter() {
            let row = sym_rows.get(&sym).and_then(|m| m.get(&last_ts).copied());
            let last_close = match row {
                Some(r) => data.get(&sym).unwrap().bars[r].close,
                None => p.last_close,
            };
            let exit_price = if p.dir == 1 {
                last_close * (1.0 - self.config.slippage)
            } else {
                last_close * (1.0 + self.config.slippage)
            };

            let upnl = if p.dir == 1 {
                (exit_price - p.entry_price) * p.qty
            } else {
                (p.entry_price - exit_price) * p.qty
            };
            let exit_notional = p.qty * exit_price;
            let fee_exit_val = exit_notional * self.config.fee_taker;
            let fee_total = self.config.fee_taker * 2.0;
            let funding_count =
                Self::funding_between(p.entry_ts, last_ts, self.config.funding_rate_per_8h);
            let funding_fee = p.notional * (funding_count as f64) * self.config.funding_rate_per_8h;
            let net_pnl = upnl - p.entry_fee - fee_exit_val - funding_fee;
            cash += p.locked + upnl - fee_exit_val - funding_fee;
            let _ = cash;

            let entry_eq = if p.entry_equity > 0.0 {
                p.entry_equity
            } else {
                self.config.initial_capital
            };
            let cap_ret = if entry_eq > 0.0 {
                net_pnl / entry_eq
            } else {
                0.0
            };

            trades.push(PortfolioTrade {
                symbol: sym,
                direction: p.dir,
                entry_idx: p.entry_idx,
                exit_idx: n - 1,
                entry_price: p.entry_price,
                exit_price,
                exit_type: "force_close".to_string(),
                bars_held: p.bars_held,
                gross_return: if p.notional > 0.0 {
                    upnl / p.notional
                } else {
                    0.0
                },
                fee_total,
                funding_paid: (funding_fee * 1e6).round() / 1e6,
                net_return: if p.notional > 0.0 {
                    net_pnl / p.notional
                } else {
                    0.0
                },
                capital_return: cap_ret,
                r#return: cap_ret,
                pos_size: if entry_eq > 0.0 {
                    p.notional / entry_eq
                } else {
                    0.0
                },
                leverage: self.config.leverage,
                mae: 0.0,
                mfe: 0.0,
                initial_stop: p.initial_stop,
            });
        }

        // 计算绩效指标 (完全复刻 SLTPEngine::_calc_stats)
        let stats = self.calc_stats(&equity_vals, &trades);

        PortfolioResult {
            stats,
            trades,
            equity_ts,
            equity: equity_vals,
            kill_switch: KillSwitchInfo {
                triggers: ks_triggers,
                halted_bars: ks_halted_bars,
            },
        }
    }

    /// 绩效统计计算
    fn calc_stats(&self, equity: &[f64], trades: &[PortfolioTrade]) -> PortfolioStats {
        let n_bars = equity.len();
        if n_bars == 0 {
            return PortfolioStats::default();
        }

        let eq_norm: Vec<f64> = equity
            .iter()
            .map(|&e| e / self.config.initial_capital)
            .collect();
        let total_ret = eq_norm.last().copied().unwrap_or(1.0) - 1.0;
        let bars_per_year = self.config.bars_per_year;

        let ann_ret = if n_bars > 0 && total_ret > -1.0 {
            (1.0 + total_ret).powf(bars_per_year / n_bars as f64) - 1.0
        } else {
            -1.0
        };

        // 计算最大回撤 MDD
        let mut peak = eq_norm[0];
        let mut mdd = 0.0f64;
        for &e in eq_norm.iter() {
            peak = peak.max(e);
            let dd = if peak > 0.0 { (e - peak) / peak } else { 0.0 };
            mdd = mdd.min(dd);
        }

        let n_trades = trades.len();
        let cap_rets: Vec<f64> = trades.iter().map(|t| t.capital_return).collect();
        let net_price_rets: Vec<f64> = trades.iter().map(|t| t.net_return).collect();

        let wins: Vec<f64> = cap_rets.iter().copied().filter(|&r| r > 0.0).collect();
        let losses: Vec<f64> = cap_rets.iter().copied().filter(|&r| r <= 0.0).collect();

        let wr = if n_trades > 0 {
            wins.len() as f64 / n_trades as f64 * 100.0
        } else {
            0.0
        };

        let total_win: f64 = wins.iter().sum();
        let total_loss: f64 = losses.iter().sum();
        let pf = if total_loss.abs() > 1e-12 {
            (total_win / total_loss).abs()
        } else if total_win > 0.0 {
            f64::INFINITY
        } else {
            0.0
        };

        let avg_win = if !wins.is_empty() {
            total_win / wins.len() as f64 * 100.0
        } else {
            0.0
        };

        let avg_loss = if !losses.is_empty() {
            total_loss / losses.len() as f64 * 100.0
        } else {
            0.0
        };

        let avg_hold = if n_trades > 0 {
            trades.iter().map(|t| t.bars_held as f64).sum::<f64>() / n_trades as f64
        } else {
            0.0
        };

        let mut exit_types = HashMap::new();
        for t in trades.iter() {
            *exit_types.entry(t.exit_type.clone()).or_insert(0) += 1;
        }

        let calmar = if mdd.abs() > 1e-12 {
            ann_ret / mdd.abs()
        } else {
            f64::INFINITY
        };

        // 计算波动率与夏普比率 (ddof=1 样本标准差)
        let mut log_rets = Vec::with_capacity(n_bars.saturating_sub(1));
        for i in 1..n_bars {
            if eq_norm[i - 1] > 0.0 && eq_norm[i] > 0.0 {
                log_rets.push((eq_norm[i] / eq_norm[i - 1]).ln());
            }
        }

        let vol = if log_rets.len() > 1 {
            let mean = log_rets.iter().sum::<f64>() / log_rets.len() as f64;
            let var = log_rets.iter().map(|r| (r - mean).powi(2)).sum::<f64>()
                / (log_rets.len() - 1) as f64;
            var.sqrt() * bars_per_year.sqrt()
        } else {
            0.0
        };

        let sharpe = if vol > 0.0 {
            (ann_ret - 0.02) / vol
        } else {
            0.0
        };

        let cap_exp = if !cap_rets.is_empty() {
            cap_rets.iter().sum::<f64>() / cap_rets.len() as f64 * 100.0
        } else {
            0.0
        };

        let net_p_exp = if !net_price_rets.is_empty() {
            net_price_rets.iter().sum::<f64>() / net_price_rets.len() as f64 * 100.0
        } else {
            0.0
        };

        PortfolioStats {
            ann_ret_pct: (ann_ret * 10000.0).round() / 100.0,
            total_ret_pct: (total_ret * 10000.0).round() / 100.0,
            mdd_pct: (mdd * 10000.0).round() / 100.0,
            calmar: (calmar * 100.0).round() / 100.0,
            sharpe: (sharpe * 1000.0).round() / 1000.0,
            trades: n_trades,
            wr_pct: (wr * 10.0).round() / 10.0,
            pf: (pf * 100.0).round() / 100.0,
            capital_expectancy_pct: (cap_exp * 100.0).round() / 100.0,
            price_net_expectancy_pct: (net_p_exp * 100.0).round() / 100.0,
            avg_win_pct: (avg_win * 100.0).round() / 100.0,
            avg_loss_pct: (avg_loss * 100.0).round() / 100.0,
            avg_hold: (avg_hold * 10.0).round() / 10.0,
            exit_types,
            vol_pct: (vol * 10000.0).round() / 100.0,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn dummy_bar(symbol: &str, ts: DateTime<Utc>, o: f64, h: f64, l: f64, c: f64) -> Bar {
        Bar {
            symbol: symbol.to_string(),
            timestamp: ts,
            open: o,
            high: h,
            low: l,
            close: c,
            volume: 1000.0,
        }
    }

    #[test]
    fn test_funding_between() {
        let t0 = Utc.with_ymd_and_hms(2025, 1, 1, 0, 0, 0).unwrap();
        let t1 = Utc.with_ymd_and_hms(2025, 1, 1, 6, 0, 0).unwrap();
        assert_eq!(PortfolioBacktestEngine::funding_between(t0, t1, 0.0001), 0);

        let t2 = Utc.with_ymd_and_hms(2025, 1, 1, 12, 0, 0).unwrap();
        assert_eq!(PortfolioBacktestEngine::funding_between(t0, t2, 0.0001), 1); // 08:00

        let t3 = Utc.with_ymd_and_hms(2025, 1, 2, 0, 0, 0).unwrap();
        assert_eq!(PortfolioBacktestEngine::funding_between(t0, t3, 0.0001), 3);
        // 08:00, 16:00, 00:00
    }

    #[test]
    fn test_portfolio_smoke() {
        let base_ts = Utc.with_ymd_and_hms(2025, 1, 1, 0, 0, 0).unwrap();
        let n = 20;
        let mut bars1 = Vec::new();
        let mut bars2 = Vec::new();
        let mut sigs1 = vec![0i32; n];
        let mut sigs2 = vec![0i32; n];

        for i in 0..n {
            let ts = base_ts + Duration::hours(i as i64 * 6);
            bars1.push(dummy_bar("SYM1", ts, 100.0, 105.0, 98.0, 102.0));
            bars2.push(dummy_bar("SYM2", ts, 50.0, 52.0, 49.0, 51.0));
        }
        sigs1[0] = 1; // bar 1 执行买入
        sigs2[0] = 1; // bar 1 执行买入

        let mut data = HashMap::new();
        data.insert(
            "SYM1".to_string(),
            SymbolData {
                bars: &bars1,
                signals: &sigs1,
            },
        );
        data.insert(
            "SYM2".to_string(),
            SymbolData {
                bars: &bars2,
                signals: &sigs2,
            },
        );

        let mut weights = HashMap::new();
        weights.insert("SYM1".to_string(), 0.5);
        weights.insert("SYM2".to_string(), 0.5);

        let config = PortfolioConfig {
            weights,
            max_positions: 2,
            ..Default::default()
        };

        let engine = PortfolioBacktestEngine::new(config);
        let order = vec!["SYM1".to_string(), "SYM2".to_string()];
        let res = engine.run(&order, &data);

        assert_eq!(res.equity.len(), n);
        assert!(!res.trades.is_empty());
    }

    #[test]
    fn test_daily_bucket_blocks_same_day_reentry() {
        let base_ts = Utc.with_ymd_and_hms(2025, 1, 1, 0, 0, 0).unwrap();
        let n = 30; // 30 根 1h bars (跨越 1月1日 与 1月2日)
        let mut bars = Vec::new();
        let sigs = vec![1i32; n];

        for i in 0..n {
            let ts = base_ts + Duration::hours(i as i64);
            // bar 0: 正常 100
            // bar 1: 发生暴跌到 80，触发止损
            // bar 2..23: 维持在 85 (同一天内)
            // bar 24: 1月2日 00:00
            let (o, h, l, c) = if i == 1 {
                (100.0, 101.0, 80.0, 85.0) // 暴跌击穿 fixed_sl 0.05
            } else {
                (85.0, 86.0, 84.0, 85.0)
            };
            bars.push(dummy_bar("BTC", ts, o, h, l, c));
        }

        let mut data = HashMap::new();
        data.insert(
            "BTC".to_string(),
            SymbolData {
                bars: &bars,
                signals: &sigs,
            },
        );

        let mut weights = HashMap::new();
        weights.insert("BTC".to_string(), 1.0);

        // 1. daily_bucket = false: 同一天内被止损后，下一根 bar 会再次开仓
        let config_no_bucket = PortfolioConfig {
            weights: weights.clone(),
            max_positions: 1,
            fixed_sl: 0.05,
            kill_switch_dd: 1.0,
            kill_switch_daily_loss: 1.0,
            daily_bucket: false,
            ..Default::default()
        };
        let res_no_bucket =
            PortfolioBacktestEngine::new(config_no_bucket).run(&["BTC".to_string()], &data);

        // 2. daily_bucket = true: 同一天内被止损后，当天后续一律拦截，直到次日 00:00
        let config_with_bucket = PortfolioConfig {
            weights,
            max_positions: 1,
            fixed_sl: 0.05,
            kill_switch_dd: 1.0,
            kill_switch_daily_loss: 1.0,
            daily_bucket: true,
            ..Default::default()
        };
        let res_with_bucket =
            PortfolioBacktestEngine::new(config_with_bucket).run(&["BTC".to_string()], &data);

        // 无日桶会反复进场被摩擦 (8 笔)，开启日桶严格限制每标的每日一笔 (2 笔)
        assert_eq!(res_no_bucket.trades.len(), 8);
        assert_eq!(res_with_bucket.trades.len(), 2);
        // 有日桶时: 1月1日只能有 1 笔交易 (开仓在 1月1日)，1月2日才开第 2 笔
        let day1_trades = res_with_bucket
            .trades
            .iter()
            .filter(|t| t.entry_idx < 24)
            .count();
        assert_eq!(day1_trades, 1, "开启日桶后，当日只能有 1 笔入场！");
    }
}
