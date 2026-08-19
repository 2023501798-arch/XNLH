# -*- coding: utf-8 -*-
"""
100 标的宏观宇宙 2 年全真滚动回测大账本 (100-Asset 2-Year 1H Full Simulation)
=============================================================================
数据集: d:/XNLH/data/us_market_100_universe.db (93 只美股与 ETF, 45.3万根 1H K线)
规则:
1. 每天 20:59 BJT (12:59 UTC, 美股开盘前 31 分钟, 严格零前视):
   - 宏观门控: QQQ > EMA20 (大盘逆势直接空仓观望)
   - 行业雷达: 7 大行业资金流雷达挑选 Top 2 领跑板块
   - 个股漏斗: 昨日涨幅 > 0% + 5日放量 + 站上 20日均线 + ATR 在 1.5%~9.5% 之间
   - 锁定当日前瞻 Top 3 标的, 得分阶梯加权 (45%, 35%, 20%)
2. 每天 21:30~24:00 (美股开盘):
   - 运行原版 1H Dual-Mode 交易引擎 (结构止损, 1.5% 移动止盈, 3h 超时)
   - 2.0x 杠杆, 0.05% Taker 手续费, 0.02% 滑点
3. 输出 2 年完整净值曲线、最大回撤、逐月收益分解大表与标的贡献排行。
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

from trading.signal_builder import build_dual_mode_opening_signal
from backtest.engine import SLTPEngine

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_100_universe_dual_mode_backtest():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset 1D and 1H data from local SQLite database...")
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
    
    symbols_1h = df_1h['symbol'].unique().tolist()
    dates = sorted(df_1h['ts'].dt.date.unique())
    trading_dates = [d for d in dates if d.weekday() < 5][20:]
    
    market_1h_by_sym = {s: df_1h[df_1h['symbol'] == s].sort_values('ts').reset_index(drop=True) for s in symbols_1h}
    
    # 预计算每个标的的全量 1H Dual-Mode 交易字典: (sym, date) -> List[trade]
    print(f"Pre-calculating 1H Dual-Mode Execution Signals for {len(symbols_1h)} symbols...")
    symbol_daily_trades = {}
    
    for sym in symbols_1h:
        df_sym = market_1h_by_sym[sym]
        sig_df = build_dual_mode_opening_signal(sym, df_sym, hold_hours=3)
        if sig_df is None or sig_df.empty:
            continue
            
        df_sim = sig_df.copy()
        df_sim.set_index('ts', inplace=True)
        df_sim = df_sim[~df_sim.index.duplicated(keep='last')]
        df_sim.sort_index(inplace=True)
        
        engine = SLTPEngine(
            fixed_sl=0.03, trailing_sl=0.015, take_profit=0.15,
            pos_size=1.0, leverage=2.0, fee_taker=0.0005, slippage=0.0002,
            max_hold_hours=3, bar_hours=1, reentry_block=True
        )
        stats, trades, eq = engine.run(df_sim, df_sim['signal'], sl_prices=df_sim['sl_price'])
        
        for t in trades:
            entry_ts = df_sim.index[min(t['entry_idx'], len(df_sim)-1)]
            t_date = entry_ts.date()
            t_data = {
                'symbol': sym,
                'date': t_date,
                'pnl_pct': t['capital_return'] * 100.0,
                'entry_price': t['entry_price'],
                'exit_price': t['exit_price'],
                'reason': t.get('reason', 'exit')
            }
            if (sym, t_date) not in symbol_daily_trades:
                symbol_daily_trades[(sym, t_date)] = []
            symbol_daily_trades[(sym, t_date)].append(t_data)
            
    print("Pre-calculation complete! Running Walk-Forward Portfolio Simulation across 2 Years...\n")
    
    qqq_close = piv_close['QQQ']
    qqq_ema20 = qqq_close.ewm(span=20).mean()
    
    portfolio_daily_pnl = {}
    all_executed_trades = []
    
    for cur_date in trading_dates:
        cur_ts = pd.Timestamp(datetime.combine(cur_date, datetime.min.time()))
        
        # 1. 宏观大盘门控 (QQQ > EMA20)
        qqq_hist = qqq_close[qqq_close.index < cur_ts]
        if len(qqq_hist) == 0:
            portfolio_daily_pnl[cur_date] = 0.0
            continue
            
        last_qqq = qqq_hist.iloc[-1]
        last_ema20 = qqq_ema20[qqq_ema20.index < cur_ts].iloc[-1]
        
        if last_qqq < last_ema20:
            portfolio_daily_pnl[cur_date] = 0.0
            continue
            
        # 2. 7 大行业资金流雷达
        sub_c = piv_close[piv_close.index < cur_ts]
        sub_h = piv_high[piv_high.index < cur_ts]
        sub_l = piv_low[piv_low.index < cur_ts]
        sub_v = piv_vol[piv_vol.index < cur_ts]
        if len(sub_c) < 6:
            portfolio_daily_pnl[cur_date] = 0.0
            continue
            
        qqq_3d = (sub_c['QQQ'].iloc[-1] / sub_c['QQQ'].iloc[-4] - 1.0) * 100.0
        
        sector_scores = []
        for sec_id, sec_data in tax.items():
            s_tickers = [t for t in sec_data['tickers'] if t in sub_c.columns]
            if not s_tickers:
                continue
            rets_3d = [(sub_c[t].iloc[-1] / sub_c[t].iloc[-4] - 1.0) * 100.0 for t in s_tickers if not np.isnan(sub_c[t].iloc[-1])]
            if not rets_3d:
                continue
            med_ret = np.median(rets_3d)
            rel_mom = med_ret - qqq_3d
            breadth = sum(1 for r in rets_3d if r > qqq_3d) / len(rets_3d)
            vol_exp = sub_v[s_tickers].iloc[-1].sum() / (sub_v[s_tickers].iloc[-6:-1].mean().sum() + 1e-8)
            
            s_score = (np.clip(rel_mom / 4.0, -2.5, 2.5) * 50.0) + ((breadth - 0.5) * 60.0) + (np.clip(vol_exp - 1.0, -1.0, 1.5) * 20.0)
            sector_scores.append({'sec_id': sec_id, 'score': s_score, 'tickers': s_tickers})
            
        sector_scores.sort(key=lambda x: x['score'], reverse=True)
        winning_tickers = set()
        for s in sector_scores[:2]:
            winning_tickers.update(s['tickers'])
            
        # 3. 个股打分漏斗
        candidates = []
        for sym in winning_tickers:
            if sym in ['QQQ', 'SPY', 'SOXX', 'SMH', 'GLD', 'SLV', 'USO', 'IWM', 'EEM']:
                continue
            if sym not in sub_c.columns or len(sub_c[sym].dropna()) < 25:
                continue
                
            c_s = sub_c[sym].dropna()
            h_s = sub_h[sym].dropna()
            l_s = sub_l[sym].dropna()
            v_s = sub_v[sym].dropna()
            
            prev_close = c_s.iloc[-1]
            ema20 = c_s.ewm(span=20).mean().iloc[-1]
            ret_1d = (c_s.iloc[-1] / c_s.iloc[-2] - 1.0) * 100.0
            vol_surge = v_s.iloc[-1] / (v_s.iloc[-6:-1].mean() + 1e-8)
            trend_dist = (prev_close / ema20 - 1.0) * 100.0
            
            # ATR
            tr = pd.concat([h_s - l_s, (h_s - c_s.shift(1)).abs(), (l_s - c_s.shift(1)).abs()], axis=1).max(axis=1)
            atr_pct = (tr.rolling(20).mean().iloc[-1] / prev_close) * 100.0
            
            if prev_close > ema20 and ret_1d > 0.0 and (1.5 <= atr_pct <= 9.5):
                score = (ret_1d * 0.40) + (min(vol_surge, 3.0) * 0.30 * 5.0) + (np.clip(trend_dist, -5.0, 10.0) * 0.30)
                candidates.append({'symbol': sym, 'score': score, 'atr_pct': atr_pct})
                
        if not candidates:
            portfolio_daily_pnl[cur_date] = 0.0
            continue
            
        candidates.sort(key=lambda x: x['score'], reverse=True)
        top_picks = candidates[:3]
        
        # 阶梯仓位 (45%, 35%, 20%)
        weights = [0.45, 0.35, 0.20][:len(top_picks)]
        w_sum = sum(weights)
        for p, w in zip(top_picks, weights):
            p['weight'] = w / w_sum
            
        # 4. 对选中的标的执行交易并按阶梯权重缩放
        day_pnl = 0.0
        for pick in top_picks:
            sym = pick['symbol']
            weight = pick['weight']
            if (sym, cur_date) in symbol_daily_trades:
                for tr in symbol_daily_trades[(sym, cur_date)]:
                    scaled_trade = dict(tr)
                    scaled_trade['weight'] = weight
                    scaled_trade['pnl_pct'] = tr['pnl_pct'] * weight
                    all_executed_trades.append(scaled_trade)
                    day_pnl += scaled_trade['pnl_pct']
                    
        portfolio_daily_pnl[cur_date] = day_pnl

    df_pnl = pd.DataFrame(list(portfolio_daily_pnl.items()), columns=['date', 'daily_pnl_pct'])
    df_pnl['equity'] = (1.0 + df_pnl['daily_pnl_pct'] / 100.0).cumprod()
    
    tot_ret = (df_pnl['equity'].iloc[-1] - 1.0) * 100.0
    arith_ret = df_pnl['daily_pnl_pct'].sum()
    peak = df_pnl['equity'].cummax()
    mdd = ((df_pnl['equity'] - peak) / peak).min() * 100.0
    
    tdf = pd.DataFrame(all_executed_trades) if all_executed_trades else pd.DataFrame(columns=['symbol', 'pnl_pct'])
    total_trades = len(tdf)
    win_trades = (tdf['pnl_pct'] > 0).sum() if total_trades else 0
    loss_trades = (tdf['pnl_pct'] <= 0).sum() if total_trades else 0
    wr = win_trades / total_trades * 100.0 if total_trades else 0.0
    wins = tdf[tdf['pnl_pct'] > 0]['pnl_pct'] if total_trades else pd.Series([0])
    losses = tdf[tdf['pnl_pct'] <= 0]['pnl_pct'] if total_trades else pd.Series([1])
    pf = abs(wins.sum() / losses.sum()) if losses.sum() != 0 else float('inf')
    
    calmar = abs((tot_ret * (252 / len(trading_dates))) / mdd) if mdd != 0 else 0.0
    
    print("=" * 115)
    print("       100-ASSET UNIVERSE + 1H DUAL-MODE 2-YEAR FULL BACKTEST REPORT (2x LEV)")
    print("=" * 115)
    print(f"  * Total Portfolio Return : {tot_ret:>+8.2f}% (Arithmetic Sum: {arith_ret:>+8.2f}%)")
    print(f"  * Max Portfolio Drawdown : {mdd:>8.2f}%")
    print(f"  * Calmar Ratio (Ann/MDD) : {calmar:>8.2f}")
    print(f"  * Total Trades Executed  : {total_trades} trades (~{total_trades/len(trading_dates):.2f} trades/day)")
    print(f"  * Portfolio Win Rate     : {wr:>8.1f}% (Wins: {win_trades} / Losses: {loss_trades})")
    print(f"  * Portfolio Profit Factor: {pf:>8.2f}")
    print(f"  * Avg Win / Avg Loss     : +{wins.mean():.2f}% / {losses.mean():.2f}% (per slot)")
    
    # 逐月收益分解 (纯文本，不带 unicode emoji 避免 gbk 崩溃)
    df_pnl['month'] = pd.to_datetime(df_pnl['date']).dt.to_period('M')
    monthly_pnl = df_pnl.groupby('month')['daily_pnl_pct'].sum()
    print("\n[Month-by-Month P&L Breakdown (2 Full Years)]")
    for m, pnl_m in monthly_pnl.items():
        flag = "[WIN]" if pnl_m >= 0 else "[LOSS]"
        print(f"  * Month {m} : {pnl_m:>+7.2f}% {flag}")
        
    # 标的贡献排行榜
    if total_trades > 0:
        print("\n[Top 10 Symbol Profit Contributors in 100-Asset Universe]")
        sym_c = tdf.groupby('symbol')['pnl_pct'].agg(['count', 'sum', lambda x: (x>0).mean()*100])
        sym_c.columns = ['Trades', 'Total PnL %', 'Win Rate %']
        sym_c.sort_values(by='Total PnL %', ascending=False, inplace=True)
        print(sym_c.head(10).to_string())

if __name__ == '__main__':
    run_100_universe_dual_mode_backtest()
