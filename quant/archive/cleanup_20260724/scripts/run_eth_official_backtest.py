import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD

def run_eth_backtest(start_date, end_date, title):
    db_oi = 'D:/XNLH/data/alpha_os.db'
    db_price = 'D:/XNLH/data/clean_data.db'

    conn_oi = sqlite3.connect(db_oi)
    conn_price = sqlite3.connect(db_price)

    # 1. Fetch OHLCV and OI for ETH (Binance Futures)
    df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol LIKE '%ETH%' AND ts >= '2025-12-15' AND ts <= '{end_date}' ORDER BY ts ASC", conn_price)
    df_o = pd.read_sql_query(f"SELECT ts, oi_value AS sum_open_interest FROM open_interest WHERE symbol='ETH' AND ts >= '2025-12-15' AND ts <= '{end_date}' ORDER BY ts ASC", conn_oi)

    df_p['ts'] = pd.to_datetime(df_p['ts']).dt.tz_localize(None)
    df_o['ts'] = pd.to_datetime(df_o['ts']).dt.tz_localize(None)

    merged = pd.merge_asof(df_p.sort_values('ts'), df_o[['ts', 'sum_open_interest']].sort_values('ts'), on='ts').set_index('ts')

    # Resample 6H (00/06/12/18 UTC)
    merged_6h = merged.resample('6h').agg({
        'sum_open_interest': 'last',
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
    }).dropna()

    merged_6h['factor'] = merged_6h['sum_open_interest'].pct_change(1)
    signals = generate_signals(merged_6h)

    # 100% Identical SLTPEngine logic as last night (Fee: 0.0002, Slippage: 0.0005, SL 5%, T-SL 4%, TP 5%, MaxHold 4 bars)
    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)
    perf, trades, eq = engine.run(merged_6h, signals)

    # Slice equity & trades to requested window
    start_ts = pd.to_datetime(start_date)
    end_ts = pd.to_datetime(end_date)

    eq_window = eq.loc[start_ts:end_ts]
    if len(eq_window) == 0:
        print(f"No equity data for {title}")
        return

    eq_norm = eq_window / eq_window.iloc[0]
    total_return = (eq_norm.iloc[-1] - 1.0) * 100

    # Filter trades
    window_trades = []
    max_idx = len(merged_6h) - 1
    for t in trades:
        e_idx = min(t['entry_idx'], max_idx)
        entry_ts = merged_6h.index[e_idx]
        if entry_ts >= start_ts and entry_ts <= end_ts:
            window_trades.append(t)

    t_count = len(window_trades)
    win_count = sum(1 for t in window_trades if t['return'] > 0)
    win_rate = (win_count / t_count * 100) if t_count > 0 else 0.0

    print(f"\n--- {title} ---")
    print(f"  Window Range       : {start_date} -> {end_date}")
    print(f"  Total Trades       : {t_count} 笔")
    print(f"  Win Rate           : {win_rate:.1f}% ({win_count}/{t_count})")
    print(f"  Single Asset Return: {total_return:+.2f}% ({(eq_norm.iloc[-1]):.2f}x)")

    conn_oi.close()
    conn_price.close()

def main():
    print("=" * 85)
    print("      BINANCE ETH 6H FACTOR BACKTEST REPORT (EXACT 100% ENGINE MATCH)      ")
    print("=" * 85)

    run_eth_backtest('2026-01-01', '2026-07-20', 'HALF-YEAR (JAN 01 - JUL 20)')
    run_eth_backtest('2026-05-01', '2026-07-20', 'MAY 01 TO JUL 20 (80 DAYS)')
    run_eth_backtest('2026-05-22', '2026-07-20', 'MAY 22 TO JUL 20 (60 DAYS)')
    run_eth_backtest('2026-07-01', '2026-07-20', 'JULY YTD (JUL 01 - JUL 20)')

if __name__ == '__main__':
    main()
