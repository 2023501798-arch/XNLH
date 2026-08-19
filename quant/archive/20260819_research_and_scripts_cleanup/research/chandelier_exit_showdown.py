# -*- coding: utf-8 -*-
"""
吊灯止损 (Chandelier Exit) vs 3.5% 固定移动止损 实测大对照
=============================================================================
数据源: us_market_100_universe.db (100-Asset 1D Database)
回测区间: 
- 2026 YTD 样本外: 2026.01.02 ~ 2026.08.18 (157 交易日)
- 4.5 年全周期: 2022.01.01 ~ 2026.08.18 (1170 交易日)
"""

import sys
import os
import io
import json
import sqlite3
import pandas as pd
import numpy as np

if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_chandelier_showdown():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset 1D Database from local SQLite...", flush=True)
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
        for t in s_data['tickers']:
            ticker_to_sector[t] = sec_id
            
    dates = sorted(piv_close.index)
    
    # 预计算 ATR(14)
    prev_close = piv_close.shift(1)
    tr1 = piv_high - piv_low
    tr2 = (piv_high - prev_close).abs()
    tr3 = (piv_low - prev_close).abs()
    tr = pd.concat([tr1.stack(), tr2.stack(), tr3.stack()], axis=1).max(axis=1).unstack()
    atr14 = tr.rolling(14).mean()

    # 预计算每日零前视选股
    daily_selection_map = {}
    for cur_ts in dates[30:]:
        sub_c = piv_close[piv_close.index < cur_ts]
        sub_h = piv_high[piv_high.index < cur_ts]
        sub_l = piv_low[piv_low.index < cur_ts]
        sub_v = piv_vol[piv_vol.index < cur_ts]
        if len(sub_c) < 20: continue
        
        # 1. 宏观门控 (QQQ > EMA20)
        if 'QQQ' in sub_c.columns:
            qqq_c = sub_c['QQQ']
            qqq_ema20 = qqq_c.ewm(span=20, adjust=False).mean().iloc[-1]
            if qqq_c.iloc[-1] < qqq_ema20:
                daily_selection_map[cur_ts] = []
                continue
                
        # 2. 行业雷达
        sec_scores = {}
        for sec_id, s_data in tax.items():
            valid_t = [t for t in s_data['tickers'] if t in sub_c.columns]
            if len(valid_t) < 2: continue
            
            c_now = sub_c[valid_t].iloc[-1]
            c_3d = sub_c[valid_t].iloc[-4] if len(sub_c) >= 4 else sub_c[valid_t].iloc[0]
            sec_ret3d = (c_now / c_3d - 1.0).mean()
            
            ema20 = sub_c[valid_t].ewm(span=20, adjust=False).mean().iloc[-1]
            breadth = (c_now > ema20).mean()
            
            v_now = sub_v[valid_t].iloc[-1]
            v_20d = sub_v[valid_t].rolling(20).mean().iloc[-1]
            vol_exp = (v_now / (v_20d + 1e-6)).mean()
            
            s_score = 50.0 * sec_ret3d * 100.0 + 60.0 * (breadth - 0.5) + 20.0 * min(vol_exp, 3.0)
            sec_scores[sec_id] = s_score
            
        if not sec_scores: continue
        top2_secs = sorted(sec_scores.items(), key=lambda x: x[1], reverse=True)[:2]
        top2_sec_ids = [x[0] for x in top2_secs]
        
        # 3. 个股能量
        cands = []
        for s_id in top2_sec_ids:
            cands.extend([t for t in tax[s_id]['tickers'] if t in sub_c.columns])
        cands = list(set(cands))
        
        stk_scores = []
        for t in cands:
            c_now = sub_c[t].iloc[-1]
            c_1d = sub_c[t].iloc[-2] if len(sub_c) >= 2 else c_now
            ret_1d = (c_now / c_1d - 1.0) * 100.0
            
            v_now = sub_v[t].iloc[-1]
            v_20d = sub_v[t].rolling(20).mean().iloc[-1]
            vol_surge = (v_now / (v_20d + 1e-6))
            
            ema20 = sub_c[t].ewm(span=20, adjust=False).mean().iloc[-1]
            trend_dist = (c_now / ema20 - 1.0) * 100.0
            
            energy = 0.40 * ret_1d + 0.30 * min(vol_surge, 3.0) * 5.0 + 0.30 * trend_dist
            stk_scores.append((t, energy))
            
        top3_stks = [x[0] for x in sorted(stk_scores, key=lambda x: x[1], reverse=True)[:3]]
        daily_selection_map[cur_ts] = top3_stks

    # 定义测试方案
    test_configs = [
        {'name': '【基准: 3.5% 固定移动止损】 👑', 'mode': 'fixed_pct', 'pct': 0.035, 'k': 0.0},
        {'name': '【吊灯 A: 0.50x ATR (极紧)】', 'mode': 'chandelier', 'pct': 0.0, 'k': 0.50},
        {'name': '【吊灯 B: 0.75x ATR (紧密)】', 'mode': 'chandelier', 'pct': 0.0, 'k': 0.75},
        {'name': '【吊灯 C: 1.00x ATR (敏捷)】', 'mode': 'chandelier', 'pct': 0.0, 'k': 1.00},
        {'name': '【吊灯 D: 1.25x ATR (均衡)】', 'mode': 'chandelier', 'pct': 0.0, 'k': 1.25},
        {'name': '【吊灯 E: 1.50x ATR (宽幅)】', 'mode': 'chandelier', 'pct': 0.0, 'k': 1.50},
        {'name': '【吊灯 F: 2.00x ATR (趋势)】', 'mode': 'chandelier', 'pct': 0.0, 'k': 2.00},
        {'name': '【吊灯 G: 2.50x ATR (极宽)】', 'mode': 'chandelier', 'pct': 0.0, 'k': 2.50},
    ]

    # 1. 2026 YTD 测试
    start_ytd = pd.to_datetime('2026-01-01')
    end_ytd = pd.to_datetime('2026-08-18')
    trading_dates_ytd = [d for d in dates if start_ytd <= d <= end_ytd and d.weekday() < 5]

    print("\n" + "="*135)
    print(f"       CHANDELIER EXIT VS FIXED TRAILING STOP (YTD 2026: 2026.01.02 ~ 2026.08.18, {len(trading_dates_ytd)} 交易日)")
    print("="*135)
    print(f"{'止损机制方案 (Exit Mechanism)':<34} | {'YTD 累计净收益':<14} | {'年化收益':<10} | {'最大回撤':<10} | {'夏普比率':<8} | {'盈亏比':<7} | {'胜率':<6} | {'平均持仓':<8} | {'交易笔数':<6}")
    print("-" * 135)

    for cfg in test_configs:
        res = simulate_backtest(dates, trading_dates_ytd, piv_open, piv_high, piv_low, piv_close, piv_vol, atr14, daily_selection_map, cfg)
        print(f"{cfg['name']:<32} | {res['cum_ret_str']:>14} | {res['ann_ret_str']:>10} | {res['mdd_str']:>10} | {res['sharpe']:>8.2f} | {res['pf']:>7.2f} | {res['wr']:>6.1f}% | {res['avg_hold']:>6.1f} 天 | {res['trades']:>6} 笔")
    print("="*135)

    # 2. 4.5 年全周期测试
    all_trading_dates = [d for d in dates[35:] if d.weekday() < 5]
    print("\n" + "="*135)
    print(f"       FULL CYCLE 4.5-YEAR HISTORICAL AUDIT (2022.01.01 ~ 2026.08.18, {len(all_trading_dates)} 交易日)")
    print("="*135)
    print(f"{'止损机制方案 (Exit Mechanism)':<34} | {'全周期累计收益':<14} | {'年化收益':<10} | {'最大回撤':<10} | {'夏普比率':<8} | {'盈亏比':<7} | {'胜率':<6} | {'平均持仓':<8} | {'交易笔数':<6}")
    print("-" * 135)

    for cfg in test_configs:
        res = simulate_backtest(dates, all_trading_dates, piv_open, piv_high, piv_low, piv_close, piv_vol, atr14, daily_selection_map, cfg)
        print(f"{cfg['name']:<32} | {res['cum_ret_str']:>14} | {res['ann_ret_str']:>10} | {res['mdd_str']:>10} | {res['sharpe']:>8.2f} | {res['pf']:>7.2f} | {res['wr']:>6.1f}% | {res['avg_hold']:>6.1f} 天 | {res['trades']:>6} 笔")
    print("="*135)


