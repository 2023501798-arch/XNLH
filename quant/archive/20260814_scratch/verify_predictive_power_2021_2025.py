"""
BTC & ETH 历史真实预测力与实盘回测验证 (2021-01-01 ~ 2025-05-31)
================================================================
使用纯净 Binance Futures UM 合约 K 线与全系统物理同源的实盘逻辑:
1. 信号: trading.signal_builder.build_signal (6H OIV 滚动分位数 24/20)
2. 撮合: backtest.engine.SLTPEngine (v1.2 规范: 双边费率+资金费+滑点+5%TP+5%SL+4%Trail+24h最大持仓)
3. 门控: RegimeGate (ic_7d > 0.10 & activity >= 1.452%)
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine
from config.paths import DB_ALPHA_OS

START_DATE = '2021-01-01'
END_DATE = '2025-05-31 23:59:59'

conn = sqlite3.connect(DB_ALPHA_OS)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{START_DATE}' AND ts <= '{END_DATE}'", conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{START_DATE}' AND ts <= '{END_DATE}'", conn)
conn.close()

# v1.2 严格实盘撮合参数
REAL_PARAMS = dict(
    fixed_sl=0.05,
    trailing_sl=0.04,
    take_profit=0.05,
    fee_taker=0.0005,
    fee_maker=0.0002,
    slippage=0.0005,
    stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24,
    bar_hours=6,
    bars_per_year=1460,
    pos_size=0.33,
    leverage=1.0,
)

engine = SLTPEngine(**REAL_PARAMS)

print("=" * 88)
print(f"  BTC & ETH 真实预测力与实盘模拟审计 (区间: {START_DATE} 至 {END_DATE})")
print("  数据源: 纯 Binance Futures 永续合约 1H K 线 | 撮合口径: v1.2 实盘摩擦")
print("=" * 88)

for sym in ['BTC', 'ETH']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"[{sym}] 无有效数据")
        continue
    
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret_6h'] = d6['close'].shift(-1) / d6['close'] - 1
    d6['fwd_ret_24h'] = d6['close'].shift(-4) / d6['close'] - 1
    d6['year'] = d6.index.year
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    # 7D 滚动 IC (28 根 6H bar)
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret_6h'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret_6h'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    d6['ic_7d'] = ic_7d
    
    # 全量基础统计
    valid = d6.dropna(subset=['oi_chg', 'fwd_ret_6h'])
    full_ic_6h, p_val_6h = spearmanr(valid['oi_chg'], valid['fwd_ret_6h'])
    valid_24h = d6.dropna(subset=['oi_chg', 'fwd_ret_24h'])
    full_ic_24h, p_val_24h = spearmanr(valid_24h['oi_chg'], valid_24h['fwd_ret_24h'])
    
    ic_valid = d6['ic_7d'].dropna()
    pct_ic_pos = (ic_valid > 0).mean() * 100
    pct_ic_strong = (ic_valid > 0.10).mean() * 100
    
    # 信号统计
    longs = d6[d6['signal'] == 1]
    shorts = d6[d6['signal'] == -1]
    
    long_wr_6h = (longs['fwd_ret_6h'] > 0).mean() * 100 if len(longs) > 0 else 0
    short_wr_6h = (shorts['fwd_ret_6h'] < 0).mean() * 100 if len(shorts) > 0 else 0
    long_avg_ret_24h = longs['fwd_ret_24h'].mean() * 100 if len(longs) > 0 else 0
    short_avg_ret_24h = -shorts['fwd_ret_24h'].mean() * 100 if len(shorts) > 0 else 0
    
    # 实盘撮合 1: 原始信号 (Raw Signal)
    _, trades_raw, eq_raw = engine.run(d6, d6['signal'])
    n_raw = len(trades_raw)
    wins_raw = len([t for t in trades_raw if t['net_return'] > 0])
    wr_raw = wins_raw / n_raw * 100 if n_raw > 0 else 0
    gp_raw = sum(t['capital_return'] for t in trades_raw if t['capital_return'] > 0)
    gl_raw = abs(sum(t['capital_return'] for t in trades_raw if t['capital_return'] <= 0))
    pf_raw = gp_raw / gl_raw if gl_raw > 0 else 0
    ret_raw = (eq_raw.iloc[-1] / eq_raw.iloc[0] - 1) * 100 if len(eq_raw) > 0 else 0
    
    # 实盘撮合 2: 带 RegimeGate 门控 (Gated Signal)
    sig_gated = d6['signal'].copy()
    for i in range(len(d6)):
        if sig_gated.iloc[i] != 0:
            ic_val = d6['ic_7d'].iloc[i]
            act_val = d6['activity'].iloc[i]
            if np.isnan(ic_val) or np.isnan(act_val) or not (ic_val > 0.10 and act_val >= 0.014516):
                sig_gated.iloc[i] = 0
    
    _, trades_gated, eq_gated = engine.run(d6, sig_gated)
    n_gated = len(trades_gated)
    wins_gated = len([t for t in trades_gated if t['net_return'] > 0])
    wr_gated = wins_gated / n_gated * 100 if n_gated > 0 else 0
    gp_gated = sum(t['capital_return'] for t in trades_gated if t['capital_return'] > 0)
    gl_gated = abs(sum(t['capital_return'] for t in trades_gated if t['capital_return'] <= 0))
    pf_gated = gp_gated / gl_gated if gl_gated > 0 else 0
    ret_gated = (eq_gated.iloc[-1] / eq_gated.iloc[0] - 1) * 100 if len(eq_gated) > 0 else 0

    print(f"\n{'='*35} 【 {sym} 】 {'='*35}")
    print(f"1. 因子统计预测力 (2021 ~ 2025.5 全量):")
    print(f"   - 6H 全量 IC:     {full_ic_6h:+.4f} (p-value: {p_val_6h:.4f})")
    print(f"   - 24H 全量 IC:    {full_ic_24h:+.4f} (p-value: {p_val_24h:.4f})")
    print(f"   - 7D 滚动 IC 均值: {ic_valid.mean():+.4f} | 正 IC 占比: {pct_ic_pos:.1f}% | 强有效(IC>0.10)占比: {pct_ic_strong:.1f}%")
    print(f"   - 做多信号胜率:   {long_wr_6h:.1f}% (共 {len(longs)} 次) | 24H 预期收益: {long_avg_ret_24h:+.2f}%")
    print(f"   - 做空信号胜率:   {short_wr_6h:.1f}% (共 {len(shorts)} 次) | 24H 预期收益: {short_avg_ret_24h:+.2f}%")
    
    print(f"\n2. 实盘撮合对比 (含滑点/手续费/资金费/止损止盈):")
    print(f"   - 无门控原始策略 (Raw):   交易 {n_raw:<4} 笔 | 胜率 {wr_raw:>5.1f}% | PF {pf_raw:>5.2f} | 累计收益 {ret_raw:>+7.1f}%")
    print(f"   - 带 RegimeGate (Gated):  交易 {n_gated:<4} 笔 | 胜率 {wr_gated:>5.1f}% | PF {pf_gated:>5.2f} | 累计收益 {ret_gated:>+7.1f}%")
    print(f"   - 门控拦截率:             {(n_raw - n_gated)/n_raw*100:.1f}% (成功过滤无效/反向交易)")

    print(f"\n3. 分年度详细表现:")
    print(f"   {'Year':<6} | {'6H IC':<8} | {'Raw Trades':<10} {'Raw WR':<8} {'Raw Ret':<9} | {'Gated Trades':<12} {'Gated WR':<10} {'Gated Ret':<10}")
    print(f"   {'-'*80}")
    for yr in sorted(d6['year'].unique()):
        sub_d6 = d6[d6['year'] == yr]
        v_yr = sub_d6.dropna(subset=['oi_chg', 'fwd_ret_6h'])
        ic_yr, _ = spearmanr(v_yr['oi_chg'], v_yr['fwd_ret_6h']) if len(v_yr) > 10 else (0, 0)
        
        t_raw_yr = [t for t in trades_raw if d6.index[t['entry_idx']].year == yr]
        t_gate_yr = [t for t in trades_gated if d6.index[t['entry_idx']].year == yr]
        
        w_raw = len([t for t in t_raw_yr if t['net_return'] > 0])
        wr_r = w_raw / len(t_raw_yr) * 100 if t_raw_yr else 0
        ret_r = sum(t['capital_return'] for t in t_raw_yr) * 100
        
        w_gate = len([t for t in t_gate_yr if t['net_return'] > 0])
        wr_g = w_gate / len(t_gate_yr) * 100 if t_gate_yr else 0
        ret_g = sum(t['capital_return'] for t in t_gate_yr) * 100
        
        print(f"   {yr:<6} | {ic_yr:>+7.4f} | {len(t_raw_yr):<10} {wr_r:>6.1f}% {ret_r:>+8.1f}% | {len(t_gate_yr):<12} {wr_g:>8.1f}% {ret_g:>+9.1f}%")

print("\n" + "=" * 88)
