import sys
sys.path.insert(0, '/opt/xnlh')
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

db_path = find_db()
symbols = ['BTC', 'HYPE', 'ZEC']
engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, fee=0.0005, slippage=0.0001, pos_size=0.40)
ohlcv_raw, oi_raw = load_data(db_path, symbols, '2026-07-15', '2026-08-01')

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

df = pd.DataFrame(all_trades)
df = df[(df['entry_time'] >= pd.Timestamp('2026-07-24 00:00:00+0000')) & (df['exit_type'] != 'force_close')].copy()
df.sort_values(by='entry_time', inplace=True)

print("=== 7月24日~8月1日 回测引擎全量 26 笔交易逐笔明细表 ===")
print("-" * 90)
for idx, r in df.reset_index().iterrows():
    dir_str = "LONG (多)" if r['direction'] == 1 else "SHORT (空)"
    ret_pct = r['net_return'] * 100
    print(f"#{idx+1:02d} | 标的: {r['symbol']:<5} | 方向: {dir_str:<10} | 开仓: {str(r['entry_time'])[:16]} UTC | 平仓: {str(r['exit_time'])[:16]} UTC | 收益: {ret_pct:+.2f}% | 类型: {r['exit_type']}")
print("-" * 90)
