"""
Scan all OKX instruments - crypto, stocks, commodities.
"""
import sqlite3, pandas as pd, numpy as np

DB = '/opt/xnlh/data/full_market.db'

conn = sqlite3.connect(DB)
rows = conn.execute("""
    SELECT inst_id, COUNT(*) as bars, AVG(vol) as avg_vol,
           MIN(ts) as first_ts, MAX(ts) as last_ts
    FROM klines WHERE bar='1H'
    GROUP BY inst_id
    HAVING bars > 500
    ORDER BY avg_vol DESC
""").fetchall()
conn.close()

# Categorize
stocks = []
commodities = []
crypto = []
macro = []
meme = []

for r in rows:
    inst = r[0]
    avg_vol = r[1]
    bars = r[2]

    if any(x in inst for x in ['AAPL','AMD','AMZN','AVGO','COIN','GOOGL','INTC','META','MSFT','MSTR','NVDA','PLTR','QQQ','SPY','TSLA','TSM','SHOP','ARM','QCOM','MU','MRVL','NFLX','DIS','BA','JPM','GS','BAC','V','MA','PYPL','SQ','ROKU','SNAP','PINS','UBER','LYFT','ABNB','DASH','HOOD','SOFI','AFRM','UPST','NU','MELI','SE','BABA','JD','PDD','NIO','LI','XPEV','TME','BILI','LLY','JNJ','PG','KO','PEP','WMT','COST','HD','MCD','NKE','SBUX','TGT','LOW','GIS','KHC','CL','EL','CVX','XOM','COP','SLB','EOG','PXD','DVN','OXY','HAL','MPC','PSX','VLO','WMB','KMI','OKE']):
        stocks.append(r)
    elif any(x in inst for x in ['XAU','XAG','CL','BZ','GC','SI','HG','NG']):
        commodities.append(r)
    elif any(x in inst for x in ['DXY','US10Y','US5Y','HYG','LQD','XLE','XLF','XLK','XLV','XLI','XLP','XLU','XLY','XLB']):
        macro.append(r)
    elif any(x in inst for x in ['PEPE','SHIB','DOGE','WIF','FLOKI','BONK','MEME','MOODENG','GIGGLE','PUMP','TURBO','BRETT','MEW','POPCAT','NEIRO','BOME','ORDI','SATS','RATS']):
        meme.append(r)
    else:
        crypto.append(r)

print('=' * 60)
print('  OKX 全市场概览')
print('=' * 60)

for label, items in [('Stocks', stocks), ('Commodities', commodities), ('Macro', macro), ('Meme Coins', meme), ('Crypto', crypto)]:
    if not items:
        continue
    print(f'\n  === {label} ({len(items)}个) ===')
    items.sort(key=lambda x: -x[1])
    for r in items[:15]:
        inst = r[0].replace('-USDT-USDT', '').replace('-SWAP', '')
        print('  {:<12} {:>6} bars  avg_vol={:>15,.0f}  {} -> {}'.format(
            inst, r[2], r[1], str(r[3])[:10], str(r[4])[:10]))
    if len(items) > 15:
        print(f'  ... and {len(items)-15} more')
