"""
Trading Engine — Main orchestrator.
====================================
Connects all layers: Alpha → Portfolio → Risk → Execution → Monitor
"""
import os
import time
import sqlite3
import uuid
from datetime import datetime
from typing import List

from trading.models import TradeIntent, Direction, AlphaSignal, TradeRecord, ExitType, Order, OrderType, OrderStatus
from trading.alpha_engine import AlphaEngine
from trading.portfolio import PortfolioManager
from trading.risk import RiskController
from trading.order_manager import OrderManager
from trading.execution import ExecutionEngine
from trading.exchange import ExchangeAdapter
from trading.monitor import Monitor
from trading.alert import TelegramAlert
from trading.monitors import AlphaHealthCenter


class ShadowExchange:
    """Virtual exchange for shadow trading — persists positions to SQLite."""

    def __init__(self, db_path=None):
        self.balance = {'total': 500, 'free': 500, 'used': 0}
        self.positions = {}
        self.orders = []
        self.prices = {}
        self._db_path = db_path or os.path.join(
            os.environ.get('XNLH_DATA_DIR', '.'), 'trading_log.db')
        self._init_db()
        self._load_positions()

    def _init_db(self):
        conn = sqlite3.connect(self._db_path)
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
        conn.commit()
        conn.close()

    def _load_positions(self):
        conn = sqlite3.connect(self._db_path)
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
        conn.close()
        if self.positions:
            print(f'  [Shadow] Restored {len(self.positions)} positions from DB')

    def _save_positions(self):
        conn = sqlite3.connect(self._db_path)
        conn.execute('DELETE FROM shadow_positions')
        for sym, pos in self.positions.items():
            conn.execute('INSERT INTO shadow_positions VALUES (?,?,?,?,?,?)',
                (sym, pos.get('side'), pos.get('quantity', 0),
                 pos.get('entry_price', 0), pos.get('entry_time', ''),
                 pos.get('unrealized_pnl', 0)))
        conn.execute('INSERT OR REPLACE INTO shadow_state VALUES (?,?)',
            ('capital', self.balance['total']))
        conn.commit()
        conn.close()

    def submit_order(self, order):
        """Virtual fill at current price. Returns trade_info dict if position closed."""
        from trading.models import OrderStatus
        order.exchange_order_id = f'shadow_{len(self.orders)}'
        order.status = OrderStatus.FILLED
        order.filled_price = self.prices.get(order.symbol, 0)
        order.filled_quantity = order.quantity
        order.fee = order.quantity * order.filled_price * 0.0007
        self.orders.append(order)

        trade_info = None

        if order.direction == Direction.FLAT:
            if order.symbol in self.positions:
                pos = self.positions.pop(order.symbol)
                entry = pos.get('entry_price', 0)
                exit_price = order.filled_price
                qty = pos.get('quantity', 0)
                if pos.get('side') == 'long':
                    pnl = (exit_price - entry) * qty
                    pnl_pct = exit_price / entry - 1 if entry else 0
                else:
                    pnl = (entry - exit_price) * qty
                    pnl_pct = 1 - exit_price / entry if entry else 0
                self.balance['total'] += pnl - order.fee
                self.balance['free'] = self.balance['total']
                trade_info = {
                    'symbol': order.symbol,
                    'side': pos.get('side'),
                    'entry_price': entry,
                    'exit_price': exit_price,
                    'quantity': qty,
                    'entry_time': pos.get('entry_time', ''),
                    'pnl': pnl,
                    'pnl_pct': pnl_pct,
                    'fee': order.fee,
                }
        else:
            # Check available capital
            position_value = order.filled_quantity * order.filled_price
            used_capital = sum(
                pos.get('quantity', 0) * pos.get('entry_price', 0)
                for pos in self.positions.values()
            )
            available = self.balance['total'] - used_capital

            if position_value > available * 1.01:  # 1% tolerance
                print(f'  WARNING: Insufficient capital. Need {position_value:.2f}, have {available:.2f}')
                # Adjust quantity to available capital
                if order.filled_price > 0:
                    order.filled_quantity = available / order.filled_price
                    order.quantity = order.filled_quantity
                    print(f'  Adjusted quantity to {order.filled_quantity:.6f}')

            # Don't create position if quantity is 0
            if order.filled_quantity <= 0:
                print(f'  SKIPPED: Zero quantity for {order.symbol}')
                return None

            side = 'long' if order.direction == Direction.LONG else 'short'
            self.positions[order.symbol] = {
                'side': side,
                'quantity': order.filled_quantity,
                'entry_price': order.filled_price,
                'entry_time': datetime.now().isoformat(),
                'unrealized_pnl': 0,
            }

        self._save_positions()
        return trade_info

    def update_order(self, order):
        pass

    def cancel_order(self, order):
        order.status = 'cancelled'
        return True

    def get_balance(self):
        return self.balance

    def get_positions(self):
        return self.positions

    def get_price(self, symbol):
        return self.prices.get(symbol)

    def set_price(self, symbol, price):
        self.prices[symbol] = price


