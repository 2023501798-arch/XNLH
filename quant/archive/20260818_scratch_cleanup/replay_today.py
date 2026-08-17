import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')
import sqlite3
import pandas as pd
from trading.signal_builder import build_dual_mode_opening_signal

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
df = pd.read_sql("SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='SNDK' ORDER BY ts ASC", conn)
conn.close()

sig_df = build_dual_mode_opening_signal(
    sym='SNDK',
    ohlcv_raw=df,
    hold_hours=3,
    wick_threshold=0.38,
    body_threshold=0.55
)

print("\n=== SNDK SIGNAL OUTPUT FOR 2026-08-17 ===")
today_signals = sig_df[sig_df['ts'] >= '2026-08-17 12:00:00']
print(today_signals[['ts', 'open', 'high', 'low', 'close', 'signal', 'sl_price']].to_string(index=False))

print("\n=== 15:00 BAR INTRABAR & BACKTEST TRAILING SL ANALYSIS ===")
b15 = sig_df[sig_df['ts'] == '2026-08-17 15:00:00+00:00'].iloc[0]
print(f"15:00 Bar Details:")
print(f"  Open:  {b15['open']}")
print(f"  High:  {b15['high']}")
print(f"  Low:   {b15['low']}")
print(f"  Close: {b15['close']}")

bt_entry = b15['open']
bt_high = b15['high']
bt_low = b15['low']

# During the 15:00 Bar:
# Peak reached 1826.57
# Trailing SL threshold = 1826.57 * (1 - 0.015) = 1799.17
trailing_sl_level = bt_high * (1 - 0.015)

print(f"\n--- 回测标准规则计算 ---")
print(f"1. 回测开仓点 (15:00:00 Bar Open): {bt_entry:.2f}")
print(f"2. 15:00 盘中最高冲到 (Peak):      {bt_high:.2f}")
print(f"3. 移动止损触发线 (Peak - 1.5%):   {trailing_sl_level:.2f}")
print(f"4. 15:00 盘中实际最低砸到 (Low):   {bt_low:.2f}")

if bt_low <= trailing_sl_level:
    print(f"\n【真实复盘结论】:")
    print(f"是的！回测在 15:00 这一根 Bar 内部同样必然被 Trailing SL 止损平仓！")
    print(f"因为 15:00 Bar 内价格冲高到 {bt_high:.2f} 后发生大幅跳水，最低砸到 {bt_low:.2f}，")
    print(f"直接跌破了 {trailing_sl_level:.2f} 的移动止损保护线！")
    pnl_unlev = (trailing_sl_level - bt_entry) / bt_entry
    print(f"回测无杠杆盈亏: {pnl_unlev*100:+.2f}%")
    print(f"回测 2x 杠杆盈亏: {pnl_unlev*200:+.2f}%")
else:
    print(f"\n【结论】: 回测没有被扫出。")
