import sys
sys.path.insert(0, '/opt/xnlh')
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

db_path = find_db()
engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, fee=0.0005, slippage=0.0001, pos_size=0.40)
ohlcv_raw, oi_raw = load_data(db_path, ['HYPE'], '2026-07-28', '2026-08-02')

d6 = build_signal('HYPE', ohlcv_raw, oi_raw, 24, 20)
_, trades, _ = engine.run(d6, d6['signal'])

for t in trades:
    en_t = d6.index[t['entry_idx']]
    ex_t = d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1]
    if '2026-07-29' <= str(en_t)[:10] <= '2026-08-01':
        print(f"HYPE Trade: Entry={en_t} | Exit={ex_t} | Dir={t['direction']} | EntryPrice={t['entry_price']:.3f} | ExitPrice={t['exit_price']:.3f} | Return={t['net_return']*100:+.2f}% | ExitType={t['exit_type']}")
