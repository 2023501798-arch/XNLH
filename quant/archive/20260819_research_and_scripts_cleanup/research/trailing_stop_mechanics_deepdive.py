# -*- coding: utf-8 -*-
"""
移动止损机制深度解剖与持仓周期还原 (Trailing Stop Mechanics Deepdive)
=============================================================================
彻底拆解为什么出现"1天就被移动止损踢出去":
1. 现状剖析: 盘中 High-to-Low 极值波动率 (CRDO、ARM 等单日振幅常达 5%~8%),
   导致 3.5% 的 naive High/Low 跟踪在 T+1 日几乎 100% 被日内杂波触发。

对比 4 种机构级出场机制:
- Mode 1 [现状基准]: Naive 3.5% High-Low 移动止损 (单日冲高回踩即平仓)
- Mode 2 [盈利激活型移动锁盈 (Profit-Activated Trailing)]: 
  * 初始设 5.0% 结构硬止损防暴雷
  * 浮盈超过 +5.0% 后才启动 4.0% 移动锁盈，没到 +5% 前给足 5 天日内呼吸空间！
- Mode 3 [日线收盘价破位 (Close-based EMA20/Trailing)]:
  * 不看盘中瞬时插针，只看每日 20:00 UTC 收盘价是否跌破 EMA20 或高点回撤 5%
- Mode 4 [纯 5D 黄金波段 (Pure 5D Swing with 5% Hard SL)]:
  * 除非跌破 -5.0% 硬止损，否则严格持有满 5 天，吃满整波主升浪
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_mechanics_deepdive():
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
    piv_ema20 = piv_close.ewm(span=20).mean()
    
    ticker_to_sector = {}
    for sec_id, s_data in tax.items():
        for t in s_data['tickers']:
            ticker_to_sector[t] = sec_id
            
    dates = sorted(piv_close.index)
    start_ytd = pd.to_datetime('2026-01-01')
    trading_dates_ytd = [d for d in dates if d >= start_ytd and d.weekday() < 5]
    
    # 预计算每日选股
    daily_selection_map = {}
    for cur_ts in trading_dates_ytd:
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
                candidates.append({'symbol': sym, 'score': score})
                
        if candidates:
            candidates.sort(key=lambda x: x['score'], reverse=True)
            daily_selection_map[cur_ts.date()] = candidates[:3]

    def test_exit_mode(mode='NAIVE_35'):
        initial_cash = 10000.0
        cash = initial_cash
        positions = {}
        daily_nav_records = []
        completed_trades = []
        
        for cur_ts in trading_dates_ytd:
            cur_date = cur_ts.date()
            cur_idx = dates.index(cur_ts)
            
            # 1. 检查已有持仓
            closed_syms = []
            for sym, pos in list(positions.items()):
                pos['hold_count'] += 1
                c_high = piv_high[sym].iloc[cur_idx]
                c_low = piv_low[sym].iloc[cur_idx]
                c_close = piv_close[sym].iloc[cur_idx]
                c_ema = piv_ema20[sym].iloc[cur_idx]
                
                if np.isnan(c_close): continue
                if c_high > pos['highest_p']: pos['highest_p'] = c_high
                
                is_stopped = False
                exit_price = c_close
                reason = '5D_EXPIRE'
                
                if mode == 'NAIVE_35':
                    # 现状：盘中只要跌破 highest_p - 3.5% 立即平仓
                    if (c_low / pos['highest_p'] - 1.0) <= -0.035:
                        is_stopped = True
                        exit_price = pos['highest_p'] * (1.0 - 0.035)
                        reason = 'TRAILING_STOP'
                    elif pos['hold_count'] >= 5:
                        is_stopped = True
                        exit_price = c_close
                        reason = '5D_EXPIRE'
                        
                elif mode == 'PROFIT_ACTIVATED_TRAIL':
                    # 方案 2: 初始 5% 硬止损；浮盈达到 +5% 后启动 4.0% 移动锁盈
                    profit_from_entry = (pos['highest_p'] / pos['entry_price'] - 1.0)
                    if (c_low / pos['entry_price'] - 1.0) <= -0.050:
                        is_stopped = True
                        exit_price = pos['entry_price'] * (1.0 - 0.050)
                        reason = 'INITIAL_HARD_SL'
                    elif profit_from_entry >= 0.050 and (c_low / pos['highest_p'] - 1.0) <= -0.040:
                        is_stopped = True
                        exit_price = pos['highest_p'] * (1.0 - 0.040)
                        reason = 'PROFIT_LOCKED_TS'
                    elif pos['hold_count'] >= 5:
                        is_stopped = True
                        exit_price = c_close
                        reason = '5D_EXPIRE'
                        
                elif mode == 'CLOSE_BASED_EMA20':
                    # 方案 3: 不看盘中插针，收盘跌破 EMA20 或满 5 天平仓 (配 6% 硬止损)
                    if (c_low / pos['entry_price'] - 1.0) <= -0.060:
                        is_stopped = True
                        exit_price = pos['entry_price'] * (1.0 - 0.060)
                        reason = 'HARD_SL'
                    elif c_close < c_ema or pos['hold_count'] >= 5:
                        is_stopped = True
                        exit_price = c_close
                        reason = 'CLOSE_EMA_OR_5D'
                        
                elif mode == 'PURE_5D_HOLD':
                    # 方案 4: 除非跌破 -5% 硬止损，否则 100% 吃满 5 天
                    if (c_low / pos['entry_price'] - 1.0) <= -0.050:
                        is_stopped = True
                        exit_price = pos['entry_price'] * (1.0 - 0.050)
                        reason = 'HARD_SL'
                    elif pos['hold_count'] >= 5:
                        is_stopped = True
                        exit_price = c_close
                        reason = '5D_FULL_HOLD'
                        
                if is_stopped:
                    pos_val = pos['shares'] * exit_price
                    fee_cost = pos_val * 0.0007
                    net_val = pos_val - fee_cost
                    cash += net_val
                    
                    trade_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - 0.0014) * 100.0
                    completed_trades.append({
                        'symbol': sym, 'hold_days': pos['hold_count'],
                        'pnl_pct': trade_pnl_pct, 'pnl_usd': net_val - (pos['shares'] * pos['entry_price']),
                        'reason': reason
                    })
                    closed_syms.append(sym)
                    
            for s in closed_syms: del positions[s]
                
            # 2. 开仓新机会 (阶梯分配)
            avail_slots = 5 - len(positions)
            if avail_slots > 0 and cur_date in daily_selection_map:
                cands = daily_selection_map[cur_date]
                valid_cands = [c for c in cands if c['symbol'] not in positions]
                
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
                    weights = [0.40, 0.30, 0.20][:len(filtered_cands)]
                    for c, w in zip(filtered_cands[:avail_slots], weights):
                        slot_budget = current_portfolio_nav * w
                        if slot_budget < 100.0: break
                        open_p = piv_open[c['symbol']].iloc[cur_idx]
                        if np.isnan(open_p) or open_p <= 0: continue
                        fee = slot_budget * 0.0007
                        shares = (slot_budget - fee) / open_p
                        cash -= slot_budget
                        positions[c['symbol']] = {
                            'entry_price': open_p, 'shares': shares,
                            'hold_count': 0, 'highest_p': open_p
                        }
                        
            # 3. 记录 NAV
            current_nav = cash
            for sym, pos in positions.items():
                c_p = piv_close[sym].iloc[cur_idx]
                current_nav += pos['shares'] * (c_p if not np.isnan(c_p) and c_p > 0 else pos['entry_price'])
            daily_nav_records.append({'date': cur_ts, 'nav': current_nav})
            
        df_res = pd.DataFrame(daily_nav_records)
        df_res['return_pct'] = (df_res['nav'] / initial_cash - 1.0) * 100.0
        df_res['peak'] = df_res['nav'].cummax()
        df_res['drawdown'] = (df_res['nav'] - df_res['peak']) / df_res['peak'] * 100.0
        tdf = pd.DataFrame(completed_trades)
        
        tot_ret = df_res['return_pct'].iloc[-1]
        mdd = df_res['drawdown'].min()
        ann_ret = tot_ret * (252 / len(trading_dates_ytd))
        daily_rets = df_res['nav'].pct_change().dropna()
        sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() > 0 else 0.0
        
        t_count = len(tdf)
        wr = (tdf['pnl_pct'] > 0).mean() * 100.0 if t_count else 0.0
        pf = abs(tdf[tdf['pnl_pct'] > 0]['pnl_usd'].sum() / (tdf[tdf['pnl_pct'] <= 0]['pnl_usd'].sum() + 1e-8)) if t_count else 0.0
        avg_hold = tdf['hold_days'].mean() if t_count else 0.0
        
        return {
            'tot_ret': tot_ret, 'mdd': mdd, 'ann_ret': ann_ret,
            'sharpe': sharpe, 'pf': pf, 'wr': wr, 'trades': t_count,
            'avg_hold': avg_hold, 'tdf': tdf
        }

    modes = [
        ('1. [现状基准] Naive 3.5% 移动止损 (单日冲高回踩即平仓)', 'NAIVE_35'),
        ('2. [方案 A] 浮盈激活型移动锁盈 (盈利>5%启动4%锁盈, 防日内被洗)', 'PROFIT_ACTIVATED_TRAIL'),
        ('3. [方案 B] 日线收盘价破位 (不看盘中插针, 收盘破EMA20平仓)', 'CLOSE_BASED_EMA20'),
        ('4. [方案 C] 纯 5D 黄金波段持有 (严格拿满5天, 5%硬止损底线)', 'PURE_5D_HOLD'),
    ]

    print("=" * 135)
    print("       EXIT MECHANICS & HOLDING DURATION DEEPDIVE (YTD 2026: 2026.01.01 ~ 2026.08.18)")
    print("=" * 135)
    print(f"{'退出与止损机制方案 (Exit Mechanism)':<55s} | {'YTD 收益率':>10s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'平均持仓':>6s} | {'交易笔数':>6s}")
    print("-" * 135)
    
    for label, m_key in modes:
        res = test_exit_mode(m_key)
        print(f"{label:<55s} | {res['tot_ret']:>+9.2f}% | {res['mdd']:>7.2f}% | {res['sharpe']:>8.2f} | {res['pf']:>6.2f} | {res['avg_hold']:>5.1f}天 | {res['trades']:>6d}", flush=True)

    print("=" * 135)
    
    # 打印 方案 A 和 方案 C 的平均持仓分布
    res_a = test_exit_mode('PROFIT_ACTIVATED_TRAIL')
    print("\n[方案 A: 浮盈激活型移动锁盈的持仓天数分布]")
    print(res_a['tdf']['hold_days'].value_counts().sort_index().to_string())

if __name__ == '__main__':
    run_mechanics_deepdive()
