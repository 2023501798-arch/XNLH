# -*- coding: utf-8 -*-
"""
Phase 7 核心主线: Selection 赋能 Dual-Mode 交易策略的执行对齐大决战 (高性能缓存版)
===================================================================================
核心命题:
坚守原版 Dual-Mode 1H 开盘策略，探索 Selection 如何与 Dual-Mode 的执行机制彻底对齐，
将策略推向稳定的正期望系统！

严格执行四大对齐实验 (全部走官方标准 SLTPEngine 1H):
实验 A: Selection 选股强度分层 (Top 1 独苗 vs Top 3 精英 vs Top 5 标准 vs Top 10 宽基)
实验 B: 日内持仓周期适配对齐 (Hold Hours: 1h vs 2h vs 3h vs 4h vs 6h)
实验 C: 止损宽度与呼吸空间适配 (SL: 2.0% vs 3.0% vs 4.0% vs 5.0%)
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

FIXED_BENCHMARK_POOL = [
    'NVDA', 'AAPL', 'MSFT', 'TSLA', 'AMZN', 'GOOGL', 'META', 
    'COIN', 'MSTR', 'AMD', 'PLTR', 'AVGO', 'SMCI', 'MARA'
]

def run_dual_mode_alignment_suite():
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
    
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    symbols_1h = df_1h['symbol'].unique().tolist()
    market_1h_by_sym = {s: df_1h[df_1h['symbol'] == s].sort_values('ts').reset_index(drop=True) for s in symbols_1h}
    
    print(f"Pre-caching Ranked Daily Selection Candidates for {len(trading_dates)} trading days...", flush=True)
    
    daily_ranked_candidates = {} # date -> List[sym]
    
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
            daily_ranked_candidates[cur_ts.date()] = [x[0] for x in candidates]

    print("Pre-caching Dual-Mode 1H Signals for all symbols...", flush=True)

    # 预计算各持仓时间的 1H Dual-Mode 信号
    signals_by_hold = {}
    for h in [1, 2, 3, 4, 6]:
        sym_sigs = {}
        for sym in symbols_1h:
            df_sym = market_1h_by_sym[sym]
            sig_df = build_dual_mode_opening_signal(
                sym, df_sym, hold_hours=h, wick_threshold=0.38, body_threshold=0.55
            )
            if sig_df is not None and not sig_df.empty:
                df_sim = sig_df.copy().set_index('ts')
                df_sim = df_sim[~df_sim.index.duplicated(keep='last')].sort_index()
                sym_sigs[sym] = df_sim
        signals_by_hold[h] = sym_sigs

    print("Signal caching complete! Running alignment experiments...\n", flush=True)

    # ----------------------------------------------------------------------------------
    # 核心快速回测执行函数
    # ----------------------------------------------------------------------------------
    def run_fast_alignment(top_k=5, hold_hours=3, sl_pct=0.035, tp_pct=0.08):
        sym_sigs = signals_by_hold[hold_hours]
        engine = SLTPEngine(
            fixed_sl=sl_pct, trailing_sl=sl_pct, take_profit=tp_pct,
            pos_size=1.0, leverage=1.0, fee_taker=0.0005, fee_maker=0.0002, slippage=0.0002, stop_slippage_mult=3.0,
            bar_hours=1, reentry_block=True
        )
        
        all_symbol_trades = {}
        for sym, df_sim in sym_sigs.items():
            stats, trs, eq = engine.run(df_sim, df_sim['signal'], sl_prices=df_sim['sl_price'])
            if trs:
                for t in trs:
                    e_date = df_sim.index[min(t['entry_idx'], len(df_sim)-1)].date()
                    x_date = df_sim.index[min(t['exit_idx'], len(df_sim)-1)].date()
                    t['symbol'] = sym
                    t['entry_date'] = e_date
                    t['exit_date'] = x_date
                    t['pnl_pct'] = t['capital_return'] * 100.0
                all_symbol_trades[sym] = trs

        # 5 槽位投资组合调度
        initial_cash = 100000.0
        cash = initial_cash
        positions = {}
        closed_trades = []
        daily_nav_records = []
        
        for cur_ts in trading_dates:
            cur_date = cur_ts.date()
            
            # A: 平仓结算
            closed = []
            for sym, pos_t in list(positions.items()):
                if cur_date >= pos_t['exit_date']:
                    net_ret = pos_t['pnl_pct']
                    pos_val = pos_t['slot_budget'] * (1.0 + net_ret / 100.0)
                    cash += pos_val
                    closed_trades.append(pos_t)
                    closed.append(sym)
            for s in closed:
                del positions[s]
                
            # B: 开仓分配
            avail_slots = 5 - len(positions)
            if avail_slots > 0 and cur_date in daily_ranked_candidates:
                allowed_syms = daily_ranked_candidates[cur_date][:top_k]
                for sym in allowed_syms:
                    if avail_slots <= 0: break
                    if sym in positions: continue
                    
                    match_t = None
                    for t in all_symbol_trades.get(sym, []):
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
                        
            # C: 记录当日收盘 NAV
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

    # ----------------------------------------------------------------------------------
    # 实验 A: Selection 选股强度分层 (Top 1 vs Top 3 vs Top 5 vs Top 10)
    # ----------------------------------------------------------------------------------
    print("=" * 125)
    print("           EXPERIMENT A: SELECTION INTENSITY STRATIFICATION (Top 1 vs Top 3 vs Top 5 vs Top 10)")
    print("=" * 125)
    for k in [1, 2, 3, 5, 10]:
        res = run_fast_alignment(top_k=k, hold_hours=3, sl_pct=0.035, tp_pct=0.08)
        print(f"  * Selection Top {k:>2d} Candidates  | Return: {res['tot_ret']:>+7.2f}% | Max DD: {res['mdd']:>6.2f}% | Sharpe: {res['sharpe']:>5.2f} | PF: {res['pf']:.2f} | Trades: {res['trades']:<5d} | WR: {res['wr']:.1f}%", flush=True)
    print("=" * 125)

    # ----------------------------------------------------------------------------------
    # 实验 B: 日内持仓周期适配对齐 (Hold Hours: 1h vs 2h vs 3h vs 4h vs 6h)
    # ----------------------------------------------------------------------------------
    print("\n" + "=" * 125)
    print("           EXPERIMENT B: INTRADAY HOLDING HORIZON ALIGNMENT (1h vs 2h vs 3h vs 4h vs 6h)")
    print("=" * 125)
    for h in [1, 2, 3, 4, 6]:
        res = run_fast_alignment(top_k=3, hold_hours=h, sl_pct=0.035, tp_pct=0.12)
        print(f"  * Dual-Mode Hold {h} Hours  | Return: {res['tot_ret']:>+7.2f}% | Max DD: {res['mdd']:>6.2f}% | Sharpe: {res['sharpe']:>5.2f} | PF: {res['pf']:.2f} | Trades: {res['trades']:<5d} | WR: {res['wr']:.1f}%", flush=True)
    print("=" * 125)

    # ----------------------------------------------------------------------------------
    # 实验 C: 止损宽度与呼吸空间适配 (SL: 2.0% vs 3.0% vs 4.0% vs 5.0%)
    # ----------------------------------------------------------------------------------
    print("\n" + "=" * 125)
    print("           EXPERIMENT C: STOP LOSS BREATHING ROOM ADAPTATION (SL 2.0% to 5.0% on 6h Hold)")
    print("=" * 125)
    for sl in [0.020, 0.030, 0.040, 0.050]:
        res = run_fast_alignment(top_k=3, hold_hours=6, sl_pct=sl, tp_pct=0.15)
        print(f"  * Stop Loss {sl*100.0:>4.1f}% (6h Hold) | Return: {res['tot_ret']:>+7.2f}% | Max DD: {res['mdd']:>6.2f}% | Sharpe: {res['sharpe']:>5.2f} | PF: {res['pf']:.2f} | Trades: {res['trades']:<5d} | WR: {res['wr']:.1f}%", flush=True)
    print("=" * 125, flush=True)

if __name__ == '__main__':
    run_dual_mode_alignment_suite()
