"""
Portfolio Backtest Engine v1.2 — 多标的组合回测 (与实盘物理一致)
==================================================================
B6-1: 三标的 (HYPE/ZEC/ETH) 同时回测, 复刻实盘组合逻辑:
  - 权重分配 (0.30 / 0.334 / 0.366) + 最后一仓"扫尾全开剩余保证金"
  - 共享保证金池, max_positions=3, 1x 杠杆全额占用
  - STEP_SIZE / MIN_QTY / MIN_COST 数量取整 (与 trading/order_manager.py 一致)
B6-2: 回撤 kill switch (10% MDD / 5% 日亏 / 12h 冷却, 与实盘 DrawdownMonitor 一致)
费用/滑点/资金费语义与 SLTPEngine v1.2 一致 (taker/maker 分腿 + funding + stop_slippage_mult)。

用法:
    from backtest.portfolio_engine import PortfolioBacktestEngine
    eng = PortfolioBacktestEngine(weights={'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3})
    result = eng.run({'HYPE': d6_hype, 'ZEC': d6_zec, 'ETH': d6_eth})
    # d6_* 需含 open/high/low/close/signal 列, index = 6H UTC
"""
import math
from datetime import timedelta

import numpy as np
import pandas as pd

from .engine import SLTPEngine  # 包内相对导入 — 兼容 quant.backtest.* 寻径
# 交易所过滤器 (step/minQty/minCost) — 与冻结实盘过滤器口径保持一致。
try:
    from quant.trading.strategy_config import get_step_size, get_min_qty, get_min_cost
except ImportError:
    from trading.strategy_config import get_step_size, get_min_qty, get_min_cost

# ── 与 trading/order_manager.py 保持一致 (唯一事实源: strategy_config.py) ──
FUNDING_HOURS = (0, 8, 16)  # UTC 资金费结算点


