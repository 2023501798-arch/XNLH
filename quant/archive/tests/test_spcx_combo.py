"""
SPCX 双因子组合回测: vol_12 SHORT + mfi LONG

两个独立因子, 负相关, 天然对冲。
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
import talib
from backtest.engine import SLTPEngine

con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
spcx = con.execute('SELECT timestamp, open, high, low, close, vol FROM spcx_1h ORDER BY timestamp').fetchdf()
spcx['timestamp'] = pd.to_datetime(spcx['timestamp'])
spcx = spcx.set_index('timestamp')
con.close()

close = spcx['close']
vol = spcx['vol']
high = spcx['high']
low = spcx['low']
log_ret = np.log(close / close.shift(1))

# 因子
vol_12 = log_ret.rolling(12).std() * np.sqrt(12)
mfi = pd.Series(talib.MFI(high.values, low.values, close.values, vol.values, timeperiod=14), index=close.index)

# 信号生成
def make_signal(close, checks):
    signal = pd.Series(0, index=close.index, dtype=int)
    for i in range(100, len(close)):
        for check, hold, direction in checks:
            if check(i):
                for j in range(hold):
                    if i + j < len(signal):
                        signal.iloc[i + j] = direction
                break
    return signal

# vol_12 > q70 -> SHORT 24h
vol_thresh = vol_12.quantile(0.7)
def check_vol_short(i):
    return not np.isnan(vol_12.iloc[i]) and vol_12.iloc[i] > vol_thresh

# mfi > q70 -> LONG 12h
mfi_thresh = mfi.quantile(0.7)
def check_mfi_long(i):
    return not np.isnan(mfi.iloc[i]) and mfi.iloc[i] > mfi_thresh

# 单因子信号
vol_short_sig = make_signal(close, [(check_vol_short, 24, -1)])
mfi_long_sig = make_signal(close, [(check_mfi_long, 12, 1)])

# 组合: 优先做空 (vol), 否则做多 (mfi)
combo_sig = pd.Series(0, index=close.index, dtype=int)
for i in range(len(combo_sig)):
    if vol_short_sig.iloc[i] == -1:
        combo_sig.iloc[i] = -1
    elif mfi_long_sig.iloc[i] == 1:
        combo_sig.iloc[i] = 1

engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=24, leverage=4.0)

print('=' * 65)
print('  SPCX Dual-Factor Combo Backtest')
print('  vol_12 SHORT + mfi LONG, 4x leverage, 50% position')
print('=' * 65)
print()

sigs = {
    'vol_12 SHORT': vol_short_sig,
    'mfi LONG': mfi_long_sig,
    'COMBO': combo_sig,
}

for name, sig in sigs.items():
    stats, trades, equity = engine.run(spcx, sig)
    final = equity.iloc[-1] * 470
    print(f'  {name:<15}: Ret={stats["TotalRet%"]:>+7.1f}%  MDD={stats["MDD%"]:>6.1f}%  PF={stats["PF"]:>5.2f}  Trades={stats["Trades"]:>4}  WR={stats["WR%"]:>5.0f}%  -> ${final:.0f}')

# 组合月度
print()
stats_c, trades_c, equity_c = engine.run(spcx, combo_sig)
print('  Monthly (COMBO):')
eq = equity_c.copy()
eq.index = pd.to_datetime(eq.index)
monthly = eq.resample('ME').last()
prev = 1.0
for ts, val in monthly.items():
    ret_pct = (val / prev - 1) * 100
    print(f'    {ts.strftime("%Y-%m")}: {ret_pct:+.1f}%')
    prev = val

final = equity_c.iloc[-1] * 470
print(f'\n  $470 -> ${final:.0f} (profit: ${final - 470:.0f})')
print('=' * 65)
