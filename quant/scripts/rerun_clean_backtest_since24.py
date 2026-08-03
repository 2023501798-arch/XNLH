import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

# 1. 使用今天彻底修补后的全新 SLTPEngine 引擎全量重新运行 7月24日~8月2日 的回测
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
# 按开仓时间在 7月24日 之后过滤，并排除 force_close
df_bt_new = df_bt[(df_bt['entry_time'] >= pd.Timestamp('2026-07-24 00:00:00+0000')) & (df_bt['exit_type'] != 'force_close')].copy()
df_bt_new.sort_values(by='entry_time', inplace=True)

# 2. 从数据库提取实盘真实交易
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df_real = pd.read_sql_query("SELECT trade_id, ts, symbol, direction, entry_price, exit_price, entry_time, exit_time, exit_type, pnl, pnl_pct FROM trades WHERE exit_type != 'reconciliation' AND (ts >= '2026-07-24' OR entry_time >= '2026-07-24') ORDER BY ts ASC", conn)
conn.close()

print("="*100)
print("=== 用【今天最新修补完成的全新 SLTPEngine 引擎】重新重跑的 7月24日~8月2日 全量回测交易 ===")
print("="*100)

for idx, r in df_bt_new.reset_index().iterrows():
    dir_str = "LONG (多)" if r['direction'] == 1 else "SHORT (空)"
    ret_pct = r['net_return'] * 100
    print(f"【新回测交易 #{idx+1:02d}】")
    print(f"  标的: {r['symbol']:<5} | 方向: {dir_str:<10} | 离场类型: {r['exit_type']}")
    print(f"  开仓时间: UTC {str(r['entry_time'])[:19]}  (北京时间 {str(r['entry_time'] + pd.Timedelta(hours=8))[:19]})")
    print(f"  平仓时间: UTC {str(r['exit_time'])[:19]}  (北京时间 {str(r['exit_time'] + pd.Timedelta(hours=8))[:19]})")
    print(f"  成交价格: 入场价 {r['entry_price']:.3f} ➔ 出场价 {r['exit_price']:.3f} | 净收益率: {ret_pct:+.2f}%\n")

print("="*100)
print(f"新回测全量重跑完成！在 7月24日~8月2日 期间，全新修补引擎共生成 {len(df_bt_new)} 笔真正完结的交易。")
print("="*100)
