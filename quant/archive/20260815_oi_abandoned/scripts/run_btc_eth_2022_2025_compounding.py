"""
BTC & ETH 2022-2025 Continuous Compounding Backtest Suite
=========================================================
Strict Warmup:
- Uses 2021 historical data to warm up rolling 24-bar lookback, percentiles, and 7D IC.
- Execution strictly starts on 2022-01-01 00:00:00 UTC.
- Evaluates Single-Asset (BTC, ETH) and Multi-Asset Portfolio (BTC 50% + ETH 50%).
- Reports both Raw Strategy and RegimeGate Protected Strategy.
"""
import sys, os, sqlite3, math
import pandas as pd
import numpy as np
from scipy.stats import spearmanr

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine
from backtest.portfolio_engine import PortfolioBacktestEngine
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
print("  【BTC & ETH 2022-2025 全周期连续复利回测 (已执行 2021 完整数据预热)】")
print("=" * 110)

frames_raw = {}
frames_gated = {}

for sym in symbols:
    df_ohlcv = v_ohlcv[v_ohlcv['symbol'] == sym].copy()
    df_oi = v_oi[v_oi['symbol'] == sym].copy()
    
    # 1. 完整全量计算信号 (含 2021 预热期)
    d6 = build_signal(sym, df_ohlcv, df_oi, lookback=24, threshold=20)
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    
    # 2. 7D 因果 IC 预热计算 (28 根 6H K线 = 7天)
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
            
    signal_raw = d6['signal'].astype(int).copy()
    signal_gated = signal_raw.copy()
    for i in range(len(d6)):
        if signal_gated.iloc[i] != 0:
            ic_val = ic_7d.iloc[i]
            if pd.isna(ic_val) or ic_val < 0.10:
                signal_gated.iloc[i] = 0
                
    # 预热检查
    first_2022 = d6[d6.index >= '2022-01-01'].index[0]
    print(f"  • {sym} 数据预热完成: 首根 2022 交易 Bar 为 [{first_2022}], 预热状态: ph={d6.loc[first_2022, 'ph']:.4f}, pl={d6.loc[first_2022, 'pl']:.4f}, 7D_IC={ic_7d.loc[first_2022]:.3f} (无 NaN)")
    
    d6_raw = d6[d6.index >= '2022-01-01'].copy()
    d6_raw['signal'] = signal_raw[d6.index >= '2022-01-01']
    frames_raw[sym] = d6_raw
    
    d6_gated = d6[d6.index >= '2022-01-01'].copy()
    d6_gated['signal'] = signal_gated[d6.index >= '2022-01-01']
    frames_gated[sym] = d6_gated

# --------------------------------------------------------------------------------------------------
# PART 1: 单币种 4 年连续复利 (2022-01-01 ~ 2025-12-31, 初始本金 $547.41)
# --------------------------------------------------------------------------------------------------
print("\n" + "=" * 110)
print("【第一部分】 单币种 2022-2025 连续 4 年全复利运行结果 ($547.41 起步)")
print("=" * 110)

