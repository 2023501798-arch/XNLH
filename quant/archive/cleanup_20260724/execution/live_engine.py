"""
实盘执行引擎 v2 — 带错误处理和交易所同步
==========================================
六层架构: Data → Signal → Risk → Execution → Monitor → Record

关键设计:
- 先查交易所持仓，再决定是否开仓（不依赖本地状态）
- TP/SL 失败后重试，裸仓不能留
- 进程重启后从交易所恢复状态
- 每步都有日志和错误处理
"""
import sys, time, logging, sqlite3
import pandas as pd
from datetime import datetime, timedelta
from typing import Optional, Dict, List
from dataclasses import dataclass

# 支持本地和服务器两种路径
import os
if os.path.exists('/opt/xnlh/quant/backtest'):
    sys.path.insert(0, '/opt/xnlh/quant/backtest')
    sys.path.insert(0, '/opt/xnlh/quant')
else:
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backtest'))
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import ob_signals
from execution.ccxt_trader import CCXTTrader
from execution.config import OKX_CONFIG, STRATEGY_CONFIG, SYMBOLS, RISK_CONFIG, ORDERBOOK_DB, DATA_FRESHNESS_MAX_SECONDS

logger = logging.getLogger('live_engine')


# ============================================================
#  Notifier — Telegram 报警
# ============================================================

class Notifier:
    """Telegram 报警通知。"""

    def __init__(self):
        from execution.config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
        self.token = TELEGRAM_BOT_TOKEN
        self.chat_id = TELEGRAM_CHAT_ID
        self.enabled = bool(self.token and self.chat_id)

    def send(self, message: str):
        """发送 Telegram 消息。"""
        if not self.enabled:
            return
        try:
            import requests
            url = f'https://api.telegram.org/bot{self.token}/sendMessage'
            requests.post(url, json={
                'chat_id': self.chat_id,
                'text': f'[XNLH] {message}',
                'parse_mode': 'HTML',
            }, timeout=10)
        except Exception as e:
            logger.warning(f"Telegram send failed: {e}")

    def alert_trade(self, action: str, symbol: str, price: float, pnl: float = 0):
        emoji = '🟢' if action == 'opened' else ('🔴' if pnl < 0 else '🟢')
        self.send(f'{emoji} {action.upper()} {symbol}\nPrice: {price}\nPnL: {pnl:+.2f}U')

    def alert_error(self, error: str):
        self.send(f'⚠️ ERROR: {error}')

    def alert_stale_data(self, seconds: int):
        self.send(f'🕐 Data stale: {seconds}s old. Trading paused.')

    def alert_risk(self, reason: str):
        self.send(f'🛑 RISK: {reason}')


# ============================================================
#  Data Layer
# ============================================================

class DataLayer:
    def __init__(self, db_path: str = ORDERBOOK_DB, use_websocket: bool = False):
        self.db_path = db_path
        self.use_websocket = use_websocket
        self._ws = None

    def start_websocket(self):
        """启动 WebSocket 数据源。服务器直连，本地需代理。"""
        if not self.use_websocket:
            return
        import os
        from execution.ws_datasource import WebSocketDataSource
        # 服务器不需要代理，本地需要
        proxy = os.environ.get('HTTP_PROXY', None)
        self._ws = WebSocketDataSource(SYMBOLS, proxy=proxy)
        self._ws.start()
        logger.info("WebSocket data source started")

    def get_latest_snapshots(self) -> Dict[str, dict]:
        """获取最新快照（WebSocket 或 REST）。"""
        if self.use_websocket and self._ws:
            ws_snaps = self._ws.get_all_snapshots()
            result = {}
            for sym, snap in ws_snaps.items():
                result[sym] = {
                    'symbol': snap.symbol,
                    'timestamp': snap.timestamp.isoformat(),
                    'last_price': snap.last_price,
                    'bid': snap.bid,
                    'ask': snap.ask,
                    'spread': snap.spread,
                    'bid_wall_20': snap.bid_wall_20,
                    'ask_wall_20': snap.ask_wall_20,
                    'imbalance': snap.imbalance,
                }
            return result
        else:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.row_factory = sqlite3.Row
            result = {}
            for sym in SYMBOLS:
                row = conn.execute(
                    "SELECT * FROM snapshots WHERE symbol=? ORDER BY timestamp DESC LIMIT 1",
                    (sym,)
                ).fetchone()
                if row:
                    result[sym] = dict(row)
            conn.close()
            return result

    def get_recent_snapshots(self, symbol: str, n: int = 450) -> list:
        """获取历史快照（用于 Regime 计算）。优先从 WebSocket 内存读，fallback 到数据库。"""
        # 优先从 WebSocket 滚动缓冲区读
        if self.use_websocket and self._ws:
            history = self._ws.get_recent_history(symbol, n)
            if len(history) >= 50:
                return history

        # Fallback: 从数据库读
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM snapshots WHERE symbol=? ORDER BY timestamp DESC LIMIT ?",
            (symbol, n)
        ).fetchall()
        conn.close()
        return [dict(r) for r in reversed(rows)]

    def check_data_freshness(self, max_age_seconds: int = 30) -> tuple:
        """检查数据是否新鲜。返回 (is_fresh, age_seconds)。"""
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            row = conn.execute("SELECT MAX(timestamp) FROM snapshots").fetchone()
            conn.close()
            if not row or not row[0]:
                return False, 9999
            latest = pd.to_datetime(row[0])
            # 使用UTC时间比较，避免时区问题
            now_utc = datetime.utcnow()
            age = (now_utc - latest).total_seconds()
            return age <= max_age_seconds, age
        except Exception:
            return False, 9999


# ============================================================
#  Signal Layer
# ============================================================

@dataclass
class Signal:
    symbol: str
    direction: str
    imbalance: float
    price: float
    timestamp: str
    regime: str
    should_trade: bool


