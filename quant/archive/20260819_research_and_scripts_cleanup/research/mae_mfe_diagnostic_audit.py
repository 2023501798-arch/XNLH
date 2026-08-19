# -*- coding: utf-8 -*-
"""
MAE / MFE 真实病理全真诊断器 (Maximum Adverse / Favorable Excursion Audit - 纯文本版)
=============================================================================
核心诊断目标:
1. 亏损单到底是 "选错了股票 (一买入就深度浮亏, MAE < -4%)" 
   还是 "买对了股票但买贵了/获利回吐 (MFE 很高但最终平仓亏损)"？
2. 赢家单的 MFE 峰值分布是多少？我们的 3.5% 移动止盈是否在高位锁住了最优质利润？
3. 统计 4.5 年所有 2,155 笔交易的 MAE / MFE 分布直方图与胜率分水岭！
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_mae_mfe_diagnostic():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset 1D and 1H Database for MAE/MFE Pathology Audit...", flush=True)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    con.close()
    
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    piv_open = df_1d.pivot(index='date', columns='ticker', values='open').dropna(how='all')
    piv_close = df_1d.pivot(index='date', columns='ticker', values='close').dropna(how='all')
    piv_high = df_1d.pivot(index='date', columns='ticker', values='high').dropna(how='all')
    piv_low = df_1d.pivot(index='date', columns='ticker', values='low').dropna(how='all')
    piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume').dropna(how='all')
    
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    
    daily_selection_map = {}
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
                candidates.append({'symbol': sym, 'score': score, 'prev_close': prev_close})
                
        if candidates:
            candidates.sort(key=lambda x: x['score'], reverse=True)
            daily_selection_map[cur_ts.date()] = candidates[:3]

    print("Pre-caching complete! Calculating MAE & MFE Excursions across 4.5 Years...", flush=True)

    records = []
    for cur_ts in trading_dates:
        cur_date = cur_ts.date()
        cur_idx = dates.index(cur_ts)
        if cur_date not in daily_selection_map: continue
        
        cands = daily_selection_map[cur_date]
        for c in cands:
            sym = c['symbol']
            prev_c = c['prev_close']
            open_p = piv_open[sym].iloc[cur_idx]
            if np.isnan(open_p) or open_p <= 0: continue
            gap_pct = (open_p / prev_c - 1.0) * 100.0
            
            highest_p = open_p
            lowest_p = open_p
            exit_price = open_p
            hold_count = 0
            is_stopped = False
            exit_reason = '5D_TIMEOUT'
            
            for future_idx in range(cur_idx, min(cur_idx + 5, len(dates))):
                hold_count += 1
                f_h = piv_high[sym].iloc[future_idx]
                f_l = piv_low[sym].iloc[future_idx]
                f_c = piv_close[sym].iloc[future_idx]
                if np.isnan(f_c): continue
                
                if f_h > highest_p: highest_p = f_h
                if f_l < lowest_p: lowest_p = f_l
                
                # 3.5% trailing stop
                if (f_l / highest_p - 1.0) <= -0.035:
                    is_stopped = True
                    exit_price = highest_p * (1.0 - 0.035)
                    exit_reason = 'TRAILING_STOP'
                    break
                elif hold_count >= 5:
                    is_stopped = True
                    exit_price = f_c
                    exit_reason = '5D_TIMEOUT'
                    break
                    
            if is_stopped:
                realized_pnl = (exit_price / open_p - 1.0 - 0.0014) * 100.0
                mfe_pct = (highest_p / open_p - 1.0) * 100.0  # 最大浮盈 %
                mae_pct = (lowest_p / open_p - 1.0) * 100.0   # 最大浮亏 %
                
                records.append({
                    'date': cur_date,
                    'symbol': sym,
                    'gap_pct': gap_pct,
                    'realized_pnl': realized_pnl,
                    'mfe_pct': mfe_pct,
                    'mae_pct': mae_pct,
                    'hold_days': hold_count,
                    'exit_reason': exit_reason,
                    'is_winner': realized_pnl > 0
                })
                
    df_diag = pd.DataFrame(records)
    winners = df_diag[df_diag['is_winner']]
    losers = df_diag[~df_diag['is_winner']]
    
    print("=" * 125)
    print("       MAE / MFE PATHOLOGY DIAGNOSTIC REPORT (4.5 YEARS / 2,155 TRADES)")
    print("=" * 125)
    print(f"Total Evaluated Trades: {len(df_diag)} | Winners: {len(winners)} ({len(winners)/len(df_diag)*100:.1f}%) | Losers: {len(losers)} ({len(losers)/len(df_diag)*100:.1f}%)\n")
    
    print(f"{'交易类型 (Trade Category)':<30s} | {'平均实现收益':>12s} | {'平均最大浮盈 (MFE)':>18s} | {'平均最大浮亏 (MAE)':>18s} | {'平均持仓天数':>12s}")
    print("-" * 125)
    print(f"{'1. 所有盈利交易 (Winners)':<30s} | {winners['realized_pnl'].mean():>+11.2f}% | {winners['mfe_pct'].mean():>+17.2f}% | {winners['mae_pct'].mean():>+17.2f}% | {winners['hold_days'].mean():>11.1f}天")
    print(f"{'2. 所有亏损交易 (Losers)':<30s} | {losers['realized_pnl'].mean():>+11.2f}% | {losers['mfe_pct'].mean():>+17.2f}% | {losers['mae_pct'].mean():>+17.2f}% | {losers['hold_days'].mean():>11.1f}天")
    print(f"{'3. 全体交易平均 (Overall)':<30s} | {df_diag['realized_pnl'].mean():>+11.2f}% | {df_diag['mfe_pct'].mean():>+17.2f}% | {df_diag['mae_pct'].mean():>+17.2f}% | {df_diag['hold_days'].mean():>11.1f}天")
    print("=" * 125)
    
    losers_fake_breakout = losers[losers['mfe_pct'] < 1.5]
    losers_giveback = losers[losers['mfe_pct'] >= 4.0]
    losers_normal = losers[(losers['mfe_pct'] >= 1.5) & (losers['mfe_pct'] < 4.0)]
    
    print("\n[亏损单病理结构归因 (Loser Pathology Anatomy)]")
    print(f"* 病因 A [假突破/入场即被套 (MFE < 1.5%)]: {len(losers_fake_breakout)} 笔 ({len(losers_fake_breakout)/len(losers)*100:.1f}%) -> 股票从未产生有效浮盈，开盘直接下跌触碰止损。")
    print(f"* 病因 B [买贵/冲高回落吐光 (MFE >= 4.0%)]:  {len(losers_giveback)} 笔 ({len(losers_giveback)/len(losers)*100:.1f}%) -> 股票盘中曾大幅冲高，但未能锁住利润反向亏损。")
    print(f"* 病因 C [正常震荡损耗 (1.5% <= MFE < 4%)]: {len(losers_normal)} 笔 ({len(losers_normal)/len(losers)*100:.1f}%) -> 窄幅震荡中触碰 3.5% 止损。")
    
    print("\n[MFE (最大浮盈) 阶梯胜率分布]")
    mfe_bins = [
        ('MFE < 1.0%', df_diag['mfe_pct'] < 1.0),
        ('1.0% <= MFE < 3.0%', (df_diag['mfe_pct'] >= 1.0) & (df_diag['mfe_pct'] < 3.0)),
        ('3.0% <= MFE < 6.0%', (df_diag['mfe_pct'] >= 3.0) & (df_diag['mfe_pct'] < 6.0)),
        ('6.0% <= MFE < 10.0%', (df_diag['mfe_pct'] >= 6.0) & (df_diag['mfe_pct'] < 10.0)),
        ('MFE >= 10.0% (大爆发)', df_diag['mfe_pct'] >= 10.0),
    ]
    for label, mask in mfe_bins:
        sub = df_diag[mask]
        wr = (sub['realized_pnl'] > 0).mean() * 100.0 if len(sub) else 0.0
        avg_realized = sub['realized_pnl'].mean() if len(sub) else 0.0
        print(f"* {label:<25s}: {len(sub):>5d} 笔 | 最终胜率: {wr:>5.1f}% | 平均实现收益: {avg_realized:>+6.2f}%")
    print("=" * 125, flush=True)

if __name__ == '__main__':
    run_mae_mfe_diagnostic()
