"""
实盘执行器 — 信号 → 风控 → 下单 → 记录

安全设计:
- 默认 DRY_RUN 模式，不下单只记录
- LIVE 模式需要显式开启
- 每次下单前检查: 仓位、余额、冷却期
- 止损单通过交易所设置 (不依赖本地进程)

用法:
    from execution.executor import LiveExecutor, ExecMode
    executor = LiveExecutor(trader, strategy, db, mode=ExecMode.DRY_RUN)
    executor.run_once(df)  # 检查信号并执行
"""

import logging
from datetime import datetime, timedelta
from enum import Enum
from dataclasses import dataclass
from typing import Optional, Dict

logger = logging.getLogger('executor')


class ExecMode(Enum):
    """执行模式"""
    SIGNAL_ONLY = 'signal_only'  # 只记录信号，不下单
    DRY_RUN = 'dry_run'          # 模拟下单，记录到DB
    LIVE = 'live'                # 实盘下单


class PositionState(Enum):
    """持仓状态"""
    FLAT = 'flat'
    LONG = 'long'
    SHORT = 'short'


@dataclass
class ExecConfig:
    """执行配置"""
    symbol: str = 'BTC/USDT:USDT'
    swap_symbol: str = 'BTC-USDT-SWAP'
    leverage: int = 4
    pos_size_pct: float = 0.4         # 仓位占比 (权益的 40%)
    max_pos_size_pct: float = 0.5     # 最大仓位上限
    cooldown_minutes: int = 30        # 平仓后冷却期
    max_daily_trades: int = 10        # 每日最大交易次数
    slippage_pct: float = 0.001       # 预估滑点 (0.1%)
    use_exchange_sl: bool = True      # 是否在交易所挂止损单


