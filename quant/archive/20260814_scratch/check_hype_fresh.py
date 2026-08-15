"""
Examine Ground Truth: Live Trading vs fresh_data2.db for August 2026
===================================================================
Compare the actual live trades from user against fresh_data2.db signals.
"""
import sys, os, sqlite3, pandas as pd, numpy as np

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

FRESH_DB = 'd:/XNLH/quant/scratch/_fresh_data2.db'
conn_f = sqlite3.connect(FRESH_DB)
ohlcv_f = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='HYPE' ORDER BY ts ASC", conn_f)
oi_f = pd.read_sql("SELECT * FROM open_interest WHERE symbol='HYPE' ORDER BY ts ASC", conn_f)
conn_f.close()

# Build signal for HYPE on fresh data
d6 = build_signal('HYPE', ohlcv_f, oi_f, lookback=24, threshold=20)

print("=== HYPE 6H Bars in August 2026 (Fresh Data) ===")
aug_mask = (d6.index >= '2026-08-01') & (d6.index <= '2026-08-10 23:59:59')
print(d6[aug_mask][['open', 'high', 'low', 'close', 'oiv', 'chg', 'ph', 'pl', 'signal']].to_string())

# Also let's check single asset backtest on HYPE across the whole fresh_data2.db
eng = SLTPEngine(
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6, pos_size=0.33,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05
)

# Raw un-gated HYPE
st_raw, tr_raw, _ = eng.run(d6[['open', 'high', 'low', 'close']], d6['signal'])
cap_raw = 547.41
for t in tr_raw: cap_raw *= (1.0 + t['capital_return'])

print(f"\n=== Single Asset HYPE on Fresh Data (2025.05 ~ 2026.07) ===")
print(f"Trades: {st_raw['Trades']} | WR: {st_raw['WR%']:.1f}% | PF: {st_raw['PF']:.2f} | Return: {st_raw['TotalRet%']:+.2f}% | Final: ${cap_raw:.2f}")

# Look at monthly breakdown of HYPE
tdf = pd.DataFrame(tr_raw)
if not tdf.empty:
    tdf['exit_dt'] = pd.to_datetime(tdf['exit_time'])
    tdf['month'] = tdf['exit_dt'].dt.strftime('%Y-%m')
    for m, grp in tdf.groupby('month'):
        w = (grp['net_return'] > 0).sum()
        wr = w / len(grp) * 100
        pnl = grp['net_return'].sum() * 100
        print(f"  {m}: {len(grp):>2} trades | WR: {wr:>5.1f}% | Cum Net: {pnl:>+6.2f}%")
