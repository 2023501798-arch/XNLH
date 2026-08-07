"""Factor Validation Report - IC, Yearly Stability, Quintile Returns"""
import sqlite3, pandas as pd, numpy as np, os
from scipy import stats

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # D:/XNLH

def validate_factor(factor_vals, fwd_ret, name, min_obs=200):
    """Validate a factor: IC, yearly IC, quintile returns"""
    df = pd.DataFrame({'factor': factor_vals, 'fwd_ret': fwd_ret}).dropna()
    if len(df) < min_obs:
        return None

    ic, p = stats.spearmanr(df['factor'], df['fwd_ret'])

    yearly = []
    for yr in sorted(df.index.year.unique()):
        yy = df[df.index.year == yr]
        if len(yy) > 100:
            yc, yp = stats.spearmanr(yy['factor'], yy['fwd_ret'])
            yearly.append((yr, yc, len(yy), yp < 0.05))

    try:
        df['q'] = pd.qcut(df['factor'], 5, labels=False, duplicates='drop')
        q_ret = df.groupby('q')['fwd_ret'].mean()
        spread = q_ret.iloc[-1] - q_ret.iloc[0] if len(q_ret) >= 2 else 0
    except:
        spread = 0

    rolling_ic = []
    for yr in sorted(df.index.year.unique()):
        yy = df[df.index.year == yr]
        for m in range(1, 13, 6):
            ym = yy[(yy.index.month >= m) & (yy.index.month < m+6)]
            if len(ym) > 50:
                ric, _ = stats.spearmanr(ym['factor'], ym['fwd_ret'])
                rolling_ic.append(ric)

    ic_std = np.std(rolling_ic) if rolling_ic else 999
    sign_changes = sum(1 for i in range(1, len(rolling_ic)) if rolling_ic[i] * rolling_ic[i-1] < 0)
    stability = 1 - sign_changes / max(len(rolling_ic)-1, 1)

    return {
        'name': name, 'obs': len(df), 'ic': ic, 'p': p,
        'yearly': yearly, 'spread': spread, 'stability': stability, 'ic_std': ic_std
    }

# ============================================
# LOAD DATA
# ============================================

