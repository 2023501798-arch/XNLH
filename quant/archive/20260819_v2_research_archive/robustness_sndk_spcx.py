"""SNDK/SPCX 参数稳健性扫描: hold × wick × body 双窗口
- W1 干净窗口 2026-07-01 起 (与颗粒度终审同口径)
- W2 扩展窗口 2026-06-01 起 (纳入6月样本; SPCX 5/21上市, 6月起已过上市初期)
"""
import sys, sqlite3, itertools
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from quant.backtest.engine import SLTPEngine
from quant.trading.signal_builder import build_dual_mode_opening_signal

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
RAW = {s: pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE symbol='{s}' ORDER BY ts", con)
       for s in ['SNDK', 'SPCX']}
con.close()

WINDOWS = {'W1_0701': '2026-07-01', 'W2_0601': '2026-06-01'}
HOLDS = [1, 2, 3]
WICKS = [0.33, 0.38, 0.43]
BODYS = [0.50, 0.55, 0.60]

rows = []
for sym in ['SNDK', 'SPCX']:
    for wname, start in WINDOWS.items():
        raw = RAW[sym]
        raw = raw[raw['ts'] >= start].reset_index(drop=True)
        for hold, wick, body in itertools.product(HOLDS, WICKS, BODYS):
            df_sig = build_dual_mode_opening_signal(
                sym, raw, hold_hours=hold,
                wick_threshold=wick, body_threshold=body)
            d = df_sig.set_index('ts')
            # P0-FIX (2026-08-16): 对齐实盘 strategy_config (TP=0.15, max_hold=3)
            engine = SLTPEngine(
                fixed_sl=0.03, trailing_sl=0.015, take_profit=0.15,
                pos_size=1.0, leverage=2.0,
                fee_taker=0.0005, fee_maker=0.0002,
                slippage=0.0003, stop_slippage_mult=3.0,
                funding_rate_per_8h=0.0001,
                max_hold=hold, bar_hours=1.0, bars_per_year=8760,
                reentry_block=True)
            stats, trades, eq = engine.run(d, d['signal'], sl_prices=d['sl_price'])
            rows.append(dict(sym=sym, win=wname, hold=hold, wick=wick, body=body,
                             trades=stats['Trades'], wr=stats['WR%'], pf=stats['PF'],
                             ret=stats['TotalRet%'], mdd=stats['MDD%'],
                             sharpe=stats['Sharpe']))

df = pd.DataFrame(rows)
df.to_csv('d:/XNLH/quant/research/robustness_sndk_spcx_results.csv', index=False)

pd.set_option('display.width', 200)

# ── 1. hold 敏感性 (基准 wick=0.38, body=0.55) ──
print('=' * 100)
print('  1) HOLD 敏感性 (wick=0.38, body=0.55)')
print('=' * 100)
base = df[(df.wick == 0.38) & (df.body == 0.55)]
for sym in ['SNDK', 'SPCX']:
    print(f'\n  {sym}:')
    t = base[base.sym == sym].pivot_table(index='win', columns='hold',
                                          values=['ret', 'pf', 'wr', 'mdd', 'trades'])
    print(t.round(2).to_string())

# ── 2. 阈值敏感性 (hold=3) ──
print('\n' + '=' * 100)
print('  2) 阈值敏感性 (hold=3h) — 收益% 矩阵')
print('=' * 100)
h3 = df[df.hold == 3]
for sym in ['SNDK', 'SPCX']:
    for wname in WINDOWS:
        sub = h3[(h3.sym == sym) & (h3.win == wname)]
        t = sub.pivot_table(index='wick', columns='body', values='ret')
        print(f'\n  {sym} {wname}  Ret%:')
        print(t.round(1).to_string())
        t2 = sub.pivot_table(index='wick', columns='body', values='pf')
        print(f'  {sym} {wname}  PF:')
        print(t2.round(2).to_string())

# ── 3. 基准邻域平原检查 (hold=3 中心 ±1档) ──
print('\n' + '=' * 100)
print('  3) 基准参数邻域 (hold∈{2,3}, wick∈{0.33,0.38,0.43}, body∈{0.50,0.55,0.60}) 稳健性')
print('=' * 100)
for sym in ['SNDK', 'SPCX']:
    for wname in WINDOWS:
        sub = df[(df.sym == sym) & (df.win == wname) &
                 (df.hold.isin([2, 3]))]
        print(f'\n  {sym} {wname}: n={len(sub)}')
        print(f'    Ret:  min {sub.ret.min():+.1f}%  median {sub.ret.median():+.1f}%  '
              f'max {sub.ret.max():+.1f}%  | 负收益 {int((sub.ret < 0).sum())}/{len(sub)}')
        print(f'    PF:   min {sub.pf.min():.2f}  median {sub.pf.median():.2f}  max {sub.pf.max():.2f}  | PF<1 {int((sub.pf < 1).sum())}/{len(sub)}')
