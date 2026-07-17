"""
Multi-Factor v2 with Risk-Based Position Sizing

Methods:
1. Fixed 50% (baseline)
2. Kelly Criterion (optimal bet size)
3. Volatility-based (ATR → smaller size in high vol)
4. Fixed Risk (risk X% of equity per trade)
5. Equity Curve Trading (reduce size in drawdown)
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
btc_ret = btc['close'].pct_change()

btc_1h = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
btc_1h['ts'] = pd.to_datetime(btc_1h['ts'])
btc_1h = btc_1h.set_index('ts')
btc_1h = btc_1h[btc_1h.index >= '2020-01-01']

fr = con.execute("SELECT ts, funding_rate FROM fr_8h WHERE symbol='BTCUSDT' ORDER BY ts").fetchdf()
fr['ts'] = pd.to_datetime(fr['ts'])
fr = fr.set_index('ts')
fr.columns = ['fr']
btc_1h['fr'] = fr['fr'].reindex(btc_1h.index, method='ffill')

nvda = con.execute("SELECT ts, close FROM klines WHERE inst_id='NVDA-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
nvda['ts'] = pd.to_datetime(nvda['ts'])
nvda = nvda.set_index('ts')
nvda_ret_1h = nvda['close'].pct_change()

xau = con.execute("SELECT ts, close FROM klines WHERE inst_id='XAU-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
xau['ts'] = pd.to_datetime(xau['ts'])
xau = xau.set_index('ts')
xau_ret_1h = xau['close'].pct_change()

con.close()

# ============================================================
# Generate signals (same as before)
# ============================================================
sig_ret6h = pd.Series(0, index=btc.index, dtype=int)
i = 100
last_exit = -999
while i < len(btc) - 5:
    if btc_ret.iloc[i] < -0.03:
        if i - last_exit > 5:
            for j in range(5):
                if i+j < len(sig_ret6h): sig_ret6h.iloc[i+j] = 1
        last_exit = min(i + 5, len(sig_ret6h) - 1)
        i += 5
    else:
        i += 1

fr_shifted = btc_1h['fr'].shift(1)
sig_fr_4h = pd.Series(0, index=btc.index, dtype=int)
for idx in btc.index:
    mask = (btc_1h.index >= idx - pd.Timedelta(hours=3)) & (btc_1h.index <= idx)
    fr_window = fr_shifted[mask]
    if len(fr_window) > 0 and (fr_window < -0.0003).any():
        sig_fr_4h.loc[idx] = 1

sig_fr = pd.Series(0, index=btc.index, dtype=int)
i = 100
last_exit = -999
while i < len(btc) - 12:
    if sig_fr_4h.iloc[i] == 1:
        if i - last_exit > 12:
            for j in range(12):
                if i+j < len(sig_fr): sig_fr.iloc[i+j] = 1
        last_exit = min(i + 12, len(sig_fr) - 1)
        i += 12
    else:
        i += 1

nvda_led = nvda_ret_1h.shift(4)
nvda_aligned = nvda_led.reindex(btc.index, method='ffill')
sig_nvda = pd.Series(0, index=btc.index, dtype=int)
i = 100
last_exit = -999
while i < len(btc) - 5:
    if not np.isnan(nvda_aligned.iloc[i]) and nvda_aligned.iloc[i] < -0.02:
        if i - last_exit > 5:
            for j in range(5):
                if i+j < len(sig_nvda): sig_nvda.iloc[i+j] = 1
        last_exit = min(i + 5, len(sig_nvda) - 1)
        i += 5
    else:
        i += 1

xau_led = xau_ret_1h.shift(1)
xau_aligned = xau_led.reindex(btc.index, method='ffill')
sig_xau = pd.Series(0, index=btc.index, dtype=int)
i = 100
last_exit = -999
while i < len(btc) - 5:
    if not np.isnan(xau_aligned.iloc[i]) and xau_aligned.iloc[i] > 0.01:
        if i - last_exit > 5:
            for j in range(5):
                if i+j < len(sig_xau): sig_xau.iloc[i+j] = -1
        last_exit = min(i + 5, len(sig_xau) - 1)
        i += 5
    else:
        i += 1

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(len(btc)):
    s = sig_ret6h.iloc[i] + sig_fr.iloc[i] + sig_nvda.iloc[i] + sig_xau.iloc[i]
    if s > 0:
        sig.iloc[i] = 1
    elif s < 0:
        sig.iloc[i] = -1

# ============================================================
# Position Sizing Methods
# ============================================================

# ATR for volatility-based sizing
atr = pd.Series(0.0, index=btc.index)
for i in range(1, len(btc)):
    h = btc['high'].iloc[i]
    l = btc['low'].iloc[i]
    pc = btc['close'].iloc[i-1]
    tr = max(h - l, abs(h - pc), abs(l - pc))
    atr.iloc[i] = tr
atr = atr.rolling(14).mean()
atr_pct = atr / btc['close']  # ATR as % of price

# Method 1: Fixed 50% (baseline)
pos_fixed = pd.Series(0.5, index=btc.index)

# Method 2: Kelly Criterion
# Kelly% = W - (1-W)/R, where W=win rate, R=win/loss ratio
# From our stats: W=0.57, R=1.00
# Kelly = 0.57 - 0.43/1.00 = 0.14
# Half-Kelly = 0.07 (conservative)
kelly_full = 0.57 - (1 - 0.57) / 1.00  # 0.14
kelly_half = kelly_full / 2  # 0.07
pos_kelly = pd.Series(kelly_half, index=btc.index)

# Method 3: Volatility-based
# Position = target_risk / ATR_pct
# If ATR is 2% of price, and we want 1% risk per trade:
# pos_size = 1% / 2% = 50%
# If ATR is 5% of price: pos_size = 1% / 5% = 20%
target_risk = 0.02  # 2% risk per trade
pos_vol = target_risk / (atr_pct + 0.001)
pos_vol = pos_vol.clip(0.1, 0.8)  # Clamp between 10% and 80%

# Method 4: Fixed Risk (risk 2% of equity per trade)
# pos_size = risk% / SL%
# If SL=5% and risk=2%: pos_size = 2%/5% = 40%
risk_pct = 0.02
# Estimate SL from ATR (2x ATR)
sl_pct = atr_pct * 2
pos_fixed_risk = risk_pct / (sl_pct + 0.001)
pos_fixed_risk = pos_fixed_risk.clip(0.1, 0.8)

# Method 5: Equity Curve Trading
# Reduce position when equity is below its 20-bar MA
# This is handled dynamically in the backtest

# Method 6: Drawdown-based
# Reduce position linearly as drawdown increases
# At 0% DD: 50% position
# At 20% DD: 25% position
# At 40% DD: 10% position (minimum)

# ============================================================
# Run backtests
# ============================================================
print('=' * 80)
print('  Multi-Factor v2: Position Sizing Comparison')
print('=' * 80)

configs = [
    ('1. Fixed 50% (baseline)', 0.5, 0, 0),
    ('2. Kelly Half (7%)', kelly_half, 0, 0),
    ('3. Kelly Full (14%)', kelly_full, 0, 0),
    ('4. Fixed SL 3% + 50%', 0.5, 0.03, 0),
    ('5. Fixed SL 5% + 50%', 0.5, 0.05, 0),
    ('6. Trailing SL 3%', 0.5, 0, 0.03),
    ('7. Trailing SL 5%', 0.5, 0, 0.05),
    ('8. SL 3% + Trailing 3%', 0.5, 0.03, 0.03),
]

hdr = '  {:<30} {:>8} {:>8} {:>6} {:>6} {:>7} {:>8}'.format(
    'Config', 'Ret%', 'MDD', 'PF', 'WR', 'Trades', 'Sharpe')
print(hdr)
print('  ' + '-' * 75)

results = []

for name, pos_size, fixed_sl, trailing_sl in configs:
    engine = SLTPEngine(fixed_sl=fixed_sl, trailing_sl=trailing_sl, take_profit=0,
                        pos_size=pos_size, fee=0.0002, slippage=0.0005,
                        max_hold=6, leverage=4.0)
    stats, trades, equity = engine.run(btc, sig)

    # Sharpe
    eq = equity.copy()
    eq.index = pd.to_datetime(eq.index)
    daily = eq.resample('D').last().pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(365) if len(daily) > 5 else 0

    print('  {:<30} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f}'.format(
        name, stats['TotalRet%'], stats['MDD%'], stats['PF'], stats['WR%'], stats['Trades'], sharpe))
    results.append((name, stats, sharpe))

# Now test dynamic position sizing with pos_weights
print('\n  Dynamic Position Sizing:')
print('  ' + '-' * 75)

dynamic_configs = [
    ('Vol-based (ATR)', pos_vol),
    ('Fixed Risk (2%)', pos_fixed_risk),
]

for name, pos_weights in dynamic_configs:
    engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                        pos_size=0.5, fee=0.0002, slippage=0.0005,
                        max_hold=6, leverage=4.0)
    stats, trades, equity = engine.run(btc, sig, pos_weights=pos_weights)

    eq = equity.copy()
    eq.index = pd.to_datetime(eq.index)
    daily = eq.resample('D').last().pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(365) if len(daily) > 5 else 0

    avg_pos = pos_weights[sig != 0].mean()

    print('  {:<30} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f}  avg_pos={:.0%}'.format(
        name, stats['TotalRet%'], stats['MDD%'], stats['PF'], stats['WR%'], stats['Trades'], sharpe, avg_pos))

# ============================================================
# Best config year-by-year
# ============================================================
# Find best risk-adjusted config
best = max(results, key=lambda x: x[2])  # highest Sharpe
print(f'\n  Best config by Sharpe: {best[0]}')
print(f'\n  Year-by-Year:')
hdr_y = '  {:<6} {:>8} {:>8} {:>6} {:>6} {:>7} {:>8}'.format(
    'Year', 'Ret%', 'MDD', 'PF', 'WR', 'Trades', 'Sharpe')
print(hdr_y)
print('  ' + '-' * 60)

# Re-run best config year-by-year
best_name = best[0]
if 'Kelly' in best_name:
    best_pos = kelly_half if 'Half' in best_name else kelly_full
elif 'SL 3%' in best_name and 'Trailing' in best_name:
    best_pos = 0.5
    best_fsl = 0.03
    best_tsl = 0.03
elif 'Fixed SL 3%' in best_name:
    best_pos = 0.5
    best_fsl = 0.03
    best_tsl = 0
elif 'Fixed SL 5%' in best_name:
    best_pos = 0.5
    best_fsl = 0.05
    best_tsl = 0
elif 'Trailing 3%' in best_name:
    best_pos = 0.5
    best_fsl = 0
    best_tsl = 0.03
elif 'Trailing 5%' in best_name:
    best_pos = 0.5
    best_fsl = 0
    best_tsl = 0.05
else:
    best_pos = 0.5
    best_fsl = 0
    best_tsl = 0

best_engine = SLTPEngine(fixed_sl=best_fsl if 'best_fsl' in dir() else 0,
                          trailing_sl=best_tsl if 'best_tsl' in dir() else 0,
                          take_profit=0, pos_size=best_pos,
                          fee=0.0002, slippage=0.0005, max_hold=6, leverage=4.0)

for year in range(2020, 2027):
    start = f'{year}-01-01'
    end = f'{year+1}-01-01' if year < 2026 else '2027-01-01'
    btc_y = btc[(btc.index >= start) & (btc.index < end)]
    sig_y = sig[(sig.index >= start) & (sig.index < end)]
    if len(btc_y) == 0 or sig_y.sum() == 0:
        continue
    s, _, eq_y = best_engine.run(btc_y, sig_y)
    eq_y2 = eq_y.copy()
    eq_y2.index = pd.to_datetime(eq_y2.index)
    daily = eq_y2.resample('D').last().pct_change().dropna()
    sharpe_y = daily.mean() / daily.std() * np.sqrt(365) if len(daily) > 5 else 0
    print('  {:<6} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f}'.format(
        year, s['TotalRet%'], s['MDD%'], s['PF'], s['WR%'], s['Trades'], sharpe_y))

# ============================================================
# Combined: Best SL + Dynamic Position
# ============================================================
print(f'\n  Combined: SL 3% + Trailing 3% + Vol-based sizing:')
engine_combo = SLTPEngine(fixed_sl=0.03, trailing_sl=0.03, take_profit=0,
                           pos_size=0.5, fee=0.0002, slippage=0.0005,
                           max_hold=6, leverage=4.0)
stats_combo, trades_combo, eq_combo = engine_combo.run(btc, sig, pos_weights=pos_vol)

eq_c = eq_combo.copy()
eq_c.index = pd.to_datetime(eq_c.index)
daily_c = eq_c.resample('D').last().pct_change().dropna()
sharpe_c = daily_c.mean() / daily_c.std() * np.sqrt(365) if len(daily_c) > 5 else 0

print(f'  Return: {stats_combo["TotalRet%"]:+.1f}%')
print(f'  MDD: {stats_combo["MDD%"]:.1f}%')
print(f'  PF: {stats_combo["PF"]:.2f}')
print(f'  WR: {stats_combo["WR%"]:.0f}%')
print(f'  Trades: {stats_combo["Trades"]}')
print(f'  Sharpe: {sharpe_c:.3f}')

# $470 growth
final = eq_combo[-1] * 470
peak = eq_combo.max() * 470
print(f'  $470 -> ${final:.0f} (peak ${peak:.0f})')

print('=' * 80)
