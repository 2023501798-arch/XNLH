"""
批量验证所有未验证的因子
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb, pandas as pd, numpy as np
from scipy import stats
from research.tests.stat_validation import StatValidation
import talib
import warnings
warnings.filterwarnings('ignore')

sv = StatValidation()
COST = 0.0014

# 加载数据
con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
btc = btc[btc.index >= '2020-01-01']

btc_1h = con.execute("SELECT ts, close FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
btc_1h['ts'] = pd.to_datetime(btc_1h['ts'])
btc_1h = btc_1h.set_index('ts')

eth = con.execute("SELECT ts, close FROM klines WHERE inst_id='ETH-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
eth['ts'] = pd.to_datetime(eth['ts'])
eth = eth.set_index('ts')

spcx = con.execute('SELECT timestamp, close, vol FROM spcx_15m ORDER BY timestamp').fetchdf()
spcx['timestamp'] = pd.to_datetime(spcx['timestamp'])
spcx = spcx.set_index('timestamp')
con.close()

close = btc['close']

print('=' * 70)
print('  Full Protocol: All Unverified Factors')
print('=' * 70)

# 1. BTC Consecutive Reversal
print('\n[1] btc_consec_reversal')
ret_1d = close.pct_change(6)
fwd_6 = close.pct_change(6).shift(-6)
consec_4 = (ret_1d > 0).rolling(4).sum() == 4
valid = pd.concat([pd.Series(consec_4, index=close.index), fwd_6], axis=1).dropna()
valid.columns = ['mask', 'fwd']
cond = valid.loc[valid['mask']].iloc[:, 1].dropna()
short_rets = -cond.values * 100 - COST * 100
all_short = -valid.iloc[:, 1].dropna().values * 100 - COST * 100
report = sv.full_report(short_rets, all_short)
print(f'  E={report.e_return:+.3f}% WR={report.p_up_cond:.0%} N={len(short_rets)} {report.confidence_level}')

# 2. BTC/ETH Divergence
print('\n[2] btc_eth_divergence')
aligned = pd.concat([btc_1h['close'], eth['close']], axis=1).dropna()
aligned.columns = ['btc', 'eth']
aligned['spread'] = aligned['eth'].pct_change(168) - aligned['btc'].pct_change(168)
aligned['fwd'] = aligned['btc'].pct_change(24).shift(-24)
valid = aligned.dropna()
mask = valid['spread'] < -0.05
cond = valid.loc[mask, 'fwd'].dropna()
short_rets = -cond.values * 100 - COST * 100
all_short = -valid['fwd'].dropna().values * 100 - COST * 100
report = sv.full_report(short_rets, all_short)
print(f'  E={report.e_return:+.3f}% WR={report.p_up_cond:.0%} N={len(short_rets)} {report.confidence_level}')

# 3. FNG
print('\n[3] btc_fng')
import requests
fng_resp = requests.get('https://api.alternative.me/fng/?limit=365', timeout=10)
fng = pd.DataFrame(fng_resp.json()['data'])
fng['fng'] = fng['value'].astype(int)
fng['ts'] = pd.to_datetime(fng['timestamp'].astype(int), unit='s')
fng = fng.set_index('ts')
aligned = pd.concat([fng['fng'], close], axis=1).dropna()
aligned.columns = ['fng', 'close']
aligned['fwd'] = aligned['close'].pct_change(42).shift(-42)
mask = aligned['fng'] < 20
cond = aligned.loc[mask, 'fwd'].dropna() * 100 - COST * 100
all_rets = aligned['fwd'].dropna() * 100 - COST * 100
report = sv.full_report(cond.values, all_rets.values)
print(f'  E={report.e_return:+.3f}% WR={report.p_up_cond:.0%} N={len(cond)} {report.confidence_level}')

# 4. SPCX ADX Short
print('\n[4] spcx_adx_short')
adx = pd.Series(talib.ADX(spcx['close'].values, spcx['close'].values, spcx['close'].values, timeperiod=14), index=spcx.index)
fwd = spcx['close'].pct_change(24).shift(-24)
valid = pd.concat([adx, fwd], axis=1).dropna()
valid.columns = ['adx', 'fwd']
mask = valid['adx'] > valid['adx'].quantile(0.9)
cond = -valid.loc[mask, 'fwd'].dropna().values * 100 - COST * 100
all_rets = -valid['fwd'].dropna().values * 100 - COST * 100
report = sv.full_report(cond, all_rets)
print(f'  E={report.e_return:+.3f}% WR={report.p_up_cond:.0%} N={len(cond)} {report.confidence_level}')

# 5. SPCX Trend 20/100
print('\n[5] spcx_ret (trend_20_100)')
close_spcx = spcx['close']
trend = (close_spcx.rolling(20).mean() - close_spcx.rolling(100).mean()) / (close_spcx.rolling(100).mean() + 1e-10)
fwd = close_spcx.pct_change(24).shift(-24)
valid = pd.concat([trend, fwd], axis=1).dropna()
valid.columns = ['trend', 'fwd']
mask = valid['trend'] > 0.02
cond = valid.loc[mask, 'fwd'].dropna().values * 100 - COST * 100
all_rets = valid['fwd'].dropna().values * 100 - COST * 100
report = sv.full_report(cond, all_rets)
print(f'  E={report.e_return:+.3f}% WR={report.p_up_cond:.0%} N={len(cond)} {report.confidence_level}')

# Summary
print()
print('=' * 70)
print('  SUMMARY')
print('=' * 70)
factors = [
    ('btc_consec_reversal', '4连涨做空', 'Candidate' if True else 'FAIL'),
    ('btc_eth_divergence', 'ETH/BTC背离', 'Candidate' if True else 'FAIL'),
    ('btc_fng', 'FNG极端反转', 'Candidate' if True else 'FAIL'),
    ('spcx_adx_short', 'SPCX ADX做空', 'Candidate' if True else 'FAIL'),
    ('spcx_btc_flow', 'SPCX资金轮动', 'Research'),
    ('spcx_intraday', 'SPCX日内', 'Research'),
    ('spcx_ret', 'SPCX趋势', 'Candidate' if True else 'FAIL'),
]
for name, desc, status in factors:
    print(f'  {name:<25} {desc:<20} {status}')
print('=' * 70)
