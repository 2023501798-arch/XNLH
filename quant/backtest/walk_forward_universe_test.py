# -*- coding: utf-8 -*-
"""
Phase 4: 全真零前视 Walk-Forward 滚动回测 (4 个月全市场组合检验)
=============================================================
严谨机制:
1. 每天 20:59 (13:00 UTC, 美股开盘前 31 分钟):
   - 行业雷达 (Sector Radar) 输出当日前 2 大强势板块 (Momentum 50% + Breadth 30% + Volume 20%)
   - 个股引擎 (Stock Engine) 选出当晚 Top 4 决战标的 (RS持续性 + ATR区间门控 + EMA排列)
   - 动态风险平价仓位 (Inverse ATR Risk Parity)
2. 晚上 21:30~24:00 (美股开盘):
   - 仅对被选中的 Top 4 标的, 执行原版 1H Dual-Mode 信号 (结构止损 + 1.5% 移动止损 + 3h 超时)
   - 2.0x 杠杆, 0.05% Taker 手续费, 0.02% 滑点
3. 逐日滚动累计真实净值曲线, 输出月度分解大账本。
"""

import sys
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

sys.path.insert(0, 'd:/XNLH/quant')
sys.path.insert(0, 'd:/XNLH/quant/trading')

from trading.signal_builder import build_dual_mode_opening_signal
from backtest.engine import SLTPEngine
from trading.stock_ranking_engine import StockRankingEngine

BINANCE_DB_PATH = 'd:/XNLH/data/market_universe_4m.db'

