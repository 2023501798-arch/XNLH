#!/usr/bin/env python3
"""
全量回测 — 用全新 Futures K 线数据 (2020-01 ~ 2026-08)
BTC + ETH + ZEC, OI 因子 (oiv_chg_6h), RegimeGate 门控 (IC>0.10 AND activity>=1.452%)
PortfolioBacktestEngine (Kill Switch 已修复)

数据源: d:/XNLH/quant/data/alpha_os.db (Futures UM K 线 from data.binance.vision)
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/quant/data'
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

import sqlite3
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal

DB = 'd:/XNLH/quant/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516
INIT_CAP = 547.0

# 回测时段
START = '2020-01-01'
END   = '2026-08-13'

print("=" * 80)
print("  XNLH FULL BACKTEST — Futures K线 (2020-01 ~ 2026-08)")
print(f"  DB: {DB}")
print(f"  Factor: oiv_chg_6h (lookback=24, threshold=20)")
print(f"  Gate: IC>{IC_THRESHOLD} AND activity>={ACTIVITY_THRESHOLD}")
print(f"  Capital: ${INIT_CAP}, 1x, Kill Switch FIXED")
print(f"  Period: {START} -> {END}")
print("=" * 80)

# === 加载数据 ===
conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()
print(f"  DB rows: OHLCV={len(ohlcv_raw):,}, OI={len(oi_raw):,}")

start_ts = pd.Timestamp(START, tz='UTC')
end_ts = pd.Timestamp(END, tz='UTC')

# === 1. 逐标的门控回测 ===
print(f"\n{'='*80}")
print(f"  PART 1: Per-Symbol Gated Backtest")
print(f"{'='*80}")

SYMS = ['BTC', 'ETH', 'ZEC']
frames = {}

for sym in SYMS:
    print(f"\n{'='*80}")
    print(f"  {sym}")
    print(f"{'='*80}")

    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"  No data for {sym}")
        continue
    d6 = d6.copy()

    # IC + activity (与实盘 RegimeGate 完全一致)
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()

    # 滚动 7D IC (28 个 6H bar)
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0

    # RegimeGate: IC > 0.10 AND activity >= 1.452%
    signal_gated = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if signal_gated.iloc[i] != 0:
            ic = ic_7d.iloc[i]
            act = d6['activity'].iloc[i]
            if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                signal_gated.iloc[i] = 0

    d6['signal'] = signal_gated

    # 截取回测时段
    mask = (d6.index >= start_ts) & (d6.index < end_ts)
    d6_bt = d6[mask].copy()

    n_sig = int(d6_bt['signal'].ne(0).sum())
    n_long = int((d6_bt['signal'] == 1).sum())
    n_short = int((d6_bt['signal'] == -1).sum())
    print(f"  Period: {d6_bt.index[0].strftime('%Y-%m-%d')} -> {d6_bt.index[-1].strftime('%Y-%m-%d')} ({len(d6_bt)} bars)")
    print(f"  Gated signals: {n_sig} (LONG={n_long}, SHORT={n_short})")

    # IC 统计
    valid_ic = ic_7d[mask].dropna()
    if len(valid_ic) > 0:
        print(f"  IC: mean={valid_ic.mean():.4f}, median={valid_ic.median():.4f}, >0.10: {(valid_ic > 0.10).sum()}/{len(valid_ic)} ({(valid_ic > 0.10).sum()/len(valid_ic)*100:.1f}%)")

    # Activity 统计
    valid_act = d6_bt['activity'].dropna()
    if len(valid_act) > 0:
        print(f"  Activity: mean={valid_act.mean()*100:.3f}%, >=1.452%: {(valid_act >= ACTIVITY_THRESHOLD).sum()}/{len(valid_act)} ({(valid_act >= ACTIVITY_THRESHOLD).sum()/len(valid_act)*100:.1f}%)")

    # PortfolioBacktestEngine 单标的
    eng = PortfolioBacktestEngine(
        weights={sym: 1.0},
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
        stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
        max_hold_hours=24, bar_hours=6,
        max_positions=1, sweep_last_position=True, sweep_reserve=0.98,
        kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
        kill_switch_cooldown_bars=2, initial_capital=INIT_CAP,
    )

    res = eng.run({sym: d6_bt})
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

    avg_win = np.mean([t['capital_return'] for t in trades if t['capital_return'] > 0]) * 100 if wins > 0 else 0
    avg_loss = np.mean([t['capital_return'] for t in trades if t['capital_return'] <= 0]) * 100 if (n - wins) > 0 else 0

    print(f"\n  --- {sym} Results ---")
    print(f"  Trades: {n} ({wins}W / {n-wins}L)")
    print(f"  Win Rate: {wr:.1f}%")
    print(f"  Profit Factor: {pf:.2f}")
    print(f"  Avg Win: {avg_win:+.2f}%")
    print(f"  Avg Loss: {avg_loss:.2f}%")
    print(f"  Total Return: {ret_pct:+.1f}%")
    print(f"  Final Equity: ${equity.iloc[-1]:,.2f}")
    print(f"  MDD: {stats.get('MDD%', 0)}%")
    print(f"  Sharpe: {stats.get('Sharpe', 0)}")
    print(f"  Kill Switch: triggers={ks['triggers']}, halted_bars={ks['halted_bars']}")
    print(f"  Exit Types: {stats.get('ExitTypes', {})}")

    # Yearly breakdown
    yearly = {}
    for t in trades:
        ei = t.get('entry_idx', 0)
        if ei < len(equity):
            yr = str(equity.index[ei].year)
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

    print(f"\n  Yearly:")
    print(f"    {'Year':<6} {'Trades':>7} {'WR':>6} {'PF':>6} {'NetRet%':>10}")
    print(f"    " + "-" * 40)
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        wr_y = d['w'] / d['n'] * 100 if d['n'] > 0 else 0
        pf_y = d['gp'] / d['gl'] if d['gl'] > 0 else float('inf')
        print(f"    {yr:<6} {d['n']:>7} {wr_y:>5.1f}% {pf_y:>6.2f} {d['gp']-d['gl']:>+9.1f}%")

    # 保存带门控信号的 d6 用于组合回测
    frames[sym] = d6_bt

# === 2. 组合回测 (BTC + ETH + ZEC 等权 1/3) ===
print(f"\n{'='*80}")
print(f"  PART 2: Portfolio Backtest (BTC+ETH+ZEC equal weight 1/3)")
print(f"{'='*80}")

if len(frames) >= 2:
    # 组合回测需要 d6 只有 open/high/low/close/signal
    portfolio_frames = {}
    for sym, d6 in frames.items():
        pf_d = d6[['open', 'high', 'low', 'close', 'signal']].copy()
        portfolio_frames[sym] = pf_d
        print(f"  {sym}: {len(pf_d)} bars, {int(pf_d['signal'].ne(0).sum())} signal bars")

    eng = PortfolioBacktestEngine(
        weights={'BTC': 1/3, 'ETH': 1/3, 'ZEC': 1/3},
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
        stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
        max_hold_hours=24, bar_hours=6, bars_per_year=1460,
        max_positions=3, sweep_last_position=True, sweep_reserve=0.98,
        kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
        kill_switch_cooldown_bars=2, initial_capital=INIT_CAP,
    )

    res = eng.run(portfolio_frames)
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

    avg_win = np.mean([t['capital_return'] for t in trades if t['capital_return'] > 0]) * 100 if wins > 0 else 0
    avg_loss = np.mean([t['capital_return'] for t in trades if t['capital_return'] <= 0]) * 100 if (n - wins) > 0 else 0

    print(f"\n  --- Portfolio Results ---")
    print(f"  Trades: {n} ({wins}W / {n-wins}L)")
    print(f"  Win Rate: {wr:.1f}%")
    print(f"  Profit Factor: {pf:.2f}")
    print(f"  Avg Win: {avg_win:+.2f}%")
    print(f"  Avg Loss: {avg_loss:.2f}%")
    print(f"  Total Return: {ret_pct:+.1f}%")
    print(f"  Final Equity: ${equity.iloc[-1]:,.2f}")
    print(f"  Max Equity: ${equity.max():,.2f}")
    print(f"  Min Equity: ${equity.min():,.2f}")
    print(f"  MDD: {stats.get('MDD%', 0)}%")
    print(f"  Sharpe: {stats.get('Sharpe', 0)}")
    print(f"  CAGR: {stats.get('CAGR%', 0)}%")
    print(f"  Kill Switch: triggers={ks['triggers']}, halted_bars={ks['halted_bars']}")
    print(f"  Exit Types: {stats.get('ExitTypes', {})}")

    # Per-symbol
    print(f"\n  Per-symbol:")
    for sym in SYMS:
        st = [t for t in trades if t.get('symbol') == sym]
        if not st:
            continue
        sw = sum(1 for t in st if t.get('capital_return', 0) > 0)
        avg = np.mean([t.get('capital_return', 0) for t in st])
        print(f"    {sym}: {len(st)} trades, WR={sw/len(st)*100:.1f}%, avg_ret={avg*100:.2f}%")

    # Yearly
    yearly = {}
    for t in trades:
        ei = t.get('entry_idx', 0)
        if ei < len(equity):
            yr = str(equity.index[ei].year)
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

    print(f"\n  Yearly:")
    print(f"    {'Year':<6} {'Trades':>7} {'WR':>6} {'PF':>6} {'NetRet%':>10} {'Equity$':>14}")
    print(f"    " + "-" * 55)
    cap = INIT_CAP
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        wr_y = d['w'] / d['n'] * 100 if d['n'] > 0 else 0
        pf_y = d['gp'] / d['gl'] if d['gl'] > 0 else float('inf')
        yr_end = pd.Timestamp(f'{yr}-12-31', tz='UTC')
        eq_idx = equity.index.get_indexer([yr_end], method='nearest')[0]
        eq_val = equity.iloc[eq_idx] if eq_idx < len(equity) else equity.iloc[-1]
        print(f"    {yr:<6} {d['n']:>7} {wr_y:>5.1f}% {pf_y:>6.2f} {d['gp']-d['gl']:>+9.1f}% {eq_val:>13.2f}")

print(f"\n{'='*80}")
print("  BACKTEST COMPLETE.")
print(f"{'='*80}")