# 1. OHLCV price data
db_ohlcv = sqlite3.connect('data/clean_data.db')
price_data = {}
for sym in ['BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'ZEC-USDT-SWAP', 'HYPE-USDT-SWAP']:
    df = pd.read_sql(f'SELECT ts, close FROM ohlc_1h WHERE symbol="{sym}" ORDER BY ts', db_ohlcv)
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    price_data[sym.replace('-USDT-SWAP','')] = df['close']
db_ohlcv.close()

# 2. OI data (BTC/ETH - 4.5 years)
db_oi = sqlite3.connect('data/binance_metrics.db')
oi_data = {}
for sym in ['BTCUSDT', 'ETHUSDT']:
    df = pd.read_sql(f'''
        SELECT ts, open_interest, oi_value, taker_ls_ratio
        FROM metrics_5m WHERE symbol="{sym}" ORDER BY ts
    ''', db_oi)
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    key = sym.replace('USDT','')
    oi_data[key] = df.resample('1h').last().dropna(subset=['open_interest'])
db_oi.close()

# 3. Funding data
db_fund = sqlite3.connect('data/funding_binance.db')
fund_data = {}
for sym in ['BTC', 'ETH', 'SOL']:
    df = pd.read_sql(f'SELECT ts, funding_rate FROM funding_rate WHERE symbol="{sym}" ORDER BY ts', db_fund)
    if len(df) > 0:
        df['ts'] = pd.to_datetime(df['ts'])
        df = df.set_index('ts')
        fund_data[sym] = df['funding_rate']
db_fund.close()

# 4. FNG
db_fng = sqlite3.connect('data/fng.db')
fng_df = pd.read_sql('SELECT ts, value FROM fng ORDER BY ts', db_fng)
db_fng.close()
fng_df['ts'] = pd.to_datetime(fng_df['ts'])
fng = fng_df.set_index('ts')['value']

# ============================================
# REPORT
# ============================================
print('='*70)
print('FACTOR VALIDATION REPORT')
print('='*70)

# ---- SECTION 1: OI Factors ----
print('\n## OI-Based Factors (Binance Metrics, hourly)')
print('-'*70)

for coin in ['BTC', 'ETH']:
    if coin not in oi_data or coin not in price_data:
        continue

    oi = oi_data[coin]
    price = price_data[coin]

    merged = pd.DataFrame({'oi': oi['open_interest'], 'oi_val': oi['oi_value']})
    merged = merged.join(price.rename('price'), how='inner')
    merged['fwd_24h'] = merged['price'].pct_change(24).shift(-24)

    merged['oi_chg_6h'] = merged['oi'].pct_change(6)
    merged['oi_chg_24h'] = merged['oi'].pct_change(24)
    merged['oi_val_chg_6h'] = merged['oi_val'].pct_change(6)
    merged['oi_val_chg_24h'] = merged['oi_val'].pct_change(24)
    merged['oi_z_48h'] = (merged['oi'] - merged['oi'].rolling(48).mean()) / merged['oi'].rolling(48).std()
    merged['oi_accel'] = merged['oi_chg_6h'].diff(6)

    if 'taker_ls_ratio' in oi.columns:
        tlr = oi['taker_ls_ratio'].rename('taker_ls')
        merged = merged.join(tlr, how='left')
        merged['taker_ls_z'] = (merged['taker_ls'] - merged['taker_ls'].rolling(168).mean()) / merged['taker_ls'].rolling(168).std()

    factors = ['oi_chg_6h', 'oi_chg_24h', 'oi_val_chg_6h', 'oi_val_chg_24h', 'oi_z_48h', 'oi_accel']
    if 'taker_ls_z' in merged.columns:
        factors.append('taker_ls_z')

    print(f'\n### {coin} ({len(merged)} hours, {merged.index[0].date()} to {merged.index[-1].date()})')

    results = []
    for f in factors:
        r = validate_factor(merged[f], merged['fwd_24h'], f'{coin}_{f}')
        if r:
            results.append(r)

    results.sort(key=lambda x: abs(x['ic']), reverse=True)

    for r in results:
        sig = '***' if abs(r['ic']) > 0.05 and r['p'] < 0.01 else '**' if abs(r['ic']) > 0.03 else '*' if r['p'] < 0.05 else ''
        print(f"  {r['name']:30s} IC={r['ic']:+.4f} p={r['p']:.2e} spread={r['spread']:+.4f} stab={r['stability']:.2f} {sig}")
        for yr, ic, n, is_sig in r['yearly']:
            marker = 'Y' if is_sig else 'N'
            print(f"    {yr}: IC={ic:+.4f} (n={n}) {marker}")

# ---- SECTION 2: Funding Rate ----
print('\n\n## Funding Rate Factors (OKX, 8H)')
print('-'*70)

for coin in ['BTC', 'ETH']:
    if coin not in fund_data or coin not in price_data:
        continue

    fund = fund_data[coin]
    price = price_data[coin]
    fund_h = fund.resample('1h').ffill()

    merged = pd.DataFrame({'fund': fund_h, 'price': price}).dropna()
    merged['fwd_24h'] = merged['price'].pct_change(24).shift(-24)

    merged['fund_level'] = merged['fund']
    merged['fund_ma_3d'] = merged['fund'].rolling(9).mean()
    merged['fund_ma_7d'] = merged['fund'].rolling(21).mean()
    merged['fund_z'] = (merged['fund'] - merged['fund'].rolling(72).mean()) / merged['fund'].rolling(72).std()
    merged['fund_accel'] = merged['fund'].diff(3)
    merged['fund_cumsum_7d'] = merged['fund'].rolling(21).sum()
    merged['fund_extreme'] = (merged['fund'].abs() > merged['fund'].rolling(168).quantile(0.95)).astype(float)

    factors = ['fund_level', 'fund_ma_3d', 'fund_ma_7d', 'fund_z', 'fund_accel', 'fund_cumsum_7d', 'fund_extreme']

    print(f'\n### {coin} Funding ({len(merged)} hours)')

    results = []
    for f in factors:
        r = validate_factor(merged[f], merged['fwd_24h'], f'{coin}_fund_{f}')
        if r:
            results.append(r)

    results.sort(key=lambda x: abs(x['ic']), reverse=True)

    for r in results:
        sig = '***' if abs(r['ic']) > 0.05 and r['p'] < 0.01 else '**' if abs(r['ic']) > 0.03 else '*' if r['p'] < 0.05 else ''
        print(f"  {r['name']:35s} IC={r['ic']:+.4f} p={r['p']:.2e} spread={r['spread']:+.4f} stab={r['stability']:.2f} {sig}")
        for yr, ic, n, is_sig in r['yearly']:
            marker = 'Y' if is_sig else 'N'
            print(f"    {yr}: IC={ic:+.4f} (n={n}) {marker}")

# ---- SECTION 3: FNG ----
print('\n\n## Fear & Greed Index')
print('-'*70)

for coin in ['BTC', 'ETH']:
    if coin not in price_data:
        continue
    price = price_data[coin]
    daily_price = price.resample('1D').last().dropna()

    merged = pd.DataFrame({'fng': fng, 'price': daily_price}).dropna()
    merged['fwd_1d'] = merged['price'].pct_change(1).shift(-1)
    merged['fwd_3d'] = merged['price'].pct_change(3).shift(-3)
    merged['fwd_7d'] = merged['price'].pct_change(7).shift(-7)

    merged['fng_level'] = merged['fng']
    merged['fng_z'] = (merged['fng'] - merged['fng'].rolling(30).mean()) / merged['fng'].rolling(30).std()
    merged['fng_extreme_greed'] = (merged['fng'] > 75).astype(float)
    merged['fng_extreme_fear'] = (merged['fng'] < 25).astype(float)

    print(f'\n### {coin} + FNG ({len(merged)} days)')

    for horizon, hlabel in [('fwd_1d','1d'), ('fwd_3d','3d'), ('fwd_7d','7d')]:
        factors = ['fng_level', 'fng_z', 'fng_extreme_greed', 'fng_extreme_fear']
        results = []
        for f in factors:
            r = validate_factor(merged[f], merged[horizon], f'FNG_{f}', min_obs=100)
            if r:
                results.append(r)

        results.sort(key=lambda x: abs(x['ic']), reverse=True)
        print(f'\n  Horizon: {hlabel}')
        for r in results:
            sig = '***' if abs(r['ic']) > 0.05 else '**' if abs(r['ic']) > 0.03 else '*' if r['p'] < 0.05 else ''
            print(f"    {r['name']:25s} IC={r['ic']:+.4f} p={r['p']:.2e} spread={r['spread']:+.4f} {sig}")

# ---- SECTION 4: Cross-Factor Correlation ----
print('\n\n## Cross-Factor Correlation (BTC)')
print('-'*70)

# Build all factors on same timeframe
if 'BTC' in oi_data and 'BTC' in fund_data and 'BTC' in price_data:
    oi = oi_data['BTC']
    price = price_data['BTC']
    fund = fund_data['BTC'].resample('1h').ffill()

    merged = pd.DataFrame({
        'oi': oi['open_interest'], 'oi_val': oi['oi_value'],
        'price': price, 'fund': fund
    }).dropna()

    merged['oi_val_chg_24h'] = merged['oi_val'].pct_change(24)
    merged['oi_chg_24h'] = merged['oi'].pct_change(24)
    merged['fund_level'] = merged['fund']
    merged['fund_z'] = (merged['fund'] - merged['fund'].rolling(72).mean()) / merged['fund'].rolling(72).std()

    factor_cols = ['oi_val_chg_24h', 'oi_chg_24h', 'fund_level', 'fund_z']
    corr = merged[factor_cols].corr(method='spearman')
    print('\nSpearman correlation between factors:')
    print(corr.round(3).to_string())

print('\n' + '='*70)
print('VALIDATION COMPLETE')
print('='*70)
