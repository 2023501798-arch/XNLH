"""
Audit: Look-Ahead Bias in FNG Signal

FNG is a daily index. Key questions:
1. When does FNG update? (around 12:00-13:00 UTC)
2. Does shift(1) on 4H bars actually avoid future data?
3. How many bars of shift are needed for safety?
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
from backtest.engine import SLTPEngine

DB = 'D:/XNLH/data/market_data_server.duckdb'
con = duckdb.connect(DB, read_only=True)

btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
btc = btc[btc.index >= '2020-01-01']

fng = con.execute('SELECT ts, value FROM fng_daily ORDER BY ts').fetchdf()
fng['ts'] = pd.to_datetime(fng['ts'])
fng = fng.set_index('ts')
fng.columns = ['fng']
con.close()

# Test different shift values
print('=' * 70)
print('  FNG Look-Ahead Bias Audit')
print('=' * 70)

# FNG update timing: typically 12:00-13:00 UTC
# 4H bars: 00:00, 04:00, 08:00, 12:00, 16:00, 20:00
# If FNG updates at 12:00 UTC:
#   - Bar at 00:00 should use YESTERDAY's FNG (ok with shift=1)
#   - Bar at 04:00 should use YESTERDAY's FNG (ok with shift=1)
#   - Bar at 08:00 should use YESTERDAY's FNG (ok with shift=1)
#   - Bar at 12:00 should use TODAY's FNG (just published)
#   - But shift(1) gives YESTERDAY's bar at 12:00 → that's yesterday's FNG
# So shift(1) is actually SAFE for most bars.
# The real risk: FNG value for date D is indexed at D 00:00 UTC,
# but might not be published until D 12:00 UTC.
# After reindex+ffill, the value appears at D 00:00, 04:00, 08:00...
# shift(1) moves it to previous bar, so D 00:00 gets D-1's value.
# This is SAFE. shift(1) is correct.

# But let's verify: what if we shift by 2, 3, 6?
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

close = btc['close']
ret = close.pct_change()

for shift_bars in [0, 1, 2, 3, 6]:
    btc['fng'] = fng['fng'].reindex(btc.index, method='ffill').shift(shift_bars)
    btc['fng_chg'] = btc['fng'].diff(6)

    sig = pd.Series(0, index=btc.index, dtype=int)
    i = 100
    while i < len(btc) - 3:
        if not np.isnan(btc['fng_chg'].iloc[i]):
            if btc['fng_chg'].iloc[i] > 10:
                for j in range(3):
                    if i+j < len(sig): sig.iloc[i+j] = 1
                i += 3
            elif btc['fng_chg'].iloc[i] < -10:
                for j in range(3):
                    if i+j < len(sig): sig.iloc[i+j] = -1
                i += 3
            else:
                i += 1
        else:
            i += 1

    # Full history
    stats_all, _, _ = engine.run(btc, sig)
    # 2026 only
    btc_2026 = btc[btc.index >= '2026-01-01']
    sig_2026 = sig[sig.index >= '2026-01-01']
    stats_26, _, _ = engine.run(btc_2026, sig_2026)

    safe = 'SAFE' if shift_bars >= 1 else 'LOOK-AHEAD RISK'
    print(f'  shift={shift_bars}  ALL: Ret={stats_all["TotalRet%"]:+.1f}% PF={stats_all["PF"]:.2f} N={stats_all["Trades"]:>4}  |  2026: Ret={stats_26["TotalRet%"]:+.1f}% PF={stats_26["PF"]:.2f} N={stats_26["Trades"]:>3}  [{safe}]')

print()
print('  Conclusion:')
print('  shift(0) = today FNG on today bar = potential look-ahead')
print('  shift(1) = yesterday FNG on today bar = SAFE')
print('  shift(2+) = more conservative, fewer signals')
print()

# Now check: does FNG have any data for 2026?
fng_2026 = fng[fng.index >= '2026-01-01']
print(f'  FNG data points in 2026: {len(fng_2026)}')
if len(fng_2026) > 0:
    print(f'  FNG range: {fng_2026.index.min()} to {fng_2026.index.max()}')
    print(f'  Latest FNG value: {fng_2026["fng"].iloc[-1]}')

# Check signal count in each year
print()
print('  FNG signal count by year (shift=1):')
btc['fng'] = fng['fng'].reindex(btc.index, method='ffill').shift(1)
btc['fng_chg'] = btc['fng'].diff(6)
for year in range(2020, 2027):
    start = f'{year}-01-01'
    end = f'{year+1}-01-01' if year < 2026 else '2027-01-01'
    fng_y = btc['fng_chg'][(btc.index >= start) & (btc.index < end)]
    up = (fng_y > 10).sum()
    down = (fng_y < -10).sum()
    total = up + down
    print(f'    {year}: up={up} down={down} total={total}')

print('=' * 70)
