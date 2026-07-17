"""
Validate Top Cross-Asset Candidates: Year-by-Year + Cooldown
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

# Load leads
leads = {}
for sym in ['NVDA', 'TSLA', 'MSTR', 'QQQ']:
    df = con.execute(f"SELECT ts, close FROM klines WHERE inst_id='{sym}-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    leads[sym] = df['close'].pct_change()

# XAU
xau = con.execute("SELECT ts, close FROM klines WHERE inst_id='XAU-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
xau['ts'] = pd.to_datetime(xau['ts'])
xau = xau.set_index('ts')
leads['XAU'] = xau['close'].pct_change()

con.close()

# Define factors to validate
factors = [
    ('NVDA_crash_3%_lag4h', 'NVDA', -0.03, 4, 1, 5),   # name, sym, thresh, lag, direction, hold
    ('NVDA_crash_2%_lag4h', 'NVDA', -0.02, 4, 1, 5),
    ('TSLA_crash_3%_lag4h', 'TSLA', -0.03, 4, 1, 5),
    ('MSTR_crash_1.5%_lag4h', 'MSTR', -0.015, 4, 1, 5),
    ('XAU_surge_1%_lag1h', 'XAU', 0.01, 1, -1, 5),      # short
]

engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

print('=' * 75)
print('  Cross-Asset Candidates: Year-by-Year Validation')
print('=' * 75)

for fname, sym, thresh, lag, direction, hold in factors:
    led_ret = leads[sym].shift(lag)
    led_aligned = led_ret.reindex(btc.index, method='ffill')

    sig = pd.Series(0, index=btc.index, dtype=int)
    i = 100
    while i < len(btc) - hold:
        val = led_aligned.iloc[i]
        if not np.isnan(val):
            if (direction == 1 and val < thresh) or (direction == -1 and val > thresh):
                for j in range(hold):
                    if i+j < len(sig): sig.iloc[i+j] = direction
                i += hold
            else:
                i += 1
        else:
            i += 1

    print(f'\n  {fname}:')
    hdr = '  {:<6} {:>8} {:>8} {:>6} {:>6} {:>7}'.format('Year', 'Ret%', 'MDD', 'PF', 'WR', 'Trades')
    print(hdr)
    print('  ' + '-' * 50)

    total_trades = 0
    for year in range(2020, 2027):
        start = f'{year}-01-01'
        end = f'{year+1}-01-01' if year < 2026 else '2027-01-01'
        btc_y = btc[(btc.index >= start) & (btc.index < end)]
        sig_y = sig[(sig.index >= start) & (sig.index < end)]
        if len(btc_y) == 0 or sig_y.sum() == 0:
            print(f'  {year:<6} (no data)')
            continue
        s, _, _ = engine.run(btc_y, sig_y)
        total_trades += s['Trades']
        print('  {:<6} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7}'.format(
            year, s['TotalRet%'], s['MDD%'], s['PF'], s['WR%'], s['Trades']))

    # Full history stats
    s_all, _, _ = engine.run(btc, sig)
    print(f'  {"ALL":<6} {s_all["TotalRet%"]:>+7.1f}% {s_all["MDD%"]:>7.1f}% {s_all["PF"]:>5.2f} {s_all["WR%"]:>5.0f}% {s_all["Trades"]:>7}')

print('=' * 75)
