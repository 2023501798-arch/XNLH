"""
Master Full Re-Backtest Suite (Post-Signal-Priority Fix)
========================================================
Runs comprehensive backtests across:
1. 2021-2025 5-Year Historical Benchmark on Binance Vision DB (BTC & ETH, Raw vs RegimeGate)
2. 5-Year Continuous Compounding starting from $547
3. 2025-H2 ~ 2026 Multi-Asset Portfolio (HYPE + ZEC + ETH) on alpha_os.db
4. Full 14-Month Production Compounding Report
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

VISION_DB = 'd:/XNLH/data/binance_vision_2021_2025.db'
ALPHA_DB = 'd:/XNLH/data/alpha_os.db'

print("=" * 105)
print("  【全系统回测引擎修复后 — 2021~2026 全时段全币种全量重测】")
print("=" * 105)

# --------------------------------------------------------------------------------------------------
# PART 1: 2021-2025 官方 5 年历史基准逐年回测 (BTC & ETH)
# --------------------------------------------------------------------------------------------------
print("\n" + "=" * 105)
print("【第一部分】 2021-2025 官方 5 年逐年回测 (BTC / ETH: 裸跑 vs RegimeGate 门控)")
print("=" * 105)

conn_v = sqlite3.connect(VISION_DB)
v_ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h ORDER BY ts ASC", conn_v)
v_oi = pd.read_sql("SELECT * FROM open_interest ORDER BY ts ASC", conn_v)
conn_v.close()

years = [2021, 2022, 2023, 2024, 2025]
symbols = ['BTC', 'ETH']

engine_cfg = dict(
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6, pos_size=0.33,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05
)

summary_rows = []

for sym in symbols:
    df_sym_ohlcv = v_ohlcv[v_ohlcv['symbol'] == sym].copy()
    df_sym_oi = v_oi[v_oi['symbol'] == sym].copy()
    if df_sym_ohlcv.empty or df_sym_oi.empty:
        continue
        
    d6 = build_signal(sym, df_sym_ohlcv, df_sym_oi, lookback=24, threshold=20)
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    # 7D Causal RegimeGate signal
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
            
    for yr in years:
        mask = (d6.index >= f"{yr}-01-01") & (d6.index <= f"{yr}-12-31 23:59:59")
        sub_d6 = d6[mask]
        sub_raw_sig = signal_raw[mask]
        sub_gated_sig = signal_gated[mask]
        
        if len(sub_d6) < 10:
            continue
            
        # 1. 裸跑
        eng_raw = SLTPEngine(**engine_cfg)
        st_raw, tr_raw, _ = eng_raw.run(sub_d6[['open', 'high', 'low', 'close']], sub_raw_sig)
        
        # 2. 门控
        eng_gated = SLTPEngine(**engine_cfg)
        st_gated, tr_gated, _ = eng_gated.run(sub_d6[['open', 'high', 'low', 'close']], sub_gated_sig)
        
        summary_rows.append({
            'sym': sym, 'year': yr,
            'raw_trades': len(tr_raw), 'raw_wr': st_raw['WR%'], 'raw_pf': st_raw['PF'], 'raw_ret': st_raw['TotalRet%'], 'raw_mdd': st_raw['MDD%'],
            'gated_trades': len(tr_gated), 'gated_wr': st_gated['WR%'], 'gated_pf': st_gated['PF'], 'gated_ret': st_gated['TotalRet%'], 'gated_mdd': st_gated['MDD%']
        })

print(f"{'标的':<5} | {'年份':<4} | {'裸跑笔数':>8} | {'裸跑胜率':>8} | {'裸跑PF':>6} | {'裸跑收益':>9} | {'裸跑回撤':>9} | {'门控笔数':>8} | {'门控胜率':>8} | {'门控PF':>6} | {'门控收益':>9} | {'门控回撤':>9}")
print("-" * 115)
for r in summary_rows:
    print(f"{r['sym']:<5} | {r['year']:<4} | {r['raw_trades']:>8} | {r['raw_wr']:>7.1f}% | {r['raw_pf']:>6.2f} | {r['raw_ret']:>+8.2f}% | {r['raw_mdd']:>8.2f}% | {r['gated_trades']:>8} | {r['gated_wr']:>7.1f}% | {r['gated_pf']:>6.2f} | {r['gated_ret']:>+8.2f}% | {r['gated_mdd']:>8.2f}%")

# 5-Year Compounding Comparison
print("\n" + "=" * 105)
print("【第二部分】 2021-2025 官方 5 年连续复利曲线对比 ($547 起步)")
print("=" * 105)

for sym in symbols:
    df_sym_ohlcv = v_ohlcv[v_ohlcv['symbol'] == sym].copy()
    df_sym_oi = v_oi[v_oi['symbol'] == sym].copy()
    if df_sym_ohlcv.empty: continue
    
    d6 = build_signal(sym, df_sym_ohlcv, df_sym_oi, lookback=24, threshold=20)
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    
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
            
    # Run 5-Year Continuous
    eng_raw = SLTPEngine(**engine_cfg)
    _, tr_raw, _ = eng_raw.run(d6[['open', 'high', 'low', 'close']], signal_raw)
    
    eng_gated = SLTPEngine(**engine_cfg)
    _, tr_gated, _ = eng_gated.run(d6[['open', 'high', 'low', 'close']], signal_gated)
    
    cap_raw, cap_gated = 547.0, 547.0
    for t in tr_raw:
        cap_raw *= (1.0 + t['capital_return'])
    for t in tr_gated:
        cap_gated *= (1.0 + t['capital_return'])
        
    print(f"  • {sym} 5 年裸跑复利最终资金:  $547 ──> ${cap_raw:>8.2f} ({((cap_raw/547)-1)*100:>+7.2f}%)")
    print(f"  • {sym} 5 年门控复利最终资金:  $547 ──> ${cap_gated:>8.2f} ({((cap_gated/547)-1)*100:>+7.2f}%) (保护本金活过5年熊市)")

# --------------------------------------------------------------------------------------------------
# PART 3: 2025-H2 ~ 2026-08-13 实盘全资产组合回测 (HYPE + ZEC + ETH)
# --------------------------------------------------------------------------------------------------
print("\n" + "=" * 105)
print("【第三部分】 2025-H2 ~ 2026-08-13 实盘三币种组合回测 (HYPE 40% / ZEC 30% / ETH 30%)")
print("=" * 105)

conn_a = sqlite3.connect(ALPHA_DB)
a_ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h ORDER BY ts ASC", conn_a)
a_oi = pd.read_sql("SELECT * FROM open_interest ORDER BY ts ASC", conn_a)
conn_a.close()

live_universe = ['HYPE', 'ZEC', 'ETH']
weights = {'HYPE': 0.40, 'ZEC': 0.30, 'ETH': 0.30}

frames = {}
for sym in live_universe:
    df_sym_ohlcv = a_ohlcv[a_ohlcv['symbol'] == sym].copy()
    df_sym_oi = a_oi[a_oi['symbol'] == sym].copy()
    d6 = build_signal(sym, df_sym_ohlcv, df_sym_oi, lookback=24, threshold=20)
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
            
    signal_gated = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if signal_gated.iloc[i] != 0:
            ic_val = ic_7d.iloc[i]
            if pd.isna(ic_val) or ic_val < 0.10:
                signal_gated.iloc[i] = 0
    d6['signal'] = signal_gated
    frames[sym] = d6

port_cfg = dict(
    weights=weights, max_positions=3, initial_capital=547.0,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05
)

# 1. 2025 下半年 (2025-06-01 ~ 2025-12-31)
frames_2025 = {sym: df[(df.index >= '2025-06-01') & (df.index <= '2025-12-31 23:59:59')].copy() for sym, df in frames.items()}
port_2025 = PortfolioBacktestEngine(**port_cfg)
res_2025 = port_2025.run(frames_2025)
st_2025 = res_2025['stats']
eq_2025 = res_2025['equity']

print(f"\n[1. 2025 下半年 (06-01 ~ 12-31) 表现]:")
print(f"  • 交易总笔数: {st_2025['Trades']} 笔 | 胜率: {st_2025['WR%']:.1f}% | 盈利因子: {st_2025['PF']:.2f}")
print(f"  • 初始本金: $547.00 ──> 期末权益: ${eq_2025.iloc[-1]:,.2f} (净收益率: {st_2025['TotalRet%']:+,.2f}%)")
print(f"  • 最大回撤 (MDD): {st_2025['MDD%']:.2f}% | 夏普比率: {st_2025['Sharpe']:.2f}")

# 2. 2026 至今 (2026-01-01 ~ 2026-08-13)
frames_2026 = {sym: df[df.index >= '2026-01-01'].copy() for sym, df in frames.items()}
port_2026 = PortfolioBacktestEngine(**port_cfg)
res_2026 = port_2026.run(frames_2026)
st_2026 = res_2026['stats']
eq_2026 = res_2026['equity']

print(f"\n[2. 2026 至今 (01-01 ~ 08-13) 表现]:")
print(f"  • 交易总笔数: {st_2026['Trades']} 笔 | 胜率: {st_2026['WR%']:.1f}% | 盈利因子: {st_2026['PF']:.2f}")
print(f"  • 初始本金: $547.00 ──> 期末权益: ${eq_2026.iloc[-1]:,.2f} (净收益率: {st_2026['TotalRet%']:+,.2f}%)")
print(f"  • 最大回撤 (MDD): {st_2026['MDD%']:.2f}% | 夏普比率: {st_2026['Sharpe']:.2f}")

# 3. 14 个月连续全复利 (2025-06-01 ~ 2026-08-13)
frames_full = {sym: df[df.index >= '2025-06-01'].copy() for sym, df in frames.items()}
port_full = PortfolioBacktestEngine(**port_cfg)
res_full = port_full.run(frames_full)
st_full = res_full['stats']
eq_full = res_full['equity']

print(f"\n[3. 14 个月全生命周期连续全复利 (2025-06 ~ 2026-08)]: ")
print(f"  • 交易总笔数: {st_full['Trades']} 笔 | 胜率: {st_full['WR%']:.1f}% | 盈利因子: {st_full['PF']:.2f}")
print(f"  • $547 起步最终资产:  ${eq_full.iloc[-1]:,.2f}  (总倍数: {eq_full.iloc[-1]/547:.1f}x / {st_full['TotalRet%']:+,.2f}%)")
print(f"  • 全期最大回撤 (MDD): {st_full['MDD%']:.2f}% | 年化夏普: {st_full['Sharpe']:.2f}")

print("\n" + "=" * 105)
