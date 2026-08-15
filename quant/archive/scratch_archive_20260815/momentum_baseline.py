"""Momentum baseline control for Phase 0-R v2 verdict: does the model beat naive momentum?"""
import sqlite3
import pandas as pd

SEMI = 'd:/XNLH/data/semiconductor_data.db'
ALPHA = 'd:/XNLH/data/alpha_os.db'

df = pd.read_csv('d:/XNLH/data/phase0r2_samples.csv')
df = df[df['error'].isna() & df['correct_24h'].notna()].copy()
df['ts'] = pd.to_datetime(df['ts'], format='mixed')

rows = []
for _, r in df.iterrows():
    db = ALPHA if r['symbol'] == 'BTC' else SEMI
    conn = sqlite3.connect(db)
    hist = pd.read_sql(
        f"SELECT ts, close FROM ohlcv_1h WHERE symbol='{r['symbol']}' AND ts <= '{r['ts']}' ORDER BY ts DESC LIMIT 25",
        conn)
    conn.close()
    if len(hist) < 25:
        continue
    p0 = float(hist['close'].iloc[0])
    p6 = float(hist['close'].iloc[6])
    p24 = float(hist['close'].iloc[24])
    fwd = float(r['ret_24h_pct'])
    rows.append({
        'symbol': r['symbol'],
        'model_correct': bool(r['correct_24h']),
        'mom6_correct': (p6 > p0) == (fwd > 0),
        'mom24_correct': (p24 > p0) == (fwd > 0),
        'rev6_correct': (p6 < p0) == (fwd > 0),
        'model_dir': r['direction'],
        'rev_dir': 'LONG' if p6 < p0 else 'SHORT',
    })

b = pd.DataFrame(rows)
print(f"n = {len(b)}")
print(f"MODEL      : {b['model_correct'].mean():.1%}")
print(f"MOMENTUM-6H: {b['mom6_correct'].mean():.1%}")
print(f"MOMENTUM-24H: {b['mom24_correct'].mean():.1%}")
print(f"REVERSAL-6H: {b['rev6_correct'].mean():.1%}")
print()
print(b.groupby('symbol')[['model_correct', 'mom6_correct', 'mom24_correct', 'rev6_correct']].mean().round(3).to_string())
agree = (b['rev_dir'] == b['model_dir']).mean()
print(f"\nmodel vs reversal agreement: {agree:.1%}")
