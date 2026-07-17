"""
Scan ALL 394 OKX USDT swap pairs.
Find liquid, volatile coins across all sectors.
"""
import sqlite3, pandas as pd, numpy as np

DB = '/opt/xnlh/data/full_market.db'

conn = sqlite3.connect(DB)
df = pd.read_sql("SELECT inst_id, ts, close, vol FROM klines WHERE bar='1H' AND ts > '2026-06-01'", conn)
conn.close()
df['ts'] = pd.to_datetime(df['ts'])

# Categorize
categories = {
    'AI/Tech': ['AI', 'OPENAI', 'ANTHROPIC', 'AIXBT', 'COAI', 'KAITO', 'ZHIPU', 'ALAB'],
    'Semiconductor': ['NVDA', 'AMD', 'ARM', 'AVGO', 'MRVL', 'MU', 'QCOM', 'SMCI', 'AMAT', 'ASML', 'INTC', 'TSM'],
    'US Stocks': ['AAPL', 'AMZN', 'ADBE', 'TSLA', 'META', 'GOOGL', 'MSFT', 'NFLX', 'BA', 'JPM', 'V', 'MA', 'PYPL', 'SQ', 'COIN', 'MSTR', 'HOOD', 'SOFI', 'PLTR', 'SHOP', 'ROKU', 'SNAP', 'UBER', 'ABNB', 'LLY', 'PG', 'KO', 'PEP', 'WMT', 'COST', 'HD', 'NKE', 'CVX', 'XOM'],
    'Korean/Auto': ['HYUNDAI'],
    'Space': ['SPACE', 'SPCX', 'SPX', 'ASTS'],
    'Meme': ['DOGE', 'SHIB', 'PEPE', 'WIF', 'FLOKI', 'BONK', 'MEME', 'BRETT', 'MEW', 'POPCAT', 'NEIRO', 'BOME', 'ORDI', 'TURBO', 'MOODENG', 'GIGGLE', 'PUMP', 'PNUT', 'PENGU', 'SATS'],
    'L1/L2': ['BTC', 'ETH', 'SOL', 'ADA', 'AVAX', 'DOT', 'NEAR', 'SUI', 'APT', 'OP', 'ARB', 'LINK', 'UNI', 'ATOM', 'FIL', 'ETC', 'LTC', 'BCH', 'TRX', 'ALGO', 'XRP'],
    'DeFi': ['AAVE', 'CRV', 'DYDX', 'ENS', 'LDO', 'COMP', 'MKR', 'SNX', 'SUSHI', 'YFI', 'BAL', 'ZRX', '1INCH', 'PENDLE', 'JTO', 'BLUR'],
}

rows = []
for inst, g in df.groupby('inst_id'):
    if len(g) < 500:
        continue
    ret = g['close'].pct_change().dropna()
    avg_vol = g['vol'].mean()
    vol_pct = ret.std() * 100
    max_move = ret.abs().max() * 100
    big = (ret.abs() > 0.03).sum()
    huge = (ret.abs() > 0.05).sum()
    price = g['close'].iloc[-1]

    # Categorize
    cat = 'Other'
    inst_clean = inst.replace('-USDT-USDT', '').replace('-SWAP', '')
    for cat_name, keywords in categories.items():
        if inst_clean in keywords:
            cat = cat_name
            break

    rows.append({
        'inst': inst, 'cat': cat, 'bars': len(g), 'avg_vol': avg_vol,
        'price': price, 'vol_pct': vol_pct, 'max_move': max_move,
        'big': big, 'huge': huge,
    })

rows_df = pd.DataFrame(rows)

# Print by category
print('=' * 75)
print('  OKX 全市场扫描 (394个USDT永续合约)')
print('=' * 75)

for cat in ['AI/Tech', 'Semiconductor', 'US Stocks', 'Korean/Auto', 'Space', 'Meme', 'L1/L2', 'DeFi', 'Other']:
    cat_df = rows_df[rows_df['cat'] == cat].sort_values('avg_vol', ascending=False)
    if len(cat_df) == 0:
        continue
    print(f'\n  === {cat} ({len(cat_df)}个) ===')
    print('  {:<14} {:>12} {:>10} {:>6} {:>7} {:>5} {:>5}'.format(
        'Coin', 'AvgVol', 'Price', 'Vol%', 'Max%', '3%+', '5%+'))
    print('  ' + '-' * 62)
    for _, r in cat_df.head(15).iterrows():
        inst = r['inst'].replace('-USDT-USDT', '')
        print('  {:<14} {:>12,.0f} {:>10.4f} {:>5.1f}% {:>6.1f}% {:>5} {:>5}'.format(
            inst, r['avg_vol'], r['price'], r['vol_pct'], r['max_move'],
            int(r['big']), int(r['huge'])))
    if len(cat_df) > 15:
        print(f'  ... +{len(cat_df)-15} more')

# Summary: top 20 overall by volume*volatility
print(f'\n  === Top 20 综合评分 (volume × volatility) ===')
rows_df['score'] = np.log1p(rows_df['avg_vol']) * rows_df['vol_pct']
top = rows_df.nlargest(20, 'score')
print('  {:<14} {:>8} {:>12} {:>10} {:>6} {:>7} {:>5} {:>5}'.format(
    'Coin', 'Cat', 'AvgVol', 'Price', 'Vol%', 'Max%', '3%+', '5%+'))
print('  ' + '-' * 70)
for _, r in top.iterrows():
    inst = r['inst'].replace('-USDT-USDT', '')
    print('  {:<14} {:>8} {:>12,.0f} {:>10.4f} {:>5.1f}% {:>6.1f}% {:>5} {:>5}'.format(
        inst, r['cat'], r['avg_vol'], r['price'], r['vol_pct'], r['max_move'],
        int(r['big']), int(r['huge'])))
