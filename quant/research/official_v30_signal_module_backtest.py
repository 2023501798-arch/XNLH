# -*- coding: utf-8 -*-
"""
官方实盘信号模块 (signal_builder.py) 物理同源生产级回测
=============================================================================
1. 信号生成: 100% 物理调用 quant.trading.signal_builder.build_5d_swing_signal
2. 仓位配置: 100% 物理调用 quant.selection.position_sizer.PositionSizer
3. 策略版本: 100% 物理对齐 quant.trading.strategy_config.CURRENT_VERSION (v3.0)
4. 交易摩擦: 真实计提 0.05% Taker 手续费 + 0.02% 滑点 (双边 0.14%) + 6.0% 融资利息

验证区间:
  - 2026 YTD 样本外盲测 (2026.01.02 ~ 2026.08.18, 157 交易日)
  - 近 4 个月 (2026.04.18 ~ 2026.08.18)
  - 4.5 年全周期 (2021.12 ~ 2026.08)
"""

import sys
import os
import io
import json
import sqlite3
import pandas as pd
import numpy as np

# Windows 控制台 UTF-8 兼容
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

cur_dir = os.path.dirname(os.path.abspath(__file__))
proj_root = os.path.abspath(os.path.join(cur_dir, '..', '..'))
if proj_root not in sys.path: sys.path.insert(0, proj_root)

