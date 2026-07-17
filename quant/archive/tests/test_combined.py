"""
组合因子回测: 4 个 BTC 因子 + SPCX MACD
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb, pandas as pd, numpy as np
from backtest.engine import SLTPEngine
import requests

# BTC 4H
con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
close = btc['close']
vol = btc['vol']
ret = close.pct_change()
con.close()

# FNG
fng_resp = requests.get('https://api.alternative.me/fng/?limit=365', timeout=10)
fng = pd.DataFrame(fng_resp.json()['data'])
fng['fng'] = fng['value'].astype(int)
fng['ts'] = pd.to_datetime(fng['timestamp'].astype(int), unit='s')
fng = fng.set_index('ts')

vol_z = (vol - vol.rolling(100).mean()) / (vol.rolling(100).std() + 1e-10)
ret_12h = close.pct_change(12)
fng_aligned = fng['fng'].reindex(btc.index, method='ffill')

# 生成信号
def make_signal(btc, checks):
    signal = pd.Series(0, index=btc.index, dtype=int)
    for i in range(100, len(btc)):
        for check, hold in checks:
            if check(i):
                for j in range(hold):
                    if i + j < len(signal):
                        signal.iloc[i + j] = 1
                break  # 只取第一个触发的
    return signal

# 因子 1: ret_6h (跌 3% -> 做多 20h)
def check_ret6h(i):
    return ret.iloc[i] < -0.03

# 因子 2: FOMO (涨 1.5% + 放量 -> 做多 24h)
def check_fomo(i):
    return ret.iloc[i] > 0.015 and vol_z.iloc[i] > 1

# 因子 3: FNG (FNG < 20 -> 做多 7d)
def check_fng(i):
    return not np.isnan(fng_aligned.iloc[i]) and fng_aligned.iloc[i] < 20

# 因子 4: Sharp Drop (6h跌3% + 12h没跌5% -> 做多 24h)
def check_sharp(i):
    return ret.iloc[i] < -0.03 and ret_12h.iloc[i] > -0.05

# 单因子信号
ret6h_sig = make_signal(btc, [(check_ret6h, 5)])
fomo_sig = make_signal(btc, [(check_fomo, 6)])
fng_sig = make_signal(btc, [(check_fng, 42)])
sharp_sig = make_signal(btc, [(check_sharp, 6)])

# 组合: 任意因子触发
combined = pd.Series(0, index=btc.index, dtype=int)
for i in range(len(combined)):
    if ret6h_sig.iloc[i] == 1 or fomo_sig.iloc[i] == 1 or fng_sig.iloc[i] == 1 or sharp_sig.iloc[i] == 1:
        combined.iloc[i] = 1

# 2026 数据
btc_2026 = btc[btc.index >= '2026-01-01']
sigs_2026 = {
    'ret_6h': ret6h_sig[ret6h_sig.index >= '2026-01-01'],
    'FOMO': fomo_sig[fomo_sig.index >= '2026-01-01'],
    'FNG<20': fng_sig[fng_sig.index >= '2026-01-01'],
    'Sharp Drop': sharp_sig[sharp_sig.index >= '2026-01-01'],
    'COMBINED': combined[combined.index >= '2026-01-01'],
}

engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=42, leverage=4.0)

print('=' * 65)
print('  Combined Factor Backtest: 2026')
print('  4x leverage, 50% position')
print('=' * 65)
print()

for name, sig in sigs_2026.items():
    stats, trades, equity = engine.run(btc_2026, sig)
    final = equity.iloc[-1] * 470
    print(f'  {name:<15}: Ret={stats["TotalRet%"]:>+7.1f}%  MDD={stats["MDD%"]:>6.1f}%  PF={stats["PF"]:>5.2f}  Trades={stats["Trades"]:>4}  WR={stats["WR%"]:>5.0f}%  -> ${final:.0f}')

# 组合月度
stats_c, trades_c, equity_c = engine.run(btc_2026, sigs_2026['COMBINED'])
print()
print('  Monthly returns (COMBINED):')
eq = equity_c.copy()
eq.index = pd.to_datetime(eq.index)
monthly = eq.resample('ME').last()
prev = 1.0
for ts, val in monthly.items():
    ret_pct = (val / prev - 1) * 100
    print(f'    {ts.strftime("%Y-%m")}: {ret_pct:+.1f}%')
    prev = val

print()
print('=' * 65)
