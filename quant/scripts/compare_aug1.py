import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

# 1. 提取实盘数据库中的 2026-08-01 交易记录
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
real_trades = pd.read_sql_query("SELECT ts, symbol, direction, entry_price, exit_price, exit_type, pnl_pct FROM trades WHERE ts LIKE '%2026-08-01%' ORDER BY ts ASC", conn)
conn.close()

# 2. 运行回测引擎在 2026-08-01 的信号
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

print("=== 1. 实盘交易数据库记录 (TradingEngine Live) ===")
print(real_trades.to_string())

print("\n=== 2. 回测引擎在同时间段生成的信号 (BacktestEngine) ===")
for idx, r in df_bt_aug1.iterrows():
    print(f"时间: {r['entry_time']} | 标的: {r['symbol']:<5} | 方向: {r['direction']:<5} | 入场价: {r['entry_price']:<8} | 出场价: {r['exit_price']:<8} | 出场原因: {r['exit_type']}")
