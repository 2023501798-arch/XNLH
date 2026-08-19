# -*- coding: utf-8 -*-
"""
选股引擎赋能核心策略大决战: 动态选股 vs 固定池 (走官方标准 SLTPEngine 1H)
==============================================================================
核心命题 (回归初心):
选股是为了【适配与赋能我们的交易策略 (Dual-Mode 1H 开盘模态)】，而不是去搞脱离策略的机械转仓！

通过官方生产级回测引擎 (SLTPEngine)，在 45.3 万根真实 1H K 线上严格对照:
- 对照组 (Benchmark): 固定核心池 (BTC, ETH, NVDA, AAPL, MSFT, COIN, MSTR, TSLA 等) + 原版 Dual-Mode 开盘策略
- 实验组 (Dynamic Selection): 每日盘前零前视选出 Top 5 动态池 + 原版 Dual-Mode 开盘策略

核心评价标准:
1. 信号生成: 100% 走 trading.signal_builder.build_dual_mode_opening_signal
2. 回测撮合: 100% 走 backtest.engine.SLTPEngine
3. 颗粒度: 逐 1H Bar 盯市 (含日内插针止损 + 3.0倍止损滑点惩罚 + 0.05% Taker手续费 + 0.02% 滑点)
4. 验证: 动态选股到底能不能显著提升 Dual-Mode 策略的盈利能力与夏普比率？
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

# 固定核心池 (基准)
FIXED_BENCHMARK_POOL = [
    'NVDA', 'AAPL', 'MSFT', 'TSLA', 'AMZN', 'GOOGL', 'META', 
    'COIN', 'MSTR', 'AMD', 'PLTR', 'AVGO', 'SMCI', 'MARA'
]

def run_official_strategy_with_selection():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset 1D and 1H Data from local SQLite...", flush=True)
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
    
    print(f"Pre-caching Dynamic Daily Selection for {len(trading_dates)} trading days...", flush=True)
    
    # 1. 预计算每日零前视选股候选人 (Dynamic Selection Map)
    daily_selection_map = {} # date -> List[str]
    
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
            daily_selection_map[cur_ts.date()] = [x[0] for x in candidates[:5]]

    print("Selection pre-caching complete! Running SLTPEngine for Benchmark and Dynamic Selection...\n", flush=True)

    # ----------------------------------------------------------------------------------
    # 核心测试器: 运行指定标的池的 Dual-Mode 1H 开盘策略 (走官方 SLTPEngine)
    # ----------------------------------------------------------------------------------
    def evaluate_dual_mode_pool(is_dynamic=False, hold_hours=3):
        # 预先生成每个标的的 Dual-Mode 信号
        all_symbol_signals = {}
        for sym in symbols_1h:
            df_sym = market_1h_by_sym[sym]
            sig_df = build_dual_mode_opening_signal(
                sym, df_sym, hold_hours=hold_hours, wick_threshold=0.38, body_threshold=0.55
            )
            if sig_df is not None and not sig_df.empty:
                df_sim = sig_df.copy().set_index('ts')
                df_sim = df_sim[~df_sim.index.duplicated(keep='last')].sort_index()
                all_symbol_signals[sym] = df_sim

        # 运行 SLTPEngine
        engine = SLTPEngine(
            fixed_sl=0.035, trailing_sl=0.035, take_profit=0.08,
            pos_size=1.0, leverage=1.0, fee_taker=0.0005, fee_maker=0.0002, slippage=0.0002, stop_slippage_mult=3.0,
            bar_hours=1, reentry_block=True
        )
        
        all_symbol_trades = {}
        for sym, df_sim in all_symbol_signals.items():
            if not is_dynamic and sym not in FIXED_BENCHMARK_POOL:
                continue # 固定池只跑基准标的
                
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

        # 5 槽位账户组合状态机 (5-Slot Portfolio)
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
            if avail_slots > 0:
                if is_dynamic:
                    allowed_syms = daily_selection_map.get(cur_date, [])
                else:
                    allowed_syms = FIXED_BENCHMARK_POOL
                    
                for sym in allowed_syms:
                    if avail_slots <= 0: break
                    if sym in positions: continue
                    
                    # 匹配当日该标的是否有 Dual-Mode 开仓信号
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
        return df_res, tdf_p

    print("=" * 125)
    print("       OFFICIAL SLTPEngine 1H DUAL-MODE SHOWDOWN: FIXED POOL VS DYNAMIC SELECTION")
    print("=" * 125)
    
    # 1. 运行固定核心池基准 (Fixed Benchmark Pool)
    df_fix, tdf_fix = evaluate_dual_mode_pool(is_dynamic=False, hold_hours=3)
    ret_fix = df_fix['return_pct'].iloc[-1]
    mdd_fix = df_fix['drawdown'].min()
    ann_fix = ret_fix * (252 / len(trading_dates))
    calmar_fix = abs(ann_fix / mdd_fix) if mdd_fix != 0 else 0.0
    sharpe_fix = (df_fix['nav'].pct_change().mean() / df_fix['nav'].pct_change().std() * np.sqrt(252)) if df_fix['nav'].pct_change().std() > 0 else 0.0
    wr_fix = (tdf_fix['pnl_pct'] > 0).mean() * 100.0 if not tdf_fix.empty else 0.0
    pf_fix = abs(tdf_fix[tdf_fix['pnl_pct'] > 0]['pnl_pct'].sum() / (tdf_fix[tdf_fix['pnl_pct'] <= 0]['pnl_pct'].sum() + 1e-8)) if not tdf_fix.empty else 0.0
    
    print(f"[对照组: 固定核心池 + 原版 Dual-Mode 策略 (14只大票)]")
    print(f"  * 4.5 年累计收益率 : {ret_fix:>+8.2f}% | 年化收益: {ann_fix:>+6.2f}% | 最大回撤 (MDD): {mdd_fix:>6.2f}%")
    print(f"  * 卡玛比率 (Calmar) : {calmar_fix:>8.2f} | 夏普比率: {sharpe_fix:>6.2f} | 盈亏比 (PF): {pf_fix:.2f}")
    print(f"  * 累计执行平仓交易 : {len(tdf_fix):>6d} 笔 | 交易胜率: {wr_fix:>5.1f}%\n")

    # 2. 运行动态选股赋能组 (Dynamic Selection Pool)
    df_dyn, tdf_dyn = evaluate_dual_mode_pool(is_dynamic=True, hold_hours=3)
    ret_dyn = df_dyn['return_pct'].iloc[-1]
    mdd_dyn = df_dyn['drawdown'].min()
    ann_dyn = ret_dyn * (252 / len(trading_dates))
    calmar_dyn = abs(ann_dyn / mdd_dyn) if mdd_dyn != 0 else 0.0
    sharpe_dyn = (df_dyn['nav'].pct_change().mean() / df_dyn['nav'].pct_change().std() * np.sqrt(252)) if df_dyn['nav'].pct_change().std() > 0 else 0.0
    wr_dyn = (tdf_dyn['pnl_pct'] > 0).mean() * 100.0 if not tdf_dyn.empty else 0.0
    pf_dyn = abs(tdf_dyn[tdf_dyn['pnl_pct'] > 0]['pnl_pct'].sum() / (tdf_dyn[tdf_dyn['pnl_pct'] <= 0]['pnl_pct'].sum() + 1e-8)) if not tdf_dyn.empty else 0.0

    print(f"[实验组: 动态选股雷达 + 原版 Dual-Mode 策略 (100宇宙动态优选)]")
    print(f"  * 4.5 年累计收益率 : {ret_dyn:>+8.2f}% | 年化收益: {ann_dyn:>+6.2f}% | 最大回撤 (MDD): {mdd_dyn:>6.2f}%")
    print(f"  * 卡玛比率 (Calmar) : {calmar_dyn:>8.2f} | 夏普比率: {sharpe_dyn:>6.2f} | 盈亏比 (PF): {pf_dyn:.2f}")
    print(f"  * 累计执行平仓交易 : {len(tdf_dyn):>6d} 笔 | 交易胜率: {wr_dyn:>5.1f}%\n")

    # 3. 核心增益对比
    alpha_gain = ret_dyn - ret_fix
    sharpe_gain = sharpe_dyn - sharpe_fix
    print("=" * 125)
    print(f"  ★ 核心对比结论: 动态选股赋能使 Dual-Mode 策略收益提升 {alpha_gain:>+6.2f}%，夏普提升 {sharpe_gain:>+5.2f}！")
    print("=" * 125, flush=True)

if __name__ == '__main__':
    run_official_strategy_with_selection()