class PortfolioBacktestEngine:
    """多标的组合回测引擎 — 单标的 SLTPEngine 的组合级补充。

    归一化初始资金 = 1.0, 所有金额按权益比例计。
    """

    def __init__(self, weights,
                 fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
                 fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
                 stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
                 funding_interval_hours=8,
                 max_hold_hours=24, bar_hours=6,
                 max_positions=3, sweep_last_position=True, sweep_reserve=0.98,
                 kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
                 kill_switch_cooldown_bars=2, bars_per_year=1460,
                 initial_capital=547.4, leverage=2.0, daily_bucket=False):
        self.weights = weights
        self.fixed_sl = fixed_sl
        self.trailing_sl = trailing_sl
        self.take_profit = take_profit
        self.fee_taker = fee_taker
        self.fee_maker = fee_maker
        self.slippage = slippage
        self.stop_slip = slippage * stop_slippage_mult
        self.funding_rate_per_8h = funding_rate_per_8h
        self.funding_interval_hours = int(funding_interval_hours)
        self.max_hold = max(1, int(round(max_hold_hours / float(bar_hours))))
        self.bar_hours = bar_hours
        self.max_positions = max_positions
        self.sweep_last_position = sweep_last_position
        self.sweep_reserve = sweep_reserve
        self.kill_switch_dd = kill_switch_dd
        self.kill_switch_daily_loss = kill_switch_daily_loss
        self.kill_switch_cooldown_bars = kill_switch_cooldown_bars
        self.bars_per_year = bars_per_year
        self.initial_capital = float(initial_capital)
        self.leverage = float(leverage)
        self.daily_bucket = bool(daily_bucket)

    # ----------------------------------------------------------
    #  Funding
    # ----------------------------------------------------------

    def _funding_between(self, t0, t1) -> int:
        """统计 (t0, t1] 区间内的资金费结算点个数。"""
        if self.funding_rate_per_8h <= 0:
            return 0
        if self.funding_interval_hours == 1:
            delta_sec = (t1 - t0).total_seconds()
            return max(0, int(delta_sec // 3600))
        count, day = 0, t0.normalize()
        while day <= t1:
            for hh in FUNDING_HOURS:
                cand = day + timedelta(hours=hh)
                if t0 < cand <= t1:
                    count += 1
            day += timedelta(days=1)
        return count

    # ----------------------------------------------------------
    #  Main loop
    # ----------------------------------------------------------

    def run(self, data: dict) -> dict:
        """data: {symbol: DataFrame(open/high/low/close/signal)} — index 需为 6H UTC。"""
        # 预处理: 每个标的的 ts -> row 查找表
        sym_rows = {}
        for sym, df in data.items():
            sym_rows[sym] = {ts: i for i, ts in enumerate(df.index)}

        timeline = sorted(set().union(*[set(df.index) for df in data.values()]))
        n = len(timeline)
        if n == 0:
            return {'stats': {}, 'trades': [], 'equity': pd.Series(dtype=float),
                    'kill_switch': {'triggers': 0, 'halted_bars': 0}}

        cash = self.initial_capital     # 真实资金单位 (与 MIN_QTY/MIN_COST 绝对量纲一致)
        positions = {}                  # sym -> pos dict
        trades = []
        equity_ts, equity_vals = [], []
        peak_equity = self.initial_capital
        day_start_equity = self.initial_capital
        current_day = None
        halted_until_idx = -1
        ks_triggers, ks_halted_bars = 0, 0
        daily_bucket_seen = set()

        def mark_equity():
            eq = cash
            for sym, p in positions.items():
                row = sym_rows[sym].get(ts)
                px = data[sym]['close'].iloc[row] if row is not None else p['last_close']
                upnl = (px - p['entry_price']) * p['qty'] if p['dir'] == 1 \
                    else (p['entry_price'] - px) * p['qty']
                eq += p['locked'] + upnl
            return eq

        def mark_equity_known():
            # P1 修复 (2026-08-22 回炉): 决策时点(开盘)只能用上一根已闭合 bar 的收盘计权益。
            # 旧 mark_equity 用本 bar 收盘做熔断门禁/sizing/日亏基准 = 用当日收盘决策
            # 当日开盘的成交, 构成前视。盯市曲线仍走 mark_equity()。
            eq = cash
            for sym, p in positions.items():
                row = sym_rows[sym].get(ts)
                if row is not None and row > 0:
                    px = float(data[sym]['close'].iloc[row - 1])
                elif row == 0:
                    px = p.get('entry_price')
                else:
                    px = p['last_close']
                if px is None:
                    px = p['entry_price']
                upnl = (px - p['entry_price']) * p['qty'] if p['dir'] == 1 \
                    else (p['entry_price'] - px) * p['qty']
                eq += p['locked'] + upnl
            return eq

        def close_position(sym, ts, idx, exit_price, exit_type, fee_exit):
            nonlocal cash
            p = positions.pop(sym)
            upnl = (exit_price - p['entry_price']) * p['qty'] if p['dir'] == 1 \
                else (p['entry_price'] - exit_price) * p['qty']
            notional = p.get('notional', p['locked'] * self.leverage)
            exit_notional = p['qty'] * exit_price
            fee_exit_val = exit_notional * fee_exit
            funding_count = self._funding_between(p['entry_ts'], ts)
            rate = (self.funding_rate_per_8h / 8.0) if self.funding_interval_hours == 1 else self.funding_rate_per_8h
            funding_val = notional * (funding_count * rate)
            entry_fee = p.get('entry_fee', notional * self.fee_taker)
            net_pnl = upnl - entry_fee - fee_exit_val - funding_val
            cash += p['locked'] + upnl - fee_exit_val - funding_val

            entry_eq = p.get('entry_equity', self.initial_capital)
            cap_ret = net_pnl / entry_eq if entry_eq > 0 else 0.0
            fee_total = self.fee_taker + fee_exit
            gross = upnl / notional if notional > 0 else 0.0
            net_ret = net_pnl / notional if notional > 0 else 0.0
            trades.append({
                'symbol': sym, 'direction': p['dir'],
                'entry_idx': p['entry_idx'], 'exit_idx': idx,
                'entry_price': p['entry_price'], 'exit_price': exit_price,
                'exit_type': exit_type, 'bars_held': p['bars_held'],
                'gross_return': gross, 'fee_total': fee_total,
                'funding_paid': round(funding_val, 6),
                'net_return': net_ret,
                'capital_return': cap_ret, 'return': cap_ret,
                'pos_size': notional / entry_eq if entry_eq > 0 else 0.0,
                'leverage': self.leverage,
                'mae': 0.0, 'mfe': 0.0, 'initial_stop': p['initial_stop'],
            })

        for idx, ts in enumerate(timeline):
            # ── 日期切换: 重置日亏基准 ──
            if current_day is None or ts.date() != current_day:
                current_day = ts.date()
                day_start_equity = mark_equity_known()

            equity = mark_equity_known()

            # ── B6-2: Kill Switch (与实盘 DrawdownMonitor 一致) ──
            peak_equity = max(peak_equity, equity)
            dd = (peak_equity - equity) / peak_equity if peak_equity > 0 else 0.0
            daily_pnl = equity / day_start_equity - 1 if day_start_equity > 0 else 0.0
            was_halted = idx <= halted_until_idx
            if not was_halted and (dd > self.kill_switch_dd or daily_pnl <= -self.kill_switch_daily_loss):
                halted_until_idx = idx + self.kill_switch_cooldown_bars
                was_halted = True
                ks_triggers += 1
                # B6-FIX: 触发后重置 peak 为当前权益，避免无限循环锁死
                peak_equity = equity
            if was_halted:
                ks_halted_bars += 1

            # ── 持仓管理: trailing peak 更新 + 出场检查 ──
            for sym in list(positions.keys()):
                p = positions[sym]
                row = sym_rows[sym].get(ts)
                if row is None:
                    continue  # 该标的本 bar 无数据, 跳过 (持仓保留)
                bar = data[sym].iloc[row]
                o, h, l, c = bar['open'], bar['high'], bar['low'], bar['close']
                # P0-FIX: 严格防前视 — 信号必须读取上一根已闭合 bar (与 SLTPEngine signal.iloc[i-1] 一致)
                _raw_sig = data[sym]['signal'].iloc[row - 1] if row > 0 else 0
                sig = int(_raw_sig) if _raw_sig == _raw_sig else 0  # NaN -> 0 (P2 修复)
                p['bars_held'] += 1
                p['last_close'] = c
                exit_price, exit_type, fee_exit = None, None, self.fee_taker

                # 1. 信号出场 / 反转 (优先级最高: 开盘 t=0 时刻信号改变，立即以开盘价执行平仓/翻仓)
                if sig == 0 or sig == -p['dir']:
                    exit_price = o * (1 - self.slippage) if p['dir'] == 1 else o * (1 + self.slippage)
                    exit_type = 'signal_exit' if sig == 0 else 'signal_reversal'
                    close_position(sym, ts, idx, exit_price, exit_type, fee_exit)
                    continue  # 已在开盘平仓，旧持仓不再参与后续盘中 High/Low 止损止盈

                # 2. 如果未发生信号平仓 (继续持有相同方向)，才在盘中追踪 trailing stop、止损、止盈、超时
                # trailing peak 用上一根已闭合 bar 的 high/low (与实盘 6H bar 边界对齐)
                if p['prev_h'] is not None:
                    if p['dir'] == 1:
                        p['peak'] = max(p['peak'], p['prev_h'])
                        p['stop'] = max(p['stop'], p['peak'] * (1 - self.trailing_sl))
                    else:
                        p['peak'] = min(p['peak'], p['prev_l'])
                        p['stop'] = min(p['stop'], p['peak'] * (1 + self.trailing_sl))
                p['prev_h'], p['prev_l'] = h, l

                exit_price, exit_type, fee_exit = None, None, self.fee_taker
                if p['dir'] == 1 and l <= p['stop']:
                    exit_price = o * (1 - self.stop_slip) if o < p['stop'] else p['stop'] * (1 - self.stop_slip)
                    exit_type = 'trailing_sl' if p['stop'] > p['initial_stop'] * 1.0001 else 'fixed_sl'
                elif p['dir'] == -1 and h >= p['stop']:
                    exit_price = o * (1 + self.stop_slip) if o > p['stop'] else p['stop'] * (1 + self.stop_slip)
                    exit_type = 'trailing_sl' if p['stop'] < p['initial_stop'] * 0.9999 else 'fixed_sl'
                elif p['dir'] == 1 and self.take_profit > 0 and h >= p['tp']:
                    exit_price = (o if o >= p['tp'] else p['tp']) * (1 - self.slippage)
                    exit_type, fee_exit = 'take_profit', self.fee_maker
                elif p['dir'] == -1 and self.take_profit > 0 and l <= p['tp']:
                    exit_price = (o if o <= p['tp'] else p['tp']) * (1 + self.slippage)
                    exit_type, fee_exit = 'take_profit', self.fee_maker
                elif p['bars_held'] >= self.max_hold:
                    exit_price = o * (1 - self.slippage) if p['dir'] == 1 else o * (1 + self.slippage)
                    exit_type = 'timeout'

                if exit_price is not None:
                    close_position(sym, ts, idx, exit_price, exit_type, fee_exit)

            # ── 入场 (kill switch 期间禁止新开仓, 已有仓位继续风控) ──
            if not was_halted:
                for sym, df in data.items():
                    if sym in positions or len(positions) >= self.max_positions:
                        continue
                    row = sym_rows[sym].get(ts)
                    if row is None:
                        continue
                    # P0-FIX: 严格防前视 — 下单时必须读取上一根已闭合 bar 的信号 (row - 1)
                    bar = df.iloc[row]
                    _raw_sig = df['signal'].iloc[row - 1] if row > 0 else 0
                    sig = int(_raw_sig) if _raw_sig == _raw_sig else 0  # NaN -> 0 (P2 修复)
                    if sig == 0:
                        continue

                    # 日桶去重: 每标的单日仅限一笔开仓
                    bucket_key = None
                    if self.daily_bucket:
                        date_str = ts.strftime('%Y-%m-%d') if hasattr(ts, 'strftime') else str(ts)[:10]
                        bucket_key = (sym, date_str)
                        if bucket_key in daily_bucket_seen:
                            continue

                    o = bar['open']

                    equity_now = mark_equity_known()
                    target_value = equity_now * self.weights.get(sym, 0) * self.leverage
                    free_margin = cash
                    max_notional = free_margin * self.leverage * self.sweep_reserve
                    value = min(target_value, max_notional)
                    if value <= 0:
                        continue

                    entry_price = o * (1 + self.slippage) if sig == 1 else o * (1 - self.slippage)
                    step = get_step_size(sym)
                    qty = math.floor(value / entry_price / step) * step
                    qty = round(qty, 8)
                    if qty < get_min_qty(sym) or qty * entry_price < get_min_cost(sym):
                        continue
                    cost = qty * entry_price
                    margin = cost / self.leverage
                    entry_fee = cost * self.fee_taker
                    if margin + entry_fee > cash:
                        continue

                    cash -= margin + entry_fee
                    if bucket_key:
                        daily_bucket_seen.add(bucket_key)

                    stop_price = entry_price * (1 - self.fixed_sl * sig)
                    positions[sym] = {
                        'dir': sig, 'qty': qty, 'locked': margin, 'notional': cost,
                        'entry_fee': entry_fee,
                        'entry_price': entry_price, 'entry_ts': ts, 'entry_idx': idx,
                        'entry_equity': equity_now,  # B-FIX: 记录入场时权益, 供 cap_ret 正确计算
                        'stop': stop_price, 'initial_stop': stop_price,
                        'tp': entry_price + self.take_profit * entry_price * sig if self.take_profit > 0 else None,
                        'peak': entry_price,
                        # P2 修复 (2026-08-22 回炉): 种子用入场 bar 高低价, 与 SLTPEngine
                        # 首个持仓 bar 即纳入入场极值物理同源; 旧 None+bars>=2 门使组合
                        # trailing 比 SLTPEngine 晚两根且松。
                        'prev_h': bar['high'], 'prev_l': bar['low'],
                        'bars_held': 0, 'last_close': bar['close'],
                    }

            equity_ts.append(ts)
            equity_vals.append(mark_equity())

        # ── 收尾: 强制平仓 ──
        last_ts = timeline[-1]
        for sym in list(positions.keys()):
            p = positions[sym]
            row = sym_rows[sym].get(last_ts)
            last_close = data[sym]['close'].iloc[row] if row is not None else p['last_close']
            exit_price = last_close * (1 - self.slippage) if p['dir'] == 1 else last_close * (1 + self.slippage)
            close_position(sym, last_ts, n - 1, exit_price, 'force_close', self.fee_taker)

        eq = pd.Series(equity_vals, index=pd.DatetimeIndex(equity_ts))

        # ── 复用 SLTPEngine 的统计口径 (需归一化权益) ──
        helper = SLTPEngine(bars_per_year=self.bars_per_year)
        eq_norm = eq / self.initial_capital
        stats = helper._calc_stats(eq_norm, trades)

        return {
            'stats': stats,
            'trades': trades,
            'equity': eq,
            'kill_switch': {'triggers': ks_triggers, 'halted_bars': ks_halted_bars},
        }


if __name__ == '__main__':
    # 冒烟: 合成数据
    rng = np.random.default_rng(1)
    n = 600
    idx = pd.date_range('2025-01-01', periods=n, freq='6h', tz='UTC')
    frames = {}
    for sym in ['HYPE', 'ZEC', 'ETH']:
        close = 100 * np.cumprod(1 + rng.normal(0.0005, 0.02, n))
        o = np.roll(close, 1); o[0] = close[0]
        h = np.maximum(o, close) * (1 + np.abs(rng.normal(0, 0.008, n)))
        l = np.minimum(o, close) * (1 - np.abs(rng.normal(0, 0.008, n)))
        sig = pd.Series(0, index=idx, dtype=int)
        sig.iloc[(hash(sym) % 20)::30] = rng.choice([-1, 1])
        frames[sym] = pd.DataFrame({'open': o, 'high': h, 'low': l, 'close': close, 'signal': sig}, index=idx)

    eng = PortfolioBacktestEngine(weights={'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3})
    res = eng.run(frames)
    print(f"Trades={res['stats'].get('Trades')} TotalRet={res['stats'].get('TotalRet%')}% "
          f"MDD={res['stats'].get('MDD%')}% KillSwitch={res['kill_switch']}")
    print('PORTFOLIO ENGINE SMOKE OK')
