"""
多因子组合策略 v1

组合已验证的独立因子:
  1. BTC ret_6h (反转, 做多)
  2. SPCX Short + SL (波动率, 做空)
  3. FNG Momentum (情绪, 双向)

目标: 降低风险, 提高夏普

用法:
    python research/prototype/multi_factor_v1.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
import talib
from backtest.engine import SLTPEngine

# ============================================================
# BTC 4H (主力)
# ============================================================
con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
btc = btc[btc.index >= '2020-01-01']

# FNG
import requests
fng_resp = requests.get('https://api.alternative.me/fng/?limit=365', timeout=10)
fng = pd.DataFrame(fng_resp.json()['data'])
fng['fng'] = fng['value'].astype(int)
fng['ts'] = pd.to_datetime(fng['timestamp'].astype(int), unit='s')
fng = fng.set_index('ts')
btc['fng'] = fng['fng'].reindex(btc.index, method='ffill')
btc['fng_chg'] = btc['fng'].diff(6)  # 24h change (6 bars of 4H)

close = btc['close']
vol = btc['vol']
ret = close.pct_change()
vol_z = (vol - vol.rolling(100).mean()) / (vol.rolling(100).std() + 1e-10)

con.close()

# ============================================================
# 因子信号
# ============================================================

# 因子 1: ret_6h (反转) — 跌 3% 做多 5 bars
def check_ret6h(i):
    return ret.iloc[i] < -0.03

# 因子 2: FNG Momentum — FNG 变化 >10 做多, <-10 做空
def check_fng_up(i):
    return not np.isnan(btc['fng_chg'].iloc[i]) and btc['fng_chg'].iloc[i] > 10

def check_fng_down(i):
    return not np.isnan(btc['fng_chg'].iloc[i]) and btc['fng_chg'].iloc[i] < -10

# 组合信号
signal = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 6:
    if check_ret6h(i):
        # 因子1: 做多 5 bars
        for j in range(5):
            if i + j < len(signal): signal.iloc[i + j] = 1
        i += 5
    elif check_fng_up(i):
        # 因子3a: FNG 上升, 做多 3 bars
        for j in range(3):
            if i + j < len(signal): signal.iloc[i + j] = 1
        i += 3
    elif check_fng_down(i):
        # 因子3b: FNG 下降, 做空 3 bars
        for j in range(3):
            if i + j < len(signal): signal.iloc[i + j] = -1
        i += 3
    else:
        i += 1

# ============================================================
# 回测
# ============================================================
engine_4x = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                       pos_size=0.5, fee=0.0002, slippage=0.0005,
                       max_hold=6, leverage=4.0)

engine_2x = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                       pos_size=0.3, fee=0.0002, slippage=0.0005,
                       max_hold=6, leverage=2.0)

print('=' * 65)
print('  Multi-Factor Strategy v1')
print('  BTC ret_6h (long) + FNG Momentum (both)')
print('=' * 65)

# 2026
btc_2026 = btc[btc.index >= '2026-01-01']
sig_2026 = signal[signal.index >= '2026-01-01']

for name, engine in [('4x leverage', engine_4x), ('2x leverage', engine_2x)]:
    stats, trades, equity = engine.run(btc_2026, sig_2026)
    final = equity.iloc[-1] * 470
    print(f'\n  {name}:')
    print(f'    Ret={stats["TotalRet%"]:+.1f}%  MDD={stats["MDD%"]:.1f}%  Sharpe={stats["Sharpe"]:.3f}')
    print(f'    PF={stats["PF"]:.2f}  Trades={stats["Trades"]}  WR={stats["WR%"]:.0f}%')
    print(f'    $470 -> \${final:.0f} (profit: \${final - 470:.0f})')

# 月度 (4x)
stats_4x, _, eq_4x = engine_4x.run(btc_2026, sig_2026)
print(f'\n  Monthly (4x):')
eq = eq_4x.copy()
eq.index = pd.to_datetime(eq.index)
monthly = eq.resample('ME').last()
prev = 1.0
for ts, val in monthly.items():
    ret_pct = (val / prev - 1) * 100
    print(f'    {ts.strftime("%Y-%m")}: {ret_pct:+.1f}%')
    prev = val

print('=' * 65)
