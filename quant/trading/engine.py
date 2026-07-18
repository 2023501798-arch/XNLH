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
from typing import List, Optional

from trading.models import TradeIntent, Direction, AlphaSignal, TradeRecord, ExitType, Order, OrderType, OrderStatus, generate_trade_id
from trading.alpha_engine import AlphaEngine
from trading.portfolio import PortfolioManager
from trading.risk import RiskController
from trading.order_manager import OrderManager
from trading.exchange import ExchangeAdapter
from trading.monitor import Monitor
from trading.alert import TelegramAlert
from trading.health import AlphaHealthCenter

# New Safety and Reporting modules
from trading.strategy_config import config_manager
from trading.drawdown_monitor import DrawdownMonitor
from trading.snapshot import snapshot
from trading.event_log import event_log, EventType
from trading.daily_report import daily_report
from trading.db import get_connection
from trading.shadow_exchange import ShadowExchange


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

        self.monitor = Monitor()
        self.alert = TelegramAlert()
        self.health = AlphaHealthCenter()

        # 1. Load Strategy Config
        self.config_mgr = config_manager
        self.active_config = self.config_mgr.get_active_config()
        
        # Inject config values into state
        self.symbols = self.active_config.universe
        self.capital = 500
        self.daily_pnl = 0
        self.peak_prices = {}  # Trailing SL peak price tracking for real/paper modes
        self.last_signal_hour = None  # 整点信号锁

        # Inject Alpha Engine Parameters
        self.alpha.lookback = self.active_config.factor_params.get('lookback', 168)
        self.alpha.threshold = self.active_config.factor_params.get('threshold', 20)
        self.alpha.factor_name = self.active_config.factor

        # Inject Risk Controller Parameters
        self.risk.default_sl = self.active_config.risk_params.get('fixed_sl', 0.05)
        self.risk.default_tp = self.active_config.risk_params.get('take_profit', 0.05)
        self.risk.default_trailing = self.active_config.risk_params.get('trailing_sl', 0.04)
        self.risk.default_timeout = self.active_config.risk_params.get('max_hold_hours', 24)
        self.risk.max_positions = self.active_config.risk_params.get('max_positions', 3)
        
        # Inject Portfolio Weights
        if 'weights' in self.active_config.allocation_params:
            self.portfolio.FIXED_IC = self.active_config.allocation_params['weights']

        # Instantiate Drawdown Monitor
        self.drawdown_monitor = DrawdownMonitor()

        # Set safety parameters on real/paper exchange and initialize capital
        if mode in ['real', 'paper']:
            try:
                self.exchange.set_safe_leverage_and_margin_mode(self.symbols, leverage=1)
                # Fetch actual account balance at startup to avoid drawdown false alarm
                balance = self.exchange.get_balance()
                if balance and balance.get('total') is not None and balance.get('total') > 0:
                    self.capital = balance['total']
                    self.drawdown_monitor.peak_equity = self.capital
                    print(f"  [Engine] Initialized capital to actual Binance equity at startup: {self.capital:.2f} USDT")
            except Exception as e:
                print(f"  [Engine] Warning: Startup balance check or leverage setup failed: {e}")
        else:
            # Shadow mode: load last saved capital from database to continue from previous state
            try:
                with get_connection("trading_log.db") as conn:
                    conn.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value REAL)")
                    row = conn.execute("SELECT value FROM shadow_state WHERE key='capital'").fetchone()
                    if row and row[0] > 0:
                        self.capital = row[0]
                        self.drawdown_monitor.peak_equity = self.capital
                        print(f"  [Engine] Loaded previous shadow capital from database at startup: {self.capital:.2f} USDT")
            except Exception as e:
                print(f"  [Engine] Warning: Failed to load previous shadow capital at startup: {e}")

    def _get_active_trade_id(self, symbol: str) -> str:
        try:
            with get_connection("trading_log.db") as conn:
                row = conn.execute(
                    "SELECT trade_id FROM orders WHERE symbol=? ORDER BY created_at DESC LIMIT 1",
                    (symbol,)
                ).fetchone()
            if row and row[0]:
                return row[0]
        except Exception as e:
            print(f"  Warning: Failed to fetch active trade_id for {symbol}: {e}")
        return f"EXIT_{symbol}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    def _get_active_position_entry_time(self, symbol: str) -> Optional[str]:
        """Get the entry time of the active trade for a symbol from the database."""
        try:
            active_id = self._get_active_trade_id(symbol)
            if active_id and not active_id.startswith("EXIT_"):
                with get_connection("trading_log.db") as conn:
                    row = conn.execute(
                        "SELECT created_at FROM orders WHERE trade_id=? AND direction != 'FLAT' ORDER BY created_at DESC LIMIT 1",
                        (active_id,)
                    ).fetchone()
                    if row:
                        return row[0]
        except Exception as e:
            print(f"  [Engine] Warning: Failed to fetch entry time for {symbol}: {e}")
        return None

    def _get_daily_pnl_pct(self) -> float:
        """Calculate daily PnL percentage based on equity since midnight."""
        try:
            # Find the first equity entry recorded today (since midnight local time)
            today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            with get_connection("trading_log.db") as conn:
                row = conn.execute(
                    "SELECT equity FROM equity WHERE ts >= ? ORDER BY ts ASC LIMIT 1",
                    (today_start,)
                ).fetchone()
            
            if row and row[0] > 0:
                start_equity = row[0]
                return (self.capital - start_equity) / start_equity
        except Exception as e:
            print(f"  [Engine] Warning calculating daily PnL: {e}")
        return 0.0

    def run_cycle(self):
        """Run one complete trading cycle."""
        # Update daily PnL
        self.daily_pnl = self._get_daily_pnl_pct()

        # 0. Check drawdown and enforce kill switch
        daily_pnl_pct = self.daily_pnl
        health_score = 100
        try:
            health_data = self.health.check_alpha_health()
            health_score = health_data.get('avg_health', 100)
        except Exception as e:
            print(f"  [Engine] Warning checking health score: {e}")
            
        dd_state = self.drawdown_monitor.check_drawdown(self.capital, daily_pnl_pct=daily_pnl_pct, health_score=health_score)
        if dd_state.should_stop:
            print(f"🚨 KILL SWITCH ACTIVE: {dd_state.stop_reason}")
            self.alert.error(f"实盘交易熔断挂起！原因: {dd_state.stop_reason}")
            event_log.log(EventType.CIRCUIT_BREAKER, data={'reason': dd_state.stop_reason})
            # NOTE: Returning early here only skips signal generation and entry order submission.
            # check_exits() is called independently in the main run() loop, meaning active positions 
            # will still be monitored and exited for risk management (TP/SL) even under circuit breaker.
            return

        # 0.1 Check hourly signal lock
        latest_ts = None
        try:
            with get_connection("alpha_os.db") as conn:
                row = conn.execute("SELECT MAX(ts) FROM ohlcv_1h").fetchone()
            if row:
                latest_ts = row[0]
        except Exception as e:
            print(f'  [Engine] Error checking latest K-line timestamp: {e}')

        # If it's already processed, skip signal generation
        if latest_ts and self.last_signal_hour == latest_ts:
            print(f'  [Alpha Engine] Hour {latest_ts} already processed. Skipping signal generation (checking exits only).')
            return

        print(f'\n[{datetime.now().strftime("%H:%M:%S")}] Trading cycle [{self.mode}] - Processing New Hour: {latest_ts}')

        # Update capital from Binance balance before order sizing
        balance = self.exchange.get_balance()
        if balance and balance.get('total') is not None and balance.get('total') > 0:
            self.capital = balance['total']
            print(f'  [Engine] Updated capital to actual Binance equity: {self.capital:.2f} USDT')
            event_log.log(EventType.CAPITAL_UPDATED, data={'capital': self.capital})

        if latest_ts:
            self.last_signal_hour = latest_ts

        # 1. Alpha Engine: Generate signals
        print('  [1/6] Alpha Engine...')
        raw_signals = self.alpha.generate_signals(self.symbols)
        signal_map = {s.symbol: s for s in raw_signals}

        # Generate FLAT signals for symbols without signals
        positions = self.exchange.get_positions()
        if positions is None:
            print('  [Engine] CRITICAL: Positions API returned None. Aborting cycle for safety.')
            return
        signals = []
        for symbol in self.symbols:
            if symbol in signal_map:
                sig = signal_map[symbol]
                # Generate trade_id for non-FLAT signals
                if sig.direction != Direction.FLAT:
                    sig.trade_id = generate_trade_id(symbol, sig.direction)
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
                event_log.signal_generated(
                    trade_id=sig.trade_id,
                    symbol=sig.symbol,
                    direction=sig.direction.name,
                    score=sig.score,
                    confidence=sig.confidence,
                    reason=sig.reason
                )
            else:
                print(f'    {sig.symbol}: FLAT')

        # Load prices for FLAT signal handling
        if self.mode == 'shadow':
            with get_connection("alpha_os.db") as conn:
                for symbol in self.symbols:
                    cur = conn.execute(
                        'SELECT close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1',
                        (symbol,)
                    )
                    row = cur.fetchone()
                    if row:
                        self.exchange.set_price(symbol, row[0])

        # Handle FLAT signals - close positions
        flat_signals = [s for s in signals if s.direction == Direction.FLAT]
        for sig in flat_signals:
            if sig.symbol in positions:
                print(f'    Closing {sig.symbol} position (FLAT signal)')
                # Create exit order
                pos = positions[sig.symbol]
                active_id = self._get_active_trade_id(sig.symbol)
                
                exit_order = Order(
                    id=str(uuid.uuid4())[:8],
                    symbol=sig.symbol,
                    direction=Direction.FLAT,
                    order_type=OrderType.MARKET,
                    quantity=pos.get('quantity', 0),
                    price=None,
                    intent=None,
                )
                exit_order.trade_id = active_id
                
                # Log Event ORDER_SUBMITTED
                event_log.order_submitted(
                    active_id,
                    sig.symbol,
                    exit_order.id,
                    Direction.FLAT.name,
                    exit_order.quantity,
                    None
                )
                
                trade_info = self.exchange.submit_order(exit_order)
                if exit_order.status.value == 'filled':
                    if self.mode in ['real', 'paper']:
                        self.exchange.cancel_all_orders(sig.symbol)
                    self.monitor.log_order(exit_order)
                    # Log Event ORDER_FILLED
                    event_log.order_filled(
                        active_id,
                        sig.symbol,
                        exit_order.id,
                        exit_order.filled_price,
                        exit_order.filled_quantity,
                        exit_order.fee
                    )
                    
                    if trade_info:
                        entry_time_str = trade_info.get('entry_time', '')
                        trade_record = TradeRecord(
                            id=str(uuid.uuid4())[:8],
                            symbol=trade_info['symbol'],
                            direction=Direction.LONG if trade_info['side'] == 'long' else Direction.SHORT,
                            alpha_name='oi_val_chg_24h',
                            entry_price=trade_info['entry_price'],
                            exit_price=trade_info['exit_price'],
                            quantity=trade_info['quantity'],
                            entry_time=datetime.fromisoformat(entry_time_str) if entry_time_str else datetime.now(),
                            exit_time=datetime.now(),
                            exit_type=ExitType.SIGNAL,
                            pnl=trade_info['pnl'],
                            pnl_pct=trade_info['pnl_pct'],
                            fee_total=trade_info['fee'],
                            score=0,
                            confidence=0,
                            reason='FLAT signal',
                        )
                        trade_record.trade_id = active_id
                        self.monitor.log_trade(trade_record)
                        
                        # Log Event POSITION_CLOSED
                        event_log.position_closed(
                            active_id,
                            sig.symbol,
                            trade_record.exit_price,
                            trade_record.pnl,
                            trade_record.pnl_pct,
                            'signal'
                        )
                        
                        # Save DataSnapshot Exit
                        try:
                            hold_hours = (datetime.now() - datetime.fromisoformat(entry_time_str)).total_seconds() / 3600 if entry_time_str else 0
                            snapshot.save_exit_snapshot(
                                trade_id=active_id,
                                symbol=sig.symbol,
                                exit_price=trade_record.exit_price,
                                exit_type='signal',
                                pnl=trade_record.pnl,
                                pnl_pct=trade_record.pnl_pct,
                                hold_hours=hold_hours
                            )
                        except Exception as e:
                            print(f"  [Engine] Snapshot exit error: {e}")
                            
                        print(f'    {sig.symbol}: CLOSED pnl={trade_info["pnl"]:+.2f} ({trade_info["pnl_pct"]:+.2%})')
                        self.alert.trade_close(sig.symbol, trade_info['pnl'], trade_info['pnl_pct'], 'FLAT signal')

        # Filter to only non-FLAT signals for trading
        active_signals = [s for s in signals if s.direction != Direction.FLAT]
        if active_signals:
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
                # Match trade_id from active signals
                for sig in signals:
                    if sig.symbol == intent.symbol:
                        intent.trade_id = sig.trade_id
                        break
                        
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
                event_log.signal_approved(
                    intent.trade_id,
                    intent.symbol,
                    intent.weight
                )

            if intents:
                # 4. Order Manager: Generate orders
                print('  [4/6] Order Manager...')
                current_prices = {}

                # Load prices from database (for shadow mode)
                if self.mode == 'shadow':
                    with get_connection("alpha_os.db") as conn:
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

                if orders:
                    # 5. Execution Engine: Submit orders
                    print('  [5/6] Execution Engine...')
                    for order in orders:
                        order.trade_id = order.intent.trade_id if order.intent else ''
                        # Log ORDER_SUBMITTED
                        event_log.order_submitted(
                            order.trade_id,
                            order.symbol,
                            order.id,
                            order.direction.name,
                            order.quantity,
                            order.price
                        )
                        
                        trade_info = self.exchange.submit_order(order)
                        if order.status.value == 'filled':
                            self.monitor.log_order(order)
                            self.order_mgr.on_order_filled(order)
                            print(f'    {order.symbol}: FILLED @ {order.filled_price:.2f}')
                            self.alert.trade_open(order.symbol, order.direction.name, order.filled_price, order.filled_quantity)
                            
                            # Log ORDER_FILLED
                            event_log.order_filled(
                                order.trade_id,
                                order.symbol,
                                order.id,
                                order.filled_price,
                                order.filled_quantity,
                                order.fee
                            )
                            
                            # Log Event POSITION_OPENED (if opening or reversing to a new position)
                            if order.direction != Direction.FLAT:
                                event_log.position_opened(
                                    order.trade_id,
                                    order.symbol,
                                    order.direction.name,
                                    order.filled_price,
                                    order.filled_quantity
                                )
                                
                                # Submit exchange-hosted Stop Loss for real/paper modes
                                if self.mode in ['real', 'paper']:
                                    try:
                                        sl_pct = order.intent.stop_loss if (order.intent and order.intent.stop_loss) else self.risk.default_sl
                                        sl_side = 'sell' if order.direction == Direction.LONG else 'buy'
                                        sl_price = order.filled_price * (1 - sl_pct) if order.direction == Direction.LONG else order.filled_price * (1 + sl_pct)
                                        print(f"    [Engine] Submitting exchange-hosted Stop Loss for {order.symbol} at {sl_price:.4f}...")
                                        sl_id = self.exchange.submit_stop_loss(order.symbol, sl_side, order.filled_quantity, sl_price)
                                        if sl_id:
                                            print(f"    [Engine] Exchange Stop Loss order set successfully: {sl_id}")
                                        else:
                                            print(f"    [Engine] CRITICAL: Failed to submit Exchange Stop Loss order for {order.symbol}!")
                                            self.alert.error(f"🚨 交易所挂单止损失败！标的: {order.symbol}")
                                    except Exception as e:
                                        print(f"    [Engine] Exchange Stop Loss submission error: {e}")
                            
                            # Save DataSnapshot Position
                            try:
                                snapshot.save_position_snapshot(
                                    trade_id=order.trade_id,
                                    symbol=order.symbol,
                                    direction=order.direction.name,
                                    entry_price=order.filled_price,
                                    quantity=order.filled_quantity,
                                    stop_loss=order.intent.stop_loss if order.intent else 0.05,
                                    take_profit=order.intent.take_profit if order.intent else 0.05,
                                    trailing_sl=order.intent.trailing_sl if order.intent else 0.04,
                                    max_hold_hours=order.intent.timeout_hours if order.intent else 24
                                )
                            except Exception as e:
                                print(f"  [Engine] Snapshot position error: {e}")
                            
                            # Log completed trade if position was closed
                            if trade_info:
                                entry_time_str = trade_info.get('entry_time', '')
                                trade_record = TradeRecord(
                                    id=str(uuid.uuid4())[:8],
                                    symbol=trade_info['symbol'],
                                    direction=Direction.LONG if trade_info['side'] == 'long' else Direction.SHORT,
                                    alpha_name='oi_val_chg_24h',
                                    entry_price=trade_info['entry_price'],
                                    exit_price=trade_info['exit_price'],
                                    quantity=trade_info['quantity'],
                                    entry_time=datetime.fromisoformat(entry_time_str) if entry_time_str else datetime.now(),
                                    exit_time=datetime.now(),
                                    exit_type=ExitType.SIGNAL,
                                    pnl=trade_info['pnl'],
                                    pnl_pct=trade_info['pnl_pct'],
                                    fee_total=trade_info['fee'],
                                    score=order.intent.score if order.intent else 0,
                                    confidence=order.intent.confidence if order.intent else 0,
                                    reason=order.intent.reason if order.intent else 'Closed',
                                )
                                trade_record.trade_id = order.trade_id
                                self.monitor.log_trade(trade_record)
                                print(f'    {trade_info["symbol"]}: TRADE CLOSED pnl={trade_info["pnl"]:+.2f} ({trade_info["pnl_pct"]:+.2%})')
                                self.alert.trade_close(trade_info['symbol'], trade_info['pnl'], trade_info['pnl_pct'], 'signal')
                                
                                # Log POSITION_CLOSED
                                event_log.position_closed(
                                    order.trade_id,
                                    trade_info['symbol'],
                                    trade_record.exit_price,
                                    trade_record.pnl,
                                    trade_record.pnl_pct,
                                    'signal'
                                )
                                
                                # Save DataSnapshot Exit
                                try:
                                    hold_hours = (datetime.now() - datetime.fromisoformat(entry_time_str)).total_seconds() / 3600 if entry_time_str else 0
                                    snapshot.save_exit_snapshot(
                                        trade_id=order.trade_id,
                                        symbol=trade_info['symbol'],
                                        exit_price=trade_record.exit_price,
                                        exit_type='signal',
                                        pnl=trade_record.pnl,
                                        pnl_pct=trade_record.pnl_pct,
                                        hold_hours=hold_hours
                                    )
                                except Exception as e:
                                    print(f"  [Engine] Snapshot exit error: {e}")
                        else:
                            event_log.order_failed(order.trade_id, order.symbol, 'Order execution failed on exchange')
                else:
                    print('    No orders generated')
            else:
                print('    All signals rejected by risk manager')
        else:
            print('    No active signals')

        # 6. Monitor: Update equity
        print('  [6/6] Monitor...')
        positions = self.exchange.get_positions()
        balance = self.exchange.get_balance()
        equity = balance.get('total', self.capital)
        self.monitor.log_equity(equity, self.capital, len(positions))

        # Sync real positions to shadow_positions table for dashboard display
        if self.mode != 'shadow':
            try:
                with get_connection("trading_log.db") as conn:
                    conn.execute('DELETE FROM shadow_positions')
                    for sym, pos in positions.items():
                        conn.execute('INSERT OR REPLACE INTO shadow_positions VALUES (?,?,?,?,?,?)',
                            (sym, pos.get('side'), pos.get('quantity', 0),
                             pos.get('entry_price', 0), datetime.now().isoformat(),
                             pos.get('unrealized_pnl', 0)))
                    conn.execute('INSERT OR REPLACE INTO shadow_state VALUES (?,?)',
                        ('capital', equity))
            except Exception as e:
                print(f'  [Monitor] Error syncing real positions to DB: {e}')

    def _reconcile_fallback_exit(self, symbol: str):
        """Fallback logging when we cannot fetch the exit trade from exchange."""
        try:
            active_id = self._get_active_trade_id(symbol)
            entry_price = 0
            entry_time_str = ''
            pos_side = 'long'
            with get_connection("trading_log.db") as conn:
                row = conn.execute(
                    "SELECT entry_price, created_at, direction FROM orders WHERE trade_id=? AND direction != 'FLAT' ORDER BY created_at DESC LIMIT 1",
                    (active_id,)
                ).fetchone()
                if row:
                    entry_price = row[0]
                    entry_time_str = row[1]
                    pos_side = 'long' if row[2] == 'LONG' else 'short'

            exit_price = entry_price if entry_price > 0 else 0
            trade_record = TradeRecord(
                id=str(uuid.uuid4())[:8],
                symbol=symbol,
                direction=Direction.LONG if pos_side == 'long' else Direction.SHORT,
                alpha_name='oi_val_chg_24h',
                entry_price=entry_price,
                exit_price=exit_price,
                quantity=0.0,
                entry_time=datetime.fromisoformat(entry_time_str) if entry_time_str else datetime.now(),
                exit_time=datetime.now(),
                exit_type=ExitType.STOP_LOSS,
                pnl=0.0,
                pnl_pct=0.0,
                fee_total=0.0,
                score=0,
                confidence=0,
                reason='Closed externally (Fallback logged)',
            )
            trade_record.trade_id = active_id
            self.monitor.log_trade(trade_record)
            
            event_log.position_closed(active_id, symbol, exit_price, 0.0, 0.0, 'external')
            self.alert.trade_close(symbol, 0.0, 0.0, 'Closed externally (Fallback)')
        except Exception as e:
            print(f"  [Reconcile Fallback] Error: {e}")

    def _reconcile_external_exit(self, symbol: str):
        """Reconcile an external exit (like exchange-hosted Stop Loss) by fetching trades from exchange and logging to DB."""
        try:
            # 1. Fetch recent trades from exchange for this symbol
            ccxt_symbol = self.exchange._ccxt_symbol(symbol)
            trades = self.exchange.exchange.fetch_my_trades(ccxt_symbol, limit=5)
            if not trades:
                print(f"  [Reconcile] No trades found on exchange for {symbol}. Using fallback logging.")
                self._reconcile_fallback_exit(symbol)
                return

            # Sort trades by timestamp descending to find the last exit trade
            trades = sorted(trades, key=lambda t: t.get('timestamp', 0), reverse=True)
            exit_trade = trades[0]

            exit_price = exit_trade.get('price', 0)
            qty = exit_trade.get('amount', 0)
            fee = exit_trade.get('fee', {}).get('cost', 0)
            exit_time_ms = exit_trade.get('timestamp')
            exit_time = datetime.fromtimestamp(exit_time_ms / 1000) if exit_time_ms else datetime.now()

            # Retrieve active trade metadata from database
            active_id = self._get_active_trade_id(symbol)
            entry_price = 0
            entry_time_str = ''
            pos_side = 'long'
            
            with get_connection("trading_log.db") as conn:
                row = conn.execute(
                    "SELECT entry_price, created_at, direction FROM orders WHERE trade_id=? AND direction != 'FLAT' ORDER BY created_at DESC LIMIT 1",
                    (active_id,)
                ).fetchone()
                if row:
                    entry_price = row[0]
                    entry_time_str = row[1]
                    pos_side = 'long' if row[2] == 'LONG' else 'short'

            # Calculate PnL
            if entry_price > 0 and qty > 0:
                if pos_side == 'long':
                    pnl = (exit_price - entry_price) * qty
                    pnl_pct = (exit_price / entry_price) - 1
                else:
                    pnl = (entry_price - exit_price) * qty
                    pnl_pct = 1 - (exit_price / entry_price)
            else:
                pnl = 0
                pnl_pct = 0

            pnl -= fee

            # Generate completed TradeRecord
            trade_record = TradeRecord(
                id=str(uuid.uuid4())[:8],
                symbol=symbol,
                direction=Direction.LONG if pos_side == 'long' else Direction.SHORT,
                alpha_name='oi_val_chg_24h',
                entry_price=entry_price if entry_price > 0 else exit_price,
                exit_price=exit_price,
                quantity=qty,
                entry_time=datetime.fromisoformat(entry_time_str) if entry_time_str else exit_time,
                exit_time=exit_time,
                exit_type=ExitType.STOP_LOSS,
                pnl=pnl,
                pnl_pct=pnl_pct,
                fee_total=fee,
                score=0,
                confidence=0,
                reason='Exchange Stop Loss Triggered',
            )
            trade_record.trade_id = active_id

            # Save to Database
            self.monitor.log_trade(trade_record)

            # Log events
            event_log.log(EventType.STOP_LOSS_TRIGGERED, trade_id=active_id, symbol=symbol, data={'pnl': pnl, 'pnl_pct': pnl_pct})
            event_log.position_closed(
                active_id,
                symbol,
                exit_price,
                pnl,
                pnl_pct,
                'fixed_sl'
            )

            # Save exit snapshot
            try:
                hold_hours = (exit_time - datetime.fromisoformat(entry_time_str)).total_seconds() / 3600 if entry_time_str else 0
                snapshot.save_exit_snapshot(
                    trade_id=active_id,
                    symbol=symbol,
                    exit_price=exit_price,
                    exit_type='fixed_sl',
                    pnl=pnl,
                    pnl_pct=pnl_pct,
                    hold_hours=hold_hours
                )
            except Exception as e:
                print(f"  [Reconcile] Snapshot exit error: {e}")

            # Send Telegram Alert
            self.alert.trade_close(symbol, pnl, pnl_pct, 'Exchange Stop Loss Triggered')
            print(f"  [Reconcile] Success: Reconciled trade {active_id} for {symbol} (PnL: {pnl:+.2f} USDT, {pnl_pct:+.2%})")

        except Exception as e:
            print(f"  [Reconcile] Error during external trade reconciliation: {e}")
            self._reconcile_fallback_exit(symbol)

        finally:
            # Clean up peak price tracker for this symbol
            self.peak_prices.pop(symbol, None)

    def check_exits(self):
        """Check all positions for TP/SL/Trail/Timeout exits."""
        positions = self.exchange.get_positions()
        if positions is None:
            print('  [Engine] CRITICAL: Positions API returned None. Aborting exit check for safety.')
            return

        # 1. Reconciliation: Check if any locally tracked position has been closed on the exchange
        if self.mode in ['real', 'paper']:
            for symbol in list(self.peak_prices.keys()):
                if symbol not in positions:
                    # Position was closed externally!
                    print(f"  [Engine] Position {symbol} was closed externally (likely Stop Loss triggered on exchange). Reconciling...")
                    self._reconcile_external_exit(symbol)

        if not positions:
            self.peak_prices.clear()
            return

        # Load current prices
        current_prices = {}
        if self.mode == 'shadow':
            with get_connection("alpha_os.db") as conn:
                for symbol in positions:
                    cur = conn.execute(
                        'SELECT close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1',
                        (symbol,)
                    )
                    row = cur.fetchone()
                    if row:
                        current_prices[symbol] = row[0]
                        self.exchange.set_price(symbol, row[0])
        else:
            for symbol in positions:
                price = self.exchange.get_price(f'{symbol}/USDT:USDT')
                if price:
                    current_prices[symbol] = price

        # Feed tracked peak prices to positions before checking exits
        for symbol, pos in positions.items():
            if symbol in self.peak_prices:
                pos['peak_price'] = self.peak_prices[symbol]
            else:
                pos['peak_price'] = pos.get('entry_price', current_prices.get(symbol, 0))
                self.peak_prices[symbol] = pos['peak_price']
            
            # Feed entry time from database in real/paper modes to enable max hold time exits
            if self.mode != 'shadow':
                entry_time = self._get_active_position_entry_time(symbol)
                if entry_time:
                    pos['entry_time'] = entry_time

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
            active_id = self._get_active_trade_id(symbol)
            
            order = Order(
                id=str(uuid.uuid4())[:8],
                symbol=symbol,
                direction=exit_dir,
                order_type=OrderType.MARKET,
                quantity=qty,
                price=None,
                intent=None,
            )
            order.trade_id = active_id

            # Log ORDER_SUBMITTED
            event_log.order_submitted(
                active_id,
                symbol,
                order.id,
                exit_dir.name,
                qty,
                None
            )

            if self.mode == 'shadow':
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
            else:
                # Real / paper mode exit order submission
                success = self.exchange.submit_order(order)
                if order.status == OrderStatus.FILLED:
                    if self.mode in ['real', 'paper']:
                        self.exchange.cancel_all_orders(symbol)
                    exit_price = order.filled_price
                    if pos_side == 'long':
                        pnl = (exit_price - entry_price) * qty
                    else:
                        pnl = (entry_price - exit_price) * qty
                else:
                    print(f'    Failed to fill exit order for {symbol} on exchange!')
                    event_log.order_failed(active_id, symbol, 'Failed to fill exit order')
                    continue

            # Log ORDER_FILLED
            event_log.order_filled(
                active_id,
                symbol,
                order.id,
                order.filled_price,
                order.filled_quantity,
                order.fee
            )

            # Log
            self.monitor.log_order(order)
            exit_type_map = {
                'fixed_sl': ExitType.STOP_LOSS,
                'trailing_sl': ExitType.TRAILING_SL,
                'take_profit': ExitType.TAKE_PROFIT,
                'timeout': ExitType.TIMEOUT,
            }
            
            # Map EventType for structured log
            event_type_map = {
                'fixed_sl': EventType.STOP_LOSS_TRIGGERED,
                'trailing_sl': EventType.TRAILING_SL_TRIGGERED,
                'take_profit': EventType.TAKE_PROFIT_TRIGGERED,
                'timeout': EventType.TIMEOUT_TRIGGERED,
            }
            evt_type = event_type_map.get(reason, EventType.SIGNAL_EXIT_TRIGGERED)
            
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
            trade_record.trade_id = active_id
            self.monitor.log_trade(trade_record)
            
            # Log POSITION_CLOSED and trigger exit event
            event_log.log(evt_type, trade_id=active_id, symbol=symbol, data={'pnl': pnl, 'pnl_pct': pnl_pct})
            event_log.position_closed(
                active_id,
                symbol,
                exit_price,
                pnl,
                pnl_pct,
                reason
            )
            
            # Save DataSnapshot Exit
            try:
                hold_hours = (datetime.now() - datetime.fromisoformat(entry_time)).total_seconds() / 3600 if entry_time else 0
                snapshot.save_exit_snapshot(
                    trade_id=active_id,
                    symbol=symbol,
                    exit_price=exit_price,
                    exit_type=reason,
                    pnl=pnl,
                    pnl_pct=pnl_pct,
                    hold_hours=hold_hours
                )
            except Exception as e:
                print(f"  [Engine] Snapshot exit error: {e}")
                
            print(f'    {symbol}: CLOSED pnl={pnl:+.2f} ({pnl_pct:+.2%})')
            self.alert.trade_close(symbol, pnl, pnl_pct, reason)

        # Update peak prices in memory from positions modified in check_position_exits
        for symbol, pos in positions.items():
            if 'peak_price' in pos:
                self.peak_prices[symbol] = pos['peak_price']
                
        # Clean up exited positions
        for symbol in list(self.peak_prices.keys()):
            if symbol not in positions:
                del self.peak_prices[symbol]

    def send_daily_report(self):
        """Send daily performance report via Telegram using the new DailyReportGenerator."""
        try:
            metrics = daily_report.generate_report()
            msg = daily_report.format_report(metrics)
            self.alert.send(msg)
            print(f'  [Engine] Daily report sent (equity={metrics.equity:.2f}, pnl={metrics.pnl_pct:+.2%})')
            event_log.log(EventType.HEALTH_CHECK, data={'daily_pnl_pct': metrics.pnl_pct})
        except Exception as e:
            print(f'  [Engine] Daily report error: {e}')

    def run(self, interval=300):
        """Run trading loop."""
        print(f'Trading Engine starting (interval={interval}s)')
        print(f'Symbols: {self.symbols}')
        print(f'Capital: {self.capital} USDT')
        print('Press Ctrl+C to stop\n')

        event_log.log(EventType.ENGINE_STARTED, data={'interval': interval, 'capital': self.capital})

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
                event_log.log(EventType.ENGINE_STOPPED)
                break
            except Exception as e:
                print(f'  Error: {e}')
                self.alert.error(str(e))
                event_log.log(EventType.API_FAILED, data={'error': str(e)})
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
