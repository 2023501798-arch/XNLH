# -*- coding: utf-8 -*-
"""
Walk-Forward 逐年盲测底层解剖 (复利 vs 单利 vs 槽位影响)
=========================================================
彻底回答为什么出现 2024 (+527%)、2025 (+262%)、2026 (+85%) 与保守版 (+24%) 的差异:
1. 几何级数复利效应 (Compounding with 400+ trades/year) vs 单利加总 (Sum of PnL)
2. 5 槽位激进 (Top1 40%, Top2 30%, Top3 20%) vs 3 槽位保守 (Top1 30%, Top2 25%, Top3 20% + 25% 现金垫)
3. 给出每一年的单利绝对收益、单笔平均收益、复利倍数与最大回撤明细！
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np

cur_dir = os.path.dirname(os.path.abspath(__file__))
proj_root = os.path.abspath(os.path.join(cur_dir, '..', '..'))
if proj_root not in sys.path: sys.path.insert(0, proj_root)

from quant.trading.signal_builder import build_5d_swing_signal
from quant.trading.execution_filter import AntiTrapExecutionFilter

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_wf_deepdive():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    df_1h = pd.read_sql_query("SELECT ts, ticker as symbol, open, high, low, close, volume FROM us_ohlcv_1h ORDER BY ts ASC", con)
    con.close()
    
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    df_1h['ts'] = pd.to_datetime(df_1h['ts'], utc=True)
    
    piv_open = df_1d.pivot(index='date', columns='ticker', values='open').dropna(how='all')
    piv_close = df_1d.pivot(index='date', columns='ticker', values='close').dropna(how='all')
    piv_high = df_1d.pivot(index='date', columns='ticker', values='high').dropna(how='all')
    piv_low = df_1d.pivot(index='date', columns='ticker', values='low').dropna(how='all')
    piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume').dropna(how='all')
    
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    
    exec_filter = AntiTrapExecutionFilter()

    # 每日选股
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

    def test_engine_year(start_year, end_year, max_slots=5, weights=[0.40, 0.30, 0.20], is_compound=True):
        dt_start = pd.to_datetime(f"{start_year}-01-01")
        dt_end = pd.to_datetime(f"{end_year}-12-31") if end_year < 2026 else pd.to_datetime("2026-08-18")
        sim_dates = [d for d in trading_dates if dt_start <= d <= dt_end]
        
        initial_cash = 10000.0
        cash = initial_cash
        positions = {}
        daily_nav_records = []
        completed_trades = []
        
        for cur_ts in sim_dates:
            cur_date = cur_ts.date()
            cur_idx = dates.index(cur_ts)
            
            # 平仓
            closed_syms = []
            for sym, pos in list(positions.items()):
                pos['hold_count'] += 1
                c_high = piv_high[sym].iloc[cur_idx]
                c_low = piv_low[sym].iloc[cur_idx]
                c_close = piv_close[sym].iloc[cur_idx]
                if np.isnan(c_close): continue
                if c_high > pos['highest_p']: pos['highest_p'] = c_high
                
                is_stopped = False
                exit_price = c_close
                if (c_low / pos['highest_p'] - 1.0) <= -0.035:
                    is_stopped = True
                    exit_price = pos['highest_p'] * (1.0 - 0.035)
                elif pos['hold_count'] >= 5:
                    is_stopped = True
                    exit_price = c_close
                    
                if is_stopped:
                    pos_val = pos['shares'] * exit_price
                    fee = pos_val * 0.0007
                    net_val = pos_val - fee
                    cash += net_val
                    trade_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - 0.0014) * 100.0
                    completed_trades.append({'symbol': sym, 'pnl_pct': trade_pnl_pct, 'pnl_usd': net_val - pos['budget']})
                    closed_syms.append(sym)
                    
            for s in closed_syms: del positions[s]
                
            # 开仓
            avail_slots = max_slots - len(positions)
            if avail_slots > 0 and cur_date in daily_selection_map:
                cands = daily_selection_map[cur_date]
                valid_cands = []
                for c in cands:
                    if c['symbol'] in positions: continue
                    open_p = piv_open[c['symbol']].iloc[cur_idx]
                    if np.isnan(open_p) or open_p <= 0: continue
                    action, gap = exec_filter.evaluate_initial_gap(open_p, c['prev_close'])
                    if action in ['DIRECT_BUY', 'WAIT_15M_VWAP']:
                        valid_cands.append((c, open_p))
                        
                if valid_cands:
                    if is_compound:
                        current_nav_base = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                    else:
                        current_nav_base = initial_cash  # 单利固定本金模式
                        
                    for (c, op), w in zip(valid_cands[:avail_slots], weights[:len(valid_cands)]):
                        slot_budget = current_nav_base * w
                        if slot_budget > cash: slot_budget = cash * 0.95
                        if slot_budget < 100.0: break
                        fee = slot_budget * 0.0007
                        shares = (slot_budget - fee) / op
                        cash -= slot_budget
                        positions[c['symbol']] = {'entry_price': op, 'shares': shares, 'budget': slot_budget, 'hold_count': 0, 'highest_p': op}
                        
            c_nav = cash
            for sym, pos in positions.items():
                c_p = piv_close[sym].iloc[cur_idx]
                c_nav += pos['shares'] * (c_p if not np.isnan(c_p) and c_p > 0 else pos['entry_price'])
            daily_nav_records.append(c_nav)
            
        s_nav = pd.Series(daily_nav_records)
        peak = s_nav.cummax()
        mdd = ((s_nav - peak) / peak * 100.0).min()
        tot_ret = (s_nav.iloc[-1] / initial_cash - 1.0) * 100.0
        tdf = pd.DataFrame(completed_trades)
        wr = (tdf['pnl_pct'] > 0).mean() * 100.0 if not tdf.empty else 0.0
        pf = abs(tdf[tdf['pnl_pct'] > 0]['pnl_usd'].sum() / (tdf[tdf['pnl_pct'] <= 0]['pnl_usd'].sum() + 1e-8)) if not tdf.empty else 0.0
        sum_pnl = tdf['pnl_pct'].sum() if not tdf.empty else 0.0
        avg_pnl = tdf['pnl_pct'].mean() if not tdf.empty else 0.0
        d_rets = s_nav.pct_change().dropna()
        sharpe = (d_rets.mean() / d_rets.std() * np.sqrt(252)) if d_rets.std() > 0 else 0.0
        
        return {
            'tot_ret': tot_ret, 'mdd': mdd, 'sharpe': sharpe, 'pf': pf, 'wr': wr,
            'trades': len(tdf), 'sum_pnl': sum_pnl, 'avg_pnl': avg_pnl
        }

    years = [2022, 2023, 2024, 2025, 2026]
    
    print("=" * 135)
    print("       WALK-FORWARD DEEPDIVE: AGGRESSIVE 5-SLOT COMPOUNDING (40/30/20 满仓复利)")
    print("=" * 135)
    print(f"{'年份区间 (Year)':<20s} | {'复利累计收益':>12s} | {'单利累计收益和':>14s} | {'单笔平均收益':>12s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 135)
    for y in years:
        res = test_engine_year(y, y, max_slots=5, weights=[0.40, 0.30, 0.20], is_compound=True)
        lbl = f"{y} 年 (全年)" if y < 2026 else "2026 年 (YTD 8个月)"
        print(f"{lbl:<20s} | {res['tot_ret']:>+11.2f}% | {res['sum_pnl']:>+13.2f}% | {res['avg_pnl']:>+11.2f}% | {res['mdd']:>7.2f}% | {res['sharpe']:>8.2f} | {res['pf']:>6.2f} | {res['wr']:>4.1f}% | {res['trades']:>6d}")
    print("=" * 135)

    print("\n" + "=" * 135)
    print("       WALK-FORWARD DEEPDIVE: CONSERVATIVE 3-SLOT COMPOUNDING (30/25/20 + 25% 现金垫)")
    print("=" * 135)
    print(f"{'年份区间 (Year)':<20s} | {'复利累计收益':>12s} | {'单利累计收益和':>14s} | {'单笔平均收益':>12s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 135)
    for y in years:
        res_c = test_engine_year(y, y, max_slots=3, weights=[0.30, 0.25, 0.20], is_compound=True)
        lbl = f"{y} 年 (全年)" if y < 2026 else "2026 年 (YTD 8个月)"
        print(f"{lbl:<20s} | {res_c['tot_ret']:>+11.2f}% | {res_c['sum_pnl']:>+13.2f}% | {res_c['avg_pnl']:>+11.2f}% | {res_c['mdd']:>7.2f}% | {res_c['sharpe']:>8.2f} | {res_c['pf']:>6.2f} | {res_c['wr']:>4.1f}% | {res_c['trades']:>6d}")
    print("=" * 135, flush=True)

if __name__ == '__main__':
    run_wf_deepdive()
