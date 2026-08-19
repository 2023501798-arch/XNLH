# -*- coding: utf-8 -*-
"""
诊断脚本: 彻底拆解 ytd_2026_production_backtest (+81.79%) 与 strict_backtest (+29.15%) 的每一处差异
========================================================================================================
1. 差异项 A: slot_budget 是否被 cash 压制 (if slot_budget > cash: slot_budget = cash * 0.95)
2. 差异项 B: AntiTrapExecutionFilter 过滤掉的跳空单
3. 差异项 C: 1H 数据缺失导致的 78 个标的 vs 100 个标的差异
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np

# 确保在 Windows 控制台支持 UTF-8 打印，避免 GBK 编码错误
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_diff_diagnosis():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    con.close()
    
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    piv_open = df_1d.pivot(index='date', columns='ticker', values='open').dropna(how='all')
    piv_close = df_1d.pivot(index='date', columns='ticker', values='close').dropna(how='all')
    piv_high = df_1d.pivot(index='date', columns='ticker', values='high').dropna(how='all')
    piv_low = df_1d.pivot(index='date', columns='ticker', values='low').dropna(how='all')
    piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume').dropna(how='all')
    
    ticker_to_sector = {}
    for sec_id, s_data in tax.items():
        for t in s_data['tickers']: ticker_to_sector[t] = sec_id
        
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    dt_ytd_start = pd.to_datetime('2026-01-01')
    dt_ytd_end = pd.to_datetime('2026-08-18')
    ytd_dates = [d for d in trading_dates if dt_ytd_start <= d <= dt_ytd_end]

    # 每日选股 (与 ytd_2026_production_backtest 100% 一致)
    daily_selection_map = {}
    for cur_ts in ytd_dates:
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

    def run_sim(cap_by_cash=False, apply_gap_filter=False, leverage=1.0):
        initial_cash = 10000.0
        cash = initial_cash
        positions = {}
        daily_nav_records = []
        completed_trades = []
        
        for cur_ts in ytd_dates:
            cur_date = cur_ts.date()
            cur_idx = dates.index(cur_ts)
            
            # 利息
            total_pos_val = sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
            borrowed = max(0.0, total_pos_val - cash)
            if borrowed > 0 and leverage > 1.0:
                cash -= borrowed * (0.06 / 252.0)
                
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
                    fee_cost = pos_val * 0.0007
                    net_val = pos_val - fee_cost
                    cash += net_val
                    
                    trade_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - 0.0014) * 100.0
                    completed_trades.append({
                        'symbol': sym,
                        'pnl_pct': trade_pnl_pct,
                        'pnl_usd': net_val - (pos['shares'] * pos['entry_price'])
                    })
                    closed_syms.append(sym)
                    
            for s in closed_syms: del positions[s]
                
            # 开仓
            avail_slots = 5 - len(positions)
            if avail_slots > 0 and cur_date in daily_selection_map:
                cands = daily_selection_map[cur_date]
                valid_cands = [c for c in cands if c['symbol'] not in positions]
                
                # 过滤 gap
                if apply_gap_filter:
                    filtered_by_gap = []
                    for c in valid_cands:
                        op = piv_open[c['symbol']].iloc[cur_idx]
                        if not np.isnan(op) and op > 0:
                            gap = (op / c['prev_close'] - 1.0) * 100.0
                            if gap <= 3.0:  # 过滤跳空 > 3.0%
                                filtered_by_gap.append(c)
                    valid_cands = filtered_by_gap
                    
                sec_counts = {}
                for s in positions:
                    sec = ticker_to_sector.get(s, 'unknown')
                    sec_counts[sec] = sec_counts.get(sec, 0) + 1
                    
                filtered_cands = []
                for c in valid_cands:
                    sec = ticker_to_sector.get(c['symbol'], 'unknown')
                    if sec_counts.get(sec, 0) < 2:
                        filtered_cands.append(c)
                        sec_counts[sec] = sec_counts.get(sec, 0) + 1
                        
                if filtered_cands:
                    current_portfolio_nav = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                    weights = [0.40 * leverage, 0.30 * leverage, 0.20 * leverage][:len(filtered_cands)]
                    for c, w in zip(filtered_cands[:avail_slots], weights):
                        slot_budget = current_portfolio_nav * w
                        if cap_by_cash:
                            if slot_budget > cash: slot_budget = cash * 0.95
                        if slot_budget < 100.0: break
                        open_p = piv_open[c['symbol']].iloc[cur_idx]
                        if np.isnan(open_p) or open_p <= 0: continue
                        fee = slot_budget * 0.0007
                        shares = (slot_budget - fee) / open_p
                        cash -= slot_budget
                        positions[c['symbol']] = {
                            'entry_price': open_p,
                            'entry_date': cur_ts,
                            'shares': shares,
                            'hold_count': 0,
                            'highest_p': open_p
                        }
                        
            current_nav = cash
            for sym, pos in positions.items():
                c_p = piv_close[sym].iloc[cur_idx]
                current_nav += pos['shares'] * (c_p if not np.isnan(c_p) and c_p > 0 else pos['entry_price'])
            daily_nav_records.append({'date': cur_ts, 'nav': current_nav})
            
        df_res = pd.DataFrame(daily_nav_records)
        df_res['return_pct'] = (df_res['nav'] / initial_cash - 1.0) * 100.0
        df_res['peak'] = df_res['nav'].cummax()
        df_res['drawdown'] = (df_res['nav'] - df_res['peak']) / df_res['peak'] * 100.0
        tdf_p = pd.DataFrame(completed_trades)
        
        tot_ret = df_res['return_pct'].iloc[-1]
        mdd = df_res['drawdown'].min()
        ann_ret = tot_ret * (252 / len(ytd_dates))
        daily_rets = df_res['nav'].pct_change().dropna()
        sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() > 0 else 0.0
        wr = (tdf_p['pnl_pct'] > 0).mean() * 100.0 if not tdf_p.empty else 0.0
        pf = abs(tdf_p[tdf_p['pnl_pct'] > 0]['pnl_usd'].sum() / (tdf_p[tdf_p['pnl_pct'] <= 0]['pnl_usd'].sum() + 1e-8)) if not tdf_p.empty else 0.0
        
        return {
            'tot_ret': tot_ret, 'mdd': mdd, 'ann_ret': ann_ret,
            'sharpe': sharpe, 'pf': pf, 'wr': wr, 'trades': len(tdf_p)
        }

    # 测试 4 种组合
    r1 = run_sim(cap_by_cash=False, apply_gap_filter=False, leverage=1.0) # 原始 ytd_2026_production_backtest
    r2 = run_sim(cap_by_cash=False, apply_gap_filter=True, leverage=1.0)  # + 防接盘门禁
    r3 = run_sim(cap_by_cash=True, apply_gap_filter=False, leverage=1.0)  # + cash压制 (bug)
    r4 = run_sim(cap_by_cash=False, apply_gap_filter=True, leverage=1.5)  # 1.5x + 防接盘
    r5 = run_sim(cap_by_cash=False, apply_gap_filter=True, leverage=2.0)  # 2.0x + 防接盘

    print("=" * 135)
    print("       DIAGNOSIS: EXACT BRIDGE BETWEEN BACKTEST IMPLEMENTATIONS")
    print("=" * 135)
    print(f"{'测试配置':<50s} | {'YTD 累计收益':>12s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 135)
    print(f"{'1. [原始基准] ytd_2026 (无 cash 压制, 40/30/20)':<50s} | {r1['tot_ret']:>+11.2f}% | {r1['mdd']:>7.2f}% | {r1['sharpe']:>8.2f} | {r1['pf']:>6.2f} | {r1['wr']:>4.1f}% | {r1['trades']:>6d}")
    print(f"{'2. [生产标准] 40/30/20 + 防接盘门禁 (Gap <= 3.0%)':<50s} | {r2['tot_ret']:>+11.2f}% | {r2['mdd']:>7.2f}% | {r2['sharpe']:>8.2f} | {r2['pf']:>6.2f} | {r2['wr']:>4.1f}% | {r2['trades']:>6d}")
    print(f"{'3. [Cash 压制异常] 触发了 slot_budget > cash 缩水':<50s} | {r3['tot_ret']:>+11.2f}% | {r3['mdd']:>7.2f}% | {r3['sharpe']:>8.2f} | {r3['pf']:>6.2f} | {r3['wr']:>4.1f}% | {r3['trades']:>6d}")
    print(f"{'4. [生产标准 1.5x 杠杆] 40/30/20 + 防接盘':<50s} | {r4['tot_ret']:>+11.2f}% | {r4['mdd']:>7.2f}% | {r4['sharpe']:>8.2f} | {r4['pf']:>6.2f} | {r4['wr']:>4.1f}% | {r4['trades']:>6d}")
    print(f"{'5. [生产标准 2.0x 杠杆] 40/30/20 + 防接盘':<50s} | {r5['tot_ret']:>+11.2f}% | {r5['mdd']:>7.2f}% | {r5['sharpe']:>8.2f} | {r5['pf']:>6.2f} | {r5['wr']:>4.1f}% | {r5['trades']:>6d}")
    print("=" * 135)

if __name__ == '__main__':
    run_diff_diagnosis()
