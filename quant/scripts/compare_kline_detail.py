import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

# 1. 查实盘 7/31 HYPE SHORT 的真实开平仓时间
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df_real = pd.read_sql_query("SELECT trade_id, symbol, direction, entry_price, exit_price, entry_time, exit_time, exit_type, pnl, pnl_pct FROM trades WHERE symbol='HYPE' AND (ts LIKE '%2026-07-31%' OR ts LIKE '%2026-08-01%')", conn)
conn.close()

# 2. 查回测 7/31 HYPE SHORT 的真实开平仓 K线
db_path = find_db()
engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, fee=0.0005, slippage=0.0001, pos_size=0.40)
ohlcv_raw, oi_raw = load_data(db_path, ['HYPE'], '2026-07-28', '2026-08-02')
d6 = build_signal('HYPE', ohlcv_raw, oi_raw, 24, 20)
_, trades, _ = engine.run(d6, d6['signal'])

bt_hype = []
for t in trades:
    en_t = d6.index[t['entry_idx']]
    ex_t = d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1]
    if '2026-07-31' in str(en_t) or '2026-07-31' in str(ex_t) or '2026-08-01' in str(en_t):
        bt_hype.append({'entry_time': en_t, 'exit_time': ex_t, 'dir': t['direction'], 'entry_price': t['entry_price'], 'exit_price': t['exit_price'], 'type': t['exit_type']})

df_bt = pd.DataFrame(bt_hype)

print("=== 1. 实盘记录 (TradingEngine Live) ===")
print(df_real.to_string())

print("\n=== 2. 回测记录 (BacktestEngine) ===")
print(df_bt.to_string())
