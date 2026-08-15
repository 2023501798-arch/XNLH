"""
全标的回测 — 用 D:/XNLH/data/alpha_os.db
BTC + ETH + ZEC + HYPE 逐标的 + 组合
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

import sqlite3
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal

DB = 'D:/XNLH/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516
INIT_CAP = 547.0

print('=' * 74)
print(f'  全标的回测 — DB: {DB}')
print(f'  Gate: IC>{IC_THRESHOLD} AND activity>={ACTIVITY_THRESHOLD}')
print('=' * 74)

conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()
print(f'  OHLCV={len(ohlcv_raw):,}, OI={len(oi_raw):,}')

frames = {}

for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    print(f'\n{"="*74}')
    print(f'  {sym}')
    print(f'{"="*74}')

    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f'  No data')
        continue
    d6 = d6.copy()
    print(f'  bars: {len(d6)} | {d6.index[0]} -> {d6.index[-1]}')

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

    signal_gated = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if signal_gated.iloc[i] != 0:
            ic = ic_7d.iloc[i]
            act = d6['activity'].iloc[i]
            if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                signal_gated.iloc[i] = 0

    d6['signal'] = signal_gated
    n_sig = int(d6['signal'].ne(0).sum())
    print(f'  Gated signals: {n_sig}')

    valid_ic = ic_7d.dropna()
    if len(valid_ic) > 0:
        print(f'  IC: mean={valid_ic.mean():.4f}, >0.10: {(valid_ic > 0.10).sum()}/{len(valid_ic)} ({(valid_ic > 0.10).sum()/len(valid_ic)*100:.1f}%)')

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

    res = eng.run({sym: d6})
    trades = res['trades']
    equity = res['equity']
    ks = res['kill_switch']
    stats = res['stats']

    n = len(trades)
    wins = len([t for t in trades if t.get('capital_return', 0) > 0])
    wr = wins / n * 100 if n > 0 else 0
    gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
    gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
    pf = gp / gl if gl > 0 else float('inf')
    ret = (equity.iloc[-1] / INIT_CAP - 1) * 100

    print(f'  Trades: {n} ({wins}W/{n-wins}L)')
    print(f'  WR: {wr:.1f}%  PF: {pf:.2f}  Ret: {ret:+.1f}%')
    print(f'  Equity: ${equity.iloc[-1]:,.2f}  MDD: {stats.get("MDD%",0)}%  Sharpe: {stats.get("Sharpe",0)}')
    print(f'  KS: triggers={ks["triggers"]} halted={ks["halted_bars"]}bars')

    # 年度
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

    print(f'  Yearly:')
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        wr_y = d['w'] / d['n'] * 100 if d['n'] > 0 else 0
        pf_y = d['gp'] / d['gl'] if d['gl'] > 0 else float('inf')
        print(f'    {yr}: {d["n"]}t WR={wr_y:.1f}% PF={pf_y:.2f} ret={d["gp"]-d["gl"]:+.2f}%')

    # 保存用于组合
    frames[sym] = d6[['open', 'high', 'low', 'close', 'signal']].copy()

# === 组合回测 ===
if len(frames) >= 2:
    print(f'\n{"="*74}')
    print(f'  组合回测 (等权1/3)')
    print(f'{"="*74}')

    # 只用 HYPE 有数据的时段 (2025-06起)
    hype_start = frames['HYPE'].index[0] if 'HYPE' in frames else pd.Timestamp('2025-06-01', tz='UTC')
    portfolio_frames = {}
    for sym, d6 in frames.items():
        mask = d6.index >= hype_start
        portfolio_frames[sym] = d6[mask].copy()
        print(f'  {sym}: {len(portfolio_frames[sym])} bars, {int(portfolio_frames[sym]["signal"].ne(0).sum())} signals')

    # 三标的组合
    combo_syms = [s for s in ['HYPE', 'ZEC', 'ETH'] if s in portfolio_frames]
    if len(combo_syms) >= 2:
        weights = {s: 1/len(combo_syms) for s in combo_syms}
        combo_frames = {s: portfolio_frames[s] for s in combo_syms}

        eng = PortfolioBacktestEngine(
            weights=weights,
            fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
            fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
            stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
            max_hold_hours=24, bar_hours=6, bars_per_year=1460,
            max_positions=len(combo_syms), sweep_last_position=True, sweep_reserve=0.98,
            kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
            kill_switch_cooldown_bars=2, initial_capital=INIT_CAP,
        )

        res = eng.run(combo_frames)
        trades = res['trades']
        equity = res['equity']
        ks = res['kill_switch']
        stats = res['stats']

        n = len(trades)
        wins = len([t for t in trades if t.get('capital_return', 0) > 0])
        wr = wins / n * 100 if n > 0 else 0
        gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
        gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
        pf = gp / gl if gl > 0 else float('inf')
        ret = (equity.iloc[-1] / INIT_CAP - 1) * 100

        print(f'\n  Trades: {n} ({wins}W/{n-wins}L)')
        print(f'  WR: {wr:.1f}%  PF: {pf:.2f}  Ret: {ret:+.1f}%')
        print(f'  Equity: ${equity.iloc[-1]:,.2f}  MDD: {stats.get("MDD%",0)}%  Sharpe: {stats.get("Sharpe",0)}')
        print(f'  KS: triggers={ks["triggers"]} halted={ks["halted_bars"]}bars')

        print(f'\n  Per-symbol:')
        for sym in combo_syms:
            st = [t for t in trades if t.get('symbol') == sym]
            if st:
                sw = sum(1 for t in st if t.get('capital_return', 0) > 0)
                print(f'    {sym}: {len(st)}t WR={sw/len(st)*100:.1f}%')

        # 年度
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

        print(f'\n  Yearly:')
        for yr in sorted(yearly.keys()):
            d = yearly[yr]
            wr_y = d['w'] / d['n'] * 100 if d['n'] > 0 else 0
            pf_y = d['gp'] / d['gl'] if d['gl'] > 0 else float('inf')
            print(f'    {yr}: {d["n"]}t WR={wr_y:.1f}% PF={pf_y:.2f} ret={d["gp"]-d["gl"]:+.2f}%')
