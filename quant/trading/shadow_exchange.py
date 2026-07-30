import os
import uuid
from datetime import datetime
from typing import Dict, List, Optional
from trading.models import Order, Direction, OrderStatus, OrderType
from trading.db import get_connection

class ShadowExchange:
    """Virtual exchange for shadow trading — persists positions to SQLite."""

    def __init__(self, db_path=None):
        self.balance = {'total': 500, 'free': 500, 'used': 0}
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
                value REAL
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
                self.balance['total'] = row[0]
                self.balance['free'] = row[0]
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
        order.fee = order.quantity * price * 0.0004
        self.orders.append(order)

        print(f'  [Shadow] Filled: {order.direction.name} {order.quantity:.4f} {symbol} @ {price:.2f}')

        trade_info = None

        # Position logic
        if order.direction == Direction.FLAT:
            # Close position
            if symbol in self.positions:
                pos = self.positions.pop(symbol)
                pnl = (price - pos['entry_price']) * pos['quantity'] if pos['side'] == 'long' else (pos['entry_price'] - price) * pos['quantity']
                pnl -= order.fee
                self.balance['total'] += pnl
                self.balance['free'] = self.balance['total']
                trade_info = {
                    'pnl': pnl,
                    'pnl_pct': pnl / (pos['entry_price'] * pos['quantity']),
                    'entry_price': pos['entry_price'],
                    'entry_time': datetime.fromisoformat(pos['entry_time']) if isinstance(pos['entry_time'], str) else pos['entry_time'],
                    'fee': order.fee,
                }
        else:
            # Open position
            self.positions[symbol] = {
                'side': 'long' if order.direction == Direction.LONG else 'short',
                'quantity': order.quantity,
                'entry_price': price,
                'entry_time': datetime.now().isoformat(),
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