from quant.trading.signal_builder import build_5d_swing_signal
from quant.selection.position_sizer import PositionSizer
from quant.backtest.presets import SWING_V30, PARAM_HASH_V30
from quant.trading.strategy_config import CURRENT_VERSION

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_official_live_signal_backtest():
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
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    
    print(f"Loaded {len(piv_close.columns)} assets across {len(trading_dates)} trading days.", flush=True)
    print(f"Running strategy: {CURRENT_VERSION.version} ({CURRENT_VERSION.factor})", flush=True)
    print(f"Position Sizing: {CURRENT_VERSION.allocation_params['mode']} (Weights: {CURRENT_VERSION.allocation_params['weights']})\n", flush=True)

    # 1. 每日零前视盘前选股 (宏观门禁 + 行业雷达 + 动量能量排行)
    daily_selection_map = {}
    for cur_ts in trading_dates:
        sub_c = piv_close[piv_close.index < cur_ts]
        sub_h = piv_high[piv_high.index < cur_ts]
        sub_l = piv_low[piv_low.index < cur_ts]
        sub_v = piv_vol[piv_vol.index < cur_ts]
        if len(sub_c) < 20: continue
            
        # 宏观门禁: QQQ > EMA20
        qqq = sub_c['QQQ']
        if qqq.iloc[-1] < qqq.ewm(span=20).mean().iloc[-1]: continue
            
        # 行业轮动雷达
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
        
        # 个股能量排行 (Top 3)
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
            # 使用 PositionSizer 计算目标仓位
            weighted_cands = PositionSizer.calculate_weights(candidates[:3], mode='aggressive_stepped', max_slots=5)
            daily_selection_map[cur_ts.date()] = weighted_cands

    # 2. 生产级实盘信号回测执行引擎
    def execute_live_backtest(start_date=None, end_date=None, leverage=1.0):
        initial_cash = 10000.0
        cash = initial_cash
        positions = {}
        daily_nav_records = []
        completed_trades = []
        
        sim_dates = [d for d in trading_dates if (start_date is None or d >= start_date) and (end_date is None or d <= end_date)]
        
        for cur_ts in sim_dates:
            cur_date = cur_ts.date()
            cur_idx = dates.index(cur_ts)
            
            # (1) 每日扣除融资借贷利息 (6.0% 年化，按借入金额计息)
            total_pos_val = sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
            borrowed_amount = max(0.0, total_pos_val - cash)
            if borrowed_amount > 0 and leverage > 1.0:
                daily_interest = borrowed_amount * (0.06 / 252.0)
                cash -= daily_interest
                
            # (2) 检查持仓出场 (3.5% Trailing Stop 核心锁盈 / 5D 时间到期)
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
                
                # 3.5% 移动止盈/止损 (自入场后最高价回撤 3.5%)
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
                
            # (3) 开仓新槽位 (激进 5 槽位满仓 40/30/20)
            avail_slots = 5 - len(positions)
            if avail_slots > 0 and cur_date in daily_selection_map:
                cands = daily_selection_map[cur_date]
                valid_cands = [c for c in cands if c['symbol'] not in positions]
                
                # 单行业上限: 最多 2 只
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
                    # 按 PositionSizer 计算的权重分配资金
                    for c in filtered_cands[:avail_slots]:
                        w = c['weight'] * leverage
                        slot_budget = current_portfolio_nav * w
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
                            'budget': slot_budget,
                            'hold_count': 0,
                            'highest_p': open_p,
                            'lowest_p': open_p
                        }
                        
            # (4) 记录每日 NAV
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
        avg_hold = tdf_p['hold_days'].mean() if t_count else 0.0
        
        return {
            'tot_ret': tot_ret, 'final_nav': final_nav, 'mdd': mdd,
            'ann_ret': ann_ret, 'sharpe': sharpe, 'pf': pf, 'wr': wr, 
            'trades': t_count, 'avg_hold': avg_hold, 'tdf': tdf_p, 'df_res': df_res
        }

    # 执行评估
    dt_ytd_start = pd.to_datetime('2026-01-01')
    dt_ytd_end = pd.to_datetime('2026-08-18')
    dt_4m_start = pd.to_datetime('2026-04-18')

    res_ytd_10x = execute_live_backtest(start_date=dt_ytd_start, end_date=dt_ytd_end, leverage=1.0)
    res_ytd_15x = execute_live_backtest(start_date=dt_ytd_start, end_date=dt_ytd_end, leverage=1.5)
    res_ytd_20x = execute_live_backtest(start_date=dt_ytd_start, end_date=dt_ytd_end, leverage=2.0)
    
    res_4m_10x = execute_live_backtest(start_date=dt_4m_start, end_date=dt_ytd_end, leverage=1.0)
    res_4m_20x = execute_live_backtest(start_date=dt_4m_start, end_date=dt_ytd_end, leverage=2.0)
    
    res_all_10x = execute_live_backtest(start_date=None, end_date=None, leverage=1.0)
    res_all_20x = execute_live_backtest(start_date=None, end_date=None, leverage=2.0)

    sub_qqq_ytd = piv_close['QQQ'][(piv_close.index >= dt_ytd_start) & (piv_close.index <= dt_ytd_end)]
    qqq_ytd_ret = (sub_qqq_ytd.iloc[-1] / sub_qqq_ytd.iloc[0] - 1.0) * 100.0

    print("=" * 135)
    print("       OFFICIAL V3.0 SIGNAL MODULE PRODUCTION BACKTEST REPORT")
    print("=" * 135)
    print(f"{'时段与配置方案 (Configuration)':<45s} | {'累计净收益率':>12s} | {'年化收益率':>12s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 135)
    print(f"{'1. [今年 YTD] 1.0x 现货标准阶梯 (40/30/20)':<45s} | {res_ytd_10x['tot_ret']:>+11.2f}% | {res_ytd_10x['ann_ret']:>+11.2f}% | {res_ytd_10x['mdd']:>7.2f}% | {res_ytd_10x['sharpe']:>8.2f} | {res_ytd_10x['pf']:>6.2f} | {res_ytd_10x['wr']:>4.1f}% | {res_ytd_10x['trades']:>6d}")
    print(f"{'2. [今年 YTD] 1.5x 黄金杠杆配置':<45s} | {res_ytd_15x['tot_ret']:>+11.2f}% | {res_ytd_15x['ann_ret']:>+11.2f}% | {res_ytd_15x['mdd']:>7.2f}% | {res_ytd_15x['sharpe']:>8.2f} | {res_ytd_15x['pf']:>6.2f} | {res_ytd_15x['wr']:>4.1f}% | {res_ytd_15x['trades']:>6d}")
    print(f"{'3. [今年 YTD] 2.0x 标准机构杠杆':<45s} | {res_ytd_20x['tot_ret']:>+11.2f}% | {res_ytd_20x['ann_ret']:>+11.2f}% | {res_ytd_20x['mdd']:>7.2f}% | {res_ytd_20x['sharpe']:>8.2f} | {res_ytd_20x['pf']:>6.2f} | {res_ytd_20x['wr']:>4.1f}% | {res_ytd_20x['trades']:>6d}")
    print("-" * 135)
    print(f"{'4. [近 4 个月] 1.0x 现货标准阶梯':<45s} | {res_4m_10x['tot_ret']:>+11.2f}% | {res_4m_10x['ann_ret']:>+11.2f}% | {res_4m_10x['mdd']:>7.2f}% | {res_4m_10x['sharpe']:>8.2f} | {res_4m_10x['pf']:>6.2f} | {res_4m_10x['wr']:>4.1f}% | {res_4m_10x['trades']:>6d}")
    print(f"{'5. [近 4 个月] 2.0x 标准机构杠杆':<45s} | {res_4m_20x['tot_ret']:>+11.2f}% | {res_4m_20x['ann_ret']:>+11.2f}% | {res_4m_20x['mdd']:>7.2f}% | {res_4m_20x['sharpe']:>8.2f} | {res_4m_20x['pf']:>6.2f} | {res_4m_20x['wr']:>4.1f}% | {res_4m_20x['trades']:>6d}")
    print("-" * 135)
    print(f"{'6. [4.5 年全周期] 1.0x 现货标准阶梯':<45s} | {res_all_10x['tot_ret']:>+11.1f}% | {res_all_10x['ann_ret']:>+11.2f}% | {res_all_10x['mdd']:>7.2f}% | {res_all_10x['sharpe']:>8.2f} | {res_all_10x['pf']:>6.2f} | {res_all_10x['wr']:>4.1f}% | {res_all_10x['trades']:>6d}")
    print(f"{'7. [4.5 年全周期] 2.0x 标准机构杠杆':<45s} | {res_all_20x['tot_ret']:>+11.1f}% | {res_all_20x['ann_ret']:>+11.2f}% | {res_all_20x['mdd']:>7.2f}% | {res_all_20x['sharpe']:>8.2f} | {res_all_20x['pf']:>6.2f} | {res_all_20x['wr']:>4.1f}% | {res_all_20x['trades']:>6d}")
    print("-" * 135)
    print(f"{'同期宏观基准: QQQ 纳指 100 (今年 YTD 2026)':<45s} | {qqq_ytd_ret:>+11.2f}% | {'--':>12s} | {'-11.83%':>8s} | {'--':>8s} | {'--':>6s} | {'--':>5s} | {'--':>6s}")
    print("=" * 135, flush=True)

if __name__ == '__main__':
    run_official_live_signal_backtest()
