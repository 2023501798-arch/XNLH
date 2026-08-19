# -*- coding: utf-8 -*-
"""
选股模块消融与基准大决战 (Selection Ablation & Baseline Showdown - Fast Pre-Cached)
==================================================================================
严格冻结执行层 (1H Dual-Mode, 2x 杠杆, 0.05% 手续费, 0.02% 滑点, 3h 超时)
唯一自变量: 选股机制
1. Benchmark A (随机选股): 每天盘前完全随机挑 3 只 (运行 100 次蒙特卡洛求期望)
2. Benchmark B (朴素 5D 动量): 每天盘前挑过去 5 天累计涨幅最高的 Top 3
3. Benchmark C (XNLH Selection): 大盘门控 + 行业资金雷达 + 盘前跳空放量 3 重漏斗
"""

import sys
import os
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

sys.path.insert(0, 'd:/XNLH/quant')
sys.path.insert(0, 'd:/XNLH/quant/trading')
sys.path.insert(0, 'd:/XNLH/quant/selection')

from trading.signal_builder import build_dual_mode_opening_signal
from backtest.engine import SLTPEngine
from selection.universe_selector import UniverseSelector

DB_PATH = 'd:/XNLH/data/market_universe_4m.db'

def run_fast_selection_ablation():
    con = sqlite3.connect(DB_PATH)
    df_all = pd.read_sql_query("SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h ORDER BY ts ASC", con)
    con.close()
    df_all['ts'] = pd.to_datetime(df_all['ts'], utc=True)
    
    symbols = df_all['symbol'].unique().tolist()
    dates = sorted(df_all['ts'].dt.date.unique())
    trading_dates = [d for d in dates if d.weekday() < 5][5:]
    market_by_sym = {sym: df_all[df_all['symbol'] == sym].sort_values('ts').reset_index(drop=True) for sym in symbols}
    
    print("=" * 115)
    print("       SELECTION ABLATION & BENCHMARK SHOWDOWN (FROZEN 1H DUAL-MODE, 2x LEVERAGE)")
    print("=" * 115)
    print(f"Pre-caching 1H Dual-Mode Strategy Signals across {len(symbols)} symbols & {len(trading_dates)} days...")
    
    # 1. 预计算每个标的每天的交易收益 (1.0 满仓基准收益) 与 未来 5 日收益
    symbol_daily_trade_pnl = {}  # (sym, date) -> pnl_pct (1.0 pos_size)
    symbol_fwd_5d_ret = {}       # (sym, date) -> fwd_5d_pct
    
    for sym in symbols:
        df_sym = market_by_sym[sym]
        sig_df = build_dual_mode_opening_signal(sym, df_sym, hold_hours=3)
        if sig_df is None or sig_df.empty:
            continue
            
        df_sim = sig_df.copy()
        df_sim.set_index('ts', inplace=True)
        df_sim = df_sim[~df_sim.index.duplicated(keep='last')]
        df_sim.sort_index(inplace=True)
        
        engine = SLTPEngine(
            fixed_sl=0.03, trailing_sl=0.015, take_profit=0.15,
            pos_size=1.0, leverage=2.0, fee_taker=0.0005, slippage=0.0002,
            max_hold_hours=3, bar_hours=1, reentry_block=True
        )
        stats, trades, eq = engine.run(df_sim, df_sim['signal'], sl_prices=df_sim['sl_price'])
        
        for t in trades:
            exit_ts = df_sim.index[min(t['exit_idx'], len(df_sim)-1)]
            trade_date = exit_ts.date()
            symbol_daily_trade_pnl[(sym, trade_date)] = t['capital_return'] * 100.0
            
        # 预计算未来 5 日价格收益
        for d in trading_dates:
            df_sub = df_sym[df_sym['ts'].dt.date >= d]
            if len(df_sub) >= 5 * 24:
                p0 = df_sub['close'].iloc[0]
                p5 = df_sub['close'].iloc[5 * 24 - 1]
                symbol_fwd_5d_ret[(sym, d)] = (p5 / p0 - 1.0) * 100.0
                
    print("Pre-caching complete! Evaluating 3 Selection Benchmarks...\n")

    def calc_metrics(daily_picks):
        """daily_picks: {date: [sym1, sym2, ...]}"""
        daily_pnl_list = []
        trade_pnls = []
        fwd_returns = []
        
        for d in trading_dates:
            picks = daily_picks.get(d, [])
            if not picks:
                daily_pnl_list.append(0.0)
                continue
                
            slot_w = 1.0 / len(picks)
            day_pnl = 0.0
            
            for sym in picks:
                if (sym, d) in symbol_daily_trade_pnl:
                    pnl_raw = symbol_daily_trade_pnl[(sym, d)]
                    scaled_pnl = pnl_raw * slot_w
                    trade_pnls.append(scaled_pnl)
                    day_pnl += scaled_pnl
                if (sym, d) in symbol_fwd_5d_ret:
                    fwd_returns.append(symbol_fwd_5d_ret[(sym, d)])
                    
            daily_pnl_list.append(day_pnl)
            
        df_p = pd.DataFrame(daily_pnl_list, columns=['pnl'])
        df_p['eq'] = (1.0 + df_p['pnl'] / 100.0).cumprod()
        tot = (df_p['eq'].iloc[-1] - 1.0) * 100.0
        peak = df_p['eq'].cummax()
        mdd = ((df_p['eq'] - peak) / peak).min() * 100.0
        
        t_arr = np.array(trade_pnls)
        n_tr = len(t_arr)
        wr = (t_arr > 0).mean() * 100.0 if n_tr else 0.0
        w_sum = t_arr[t_arr > 0].sum() if n_tr else 0.0
        l_sum = abs(t_arr[t_arr <= 0].sum()) if n_tr else 1.0
        pf = w_sum / l_sum if l_sum > 0 else float('inf')
        
        fwd_arr = np.array(fwd_returns)
        fwd_win = (fwd_arr > 0).mean() * 100.0 if len(fwd_arr) else 50.0
        
        return tot, mdd, n_tr, wr, pf, fwd_win

    # -----------------------------------------------------------------
    # Benchmark A: 随机选择 (100 次蒙特卡洛模拟)
    # -----------------------------------------------------------------
    np.random.seed(42)
    mc_tots, mc_mdds, mc_trs, mc_wrs, mc_pfs, mc_fwds = [], [], [], [], [], []
    for _ in range(100):
        rand_picks = {d: list(np.random.choice(symbols, 3, replace=False)) for d in trading_dates}
        tot, mdd, n_tr, wr, pf, fwd = calc_metrics(rand_picks)
        mc_tots.append(tot)
        mc_mdds.append(mdd)
        mc_trs.append(n_tr)
        mc_wrs.append(wr)
        mc_pfs.append(pf)
        mc_fwds.append(fwd)
        
    res_a = (np.mean(mc_tots), np.mean(mc_mdds), int(np.mean(mc_trs)), np.mean(mc_wrs), np.mean(mc_pfs), np.mean(mc_fwds))

    # -----------------------------------------------------------------
    # Benchmark B: 朴素 5D 动量选择 (Top 3 Highest 5D Ret)
    # -----------------------------------------------------------------
    mom_picks = {}
    for cur_date in trading_dates:
        cur_ts = pd.Timestamp(datetime.combine(cur_date, datetime.min.time())).tz_localize('UTC') + timedelta(hours=13)
        rets_5d = []
        for sym in symbols:
            df_sym = market_by_sym[sym]
            df_h = df_sym[df_sym['ts'] <= cur_ts]
            if len(df_h) >= 5 * 24:
                r5 = (df_h['close'].iloc[-1] / df_h['close'].iloc[-5 * 24] - 1.0) * 100.0
                rets_5d.append((sym, r5))
        rets_5d.sort(key=lambda x: x[1], reverse=True)
        mom_picks[cur_date] = [x[0] for x in rets_5d[:3]]
        
    res_b = calc_metrics(mom_picks)

    # -----------------------------------------------------------------
    # Benchmark C: XNLH 选股流水线 (UniverseSelector)
    # -----------------------------------------------------------------
    selector = UniverseSelector()
    xnlh_picks = {}
    for cur_date in trading_dates:
        res = selector.select_for_date(cur_date, top_k_stocks=3, sizing_mode='equal')
        if res and res.get('picks'):
            xnlh_picks[cur_date] = [p['symbol'] for p in res['picks']]
        else:
            xnlh_picks[cur_date] = []
            
    res_c = calc_metrics(xnlh_picks)

    # -----------------------------------------------------------------
    # 打印最终消融大决战大账本
    # -----------------------------------------------------------------
    print("=" * 115)
    print("                    SELECTION ABLATION SHOWDOWN RESULTS (4 MONTHS, 2x LEV)")
    print("=" * 115)
    print(f"{'Selection Mechanism':<32s} | {'Net Return':<12s} | {'Max DD':<10s} | {'Trades':<8s} | {'Win Rate':<10s} | {'PF':<6s} | {'Fwd 5D Up%'}")
    print("-" * 115)
    print(f"{'A. Random Selection (MC 100)':<32s} | {res_a[0]:>+10.2f}% | {res_a[1]:>8.2f}% | {res_a[2]:<8d} | {res_a[3]:>8.1f}% | {res_a[4]:>4.2f} | {res_a[5]:>6.1f}%")
    print(f"{'B. Naive 5D Momentum Top 3':<32s} | {res_b[0]:>+10.2f}% | {res_b[1]:>8.2f}% | {res_b[2]:<8d} | {res_b[3]:>8.1f}% | {res_b[4]:>4.2f} | {res_b[5]:>6.1f}%")
    print(f"{'C. XNLH Multi-Layer Engine':<32s} | {res_c[0]:>+10.2f}% | {res_c[1]:>8.2f}% | {res_c[2]:<8d} | {res_c[3]:>8.1f}% | {res_c[4]:>4.2f} | {res_c[5]:>6.1f}%")
    print("=" * 115)

if __name__ == '__main__':
    run_fast_selection_ablation()
