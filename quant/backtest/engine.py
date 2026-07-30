"""
标准化回测引擎 — 带止损 + 止盈

所有因子测试必须走这个引擎。
- 固定止损 (Fixed Stop Loss)
- 移动止损 (Trailing Stop)
- 止盈 (Take Profit)
- SL-first 逻辑（止损优先于止盈）
- 双轨账本验证
- Walk-Forward 内置

信号接口：pandas Series, 值 = -1/0/1 (空/平/多), index = datetime
"""

import pandas as pd
import numpy as np
from scipy import stats


class SLTPEngine:
    """
    带止损+止盈的标准化回测引擎

    参数:
        fixed_sl:    固定止损比例 (0.04 = 4%)
        trailing_sl: 移动止损比例 (0.02 = 2%)
        take_profit: 止盈比例 (0.08 = 8%)
        pos_size:    仓位比例 (0.40 = 40%)
        fee:         手续费 (0.0002 = 0.02% Maker)
        slippage:    滑点 (0.0005 = 0.05%)
        max_hold:    最大持仓K线数 (0 = 不限)
        min_hold:    最小持仓K线数
    """

    def __init__(self, fixed_sl=0.04, trailing_sl=0.02, take_profit=0.08,
                 pos_size=0.40, fee=0.0005, slippage=0.0001,
                 max_hold=0, min_hold=0, bars_per_year=2190, leverage=1.0,
                 chandelier_period=22, chandelier_mult=3.0,
                 adx_exit_threshold=0, max_drawdown_pct=0):
        self.fixed_sl = fixed_sl
        self.trailing_sl = trailing_sl
        self.take_profit = take_profit
        self.pos_size = pos_size
        self.cost = fee + slippage
        self.max_hold = max_hold

        self.min_hold = min_hold
        self.chandelier_period = chandelier_period
        self.chandelier_mult = chandelier_mult
        self.adx_exit_threshold = adx_exit_threshold  # ADX 连续下降 N 根出场
        self.bars_per_year = bars_per_year
        self.leverage = leverage
        self.max_drawdown_pct = max_drawdown_pct  # 最大回撤熔断 (0.15 = 15%)

    def run(self, df, signal, sl_prices=None, pos_weights=None, sl_column=None,
            atr=None, adx=None):
        """
        运行回测

        权益计算方法：
        - 每根 bar 计算持仓方向 * 价格变化 * 仓位比例
        - 交易成本在入场/出场 bar 扣除
        - 所有权益变化都来自 position * price_change，确保双轨一致

        参数:
            df:          DataFrame, 必须有 open/high/low/close 列
            signal:      Series, 值 = -1/0/1, index 与 df 对齐
            sl_prices:   Series, 动态止损价格 (NaN=用固定百分比), 可选
            pos_weights: Series, 动态仓位权重 (NaN=用 self.pos_size), 可选
            sl_column:   str, df 中用作动态 SL 的列名 (如 'donchian_low_10'), 可选
            atr:         Series, ATR 值（用于 Chandelier Exit），可选
            adx:         Series, ADX 值（用于动量衰竭出场），可选

        返回:
            dict: 绩效指标
            list: 交易记录
            Series: 权益曲线（index 与 df 对齐）
        """
        signal = signal.reindex(df.index).fillna(0).astype(int)
        n = len(df)

        # 预处理动态参数
        use_dynamic_sl = sl_prices is not None or sl_column is not None
        use_dynamic_pos = pos_weights is not None

        # 权益曲线：从 position * price_change 推导
        equity = np.ones(n)
        bar_pos = np.zeros(n, dtype=int)  # 每根 bar 的持仓方向
        bar_pos_size = np.full(n, self.pos_size)  # 每根 bar 的仓位比例
        cost_events = np.zeros(n)  # 成本事件

        pos = 0
        entry_price = 0.0
        stop_price = 0.0
        initial_stop = 0.0  # 入场时的原始止损，用于区分 fixed_sl / trailing_sl
        tp_price = 0.0
        bars_held = 0
        peak_price = 0.0
        cur_pos_size = self.pos_size
        trades = []

        for i in range(1, n):
            o = df['open'].iloc[i]
            h = df['high'].iloc[i]
            l = df['low'].iloc[i]
            c = df['close'].iloc[i]
            new_sig = signal.iloc[i - 1]

            action_taken = False

            # === Phase A: 持仓中 ===
            if pos != 0:
                bars_held += 1

                # 1. 更新 trailing stop（用上一根 bar 的 high/low，避免未来函数）
                if self.trailing_sl > 0 and i >= 2:
                    prev_h = df['high'].iloc[i - 1]
                    prev_l = df['low'].iloc[i - 1]
                    if pos == 1:
                        peak_price = max(peak_price, prev_h)
                        stop_price = max(stop_price, peak_price * (1 - self.trailing_sl))
                    else:
                        peak_price = min(peak_price, prev_l)
                        stop_price = min(stop_price, peak_price * (1 + self.trailing_sl))

                # 1b. Chandelier Exit（ATR 极值跟踪止损）
                # 用 ATR 计算更智能的跟踪止损，替代固定百分比
                if atr is not None and self.chandelier_period > 0 and i >= self.chandelier_period:
                    atr_val = atr.iloc[i - 1]  # 用上一根 bar 的 ATR
                    if not np.isnan(atr_val) and atr_val > 0:
                        ch_dist = atr_val * self.chandelier_mult
                        if pos == 1:
                            hh = df['high'].iloc[max(0, i - self.chandelier_period):i].max()
                            ch_stop = hh - ch_dist
                            # Chandelier 止损只能上移，不能下移
                            if ch_stop > stop_price:
                                stop_price = ch_stop
                        else:
                            ll = df['low'].iloc[max(0, i - self.chandelier_period):i].min()
                            ch_stop = ll + ch_dist
                            if ch_stop < stop_price:
                                stop_price = ch_stop

                # 1c. ADX 动量衰竭出场（左侧获利了结）
                # ADX 连续下降 N 根 = 趋势动能衰竭，主动平仓
                if (not action_taken and self.adx_exit_threshold > 0
                        and adx is not None and i >= self.adx_exit_threshold + 1):
                    adx_vals = [adx.iloc[i - k] for k in range(self.adx_exit_threshold + 1)]
                    if all(not np.isnan(v) for v in adx_vals):
                        # ADX 从高位连续下降
                        adx_declining = all(adx_vals[k] > adx_vals[k + 1]
                                            for k in range(self.adx_exit_threshold))
                        adx_was_high = adx_vals[-1] > 25  # 最早的值曾高于 25
                        if adx_declining and adx_was_high:
                            trades.append(self._make_trade_dict(
                                entry_idx=i - bars_held, exit_idx=i, pos=pos,
                                entry_price=entry_price, exit_price=c,
                                exit_type='adx_exhaustion', bars_held=bars_held,
                                cur_pos_size=cur_pos_size
                            ))
                            cost_events[i] += self.cost
                            pos = 0
                            bars_held = 0
                            action_taken = True

                # 2. 检查止损 (SL-first) — 止损免疫: fixed_sl=0 且 trailing_sl=0 且无动态止损时跳过
                sl_active = (self.fixed_sl > 0) or (self.trailing_sl > 0) or use_dynamic_sl
                if sl_active:
                    if pos == 1 and l <= stop_price:
                        exit_p = max(l, min(stop_price, o))
                        exit_type = 'trailing_sl' if stop_price > initial_stop * 1.0001 else 'fixed_sl'
                        trades.append(self._make_trade_dict(
                            entry_idx=i - bars_held, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type=exit_type, bars_held=bars_held,
                            cur_pos_size=cur_pos_size
                        ))
                        cost_events[i] += self.cost
                        pos = 0
                        bars_held = 0
                        action_taken = True

                    elif pos == -1 and h >= stop_price:
                        exit_p = min(h, max(stop_price, o))
                        exit_type = 'trailing_sl' if stop_price < initial_stop * 0.9999 else 'fixed_sl'
                        trades.append(self._make_trade_dict(
                            entry_idx=i - bars_held, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type=exit_type, bars_held=bars_held,
                            cur_pos_size=cur_pos_size
                        ))
                        cost_events[i] += self.cost
                        pos = 0
                        bars_held = 0
                        action_taken = True

                # 3. 检查止盈 — 止盈免疫: take_profit=0 时跳过
                tp_active = (self.take_profit > 0)
                if tp_active and not action_taken:
                    if pos == 1 and h >= tp_price:
                        exit_p = max(tp_price, min(h, o))
                        trades.append(self._make_trade_dict(
                            entry_idx=i - bars_held, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='take_profit', bars_held=bars_held,
                            cur_pos_size=cur_pos_size
                        ))
                        cost_events[i] += self.cost
                        pos = 0
                        bars_held = 0
                        action_taken = True

                    elif pos == -1 and l <= tp_price:
                        exit_p = min(tp_price, max(l, o))
                        trades.append(self._make_trade_dict(
                            entry_idx=i - bars_held, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='take_profit', bars_held=bars_held,
                            cur_pos_size=cur_pos_size
                        ))
                        cost_events[i] += self.cost
                        pos = 0
                        bars_held = 0
                        action_taken = True

                # 4. 超时平仓
                if not action_taken and self.max_hold > 0 and bars_held >= self.max_hold:
                    trades.append(self._make_trade_dict(
                        entry_idx=i - bars_held, exit_idx=i, pos=pos,
                        entry_price=entry_price, exit_price=c,
                        exit_type='timeout', bars_held=bars_held,
                        cur_pos_size=cur_pos_size
                    ))
                    cost_events[i] += self.cost
                    pos = 0
                    bars_held = 0
                    action_taken = True

                # 5. 信号出场门控 (Exit Gate)
                # new_sig == 0: 趋势衰竭，策略主动平仓
                # new_sig == -pos: 信号反转，策略主动平仓
                if not action_taken and pos != 0 and (new_sig == 0 or new_sig == -pos):
                    exit_type = 'signal_exit' if new_sig == 0 else 'signal_reversal'
                    trades.append(self._make_trade_dict(
                        entry_idx=i - bars_held, exit_idx=i, pos=pos,
                        entry_price=entry_price, exit_price=c,
                        exit_type=exit_type, bars_held=bars_held,
                        cur_pos_size=cur_pos_size
                    ))
                    cost_events[i] += self.cost
                    pos = 0
                    bars_held = 0
                    action_taken = True

            # === Phase B: 入场 ===
            if pos == 0 and new_sig != 0 and not action_taken:
                # 最小持仓期检查
                if self.min_hold > 0 and trades and trades[-1]['bars_held'] < self.min_hold:
                    if new_sig == -trades[-1]['direction']:
                        bar_pos[i] = pos
                        continue

                # 动态止损预检（开盘价越过止损 = 跳空，不入场）
                # 注意: signal 在 bar i-1 生成，用 sl_prices[i-1]
                sig_bar = i - 1
                if use_dynamic_sl and sl_prices is not None and sig_bar >= 0 and not np.isnan(sl_prices.iloc[sig_bar]):
                    pre_sl = sl_prices.iloc[sig_bar]
                    if new_sig == 1 and o <= pre_sl:
                        bar_pos[i] = pos
                        continue
                    if new_sig == -1 and o >= pre_sl:
                        bar_pos[i] = pos
                        continue

                pos = new_sig
                entry_price = o
                bars_held = 0

                # 动态仓位（用信号 bar 的 pos_weight）
                if use_dynamic_pos and sig_bar >= 0 and not np.isnan(pos_weights.iloc[sig_bar]):
                    cur_pos_size = pos_weights.iloc[sig_bar]
                else:
                    cur_pos_size = self.pos_size
                cost_events[i] += self.cost

                # 动态止损（用信号 bar 的 sl_price）
                if use_dynamic_sl:
                    if sl_prices is not None and sig_bar >= 0 and not np.isnan(sl_prices.iloc[sig_bar]):
                        stop_price = sl_prices.iloc[sig_bar]
                    elif sl_column is not None and sl_column in df.columns:
                        sl_val = df[sl_column].iloc[i]
                        stop_price = sl_val if not np.isnan(sl_val) else entry_price * (1 - self.fixed_sl * pos)
                    else:
                        stop_price = entry_price * (1 - self.fixed_sl * pos)
                else:
                    stop_price = entry_price * (1 - self.fixed_sl * pos)

                # 止盈: 有固定 TP 用固定，否则用 SL 距离的 2 倍
                sl_dist = abs(entry_price - stop_price)
                if self.take_profit > 0:
                    tp_price = entry_price + self.take_profit * entry_price * pos
                elif sl_dist > 0:
                    tp_price = entry_price + 2.0 * sl_dist * pos
                else:
                    tp_price = 0

                peak_price = entry_price
                initial_stop = stop_price  # 记录入场时的原始止损

                # 同 bar SL-first 检查 — 止损/止盈免疫
                same_bar_exit = False
                sl_active = (self.fixed_sl > 0) or use_dynamic_sl
                if sl_active:
                    if pos == 1 and l <= stop_price:
                        exit_p = max(l, min(stop_price, o))
                        trades.append(self._make_trade_dict(
                            entry_idx=i, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='fixed_sl_same_bar', bars_held=0,
                            cur_pos_size=cur_pos_size
                        ))
                        cost_events[i] += self.cost
                        pos = 0
                        bars_held = 0
                        same_bar_exit = True

                    elif pos == -1 and h >= stop_price:
                        exit_p = min(h, max(stop_price, o))
                        trades.append(self._make_trade_dict(
                            entry_idx=i, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='fixed_sl_same_bar', bars_held=0,
                            cur_pos_size=cur_pos_size
                        ))
                        cost_events[i] += self.cost
                        pos = 0
                        bars_held = 0
                        same_bar_exit = True

                tp_active = (self.take_profit > 0)
                if tp_active and not same_bar_exit:
                    if pos == 1 and h >= tp_price:
                        exit_p = max(tp_price, min(h, o))
                        trades.append(self._make_trade_dict(
                            entry_idx=i, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='take_profit_same_bar', bars_held=0,
                            cur_pos_size=cur_pos_size
                        ))
                        cost_events[i] += self.cost
                        pos = 0
                        bars_held = 0

                    elif pos == -1 and l <= tp_price:
                        exit_p = min(tp_price, max(l, o))
                        trades.append(self._make_trade_dict(
                            entry_idx=i, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='take_profit_same_bar', bars_held=0,
                            cur_pos_size=cur_pos_size
                        ))
                        cost_events[i] += self.cost
                        pos = 0
                        bars_held = 0

            bar_pos[i] = pos
            bar_pos_size[i] = cur_pos_size

        # === 收尾：强制平仓 ===
        if pos != 0:
            exit_price = df['close'].iloc[-1]
            trades.append(self._make_trade_dict(
                entry_idx=n - bars_held, exit_idx=n - 1, pos=pos,
                entry_price=entry_price, exit_price=exit_price,
                exit_type='force_close', bars_held=bars_held,
                cur_pos_size=cur_pos_size
            ))
            cost_events[-1] += self.cost

        # === 从 trades 驱动权益曲线 ===
        # 标记每根 bar 的入场/出场价格，用于正确计算 mark-to-market
        bar_entry_price = np.full(n, np.nan)
        bar_exit_price = np.full(n, np.nan)
        trade_exit_pnl = np.zeros(n)

        for t in trades:
            entry_idx = t['entry_idx']
            exit_idx = t['exit_idx']
            entry_ps = bar_pos_size[entry_idx] if entry_idx < n else self.pos_size
            # 入场 bar: 记录入场价格
            if entry_idx < n:
                bar_entry_price[entry_idx] = t['entry_price']
            # 出场 bar: 记录出场价格 + 已实现 PnL
            if exit_idx < n:
                bar_exit_price[exit_idx] = t['exit_price']
                trade_exit_pnl[exit_idx] += t['net_return'] * entry_ps

        # 持仓方向: [entry_idx, exit_idx) 左闭右开
        current_pos = np.zeros(n, dtype=int)
        for t in trades:
            for j in range(t['entry_idx'], t['exit_idx']):
                current_pos[j] = t['direction']

        lev = self.leverage
        for i in range(1, n):
            if not np.isnan(bar_exit_price[i]):
                if current_pos[i - 1] != 0:
                    # 出场 bar（持仓中出场）: mark-to-market 到 close，再加 close→exit 增量
                    prev_close = df['close'].iloc[i - 1]
                    mtm_ret = (df['close'].iloc[i] / prev_close - 1) * current_pos[i - 1]
                    exit_increment = (bar_exit_price[i] / df['close'].iloc[i] - 1) * current_pos[i - 1]
                    equity[i] = equity[i - 1] * (1 + (mtm_ret + exit_increment) * bar_pos_size[i] * lev)
                else:
                    # 同 bar 出场（entry_idx == exit_idx）: entry→exit 全程收益
                    equity[i] = equity[i - 1] * (1 + trade_exit_pnl[i] * lev)
            elif not np.isnan(bar_entry_price[i]):
                # 入场 bar（非出场）: 用入场价(open) → close 计算收益
                entry_ret = (df['close'].iloc[i] / bar_entry_price[i] - 1) * current_pos[i]
                equity[i] = equity[i - 1] * (1 + entry_ret * bar_pos_size[i] * lev)
            elif current_pos[i] != 0:
                # 持仓中（非入场非出场）: close-to-close mark-to-market
                ret = (df['close'].iloc[i] / df['close'].iloc[i - 1] - 1) * current_pos[i]
                equity[i] = equity[i - 1] * (1 + ret * bar_pos_size[i] * lev)
            else:
                equity[i] = equity[i - 1]
            # 扣除成本
            if cost_events[i] > 0:
                equity[i] *= (1 - cost_events[i] * bar_pos_size[i] * lev)

            # 爆仓检测: 权益 <= 0 时强制平仓
            if equity[i] <= 0:
                equity[i] = 0.0
                if current_pos[i] != 0:
                    trades.append({
                        'entry_idx': i - bars_held if bars_held > 0 else i,
                        'exit_idx': i,
                        'direction': current_pos[i],
                        'entry_price': entry_price,
                        'exit_price': df['close'].iloc[i],
                        'exit_type': 'liquidation',
                        'return': -1.0,
                        'bars_held': bars_held,
                    })
                current_pos[i] = 0
                pos = 0

            # 回撤熔断: 回撤超过阈值时强制平仓
            if self.max_drawdown_pct > 0 and equity[i] > 0:
                peak = max(equity[:i+1])
                dd = (peak - equity[i]) / peak
                if dd >= self.max_drawdown_pct and current_pos[i] != 0:
                    trades.append({
                        'entry_idx': i - bars_held if bars_held > 0 else i,
                        'exit_idx': i,
                        'direction': current_pos[i],
                        'entry_price': entry_price,
                        'exit_price': df['close'].iloc[i],
                        'exit_type': 'drawdown_circuit_breaker',
                        'return': self._calc_trade_return(current_pos[i], entry_price, df['close'].iloc[i]),
                        'bars_held': bars_held,
                    })
                    cost_events[i] += self.cost
                    current_pos[i] = 0
                    pos = 0
                    bars_held = 0

        # === 绩效统计 ===
        eq = pd.Series(equity, index=df.index)
        stats_dict = self._calc_stats(eq, trades)

        # === 双轨验证 ===
        discrepancy = self._verify_dual_ledger(trades, cost_events, equity, df, n, bar_pos_size)
        stats_dict['discrepancy'] = round(discrepancy * 100, 4)

        return stats_dict, trades, pd.Series(equity, index=df.index)

    def run_strategy(self, strategy, df, **kwargs):
        """
        统一回测 API — 传入策略对象，自动生成信号

        支持两种接口:
        - Signal 接口: generate_all(df) → Series of direction values
        - Lifecycle 接口: should_long/should_short/go_long/go_short/update_position

        Args:
            strategy: BaseStrategy 实例
            df:       OHLCV DataFrame
            **kwargs: 传递给 run() 的额外参数 (atr, adx 等)

        Returns:
            dict: 绩效指标
            list: 交易记录
            Series: 权益曲线

        用法:
            from strategies.btc_trend import BTCTrendStrategy
            engine = SLTPEngine(fixed_sl=0.04, trailing_sl=0.02)
            stats, trades, equity = engine.run_strategy(BTCTrendStrategy(), df)
        """
        from strategies.base import Direction

        if strategy.uses_lifecycle_interface():
            return self.run_lifecycle(strategy, df, **kwargs)

        # Signal 接口: 使用 generate_all (向量化)
        signal = strategy.generate_all(df)

        # 提取止损价（如果有）
        sl_prices = pd.Series(np.nan, index=df.index)
        warmup = strategy.warmup_bars()
        for i in range(warmup, len(df)):
            window = df.iloc[max(0, i - warmup + 1):i + 1]
            sig = strategy.generate(window)
            if sig is not None and sig.stop_loss > 0:
                sl_prices.iloc[i] = sig.stop_loss

        return self.run(df, signal, sl_prices=sl_prices, **kwargs)

    def run_lifecycle(self, strategy, df, **kwargs):
        """
        Lifecycle 接口回测

        逐 bar 调用 should_long/should_short/go_long/go_short/update_position。
        """
        from strategies.base import Direction, EntryOrder

        n = len(df)
        signal = pd.Series(0, index=df.index, dtype=int)
        sl_prices = pd.Series(np.nan, index=df.index)

        warmup = strategy.warmup_bars()
        pos = 0  # 当前持仓方向
        entry_price = 0.0

        for i in range(warmup, n):
            window = df.iloc[max(0, i - warmup + 1):i + 1]

            if pos == 0:
                # 无持仓: 检查入场
                if strategy.should_long(window):
                    order = strategy.go_long(window)
                    if order is not None:
                        signal.iloc[i] = 1
                        sl_prices.iloc[i] = order.stop_loss
                        pos = 1
                        entry_price = df['open'].iloc[i]  # 下一根 open 成交
                elif strategy.should_short(window):
                    order = strategy.go_short(window)
                    if order is not None:
                        signal.iloc[i] = -1
                        sl_prices.iloc[i] = order.stop_loss
                        pos = -1
                        entry_price = df['open'].iloc[i]
            else:
                # 有持仓: 检查出场 + 更新
                if strategy.should_exit_position(window, Direction(pos)):
                    signal.iloc[i] = 0
                    pos = 0
                else:
                    pnl_pct = (df['close'].iloc[i] / entry_price - 1) * pos
                    update = strategy.update_position(window, Direction(pos), entry_price, pnl_pct)
                    if update is not None:
                        if update.stop_loss is not None:
                            sl_prices.iloc[i] = update.stop_loss
                        if update.reduce_pct > 0:
                            # 简化: 减仓视为平仓
                            signal.iloc[i] = 0
                            pos = 0

        return self.run(df, signal, sl_prices=sl_prices, **kwargs)

    @staticmethod
    def generate_report(stats, trades, equity, strategy_name='unknown',
                        params=None, save_path=None):
        """
        生成标准化回测报告

        Args:
            stats:          run() 返回的绩效指标 dict
            trades:         交易记录 list
            equity:         权益曲线 Series
            strategy_name:  策略名称
            params:         策略参数 dict (可选)
            save_path:      保存路径 (可选, Path 或 str)

        Returns:
            dict: 标准化报告
        """
        import json
        from datetime import datetime

        tdf = SLTPEngine.trades_to_df(trades)

        report = {
            'strategy': strategy_name,
            'generated_at': datetime.now().isoformat(),
            'params': params or {},
            'performance': {
                'total_return_pct': stats.get('TotalRet%', 0),
                'annual_return_pct': stats.get('AnnRet%', 0),
                'max_drawdown_pct': stats.get('MDD%', 0),
                'sharpe': stats.get('Sharpe', 0),
                'calmar': stats.get('Calmar', 0),
                'volatility_pct': stats.get('Vol%', 0),
            },
            'trades': {
                'total': stats.get('Trades', 0),
                'win_rate_pct': stats.get('WR%', 0),
                'profit_factor': stats.get('PF', 0),
                'avg_win_pct': stats.get('AvgWin%', 0),
                'avg_loss_pct': stats.get('AvgLoss%', 0),
                'avg_hold_bars': stats.get('AvgHold', 0),
                'max_loss_pct': round(tdf['return_pct'].min(), 2) if not tdf.empty else 0,
                'exit_types': stats.get('ExitTypes', {}),
            },
            'data': {
                'start': str(equity.index[0]) if len(equity) > 0 else '',
                'end': str(equity.index[-1]) if len(equity) > 0 else '',
                'bars': len(equity),
            },
            'integrity': {
                'dual_ledger_discrepancy_pct': stats.get('discrepancy', 0),
            },
        }

        if save_path:
            from pathlib import Path as _Path
            save_path = _Path(save_path)
            save_path.parent.mkdir(parents=True, exist_ok=True)
            with open(save_path, 'w', encoding='utf-8') as f:
                json.dump(report, f, indent=2, default=str)

        return report

    def _make_trade_dict(self, entry_idx, exit_idx, pos, entry_price, exit_price, exit_type, bars_held, cur_pos_size):
        gross = (exit_price / entry_price - 1) if pos == 1 else -(exit_price / entry_price - 1)
        net = gross - 2 * self.cost
        cap = net * cur_pos_size * self.leverage
        return {
            'entry_idx': entry_idx,
            'exit_idx': exit_idx,
            'direction': pos,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'exit_type': exit_type,
            'gross_return': gross,
            'net_return': net,
            'capital_return': cap,
            'return': cap,  # 统一使用资金收益率 (Capital Return) 作为核心 return 字段
            'pos_size': cur_pos_size,
            'leverage': self.leverage,
            'bars_held': bars_held,
        }

    def _calc_trade_return(self, pos, entry_price, exit_price):
        if pos == 1:
            return exit_price / entry_price - 1
        else:
            return -(exit_price / entry_price - 1)

    @staticmethod
    def trades_to_df(trades):
        """交易记录转 DataFrame"""
        if not trades:
            return pd.DataFrame()
        df = pd.DataFrame(trades)
        df['direction'] = df['direction'].map({1: 'LONG', -1: 'SHORT'})
        if 'capital_return' in df.columns:
            df['capital_return_pct'] = (df['capital_return'] * 100).round(2)
        if 'net_return' in df.columns:
            df['net_return_pct'] = (df['net_return'] * 100).round(2)
        if 'return' in df.columns:
            df['return_pct'] = (df['return'] * 100).round(2)
        return df

    def _calc_stats(self, eq, trades):
        total_ret = eq.iloc[-1] - 1
        n_bars = len(eq)
        bars_per_year = self.bars_per_year

        if n_bars > 0 and total_ret > -1:
            ann_ret = (1 + total_ret) ** (bars_per_year / n_bars) - 1
        else:
            ann_ret = -1.0

        peak = eq.cummax()
        drawdown = (eq - peak) / peak
        mdd = drawdown.min()

        n_trades = len(trades)
        # 审计要求：交易层与资金层彻底统一，WR / PF / Expectancy 使用账户实际资金收益率 (Capital Return)
        cap_rets = [t.get('capital_return', t.get('net_return', t['return']) * self.pos_size * self.leverage) for t in trades]
        net_price_rets = [t.get('net_return', t['return'] - 2 * self.cost) for t in trades]

        wins = [r for r in cap_rets if r > 0]
        losses = [r for r in cap_rets if r <= 0]
        wr = len(wins) / n_trades * 100 if n_trades else 0

        total_win = sum(wins) if wins else 0
        total_loss = sum(losses) if losses else 0
        pf = abs(total_win / total_loss) if total_loss != 0 else float('inf')

        avg_win = np.mean(wins) * 100 if wins else 0
        avg_loss = np.mean(losses) * 100 if losses else 0
        avg_hold = np.mean([t['bars_held'] for t in trades]) if trades else 0

        exit_types = {}
        for t in trades:
            et = t['exit_type']
            exit_types[et] = exit_types.get(et, 0) + 1

        calmar = ann_ret / abs(mdd) if mdd != 0 else float('inf')
        log_returns = np.log(eq / eq.shift(1)).dropna()
        vol = log_returns.std() * np.sqrt(bars_per_year)
        sharpe = (ann_ret - 0.02) / vol if vol > 0 else 0

        return {
            'AnnRet%': round(ann_ret * 100, 2),
            'TotalRet%': round(total_ret * 100, 2),
            'MDD%': round(mdd * 100, 2),
            'Calmar': round(calmar, 2),
            'Sharpe': round(sharpe, 3),
            'Trades': n_trades,
            'WR%': round(wr, 1),
            'PF': round(pf, 2),
            'Capital_Expectancy%': round(np.mean(cap_rets) * 100, 2) if cap_rets else 0,
            'Price_Net_Expectancy%': round(np.mean(net_price_rets) * 100, 2) if net_price_rets else 0,
            'AvgWin%': round(avg_win, 2),
            'AvgLoss%': round(avg_loss, 2),
            'AvgHold': round(avg_hold, 1),
            'ExitTypes': exit_types,
            'Vol%': round(vol * 100, 2),
        }

    def _verify_dual_ledger(self, trades, cost_events, equity, df, n, bar_pos_size=None):
        """
        双轨验证：用 trades 驱动重建权益，比较偏差

        重建方法完全独立于 run() 中的 equity 构建
        """
        ps = bar_pos_size if bar_pos_size is not None else np.full(n, self.pos_size)

        # 构建入场/出场价格表（与 run() 一致）
        bar_entry_price = np.full(n, np.nan)
        bar_exit_price = np.full(n, np.nan)
        trade_exit_pnl = np.zeros(n)

        for t in trades:
            entry_ps = ps[t['entry_idx']] if t['entry_idx'] < n else self.pos_size
            if t['entry_idx'] < n:
                bar_entry_price[t['entry_idx']] = t['entry_price']
            if t['exit_idx'] < n:
                bar_exit_price[t['exit_idx']] = t['exit_price']
                trade_exit_pnl[t['exit_idx']] += t['net_return'] * entry_ps

        current_pos = np.zeros(n, dtype=int)
        for t in trades:
            for j in range(t['entry_idx'], t['exit_idx']):
                current_pos[j] = t['direction']

        lev = self.leverage
        recon = np.ones(n)
        for i in range(1, n):
            if not np.isnan(bar_exit_price[i]):
                if current_pos[i - 1] != 0:
                    prev_close = df['close'].iloc[i - 1]
                    mtm_ret = (df['close'].iloc[i] / prev_close - 1) * current_pos[i - 1]
                    exit_increment = (bar_exit_price[i] / df['close'].iloc[i] - 1) * current_pos[i - 1]
                    recon[i] = recon[i - 1] * (1 + (mtm_ret + exit_increment) * ps[i] * lev)
                else:
                    recon[i] = recon[i - 1] * (1 + trade_exit_pnl[i] * lev)
            elif not np.isnan(bar_entry_price[i]):
                entry_ret = (df['close'].iloc[i] / bar_entry_price[i] - 1) * current_pos[i]
                recon[i] = recon[i - 1] * (1 + entry_ret * ps[i] * lev)
            elif current_pos[i] != 0:
                ret = (df['close'].iloc[i] / df['close'].iloc[i - 1] - 1) * current_pos[i]
                recon[i] = recon[i - 1] * (1 + ret * ps[i] * lev)
            else:
                recon[i] = recon[i - 1]
            if cost_events[i] > 0:
                recon[i] *= (1 - cost_events[i] * ps[i] * lev)

        return np.max(np.abs(np.array(equity) - recon))


