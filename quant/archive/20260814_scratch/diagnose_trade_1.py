"""
Diagnostic: ETH 2022-01-03 1H and 6H K-Lines and Trade #1 Exact Flow
"""
import sqlite3, pandas as pd
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
ohlcv_1h = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='ETH' AND ts >= '2022-01-03T00:00:00' AND ts <= '2022-01-04T06:00:00' ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest WHERE symbol='ETH' ORDER BY ts ASC", conn)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts ASC", conn)
conn.close()

print("=" * 80)
print("  【2022-01-03 真实 1H K 线行情】")
print("=" * 80)
for _, r in ohlcv_1h.iterrows():
    print(f"  {r['ts']} | Open: ${r['open']:>7.2f} | High: ${r['high']:>7.2f} | Low: ${r['low']:>7.2f} | Close: ${r['close']:>7.2f}")

# 6H aggregation
d6 = build_signal('ETH', ohlcv_raw, oi_raw, lookback=24, threshold=20)
d6_sample = d6[(d6.index >= '2022-01-02') & (d6.index <= '2022-01-05')].copy()

print("\n" + "=" * 80)
print("  【2022-01-02 ~ 2022-01-05 聚合后的 6H K 线与 Signal】")
print("=" * 80)
for ts, r in d6_sample.iterrows():
    print(f"  {ts} | Open: ${r['open']:>7.2f} | High: ${r['high']:>7.2f} | Low: ${r['low']:>7.2f} | Close: ${r['close']:>7.2f} | Signal: {r['signal']:>2}")

# Run SLTPEngine on 2022
d6_2022 = d6[(d6.index >= '2022-01-01') & (d6.index <= '2022-12-31')].copy()
engine = SLTPEngine(fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0, funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6, pos_size=0.33, fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05)
stats, trades, eq = engine.run(d6_2022[['open', 'high', 'low', 'close']], d6_2022['signal'])

print("\n" + "=" * 80)
print("  【第一笔 Trade 详细字段结构与索引】")
print("=" * 80)
t0 = trades[0]
print(t0)
print(f"d6_2022 index length: {len(d6_2022)}")
print(f"entry_idx: {t0['entry_idx']} -> ts: {d6_2022.index[t0['entry_idx']]}")
print(f"exit_idx: {t0['exit_idx']} -> ts: {d6_2022.index[t0['exit_idx']]}")
