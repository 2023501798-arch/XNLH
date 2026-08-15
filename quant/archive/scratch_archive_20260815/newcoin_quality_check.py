"""Compare SNDK token data quality: early (Apr-Jun) vs mature (Jul-Aug) period."""
import sqlite3, sys
import pandas as pd
import numpy as np
sys.stdout.reconfigure(encoding='utf-8')

conn = sqlite3.connect(r'd:/XNLH/data/semiconductor_data.db')
df = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='SNDK' ORDER BY ts ASC", conn)
conn.close()
df['ts'] = pd.to_datetime(df['ts'])
df['volume'] = df['volume'].astype(float)
df['close'] = df['close'].astype(float)
df['range_pct'] = (df['high'] - df['low']) / df['close'] * 100
df['ret_1h'] = df['close'].pct_change() * 100

early = df[(df['ts'] >= '2026-04-11') & (df['ts'] < '2026-07-04')]
mature = df[(df['ts'] >= '2026-07-04') & (df['ts'] <= '2026-08-14')]

print(f"=== SNDK Token Data Quality: Early vs Mature ===\n")
for label, d in [("Early (Apr-Jun)", early), ("Mature (Jul-Aug)", mature)]:
    vol = d['volume']
    print(f"{label}: n={len(d)}")
    print(f"  Volume:  median={vol.median():.0f}  mean={vol.mean():.0f}  p10={vol.quantile(0.1):.0f}  p90={vol.quantile(0.9):.0f}")
    print(f"  Zero-vol bars: {(vol == 0).sum()} ({(vol == 0).mean()*100:.1f}%)")
    print(f"  Range%:  median={d['range_pct'].median():.3f}  mean={d['range_pct'].mean():.3f}")
    print(f"  |ret_1h|: median={d['ret_1h'].abs().median():.3f}%  mean={d['ret_1h'].abs().mean():.3f}%")
    print(f"  Price:   first={d['close'].iloc[0]:.2f}  last={d['close'].iloc[-1]:.2f}")
    print()

print("=== Volume ratio (mature / early) ===")
print(f"  median volume ratio: {mature['volume'].median() / early['volume'].median():.1f}x")
print(f"  mean volume ratio:   {mature['volume'].mean() / early['volume'].mean():.1f}x")

print("\n=== Monthly breakdown ===")
df['month'] = df['ts'].dt.to_period('M')
for m, g in df.groupby('month'):
    print(f"  {m}: n={len(g):4d}  vol_median={g['volume'].median():8.0f}  "
          f"zero_vol={((g['volume']==0).mean()*100):4.1f}%  "
          f"range_pct={g['range_pct'].median():.3f}  "
          f"price={g['close'].iloc[0]:.2f}->{g['close'].iloc[-1]:.2f}")