class SignalLayer:
    def __init__(self, threshold: float = 0.3):
        self.threshold = threshold

    def compute(self, snapshot: dict, recent: list) -> Signal:
        sym = snapshot['symbol']
        imb = float(snapshot.get('imbalance', 0))
        ts = snapshot.get('timestamp', '')
        bid = float(snapshot.get('bid', 0))
        ask = float(snapshot.get('ask', 0))
        regime = self._compute_regime(recent)

        # 做空用 bid 价（更接近实际成交价）
        price = bid if bid > 0 else float(snapshot.get('last_price', 0))

        # Spread Filter
        spread_ok = True
        if bid > 0 and ask > 0:
            spread_bps = (ask - bid) / price * 10000
            spread_limit = STRATEGY_CONFIG.get('spread_filter_bps', 50)
            if spread_bps > spread_limit:
                spread_ok = False

        # 美股时段过滤：22:00~04:00 北京时间 (UTC+8)
        from datetime import datetime, timezone, timedelta
        now_utc8 = datetime.now(timezone(timedelta(hours=8)))
        hour = now_utc8.hour
        us_hours_ok = hour >= 22 or hour < 4

        direction = 'flat'
        should_trade = False
        if imb < -self.threshold and regime == 'normal' and spread_ok and us_hours_ok:
            direction = 'short'
            should_trade = True

        return Signal(
            symbol=sym, direction=direction, imbalance=imb,
            price=price, timestamp=ts, regime=regime, should_trade=should_trade,
        )

    def _compute_regime(self, recent: list) -> str:
        if len(recent) < 50:
            return 'normal'
        prices = [float(r['last_price']) for r in recent[-450:]]
        high = max(prices)
        low = min(prices)
        current = prices[-1]
        range_15m = (high - low) / current if current > 0 else 0

        # Uptrend check: 15min price rise > 0.3%
        if len(prices) >= 450:
            price_15m_ago = prices[-450]
            if price_15m_ago > 0:
                ret_15m = (current - price_15m_ago) / price_15m_ago
                if ret_15m > 0.003:
                    return 'uptrend'

        # High volatility check
        ranges = []
        for i in range(min(450, len(prices)), len(prices)):
            h = max(prices[i-min(450, i):i])
            l = min(prices[i-min(450, i):i])
            ranges.append((h - l) / prices[i] if prices[i] > 0 else 0)
        if not ranges:
            return 'normal'
        vol_median = sorted(ranges)[len(ranges)//2]

        if range_15m > vol_median * 2:
            return 'high_vol'
        return 'normal'


# ============================================================
#  Risk Layer
# ============================================================

@dataclass
class RiskState:
    consecutive_losses: int = 0
    daily_loss: float = 0.0
    daily_trades: int = 0
    consecutive_slippage: int = 0
    paused: bool = False
    pause_until: Optional[datetime] = None


class RiskLayer:
    def __init__(self, config: dict = RISK_CONFIG):
        self.config = config
        self.state = RiskState()

    def can_trade(self, signal: Signal) -> tuple:
        now = datetime.now()

        if self.state.paused:
            if self.state.pause_until and now < self.state.pause_until:
                return False, 'paused'
            self.state.paused = False

        if not signal.should_trade:
            return False, 'no_signal'

        if self.state.consecutive_losses >= self.config['max_consecutive_losses']:
            self.state.paused = True
            self.state.pause_until = now + timedelta(minutes=self.config['cooldown_minutes'])
            return False, 'consecutive_losses'

        # 日亏损检查（百分比，需要知道账户余额）
        # 这里只检查绝对值，具体百分比检查在 run_signals_only 里
        pass

        if self.state.consecutive_slippage >= self.config['max_consecutive_slippage']:
            return False, 'consecutive_slippage'

        return True, 'ok'

    def record_trade_result(self, pnl: float, slippage_bps: float):
        """记录交易结果。pnl=0 时只记录滑点，不影响连亏计数。"""
        self.state.daily_trades += 1
        if pnl < 0:
            self.state.consecutive_losses += 1
            self.state.daily_loss += abs(pnl)
        elif pnl > 0:
            self.state.consecutive_losses = 0

        if slippage_bps > self.config['max_slippage_bps']:
            self.state.consecutive_slippage += 1
        else:
            self.state.consecutive_slippage = 0

    def check_daily_loss(self, balance: float) -> tuple:
        """检查日亏损是否超过账户百分比。返回 (allowed, reason)。"""
        max_pct = self.config.get('max_daily_loss_pct', 0.04)
        max_loss = balance * max_pct
        if self.state.daily_loss >= max_loss:
            return False, f'daily_loss_{self.state.daily_loss:.2f}U_exceeds_{max_pct*100:.0f}%_of_{balance:.0f}U'
        return True, 'ok'

    def reset_daily(self):
        """每日重置风控状态。"""
        self.state.daily_loss = 0.0
        self.state.daily_trades = 0
        self.state.consecutive_losses = 0
        self.state.consecutive_slippage = 0
        logger.info("Risk state reset (daily)")


# ============================================================
#  Execution Layer
# ============================================================

@dataclass
class Position:
    symbol: str
    direction: str
    entry_price: float
    entry_time: datetime
    margin: float
    notional: float
    tp_price: float
    sl_price: float
    signal_price: float
    tp_order_id: Optional[str] = None
    sl_order_id: Optional[str] = None


class ExecutionLayer:
    def __init__(self, trader: CCXTTrader, config: dict = STRATEGY_CONFIG, record=None):
        self.trader = trader
        self.config = config
        self.positions: Dict[str, Position] = {}
        self.record = record
        self._first_sync = True  # 首次同步：恢复持仓，不平仓
        self._recently_opened: set = set()  # 刚开的仓，不被 sync 关掉

    def _round_to_tick(self, price: float, symbol: str) -> float:
        """按交易所精度四舍五入价格。"""
        try:
            market = self.trader._exchange.market(symbol)
            # OKX precision: {'price': 0.001} 表示小数点后3位
            price_precision = market.get('precision', {}).get('price', None)
            if price_precision is not None:
                # ccxt 的 precision 可能是小数位数或最小变动单位
                if isinstance(price_precision, (int, float)) and price_precision < 1:
                    # 最小变动单位，如 0.001
                    tick = float(price_precision)
                    return round(round(price / tick) * tick, 10)
                else:
                    # 小数位数
                    return round(price, int(price_precision))
        except Exception as e:
            logger.warning(f"Tick size error for {symbol}: {e}")
        return price

    def sync_positions(self):
        """从交易所同步持仓，检测TP/SL触发，清理孤儿单，记录核对日志。"""
        try:
            exchange_positions = self.trader.get_positions()
            exchange_syms = set()
            for p in exchange_positions:
                exchange_syms.add(p.symbol)

            mismatches = []
            orphan_cancelled = 0

            # 本地有但交易所没有的持仓 → 被平仓了（TP/SL/超时触发）
            for sym in list(self.positions.keys()):
                if sym not in exchange_syms:
                    pos = self.positions[sym]
                    exit_reason, exit_price = self._determine_exit_reason(sym, pos)

                    # 用实际成交价计算 PnL（不估算）
                    pnl_pct = (pos.entry_price - exit_price) / pos.entry_price * 100
                    pnl_usdt = pos.margin * (pos.entry_price - exit_price) / pos.entry_price * self.config['leverage']

                    logger.info(f"Position {sym} closed: {exit_reason}, entry={pos.entry_price:.4f}, exit={exit_price:.4f}, PnL={pnl_usdt:+.2f}U")

                    # 更新账本
                    if self.record:
                        self.record.record_close({
                            'symbol': sym, 'exit_price': exit_price,
                            'pnl_pct': pnl_pct, 'pnl_usdt': pnl_usdt,
                            'exit_reason': exit_reason,
                        })

                    # 取消所有孤儿单（TP/SL 残留挂单）
                    cancelled = self._cancel_orphan_orders(sym) or 0
                    orphan_cancelled += cancelled
                    mismatches.append(f'{sym}:{exit_reason}')
                    del self.positions[sym]

            # 发现交易所有但本地没有的持仓
            for p in exchange_positions:
                if p.symbol not in self.positions and p.size > 0:
                    if self._first_sync:
                        # 首次同步：从交易所恢复持仓（不平仓）
                        tp_id, sl_id = self._find_tp_sl_orders(p.symbol)
                        entry_price = float(p.entry_price or 0)
                        notional = float(p.notional or 0)
                        margin = notional / self.config['leverage']

                        # 先取消该 symbol 所有 algo 单（防止重复挂单）
                        self._cancel_all_algo_orders(p.symbol)
                        # 重新挂 TP/SL
                        tp_price = self._round_to_tick(entry_price * (1 - self.config['tp_pct']), p.symbol)
                        sl_price = self._round_to_tick(entry_price * (1 + self.config['sl_pct']), p.symbol)
                        tp_id_new, sl_id_new = self._place_tp_sl_with_retry(p.symbol, p.size, tp_price, sl_price)

                        recovered = Position(
                            symbol=p.symbol,
                            direction=p.side,
                            entry_price=entry_price,
                            entry_time=datetime.now(),
                            margin=margin,
                            notional=notional,
                            tp_price=tp_price,
                            sl_price=sl_price,
                            signal_price=entry_price,
                            tp_order_id=tp_id_new,
                            sl_order_id=sl_id_new,
                        )
                        self.positions[p.symbol] = recovered
                        logger.info(f"Recovered position: {p.symbol} {p.side} {p.size} entry={entry_price} TP={tp_price} SL={sl_price}")
                        mismatches.append(f'{p.symbol}:recovered')
                    elif p.symbol in self._recently_opened:
                        # 刚开的仓，跳过（等下次 sync 再判断）
                        logger.info(f"Recently opened, skipping orphan check: {p.symbol}")
                    else:
                        # 真正的孤儿仓位，立即平掉
                        logger.warning(f"Orphan position on exchange: {p.symbol} {p.side} {p.size}, CLOSING IT")
                        mismatches.append(f'{p.symbol}:orphan_closed')
                        try:
                            self._cancel_orphan_orders(p.symbol)
                            close_side = 'buy' if p.side == 'short' else 'sell'
                            order = self.trader.create_order(
                                symbol=p.symbol, side=close_side,
                                order_type='market', amount=p.size,
                            )
                            if order and 'error' not in order:
                                logger.info(f"Orphan position closed: {p.symbol} {p.side} {p.size}")
                            else:
                                logger.error(f"Failed to close orphan: {p.symbol} {order}")
                        except Exception as e:
                            logger.error(f"Orphan close failed: {p.symbol} {e}")

            self._first_sync = False

            # 记录核对日志
            if hasattr(self, 'record') and self.record:
                self.record.record_reconciliation(
                    local_count=len(self.positions),
                    exchange_count=len(exchange_positions),
                    mismatch=','.join(mismatches) if mismatches else 'none',
                    orphan_cancelled=orphan_cancelled,
                    details=f'local={list(self.positions.keys())}, exchange={list(exchange_syms)}',
                )

            if mismatches:
                logger.warning(f"Position mismatch: {mismatches}")

        except Exception as e:
            logger.error(f"Position sync failed: {e}")

    def _determine_exit_reason(self, symbol: str, pos: Position) -> tuple:
        """判断平仓原因。返回 (reason, exit_price)。

        策略：
        1. 查交易所最近成交，找平仓单（buy for short）
        2. 用成交价推断是 TP 还是 SL
        3. 用实际成交价计算 PnL
        """
        try:
            # 从交易所获取最近成交
            trades = self.trader._exchange.fetch_my_trades(symbol, limit=20)
            # 找到开仓之后的 buy 单（做空平仓 = buy）
            close_trades = [
                t for t in trades
                if t['side'] == 'buy'
                and datetime.fromtimestamp(t['timestamp'] / 1000) > pos.entry_time
            ]

            if close_trades:
                # 取最近的平仓成交
                close_trade = close_trades[-1]
                fill_price = float(close_trade['price'])

                # 用成交价推断 TP/SL
                dist_to_tp = abs(fill_price - pos.tp_price)
                dist_to_sl = abs(fill_price - pos.sl_price)
                if dist_to_tp < dist_to_sl:
                    return 'tp', fill_price
                else:
                    return 'sl', fill_price
        except Exception as e:
            logger.warning(f"Failed to get trades for {symbol}: {e}")

        # Fallback: 用 TP/SL 价格推断
        try:
            ticker = self.trader.get_ticker(symbol)
            current_price = ticker['last']
            dist_to_tp = abs(current_price - pos.tp_price)
            dist_to_sl = abs(current_price - pos.sl_price)
            if dist_to_tp < dist_to_sl:
                return 'tp', pos.tp_price
            else:
                return 'sl', pos.sl_price
        except Exception:
            return 'unknown', pos.entry_price

    def _find_tp_sl_orders(self, symbol: str) -> tuple:
        """查找某个 symbol 的 TP/SL algo 单。返回 (tp_id, sl_id)。"""
        inst_id = symbol.replace('/USDT:USDT', '-USDT-SWAP')
        tp_id = None
        sl_id = None
        for algo_type in ['oco', 'conditional', 'move_order_stop']:
            try:
                algo_orders = self.trader._exchange.private_get_trade_orders_algo_pending({
                    'instType': 'SWAP', 'instId': inst_id, 'ordType': algo_type,
                })
                for order in algo_orders.get('data', []):
                    algo_id = order.get('algoId')
                    if not algo_id:
                        continue
                    if order.get('tpTriggerPx') and order.get('slTriggerPx'):
                        # oco 组合单，同一个 ID 同时是 TP 和 SL
                        return algo_id, algo_id
                    elif order.get('tpTriggerPx'):
                        tp_id = algo_id
                    elif order.get('slTriggerPx'):
                        sl_id = algo_id
            except Exception:
                pass
        return tp_id, sl_id

    def _cancel_all_algo_orders(self, symbol: str) -> int:
        """取消某个 symbol 的所有 algo 单（oco + conditional + move_order_stop）。"""
        inst_id = symbol.replace('/USDT:USDT', '-USDT-SWAP')
        cancelled = 0
        logger.info(f"[ALGO_CANCEL] Starting cancel for {symbol} (instId={inst_id})")

        for algo_type in ['oco', 'conditional', 'move_order_stop']:
            try:
                # 查询待取消的 algo 单
                r = self.trader._exchange.private_get_trade_orders_algo_pending({
                    'instType': 'SWAP', 'instId': inst_id, 'ordType': algo_type,
                })
                pending_orders = r.get('data', [])
                logger.info(f"[ALGO_CANCEL] {algo_type}: found {len(pending_orders)} pending orders")

                # 记录每个待取消的单子详情
                for o in pending_orders:
                    algo_id = o.get('algoId', '')
                    tp_px = o.get('tpTriggerPx', '')
                    sl_px = o.get('slTriggerPx', '')
                    logger.info(f"[ALGO_CANCEL]   - algoId={algo_id}, tp={tp_px}, sl={sl_px}")

                cancel_data = [{'instId': inst_id, 'algoId': o['algoId']} for o in pending_orders if o.get('algoId')]

                if cancel_data:
                    logger.info(f"[ALGO_CANCEL] Cancelling {len(cancel_data)} {algo_type} orders")
                    result = self.trader._exchange.private_post_trade_cancel_algos(cancel_data)
                    for d in result.get('data', []):
                        sCode = d.get('sCode', '')
                        sMsg = d.get('sMsg', '')
                        algo_id = d.get('algoId', '')
                        if sCode == '0':
                            cancelled += 1
                            logger.info(f"[ALGO_CANCEL]   ✓ Cancelled {algo_id}")
                        else:
                            logger.warning(f"[ALGO_CANCEL]   ✗ Failed {algo_id}: code={sCode}, msg={sMsg}")
                else:
                    logger.info(f"[ALGO_CANCEL] No {algo_type} orders to cancel")
            except Exception as e:
                logger.error(f"[ALGO_CANCEL] Error cancelling {algo_type}: {e}")

        logger.info(f"[ALGO_CANCEL] Total cancelled: {cancelled} for {symbol}")
        return cancelled

    def _cancel_order(self, symbol: str, order_id: str) -> bool:
        """取消单个订单。"""
        try:
            self.trader.cancel_order(order_id, symbol)
            logger.info(f"Cancelled order: {symbol} {order_id}")
            return True
        except Exception as e:
            logger.warning(f"Failed to cancel order {order_id}: {e}")
            return False

    def _cancel_orphan_orders(self, symbol: str) -> int:
        """取消某个标的的所有挂单（普通订单 + algo TP/SL 单）。"""
        cancelled = 0
        # 转换符号格式: BTC/USDT:USDT → BTC-USDT-SWAP
        inst_id = symbol.replace('/USDT:USDT', '-USDT-SWAP')

        # 1. 取消普通订单
        try:
            open_orders = self.trader._exchange.fetch_open_orders(symbol)
            for order in open_orders:
                try:
                    self.trader.cancel_order(order['id'], symbol)
                    logger.info(f"Cancelled regular order: {symbol} {order['id']}")
                    cancelled += 1
                except Exception as e:
                    logger.warning(f"Failed to cancel order {order['id']}: {e}")
        except Exception as e:
            logger.warning(f"Failed to fetch open orders for {symbol}: {e}")

        # 2. 取消 algo TP/SL 单（oco + conditional + move_order_stop）
        for algo_type in ['oco', 'conditional', 'move_order_stop']:
            try:
                algo_orders = self.trader._exchange.private_get_trade_orders_algo_pending({
                    'instType': 'SWAP', 'instId': inst_id, 'ordType': algo_type,
                })
                cancel_data = []
                for order in algo_orders.get('data', []):
                    algo_id = order.get('algoId')
                    if algo_id:
                        cancel_data.append({'instId': inst_id, 'algoId': algo_id})
                if cancel_data:
                    result = self.trader._exchange.private_post_trade_cancel_algos(cancel_data)
                    for r in result.get('data', []):
                        if r.get('sCode') == '0':
                            logger.info(f"Cancelled algo order: {symbol} {r.get('algoId')}")
                            cancelled += 1
                        else:
                            logger.warning(f"Failed to cancel algo {r.get('algoId')}: {r.get('sMsg')}")
            except Exception as e:
                logger.warning(f"Failed to cancel algo {algo_type} for {symbol}: {e}")

        return cancelled

    def has_position(self, symbol: str) -> bool:
        """检查是否有持仓（先查交易所，再查本地）。"""
        # 先查交易所
        try:
            positions = self.trader.get_positions()
            for p in positions:
                if p.symbol == symbol and p.size > 0:
                    return True
        except Exception as e:
            logger.error(f"Failed to check exchange positions: {e}")
            # fallback 到本地状态
            return symbol in self.positions
        return False

    def open_short(self, symbol: str, price: float, signal_price: float,
                   balance: float) -> Optional[Dict]:
        """开空仓。"""
        t_signal = time.time() * 1000  # 毫秒

        margin = balance * self.config['pos_pct']
        notional = margin * self.config['leverage']

        # 检查最小下单量（考虑合约面值）
        market = self.trader.get_market_info(symbol)
        if not market:
            logger.error(f"Market info not found: {symbol}")
            return None

        # 修正：amount = notional / (contractSize × price)
        contract_size = market.get('contractSize', 1) or 1
        amount = notional / (contract_size * price)

        min_amt = market.get('limits', {}).get('amount', {}).get('min', 0)
        if min_amt and amount < min_amt:
            logger.warning(f"Amount {amount} below min {min_amt} for {symbol}")
            return None

        # 设置杠杆
        try:
            self.trader.set_leverage(symbol, self.config['leverage'])
        except Exception as e:
            logger.error(f"Set leverage failed: {e}")
            return None

        # 市价开空
        t_order = time.time() * 1000
        try:
            order = self.trader.create_order(
                symbol=symbol, side='sell', order_type='market', amount=amount,
            )
        except Exception as e:
            logger.error(f"Open order failed: {e}")
            return None

        if 'error' in order:
            logger.error(f"Open order error: {order['error']}")
            return None

        # 等成交
        order_id = order.get('id')
        time.sleep(2)

        t_fill = time.time() * 1000
        try:
            filled_order = self.trader._exchange.fetch_order(order_id, symbol)
            fill_price = float(filled_order.get('average', price))
            # 用交易所返回的成交时间
            fill_ts = filled_order.get('timestamp')
            if fill_ts:
                t_fill = float(fill_ts)
        except Exception as e:
            logger.error(f"Fetch fill failed: {e}")
            fill_price = price  # fallback

        slippage_bps = abs(fill_price - signal_price) / signal_price * 10000

        # TP/SL 价格
        tp_price = self._round_to_tick(fill_price * (1 - self.config['tp_pct']), symbol)
        sl_price = self._round_to_tick(fill_price * (1 + self.config['sl_pct']), symbol)

        # 挂交易所 oco（失败则回滚仓位）
        tp_id, sl_id = self._place_tp_sl_with_retry(symbol, amount, tp_price, sl_price)
        if not tp_id or not sl_id:
            logger.error(f"TP/SL failed for {symbol}, closing position")
            try:
                self.trader.create_order(symbol=symbol, side='buy', order_type='market', amount=amount)
            except Exception as e:
                logger.critical(f"Rollback failed for {symbol}: {e}")
            return None

        # 延迟统计
        latency = {
            'signal_to_order': t_order - t_signal,
            'order_to_fill': t_fill - t_order,
            'total': t_fill - t_signal,
        }
        logger.info(f"Latency: signal→order={latency['signal_to_order']:.0f}ms, "
                     f"order→fill={latency['order_to_fill']:.0f}ms, "
                     f"total={latency['total']:.0f}ms")

        # 记录持仓
        pos = Position(
            symbol=symbol, direction='short', entry_price=fill_price,
            entry_time=datetime.now(), margin=margin, notional=notional,
            tp_price=tp_price, sl_price=sl_price, signal_price=signal_price,
            tp_order_id=tp_id, sl_order_id=sl_id,
        )
        self.positions[symbol] = pos
        self._recently_opened.add(symbol)

        return {
            'action': 'opened_short', 'symbol': symbol,
            'fill_price': fill_price, 'signal_price': signal_price,
            'slippage_bps': slippage_bps, 'amount': amount,
            'margin': margin, 'tp_price': tp_price, 'sl_price': sl_price,
            'tp_order_id': tp_id, 'sl_order_id': sl_id,
            'latency': latency,
        }

    def _place_tp_sl_with_retry(self, symbol: str, amount: float,
                                 tp_price: float, sl_price: float,
                                 max_retries: int = 3) -> tuple:
        """挂 TP/SL 组合单（oco），失败重试。返回 (tp_id, sl_id)。"""
        import math
        inst_id = symbol.replace('/USDT:USDT', '-USDT-SWAP')

        # 对齐 lot size
        try:
            market = self.trader._exchange.market(symbol)
            lot_sz = float(market.get('precision', {}).get('amount', 0) or 0)
            if lot_sz and lot_sz > 0:
                amount = math.floor(amount / lot_sz) * lot_sz
        except Exception:
            pass

        # 分开挂 TP 和 SL（不用 OCO，避免 reduceOnly 问题）
        tp_id = None
        sl_id = None

        # TP 单
        for attempt in range(max_retries):
            try:
                tp_order = self.trader._exchange.private_post_trade_order_algo({
                    'instId': inst_id,
                    'tdMode': 'cross',
                    'side': 'buy',
                    'ordType': 'conditional',
                    'sz': str(amount),
                    'tpTriggerPx': str(round(tp_price, 4)),
                    'tpOrdPx': '-1',
                    'reduceOnly': True,
                })
                if tp_order.get('code') == '0':
                    tp_id = tp_order['data'][0].get('algoId', '')
                    logger.info(f"TP placed: {tp_id} @ {tp_price}")
                    break
                else:
                    logger.error(f"TP attempt {attempt+1} failed: {tp_order.get('data', [{}])[0].get('sMsg', '')}")
            except Exception as e:
                logger.error(f"TP attempt {attempt+1} failed: {e}")
            time.sleep(1)

        # SL 单
        for attempt in range(max_retries):
            try:
                sl_order = self.trader._exchange.private_post_trade_order_algo({
                    'instId': inst_id,
                    'tdMode': 'cross',
                    'side': 'buy',
                    'ordType': 'conditional',
                    'sz': str(amount),
                    'slTriggerPx': str(round(sl_price, 4)),
                    'slOrdPx': '-1',
                    'reduceOnly': True,
                })
                if sl_order.get('code') == '0':
                    sl_id = sl_order['data'][0].get('algoId', '')
                    logger.info(f"SL placed: {sl_id} @ {sl_price}")
                    break
                else:
                    logger.error(f"SL attempt {attempt+1} failed: {sl_order.get('data', [{}])[0].get('sMsg', '')}")
            except Exception as e:
                logger.error(f"SL attempt {attempt+1} failed: {e}")
            time.sleep(1)

        if not tp_id:
            logger.critical(f"TP FAILED for {symbol}")
        if not sl_id:
            logger.critical(f"SL FAILED for {symbol}")

        return tp_id, sl_id

    def close_position(self, symbol: str) -> Optional[Dict]:
        """平仓。平仓前实时查询并取消所有挂单（防止进程重启后丢失止损单ID）。"""
        if symbol not in self.positions:
            return None
        pos = self.positions[symbol]
        market = self.trader.get_market_info(symbol)
        contract_size = market.get('contractSize', 1) or 1 if market else 1
        amount = pos.notional / (contract_size * pos.entry_price)

        # 关键修复: 平仓前先取消所有挂单（不依赖本地状态）
        # 防止进程重启后 sl_order_id 丢失导致止损单残留
        logger.info(f"[CLOSE] Step 1: Cancelling all orders for {symbol}")
        algo_cancelled = self._cancel_all_algo_orders(symbol)
        logger.info(f"[CLOSE] Step 2: Cancelling orphan orders for {symbol}")
        orphan_cancelled = self._cancel_orphan_orders(symbol)
        logger.info(f"[CLOSE] Step 3: Cancel summary - algo={algo_cancelled}, orphan={orphan_cancelled}")

        # 等待取消操作生效
        time.sleep(1)

        # 平仓
        logger.info(f"[CLOSE] Step 4: Placing close order for {symbol}")
        try:
            order = self.trader.create_order(
                symbol=symbol, side='buy', order_type='market', amount=amount,
            )
        except Exception as e:
            logger.error(f"Close order failed: {e}")
            return None

        if 'error' in order:
            logger.error(f"Close order error: {order['error']}")
            return None

        time.sleep(2)
        try:
            filled = self.trader._exchange.fetch_order(order.get('id'), symbol)
            fill_price = float(filled.get('average', pos.entry_price))
        except Exception:
            fill_price = pos.entry_price

        pnl_pct = (pos.entry_price - fill_price) / pos.entry_price
        pnl_usdt = pos.margin * pnl_pct * self.config['leverage']

        # 关键修复: 平仓后再次确认取消所有挂单（双重保险）
        logger.info(f"[CLOSE] Step 5: Final cancel check for {symbol}")
        time.sleep(1)
        self._cancel_all_algo_orders(symbol)

        del self.positions[symbol]
        self._recently_opened.discard(symbol)

        logger.info(f"[CLOSE] Step 6: Position closed - entry={pos.entry_price}, exit={fill_price}, pnl={pnl_pct*100:.2f}%")

        return {
            'action': 'closed_short', 'symbol': symbol,
            'entry_price': pos.entry_price, 'exit_price': fill_price,
            'pnl_pct': pnl_pct * 100, 'pnl_usdt': pnl_usdt,
        }

    def get_balance(self) -> float:
        bal = self.trader.get_balance('USDT')
        return bal.equity  # 用账户权益（含未实现盈亏）


# ============================================================
#  Monitor Layer
# ============================================================

class MonitorLayer:
    def __init__(self):
        self.slippage_history: List[float] = []
        self.latency_history: List[Dict] = []

    def check_slippage(self, slippage_bps: float) -> str:
        self.slippage_history.append(slippage_bps)
        if slippage_bps > 10:
            logger.warning(f"High slippage: {slippage_bps:.1f} bps")
            return 'high'
        return 'normal'

    def record_latency(self, signal_ms: float, order_ms: float, fill_ms: float):
        """记录延迟（毫秒）。"""
        total = fill_ms - signal_ms
        entry = {
            'signal_to_order': order_ms - signal_ms,
            'order_to_fill': fill_ms - order_ms,
            'total': total,
        }
        self.latency_history.append(entry)
        if total > 2000:  # 超过2秒报警
            logger.warning(f"High latency: {total:.0f}ms (signal→order={order_ms-signal_ms:.0f}ms, order→fill={fill_ms-order_ms:.0f}ms)")
        return entry

    def get_avg_latency(self) -> Dict:
        if not self.latency_history:
            return {'avg_total': 0, 'avg_signal_to_order': 0, 'avg_order_to_fill': 0}
        return {
            'avg_total': sum(e['total'] for e in self.latency_history) / len(self.latency_history),
            'avg_signal_to_order': sum(e['signal_to_order'] for e in self.latency_history) / len(self.latency_history),
            'avg_order_to_fill': sum(e['order_to_fill'] for e in self.latency_history) / len(self.latency_history),
        }


# ============================================================
#  Record Layer
# ============================================================

class RecordLayer:
    """账本层：记录每笔交易、TP/SL状态、持仓核对。"""

    def __init__(self, db_path: str = '/opt/xnlh/data/trading.db'):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        # 先检查旧表是否有新字段，没有就加
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(trades)").fetchall()]
            if 'status' not in cols:
                conn.execute("ALTER TABLE trades ADD COLUMN status TEXT DEFAULT 'open'")
            if 'tp_order_id' not in cols:
                conn.execute("ALTER TABLE trades ADD COLUMN tp_order_id TEXT")
            if 'sl_order_id' not in cols:
                conn.execute("ALTER TABLE trades ADD COLUMN sl_order_id TEXT")
            if 'tp_status' not in cols:
                conn.execute("ALTER TABLE trades ADD COLUMN tp_status TEXT DEFAULT 'pending'")
            if 'sl_status' not in cols:
                conn.execute("ALTER TABLE trades ADD COLUMN sl_status TEXT DEFAULT 'pending'")
            if 'updated_at' not in cols:
                conn.execute("ALTER TABLE trades ADD COLUMN updated_at TEXT")
            conn.commit()
        except Exception:
            pass

        conn.execute('''CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT, direction TEXT,
            signal_time TEXT, signal_price REAL, imbalance REAL,
            entry_time TEXT, entry_price REAL,
            exit_time TEXT, exit_price REAL,
            slippage_bps REAL, pnl_pct REAL, pnl_usdt REAL,
            tp_price REAL, sl_price REAL,
            tp_order_id TEXT, sl_order_id TEXT,
            tp_status TEXT DEFAULT 'pending', sl_status TEXT DEFAULT 'pending',
            regime TEXT, exit_reason TEXT,
            status TEXT DEFAULT 'open',
            created_at TEXT, updated_at TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS reconciliation_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            time TEXT,
            local_positions INTEGER,
            exchange_positions INTEGER,
            mismatch TEXT,
            orphan_orders_cancelled INTEGER,
            details TEXT
        )''')
        conn.commit()
        conn.close()

    def record_open(self, result: dict, signal: Signal):
        """记录开仓 + TP/SL 订单ID + 开仓原因。"""
        # 开仓原因：信号+过滤条件+价格，一眼知道为什么开
        reason = f"signal={STRATEGY_CONFIG['signal']} imb={signal.imbalance:+.3f} vol={signal.regime} spread={result.get('spread_bps', 0):.0f}bps"

        conn = sqlite3.connect(self.db_path)
        conn.execute('''INSERT INTO trades
            (symbol, direction, signal_time, signal_price, imbalance,
             entry_time, entry_price, slippage_bps,
             tp_price, sl_price, tp_order_id, sl_order_id,
             tp_status, sl_status, regime, status, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (result['symbol'], 'short', signal.timestamp, signal.price, signal.imbalance,
             datetime.now().isoformat(), result['fill_price'], result['slippage_bps'],
             result['tp_price'], result['sl_price'],
             result.get('tp_order_id', ''), result.get('sl_order_id', ''),
             'pending', 'pending',
             signal.regime, 'open',
             datetime.now().isoformat(), datetime.now().isoformat()))
        conn.commit()
        conn.close()
        logger.info(f"TRADE OPEN {result['symbol']} {reason} entry={result['fill_price']:.4f} tp={result['tp_price']:.4f} sl={result['sl_price']:.4f}")

    def record_close(self, result: dict):
        """记录平仓。"""
        exit_reason = result.get('exit_reason', 'signal')
        conn = sqlite3.connect(self.db_path)
        conn.execute('''UPDATE trades SET
            exit_time=?, exit_price=?, pnl_pct=?, pnl_usdt=?, exit_reason=?,
            status='closed', updated_at=?
            WHERE symbol=? AND status='open' ORDER BY id DESC LIMIT 1''',
            (datetime.now().isoformat(), result['exit_price'],
             result['pnl_pct'], result['pnl_usdt'], exit_reason,
             datetime.now().isoformat(),
             result['symbol']))
        conn.commit()
        conn.close()

    def update_tp_sl_status(self, symbol: str, tp_status: str = None, sl_status: str = None):
        """更新 TP/SL 状态（pending/triggered/cancelled/failed）。"""
        conn = sqlite3.connect(self.db_path)
        if tp_status:
            conn.execute('''UPDATE trades SET tp_status=?, updated_at=?
                WHERE symbol=? AND status='open' ORDER BY id DESC LIMIT 1''',
                (tp_status, datetime.now().isoformat(), symbol))
        if sl_status:
            conn.execute('''UPDATE trades SET sl_status=?, updated_at=?
                WHERE symbol=? AND status='open' ORDER BY id DESC LIMIT 1''',
                (sl_status, datetime.now().isoformat(), symbol))
        conn.commit()
        conn.close()

    def record_reconciliation(self, local_count: int, exchange_count: int,
                               mismatch: str, orphan_cancelled: int, details: str):
        """记录持仓核对结果。"""
        conn = sqlite3.connect(self.db_path)
        conn.execute('''INSERT INTO reconciliation_log
            (time, local_positions, exchange_positions, mismatch, orphan_orders_cancelled, details)
            VALUES (?,?,?,?,?,?)''',
            (datetime.now().isoformat(), local_count, exchange_count,
             mismatch, orphan_cancelled, details))
        conn.commit()
        conn.close()

    def get_open_trades(self) -> list:
        """获取所有未平仓交易。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM trades WHERE status='open' ORDER BY entry_time").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_daily_summary(self, date: str = None) -> dict:
        """获取某日交易汇总。"""
        if date is None:
            date = datetime.now().strftime('%Y-%m-%d')
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM trades WHERE entry_time LIKE ? AND status='closed'",
            (f'{date}%',)
        ).fetchall()
        conn.close()

        if not rows:
            return {'date': date, 'trades': 0, 'pnl': 0, 'wr': 0}

        trades = [dict(r) for r in rows]
        wins = [t for t in trades if (t['pnl_usdt'] or 0) > 0]
        return {
            'date': date,
            'trades': len(trades),
            'wins': len(wins),
            'losses': len(trades) - len(wins),
            'wr': len(wins) / len(trades) * 100 if trades else 0,
            'pnl': sum(t['pnl_usdt'] or 0 for t in trades),
            'avg_pnl': sum(t['pnl_usdt'] or 0 for t in trades) / len(trades),
        }


# ============================================================
#  Main Engine
# ============================================================

class LiveEngine:
    def __init__(self, mode: str = 'dry_run', use_websocket: bool = True):
        self.mode = mode
        self.data = DataLayer(use_websocket=use_websocket)
        self.signal = SignalLayer(threshold=STRATEGY_CONFIG['threshold'])
        self.risk = RiskLayer()
        self.monitor = MonitorLayer()
        self.record = RecordLayer()
        self.notifier = Notifier()

        if mode == 'live':
            trader = CCXTTrader.exchange(
                name='okx',
                api_key=OKX_CONFIG['api_key'],
                secret=OKX_CONFIG['secret_key'],
                passphrase=OKX_CONFIG['passphrase'],
                # 服务器直连，不需要代理
            )
            self.exec = ExecutionLayer(trader, record=self.record)
            self.exec.sync_positions()
        else:
            self.exec = None

        # 启动 WebSocket（服务器直连 OKX）
        if use_websocket:
            self.data.start_websocket()

        # 启动配置打印
        print('=' * 50)
        print('  XNLH Trading Engine Started')
        print('=' * 50)
        print(f'  Mode:        {mode}')
        print(f'  Signal:      {STRATEGY_CONFIG["signal"]}')
        print(f'  Threshold:   {STRATEGY_CONFIG["threshold"]}')
        print(f'  Direction:   {STRATEGY_CONFIG["direction"]}')
        print(f'  TP:          {STRATEGY_CONFIG["tp_pct"]*100}%')
        print(f'  SL:          {STRATEGY_CONFIG["sl_pct"]*100}%')
        print(f'  Hold:        {STRATEGY_CONFIG["max_hold_hours"]}h')
        print(f'  Position:    {STRATEGY_CONFIG["pos_pct"]*100}%')
        print(f'  Leverage:    {STRATEGY_CONFIG["leverage"]}x')
        print(f'  Slippage:    {STRATEGY_CONFIG["slippage_bps"]}bps')
        print(f'  Symbols:     {len(SYMBOLS)} coins')
        print(f'  Data Fresh:  {DATA_FRESHNESS_MAX_SECONDS}s')
        print('=' * 50)
        logger.info(f"Engine started: mode={mode}, signal={STRATEGY_CONFIG['signal']}, websocket=False")

    def run_once(self) -> Dict:
        result = {
            'time': datetime.now().isoformat(),
            'mode': self.mode,
            'signals': [],
            'actions': [],
        }

        # Data
        snapshots = self.data.get_latest_snapshots()
        if not snapshots:
            result['error'] = 'no_data'
            return result

        # 同步持仓（每次循环都同步）
        if self.mode == 'live' and self.exec:
            self.exec.sync_positions()

        # 本地出场管理（TP/SL/超时）
        if self.mode == 'live' and self.exec:
            for sym in list(self.exec.positions.keys()):
                if sym not in snapshots:
                    continue
                pos = self.exec.positions[sym]
                price = float(snapshots[sym]['last_price'])
                now = datetime.now()
                hours = (now - pos.entry_time).total_seconds() / 3600

                exit_reason = None
                if price <= pos.tp_price:
                    exit_reason = 'tp'
                elif price >= pos.sl_price:
                    exit_reason = 'sl'
                elif hours >= STRATEGY_CONFIG['max_hold_hours']:
                    exit_reason = 'timeout'

                if exit_reason:
                    close_result = self.exec.close_position(sym)
                    if close_result:
                        close_result['exit_reason'] = exit_reason
                        self.risk.record_trade_result(close_result['pnl_usdt'], 0)
                        self.record.record_close(close_result)
                        result['actions'].append({
                            'symbol': sym, 'action': 'closed',
                            'reason': exit_reason,
                            'pnl': close_result['pnl_usdt'],
                        })

        # Signal + Risk + Execute
        for sym, snap in snapshots.items():
            recent = self.data.get_recent_snapshots(sym, n=450)
            sig = self.signal.compute(snap, recent)

            # 信号日志 — 每个标的都记录，不只是触发的
            short_sym = sym.replace('/USDT:USDT', '')
            imb = sig.imbalance
            regime = sig.regime
            spread = float(snap.get('spread', 0))
            price = float(snap.get('last_price', 0))
            spread_bps = (spread / price * 10000) if price > 0 else 0

            if sig.should_trade:
                logger.info(f"SIGNAL {short_sym} imb={imb:+.3f} vol={regime} spread={spread_bps:.0f}bps PASS")
            elif abs(imb) > 0.2:  # 只记录接近阈值的
                logger.info(f"SIGNAL {short_sym} imb={imb:+.3f} vol={regime} spread={spread_bps:.0f}bps SKIP")

            result['signals'].append({
                'symbol': sym, 'direction': sig.direction,
                'imbalance': sig.imbalance, 'regime': sig.regime,
                'should_trade': sig.should_trade,
            })

            if not sig.should_trade:
                continue

            # Risk
            allowed, reason = self.risk.can_trade(sig)
            if not allowed:
                result['actions'].append({
                    'symbol': sym, 'action': 'blocked', 'reason': reason,
                })
                continue

            # Execute
            if self.mode == 'live' and self.exec:
                # 先查交易所是否有持仓
                if self.exec.has_position(sym):
                    result['actions'].append({
                        'symbol': sym, 'action': 'skip', 'reason': 'already_has_position',
                    })
                    continue

                # 最大持仓数检查
                max_pos = RISK_CONFIG.get('max_positions', 5)
                if len(self.exec.positions) >= max_pos:
                    result['actions'].append({
                        'symbol': sym, 'action': 'skip', 'reason': f'max_positions_{max_pos}',
                    })
                    continue

                balance = self.exec.get_balance()
                required = balance * 0.10
                if required < 1:
                    result['actions'].append({
                        'symbol': sym, 'action': 'skip', 'reason': 'insufficient_margin',
                        'available': balance, 'required': required,
                    })
                    continue

                # 日亏损检查
                loss_ok, loss_reason = self.risk.check_daily_loss(balance)
                if not loss_ok:
                    self.notifier.alert_risk(loss_reason)
                    result['actions'].append({
                        'symbol': sym, 'action': 'blocked', 'reason': 'daily_loss_limit',
                    })
                    continue

                open_result = self.exec.open_short(sym, sig.price, sig.price, balance)
                if open_result:
                    slippage = self.monitor.check_slippage(open_result['slippage_bps'])
                    self.risk.record_trade_result(0, open_result['slippage_bps'])
                    self.record.record_open(open_result, sig)
                    result['actions'].append({
                        'symbol': sym, 'action': 'opened',
                        'fill_price': open_result['fill_price'],
                        'slippage_bps': open_result['slippage_bps'],
                        'tp': open_result['tp_price'],
                        'sl': open_result['sl_price'],
                    })
                else:
                    result['actions'].append({
                        'symbol': sym, 'action': 'open_failed',
                    })

            elif self.mode == 'dry_run':
                result['actions'].append({
                    'symbol': sym, 'action': 'dry_run_signal',
                    'imbalance': sig.imbalance, 'price': sig.price,
                })

        return result

    def run_exits_only(self) -> Dict:
        """只检查持仓出场（TP/SL/超时），不开新仓。
        直接从交易所拉实时价格，不读 db。
        """
        result = {
            'time': datetime.now().isoformat(),
            'mode': self.mode,
            'actions': [],
        }

        if self.mode != 'live' or not self.exec:
            return result

        # 先同步持仓（检测交易所 TP/SL 触发，防止信号循环重复开仓）
        self.exec.sync_positions()

        # 检查出场（从交易所拉实时价格）
        for sym in list(self.exec.positions.keys()):
            pos = self.exec.positions[sym]

            try:
                ticker = self.exec.trader.get_ticker(sym)
                price = ticker['last']
            except Exception as e:
                logger.warning(f"Failed to get ticker for {sym}: {e}")
                continue
            now = datetime.now()
            hours = (now - pos.entry_time).total_seconds() / 3600

            exit_reason = None
            if price <= pos.tp_price:
                exit_reason = 'tp'
            elif price >= pos.sl_price:
                exit_reason = 'sl'
            elif hours >= STRATEGY_CONFIG['max_hold_hours']:
                exit_reason = 'timeout'

            if exit_reason:
                close_result = self.exec.close_position(sym)
                if close_result:
                    self.risk.record_trade_result(close_result['pnl_usdt'], 0)
                    self.record.record_close(close_result)
                    self.notifier.alert_trade(
                        f'closed({exit_reason})', sym,
                        close_result['exit_price'], close_result['pnl_usdt'],
                    )
                    result['actions'].append({
                        'symbol': sym, 'action': 'closed',
                        'reason': exit_reason,
                        'pnl': close_result['pnl_usdt'],
                    })

        return result

    def run_signals_only(self) -> Dict:
        """只检查信号并开仓，不出场。"""
        result = {
            'time': datetime.now().isoformat(),
            'mode': self.mode,
            'signals': [],
            'actions': [],
        }

        # 先同步持仓（防止 TP/SL 触发后重复开仓）
        if self.mode == 'live' and self.exec:
            self.exec.sync_positions()

        # 数据新鲜度检查
        from execution.config import DATA_FRESHNESS_MAX_SECONDS
        is_fresh, age = self.data.check_data_freshness(DATA_FRESHNESS_MAX_SECONDS)
        if not is_fresh:
            result['error'] = f'data_stale_{age:.0f}s'
            self.notifier.alert_stale_data(int(age))
            return result

        snapshots = self.data.get_latest_snapshots()
        if not snapshots:
            result['error'] = 'no_data'
            return result

        for sym, snap in snapshots.items():
            recent = self.data.get_recent_snapshots(sym, n=450)
            sig = self.signal.compute(snap, recent)
            result['signals'].append({
                'symbol': sym, 'direction': sig.direction,
                'imbalance': sig.imbalance, 'regime': sig.regime,
                'should_trade': sig.should_trade,
            })

            if not sig.should_trade:
                continue

            allowed, reason = self.risk.can_trade(sig)
            if not allowed:
                if reason in ('consecutive_losses', 'daily_loss_limit'):
                    self.notifier.alert_risk(f'{reason} blocked {sym}')
                result['actions'].append({
                    'symbol': sym, 'action': 'blocked', 'reason': reason,
                })
                continue

            if self.mode == 'live' and self.exec:
                if self.exec.has_position(sym):
                    continue

                balance = self.exec.get_balance()
                required = balance * 0.10
                if required < 1:
                    continue

                open_result = self.exec.open_short(sym, sig.price, sig.price, balance)
                if open_result:
                    self.monitor.check_slippage(open_result['slippage_bps'])
                    self.risk.record_trade_result(0, open_result['slippage_bps'])
                    self.record.record_open(open_result, sig)
                    self.notifier.alert_trade(
                        'opened', sym, open_result['fill_price'],
                    )
                    result['actions'].append({
                        'symbol': sym, 'action': 'opened',
                        'fill_price': open_result['fill_price'],
                        'slippage_bps': open_result['slippage_bps'],
                    })
                else:
                    result['actions'].append({'symbol': sym, 'action': 'open_failed'})

            elif self.mode == 'dry_run':
                result['actions'].append({
                    'symbol': sym, 'action': 'dry_run_signal',
                    'imbalance': sig.imbalance, 'price': sig.price,
                })

        return result

    def run_loop(self, exit_interval: int = 2, signal_interval: int = 4):
        """
        主循环：出场检查2秒，信号检查4秒。
        出场检查更频繁，保证跟回测的2秒快照一致。
        """
        logger.info(f"Starting loop: exit={exit_interval}s, signal={signal_interval}s")
        tick = 0
        last_reset_date = None
        while True:
            # 每日重置风控状态
            today = datetime.now().date()
            if last_reset_date != today:
                self.risk.reset_daily()
                last_reset_date = today
            try:
                # 每2秒检查出场
                exit_result = self.run_exits_only()
                if exit_result['actions']:
                    logger.info(f"Exits: {exit_result['actions']}")

                # 每4秒检查信号
                if tick % signal_interval == 0:
                    sig_result = self.run_signals_only()
                    if sig_result['actions']:
                        logger.info(f"Signals: {sig_result['actions']}")

                tick += exit_interval
                time.sleep(exit_interval)

            except KeyboardInterrupt:
                logger.info("Stopped by user")
                break
            except Exception as e:
                logger.error(f"Loop error: {e}", exc_info=True)
                time.sleep(exit_interval)
