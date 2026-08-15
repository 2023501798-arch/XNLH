"""
Inspect Exact Bar-by-Bar State Machine on 2022-01-03 ~ 2022-01-04
"""
import sqlite3, pandas as pd
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from trading.signal_builder import build_signal

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest WHERE symbol='ETH' ORDER BY ts ASC", conn)
conn.close()

d6 = build_signal('ETH', ohlcv_raw, oi_raw, lookback=24, threshold=20)
sub = d6[(d6.index >= '2022-01-03 00:00:00') & (d6.index <= '2022-01-04 12:00:00')].copy()

print("=" * 95)
print("  【2022-01-03 逐根 6H Bar 的持仓量变动、分位数与最终信号】")
print("=" * 95)
print(f"  {'6H Bar 开盘时间 (UTC)':<24} | {'6H Close':>8} | {'6H OI (USD)':>14} | {'6H OI变动率':>10} | {'20%下限':>9} | {'80%上限':>9} | {'生成的信号'}")
print("  " + "-" * 90)

for ts, r in sub.iterrows():
    sig_str = "🟢 开多 (1)" if r['signal'] == 1 else "🔴 开空 (-1)" if r['signal'] == -1 else "⚪ 观望 (0)"
    chg_str = f"{r['chg']*100:+.2f}%" if pd.notnull(r['chg']) else "N/A"
    pl_str = f"{r['pl']*100:+.2f}%" if pd.notnull(r['pl']) else "N/A"
    ph_str = f"{r['ph']*100:+.2f}%" if pd.notnull(r['ph']) else "N/A"
    print(f"  {str(ts):<24} | ${r['close']:>7.2f} | ${r['oiv']:>13,.0f} | {chg_str:>10} | {pl_str:>9} | {ph_str:>9} | {sig_str}")

print("\n" + "=" * 95)