def simulate_backtest(all_dates, eval_dates, piv_open, piv_high, piv_low, piv_close, piv_vol, atr14, daily_selection_map, cfg):
    mode = cfg['mode']
    pct = cfg['pct']
    k = cfg['k']

    taker_fee = 0.0005
    slippage = 0.0002
    cost_per_trade = taker_fee + slippage  # 单边 0.07%
    roundtrip_cost = cost_per_trade * 2.0  # 双边 0.14%

    active_positions = {}
    trade_pnls = []
    trade_holds = []
    daily_navs = []
    
    cash = 10000.0
    weights = [0.40, 0.30, 0.20, 0.05, 0.05]
    max_slots = 5

    eval_set = set(eval_dates)
    first_eval_date = eval_dates[0]

    for d in all_dates:
        if d < first_eval_date:
            continue
        if d not in eval_set:
            continue

        # 1. 每日开盘检查平仓
        closed_syms = []
        for sym, pos in list(active_positions.items()):
            pos['hold_days'] += 1
            if sym not in piv_open.columns or pd.isna(piv_open.loc[d, sym]):
                continue
                
            o_p = piv_open.loc[d, sym]
            h_p = piv_high.loc[d, sym]
            l_p = piv_low.loc[d, sym]
            c_p = piv_close.loc[d, sym]
            cur_atr = atr14.loc[d, sym] if sym in atr14.columns and not pd.isna(atr14.loc[d, sym]) else pos['highest_price'] * 0.035

            if h_p > pos['highest_price']:
                pos['highest_price'] = h_p

            if mode == 'fixed_pct':
                stop_p = pos['highest_price'] * (1.0 - pct)
            elif mode == 'chandelier':
                stop_p = pos['highest_price'] - k * cur_atr
            else:
                stop_p = pos['highest_price'] * (1.0 - 0.035)

            is_stopped = False
            exit_p = c_p

            if l_p <= stop_p:
                is_stopped = True
                exit_p = max(stop_p, l_p)
            elif pos['hold_days'] >= 5:
                is_stopped = True
                exit_p = c_p

            if is_stopped:
                pos_val = pos['shares'] * exit_p
                net_val = pos_val * (1.0 - cost_per_trade)
                cash += net_val
                
                ret = (exit_p / pos['entry_price'] - 1.0) - roundtrip_cost
                trade_pnls.append(ret)
                trade_holds.append(pos['hold_days'])
                closed_syms.append(sym)

        for s in closed_syms:
            del active_positions[s]

        # 2. 开新仓
        if d in daily_selection_map:
            top_stks = daily_selection_map[d]
            # 计算总权益
            curr_equity = cash
            for s, pos in active_positions.items():
                c = piv_close.loc[d, s] if s in piv_close.columns and not pd.isna(piv_close.loc[d, s]) else pos['highest_price']
                curr_equity += pos['shares'] * c

            for rank_idx, sym in enumerate(top_stks):
                if len(active_positions) >= max_slots:
                    break
                if sym in active_positions:
                    continue
                if sym not in piv_open.columns or pd.isna(piv_open.loc[d, sym]):
                    continue
                    
                prev_c = piv_close.shift(1).loc[d, sym]
                open_p = piv_open.loc[d, sym]
                if pd.isna(prev_c) or prev_c <= 0: continue
                
                gap = (open_p / prev_c - 1.0) * 100.0
                if gap >= 3.0:  # 防接盘跳空过滤
                    continue
                    
                w = weights[rank_idx] if rank_idx < len(weights) else 0.05
                budget = curr_equity * w
                if cash < budget * 0.9:
                    budget = cash * 0.95
                if budget < 50.0:
                    continue

                shares = (budget * (1.0 - cost_per_trade)) / open_p
                cash -= budget
                
                active_positions[sym] = {
                    'entry_date': d,
                    'entry_price': open_p,
                    'highest_price': open_p,
                    'shares': shares,
                    'budget': budget,
                    'hold_days': 0
                }

        # 3. 记录当日收盘总净值
        daily_val = cash
        for s, pos in active_positions.items():
            c = piv_close.loc[d, s] if s in piv_close.columns and not pd.isna(piv_close.loc[d, s]) else pos['highest_price']
            daily_val += pos['shares'] * c
        daily_navs.append(daily_val)

    if not daily_navs or len(daily_navs) < 2:
        return {'cum_ret_str': '+0.0%', 'ann_ret_str': '+0.0%', 'mdd_str': '0.0%', 'sharpe': 0, 'pf': 0, 'wr': 0, 'avg_hold': 0, 'trades': 0}

    s_nav = pd.Series(daily_navs)
    cum_ret = (s_nav.iloc[-1] / s_nav.iloc[0] - 1.0) * 100.0
    
    n_days = len(s_nav)
    ann_ret = (1.0 + cum_ret / 100.0) ** (252.0 / max(n_days, 1)) - 1.0 if cum_ret > -100 else -1.0
    ann_ret *= 100.0
    
    cum_max = s_nav.cummax()
    drawdown = (s_nav - cum_max) / cum_max
    mdd = drawdown.min() * 100.0
    
    daily_rets = s_nav.pct_change().dropna()
    mean_r = daily_rets.mean()
    std_r = daily_rets.std()
    sharpe = (mean_r / (std_r + 1e-8)) * np.sqrt(252.0) if std_r > 0 else 0.0
    
    wins = [p for p in trade_pnls if p > 0]
    losses = [p for p in trade_pnls if p <= 0]
    wr = len(wins) / len(trade_pnls) * 100.0 if trade_pnls else 0.0
    sum_w = sum(wins)
    sum_l = abs(sum(losses))
    pf = (sum_w / sum_l) if sum_l > 0 else 99.0
    avg_hold = np.mean(trade_holds) if trade_holds else 0.0

    return {
        'cum_ret_str': f"{cum_ret:+.2f}%",
        'ann_ret_str': f"{ann_ret:+.2f}%",
        'mdd_str': f"{mdd:.2f}%",
        'sharpe': sharpe,
        'pf': pf,
        'wr': wr,
        'avg_hold': avg_hold,
        'trades': len(trade_pnls)
    }

if __name__ == '__main__':
    run_chandelier_showdown()
