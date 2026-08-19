# -*- coding: utf-8 -*-
"""
三叉架构与宏观基准终极大决战 (Tri-System & Macro Benchmark Showdown)
=============================================================================
全面对比三大系统与外部宏观基准 (全部基于官方标准 SLTPEngine 1H 全真撮合):

- Arm A (日内短周期基准): Selection 选股 + 原版 Dual-Mode 1H 开盘策略 (日内收盘平仓)
- Arm B (纯中周期轮动系统): Selection 选股 + 开盘挂单买入 + 5~15日趋势退出 (跌破日线EMA20)
- Arm C (黄金混合融合架构): Selection 找鱼 + Dual-Mode 1H 抓鱼 (开盘形态入场) + Trend 养鱼 (多日主升浪奔跑)
- Benchmark D (外部宏观基准): QQQ 纳指 100 Buy & Hold, SPY 标普 500 Buy & Hold
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

sys.path.insert(0, 'd:/XNLH/quant')
sys.path.insert(0, 'd:/XNLH/quant/trading')
sys.path.insert(0, 'd:/XNLH/quant/backtest')

from trading.signal_builder import build_dual_mode_opening_signal
from backtest.engine import SLTPEngine

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_tri_system_benchmark():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset 1D and 1H Data from local SQLite database...", flush=True)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    df_1h = pd.read_sql_query("SELECT ts, ticker, open, high, low, close, volume FROM us_ohlcv_1h ORDER BY ts ASC", con)
    con.close()
    
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    df_1h['ts'] = pd.to_datetime(df_1h['ts'], utc=True)
    df_1h.rename(columns={'ticker': 'symbol'}, inplace=True)
    
    piv_close = df_1d.pivot(index='date', columns='ticker', values='close').dropna(how='all')
    piv_high = df_1d.pivot(index='date', columns='ticker', values='high').dropna(how='all')
    piv_low = df_1d.pivot(index='date', columns='ticker', values='low').dropna(how='all')
    piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume').dropna(how='all')
    
    ticker_to_sector = {}
    for sec_id, s_data in tax.items():
        for t in s_data['tickers']:
            ticker_to_sector[t] = sec_id
            
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    symbols_1h = df_1h['symbol'].unique().tolist()
    market_1h_by_sym = {s: df_1h[df_1h['symbol'] == s].sort_values('ts').reset_index(drop=True) for s in symbols_1h}
    
    # 预计算日线 EMA20 破位矩阵
    daily_ema20_break = {}
    for sym in symbols_1h:
        if sym in piv_close.columns:
            s_c = piv_close[sym]
            s_ema = s_c.ewm(span=20).mean()
            daily_ema20_break[sym] = s_c < s_ema
            
    print(f"Pre-caching Daily Selection Candidates for {len(trading_dates)} trading days...", flush=True)
    
    daily_selection_map = {} # date -> List[sym] Top 3
    
    for cur_ts in trading_dates:
        sub_c = piv_close[piv_close.index < cur_ts]
        sub_h = piv_high[piv_high.index < cur_ts]
        sub_l = piv_low[piv_low.index < cur_ts]
        sub_v = piv_vol[piv_vol.index < cur_ts]
        if len(sub_c) < 20: continue
            
        qqq = sub_c['QQQ']
        if qqq.iloc[-1] < qqq.ewm(span=20).mean().iloc[-1]: continue
            
        qqq_3d = (sub_c['QQQ'].iloc[-1] / sub_c['QQQ'].iloc[-4] - 1.0) * 100.0
        sector_scores = []
        for sec_id, sec_data in tax.items():
            s_tickers = [t for t in sec_data['tickers'] if t in sub_c.columns]
            if not s_tickers: continue
            rets_3d = [(sub_c[t].iloc[-1] / sub_c[t].iloc[-4] - 1.0) * 100.0 for t in s_tickers if not np.isnan(sub_c[t].iloc[-1])]
            if not rets_3d: continue
            med_ret = np.median(rets_3d)
            rel_mom = med_ret - qqq_3d
            breadth = sum(1 for r in rets_3d if r > qqq_3d) / len(rets_3d)
            vol_exp = sub_v[s_tickers].iloc[-1].sum() / (sub_v[s_tickers].iloc[-6:-1].mean().sum() + 1e-8)
            s_score = (np.clip(rel_mom / 4.0, -2.5, 2.5) * 50.0) + ((breadth - 0.5) * 60.0) + (np.clip(vol_exp - 1.0, -1.0, 1.5) * 20.0)
            sector_scores.append({'sec_id': sec_id, 'score': s_score, 'tickers': s_tickers})
            
        sector_scores.sort(key=lambda x: x['score'], reverse=True)
        winning_tickers = set()
        for s in sector_scores[:2]: winning_tickers.update(s['tickers'])
        
        candidates = []
        for sym in winning_tickers:
            if sym in ['QQQ', 'SPY', 'SOXX', 'SMH', 'GLD', 'SLV', 'USO', 'IWM', 'EEM']: continue
            if sym not in sub_c.columns or len(sub_c[sym].dropna()) < 25: continue
            if sym not in symbols_1h: continue
            c_s = sub_c[sym].dropna()
            h_s = sub_h[sym].dropna()
            l_s = sub_l[sym].dropna()
            v_s = sub_v[sym].dropna()
            prev_close = c_s.iloc[-1]
            ema20 = c_s.ewm(span=20).mean().iloc[-1]
            ret_1d = (c_s.iloc[-1] / c_s.iloc[-2] - 1.0) * 100.0
            vol_surge = v_s.iloc[-1] / (v_s.iloc[-6:-1].mean() + 1e-8)
            trend_dist = (prev_close / ema20 - 1.0) * 100.0
            tr = pd.concat([h_s - l_s, (h_s - c_s.shift(1)).abs(), (l_s - c_s.shift(1)).abs()], axis=1).max(axis=1)
            atr_pct = (tr.rolling(20).mean().iloc[-1] / prev_close) * 100.0
            if prev_close > ema20 and ret_1d > 0.0 and (1.5 <= atr_pct <= 9.5):
                score = (ret_1d * 0.40) + (min(vol_surge, 3.0) * 0.30 * 5.0) + (np.clip(trend_dist, -5.0, 10.0) * 0.30)
                candidates.append((sym, score))
                
        if candidates:
            candidates.sort(key=lambda x: x[1], reverse=True)
            daily_selection_map[cur_ts.date()] = [x[0] for x in candidates[:3]]

    print("Selection pre-caching complete! Generating 1H Signals for 3 Systems...\n", flush=True)

    # 系统 A: 日内 Dual-Mode (6h 持仓, SL 2.5%, 日内收盘平仓)
    sigs_arm_a = {}
    for sym in symbols_1h:
        df_sym = market_1h_by_sym[sym]
        sig_df = build_dual_mode_opening_signal(sym, df_sym, hold_hours=6, wick_threshold=0.38, body_threshold=0.55)
        if sig_df is not None and not sig_df.empty:
            df_sim = sig_df.copy().set_index('ts')
            df_sim = df_sim[~df_sim.index.duplicated(keep='last')].sort_index()
            sigs_arm_a[sym] = df_sim

    # 系统 B: 纯中周期轮动 (开盘买入, 持仓直至跌破 EMA20 或满 15 天)
    sigs_arm_b = {}
    for sym in symbols_1h:
        df_sym = market_1h_by_sym[sym].copy()
        df_sym['ts'] = pd.to_datetime(df_sym['ts'], utc=True)
        df_sym = df_sym.sort_values('ts').reset_index(drop=True)
        df_sym['date_utc'] = df_sym['ts'].dt.date
        df_sym['hour_utc'] = df_sym['ts'].dt.hour
        
        sig = pd.Series(0, index=df_sym.index)
        sl_prices = pd.Series(np.nan, index=df_sym.index)
        
        is_holding = False
        entry_p = 0.0
        hold_days = 0
        
        u_dates = sorted(df_sym['date_utc'].unique())
        for i, d in enumerate(u_dates):
            d_idx = df_sym[df_sym['date_utc'] == d].index
            us_idx = [idx for idx in d_idx if df_sym.loc[idx, 'hour_utc'] in range(13, 21)]
            if not us_idx: continue
            
            if is_holding:
                hold_days += 1
                prev_d = u_dates[i-1]
                prev_ts = pd.to_datetime(prev_d)
                broke_ema = False
                if sym in daily_ema20_break and prev_ts in daily_ema20_break[sym].index:
                    broke_ema = bool(daily_ema20_break[sym].loc[prev_ts])
                if broke_ema or hold_days >= 15:
                    is_holding = False
                    
            if not is_holding and d in daily_selection_map and sym in daily_selection_map[d]:
                is_holding = True
                entry_p = df_sym.loc[us_idx[0], 'open']
                hold_days = 0
                
            if is_holding:
                for idx in d_idx:
                    sig.loc[idx] = 1
                    sl_prices.loc[idx] = entry_p * (1.0 - 0.050)
                    
        df_sym['signal'] = sig
        df_sym['sl_price'] = sl_prices
        df_sim = df_sym.set_index('ts')
        df_sim = df_sim[~df_sim.index.duplicated(keep='last')].sort_index()
        sigs_arm_b[sym] = df_sim

    # 系统 C: 黄金混合架构 (Selection 选股 + 1H Dual-Mode 开盘形态精准入场 + 跌破 EMA20 多日波段退出)
    sigs_arm_c = {}
    for sym in symbols_1h:
        df_sym = market_1h_by_sym[sym].copy()
        sig_base = build_dual_mode_opening_signal(sym, df_sym, hold_hours=1, wick_threshold=0.38, body_threshold=0.55)
        if sig_base is None or sig_base.empty: continue
        
        df_sym = sig_base.copy()
        sig = pd.Series(0, index=df_sym.index)
        sl_prices = pd.Series(np.nan, index=df_sym.index)
        
        is_holding = False
        entry_p = 0.0
        hold_days = 0
        
        u_dates = sorted(df_sym['date_utc'].unique())
        for i, d in enumerate(u_dates):
            d_idx = df_sym[df_sym['date_utc'] == d].index
            us_idx = [idx for idx in d_idx if df_sym.loc[idx, 'hour_utc'] in range(13, 21)]
            if not us_idx: continue
            
            if is_holding:
                hold_days += 1
                prev_d = u_dates[i-1]
                prev_ts = pd.to_datetime(prev_d)
                broke_ema = False
                if sym in daily_ema20_break and prev_ts in daily_ema20_break[sym].index:
                    broke_ema = bool(daily_ema20_break[sym].loc[prev_ts])
                if broke_ema or hold_days >= 15:
                    is_holding = False
                    
            if not is_holding and d in daily_selection_map and sym in daily_selection_map[d]:
                has_dual_mode_trigger = False
                for idx in us_idx[:3]:
                    if df_sym.loc[idx, 'signal'] == 1:
                        has_dual_mode_trigger = True
                        entry_p = df_sym.loc[idx, 'open']
                        break
                if has_dual_mode_trigger:
                    is_holding = True
                    hold_days = 0
                    
            if is_holding:
                for idx in d_idx:
                    sig.loc[idx] = 1
                    sl_prices.loc[idx] = entry_p * (1.0 - 0.050)
                    
        df_sym['signal'] = sig
        df_sym['sl_price'] = sl_prices
        df_sim = df_sym.set_index('ts')
        df_sim = df_sim[~df_sim.index.duplicated(keep='last')].sort_index()
        sigs_arm_c[sym] = df_sim

    print("Running SLTPEngine on all 3 systems and portfolio aggregations...", flush=True)

    def evaluate_portfolio(sym_sigs_dict, sl_pct=0.035, tp_pct=0.15):
        engine = SLTPEngine(
            fixed_sl=sl_pct, trailing_sl=sl_pct, take_profit=tp_pct,
            pos_size=1.0, leverage=1.0, fee_taker=0.0005, fee_maker=0.0002, slippage=0.0002, stop_slippage_mult=3.0,
            bar_hours=1, reentry_block=True
        )
        all_trades = {}
        for sym, df_sim in sym_sigs_dict.items():
            stats, trs, eq = engine.run(df_sim, df_sim['signal'], sl_prices=df_sim['sl_price'])
            if trs:
                for t in trs:
                    e_date = df_sim.index[min(t['entry_idx'], len(df_sim)-1)].date()
                    x_date = df_sim.index[min(t['exit_idx'], len(df_sim)-1)].date()
                    t['symbol'] = sym
                    t['entry_date'] = e_date
                    t['exit_date'] = x_date
                    t['pnl_pct'] = t['capital_return'] * 100.0
                all_trades[sym] = trs

        initial_cash = 100000.0
        cash = initial_cash
        positions = {}
        closed_trades = []
        daily_nav_records = []
        
        for cur_ts in trading_dates:
            cur_date = cur_ts.date()
            closed = []
            for sym, pos_t in list(positions.items()):
                if cur_date >= pos_t['exit_date']:
                    net_ret = pos_t['pnl_pct']
                    pos_val = pos_t['slot_budget'] * (1.0 + net_ret / 100.0)
                    cash += pos_val
                    closed_trades.append(pos_t)
                    closed.append(sym)
            for s in closed: del positions[s]
                
            avail_slots = 5 - len(positions)
            if avail_slots > 0 and cur_date in daily_selection_map:
                allowed_syms = daily_selection_map[cur_date]
                for sym in allowed_syms:
                    if avail_slots <= 0: break
                    if sym in positions: continue
                    match_t = None
                    for t in all_trades.get(sym, []):
                        if t['entry_date'] == cur_date:
                            match_t = t
                            break
                    if match_t is not None:
                        current_nav = cash + sum(pos['slot_budget'] for pos in positions.values())
                        slot_budget = min(cash * 0.95, current_nav / 5.0)
                        if slot_budget < 1000.0: break
                        pos_record = dict(match_t)
                        pos_record['slot_budget'] = slot_budget
                        cash -= slot_budget
                        positions[sym] = pos_record
                        avail_slots -= 1
                        
            current_nav = cash + sum(pos['slot_budget'] for pos in positions.values())
            daily_nav_records.append({'date': cur_date, 'nav': current_nav})
            
        df_res = pd.DataFrame(daily_nav_records)
        df_res['return_pct'] = (df_res['nav'] / initial_cash - 1.0) * 100.0
        df_res['peak'] = df_res['nav'].cummax()
        df_res['drawdown'] = (df_res['nav'] - df_res['peak']) / df_res['peak'] * 100.0
        tdf_p = pd.DataFrame(closed_trades)
        
        tot_ret = df_res['return_pct'].iloc[-1]
        mdd = df_res['drawdown'].min()
        ann_ret = tot_ret * (252 / len(trading_dates))
        calmar = abs(ann_ret / mdd) if mdd != 0 else 0.0
        daily_rets = df_res['nav'].pct_change().dropna()
        sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() > 0 else 0.0
        wr = (tdf_p['pnl_pct'] > 0).mean() * 100.0 if not tdf_p.empty else 0.0
        pf = abs(tdf_p[tdf_p['pnl_pct'] > 0]['pnl_pct'].sum() / (tdf_p[tdf_p['pnl_pct'] <= 0]['pnl_pct'].sum() + 1e-8)) if not tdf_p.empty else 0.0
        
        return {
            'tot_ret': tot_ret, 'ann_ret': ann_ret, 'mdd': mdd, 
            'calmar': calmar, 'sharpe': sharpe, 'trades': len(tdf_p),
            'wr': wr, 'pf': pf
        }

    # 运行三大系统
    res_a = evaluate_portfolio(sigs_arm_a, sl_pct=0.025, tp_pct=0.15)
    res_b = evaluate_portfolio(sigs_arm_b, sl_pct=0.050, tp_pct=0.50)
    res_c = evaluate_portfolio(sigs_arm_c, sl_pct=0.050, tp_pct=0.50)
    
    # 宏观基准 QQQ 与 SPY
    qqq_c = piv_close['QQQ']
    spy_c = piv_close['SPY']
    qqq_ret = (qqq_c.iloc[-1] / qqq_c.iloc[30] - 1.0) * 100.0
    spy_ret = (spy_c.iloc[-1] / spy_c.iloc[30] - 1.0) * 100.0
    qqq_mdd = ((qqq_c - qqq_c.cummax()) / qqq_c.cummax() * 100.0).min()
    spy_mdd = ((spy_c - spy_c.cummax()) / spy_c.cummax() * 100.0).min()

    print("=" * 130)
    print("       TRI-SYSTEM & MACRO BENCHMARK SHOWDOWN (4.5 YEARS, OFFICIAL SLTPEngine 1H)")
    print("=" * 130)
    print(f"{'系统架构方案 (System Architecture)':<55s} | {'4.5年收益':>9s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 130)
    print(f"{'Arm A: 日内短周期 Dual-Mode (6h持仓, 日内收盘平仓)':<55s} | {res_a['tot_ret']:>+8.2f}% | {res_a['mdd']:>7.2f}% | {res_a['sharpe']:>8.2f} | {res_a['pf']:>6.2f} | {res_a['wr']:>4.1f}% | {res_a['trades']:>6d}")
    print(f"{'Arm B: 纯中周期趋势轮动 (开盘买入, 跌破EMA20平仓)':<55s} | {res_b['tot_ret']:>+8.2f}% | {res_b['mdd']:>7.2f}% | {res_b['sharpe']:>8.2f} | {res_b['pf']:>6.2f} | {res_b['wr']:>4.1f}% | {res_b['trades']:>6d}")
    print(f"{'Arm C: 黄金混合融合架构 (Dual-Mode抓买点 + 趋势养鱼)':<55s} | {res_c['tot_ret']:>+8.2f}% | {res_c['mdd']:>7.2f}% | {res_c['sharpe']:>8.2f} | {res_c['pf']:>6.2f} | {res_c['wr']:>4.1f}% | {res_c['trades']:>6d}")
    print("-" * 130)
    print(f"{'Benchmark: QQQ 纳指 100 (Buy & Hold 4.5年)':<55s} | {qqq_ret:>+8.2f}% | {qqq_mdd:>7.2f}% | {'--':>8s} | {'--':>6s} | {'--':>5s} | {'--':>6s}")
    print(f"{'Benchmark: SPY 标普 500 (Buy & Hold 4.5年)':<55s} | {spy_ret:>+8.2f}% | {spy_mdd:>7.2f}% | {'--':>8s} | {'--':>6s} | {'--':>5s} | {'--':>6s}")
    print("=" * 130, flush=True)

if __name__ == '__main__':
    run_tri_system_benchmark()
