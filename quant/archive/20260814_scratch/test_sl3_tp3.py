"""
Test 3% Stop Loss & 3% Take Profit on BTC & ETH (2022-2025.5)
=============================================================
Evaluates whether symmetric 3% SL and 3% TP improves expectancy for:
1. Inverted Mean-Reversion Factor (OI surge -> SHORT, OI plunge -> LONG)
2. Standard Momentum Factor (OI surge -> LONG, OI plunge -> SHORT)
"""
import sys, os, sqlite3, pandas as pd, numpy as np

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

DB_PATH = 'd:/XNLH/data/binance_vision_2021_2025.db'
conn = sqlite3.connect(DB_PATH)
v_ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h ORDER BY ts ASC", conn)
v_oi = pd.read_sql("SELECT * FROM open_interest ORDER BY ts ASC", conn)
conn.close()

symbols = ['BTC', 'ETH']
engine_cfg_3pct = dict(
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6, pos_size=0.33,
    fixed_sl=0.03, trailing_sl=0.025, take_profit=0.03
)

engine_cfg_5pct = dict(
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6, pos_size=0.33,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05
)

print("=" * 110)
print("  【止盈 3% + 止损 3% 参数实验：2022 ~ 2025.5 (BTC & ETH)】")
print("=" * 110)

for sym in symbols:
    df_ohlcv = v_ohlcv[v_ohlcv['symbol'] == sym].copy()
    df_oi = v_oi[v_oi['symbol'] == sym].copy()
    
    d6 = build_signal(sym, df_ohlcv, df_oi, lookback=24, threshold=20)
    mask = (d6.index >= '2022-01-01') & (d6.index <= '2025-06-30 23:59:59')
    sub_d6 = d6[mask].copy()
    
    sig_raw = sub_d6['signal'].astype(int)
    sig_inverted = -sig_raw
    
    print(f"\n▶ 标的: 【{sym}】 (2022-01-01 ~ 2025-06-30, 3.5年)")
    print("-" * 110)
    
    # 1. 原始 5% 止损/止盈 (基准)
    eng_5p_inv = SLTPEngine(**engine_cfg_5pct)
    st_5p_inv, tr_5p_inv, _ = eng_5p_inv.run(sub_d6[['open', 'high', 'low', 'close']], sig_inverted)
    cap_5p_inv = 547.41
    for t in tr_5p_inv: cap_5p_inv *= (1.0 + t['capital_return'])
    
    # 2. 新参数 3% 止损 + 3% 止盈 (反向均值模式)
    eng_3p_inv = SLTPEngine(**engine_cfg_3pct)
    st_3p_inv, tr_3p_inv, _ = eng_3p_inv.run(sub_d6[['open', 'high', 'low', 'close']], sig_inverted)
    cap_3p_inv = 547.41
    for t in tr_3p_inv: cap_3p_inv *= (1.0 + t['capital_return'])
    
    # 3. 新参数 3% 止损 + 3% 止盈 (正向动量模式)
    eng_3p_raw = SLTPEngine(**engine_cfg_3pct)
    st_3p_raw, tr_3p_raw, _ = eng_3p_raw.run(sub_d6[['open', 'high', 'low', 'close']], sig_raw)
    cap_3p_raw = 547.41
    for t in tr_3p_raw: cap_3p_raw *= (1.0 + t['capital_return'])
    
    print(f"  • [反向均值 | 5% SL / 5% TP (原版)] 交易: {st_5p_inv['Trades']:>4} 笔 | 胜率: {st_5p_inv['WR%']:>5.1f}% | PF: {st_5p_inv['PF']:>5.2f} | 净收益: {st_5p_inv['TotalRet%']:>+7.2f}% | MDD: {st_5p_inv['MDD%']:>6.2f}% | $547 ──> ${cap_5p_inv:>7.2f}")
    print(f"  • [反向均值 | 3% SL / 3% TP (新版)] 交易: {st_3p_inv['Trades']:>4} 笔 | 胜率: {st_3p_inv['WR%']:>5.1f}% | PF: {st_3p_inv['PF']:>5.2f} | 净收益: {st_3p_inv['TotalRet%']:>+7.2f}% | MDD: {st_3p_inv['MDD%']:>6.2f}% | $547 ──> ${cap_3p_inv:>7.2f}")
    print(f"  • [正向动量 | 3% SL / 3% TP (新版)] 交易: {st_3p_raw['Trades']:>4} 笔 | 胜率: {st_3p_raw['WR%']:>5.1f}% | PF: {st_3p_raw['PF']:>5.2f} | 净收益: {st_3p_raw['TotalRet%']:>+7.2f}% | MDD: {st_3p_raw['MDD%']:>6.2f}% | $547 ──> ${cap_3p_raw:>7.2f}")
    
    # 统计出场类型分布
    tdf_3p = pd.DataFrame(tr_3p_inv)
    if not tdf_3p.empty:
        tp_cnt = (tdf_3p['exit_type'].str.startswith('take_profit')).sum()
        sl_cnt = (tdf_3p['exit_type'].str.contains('sl')).sum()
        sig_cnt = (tdf_3p['exit_type'].str.startswith('signal')).sum()
        print(f"    👉 3% 反向均值出场构成: 3%止盈触发 {tp_cnt} 笔 ({(tp_cnt/len(tdf_3p))*100:.1f}%), 3%止损触发 {sl_cnt} 笔 ({(sl_cnt/len(tdf_3p))*100:.1f}%), 信号/反转平仓 {sig_cnt} 笔 ({(sig_cnt/len(tdf_3p))*100:.1f}%)")

print("\n" + "=" * 110)
