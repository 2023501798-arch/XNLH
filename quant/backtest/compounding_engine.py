"""
================================================================================
  动态权益复利仿真引擎 (Dynamic Equity-Based Compounding Engine)
================================================================================
核心设计：
  1. 真实资金池状态 (E_t)：每次开仓前，根据“当前实际账户余额”动态计算名义下单金额。
  2. 连亏缩仓保护机制 (Ruin Protection)：若遇到连亏，账户余额下降，下一次开仓下单量自动同比例缩减。
  3. 连胜滚雪球机制 (Exponential Flywheel)：若连续盈利，账户余额增加，下一次开仓下单量自动同比例放大。
  4. 多币种并发资金池占用：支持 BTC (30%) / HYPE (33.4%) / ZEC (36.6%) 并发开仓时的动态可用资金核算。
"""

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

class DynamicCompoundingEngine:
    """
    事件驱动型 - 动态权益复利仿真引擎
    """
    def __init__(self, initial_capital=1000.0, fee=0.0005, slippage=0.0001,
                 fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, max_hold=4):
        self.initial_capital = initial_capital
        self.cost = fee + slippage
        self.fixed_sl = fixed_sl
        self.trailing_sl = trailing_sl
        self.take_profit = take_profit
        self.max_hold = max_hold

    def run_multi_symbol_compounding(self, symbol_data_dict, weights_dict):
        """
        多币种联合动态权益复利仿真

        Args:
            symbol_data_dict: dict of {symbol: df_6h} (包含 open, high, low, close, signal)
            weights_dict: dict of {symbol: weight} (如 {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366})
        """
        # 1. 搜集所有 6H 时间戳并按时间升序排列
        all_timestamps = set()
        for sym, df in symbol_data_dict.items():
            all_timestamps.update(df.index)
        sorted_timestamps = sorted(list(all_timestamps))

        # 账户状态变量
        current_equity = self.initial_capital
        equity_curve = []
        
        # 记录持仓: {symbol: {'pos': 1/-1, 'entry_price': float, 'qty': float, 'entry_time': ts, 'stop_price': float, 'tp_price': float, 'peak_price': float, 'bars_held': int, 'allocated_weight': float}}
        positions = {}
        trade_history = []

        for ts in sorted_timestamps:
            # === Step A: 评估当前已有持仓的出场 (止损 / 止盈 / 超时 / 信号反转) ===
            active_syms = list(positions.keys())
            for sym in active_syms:
                pos_info = positions[sym]
                df = symbol_data_dict[sym]
                if ts not in df.index:
                    continue

                row = df.loc[ts]
                o, h, l, c = row['open'], row['high'], row['low'], row['close']
                sig = row.get('signal', 0)

                pos = pos_info['pos']
                entry_p = pos_info['entry_price']
                stop_p = pos_info['stop_price']
                tp_p = pos_info['tp_price']
                qty = pos_info['qty']
                bars_held = pos_info['bars_held'] + 1
                pos_info['bars_held'] = bars_held

                # 跟踪止损更新
                if self.trailing_sl > 0:
                    if pos == 1:
                        pos_info['peak_price'] = max(pos_info['peak_price'], h)
                        new_stop = pos_info['peak_price'] * (1 - self.trailing_sl)
                        pos_info['stop_price'] = max(pos_info['stop_price'], new_stop)
                    else:
                        pos_info['peak_price'] = min(pos_info['peak_price'], l)
                        new_stop = pos_info['peak_price'] * (1 + self.trailing_sl)
                        pos_info['stop_price'] = min(pos_info['stop_price'], new_stop)
                
                stop_p = pos_info['stop_price']
                exit_occurred = False
                exit_price = 0.0
                exit_type = ''

                # 止损检查
                if pos == 1 and l <= stop_p:
                    exit_occurred = True
                    exit_price = max(l, min(stop_p, o))
                    exit_type = 'fixed_or_trailing_sl'
                elif pos == -1 and h >= stop_p:
                    exit_occurred = True
                    exit_price = min(h, max(stop_p, o))
                    exit_type = 'fixed_or_trailing_sl'

                # 止盈检查
                if not exit_occurred and self.take_profit > 0:
                    if pos == 1 and h >= tp_p:
                        exit_occurred = True
                        exit_price = max(tp_p, min(h, o))
                        exit_type = 'take_profit'
                    elif pos == -1 and l <= tp_p:
                        exit_occurred = True
                        exit_price = min(tp_p, max(l, o))
                        exit_type = 'take_profit'

                # 超时检查
                if not exit_occurred and self.max_hold > 0 and bars_held >= self.max_hold:
                    exit_occurred = True
                    exit_price = c
                    exit_type = 'timeout'

                # 信号反转出场
                if not exit_occurred and (sig == 0 or sig == -pos):
                    exit_occurred = True
                    exit_price = c
                    exit_type = 'signal_exit' if sig == 0 else 'signal_reversal'

                # 执行平仓结算
                if exit_occurred:
                    gross_pnl = qty * (exit_price - entry_p) if pos == 1 else qty * (entry_p - exit_price)
                    exit_cost = (qty * exit_price) * self.cost
                    net_pnl = gross_pnl - exit_cost

                    # 资金流转：结算平仓所得回流总资金池
                    current_equity += net_pnl
                    trade_ret = (net_pnl / (qty * entry_p)) if (qty * entry_p) > 0 else 0

                    trade_history.append({
                        'symbol': sym,
                        'entry_time': pos_info['entry_time'],
                        'exit_time': ts,
                        'direction': 'LONG' if pos == 1 else 'SHORT',
                        'entry_price': entry_p,
                        'exit_price': exit_price,
                        'qty': qty,
                        'exit_type': exit_type,
                        'net_pnl': net_pnl,
                        'capital_return': trade_ret * pos_info['allocated_weight'],
                        'equity_after': current_equity
                    })

                    del positions[sym]

            # === Step B: 评估新开仓 (基于当前最新的动态账户权益 current_equity 动态算单) ===
            for sym, df in symbol_data_dict.items():
                if sym in positions:
                    continue  # 已有持仓不重复开仓
                if ts not in df.index:
                    continue

                row = df.loc[ts]
                sig = row.get('signal', 0)
                if sig == 0:
                    continue

                o, h, l, c = row['open'], row['high'], row['low'], row['close']
                weight = weights_dict.get(sym, 0.33)

                # 🌟 关键动态复利核算点：开仓金额严格绑定当前最新动态权益 current_equity
                target_notional = current_equity * weight
                entry_cost = target_notional * self.cost

                # 扣除开仓手续费与滑点
                current_equity -= entry_cost
                qty = target_notional / o  # 下单数量 (张数/币数)

                stop_p = o * (1 - self.fixed_sl) if sig == 1 else o * (1 + self.fixed_sl)
                tp_p = o * (1 + self.take_profit) if sig == 1 else o * (1 - self.take_profit)

                positions[sym] = {
                    'pos': sig,
                    'entry_price': o,
                    'qty': qty,
                    'entry_time': ts,
                    'stop_price': stop_p,
                    'tp_price': tp_p,
                    'peak_price': o,
                    'bars_held': 0,
                    'allocated_weight': weight
                }

            equity_curve.append({'ts': ts, 'equity': current_equity})

        eq_df = pd.DataFrame(equity_curve).set_index('ts')
        trades_df = pd.DataFrame(trade_history)

        return eq_df, trades_df
