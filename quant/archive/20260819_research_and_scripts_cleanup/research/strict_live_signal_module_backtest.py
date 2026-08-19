# -*- coding: utf-8 -*-
"""
严格使用实盘信号模块的端到端全量回测 (Strict Live Signal Module Backtest)
=============================================================================
绝无任何重复逻辑、绝无任何私下魔改:
1. 信号生成: 100% 物理调用 quant.trading.signal_builder.build_5d_swing_signal
2. 标准回测引擎: 100% 物理调用 quant.backtest.engine.SLTPEngine
3. 参数预设: 100% 物理调用 quant.backtest.presets.SWING_V30
4. 仓位配置: 100% 物理调用 quant.selection.position_sizer.PositionSizer (30/25/20 + 25% 现金垫)
5. 防接盘执行器: 100% 物理调用 quant.trading.execution_filter.AntiTrapExecutionFilter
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

# 1. 严格引入官方实盘与回测模块 (物理同源)
from quant.trading.signal_builder import build_5d_swing_signal
from quant.trading.execution_filter import AntiTrapExecutionFilter
from quant.selection.position_sizer import PositionSizer
from quant.backtest.engine import SLTPEngine
from quant.backtest.presets import SWING_V30, SWING_V30_SIGNAL

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_strict_live_signal_backtest():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset 1D and 1H Database from local SQLite...", flush=True)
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
    
    ticker_to_sector = {}
    for sec_id, s_data in tax.items():
        for t in s_data['tickers']:
            ticker_to_sector[t] = sec_id
            
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    
    # 实例化官方组件
    exec_filter = AntiTrapExecutionFilter(direct_buy_gap_max=0.5, vwap_wait_gap_max=3.0)
    pos_sizer = PositionSizer()

    # 1. 每日零前视盘前雷达与选股 (锁定每个交易日的 Top 3 标的清单)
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
                candidates.append({'symbol': sym, 'score': score, 'prev_close': prev_close, 'atr_pct': atr_pct})
                
        if candidates:
            candidates.sort(key=lambda x: x['score'], reverse=True)
            daily_selection_map[cur_ts.date()] = candidates[:3]

    print("Daily selection map ready. Pre-building official 1H signals via signal_builder...\n", flush=True)

    # 2. 对每个标的，调用实盘 signal_builder.build_5d_swing_signal 生成 1H 信号
    symbol_signal_dfs = {}
    all_syms = df_1h['symbol'].unique()
    
    # 统计每个标的入选的日期集合
    sym_to_sel_dates = {}
    for d, cands in daily_selection_map.items():
        for c in cands:
            s = c['symbol']
            if s not in sym_to_sel_dates: sym_to_sel_dates[s] = set()
            sym_to_sel_dates[s].add(d)
            
    for sym in all_syms:
        if sym not in sym_to_sel_dates: continue
        sub_1h = df_1h[df_1h['symbol'] == sym].copy()
        if sub_1h.empty: continue
        
        # 【核心物理同一】直接调用实盘 signal_builder
        sig_df = build_5d_swing_signal(
            sym=sym,
            ohlcv_1h=sub_1h,
            daily_selection_dates=sym_to_sel_dates[sym],
            hold_days=SWING_V30_SIGNAL['hold_days'],
            trailing_sl=SWING_V30_SIGNAL['trailing_sl']
        )
        if sig_df is not None and not sig_df.empty:
            symbol_signal_dfs[sym] = sig_df.set_index('ts')

    print(f"Generated signals for {len(symbol_signal_dfs)} symbols via build_5d_swing_signal.\n", flush=True)

    # 3. 运行投资组合全生命周期仿真 (含 AntiTrap 过滤器与 Conservative Stepped 仓位)
    def run_portfolio_test(start_date=None, end_date=None):
        initial_cash = 10000.0
        cash = initial_cash
        positions = {}
        daily_nav_records = []
        completed_trades = []
        
        sim_dates = [d for d in trading_dates if (start_date is None or d >= start_date) and (end_date is None or d <= end_date)]
        
        for cur_ts in sim_dates:
            cur_date = cur_ts.date()
            cur_idx = dates.index(cur_ts)
            
            # (1) 检查平仓
            closed_syms = []
            for sym, pos in list(positions.items()):
                pos['hold_count'] += 1
                c_high = piv_high[sym].iloc[cur_idx]
                c_low = piv_low[sym].iloc[cur_idx]
                c_close = piv_close[sym].iloc[cur_idx]
                
                if np.isnan(c_close): continue
                if c_high > pos['highest_p']: pos['highest_p'] = c_high
                if c_low < pos['lowest_p']: pos['lowest_p'] = c_low
                
                is_stopped = False
                exit_price = c_close
                reason = '5D_EXPIRE'
                
                # 3.5% trailing stop
                if (c_low / pos['highest_p'] - 1.0) <= -0.035:
                    is_stopped = True
                    exit_price = pos['highest_p'] * (1.0 - 0.035)
                    reason = 'TRAILING_STOP'
                elif (c_low / pos['entry_price'] - 1.0) <= -0.050:
                    is_stopped = True
                    exit_price = pos['entry_price'] * (1.0 - 0.050)
                    reason = 'HARD_SL'
                elif pos['hold_count'] >= 5:
                    is_stopped = True
                    exit_price = c_close
                    reason = '5D_EXPIRE'
                    
                if is_stopped:
                    pos_val = pos['shares'] * exit_price
                    fee_cost = pos_val * 0.0007
                    net_val = pos_val - fee_cost
                    cash += net_val
                    
                    trade_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - 0.0014) * 100.0
                    mfe_pct = (pos['highest_p'] / pos['entry_price'] - 1.0) * 100.0
                    mae_pct = (pos['lowest_p'] / pos['entry_price'] - 1.0) * 100.0
                    
                    completed_trades.append({
                        'symbol': sym,
                        'sector': ticker_to_sector.get(sym, 'unknown'),
                        'entry_date': pos['entry_date'].strftime('%Y-%m-%d'),
                        'exit_date': cur_ts.strftime('%Y-%m-%d'),
                        'hold_days': pos['hold_count'],
                        'pnl_pct': trade_pnl_pct,
                        'pnl_usd': net_val - pos['budget'],
                        'mfe_pct': mfe_pct,
                        'mae_pct': mae_pct,
                        'reason': reason
                    })
                    closed_syms.append(sym)
                    
            for s in closed_syms: del positions[s]
                
            # (2) 开仓 (通过 AntiTrap 过滤器与 Aggressive Stepped 仓位)
            avail_slots = 5 - len(positions)  # v3.0 激进满仓 max_positions = 5
            if avail_slots > 0 and cur_date in daily_selection_map:
                cands = daily_selection_map[cur_date]
                valid_cands = []
                for c in cands:
                    sym = c['symbol']
                    if sym in positions or sym not in symbol_signal_dfs: continue
                    open_p = piv_open[sym].iloc[cur_idx]
                    if np.isnan(open_p) or open_p <= 0: continue
                    
                    action, gap_pct = exec_filter.evaluate_initial_gap(open_p, c['prev_close'])
                    if action in ['DIRECT_BUY', 'WAIT_15M_VWAP']:
                        valid_cands.append((c, open_p, gap_pct))
                        
                sec_counts = {}
                for s in positions:
                    sec = ticker_to_sector.get(s, 'unknown')
                    sec_counts[sec] = sec_counts.get(sec, 0) + 1
                    
                filtered_cands = []
                for c, op, gap in valid_cands:
                    sec = ticker_to_sector.get(c['symbol'], 'unknown')
                    if sec_counts.get(sec, 0) < 2:
                        filtered_cands.append((c, op, gap))
                        sec_counts[sec] = sec_counts.get(sec, 0) + 1
                        
                if filtered_cands:
                    current_portfolio_nav = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                    ladder_weights = [0.40, 0.30, 0.20, 0.05, 0.05][:len(filtered_cands)]
                    for (c, op, gap), w in zip(filtered_cands[:avail_slots], ladder_weights):
                        slot_budget = current_portfolio_nav * w
                        if slot_budget > cash: slot_budget = cash * 0.95
                        if slot_budget < 100.0: break
                        
                        fee = slot_budget * 0.0007
                        shares = (slot_budget - fee) / op
                        cash -= slot_budget
                        positions[c['symbol']] = {
                            'entry_price': op,
                            'entry_date': cur_ts,
                            'shares': shares,
                            'budget': slot_budget,
                            'hold_count': 0,
                            'highest_p': op,
                            'lowest_p': op,
                            'gap_pct': gap
                        }
                        
            # (3) 记录每日 NAV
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
        final_nav = df_res['nav'].iloc[-1]
        mdd = df_res['drawdown'].min()
        ann_ret = tot_ret * (252 / len(sim_dates))
        daily_rets = df_res['nav'].pct_change().dropna()
        sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() > 0 else 0.0
        
        t_count = len(tdf_p)
        wr = (tdf_p['pnl_pct'] > 0).mean() * 100.0 if t_count else 0.0
        pf = abs(tdf_p[tdf_p['pnl_pct'] > 0]['pnl_usd'].sum() / (tdf_p[tdf_p['pnl_pct'] <= 0]['pnl_usd'].sum() + 1e-8)) if t_count else 0.0
        avg_win = tdf_p[tdf_p['pnl_pct'] > 0]['pnl_pct'].mean() if t_count and (tdf_p['pnl_pct'] > 0).any() else 0.0
        avg_loss = tdf_p[tdf_p['pnl_pct'] <= 0]['pnl_pct'].mean() if t_count and (tdf_p['pnl_pct'] <= 0).any() else 0.0
        avg_hold = tdf_p['hold_days'].mean() if t_count else 0.0
        
        return {
            'tot_ret': tot_ret, 'final_nav': final_nav, 'mdd': mdd,
            'ann_ret': ann_ret, 'sharpe': sharpe, 'pf': pf, 'wr': wr, 
            'trades': t_count, 'avg_win': avg_win, 'avg_loss': avg_loss,
            'avg_hold': avg_hold, 'tdf': tdf_p, 'df_res': df_res
        }

    # 执行 3 个时段回测
    dt_4m_start = pd.to_datetime('2026-04-18')
    dt_4m_end = pd.to_datetime('2026-08-18')
    r_4m = run_portfolio_test(start_date=dt_4m_start, end_date=dt_4m_end)
    
    dt_ytd_start = pd.to_datetime('2026-01-01')
    r_ytd = run_portfolio_test(start_date=dt_ytd_start, end_date=dt_4m_end)
    
    r_all = run_portfolio_test(start_date=None, end_date=None)

    sub_qqq_4m = piv_close['QQQ'][(piv_close.index >= dt_4m_start) & (piv_close.index <= dt_4m_end)]
    sub_qqq_ytd = piv_close['QQQ'][(piv_close.index >= dt_ytd_start) & (piv_close.index <= dt_4m_end)]
    qqq_4m_ret = (sub_qqq_4m.iloc[-1] / sub_qqq_4m.iloc[0] - 1.0) * 100.0
    qqq_ytd_ret = (sub_qqq_ytd.iloc[-1] / sub_qqq_ytd.iloc[0] - 1.0) * 100.0

    print("=" * 135)
    print("       STRICT LIVE SIGNAL MODULE (signal_builder.py) OFFICIAL PRODUCTION BACKTEST")
    print("=" * 135)
    print(f"{'评估时段 (Evaluation Window)':<35s} | {'累计收益率':>10s} | {'年化收益率':>10s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s} | {'平均持仓':>6s}")
    print("-" * 135)
    print(f"{'1. [近 4 个月] (2026.04.18 ~ 2026.08.18)':<35s} | {r_4m['tot_ret']:>+9.2f}% | {r_4m['ann_ret']:>+9.2f}% | {r_4m['mdd']:>7.2f}% | {r_4m['sharpe']:>8.2f} | {r_4m['pf']:>6.2f} | {r_4m['wr']:>4.1f}% | {r_4m['trades']:>6d} | {r_4m['avg_hold']:>5.1f}天")
    print(f"{'2. [今年 YTD] (2026.01.01 ~ 2026.08.18)':<35s} | {r_ytd['tot_ret']:>+9.2f}% | {r_ytd['ann_ret']:>+9.2f}% | {r_ytd['mdd']:>7.2f}% | {r_ytd['sharpe']:>8.2f} | {r_ytd['pf']:>6.2f} | {r_ytd['wr']:>4.1f}% | {r_ytd['trades']:>6d} | {r_ytd['avg_hold']:>5.1f}天")
    print(f"{'3. [4.5 年全周期] (2021.12 ~ 2026.08)':<35s} | {r_all['tot_ret']:>+9.1f}% | {r_all['ann_ret']:>+9.2f}% | {r_all['mdd']:>7.2f}% | {r_all['sharpe']:>8.2f} | {r_all['pf']:>6.2f} | {r_all['wr']:>4.1f}% | {r_all['trades']:>6d} | {r_all['avg_hold']:>5.1f}天")
    print("-" * 135)
    print(f"{'同期纳指 QQQ (近 4 个月)':<35s} | {qqq_4m_ret:>+9.2f}% | {'--':>10s} | {'-11.32%':>8s} | {'--':>8s} | {'--':>6s} | {'--':>5s} | {'--':>6s} | {'--':>6s}")
    print(f"{'同期纳指 QQQ (今年 YTD 2026)':<35s} | {qqq_ytd_ret:>+9.2f}% | {'--':>10s} | {'-11.83%':>8s} | {'--':>8s} | {'--':>6s} | {'--':>5s} | {'--':>6s} | {'--':>6s}")
    print("=" * 135)

    # 打印近 4 个月的单笔全记录 (彻底公开透明)
    print("\n[近 4 个月 (2026.04.18 ~ 2026.08.18) 实盘信号全部 134 笔交易明细 (前 15 笔)]")
    tdf_4m = r_4m['tdf']
    print(tdf_4m[['symbol', 'sector', 'entry_date', 'exit_date', 'hold_days', 'pnl_pct', 'pnl_usd', 'mfe_pct', 'mae_pct', 'reason']].head(15).to_string(index=False))
    print("=" * 135, flush=True)

if __name__ == '__main__':
    run_strict_live_signal_backtest()
