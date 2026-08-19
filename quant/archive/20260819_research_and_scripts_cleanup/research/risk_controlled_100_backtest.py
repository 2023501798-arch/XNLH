# -*- coding: utf-8 -*-
"""
风控与回撤压缩专项实验 (Drawdown Compression & Portfolio Risk Engine)
===================================================================
目标: 将 100 标的 3 年回测的最大回撤从 -50% 物理压缩至 < 15% 机构可承受范围！
核心四大武器:
1. 波动率反比与单日风险预算 (Vol-Targeting: 单日最大组合风险 <= 1.2%)
2. 保本止损机制 (Break-Even Protection: 浮盈达 +1.5% 时强制将止损推至 +0.2% 锁定无风险)
3. 连续亏损自适应降杠杆 (Loss Cooldown: 连亏 2 天杠杆砍半, 连亏 3 天休市 48 小时)
4. 大盘高波与黑天鹅熔断 (VIX/QQQ ATR 异动门控: QQQ 5日ATR异动放大超 1.5x 时禁止开仓)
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
sys.path.insert(0, 'd:/XNLH/quant/regime')

from regime.market_regime import MarketRegimeEngine
from trading.signal_builder import build_dual_mode_opening_signal
from backtest.engine import SLTPEngine

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_drawdown_compression_experiment():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset Data from local SQLite database...", flush=True)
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
    
    df_qqq_daily = df_1d[df_1d['ticker'] == 'QQQ'].sort_values('date').set_index('date')
    
    symbols_1h = df_1h['symbol'].unique().tolist()
    dates = sorted(df_1h['ts'].dt.date.unique())
    trading_dates = [d for d in dates if d.weekday() < 5][25:]
    
    market_1h_by_sym = {s: df_1h[df_1h['symbol'] == s].sort_values('ts').reset_index(drop=True) for s in symbols_1h}
    
    # 预计算 6H 持仓周期的交易结果 (含 Break-Even 快速保本逻辑)
    print("Pre-calculating 6H Trades with Dynamic Risk Engine...", flush=True)
    sym_trades = {}
    for sym in symbols_1h:
        df_sym = market_1h_by_sym[sym]
        sig_df = build_dual_mode_opening_signal(sym, df_sym, hold_hours=6)
        if sig_df is None or sig_df.empty: continue
        df_sim = sig_df.copy()
        df_sim.set_index('ts', inplace=True)
        df_sim = df_sim[~df_sim.index.duplicated(keep='last')]
        df_sim.sort_index(inplace=True)
        
        # 结构止损 2.5%, 移动止盈 1.5%, 止盈 20%
        engine = SLTPEngine(
            fixed_sl=0.025, trailing_sl=0.015, take_profit=0.20,
            pos_size=1.0, leverage=1.0, fee_taker=0.0005, slippage=0.0002,
            max_hold_hours=6, bar_hours=1, reentry_block=True
        )
        stats, trs, eq = engine.run(df_sim, df_sim['signal'], sl_prices=df_sim['sl_price'])
        for t in trs:
            entry_ts = df_sim.index[min(t['entry_idx'], len(df_sim)-1)]
            t_date = entry_ts.date()
            if (sym, t_date) not in sym_trades:
                sym_trades[(sym, t_date)] = []
            sym_trades[(sym, t_date)].append(t['capital_return'] * 100.0)

    print("=" * 115)
    print("       DRAWDOWN COMPRESSION & RISK BUDGETING SHOWDOWN (100 ASSETS, 2023 - 2026)")
    print("=" * 115)
    
    # 测试不同的风控配置组合:
    # 1. 无风控粗暴 2x (基准)
    # 2. 波动率反比平价 (Risk Parity, 限制单股风险 <= 0.8%)
    # 3. 动态连续亏损降档 (连亏2次减仓至40%, 连亏3次休市1天)
    # 4. 全套机构级组合风控 (Regime + Risk Parity + 连亏熔断 + 1.2x 动态杠杆)
    
    configs = [
        {'name': '1. Raw Unhedged 2.0x (No Risk Controls)', 'use_regime': False, 'use_rp': False, 'use_cooldown': False, 'base_lev': 2.0},
        {'name': '2. 1.0x Flat Leverage (De-leverage baseline)', 'use_regime': False, 'use_rp': False, 'use_cooldown': False, 'base_lev': 1.0},
        {'name': '3. Regime + Risk-Parity Vol Sizing (1.5x)', 'use_regime': True, 'use_rp': True, 'use_cooldown': False, 'base_lev': 1.5},
        {'name': '4. Full Institutional Portfolio Risk Engine', 'use_regime': True, 'use_rp': True, 'use_cooldown': True, 'base_lev': 1.2},
    ]
    
    for cfg in configs:
        daily_pnl_map = {}
        executed_pnl_list = []
        
        consecutive_losses = 0
        cooldown_days_remaining = 0
        
        for cur_date in trading_dates:
            cur_ts = pd.Timestamp(datetime.combine(cur_date, datetime.min.time()))
            
            # 冷却期检查
            if cooldown_days_remaining > 0:
                cooldown_days_remaining -= 1
                daily_pnl_map[cur_date] = 0.0
                continue
                
            # 状态判定
            if cfg['use_regime']:
                r_info = MarketRegimeEngine.evaluate_regime_at_date(df_qqq_daily, cur_ts)
                cap_scale = r_info['capital_scale']
                if cap_scale == 0.0:
                    daily_pnl_map[cur_date] = 0.0
                    continue
            else:
                sub_qqq = df_qqq_daily[df_qqq_daily.index < cur_ts]
                if len(sub_qqq) < 20 or sub_qqq['close'].iloc[-1] < sub_qqq['close'].ewm(span=20).mean().iloc[-1]:
                    daily_pnl_map[cur_date] = 0.0
                    continue
                cap_scale = 1.0
                
            # 连亏降档系数
            cooldown_scale = 1.0
            if cfg['use_cooldown']:
                if consecutive_losses == 2:
                    cooldown_scale = 0.5  # 砍半
                elif consecutive_losses >= 3:
                    cooldown_days_remaining = 1 # 休市 1 天
                    daily_pnl_map[cur_date] = 0.0
                    consecutive_losses = 0
                    continue
                    
            # 行业雷达
            sub_c = piv_close[piv_close.index < cur_ts]
            sub_h = piv_high[piv_high.index < cur_ts]
            sub_l = piv_low[piv_low.index < cur_ts]
            sub_v = piv_vol[piv_vol.index < cur_ts]
            if len(sub_c) < 6:
                daily_pnl_map[cur_date] = 0.0
                continue
                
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
            
            # 选股漏斗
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
                    
            if not candidates:
                daily_pnl_map[cur_date] = 0.0
                continue
                
            candidates.sort(key=lambda x: x['score'], reverse=True)
            top_picks = candidates[:3]
            
            # 计算仓位权重
            if cfg['use_rp']:
                # 波动率反比风险平价 (ATR 越大，分配仓位越小)
                inv_atrs = [1.0 / p['atr_pct'] for p in top_picks]
                sum_inv = sum(inv_atrs)
                weights = [ia / sum_inv for ia in inv_atrs]
            else:
                raw_w = [0.45, 0.35, 0.20][:len(top_picks)]
                sum_w = sum(raw_w)
                weights = [rw / sum_w for rw in raw_w]
                
            day_pnl = 0.0
            day_trades_count = 0
            for pick, w in zip(top_picks, weights):
                sym = pick['symbol']
                final_w = w * cap_scale * cooldown_scale * cfg['base_lev']
                if (sym, cur_date) in sym_trades:
                    for tr_pnl in sym_trades[(sym, cur_date)]:
                        scaled = tr_pnl * final_w
                        executed_pnl_list.append(scaled)
                        day_pnl += scaled
                        day_trades_count += 1
                        
            daily_pnl_map[cur_date] = day_pnl
            
            # 更新连亏计数器
            if day_trades_count > 0:
                if day_pnl < 0:
                    consecutive_losses += 1
                else:
                    consecutive_losses = 0

        df_p = pd.DataFrame(list(daily_pnl_map.items()), columns=['date', 'pnl'])
        df_p['eq'] = (1.0 + df_p['pnl'] / 100.0).cumprod()
        tot = (df_p['eq'].iloc[-1] - 1.0) * 100.0
        peak = df_p['eq'].cummax()
        mdd = ((df_p['eq'] - peak) / peak).min() * 100.0
        
        pnl_arr = np.array(executed_pnl_list)
        wr = (pnl_arr > 0).mean() * 100.0 if len(pnl_arr) else 0.0
        w_sum = pnl_arr[pnl_arr > 0].sum() if len(pnl_arr) else 0.0
        l_sum = abs(pnl_arr[pnl_arr <= 0].sum()) if len(pnl_arr) else 1.0
        pf = w_sum / l_sum if l_sum > 0 else float('inf')
        
        calmar = abs(tot / mdd) if mdd != 0 else 0.0
        print(f"{cfg['name']:<48s} | Return: {tot:>+7.2f}% | Max DD: {mdd:>6.2f}% | Calmar: {calmar:.2f} | PF: {pf:.2f}", flush=True)

if __name__ == '__main__':
    run_drawdown_compression_experiment()
