"""
对比测试: 6H bar 用 23:00 OI (当前) vs 用 00:00 OI (shift +1H)
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sqlite3
import pandas as pd
import numpy as np
from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

DB_PATH = 'd:/XNLH/data/alpha_os.db'
SYMBOLS = ['BTC', 'HYPE', 'ZEC']
WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

V12_PARAMS = dict(
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6, bars_per_year=1460,
    pos_size=0.33, leverage=1.0,
)

START = '2025-06-01'
END = '2026-07-31'


def load_data():
    warmup = (pd.Timestamp(START) - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
    end_str = (pd.Timestamp(END) + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    conn = sqlite3.connect(DB_PATH)
    ohlcv = pd.read_sql_query(f"SELECT * FROM ohlcv_1h WHERE ts >= '{warmup}' AND ts < '{end_str}'", conn)
    oi = pd.read_sql_query(f"SELECT * FROM open_interest WHERE ts >= '{warmup}' AND ts < '{end_str}'", conn)
    conn.close()
    return ohlcv, oi


def build_signal_shifted(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20, shift_hours=1):
    """Variant: shift OI forward by shift_hours, so 6H bar uses OI from 1h later."""
    df = ohlcv_raw[ohlcv_raw['symbol'] == sym].copy()
    io = oi_raw[oi_raw['symbol'] == sym].copy()
    if df.empty or io.empty:
        return None

    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
    io = io.set_index('ts').sort_index()

    if df.index.has_duplicates:
        df = df.sort_values('close')
        df = df[~df.index.duplicated(keep='last')]
    if io.index.has_duplicates:
        io = io.sort_values('oi_value')
        io = io[~io.index.duplicated(keep='last')]

    d6 = df.resample('6h').agg({
        'open': 'first', 'high': 'max',
        'low': 'min', 'close': 'last'
    }).dropna()

    oi_col = 'oi_value' if 'oi_value' in io.columns else 'oi'
    # === KEY DIFFERENCE: shift raw 1H OI by -1, so 00:00 OI moves to 23:00 position ===
    # Then resample('6h').last() picks up the 00:00 value for the 18:00-00:00 bar
    oi_1h = io[oi_col].copy()
    oi_1h_shifted = oi_1h.shift(-1)  # 00:00 value → 23:00 position
    o6 = oi_1h_shifted.resample('6h').last().dropna()
    o6 = o6[o6 > 0]

    d6 = d6.join(o6.rename('oiv'), how='inner').dropna(subset=['oiv'])
    d6['chg'] = d6['oiv'].pct_change()

    if len(d6) < lookback:
        return None

    ph = d6['chg'].rolling(lookback).quantile((100 - threshold) / 100)
    pl = d6['chg'].rolling(lookback).quantile(threshold / 100)

    sig = pd.Series(0, index=d6.index)
    degenerate = (ph == pl) | ph.isna() | pl.isna()
    sig[d6['chg'] <= pl] = -1
    sig[d6['chg'] >= ph] = 1
    sig[degenerate] = 0

    d6['signal'] = sig
    d6['ph'] = ph
    d6['pl'] = pl
    return d6


def run_variant(label, signal_func):
    ohlcv_raw, oi_raw = load_data()
    print(f'\n{"="*74}')
    print(f'  {label}')
    print(f'  {START} ~ {END}')
    print(f'{"="*74}')

    engine = SLTPEngine(
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        **V12_PARAMS,
    )

    all_trades = []
    for sym in SYMBOLS:
        d6 = signal_func(sym, ohlcv_raw, oi_raw)
        if d6 is None:
            print(f'  {sym}: No data')
            continue
        # Filter to date range
        mask = (d6.index >= pd.Timestamp(START, tz='UTC')) & (d6.index <= pd.Timestamp(END, tz='UTC') + pd.Timedelta(days=1))
        d6 = d6[mask]
        _, trades, _ = engine.run(d6, d6['signal'])
        for t in trades:
            t['symbol'] = sym
        all_trades.extend(trades)
        print(f'  {sym}: {len(trades)} trades')

    if not all_trades:
        print('  No trades.')
        return

    all_trades.sort(key=lambda x: x['exit_idx'])

    # Compounding
    capital = 547.0
    wins, losses = 0, 0
    for t in all_trades:
        capital *= (1 + t['capital_return'])
        if t['net_return'] > 0:
            wins += 1
        else:
            losses += 1

    total = wins + losses
    wr = wins / total * 100 if total > 0 else 0
    ret_pct = (capital / 547.0 - 1) * 100

    print(f'\n  Total trades: {total}')
    print(f'  Win rate: {wr:.1f}% ({wins}W / {losses}L)')
    print(f'  Final capital: ${capital:,.2f}')
    print(f'  Total return: +{ret_pct:,.1f}%')

    # Per-symbol
    print(f'\n  Per-symbol:')
    for sym in SYMBOLS:
        st = [t for t in all_trades if t['symbol'] == sym]
        if not st:
            continue
        sw = sum(1 for t in st if t['net_return'] > 0)
        print(f'    {sym}: {len(st)} trades, WR={sw/len(st)*100:.1f}%')


if __name__ == '__main__':
    # Variant A: Current (uses 23:00 OI)
    run_variant('Variant A: Current (23:00 OI)', lambda s, o, i: build_signal(s, o, i, 24, 20))

    # Variant B: Shifted (uses 00:00 OI = next bar's first OI)
    run_variant('Variant B: Shifted +1H (uses 00:00 OI)', lambda s, o, i: build_signal_shifted(s, o, i, 24, 20, 1))
