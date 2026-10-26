"""
Trading Engine — Main orchestrator.
====================================
Connects all layers: Alpha → Portfolio → Risk → Execution → Monitor
"""
import time
import uuid
from datetime import datetime, timezone
from typing import Optional, Any
# A8 修复 (2026-08-22 回炉): 删除未用 import os / import sqlite3 / List (全文件 grep 零引用)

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
from trading.strategy_config import config_manager, LEVERAGE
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

    def __init__(self, mode='shadow', api_key='', api_secret='', proxy=None, exchange=None):
        self.mode = mode
        import os
        self.exchange_name = (exchange or os.getenv('EXCHANGE_TYPE') or 'binance').lower()

        # Initialize layers
        self.alpha = AlphaEngine()
        self.portfolio = PortfolioManager()
        self.risk = RiskController()
        self.order_mgr = OrderManager()

        # Exchange adapter depends on mode and exchange_name
        if mode == 'shadow':
            self.exchange = ShadowExchange()
        elif self.exchange_name in ('hyperliquid', 'hl'):
            try:
                from quant.hl.broker import HyperliquidBroker
            except ModuleNotFoundError:
                from hl.broker import HyperliquidBroker
            self.exchange = HyperliquidBroker(testnet=(mode == 'paper'))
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
        # Inject config values into state
        self.symbols = self.active_config.universe
        from trading import state as _st
        _stored_cap = _st.get_capital()
        self.capital = _stored_cap if (_stored_cap is not None and _stored_cap > 0) else 1000.0
        self.daily_pnl = 0
        self.peak_prices = {}  # Trailing SL peak price tracking for real/paper modes
        self.submitted_tracker = {}  # {symbol: cycles_count} - track SUBMITTED orders across cycles
        self._recheck_misses = {}  # P0 (2026-08-24): SUBMITTED 复查连续无终态计数 {symbol: misses}
        # A8 修复 (2026-08-22 回炉): 删除只写不读的 self.last_signal_hour 属性 (全仓 grep 无外部读取方,
        # 去重事实源在 DB, 经 _is_dedup_blocked → trading.state 助手读取)

        # Inject Alpha Engine Parameters (dual_mode_1h 冻结参数)
        self.alpha.hold_hours = self.active_config.factor_params.get('hold_hours', 3)
        self.alpha.wick_threshold = self.active_config.factor_params.get('wick_threshold', 0.38)
        self.alpha.body_threshold = self.active_config.factor_params.get('body_threshold', 0.55)
        self.alpha.factor_name = self.active_config.factor

        # Inject Risk Controller Parameters
        self.risk.default_sl = self.active_config.risk_params.get('fixed_sl', 0.03)
        self.risk.default_tp = self.active_config.risk_params.get('take_profit', 0.08)  # P0-FIX: fallback 对齐冻结值 0.08
        self.risk.default_trailing = self.active_config.risk_params.get('trailing_sl', 0.015)
        self.risk.default_timeout = self.active_config.risk_params.get('max_hold_hours', 3)
        self.risk.default_be_threshold = self.active_config.risk_params.get('be_threshold', 0.015)
        self.risk.default_be_buffer = self.active_config.risk_params.get('be_buffer', 0.002)
        self.risk.max_position_pct = self.active_config.allocation_params.get('max_position_pct', 0.80)
        self.risk.max_positions = self.active_config.risk_params.get('max_positions', 5)
        # P2: 同步 portfolio_manager 上限 — 否则其默认 0.40 会把单仓砍半
        self.risk.portfolio_manager.max_single_pos_weight = self.risk.max_position_pct
        self.risk.portfolio_manager.max_concurrent_positions = self.risk.max_positions
        
        # Inject Portfolio Weights
        if 'weights' in self.active_config.allocation_params:
            self.portfolio.FIXED_IC = self.active_config.allocation_params['weights']

        # Inject Behavior Parameters (策略执行行为协议 StrategyProfile)
        self.behavior_params = getattr(self.active_config, 'behavior_params', None) or {}
        if hasattr(self.alpha, 'min_history_bars'):
            self.alpha.min_history_bars = self._behavior('min_history_bars', 72)

        # Instantiate Drawdown Monitor
        self.drawdown_monitor = DrawdownMonitor()

        # Set safety parameters on real/paper exchange and initialize capital
        if mode in ['real', 'paper']:
            try:
                self.exchange.set_safe_leverage_and_margin_mode(self.symbols, leverage=LEVERAGE)
                # Fetch actual account balance at startup to avoid drawdown false alarm
                balance = self.exchange.get_balance()
                if balance and balance.get('margin') is not None and balance['margin'] > 0:
                    self.capital = balance['margin']
                    # P0-13: 用 max() 不覆盖已恢复的 peak_equity，防止重启绕过回撤熔断
                    self.drawdown_monitor.peak_equity = max(self.drawdown_monitor.peak_equity, self.capital)
                    print(f"  [Engine] Initialized capital to actual equity at startup: {self.capital:.2f} USDT (peak_equity={self.drawdown_monitor.peak_equity:.2f})")
                elif balance and balance.get('margin') == 0:
                    # 未注资账户 (margin=0): capital 归零, 不设 peak 基线 —
                    # 否则 peak=1000 虚构值会把零余额误判为 -100% 回撤触发熔断
                    # P0 (2026-08-24): 同步做时代重置 — 清掉旧资金时代残留的
                    # peak/连亏计数/熔断闩锁, 重启后首周期不再吃 -100% 假回撤
                    self.drawdown_monitor.apply_fresh_start('unfunded at startup')
                    print("  [Engine] WARNING: Account unfunded (equity=0) — capital=0, no peak baseline set. Fund the account to enable trading.")
                else:
                    # balance 为 None (例如触发限流或网络抖动): 从数据库 fallback 读取真实资金
                    cap_val = _st.get_capital()
                    if cap_val is not None and cap_val > 0:
                        self.capital = cap_val
                        self.drawdown_monitor.peak_equity = max(self.drawdown_monitor.peak_equity, self.capital)
                        print(f"  [Engine] Loaded last known capital from database as fallback (balance is None): {self.capital:.2f} USDT (peak_equity={self.drawdown_monitor.peak_equity:.2f})")
            except Exception as e:
                print(f"  [Engine] Warning: Startup balance check or leverage setup failed: {e}")
                # BUG-011: Fallback to last known capital from database
                try:
                    cap_val = _st.get_capital()
                    if cap_val is not None and cap_val > 0:
                        self.capital = cap_val
                        self.drawdown_monitor.peak_equity = max(self.drawdown_monitor.peak_equity, self.capital)
                        print(f"  [Engine] Loaded last known capital from database as fallback: {self.capital:.2f} USDT (peak_equity={self.drawdown_monitor.peak_equity:.2f})")
                except Exception as db_err:
                    print(f"  [Engine] Warning: Failed to load fallback capital from database: {db_err}")
        else:
            # Shadow mode: load last saved capital from database to continue from previous state
            try:
                # A7 修复 (2026-08-22 回炉): capital 裸键查询收口到 trading.state.get_capital
                from trading import state as _st
                cap_val = _st.get_capital()
                if cap_val is not None and cap_val > 0:
                    self.capital = cap_val
                    self.drawdown_monitor.peak_equity = max(self.drawdown_monitor.peak_equity, self.capital)
                    print(f"  [Engine] Loaded previous shadow capital from database at startup: {self.capital:.2f} USDT (peak_equity={self.drawdown_monitor.peak_equity:.2f})")
            except Exception as e:
                print(f"  [Engine] Warning: Failed to load previous shadow capital at startup: {e}")

        # P0-15: 所有模式都从 DB 恢复 peak_prices (原来只在 shadow 分支内)
        # real/paper 模式重启后 trailing peak 退化为入场价 → 移动止损被实质性放宽
        try:
            # A7 修复 (2026-08-22 回炉): peak 恢复裸 SQL 收口到 trading.state.load_peaks
            # (键名/过滤条件/逐行容错行为等价; 孤儿键删除改走 del_value, 自带 commit)
            from trading import state as _st
            peak_rows = _st.load_peaks(exclude_peak_equity=True)
            for pk_row in peak_rows:
                symbol = pk_row[0].replace('peak_', '')
                # 过滤非 universe symbol (防止 'equity' 等垃圾数据)
                if symbol not in self.symbols:
                    _st.del_value('trading_log.db', pk_row[0])
                    print(f"  [Engine] Deleted orphan peak_price: {pk_row[0]} (not in universe)")
                    continue
                try:
                    self.peak_prices[symbol] = float(pk_row[1])
                except (ValueError, TypeError):
                    print(f"  [Engine] Warning: Invalid peak_price value for {symbol}: {pk_row[1]}")
            if peak_rows:
                print(f"  [Engine] Loaded peak_prices from database: {self.peak_prices}")
        except Exception as e:
            print(f"  [Engine] Warning: Failed to load peak_prices at startup: {e}")

        # 恢复条件单状态
        self._reconcile_stop_orders_on_startup()

    def _reconcile_stop_orders_on_startup(self):
        """启动时对账：检查交易所上的条件单与本地记录是否一致"""
        if self.mode not in ['real', 'paper']:
            return

        try:
            # P2-SL恢复: 持仓存在但止损单缺失 → 立即补挂 STOP_MARKET (裸奔保护)
            # 必须在 active_stops 早退之前执行 — 崩溃场景下本地可能一条止损记录都没有
            self._restore_missing_stop_orders()

            active_stops = self._get_active_stop_orders()
            if not active_stops:
                print("  [Engine] No active stop orders to reconcile")
                return

            print(f"  [Engine] Reconciling {len(active_stops)} symbols with active stop orders...")

            for symbol, stops in active_stops.items():
                # 检查交易所上的条件单 — 需要同时查 STOP_MARKET 和 LIMIT (TP)
                try:
                    exchange_stops = self.exchange.fetch_open_orders(symbol, params={'stop': True})
                    exchange_regular = self.exchange.fetch_open_orders(symbol)
                    all_exchange_ids = {o['id'] for o in exchange_stops} | {o['id'] for o in exchange_regular}

                    # 检查本地记录的条件单是否还在交易所上
                    for order_type, stop_info in stops.items():
                        order_id = stop_info['order_id']
                        if order_id not in all_exchange_ids:
                            print(f"  [Engine] Stop order {order_type} for {symbol} ({order_id}) not found on exchange, removing from local records")
                            self._delete_active_stop_order(symbol, order_type)
                        else:
                            print(f"  [Engine] Stop order {order_type} for {symbol} ({order_id}) verified on exchange")

                except Exception as e:
                    print(f"  [Engine] Warning: Failed to reconcile stop orders for {symbol}: {e}")

        except Exception as e:
            print(f"  [Engine] Warning: Failed to reconcile stop orders on startup: {e}")

    def _restore_missing_stop_orders(self):
        """持仓在交易所上但没有有效 SL 单时补挂 (重启/断线后资金保护)。"""
        try:
            positions = self.exchange.get_positions()
            if not positions:
                return
            active_stops = self._get_active_stop_orders()
            for symbol, pos in positions.items():
                qty = pos.get('quantity', 0) if isinstance(pos, dict) else getattr(pos, 'quantity', 0)
                if not qty or qty <= 0:
                    continue
                if 'sl' in active_stops.get(symbol, {}):
                    continue  # 已有本地 SL 记录 (上一轮已核实/补挂)
                entry_price = pos.get('entry_price', 0) if isinstance(pos, dict) else getattr(pos, 'entry_price', 0)
                if not entry_price:
                    continue
                side = pos.get('side', 'long') if isinstance(pos, dict) else getattr(pos, 'side', 'long')
                # Recovery follows the same tightest-known-stop rule as patrol.
                sl_price = self._get_dynamic_sl_price(symbol, entry_price, side)
                sl_side = 'sell' if side == 'long' else 'buy'
                print(f"  [Engine] RESTORING missing Stop Loss for {symbol} at {sl_price:.4f} (entry={entry_price:.4f})")
                sl_id = self.exchange.submit_stop_loss(symbol, sl_side, qty, sl_price)
                if sl_id:
                    self._save_active_stop_order(symbol, 'sl', sl_id, sl_price)
                    self.alert.error(f'补挂止损成功: {symbol} @ {sl_price:.4f}')
                else:
                    self.alert.error(f'CRITICAL: 补挂止损失败, 持仓裸奔: {symbol}')
        except Exception as e:
            print(f"  [Engine] Warning: Failed to restore missing stop orders: {e}")

    def _get_active_trade_id(self, symbol: str) -> str:
        try:
            with get_connection("trading_log.db") as conn:
                row = conn.execute(
                    "SELECT trade_id FROM event_log WHERE symbol=? AND event_type='position_opened' ORDER BY created_at DESC LIMIT 1",
                    (symbol,)
                ).fetchone()
            if row and row[0]:
                return row[0]
        except Exception as e:
            print(f"  Warning: Failed to fetch active trade_id for {symbol}: {e}")
        return f"EXIT_{symbol}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"

    def _get_active_position_entry_time(self, symbol: str) -> Optional[str]:
        """Get the entry time of the active trade for a symbol from the database."""
        try:
            active_id = self._get_active_trade_id(symbol)
            if active_id and not active_id.startswith("EXIT_"):
                with get_connection("trading_log.db") as conn:
                    row = conn.execute(
                        "SELECT created_at FROM event_log WHERE trade_id=? AND event_type='position_opened' ORDER BY created_at DESC LIMIT 1",
                        (active_id,)
                    ).fetchone()
                    if row:
                        return row[0]
        except Exception as e:
            print(f"  [Engine] Warning: Failed to fetch entry time for {symbol}: {e}")
        return None

    def _behavior(self, key: str, default: Any = None) -> Any:
        """读取策略执行行为协议参数 (优先 active_config.behavior_params -> DEFAULT_BEHAVIOR_PARAMS -> default)"""
        if hasattr(self, 'behavior_params') and isinstance(self.behavior_params, dict) and key in self.behavior_params:
            return self.behavior_params[key]
        try:
            from trading.strategy_config import DEFAULT_BEHAVIOR_PARAMS
            return DEFAULT_BEHAVIOR_PARAMS.get(key, default)
        except Exception:
            return default

    @property
    def fee_rate_taker(self) -> float:
        """动态 Taker 手续费率 (优先从交易所适配器获取, 默认 0.0005)"""
        if hasattr(self, 'exchange'):
            val = getattr(self.exchange, 'fee_taker', None)
            if isinstance(val, (int, float)):
                return float(val)
        return 0.0005

    @property
    def fee_rate_maker(self) -> float:
        """动态 Maker 手续费率 (优先从交易所适配器获取, 默认 0.0002)"""
        if hasattr(self, 'exchange'):
            val = getattr(self.exchange, 'fee_maker', None)
            if isinstance(val, (int, float)):
                return float(val)
        return 0.0002

    # A8 修复 (2026-08-22 回炉): 整删死方法 _load_last_signal_hour — 其唯一调用方 (:77 属性初始化)
    # 已按 A8 删除后本方法成死代码且内含裸 shadow_state SQL; 加载需求由 trading.state.load_last_signal_periods 承接
    def _save_last_signal_hour(self, symbol: str, ts: str):
        """保存 per-symbol last_signal_hour 到数据库 (Phase 2: 键名收口)"""
        try:
            from trading import state as _st
            _st.set_last_signal_period(symbol, ts)
        except Exception as e:
            print(f"  [Engine] Warning: Failed to save last_signal_hour for {symbol}: {e}")

    def _is_dedup_blocked(self, symbol: str, current_period: str) -> bool:
        """P0-CRITICAL: 去重检查 — 当前周期桶是否已有交易记录 (受行为协议 dedup_bucket 约束)。
        只拦新开仓，不拦 FLAT 平仓和反转 (反转在调用前已处理)。
        """
        try:
            from trading import state as _st
            if _st.get_value('trading_log.db', f'pending_fill_{symbol}') is not None:
                return True  # Unknown fill survives restart; never reopen over it.
            if self._behavior('dedup_bucket', 'day') is None:
                return False
            with get_connection("trading_log.db") as conn_db:
                # 检查 trades 表: 当前周期已有交易 (排除 reconciliation)
                row = conn_db.execute(
                    "SELECT COUNT(*) FROM trades WHERE symbol=? AND signal_period=? AND (exit_type IS NULL OR exit_type != 'reconciliation')",
                    (symbol, current_period)
                ).fetchone()
                if row and row[0] > 0:
                    return True

                # last_signal_hour 二级保护 (Phase 2: 键名收口)
                from trading import state as _st
                if _st.get_last_signal_period(symbol) == current_period:
                    return True

                # 旧全局 key 向后兼容
                if _st.get_value('trading_log.db', _st.K_LEGACY_LAST_SIGNAL) == current_period:
                    return True
            return False
        except Exception as e:
            print(f"  [Engine] CRITICAL: Dedup check failed for {symbol}, blocking for safety: {e}")
            return True

    def _save_peak_price(self, symbol: str, price: float):
        """BUG-002: 保存peak_price到数据库，防止进程重启后丢失 (Phase 2: 收口)"""
        try:
            from trading import state as _st
            _st.set_peak(symbol, price)
        except Exception as e:
            print(f"  [Engine] Warning: Failed to save peak_price for {symbol}: {e}")

    def _delete_peak_price(self, symbol: str):
        """BUG-002: 删除peak_price记录 (Phase 2: 收口)"""
        try:
            from trading import state as _st
            _st.delete_peak(symbol)
        except Exception as e:
            print(f"  [Engine] Warning: Failed to delete peak_price for {symbol}: {e}")

    def _save_peak_bar_ts(self, symbol: str, bar_ts: str):
        """I-1: 持久化 peak 处理进度 (最后一根已处理的 1H bar ts) (Phase 2: 收口)"""
        try:
            from trading import state as _st
            _st.set_peak_bar(symbol, bar_ts)
        except Exception as e:
            print(f"  [Engine] Warning: Failed to save peak_bar ts for {symbol}: {e}")

    def _delete_peak_bar_ts(self, symbol: str):
        try:
            from trading import state as _st
            _st.delete_peak_bar(symbol)
        except Exception:
            pass

    def _load_peak_bar_cache(self, positions) -> dict:
        """I-1: 重启后从 shadow_state 恢复各持仓的 peak 处理进度 (Phase 2: 收口)"""
        from trading import state as _st
        cache = {}
        for symbol in positions:
            v = _st.get_peak_bar(symbol)
            if v:
                cache[_st.peak_bar_key(symbol)] = v
        return cache

    def _clear_peak_tracking(self, symbol: str):
        """I-1: 清理 peak 跟踪三件套 — 内存 peak、处理进度缓存、DB 持久化记录"""
        from trading import state as _st  # A7 修复 (2026-08-22 回炉): 键名收口, 勿手写 f-string 键
        self.peak_prices.pop(symbol, None)
        getattr(self, '_armed_stop_prices', {}).pop(symbol, None)
        if hasattr(self, '_last_peak_bar'):
            self._last_peak_bar.pop(_st.peak_bar_key(symbol), None)
        self._delete_peak_price(symbol)
        self._delete_peak_bar_ts(symbol)
        # A2 修复 (2026-08-22 回炉): 平仓路径统一清掉 stop_{symbol} 残留键 — 旧唯一 delete_stop
        # 调用在 check_exits 尾部清理环, 内部平仓 (_execute_exit→本函数) 后 peak 已被弹出,
        # 该环永远扫不到该标的, stop_{symbol} 会残留并在重启补挂时复活旧止损价
        try:
            _st.delete_stop(symbol)
            _st.del_value('trading_log.db', f'desired_stop_{symbol}')
        except Exception as e:
            print(f"  [Engine] Warning: Failed to delete stop price for {symbol}: {e}")

    def _save_active_stop_order(self, symbol: str, order_type: str, order_id: str, price: float):
        """保存活跃的条件单到数据库"""
        try:
            from trading import state as _st
            _st.save_active_stop_order(symbol, order_type, order_id, price,
                                       datetime.now(timezone.utc).isoformat())
        except Exception as e:
            print(f"  [Engine] Warning: Failed to save active stop order: {e}")

    def _delete_active_stop_order(self, symbol: str, order_type: str = None):
        """删除活跃的条件单记录"""
        try:
            from trading import state as _st
            _st.delete_active_stop_order(symbol, order_type)
        except Exception as e:
            print(f"  [Engine] Warning: Failed to delete active stop order: {e}")

    def _get_active_stop_orders(self) -> dict:
        """获取所有活跃的条件单"""
        try:
            from trading import state as _st
            return _st.load_active_stop_orders()
        except Exception as e:
            print(f"  [Engine] Warning: Failed to get active stop orders: {e}")
            return {}

    def _cleanup_active_stop_orders(self, symbol: str):
        """平仓后清理所有条件单（止损+止盈）"""
        try:
            # 获取数据库中保存的条件单ID
            active_orders = self._get_active_stop_orders()
            has_orders = False
            if symbol in active_orders:
                for order_type, order_info in active_orders[symbol].items():
                    order_id = order_info.get('order_id')
                    if order_id:
                        has_orders = True
                        try:
                            self.exchange.cancel_order_by_id(symbol, order_id)
                            print(f"  [Engine] Cancelled {order_type} order: {order_id}")
                        except Exception as e:
                            print(f"  [Engine] Warning: Failed to cancel {order_type} {order_id}: {e}")

            # 只在有订单时才取消所有挂单
            if has_orders:
                self.exchange.cancel_all_orders(symbol)

            # 删除本地记录
            self._delete_active_stop_order(symbol)
            if has_orders:
                print(f"  [Engine] Cleaned up all orders for {symbol}")
        except Exception as e:
            print(f"  [Engine] Warning: Failed to cleanup orders for {symbol}: {e}")

    def _calculate_funding_paid(self, symbol, entry_dt, exit_dt, notional, pos_side):
        """T-39: actual account settlements first; rate-only adapters stay compatible.

        None means unavailable, not a fabricated zero settlement.
        """
        if self.mode not in ('real', 'paper'):
            return 0.0
        if not hasattr(self.exchange, 'fetch_funding_rate_history'):
            return None
        try:
            import math
            if entry_dt.tzinfo is None:
                entry_dt = entry_dt.replace(tzinfo=timezone.utc)
            rows = self.exchange.fetch_funding_rate_history(
                symbol, int(entry_dt.timestamp() * 1000), int(exit_dt.timestamp() * 1000))
            paid = 0.0
            for row in rows:
                if row.get('fundingPaid') is not None:
                    paid += float(row['fundingPaid'])
                else:
                    paid += float(row.get('fundingRate') or 0) * notional * (1 if pos_side == 'long' else -1)
            if not math.isfinite(paid):
                raise ValueError('Non-finite funding total')
            return paid
        except Exception as exc:
            message = f'Funding history unavailable for {symbol}: {exc}'
            print(f'  [Engine] {message}')
            try:
                self.alert.error(message)
            except Exception:
                pass
            return None

    def _external_exit_type(self, symbol, fills, entry_price, pos_side):
        """T-41: attribute by OID/type, never by the sign of the realized PnL."""
        order_ids = {str(fill['order']) for fill in fills if fill.get('order') is not None}
        stops = self._get_active_stop_orders().get(symbol, {})
        kind, trigger_price = None, None
        for stop_type, info in stops.items():
            if str(info.get('order_id')) in order_ids:
                kind, trigger_price = stop_type, info.get('price')
                break
        if kind is None:
            for fill in fills:
                raw = fill.get('info') or {}
                if not isinstance(raw, dict):
                    raw = {}
                metadata = dict(raw)
                oid = fill.get('order')
                if oid and hasattr(self.exchange, 'fetch_order_metadata'):
                    try:
                        queried = self.exchange.fetch_order_metadata(symbol, str(oid))
                        if isinstance(queried, dict):
                            metadata.update(queried)
                    except Exception as exc:
                        print(f'  [Engine] Exit order attribution unavailable: {exc}')
                trigger = (metadata.get('order_type') or metadata.get('orderType') or {})
                if isinstance(trigger, dict):
                    trigger = trigger.get('trigger', trigger)
                    kind = trigger.get('tpsl') or metadata.get('tpsl')
                    trigger_price = trigger.get('triggerPx') or metadata.get('triggerPx')
                else:
                    label = str(trigger).lower()
                    kind = 'tp' if 'take profit' in label or 'take_profit' in label else (
                        'sl' if 'stop' in label else metadata.get('tpsl'))
                    trigger_price = metadata.get('triggerPx') or metadata.get('stopPrice')
                if kind in ('sl', 'tp'):
                    break
        if kind == 'tp':
            return 'take_profit', ExitType.TAKE_PROFIT, EventType.TAKE_PROFIT_TRIGGERED
        if kind == 'sl':
            try:
                price = float(trigger_price)
                locked = price >= entry_price if pos_side == 'long' else price <= entry_price
            except (TypeError, ValueError):
                locked = False
            if locked and entry_price > 0:
                return 'breakeven_sl', ExitType.BREAKEVEN_SL, EventType.STOP_LOSS_TRIGGERED
            return 'fixed_sl', ExitType.STOP_LOSS, EventType.STOP_LOSS_TRIGGERED
        return 'external', ExitType.EXTERNAL, None

    def _execute_exit(self, symbol: str, reason: str, positions: dict) -> bool:
        """
        统一平仓入口 - 所有平仓逻辑走这个方法。

        Args:
            symbol: 交易对
            reason: 退出原因 (signal/fixed_sl/trailing_sl/take_profit/timeout)
            positions: 持仓字典

        Returns:
            是否成功平仓
        """
        if symbol not in positions:
            return False

        pos = positions[symbol]
        pos_side = pos.get('side', 'long')
        entry_price = pos.get('entry_price', 0)
        qty = pos.get('quantity', 0)
        entry_time = pos.get('entry_time', '')

        if entry_price == 0 or qty == 0:
            print(f"  [Engine] Cannot exit {symbol}: invalid entry_price or quantity")
            return False

        # 获取活跃交易ID
        active_id = self._get_active_trade_id(symbol)

        # 计算当前价格和PnL
        current_price = self.exchange.get_price(symbol) or entry_price
        if entry_price and entry_price > 0:
            pnl_pct = (current_price / entry_price - 1) if pos_side == 'long' else -(current_price / entry_price - 1)
        else:
            pnl_pct = 0.0

        print(f'  EXIT {symbol}: {reason} (pnl={pnl_pct:+.2%})')

        # 创建退出订单
        exit_side = 'sell' if pos_side == 'long' else 'buy'
        exit_order = Order(
            id=str(uuid.uuid4())[:8],
            symbol=symbol,
            direction=Direction.FLAT,
            order_type=OrderType.MARKET,
            quantity=qty,
            price=None,
            intent=None,
        )
        exit_order.trade_id = active_id

        # Log Event ORDER_SUBMITTED
        event_log.order_submitted(
            active_id,
            symbol,
            exit_order.id,
            Direction.FLAT.name,
            exit_order.quantity,
            None
        )

        # 提交订单
        if self.mode == 'shadow':
            # Shadow模式：模拟成交 (扣除双边 0.05% 手续费)
            trade_info = self.exchange.positions.get(symbol, {})
            exit_price = current_price
            gross_pnl = (exit_price - entry_price) * qty if pos_side == 'long' else (entry_price - exit_price) * qty
            fee_entry = entry_price * qty * self.fee_rate_taker
            fee_exit = exit_price * qty * self.fee_rate_taker
            fee_total = fee_entry + fee_exit
            pnl = gross_pnl - fee_total
            pnl_pct = (pnl / (entry_price * qty)) if (entry_price > 0 and qty > 0) else 0.0
            order_filled = True

            # C-shadow 修复 (2026-08-22 验收): 先弹仓再改余额并持久化 — 旧顺序在仓位
            # 仍在册时 _save_positions(), 崩溃/重启后幻影仓复活、保证金二次入账腐蚀账本。
            self.exchange.positions.pop(symbol, None)
            # P0修复: 将 PnL 和返还的保证金更新到 ShadowExchange 余额
            # _execute_exit 绕过了 ShadowExchange.submit_order，必须手动更新余额
            # P1-4/P1-5: 返还保证金 = 名义/LEVERAGE; total 由 get_balance() 重算 (修复双持仓腐蚀)
            self.exchange.balance['free'] += entry_price * qty / LEVERAGE
            self.exchange.balance['free'] += pnl
            exit_order.fee = fee_exit  # P1修复: 设置 exit_order.fee 供 trade_record 使用
            self.exchange.get_balance()  # 重算 total (free + used + unrealized)
            self.exchange._save_positions()  # 持久化更新后的余额到数据库
        else:
            # Real/Paper模式：提交到交易所
            trade_info = self.exchange.submit_order(exit_order)
            if exit_order.status == OrderStatus.FILLED:
                order_filled = True
                exit_price = exit_order.filled_price
                gross_pnl = (exit_price - entry_price) * qty if pos_side == 'long' else (entry_price - exit_price) * qty
                # 双边手续费: 入场费从 event_log 获取 (若获取失败则用估算值)
                fee_entry = 0.0
                try:
                    import json
                    with get_connection("trading_log.db") as conn:
                        row = conn.execute(
                            "SELECT data FROM event_log WHERE trade_id=? AND event_type='order_filled' ORDER BY created_at ASC LIMIT 1",
                            (active_id,)
                        ).fetchone()
                        if row:
                            fee_entry = json.loads(row[0]).get('fee', 0.0) or 0.0
                except Exception:
                    pass
                if fee_entry <= 0:
                    fee_entry = (entry_price * qty * self.fee_rate_taker)
                fee_exit = exit_order.fee if (exit_order.fee is not None and exit_order.fee > 0) else (exit_price * qty * self.fee_rate_taker)
                fee_total = fee_entry + fee_exit
                pnl = gross_pnl - fee_total
                pnl_pct = (pnl / (entry_price * qty)) if (entry_price > 0 and qty > 0) else 0.0
            else:
                print(f'    Failed to fill exit order for {symbol} on exchange!')
                event_log.order_failed(active_id, symbol, 'Failed to fill exit order')
                # P1-FIX (2026-08-17): 平仓失败也要清理 pending_orders, 否则该标的
                # 会卡在 pending 状态, 后续所有周期都报 Duplicate order
                self.order_mgr.cancel_pending(symbol)
                return False

        # 取消条件单
        if self.mode in ['real', 'paper']:
            self._cleanup_active_stop_orders(symbol)

        # Log ORDER_FILLED
        event_log.order_filled(
            active_id,
            symbol,
            exit_order.id,
            exit_price,
            qty,
            exit_order.fee
        )

        # Log
        self.monitor.log_order(exit_order)

        # 创建交易记录
        exit_type_map = {
            'signal': ExitType.SIGNAL,
            'fixed_sl': ExitType.STOP_LOSS,
            'trailing_sl': ExitType.TRAILING_SL,
            'breakeven_sl': ExitType.BREAKEVEN_SL,
            'take_profit': ExitType.TAKE_PROFIT,
            'timeout': ExitType.TIMEOUT,
            'eod': ExitType.EOD,                # P1-3: 20:00 UTC EOD 硬平仓 (2026-08-24 复审: 独立类型, 面板可区分 TMO/EOD)
            'reversal_signal': ExitType.SIGNAL,  # P2-10: 反转平仓 (只平不开)
        }

        # P1-7: entry_time 可能是 datetime, str (ISO), 或 int/float (CCXT 毫秒时间戳)
        if isinstance(entry_time, datetime):
            entry_dt = entry_time
        elif isinstance(entry_time, (int, float)) and entry_time > 0:
            entry_dt = datetime.fromtimestamp(entry_time / 1000, tz=timezone.utc)
        elif isinstance(entry_time, str) and entry_time:
            entry_dt = datetime.fromisoformat(entry_time.replace(' ', 'T'))
        else:
            # P1-X (2026-08-24): exchange.get_positions() 不携带 entry_time —
            # 旧兜底直接写 now() 导致 signal 出场路径的 entry_time == exit_time
            # (SAMSUNG 2026-08-24 案例: 02:00 开仓被记成 05:00)。先从 event_log
            # 的 position_opened 事件恢复真实开仓时刻, 恢复失败才退回 now()。
            entry_dt = None
            try:
                from trading.db import get_connection as _gc
                with _gc("trading_log.db") as _conn:
                    _row = _conn.execute(
                        "SELECT created_at FROM event_log WHERE trade_id=? AND event_type='position_opened' ORDER BY created_at DESC LIMIT 1",
                        (active_id,)
                    ).fetchone()
                if _row and _row[0]:
                    entry_dt = datetime.fromisoformat(str(_row[0]).replace(' ', 'T'))
                    print(f'    [P1-X] {symbol}: entry_time recovered from event_log -> {entry_dt.isoformat()}')
            except Exception as _e:
                print(f'    [Engine] Warning: entry_time recovery failed for {symbol}: {_e}')
            if entry_dt is None:
                entry_dt = datetime.now(timezone.utc)
        if entry_dt.tzinfo is None:
            entry_dt = entry_dt.replace(tzinfo=timezone.utc)

        exit_dt = datetime.now(timezone.utc)
        funding_paid = self._calculate_funding_paid(symbol, entry_dt, exit_dt, entry_price * qty, pos_side)
        pnl -= funding_paid or 0.0
        pnl_pct = pnl / (entry_price * qty) if entry_price > 0 and qty > 0 else 0.0
        record_reason = reason + (' [funding unavailable]' if funding_paid is None else '')

        # #7: Get signal bar next-open price for slippage tracking
        signal_open_price = 0.0
        try:
            with get_connection('alpha_os.db') as conn:
                row = conn.execute(
                    'SELECT open FROM ohlcv_1h WHERE symbol=? AND ts > ? ORDER BY ts ASC LIMIT 1',
                    (symbol, entry_dt.strftime('%Y-%m-%d %H:%M:%S'))
                ).fetchone()
                if row:
                    signal_open_price = row[0]
        except Exception:
            pass

        trade_record = TradeRecord(
            id=str(uuid.uuid4())[:8],
            symbol=symbol,
            direction=Direction.LONG if pos_side == 'long' else Direction.SHORT,
            alpha_name=self.alpha.factor_name,
            entry_price=entry_price,
            exit_price=exit_price,
            quantity=qty,
            entry_time=entry_dt,
            exit_time=datetime.now(timezone.utc),
            exit_type=exit_type_map.get(reason, ExitType.SIGNAL),
            pnl=pnl,
            pnl_pct=pnl_pct,
            fee_total=fee_total,  # P0-2: 记录双边手续费 (entry + exit)
            score=0,
            confidence=0,
            reason=record_reason,
            funding_paid=funding_paid,
            signal_open_price=signal_open_price,
        )
        trade_record.trade_id = active_id
        recorded = self.monitor.log_trade(trade_record)

        # Count a lifecycle only after a new durable trade row was written.
        if recorded is not False:
            try:
                self.drawdown_monitor.record_trade_result(pnl_pct)
            except Exception as e:
                print(f'  [Engine] Warning updating consecutive-loss counter: {e}')

        # T-40: an optional event must not prevent cleanup after a durable close.
        try:
            event_log.position_closed(active_id, symbol, exit_price, pnl, pnl_pct, reason)
        except Exception as e:
            print(f'  [Engine] Warning logging position_closed (accounted): {e}')

        # Save DataSnapshot Exit
        try:
            hold_hours = (datetime.now(timezone.utc) - entry_dt).total_seconds() / 3600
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
        try:
            self.alert.trade_close(symbol, pnl, pnl_pct, record_reason)
        except Exception as e:
            print(f'  [Engine] Warning sending close notification (accounted): {e}')
        finally:
            self._clear_peak_tracking(symbol)
            if hasattr(self.exchange, 'positions') and symbol in self.exchange.positions:
                self.exchange.positions.pop(symbol, None)
            positions.pop(symbol, None)

        return True

    def _get_daily_pnl_pct(self) -> float:
        """Calculate daily PnL percentage based on equity since midnight."""
        try:
            # Find the first equity entry recorded today (since midnight local time)
            today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            with get_connection("trading_log.db") as conn:
                row = conn.execute(
                    "SELECT equity FROM equity WHERE ts >= ? ORDER BY ts ASC LIMIT 1",
                    (today_start,)
                ).fetchone()

            if row and row[0] > 0:
                start_equity = row[0]
                # Wave 1.4: 实时 mark equity, 不吃半周期陈旧 capital
                return (self._get_mark_equity() - start_equity) / start_equity
        except Exception as e:
            print(f"  [Engine] Warning calculating daily PnL: {e}")
        return 0.0

    def _get_mark_equity(self) -> float:
        """P1-1: 实时 mark-to-market 权益。
        shadow = 虚拟交易所 total (free + 占用保证金 + 未实现盈亏);
        real/paper = 交易所 margin。失败时回退 self.capital。"""
        try:
            balance = self.exchange.get_balance()
            if self.mode == 'shadow' and balance and balance.get('total') is not None:
                return float(balance['total'])
            if balance and balance.get('margin') is not None and balance.get('margin') > 0:
                return float(balance['margin'])
        except Exception as e:
            print(f'  [Engine] Warning fetching mark equity: {e}')
        # 若无法获取实时 balance，优先使用 DB 内真实已持久化的资本，严禁 fallback 到虚构默认值
        try:
            from trading import state as _st
            cap_val = _st.get_capital()
            if cap_val is not None and cap_val > 0:
                return cap_val
        except Exception:
            pass
        return self.capital

    def _get_dynamic_sl_price(self, symbol, entry_price, pos_side):
        """P2-18: 重启/重挂 SL 时优先恢复策略级动态止损绝对价 (Phase 2: 收口)。"""
        from trading import state as _st
        candidates = [_st.get_stop(symbol), _st.get_float(f'desired_stop_{symbol}')]
        stop_order = self._get_active_stop_orders().get(symbol, {}).get('sl', {})
        candidates.append(stop_order.get('price'))
        candidates.append(getattr(self, '_armed_stop_prices', {}).get(symbol))
        valid = [float(value) for value in candidates
                 if isinstance(value, (int, float)) and value > 0]
        if valid:
            return max(valid) if pos_side == 'long' else min(valid)
        sl_pct = self.risk.default_sl
        return entry_price * (1 - sl_pct) if pos_side == 'long' else entry_price * (1 + sl_pct)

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

        # Check drawdown with real margin balance (including unrealized pnl)
        margin_equity = self._get_mark_equity()

        dd_state = self.drawdown_monitor.check_drawdown(margin_equity, daily_pnl_pct=daily_pnl_pct, health_score=health_score)
        if dd_state.should_stop:
            print(f"🚨 KILL SWITCH ACTIVE: {dd_state.stop_reason}")
            self.alert.error(f"实盘交易熔断挂起！原因: {dd_state.stop_reason}")
            event_log.log(EventType.CIRCUIT_BREAKER, data={'reason': dd_state.stop_reason})
            # NOTE: Returning early here only skips signal generation and entry order submission.
            # check_exits() is called independently in the main run() loop, meaning active positions 
            # will still be monitored and exited for risk management (TP/SL) even under circuit breaker.
            return

        # 未注资守卫: real/paper 模式下账户权益为 0 时跳过信号与下单 (避免 0 资金算术
        # 与无意义下单重试); check_exits 仍在主循环独立执行
        if self.mode in ['real', 'paper'] and self.capital <= 0:
            print(f'\n[{datetime.now(timezone.utc).strftime("%H:%M:%S")}] Trading cycle [{self.mode}] — account unfunded (capital=0), skip signal generation')
            return

        # Preflight Gate: real/paper 模式下检查 preflight_passed
        # preflight_gate.py 每天 13:30 UTC 写入 shadow_state, 不过则禁止开仓
        if self.mode in ['real', 'paper']:
            try:
                # P1 修复 (2026-08-22): 旧实现引用不存在的 self.db_path 并硬编码 /opt/xnlh/data,
                # 非服务器环境下异常被吞 → preflight 安全门静默失效。现统一走 get_db_path 解析器。
                from trading import state as _st
                _raw = _st.get_value('trading_log.db', _st.K_PREFLIGHT_PASSED)
                _row = (_raw,) if _raw is not None else None
                if _row:
                    import json as _json
                    _pf = _json.loads(_row[0])
                    if not _pf.get('passed', True):
                        _pf_ts = _pf.get('ts', '?')[:19]
                        print(f'\n[{datetime.now(timezone.utc).strftime("%H:%M:%S")}] Trading cycle [{self.mode}] — preflight gate FAILED ({_pf_ts}), skip signal generation')
                        return
            except Exception as _pf_err:
                # P2 修复 (2026-08-24): fail-open 语义保留 (键未写入不得永久阻塞交易),
                # 但读取异常不可再静默 — 安全门失效必须留痕+推送 (对齐 F2 先例)
                print(f'  [Engine] WARNING: preflight gate read failed ({_pf_err}), gate INERT this cycle')
                try:
                    self.alert.error(f'🚨 preflight 门读取失败, 本周期失效(不阻塞): {_pf_err}')
                except Exception:
                    pass

        # Breadth Gate (BREADTH_GATE_20260903, 2026-09-03 接线): ON = 市场高位
        # 急坠周期活跃, 跳过信号生成 (同 kill switch 语义: 只拦新开仓,
        # check_exits 在主循环独立执行, 持仓止损/止盈/EOD 照管)。
        # 状态由 run_daily step46 周二写入 (判定 FAIL 时不覆盖 — fail-closed)。
        if self.mode in ['real', 'paper']:
            try:
                from trading import state as _st
                _bg = _st.get_breadth_gate()
                if _bg is not None and _bg.get('state') == 'ON':
                    _bg_day = str(_bg.get('day', '?'))
                    _bg_trig = str((_bg.get('cycle') or {}).get('trigger', '?'))
                    print(f'\n[{datetime.now(timezone.utc).strftime("%H:%M:%S")}] Trading cycle [{self.mode}] — breadth gate ON (周期 {_bg_trig}, 判定 {_bg_day}), skip signal generation')
                    return
            except Exception as _bg_err:
                # 读失败不拦 (与 preflight fail-open 语义一致), 但必须留痕+告警
                print(f'  [Engine] WARNING: breadth gate read failed ({_bg_err}), gate INERT this cycle')
                try:
                    self.alert.error(f'🚨 breadth gate 读取失败, 本周期失效(不阻塞): {_bg_err}')
                except Exception:
                    pass

        # 0.1 Update capital and log cycle header
        print(f'\n[{datetime.now(timezone.utc).strftime("%H:%M:%S")}] Trading cycle [{self.mode}] - Polling Alpha Engine...')

        # Update capital from real mark-to-market equity before order sizing
        # P1-1: shadow 模式下 equity = 虚拟交易所 total, capital 跟随 (复利/缩仓生效)
        mark_equity = self._get_mark_equity()
        if mark_equity > 0 and mark_equity != self.capital:
            self.capital = mark_equity
            print(f'  [Engine] Updated capital to mark equity: {self.capital:.2f} USDT')
            event_log.log(EventType.CAPITAL_UPDATED, data={'capital': self.capital})

        # 1. Alpha Engine: Generate signals
        print('  [1/6] Alpha Engine...')
        raw_signals = self.alpha.generate_signals(self.symbols)
        signal_map = {s.symbol: s for s in raw_signals}

        # 周期去重: 依据行为协议 dedup_bucket 设定周期标识
        dedup_bucket = self._behavior('dedup_bucket', 'day')
        now_utc_sig = datetime.now(timezone.utc)
        if dedup_bucket == 'hour':
            sig_period = f"{now_utc_sig.strftime('%Y-%m-%d-%H')}-h"
        elif dedup_bucket == 'day':
            sig_period = f"{now_utc_sig.strftime('%Y-%m-%d')}-d"
        else:
            sig_period = f"{now_utc_sig.strftime('%Y-%m-%d-%H-%M-%S')}-none"

        # Generate signals for all symbols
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
            # 如果Alpha Engine没有返回信号（信号锁），不生成FLAT，保持现有仓位

        # Log signals with deduplication
        now_utc = datetime.now(timezone.utc)
        current_period = f"{now_utc.strftime('%Y-%m-%d')}-d"  # 日桶 (non-FLAT)
        current_hour = f"{now_utc.strftime('%Y-%m-%dT%H:')}"  # 小时桶 (FLAT)

        if not hasattr(self, '_last_logged_signals'):
            self._last_logged_signals = {}

        for sig in signals:
            if sig.direction != Direction.FLAT:
                # Non-FLAT: console only — DB/alert/event_log deferred to after dedup check with status
                print(f'    {sig.symbol}: {sig.direction.name} score={sig.score:.4f} conf={sig.confidence:.2f}')
            else:
                # FLAT: deduplicate per-hour (was per-day, changed for observability)
                # 每小时 bar 闭合时 flag 一次，确认引擎在正常评估信号
                flat_key = f'flat_{sig.symbol}'
                if self._last_logged_signals.get(flat_key) != current_hour:
                    # DB-level check: prevent duplicate FLAT across engine restarts (per-hour)
                    try:
                        with get_connection('trading_log.db') as conn_db:
                            # 匹配当前小时前缀 (ts 格式: ISO T 或空格分隔)
                            existing = conn_db.execute(
                                "SELECT 1 FROM signals WHERE symbol=? AND direction='FLAT' AND (ts LIKE ? OR ts LIKE ?)",
                                (sig.symbol, f"{current_hour}%", f"{current_hour.replace('T', ' ')}%")
                            ).fetchone()
                        if existing:
                            self._last_logged_signals[flat_key] = current_hour
                            continue
                    except Exception:
                        pass
                    self._last_logged_signals[flat_key] = current_hour
                    self.monitor.log_signal(sig, status='FLAT')
                    print(f'    {sig.symbol}: FLAT (Standby for hour {current_hour})')
                elif sig.symbol in positions:
                    print(f'    {sig.symbol}: FLAT (Active Position Exit Signal)')

        # Load prices for FLAT signal handling (Phase 1b: 读取收口)
        if self.mode == 'shadow':
            from data.market_store import get_latest_close
            from trading.db import get_db_path as _gdbp
            _adb = _gdbp('alpha_os.db')
            for symbol in self.symbols:
                _px = get_latest_close(_adb, symbol)
                if _px is not None:
                    self.exchange.set_price(symbol, _px)

        # Handle FLAT signals - close positions (使用统一平仓方法)
        flat_signals = [s for s in signals if s.direction == Direction.FLAT]
        for sig in flat_signals:
            if sig.symbol in positions:
                print(f'    Closing {sig.symbol} position (FLAT signal)')
                self._execute_exit(sig.symbol, 'signal', positions)

        active_signals = [s for s in signals if s.direction in (Direction.LONG, Direction.SHORT)]

        # Handle Reversal signals (反手信号：持多收空 / 持空收多, 依据 reversal_mode 行为协议)
        reversal_mode = self._behavior('reversal_mode', 'close_only')
        _failed_reversals = set()
        _reversed_symbols = set()  # 已按反转平仓的 symbol
        for sig in active_signals:
            if sig.symbol in positions:
                pos = positions[sig.symbol]
                pos_side = 'long' if pos.get('side') == 'long' else 'short'
                if (pos_side == 'long' and sig.direction == Direction.SHORT) or \
                   (pos_side == 'short' and sig.direction == Direction.LONG):
                    msg = 'close-only, no reverse open' if reversal_mode == 'close_only' else 'full reverse'
                    print(f'    [Engine] Reversal signal for {sig.symbol}: closing {pos_side.upper()} ({msg})')
                    exit_ok = self._execute_exit(sig.symbol, 'reversal_signal', positions)
                    if exit_ok:
                        if reversal_mode == 'close_only':
                            _reversed_symbols.add(sig.symbol)
                    else:
                        print(f'    [Engine] CRITICAL: Reversal exit failed for {sig.symbol}')
                        self.alert.error(f'反转平仓失败: {sig.symbol}')
                        _failed_reversals.add(sig.symbol)

        # Remove signals whose reversal exit failed / in close_only succeeded (不再开新仓)
        if _failed_reversals or _reversed_symbols:
            active_signals = [s for s in active_signals
                              if s.symbol not in _failed_reversals and s.symbol not in _reversed_symbols]

        # P0-CRITICAL 修复: 去重逻辑从 alpha_engine 移到这里 — 只拦全新开仓，不拦 FLAT 平仓和反转。
        # 反转信号豁免去重 (已平旧仓，必须开新仓，否则裸奔 FLAT)
        _dedup_blocked = set()
        for sig in active_signals:
            if sig.symbol not in positions and sig.symbol not in _reversed_symbols:
                if self._is_dedup_blocked(sig.symbol, sig_period):
                    print(f'    {sig.symbol}: {sig.direction.name} signal BLOCKED by dedup (already traded this period)')
                    _dedup_blocked.add(sig.symbol)
        if _dedup_blocked:
            active_signals = [s for s in active_signals if s.symbol not in _dedup_blocked]

        # Holiday Guard (2026-09-04): 正股市场法定休市日拦截全新开仓 (受 holiday_guard 协议约束)
        _holiday_blocked = set()
        if self._behavior('holiday_guard', True):
            try:
                from config.market_calendar import is_market_holiday
                for sig in active_signals:
                    if sig.symbol not in positions and sig.symbol not in _reversed_symbols:
                        is_hol, hol_name = is_market_holiday(sig.symbol, now_utc.date())
                        if is_hol:
                            print(f"    {sig.symbol}: {sig.direction.name} signal BLOCKED by holiday guard ({hol_name})")
                            _holiday_blocked.add(sig.symbol)
                if _holiday_blocked:
                    active_signals = [s for s in active_signals if s.symbol not in _holiday_blocked]
            except Exception as _hol_err:
                print(f"  [Engine] WARNING: holiday guard check failed ({_hol_err})")

        # P1-F: last_signal_hour 保存移到订单成交后 (见下方 FILLED 处理)
        # 旧逻辑在此处预存，若后续下单失败则本周期无法重试
        _pending_signal_symbols = set()
        for sig in active_signals:
            if sig.direction != Direction.FLAT:
                _pending_signal_symbols.add(sig.symbol)

        # === 信号 DB 日志：日桶去重 + 执行状态 ===
        # 每个 symbol 每天只写一条，带 EXECUTED/BLOCKED/REVERSAL/HOLDING 状态
        for sig in signals:
            if sig.direction == Direction.FLAT:
                continue

            # 确定执行状态
            if sig.symbol in _reversed_symbols:
                sig_status = 'REVERSAL'
            elif sig.symbol in _dedup_blocked:
                sig_status = 'BLOCKED'
            elif sig.symbol in _holiday_blocked:
                sig_status = 'BLOCKED_HOLIDAY'
            elif sig.symbol in positions:
                sig_status = 'HOLDING'
            else:
                sig_status = 'EXECUTED'

            # 日桶去重：每个 symbol 每天只写一条非 FLAT 信号
            dedup_key = f'nonflat_{sig.symbol}'
            if self._last_logged_signals.get(dedup_key) != sig_period:
                # DB 级检查：防止重启后重复 — 匹配整天 (P2: 双格式兼容 'T'/空格分隔)
                _day = now_utc.strftime('%Y-%m-%d')
                try:
                    with get_connection('trading_log.db') as conn_db:
                        existing = conn_db.execute(
                            "SELECT 1 FROM signals WHERE symbol=? AND direction!='FLAT' AND (ts LIKE ? OR ts LIKE ?) LIMIT 1",
                            [sig.symbol, f"{_day}T%", f"{_day} %"]
                        ).fetchone()
                    if existing:
                        self._last_logged_signals[dedup_key] = sig_period
                        continue
                except Exception:
                    pass
                self._last_logged_signals[dedup_key] = sig_period
                self.monitor.log_signal(sig, status=sig_status)
                self.alert.signal(sig.symbol, sig.direction.name, sig.score, sig.confidence, sig.reason)
                event_log.signal_generated(
                    trade_id=sig.trade_id,
                    symbol=sig.symbol,
                    direction=sig.direction.name,
                    score=sig.score,
                    confidence=sig.confidence,
                    reason=f'{sig.reason} | {sig_status}'
                )
                print(f'    {sig.symbol}: {sig.direction.name} {sig_status} (logged to DB)')

        # Filter to only non-FLAT signals for trading
        if active_signals:
            signals = active_signals
            
            # 2. Portfolio Manager: Allocate weights
            print('  [2/6] Portfolio Manager...')
            targets = self.portfolio.allocate(signals, universe=self.symbols)
            for t in targets:
                print(f'    {t.symbol}: {t.direction.name} weight={t.weight:.1%}')

            # 3. Risk Controller: Approve/reject
            print('  [3/6] Risk Controller...')
            # P0-FIX (2026-08-16): balance 在 run_cycle 作用域内从未赋值 (f519593 重构时
            # 移除了局部 balance 变量但留下引用) — 首个非空信号周期必然 NameError 崩溃,
            # 表现为引擎活着但永远开不了仓。就地安全获取可用保证金, 失败退回 capital。
            _avail_margin = self.capital
            try:
                _bal = self.exchange.get_balance()
                if _bal and _bal.get('free') is not None:
                    _avail_margin = float(_bal['free'])
            except Exception as _e:
                print(f'  [Engine] Warning: free margin fetch failed, fallback to capital: {_e}')
            intents = self.risk.approve(targets, current_positions=positions, daily_pnl_pct=self.daily_pnl, total_capital=self.capital, available_margin=_avail_margin)
            _sig_map = {s.symbol: s for s in signals}
            for intent in intents:
                # Match trade_id from active signals
                sig = _sig_map.get(intent.symbol)
                if sig:
                    intent.trade_id = sig.trade_id
                # 决策日志延迟到实际下单时记录，避免 "Already LONG, skipping" 也写日志

            if intents:
                # 4. Order Manager: Generate orders
                print('  [4/6] Order Manager...')
                current_prices = {}

                # Load prices from database (for shadow mode) — Phase 1b: 读取收口
                if self.mode == 'shadow':
                    from data.market_store import get_latest_open
                    from trading.db import get_db_path as _gdbp
                    _adb = _gdbp('alpha_os.db')
                    for symbol in self.symbols:
                        _px = get_latest_open(_adb, symbol)
                        if _px is not None:
                            current_prices[symbol] = _px
                            if hasattr(self.exchange, 'set_price'):
                                self.exchange.set_price(symbol, _px)
                else:
                    for symbol in self.symbols:
                        price = self.exchange.get_price(symbol)
                        if price:
                            current_prices[symbol] = price

                positions = self.exchange.get_positions()
                if positions is None:
                    print('  [Engine] CRITICAL: get_positions() returned None during order processing, skipping new orders this cycle')
                    return

                # 获取实际可用自由保证金（开启第三仓/扫尾仓最大额度全开模式）
                free_margin = None
                if hasattr(self.exchange, 'get_balance'):
                    try:
                        bal = self.exchange.get_balance()
                        if bal and 'free' in bal:
                            free_margin = float(bal['free'])
                    except Exception as e:
                        print(f'    [Engine] Warning: Could not fetch free margin: {e}')

                orders = []
                for intent in intents:
                    price = current_prices.get(intent.symbol)
                    if price:
                        sig = _sig_map.get(intent.symbol)
                        # P2-14: 迟到入场门 — 信号 bar 收线超过门限不再追入 (受 late_entry_max_min 约束)
                        # (回测口径 = 信号 bar 下一根开盘入场, 迟到会造成成交价失真)
                        late_max = self._behavior('late_entry_max_min', 65)
                        if late_max is not None and sig and intent.direction != Direction.FLAT:
                            bar_age_min = (datetime.now(timezone.utc) - sig.timestamp).total_seconds() / 60
                            if bar_age_min > late_max:
                                print(f'    {intent.symbol}: STALE signal (bar closed {bar_age_min:.0f}min ago > {late_max}min), skip entry')
                                event_log.log(EventType.SIGNAL_REJECTED, data={
                                    'symbol': intent.symbol, 'reason': f'stale signal {bar_age_min:.0f}min',
                                })
                                continue
                        # P1-6: 跳空穿越动态 SL 门 — 开盘已越过 SL 则放弃入场 (与回测 317-324 对齐)
                        if sig and sig.sl_price and intent.direction != Direction.FLAT:
                            gap_through_sl = (
                                (intent.direction == Direction.LONG and price <= sig.sl_price) or
                                (intent.direction == Direction.SHORT and price >= sig.sl_price)
                            )
                            if gap_through_sl:
                                print(f'    {intent.symbol}: GAP through dynamic SL (price={price:.4f} sl={sig.sl_price:.4f}), skip entry')
                                event_log.log(EventType.SIGNAL_REJECTED, data={
                                    'symbol': intent.symbol, 'reason': 'gap through dynamic SL',
                                    'price': price, 'sl_price': sig.sl_price,
                                })
                                continue
                        # 策略级动态止损绝对价 → 百分比 (取更紧者; 供实盘 STOP_MARKET 挂单)
                        if sig and sig.sl_price:
                            intent.stop_loss = min(intent.stop_loss, abs(1 - sig.sl_price / price))
                        order = self.order_mgr.process_intent(
                            intent, price, self.capital, positions,
                            available_free_margin=free_margin
                        )
                        if order:
                            orders.append(order)
                            # 决策日志：只在实际下单时记录，不记 "Already LONG, skipping"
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
                            print(f'    {order.symbol}: {order.order_type.value} qty={order.quantity:.4f}')
                            if free_margin is not None:
                                # P1-4: 实际占用保证金 = 名义 / LEVERAGE
                                free_margin = max(0.0, free_margin - (order.quantity * price / LEVERAGE))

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
                        
                        try:
                            trade_info = self.exchange.submit_order(order)
                        except Exception as submit_err:
                            print(f'    [Engine] CRITICAL: submit_order exception for {order.symbol}: {submit_err}')
                            event_log.order_failed(order.trade_id, order.symbol, f'submit_order exception: {submit_err}')
                            self.order_mgr.on_order_cancelled(order)
                            self.alert.error(f'下单异常: {order.symbol} - {submit_err}')
                            continue
                        if order.status == OrderStatus.FILLED:
                            self._finalize_filled_entry(order, trade_info, sig_period,
                                                        _pending_signal_symbols, _sig_map)
                        else:
                            # P1-FIX (2026-08-17) + C-pending 修复 (2026-08-22 验收):
                            # SUBMITTED = 交易所状态未确认。旧修正注释说"不清 pending",
                            # 实际却调 on_order_filled — 其实现就是删 pending, 去重键失效
                            # 形成重复开仓窗口。现改为: 先向交易所查证终态,
                            #   FILLED   → 清 pending 入对账流程
                            #   CANCELLED→ 清 pending 允许重试
                            #   仍挂单/查询失败 → pending 保留, 杜绝重复开仓窗口
                            if order.status == OrderStatus.SUBMITTED:
                                cnt = self.submitted_tracker.get(order.symbol, 0) + 1
                                self.submitted_tracker[order.symbol] = cnt
                                if cnt >= 2:
                                    self.alert.error(
                                        f'{order.symbol} 订单 SUBMITTED 已 {cnt} 个周期未确认! '
                                        f'需人工检查交易所订单状态'
                                    )
                                    print(f'    {order.symbol}: SUBMITTED watchdog ALERT ({cnt} cycles)')
                                else:
                                    print(f'    {order.symbol}: SUBMITTED (pending reconciliation, cycle {cnt})')
                                _confirmed = False
                                try:
                                    _confirmed = self.exchange.update_order(order)
                                except Exception as _uo_err:
                                    print(f'    {order.symbol}: update_order error: {_uo_err}')
                                if _confirmed and order.status == OrderStatus.FILLED:
                                    self.submitted_tracker.pop(order.symbol, None)
                                    print(f'    {order.symbol}: SUBMITTED -> FILLED (exchange confirmed)')
                                    self._finalize_filled_entry(order, None, sig_period,
                                                                _pending_signal_symbols, _sig_map)
                                elif _confirmed and order.status == OrderStatus.CANCELLED:
                                    self.submitted_tracker.pop(order.symbol, None)
                                    event_log.order_failed(order.trade_id, order.symbol, 'SUBMITTED order confirmed cancelled on exchange')
                                    self.order_mgr.on_order_cancelled(order)
                            else:
                                # Order confirmed or failed - clear tracker
                                self.submitted_tracker.pop(order.symbol, None)
                                event_log.order_failed(order.trade_id, order.symbol, 'Order execution failed on exchange')
                                self.order_mgr.on_order_cancelled(order)
            else:
                print('    All signals rejected by risk manager')
        else:
            print('    No active signals')

        # P0 (2026-08-24): SUBMITTED 开仓单周期性复查 — -4116 恢复分支留下的无
        # exchange_order_id 的 SUBMITTED 单会让 update_order 前置校验永不通过。
        # 按 clientOrderId 重查终态闭环: FILLED→_finalize_filled_entry /
        # 终态拒绝→清 pending / 连续 5 个复查周期无终态→cancel_pending+CRITICAL。
        if self.submitted_tracker:
            try:
                self._recheck_submitted_entries(
                    sig_period, _pending_signal_symbols,
                    _sig_map if active_signals else {}
                )
            except Exception as recheck_err:
                print(f'  [Engine] submitted-entry recheck error (non-fatal): {recheck_err}')

        # NOTE: sync_dashboard_state() 由 run() 循环统一调用，此处不再重复调用
        # (旧代码在此处调用一次，run() 又调用一次 = 每周期双写 DB)

    def _finalize_filled_entry(self, order, trade_info, sig_period, pending_symbols, sig_map):
        """成交后统一收口 (2026-08-22 验收): 主提交路径与 SUBMITTED->FILLED 交易所
        确认路径共用 - 去重持久化/动态SL持久化/交易所SL+TP条件单/事件日志/快照/
        平仓记账。旧确认路径只清 pending, 仓位裸奔至巡检补挂且无事件可查。"""
        self.monitor.log_order(order)
        self.order_mgr.on_order_filled(order)
        print(f'    {order.symbol}: FILLED @ {order.filled_price:.2f}')
        self.alert.trade_open(order.symbol, order.direction.name, order.filled_price, order.filled_quantity)


        # P1-F: 订单成交后才保存 last_signal_hour (受 dedup_bucket 行为协议约束) — 防止下单失败时锁死本周期
        if order.symbol in pending_symbols:
            if self._behavior('dedup_bucket', 'day') is not None:
                self._save_last_signal_hour(order.symbol, sig_period)
            # C-1 修复 (2026-08-22 验收): 删除对已移除属性
            # self.last_signal_hour 的写入 — A8 删了初始化但漏删此处,
            # 每次订单成交必抛 AttributeError, 致交易所 SL/TP 挂单段
            # 永远执行不到。DB 写入(上行)是唯一事实源。
            pending_symbols.discard(order.symbol)

        # 策略级动态止损绝对价: 持久化 (重启恢复)
        if order.direction != Direction.FLAT:
            sig = sig_map.get(order.symbol)
            if sig and sig.sl_price:
                # P0-FIX (2026-08-17): shadow 模式用 self.exchange.positions,
                # real/paper 模式没有该属性 → 用 hasattr 保护, 统一走 DB 持久化
                if hasattr(self.exchange, 'positions'):
                    pos = self.exchange.positions.get(order.symbol)
                    if pos is not None:
                        pos['stop_price'] = sig.sl_price
                try:
                    from trading import state as _st
                    _st.set_stop(order.symbol, sig.sl_price)
                except Exception:
                    pass
                print(f'    {order.symbol}: dynamic SL @ {sig.sl_price:.4f}')

        # === P0-A 修复: 条件单优先于日志, 日志写入降级保护 ===
        if order.direction != Direction.FLAT:
            # 1. 先挂交易所条件单 (最高优先级, 保护资金)
            if self.mode in ['real', 'paper']:
                try:
                    sl_pct = order.intent.stop_loss if (order.intent and order.intent.stop_loss) else self.risk.default_sl
                    sl_side = 'sell' if order.direction == Direction.LONG else 'buy'
                    sl_price = order.filled_price * (1 - sl_pct) if order.direction == Direction.LONG else order.filled_price * (1 + sl_pct)
                    print(f"    [Engine] Submitting exchange-hosted Stop Loss for {order.symbol} at {sl_price:.4f}...")
                    sl_id = self.exchange.submit_stop_loss(order.symbol, sl_side, order.filled_quantity, sl_price)
                    if sl_id:
                        print(f"    [Engine] Exchange Stop Loss order set successfully: {sl_id}")
                        self._save_active_stop_order(order.symbol, 'sl', sl_id, sl_price)
                    else:
                        print(f"    [Engine] CRITICAL: Failed to submit Exchange Stop Loss order for {order.symbol}!")
                        self.alert.error(f"交易所挂单止损失败! 标的: {order.symbol}")
                except Exception as e:
                    print(f"    [Engine] Exchange Stop Loss submission error: {e}")

                try:
                    tp_pct = order.intent.take_profit if (order.intent and order.intent.take_profit) else self.risk.default_tp
                    tp_side = 'sell' if order.direction == Direction.LONG else 'buy'
                    tp_price = order.filled_price * (1 + tp_pct) if order.direction == Direction.LONG else order.filled_price * (1 - tp_pct)
                    print(f"    [Engine] Submitting exchange-hosted Take Profit for {order.symbol} at {tp_price:.4f}...")
                    tp_id = self.exchange.submit_take_profit(order.symbol, tp_side, order.filled_quantity, tp_price)
                    if tp_id:
                        print(f"    [Engine] Exchange Take Profit order set successfully: {tp_id}")
                        self._save_active_stop_order(order.symbol, 'tp', tp_id, tp_price)
                    else:
                        print(f"    [Engine] Failed to submit Exchange Take Profit order for {order.symbol}!")
                except Exception as e:
                    print(f"    [Engine] Exchange Take Profit submission error: {e}")

            # 2. 再写事件日志 (best effort, 失败不阻断后续流程)
            try:
                event_log.log_batch([
                    (EventType.ORDER_FILLED, order.trade_id, order.symbol, {
                        'order_id': order.id,
                        'filled_price': order.filled_price,
                        'filled_quantity': order.filled_quantity,
                        'fee': order.fee,
                    }),
                    (EventType.POSITION_OPENED, order.trade_id, order.symbol, {
                        'direction': order.direction.name,
                        'entry_price': order.filled_price,
                        'quantity': order.filled_quantity,
                    }),
                ])
            except Exception as log_err:
                print(f'  [Engine] WARNING: event log write failed (non-fatal): {log_err}')
        else:
            # FLAT (平仓) - 仅记日志, 不需要挂条件单
            try:
                event_log.order_filled(
                    order.trade_id, order.symbol, order.id,
                    order.filled_price, order.filled_quantity, order.fee
                )
            except Exception as log_err:
                print(f'  [Engine] WARNING: event log write failed (non-fatal): {log_err}')

        # Save DataSnapshot Position
        try:
            snapshot.save_position_snapshot(
                trade_id=order.trade_id,
                symbol=order.symbol,
                direction=order.direction.name,
                entry_price=order.filled_price,
                quantity=order.filled_quantity,
                stop_loss=order.intent.stop_loss if order.intent else self.risk.default_sl,
                take_profit=order.intent.take_profit if order.intent else self.risk.default_tp,
                trailing_sl=order.intent.trailing_sl if order.intent else self.risk.default_trailing,
                max_hold_hours=order.intent.timeout_hours if order.intent else self.risk.default_timeout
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
                alpha_name=self.alpha.factor_name,
                entry_price=trade_info['entry_price'],
                exit_price=trade_info['exit_price'],
                quantity=trade_info['quantity'],
                entry_time=entry_time_str if isinstance(entry_time_str, datetime) else (datetime.fromisoformat(entry_time_str.replace(' ', 'T')) if (entry_time_str and isinstance(entry_time_str, str)) else datetime.now(timezone.utc)),
                exit_time=datetime.now(timezone.utc),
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
                # P1-6: 安全计算 hold_hours — 统一 timezone 处理
                if entry_time_str:
                    if isinstance(entry_time_str, datetime):
                        entry_dt_calc = entry_time_str
                    else:
                        entry_dt_calc = datetime.fromisoformat(entry_time_str.replace(' ', 'T'))
                    if entry_dt_calc.tzinfo is None:
                        entry_dt_calc = entry_dt_calc.replace(tzinfo=timezone.utc)
                    hold_hours = (datetime.now(timezone.utc) - entry_dt_calc).total_seconds() / 3600
                else:
                    hold_hours = 0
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

    def _recheck_submitted_entries(self, sig_period=None, pending_symbols=None, sig_map=None):
        """P0 (2026-08-24): SUBMITTED 开仓单周期性复查 (run_cycle 每周期调用)。
        背景: -4116 恢复分支可能只留下 SUBMITTED 且无 exchange_order_id,
        update_order 前置校验永不通过 → SL/TP 条件单与 stop 键持久化全跳过,
        只能等 _verify_stop_orders 300 秒巡检按 default_sl 补挂 (设计止损 ~0.3%,
        2x 下敞口 ~10 倍)。此处按 clientOrderId 重查终态:
          FILLED             → 走既有 _finalize_filled_entry 闭环
          REJECTED/CANCELED  → 清 pending + 告警
          连续 5 个复查周期无终态 → cancel_pending + CRITICAL 告警 (不永久卡死开仓通道)
        """
        if pending_symbols is None:
            pending_symbols = set()
        if sig_map is None:
            sig_map = {}
        for symbol in list(self.submitted_tracker.keys()):
            order = self.order_mgr.pending_orders.get(symbol)
            if order is None:
                self.submitted_tracker.pop(symbol, None)
                self._recheck_misses.pop(symbol, None)
                continue
            client_oid = getattr(order, 'client_order_id', None)
            fetch_by_client = getattr(self.exchange, 'fetch_order_by_client_id', None)
            final_state = None
            if callable(fetch_by_client) and client_oid:
                try:
                    final_state = fetch_by_client(symbol, client_oid)
                except Exception as q_err:
                    print(f'    {symbol}: submitted recheck query error: {q_err}')
            status = (final_state or {}).get('status', '')
            from trading import state as _st
            pending_marker = _st.get_value('trading_log.db', f'pending_fill_{symbol}')
            if status == 'fill_pending' or (pending_marker and status != 'closed'):
                import json
                _st.set_value('trading_log.db', f'pending_fill_{symbol}', json.dumps({
                    'client_order_id': client_oid, 'order_id': (final_state or {}).get('id'),
                    'trade_id': getattr(order, 'trade_id', None), 'status': 'fill_pending'}))
                self._recheck_misses[symbol] = 0
                if not pending_marker:
                    self.alert.error(f'{symbol}: exchange fill reported but details unconfirmed; pending retained')
                continue
            if status == 'closed':
                from trading import state as _st
                self.submitted_tracker.pop(symbol, None)
                self._recheck_misses.pop(symbol, None)
                order.exchange_order_id = order.exchange_order_id or final_state.get('id')
                order.status = OrderStatus.FILLED
                rechecked_price = final_state.get('average') or final_state.get('price') or getattr(order, 'price', 0) or 0
                order.filled_price = float(rechecked_price)
                order.filled_quantity = final_state.get('filled', getattr(order, 'quantity', 0))
                rechecked_fee = final_state.get('fee')
                order.fee = rechecked_fee.get('cost', 0) if isinstance(rechecked_fee, dict) else 0
                print(f'    {symbol}: SUBMITTED -> FILLED (terminal-state recheck by clientOrderId)')
                self._finalize_filled_entry(order, None, sig_period, pending_symbols, sig_map)
                _st.del_value('trading_log.db', f'pending_fill_{symbol}')
            elif status in ('canceled', 'rejected'):
                self.submitted_tracker.pop(symbol, None)
                self._recheck_misses.pop(symbol, None)
                event_log.order_failed(getattr(order, 'trade_id', '') or '', symbol,
                                       f'SUBMITTED order terminal on exchange: {status} (recheck)')
                self.order_mgr.on_order_cancelled(order)
                self.alert.error(f'{symbol} 订单在交易所终态 {status.upper()}, pending 已清理允许重试')
                print(f'    {symbol}: SUBMITTED -> {status.upper()} (terminal-state recheck)')
            else:
                misses = self._recheck_misses.get(symbol, 0) + 1
                self._recheck_misses[symbol] = misses
                if misses >= 5:
                    # 2026-08-24 复审加固: 超时禁止本地盲清 — 先做最后一次终态查询;
                    # 仍无终态则向交易所发起真撤单, 防"交易所已成交但引擎永久失明"。
                    final_try = None
                    cid2 = getattr(order, 'client_order_id', None)
                    f2 = getattr(self.exchange, 'fetch_order_by_client_id', None)
                    if callable(f2) and cid2:
                        try:
                            final_try = f2(symbol, cid2)
                        except Exception:
                            final_try = None
                    if isinstance(final_try, dict) and final_try.get('status') == 'closed':
                        self.submitted_tracker.pop(symbol, None)
                        self._recheck_misses.pop(symbol, None)
                        order.exchange_order_id = order.exchange_order_id or final_try.get('id')
                        order.status = OrderStatus.FILLED
                        fp2 = final_try.get('average') or getattr(order, 'price', None)
                        if fp2:
                            order.filled_price = float(fp2)
                        print(f'    {symbol}: 超时前终态查询命中 FILLED — 迁移闭环')
                        self._finalize_filled_entry(order, None, sig_period,
                                                    pending_symbols if pending_symbols is not None else set(),
                                                    sig_map or {})
                        continue
                    cancel_ok = False
                    c2 = getattr(self.exchange, 'cancel_by_client_id', None)
                    if callable(c2) and cid2:
                        cancel_ok = bool(c2(symbol, cid2))
                    self.submitted_tracker.pop(symbol, None)
                    self._recheck_misses.pop(symbol, None)
                    self.order_mgr.cancel_pending(symbol)
                    msg = (f'{symbol} 订单连续 {misses} 个复查周期无终态 '
                           f'(clientOrderId={cid2}) — 真实撤单{"成功" if cancel_ok else "失败, 需人工核对交易所"}!')
                    self.alert.error(msg)
                    try:
                        event_log.log(EventType.API_FAILED, symbol=symbol,
                                      data={'stage': 'submitted_recheck_timeout',
                                            'cycles': misses, 'exchange_cancel': cancel_ok})
                    except Exception:
                        pass
                    print(f'    {symbol}: SUBMITTED recheck timeout ({misses} cycles) — exchange_cancel={cancel_ok}')
                else:
                    print(f'    {symbol}: SUBMITTED recheck: no terminal state yet ({misses}/5 cycles)')

    def sync_dashboard_state(self):
        """Update equity and positions database tables for dashboard display."""
        try:
            positions = self.exchange.get_positions()
            if positions is None:
                return
            balance = self.exchange.get_balance()
            if not balance:
                return
            # Wave 1.3: shadow(通常为 total 键)与 real(通常为 margin 键)自适应
            if self.mode == 'shadow':
                equity = float(balance.get('total') or balance.get('margin') or self.capital)
            else:
                equity = float(balance.get('margin') or balance.get('total') or self.capital)
            self.capital = equity
            # equity 表写入节流 (2026-08-16): 10s 轮询下逐周期写入 = 8640 行/天 →
            # 300 万行/年, DB 膨胀 + 日损基线查询变慢。资本更新仍每周期执行,
            # DB 落盘至多 1 行/分钟 (面板图表粒度与日损基线不受影响)。
            _now_ts = time.time()
            if not hasattr(self, '_last_equity_write') or _now_ts - self._last_equity_write >= 60:
                self.monitor.log_equity(equity, self.capital, len(positions))
                self._last_equity_write = _now_ts

            # Sync real positions to shadow_positions table for dashboard display
            if self.mode != 'shadow':
                with get_connection("trading_log.db") as conn:
                    # 2026-08-23 部署实测: 全新账本不含 shadow 时代表, 每周期刷
                    # no such table — 按需建表 (schema 与 state.py/旧库一致)
                    conn.execute('''CREATE TABLE IF NOT EXISTS shadow_positions (
                        symbol TEXT PRIMARY KEY, side TEXT, quantity REAL,
                        entry_price REAL, entry_time TEXT,
                        unrealized_pnl REAL DEFAULT 0)''')
                    conn.execute('''CREATE TABLE IF NOT EXISTS shadow_state (
                        key TEXT PRIMARY KEY, value TEXT)''')
                    conn.execute('DELETE FROM shadow_positions')
                    for sym, pos in positions.items():
                        conn.execute('INSERT OR REPLACE INTO shadow_positions VALUES (?,?,?,?,?,?)',
                            (sym, pos.get('side'), pos.get('quantity', 0),
                             pos.get('entry_price', 0), datetime.now(timezone.utc).isoformat(),
                             pos.get('unrealized_pnl', 0)))
                    conn.execute('INSERT OR REPLACE INTO shadow_state VALUES (?,?)',
                        ('capital', equity))
        except Exception as e:
            print(f'  [Engine] Error syncing dashboard state: {e}')

    def _reconcile_fallback_exit(self, symbol: str):
        """Fallback logging when we cannot fetch the exit trade from exchange."""
        try:
            active_id = self._get_active_trade_id(symbol)
            from trading import state as _st
            if _st.is_trade_closed(active_id, symbol):
                return
            entry_price = 0
            entry_time_str = ''
            pos_side = 'long'
            qty_est = 0.0
            with get_connection("trading_log.db") as conn:
                row = conn.execute(
                    "SELECT data, created_at FROM event_log WHERE trade_id=? AND event_type='position_opened' ORDER BY created_at DESC LIMIT 1",
                    (active_id,)
                ).fetchone()
                if row:
                    import json
                    evt_data = json.loads(row[0])
                    entry_price = evt_data.get('entry_price', 0)
                    entry_time_str = row[1]
                    pos_side = 'long' if evt_data.get('direction', 'LONG').upper() == 'LONG' else 'short'
                    # P1-B: 数量从 position_opened 事件取回 (旧实现固定 quantity=0.0)
                    qty_est = float(evt_data.get('quantity', 0) or 0)

            # P1-B (2026-08-24): 旧实现固定 pnl=0/pnl_pct=0 且不调 record_trade_result —
            # 交易所侧真实亏损被记成打平并绕过连亏熔断。用本地 entry_price 与标记价
            # 估算净额 pnl (双边 taker 0.05%), 记录带 estimated 标记并喂熔断。
            mark_price = 0.0
            try:
                mark_price = float(self.exchange.get_price(symbol) or 0.0)
            except Exception as mark_err:
                print(f'  [Reconcile Fallback] Mark price unavailable: {mark_err}')
            est_exit = mark_price if mark_price > 0 else (entry_price if entry_price > 0 else 0.0)
            est_fee = ((entry_price * qty_est + est_exit * qty_est) * self.fee_rate_taker
                       if (entry_price > 0 and est_exit > 0 and qty_est > 0) else 0.0)
            if pos_side == 'long':
                est_pnl = (est_exit - entry_price) * qty_est - est_fee
            else:
                est_pnl = (entry_price - est_exit) * qty_est - est_fee
            est_pnl_pct = (est_pnl / (entry_price * qty_est)) if (entry_price > 0 and qty_est > 0) else 0.0

            exit_price = est_exit
            trade_record = TradeRecord(
                id=str(uuid.uuid4())[:8],
                symbol=symbol,
                direction=Direction.LONG if pos_side == 'long' else Direction.SHORT,
                alpha_name=self.alpha.factor_name,
                entry_price=entry_price,
                exit_price=exit_price,
                quantity=qty_est,
                entry_time=datetime.fromisoformat(entry_time_str.replace(' ', 'T')) if (entry_time_str and isinstance(entry_time_str, str)) else datetime.now(timezone.utc),
                exit_time=datetime.now(timezone.utc),
                exit_type=ExitType.STOP_LOSS,
                pnl=est_pnl,
                pnl_pct=est_pnl_pct,
                fee_total=est_fee,
                score=0,
                confidence=0,
                reason='Closed externally (Fallback logged, estimated)',
            )
            trade_record.trade_id = active_id
            trade_record.estimated = True  # P1-B: 标记估算口径
            if self.monitor.log_trade(trade_record) is False:
                return

            # P1-B: fallback 对账同样入连亏熔断计数 — 旧路径绕过 record_trade_result,
            # 连续交易所止损会少触发。
            try:
                self.drawdown_monitor.record_trade_result(est_pnl_pct)
            except Exception as dd_err:
                print(f'  [Engine] Warning updating consecutive-loss counter (fallback reconcile): {dd_err}')
            
            event_log.position_closed(active_id, symbol, exit_price, est_pnl, est_pnl_pct, 'external')
            self.alert.trade_close(symbol, est_pnl, est_pnl_pct, 'Closed externally (Fallback, estimated)')
        except Exception as e:
            print(f"  [Reconcile Fallback] Error: {e}")

    def _reconcile_external_exit(self, symbol: str):
        """Reconcile an external exit (like exchange-hosted Stop Loss) by fetching trades from exchange and logging to DB."""
        accounted = False  # 2026-08-24 复审: 记账完成标志 — 置位后后续异常不得再进 fallback 双计
        try:
            # 0. 先取入场元数据 (SAMSUNG 幽灵止损账修复 2026-09-03):
            #    后续 fetch/聚合都需要 entry 时间戳做过滤与护栏。
            active_id = self._get_active_trade_id(symbol)
            from trading import state as _st
            if _st.is_trade_closed(active_id, symbol):
                accounted = True
                return
            ccxt_symbol = self.exchange._ccxt_symbol(symbol)
            entry_price = 0
            entry_time_str = ''
            pos_side = 'long'

            with get_connection("trading_log.db") as conn:
                row = conn.execute(
                    "SELECT data, created_at FROM event_log WHERE trade_id=? AND event_type='position_opened' ORDER BY created_at DESC LIMIT 1",
                    (active_id,)
                ).fetchone()
                if row:
                    import json
                    evt_data = json.loads(row[0])
                    entry_price = evt_data.get('entry_price', 0)
                    entry_time_str = row[1]
                    pos_side = 'long' if evt_data.get('direction', 'LONG').upper() == 'LONG' else 'short'

            # NULL-pnl 姊妹修复 (2026-09-03): RECON_ 恢复单 (启动对账 INSERT) 没有
            # event_log position_opened 事件 — 上面查不到时 entry_price=0, pnl 被记成
            # 打平。元数据从 trades 行兜底, 保证外部平仓对账两路都有真实入场数据。
            if entry_price <= 0 or not entry_time_str:
                try:
                    with get_connection("trading_log.db") as conn:
                        row2 = conn.execute(
                            "SELECT entry_price, entry_time, direction FROM trades WHERE trade_id=?",
                            (active_id,)
                        ).fetchone()
                        if row2:
                            if entry_price <= 0:
                                entry_price = row2[0] or 0
                            if not entry_time_str:
                                entry_time_str = row2[1] or ''
                            if row2[2]:
                                pos_side = 'long' if str(row2[2]).upper() == 'LONG' else 'short'
                except Exception:
                    pass

            # 入场确认时间 (position_opened 落库时刻, 毫秒)。交易所侧任何
            # 早于它的成交都是入场单自己的 fill, 绝不能当平仓成交。
            entry_ms = 0
            if entry_time_str and isinstance(entry_time_str, str):
                try:
                    entry_dt = datetime.fromisoformat(entry_time_str.replace(' ', 'T'))
                    if entry_dt.tzinfo is None:
                        entry_dt = entry_dt.replace(tzinfo=timezone.utc)
                    entry_ms = int(entry_dt.timestamp() * 1000)
                except Exception:
                    entry_ms = 0

            # 1. Fetch recent trades from exchange for this symbol
            #    since=入场确认时间: 原版不带 since 的 limit=10 在 "平仓与开仓间隔
    #    >10 笔成交" 时, 返回集里根本没有止损 fill, trades[0] 退化成
            #    入场成交 (exit=entry=开仓价, pnl 只剩手续费, exit_time 早于
            #    entry_time) — SAMSUNG 2026-09-03 实损 $2.15 记成 $0.18 即此因。
            fetch_kwargs = {'limit': 50}
            if entry_ms > 0:
                fetch_kwargs['since'] = entry_ms - 2000  # 2s 容差, 但入场 fill 仍被步骤 2 过滤
            # T-22: HL 适配器自带 CCXT 风格 fetch_my_trades (userFills 底层), 不再经 .exchange 二段转发
            trades = self.exchange.fetch_my_trades(ccxt_symbol, **fetch_kwargs)
            if not trades:
                print(f"  [Reconcile] No trades found on exchange for {symbol}. Using fallback logging.")
                self._reconcile_fallback_exit(symbol)
                return

            # Entry fills must never be aggregated into the close, even when
            # open and close occur within the same two-second interval.
            exit_side = 'sell' if pos_side == 'long' else 'buy'
            trades = [t for t in trades if not t.get('side') or t['side'] == exit_side]
            if not trades:
                self._reconcile_fallback_exit(symbol)
                return
            trades = sorted(trades, key=lambda t: t.get('timestamp', 0), reverse=True)

            # 2. 强制过滤: 平仓成交必须不早于入场确认时间 (护栏, 防交易所返回集异常)
            if entry_ms > 0:
                filtered = [t for t in trades if t.get('timestamp', 0) >= entry_ms]
                if not filtered:
                    print(f"  [Reconcile] No closing fill found after entry for {symbol}. Using fallback logging.")
                    self._reconcile_fallback_exit(symbol)
                    return
                trades = filtered

            # P2-6: 幂等保护 — 检查最近一笔是否已记账
            exchange_trade_id = trades[0].get('id', '')
            if exchange_trade_id:
                with get_connection("trading_log.db") as check_conn:
                    existing = check_conn.execute(
                        "SELECT COUNT(*) FROM event_log WHERE symbol=? AND json_valid(data) "
                        "AND CAST(json_extract(data, '$.exchange_trade_id') AS TEXT)=? "
                        "AND event_type IN ('stop_loss_triggered', 'take_profit_triggered', 'position_closed')",
                        (symbol, str(exchange_trade_id))
                    ).fetchone()
                    if existing and existing[0] > 0:
                        print(f"  [Reconcile] Exchange trade {exchange_trade_id} already recorded, skipping duplicate entry")
                        return

            # 聚合拆单成交: 币安可能把一笔 0.18 的平仓单拆成多笔 (0.01+0.01+0.01+0.15)
            # 旧代码只取 trades[0] → pnl 算错。改为聚合同一秒内所有成交。
            exit_ts = trades[0].get('timestamp', 0)
            # OID is authoritative; time proximity is only a legacy fallback.
            exit_order_id = trades[0].get('order')
            split_trades = [t for t in trades if (
                str(t.get('order')) == str(exit_order_id) if exit_order_id is not None
                else abs(t.get('timestamp', 0) - exit_ts) <= 2000)]
            total_qty = sum(t.get('amount', 0) for t in split_trades)
            # C-fee 修复 (2026-08-22 验收): ccxt 成交的 fee 可能为 null — 键存在值为 null
            # 时 t.get('fee', {}) 返回 None 直接崩, 对账退化成 pnl=0 占位,
            # 真实亏损丢失、连亏熔断少触发。
            total_fee = sum((t.get('fee') or {}).get('cost', 0) for t in split_trades)
            # 加权平均价
            if total_qty > 0:
                exit_price = sum(t.get('price', 0) * t.get('amount', 0) for t in split_trades) / total_qty
            else:
                exit_price = trades[0].get('price', 0)
            qty = total_qty
            fee = total_fee
            all_trade_ids = [t.get('id', '') for t in split_trades]
            print(f"  [Reconcile] Aggregated {len(split_trades)} fill(s): qty={qty} price={exit_price} fee={fee}")
            exit_time_ms = trades[0].get('timestamp')
            exit_time = datetime.fromtimestamp(exit_time_ms / 1000, tz=timezone.utc) if exit_time_ms else datetime.now(timezone.utc)

            # SAMSUNG 幽灵止损账护栏 (2026-09-03): 平仓成交必须晚于入场确认,
            # 且不得与入场价完全相同 (同价+同毫秒 = 拿错了成交, 走 fallback)。
            if entry_ms > 0 and exit_time_ms and exit_time_ms < entry_ms:
                print(f"  [Reconcile] GUARD: exit_ts {exit_time_ms} < entry_ts {entry_ms} — wrong fill selected, fallback.")
                self._reconcile_fallback_exit(symbol)
                return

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

            # A4 真修 (2026-08-22 验收复核): 对账路径此前只扣出场费, 与内部平仓
            # 双边费口径分叉 — 同一笔交易走引擎平仓 vs 交易所触发, 净盈亏与
            # 连亏熔断输入不一致。入场费从 event_log 的 order_filled 事件取回,
            # 取不到时按 taker 0.05% 估算兜底。
            fee_entry_recon = 0.0
            try:
                import json as _json
                with get_connection("trading_log.db") as _conn:
                    _row = _conn.execute(
                        "SELECT data FROM event_log WHERE trade_id=? AND event_type='order_filled' ORDER BY created_at ASC LIMIT 1",
                        (active_id,)
                    ).fetchone()
                    if _row:
                        fee_entry_recon = _json.loads(_row[0]).get('fee', 0.0) or 0.0
            except Exception:
                pass
            if fee_entry_recon <= 0:
                fee_entry_recon = entry_price * qty * self.fee_rate_taker
            pnl -= fee_entry_recon

            entry_dt = (datetime.fromisoformat(entry_time_str.replace(' ', 'T'))
                        if entry_time_str else exit_time)
            if entry_dt.tzinfo is None:
                entry_dt = entry_dt.replace(tzinfo=timezone.utc)
            funding_paid = self._calculate_funding_paid(symbol, entry_dt, exit_time, entry_price * qty, pos_side)
            pnl -= funding_paid or 0.0
            pnl_pct = pnl / (entry_price * qty) if entry_price > 0 and qty > 0 else 0.0
            fee += fee_entry_recon

            reconcile_reason, exit_type_val, evt_type_val = self._external_exit_type(
                symbol, split_trades, entry_price, pos_side)
            readable_reason = f'Exchange exit: {reconcile_reason}'
            if funding_paid is None:
                readable_reason += ' [funding unavailable]'

            # Generate completed TradeRecord
            trade_record = TradeRecord(
                id=str(uuid.uuid4())[:8],
                symbol=symbol,
                direction=Direction.LONG if pos_side == 'long' else Direction.SHORT,
                alpha_name=self.alpha.factor_name,
                entry_price=entry_price if entry_price > 0 else exit_price,
                exit_price=exit_price,
                quantity=qty,
                entry_time=datetime.fromisoformat(entry_time_str.replace(' ', 'T')) if (entry_time_str and isinstance(entry_time_str, str)) else exit_time,
                exit_time=exit_time,
                exit_type=exit_type_val,
                pnl=pnl,
                pnl_pct=pnl_pct,
                fee_total=fee,
                score=0,
                confidence=0,
                reason=readable_reason,
                funding_paid=funding_paid,
            )
            trade_record.trade_id = active_id

            # Save to Database (durable close is the idempotency anchor).
            recorded = self.monitor.log_trade(trade_record)
            accounted = True
            if recorded is False:
                return

            # P0-2 补全 (2026-08-16): 交易所侧触发的 SL/TP 平仓也必须更新连亏计数 —
            # 否则连续 3 次交易所止损绕过连亏熔断 (内部 _execute_exit 有此调用, 对账路径曾缺失)
            try:
                self.drawdown_monitor.record_trade_result(pnl_pct)
            except Exception as e:
                print(f'  [Engine] Warning updating consecutive-loss counter (reconcile): {e}')
            accounted = True  # trades 行 + 连亏计数均已落库

            # Log events (2026-08-24 复审: 边角异常单独捕获 — 否则会跳进 fallback 双计)
            # P1-2: 在事件 data 中加入 exchange_trade_id，使幂等去重生效
            try:
                if evt_type_val is not None:
                    event_log.log(evt_type_val, trade_id=active_id, symbol=symbol,
                                  data={'pnl': pnl, 'pnl_pct': pnl_pct,
                                        'exchange_trade_id': exchange_trade_id,
                                        'exchange_trade_ids': all_trade_ids})
                event_log.position_closed(
                    active_id,
                    symbol,
                    exit_price,
                    pnl,
                    pnl_pct,
                    reconcile_reason
                )
            except Exception as evt_err:
                print(f'  [Engine] Warning logging reconcile events (accounted, 非致命): {evt_err}')

            # Save exit snapshot
            try:
                # P1-6: 安全计算 hold_hours — 统一 timezone 处理
                if entry_time_str:
                    if isinstance(entry_time_str, datetime):
                        entry_dt_calc = entry_time_str
                    else:
                        entry_dt_calc = datetime.fromisoformat(entry_time_str.replace(' ', 'T'))
                    if entry_dt_calc.tzinfo is None:
                        entry_dt_calc = entry_dt_calc.replace(tzinfo=timezone.utc)
                    hold_hours = (exit_time - entry_dt_calc).total_seconds() / 3600
                else:
                    hold_hours = 0
                snapshot.save_exit_snapshot(
                    trade_id=active_id,
                    symbol=symbol,
                    exit_price=exit_price,
                    exit_type=reconcile_reason,
                    pnl=pnl,
                    pnl_pct=pnl_pct,
                    hold_hours=hold_hours
                )
            except Exception as e:
                print(f"  [Reconcile] Snapshot exit error: {e}")

            # Send Telegram Alert
            try:
                self.alert.trade_close(symbol, pnl, pnl_pct, readable_reason)
            except Exception as alert_err:
                print(f'  [Engine] Warning trade_close alert: {alert_err}')
            print(f"  [Reconcile] Success: Reconciled trade {active_id} for {symbol} (PnL: {pnl:+.2f} USDT, {pnl_pct:+.2%})")
            
            # Cancel all other open orders on external exit
            if self.mode in ['real', 'paper']:
                try:
                    self._cleanup_active_stop_orders(symbol)
                    print(f"  [Reconcile] Cancelled remaining orders for {symbol} after external exit.")
                except Exception as cancel_err:
                    print(f"  [Reconcile] Error cancelling other orders on external exit: {cancel_err}")

        except Exception as e:
            print(f"  [Reconcile] Error during external trade reconciliation: {e}")
            # 2026-08-24 复审修复 (P1): 记账已完成后到达此处的异常 (如收尾事件写库锁冲突)
            # 绝不能再进 fallback — 否则同一笔亏损双计 trades 行 + 连亏计数翻倍。
            if accounted:
                print('  [Reconcile] 记账已完成, 跳过 fallback (防双计)')
            else:
                self._reconcile_fallback_exit(symbol)

        finally:
            # Clean up peak price tracker for this symbol
            self._clear_peak_tracking(symbol)

    def _update_peaks_from_1h_bar(self, positions):
        """dual_mode_1h: 在 1H bar 闭合时更新 trailing peak (与回测 1H 颗粒度对齐)。

        回测逻辑: peak_price = max(peak, prev_bar.high)  for long
                  peak_price = min(peak, prev_bar.low)    for short

        实盘逻辑 (I-1): 每周期处理"上次处理之后所有新闭合"的 1H bar，逐根按时间序
        更新 peak — 引擎宕机跨多根 bar 也不漏。
        首次处理 (无进度缓存) 只取最后一根闭合 bar = 信号 bar，与回测口径一致，
        不回看入场前的历史高点。处理进度持久化到 shadow_state，重启后断点续跑。
        """
        import pandas as pd
        now_utc = datetime.now(timezone.utc)
        timeframe = self._behavior('timeframe', '1h')
        tf_delta = pd.Timedelta(timeframe)

        if not hasattr(self, '_last_peak_bar'):
            self._last_peak_bar = self._load_peak_bar_cache(positions)

        try:
            with get_connection("alpha_os.db") as conn:
                for symbol, pos in positions.items():
                    side = pos.get('side', 'long')
                    old_peak = self.peak_prices.get(symbol, pos.get('entry_price', 0))

                    # 获取最近 30 根 K线 — Wave 1.1: 读取收口 market_store
                    from data.market_store import get_latest_bars as _glb
                    from trading.db import get_db_path as _gdbp
                    _rows = _glb(_gdbp('alpha_os.db'), timeframe, symbol, 30, 'ts, high, low')
                    if not _rows:
                        continue
                    df = pd.DataFrame(_rows, columns=['ts', 'high', 'low'])
                    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
                    df = df.set_index('ts').sort_index()

                    # 去掉未闭合的 bar (K 线收线闭合时刻晚于当前时间)
                    closed_bars = df[(df.index + tf_delta) <= now_utc]
                    if closed_bars.empty:
                        continue

                    cache_key = f"peak_bar_{symbol}"
                    last_processed = self._last_peak_bar.get(cache_key)
                    if last_processed is not None:
                        last_dt = pd.to_datetime(last_processed, utc=True)
                        new_bars = closed_bars[closed_bars.index > last_dt]
                    else:
                        # P2 修复 (2026-08-22): 首次处理基线改为入场时刻, 不再取最后一根闭合 bar。
                        # 旧行为会把信号 bar (入场前一根) 的 high/low 计入 peak → 实盘 trailing
                        # 比回测更紧 (回测 peak 从 entry_price 起步, 之后才逐根并入 bar 极值)。
                        entry_raw = pos.get('entry_time', '')
                        try:
                            if isinstance(entry_raw, datetime):
                                entry_dt = entry_raw
                            elif isinstance(entry_raw, (int, float)) and entry_raw > 0:
                                entry_dt = datetime.fromtimestamp(entry_raw / 1000, tz=timezone.utc)
                            else:
                                entry_dt = pd.to_datetime(str(entry_raw), format='mixed', utc=True)
                            if entry_dt.tzinfo is None:
                                entry_dt = entry_dt.replace(tzinfo=timezone.utc)
                            if timeframe == '1h':
                                entry_bar_start = entry_dt.replace(minute=0, second=0, microsecond=0)
                            else:
                                try:
                                    entry_bar_start = pd.Timestamp(entry_dt).floor(timeframe)
                                except Exception:
                                    entry_bar_start = entry_dt.replace(minute=0, second=0, microsecond=0)
                            new_bars = closed_bars[closed_bars.index >= entry_bar_start]
                            if new_bars.empty:
                                new_bars = closed_bars.tail(1)
                        except Exception:
                            new_bars = closed_bars.tail(1)

                    if new_bars.empty:
                        continue

                    for bar_ts, bar in new_bars.iterrows():
                        if side == 'long':
                            new_peak = max(old_peak, bar['high'])
                        else:
                            new_peak = min(old_peak, bar['low'])

                        if new_peak != old_peak:
                            old_peak = new_peak
                            self.peak_prices[symbol] = new_peak
                            self._save_peak_price(symbol, new_peak)
                            print(f'  [Trailing] {symbol} peak -> {new_peak:.4f} (1H bar {bar_ts})')

                        self._last_peak_bar[cache_key] = str(bar_ts)
                        self._save_peak_bar_ts(symbol, str(bar_ts))

        except Exception as e:
            print(f"  [Engine] Peak update from 1H bar error: {e}")

    def check_exits(self):
        """Check all positions for TP/SL/Trail/Timeout exits."""
        reconciled_symbols = set()
        positions = self.exchange.get_positions()
        if positions is None:
            print('  [Engine] CRITICAL: Positions API returned None. Aborting exit check for safety.')
            return

        # Double Check: Clean up any orphan orders for symbols with NO active positions on exchange to avoid reverse trade traps
        if self.mode in ['real', 'paper']:
            for symbol in self.symbols:
                if symbol not in positions:
                    try:
                        self._cleanup_active_stop_orders(symbol)
                    except Exception as e:
                        pass

        # 1. Reconciliation: Check if any locally tracked position has been closed on the exchange
        if self.mode in ['real', 'paper']:
            for symbol in list(self.peak_prices.keys()):
                # 跳过非 universe symbol (防止 'equity' 等垃圾数据触发误对账)
                if symbol not in self.symbols:
                    self._clear_peak_tracking(symbol)
                    continue
                if symbol not in positions:
                    # Position was closed externally!
                    print(f"  [Engine] Position {symbol} was closed externally (likely Stop Loss triggered on exchange). Reconciling...")
                    self._clear_peak_tracking(symbol)
                    self._reconcile_external_exit(symbol)
                    reconciled_symbols.add(symbol)

        if not positions:
            self.peak_prices.clear()
            if hasattr(self, '_last_peak_bar'):
                self._last_peak_bar.clear()
            return

        # Load current prices — Phase 1b: 读取收口
        current_prices = {}
        if self.mode == 'shadow':
            from data.market_store import get_latest_close
            from trading.db import get_db_path as _gdbp
            _adb = _gdbp('alpha_os.db')
            for symbol in positions:
                _px = get_latest_close(_adb, symbol)
                if _px is not None:
                    current_prices[symbol] = _px
                    self.exchange.set_price(symbol, _px)
        else:
            for symbol in positions:
                price = self.exchange.get_price(symbol)
                if price:
                    current_prices[symbol] = price

        # dual_mode_1h: 在 1H bar 闭合时更新 trailing peak (所有模式, 与回测 1H 颗粒度对齐)
        if positions:
            self._update_peaks_from_1h_bar(positions)

        # P1-3: 20:00 UTC EOD 硬平仓 — 独立于 run_cycle/kill-switch, 无条件执行。
        # 覆盖: kill-switch 提前 return 跳过 FLAT、数据断流 alpha 无信号、引擎宕机重启晚归等场景。
        # P2 修复 (2026-08-22): 按标的时段分别判断 — 旧实现 hour>=20 or hour<13 对全标的生效,
        # 韩股持仓 (时段 UTC 0-6, EOD 06:00 UTC) 会在开盘后立即被误强平。
        now_utc_eod = datetime.now(timezone.utc)
        if positions:
            from trading.signal_builder import classify_session, _is_korean_symbol as _is_kr
            eod_cfg = self._behavior('eod', {'US': 20, 'KR': 6, 'CRYPTO': None})
            sess_cfg = self._behavior('session_start', {'US': 13, 'KR': 0, 'CRYPTO': 0})
            kr_eod_h = eod_cfg.get('KR', 6) if isinstance(eod_cfg, dict) else 6
            us_eod_h = eod_cfg.get('US', 20) if isinstance(eod_cfg, dict) else 20
            crypto_eod_h = eod_cfg.get('CRYPTO', None) if isinstance(eod_cfg, dict) else None
            us_start_h = sess_cfg.get('US', 13) if isinstance(sess_cfg, dict) else 13
            eod_targets = []
            for symbol in list(positions.keys()):
                sess = classify_session(symbol)
                if sess == 'CRYPTO':
                    # 24/7 加密资产默认无 EOD 强制清仓 (除非配置显式指定时刻)
                    if crypto_eod_h is not None and now_utc_eod.hour >= crypto_eod_h:
                        eod_targets.append((symbol, f'past {crypto_eod_h:02d}:00 UTC Crypto session end'))
                elif sess == 'KR':
                    kr_eod = now_utc_eod.hour >= kr_eod_h  # 韩股 EOD
                    if kr_eod:
                        eod_targets.append((symbol, f'past {kr_eod_h:02d}:00 UTC KR session end'))
                else:
                    us_eod = (now_utc_eod.hour >= us_eod_h or now_utc_eod.hour < us_start_h)
                    if us_eod:
                        eod_targets.append((symbol, f'past {us_eod_h:02d}:00 UTC session end'))
            for symbol, why in eod_targets:
                print(f'  [EOD] Force closing {symbol} ({why})')
                try:
                    self._execute_exit(symbol, 'eod', positions)
                except Exception as e:
                    print(f'  [EOD] Exit error for {symbol}: {e}')
            if eod_targets:
                return

        # Feed tracked peak prices to positions before checking exits
        for symbol, pos in positions.items():
            if symbol in self.peak_prices:
                pos['peak_price'] = self.peak_prices[symbol]
            else:
                pos['peak_price'] = pos.get('entry_price', current_prices.get(symbol, 0))
                self.peak_prices[symbol] = pos['peak_price']
                self._save_peak_price(symbol, pos['peak_price'])

            # 恢复策略级动态止损价 (重启后从 shadow_state 读回, Phase 2: 收口)
            if not pos.get('stop_price'):
                from trading import state as _st
                _sp = _st.get_stop(symbol)
                if _sp:
                    pos['stop_price'] = _sp

            # Feed entry time from database in real/paper modes to enable max hold time exits
            if self.mode != 'shadow':
                entry_time = self._get_active_position_entry_time(symbol)
                if entry_time:
                    pos['entry_time'] = entry_time

        exits = self.risk.check_position_exits(positions, current_prices, mode=self.mode)
        # T-24: Plan C 保本锁上链 — 跳过本周期即将出场的标的, 避免刚挂保本单即被平仓撤单
        try:
            self._arm_exchange_breakeven_stops(positions, skip_symbols={e['symbol'] for e in exits})
        except Exception as arm_err:
            print(f"  [Engine] Breakeven arm error (non-fatal): {arm_err}")
        # Skip symbols already reconciled to avoid duplicate trades
        for exit_info in exits:
            symbol = exit_info["symbol"]
            reason = exit_info["reason"]
            if symbol in reconciled_symbols:
                print(f"  [Engine] Skipping exit for {symbol}: already reconciled")
            else:
                self._execute_exit(symbol, reason, positions)
        # Update peak prices in memory from positions modified in check_position_exits
        for symbol, pos in positions.items():
            if 'peak_price' in pos:
                old_peak = self.peak_prices.get(symbol, 0)
                self.peak_prices[symbol] = pos['peak_price']
                if pos['peak_price'] != old_peak:
                    self._save_peak_price(symbol, pos['peak_price'])

        # Clean up exited positions
        for symbol in list(self.peak_prices.keys()):
            if symbol not in positions:
                self._clear_peak_tracking(symbol)
                try:
                    from trading import state as _st
                    _st.delete_stop(symbol)
                except Exception as e:
                    pass

    def _arm_exchange_breakeven_stops(self, positions, skip_symbols=None):
        """T-24: Plan C 保本锁上链 (交易所侧硬执行)。

        peak_pnl 首次 >= be_threshold 时, 把交易所 SL 触发单替换为 entry±be_buffer
        (与 exit_rules 三段式状态机同一激活语义与同一定价), 并同步 set_stop —
        否则 300s 巡检重挂 (_get_dynamic_sl_price) 会把保本单退回开仓初始价。
        幂等锚点 = 持久化 stop_{sym}: 已在保本价之上 (多) 视为已武装, 不重复撤挂,
        且天然覆盖引擎重启。trailing 仍由引擎按 1H bar 峰值管理 (双层结构), 峰值不上链。
        """
        if self.mode not in ('real', 'paper'):
            return
        be_threshold = float(getattr(self.risk, 'default_be_threshold', 0.0) or 0.0)
        trailing_pct = float(getattr(self.risk, 'default_trailing', 0.0) or 0.0)
        if be_threshold <= 0 or trailing_pct <= 0:
            return  # 与 exit_rules 激活前置条件一致: 保本锁仅在 trailing 语义内生效
        be_buffer = float(getattr(self.risk, 'default_be_buffer', 0.002) or 0.002)
        skip = skip_symbols or set()
        from trading import state as _st

        for symbol, pos in positions.items():
            try:
                if symbol in skip:
                    continue
                entry_price = float(pos.get('entry_price', 0) or 0)
                peak_price = float(pos.get('peak_price', 0) or 0)
                qty = float(pos.get('quantity', 0) or 0)
                if not (entry_price > 0) or not (peak_price > 0) or not (qty > 0):
                    continue
                direction = 1 if pos.get('side', 'long') == 'long' else -1
                # 激活口径与 exit_rules.evaluate_exit 逐字一致
                peak_pnl = (peak_price / entry_price - 1.0) if direction == 1 \
                    else (1.0 - peak_price / entry_price)
                if peak_pnl < be_threshold:
                    continue  # 语义铁律: 未达门槛绝不上链 (否则未涨先被小波动扫掉)

                be_price = entry_price * (1.0 + be_buffer) if direction == 1 \
                    else entry_price * (1.0 - be_buffer)
                current_stop = _st.get_stop(symbol)
                if current_stop is not None and current_stop > 0:
                    if (direction == 1 and current_stop >= be_price) or \
                       (direction == -1 and current_stop <= be_price):
                        continue  # 已武装或止损线已在保本价之上 — 只紧不松, 不重复撤挂

                sl_side = 'sell' if direction == 1 else 'buy'
                # Write the recovery intent BEFORE replacing a remote stop.
                # If this fails, do not touch the remote protection. If a crash
                # occurs after remote acceptance, patrol/restoration retains it.
                known_stop = self._get_dynamic_sl_price(symbol, entry_price, pos.get('side', 'long'))
                be_price = max(be_price, known_stop) if direction == 1 else min(be_price, known_stop)
                _st.set_float(f'desired_stop_{symbol}', be_price)
                sl_id = self.exchange.submit_stop_loss(symbol, sl_side, qty, be_price)
                if sl_id:
                    if not hasattr(self, '_armed_stop_prices'):
                        self._armed_stop_prices = {}
                    self._armed_stop_prices[symbol] = be_price
                    pos['stop_price'] = be_price
                    self._save_active_stop_order(symbol, 'sl', sl_id, be_price)
                    _st.set_stop(symbol, be_price)
                    print(f'  [Engine] Plan C breakeven stop ARMED on exchange for {symbol}: '
                          f'SL -> {be_price:.4f} (peak_pnl {peak_pnl:+.2%})')
                else:
                    message = f'CRITICAL: Breakeven stop submission failed for {symbol}; exchange protection must be verified'
                    print(f'  [Engine] {message}')
                    self.alert.error(message)
            except Exception as arm_sym_err:
                message = f'CRITICAL: Breakeven stop persistence/arming failed for {symbol}: {arm_sym_err}'
                print(f'  [Engine] {message}')
                try:
                    self.alert.error(message)
                except Exception as alert_err:
                    print(f'  [Engine] Critical alert delivery failed: {alert_err}')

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

    @staticmethod
    def _detect_exchange_conditional_orders(exchange_stops, exchange_regular):
        """T-38: 交易所侧 SL/TP 存在性检测 — HL 原始字典与 CCXT 归一化字典双形状兼容。

        HLBroker.fetch_open_orders 返回 frontendOpenOrders 原始字典 (键 oid/isTrigger/
        triggerPx/orderType), 并无 CCXT 的 'type'/'stopPrice' 键 — 旧实现按 CCXT 键
        检测恒判 False: 带仓重启必撤挂重下 + SL 丢失时 300s 巡检无法愈合。
        判定规则:
          SL = trigger 单 (isTrigger / triggerPx / orderType 含 stop|trigger);
          TP = 非 trigger 常驻限价单 (引擎从不挂其他常驻单; reduceOnly 键缺失时
               按引擎唯一常驻单=TP 兜底, 手工非 reduce-only 挂单只会更保守地跳过)。
        """
        sl_found = False
        tp_found = False
        for o in (exchange_stops or []):
            ot = str(o.get("orderType", o.get("type", ""))).lower()
            if bool(o.get("isTrigger", False)) or o.get("triggerPx") is not None \
                    or "stop" in ot or "trigger" in ot:
                sl_found = True
        for o in (exchange_regular or []):
            if bool(o.get("isTrigger", False)) or o.get("triggerPx") is not None:
                continue  # trigger 单归 SL, 不算 TP
            ot = str(o.get("orderType", o.get("type", ""))).lower()
            if o.get("reduceOnly", True) and (ot == "" or "limit" in ot):
                tp_found = True
        return sl_found, tp_found

    def _submit_stop_orders_for_existing_positions(self):
        """Submit stop loss and take profit orders for existing positions on startup.

        Checks each order type (SL, TP) individually — only submits what's missing.
        SL is a STOP_MARKET order (checked via params={'stop': True}).
        TP is a LIMIT reduceOnly order (checked via regular fetch_open_orders).
        """
        if self.mode not in ['real', 'paper']:
            return

        positions = self.exchange.get_positions()
        if not positions:
            return

        active_orders = self._get_active_stop_orders()

        for symbol, pos in positions.items():
            try:
                pos_side = pos.get('side', 'long')
                entry_price = pos.get('entry_price', 0)
                qty = pos.get('quantity', 0)

                if entry_price == 0 or qty == 0:
                    continue

                # Fetch existing orders from exchange
                exchange_stops = self.exchange.fetch_open_orders(symbol, params={'stop': True})
                exchange_regular = self.exchange.fetch_open_orders(symbol)

                sl_on_exchange, tp_on_exchange = self._detect_exchange_conditional_orders(
                    exchange_stops, exchange_regular
                )

                has_sl_local = symbol in active_orders and 'sl' in active_orders.get(symbol, {})
                has_tp_local = symbol in active_orders and 'tp' in active_orders.get(symbol, {})

                # Submit SL only if NOT on exchange (exchange is source of truth).
                # If on exchange but missing locally, _verify_stop_orders will sync the local record.
                if not sl_on_exchange:
                    # A1 修复 (2026-08-22 验收): 优先恢复持久化的策略级动态止损价,
                    # 无则回退冻结百分比 — 与软件侧退出锚点同一事实源。
                    sl_side = 'sell' if pos_side == 'long' else 'buy'
                    sl_price = self._get_dynamic_sl_price(symbol, entry_price, pos_side)
                    sl_id = self.exchange.submit_stop_loss(symbol, sl_side, qty, sl_price)
                    if sl_id:
                        print(f"  [Engine] Submitted stop loss for {symbol}: {sl_id} at {sl_price:.2f}")
                        self._save_active_stop_order(symbol, 'sl', sl_id, sl_price)
                else:
                    print(f"  [Engine] {symbol} SL already on exchange, skipping")

                # Submit TP only if NOT on exchange.
                if not tp_on_exchange:
                    tp_pct = self.risk.default_tp
                    tp_side = 'sell' if pos_side == 'long' else 'buy'
                    tp_price = entry_price * (1 + tp_pct) if pos_side == 'long' else entry_price * (1 - tp_pct)
                    tp_id = self.exchange.submit_take_profit(symbol, tp_side, qty, tp_price)
                    if tp_id:
                        print(f"  [Engine] Submitted take profit for {symbol}: {tp_id} at {tp_price:.2f}")
                        self._save_active_stop_order(symbol, 'tp', tp_id, tp_price)
                else:
                    print(f"  [Engine] {symbol} TP already on exchange, skipping")

            except Exception as e:
                print(f"  [Engine] Error submitting stop orders for {symbol}: {e}")

    def _verify_stop_orders(self):
        """定期检查止损止盈单是否存在，如果消失则重新提交。

        SL is STOP_MARKET (fetched via params={'stop': True}).
        TP is LIMIT reduceOnly (fetched via regular fetch_open_orders).
        Must check both API endpoints to get the full picture.
        """
        try:
            positions = self.exchange.get_positions()
            if not positions:
                return

            for symbol, pos in positions.items():
                try:
                    # Fetch BOTH stop orders (STOP_MARKET) and regular orders (LIMIT)
                    exchange_stops = self.exchange.fetch_open_orders(symbol, params={'stop': True})
                    exchange_regular = self.exchange.fetch_open_orders(symbol)

                    # Combine all exchange order IDs
                    all_exchange_ids = {o['id'] for o in exchange_stops} | {o['id'] for o in exchange_regular}

                    # 检查本地记录的条件单
                    active_orders = self._get_active_stop_orders()
                    if symbol not in active_orders:
                        # 本地没有记录，需要提交止损止盈
                        print(f"  [Engine] No stop orders for {symbol}, submitting...")
                        self._submit_stop_orders_for_existing_positions()
                        # T-38: 补挂后刷新快照再落入下方 sync/heal 逻辑 — 否则
                        # (a) 交易所已有但提交路径跳过的单永远不回写本地记录,
                        #     每个巡检周期都重进本分支;
                        # (b) 陈旧的 exchange_stops/regular 空列表会让愈合分支重复下单。
                        exchange_stops = self.exchange.fetch_open_orders(symbol, params={'stop': True})
                        exchange_regular = self.exchange.fetch_open_orders(symbol)
                        active_orders = self._get_active_stop_orders()

                    # 检查每个条件单是否还在交易所上 (T-38: .get 防补挂失败后 KeyError)
                    for order_type, stop_info in list(active_orders.get(symbol, {}).items()):
                        order_id = stop_info.get('order_id')
                        if order_id and order_id not in all_exchange_ids:
                            # 先检查仓位是否存在
                            current_positions = self.exchange.get_positions()
                            if not current_positions or symbol not in current_positions:
                                # 仓位已平，删除本地记录
                                self._delete_active_stop_order(symbol, order_type)
                                print(f"  [Engine] {order_type} order {order_id} for {symbol} disappeared, position closed, cleaned up local record")
                                continue

                            print(f"  [Engine] {order_type} order {order_id} for {symbol} disappeared, resubmitting...")
                            # 重新提交
                            pos = current_positions[symbol]
                            if order_type == 'sl':
                                sl_side = 'sell' if pos.get('side') == 'long' else 'buy'
                                entry_price = pos.get('entry_price', 0)
                                qty = pos.get('quantity', 0)
                                # A1 修复 (2026-08-22 验收): 同启动路径 — 重挂恢复动态止损价
                                sl_price = self._get_dynamic_sl_price(symbol, entry_price, pos.get('side'))
                                sl_id = self.exchange.submit_stop_loss(symbol, sl_side, qty, sl_price)
                                if sl_id:
                                    self._save_active_stop_order(symbol, 'sl', sl_id, sl_price)
                                    print(f"  [Engine] Resubmitted stop loss for {symbol}: {sl_id}")
                            elif order_type == 'tp':
                                tp_pct = self.risk.default_tp
                                tp_side = 'sell' if pos.get('side') == 'long' else 'buy'
                                entry_price = pos.get('entry_price', 0)
                                qty = pos.get('quantity', 0)
                                tp_price = entry_price * (1 + tp_pct) if pos.get('side') == 'long' else entry_price * (1 - tp_pct)
                                tp_id = self.exchange.submit_take_profit(symbol, tp_side, qty, tp_price)
                                if tp_id:
                                    self._save_active_stop_order(symbol, 'tp', tp_id, tp_price)
                                    print(f"  [Engine] Resubmitted take profit for {symbol}: {tp_id}")
                        else:
                            # Order still exists on exchange, check if we need to sync local DB
                            pass

                    # Also check if TP is missing locally but exists on exchange — sync it
                    has_tp_local = 'tp' in active_orders.get(symbol, {})
                    has_sl_local = 'sl' in active_orders.get(symbol, {})
                    sl_on_exchange, tp_on_exchange = self._detect_exchange_conditional_orders(
                        exchange_stops, exchange_regular
                    )

                    if not has_tp_local and tp_on_exchange:
                        # TP exists on exchange but not in local DB — sync it
                        for o in exchange_regular:
                            _s_chk, _t_chk = self._detect_exchange_conditional_orders([], [o])
                            if _t_chk:
                                _px = float(o.get('limitPx', o.get('price', 0)) or 0)
                                self._save_active_stop_order(symbol, 'tp', o['id'], _px)
                                print(f"  [Engine] Synced missing TP record for {symbol}: {o['id']}")
                                break

                    if not has_sl_local and sl_on_exchange:
                        # SL exists on exchange but not in local DB — sync it
                        for o in exchange_stops:
                            _s_chk, _t_chk = self._detect_exchange_conditional_orders([o], [])
                            if _s_chk:
                                _px = float(o.get('triggerPx', o.get('stopPrice', 0)) or 0)
                                self._save_active_stop_order(symbol, 'sl', o['id'], _px)
                                print(f"  [Engine] Synced missing SL record for {symbol}: {o['id']}")
                                break

                    # T-38 愈合: 开仓时 SL/TP 提交失败 (本地无记录 + 交易所侧也无) 时巡检补挂 —
                    # 旧实现只在「本地完全无条件单记录」时才走补挂路径, TP 成功 SL 失败的仓位
                    # 将整期缺失交易所侧硬止损 (仅剩引擎本地单点保护, 引擎一死仓位裸奔)。
                    if pos.get('entry_price', 0) > 0 and pos.get('quantity', 0) > 0:
                        if not has_sl_local and not sl_on_exchange:
                            sl_side = 'sell' if pos.get('side') == 'long' else 'buy'
                            sl_price = self._get_dynamic_sl_price(symbol, pos.get('entry_price', 0), pos.get('side'))
                            sl_id = self.exchange.submit_stop_loss(symbol, sl_side, pos.get('quantity', 0), sl_price)
                            if sl_id:
                                self._save_active_stop_order(symbol, 'sl', sl_id, sl_price)
                                print(f"  [Engine] Healed missing exchange SL for {symbol}: {sl_id} @ {sl_price:.4f}")
                        if not has_tp_local and not tp_on_exchange:
                            tp_side = 'sell' if pos.get('side') == 'long' else 'buy'
                            entry_px = pos.get('entry_price', 0)
                            tp_price = entry_px * (1 + self.risk.default_tp) if pos.get('side') == 'long' \
                                else entry_px * (1 - self.risk.default_tp)
                            tp_id = self.exchange.submit_take_profit(symbol, tp_side, pos.get('quantity', 0), tp_price)
                            if tp_id:
                                self._save_active_stop_order(symbol, 'tp', tp_id, tp_price)
                                print(f"  [Engine] Healed missing exchange TP for {symbol}: {tp_id} @ {tp_price:.4f}")

                except Exception as e:
                    print(f"  [Engine] Error verifying stop orders for {symbol}: {e}")

        except Exception as e:
            print(f"  [Engine] Error in _verify_stop_orders: {e}")

    def _reconcile_positions_on_startup(self):
        """启动时对账：检查本地状态与交易所是否一致"""
        if self.mode not in ['real', 'paper']:
            return

        try:
            positions = self.exchange.get_positions()
            if positions is None:
                print("  [Engine] Warning: Failed to get positions for reconciliation")
                return

            # 检查本地记录的仓位是否与交易所一致
            with get_connection("trading_log.db") as conn:
                # 获取本地未平仓的交易 (NULL-pnl 修复 2026-09-03: 带上 trade_id/entry_time,
                # UPDATE 按 trade_id 精确落行, 成交过滤需要入场时间戳)
                local_trades = conn.execute(
                    "SELECT trade_id, symbol, direction, entry_price, entry_time FROM trades WHERE exit_time IS NULL OR exit_price IS NULL"
                ).fetchall()

                for trade_id, symbol, direction, entry_price, entry_time in local_trades:
                    if symbol not in positions:
                        print(f"  [Engine] Reconciliation: {symbol} has local trade but no exchange position. Attempting to fetch exit trade...")
                        # NULL-pnl 修复 (2026-09-03): 停机期间被交易所平掉的仓位, 旧版
                        # UPDATE 只写 exit_price/exit_time/exit_type 从不算 pnl → 账本出现
                        # exit_type='reconciliation' 且 pnl=NULL 的空账 (RECON_ 5 笔, 真实
                        # 盈亏被吞掉, 不进胜率/不喂连亏熔断)。修复: 按 SAMSUNG 幽灵账同款
                        # 防护取成交 (since=入场时间 + 过滤入场 fill + ±2s 聚合拆单),
                        # 方向感知计算净额 pnl (双边费, 入场腿 0.05% 估算兜底) 并入账。
                        exit_fetched = False
                        try:
                            ccxt_symbol = self.exchange._ccxt_symbol(symbol)

                            entry_ms = 0
                            if entry_time and isinstance(entry_time, str):
                                try:
                                    entry_dt = datetime.fromisoformat(entry_time.replace(' ', 'T'))
                                    if entry_dt.tzinfo is None:
                                        entry_dt = entry_dt.replace(tzinfo=timezone.utc)
                                    entry_ms = int(entry_dt.timestamp() * 1000)
                                except Exception:
                                    entry_ms = 0

                            fetch_kwargs = {'limit': 50}
                            if entry_ms > 0:
                                fetch_kwargs['since'] = entry_ms - 2000  # 2s 容差, 入场 fill 仍被下方过滤
                            # T-22: 同上, 直呼适配器兼容层
                            trades = self.exchange.fetch_my_trades(ccxt_symbol, **fetch_kwargs)
                            if trades:
                                trades = sorted(trades, key=lambda t: t.get('timestamp', 0), reverse=True)
                                # 护栏: 平仓成交必须不早于入场确认 — 排除入场 fill 本身
                                if entry_ms > 0:
                                    trades = [t for t in trades if t.get('timestamp', 0) >= entry_ms]
                            if trades:
                                exit_ts = trades[0].get('timestamp', 0)
                                # 聚合拆单成交 (±2s 容差), 加权均价
                                split_trades = [t for t in trades if abs(t.get('timestamp', 0) - exit_ts) <= 2000]
                                total_qty = sum(t.get('amount', 0) or 0 for t in split_trades)
                                if total_qty > 0:
                                    real_exit_price = sum((t.get('price', 0) or 0) * (t.get('amount', 0) or 0) for t in split_trades) / total_qty
                                else:
                                    real_exit_price = trades[0].get('price', entry_price) or entry_price
                                exit_fee = sum((t.get('fee') or {}).get('cost', 0) or 0 for t in split_trades)
                                exit_time_str = (datetime.fromtimestamp(exit_ts / 1000, tz=timezone.utc).isoformat()
                                                 if exit_ts else datetime.now(timezone.utc).isoformat())

                                # 方向感知净额 pnl + 双边费
                                pnl = None
                                pnl_pct = None
                                if entry_price and entry_price > 0 and total_qty > 0:
                                    sign = 1 if str(direction).upper() == 'LONG' else -1
                                    fee_est = entry_price * total_qty * self.fee_rate_taker + exit_fee
                                    pnl = sign * (real_exit_price - entry_price) * total_qty - fee_est
                                    pnl_pct = pnl / (entry_price * total_qty)

                                conn.execute(
                                    "UPDATE trades SET exit_price=?, exit_time=?, exit_type=?, pnl=?, pnl_pct=? WHERE trade_id=?",
                                    (real_exit_price, exit_time_str, 'reconciliation', pnl, pnl_pct, trade_id)
                                )
                                print(f"  [Engine] Reconciliation: {symbol} exit updated to {real_exit_price} (qty={total_qty:.4f}) pnl={pnl}")

                                # 空账修复: 结果喂连亏熔断 + 事件日志 + 告警 (对齐标准平仓路径)
                                if pnl is not None and pnl_pct is not None:
                                    try:
                                        self.drawdown_monitor.record_trade_result(pnl_pct)
                                    except Exception as dd_err:
                                        print(f'  [Engine] Warning updating consecutive-loss counter (startup reconcile): {dd_err}')
                                    try:
                                        event_log.position_closed(trade_id, symbol, real_exit_price, pnl, pnl_pct, 'reconciliation')
                                    except Exception as evt_err:
                                        print(f'  [Engine] Warning logging position_closed (startup reconcile): {evt_err}')
                                    try:
                                        self.alert.trade_close(symbol, pnl, pnl_pct, 'Closed while engine offline (startup reconciliation)')
                                    except Exception as alert_err:
                                        print(f'  [Engine] Warning sending close alert (startup reconcile): {alert_err}')
                                exit_fetched = True
                        except Exception as fetch_err:
                            print(f"  [Engine] Reconciliation: Failed to fetch exit trade for {symbol}: {fetch_err}")

                        if not exit_fetched:
                            # 标记为 pending_reconciliation，后续 check_exits 会通过 _reconcile_external_exit 获取真实价格
                            conn.execute(
                                "UPDATE trades SET exit_type=? WHERE trade_id=?",
                                ('pending_reconciliation', trade_id)
                            )
                            print(f"  [Engine] Reconciliation: {symbol} marked as pending_reconciliation (exit price not yet available)")

                # 检查交易所有仓位但本地没有记录的情况
                local_symbols = [t[1] for t in local_trades]
                for symbol in positions:
                    if symbol not in local_symbols:
                        pos = positions[symbol]
                        side = pos.get('side', 'long')
                        entry_price = pos.get('entry_price', 0)
                        quantity = pos.get('quantity', 0)
                        print(f"  [Engine] Reconciliation: {symbol} has exchange position ({side} {quantity} @ {entry_price}) but no local trade record, creating recovery entry")
                        direction = 'LONG' if side == 'long' else 'SHORT'
                        trade_id = f"RECON_{symbol}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
                        real_entry_time = self._get_active_position_entry_time(symbol) or datetime.now(timezone.utc).isoformat()
                        # Compute signal_period from real_entry_time (not current time)
                        # to prevent blocking signals in the wrong 6H period
                        try:
                            entry_dt = datetime.fromisoformat(real_entry_time.replace('Z', '+00:00')) if isinstance(real_entry_time, str) else real_entry_time
                            if entry_dt.tzinfo is None:
                                entry_dt = entry_dt.replace(tzinfo=timezone.utc)
                            entry_utc = entry_dt.astimezone(timezone.utc)
                            recon_period = f"{entry_utc.strftime('%Y-%m-%d')}-d"
                        except Exception:
                            recon_period = f"{datetime.now(timezone.utc).strftime('%Y-%m-%d')}-d"
                        conn.execute(
                            "INSERT INTO trades (ts, trade_id, symbol, direction, alpha_name, entry_price, entry_time, signal_period) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (datetime.now(timezone.utc).isoformat(), trade_id, symbol, direction, self.alpha.factor_name,
                             entry_price, real_entry_time,
                             recon_period)
                        )

            print("  [Engine] Position reconciliation completed")

        except Exception as e:
            print(f"  [Engine] Warning: Failed to reconcile positions: {e}")

    def run(self, interval=300):
        """Run trading loop."""
        print(f'Trading Engine starting (interval={interval}s)')
        print(f'Symbols: {self.symbols}')
        print(f'Capital: {self.capital} USDT')
        print('Press Ctrl+C to stop\n')

        event_log.log(EventType.ENGINE_STARTED, data={'interval': interval, 'capital': self.capital})

        # 启动时对账（加超时保护）
        try:
            self._reconcile_positions_on_startup()
        except Exception as e:
            print(f"  [Engine] Warning: Startup reconciliation failed: {e}")

        # Submit stop orders for existing positions（加超时保护）
        if self.mode in ['real', 'paper']:
            try:
                self._submit_stop_orders_for_existing_positions()
            except Exception as e:
                print(f"  [Engine] Warning: Startup stop order submission failed: {e}")

        last_report_day = None
        last_health_check = None
        last_stop_check = None

        consecutive_errors = 0
        max_consecutive_errors = 5  # 连续5次错误进入保护模式

        while True:
            _cycle_ok = False
            try:
                # 前置钩子: 实时数据刷新 (runner 注入, 失败不阻断周期)
                if getattr(self, 'pre_cycle_hook', None):
                    try:
                        self.pre_cycle_hook()
                    except Exception as hook_err:
                        print(f'  [Engine] pre_cycle_hook error (non-fatal): {hook_err}')
                self.run_cycle()
                _cycle_ok = True
                consecutive_errors = 0  # 成功则重置计数
            except KeyboardInterrupt:
                print('\nTrading Engine stopped.')
                event_log.log(EventType.ENGINE_STOPPED)
                break
            except Exception as e:
                consecutive_errors += 1
                print(f'  run_cycle error ({consecutive_errors}/{max_consecutive_errors}): {e}')
                self.alert.error(str(e))
                event_log.log(EventType.API_FAILED, data={'error': str(e), 'stage': 'run_cycle'})
                # P0-FIX (2026-08-17): run_cycle 崩溃后清理 pending_orders —
                # 否则已加入 pending 但未提交的 order 会永远卡住, 导致后续周期
                # 一直报 "Duplicate order, skipping" 无法开仓
                try:
                    pending = list(self.order_mgr.pending_orders.keys())
                    for sym in pending:
                        print(f'  [Engine] Cleaning stale pending order for {sym} after run_cycle error')
                    self.order_mgr.cancel_all()
                except Exception as cleanup_err:
                    print(f'  [Engine] pending cleanup error (non-fatal): {cleanup_err}')
                if consecutive_errors >= max_consecutive_errors:
                    print(f'  [Engine] {consecutive_errors} consecutive errors, entering protection mode (sleep 5min)')
                    self.alert.error(f'🚨 连续{consecutive_errors}次错误，进入保护模式5分钟')
                    time.sleep(300)
                    consecutive_errors = 0  # 重置后重试
                else:
                    time.sleep(60)

            # P1-C: check_exits 独立 try/except — 即使 run_cycle 失败仍执行，确保 TP/SL/Trail 被监控
            try:
                self.check_exits()
            except Exception as exit_err:
                print(f'  [Engine] check_exits error (non-fatal): {exit_err}')
                event_log.log(EventType.API_FAILED, data={'error': str(exit_err), 'stage': 'check_exits'})

            # sync_dashboard_state 独立 try/except
            try:
                self.sync_dashboard_state()
            except Exception as sync_err:
                print(f'  [Engine] sync_dashboard_state error (non-fatal): {sync_err}')

            # Check stop orders every 5 minutes
            now = datetime.now(timezone.utc)
            if self.mode in ['real', 'paper']:
                # P3-3: 用 .total_seconds() 而非 .seconds (跨天边界语义正确)
                if last_stop_check is None or (now - last_stop_check).total_seconds() >= 300:
                    try:
                        self._verify_stop_orders()
                    except Exception as e:
                        print(f'  [Engine] _verify_stop_orders error: {e}')
                    last_stop_check = now

            # Health check every hour
            # P3-3: 用 .total_seconds() 而非 .seconds
            if last_health_check is None or (now - last_health_check).total_seconds() >= 3600:
                try:
                    self.run_health_check()
                except Exception as e:
                    print(f'  [Engine] run_health_check error: {e}')
                last_health_check = now

            # Send daily report at 23:55
            if now.hour == 23 and now.minute >= 55 and last_report_day != now.day:
                try:
                    self.send_daily_report()
                except Exception as e:
                    print(f'  [Engine] send_daily_report error: {e}')
                last_report_day = now.day

            if _cycle_ok:
                # P-perf (2026-08-25): runner 注入 bar_gate (ws_feed.wait_any_closed)
                # 时, 用「新闭合bar事件唤醒」替代固定盲睡 — bar闭合后秒级进入信号判定;
                # 未注入(shadow/testnet/旧入口)或 ws 不可用时超时返回, 行为等价原轮询。
                gate = getattr(self, 'bar_gate', None)
                if gate is not None:
                    try:
                        gate(timeout=interval)
                    except Exception as gate_err:
                        print(f'  [Engine] bar_gate error (fallback sleep): {gate_err}')
                        time.sleep(interval)
                else:
                    time.sleep(interval)

    def run_health_check(self):
        """Run health checks and alert if issues found (with cooldown to prevent Telegram spam)."""
        try:
            from datetime import timezone
            now_utc = datetime.now(timezone.utc)
            if not hasattr(self, '_last_health_alert_ts'):
                self._last_health_alert_ts = {}

            # Data freshness
            data_health = self.health.check_data_freshness()
            if data_health['overall'] != 'OK':
                last_ts = self._last_health_alert_ts.get('data_stale')
                if not last_ts or (now_utc - last_ts).total_seconds() > 21600: # 6 Hours Cooldown
                    self.alert.send(f'⚠️ Data Stale: {data_health["stale_count"]} items outdated')
                    self._last_health_alert_ts['data_stale'] = now_utc

            # Signal frequency
            freq_health = self.health.check_signal_frequency()
            if freq_health['overall'] != 'OK':
                last_ts = self._last_health_alert_ts.get('freq_abnormal')
                if not last_ts or (now_utc - last_ts).total_seconds() > 21600: # 6 Hours Cooldown
                    self.alert.send(f'⚠️ Signal Frequency Abnormal: {freq_health["abnormal_count"]} symbols')
                    self._last_health_alert_ts['freq_abnormal'] = now_utc

            # Alpha health
            alpha_health = self.health.check_alpha_health()
            if alpha_health['overall'] != 'Healthy':
                last_ts = self._last_health_alert_ts.get('alpha_health')
                if not last_ts or (now_utc - last_ts).total_seconds() > 21600: # 6 Hours Cooldown
                    self.alert.send(f'⚠️ Alpha Health: {alpha_health["avg_health"]:.0f}/100 ({alpha_health["overall"]})')
                    self._last_health_alert_ts['alpha_health'] = now_utc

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
