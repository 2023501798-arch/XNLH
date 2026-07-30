"""
Risk Controller
"""
import sqlite3
import os
from datetime import datetime, timedelta
from typing import List, Optional

from trading.models import PortfolioTarget, TradeIntent, Direction, AlphaHealth

def _get_db_path(db_path):
    if db_path is None:
        base = os.environ.get('XNLH_DATA_DIR', os.path.join(os.path.dirname(__file__), '..', 'data'))
        return os.path.join(base, 'alpha_os.db')
    return db_path

class RiskController:
    def __init__(self, db_path=None, max_position_pct=0.40, max_daily_loss_pct=0.05, min_rolling_ic=0.05, max_positions=3):
        self.db_path = _get_db_path(db_path)
        self.max_position_pct = max_position_pct
        self.max_daily_loss_pct = max_daily_loss_pct
        self.min_rolling_ic = min_rolling_ic
        self.max_positions = max_positions
        self.default_sl = 0.05
        self.default_tp = 0.05
        self.default_trailing = 0.04
        self.default_timeout = 24

    def approve(self, targets, current_positions=None, daily_pnl_pct=0):
        if current_positions is None:
            current_positions = {}
        approved = []
        for target in targets:
            # FLAT = exit, always approve
            if target.direction.value == 0:
                intent = TradeIntent(
                    symbol=target.symbol, direction=target.direction, weight=0,
                    score=0, confidence=1.0, alpha_name=target.alpha_name,
                    stop_loss=self.default_sl, take_profit=self.default_tp,
                    trailing_sl=self.default_trailing, timeout_hours=self.default_timeout,
                    reason='Signal FLAT - exit', risk_notes='Auto-approved exit',
                )
                approved.append(intent)
                continue

            # Daily loss limit
            if daily_pnl_pct < -self.max_daily_loss_pct:
                continue
            # Max positions
            if len(current_positions) >= self.max_positions:
                if target.symbol not in current_positions:
                    continue

            weight = min(target.weight, self.max_position_pct)
            intent = TradeIntent(
                symbol=target.symbol, direction=target.direction, weight=weight,
                score=target.score, confidence=target.confidence, alpha_name=target.alpha_name,
                stop_loss=self.default_sl, take_profit=self.default_tp,
                trailing_sl=self.default_trailing, timeout_hours=self.default_timeout,
                reason=f'Score={target.score:.4f}', risk_notes=f'Approved (weight capped at {weight:.2f})',
            )
            approved.append(intent)
        return approved

    def check_position_exits(self, positions, current_prices, mode='shadow'):
        """
        检查持仓是否应该退出。

        Args:
            positions: 持仓字典
            current_prices: 当前价格字典
            mode: 运行模式 ('shadow', 'paper', 'real')

        Returns:
            退出信号列表
        """
        exits = []
        for symbol, pos in positions.items():
            if symbol not in current_prices:
                continue
            price = current_prices[symbol]
            entry_price = pos.get('entry_price', 0)
            if entry_price == 0:
                continue

            # Support raw dict from ShadowExchange
            side = pos.get('side', 'long')
            direction = 1 if side == 'long' else -1
            entry_time = pos.get('entry_time', '')
            peak = pos.get('peak_price', entry_price)

            # PnL
            if direction == 1:
                pnl_pct = price / entry_price - 1
            else:
                pnl_pct = -(price / entry_price - 1)

            # Update peak
            if direction == 1:
                new_peak = max(peak, price)
            else:
                new_peak = min(peak, price)
            pos['peak_price'] = new_peak

            # 实盘模式下，固定SL/TP由交易所条件单处理，软件层只检查trailing和timeout
            if mode in ['real', 'paper']:
                # 只检查 Trailing SL 和 Timeout
                # 1. Trailing SL (4% pullback from peak price)
                if direction == 1:
                    trail_pct = (new_peak - price) / new_peak if new_peak > 0 else 0
                else:
                    trail_pct = (price - new_peak) / new_peak if new_peak > 0 else 0
                if trail_pct > self.default_trailing:
                    exits.append({'symbol': symbol, 'reason': 'trailing_sl', 'pnl_pct': pnl_pct})
                    continue

                # 2. Timeout
                if entry_time:
                    try:
                        if isinstance(entry_time, datetime):
                            entry_dt = entry_time
                        else:
                            entry_dt = datetime.fromisoformat(str(entry_time).replace(' ', 'T'))
                        hours_held = (datetime.now() - entry_dt).total_seconds() / 3600
                        if hours_held > self.default_timeout:
                            exits.append({'symbol': symbol, 'reason': 'timeout', 'pnl_pct': pnl_pct})
                    except Exception as e:
                        print(f"  [Risk] Error parsing entry time for {symbol}: {e}")
            else:
                # Shadow模式：检查所有退出条件
                # 1. Fixed SL
                if pnl_pct < -self.default_sl:
                    exits.append({'symbol': symbol, 'reason': 'fixed_sl', 'pnl_pct': pnl_pct})
                    continue

                # 2. Trailing SL (4% pullback from peak price)
                if direction == 1:
                    trail_pct = (new_peak - price) / new_peak if new_peak > 0 else 0
                else:
                    trail_pct = (price - new_peak) / new_peak if new_peak > 0 else 0
                if trail_pct > self.default_trailing:
                    exits.append({'symbol': symbol, 'reason': 'trailing_sl', 'pnl_pct': pnl_pct})
                    continue

                # 3. Take Profit
                if pnl_pct > self.default_tp:
                    exits.append({'symbol': symbol, 'reason': 'take_profit', 'pnl_pct': pnl_pct})
                    continue

                # 4. Timeout
                if entry_time:
                    try:
                        if isinstance(entry_time, datetime):
                            entry_dt = entry_time
                        else:
                            entry_dt = datetime.fromisoformat(str(entry_time).replace(' ', 'T'))
                        hours_held = (datetime.now() - entry_dt).total_seconds() / 3600
                        if hours_held > self.default_timeout:
                            exits.append({'symbol': symbol, 'reason': 'timeout', 'pnl_pct': pnl_pct})
                    except Exception as e:
                        print(f"  [Risk] Error parsing entry time for {symbol}: {e}")

        return exits
