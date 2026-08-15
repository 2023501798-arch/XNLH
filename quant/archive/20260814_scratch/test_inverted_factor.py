"""
Test Inverted / Mean-Reversion Factor on BTC & ETH (2022-2025.5)
================================================================
Hypothesis:
If OI momentum fails due to false breakouts on BTC/ETH during 2022-2025,
does reversing the signal (OI surge -> SHORT, OI plunge -> LONG) produce positive alpha?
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
engine_cfg = dict(
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6, pos_size=0.33,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05
)

print("=" * 110)
print("  【因子反转实验：2022 ~ 2025.5 反向交易 (OI 激增做空 / OI 骤降做多)】")
print("=" * 110)

for sym in symbols:
    df_ohlcv = v_ohlcv[v_ohlcv['symbol'] == sym].copy()
    df_oi = v_oi[v_oi['symbol'] == sym].copy()
    
    # 计算原始信号 (带 2021 预热)
    d6 = build_signal(sym, df_ohlcv, df_oi, lookback=24, threshold=20)
    
    # 截取 2022-01-01 ~ 2025-06-30
    mask_2022_2025_5 = (d6.index >= '2022-01-01') & (d6.index <= '2025-06-30 23:59:59')
    sub_d6 = d6[mask_2022_2025_5].copy()
    
    # 1. 原始正向动量信号
    sig_raw = sub_d6['signal'].astype(int)
    
    # 2. 翻转信号 (反向均值回归 / 反做假突破)
    sig_inverted = -sig_raw
    
    # 回测正向
    eng_raw = SLTPEngine(**engine_cfg)
    st_raw, tr_raw, _ = eng_raw.run(sub_d6[['open', 'high', 'low', 'close']], sig_raw)
    cap_raw = 547.41
    for t in tr_raw: cap_raw *= (1.0 + t['capital_return'])
    
    # 回测反转
    eng_inv = SLTPEngine(**engine_cfg)
    st_inv, tr_inv, _ = eng_inv.run(sub_d6[['open', 'high', 'low', 'close']], sig_inverted)
    cap_inv = 547.41
    for t in tr_inv: cap_inv *= (1.0 + t['capital_return'])
    
    print(f"\n▶ 标的: 【{sym}】 (2022-01-01 ~ 2025-06-30, 3.5年)")
    print("-" * 110)
    print(f"  • [正向动量 (追突破)] 交易: {st_raw['Trades']:>4} 笔 | 胜率: {st_raw['WR%']:>5.1f}% | PF: {st_raw['PF']:>5.2f} | 净收益: {st_raw['TotalRet%']:>+7.2f}% | MDD: {st_raw['MDD%']:>6.2f}% | $547 ──> ${cap_raw:>7.2f}")
    print(f"  • [反向均值 (做假突破)] 交易: {st_inv['Trades']:>4} 笔 | 胜率: {st_inv['WR%']:>5.1f}% | PF: {st_inv['PF']:>5.2f} | 净收益: {st_inv['TotalRet%']:>+7.2f}% | MDD: {st_inv['MDD%']:>6.2f}% | $547 ──> ${cap_inv:>7.2f}")
    
    # 逐年拆解反转效果
    print(f"\n  【{sym} 反向均值回归逐年收益明细】:")
    for yr in [2022, 2023, 2024, 2025]:
        m_yr = (sub_d6.index >= f"{yr}-01-01") & (sub_d6.index <= f"{yr}-12-31 23:59:59")
        if not m_yr.any(): continue
        eng_yr = SLTPEngine(**engine_cfg)
        st_yr, tr_yr, _ = eng_yr.run(sub_d6.loc[m_yr, ['open', 'high', 'low', 'close']], sig_inverted[m_yr])
        print(f"    • {yr} 年: 交易 {st_yr['Trades']:>3} 笔 | 胜率: {st_yr['WR%']:>5.1f}% | PF: {st_yr['PF']:>5.2f} | 收益: {st_yr['TotalRet%']:>+7.2f}% | MDD: {st_yr['MDD%']:>6.2f}%")

print("\n" + "=" * 110)
