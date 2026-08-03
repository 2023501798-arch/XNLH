import sys
sys.path.insert(0, '/opt/xnlh')
import pandas as pd
from backtest_cli import load_data, build_signal, find_db

db_path = find_db()
ohlcv_raw, oi_raw = load_data(db_path, ['HYPE'], '2026-07-28', '2026-08-02')
d6 = build_signal('HYPE', ohlcv_raw, oi_raw, 24, 20)

sub_df = d6.loc['2026-07-30':'2026-08-01', ['open', 'high', 'low', 'close', 'signal']]
print("=== HYPE 6H K-LINE DETAILS (UTC & BEIJING TIME) ===")
for idx, r in sub_df.iterrows():
    bj_time = idx + pd.Timedelta(hours=8)
    print(f"UTC: {idx} | BJ: {bj_time} | Open: {r['open']:.3f} | High: {r['high']:.3f} | Low: {r['low']:.3f} | Close: {r['close']:.3f} | Signal: {r['signal']}")
