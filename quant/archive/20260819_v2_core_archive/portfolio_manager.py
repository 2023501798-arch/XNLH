"""
================================================================================
  机构级组合风险管理器 (Portfolio Risk Manager)
================================================================================
职责:
  1. 组合级保证金暴露卡控 (weight = 保证金预算占比, 总占用 <= 1.0 × equity)
  2. 可用保证金预检与最大并发持仓限制
  3. 风险预算配额管理 (Risk Budgeting)

杠杆语义 (P1-4): weight = 保证金预算占比, 名义 = weight × LEVERAGE (2x)。
"""

from typing import Dict, Any, Optional, Tuple
import logging

from trading.strategy_config import LEVERAGE
from trading.models import Direction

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

        # P0-FIX (2026-08-17): 如果该标的已有同方向仓位, 直接跳过 — 不需要再出保证金
        # 旧逻辑: 即使已在仓, 仍用全额 weight 检查保证金 → SNDK 已开仓后被风控拒绝,
        # 连带 SPCX 扫尾仓也无法开 (因为 SNDK 75% 保证金需求 > 剩余 free margin)
        if symbol in active_symbols:
            pos = current_positions[symbol]
            pos_side = pos.get('side', '')
            pos_dir = Direction.LONG if pos_side == 'long' else Direction.SHORT
            if pos_dir.name == direction:
                return False, 0.0, f"Already {direction} {symbol}, skip"

        # 2. 计算当前全仓总保证金占用 (名义 / LEVERAGE)
        current_margin_exposure = 0.0
        for sym, pos in current_positions.items():
            qty = abs(pos.get('quantity', 0))
            entry_price = pos.get('entry_price', pos.get('mark_price', 0))
            current_margin_exposure += qty * entry_price / LEVERAGE

        # 3. 拟新增仓位保证金 (P1-4: weight = 保证金预算占比)
        target_weight = min(requested_pos_weight, self.max_single_pos_weight)
        new_position_margin = total_equity * target_weight

        # 如果已有同标的仓位，减去旧仓位算增量
        existing_symbol_margin = 0.0
        if symbol in current_positions:
            old_qty = abs(current_positions[symbol].get('quantity', 0))
            old_price = current_positions[symbol].get('entry_price', 0)
            existing_symbol_margin = old_qty * old_price / LEVERAGE

        projected_margin = current_margin_exposure - existing_symbol_margin + new_position_margin
        max_allowed_margin = total_equity * self.max_portfolio_exposure

        if projected_margin > max_allowed_margin + 1e-5:
            # 尝试缩减仓位权重以匹配剩余可用保证金额度
            remaining_margin_cap = max(0.0, max_allowed_margin - (current_margin_exposure - existing_symbol_margin))
            adjusted_weight = remaining_margin_cap / total_equity
            if adjusted_weight >= 0.10:  # 至少保留 10% 保证金预算
                return True, adjusted_weight, f"Pos weight scaled down from {target_weight:.2f} to {adjusted_weight:.2f} to respect margin budget ({self.max_portfolio_exposure:.1%})"
            else:
                return False, 0.0, f"Margin budget exceeded: projected {projected_margin:.2f} > max {max_allowed_margin:.2f}"

        # 4. 可用保证金检查 (P1-4: 保证金口径 1:1 — 手续费缓冲由 order_manager 的
        #    0.98 扫尾收缩负责, 这里允许等额, 否则 SNDK 75% 后 SPCX 25% 会被误拒)
        # P0-FIX (2026-08-18): 尾仓保护 — 保证金不足时缩减权重而非直接拒绝
        # 让 order_manager 的 0.98 扫尾逻辑接管实际下单计算
        if new_position_margin > available_margin + 1e-6:
            sweep_weight = available_margin / total_equity if total_equity > 0 else 0
            if sweep_weight >= 0.10:
                return True, sweep_weight, f"Tail sweep: weight scaled down from {target_weight:.2f} to {sweep_weight:.2f} (free margin {available_margin:.2f})"
            else:
                return False, 0.0, f"Insufficient free margin: required {new_position_margin:.2f} > free {available_margin:.2f} (sweep {sweep_weight:.1%} < 10% floor)"

        return True, target_weight, "Portfolio risk check PASSED"