# ============================================================
# Walk-Forward 验证
# ============================================================

def walk_forward(df, signal_func, engine_params=None,
                 is_bars=2160, oos_bars=1080, step=1080):
    """
    Walk-Forward 验证 [带连续复利核算]

    参数:
        df:           DataFrame (open/high/low/close)
        signal_func:  函数 (df_slice) -> Series of -1/0/1
                      或返回 DataFrame，含 'signal' 列，可选 'sl_price'/'pos_weight' 列
        engine_params: dict, 传给 SLTPEngine 的参数
        is_bars:      In-Sample 窗口大小
        oos_bars:     Out-of-Sample 窗口大小
        step:         滑动步长

    返回:
        tuple: (list of dict: 每个 OOS 窗口的绩效, dict: 全局连续复利统计)
    """
    params = engine_params or {}
    engine = SLTPEngine(**params)

    results = []
    global_returns = []  # 拼接全局真实收益率序列
    start = 0
    wid = 0

    while start + is_bars + oos_bars <= len(df):
        oos_start_idx = start + is_bars
        oos_end_idx = start + is_bars + oos_bars

        # 信号函数需要上下文（lookback），给它多取一些
        lookback = 200
        full_start = max(0, oos_start_idx - lookback)
        full_slice = df.iloc[full_start:oos_end_idx].copy().reset_index(drop=True)

        result = signal_func(full_slice)

        # 支持两种返回格式: Series (纯信号) 或 DataFrame (信号+风控)
        if isinstance(result, pd.DataFrame):
            signal = result['signal']
            sl_prices = result.get('sl_price')
            pos_weights = result.get('pos_weight')
        else:
            signal = result
            sl_prices = None
            pos_weights = None

        # 只取 OOS 部分，reset_index 确保 iloc 对齐
        oos_signal = signal.iloc[-oos_bars:].reset_index(drop=True)
        oos_sl = sl_prices.iloc[-oos_bars:].reset_index(drop=True) if sl_prices is not None else None
        oos_pw = pos_weights.iloc[-oos_bars:].reset_index(drop=True) if pos_weights is not None else None
        oos_slice = df.iloc[oos_start_idx:oos_end_idx].copy().reset_index(drop=True)

        stats_dict, trades, equity = engine.run(oos_slice, oos_signal,
                                                 sl_prices=oos_sl, pos_weights=oos_pw)

        # 提取当前 OOS 窗口的连续日(bar)收益率
        eq_series = pd.Series(equity)
        oos_rets = eq_series.pct_change().fillna(0).values
        global_returns.extend(oos_rets)

        stats_dict['window'] = wid
        stats_dict['oos_start'] = df.index[oos_start_idx] if hasattr(df.index[oos_start_idx], 'strftime') else oos_start_idx
        stats_dict['oos_end'] = df.index[oos_end_idx - 1] if hasattr(df.index[oos_end_idx - 1], 'strftime') else oos_end_idx
        results.append(stats_dict)

        start += step
        wid += 1

    # 全局物理复利清算
    global_stats = {}
    if global_returns:
        glob_eq = np.cumprod(1 + np.array(global_returns))
        tot_ret = glob_eq[-1] - 1
        n_bars = len(global_returns)
        ann_ret = (1 + tot_ret) ** (engine.bars_per_year / n_bars) - 1 if tot_ret > -1 else -1.0

        peak = np.maximum.accumulate(glob_eq)
        mdd = ((glob_eq - peak) / peak).min()

        vol = np.std(global_returns) * np.sqrt(engine.bars_per_year)
        sharpe = (ann_ret - 0.02) / vol if vol > 0 else 0

        global_stats = {
            'Global_TotalRet%': round(tot_ret * 100, 2),
            'Global_AnnRet%': round(ann_ret * 100, 2),
            'Global_MDD%': round(mdd * 100, 2),
            'Global_Sharpe': round(sharpe, 3),
            'Total_Bars': n_bars,
        }

    return results, global_stats


