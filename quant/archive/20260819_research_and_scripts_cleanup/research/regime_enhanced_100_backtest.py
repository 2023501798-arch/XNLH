# -*- coding: utf-8 -*-
"""
市场状态引擎 (Regime Engine) 赋能与持仓周期多维对决 (Fast Vectorized)
====================================================================
数据集: d:/XNLH/data/us_market_100_universe.db (93 标的, 45.3万根 1H, 2023-2026 近 3 年)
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
sys.path.insert(0, 'd:/XNLH/quant/regime')

from regime.market_regime import MarketRegimeEngine
from trading.signal_builder import build_dual_mode_opening_signal
from backtest.engine import SLTPEngine

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_regime_and_horizon_showdown():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset Data from local SQLite database...", flush=True)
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
    
    df_qqq_daily = df_1d[df_1d['ticker'] == 'QQQ'].sort_values('date').set_index('date')
    
    symbols_1h = df_1h['symbol'].unique().tolist()
    dates = sorted(df_1h['ts'].dt.date.unique())
    trading_dates = [d for d in dates if d.weekday() < 5][25:]
    
    market_1h_by_sym = {s: df_1h[df_1h['symbol'] == s].sort_values('ts').reset_index(drop=True) for s in symbols_1h}
    
    print(f"Pre-calculating Universe Selection Decisions for {len(trading_dates)} days...", flush=True)
    
    # 预计算每日的选股名单 (与持仓周期无关)
    daily_selection_data = {}  # cur_date -> {'top_picks': [sym1, sym2, sym3], 'cap_scale_regime': float, 'cap_scale_naive': float}
    
    for cur_date in trading_dates:
        cur_ts = pd.Timestamp(datetime.combine(cur_date, datetime.min.time()))
        
        # 1. 状态判定
        r_info = MarketRegimeEngine.evaluate_regime_at_date(df_qqq_daily, cur_ts)
        cap_scale_regime = r_info['capital_scale']
        
        sub_qqq = df_qqq_daily[df_qqq_daily.index < cur_ts]
        if len(sub_qqq) < 20 or sub_qqq['close'].iloc[-1] < sub_qqq['close'].ewm(span=20).mean().iloc[-1]:
            cap_scale_naive = 0.0
        else:
            cap_scale_naive = 1.0
            
        # 2. 行业雷达
        sub_c = piv_close[piv_close.index < cur_ts]
        sub_h = piv_high[piv_high.index < cur_ts]
        sub_l = piv_low[piv_low.index < cur_ts]
        sub_v = piv_vol[piv_vol.index < cur_ts]
        if len(sub_c) < 6:
            continue
            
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
        
        # 3. 选股漏斗
        candidates = []
        for sym in winning_tickers:
            if sym in ['QQQ', 'SPY', 'SOXX', 'SMH', 'GLD', 'SLV', 'USO', 'IWM', 'EEM']: continue
            if sym not in sub_c.columns or len(sub_c[sym].dropna()) < 25: continue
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
            top_picks = [x[0] for x in candidates[:3]]
            daily_selection_data[cur_date] = {
                'top_picks': top_picks,
                'cap_scale_regime': cap_scale_regime,
                'cap_scale_naive': cap_scale_naive
            }

    print("Selection pre-caching complete! Evaluating Holding Horizons...\n", flush=True)
    
    print("=" * 115)
    print("       MARKET REGIME & HOLDING HORIZON SHOWDOWN (100 ASSETS, 2023 - 2026)")
    print("=" * 115)
    
    for hold_h in [3, 6, 12, 24]:
        # 预计算当前持仓周期的交易字典
        sym_trades = {}
        for sym in symbols_1h:
            df_sym = market_1h_by_sym[sym]
            sig_df = build_dual_mode_opening_signal(sym, df_sym, hold_hours=min(hold_h, 6))
            if sig_df is None or sig_df.empty: continue
            df_sim = sig_df.copy()
            df_sim.set_index('ts', inplace=True)
            df_sim = df_sim[~df_sim.index.duplicated(keep='last')]
            df_sim.sort_index(inplace=True)
            
            engine = SLTPEngine(
                fixed_sl=0.03, trailing_sl=0.020, take_profit=0.20,
                pos_size=1.0, leverage=2.0, fee_taker=0.0005, slippage=0.0002,
                max_hold_hours=hold_h, bar_hours=1, reentry_block=True
            )
            stats, trs, eq = engine.run(df_sim, df_sim['signal'], sl_prices=df_sim['sl_price'])
            for t in trs:
                entry_ts = df_sim.index[min(t['entry_idx'], len(df_sim)-1)]
                t_date = entry_ts.date()
                if (sym, t_date) not in sym_trades:
                    sym_trades[(sym, t_date)] = []
                sym_trades[(sym, t_date)].append(t['capital_return'] * 100.0)

        # 比较 Naive vs Regime
        for use_regime in [False, True]:
            daily_pnl_map = {}
            executed_pnl_list = []
            
            for cur_date in trading_dates:
                if cur_date not in daily_selection_data:
                    daily_pnl_map[cur_date] = 0.0
                    continue
                    
                sel = daily_selection_data[cur_date]
                cap_scale = sel['cap_scale_regime'] if use_regime else sel['cap_scale_naive']
                if cap_scale == 0.0:
                    daily_pnl_map[cur_date] = 0.0
                    continue
                    
                top_picks = sel['top_picks']
                weights = [0.45, 0.35, 0.20][:len(top_picks)]
                w_sum = sum(weights)
                
                day_pnl = 0.0
                for sym, w in zip(top_picks, weights):
                    final_w = (w / w_sum) * cap_scale
                    if (sym, cur_date) in sym_trades:
                        for tr_pnl in sym_trades[(sym, cur_date)]:
                            scaled = tr_pnl * final_w
                            executed_pnl_list.append(scaled)
                            day_pnl += scaled
                            
                daily_pnl_map[cur_date] = day_pnl

            df_p = pd.DataFrame(list(daily_pnl_map.items()), columns=['date', 'pnl'])
            df_p['eq'] = (1.0 + df_p['pnl'] / 100.0).cumprod()
            tot = (df_p['eq'].iloc[-1] - 1.0) * 100.0
            peak = df_p['eq'].cummax()
            mdd = ((df_p['eq'] - peak) / peak).min() * 100.0
            
            pnl_arr = np.array(executed_pnl_list)
            wr = (pnl_arr > 0).mean() * 100.0 if len(pnl_arr) else 0.0
            w_sum = pnl_arr[pnl_arr > 0].sum() if len(pnl_arr) else 0.0
            l_sum = abs(pnl_arr[pnl_arr <= 0].sum()) if len(pnl_arr) else 1.0
            pf = w_sum / l_sum if l_sum > 0 else float('inf')
            
            reg_label = "Regime Enhanced (3-State)" if use_regime else "Naive QQQ > EMA20"
            print(f"Holding {hold_h:>2d}h | {reg_label:<28s} | Return: {tot:>+7.2f}% | Max DD: {mdd:>6.2f}% | Trades: {len(pnl_arr):<4d} | WR: {wr:>4.1f}% | PF: {pf:.2f}", flush=True)
            
    print("=" * 115, flush=True)

if __name__ == '__main__':
    run_regime_and_horizon_showdown()
