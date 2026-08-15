"""
Generate Detailed Trade Statement and Breakdown for User
=========================================================
"""
import sys, os, sqlite3, pandas as pd, numpy as np
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal
from scipy.stats import spearmanr

ALPHA_DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(ALPHA_DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest ORDER BY ts ASC", conn)
conn.close()

live_universe = ['HYPE', 'ZEC', 'ETH']
weights = {'HYPE': 0.40, 'ZEC': 0.30, 'ETH': 0.30}

frames = {}
for sym in live_universe:
    df_sym_ohlcv = ohlcv_raw[ohlcv_raw['symbol'] == sym].copy()
    df_sym_oi = oi_raw[oi_raw['symbol'] == sym].copy()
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

frames_full = {sym: df[df.index >= '2025-06-01'].copy() for sym, df in frames.items()}
port_cfg = dict(
    weights=weights, max_positions=3, initial_capital=547.0,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05
)

port = PortfolioBacktestEngine(**port_cfg)
res = port.run(frames_full)
trades = res['trades']
tdf = pd.DataFrame(trades)

print("=" * 105)
print("  【生产组合 (HYPE + ZEC + ETH) 详细交易数据深度剖析】")
print("=" * 105)

# 1. Monthly Breakdown
print("\n[一、 月度盈亏与胜率明细表 (2025.06 ~ 2026.08)]")
print("-" * 105)
print(f"{'月份':<10} | {'交易笔数':>8} | {'胜率 (WR)':>10} | {'盈利笔数':>8} | {'亏损笔数':>8} | {'月度净盈亏贡献':>15} | {'单笔平均净盈亏':>14}")
print("-" * 105)

tdf['month'] = pd.to_datetime(tdf['exit_idx'].map(lambda idx: frames_full['ETH'].index[idx] if idx < len(frames_full['ETH']) else frames_full['ETH'].index[-1])).dt.strftime('%Y-%m')

monthly = tdf.groupby('month').agg(
    trades=('capital_return', 'count'),
    wins=('capital_return', lambda x: (x > 0).sum()),
    losses=('capital_return', lambda x: (x <= 0).sum()),
    tot_pnl=('capital_return', 'sum'),
    avg_pnl=('capital_return', 'mean')
)
monthly['wr'] = monthly['wins'] / monthly['trades'] * 100

for m, r in monthly.iterrows():
    print(f"{m:<10} | {int(r['trades']):>8} | {r['wr']:>9.1f}% | {int(r['wins']):>8} | {int(r['losses']):>8} | {r['tot_pnl']*100:>+14.2f}% | {r['avg_pnl']*100:>+13.2f}%")

# 2. Exit Reason Breakdown
print("\n" + "=" * 105)
print("[二、 出场类型分布明细表 (利润与止损分别从何而来？)]")
print("-" * 105)
print(f"{'出场类型':<22} | {'笔数':>6} | {'胜/负':>10} | {'胜率':>8} | {'累计总盈亏贡献':>15} | {'单笔均净收益':>14}")
print("-" * 105)
exit_grp = tdf.groupby('exit_type').agg(
    cnt=('net_return', 'count'),
    wins=('net_return', lambda x: (x > 0).sum()),
    losses=('net_return', lambda x: (x <= 0).sum()),
    tot_cap=('capital_return', 'sum'),
    avg_net=('net_return', 'mean')
)
exit_grp['wr'] = exit_grp['wins'] / exit_grp['cnt'] * 100
for et, r in exit_grp.iterrows():
    print(f"{et:<22} | {int(r['cnt']):>6} | {int(r['wins']):>4} / {int(r['losses']):<4} | {r['wr']:>7.1f}% | {r['tot_cap']*100:>+14.2f}% | {r['avg_net']*100:>+13.2f}%")

# 3. Consecutive Sample Trades
print("\n" + "=" * 105)
print("[三、 近期真实成交记录切片 (开仓时间 / 标的 / 方向 / 进出场均价 / 出场类型 / 净收益)]")
print("-" * 105)
print(f"{'#':<3} | {'标的':<5} | {'方向':<5} | {'进场时间':<16} | {'进场价':>9} | {'出场价':>9} | {'持仓':>4} | {'出场类型':<16} | {'单笔净盈亏'}")
print("-" * 105)

for idx, t in enumerate(trades[-15:], len(trades)-14):
    sym = t['symbol']
    d_str = "多" if t['direction'] == 1 else "空"
    en_ts = str(frames_full[sym].index[t['entry_idx']])[:16]
    ex_p = t['exit_price']
    en_p = t['entry_price']
    hold = f"{t['bars_held']*6}h"
    et = t['exit_type']
    ret = t['net_return'] * 100
    res_str = f"💰 {ret:>+6.2f}%" if ret > 0 else f"💸 {ret:>+6.2f}%"
    print(f"{idx:<3} | {sym:<5} | {d_str:<5} | {en_ts:<16} | ${en_p:>8.2f} | ${ex_p:>8.2f} | {hold:>4} | {et:<16} | {res_str}")

print("\n" + "=" * 105)