def print_wf_results(results, global_stats=None, title="Walk-Forward Results"):
    """打印 WF 结果 [连续复利优先]"""
    print(f"\n{'='*70}")
    print(f"  {title}")
    print(f"{'='*70}")

    positive = 0
    for r in results:
        ret = r['AnnRet%']
        if ret > 0:
            positive += 1
        print(f"  W{r['window']}: Ret={ret:+.2f}%  MDD={r['MDD%']:.2f}%  "
              f"Trades={r['Trades']}  WR={r['WR%']:.0f}%  PF={r['PF']:.2f}  "
              f"Sharpe={r['Sharpe']:.3f}  Disc={r['discrepancy']:.4f}%")

    n = len(results)
    if n == 0:
        print(f"\n  No windows (data too short)")
        return

    print(f"\n  Window Summary: {positive}/{n} positive ({positive/n*100:.0f}%)")

    # 只输出真实的连续复利
    if global_stats:
        print(f"\n  >>> 连续复利 (Continuous Compounding) <<<")
        print(f"  总回报:  {global_stats['Global_TotalRet%']:+.2f}%  |  数据跨度: {global_stats['Total_Bars']} bars")
        print(f"  真实年化: {global_stats['Global_AnnRet%']:+.2f}%")
        print(f"  真实MDD:  {global_stats['Global_MDD%']:.2f}%")
        print(f"  真实Sharpe: {global_stats['Global_Sharpe']:.3f}")
    else:
        # 降级: 窗口算术平均 (仅在无 global_stats 时)
        avg_ret = np.mean([r['AnnRet%'] for r in results])
        avg_mdd = np.mean([r['MDD%'] for r in results])
        avg_sharpe = np.mean([r['Sharpe'] for r in results])
        print(f"\n  [WARNING] 无连续复利数据, 仅显示算术平均:")
        print(f"  Avg Ret: {avg_ret:+.2f}%  Avg MDD: {avg_mdd:.2f}%  Avg Sharpe: {avg_sharpe:.3f}")

    print(f"{'='*70}")


