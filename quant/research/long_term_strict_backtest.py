# -*- coding: utf-8 -*-
"""
100% 物理同源长周期美股全真回测 (2024 - 2026 全历史)
=============================================================================
使用美股 100 标的日线数据库 (us_market_100_universe.db)，严格调用真实 SectorRadar + StockRanker
"""

import os
import sys
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, date

QUANT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, QUANT_ROOT)

from selection.taxonomy import UniverseTaxonomy
from selection.sector_radar import SectorRadar
from selection.stock_ranker import StockRanker
from selection.position_sizer import PositionSizer
from trading.execution_filter import AntiTrapExecutionFilter

US_DB = os.path.join(QUANT_ROOT, '..', 'data', 'us_market_100_universe.db')

def run_long_term_strict_backtest():
    print("=" * 90)
    print("【100% 物理同源长周期全真回测启动 (2024-2026)】")
    print(f"数据源: {US_DB}")
    print("=" * 90)

    con = sqlite3.connect(US_DB)
    df_all = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    con.close()

    df_all['date'] = pd.to_datetime(df_all['date'])
    all_dates = sorted(df_all['date'].unique())
    # 回测区间: 2024-01-01 至今
    test_dates = [d for d in all_dates if d >= pd.Timestamp('2024-01-01')]
    print(f"长周期回测交易日数: {len(test_dates)} 天 (从 {test_dates[0].strftime('%Y-%m-%d')} 到 {test_dates[-1].strftime('%Y-%m-%d')})")

    taxonomy = UniverseTaxonomy()
    radar = SectorRadar(taxonomy=taxonomy, db_path=US_DB)
    execution_filter = AntiTrapExecutionFilter()

    # 预先按 ticker 分组提高查询速度
    by_ticker = {t: df.sort_values('date').set_index('date') for t, df in df_all.groupby('ticker')}

    # QQQ 大盘数据
    df_qqq = by_ticker.get('QQQ')
    df_qqq['ema20'] = df_qqq['close'].ewm(span=20).mean()

    INITIAL_CAPITAL = 10000.0
    cash = INITIAL_CAPITAL
    active_positions = {}
    trade_history = []
    daily_nav = []

    TRAILING_SL = 0.035
    HARD_SL = 0.050
    HOLD_DAYS = 5
    FEE_RATE = 0.0007
    SLIPPAGE = 0.0003
    STOP_SLIPPAGE = SLIPPAGE * 3.0
    ladder = [0.40, 0.30, 0.20, 0.05, 0.05]

    for cur_ts in test_dates:
        cur_date_str = cur_ts.strftime('%Y-%m-%d')

        # A. 每日开盘前处理已持仓标的出场
        to_remove = []
        for sym, pos in list(active_positions.items()):
            if sym not in by_ticker or cur_ts not in by_ticker[sym].index:
                continue
            bar = by_ticker[sym].loc[cur_ts]
            b_open = bar['open']
            b_high = bar['high']
            b_low = bar['low']
            b_close = bar['close']

            if b_high > pos['highest']:
                pos['highest'] = b_high

            # 1. 移动止损
            stop_price = pos['highest'] * (1.0 - TRAILING_SL)
            if b_low <= stop_price:
                exit_price = max(stop_price, b_low) * (1.0 - STOP_SLIPPAGE)
                pnl = (exit_price / pos['entry_price'] - 1.0) - (FEE_RATE * 2)
                pnl_usd = pos['budget'] * pnl
                cash += pos['budget'] + pnl_usd
                trade_history.append({
                    'symbol': sym,
                    'entry_date': pos['entry_date'],
                    'exit_date': cur_date_str,
                    'pnl_pct': pnl * 100,
                    'pnl_usd': pnl_usd,
                    'reason': 'TRAILING_SL_3.5%',
                    'hold_days': pos['days_held']
                })
                to_remove.append(sym)
                continue

            # 2. 硬止损
            hard_price = pos['entry_price'] * (1.0 - HARD_SL)
            if b_low <= hard_price:
                exit_price = max(hard_price, b_low) * (1.0 - STOP_SLIPPAGE)
                pnl = (exit_price / pos['entry_price'] - 1.0) - (FEE_RATE * 2)
                pnl_usd = pos['budget'] * pnl
                cash += pos['budget'] + pnl_usd
                trade_history.append({
                    'symbol': sym,
                    'entry_date': pos['entry_date'],
                    'exit_date': cur_date_str,
                    'pnl_pct': pnl * 100,
                    'pnl_usd': pnl_usd,
                    'reason': 'HARD_SL_5.0%',
                    'hold_days': pos['days_held']
                })
                to_remove.append(sym)
                continue

            # 3. 5D 到期平仓
            if pos['days_held'] >= HOLD_DAYS:
                exit_price = b_close * (1.0 - SLIPPAGE)
                pnl = (exit_price / pos['entry_price'] - 1.0) - (FEE_RATE * 2)
                pnl_usd = pos['budget'] * pnl
                cash += pos['budget'] + pnl_usd
                trade_history.append({
                    'symbol': sym,
                    'entry_date': pos['entry_date'],
                    'exit_date': cur_date_str,
                    'pnl_pct': pnl * 100,
                    'pnl_usd': pnl_usd,
                    'reason': '5D_EXPIRE',
                    'hold_days': pos['days_held']
                })
                to_remove.append(sym)
                continue

        for s in to_remove:
            del active_positions[s]

        # B. 宏观门禁
        if cur_ts in df_qqq.index:
            qqq_row = df_qqq.loc[cur_ts]
            if qqq_row['close'] < qqq_row['ema20']:
                # 大盘走弱，空仓
                for pos in active_positions.values():
                    pos['days_held'] += 1
                pos_val = sum(pos['budget'] for pos in active_positions.values())
                daily_nav.append({'date': cur_date_str, 'nav': cash + pos_val, 'active': len(active_positions)})
                continue

        # C. 行业雷达
        sec_ranks = radar.evaluate_at_date(cur_ts)
        if sec_ranks:
            allowed_syms = []
            for sr in sec_ranks[:2]:  # Top 2 行业
                members = taxonomy.get_sector_members(sr['sector_id'])
                allowed_syms.extend(members)

            # 个股打分
            candidates = []
            for sym in allowed_syms:
                if sym not in by_ticker or cur_ts not in by_ticker[sym].index:
                    continue
                df_s = by_ticker[sym].loc[:cur_ts]
                if len(df_s) < 25:
                    continue

                curr_bar = df_s.iloc[-1]
                prev_bar = df_s.iloc[-2]

                gap_pct = (curr_bar['open'] / prev_bar['close'] - 1.0) * 100
                vol_surge = curr_bar['volume'] / (df_s['volume'].iloc[-21:-1].mean() + 1e-6)
                ema20 = df_s['close'].ewm(span=20).mean().iloc[-1]
                trend_dist = (curr_bar['close'] / ema20 - 1.0) * 100
                atr_pct = ((df_s['high'] - df_s['low']) / df_s['close']).iloc[-15:].mean() * 100

                p_info = {
                    'gap_pct': gap_pct,
                    'vol_surge': vol_surge,
                    'trend_dist_pct': trend_dist,
                    'atr_pct': atr_pct,
                    'is_above_ema20': curr_bar['close'] > ema20,
                    'cur_price': curr_bar['open'],
                    'prev_close': prev_bar['close']
                }

                score = StockRanker.score_candidate(p_info)
                if score > 0:
                    candidates.append({
                        'symbol': sym,
                        'score': score,
                        'open': curr_bar['open'],
                        'prev_close': prev_bar['close']
                    })

            candidates.sort(key=lambda x: x['score'], reverse=True)
            picks = candidates[:5]

            # D. 开仓
            pos_val = sum(pos['budget'] for pos in active_positions.values())
            curr_nav = cash + pos_val
            avail_slots = 5 - len(active_positions)

            if avail_slots > 0 and picks:
                new_cands = [p for p in picks if p['symbol'] not in active_positions]
                start_tier = len(active_positions)
                for idx, cand in enumerate(new_cands[:avail_slots]):
                    sym = cand['symbol']
                    open_p = cand['open']
                    prev_c = cand['prev_close']

                    gate_status, _ = execution_filter.evaluate_initial_gap(open_price=open_p, prev_close_price=prev_c, symbol=sym)
                    if gate_status == 'CANCEL_OVERHEAT':
                        continue

                    tier_idx = start_tier + idx
                    target_w = ladder[tier_idx] if tier_idx < len(ladder) else 0.05
                    budget = curr_nav * target_w

                    if cash < budget * 0.5 or budget < 100:
                        continue

                    actual_budget = min(budget, cash * 0.95)
                    entry_p = open_p * (1.0 + SLIPPAGE)

                    active_positions[sym] = {
                        'entry_date': cur_date_str,
                        'entry_price': entry_p,
                        'highest': entry_p,
                        'budget': actual_budget,
                        'shares': actual_budget / entry_p,
                        'days_held': 1
                    }
                    cash -= actual_budget

        for pos in active_positions.values():
            pos['days_held'] += 1

        pos_val = sum(pos['budget'] for pos in active_positions.values())
        daily_nav.append({'date': cur_date_str, 'nav': cash + pos_val, 'active': len(active_positions)})

    df_nav = pd.DataFrame(daily_nav).set_index('date')
    df_nav['peak'] = df_nav['nav'].cummax()
    df_nav['drawdown'] = (df_nav['nav'] - df_nav['peak']) / df_nav['peak']

    total_return = (df_nav['nav'].iloc[-1] / INITIAL_CAPITAL - 1.0) * 100
    max_dd = df_nav['drawdown'].min() * 100
    df_nav['daily_ret'] = df_nav['nav'].pct_change().fillna(0)
    sharpe = (df_nav['daily_ret'].mean() / (df_nav['daily_ret'].std() + 1e-6)) * np.sqrt(252)

    df_trades = pd.DataFrame(trade_history)
    win_trades = df_trades[df_trades['pnl_pct'] > 0] if not df_trades.empty else pd.DataFrame()
    win_rate = len(win_trades) / len(df_trades) * 100 if len(df_trades) > 0 else 0.0
    loss_trades = df_trades[df_trades['pnl_pct'] <= 0] if not df_trades.empty else pd.DataFrame()
    total_win = win_trades['pnl_usd'].sum() if not win_trades.empty else 0.0
    total_loss = abs(loss_trades['pnl_usd'].sum()) if not loss_trades.empty else 1.0
    profit_factor = total_win / total_loss if total_loss > 0 else 0.0

    print("\n" + "=" * 90)
    print("【2024-2026 长周期严谨同源真实回测结果】")
    print("=" * 90)
    print(f"初始资金          : ${INITIAL_CAPITAL:,.2f}")
    print(f"最终资金          : ${df_nav['nav'].iloc[-1]:,.2f}")
    print(f"累计收益率 (Return): {total_return:+.2f}%")
    print(f"年化夏普 (Sharpe) : {sharpe:.2f}")
    print(f"最大回撤 (Max DD) : {max_dd:.2f}%")
    print(f"总交易笔数        : {len(df_trades)} 笔")
    print(f"胜率 (Win Rate)   : {win_rate:.2f}%")
    print(f"盈亏比 (PF)       : {profit_factor:.2f}")
    print(f"平均每笔收益      : {df_trades['pnl_pct'].mean():+.2f}%")
    print(f"平均持仓天数      : {df_trades['hold_days'].mean():.1f} 天")
    print("\n出场原因分布:")
    print(df_trades['reason'].value_counts())
    print("=" * 90)

if __name__ == '__main__':
    run_long_term_strict_backtest()
