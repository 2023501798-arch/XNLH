"""SPCX 1H 正统全量重跑 (2026-06-16 起, 60 天)"""
import sys, sqlite3
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from quant.backtest.engine import SLTPEngine
from quant.trading.signal_builder import build_dual_mode_opening_signal

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='SPCX' ORDER BY ts", con)
con.close()

engine = SLTPEngine(
    fixed_sl=0.03, trailing_sl=0.015, take_profit=0.99,
    pos_size=1.0, leverage=2.0,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0003, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold=3 + 2, bar_hours=1.0, bars_per_year=8760,
    reentry_block=True)

df_sig = build_dual_mode_opening_signal('SPCX', raw, hold_hours=3)
d = df_sig.set_index('ts')
stats, trades, eq = engine.run(d, d['signal'], sl_prices=d['sl_price'])

print('=' * 90)
print('  SPCX 1H 正统 (币安源) | 2026-05-21 .. 2026-08-14 (86天) | hold=3h | reentry_block=True')
print('=' * 90)
for k in ['Trades', 'WR%', 'PF', 'TotalRet%', 'MDD%', 'Sharpe', 'Calmar',
          'AvgWin%', 'AvgLoss%', 'AvgHold', 'ExitTypes', 'discrepancy']:
    print(f'    {k:14s}: {stats[k]}')

t = pd.DataFrame(trades)
if len(t):
    t['dir'] = t['direction'].map({1: 'LONG', -1: 'SHORT'})
    t['ts'] = [d.index[i] for i in t['entry_idx']]
    t['date'] = pd.to_datetime(t['ts']).dt.date
    t['ret%'] = t['return'] * 100
    print('\n  逐笔:')
    print(t[['ts', 'dir', 'exit_type', 'ret%']].round(2).to_string(index=False))
    m = t.groupby(t['ts'].dt.strftime('%Y-%m'))['ret%'].agg(['count', 'sum']).round(2)
    print('\n  按月:')
    print(m.to_string())