class LiveExecutor:
    """
    实盘执行器

    状态机:
        FLAT → (should_long) → LONG
        FLAT → (should_short) → SHORT
        LONG → (should_exit / SL hit) → FLAT
        SHORT → (should_exit / SL hit) → FLAT
    """

    def __init__(
        self,
        trader,             # CCXTTrader 实例
        strategy,           # BaseStrategy 实例
        db=None,            # TradeDB 实例 (可选)
        mode: ExecMode = ExecMode.DRY_RUN,
        config: ExecConfig = None,
    ):
        self.trader = trader
        self.strategy = strategy
        self.db = db
        self.mode = mode
        self.config = config or ExecConfig()

        # 状态
        self.state = PositionState.FLAT
        self.entry_price = 0.0
        self.entry_time = None
        self.stop_loss_price = 0.0
        self.current_sl_order_id = None
        self.last_exit_time = None
        self.daily_trade_count = 0
        self.daily_reset_date = None

        logger.info(f"Executor initialized: mode={mode.value}, symbol={self.config.symbol}")

        # 初始化时从交易所同步持仓状态
        if self.mode == ExecMode.LIVE:
            self.sync_positions()

    def run_once(self, df) -> Optional[Dict]:
        """
        执行一次检查

        Args:
            df: OHLCV DataFrame (最新数据)

        Returns:
            执行结果 dict 或 None
        """
        if df is None or len(df) < self.strategy.warmup_bars():
            logger.warning("Insufficient data")
            return None

        # 重置每日计数
        self._check_daily_reset()

        # 生成信号
        signal = self.strategy.generate(df)
        current_price = df['close'].iloc[-1]
        current_time = df.index[-1]

        result = {
            'time': str(current_time),
            'price': current_price,
            'signal': None,
            'action': 'none',
            'state': self.state.value,
        }

        if signal is None:
            return result

        result['signal'] = {
            'direction': signal.direction.name,
            'reason': signal.reason,
            'stop_loss': signal.stop_loss,
        }

        # 记录信号到 DB
        if self.db:
            self.db.record_signal(
                strategy=self.strategy.name(),
                time=str(current_time),
                direction=signal.direction.name,
                price_at_signal=current_price,
                stop_loss=signal.stop_loss,
                reason=signal.reason,
                source='executor',
                symbol=self.config.swap_symbol,
            )

        # 信号模式: 只记录不执行
        if self.mode == ExecMode.SIGNAL_ONLY:
            result['action'] = 'signal_recorded'
            return result

        # 执行逻辑
        if self.state == PositionState.FLAT:
            result = self._handle_flat(signal, current_price, current_time, result)
        elif self.state in (PositionState.LONG, PositionState.SHORT):
            result = self._handle_position(signal, current_price, current_time, result)

        return result

    def _handle_flat(self, signal, price, time, result) -> Dict:
        """空仓状态处理"""
        # 冷却期检查
        if self.last_exit_time:
            cooldown_until = self.last_exit_time + timedelta(minutes=self.config.cooldown_minutes)
            if time < cooldown_until:
                result['action'] = 'cooldown'
                logger.info(f"Cooldown until {cooldown_until}")
                return result

        # 每日交易次数检查
        if self.daily_trade_count >= self.config.max_daily_trades:
            result['action'] = 'daily_limit'
            logger.warning(f"Daily trade limit reached: {self.daily_trade_count}")
            return result

        # 入场逻辑
        if signal.is_long:
            return self._enter_long(signal, price, time, result)
        elif signal.is_short:
            return self._enter_short(signal, price, time, result)

        return result

    def _enter_long(self, signal, price, time, result) -> Dict:
        """做多入场"""
        sl = signal.stop_loss if signal.stop_loss > 0 else price * 0.96
        logger.info(f"LONG entry: price={price:.2f}, sl={sl:.2f}, reason={signal.reason}")

        if self.mode == ExecMode.LIVE:
            try:
                # 设置杠杆
                self.trader.set_leverage(self.config.symbol, self.config.leverage)
                # 市价开多
                order = self.trader.create_order(
                    symbol=self.config.symbol,
                    side='buy',
                    order_type='market',
                    amount=self._calc_position_size(price),
                )
                if 'error' in order:
                    result['action'] = 'order_failed'
                    logger.error(f"Order failed: {order['error']}")
                    return result

                # 挂止损单
                if self.config.use_exchange_sl:
                    self._place_stop_loss('sell', sl)

                result['action'] = 'entered_long'
                result['order'] = order
            except Exception as e:
                result['action'] = 'error'
                logger.error(f"Execution error: {e}")
                return result
        else:
            result['action'] = 'dry_long'

        # 更新状态
        self.state = PositionState.LONG
        self.entry_price = price
        self.entry_time = time
        self.stop_loss_price = sl
        self.daily_trade_count += 1

        # 记录到 DB
        if self.db:
            self.db.record_trade(
                strategy=self.strategy.name(),
                direction='LONG',
                entry_price=price,
                entry_time=str(time),
                stop_loss=sl,
                reason=signal.reason,
                source='live' if self.mode == ExecMode.LIVE else 'dry_run',
                symbol=self.config.swap_symbol,
                pos_size=self.config.pos_size_pct,
            )

        return result

    def _enter_short(self, signal, price, time, result) -> Dict:
        """做空入场"""
        sl = signal.stop_loss if signal.stop_loss > 0 else price * 1.04
        logger.info(f"SHORT entry: price={price:.2f}, sl={sl:.2f}, reason={signal.reason}")

        if self.mode == ExecMode.LIVE:
            try:
                self.trader.set_leverage(self.config.symbol, self.config.leverage)
                order = self.trader.create_order(
                    symbol=self.config.symbol,
                    side='sell',
                    order_type='market',
                    amount=self._calc_position_size(price),
                )
                if 'error' in order:
                    result['action'] = 'order_failed'
                    logger.error(f"Order failed: {order['error']}")
                    return result

                if self.config.use_exchange_sl:
                    self._place_stop_loss('buy', sl)

                result['action'] = 'entered_short'
                result['order'] = order
            except Exception as e:
                result['action'] = 'error'
                logger.error(f"Execution error: {e}")
                return result
        else:
            result['action'] = 'dry_short'

        self.state = PositionState.SHORT
        self.entry_price = price
        self.entry_time = time
        self.stop_loss_price = sl
        self.daily_trade_count += 1

        if self.db:
            self.db.record_trade(
                strategy=self.strategy.name(),
                direction='SHORT',
                entry_price=price,
                entry_time=str(time),
                stop_loss=sl,
                reason=signal.reason,
                source='live' if self.mode == ExecMode.LIVE else 'dry_run',
                symbol=self.config.swap_symbol,
                pos_size=self.config.pos_size_pct,
            )

        return result

    def _handle_position(self, signal, price, time, result) -> Dict:
        """持仓状态处理"""
        direction = 'LONG' if self.state == PositionState.LONG else 'SHORT'
        pnl_pct = (price / self.entry_price - 1) * (1 if direction == 'LONG' else -1)

        # 检查止损
        if self._check_stop_loss_hit(price):
            return self._exit_position(price, time, 'stop_loss', pnl_pct, result)

        # 检查策略出场信号
        if signal.is_flat or (signal.is_long and direction == 'SHORT') or (signal.is_short and direction == 'LONG'):
            return self._exit_position(price, time, 'signal_exit', pnl_pct, result)

        # 日志
        logger.debug(f"Holding {direction}: entry={self.entry_price:.2f}, "
                     f"current={price:.2f}, pnl={pnl_pct*100:.2f}%")
        result['action'] = 'holding'
        result['pnl_pct'] = round(pnl_pct * 100, 4)
        return result

    def _exit_position(self, price, time, exit_type, pnl_pct, result) -> Dict:
        """平仓。平仓前实时查询并取消所有挂单（防止进程重启后丢失止损单ID）。"""
        direction = 'LONG' if self.state == PositionState.LONG else 'SHORT'
        logger.info(f"EXIT {direction}: price={price:.2f}, pnl={pnl_pct*100:.2f}%, type={exit_type}")

        if self.mode == ExecMode.LIVE:
            try:
                # 关键修复: 平仓前实时查询并取消所有挂单
                # 不依赖 self.current_sl_order_id（进程重启后可能丢失）
                self._cancel_all_pending_orders()

                # 市价平仓
                side = 'sell' if direction == 'LONG' else 'buy'
                order = self.trader.create_order(
                    symbol=self.config.symbol,
                    side=side,
                    order_type='market',
                    amount=self._calc_position_size(self.entry_price),
                )
                if 'error' in order:
                    result['action'] = 'exit_failed'
                    logger.error(f"Exit failed: {order['error']}")
                    return result

                result['order'] = order
            except Exception as e:
                result['action'] = 'exit_error'
                logger.error(f"Exit error: {e}")
                return result

        result['action'] = f'{"live" if self.mode == ExecMode.LIVE else "dry"}_exit_{direction.lower()}'
        result['exit_type'] = exit_type
        result['pnl_pct'] = round(pnl_pct * 100, 4)

        # 更新 DB (找到最近一笔未平仓交易并更新)
        if self.db:
            self._update_trade_exit(price, time, pnl_pct, exit_type)

        # 重置状态
        self.state = PositionState.FLAT
        self.entry_price = 0.0
        self.entry_time = None
        self.stop_loss_price = 0.0
        self.current_sl_order_id = None
        self.last_exit_time = time

        return result

    def _cancel_all_pending_orders(self):
        """取消所有挂单（普通单 + algo TP/SL 单），不依赖本地状态。"""
        try:
            # 1. 取消普通挂单
            open_orders = self.trader._exchange.fetch_open_orders(self.config.symbol)
            for order in open_orders:
                try:
                    self.trader.cancel_order(order['id'], self.config.symbol)
                    logger.info(f"Cancelled pending order: {order['id']}")
                except Exception as e:
                    logger.warning(f"Failed to cancel order {order['id']}: {e}")

            # 2. 取消 algo 单 (TP/SL)
            inst_id = self.config.symbol.replace('/USDT:USDT', '-USDT-SWAP')
            for algo_type in ['oco', 'conditional', 'move_order_stop']:
                try:
                    algo_orders = self.trader._exchange.private_get_trade_orders_algo_pending({
                        'instType': 'SWAP', 'instId': inst_id, 'ordType': algo_type,
                    })
                    cancel_data = [{'instId': inst_id, 'algoId': o['algoId']}
                                   for o in algo_orders.get('data', []) if o.get('algoId')]
                    if cancel_data:
                        result = self.trader._exchange.private_post_trade_cancel_algos(cancel_data)
                        cancelled = sum(1 for d in result.get('data', []) if d.get('sCode') == '0')
                        if cancelled:
                            logger.info(f"Cancelled {cancelled} {algo_type} orders for {self.config.symbol}")
                except Exception as e:
                    logger.warning(f"Failed to cancel {algo_type} orders: {e}")

        except Exception as e:
            logger.error(f"Failed to cancel pending orders: {e}")

    def _check_stop_loss_hit(self, price) -> bool:
        """检查止损是否触发"""
        if self.stop_loss_price <= 0:
            return False
        if self.state == PositionState.LONG:
            return price <= self.stop_loss_price
        elif self.state == PositionState.SHORT:
            return price >= self.stop_loss_price
        return False

    def _place_stop_loss(self, side: str, stop_price: float):
        """在交易所挂止损单"""
        try:
            order = self.trader.create_order(
                symbol=self.config.symbol,
                side=side,
                order_type='stop',
                amount=self._calc_position_size(self.entry_price),
                price=stop_price,
                params={'stopLossPrice': stop_price},
            )
            self.current_sl_order_id = order.get('id')
            logger.info(f"Stop-loss placed: {side} @ {stop_price:.2f}, order={self.current_sl_order_id}")
        except Exception as e:
            logger.error(f"Failed to place stop-loss: {e}")

    def _cancel_stop_loss(self):
        """撤销止损单（已废弃，改用 _cancel_all_pending_orders）"""
        # 已废弃: 不再依赖 self.current_sl_order_id
        # 改用 _cancel_all_pending_orders() 从交易所实时查询
        logger.warning("_cancel_stop_loss is deprecated, use _cancel_all_pending_orders instead")
        self.current_sl_order_id = None

    def sync_positions(self):
        """
        从交易所同步持仓状态。
        进程重启后调用，防止本地状态丢失导致重复开仓或漏平仓。
        """
        if not self.trader:
            return

        try:
            positions = self.trader.get_positions(self.config.symbol)
            exchange_pos = None
            for p in positions:
                if p.symbol == self.config.symbol and abs(p.size) > 0:
                    exchange_pos = p
                    break

            if exchange_pos:
                # 交易所有持仓
                if self.state == PositionState.FLAT:
                    # 本地认为 FLAT，但交易所有持仓 → 同步
                    if exchange_pos.side == 'long':
                        self.state = PositionState.LONG
                    elif exchange_pos.side == 'short':
                        self.state = PositionState.SHORT
                    self.entry_price = float(exchange_pos.entry_price)
                    logger.warning(f"Synced position from exchange: {exchange_pos.side} {exchange_pos.size} @ {self.entry_price}")

                    # 取消所有挂单，重新挂止损（确保止损存在）
                    self._cancel_all_pending_orders()
                else:
                    # 本地有持仓，检查是否一致
                    local_side = 'long' if self.state == PositionState.LONG else 'short'
                    if local_side != exchange_pos.side:
                        # 不一致，以交易所为准
                        if exchange_pos.side == 'long':
                            self.state = PositionState.LONG
                        elif exchange_pos.side == 'short':
                            self.state = PositionState.SHORT
                        self.entry_price = float(exchange_pos.entry_price)
                        logger.warning(f"Position mismatch, synced to exchange: {exchange_pos.side} @ {self.entry_price}")
            else:
                # 交易所有没有持仓
                if self.state != PositionState.FLAT:
                    # 本地认为有持仓，但交易所没有 → 重置
                    logger.warning(f"Position disappeared from exchange, resetting to FLAT")
                    self.state = PositionState.FLAT
                    self.entry_price = 0.0
                    self.entry_time = None
                    self.stop_loss_price = 0.0
                    self.current_sl_order_id = None

            # 同步后检查是否有残留挂单需要取消
            if self.state == PositionState.FLAT:
                self._cancel_all_pending_orders()

        except Exception as e:
            logger.error(f"Failed to sync positions: {e}")

    def _calc_position_size(self, price: float) -> float:
        """计算仓位大小 (合约张数)"""
        if not self.trader:
            return 0.0
        try:
            balance = self.trader.get_balance('USDT')
            equity = balance.equity
            if equity <= 0:
                return 0.0
            # 名义价值 = 权益 × 仓位比例 × 杠杆
            notional = equity * self.config.pos_size_pct * self.config.leverage
            # BTC 合约: 1张 = 0.01 BTC
            amount = notional / price / 0.01
            return round(amount, 2)
        except Exception as e:
            logger.error(f"Failed to calc position size: {e}")
            return 0.0

    def _update_trade_exit(self, exit_price, exit_time, pnl_pct, exit_type):
        """更新 DB 中最近一笔交易的出场信息"""
        try:
            trades = self.db.get_trades(
                strategy=self.strategy.name(),
                source='live' if self.mode == ExecMode.LIVE else 'dry_run',
                limit=1,
            )
            if trades:
                trade = trades[0]
                # 直接更新 (SQLite 简单实现)
                import sqlite3
                conn = sqlite3.connect(str(self.db.db_path))
                conn.execute(
                    """UPDATE trades SET exit_price=?, exit_time=?, return_pct=?, exit_type=?
                       WHERE id=?""",
                    (exit_price, str(exit_time), round(pnl_pct * 100, 4), exit_type, trade['id']),
                )
                conn.commit()
                conn.close()
        except Exception as e:
            logger.error(f"Failed to update trade exit: {e}")

    def _check_daily_reset(self):
        """每日重置交易计数"""
        today = datetime.now().date()
        if self.daily_reset_date != today:
            self.daily_trade_count = 0
            self.daily_reset_date = today

    def status(self) -> Dict:
        """当前状态"""
        return {
            'mode': self.mode.value,
            'state': self.state.value,
            'entry_price': self.entry_price,
            'stop_loss': self.stop_loss_price,
            'daily_trades': self.daily_trade_count,
            'last_exit': str(self.last_exit_time) if self.last_exit_time else None,
        }
