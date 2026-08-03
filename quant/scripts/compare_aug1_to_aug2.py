import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

# 1. 回测引擎跑 8月1日 00:00 UTC 至今的所有交易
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
df_bt_aug1 = df_bt[(df_bt['entry_time'] >= pd.Timestamp('2026-08-01 00:00:00+0000')) & (df_bt['exit_type'] != 'force_close')].copy()
df_bt_aug1.sort_values(by='entry_time', inplace=True)

# 2. 提取实盘从 8月1日 00:00 UTC 至今的所有交易
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df_real = pd.read_sql_query("SELECT trade_id, ts, symbol, direction, entry_price, exit_price, entry_time, exit_time, exit_type, pnl, pnl_pct FROM trades WHERE exit_type != 'reconciliation' AND (ts >= '2026-08-01' OR entry_time >= '2026-08-01') ORDER BY ts ASC", conn)
conn.close()

print("=== 8月1日至今 (8/1 ~ 8/2) 回测交易 vs 实盘真实交易逐笔对比大表 ===")
print("\n--- 【1. 回测引擎在 8月1日至今跑出的所有完结交易】 ---")
for idx, r in df_bt_aug1.reset_index().iterrows():
    dir_str = "LONG (多)" if r['direction'] == 1 else "SHORT (空)"
    ret_pct = r['net_return'] * 100
    print(f"【回测单 #{idx+1}】标的: {r['symbol']:<5} | 方向: {dir_str:<10} | 开仓: {str(r['entry_time'])[:16]} UTC | 平仓: {str(r['exit_time'])[:16]} UTC | 收益: {ret_pct:+.2f}% | 类型: {r['exit_type']}")

print("\n--- 【2. 实盘在 8月1日至今发生的所有真实交易】 ---")
for idx, r in df_real.iterrows():
    p_pct = float(r['pnl_pct']) * 100 if r['pnl_pct'] is not None else 0.0
    p_val = float(r['pnl']) if r['pnl'] is not None else 0.0
    dir_str = "LONG (多)" if r['direction'] == 'LONG' else "SHORT (空)"
    print(f"【实盘单 #{idx+1}】标的: {r['symbol']:<5} | 方向: {dir_str:<10} | 开仓: {str(r['entry_time'])[:16]} | 平仓: {str(r['exit_time'])[:16]} | 收益: {p_pct:+.2f}% (${p_val:+.2f}) | 类型: {r['exit_type']}")
