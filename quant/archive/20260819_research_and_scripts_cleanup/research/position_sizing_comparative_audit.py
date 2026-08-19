# -*- coding: utf-8 -*-
"""
仓位管理与资金分配横向大比武 (Position Sizing Comparative Audit)
=============================================================================
彻底解决"资金闲置、全仓/等权分配粗糙"的核心矛盾，对比 4 种生产级仓位管理方案:

1. [Baseline: 僵硬 5 槽位等权 (20% Fixed Sizing)]:
   - 无论当天选出几只，每只死板分配 20% 资金，大部分时间 60%~80% 现金在睡觉

2. [Model A: 动态阶梯重注 (Stepped Conviction Sizing)]:
   - 集中优势兵力打龙头: Top 1 (45%), Top 2 (35%), Top 3 (20%)
   - 若只有 1 只标的，单笔最高下注 40%~50%，杜绝大比例资金闲置

3. [Model B: 逆波动率风险平价 (ATR Risk Parity Sizing)]:
   - 单笔风险预算固定 1.5% 总净值: 仓位 = (1.5% * NAV) / (3.5% * Price)
   - 波动小的标的自动放大仓位，波动大的标的自动控制敞口

4. [Model C: 强弱动能乘数加权 (Score-Weighted Sizing)]:
   - 仓位与 Selection Score 绝对分值挂钩，超高分龙头获得超额预算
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
sys.path.insert(0, 'd:/XNLH/quant/selection')

from trading.signal_builder import build_5d_swing_signal
from selection.position_sizer import PositionSizer
from backtest.engine import SLTPEngine

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_position_sizing_audit():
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
    
    # 截取最近 4 个月区间 (2026-04-18 至 2026-08-18)
    start_4m = pd.to_datetime('2026-04-18')
    end_4m = pd.to_datetime('2026-08-18')
    trading_dates_4m = [d for d in dates if start_4m <= d <= end_4m and d.weekday() < 5]
    
    print(f"Total Evaluated Recent 4M Trading Days: {len(trading_dates_4m)} days ({trading_dates_4m[0].strftime('%Y-%m-%d')} to {trading_dates_4m[-1].strftime('%Y-%m-%d')})\n", flush=True)

    # 预计算每日零前视盘前选股
    daily_selection_map = {} # date -> List[Dict] with symbol, score, atr_pct
    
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
                candidates.append({'symbol': sym, 'score': score, 'atr_pct': atr_pct})
                
        if candidates:
            candidates.sort(key=lambda x: x['score'], reverse=True)
            daily_selection_map[cur_ts.date()] = candidates[:3]

    print("Pre-caching 1H Signals and standard trades...", flush=True)
    
    # 仿真执行器：支持不同的仓位计算器
    def simulate_sizing_mode(mode_name='EQUAL_20'):
        initial_cash = 10000.0
        cash = initial_cash
        positions = {}
        daily_nav_records = []
        completed_trades = []
        
        for cur_ts in trading_dates_4m:
            cur_date = cur_ts.date()
            cur_idx = dates.index(cur_ts)
            
            # 1. 检查已有持仓平仓 (逐日持仓与 3.5% 移动止损)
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
                reason = '5D_EXPIRE'
                
                if (c_low / pos['highest_p'] - 1.0) <= -0.035:
                    is_stopped = True
                    exit_price = pos['highest_p'] * (1.0 - 0.035)
                    reason = 'TRAILING_STOP'
                elif pos['hold_count'] >= 5:
                    is_stopped = True
                    exit_price = c_close
                    reason = '5D_EXPIRE'
                    
                if is_stopped:
                    pos_val = pos['shares'] * exit_price
                    fee_cost = pos_val * (0.0005 + 0.0002)
                    net_val = pos_val - fee_cost
                    cash += net_val
                    
                    trade_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - 0.0014) * 100.0
                    completed_trades.append({
                        'symbol': sym, 'pnl_pct': trade_pnl_pct,
                        'pnl_usd': net_val - (pos['shares'] * pos['entry_price']),
                        'budget': pos['budget'], 'reason': reason
                    })
                    closed_syms.append(sym)
                    
            for s in closed_syms: del positions[s]
                
            # 2. 开仓与动态仓位分配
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
                    
                    # 动态仓位算法计算
                    if mode_name == 'EQUAL_20':
                        # 基准：僵硬 20% 等权
                        for c in filtered_cands[:avail_slots]:
                            slot_budget = min(cash * 0.95, current_portfolio_nav * 0.20)
                            if slot_budget < 100.0: break
                            open_p = piv_open[c['symbol']].iloc[cur_idx]
                            if np.isnan(open_p) or open_p <= 0: continue
                            fee = slot_budget * 0.0007
                            shares = (slot_budget - fee) / open_p
                            cash -= slot_budget
                            positions[c['symbol']] = {'entry_price': open_p, 'shares': shares, 'hold_count': 0, 'highest_p': open_p, 'budget': slot_budget}
                            
                    elif mode_name == 'STEPPED_CONVICTION':
                        # 方案 A: 阶梯重注 (Top1: 40%, Top2: 30%, Top3: 20%)
                        weights = [0.40, 0.30, 0.20][:len(filtered_cands)]
                        for c, w in zip(filtered_cands[:avail_slots], weights):
                            slot_budget = min(cash * 0.95, current_portfolio_nav * w)
                            if slot_budget < 100.0: break
                            open_p = piv_open[c['symbol']].iloc[cur_idx]
                            if np.isnan(open_p) or open_p <= 0: continue
                            fee = slot_budget * 0.0007
                            shares = (slot_budget - fee) / open_p
                            cash -= slot_budget
                            positions[c['symbol']] = {'entry_price': open_p, 'shares': shares, 'hold_count': 0, 'highest_p': open_p, 'budget': slot_budget}
                            
                    elif mode_name == 'RISK_PARITY_ATR':
                        # 方案 B: 逆波动率风险平价 (单笔固定风险 1.2% NAV)
                        target_risk_pct = 0.012
                        for c in filtered_cands[:avail_slots]:
                            atr = c['atr_pct'] / 100.0
                            # 预算 = 风险金额 / 止损比例
                            target_budget = (current_portfolio_nav * target_risk_pct) / max(atr, 0.035)
                            slot_budget = min(cash * 0.95, min(target_budget, current_portfolio_nav * 0.35))
                            if slot_budget < 100.0: break
                            open_p = piv_open[c['symbol']].iloc[cur_idx]
                            if np.isnan(open_p) or open_p <= 0: continue
                            fee = slot_budget * 0.0007
                            shares = (slot_budget - fee) / open_p
                            cash -= slot_budget
                            positions[c['symbol']] = {'entry_price': open_p, 'shares': shares, 'hold_count': 0, 'highest_p': open_p, 'budget': slot_budget}
                            
                    elif mode_name == 'DYNAMIC_MOMENTUM_MAX':
                        # 方案 C: 动态动能最大化 (把可用闲置资金按得分比例直接打满，单标的上限 35%)
                        scores = [c['score'] for c in filtered_cands[:avail_slots]]
                        tot_score = sum(scores)
                        for c in filtered_cands[:avail_slots]:
                            prop = c['score'] / tot_score
                            target_b = min(current_portfolio_nav * 0.35, cash * 0.95 * prop)
                            slot_budget = target_b
                            if slot_budget < 100.0: break
                            open_p = piv_open[c['symbol']].iloc[cur_idx]
                            if np.isnan(open_p) or open_p <= 0: continue
                            fee = slot_budget * 0.0007
                            shares = (slot_budget - fee) / open_p
                            cash -= slot_budget
                            positions[c['symbol']] = {'entry_price': open_p, 'shares': shares, 'hold_count': 0, 'highest_p': open_p, 'budget': slot_budget}
                            
            # 3. 记录每日 NAV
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
        ann_ret = tot_ret * (252 / len(trading_dates_4m))
        daily_rets = df_res['nav'].pct_change().dropna()
        sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() > 0 else 0.0
        
        t_count = len(tdf_p)
        wr = (tdf_p['pnl_pct'] > 0).mean() * 100.0 if t_count else 0.0
        pf = abs(tdf_p[tdf_p['pnl_pct'] > 0]['pnl_usd'].sum() / (tdf_p[tdf_p['pnl_pct'] <= 0]['pnl_usd'].sum() + 1e-8)) if t_count else 0.0
        
        return {
            'tot_ret': tot_ret, 'final_nav': final_nav, 'mdd': mdd,
            'ann_ret': ann_ret, 'sharpe': sharpe, 'pf': pf, 'wr': wr, 'trades': t_count
        }

    modes = [
        ('1. [基准] 僵硬 5 槽位等权 (20% Fixed Equal Sizing)', 'EQUAL_20'),
        ('2. [方案 A] 动态阶梯重注 (Top1 40%, Top2 30%, Top3 20%)', 'STEPPED_CONVICTION'),
        ('3. [方案 B] 逆波动率风险平价 (ATR Risk Parity, 单笔1.2%风险)', 'RISK_PARITY_ATR'),
        ('4. [方案 C] 动态动能最大化 (得分加权打满闲置资金, 上限35%)', 'DYNAMIC_MOMENTUM_MAX'),
    ]

    # 宏观基准 QQQ / SPY
    sub_qqq = piv_close['QQQ'][(piv_close.index >= start_4m) & (piv_close.index <= end_4m)]
    sub_spy = piv_close['SPY'][(piv_close.index >= start_4m) & (piv_close.index <= end_4m)]
    qqq_ret = (sub_qqq.iloc[-1] / sub_qqq.iloc[0] - 1.0) * 100.0
    spy_ret = (sub_spy.iloc[-1] / sub_spy.iloc[0] - 1.0) * 100.0
    qqq_mdd = ((sub_qqq - sub_qqq.cummax()) / sub_qqq.cummax() * 100.0).min()
    spy_mdd = ((sub_spy - sub_spy.cummax()) / sub_spy.cummax() * 100.0).min()

    print("=" * 135)
    print("       POSITION SIZING COMPARATIVE SHOWDOWN (RECENT 4 MONTHS: 2026.04.18 ~ 2026.08.18)")
    print("=" * 135)
    print(f"{'仓位管理与资金分配方案 (Position Sizing)':<55s} | {'4个月收益':>9s} | {'年化收益':>9s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 135)
    
    for label, m_key in modes:
        res = simulate_sizing_mode(m_key)
        print(f"{label:<55s} | {res['tot_ret']:>+8.2f}% | {res['ann_ret']:>+8.2f}% | {res['mdd']:>7.2f}% | {res['sharpe']:>8.2f} | {res['pf']:>6.2f} | {res['wr']:>4.1f}% | {res['trades']:>6d}", flush=True)

    print("-" * 135)
    print(f"{'【宏观基准 1: QQQ 纳指 100 (Buy & Hold 近4个月)】':<55s} | {qqq_ret:>+8.2f}% | {'--':>9s} | {qqq_mdd:>7.2f}% | {'--':>8s} | {'--':>6s} | {'--':>5s} | {'--':>6s}")
    print(f"{'【宏观基准 2: SPY 标普 500 (Buy & Hold 近4个月)】':<55s} | {spy_ret:>+8.2f}% | {'--':>9s} | {spy_mdd:>7.2f}% | {'--':>8s} | {'--':>6s} | {'--':>5s} | {'--':>6s}")
    print("=" * 135, flush=True)

if __name__ == '__main__':
    run_position_sizing_audit()
