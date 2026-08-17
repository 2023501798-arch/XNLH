"""
t5-5 稳健性验证三合一
====================
a) 扩样本: SNDK 全量(131天) + SPCX 全量(87天) + MU/SOXL 交叉对照
b) hold 1h/2h/3h 扫描
c) wick/body ±敏感性扫描 (wick 0.30~0.46, body 0.45~0.65)

数据源: alpha_os.db (SNDK, SPCX) + semiconductor_data.db (MU, SOXL)
信号:   trading.signal_builder.build_dual_mode_opening_signal (物理同源)
引擎:   backtest.engine.SLTPEngine (冻结参数)
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np
from backtest.engine import SLTPEngine
from trading.signal_builder import build_dual_mode_opening_signal

# ============================================================
# 数据加载
# ============================================================
conn1 = sqlite3.connect('d:/XNLH/data/alpha_os.db')
ohlcv_main = pd.read_sql("SELECT * FROM ohlcv_1h", conn1)
conn1.close()

conn2 = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
mu_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='MU'", conn2)
soxl_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='SOXL'", conn2)
conn2.close()

print("数据加载完成:")
for sym, raw in [('SNDK', ohlcv_main), ('SPCX', ohlcv_main), ('MU', mu_raw), ('SOXL', soxl_raw)]:
    sub = raw[raw['symbol'] == sym] if 'symbol' in raw.columns else raw
    print(f"  {sym}: {len(sub)} bars")

# ============================================================
# 冻结引擎参数
# ============================================================
def make_engine(hold_bars=3):
    return SLTPEngine(
        fixed_sl=0.03, trailing_sl=0.015, take_profit=0.99,
        pos_size=1.0, leverage=2.0,
        fee_taker=0.0005, fee_maker=0.0002,
        slippage=0.0003, stop_slippage_mult=3.0,
        funding_rate_per_8h=0.0001,
        max_hold=hold_bars, bar_hours=1.0, bars_per_year=8760,
        reentry_block=True
    )

def run_backtest(sym, raw_df, hold_hours=3, wick=0.38, body=0.55, label=''):
    """单标的单参数组合回测"""
    df = build_dual_mode_opening_signal(sym, raw_df, hold_hours=hold_hours,
                                         wick_threshold=wick, body_threshold=body)
    if df is None or df.empty:
        return None
    df = df.set_index('ts').sort_index()
    engine = make_engine(hold_bars=hold_hours)
    stats, trades, equity = engine.run(df, df['signal'].astype(int), sl_prices=df['sl_price'])
    bh = (df['close'].iloc[-1] / df['close'].iloc[0] - 1) * 100
    return {
        'sym': sym, 'label': label,
        'trades': stats['Trades'], 'wr': stats['WR%'], 'pf': stats['PF'],
        'ret': stats['TotalRet%'], 'mdd': stats['MDD%'], 'sharpe': stats['Sharpe'],
        'bh': bh, 'excess': stats['TotalRet%'] - bh,
        'exit_types': stats.get('ExitTypes', {}),
    }

# ============================================================
# t5-5a: 扩样本全量回测
# ============================================================
print(f"\n{'='*90}")
print(f"  t5-5a: 扩样本全量回测 (SNDK 131天 + SPCX 87天 + MU/SOXL 对照)")
print(f"{'='*90}")

DATA_SOURCES = {
    'SNDK': ohlcv_main,
    'SPCX': ohlcv_main,
    'MU':   mu_raw,
    'SOXL': soxl_raw,
}

print(f"\n  {'标的':<6} {'天数':>5} {'笔数':>4} {'胜率':>6} {'PF':>6} {'收益%':>8} {'MDD%':>8} {'Sharpe':>7} {'B&H%':>8} {'超额%':>8}")
print("  " + "-" * 80)

results_a = {}
for sym, raw in DATA_SOURCES.items():
    r = run_backtest(sym, raw, hold_hours=3, wick=0.38, body=0.55, label='frozen')
    if r:
        # 估算天数
        df_temp = raw[raw['symbol'] == sym] if 'symbol' in raw.columns else raw
        days = len(df_temp) // 24
        print(f"  {sym:<6} {days:>5} {r['trades']:>4} {r['wr']:>5.1f}% {r['pf']:>6.2f} {r['ret']:>+7.2f} {r['mdd']:>7.2f}% {r['sharpe']:>7.2f} {r['bh']:>+7.2f} {r['excess']:>+7.2f}")
        results_a[sym] = r

# SNDK + SPCX 按月
print(f"\n  --- SNDK + SPCX 按月 (权重 75/25) ---")
all_trades_monthly = []
for sym in ['SNDK', 'SPCX']:
    df = build_dual_mode_opening_signal(sym, ohlcv_main, hold_hours=3, wick_threshold=0.38, body_threshold=0.55)
    df = df.set_index('ts').sort_index()
    engine = make_engine(hold_bars=3)
    stats, trades, equity = engine.run(df, df['signal'].astype(int), sl_prices=df['sl_price'])
    w = 0.75 if sym == 'SNDK' else 0.25
    for t in trades:
        entry_ts = df.index[t['entry_idx']]
        all_trades_monthly.append({
            'month': pd.to_datetime(entry_ts, utc=True).strftime('%Y-%m'),
            'ret': t['capital_return'] * w,
            'sym': sym,
        })

mt = pd.DataFrame(all_trades_monthly)
if not mt.empty:
    print(f"  {'月份':<8} {'笔数':>4} {'胜率':>6} {'组合收益%':>10}")
    print("  " + "-" * 35)
    for month, group in mt.groupby('month'):
        mn = len(group)
        mw = len(group[group['ret'] > 0])
        mr = sum(group['ret']) * 100
        print(f"  {month:<8} {mn:>4} {mw/mn*100:>5.1f}% {mr:>9.2f}%")

# ============================================================
# t5-5b: hold 1h/2h/3h 扫描
# ============================================================
print(f"\n{'='*90}")
print(f"  t5-5b: hold 参数扫描 (1h / 2h / 3h)")
print(f"{'='*90}")

print(f"\n  {'标的':<6} {'hold':>4} {'笔数':>4} {'胜率':>6} {'PF':>6} {'收益%':>8} {'MDD%':>8} {'Sharpe':>7} {'B&H%':>8}")
print("  " + "-" * 70)

for sym in ['SNDK', 'SPCX', 'MU', 'SOXL']:
    raw = DATA_SOURCES[sym]
    bh = None
    for hold in [1, 2, 3]:
        r = run_backtest(sym, raw, hold_hours=hold, wick=0.38, body=0.55, label=f'hold={hold}')
        if r:
            if bh is None:
                bh = r['bh']
            print(f"  {sym:<6} {hold:>3}h {r['trades']:>4} {r['wr']:>5.1f}% {r['pf']:>6.2f} {r['ret']:>+7.2f} {r['mdd']:>7.2f}% {r['sharpe']:>7.2f} {bh:>+7.2f}")
    print()

# ============================================================
# t5-5c: wick/body ±敏感性扫描
# ============================================================
print(f"\n{'='*90}")
print(f"  t5-5c: wick/body ±敏感性扫描")
print(f"{'='*90}")

WICKS = [0.30, 0.34, 0.38, 0.42, 0.46]
BODIES = [0.45, 0.50, 0.55, 0.60, 0.65]

for sym in ['SNDK', 'SPCX']:
    raw = DATA_SOURCES[sym]
    print(f"\n  --- {sym} wick 扫描 (body=0.55 固定, hold=3h) ---")
    print(f"  {'wick':>6} {'笔数':>4} {'胜率':>6} {'PF':>6} {'收益%':>8} {'MDD%':>8} {'Sharpe':>7}")
    print("  " + "-" * 55)
    for w in WICKS:
        r = run_backtest(sym, raw, hold_hours=3, wick=w, body=0.55, label=f'w={w}')
        if r:
            print(f"  {w:>5.2f}  {r['trades']:>4} {r['wr']:>5.1f}% {r['pf']:>6.2f} {r['ret']:>+7.2f} {r['mdd']:>7.2f}% {r['sharpe']:>7.2f}")

    print(f"\n  --- {sym} body 扫描 (wick=0.38 固定, hold=3h) ---")
    print(f"  {'body':>6} {'笔数':>4} {'胜率':>6} {'PF':>6} {'收益%':>8} {'MDD%':>8} {'Sharpe':>7}")
    print("  " + "-" * 55)
    for b in BODIES:
        r = run_backtest(sym, raw, hold_hours=3, wick=0.38, body=b, label=f'b={b}')
        if r:
            print(f"  {b:>5.2f}  {r['trades']:>4} {r['wr']:>5.1f}% {r['pf']:>6.2f} {r['ret']:>+7.2f} {r['mdd']:>7.2f}% {r['sharpe']:>7.2f}")

# ============================================================
# 交叉热力图: wick × body (SNDK)
# ============================================================
print(f"\n  --- SNDK wick × body 热力图 (收益%) ---")
print(f"  {'wick\\body':>10}", end='')
for b in BODIES:
    print(f"  {b:>6.2f}", end='')
print()
print("  " + "-" * 50)
for w in WICKS:
    print(f"  {w:>9.2f} ", end='')
    for b in BODIES:
        r = run_backtest('SNDK', ohlcv_main, hold_hours=3, wick=w, body=b)
        if r:
            print(f"  {r['ret']:>+6.1f}", end='')
        else:
            print(f"  {'N/A':>6}", end='')
    print()

print(f"\n  --- SNDK wick × body 热力图 (PF) ---")
print(f"  {'wick\\body':>10}", end='')
for b in BODIES:
    print(f"  {b:>6.2f}", end='')
print()
print("  " + "-" * 50)
for w in WICKS:
    print(f"  {w:>9.2f} ", end='')
    for b in BODIES:
        r = run_backtest('SNDK', ohlcv_main, hold_hours=3, wick=w, body=b)
        if r:
            print(f"  {r['pf']:>6.2f}", end='')
        else:
            print(f"  {'N/A':>6}", end='')
    print()

print(f"\n{'='*90}")
print("  t5-5 全部完成")
print(f"{'='*90}")