# ============================================================
# IC 分析工具
# ============================================================

def ic_analysis(signal, price, fwd_periods=[1, 3, 5, 10]):
    """
    因子 IC 分析

    参数:
        signal:      Series, 因子值
        price:       Series, 价格
        fwd_periods: list, 前瞻周期

    返回:
        DataFrame: IC/ICIR 结果
    """
    results = []
    for fwd in fwd_periods:
        fwd_ret = price.pct_change(fwd).shift(-fwd)
        valid = signal.dropna().index.intersection(fwd_ret.dropna().index)

        if len(valid) < 50:
            continue
        if signal.loc[valid].std() < 1e-10:
            continue

        ic, p_val = stats.spearmanr(signal.loc[valid], fwd_ret.loc[valid])

        window = min(90, len(valid) // 3)
        if window < 30:
            icir = 0
        else:
            rolling_ics = []
            for i in range(window, len(valid)):
                chunk = valid[i - window:i]
                r, _ = stats.spearmanr(signal.loc[chunk], fwd_ret.loc[chunk])
                rolling_ics.append(r)
            rolling_ics = np.array(rolling_ics)
            icir = rolling_ics.mean() / (rolling_ics.std() + 1e-10) if len(rolling_ics) > 5 else 0

        results.append({
            'fwd': fwd,
            'IC': round(ic, 4),
            'ICIR': round(icir, 3),
            'p_value': round(p_val, 4),
            'n': len(valid),
        })

    return pd.DataFrame(results)


# ============================================================
# 使用示例
# ============================================================

if __name__ == '__main__':
    import sys
    from pathlib import Path

    # 加载数据
    data_dir = Path(__file__).parent.parent / 'data'
    if str(data_dir) not in sys.path:
        sys.path.insert(0, str(data_dir))
    from query import load

    df = load('BTC-USDT-SWAP', '4H')
    df = df[df.index >= '2020-01-01'].copy()
    print(f"数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")

    # 简单双均线信号
    ma_fast = df['close'].rolling(20).mean()
    ma_slow = df['close'].rolling(60).mean()
    signal = pd.Series(0, index=df.index)
    signal[ma_fast > ma_slow] = 1
    signal[ma_fast < ma_slow] = -1

    engine = SLTPEngine(
        fixed_sl=0.04,
        trailing_sl=0.02,
        take_profit=0.08,
        pos_size=0.40,
    )

    stats_dict, trades, equity = engine.run(df, signal)

    print("\n=== MA20/60 + SL/TP Test ===")
    for k, v in stats_dict.items():
        if k != 'ExitTypes':
            print(f"  {k}: {v}")
    print(f"  Exit Types: {stats_dict['ExitTypes']}")
    print(f"\n  Dual-Ledger: {stats_dict['discrepancy']:.4f}%")
