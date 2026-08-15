#!/usr/bin/env python3
"""
Full-backtest on 4.7 years of data (2021-12-01 → 2025-05-31).
BTC + ETH + ZEC, OI factor (oiv_chg_6h), SLTPEngine v1.2.

Runs both:
  1. Per-symbol single backtest (SLTPEngine)
  2. Portfolio combined backtest (PortfolioBacktestEngine)
"""
import sys, os, sqlite3, math, json
from pathlib import Path
from datetime import datetime

import numpy as np
import pandas as pd

# Setup paths — server layout: /opt/xnlh/{trading,backtest}
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')

from trading.signal_builder import build_signal
from trading.strategy_config import UNIVERSE as SYMBOLS, WEIGHTS, get_step_size, get_min_qty, get_min_cost
from backtest.engine import SLTPEngine
from backtest.portfolio_engine import PortfolioBacktestEngine

DB_PATH = '/opt/xnlh/data/alpha_os.db'

# Backtest period
START = '2021-12-01'
END   = '2025-06-01'

# V18 strategy params
V18_PARAMS = dict(
    fixed_sl=0.05,
    trailing_sl=0.04,
    take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6, bars_per_year=1460,
    pos_size=0.33, leverage=1.0,
)


def load_data(start, end):
    """Load OHLCV + OI from alpha_os.db."""
    warmup = (pd.Timestamp(start) - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
    end_str = (pd.Timestamp(end) + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    conn = sqlite3.connect(DB_PATH)
    ohlcv = pd.read_sql_query(f"SELECT * FROM ohlcv_1h WHERE ts >= '{warmup}' AND ts < '{end_str}'", conn)
    oi = pd.read_sql_query(f"SELECT * FROM open_interest WHERE ts >= '{warmup}' AND ts < '{end_str}'", conn)
    conn.close()
    return ohlcv, oi


def run_single_symbol_backtest(ohlcv_raw, oi_raw, start, end):
    """Run SLTPEngine per-symbol, compound across all symbols."""
    print('\n' + '=' * 74)
    print(f'  SINGLE-SYMBOL BACKTEST (SLTPEngine v1.2)')
    print(f'  Period: {start} → {end}')
    print(f'  Symbols: {SYMBOLS}')
    print(f'=' * 74)

    engine = SLTPEngine(**V18_PARAMS)
    all_trades = []
    per_symbol = {}

    # HYPE only listed in 2025 — skip for long-period backtest
    BACKTEST_SYMS = ['BTC', 'ETH', 'ZEC']
    for sym in BACKTEST_SYMS:
        d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
        if d6 is None:
            print(f'  {sym}: No data / insufficient bars')
            continue

        mask = (d6.index >= pd.Timestamp(start, tz='UTC')) & (d6.index < pd.Timestamp(end, tz='UTC'))
        d6_bt = d6[mask]

        if len(d6_bt) < 30:
            print(f'  {sym}: Only {len(d6_bt)} bars in range, skip')
            continue

        stats_dict, trades, equity = engine.run(d6_bt, d6_bt['signal'])
        for t in trades:
            t['symbol'] = sym
        all_trades.extend(trades)
        per_symbol[sym] = {'stats': stats_dict, 'n_trades': len(trades), 'n_bars': len(d6_bt)}

        print(f'\n  --- {sym} ({len(d6_bt)} bars) ---')
        for k, v in stats_dict.items():
            if k != 'ExitTypes':
                print(f'    {k}: {v}')
        if 'ExitTypes' in stats_dict:
            print(f'    ExitTypes: {stats_dict["ExitTypes"]}')

    if not all_trades:
        print('\n  No trades generated.')
        return

    # Compound across all symbols
    all_trades.sort(key=lambda x: (x.get('exit_idx', 0),))
    capital = 547.0
    wins, losses = 0, 0
    equity_curve = [(pd.Timestamp(start, tz='UTC'), capital)]
    for t in all_trades:
        capital *= (1 + t.get('capital_return', 0))
        if t.get('net_return', 0) > 0:
            wins += 1
        else:
            losses += 1
        equity_curve.append((t.get('exit_idx', None), capital))

    total = wins + losses
    wr = wins / total * 100 if total > 0 else 0
    ret_pct = (capital / 547.0 - 1) * 100

    print(f'\n{"=" * 74}')
    print(f'  COMBINED RESULTS (Compound)')
    print(f'{"=" * 74}')
    print(f'  Total trades: {total}')
    print(f'  Win rate: {wr:.1f}% ({wins}W / {losses}L)')
    print(f'  Final capital: ${capital:,.2f}')
    print(f'  Total return: {ret_pct:+.1f}%')

    print(f'\n  Per-symbol:')
    for sym, info in per_symbol.items():
        st = [t for t in all_trades if t['symbol'] == sym]
        sw = sum(1 for t in st if t.get('net_return', 0) > 0)
        sr = sw / len(st) * 100 if st else 0
        avg_ret = np.mean([t.get('net_return', 0) for t in st]) if st else 0
        print(f'    {sym}: {len(st)} trades, WR={sr:.1f}%, avg_net={avg_ret*100:.2f}%')

    # Yearly breakdown
    print(f'\n  Yearly breakdown:')
    for t in all_trades:
        ts = t.get('exit_idx', None)
    # Group by year from exit_idx if it's a timestamp
    yearly = {}
    for t in all_trades:
        ei = t.get('exit_idx')
        if isinstance(ei, (pd.Timestamp, datetime)):
            yr = str(ei.year)
        elif isinstance(ei, (int, np.integer)):
            yr = 'unknown'
        else:
            yr = str(ei)[:4] if ei else 'unknown'
        if yr not in yearly:
            yearly[yr] = {'trades': 0, 'wins': 0, 'capital_start': 0, 'capital_end': 0}
        yearly[yr]['trades'] += 1
        if t.get('net_return', 0) > 0:
            yearly[yr]['wins'] += 1
    cap = 547.0
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        wr_yr = d['wins'] / d['trades'] * 100 if d['trades'] > 0 else 0
        print(f'    {yr}: {d["trades"]} trades, WR={wr_yr:.1f}%')

    return all_trades, per_symbol


def run_portfolio_backtest(ohlcv_raw, oi_raw, start, end):
    """Run PortfolioBacktestEngine with BTC+ETH+ZEC."""
    print('\n' + '=' * 74)
    print(f'  PORTFOLIO BACKTEST (PortfolioBacktestEngine)')
    print(f'  Period: {start} → {end}')
    print(f'  Symbols: BTC + ETH + ZEC (equal weight 1/3)')
    print(f'=' * 74)

    frames = {}
    for sym in ['BTC', 'ETH', 'ZEC']:
        d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
        if d6 is None:
            print(f'  {sym}: No data')
            continue
        mask = (d6.index >= pd.Timestamp(start, tz='UTC')) & (d6.index < pd.Timestamp(end, tz='UTC'))
        d6_bt = d6[mask]
        if len(d6_bt) < 30:
            print(f'  {sym}: Only {len(d6_bt)} bars, skip')
            continue
        frames[sym] = d6_bt
        print(f'  {sym}: {len(d6_bt)} bars, {int(d6_bt["signal"].ne(0).sum())} signal bars')

    if len(frames) < 2:
        print('  Not enough symbols with data for portfolio backtest')
        return None

    eng = PortfolioBacktestEngine(
        weights={'BTC': 1/3, 'ETH': 1/3, 'ZEC': 1/3},
        fixed_sl=V18_PARAMS['fixed_sl'],
        trailing_sl=V18_PARAMS['trailing_sl'],
        take_profit=V18_PARAMS['take_profit'],
        fee_taker=V18_PARAMS['fee_taker'],
        fee_maker=V18_PARAMS['fee_maker'],
        slippage=V18_PARAMS['slippage'],
        stop_slippage_mult=V18_PARAMS['stop_slippage_mult'],
        funding_rate_per_8h=V18_PARAMS['funding_rate_per_8h'],
        max_hold_hours=V18_PARAMS['max_hold_hours'],
        bar_hours=V18_PARAMS['bar_hours'],
        bars_per_year=V18_PARAMS['bars_per_year'],
        max_positions=3,
        initial_capital=547.0,
    )
    res = eng.run(frames)

    stats = res['stats']
    trades = res['trades']
    equity = res['equity']
    ks = res['kill_switch']

    print(f'\n  --- Portfolio Stats ---')
    for k, v in stats.items():
        if k != 'ExitTypes':
            print(f'    {k}: {v}')
    if 'ExitTypes' in stats:
        print(f'    ExitTypes: {stats["ExitTypes"]}')

    print(f'\n  Kill Switch: triggers={ks["triggers"]}, halted_bars={ks["halted_bars"]}')
    print(f'  Equity: start=${equity.iloc[0]:.2f} → end=${equity.iloc[-1]:.2f}')
    print(f'  Total return: {(equity.iloc[-1]/547.0-1)*100:+.1f}%')
    print(f'  Max equity: ${equity.max():.2f}, Min equity: ${equity.min():.2f}')

    if trades:
        wins = sum(1 for t in trades if t.get('net_return', 0) > 0)
        total = len(trades)
        print(f'  Trades: {total}, WR={wins/total*100:.1f}%')

        # Per-symbol
        print(f'\n  Per-symbol:')
        for sym in ['BTC', 'ETH', 'ZEC']:
            st = [t for t in trades if t.get('symbol') == sym]
            if not st:
                continue
            sw = sum(1 for t in st if t.get('net_return', 0) > 0)
            avg = np.mean([t.get('net_return', 0) for t in st])
            print(f'    {sym}: {len(st)} trades, WR={sw/len(st)*100:.1f}%, avg_net={avg*100:.2f}%')

        # Exit type breakdown
        exit_types = {}
        for t in trades:
            et = t.get('exit_type', 'unknown')
            if et not in exit_types:
                exit_types[et] = 0
            exit_types[et] += 1
        print(f'\n  Exit types: {exit_types}')

    return res


def main():
    print('=' * 74)
    print('  XNLH FULL BACKTEST — 4.7 Year OI Factor')
    print('  Factor: oiv_chg_6h (lookback=24, threshold=20)')
    print('  Engine: SLTPEngine v1.2 + PortfolioBacktestEngine')
    print(f'  Period: {START} → {END}')
    print(f'  DB: {DB_PATH}')
    print('=' * 74)

    ohlcv_raw, oi_raw = load_data(START, END)
    print(f'\nData loaded: OHLCV={len(ohlcv_raw)} rows, OI={len(oi_raw)} rows')

    # Data summary
    for sym in ['BTC', 'ETH', 'ZEC']:
        d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
        if d6 is not None:
            mask = (d6.index >= pd.Timestamp(START, tz='UTC')) & (d6.index < pd.Timestamp(END, tz='UTC'))
            d6_bt = d6[mask]
            print(f'  {sym}: {len(d6_bt)} 6H bars in range, {int(d6_bt["signal"].ne(0).sum())} signal bars')

    # 1. Single-symbol
    single_results = run_single_symbol_backtest(ohlcv_raw, oi_raw, START, END)

    # 2. Portfolio
    portfolio_results = run_portfolio_backtest(ohlcv_raw, oi_raw, START, END)

    print('\n' + '=' * 74)
    print('  BACKTEST COMPLETE')
    print('=' * 74)


if __name__ == '__main__':
    main()
