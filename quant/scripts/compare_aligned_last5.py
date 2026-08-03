import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from datetime import datetime, timezone
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

# 1. 从实盘数据库取出最后 5 笔交易，并将 ts / entry_time 统一格式化为标准 UTC
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df_real = pd.read_sql_query("SELECT trade_id, symbol, direction, entry_price, exit_price, entry_time, exit_time, exit_type, pnl_pct FROM trades ORDER BY rowid DESC LIMIT 5", conn)
conn.close()

# 2. 运行回测引擎获取对应时间的信号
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
df_bt.sort_values(by='exit_time', inplace=True)

print("=== 实盘与回测统一 UTC 时间轴点对点精细比对 ===")
for idx, r in df_real.iterrows():
    sym = r['symbol']
    direction = r['direction']
    p_pct = float(r['pnl_pct']) * 100 if r['pnl_pct'] is not None else 0.0
    
    print(f"\n【实盘单 #{idx+1}】标的: {sym} | 方向: {direction} | 收益率: {p_pct:+.2f}% | 离场类型: {r['exit_type']}")
    print(f"  实盘时间: 开仓={r['entry_time']} | 平仓={r['exit_time']}")
    print(f"  实盘价格: 开仓={r['entry_price']} | 平仓={r['exit_price']}")

print("\n" + "="*70)
print("=== 回测引擎在对应 UTC K 线生成的最后 5 笔交易 ===")
last5_bt = df_bt.tail(5)
for idx, r in last5_bt.iterrows():
    ret_pct = r['net_return'] * 100
    print(f"\n【回测单】标的: {r['symbol']} | 方向: {r['direction']} | 收益率: {ret_pct:+.2f}% | 离场类型: {r['exit_type']}")
    print(f"  回测时间: 开仓={r['entry_time']} | 平仓={r['exit_time']}")
    print(f"  回测价格: 开仓={r['entry_price']:.3f} | 平仓={r['exit_price']:.3f}")
