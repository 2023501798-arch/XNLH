"""
Bull Market Signal Discovery
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import urllib.request
import json
import sqlite3
import duckdb
import pandas as pd
import numpy as np
from scipy import stats

# Load FNG
url = 'https://api.alternative.me/fng/?limit=2000&format=json'
req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
with urllib.request.urlopen(req, timeout=15) as resp:
    data = json.loads(resp.read())
fng = pd.DataFrame(data['data'])
fng['date'] = pd.to_datetime(fng['timestamp'].astype(int), unit='s').dt.normalize()
fng['value'] = fng['value'].astype(int)
fng = fng.set_index('date').sort_index()

# Load funding
conn = sqlite3.connect('D:/XNLH/data/funding_binance.db')
fund = pd.read_sql('SELECT inst_id, ts, rate FROM funding_rate', conn)
conn.close()
fund['ts'] = pd.to_datetime(fund['ts'], format='ISO8601')
fund['date'] = fund['ts'].dt.normalize()

# Load BTC/ETH daily
con = duckdb.connect('D:/XNLH/data/market_data_server.duckdb', read_only=True)
btc = con.execute("""SELECT ts, close, vol FROM klines WHERE bar='1D' AND inst_id='BTC-USDT-SWAP' ORDER BY ts""").fetchdf()
eth = con.execute("""SELECT ts, close, vol FROM klines WHERE bar='1D' AND inst_id='ETH-USDT-SWAP' ORDER BY ts""").fetchdf()
con.close()

for df in [btc, eth]:
    df['ts'] = pd.to_datetime(df['ts']).dt.normalize()
    df.set_index('ts', inplace=True)

# Build features
dates = fng.index.intersection(btc.index)
merged = pd.DataFrame(index=dates)
merged['fng'] = fng.loc[dates, 'value']
merged['btc'] = btc.loc[dates, 'close']
merged['eth'] = eth.loc[dates, 'close']
merged['btc_vol'] = btc.loc[dates, 'vol']
merged['eth_vol'] = eth.loc[dates, 'vol']

# Returns
merged['btc_ret_7d'] = merged['btc'].pct_change(7)
merged['btc_ret_14d'] = merged['btc'].pct_change(14)
merged['eth_ret_7d'] = merged['eth'].pct_change(7)
merged['eth_ret_14d'] = merged['eth'].pct_change(14)

# Volume z-score
merged['btc_vol_z'] = (merged['btc_vol'] - merged['btc_vol'].rolling(30).mean()) / (merged['btc_vol'].rolling(30).std() + 1e-10)
merged['eth_vol_z'] = (merged['eth_vol'] - merged['eth_vol'].rolling(30).mean()) / (merged['eth_vol'].rolling(30).std() + 1e-10)

# FNG momentum
merged['fng_chg_7d'] = merged['fng'].diff(7)
merged['fng_chg_14d'] = merged['fng'].diff(14)

# Correlation
merged['corr_14d'] = merged['btc'].pct_change().rolling(14).corr(merged['eth'].pct_change())

# Funding
btc_fund = fund[fund['inst_id'] == 'BTC-USDT-SWAP'].set_index('date')['rate']
btc_fund = btc_fund[~btc_fund.index.duplicated(keep='last')]
merged['funding'] = btc_fund.reindex(dates, method='ffill')
merged['fund_z'] = (merged['funding'] - merged['funding'].rolling(30).mean()) / (merged['funding'].rolling(30).std() + 1e-10)

# BTC new high
merged['btc_high_20'] = merged['btc'].rolling(20).max()

# ETH/BTC ratio
merged['eth_btc_ratio'] = merged['eth'] / merged['btc']
merged['eth_btc_chg'] = merged['eth_btc_ratio'].pct_change(14)

# Forward returns
for fw in [7, 14, 30]:
    merged[f'fwd_{fw}d'] = merged['btc'].pct_change(fw).shift(-fw)

print(f'Merged: {len(merged)} days')

# Test signals
print('\n=== BULL MARKET SIGNALS ===')

signals = {
    'Multi-mom 7d': (merged['btc_ret_7d'] > 0.05) & (merged['eth_ret_7d'] > 0.05),
    'Multi-mom 14d': (merged['btc_ret_14d'] > 0.10) & (merged['eth_ret_14d'] > 0.10),
    'FNG rising': (merged['fng'] > 50) & (merged['fng_chg_7d'] > 10),
    'FNG strong rise': (merged['fng_chg_14d'] > 20),
    'Vol expand': (merged['btc_vol_z'] > 1) & (merged['eth_vol_z'] > 1),
    'BTC new high': merged['btc'] >= merged['btc_high_20'],
    'Fund positive': (merged['fund_z'] > 0) & (merged['fund_z'] < 2),
    'FNG>50+NewHigh': (merged['fng'] > 50) & (merged['btc'] >= merged['btc_high_20']),
    'FNG+Mom+Vol': (merged['fng_chg_7d'] > 5) & (merged['btc_ret_7d'] > 0.03) & (merged['btc_vol_z'] > 0),
    'ETH outperform': merged['eth_btc_chg'] > 0.05,
    'FNG>50+Mom': (merged['fng'] > 50) & (merged['btc_ret_7d'] > 0.03),
    'FNG>45+Corr<0.5': (merged['fng'] > 45) & (merged['corr_14d'] < 0.5),
    'NewHigh+VolUp': (merged['btc'] >= merged['btc_high_20']) & (merged['btc_vol_z'] > 0.5),
    'Mom+FundPos': (merged['btc_ret_7d'] > 0.05) & (merged['fund_z'] > 0),
}

results = []
for name, cond in signals.items():
    for fw in ['fwd_7d', 'fwd_14d', 'fwd_30d']:
        valid = merged.loc[cond, fw].dropna()
        if len(valid) < 10:
            continue
        m = valid.mean()
        wr = (valid > 0).mean()
        t, p = stats.ttest_1samp(valid, 0)
        sig = '***' if p < 0.001 else '**' if p < 0.01 else '*' if p < 0.05 else ''
        if p < 0.05:
            results.append({'name': name, 'fw': fw, 'ret': m, 'wr': wr, 't': t, 'p': p, 'n': len(valid)})
            print(f'  {name:<25} {fw}: ret={m:+.4f} wr={wr:.0%} t={t:+.2f} p={p:.4f} n={len(valid)} {sig}')

# Sort by t-stat
results.sort(key=lambda x: abs(x['t']), reverse=True)
print('\n=== TOP BULL SIGNALS ===')
print(f'{"Name":<25} {"Fwd":<8} {"Ret":>8} {"WR":>6} {"t":>8} {"p":>8} {"N":>6}')
print('-' * 70)
for r in results[:20]:
    print(f'{r["name"]:<25} {r["fw"]:<8} {r["ret"]:+.4f} {r["wr"]:>5.0%} {r["t"]:>+8.2f} {r["p"]:>8.4f} {r["n"]:>6}')
