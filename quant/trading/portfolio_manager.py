"""
================================================================================
  机构级组合风险管理器 (Portfolio Risk Manager)
================================================================================
职责:
  1. 组合级名义暴露卡控 (Max Portfolio Exposure <= 1.0)
  2. 可用保证金预检与最大并发持仓限制
  3. 风险预算配额管理 (Risk Budgeting)
"""

from typing import Dict, Any, Optional, Tuple
import logging

logger = logging.getLogger(__name__)

class PortfolioRiskManager:
    """
    组合级风险管理器
    """
    def __init__(self, max_portfolio_exposure: float = 1.0, max_concurrent_positions: int = 3,
                 max_single_pos_weight: float = 0.40):
        self.max_portfolio_exposure = max_portfolio_exposure
        self.max_concurrent_positions = max_concurrent_positions
        self.max_single_pos_weight = max_single_pos_weight

    def evaluate_order(self, symbol: str, direction: str, requested_pos_weight: float,
                       current_positions: Dict[str, Any], total_equity: float,
                       available_margin: float) -> Tuple[bool, float, str]:
        """
        评估开仓订单是否通过组合风险检验

        Returns:
            (approved: bool, approved_pos_weight: float, reason: str)
        """
        if total_equity <= 0:
            return False, 0.0, "Total equity is <= 0 (Capital Liquidation Protection)"

        # 1. 检查最大并发持仓数
        active_symbols = [sym for sym, pos in current_positions.items() if pos.get('quantity', 0) > 0]
        if symbol not in active_symbols and len(active_symbols) >= self.max_concurrent_positions:
            return False, 0.0, f"Concurrent positions limit reached ({len(active_symbols)}/{self.max_concurrent_positions})"

        # 2. 计算当前全仓总名义暴露
        current_nominal_exposure = 0.0
        for sym, pos in current_positions.items():
            qty = abs(pos.get('quantity', 0))
            entry_price = pos.get('entry_price', pos.get('mark_price', 0))
            current_nominal_exposure += qty * entry_price

        # 3. 拟新增持仓名义金额
        target_weight = min(requested_pos_weight, self.max_single_pos_weight)
        new_position_nominal = total_equity * target_weight

        # 如果已有同标的仓位，减去旧仓位算增量
        existing_symbol_nominal = 0.0
        if symbol in current_positions:
            old_qty = abs(current_positions[symbol].get('quantity', 0))
            old_price = current_positions[symbol].get('entry_price', 0)
            existing_symbol_nominal = old_qty * old_price

        projected_total_exposure = current_nominal_exposure - existing_symbol_nominal + new_position_nominal
        max_allowed_nominal = total_equity * self.max_portfolio_exposure

        if projected_total_exposure > max_allowed_nominal + 1e-5:
            # 尝试缩减仓位权重以匹配剩余可用暴露额度
            remaining_nominal_cap = max(0.0, max_allowed_nominal - (current_nominal_exposure - existing_symbol_nominal))
            adjusted_weight = remaining_nominal_cap / total_equity
            if adjusted_weight >= 0.10:  # 至少保留 10% 敞口
                return True, adjusted_weight, f"Pos weight scaled down from {target_weight:.2f} to {adjusted_weight:.2f} to respect max portfolio exposure ({self.max_portfolio_exposure:.1f}x)"
            else:
                return False, 0.0, f"Portfolio exposure limit exceeded: projected {projected_total_exposure:.2f} > max {max_allowed_nominal:.2f}"

        # 4. 可用保证金检查
        # 注: 1.5x 缓冲是有意设计 — Binance Futures 1x 杠杆下 available_margin
        # 可能因浮动盈亏暂时低于仓位名义价值，1.5x 允许在盈利时开新仓不被误拦
        # 实际杠杆由 max_portfolio_exposure=1.0 控制，总暴露不超过总权益
        if new_position_nominal > available_margin * 1.5:  # 允许适当 1.5X 初始杠杆
            return False, 0.0, f"Insufficient free margin: required {new_position_nominal:.2f} > free {available_margin:.2f}"

        return True, target_weight, "Portfolio risk check PASSED"
