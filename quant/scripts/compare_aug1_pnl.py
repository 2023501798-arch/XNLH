import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

# 1. 实盘 8月1日 收益提取
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df_real = pd.read_sql_query("SELECT ts, symbol, direction, entry_price, exit_price, pnl, pnl_pct FROM trades WHERE ts LIKE '%2026-08-01%' ORDER BY ts ASC", conn)
conn.close()

real_pnl_sum = df_real['pnl'].astype(float).sum()
real_avg_pct = df_real['pnl_pct'].astype(float).mean() * 100

# 2. 回测 8月1日 收益提取
db_path = find_db()
symbols = ['BTC', 'HYPE', 'ZEC']
engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, fee=0.0005, slippage=0.0001, pos_size=0.40)
ohlcv_raw, oi_raw = load_data(db_path, symbols, '2026-07-31', '2026-08-02')

bt_trades = []
for sym in symbols:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None: continue
    _, trades, _ = engine.run(d6, d6['signal'])
    for t in trades:
        t['symbol'] = sym
        t['entry_time'] = d6.index[t['entry_idx']]
        t['exit_time'] = d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1]
        bt_trades.append(t)

df_bt = pd.DataFrame(bt_trades)
df_bt_aug1 = df_bt[df_bt['entry_time'].astype(str).str.contains('2026-08-01')]
bt_avg_pct = df_bt_aug1['net_return'].mean() * 100 if not df_bt_aug1.empty else 0.0

print("=== 8月1日 收益对比分析 ===")
print(f"1. 实盘记录累计盈亏金额: ${real_pnl_sum:+.4f} USDT")
print(f"2. 实盘各笔平均收益率: {real_avg_pct:+.2f}%")
if not df_bt_aug1.empty:
    print(f"3. 回测在8月1日同等规模下的收益率: {bt_avg_pct:+.2f}%")