def run_full_walk_forward_simulation():
    ranker = StockRankingEngine()
    
    con = sqlite3.connect(BINANCE_DB_PATH)
    df_all = pd.read_sql_query("SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h ORDER BY ts ASC", con)
    con.close()
    df_all['ts'] = pd.to_datetime(df_all['ts'], utc=True)
    
    symbols = df_all['symbol'].unique().tolist()
    dates = sorted(df_all['ts'].dt.date.unique())
    trading_dates = [d for d in dates if d.weekday() < 5][5:]  # 预热 5 天
    
    market_by_sym = {sym: df_all[df_all['symbol'] == sym].sort_values('ts').reset_index(drop=True) for sym in symbols}
    
    print("=" * 110)
    print("       SPRINT 12: ZERO-LOOKAHEAD WALK-FORWARD PORTFOLIO AUDIT (4 MONTHS, 2x LEVERAGE)")
    print("=" * 110)
    print(f"Trading Days: {len(trading_dates)} days ({trading_dates[0]} to {trading_dates[-1]})\n")
    
    portfolio_daily_pnl = {}
    all_executed_trades = []
    daily_selection_log = []
    
    for cur_date in trading_dates:
        # 1. 每天 20:59 (13:00 UTC) 盘前决策
        cur_ts = pd.Timestamp(datetime.combine(cur_date, datetime.min.time()))
        ranking_res = ranker.rank_stocks_at_date(cur_ts, top_k_sectors=2, top_n_stocks=4, sizing_mode='risk_parity')
        
        if not ranking_res or not ranking_res['selected_stocks']:
            portfolio_daily_pnl[cur_date] = 0.0
            continue
            
        selected = ranking_res['selected_stocks']
        # 过滤掉得分为 0 (ATR 不足被淘汰) 的标的
        valid_selected = [s for s in selected if s['total_score'] > 0]
        if not valid_selected:
            portfolio_daily_pnl[cur_date] = 0.0
            continue
            
        # 重新归一化有效标的权重
        w_sum = sum(s['weight'] for s in valid_selected)
        for s in valid_selected:
            s['final_weight'] = s['weight'] / w_sum
            
        daily_selection_log.append({
            'date': cur_date,
            'sectors': ranking_res['leading_sectors'],
            'picks': [s['binance_symbol'] for s in valid_selected]
        })
        
        day_pnl = 0.0
        
        # 2. 对选中的标的执行原版 1H Dual-Mode 交易
        for pick in valid_selected:
            binance_sym = pick['binance_symbol']
            if binance_sym not in market_by_sym:
                continue
                
            df_sym = market_by_sym[binance_sym]
            df_window = df_sym[(df_sym['ts'].dt.date <= cur_date) & (df_sym['ts'].dt.date >= cur_date - timedelta(days=10))].copy()
            if len(df_window) < 24:
                continue
                
            sig_df = build_dual_mode_opening_signal(binance_sym, df_window, hold_hours=3)
            if sig_df is None or sig_df.empty:
                continue
                
            df_cur_day = sig_df[sig_df['date_utc'] == cur_date].copy()
            if df_cur_day.empty or (df_cur_day['signal'] == 0).all():
                continue
                
            df_sim = sig_df.copy()
            df_sim.set_index('ts', inplace=True)
            df_sim = df_sim[~df_sim.index.duplicated(keep='last')]
            df_sim.sort_index(inplace=True)
            
            # 使用动态风险平价仓位
            pos_weight = pick['final_weight']
            
            engine = SLTPEngine(
                fixed_sl=0.03, trailing_sl=0.015, take_profit=0.15,
                pos_size=pos_weight, leverage=2.0, fee_taker=0.0005, slippage=0.0002,
                max_hold_hours=3, bar_hours=1, reentry_block=True
            )
            stats, trades, eq = engine.run(df_sim, df_sim['signal'], sl_prices=df_sim['sl_price'])
            
            for t in trades:
                exit_ts = df_sim.index[min(t['exit_idx'], len(df_sim)-1)]
                if exit_ts.date() == cur_date:
                    t['symbol'] = binance_sym
                    t['date'] = cur_date
                    t['pnl_pct'] = t['capital_return'] * 100.0
                    all_executed_trades.append(t)
                    day_pnl += t['pnl_pct']
                    
        portfolio_daily_pnl[cur_date] = day_pnl
        
    # 3. 统计全真组合收益
    df_pnl = pd.DataFrame(list(portfolio_daily_pnl.items()), columns=['date', 'daily_pnl_pct'])
    df_pnl['equity'] = (1.0 + df_pnl['daily_pnl_pct'] / 100.0).cumprod()
    
    tot_ret = (df_pnl['equity'].iloc[-1] - 1.0) * 100.0
    arith_ret = df_pnl['daily_pnl_pct'].sum()
    peak = df_pnl['equity'].cummax()
    mdd = ((df_pnl['equity'] - peak) / peak).min() * 100.0
    
    tdf = pd.DataFrame(all_executed_trades)
    total_trades = len(tdf)
    win_trades = (tdf['pnl_pct'] > 0).sum()
    wr = win_trades / total_trades * 100.0 if total_trades else 0.0
    
    wins = tdf[tdf['pnl_pct'] > 0]['pnl_pct']
    losses = tdf[tdf['pnl_pct'] <= 0]['pnl_pct']
    pf = abs(wins.sum() / losses.sum()) if losses.sum() != 0 else float('inf')
    
    df_pnl['month'] = pd.to_datetime(df_pnl['date']).dt.to_period('M')
    monthly_pnl = df_pnl.groupby('month')['daily_pnl_pct'].sum()
    
    print("\n" + "=" * 110)
    print("       SPRINT 12 WALK-FORWARD PORTFOLIO AUDIT REPORT (ALPHA PIPELINE)")
    print("=" * 110)
    print(f"  * Total Portfolio Return : {tot_ret:>+8.2f}% (Arithmetic Sum: {arith_ret:>+8.2f}%)")
    print(f"  * Max Portfolio Drawdown : {mdd:>8.2f}%")
    print(f"  * Calmar Ratio (Ann/MDD) : {abs((tot_ret * (252 / len(trading_dates))) / mdd):>8.2f}")
    print(f"  * Total Trades Executed  : {total_trades} trades (~{total_trades/len(trading_dates):.1f} / day)")
    print(f"  * Portfolio Win Rate     : {wr:>8.1f}% (Wins: {win_trades} / Losses: {total_trades - win_trades})")
    print(f"  * Portfolio Profit Factor: {pf:>8.2f}")
    print(f"  * Avg Win / Avg Loss     : +{wins.mean():.2f}% / {losses.mean():.2f}% (scaled by risk-parity weight)")
    
    print("\n[Month-by-Month Walk-Forward Returns]")
    for m, pnl_m in monthly_pnl.items():
        print(f"  * Month {m} : {pnl_m:>+7.2f}%")
        
    print("\n[Top Contributing Symbols in Dynamic Pipeline]")
    sym_contrib = tdf.groupby('symbol')['pnl_pct'].agg(['count', 'sum', lambda x: (x>0).mean()*100])
    sym_contrib.columns = ['Trades', 'Total PnL %', 'Win Rate %']
    sym_contrib.sort_values(by='Total PnL %', ascending=False, inplace=True)
    print(sym_contrib.head(8).to_string())

if __name__ == '__main__':
    run_full_walk_forward_simulation()
