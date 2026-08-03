import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df_real = pd.read_sql_query("SELECT ts, symbol, direction, entry_price, exit_price, pnl, pnl_pct FROM trades WHERE ts LIKE '%2026-08-01%' ORDER BY ts ASC", conn)
conn.close()

real_pnl_sum = df_real['pnl'].astype(float).sum()
real_avg_pct = df_real['pnl_pct'].astype(float).mean() * 100

db_path = find_db()
symbols = ['BTC', 'HYPE', 'ZEC']
engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, fee=0.0005, slippage=0.0001, pos_size=0.40)
ohlcv_raw, oi_raw = load_data(db_path, symbols, '2026-07-28', '2026-08-02')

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
df_bt_exited_aug1 = df_bt[df_bt['exit_time'].astype(str).str.contains('2026-08-01')]

bt_pnl_sum = df_bt_exited_aug1['net_return'].sum() * 100
bt_avg_pct = df_bt_exited_aug1['net_return'].mean() * 100

print("=== RECONCILIATION BY EXIT TIME (AUG 1) ===")
print("Real Trades Exited Count:", len(df_real))
print(f"Real Total PnL ($): {real_pnl_sum:+.4f} USDT")
print(f"Real Avg PnL (%): {real_avg_pct:+.2f}%\n")

print("Backtest Trades Exited Count:", len(df_bt_exited_aug1))
for idx, r in df_bt_exited_aug1.iterrows():
    print(f"Entry: {r['entry_time']} | Exit: {r['exit_time']} | Sym: {r['symbol']:<5} | Dir: {r['direction']:<2} | NetReturn: {r['net_return']*100:+.2f}%")

print(f"\nBacktest Total NetReturn Sum: {bt_pnl_sum:+.2f}%")
print(f"Backtest Avg NetReturn: {bt_avg_pct:+.2f}%")
