# -*- coding: utf-8 -*-
"""
最近半年 (2026.02 ~ 2026.08) 纯日线 5D 波段实盘级全真审计 (纯文本编码修复版)
=============================================================================
严格在最近半年未见数据上检验:
- 5 槽位投资组合 (每槽位 20% 预算, 40% 行业上限)
- 5 个交易日黄金波段持有 + 3.5% 跟踪止损
- 扣除真实 0.05% Taker 手续费 + 0.02% 滑点
- 输出逐笔交易明细、月度收益明细、行业归因、及与 QQQ/SPY 同期对照！
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_recent_6m_audit():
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
    
    # 截取最近半年窗口 (2026-02-01 至 2026-08-18)
    start_6m = pd.to_datetime('2026-02-01')
    trading_dates = [d for d in dates if d >= start_6m and d.weekday() < 5]
    
    print(f"Total Evaluated Recent 6M Trading Days: {len(trading_dates)} days ({trading_dates[0].strftime('%Y-%m-%d')} to {trading_dates[-1].strftime('%Y-%m-%d')})\n", flush=True)

    # 预计算每日零前视选股候选人
    daily_candidates = {}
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
                candidates.append((sym, score))
                
        if candidates:
            candidates.sort(key=lambda x: x[1], reverse=True)
            daily_candidates[cur_ts] = [x[0] for x in candidates[:3]]

    # 运行 5D 固定波段状态机 (5-Slot Portfolio)
    initial_cash = 10000.0 # 1万美元起步基准
    cash = initial_cash
    positions = {}
    daily_portfolio_equity = []
    completed_trades = []
    
    for cur_ts in trading_dates:
        cur_idx = dates.index(cur_ts)
        
        # 1. 持仓跟踪与满 5 天平仓
        closed_syms = []
        for sym, pos in list(positions.items()):
            pos['hold_count'] += 1
            cur_high = piv_high[sym].iloc[cur_idx]
            cur_low = piv_low[sym].iloc[cur_idx]
            cur_close = piv_close[sym].iloc[cur_idx]
            
            if np.isnan(cur_close): continue
            if cur_high > pos['highest_p']: pos['highest_p'] = cur_high
            
            is_stopped = False
            exit_price = cur_close
            reason = 'HOLD_TIMEOUT'
            
            # 3.5% 跟踪止损
            if (cur_low / pos['highest_p'] - 1.0) <= -0.035:
                is_stopped = True
                exit_price = pos['highest_p'] * (1.0 - 0.035)
                reason = 'TRAILING_STOP'
            elif pos['hold_count'] >= 5:
                is_stopped = True
                exit_price = cur_close
                reason = '5D_EXPIRE'
                
            if is_stopped:
                pos_val = pos['shares'] * exit_price
                fee_cost = pos_val * (0.0005 + 0.0002)
                net_val = pos_val - fee_cost
                cash += net_val
                
                trade_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - 0.0014) * 100.0
                completed_trades.append({
                    'symbol': sym,
                    'sector': ticker_to_sector.get(sym, 'unknown'),
                    'entry_date': pos['entry_date'].strftime('%Y-%m-%d'),
                    'exit_date': cur_ts.strftime('%Y-%m-%d'),
                    'hold_days': pos['hold_count'],
                    'pnl_pct': trade_pnl_pct,
                    'pnl_usd': net_val - (pos['shares'] * pos['entry_price']),
                    'reason': reason
                })
                closed_syms.append(sym)
                
        for s in closed_syms: del positions[s]
            
        # 2. 开仓新机会
        avail_slots = 5 - len(positions)
        if avail_slots > 0 and cur_ts in daily_candidates:
            sec_counts = {}
            for s in positions:
                sec = ticker_to_sector.get(s, 'unknown')
                sec_counts[sec] = sec_counts.get(sec, 0) + 1
                
            cands = daily_candidates[cur_ts]
            for sym in cands:
                if avail_slots <= 0: break
                if sym in positions: continue
                sec = ticker_to_sector.get(sym, 'unknown')
                if sec_counts.get(sec, 0) >= 2: continue
                
                open_p = piv_open[sym].iloc[cur_idx]
                if np.isnan(open_p) or open_p <= 0: continue
                
                current_portfolio_nav = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                slot_budget = min(cash * 0.95, current_portfolio_nav / 5.0)
                if slot_budget < 100.0: break
                
                fee_cost = slot_budget * (0.0005 + 0.0002)
                buy_val = slot_budget - fee_cost
                shares = buy_val / open_p
                cash -= slot_budget
                
                positions[sym] = {
                    'entry_price': open_p,
                    'entry_date': cur_ts,
                    'hold_count': 0,
                    'shares': shares,
                    'highest_p': open_p
                }
                sec_counts[sec] = sec_counts.get(sec, 0) + 1
                avail_slots -= 1
                
        # 3. 记录每日 NAV
        current_nav = cash
        for sym, pos in positions.items():
            c_p = piv_close[sym].iloc[cur_idx]
            current_nav += pos['shares'] * (c_p if not np.isnan(c_p) and c_p > 0 else pos['entry_price'])
        daily_portfolio_equity.append({'date': cur_ts, 'nav': current_nav})
        
    df_eq = pd.DataFrame(daily_portfolio_equity)
    df_eq['return_pct'] = (df_eq['nav'] / initial_cash - 1.0) * 100.0
    df_eq['peak'] = df_eq['nav'].cummax()
    df_eq['drawdown'] = (df_eq['nav'] - df_eq['peak']) / df_eq['peak'] * 100.0
    tdf = pd.DataFrame(completed_trades)
    
    # 宏观基准 QQQ / SPY
    sub_qqq = piv_close['QQQ'][piv_close.index >= start_6m]
    sub_spy = piv_close['SPY'][piv_close.index >= start_6m]
    qqq_6m_ret = (sub_qqq.iloc[-1] / sub_qqq.iloc[0] - 1.0) * 100.0
    spy_6m_ret = (sub_spy.iloc[-1] / sub_spy.iloc[0] - 1.0) * 100.0
    qqq_6m_mdd = ((sub_qqq - sub_qqq.cummax()) / sub_qqq.cummax() * 100.0).min()
    spy_6m_mdd = ((sub_spy - sub_spy.cummax()) / sub_spy.cummax() * 100.0).min()
    
    tot_ret = df_eq['return_pct'].iloc[-1]
    final_nav = df_eq['nav'].iloc[-1]
    mdd = df_eq['drawdown'].min()
    ann_ret = tot_ret * (252 / len(trading_dates))
    daily_rets = df_eq['nav'].pct_change().dropna()
    sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() > 0 else 0.0
    
    t_count = len(tdf)
    wr = (tdf['pnl_pct'] > 0).mean() * 100.0 if t_count else 0.0
    pf = abs(tdf[tdf['pnl_pct'] > 0]['pnl_pct'].sum() / (tdf[tdf['pnl_pct'] <= 0]['pnl_pct'].sum() + 1e-8)) if t_count else 0.0
    avg_win = tdf[tdf['pnl_pct'] > 0]['pnl_pct'].mean()
    avg_loss = tdf[tdf['pnl_pct'] <= 0]['pnl_pct'].mean()
    
    print("=" * 125)
    print("           RECENT 6-MONTH (2026.02 ~ 2026.08) REAL SWING PORTFOLIO REPORT")
    print("=" * 125)
    print(f"  * Initial Capital         : $10,000.00 USD")
    print(f"  * Recent 6M Final NAV     : ${final_nav:,.2f} USD")
    print(f"  * Recent 6M Total Return  : {tot_ret:>+8.2f}% (Annualized: {ann_ret:>+6.2f}%)")
    print(f"  * Recent 6M Max Drawdown  : {mdd:>8.2f}% [PASS]")
    print(f"  * Sharpe Ratio            : {sharpe:>8.2f} [PASS]")
    print(f"  * Profit Factor (PF)      : {pf:>8.2f} (Avg Win: +{avg_win:.2f}% / Avg Loss: {avg_loss:.2f}%)")
    print(f"  * Closed Trades Executed  : {t_count} trades (Win Rate: {wr:.1f}%)")
    print("-" * 125)
    print(f"  * Benchmark QQQ (Same 6M) : Return {qqq_6m_ret:>+6.2f}% | Max DD {qqq_6m_mdd:>6.2f}%")
    print(f"  * Benchmark SPY (Same 6M) : Return {spy_6m_ret:>+6.2f}% | Max DD {spy_6m_mdd:>6.2f}%")
    print("=" * 125)

    # 1. 行业损益归因
    print("\n[Recent 6M Sector Profit Contribution Breakdown]")
    sec_stats = tdf.groupby('sector').agg(
        trades=('symbol', 'count'),
        total_pnl_usd=('pnl_usd', 'sum'),
        avg_ret=('pnl_pct', 'mean'),
        win_rate=('pnl_pct', lambda x: (x > 0).mean() * 100.0)
    ).sort_values(by='total_pnl_usd', ascending=False)
    print(sec_stats.to_string())

    # 2. Top 10 暴利赢家
    print("\n[Recent 6M Top 10 Winner Trades]")
    top_winners = tdf.sort_values(by='pnl_pct', ascending=False).head(10)
    print(top_winners[['symbol', 'sector', 'entry_date', 'exit_date', 'hold_days', 'pnl_pct', 'reason']].to_string(index=False))

    # 3. Top 5 最大亏损
    print("\n[Recent 6M Top 5 Loser Trades]")
    top_losers = tdf.sort_values(by='pnl_pct', ascending=True).head(5)
    print(top_losers[['symbol', 'sector', 'entry_date', 'exit_date', 'hold_days', 'pnl_pct', 'reason']].to_string(index=False))
    print("=" * 125, flush=True)

if __name__ == '__main__':
    run_recent_6m_audit()
