import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals as generate_backtest_signals

def main():
    print("=" * 80)
    print("      UNIT TEST & EXACT INSPECTION FOR 2026-07-21 18:00:00 UTC SIGNAL      ")
    print("=" * 80)

    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

    # 1. Backtest Data Pipeline
    df_k = pd.read_sql_query("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts ASC", conn)
    df_o = pd.read_sql_query("SELECT ts, oi AS sum_open_interest FROM open_interest WHERE symbol='BTC' ORDER BY ts ASC", conn)

    df_k['ts'] = pd.to_datetime(df_k['ts'], utc=True)
    df_o['ts'] = pd.to_datetime(df_o['ts'], utc=True)

    merged = pd.merge_asof(df_k.sort_values('ts'), df_o[['ts', 'sum_open_interest']].sort_values('ts'), on='ts').set_index('ts')

    merged_6h_bt = merged.resample('6h').agg({
        'sum_open_interest': 'last',
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
    }).dropna()

    merged_6h_bt['factor'] = merged_6h_bt['sum_open_interest'].pct_change(1)
    factor_bt = merged_6h_bt['factor'].dropna()

    target_ts = pd.to_datetime('2026-07-21 18:00:00+00:00')
    idx_bt = factor_bt.index.get_loc(target_ts)

    LOOKBACK = 24
    THRESHOLD = 20

    current_bt = factor_bt.iloc[idx_bt]
    window_bt = factor_bt.iloc[idx_bt - LOOKBACK:idx_bt]

    p_high_bt = np.percentile(window_bt, 100 - THRESHOLD)
    p_low_bt = np.percentile(window_bt, THRESHOLD)
    rank_pct_bt = (window_bt < current_bt).mean()

    sig_series_bt = generate_backtest_signals(merged_6h_bt)
    sig_bt_val = sig_series_bt.loc[target_ts]

    print("\n--- BACKTEST PIPELINE AT 2026-07-21 18:00:00 UTC ---")
    print(f"Target Timestamp      : {target_ts}")
    print(f"Window (24 bars) ts   : {window_bt.index[0]} -> {window_bt.index[-1]}")
    print(f"Window values (24)    :\n{window_bt.values}")
    print(f"Current factor        : {current_bt:.6f}")
    print(f"np.percentile(win, 20): {p_low_bt:.6f}")
    print(f"(window < current).mean(): {rank_pct_bt:.4f}")
    print(f"Is current <= p_low_bt? : {current_bt <= p_low_bt}")
    print(f"Backtest Signal Value : {sig_bt_val}")

    # 2. Live AlphaEngine Simulation Pipeline (same as AlphaEngine._compute_signal)
    df_o_live = df_o.copy()
    df_o_live = df_o_live.rename(columns={'sum_open_interest': 'oi_value'}).set_index('ts').sort_index()
    
    # Filter live data up to 2026-07-22 00:00:10 (when live engine executed)
    cutoff = pd.to_datetime('2026-07-22 00:00:10+00:00')
    df_o_live_cutoff = df_o_live.loc[:cutoff]

    oi_6h_live = df_o_live_cutoff.resample('6h').last().dropna()
    # Live code lines 57-59: if len(oi_6h) >= 2 and oi_6h.index[-1].hour == 0: oi_6h = oi_6h.iloc[:-1]
    # At 00:00:10, oi_6h.index[-1] hour is 0, so it drops 00:00 bar, taking 2026-07-21 18:00 as last
    oi_6h_live_trimmed = oi_6h_live.iloc[:-1]

    factor_live = oi_6h_live_trimmed['oi_value'].pct_change(1).dropna()
    
    current_live = factor_live.iloc[-1]
    window_live = factor_live.iloc[-LOOKBACK-1:-1]

    p_high_live = np.percentile(window_live, 100 - THRESHOLD)
    p_low_live = np.percentile(window_live, THRESHOLD)
    rank_pct_live = (window_live < current_live).mean()

    sig_live_str = 'FLAT'
    if current_live >= p_high_live:
        sig_live_str = 'LONG'
    elif current_live <= p_low_live:
        sig_live_str = 'SHORT'

    print("\n--- LIVE ALPHA ENGINE PIPELINE AT 2026-07-22 00:00:10 UTC EXECUTION ---")
    print(f"Live Last Bar Timestamp : {factor_live.index[-1]}")
    print(f"Live Window (24 bars) ts: {window_live.index[0]} -> {window_live.index[-1]}")
    print(f"Live Window values (24) :\n{window_live.values}")
    print(f"Live Current factor     : {current_live:.6f}")
    print(f"np.percentile(win, 20)  : {p_low_live:.6f}")
    print(f"(window < current).mean(): {rank_pct_live:.4f}")
    print(f"Is current <= p_low_live?: {current_live <= p_low_live}")
    print(f"Live Signal Computed    : {sig_live_str}")

    conn.close()

if __name__ == '__main__':
    main()
