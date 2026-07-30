import sys, os
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, 'D:/XNLH/quant')
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timezone

def load_data_custom(symbol):
    db_path = '/opt/xnlh/data/alpha_os.db' if os.path.exists('/opt/xnlh/data/alpha_os.db') else 'data/alpha_os.db'
    conn = sqlite3.connect(db_path)
    
    cols = [r[1] for r in conn.execute("PRAGMA table_info(open_interest)").fetchall()]
    oi_col = 'open_interest_value'
    for candidate in ['sum_open_interest_value', 'open_interest_value', 'oi_value', 'value']:
        if candidate in cols:
            oi_col = candidate
            break

    df_ohlcv = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='{symbol}'", conn)
    df_oi = pd.read_sql_query(f"SELECT ts, {oi_col} as oi_value FROM open_interest WHERE symbol='{symbol}'", conn)
    conn.close()

    df_ohlcv['ts'] = pd.to_datetime(df_ohlcv['ts'])
    df_oi['ts'] = pd.to_datetime(df_oi['ts'])
    
    df_ohlcv.set_index('ts', inplace=True)
    df_oi.set_index('ts', inplace=True)

    ohlcv_6h = df_ohlcv.resample('6h', label='left', closed='left').agg({
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last'
    }).dropna()

    oi_6h = df_oi.resample('6h', label='left', closed='left').last().dropna()
    
    data = ohlcv_6h.join(oi_6h, how='inner')
    return data

def generate_signals_exact_real(df, lookback=24, threshold=20):
    df = df.copy()
    df['oi_pct'] = df['oi_value'].pct_change(1)
    factor = df['oi_pct'].dropna()

    signals = pd.Series(0, index=df.index)
    
    for i in range(lookback + 1, len(factor)):
        current = factor.iloc[i]
        window = factor.iloc[i - lookback : i]
        
        p_high = np.percentile(window, 100 - threshold)
        p_low = np.percentile(window, threshold)
        
        ts = factor.index[i]
        if current >= p_high:
            signals.loc[ts] = 1
        elif current <= p_low:
            signals.loc[ts] = -1
        else:
            signals.loc[ts] = 0

    return signals

def main():
    print("=" * 75)
    print("      EXACT REAL ENGINE VS BACKTEST SIGNAL MATCHING      ")
    print("=" * 75)

    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    real_signals = cursor.execute("""
        SELECT symbol, signal_period, direction, factor_value, created_at 
        FROM processed_signals 
        ORDER BY signal_period DESC, symbol ASC
    """).fetchall()
    
    real_df = pd.DataFrame([dict(r) for r in real_signals])
    conn.close()

    if real_df.empty:
        print("No processed_signals found in real DB.")
        return

    print(f"Total Real Processed Signals Recorded: {len(real_df)}")

    symbols = ['BTC', 'HYPE', 'ZEC']
    matches = 0
    mismatches = 0
    details = []

    for sym in symbols:
        data = load_data_custom(sym)
        if data is None or data.empty:
            continue
        
        bt_sig = generate_signals_exact_real(data)
        
        sym_real = real_df[real_df['symbol'] == sym]
        for _, row in sym_real.iterrows():
            period = row['signal_period']
            real_dir = row['direction'].upper()
            real_factor = row.get('factor_value', 0.0)

            date_part, hour_part = period.rsplit('-', 1)
            period_ts = pd.to_datetime(f"{date_part} {hour_part}:00:00")

            if period_ts in bt_sig.index:
                bt_val = bt_sig.loc[period_ts]
                bt_dir = 'LONG' if bt_val == 1 else ('SHORT' if bt_val == -1 else 'FLAT')
                
                is_match = (real_dir == bt_dir)
                if is_match:
                    matches += 1
                else:
                    mismatches += 1
                
                details.append({
                    'period': period,
                    'symbol': sym,
                    'real_dir': real_dir,
                    'backtest_dir': bt_dir,
                    'status': '✅ MATCH' if is_match else '❌ MISMATCH'
                })

    details_df = pd.DataFrame(details)
    print("\n" + "=" * 75)
    print("      EXACT SIGNAL COMPARISON MATRIX      ")
    print("=" * 75)
    print(details_df.to_string())
    
    print("\n" + "=" * 75)
    print(f"VERIFICATION SUMMARY: {matches} Matches, {mismatches} Mismatches")
    if mismatches == 0 and matches > 0:
        print("🎉 100% PERFECT MATCH! Real engine signals and backtest logic are EXACTLY IDENTICAL!")
    print("=" * 75)

if __name__ == '__main__':
    main()