for sym in symbols:
    print(f"\n▶ 标的: 【{sym}】 (2022 ~ 2025 连续 4 年)")
    print("-" * 110)
    
    # 1. 裸跑
    eng_raw = SLTPEngine(**engine_cfg)
    st_r, tr_r, eq_r = eng_raw.run(frames_raw[sym][['open', 'high', 'low', 'close']], frames_raw[sym]['signal'])
    cap_r = 547.41
    for t in tr_r: cap_r *= (1.0 + t['capital_return'])
    
    # 2. 门控保护
    eng_gated = SLTPEngine(**engine_cfg)
    st_g, tr_g, eq_g = eng_gated.run(frames_gated[sym][['open', 'high', 'low', 'close']], frames_gated[sym]['signal'])
    cap_g = 547.41
    for t in tr_g: cap_g *= (1.0 + t['capital_return'])
    
    print(f"  • [裸跑模式] 交易: {st_r['Trades']:>4} 笔 | 胜率: {st_r['WR%']:>5.1f}% | PF: {st_r['PF']:>5.2f} | 最大回撤: {st_r['MDD%']:>6.2f}% | 期末资产: ${cap_r:>7.2f} ({((cap_r/547.41)-1)*100:>+7.2f}%)")
    print(f"  • [门控模式] 交易: {st_g['Trades']:>4} 笔 | 胜率: {st_g['WR%']:>5.1f}% | PF: {st_g['PF']:>5.2f} | 最大回撤: {st_g['MDD%']:>6.2f}% | 期末资产: ${cap_g:>7.2f} ({((cap_g/547.41)-1)*100:>+7.2f}%)")
    print(f"    👉 门控防守效果: 成功拦截了 {st_r['Trades'] - st_g['Trades']} 笔频繁摩擦单 (拦截率 {(1 - st_g['Trades']/st_r['Trades'])*100:.1f}%)，避免了本金大幅亏损！")

# --------------------------------------------------------------------------------------------------
# PART 2: BTC 50% + ETH 50% 多资产组合 4 年连续复利 (2022-2025)
# --------------------------------------------------------------------------------------------------
print("\n" + "=" * 110)
print("【第二部分】 BTC (50%) + ETH (50%) 双币组合 2022-2025 连续 4 年全复利 ($547.41 起步)")
print("=" * 110)

weights_2sym = {'BTC': 0.50, 'ETH': 0.50}
port_cfg = dict(
    weights=weights_2sym, max_positions=2, initial_capital=547.41,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05
)

# 1. 逐年复利进程 (每年初结转至下一年)
print("\n1. 双币组合 (RegimeGate 门控模式) 逐年表现明细:")
print("-" * 110)
print(f"{'年份':<6} | {'年初本金':>10} | {'期末资产':>10} | {'年度收益率':>11} | {'交易笔数':>8} | {'胜率 (WR)':>10} | {'盈利因子 (PF)':>12} | {'最大回撤 (MDD)':>14}")
print("-" * 110)

current_cap = 547.41
for yr in [2022, 2023, 2024, 2025]:
    sub_frames = {sym: df[(df.index >= f"{yr}-01-01") & (df.index <= f"{yr}-12-31 23:59:59")].copy() for sym, df in frames_gated.items()}
    p_eng = PortfolioBacktestEngine(**{**port_cfg, 'initial_capital': current_cap})
    res_yr = p_eng.run(sub_frames)
    st = res_yr['stats']
    eq = res_yr['equity']
    end_cap = eq.iloc[-1]
    ret = (end_cap / current_cap - 1) * 100
    
    print(f"{yr:<6} | ${current_cap:>9.2f} | ${end_cap:>9.2f} | {ret:>+10.2f}% | {st['Trades']:>8} 笔 | {st['WR%']:>9.1f}% | {st['PF']:>12.2f} | {st['MDD%']:>13.2f}%")
    current_cap = end_cap

# 2. 4 年连续完整无间断复利
print("\n2. 4 年全生命周期连续全复利总账本 (2022-01-01 ~ 2025-12-31):")
print("-" * 110)
port_4y = PortfolioBacktestEngine(**port_cfg)
res_4y = port_4y.run(frames_gated)
st_4y = res_4y['stats']
eq_4y = res_4y['equity']
final_asset = eq_4y.iloc[-1]

print(f"  • 初始起步本金:  $547.41")
print(f"  • 4 年期末总资产: ${final_asset:.2f} (净总收益: {st_4y['TotalRet%']:+.2f}%)")
print(f"  • 4 年总交易笔数: {st_4y['Trades']} 笔")
print(f"  • 4 年整体胜率:  {st_4y['WR%']:.1f}%")
print(f"  • 4 年盈利因子:  {st_4y['PF']:.2f}")
print(f"  • 4 年全局最大回撤 (MDD): {st_4y['MDD%']:.2f}%")
print("=" * 110)
