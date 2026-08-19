"""
Risk Controller
"""
import sqlite3
import os
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from trading.models import PortfolioTarget, TradeIntent, Direction, AlphaHealth

def _get_db_path(db_path):
    if db_path is None:
        base = os.environ.get('XNLH_DATA_DIR', os.path.join(os.path.dirname(__file__), '..', 'data'))
        return os.path.join(base, 'alpha_os.db')
    return db_path

class RiskController:
    def __init__(self, db_path=None, max_position_pct=0.80, max_daily_loss_pct=0.05, min_rolling_ic=0.05, max_positions=2, max_portfolio_exposure=1.0):
        from trading.portfolio_manager import PortfolioRiskManager
        self.db_path = _get_db_path(db_path)
        self.max_position_pct = max_position_pct
        self.max_daily_loss_pct = max_daily_loss_pct
        self.min_rolling_ic = min_rolling_ic
        self.max_positions = max_positions
        self.max_portfolio_exposure = max_portfolio_exposure
        self.portfolio_manager = PortfolioRiskManager(
            max_portfolio_exposure=max_portfolio_exposure,
            max_concurrent_positions=max_positions,
            max_single_pos_weight=max_position_pct
        )
        # dual_mode_1h 冻结参数 — I-2: 单一事实源 strategy_config (v2.0)。
        # 之前硬编码与 config 双源漂移 (TP 曾 0.99 vs 0.15)，现统一从 config 读取；
        # DB 不可用时退回与 v2.0 冻结值一致的兜底。engine init 仍会二次对齐。
        try:
            from trading.strategy_config import config_manager
            _rp = config_manager.get_active_config().risk_params
        except Exception:
            _rp = {}
        self.default_sl = _rp.get('fixed_sl', 0.03)
        self.default_tp = _rp.get('take_profit', 0.15)
        self.default_trailing = _rp.get('trailing_sl', 0.015)
        self.default_timeout = _rp.get('max_hold_hours', 3)  # 冻结约束 = 持仓最长 3 小时 (20:00 UTC EOD 硬平仓由引擎独立执行)

    def approve(self, targets, current_positions=None, daily_pnl_pct=0, total_capital=1000.0, available_margin=1000.0):
        if current_positions is None:
            current_positions = {}
        approved = []
        for target in targets:
            # HOLD = no-op, do not generate any intent
            if target.direction == Direction.HOLD:
                continue

            # FLAT = exit, always approve
            if target.direction == Direction.FLAT:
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
                print(f"  [RiskController] REJECT {target.symbol}: daily loss {daily_pnl_pct:.2%} < -{self.max_daily_loss_pct:.0%}")
                try:
                    from trading.event_log import event_log, EventType
                    event_log.log(EventType.SIGNAL_REJECTED, data={
                        'symbol': target.symbol,
                        'direction': target.direction.name,
                        'reason': f'daily loss {daily_pnl_pct:.2%} exceeds limit',
                        'score': target.score,
                        'daily_pnl': daily_pnl_pct,
                    })
                except Exception:
                    pass
                continue

            # Portfolio Exposure & Margin Check
            ok, weight, risk_reason = self.portfolio_manager.evaluate_order(
                target.symbol, target.direction.name, target.weight,
                current_positions, total_capital, available_margin
            )
            if not ok:
                print(f"  [RiskController] REJECT {target.symbol}: {risk_reason}")
                # P1-FIX #3: 记录风控拒绝事件到 event_log
                try:
                    from trading.event_log import event_log, EventType
                    event_log.log(EventType.SIGNAL_REJECTED, data={
                        'symbol': target.symbol,
                        'direction': target.direction.name,
                        'reason': risk_reason,
                        'score': target.score,
                        'daily_pnl': daily_pnl_pct,
                    })
                except Exception:
                    pass  # event_log 不可用时不应阻断主流程
                continue

            intent = TradeIntent(
                symbol=target.symbol, direction=target.direction, weight=weight,
                score=target.score, confidence=target.confidence, alpha_name=target.alpha_name,
                stop_loss=self.default_sl, take_profit=self.default_tp,
                trailing_sl=self.default_trailing, timeout_hours=self.default_timeout,
                reason=f'Score={target.score:.4f}', risk_notes=f'Approved ({risk_reason})',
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
                # P1-8: 价格缺失时不能静默跳过，必须记录警告
                print(f'  [Risk] WARNING: No price for {symbol}, risk checks SKIPPED — position is unprotected!')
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

            # dual_mode_1h: 实盘模式 peak 由引擎在 1H bar 闭合时更新 (与回测 1H 颗粒度对齐)
            #        不再用实时 tick 价格更新 peak，避免微观波动触发误 trailing
            if mode in ['real', 'paper']:
                # 使用引擎设置的 bar-boundary peak，不在此处更新
                # P1-FIX #6: 统一出场顺序为 fixed SL 先于 trailing SL (与 Shadow 一致)
                # M-1: 策略级动态止损价优先 (与 Shadow 分支一致), 否则百分比兜底
                # 1a. Fixed SL 后备检查 (交易所 STOP_MARKET 条件单应已先触发;
                #     若因网络/API/gap 未触发, 引擎在此兜底, 防止无限亏损)
                stop_price = pos.get('stop_price')
                if stop_price:
                    if (direction == 1 and price <= stop_price) or \
                       (direction == -1 and price >= stop_price):
                        print(f'  [Risk] ⚠️ BACKUP SL triggered for {symbol}: price={price:.4f} hit dynamic SL={stop_price:.4f}')
                        exits.append({'symbol': symbol, 'reason': 'fixed_sl', 'pnl_pct': pnl_pct})
                        continue
                elif pnl_pct < -self.default_sl:
                    print(f'  [Risk] ⚠️ BACKUP SL triggered for {symbol}: pnl={pnl_pct:.2%} < -{self.default_sl:.0%} (exchange stop order may have failed!)')
                    exits.append({'symbol': symbol, 'reason': 'fixed_sl', 'pnl_pct': pnl_pct})
                    continue

                # 1b. Trailing SL (1.5% pullback from bar-boundary peak)
                # 与回测 SLTPEngine 严格对齐: 开仓首根未闭合 1H Bar 期间由 3% 固定止损/动态止损防守;
                # 直到第 1 根 1H Bar 闭合更新 Peak (或持仓满 1 小时) 后，Trailing SL 正式生效。
                hours_held = 0.0
                if entry_time:
                    try:
                        now_utc = datetime.now(timezone.utc)
                        if isinstance(entry_time, datetime):
                            entry_dt = entry_time
                        elif isinstance(entry_time, (int, float)):
                            entry_dt = datetime.fromtimestamp(entry_time / 1000, tz=timezone.utc)
                        else:
                            entry_dt = datetime.fromisoformat(str(entry_time).replace(' ', 'T'))
                        if entry_dt.tzinfo is None:
                            entry_dt = entry_dt.replace(tzinfo=timezone.utc)
                        hours_held = (now_utc - entry_dt).total_seconds() / 3600
                    except Exception:
                        hours_held = 0.0

                trailing_active = (peak != entry_price) or (hours_held >= 1.0)
                if trailing_active and self.default_trailing > 0:
                    if direction == 1:
                        trail_pct = (peak - price) / peak if peak > 0 else 0
                    else:
                        trail_pct = (price - peak) / peak if peak > 0 else 0
                    if trail_pct > self.default_trailing:
                        exits.append({'symbol': symbol, 'reason': 'trailing_sl', 'pnl_pct': pnl_pct})
                        continue

                # 1c. Take Profit 后备检查 (交易所 TAKE_PROFIT 条件单应已先触发;
                #     若因网络/API 未触发, 引擎在此兜底, 锁定利润)
                if pnl_pct > self.default_tp:
                    print(f'  [Risk] ⚠️ BACKUP TP triggered for {symbol}: pnl={pnl_pct:.2%} > +{self.default_tp:.0%} (exchange TP order may have failed!)')
                    exits.append({'symbol': symbol, 'reason': 'take_profit', 'pnl_pct': pnl_pct})
                    continue

                # 2. Timeout
                if entry_time:
                    try:
                        now_utc = datetime.now(timezone.utc)
                        if isinstance(entry_time, datetime):
                            entry_dt = entry_time
                        elif isinstance(entry_time, (int, float)):
                            # P1-5: CCXT 返回毫秒时间戳
                            entry_dt = datetime.fromtimestamp(entry_time / 1000, tz=timezone.utc)
                        else:
                            entry_dt = datetime.fromisoformat(str(entry_time).replace(' ', 'T'))
                        if entry_dt.tzinfo is None:
                            entry_dt = entry_dt.replace(tzinfo=timezone.utc)
                        hours_held = (now_utc - entry_dt).total_seconds() / 3600
                        if hours_held > self.default_timeout:
                            exits.append({'symbol': symbol, 'reason': 'timeout', 'pnl_pct': pnl_pct})
                    except Exception as e:
                        print(f"  [Risk] Error parsing entry time for {symbol}: {e}")
            else:
                # Shadow模式：P1-2 peak 不用实时价格抬升 — 只用引擎在 1H bar 闭合时更新的
                # bar-boundary peak (与回测口径一致); 此处仅读取注入的 pos['peak_price']
                new_peak = peak

                # 1. Fixed SL — 逐仓动态止损价优先 (策略级), 否则全局百分比兜底
                stop_price = pos.get('stop_price')
                if stop_price:
                    if (direction == 1 and price <= stop_price) or \
                       (direction == -1 and price >= stop_price):
                        exits.append({'symbol': symbol, 'reason': 'fixed_sl', 'pnl_pct': pnl_pct})
                        continue
                elif pnl_pct < -self.default_sl:
                    exits.append({'symbol': symbol, 'reason': 'fixed_sl', 'pnl_pct': pnl_pct})
                    continue

                # 2. Trailing SL — 与 real 分支/回测 SLTPEngine 严格对齐:
                #    开仓首根未闭合 1H Bar 期间 (peak == entry_price 且 hours < 1) 不启动 trailing,
                #    由 3% fixed SL 防守; 第 1 根 bar 闭合更新 peak 后 trailing 正式接管。
                shadow_hours_held = 0.0
                if entry_time:
                    try:
                        now_utc = datetime.now(timezone.utc)
                        if isinstance(entry_time, datetime):
                            shadow_entry_dt = entry_time
                        elif isinstance(entry_time, (int, float)):
                            shadow_entry_dt = datetime.fromtimestamp(entry_time / 1000, tz=timezone.utc)
                        else:
                            shadow_entry_dt = datetime.fromisoformat(str(entry_time).replace(' ', 'T'))
                        if shadow_entry_dt.tzinfo is None:
                            shadow_entry_dt = shadow_entry_dt.replace(tzinfo=timezone.utc)
                        shadow_hours_held = (now_utc - shadow_entry_dt).total_seconds() / 3600
                    except Exception:
                        shadow_hours_held = 0.0

                shadow_trailing_active = (new_peak != entry_price) or (shadow_hours_held >= 1.0)
                if shadow_trailing_active and self.default_trailing > 0:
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
                        now_utc = datetime.now(timezone.utc)
                        if isinstance(entry_time, datetime):
                            entry_dt = entry_time
                        elif isinstance(entry_time, (int, float)):
                            # P1-5: CCXT 返回毫秒时间戳
                            entry_dt = datetime.fromtimestamp(entry_time / 1000, tz=timezone.utc)
                        else:
                            entry_dt = datetime.fromisoformat(str(entry_time).replace(' ', 'T'))
                        if entry_dt.tzinfo is None:
                            entry_dt = entry_dt.replace(tzinfo=timezone.utc)
                        hours_held = (now_utc - entry_dt).total_seconds() / 3600
                        if hours_held > self.default_timeout:
                            exits.append({'symbol': symbol, 'reason': 'timeout', 'pnl_pct': pnl_pct})
                    except Exception as e:
                        print(f"  [Risk] Error parsing entry time for {symbol}: {e}")

        return exits
