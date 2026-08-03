import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

# 1. 实盘最后 5 笔交易
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df_real = pd.read_sql_query("SELECT ts, symbol, direction, entry_price, exit_price, exit_type, pnl, pnl_pct FROM trades ORDER BY rowid DESC LIMIT 5", conn)
conn.close()

# 2. 回测截止 2026-08-01 的最后 5 笔交易
db_path = find_db()
symbols = ['BTC', 'HYPE', 'ZEC']
engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, fee=0.0005, slippage=0.0001, pos_size=0.40)
ohlcv_raw, oi_raw = load_data(db_path, symbols, '2025-06-01', '2026-08-01 23:59:59')

all_trades = []
for sym in symbols:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None: continue
    _, trades, _ = engine.run(d6, d6['signal'])
    for t in trades:
        t['symbol'] = sym
        t['entry_time'] = d6.index[t['entry_idx']]
        t['exit_time'] = d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1]
        all_trades.append(t)

all_trades.sort(key=lambda x: x['exit_time'])
last5_bt = all_trades[-5:]

print("=== REAL TRADES LAST 5 ===")
for idx, r in df_real.iterrows():
    p_pct = float(r['pnl_pct']) * 100 if r['pnl_pct'] is not None else 0.0
    print(f"Time: {r['ts']} | Sym: {r['symbol']:<5} | Dir: {r['direction']:<5} | Entry: {r['entry_price']} | Exit: {r['exit_price']} | PnL%: {p_pct:+.2f}% | Type: {r['exit_type']}")

print("\n=== BACKTEST TRADES LAST 5 ===")
for t in last5_bt:
    ret_pct = t['net_return'] * 100
    print(f"Time: {t['exit_time']} | Sym: {t['symbol']:<5} | Dir: {t['direction']:<5} | Entry: {t['entry_price']:.3f} | Exit: {t['exit_price']:.3f} | PnL%: {ret_pct:+.2f}% | Type: {t['exit_type']}")
