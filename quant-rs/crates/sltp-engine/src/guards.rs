use serde::{Deserialize, Serialize};

/// 盘口容量约束策略
#[derive(Debug, Clone, Copy, Default, PartialEq, Serialize, Deserialize)]
pub enum CapacityPolicy {
    /// 允许无限容量 (低频回测默认)
    #[default]
    Unlimited,
    /// 超量拒单: 当订单规模超出盘口参与率上限时直接拒绝成交
    Reject,
    /// 冲击滑点惩罚: 超量部分产生线性冲击滑点加价
    ImpactPenalty {
        /// 每超出一倍容量额度的附加滑点乘数 (例如 0.001 代表超限 100% 增加 10bps 滑点)
        penalty_rate: f64,
    },
}

/// 高频微观物理防线配置
#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
pub struct MicrostructureGuardConfig {
    /// 盘口最大允许参与率上限 (例如 0.05 代表单笔订单不可吃掉超过该 Bar 5% 的成交量)
    pub max_participation_rate: f64,
    /// 容量处理策略
    pub capacity_policy: CapacityPolicy,
    /// 订单物理执行延迟 (毫秒, 例如 50 代表信号产生后 50ms 订单方进入撮合序列)
    pub execution_lag_ms: u64,
    /// 开盘跳空穿透止损滑点惩罚倍数 (默认 3.0 倍基准滑点)
    pub gap_slippage_multiplier: f64,
}

impl Default for MicrostructureGuardConfig {
    fn default() -> Self {
        Self {
            max_participation_rate: 0.05,
            capacity_policy: CapacityPolicy::Unlimited,
            execution_lag_ms: 0,
            gap_slippage_multiplier: 3.0,
        }
    }
}

/// 容量检查结论
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum CapacityCheckResult {
    /// 允许成交，携带附加滑点 (无惩罚时为 0.0)
    Allowed { extra_slippage: f64 },
    /// 容量超限拒单，携带超额比例
    Rejected { order_qty: f64, max_allowed: f64 },
}

impl MicrostructureGuardConfig {
    /// 纯函数：根据订单量与当前 Bar 成交量评估盘口容量防线
    pub fn evaluate_capacity(&self, order_qty: f64, bar_volume: f64) -> CapacityCheckResult {
        if !order_qty.is_finite() || order_qty <= 0.0 {
            return CapacityCheckResult::Allowed {
                extra_slippage: 0.0,
            };
        }

        if matches!(self.capacity_policy, CapacityPolicy::Unlimited) {
            return CapacityCheckResult::Allowed {
                extra_slippage: 0.0,
            };
        }

        // 若参与率配置非法 (NaN、<=0)，开启容量约束时直接拒单防御
        if !self.max_participation_rate.is_finite() || self.max_participation_rate <= 0.0 {
            return CapacityCheckResult::Rejected {
                order_qty,
                max_allowed: 0.0,
            };
        }

        // 若 Bar 成交量无效或为 0，且开启了容量限制，直接拒单
        if !bar_volume.is_finite() || bar_volume <= 0.0 {
            return CapacityCheckResult::Rejected {
                order_qty,
                max_allowed: 0.0,
            };
        }

        let max_allowed = bar_volume * self.max_participation_rate;
        if !max_allowed.is_finite() || max_allowed <= 0.0 {
            return CapacityCheckResult::Rejected {
                order_qty,
                max_allowed: 0.0,
            };
        }

        if order_qty <= max_allowed {
            return CapacityCheckResult::Allowed {
                extra_slippage: 0.0,
            };
        }

        // 超量情况处理
        match self.capacity_policy {
            CapacityPolicy::Reject => CapacityCheckResult::Rejected {
                order_qty,
                max_allowed,
            },
            CapacityPolicy::ImpactPenalty { penalty_rate } => {
                if !penalty_rate.is_finite() || penalty_rate < 0.0 {
                    return CapacityCheckResult::Rejected {
                        order_qty,
                        max_allowed,
                    };
                }
                let excess_ratio = (order_qty - max_allowed) / max_allowed;
                let raw_extra = excess_ratio * penalty_rate;
                let extra_slippage = if raw_extra.is_finite() && raw_extra >= 0.0 {
                    raw_extra
                } else {
                    0.0
                };
                CapacityCheckResult::Allowed { extra_slippage }
            }
            CapacityPolicy::Unlimited => CapacityCheckResult::Allowed {
                extra_slippage: 0.0,
            },
        }
    }

