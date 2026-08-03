import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

# 1. 提取修补上线后 (2026-08-01 12:00 UTC 之后) 实盘产生的最新真实成交
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df_real_new = pd.read_sql_query("SELECT trade_id, symbol, direction, entry_price, exit_price, entry_time, exit_time, exit_type, pnl, pnl_pct FROM trades WHERE ts >= '2026-08-01T12:00:00' ORDER BY ts ASC", conn)
conn.close()

# 2. 用最新修补好的 SLTPEngine 回测引擎跑 8月1日至今的最新回测信号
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
# 过滤开仓时间在 2026-08-01 12:00:00 UTC 之后的最新修补后回测交易
df_bt_new = df_bt[df_bt['entry_time'] >= pd.Timestamp('2026-08-01 12:00:00+0000')]

print("=== 1. 修补上线后 (8月1日12:00 UTC至今) 实盘真实成交 ===")
if not df_real_new.empty:
    for idx, r in df_real_new.iterrows():
        p_pct = float(r['pnl_pct']) * 100 if r['pnl_pct'] is not None else 0.0
        print(f"【实盘单】标的: {r['symbol']:<5} | 方向: {r['direction']:<5} | 开仓: {r['entry_time']} | 平仓: {r['exit_time']} | 收益: {p_pct:+.2f}% | 类型: {r['exit_type']}")
else:
    print("尚无新实盘成交")

print("\n=== 2. 最新修补后的 SLTPEngine 回测引擎在同时间段跑出的最新交易 ===")
if not df_bt_new.empty:
    for idx, r in df_bt_new.iterrows():
        dir_str = "LONG" if r['direction'] == 1 else "SHORT"
        ret_pct = r['net_return'] * 100
        print(f"【回测单】标的: {r['symbol']:<5} | 方向: {dir_str:<5} | 开仓: {r['entry_time']} | 平仓: {r['exit_time']} | 收益: {ret_pct:+.2f}% | 类型: {r['exit_type']}")
else:
    print("同时间段无新回测单")
