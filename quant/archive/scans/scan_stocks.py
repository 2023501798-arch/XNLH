"""
Scan non-crypto instruments on OKX with USDT volume.
Focus on stocks, commodities, macro - not crypto.
"""
import sqlite3

DB = '/opt/xnlh/data/full_market.db'

# Crypto coins to exclude
CRYPTO = {
    'BTC','ETH','SOL','DOGE','ADA','AVAX','NEAR','SUI','LINK','LTC','OP','AAVE',
    'PEPE','SHIB','ARB','DOT','APT','UNI','XRP','TRX','ATOM','FIL','ETC','BCH',
    'ALGO','MANA','SAND','GALA','AXS','WIF','GRT','CRV','DYDX','ENS','LDO','COMP',
    'MKR','SNX','SUSHI','YFI','BAL','ZRX','1INCH','APE','BLUR','BONK','FLOKI',
    'JUP','MEME','ORDI','PEOPLE','PENDLE','PYTH','RNDR','WLD','TIA','SEI','JTO',
    'TAO','FET','AGIX','AKT','GLM','IO','GRASS','DRIFT','CELO','MINA','ROSE',
    'IOTX','CKB','BSV','XEC','HIVE','SC','DGB','ZEC','DASH','XMR','KAVA','KNC',
    'OMG','ONE','ONT','QTUM','RVN','VET','ZIL','MASK','AUDIO','HOT','IOST',
    'NOT','CHZ','ENJ','SATS','SHIB','DOGE','PEPE','WIF','FLOKI','BONK','MEME',
    'HMSTR','NEIRO','BOME','BRETT','MEW','POPCAT','TURBO','MOODENG','GIGGLE',
    'PNUT','PENGU','PUMP','RLS','PIPPIN','SAHARA','H','BEAT','LAB','UB','BSB',
    'OPN','HOME','ALLO','BICO','ACT','BASED','RESOLV','BABY','EDGE','RAVE',
    'SENT','MOVE','VIRTUAL','TRUTH','WLFI','MET','GAS','MON','AT','ASTER',
    'ZBT','PARTI','LIGHT','GPS','MMT','CHIP','MERL','ENA','AZTEC','EIGEN',
    'MAGIC','ANIME','WET','LINEA','AEVO','YB','BIGTIME','RIVER','FARTCOIN',
    'TRUST','DOOD','KGEN','ZRO','KMNO','LUNA','RAY','OL','INJ','ZETA','ATH',
    'KAITO','RECALL','APR','SOPH','INIT','SHELL','JELLYJELLY','ORDER','LA',
    'AVNT','PLUME','ARKM','BREV','USELESS','PIEVERSE','XPL','OFC','BLEND',
    'BARD','ROBO','USAR','SPACE','SIGN','EDEN','COAI','AIXBT','ZHIPU',
    'ANTHROPIC','OPENAI','AI','HYUNDAI','SPCX','SPX','0G','2Z','A','AAOI',
    'ACH','ACU','ADBE','AERO','AEVO','AGLD','ALAB','ALLO','AMAT','ANIME',
    'API3','AR','ARKM','ARX','AXTI','AZTEC','BABY','BAND','BARD','BOME',
    'BSB','BREV','COAI','CRCL','CRWV','DOOD','DYM','EDGE','EDEN','EIGEN',
    'ENA','ENS','ETHFI','ETHW','ETHW','FARTCOIN','FOGO','GALA','GIGGLE',
    'GLM','GRASS','H','HUMA','HYUNDAI','INIT','INJ','JELLYJELLY','KAITO',
    'KAT','KGEN','KMNO','LA','LAYER','LINEA','LQTY','LRC','MAGIC','MASK',
    'MEGA','MEME','MERL','MMT','MOODENG','MON','MUBARAK','MUU','NEIRO',
    'NIGHT','NOT','OL','OPENAI','OPN','ORDER','PARTI','PENDLE','PENGU',
    'PEOPLE','PIEVERSE','PIPPIN','PLUME','PNUT','POPCAT','PROS','PUMP',
    'PYTH','RAY','RECALL','RESOLV','RLS','ROBO','SAHARA','SAND','SATS',
    'SEI','SENT','SIGN','SOPH','SPACE','SPX','SPCX','STABLE','STRK',
    'TIA','TRIA','TRUMP','TRUTH','TURBO','UB','UMA','USAR','VIRTUAL',
    'WAL','WCT','WET','WIF','WLFI','WOO','XPL','YB','ZAMA','ZBT',
    'ZETA','ZIL','ZK','ZKP','ZORA','ZRO','ZRX',
}

conn = sqlite3.connect(DB)
rows = conn.execute("""
    SELECT inst_id, COUNT(*) as bars, AVG(vol) as avg_vol, AVG(close) as avg_price
    FROM klines WHERE bar='1H' AND ts > '2026-06-01'
    GROUP BY inst_id HAVING bars > 500
""").fetchall()
conn.close()

non_crypto = []
for r in rows:
    inst = r[0].replace('-USDT-USDT', '').replace('-SWAP', '')
    if inst not in CRYPTO:
        usdt_vol = r[2] * r[3]  # avg_vol * avg_price = USDT volume
        non_crypto.append((inst, r[1], r[2], r[3], usdt_vol))

non_crypto.sort(key=lambda x: -x[4])

print('=' * 65)
print('  OKX 非加密货币标的 (按USDT成交量排序)')
print('=' * 65)
print()
print('{:<12} {:>6} {:>15} {:>10} {:>15}'.format(
    'Inst', 'Bars', 'AvgVol(个)', 'Price', 'USDT_Vol'))
print('-' * 62)
for r in non_crypto:
    print('{:<12} {:>6} {:>15,.0f} {:>10.2f} {:>15,.0f}'.format(
        r[0], r[1], r[2], r[3], r[4]))
