"""
Universal Backtest CLI
======================
Single entry point for all backtests. Calls SLTPEngine internally.

Usage examples:
  # Full 2026 Jan-Jul compounding (default)
  python backtest.py --start 2026-01-01 --end 2026-07-31

  # 2025 H2
  python backtest.py --start 2025-06-01 --end 2025-12-31

  # Single symbol override
  python backtest.py --start 2026-01-01 --end 2026-07-31 --symbols BTC

  # Custom weights
  python backtest.py --start 2026-01-01 --end 2026-07-31 --weights BTC:0.30 HYPE:0.334 ZEC:0.366

  # Custom risk params
  python backtest.py --start 2026-06-01 --end 2026-07-31 --sl 0.05 --tp 0.05 --trail 0.04

  # Monthly independent mode (each month starts fresh from --capital)
  python backtest.py --start 2026-01-01 --end 2026-07-31 --mode monthly

  # Both compounding + monthly side-by-side
  python backtest.py --start 2026-01-01 --end 2026-07-31 --mode both

  # Verbose: print every trade
  python backtest.py --start 2026-07-01 --end 2026-07-31 --verbose

  # Per-symbol breakdown
  python backtest.py --start 2026-01-01 --end 2026-07-31 --by-symbol
"""
import argparse
import sqlite3
import sys
import os
from datetime import datetime, timezone

# ------------------------------------------------------------------ #
# Path setup: support running from project root or scripts/ folder    #
# ------------------------------------------------------------------ #
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = _HERE if os.path.exists(os.path.join(_HERE, 'backtest')) else os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import pandas as pd
import numpy as np
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

# ------------------------------------------------------------------ #
# Default strategy config (mirrors trading/strategy_config.py)        #
# ------------------------------------------------------------------ #
DEFAULT_SYMBOLS  = ['BTC', 'HYPE', 'ZEC']
DEFAULT_WEIGHTS  = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}
DEFAULT_LOOKBACK = 24      # rolling percentile window (bars at 6H)
DEFAULT_THRESHOLD= 20      # percentile cutoff (top/bottom 20%)
DEFAULT_SL       = 0.05
DEFAULT_TP       = 0.05
DEFAULT_TRAIL    = 0.04
DEFAULT_CAPITAL  = 547.0
DEFAULT_DB       = None    # auto-detect

# v1.2 引擎参数 (与 run_all.py make_engine + strategy_config.py v1.1 物理对齐)
V12_ENGINE_PARAMS = dict(
    fee_taker=0.0005,            # B0-2: 实盘开仓/SL/超时/信号出场 = 市价 taker
    fee_maker=0.0002,            # B0-2: 实盘 TP = LIMIT reduceOnly maker
    slippage=0.0005,             # 正常滑点 0.05%
    stop_slippage_mult=3.0,      # B4-1: 止损腿劣价放大 3x
    funding_rate_per_8h=0.0001,  # B0-3: 保守资金费 0.01%/8h
    max_hold_hours=24,           # B0-1: 与实盘 max_hold_hours=24 一致
    bar_hours=6,                 # 6H K线
    bars_per_year=1460,          # 6H bar 年化
    pos_size=0.33,               # 单标的仓位比例 (组合中三币各约 1/3)
    leverage=1.0,
)


def find_db() -> str:
    candidates = [
        os.path.join(_ROOT, 'data', 'alpha_os.db'),
        os.path.join(_ROOT, '..', 'data', 'alpha_os.db'),
        'd:/XNLH/data/alpha_os.db',
        '/opt/xnlh/data/alpha_os.db',
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f"alpha_os.db not found. Searched: {candidates}")


