#!/usr/bin/env python3
"""
BTC & ETH 单标的 2022-01 ~ 2025-05 带门控回测
用 quant/data/alpha_os.db (61.6MB) — 与 run_strict_bear_market_2022.py 同源
逻辑与 run_full_backtest.py (2025.5-2026.7) 完全一致:
  - RegimeGate 门控 (IC>0.10 AND activity>=1.452%)
  - PortfolioBacktestEngine (Kill Switch 已修复)
  - $547, 1x, 无中断连续复利
  - 单标的 weight=1.0
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/quant/data'
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3, pandas as pd, numpy as np
from scipy.stats import spearmanr
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal

# 用 quant/data/ 的那个 DB (61.6MB)
DB = 'd:/XNLH/quant/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516
START = '2022-01-01'
END   = '2025-06-01'
INIT_CAP = 547.0

print("=" * 80)
print(f"  BTC & ETH  2022-01 ~ 2025-05  RegimeGate + PortfolioBacktestEngine")
print(f"  DB: {DB}")
print(f"  Gate: IC>{IC_THRESHOLD} AND activity>={ACTIVITY_THRESHOLD}")
print(f"  Capital: ${INIT_CAP}, 1x, Kill Switch FIXED")
print("=" * 80)

conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

print(f"  DB rows: OHLCV={len(ohlcv_raw)}, OI={len(oi_raw)}")

start_ts = pd.Timestamp(START, tz='UTC')
end_ts = pd.Timestamp(END, tz='UTC')

for sym in ['BTC', 'ETH']:
    print(f"\n{'='*80}")
    print(f"  {sym}")
    print(f"{'='*80}")

    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"  No data")
        continue
    d6 = d6.copy()

    # IC + activity (与 run_full_backtest.py 完全一致)
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()

    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0

    # Gate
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
    print(f"  Period: {d6_bt.index[0].strftime('%Y-%m-%d')} -> {d6_bt.index[-1].strftime('%Y-%m-%d')} ({len(d6_bt)} bars)")
    print(f"  Gated signal bars: {n_sig}")
    print(f"  LONG={int((d6_bt['signal']==1).sum())} SHORT={int((d6_bt['signal']==-1).sum())}")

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

    print(f"\n  Trades: {n} ({wins}W / {n-wins}L)")
    print(f"  Win Rate: {wr:.1f}%")
    print(f"  Profit Factor: {pf:.2f}")
    print(f"  Avg Win: {avg_win:+.2f}%")
    print(f"  Avg Loss: {avg_loss:.2f}%")
    print(f"  Total Return: {ret_pct:+.1f}%")
    print(f"  Final Equity: ${equity.iloc[-1]:,.2f}")
    print(f"  Max Equity: ${equity.max():,.2f}")
    print(f"  Min Equity: ${equity.min():.2f}")
    print(f"  MDD: {stats.get('MDD%', 0)}%")
    print(f"  Sharpe: {stats.get('Sharpe', 0)}")
    print(f"  Kill Switch: triggers={ks['triggers']}, halted_bars={ks['halted_bars']}")
    print(f"  Exit Types: {stats.get('ExitTypes', {})}")

    # Yearly
    yearly = {}
    for t in trades:
        ei = t.get('entry_idx', 0)
        if ei < len(equity):
            yr = str(equity.index[ei].year)
        else:
            yr = '?'
        if yr not in yearly:
            yearly[yr] = {'n':0, 'w':0, 'gp':0.0, 'gl':0.0}
        yearly[yr]['n'] += 1
        cr = t.get('capital_return', 0)
        if cr > 0:
            yearly[yr]['w'] += 1
            yearly[yr]['gp'] += cr
        else:
            yearly[yr]['gl'] += abs(cr)

    print(f"\n  Yearly:")
    print(f"    {'Year':<6} {'Trades':>7} {'WR':>6} {'PF':>6} {'NetRet%':>10} {'Equity$':>14}")
    print(f"    " + "-" * 50)
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        wr_y = d['w']/d['n']*100 if d['n'] > 0 else 0
        pf_y = d['gp']/d['gl'] if d['gl'] > 0 else float('inf')
        yr_end = pd.Timestamp(f'{yr}-12-31', tz='UTC')
        eq_idx = equity.index.get_indexer([yr_end], method='nearest')[0]
        eq_val = equity.iloc[eq_idx] if eq_idx < len(equity) else equity.iloc[-1]
        print(f"    {yr:<6} {d['n']:>7} {wr_y:>5.1f}% {pf_y:>6.2f} {d['gp']-d['gl']:>+9.1f}% {eq_val:>13.2f}")

print(f"\n{'='*80}")
print("  DONE.")