class TradingEngine:
    """
    Trading Engine v1.
    Orchestrates the full trading pipeline.

    Modes:
        shadow  — Virtual fills, no exchange connection
        paper   — Binance testnet
        real    — Binance mainnet
    """

    def __init__(self, mode='shadow', api_key='', api_secret='', proxy=None):
        self.mode = mode

        # Initialize layers
        self.alpha = AlphaEngine()
        self.portfolio = PortfolioManager()
        self.risk = RiskController()
        self.order_mgr = OrderManager()

        # Exchange adapter depends on mode
        if mode == 'shadow':
            self.exchange = ShadowExchange()
        elif mode == 'paper':
            self.exchange = ExchangeAdapter(api_key, api_secret, testnet=True, proxy=proxy)
        elif mode == 'real':
            self.exchange = ExchangeAdapter(api_key, api_secret, testnet=False, proxy=proxy)
        else:
            raise ValueError(f'Unknown mode: {mode}')

        self.execution = ExecutionEngine(self.exchange)
        self.monitor = Monitor()
        self.alert = TelegramAlert()
        self.health = AlphaHealthCenter()

        # State
        self.symbols = ['BTC', 'HYPE', 'ZEC']
        self.capital = 500
        self.daily_pnl = 0

    def run_cycle(self):
        """Run one complete trading cycle."""
        print(f'\n[{datetime.now().strftime("%H:%M:%S")}] Trading cycle [{self.mode}]')

        # 1. Alpha Engine: Generate signals
        print('  [1/6] Alpha Engine...')
        raw_signals = self.alpha.generate_signals(self.symbols)
        signal_map = {s.symbol: s for s in raw_signals}

        # Generate FLAT signals for symbols without signals
        positions = self.exchange.get_positions()
        signals = []
        for symbol in self.symbols:
            if symbol in signal_map:
                sig = signal_map[symbol]
                # Check if this is an exit signal (position exists but signal is opposite or FLAT)
                if symbol in positions:
                    pos = positions[symbol]
                    pos_side = 'long' if pos.get('side') == 'long' else 'short'
                    if (pos_side == 'long' and sig.direction == Direction.SHORT) or \
                       (pos_side == 'short' and sig.direction == Direction.LONG):
                        # Reversal - will be handled by OrderManager
                        pass
                signals.append(sig)
            else:
                # No signal - generate FLAT
                flat_signal = AlphaSignal(
                    symbol=symbol,
                    direction=Direction.FLAT,
                    score=0,
                    confidence=0,
                    reason='No signal',
                    alpha_name='oi_val_chg_24h',
                )
                signals.append(flat_signal)

        # Log all signals
        for sig in signals:
            self.monitor.log_signal(sig)
            if sig.direction != Direction.FLAT:
                print(f'    {sig.symbol}: {sig.direction.name} score={sig.score:.4f} conf={sig.confidence:.2f}')
                self.alert.signal(sig.symbol, sig.direction.name, sig.score, sig.confidence, sig.reason)
            else:
                print(f'    {sig.symbol}: FLAT')

        # Load prices for FLAT signal handling
        if self.mode == 'shadow':
            db_path = os.path.join(os.environ.get('XNLH_DATA_DIR', '.'), 'alpha_os.db')
            conn = sqlite3.connect(db_path)
            for symbol in self.symbols:
                cur = conn.execute(
                    'SELECT close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1',
                    (symbol,)
                )
                row = cur.fetchone()
                if row:
                    self.exchange.set_price(symbol, row[0])
            conn.close()

        # Handle FLAT signals - close positions
        flat_signals = [s for s in signals if s.direction == Direction.FLAT]
        for sig in flat_signals:
            if sig.symbol in positions:
                print(f'    Closing {sig.symbol} position (FLAT signal)')
                # Create exit order
                pos = positions[sig.symbol]
                exit_order = Order(
                    id=str(uuid.uuid4())[:8],
                    symbol=sig.symbol,
                    direction=Direction.FLAT,
                    order_type=OrderType.MARKET,
                    quantity=pos.get('quantity', 0),
                    price=None,
                    intent=None,
                )
                trade_info = self.exchange.submit_order(exit_order)
                if exit_order.status.value == 'filled':
                    self.monitor.log_order(exit_order)
                    if trade_info:
                        trade_record = TradeRecord(
                            id=str(uuid.uuid4())[:8],
                            symbol=trade_info['symbol'],
                            direction=Direction.LONG if trade_info['side'] == 'long' else Direction.SHORT,
                            alpha_name='oi_val_chg_24h',
                            entry_price=trade_info['entry_price'],
                            exit_price=trade_info['exit_price'],
                            quantity=trade_info['quantity'],
                            entry_time=datetime.fromisoformat(trade_info['entry_time']) if trade_info['entry_time'] else datetime.now(),
                            exit_time=datetime.now(),
                            exit_type=ExitType.SIGNAL,
                            pnl=trade_info['pnl'],
                            pnl_pct=trade_info['pnl_pct'],
                            fee_total=trade_info['fee'],
                            score=0,
                            confidence=0,
                            reason='FLAT signal',
                        )
                        self.monitor.log_trade(trade_record)
                        print(f'    {sig.symbol}: CLOSED pnl={trade_info["pnl"]:+.2f} ({trade_info["pnl_pct"]:+.2%})')
                        self.alert.trade_close(sig.symbol, trade_info['pnl'], trade_info['pnl_pct'], 'FLAT signal')

        # Filter to only non-FLAT signals for trading
        active_signals = [s for s in signals if s.direction != Direction.FLAT]
        if not active_signals:
            print('    No active signals')
            return

        signals = active_signals

        # 2. Portfolio Manager: Allocate weights
        print('  [2/6] Portfolio Manager...')
        targets = self.portfolio.allocate(signals, universe=self.symbols)
        for t in targets:
            print(f'    {t.symbol}: {t.direction.name} weight={t.weight:.1%}')

        # 3. Risk Controller: Approve/reject
        print('  [3/6] Risk Controller...')
        intents = self.risk.approve(targets, daily_pnl_pct=self.daily_pnl)
        for intent in intents:
            self.monitor.log_intent(intent)
            self.monitor.log_decision(
                alpha=intent.alpha_name,
                score=intent.score,
                weight=intent.weight,
                regime='unknown',
                risk='PASS',
                portfolio=f'{intent.direction.name} {intent.symbol}',
                reason=intent.reason,
                confidence=intent.confidence,
                mode=self.mode,
            )
            print(f'    {intent.symbol}: APPROVED weight={intent.weight:.1%}')

        if not intents:
            print('    All rejected')
            return

        # 4. Order Manager: Generate orders
        print('  [4/6] Order Manager...')
        current_prices = {}

        # Load prices from database (for shadow mode)
        if self.mode == 'shadow':
            db_path = os.path.join(os.environ.get('XNLH_DATA_DIR', '.'), 'alpha_os.db')
            conn = sqlite3.connect(db_path)
            for symbol in self.symbols:
                cur = conn.execute(
                    'SELECT open FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1',
                    (symbol,)
                )
                row = cur.fetchone()
                if row:
                    current_prices[symbol] = row[0]
                    if hasattr(self.exchange, 'set_price'):
                        self.exchange.set_price(symbol, row[0])
            conn.close()
        else:
            for symbol in self.symbols:
                price = self.exchange.get_price(f'{symbol}/USDT:USDT')
                if price:
                    current_prices[symbol] = price

        positions = self.exchange.get_positions()
        orders = []
        for intent in intents:
            price = current_prices.get(intent.symbol)
            if price:
                order = self.order_mgr.process_intent(intent, price, self.capital, positions)
                if order:
                    orders.append(order)
                    print(f'    {order.symbol}: {order.order_type.value} qty={order.quantity:.4f}')

        # 5. Execution Engine: Submit orders
        print('  [5/6] Execution Engine...')
        for order in orders:
            trade_info = self.exchange.submit_order(order)
            if order.status.value == 'filled':
                self.monitor.log_order(order)
                self.order_mgr.on_order_filled(order)
                print(f'    {order.symbol}: FILLED @ {order.filled_price:.2f}')
                self.alert.trade_open(order.symbol, order.direction.name, order.filled_price, order.filled_quantity)
                # Log completed trade if position was closed
                if trade_info:
                    trade_record = TradeRecord(
                        id=str(uuid.uuid4())[:8],
                        symbol=trade_info['symbol'],
                        direction=Direction.LONG if trade_info['side'] == 'long' else Direction.SHORT,
                        alpha_name='oi_val_chg_24h',
                        entry_price=trade_info['entry_price'],
                        exit_price=trade_info['exit_price'],
                        quantity=trade_info['quantity'],
                        entry_time=datetime.fromisoformat(trade_info['entry_time']) if trade_info['entry_time'] else datetime.now(),
                        exit_time=datetime.now(),
                        exit_type=ExitType.SIGNAL,
                        pnl=trade_info['pnl'],
                        pnl_pct=trade_info['pnl_pct'],
                        fee_total=trade_info['fee'],
                        score=order.intent.score,
                        confidence=order.intent.confidence,
                        reason=order.intent.reason,
                    )
                    self.monitor.log_trade(trade_record)
                    print(f'    {trade_info["symbol"]}: TRADE CLOSED pnl={trade_info["pnl"]:+.2f} ({trade_info["pnl_pct"]:+.2%})')
                    self.alert.trade_close(trade_info['symbol'], trade_info['pnl'], trade_info['pnl_pct'], 'signal')

        # 6. Monitor: Update equity
        print('  [6/6] Monitor...')
        positions = self.exchange.get_positions()
        balance = self.exchange.get_balance()
        equity = balance.get('total', self.capital)
        self.monitor.log_equity(equity, self.capital, len(positions))

    def check_exits(self):
        """Check all positions for TP/SL/Trail/Timeout exits."""
        positions = self.exchange.get_positions()
        if not positions:
            return

        # Load current prices
        current_prices = {}
        if self.mode == 'shadow':
            import sqlite3 as _sqlite3
            db_path = os.path.join(os.environ.get('XNLH_DATA_DIR', '.'), 'alpha_os.db')
            conn = _sqlite3.connect(db_path)
            for symbol in positions:
                cur = conn.execute(
                    'SELECT close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1',
                    (symbol,)
                )
                row = cur.fetchone()
                if row:
                    current_prices[symbol] = row[0]
                    self.exchange.set_price(symbol, row[0])
            conn.close()
        else:
            for symbol in positions:
                price = self.exchange.get_price(f'{symbol}/USDT:USDT')
                if price:
                    current_prices[symbol] = price

        exits = self.risk.check_position_exits(positions, current_prices)
        for exit_info in exits:
            symbol = exit_info['symbol']
            reason = exit_info['reason']
            pnl_pct = exit_info['pnl_pct']
            print(f'  EXIT {symbol}: {reason} (pnl={pnl_pct:+.2%})')

            pos = positions[symbol]
            pos_side = pos.get('side', 'long')
            qty = pos.get('quantity', 0)
            entry_price = pos.get('entry_price', 0)
            entry_time = pos.get('entry_time', '')

            # Create exit order
            exit_dir = Direction.SHORT if pos_side == 'long' else Direction.LONG
            order = Order(
                id=str(uuid.uuid4())[:8],
                symbol=symbol,
                direction=Direction.FLAT,
                order_type=OrderType.MARKET,
                quantity=qty,
                price=None,
                intent=None,
            )
            order.filled_price = current_prices.get(symbol, 0)
            order.filled_quantity = qty
            order.fee = qty * order.filled_price * 0.0007
            order.status = OrderStatus.FILLED
            order.exchange_order_id = f'shadow_exit_{len(self.exchange.orders)}'
            self.exchange.orders.append(order)

            # Remove position and update balance
            self.exchange.positions.pop(symbol, None)
            exit_price = order.filled_price
            if pos_side == 'long':
                pnl = (exit_price - entry_price) * qty
            else:
                pnl = (entry_price - exit_price) * qty
            self.exchange.balance['total'] += pnl - order.fee
            self.exchange.balance['free'] = self.exchange.balance['total']
            self.exchange._save_positions()

            # Log
            self.monitor.log_order(order)
            exit_type_map = {
                'fixed_sl': ExitType.STOP_LOSS,
                'trailing_sl': ExitType.TRAILING_SL,
                'take_profit': ExitType.TAKE_PROFIT,
                'timeout': ExitType.TIMEOUT,
            }
            trade_record = TradeRecord(
                id=str(uuid.uuid4())[:8],
                symbol=symbol,
                direction=Direction.LONG if pos_side == 'long' else Direction.SHORT,
                alpha_name='oi_val_chg_24h',
                entry_price=entry_price,
                exit_price=exit_price,
                quantity=qty,
                entry_time=datetime.fromisoformat(entry_time) if entry_time else datetime.now(),
                exit_time=datetime.now(),
                exit_type=exit_type_map.get(reason, ExitType.SIGNAL),
                pnl=pnl,
                pnl_pct=pnl_pct,
                fee_total=order.fee,
                score=0,
                confidence=0,
                reason=reason,
            )
            self.monitor.log_trade(trade_record)
            print(f'    {symbol}: CLOSED pnl={pnl:+.2f} ({pnl_pct:+.2%})')
            self.alert.trade_close(symbol, pnl, pnl_pct, reason)

    def send_daily_report(self):
        """Send daily performance report via Telegram."""
        try:
            db_path = os.path.join(os.environ.get('XNLH_DATA_DIR', '.'), 'trading_log.db')
            conn = sqlite3.connect(db_path)

            # Get today's equity
            today = datetime.now().strftime('%Y-%m-%d')
            equity_rows = conn.execute(
                "SELECT equity FROM equity WHERE ts LIKE ? ORDER BY ts DESC LIMIT 1",
                (f'{today}%',)
            ).fetchall()

            # Get today's trades
            trades_today = conn.execute(
                "SELECT COUNT(*) FROM trades WHERE ts LIKE ?",
                (f'{today}%',)
            ).fetchone()[0]

            # Get today's PnL
            pnl_today = conn.execute(
                "SELECT SUM(pnl) FROM trades WHERE ts LIKE ?",
                (f'{today}%',)
            ).fetchone()[0] or 0

            conn.close()

            # Current positions
            positions = self.exchange.get_positions()
            equity = equity_rows[0][0] if equity_rows else self.capital
            pnl_pct = pnl_today / self.capital if self.capital > 0 else 0

            self.alert.daily_report(
                equity=equity,
                pnl_pct=pnl_pct,
                positions=len(positions),
                trades_today=trades_today,
            )
            print(f'  Daily report sent (equity={equity:.2f}, pnl={pnl_pct:+.2%})')
        except Exception as e:
            print(f'  Daily report error: {e}')

    def run(self, interval=300):
        """Run trading loop."""
        print(f'Trading Engine starting (interval={interval}s)')
        print(f'Symbols: {self.symbols}')
        print(f'Capital: {self.capital} USDT')
        print('Press Ctrl+C to stop\n')

        last_report_day = None
        last_health_check = None

        while True:
            try:
                self.run_cycle()
                self.check_exits()

                # Health check every hour
                now = datetime.now()
                if last_health_check is None or (now - last_health_check).seconds >= 3600:
                    self.run_health_check()
                    last_health_check = now

                # Send daily report at 23:55
                if now.hour == 23 and now.minute >= 55 and last_report_day != now.day:
                    self.send_daily_report()
                    last_report_day = now.day

                time.sleep(interval)
            except KeyboardInterrupt:
                print('\nTrading Engine stopped.')
                break
            except Exception as e:
                print(f'  Error: {e}')
                self.alert.error(str(e))
                time.sleep(60)

    def run_health_check(self):
        """Run health checks and alert if issues found."""
        try:
            # Data freshness
            data_health = self.health.check_data_freshness()
            if data_health['overall'] != 'OK':
                self.alert.send(f'⚠️ Data Stale: {data_health["stale_count"]} items outdated')

            # Signal frequency
            freq_health = self.health.check_signal_frequency()
            if freq_health['overall'] != 'OK':
                self.alert.send(f'⚠️ Signal Frequency Abnormal: {freq_health["abnormal_count"]} symbols')

            # Alpha health
            alpha_health = self.health.check_alpha_health()
            if alpha_health['overall'] != 'Healthy':
                self.alert.send(f'⚠️ Alpha Health: {alpha_health["avg_health"]:.0f}/100 ({alpha_health["overall"]})')

            print(f'  Health check: Data={data_health["overall"]}, Freq={freq_health["overall"]}, Alpha={alpha_health["overall"]}')

        except Exception as e:
            print(f'  Health check error: {e}')

    def get_status(self) -> dict:
        """Get current engine status."""
        balance = self.exchange.get_balance()
        positions = self.exchange.get_positions()

        return {
            'capital': self.capital,
            'balance': balance,
            'positions': positions,
            'daily_pnl': self.daily_pnl,
        }