# ------------------------------------------------------------------ #
# Data loading                                                         #
# ------------------------------------------------------------------ #
def load_data(db_path: str, symbols: list, start: str, end: str):
    """Load OHLCV (1H) and OI data with a 30-day warmup buffer."""
    warmup_start = (pd.Timestamp(start) - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
    end_str = (pd.Timestamp(end) + pd.Timedelta(days=1)).strftime('%Y-%m-%d')

    sym_filter = ' OR '.join(f"symbol LIKE '%{s}%'" for s in symbols)

    conn = sqlite3.connect(db_path)
    ohlcv = pd.read_sql_query(
        f"SELECT * FROM ohlcv_1h WHERE ts >= '{warmup_start}' AND ts < '{end_str}' "
        f"AND ({sym_filter})", conn)
    oi = pd.read_sql_query(
        f"SELECT * FROM open_interest WHERE ts >= '{warmup_start}' AND ts < '{end_str}' "
        f"AND ({sym_filter})", conn)
    conn.close()
    return ohlcv, oi


# ------------------------------------------------------------------ #
# Signal builder                                                       #
# ------------------------------------------------------------------ #
# Result printer helpers                                               #
# ------------------------------------------------------------------ #
def print_monthly_breakdown(monthly: dict, title: str, capital: float):
    print()
    print('=' * 74)
    print(f'  {title}')
    print('=' * 74)
    print(f"  {'Month':<10} {'Start':>10} {'End':>10} {'PnL':>10} {'Ret':>8} {'Trades':>7} {'WR':>6}")
    print('  ' + '-' * 72)
    for m, d in sorted(monthly.items()):
        ret = (d['end'] / d['start'] - 1) * 100
        wr  = d['wins'] / d['trades'] * 100 if d['trades'] else 0
        print(f"  {m:<10} ${d['start']:>9.2f} ${d['end']:>9.2f} "
              f"${d['pnl']:>+9.2f}  {ret:>+7.2f}%  {d['trades']:>6}  {wr:>5.1f}%")
    print('=' * 74)


# ------------------------------------------------------------------ #
# Main backtest runner                                                 #
# ------------------------------------------------------------------ #
def run_backtest(args):
    db_path = args.db or find_db()
    symbols = [s.upper() for s in args.symbols]

    # Parse weights
    weights = dict(DEFAULT_WEIGHTS)
    if args.weights:
        for w in args.weights:
            k, v = w.split(':')
            weights[k.strip().upper()] = float(v)

    # v1.2: 引擎参数与实盘 strategy_config.py v1.1 + run_all.py 物理对齐
    engine = SLTPEngine(
        fixed_sl=args.sl,
        trailing_sl=args.trail,
        take_profit=args.tp,
        **V12_ENGINE_PARAMS,
    )

    print()
    print('=' * 74)
    print(f'  BACKTEST v1.2  {args.start}  to  {args.end}')
    print(f'  Symbols : {symbols}')
    print(f'  Weights : { {k: f"{v:.1%}" for k,v in weights.items() if k in symbols} }')
    print(f'  Risk    : SL={args.sl:.0%}  TP={args.tp:.0%}  Trail={args.trail:.0%}')
    print(f'  Capital : ${args.capital:.2f}  |  Lookback={args.lookback} bars  Threshold={args.threshold}%')
    print(f'  Fees    : Taker={engine.fee_taker:.2%}  Maker={engine.fee_maker:.2%}  Funding={engine.funding_rate_per_8h:.4%}/8h')
    print(f'  Slip    : {engine.slippage:.2%} (stop x{engine.stop_slippage_mult})  MaxHold={engine.max_hold} bars ({engine.max_hold * engine.bar_hours}h)')
    print(f'  DB      : {db_path}')
    print('=' * 74)

    ohlcv_raw, oi_raw = load_data(db_path, symbols, args.start, args.end)
    print(f'  Data loaded: {len(ohlcv_raw)} OHLCV rows, {len(oi_raw)} OI rows')

    # Build signals and run engine per symbol
    all_trades = []
    missing = []
    for sym in symbols:
        d6 = build_signal(sym, ohlcv_raw, oi_raw, args.lookback, args.threshold)
        if d6 is None:
            missing.append(sym)
            continue
        _, trades, _ = engine.run(d6, d6['signal'])
        for t in trades:
            t['symbol'] = sym
            t['entry_time'] = str(d6.index[t['entry_idx']])
            t['exit_time']  = str(d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1])
        all_trades.extend(trades)
        print(f'  {sym}: {len(trades)} total trades from engine')

    if missing:
        print(f'  WARNING: No data for symbols: {missing}')

    # Filter to exact requested date range
    all_trades.sort(key=lambda x: x['exit_time'])
    in_range = [t for t in all_trades
                if args.start <= t['entry_time'][:10] <= args.end]

    print(f'\n  Trades in range [{args.start} ~ {args.end}]: {len(in_range)}')

    if not in_range:
        print('  No trades found in the specified date range.')
        return

    # ---- Verbose: every trade ----
    if args.verbose:
        print()
        hdr = (f"  {'#':>4}  {'Sym':<5} {'Dir':>5}  {'Entry':<22} {'EntryPx':>9}  "
               f"{'Exit':<22} {'ExitPx':>9}  {'Net%':>7} {'CapRet%':>8}  {'Type'}")
        print(hdr)
        print('  ' + '-' * len(hdr))
        for idx, t in enumerate(in_range, 1):
            dirn = 'LONG' if t['direction'] == 1 else 'SHORT'
            print(f"  {idx:>4}  {t['symbol']:<5} {dirn:>5}  "
                  f"{t['entry_time']:<22} {t['entry_price']:>9.4f}  "
                  f"{t['exit_time']:<22} {t['exit_price']:>9.4f}  "
                  f"{t['net_return']*100:>+7.2f}% {t['capital_return']*100:>+8.2f}%  "
                  f"{t['exit_type']}")

    # ---- Compounding ----
    if args.mode in ('compound', 'both'):
        bal = args.capital
        monthly = {}
        wins = losses = 0

        for t in in_range:
            w   = weights.get(t['symbol'], 1 / len(symbols))
            pnl = bal * w * t['net_return']
            bal += pnl
            m = t['exit_time'][:7]
            if m not in monthly:
                monthly[m] = {'start': bal - pnl, 'end': bal,
                               'pnl': 0.0, 'trades': 0, 'wins': 0}
            monthly[m]['end']     = bal
            monthly[m]['pnl']    += pnl
            monthly[m]['trades'] += 1
            if t['net_return'] > 0:
                monthly[m]['wins'] += 1
                wins += 1
            else:
                losses += 1

        print_monthly_breakdown(monthly, 'COMPOUNDING RETURNS', args.capital)
        total_ret = (bal / args.capital - 1) * 100
        wr_total  = wins / len(in_range) * 100
        print(f"\n  Start=${args.capital:.2f}  End=${bal:.2f}  TotalReturn={total_ret:+.2f}%  "
              f"WR={wr_total:.1f}%  (W={wins} L={losses})")

    # ---- Monthly-independent ----
    if args.mode in ('monthly', 'both'):
        months = sorted(set(t['entry_time'][:7] for t in in_range))
        print()
        print('=' * 74)
        print(f'  MONTHLY INDEPENDENT  (each month restarts at ${args.capital:.0f})')
        print('=' * 74)
        print(f"  {'Month':<10} {'Ret':>8} {'PnL':>10} {'Trades':>7} {'WR':>6}  Active Symbols")
        print('  ' + '-' * 72)
        for m in months:
            mt    = [t for t in in_range if t['entry_time'][:7] == m]
            bal_m = args.capital
            wins_m = 0
            for t in mt:
                w = weights.get(t['symbol'], 1 / len(symbols))
                bal_m += bal_m * w * t['net_return']
                if t['net_return'] > 0: wins_m += 1
            ret_m = (bal_m / args.capital - 1) * 100
            wr_m  = wins_m / len(mt) * 100 if mt else 0
            syms_m = sorted(set(t['symbol'] for t in mt))
            print(f"  {m:<10} {ret_m:>+8.2f}%  ${bal_m - args.capital:>+9.2f}  "
                  f"{len(mt):>7}  {wr_m:>5.1f}%  {syms_m}")
        print('=' * 74)

    # ---- Per-symbol breakdown ----
    if args.by_symbol:
        print()
        print('=' * 74)
        print('  PER-SYMBOL BREAKDOWN')
        print('=' * 74)
        print(f"  {'Symbol':<7} {'Weight':>7} {'Trades':>7} {'WR':>6} {'Ret (isolated)':>16}")
        print('  ' + '-' * 55)
        for sym in symbols:
            st = [t for t in in_range if t['symbol'] == sym]
            if not st: continue
            w     = weights.get(sym, 1 / len(symbols))
            bal_s = args.capital
            wins_s = 0
            for t in st:
                bal_s += bal_s * w * t['net_return']
                if t['net_return'] > 0: wins_s += 1
            ret_s = (bal_s / args.capital - 1) * 100
            wr_s  = wins_s / len(st) * 100
            print(f"  {sym:<7} {w:>7.1%}  {len(st):>7}  {wr_s:>5.1f}%  {ret_s:>+14.2f}%")
        print('=' * 74)


