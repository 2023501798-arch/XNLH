"""
Risk Controller
"""
import math
import sqlite3
import os
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from trading.models import PortfolioTarget, TradeIntent, Direction, AlphaHealth
from trading.exit_rules import evaluate_exit

def _get_db_path(db_path):
    if db_path is None:
        # 2026-08-23 审计修复: 统一委托 trading.db.get_db_path — 自拼路径
        # 在无 env 的 Linux 进程会读 quant/data/ 歪库 (静默无信号)
        from trading.db import get_db_path as _g
        return _g('alpha_os.db')
    return db_path

class RiskController:
    def __init__(self, db_path=None, max_position_pct=0.80, max_daily_loss_pct=0.05, min_rolling_ic=0.05, max_positions=5, max_portfolio_exposure=1.0, be_threshold=None, be_buffer=None):
        from trading.portfolio_manager import PortfolioRiskManager
        self.db_path = _get_db_path(db_path)
        self.max_position_pct = max_position_pct
        self.max_daily_loss_pct = max_daily_loss_pct
        self.min_rolling_ic = min_rolling_ic
        self.max_positions = max_positions
        self.max_portfolio_exposure = max_portfolio_exposure
        self.portfolio_manager = PortfolioRiskManager(
            max_portfolio_exposure=max_portfolio_exposure,
            max_concurrent_positions=self.max_positions,
            max_single_pos_weight=max_position_pct
        )
        # dual_mode_1h 冻结参数 — I-2: 单一事实源 strategy_config (v2.0)。
        try:
            from trading.strategy_config import config_manager
            _rp = config_manager.get_active_config().risk_params
        except Exception:
            _rp = {}
        self.default_sl = _rp.get('fixed_sl', 0.03)
        self.default_tp = _rp.get('take_profit', 0.08)
        self.default_trailing = _rp.get('trailing_sl', 0.015)
        self.default_timeout = _rp.get('max_hold_hours', 3)
        self.default_be_threshold = be_threshold if be_threshold is not None else _rp.get('be_threshold', 0.015)
        self.default_be_buffer = be_buffer if be_buffer is not None else _rp.get('be_buffer', 0.002)
        if 'max_positions' in _rp:
            self.max_positions = int(_rp['max_positions'])
            self.portfolio_manager.max_concurrent_positions = self.max_positions


    def approve(self, targets, current_positions=None, daily_pnl_pct=0, total_capital=1000.0, available_margin=1000.0):
        if current_positions is None:
            current_positions = {}
        approved = []
        approved_count = 0  # 本批已批准的新开仓数 (与现有持仓合并计算并发上限)
        for target in targets:
            if target.direction == Direction.HOLD:
                continue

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

            # 2026-08-23 用户指令落地 (复审确认): max_positions 此前仅存储从未读取,
            # 面板展示形同虚设 — 现真实执行并发上限。current_positions 为引擎当前持仓,
            # 达上限拒绝新开仓 (FLAT 平仓已在上方 continue, 不受影响)。
            # approved_count 计入同批已批准数 — 防同一周期突发 6+ 信号全部绕过闸门。
            if len(current_positions) + approved_count >= self.max_positions:
                print(f"  [RiskController] REJECT {target.symbol}: 并发持仓 {len(current_positions)} 已达上限 {self.max_positions}")
                try:
                    from trading.event_log import event_log, EventType
                    event_log.log(EventType.SIGNAL_REJECTED, data={
                        'symbol': target.symbol,
                        'direction': target.direction.name,
                        'reason': f'concurrent {len(current_positions)} >= max {self.max_positions}',
                        'score': target.score,
                    })
                except Exception:
                    pass
                continue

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

            ok, weight, risk_reason = self.portfolio_manager.evaluate_order(
                target.symbol, target.direction.name, target.weight,
                current_positions, total_capital, available_margin
            )
            if not ok:
                print(f"  [RiskController] REJECT {target.symbol}: {risk_reason}")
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
                    pass
                continue

            intent = TradeIntent(
                symbol=target.symbol, direction=target.direction, weight=weight,
                score=target.score, confidence=target.confidence, alpha_name=target.alpha_name,
                stop_loss=self.default_sl, take_profit=self.default_tp,
                trailing_sl=self.default_trailing, timeout_hours=self.default_timeout,
                reason=f'Score={target.score:.4f}', risk_notes=f'Approved ({risk_reason})',
            )
            approved.append(intent)
            approved_count += 1
        return approved

    def check_position_exits(self, positions, current_prices, mode='shadow'):
        """检查持仓是否应该退出。

        Phase 3 重构 (2026-08-22): 判定核心委托给 exit_rules.evaluate_exit 纯函数,
        shadow/real 共用同一套优先级 (SL > trail > TP > timeout), 差异仅在:
          - real 模式有交易所条件单在先, 本函数是兜底 (打印 BACKUP 警示)
          - entry_time 在 real 模式由引擎从 event_log 注入, shadow 用本地记录
        """
        exits = []
        for symbol, pos in positions.items():
            if symbol not in current_prices:
                # P1-8: 价格缺失时不能静默跳过，必须记录警告
                print(f'  [Risk] WARNING: No price for {symbol}, risk checks SKIPPED — position is unprotected!')
                continue
            price = current_prices[symbol]
            entry_price = pos.get('entry_price', 0)
            # P2 修复 (2026-08-24): 旧 '==0' 判定对 NaN 恒 False 会放行脏值;
            # entry 无效时本地四类退出 (SL/trail/TP/timeout) 全部失效,
            # 持仓裸奔必须可见而非静默跳过 (对齐 P1-8 无价告警先例)
            try:
                _ep = float(entry_price)
            except (TypeError, ValueError):
                _ep = float('nan')
            if not (_ep > 0):
                print(f'  [Risk] WARNING: {symbol} entry_price invalid ({entry_price!r}), '
                      f'local exits DISABLED — position UNPROTECTED!')
                continue
            entry_price = _ep

            side = pos.get('side', 'long')
            direction = 1 if side == 'long' else -1
            entry_time = pos.get('entry_time', '')
            peak = pos.get('peak_price', entry_price)
            stop_price = pos.get('stop_price')

            # B2 修复 (2026-08-22 回炉): 先 float 归一化 (失败置 None) 再判 falsy 合成兜底 —
            # 杜绝脏真值 (非零字符串等) 绕过合成后又被 evaluate_exit 数值化丢弃, SL 形同虚设
            if stop_price is not None:
                try:
                    stop_price = float(stop_price)
                except (TypeError, ValueError):
                    stop_price = None
                # P2 修复 (2026-08-24): float('nan') 不抛异常且 NaN 为真值,
                # 下方 'not eff_stop' 拦不住会绕过合成兜底链使 SL 形同虚设
                # (残余路径: DB 手改); 非有限值归一 None 让冻结百分比合成接管
                if stop_price is not None and not math.isfinite(stop_price):
                    print(f'  [Risk] WARNING: {symbol} stop_price non-finite ({stop_price!r}), synthesized fallback engaged')
                    stop_price = None

            # 无策略级动态止损价时, 用冻结百分比合成等效绝对价 (语义与旧版一致)
            eff_stop = stop_price
            if not eff_stop:
                eff_stop = entry_price * (1 - self.default_sl) if direction == 1 \
                           else entry_price * (1 + self.default_sl)

            result = evaluate_exit(
                direction=direction,
                price=price,
                entry_price=entry_price,
                peak_price=peak,
                stop_price=eff_stop,
                trailing_pct=self.default_trailing,
                take_profit_pct=self.default_tp,
                entry_time=entry_time,
                max_hold_hours=self.default_timeout,
                be_threshold=self.default_be_threshold,
                be_buffer=self.default_be_buffer,
            )

            if result is not None:
                reason, pnl_pct = result
                if mode in ('real', 'paper'):
                    tag = {'fixed_sl': 'BACKUP SL (exchange stop may have failed!)',
                           'take_profit': 'BACKUP TP (exchange TP may have failed!)',
                           'breakeven_sl': 'Breakeven SL (Guaranteed Profit)',
                           'trailing_sl': 'Trailing SL',
                           'timeout': 'Timeout'}.get(reason, reason)
                    print(f'  [Risk] ⚠️ {tag} -> {symbol}: pnl={pnl_pct:.2%}')
                exits.append({'symbol': symbol, 'reason': reason, 'pnl_pct': pnl_pct})

        return exits
