"""三标的 1H 正统回测对比: SNDK / SPCX / SOXL (币安源, 全量期 + 07-01 干净窗口)"""
import sys, sqlite3
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from quant.backtest.engine import SLTPEngine
from quant.trading.signal_builder import build_dual_mode_opening_signal

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')

# P0-FIX (2026-08-16): take_profit 对齐实盘 strategy_config (0.15 = 15% 硬止盈)
# 旧值 0.99 等于关闭, 与实盘 TP=0.15 口径不一致
ENGINE_KW = dict(
    fixed_sl=0.03, trailing_sl=0.015, take_profit=0.15,
    pos_size=1.0, leverage=2.0,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0003, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold=3, bar_hours=1.0, bars_per_year=8760,
    reentry_block=True)

WINDOWS = [('全量', None), ('干净窗口', '2026-07-01')]


def run_one(sym, start=None):
    raw = pd.read_sql(
        f"SELECT * FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", con)
    if start:
        raw = raw[raw['ts'] >= start].reset_index(drop=True)
    df_sig = build_dual_mode_opening_signal(sym, raw, hold_hours=3)
    d = df_sig.set_index('ts')
    engine = SLTPEngine(**ENGINE_KW)
    stats, trades, eq = engine.run(d, d['signal'], sl_prices=d['sl_price'])
    bh = (raw['close'].iloc[-1] / raw['close'].iloc[0] - 1) * 100
    t = pd.DataFrame(trades)
    monthly = None
    if len(t):
        t['ts'] = [d.index[i] for i in t['entry_idx']]
        t['ret%'] = t['return'] * 100
        monthly = t.groupby(t['ts'].dt.strftime('%Y-%m'))['ret%'].agg(['count', 'sum'])
    return stats, t, eq, bh, monthly, d


print('=' * 100)
print('  三标的 1H 正统对比 | 币安源 | hold=3h | 2x 全成本 | reentry_block | 动态SL 0.3%/硬SL 3%/TS 1.5%')
print('=' * 100)

store = {}
for sym in ['SNDK', 'SPCX', 'SOXL']:
    for wname, start in WINDOWS:
        stats, t, eq, bh, monthly, d = run_one(sym, start)
        store[(sym, wname)] = (eq, bh, t)
        rng = f"{d.index[0].date()} ~ {d.index[-1].date()}"
        print(f'\n── {sym} [{wname}] {rng} ({len(d)} bars)')
        print(f'   Trades {stats["Trades"]:3d} | WR {stats["WR%"]:5.1f}% | PF {stats["PF"]:5.2f} | '
              f'Ret {stats["TotalRet%"]:7.2f}% | B&H {bh:7.1f}% | MDD {stats["MDD%"]:6.1f}% | '
              f'Sharpe {stats["Sharpe"]:5.2f} | AvgW {stats["AvgWin%"]:.2f}% AvgL {stats["AvgLoss%"]:.2f}%')
        print(f'   Exit: {stats["ExitTypes"]}')
        if monthly is not None:
            print('   按月: ' + '  '.join(
                f'{m}[{r["count"]}笔 {r["sum"]:+.1f}%]' for m, r in monthly.iterrows()))

# 07-01 干净窗口组合 (SNDK 75% + SPCX 25%)
print('\n' + '=' * 100)
print('  组合模拟 (干净窗口 07-01 起): SNDK 75% + SPCX 25% (等bar逐K线收益加权)')
print('=' * 100)
eq_s, bh_s, _ = store[('SNDK', '干净窗口')]
eq_p, bh_p, _ = store[('SPCX', '干净窗口')]
idx = eq_s.index.intersection(eq_p.index)
comb = 0.75 * eq_s.reindex(idx).ffill() + 0.25 * eq_p.reindex(idx).ffill()
ret = (comb.iloc[-1] - 1) * 100
mdd = ((comb / comb.cummax() - 1).min()) * 100
print(f'   组合收益 {ret:+.2f}% | MDD {mdd:.1f}% | (SNDK 单体 {eq_s.iloc[-1]*100-100:+.2f}%, SPCX 单体 {eq_p.iloc[-1]*100-100:+.2f}%)')
con.close()