    /// 纯函数：计算信号因物理执行延迟可被撮合的最早时间戳 (毫秒)
    #[inline]
    pub fn calculate_executable_timestamp(&self, signal_ts_ms: u64) -> u64 {
        signal_ts_ms.saturating_add(self.execution_lag_ms)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_capacity_unlimited_always_passes() {
        let guard = MicrostructureGuardConfig::default();
        let res = guard.evaluate_capacity(1000.0, 10.0);
        assert_eq!(
            res,
            CapacityCheckResult::Allowed {
                extra_slippage: 0.0
            }
        );
    }

    #[test]
    fn test_capacity_reject_when_exceeded() {
        let guard = MicrostructureGuardConfig {
            max_participation_rate: 0.05,
            capacity_policy: CapacityPolicy::Reject,
            ..Default::default()
        };
        // 允许上限: 1000 * 0.05 = 50.0
        let pass = guard.evaluate_capacity(40.0, 1000.0);
        assert_eq!(
            pass,
            CapacityCheckResult::Allowed {
                extra_slippage: 0.0
            }
        );

        let reject = guard.evaluate_capacity(60.0, 1000.0);
        assert_eq!(
            reject,
            CapacityCheckResult::Rejected {
                order_qty: 60.0,
                max_allowed: 50.0,
            }
        );
    }

    #[test]
    fn test_capacity_impact_penalty() {
        let guard = MicrostructureGuardConfig {
            max_participation_rate: 0.10, // 允许 10%
            capacity_policy: CapacityPolicy::ImpactPenalty {
                penalty_rate: 0.002,
            },
            ..Default::default()
        };
        // 允许上限: 100.0。若下单 200.0，超额 100.0，超额比例 1.0 -> 附加滑点 0.002
        let res = guard.evaluate_capacity(200.0, 1000.0);
        match res {
            CapacityCheckResult::Allowed { extra_slippage } => {
                assert!((extra_slippage - 0.002).abs() < 1e-6);
            }
            _ => panic!("Expected Allowed with penalty"),
        }
    }

    #[test]
    fn test_execution_lag_calculation() {
        let guard = MicrostructureGuardConfig {
            execution_lag_ms: 75,
            ..Default::default()
        };
        let ts = 1700000000000u64;
        assert_eq!(guard.calculate_executable_timestamp(ts), 1700000000075u64);
    }

    #[test]
    fn test_capacity_dirty_and_zero_inputs_defenses() {
        let guard = MicrostructureGuardConfig {
            max_participation_rate: 0.05,
            capacity_policy: CapacityPolicy::Reject,
            ..Default::default()
        };

        // 1. 非法 order_qty (<=0 或 NaN)
        assert_eq!(
            guard.evaluate_capacity(0.0, 1000.0),
            CapacityCheckResult::Allowed {
                extra_slippage: 0.0
            }
        );
        assert_eq!(
            guard.evaluate_capacity(-10.0, 1000.0),
            CapacityCheckResult::Allowed {
                extra_slippage: 0.0
            }
        );
        assert_eq!(
            guard.evaluate_capacity(f64::NAN, 1000.0),
            CapacityCheckResult::Allowed {
                extra_slippage: 0.0
            }
        );

        // 2. 零成交量或 NaN 成交量 (有订单时拒单)
        assert_eq!(
            guard.evaluate_capacity(10.0, 0.0),
            CapacityCheckResult::Rejected {
                order_qty: 10.0,
                max_allowed: 0.0
            }
        );
        assert_eq!(
            guard.evaluate_capacity(10.0, f64::NAN),
            CapacityCheckResult::Rejected {
                order_qty: 10.0,
                max_allowed: 0.0
            }
        );

        // 3. 非法 max_participation_rate
        let dirty_guard = MicrostructureGuardConfig {
            max_participation_rate: f64::NAN,
            capacity_policy: CapacityPolicy::Reject,
            ..Default::default()
        };
        assert_eq!(
            dirty_guard.evaluate_capacity(10.0, 1000.0),
            CapacityCheckResult::Rejected {
                order_qty: 10.0,
                max_allowed: 0.0
            }
        );

        // 4. 冲击滑点时非法 penalty_rate
        let dirty_penalty_guard = MicrostructureGuardConfig {
            max_participation_rate: 0.05,
            capacity_policy: CapacityPolicy::ImpactPenalty {
                penalty_rate: f64::NAN,
            },
            ..Default::default()
        };
        assert_eq!(
            dirty_penalty_guard.evaluate_capacity(100.0, 1000.0),
            CapacityCheckResult::Rejected {
                order_qty: 100.0,
                max_allowed: 50.0
            }
        );
    }
}
