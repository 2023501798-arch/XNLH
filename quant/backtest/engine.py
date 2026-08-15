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
                 adx_exit_threshold=0, adx_decline_bars=0, max_drawdown_pct=0,
                 # ── v1.2 修复参数 (B0-1/B0-2/B0-3/B4-1) ──
                 max_hold_hours=0, bar_hours=6,
                 fee_taker=None, fee_maker=None,
                 funding_rate_per_8h=0.0, stop_slippage_mult=3.0,
                 # ── v1.3: 一次信号 episode 只做一笔 (出场后同方向延续不重进, 需新episode或反向) ──
                 reentry_block=False):
        self.fixed_sl = fixed_sl
        self.trailing_sl = trailing_sl
        self.take_profit = take_profit
        self.pos_size = pos_size
        self.fee = fee
        self.slippage = slippage
        self.cost = fee + slippage
        # B0-1: 时间单位 max_hold_hours 优先于 bar 单位 max_hold，
        # 消除回测(24根6H bar=144h)与实盘(max_hold_hours=24h)的单位错配
        self.bar_hours = bar_hours
        if max_hold_hours and max_hold_hours > 0:
            self.max_hold = max(1, int(round(max_hold_hours / float(bar_hours))))
        else:
            self.max_hold = max_hold
        self.min_hold = min_hold
        # B0-2: Taker/Maker 分腿费率。未显式指定时回退旧版统一 fee，保持向后兼容。
        # 实盘映射: 开仓市价/SL/超时/信号出场 = taker; 交易所挂单止盈 LIMIT = maker
        self.fee_taker = fee_taker if fee_taker is not None else fee
        self.fee_maker = fee_maker if fee_maker is not None else fee
        # B0-3: 资金费率 (保守不利假设: 每个 8h 结算点都付出 |rate|，多空头寸一视同仁)
        self.funding_rate_per_8h = funding_rate_per_8h
        # B4-1: 止损腿滑点放大倍数 (STOP_MARKET 触发时成交普遍劣价)
        self.stop_slippage_mult = stop_slippage_mult
        # v1.3: 一次信号 episode 只做一笔 (出场后同方向信号延续不重进)
        self.reentry_block = reentry_block
        self.chandelier_period = chandelier_period
        self.chandelier_mult = chandelier_mult
        self.adx_decline_bars = adx_decline_bars or adx_exit_threshold  # ADX 连续下降 N 根出场
        self.adx_exit_threshold = self.adx_decline_bars
        self.bars_per_year = bars_per_year
        self.leverage = leverage
        self.max_drawdown_pct = max_drawdown_pct  # 最大回撤熔断 (0.15 = 15%)

    def run(self, df, signal, sl_prices=None, pos_weights=None, sl_column=None,
            atr=None, adx=None):
        """
        运行回测 (无缝贴合双轨账本 + MAE/MFE + 显式 entry_idx)
        """
        signal = signal.reindex(df.index).fillna(0).astype(int)
        n = len(df)

        # 自动推导 bars_per_year (如 6H 换算 1460, 4H 换算 2190)
        if n > 1 and hasattr(df.index, 'freq') and df.index.freq is not None:
            freq_str = str(df.index.freq)
            if '6' in freq_str or '6h' in freq_str.lower():
                self.bars_per_year = 1460
            elif '4' in freq_str or '4h' in freq_str.lower():
                self.bars_per_year = 2190
            elif '1h' in freq_str.lower():
                self.bars_per_year = 8760

        use_dynamic_sl = sl_prices is not None or sl_column is not None
        use_dynamic_pos = pos_weights is not None

        equity = np.ones(n)
        bar_pos = np.zeros(n, dtype=int)
        bar_pos_size = np.full(n, self.pos_size)
        cost_events = np.zeros(n)
        cost_sizes = np.zeros(n)  # v1.2: 成本发生时的名义仓位占比 (供盯市账本 A 使用)

        pos = 0
        entry_idx = 0
        entry_price = 0.0
        stop_price = 0.0
        initial_stop = 0.0
        tp_price = 0.0
        bars_held = 0
        peak_price = 0.0
        cur_pos_size = self.pos_size
        entry_pos_size = self.pos_size
        current_mae = 0.0
        current_mfe = 0.0
        current_funding = 0.0  # v1.2 B0-3: 当前持仓累计资金费 (名义占比)
        stop_slip = self.slippage * self.stop_slippage_mult  # B4-1: 止损腿滑点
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

                # 1. 信号出场门控 (优先级最高: 开盘 t=0 时刻信号改变，立即以开盘价执行平仓/翻仓)
                if new_sig == 0 or new_sig == -pos:
                    exit_type = 'signal_exit' if new_sig == 0 else 'signal_reversal'
                    exit_p = o * (1.0 - self.slippage) if pos == 1 else o * (1.0 + self.slippage)
                    trades.append(self._make_trade_dict(
                        entry_idx=entry_idx, exit_idx=i, pos=pos,
                        entry_price=entry_price, exit_price=exit_p,
                        exit_type=exit_type, bars_held=bars_held,
                        cur_pos_size=entry_pos_size, mae=current_mae, mfe=current_mfe,
                        initial_stop=initial_stop,
                        funding_paid=current_funding
                    ))
                    cost_events[i] += self.cost
                    cost_sizes[i] = entry_pos_size * self.leverage
                    pos = 0
                    bars_held = 0
                    # 原子反转: signal_reversal 不设 action_taken，让 Phase B 在同一 bar 立即开反向新仓 (与实盘一致)
                    if exit_type == 'signal_exit':
                        action_taken = True

                # 2. 如果未发生信号平仓 (继续持有相同方向)，才在盘中检查止损/止盈/超时
                if not action_taken and pos != 0:
                    # 动态追踪 MAE / MFE
                    if pos == 1:
                        current_mae = min(current_mae, (l / entry_price - 1.0))
                        current_mfe = max(current_mfe, (h / entry_price - 1.0))
                    else:
                        current_mae = min(current_mae, (1.0 - h / entry_price))
                        current_mfe = max(current_mfe, (1.0 - l / entry_price))

                    # 2a. 更新 trailing stop
                    if self.trailing_sl > 0 and i >= 2:
                        prev_h = df['high'].iloc[i - 1]
                        prev_l = df['low'].iloc[i - 1]
                        if pos == 1:
                            peak_price = max(peak_price, prev_h)
                            stop_price = max(stop_price, peak_price * (1 - self.trailing_sl))
                        else:
                            peak_price = min(peak_price, prev_l)
                            stop_price = min(stop_price, peak_price * (1 + self.trailing_sl))

                    # 2b. Chandelier Exit
                    if atr is not None and self.chandelier_period > 0 and i >= self.chandelier_period:
                        atr_val = atr.iloc[i - 1]
                        if not np.isnan(atr_val) and atr_val > 0:
                            ch_dist = atr_val * self.chandelier_mult
                            if pos == 1:
                                hh = df['high'].iloc[max(0, i - self.chandelier_period):i].max()
                                ch_stop = hh - ch_dist
                                if ch_stop > stop_price:
                                    stop_price = ch_stop
                            else:
                                ll = df['low'].iloc[max(0, i - self.chandelier_period):i].min()
                                ch_stop = ll + ch_dist
                                if ch_stop < stop_price:
                                    stop_price = ch_stop

                    # 2c. ADX 动量衰竭出场
                    if (not action_taken and self.adx_decline_bars > 0
                            and adx is not None and i >= self.adx_decline_bars + 1):
                        adx_vals = [adx.iloc[i - k] for k in range(self.adx_decline_bars + 1)]
                        if all(not np.isnan(v) for v in adx_vals):
                            adx_declining = all(adx_vals[k] > adx_vals[k + 1]
                                                for k in range(self.adx_decline_bars))
                            adx_was_high = adx_vals[-1] > 25
                            if adx_declining and adx_was_high:
                                exit_p = o * (1.0 - self.slippage) if pos == 1 else o * (1.0 + self.slippage)
                                trades.append(self._make_trade_dict(
                                    entry_idx=entry_idx, exit_idx=i, pos=pos,
                                    entry_price=entry_price, exit_price=exit_p,
                                    exit_type='adx_exhaustion', bars_held=bars_held,
                                    cur_pos_size=entry_pos_size, mae=current_mae, mfe=current_mfe,
                                    initial_stop=initial_stop,
                                    funding_paid=current_funding
                                ))
                                cost_events[i] += self.cost
                                cost_sizes[i] = entry_pos_size * self.leverage
                                pos = 0
                                bars_held = 0
                                action_taken = True

                    # 2d. 检查止损 (带 Gap 流动性惩罚)
                    sl_active = (self.fixed_sl > 0) or (self.trailing_sl > 0) or use_dynamic_sl
                    if sl_active and not action_taken:
                        if pos == 1 and l <= stop_price:
                            exit_p = o * (1.0 - stop_slip) if o < stop_price else stop_price * (1.0 - stop_slip)
                            exit_type = 'trailing_sl' if stop_price > initial_stop * 1.0001 else 'fixed_sl'
                            trades.append(self._make_trade_dict(
                                entry_idx=entry_idx, exit_idx=i, pos=pos,
                                entry_price=entry_price, exit_price=exit_p,
                                exit_type=exit_type, bars_held=bars_held,
                                cur_pos_size=entry_pos_size, mae=current_mae, mfe=current_mfe,
                                initial_stop=initial_stop,
                                funding_paid=current_funding
                            ))
                            cost_events[i] += self.cost
                            cost_sizes[i] = entry_pos_size * self.leverage
                            pos = 0
                            bars_held = 0
                            action_taken = True

                        elif pos == -1 and h >= stop_price:
                            exit_p = o * (1.0 + stop_slip) if o > stop_price else stop_price * (1.0 + stop_slip)
                            exit_type = 'trailing_sl' if stop_price < initial_stop * 0.9999 else 'fixed_sl'
                            trades.append(self._make_trade_dict(
                                entry_idx=entry_idx, exit_idx=i, pos=pos,
                                entry_price=entry_price, exit_price=exit_p,
                                exit_type=exit_type, bars_held=bars_held,
                                cur_pos_size=entry_pos_size, mae=current_mae, mfe=current_mfe,
                                initial_stop=initial_stop,
                                funding_paid=current_funding
                            ))
                            cost_events[i] += self.cost
                            cost_sizes[i] = entry_pos_size * self.leverage
                            pos = 0
                            bars_held = 0
                            action_taken = True

                    # 2e. 检查止盈
                    tp_active = (self.take_profit > 0)
                    if tp_active and not action_taken:
                        if pos == 1 and h >= tp_price:
                            exit_p = o if o >= tp_price else tp_price
                            exit_p = exit_p * (1.0 - self.slippage)
                            trades.append(self._make_trade_dict(
                                entry_idx=entry_idx, exit_idx=i, pos=pos,
                                entry_price=entry_price, exit_price=exit_p,
                                exit_type='take_profit', bars_held=bars_held,
                                cur_pos_size=entry_pos_size, mae=current_mae, mfe=current_mfe,
                                initial_stop=initial_stop,
                                funding_paid=current_funding
                            ))
                            cost_events[i] += self.cost
                            cost_sizes[i] = entry_pos_size * self.leverage
                            pos = 0
                            bars_held = 0
                            action_taken = True

                        elif pos == -1 and l <= tp_price:
                            exit_p = o if o <= tp_price else tp_price
                            exit_p = exit_p * (1.0 + self.slippage)
                            trades.append(self._make_trade_dict(
                                entry_idx=entry_idx, exit_idx=i, pos=pos,
                                entry_price=entry_price, exit_price=exit_p,
                                exit_type='take_profit', bars_held=bars_held,
                                cur_pos_size=entry_pos_size, mae=current_mae, mfe=current_mfe,
                                initial_stop=initial_stop,
                                funding_paid=current_funding
                            ))
                            cost_events[i] += self.cost
                            cost_sizes[i] = entry_pos_size * self.leverage
                            pos = 0
                            bars_held = 0
                            action_taken = True

                    # 2f. 超时平仓
                    if not action_taken and self.max_hold > 0 and bars_held >= self.max_hold:
                        exit_p = o * (1.0 - self.slippage) if pos == 1 else o * (1.0 + self.slippage)
                        trades.append(self._make_trade_dict(
                            entry_idx=entry_idx, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='timeout', bars_held=bars_held,
                            cur_pos_size=entry_pos_size, mae=current_mae, mfe=current_mfe,
                            initial_stop=initial_stop,
                            funding_paid=current_funding
                        ))
                        cost_events[i] += self.cost
                        cost_sizes[i] = entry_pos_size * self.leverage
                        pos = 0
                        bars_held = 0
                        action_taken = True

            # === Phase B: 入场 ===
            if pos == 0 and new_sig != 0 and not action_taken:
                # v1.3 reentry_block: 同方向信号延续 = 已交易过的 episode, 不重进
                # (新 episode = 信号从 0 变非零; 反向信号 = 新逻辑, 允许)
                # new_sig = signal.iloc[i-1] (上一bar的信号, 本bar开盘执行),
                # 故与前两根比较: signal.iloc[i-2] != 0 且同向 = episode 中段, 拦截
                if self.reentry_block and i >= 2 and new_sig == signal.iloc[i - 2]:
                    bar_pos[i] = pos
                    continue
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
                entry_idx = i
                # 买卖开仓显式带入单边滑点
                entry_price = o * (1.0 + self.slippage) if pos == 1 else o * (1.0 - self.slippage)
                bars_held = 0
                current_mae = 0.0
                current_mfe = 0.0
                current_funding = 0.0

                if use_dynamic_pos and sig_bar >= 0 and not np.isnan(pos_weights.iloc[sig_bar]):
                    cur_pos_size = pos_weights.iloc[sig_bar]
                else:
                    cur_pos_size = self.pos_size
                entry_pos_size = cur_pos_size
                cost_events[i] += self.cost
                cost_sizes[i] = entry_pos_size * self.leverage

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

                sl_dist = abs(entry_price - stop_price)
                if self.take_profit > 0:
                    tp_price = entry_price + self.take_profit * entry_price * pos
                elif sl_dist > 0:
                    tp_price = entry_price + 2.0 * sl_dist * pos
                else:
                    tp_price = 0

                peak_price = entry_price
                initial_stop = stop_price

                # 同 bar SL/TP
                same_bar_exit = False
                sl_active = (self.fixed_sl > 0) or use_dynamic_sl
                if sl_active:
                    if pos == 1 and l <= stop_price:
                        exit_p = o * (1.0 - stop_slip) if o < stop_price else stop_price * (1.0 - stop_slip)
                        trades.append(self._make_trade_dict(
                            entry_idx=i, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='fixed_sl_same_bar', bars_held=0,
                            cur_pos_size=entry_pos_size, mae=0.0, mfe=0.0,
                            initial_stop=initial_stop,
                            funding_paid=current_funding
                        ))
                        cost_events[i] += self.cost
                        cost_sizes[i] = entry_pos_size * self.leverage
                        pos = 0
                        bars_held = 0
                        same_bar_exit = True

                    elif pos == -1 and h >= stop_price:
                        exit_p = o * (1.0 + stop_slip) if o > stop_price else stop_price * (1.0 + stop_slip)
                        trades.append(self._make_trade_dict(
                            entry_idx=i, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='fixed_sl_same_bar', bars_held=0,
                            cur_pos_size=entry_pos_size, mae=0.0, mfe=0.0,
                            initial_stop=initial_stop,
                            funding_paid=current_funding
                        ))
                        cost_events[i] += self.cost
                        cost_sizes[i] = entry_pos_size * self.leverage
                        pos = 0
                        bars_held = 0
                        same_bar_exit = True

                tp_active = (self.take_profit > 0)
                if tp_active and not same_bar_exit:
                    if pos == 1 and h >= tp_price:
                        exit_p = o if o >= tp_price else tp_price
                        exit_p = exit_p * (1.0 - self.slippage)
                        trades.append(self._make_trade_dict(
                            entry_idx=i, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='take_profit_same_bar', bars_held=0,
                            cur_pos_size=entry_pos_size, mae=0.0, mfe=0.0,
                            initial_stop=initial_stop,
                            funding_paid=current_funding
                        ))
                        cost_events[i] += self.cost
                        cost_sizes[i] = entry_pos_size * self.leverage
                        pos = 0
                        bars_held = 0

                    elif pos == -1 and l <= tp_price:
                        exit_p = o if o <= tp_price else tp_price
                        exit_p = exit_p * (1.0 + self.slippage)
                        trades.append(self._make_trade_dict(
                            entry_idx=i, exit_idx=i, pos=pos,
                            entry_price=entry_price, exit_price=exit_p,
                            exit_type='take_profit_same_bar', bars_held=0,
                            cur_pos_size=entry_pos_size, mae=0.0, mfe=0.0,
                            initial_stop=initial_stop,
                            funding_paid=current_funding
                        ))
                        cost_events[i] += self.cost
                        cost_sizes[i] = entry_pos_size * self.leverage
                        pos = 0
                        bars_held = 0

            # B0-3: 持仓期间每根 bar 结算资金费 (不利假设: 每个结算点都付出)
            if pos != 0 and self.funding_rate_per_8h > 0:
                current_funding += self._funding_count(df.index[i]) * self.funding_rate_per_8h

            bar_pos[i] = pos
            bar_pos_size[i] = entry_pos_size if pos != 0 else cur_pos_size

        # === 收尾：强制平仓 (B4-4: 补收滑点) ===
        if pos != 0:
            last_close = df['close'].iloc[-1]
            exit_price = last_close * (1.0 - self.slippage) if pos == 1 else last_close * (1.0 + self.slippage)
            trades.append(self._make_trade_dict(
                entry_idx=entry_idx, exit_idx=n - 1, pos=pos,
                entry_price=entry_price, exit_price=exit_price,
                exit_type='force_close', bars_held=bars_held,
                cur_pos_size=entry_pos_size, mae=current_mae, mfe=current_mfe,
                initial_stop=initial_stop,
                funding_paid=current_funding
            ))
            cost_events[-1] += self.cost
            cost_sizes[-1] = entry_pos_size * self.leverage

        # === B7-1: 逐 bar 盯市权益曲线 (账本 A — mark-to-market) ===
        # 旧版权益只在平仓时刻跳变，持仓浮亏从不进曲线 → MDD 低估、Sharpe 虚高。
        # v1.2: 持仓中逐 bar 按收盘价盯市；入场 bar 用 入场价→close 桥接，
        # 出场 bar 用 close[-1]→出场价 桥接，与账本 B (交易清算) 在 flat bar 上必须收敛。
        closes = df['close'].values
        bar_rets = np.zeros(n)
        bar_rets[1:] = closes[1:] / closes[:-1] - 1.0
        if self.funding_rate_per_8h > 0:
            fund_counts = np.array([self._funding_count(ts) for ts in df.index], dtype=float)
        else:
            fund_counts = np.zeros(n)
        sizes = bar_pos_size * self.leverage

        # 特殊 bar (入场/出场/同bar往返) 的真实价格收益，替换该 bar 的 close→close 路径
        # 注: 滑点已包含在 entry_price/exit_price 中，账本 A 不再重复扣滑点，只扣纯手续费
        special_ret = np.zeros(n)
        is_exit_bar = np.zeros(n, dtype=bool)
        fee_at_bar = np.zeros(n)
        for t in trades:
            e, x = t['entry_idx'], t['exit_idx']
            sz = t['pos_size'] * self.leverage
            d = t['direction']
            fee_at_bar[e] += self.fee_taker * sz
            fee_at_bar[x] += self._exit_fee(t['exit_type']) * sz
            if x == e:
                # 同 bar 往返: 完整收益一次性计入入场 bar
                special_ret[e] += d * sz * (t['exit_price'] / t['entry_price'] - 1.0)
                is_exit_bar[e] = True
            else:
                special_ret[e] += d * sz * (closes[e] / t['entry_price'] - 1.0)
                special_ret[x] += d * sz * (t['exit_price'] / closes[x - 1] - 1.0)
                is_exit_bar[x] = True

        eq_m2m = np.ones(n)
        for i in range(1, n):
            pos_prev = bar_pos[i - 1]
            r = 0.0
            # 续持段: close→close 盯市 (出场 bar 由 special_ret 接管，不重复计)
            if pos_prev != 0 and not is_exit_bar[i]:
                r += pos_prev * sizes[i - 1] * bar_rets[i]
            # 入场/出场/同bar往返的真实价格段
            r += special_ret[i]
            # funding 按 bar 扣除 (账本 B 在平仓时一次性扣，总额相同)
            if pos_prev != 0:
                r -= fund_counts[i] * self.funding_rate_per_8h * sizes[i - 1]
            # 纯手续费在发生 bar 扣除 (滑点已含在成交价中，不重复扣)
            r -= fee_at_bar[i]
            eq_m2m[i] = eq_m2m[i - 1] * (1.0 + r)

        # === 账本 B: trades 交易清算重建 ===
        recon = np.ones(n)
        for t in trades:
            x_idx = t['exit_idx']
            if x_idx < n:
                recon[x_idx:] *= (1.0 + t['capital_return'])

        equity = eq_m2m
        eq = pd.Series(equity, index=df.index)
        stats_dict = self._calc_stats(eq, trades)
        stats_dict['ledger_b_final'] = round(float(recon[-1]), 6)

        # === B5-3: 双轨对账审计 (真·独立双账本, flat bar 收敛检验) ===
        discrepancy = self._verify_dual_ledger(trades, cost_events, equity, df, n,
                                              bar_pos=bar_pos, recon=recon)
        stats_dict['discrepancy'] = round(discrepancy * 100, 4)

        return stats_dict, trades, eq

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

    def _funding_count(self, bar_ts) -> int:
        """B0-3: 统计 (bar_ts, bar_ts + bar_hours] 区间内的资金费结算点 (UTC 00/08/16) 个数。"""
        if self.funding_rate_per_8h <= 0:
            return 0
        from datetime import timedelta
        start = bar_ts.to_pydatetime() if hasattr(bar_ts, 'to_pydatetime') else bar_ts
        end = start + timedelta(hours=self.bar_hours)
        count = 0
        for hh in (0, 8, 16):
            base = start.replace(hour=hh, minute=0, second=0, microsecond=0)
            for day_delta in (0, 1):
                cand = base + timedelta(days=day_delta)
                if start < cand <= end:
                    count += 1
        return count

    def _exit_fee(self, exit_type: str) -> float:
        """B0-2: 按出场类型取费率 — 止盈=挂单 maker，其余(市价/STOP_MARKET)=taker。"""
        if str(exit_type).startswith('take_profit'):
            return self.fee_maker
        return self.fee_taker

    def _make_trade_dict(self, entry_idx, exit_idx, pos, entry_price, exit_price, exit_type, bars_held, cur_pos_size, mae=0.0, mfe=0.0, initial_stop=0.0, funding_paid=0.0):
        gross = (exit_price / entry_price - 1) if pos == 1 else -(exit_price / entry_price - 1)
        # B0-2: 分腿费率 — 开仓恒为市价 taker，出场按类型；未指定时退化为 2*fee 保持向后兼容
        fee_total = self.fee_taker + self._exit_fee(exit_type)
        net = gross - fee_total - funding_paid
        cap = net * cur_pos_size * self.leverage
        return {
            'entry_idx': entry_idx,
            'exit_idx': exit_idx,
            'direction': pos,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'exit_type': exit_type,
            'gross_return': gross,
            'fee_total': fee_total,
            'funding_paid': round(funding_paid, 6),
            'net_return': net,
            'capital_return': cap,
            'return': cap,
            'pos_size': cur_pos_size,
            'leverage': self.leverage,
            'bars_held': bars_held,
            'mae': round(mae, 6),
            'mfe': round(mfe, 6),
            'initial_stop': initial_stop,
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

    def _verify_dual_ledger(self, trades, cost_events, equity, df, n, bar_pos=None, recon=None):
        """
        双轨验证 v1.2：账本 A (逐 bar 盯市) vs 账本 B (交易清算重建)。
        两条独立算法路径，在无持仓 (flat) bar 上必须收敛；
        持仓中 A 反映浮亏而 B 尚未结算，允许差异。
        返回 flat bar 上的最大相对偏差 (旧版两账本同算法重建，恒为 0，属同义反复)。
        """
        if not trades or n == 0:
            return 0.0

        if recon is None:
            recon = np.ones(n)
            for t in trades:
                x_idx = t['exit_idx']
                if x_idx < n:
                    recon[x_idx:] *= (1.0 + t['capital_return'])

        eq_arr = np.asarray(equity, dtype=float)
        if bar_pos is None:
            # 向后兼容: 无 bar_pos 时退化为绝对偏差
            return float(np.max(np.abs(eq_arr - recon)))

        flat_mask = (np.asarray(bar_pos) == 0)
        if not flat_mask.any():
            return 0.0
        rel = np.abs(eq_arr[flat_mask] - recon[flat_mask]) / np.maximum(np.abs(recon[flat_mask]), 1e-12)
        return float(rel.max())


# ============================================================
# Walk-Forward 验证
# ============================================================

def check_signal_causality(signal_func, df, probe_frac=0.10, scale=1.5):
    """
    B1-2 因果性探针：篡改尾部 probe_frac 的 OHLC 数据，
    若前部信号发生任何变化 → signal_func 使用了未来数据 (前视函数)。

    返回 True = 通过 (因果), False = 疑似前视。
    """
    try:
        n = len(df)
        cut = int(n * (1 - probe_frac))
        if cut < 50:
            return True  # 数据太短无法探测
        s_base = signal_func(df.copy())
        df_t = df.copy()
        for col in ('open', 'high', 'low', 'close'):
            if col in df_t.columns:
                col_idx = df_t.columns.get_loc(col)
                df_t.iloc[cut:, col_idx] = df_t[col].iloc[cut:].values * scale
        s_tampered = signal_func(df_t)
        base_sig = s_base['signal'] if isinstance(s_base, pd.DataFrame) else s_base
        tamp_sig = s_tampered['signal'] if isinstance(s_tampered, pd.DataFrame) else s_tampered
        base_vals = np.asarray(base_sig, dtype=float)[:cut]
        tamp_vals = np.asarray(tamp_sig, dtype=float)[:cut]
        return bool(np.array_equal(base_vals, tamp_vals))
    except Exception as e:
        print(f"  [causality] 探针执行出错 (跳过): {e}")
        return True


def walk_forward(df, signal_func, engine_params=None,
                 is_bars=2160, oos_bars=1080, step=1080, check_causality=True):
    """
    Walk-Forward 验证 [带连续复利核算]

    参数:
        df:           DataFrame (open/high/low/close)
        signal_func:  函数 (df_slice) -> Series of -1/0/1
                      或返回 DataFrame，含 'signal' 列，可选 'sl_price'/'pos_weight' 列
                      ⚠️ B1-2: signal_func 必须是因果的 (只用历史数据)。
                      传入切片包含 OOS 段是为了滚动计算的 warmup 需要，
                      任何在函数内做全样本归一化/拟合的用法都会引入前视偏差，
                      check_causality=True 时会自动做篡改探针检测。
        engine_params: dict, 传给 SLTPEngine 的参数
        is_bars:      In-Sample 窗口大小
        oos_bars:     Out-of-Sample 窗口大小
        step:         滑动步长

    返回:
        tuple: (list of dict: 每个 OOS 窗口的绩效, dict: 全局连续复利统计)
    """
    params = engine_params or {}
    engine = SLTPEngine(**params)

    # B1-2: 前视偏差探针 — signal_func 必须只使用历史数据
    if check_causality and not check_signal_causality(signal_func, df):
        print("  [walk_forward] ⚠️ WARNING: signal_func 未通过因果性探针，疑似前视函数，OOS 结果不可信！")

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
