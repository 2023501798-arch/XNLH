#!/usr/bin/env python3
"""
BTC & ETH 单标的 2021-01 ~ 2025-05 不间断复利回测
- SLTPEngine (单标的)
- PortfolioBacktestEngine (组合)
- $547 起步, 1x 杠杆, 无门控
"""
import os, sys, sqlite3
import pandas as pd, numpy as np

sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'
sys.stdout.reconfigure(encoding='utf-8')

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine
from backtest.portfolio_engine import PortfolioBacktestEngine

DB = 'd:/XNLH/data/alpha_os.db'
START = '2021-01-01'
END   = '2025-06-01'
INIT_CAP = 547.0

V18 = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6, bars_per_year=1460,
    pos_size=1.0, leverage=1.0,
)

print("=" * 80)
print(f"  BTC & ETH  2021-01 ~ 2025-05  不间断复利回测")
print(f"  Engine: SLTPEngine v1.2 (单标的) + PortfolioBacktestEngine (组合)")
print(f"  Capital: ${INIT_CAP}, 1x leverage, no gate")
print(f"  Factor: oiv_chg_6h (lookback=24, threshold=20)")
print("=" * 80)

conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest ORDER BY ts ASC", conn)
conn.close()

start_ts = pd.Timestamp(START, tz='UTC')
end_ts = pd.Timestamp(END, tz='UTC')

# ============================================================
# 1. Single-symbol SLTPEngine (BTC, ETH separately)
# ============================================================
print(f"\n{'='*80}")
print(f"  PART 1: Single-Symbol SLTPEngine (each symbol independently)")
print(f"{'='*80}")

engine = SLTPEngine(**V18)

for sym in ['BTC', 'ETH']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"\n  {sym}: No data")
        continue

    mask = (d6.index >= start_ts) & (d6.index < end_ts)
    d6_bt = d6[mask]
    if len(d6_bt) < 30:
        print(f"\n  {sym}: Only {len(d6_bt)} bars, skip")
        continue

    stats, trades, equity = engine.run(d6_bt, d6_bt['signal'])

    n = len(trades)
    wins = len([t for t in trades if t.get('capital_return', 0) > 0])
    wr = wins / n * 100 if n > 0 else 0
    gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
    gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
    pf = gp / gl if gl > 0 else float('inf')
    cap = INIT_CAP
    for t in sorted(trades, key=lambda x: x.get('exit_idx', 0)):
        cap *= (1 + t.get('capital_return', 0))
    ret = (cap / INIT_CAP - 1) * 100
    mdd = stats.get('MDD%', 0)
    sharpe = stats.get('Sharpe', 0)
    ann_ret = stats.get('AnnRet%', 0)

    n_sig = int(d6_bt['signal'].ne(0).sum())
    exit_types = stats.get('ExitTypes', {})

    print(f"\n  --- {sym} ---")
    print(f"  Period: {d6_bt.index[0].strftime('%Y-%m-%d')} -> {d6_bt.index[-1].strftime('%Y-%m-%d')} ({len(d6_bt)} bars)")
    print(f"  Signal bars: {n_sig}")
    print(f"  Trades: {n} ({wins}W / {n-wins}L)")
    print(f"  Win Rate: {wr:.1f}%")
    print(f"  Profit Factor: {pf:.2f}")
    print(f"  Total Return: {ret:+.1f}%")
    print(f"  Final Capital: ${cap:,.2f}")
    print(f"  AnnRet: {ann_ret}%")
    print(f"  MDD: {mdd}%")
    print(f"  Sharpe: {sharpe}")
    print(f"  Exit Types: {exit_types}")

    # Yearly breakdown
    yearly = {}
    for t in trades:
        ei = t.get('entry_idx', 0)
        if ei < len(d6_bt):
            ts = d6_bt.index[ei]
            yr = str(ts.year)
        else:
            yr = '?'
        if yr not in yearly:
            yearly[yr] = {'n': 0, 'w': 0, 'ret': 0.0, 'gp': 0.0, 'gl': 0.0}
        yearly[yr]['n'] += 1
        cr = t.get('capital_return', 0)
        if cr > 0:
            yearly[yr]['w'] += 1
            yearly[yr]['gp'] += cr
        else:
            yearly[yr]['gl'] += abs(cr)

    print(f"\n  Yearly:")
    print(f"    {'Year':<6} {'Trades':>7} {'WR':>6} {'PF':>6} {'Return%':>10}")
    print(f"    " + "-" * 40)
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        wr_y = d['w'] / d['n'] * 100 if d['n'] > 0 else 0
        pf_y = d['gp'] / d['gl'] if d['gl'] > 0 else float('inf')
        print(f"    {yr:<6} {d['n']:>7} {wr_y:>5.1f}% {pf_y:>6.2f} {d['gp']-d['gl']:>+9.1f}%")

