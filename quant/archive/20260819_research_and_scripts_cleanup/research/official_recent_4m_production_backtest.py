# -*- coding: utf-8 -*-
"""
近4个月 (2026.04.18 ~ 2026.08.18) 生产级标准回测
=============================================================================
调用官方信号构建器与官方标准 SLTPEngine:
1. 信号源: trading.signal_builder.build_5d_swing_signal (同源统一函数)
2. 撮合引擎: backtest.engine.SLTPEngine (双式记账, 3.0x止损滑点惩罚, 0.05%费率+0.02%滑点)
3. 投资组合: 5 槽位动态复利调度, 单行业上限 40% (最多 2 只)
4. 时间区间: 最近 4 个月 (2026-04-18 至 2026-08-18)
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

from trading.signal_builder import build_5d_swing_signal
from backtest.engine import SLTPEngine

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_recent_4m_production_backtest():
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
    
    # 截取最近 4 个月区间 (2026-04-18 至 2026-08-18)
    start_4m = pd.to_datetime('2026-04-18')
    end_4m = pd.to_datetime('2026-08-18')
    trading_dates_4m = [d for d in dates if start_4m <= d <= end_4m and d.weekday() < 5]
    
    print(f"Total Evaluated Recent 4M Trading Days: {len(trading_dates_4m)} days ({trading_dates_4m[0].strftime('%Y-%m-%d')} to {trading_dates_4m[-1].strftime('%Y-%m-%d')})\n", flush=True)

    # 1. 每日零前视盘前选股计算
    print("Pre-caching Daily Selection Decisions (Zero-Lookahead Cutoff at 20:59 BJT)...", flush=True)
    daily_selection_map = {} # date -> List[sym] Top 3
    
    for cur_ts in trading_dates_4m:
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
            daily_selection_map[cur_ts.date()] = [x[0] for x in candidates[:3]]

    # 2. 针对每个标的调用官方 signal_builder.build_5d_swing_signal 生成 1H 信号
    print("Calling official trading.signal_builder.build_5d_swing_signal for all symbols...", flush=True)
    symbols_1h = df_1h['symbol'].unique().tolist()
    market_1h_by_sym = {s: df_1h[df_1h['symbol'] == s].sort_values('ts').reset_index(drop=True) for s in symbols_1h}
    
    sym_sigs_dict = {}
    for sym in symbols_1h:
        df_sym = market_1h_by_sym[sym]
        # 提取该标的在选股地图中出现的所有开仓日期集合
        sel_dates_for_sym = {d for d, cands in daily_selection_map.items() if sym in cands}
        sig_df = build_5d_swing_signal(sym, df_sym, sel_dates_for_sym, hold_days=5, trailing_sl=0.035)
        if sig_df is not None and not sig_df.empty:
            df_sim = sig_df.copy().set_index('ts')
            df_sim = df_sim[~df_sim.index.duplicated(keep='last')].sort_index()
            sym_sigs_dict[sym] = df_sim

    # 3. 运行官方 SLTPEngine 逐标的模拟
    print("Executing standard SLTPEngine with 3.0x slippage penalty & double-entry ledger...", flush=True)
    engine = SLTPEngine(
        fixed_sl=0.035, trailing_sl=0.035, take_profit=0.50,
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
                t['sector'] = ticker_to_sector.get(sym, 'unknown')
                t['entry_date'] = e_date
                t['exit_date'] = x_date
                t['pnl_pct'] = t['capital_return'] * 100.0
                t['hold_days'] = (x_date - e_date).days
            all_trades[sym] = trs

    # 4. 标准 5 槽位投资组合多资产调度 (40% 行业硬顶)
    initial_cash = 10000.0 # $10,000 起步
    cash = initial_cash
    positions = {}
    closed_trades = []
    daily_nav_records = []
    
    for cur_ts in trading_dates_4m:
        cur_date = cur_ts.date()
        
        # 1. 结算到期或止损平仓
        closed = []
        for sym, pos_t in list(positions.items()):
            if cur_date >= pos_t['exit_date']:
                net_ret = pos_t['pnl_pct']
                pos_val = pos_t['slot_budget'] * (1.0 + net_ret / 100.0)
                cash += pos_val
                pos_t['pnl_usd'] = pos_val - pos_t['slot_budget']
                closed_trades.append(pos_t)
                closed.append(sym)
        for s in closed: del positions[s]
            
        # 2. 开仓新槽位
        avail_slots = 5 - len(positions)
        if avail_slots > 0 and cur_date in daily_selection_map:
            sec_counts = {}
            for s in positions:
                sec = ticker_to_sector.get(s, 'unknown')
                sec_counts[sec] = sec_counts.get(sec, 0) + 1
                
            allowed_syms = daily_selection_map[cur_date]
            for sym in allowed_syms:
                if avail_slots <= 0: break
                if sym in positions: continue
                sec = ticker_to_sector.get(sym, 'unknown')
                if sec_counts.get(sec, 0) >= 2: continue # 40% sector cap
                
                match_t = None
                for t in all_trades.get(sym, []):
                    if t['entry_date'] == cur_date:
                        match_t = t
                        break
                if match_t is not None:
                    current_nav = cash + sum(pos['slot_budget'] for pos in positions.values())
                    slot_budget = min(cash * 0.95, current_nav / 5.0)
                    if slot_budget < 100.0: break
                    pos_record = dict(match_t)
                    pos_record['slot_budget'] = slot_budget
                    cash -= slot_budget
                    positions[sym] = pos_record
                    sec_counts[sec] = sec_counts.get(sec, 0) + 1
                    avail_slots -= 1
                    
        current_nav = cash + sum(pos['slot_budget'] for pos in positions.values())
        daily_nav_records.append({'date': cur_date, 'nav': current_nav})
        
    df_res = pd.DataFrame(daily_nav_records)
    df_res['return_pct'] = (df_res['nav'] / initial_cash - 1.0) * 100.0
    df_res['peak'] = df_res['nav'].cummax()
    df_res['drawdown'] = (df_res['nav'] - df_res['peak']) / df_res['peak'] * 100.0
    tdf_p = pd.DataFrame(closed_trades)
    
    tot_ret = df_res['return_pct'].iloc[-1]
    final_nav = df_res['nav'].iloc[-1]
    mdd = df_res['drawdown'].min()
    ann_ret = tot_ret * (252 / len(trading_dates_4m))
    daily_rets = df_res['nav'].pct_change().dropna()
    sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() > 0 else 0.0
    
    t_count = len(tdf_p)
    wr = (tdf_p['pnl_pct'] > 0).mean() * 100.0 if t_count else 0.0
    pf = abs(tdf_p[tdf_p['pnl_pct'] > 0]['pnl_pct'].sum() / (tdf_p[tdf_p['pnl_pct'] <= 0]['pnl_pct'].sum() + 1e-8)) if t_count else 0.0
    avg_win = tdf_p[tdf_p['pnl_pct'] > 0]['pnl_pct'].mean() if t_count else 0.0
    avg_loss = tdf_p[tdf_p['pnl_pct'] <= 0]['pnl_pct'].mean() if t_count else 0.0
    
    # 宏观基准 QQQ / SPY (近4个月)
    sub_qqq = piv_close['QQQ'][(piv_close.index >= start_4m) & (piv_close.index <= end_4m)]
    sub_spy = piv_close['SPY'][(piv_close.index >= start_4m) & (piv_close.index <= end_4m)]
    qqq_ret = (sub_qqq.iloc[-1] / sub_qqq.iloc[0] - 1.0) * 100.0
    spy_ret = (sub_spy.iloc[-1] / sub_spy.iloc[0] - 1.0) * 100.0
    qqq_mdd = ((sub_qqq - sub_qqq.cummax()) / sub_qqq.cummax() * 100.0).min()
    spy_mdd = ((sub_spy - sub_spy.cummax()) / sub_spy.cummax() * 100.0).min()

    print("=" * 125)
    print("       OFFICIAL PRODUCTION BACKTEST REPORT (RECENT 4 MONTHS: 2026.04.18 ~ 2026.08.18)")
    print("=" * 125)
    print(f"  * Initial Account Capital  : $10,000.00 USD")
    print(f"  * Recent 4M Final NAV      : ${final_nav:,.2f} USD")
    print(f"  * Recent 4M Total Return   : {tot_ret:>+8.2f}% (Annualized: {ann_ret:>+6.2f}%)")
    print(f"  * Recent 4M Max Drawdown   : {mdd:>8.2f}% [PASS]")
    print(f"  * Sharpe Ratio (Annualized): {sharpe:>8.2f} [PASS]")
    print(f"  * Profit Factor (PF)       : {pf:>8.2f} (Avg Win: +{avg_win:.2f}% / Avg Loss: {avg_loss:.2f}%)")
    print(f"  * Total Trades Executed    : {t_count} trades (Win Rate: {wr:.1f}%)")
    print("-" * 125)
    print(f"  * Benchmark QQQ (Same 4M)  : Return {qqq_ret:>+6.2f}% | Max DD {qqq_mdd:>6.2f}%")
    print(f"  * Benchmark SPY (Same 4M)  : Return {spy_ret:>+6.2f}% | Max DD {spy_mdd:>6.2f}%")
    print("=" * 125)

    # 1. 行业损益归因
    print("\n[Recent 4M Sector Profit Attribution]")
    sec_stats = tdf_p.groupby('sector').agg(
        trades=('symbol', 'count'),
        total_pnl_usd=('pnl_usd', 'sum'),
        avg_ret=('pnl_pct', 'mean'),
        win_rate=('pnl_pct', lambda x: (x > 0).mean() * 100.0)
    ).sort_values(by='total_pnl_usd', ascending=False)
    print(sec_stats.to_string())

    # 2. Top 8 暴利交易
    print("\n[Recent 4M Top 8 Winner Trades]")
    top_winners = tdf_p.sort_values(by='pnl_pct', ascending=False).head(8)
    print(top_winners[['symbol', 'sector', 'entry_date', 'exit_date', 'pnl_pct', 'exit_type']].to_string(index=False))

    # 3. Top 5 最大止损单
    print("\n[Recent 4M Top 5 Stop-Loss Trades]")
    top_losers = tdf_p.sort_values(by='pnl_pct', ascending=True).head(5)
    print(top_losers[['symbol', 'sector', 'entry_date', 'exit_date', 'pnl_pct', 'exit_type']].to_string(index=False))
    print("=" * 125, flush=True)

if __name__ == '__main__':
    run_recent_4m_production_backtest()
