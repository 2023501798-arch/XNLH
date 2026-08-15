import os
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional
from trading.models import Order, Direction, OrderStatus, OrderType
from trading.db import get_connection

class ShadowExchange:
    """Virtual exchange for shadow trading — persists positions to SQLite."""

    def __init__(self, db_path=None):
        self.balance = {'total': 1000, 'free': 1000, 'used': 0}  # V2.0: 对齐 engine.py dual_mode_1h 初始资金
        self.positions = {}
        self.orders = []
        self.prices = {}
        self.db_name = "trading_log.db"
        self._init_db()
        self._load_positions()

    def _init_db(self):
        with get_connection(self.db_name) as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS shadow_positions (
                symbol TEXT PRIMARY KEY,
                side TEXT,
                quantity REAL,
                entry_price REAL,
                entry_time TEXT,
                unrealized_pnl REAL DEFAULT 0
            )''')
            conn.execute('''CREATE TABLE IF NOT EXISTS shadow_state (
                key TEXT PRIMARY KEY,
                value TEXT
            )''')

    def _load_positions(self):
        with get_connection(self.db_name) as conn:
            rows = conn.execute(
                'SELECT symbol, side, quantity, entry_price, entry_time, unrealized_pnl '
                'FROM shadow_positions').fetchall()
            for r in rows:
                self.positions[r[0]] = {
                    'side': r[1], 'quantity': r[2], 'entry_price': r[3],
                    'entry_time': r[4], 'unrealized_pnl': r[5],
                }
            row = conn.execute(
                "SELECT value FROM shadow_state WHERE key='capital'").fetchone()
            if row:
                # P0-5: float() 转型 — shadow_state.value 是 TEXT 列，读出来是 str
                capital_val = float(row[0])
                self.balance['total'] = capital_val
                # P0-6: free 应扣除持仓占用保证金，不能直接等于 total
                used_margin = sum(
                    p.get('quantity', 0) * p.get('entry_price', 0)
                    for p in self.positions.values()
                )
                self.balance['free'] = capital_val - used_margin
                self.balance['used'] = used_margin
        if self.positions:
            print(f'  [Shadow] Restored {len(self.positions)} positions from DB')

    def _save_positions(self):
        with get_connection(self.db_name) as conn:
            # Upsert all current positions atomically via INSERT OR REPLACE
            for sym, pos in self.positions.items():
                conn.execute('INSERT OR REPLACE INTO shadow_positions VALUES (?,?,?,?,?,?)',
                    (sym, pos.get('side'), pos.get('quantity', 0),
                     pos.get('entry_price', 0), pos.get('entry_time', ''),
                     pos.get('unrealized_pnl', 0)))
            # Remove stale positions not in current dict
            if self.positions:
                placeholders = ','.join('?' * len(self.positions))
                conn.execute(f'DELETE FROM shadow_positions WHERE symbol NOT IN ({placeholders})',
                             list(self.positions.keys()))
            else:
                conn.execute('DELETE FROM shadow_positions')
            conn.execute('INSERT OR REPLACE INTO shadow_state VALUES (?,?)',
                ('capital', self.balance['total']))

    def submit_order(self, order):
        """Virtual fill at current price. Returns trade_info dict if position closed."""
        symbol = order.symbol
        price = self.prices.get(symbol)
        if not price:
            print(f'  [Shadow] No price for {symbol}, cannot fill')
            return None

        order.status = OrderStatus.FILLED
        order.filled_price = price
        order.filled_quantity = order.quantity
        order.fee = order.quantity * price * 0.0005  # P2修复: 统一手续费为 0.05% per side (与 _execute_exit 和回测引擎一致)
        self.orders.append(order)

        print(f'  [Shadow] Filled: {order.direction.name} {order.quantity:.4f} {symbol} @ {price:.2f}')

        trade_info = None

        # Position logic
        if order.direction == Direction.FLAT:
            # Close position
            if symbol in self.positions:
                pos = self.positions.pop(symbol)
                # P2-2: 统一 PnL 口径 — 先算 pnl_pct 再扣 fee（与实盘 exchange.py 一致）
                if pos['side'] == 'long':
                    raw_pnl = (price - pos['entry_price']) * pos['quantity']
                else:
                    raw_pnl = (pos['entry_price'] - price) * pos['quantity']
                pnl_pct = raw_pnl / (pos['entry_price'] * pos['quantity']) if pos['entry_price'] > 0 else 0.0
                pnl = raw_pnl - order.fee
                # 修复: 多仓位场景下 free 不能直接设为 total
                # 正确做法: 返回已释放保证金 + 净盈亏到 free 余额
                freed_margin = pos['entry_price'] * pos['quantity']
                self.balance['free'] += freed_margin + pnl
                # total 由 get_balance() 在下次调用时自动重算 (free + used + unrealized_pnl)
                trade_info = {
                    'pnl': pnl,
                    'pnl_pct': pnl_pct,
                    'entry_price': pos['entry_price'],
                    'entry_time': datetime.fromisoformat(pos['entry_time']) if isinstance(pos['entry_time'], str) else pos['entry_time'],
                    'fee': order.fee,
                }
        else:
            # Open position
            # P1-7: 同方向重复开仓会覆盖旧仓位信息并重复扣费，拒绝并报警
            if symbol in self.positions:
                existing_side = self.positions[symbol].get('side', '')
                new_side = 'long' if order.direction == Direction.LONG else 'short'
                if existing_side == new_side:
                    print(f'  [Shadow] WARNING: Rejecting duplicate {new_side} order for {symbol} — position already exists. Engine should close first.')
                    return None
                # Opposite direction without FLAT — shouldn't happen but handle gracefully
                print(f'  [Shadow] WARNING: Opposite direction order for {symbol} without FLAT — closing old position first')
                old_pos = self.positions.pop(symbol)
                # P1-FIX #4: 补扣双边手续费 (entry + exit 各 0.05%)
                old_raw_pnl = (price - old_pos['entry_price']) * old_pos['quantity'] if old_pos['side'] == 'long' else (old_pos['entry_price'] - price) * old_pos['quantity']
                fee_entry = old_pos['entry_price'] * old_pos['quantity'] * 0.0005
                fee_exit = price * old_pos['quantity'] * 0.0005
                old_pnl = old_raw_pnl - fee_entry - fee_exit
                freed_margin = old_pos['entry_price'] * old_pos['quantity']
                self.balance['free'] += freed_margin + old_pnl
                # total 由 get_balance() 在下次调用时自动重算
            
            self.positions[symbol] = {
                'side': 'long' if order.direction == Direction.LONG else 'short',
                'quantity': order.quantity,
                'entry_price': price,
                'entry_time': datetime.now(timezone.utc).isoformat(),
                'unrealized_pnl': 0,
            }
            # Deduct margin/cost (1x leverage = full value)
            cost = order.quantity * price
            self.balance['free'] -= cost

        self._save_positions()
        return trade_info

    def get_positions(self):
        # Update unrealized pnl
        for sym, pos in self.positions.items():
            price = self.prices.get(sym)
            if price:
                pnl = (price - pos['entry_price']) * pos['quantity'] if pos['side'] == 'long' else (pos['entry_price'] - price) * pos['quantity']
                pos['unrealized_pnl'] = pnl
        return self.positions

    def get_balance(self):
        # Total = free + position values + unrealized pnl
        val = 0
        pnl = 0
        for sym, pos in self.positions.items():
            price = self.prices.get(sym, pos['entry_price'])
            val += pos['quantity'] * price
            pnl += pos['unrealized_pnl']
        self.balance['used'] = val
        self.balance['total'] = self.balance['free'] + val + pnl
        return self.balance

    def set_price(self, symbol, price):
        self.prices[symbol] = price
