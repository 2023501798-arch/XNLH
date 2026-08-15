"""
Audit Data Integrity and Signal Execution Timing
================================================
Examine:
1. DB schema, row count, timestamp formats, timezones
2. Duplicate checks and missing bars
3. Exact execution timing (bar i vs i-1) in SLTPEngine
"""
import sys, os, sqlite3
from pathlib import Path
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from trading.signal_builder import build_dual_mode_opening_signal
from backtest.engine import SLTPEngine

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
cursor = con.cursor()
tables = cursor.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
print("Tables in semiconductor_data.db:", tables)

df_all = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con)
con.close()

print(f"\nTotal 1H OHLCV rows: {len(df_all)}")
print("Symbols present:", df_all['symbol'].value_counts().to_dict())
print("\nTimestamp sample:")
print(df_all[['symbol', 'ts', 'open', 'high', 'low', 'close', 'volume']].head(5))
print(df_all[['symbol', 'ts', 'open', 'high', 'low', 'close', 'volume']].tail(5))

# Check for SNDK
df_sndk = df_all[df_all['symbol'] == 'SNDK'].copy()
df_sndk['ts_dt'] = pd.to_datetime(df_sndk['ts'], utc=True)
duplicates = df_sndk[df_sndk.duplicated(subset=['ts_dt'], keep=False)]
print(f"\nSNDK Duplicate timestamps: {len(duplicates)}")

# Time delta checks
time_diffs = df_sndk['ts_dt'].diff()
print("SNDK Time delta distribution:")
print(time_diffs.value_counts().head(5))

# Run signal and trace exact trade 1
df_sig = build_dual_mode_opening_signal('SNDK', df_all, hold_hours=1)
df_sig = df_sig.set_index('ts')

engine = SLTPEngine(
    fixed_sl=0.03,
    trailing_sl=0.015,
    take_profit=0.08,
    pos_size=1.0,
    leverage=2.0,
    fee_taker=0.0005,
    fee_maker=0.0002,
    slippage=0.0003,
    max_hold=2,
    bars_per_year=8760,
    bar_hours=1.0
)
stats, trades, eq = engine.run(df=df_sig, signal=df_sig['signal'], sl_prices=df_sig['sl_price'])

print(f"\nTotal trades executed: {len(trades)}")
print("\nFirst 3 trades trace:")
for idx, tr in enumerate(trades[:3]):
    e_idx = tr['entry_idx']
    x_idx = tr['exit_idx']
    e_time = df_sig.index[e_idx]
    x_time = df_sig.index[x_idx]
    sig_time = df_sig.index[e_idx - 1]
    print(f"Trade #{idx+1}:")
    print(f"  Signal Bar (i-1): {sig_time} -> Signal={df_sig['signal'].iloc[e_idx - 1]} | Close={df_sig['close'].iloc[e_idx - 1]}")
    print(f"  Entry Bar  (i)  : {e_time} -> Open={df_sig['open'].iloc[e_idx]} | EntryPrice={tr['entry_price']:.4f} (with slippage)")
    print(f"  Exit Bar   (i+k): {x_time} -> Open={df_sig['open'].iloc[x_idx]} | ExitPrice={tr['exit_price']:.4f} | ExitType={tr['exit_type']} | NetRet={tr['net_return']*100:+.2f}% | CapRet={tr['capital_return']*100:+.2f}%")
