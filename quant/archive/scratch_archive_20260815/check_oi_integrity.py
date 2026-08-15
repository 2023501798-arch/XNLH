import sqlite3, pandas as pd

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')

print("=" * 80)
print("  【Alpha OS 衍生品数据质量审查与量级检验】")
print("=" * 80)

for sym in ['HYPE', 'ZEC', 'ETH']:
    df = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' AND ts >= '2026-07-01' ORDER BY ts ASC", conn)
    print(f"\n--- {sym} (Total rows: {len(df)}) ---")
    print(f"  OI Coins: min={df['oi'].min():,.0f}, max={df['oi'].max():,.0f}, median={df['oi'].median():,.0f}")
    print(f"  OI Value (USD): min=${df['oi_value'].min():,.0f}, max=${df['oi_value'].max():,.0f}, median=${df['oi_value'].median():,.0f}")
    
    # Check if there are any sudden 100x drops (unit confusion bug)
    df['ratio'] = df['oi_value'] / df['oi'] # should roughly equal asset price
    print(f"  Implied Price (oi_value / oi): min=${df['ratio'].min():.2f}, max=${df['ratio'].max():.2f}")

conn.close()