# ------------------------------------------------------------------ #
# CLI                                                                  #
# ------------------------------------------------------------------ #
def parse_args():
    p = argparse.ArgumentParser(
        description='Universal Backtest CLI -- powered by SLTPEngine',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    p.add_argument('--start',     default='2026-01-01', help='Start date YYYY-MM-DD (default: 2026-01-01)')
    p.add_argument('--end',       default='2026-07-31', help='End date YYYY-MM-DD (default: 2026-07-31)')
    p.add_argument('--symbols',   nargs='+', default=DEFAULT_SYMBOLS,
                   help='Symbols (e.g. BTC HYPE ZEC)')
    p.add_argument('--weights',   nargs='+', default=None,
                   help='Custom weights as SYM:ratio (e.g. BTC:0.30 HYPE:0.334 ZEC:0.366)')
    p.add_argument('--sl',        type=float, default=DEFAULT_SL,        help='Fixed SL ratio (default: 0.05)')
    p.add_argument('--tp',        type=float, default=DEFAULT_TP,        help='Take-profit ratio (default: 0.05)')
    p.add_argument('--trail',     type=float, default=DEFAULT_TRAIL,     help='Trailing SL ratio (default: 0.04)')
    p.add_argument('--capital',   type=float, default=DEFAULT_CAPITAL,   help='Starting capital USDT (default: 547)')
    p.add_argument('--lookback',  type=int,   default=DEFAULT_LOOKBACK,  help='OIV rolling window bars (default: 24)')
    p.add_argument('--threshold', type=int,   default=DEFAULT_THRESHOLD, help='Percentile threshold (default: 20)')
    p.add_argument('--mode',      choices=['compound', 'monthly', 'both'], default='compound',
                   help='Output mode: compound | monthly | both (default: compound)')
    p.add_argument('--verbose',   action='store_true', help='Print every trade')
    p.add_argument('--by-symbol', action='store_true', dest='by_symbol',
                   help='Show per-symbol performance breakdown')
    p.add_argument('--db',        default=None, help='Path to alpha_os.db (auto-detected if omitted)')
    return p.parse_args()


if __name__ == '__main__':
    run_backtest(parse_args())