# ============================================================
# 2. Portfolio (BTC+ETH combined)
# ============================================================
print(f"\n{'='*80}")
print(f"  PART 2: Portfolio BTC+ETH (PortfolioBacktestEngine)")
print(f"{'='*80}")

frames = {}
for sym in ['BTC', 'ETH']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    mask = (d6.index >= start_ts) & (d6.index < end_ts)
    d6_bt = d6[mask]
    if len(d6_bt) < 30:
        continue
    frames[sym] = d6_bt
    n_sig = int(d6_bt['signal'].ne(0).sum())
    print(f"  {sym}: {len(d6_bt)} bars, {n_sig} signal bars")

if len(frames) >= 2:
    eng = PortfolioBacktestEngine(
        weights={'BTC': 0.5, 'ETH': 0.5},
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        initial_capital=INIT_CAP,
    )
    res = eng.run(frames)
    stats = res['stats']
    trades = res['trades']
    equity = res['equity']
    ks = res['kill_switch']

    n = len(trades)
    wins = len([t for t in trades if t.get('capital_return', 0) > 0])
    wr = wins / n * 100 if n > 0 else 0
    gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
    gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
    pf = gp / gl if gl > 0 else float('inf')
    ret_pct = (equity.iloc[-1] / INIT_CAP - 1) * 100

    print(f"\n  --- Portfolio Stats ---")
    for k, v in stats.items():
        if k != 'ExitTypes':
            print(f"    {k}: {v}")
    if 'ExitTypes' in stats:
        print(f"    ExitTypes: {stats['ExitTypes']}")
    print(f"\n  Kill Switch: triggers={ks['triggers']}, halted_bars={ks['halted_bars']}")
    print(f"  Equity: ${equity.iloc[0]:.2f} -> ${equity.iloc[-1]:.2f}")
    print(f"  Total Return: {ret_pct:+.1f}%")
    print(f"  Max Equity: ${equity.max():.2f}, Min Equity: ${equity.min():.2f}")
    print(f"  Trades: {n}, WR={wr:.1f}%, PF={pf:.2f}")

    # Per symbol
    print(f"\n  Per-symbol:")
    for sym in ['BTC', 'ETH']:
        st = [t for t in trades if t.get('symbol') == sym]
        if not st:
            print(f"    {sym}: 0 trades")
            continue
        sw = len([t for t in st if t.get('capital_return', 0) > 0])
        avg = np.mean([t.get('net_return', 0) for t in st])
        print(f"    {sym}: {len(st)} trades, WR={sw/len(st)*100:.1f}%, avg_net={avg*100:.2f}%")

    # Yearly
    print(f"\n  Yearly:")
    print(f"    {'Year':<6} {'Trades':>7} {'WR':>6} {'PF':>6} {'Return%':>10} {'Equity$':>12}")
    print(f"    " + "-" * 55)
    yearly = {}
    for t in trades:
        ei = t.get('entry_idx', 0)
        ts_val = equity.index[ei] if ei < len(equity) else None
        if ts_val is not None:
            yr = str(ts_val.year)
        else:
            yr = '?'
        if yr not in yearly:
            yearly[yr] = {'n': 0, 'w': 0, 'gp': 0.0, 'gl': 0.0}
        yearly[yr]['n'] += 1
        cr = t.get('capital_return', 0)
        if cr > 0:
            yearly[yr]['w'] += 1
            yearly[yr]['gp'] += cr
        else:
            yearly[yr]['gl'] += abs(cr)
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        wr_y = d['w'] / d['n'] * 100 if d['n'] > 0 else 0
        pf_y = d['gp'] / d['gl'] if d['gl'] > 0 else float('inf')
        yr_end = pd.Timestamp(f'{yr}-12-31', tz='UTC')
        eq_idx = equity.index.get_indexer([yr_end], method='nearest')[0]
        eq_val = equity.iloc[eq_idx] if eq_idx < len(equity) else equity.iloc[-1]
        print(f"    {yr:<6} {d['n']:>7} {wr_y:>5.1f}% {pf_y:>6.2f} {d['gp']-d['gl']:>+9.1f}% {eq_val:>11.2f}")

print(f"\n{'='*80}")
print("  DONE.")
