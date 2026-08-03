import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

# 1. 从实盘数据库中提取 7月24日上线至今的全量交易记录
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df_real = pd.read_sql_query("SELECT trade_id, ts, symbol, direction, entry_price, exit_price, entry_time, exit_time, exit_type, pnl, pnl_pct FROM trades WHERE exit_type != 'reconciliation' AND (ts >= '2026-07-24' OR entry_time >= '2026-07-24') ORDER BY ts ASC", conn)
conn.close()

# 2. 用回测引擎跑 7月24日至今的全量交易
db_path = find_db()
symbols = ['BTC', 'HYPE', 'ZEC']
engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, fee=0.0005, slippage=0.0001, pos_size=0.40)
ohlcv_raw, oi_raw = load_data(db_path, symbols, '2026-07-20', '2026-08-02')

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
df_bt_since24 = df_bt[df_bt['entry_time'] >= pd.Timestamp('2026-07-24 00:00:00+0000')].copy()
df_bt_since24.sort_values(by='entry_time', inplace=True)

print(f"=== 7月24日上线至今全量交易点对点比对表 (实盘 {len(df_real)} 笔 vs 回测 {len(df_bt_since24)} 笔) ===")
print("-" * 100)

for idx, r in df_real.iterrows():
    p_pct = float(r['pnl_pct']) * 100 if r['pnl_pct'] is not None else 0.0
    p_val = float(r['pnl']) if r['pnl'] is not None else 0.0
    print(f"【实盘 #{idx+1:02d}】时间: {str(r['ts'])[:16]} | 标的: {r['symbol']:<5} | 方向: {r['direction']:<5} | 开仓价: {float(r['entry_price']):<8.3f} | 平仓价: {float(r['exit_price']) if r['exit_price'] else 0:<8.3f} | 收益: {p_pct:+.2f}% (${p_val:+.2f}) | 类型: {r['exit_type']}")

print("-" * 100)
print("=== 回测引擎在 7月24日至今跑出的全量交易对应列表 ===")
for idx, r in df_bt_since24.reset_index().iterrows():
    dir_str = "LONG" if r['direction'] == 1 else "SHORT"
    ret_pct = r['net_return'] * 100
    print(f"【回测 #{idx+1:02d}】开仓: {str(r['entry_time'])[:16]} | 平仓: {str(r['exit_time'])[:16]} | 标的: {r['symbol']:<5} | 方向: {dir_str:<5} | 开仓价: {r['entry_price']:<8.3f} | 平仓价: {r['exit_price']:<8.3f} | 收益: {ret_pct:+.2f}% | 类型: {r['exit_type']}")
