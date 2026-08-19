# -*- coding: utf-8 -*-
"""
生产级终极大审计套件 (Production-Grade Audit Battery)
=============================================================================
全面覆盖用户提出的 5 大核心审计与证伪任务:

1. [Test 0: 入场时机延迟检验 (Entry Delay Decay Test)]
   - Option A: T 日开盘买入 (T-Open)
   - Option B: T 日收盘买入 (T-Close)
   - Option C: T+1 日开盘买入 (T+1 Open)
   -> 检验是否存在"追高次日反转被套"陷阱, 证明 Alpha 的时效性衰减特征

2. [Test 1: Alpha 归因与消融实验 (Alpha Ablation & Attribution)]
   - 方案 1 (完整体系): 大盘门控 + 行业雷达 + 个股评分
   - 方案 2 (无行业雷达): 大盘门控 + 全市场 100 标的直接按个股打分排序
   - 方案 3 (无个股评分): 大盘门控 + 行业雷达 + 行业内随机选股
   - 方案 4 (随机对照组): 大盘门控 + 随机抽取 3 只股票
   -> 严格定量各模块的真实贡献

3. [Test 2: 四大宏观周期分段与纯样本外检验 (Multi-Regime & OOS Split)]
   - 2022 深度熊市 (验证大盘防爆门与防杀跌能力)
   - 2023 AI 启动浪 (验证牛市主升浪捕捉)
   - 2024 高位震荡市 (验证抗洗盘与稳定性)
   - 2025~2026 纯样本外 (OOS 盲测锁定检验)

4. [Test 3: 极端实盘摩擦与 10% 拒单压力测试 (Extreme Friction Stress Test)]
   - 标准环境: 单边 0.07% (0.05% 佣金 + 0.02% 滑点)
   - 2倍摩擦: 单边 0.15% (0.10% 佣金 + 0.05% 滑点)
   - 4倍极端摩擦: 单边 0.30% (0.20% 佣金 + 0.10% 滑点)
   - 极端故障: 4倍摩擦 + 10% 随机拒单/成交失败 (Execution Drop 10%)

5. [Test 4: 1H 逐根 K 线日内路径移动止损全真检验 (Intraday 1H Path Trailing Stop)]
   - 摒弃日线 High/Low 顺序假设，直接在 45.3 万根真实 1H K 线上逐小时推进
   - 严格杜绝"收盘前 1 分钟瞬间最高点"带来的乐观回测偏差！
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

def run_production_audit_battery():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset 1D and 1H Database from local SQLite...", flush=True)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    df_1h = pd.read_sql_query("SELECT ts, ticker, open, high, low, close, volume FROM us_ohlcv_1h ORDER BY ts ASC", con)
    con.close()
    
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    df_1h['ts'] = pd.to_datetime(df_1h['ts'], utc=True)
    df_1h['date_utc'] = df_1h['ts'].dt.date
    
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
    
    # 建立 1H 快速查找表 (按 date_utc 和 ticker)
    symbols_1h = df_1h['ticker'].unique().tolist()
    print("Indexing 1H market bars for intraday path execution...", flush=True)
    df_1h_dict = {}
    for sym, sub in df_1h.groupby('ticker'):
        df_1h_dict[sym] = sub.sort_values('ts').reset_index(drop=True)
        
    print(f"Total Evaluated Trading Days: {len(trading_dates)} days ({trading_dates[0].strftime('%Y-%m-%d')} to {trading_dates[-1].strftime('%Y-%m-%d')})\n", flush=True)

    # 预计算每日各维度的选股候选池
    daily_cands_full = {}       # 完整方案 (Top 2 板块 + 个股打分)
    daily_cands_no_sector = {}  # 无板块雷达 (全市场 100 标的直接个股打分)
    daily_cands_no_stock = {}   # 无个股打分 (Top 2 板块内随机选股)
    daily_cands_random = {}     # 纯随机对照组 (全市场随机 3 只)
    
    np.random.seed(42)
    
    for cur_ts in trading_dates:
        sub_c = piv_close[piv_close.index < cur_ts]
        sub_h = piv_high[piv_high.index < cur_ts]
        sub_l = piv_low[piv_low.index < cur_ts]
        sub_v = piv_vol[piv_vol.index < cur_ts]
        if len(sub_c) < 20: continue
            
        qqq = sub_c['QQQ']
        if qqq.iloc[-1] < qqq.ewm(span=20).mean().iloc[-1]: continue
            
        qqq_3d = (sub_c['QQQ'].iloc[-1] / sub_c['QQQ'].iloc[-4] - 1.0) * 100.0
        
        # 1. 行业雷达计算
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
        
        # 2. 全市场个股打分函数
        def score_stock(sym):
            if sym in ['QQQ', 'SPY', 'SOXX', 'SMH', 'GLD', 'SLV', 'USO', 'IWM', 'EEM']: return None
            if sym not in sub_c.columns or len(sub_c[sym].dropna()) < 25: return None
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
                return score
            return None
            
        # A: 完整方案
        cands_a = []
        for sym in winning_tickers:
            sc = score_stock(sym)
            if sc is not None: cands_a.append((sym, sc))
        if cands_a:
            cands_a.sort(key=lambda x: x[1], reverse=True)
            daily_cands_full[cur_ts] = [x[0] for x in cands_a[:3]]
            
        # B: 无板块雷达 (全市场直接打分)
        cands_b = []
        for sym in sub_c.columns:
            sc = score_stock(sym)
            if sc is not None: cands_b.append((sym, sc))
        if cands_b:
            cands_b.sort(key=lambda x: x[1], reverse=True)
            daily_cands_no_sector[cur_ts] = [x[0] for x in cands_b[:3]]
            
        # C: 无个股打分 (板块内随机/等权)
        eligible_win = [sym for sym in winning_tickers if sym not in ['QQQ', 'SPY', 'SOXX', 'SMH', 'GLD', 'SLV', 'USO', 'IWM', 'EEM'] and sym in sub_c.columns]
        if eligible_win:
            daily_cands_no_stock[cur_ts] = list(np.random.choice(eligible_win, min(3, len(eligible_win)), replace=False))
            
        # D: 纯随机对照
        all_syms = [s for s in sub_c.columns if s not in ['QQQ', 'SPY', 'SOXX', 'SMH', 'GLD', 'SLV', 'USO', 'IWM', 'EEM']]
        if all_syms:
            daily_cands_random[cur_ts] = list(np.random.choice(all_syms, 3, replace=False))

    # ----------------------------------------------------------------------------------
    # 通用仿真执行引擎 (支持入场延迟、摩擦放大、拒单注入、1H逐小时路径追踪)
    # ----------------------------------------------------------------------------------
    def run_simulation(cands_map, entry_timing='T_OPEN', fee_rate=0.0005, slip_rate=0.0002, 
                       drop_prob=0.0, use_1h_intraday=True, date_filter=None):
        initial_cash = 100000.0
        cash = initial_cash
        positions = {}
        daily_nav = []
        completed_trades = []
        
        sim_dates = [d for d in trading_dates if date_filter is None or date_filter(d)]
        if not sim_dates: return None
        
        for cur_ts in sim_dates:
            cur_idx = dates.index(cur_ts)
            
            # 1. 检查已有持仓生命周期
            closed_syms = []
            for sym, pos in list(positions.items()):
                pos['hold_count'] += 1
                
                is_stopped = False
                exit_price = 0.0
                reason = 'HOLD_TIMEOUT'
                
                if use_1h_intraday and sym in df_1h_dict:
                    # 1H 逐小时真实路径推进
                    df_sym_1h = df_1h_dict[sym]
                    cur_1h_bars = df_sym_1h[df_sym_1h['date_utc'] == cur_ts.date()]
                    if not cur_1h_bars.empty:
                        for _, bar in cur_1h_bars.iterrows():
                            b_high = bar['high']
                            b_low = bar['low']
                            b_close = bar['close']
                            if b_high > pos['highest_p']: pos['highest_p'] = b_high
                            
                            # 盘中逐 1H 检查移动止损 3.5%
                            if (b_low / pos['highest_p'] - 1.0) <= -0.035:
                                is_stopped = True
                                exit_price = pos['highest_p'] * (1.0 - 0.035)
                                reason = 'TRAILING_STOP_1H'
                                break
                    else:
                        # 降级到日线
                        c_h = piv_high[sym].iloc[cur_idx]
                        c_l = piv_low[sym].iloc[cur_idx]
                        if c_h > pos['highest_p']: pos['highest_p'] = c_h
                        if (c_l / pos['highest_p'] - 1.0) <= -0.035:
                            is_stopped = True
                            exit_price = pos['highest_p'] * (1.0 - 0.035)
                            reason = 'TRAILING_STOP_1D'
                else:
                    c_h = piv_high[sym].iloc[cur_idx]
                    c_l = piv_low[sym].iloc[cur_idx]
                    if c_h > pos['highest_p']: pos['highest_p'] = c_h
                    if (c_l / pos['highest_p'] - 1.0) <= -0.035:
                        is_stopped = True
                        exit_price = pos['highest_p'] * (1.0 - 0.035)
                        reason = 'TRAILING_STOP_1D'
                        
                # 满 5 天平仓
                if not is_stopped and pos['hold_count'] >= 5:
                    is_stopped = True
                    exit_price = piv_close[sym].iloc[cur_idx]
                    reason = '5D_EXPIRE'
                    
                if is_stopped and exit_price > 0:
                    pos_val = pos['shares'] * exit_price
                    total_fee = pos_val * (fee_rate + slip_rate)
                    cash += (pos_val - total_fee)
                    
                    trade_pnl = (exit_price / pos['entry_price'] - 1.0 - (fee_rate + slip_rate)*2) * 100.0
                    completed_trades.append({'symbol': sym, 'pnl_pct': trade_pnl, 'reason': reason})
                    closed_syms.append(sym)
                    
            for s in closed_syms: del positions[s]
                
            # 2. 开仓新机会
            avail_slots = 5 - len(positions)
            if avail_slots > 0 and cur_ts in cands_map:
                sec_counts = {}
                for s in positions:
                    sec = ticker_to_sector.get(s, 'unknown')
                    sec_counts[sec] = sec_counts.get(sec, 0) + 1
                    
                cands = cands_map[cur_ts]
                for sym in cands:
                    if avail_slots <= 0: break
                    if sym in positions: continue
                    sec = ticker_to_sector.get(sym, 'unknown')
                    if sec_counts.get(sec, 0) >= 2: continue
                    
                    # 模拟拒单/撮合失败 (10% drop)
                    if drop_prob > 0 and np.random.rand() < drop_prob: continue
                    
                    # 入场价格确定
                    if entry_timing == 'T_OPEN':
                        entry_p = piv_open[sym].iloc[cur_idx]
                    elif entry_timing == 'T_CLOSE':
                        entry_p = piv_close[sym].iloc[cur_idx]
                    elif entry_timing == 'T_PLUS_1_OPEN':
                        if cur_idx + 1 < len(dates):
                            entry_p = piv_open[sym].iloc[cur_idx + 1]
                        else:
                            continue
                            
                    if np.isnan(entry_p) or entry_p <= 0: continue
                    
                    current_nav_calc = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                    slot_budget = min(cash * 0.95, current_nav_calc / 5.0)
                    if slot_budget < 1000.0: break
                    
                    total_fee = slot_budget * (fee_rate + slip_rate)
                    buy_val = slot_budget - total_fee
                    shares = buy_val / entry_p
                    cash -= slot_budget
                    
                    positions[sym] = {'entry_price': entry_p, 'hold_count': 0, 'shares': shares, 'highest_p': entry_p}
                    sec_counts[sec] = sec_counts.get(sec, 0) + 1
                    avail_slots -= 1
                    
            # 3. 记录每日 NAV
            c_nav = cash
            for sym, pos in positions.items():
                c_p = piv_close[sym].iloc[cur_idx]
                c_nav += pos['shares'] * (c_p if not np.isnan(c_p) and c_p > 0 else pos['entry_price'])
            daily_nav.append(c_nav)
            
        s_nav = pd.Series(daily_nav)
        if s_nav.empty: return None
        peak = s_nav.cummax()
        mdd = ((s_nav - peak) / peak * 100.0).min()
        tot_ret = (s_nav.iloc[-1] / initial_cash - 1.0) * 100.0
        d_rets = s_nav.pct_change().dropna()
        sharpe = (d_rets.mean() / d_rets.std() * np.sqrt(252)) if d_rets.std() > 0 else 0.0
        
        tdf = pd.DataFrame(completed_trades)
        wr = (tdf['pnl_pct'] > 0).mean() * 100.0 if not tdf.empty else 0.0
        pf = abs(tdf[tdf['pnl_pct'] > 0]['pnl_pct'].sum() / (tdf[tdf['pnl_pct'] <= 0]['pnl_pct'].sum() + 1e-8)) if not tdf.empty else 0.0
        
        return {
            'tot_ret': tot_ret, 'final_nav': s_nav.iloc[-1], 'mdd': mdd, 
            'sharpe': sharpe, 'pf': pf, 'wr': wr, 'trades': len(tdf)
        }

    # ==================================================================================
    # 打印各大测试结果
    # ==================================================================================

    print("=" * 125)
    print("       AUDIT 1: ENTRY TIMING DELAY TEST (入场时机延迟与次日反转衰减检验)")
    print("=" * 125)
    print(f"{'入场时机方案 (Entry Timing)':<40s} | {'4.5年复利净值':>14s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 125)
    res_t_open = run_simulation(daily_cands_full, entry_timing='T_OPEN')
    res_t_close = run_simulation(daily_cands_full, entry_timing='T_CLOSE')
    res_t1_open = run_simulation(daily_cands_full, entry_timing='T_PLUS_1_OPEN')
    print(f"{'Option A: T 日开盘买入 (T-Open 标准方案)':<40s} | ${res_t_open['final_nav']:>12,.0f} | {res_t_open['mdd']:>7.2f}% | {res_t_open['sharpe']:>8.2f} | {res_t_open['pf']:>6.2f} | {res_t_open['wr']:>4.1f}% | {res_t_open['trades']:>6d}")
    print(f"{'Option B: T 日收盘买入 (T-Close 延迟半天)':<40s} | ${res_t_close['final_nav']:>12,.0f} | {res_t_close['mdd']:>7.2f}% | {res_t_close['sharpe']:>8.2f} | {res_t_close['pf']:>6.2f} | {res_t_close['wr']:>4.1f}% | {res_t_close['trades']:>6d}")
    print(f"{'Option C: T+1 日开盘买入 (T+1 Open 延迟1天)':<40s} | ${res_t1_open['final_nav']:>12,.0f} | {res_t1_open['mdd']:>7.2f}% | {res_t1_open['sharpe']:>8.2f} | {res_t1_open['pf']:>6.2f} | {res_t1_open['wr']:>4.1f}% | {res_t1_open['trades']:>6d}")
    print("=" * 125, flush=True)

    print("\n" + "=" * 125)
    print("       AUDIT 2: ALPHA ABLATION & ATTRIBUTION TEST (Alpha 归因与消融对照)")
    print("=" * 125)
    print(f"{'选股与归因配置方案 (Ablation Configuration)':<40s} | {'4.5年复利净值':>14s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 125)
    res_full = run_simulation(daily_cands_full)
    res_no_sec = run_simulation(daily_cands_no_sector)
    res_no_stk = run_simulation(daily_cands_no_stock)
    res_rand = run_simulation(daily_cands_random)
    print(f"{'1. 完整体系 (大盘门控 + 行业雷达 + 个股打分)':<40s} | ${res_full['final_nav']:>12,.0f} | {res_full['mdd']:>7.2f}% | {res_full['sharpe']:>8.2f} | {res_full['pf']:>6.2f} | {res_full['wr']:>4.1f}% | {res_full['trades']:>6d}")
    print(f"{'2. 剥离行业雷达 (大盘门控 + 全市场个股打分)':<40s} | ${res_no_sec['final_nav']:>12,.0f} | {res_no_sec['mdd']:>7.2f}% | {res_no_sec['sharpe']:>8.2f} | {res_no_sec['pf']:>6.2f} | {res_no_sec['wr']:>4.1f}% | {res_no_sec['trades']:>6d}")
    print(f"{'3. 剥离个股打分 (大盘门控 + 行业雷达 + 随机选股)':<40s} | ${res_no_stk['final_nav']:>12,.0f} | {res_no_stk['mdd']:>7.2f}% | {res_no_stk['sharpe']:>8.2f} | {res_no_stk['pf']:>6.2f} | {res_no_stk['wr']:>4.1f}% | {res_no_stk['trades']:>6d}")
    print(f"{'4. 纯随机对照组 (大盘门控 + 纯随机选股)':<40s} | ${res_rand['final_nav']:>12,.0f} | {res_rand['mdd']:>7.2f}% | {res_rand['sharpe']:>8.2f} | {res_rand['pf']:>6.2f} | {res_rand['wr']:>4.1f}% | {res_rand['trades']:>6d}")
    print("=" * 125, flush=True)

    print("\n" + "=" * 125)
    print("       AUDIT 3: MULTI-REGIME STRESS & OUT-OF-SAMPLE TEST (四大历史宏观周期分段检验)")
    print("=" * 125)
    print(f"{'历史宏观周期阶段 (Macro Regime & Window)':<40s} | {'阶段收益率':>10s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 125)
    r_2022 = run_simulation(daily_cands_full, date_filter=lambda d: d < pd.to_datetime('2023-01-01'))
    r_2023 = run_simulation(daily_cands_full, date_filter=lambda d: pd.to_datetime('2023-01-01') <= d < pd.to_datetime('2024-01-01'))
    r_2024 = run_simulation(daily_cands_full, date_filter=lambda d: pd.to_datetime('2024-01-01') <= d < pd.to_datetime('2025-01-01'))
    r_oos = run_simulation(daily_cands_full, date_filter=lambda d: d >= pd.to_datetime('2025-01-01'))
    print(f"{'1. 2022 深度熊市 (美联储激进加息杀估值)':<40s} | {r_2022['tot_ret']:>+9.2f}% | {r_2022['mdd']:>7.2f}% | {r_2022['sharpe']:>8.2f} | {r_2022['pf']:>6.2f} | {r_2022['wr']:>4.1f}% | {r_2022['trades']:>6d}")
    print(f"{'2. 2023 AI 爆发牛市 (生成式 AI 与大科技主升浪)':<40s} | {r_2023['tot_ret']:>+9.2f}% | {r_2023['mdd']:>7.2f}% | {r_2023['sharpe']:>8.2f} | {r_2023['pf']:>6.2f} | {r_2023['wr']:>4.1f}% | {r_2023['trades']:>6d}")
    print(f"{'3. 2024 高位震荡市 (降息预期拉扯与行业轮动)':<40s} | {r_2024['tot_ret']:>+9.2f}% | {r_2024['mdd']:>7.2f}% | {r_2024['sharpe']:>8.2f} | {r_2024['pf']:>6.2f} | {r_2024['wr']:>4.1f}% | {r_2024['trades']:>6d}")
    print(f"{'4. 2025~2026 纯样本外 (OOS 盲测锁定区间)':<40s} | {r_oos['tot_ret']:>+9.2f}% | {r_oos['mdd']:>7.2f}% | {r_oos['sharpe']:>8.2f} | {r_oos['pf']:>6.2f} | {r_oos['wr']:>4.1f}% | {r_oos['trades']:>6d}")
    print("=" * 125, flush=True)

    print("\n" + "=" * 125)
    print("       AUDIT 4: EXTREME FRICTION & 10% DROP STRESS TEST (实盘极端摩擦与拒单压力测试)")
    print("=" * 125)
    print(f"{'实盘摩擦与订单执行环境 (Execution Friction)':<40s} | {'4.5年复利净值':>14s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 125)
    res_base = run_simulation(daily_cands_full, fee_rate=0.0005, slip_rate=0.0002, drop_prob=0.0)
    res_2x = run_simulation(daily_cands_full, fee_rate=0.0010, slip_rate=0.0005, drop_prob=0.0)
    res_4x = run_simulation(daily_cands_full, fee_rate=0.0020, slip_rate=0.0010, drop_prob=0.0)
    res_drop10 = run_simulation(daily_cands_full, fee_rate=0.0020, slip_rate=0.0010, drop_prob=0.10)
    print(f"{'1. 标准摩擦 (单边0.07%: 0.05%佣金+0.02%滑点)':<40s} | ${res_base['final_nav']:>12,.0f} | {res_base['mdd']:>7.2f}% | {res_base['sharpe']:>8.2f} | {res_base['pf']:>6.2f} | {res_base['wr']:>4.1f}% | {res_base['trades']:>6d}")
    print(f"{'2. 双倍摩擦 (单边0.15%: 0.10%佣金+0.05%滑点)':<40s} | ${res_2x['final_nav']:>12,.0f} | {res_2x['mdd']:>7.2f}% | {res_2x['sharpe']:>8.2f} | {res_2x['pf']:>6.2f} | {res_2x['wr']:>4.1f}% | {res_2x['trades']:>6d}")
    print(f"{'3. 四倍极端摩擦 (单边0.30%: 0.20%佣金+0.10%滑点)':<40s} | ${res_4x['final_nav']:>12,.0f} | {res_4x['mdd']:>7.2f}% | {res_4x['sharpe']:>8.2f} | {res_4x['pf']:>6.2f} | {res_4x['wr']:>4.1f}% | {res_4x['trades']:>6d}")
    print(f"{'4. 极端破坏: 四倍摩擦 + 10% 随机拒单/失败':<40s} | ${res_drop10['final_nav']:>12,.0f} | {res_drop10['mdd']:>7.2f}% | {res_drop10['sharpe']:>8.2f} | {res_drop10['pf']:>6.2f} | {res_drop10['wr']:>4.1f}% | {res_drop10['trades']:>6d}")
    print("=" * 125, flush=True)

if __name__ == '__main__':
    run_production_audit_battery()
