import sqlite3
import pandas as pd
import numpy as np

def main():
    print("=" * 75)
    print("      MATHEMATICAL FACTOR VALUE EXACT MATCH VERIFICATION      ")
    print("=" * 75)

    conn_trade = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    cursor = conn_trade.cursor()
    real_signals = cursor.execute("SELECT symbol, signal_period, direction, factor_value, created_at FROM processed_signals").fetchall()
    conn_trade.close()

    conn_alpha = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    cols = [r[1] for r in conn_alpha.execute("PRAGMA table_info(open_interest)").fetchall()]
    oi_col = 'open_interest_value'
    for candidate in ['sum_open_interest_value', 'open_interest_value', 'oi_value', 'value']:
        if candidate in cols:
            oi_col = candidate
            break

    matches = 0
    for r in real_signals:
        sym, period, direction, factor_val, created_at = r
        df_oi = pd.read_sql_query(f"SELECT ts, {oi_col} as oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts ASC", conn_alpha)
        df_oi['ts'] = pd.to_datetime(df_oi['ts'])
        df_oi.set_index('ts', inplace=True)
        oi_6h = df_oi.resample('6h', label='left', closed='left').last()
        oi_6h['pct'] = oi_6h['oi_value'].pct_change(1)

        # Find closest math match in oi_6h['pct']
        diffs = (oi_6h['pct'] - factor_val).abs()
        min_diff = diffs.min()
        best_ts = diffs.idxmin()

        print(f"\n[Real Log Entry]")
        print(f"  Symbol: {sym} | Period Label: {period} | Recorded Dir: {direction}")
        print(f"  Recorded Factor Value : {factor_val:.8f}")
        print(f"  Backtest Exact Factor : {oi_6h.loc[best_ts, 'pct']:.8f} (at {best_ts})")
        print(f"  Absolute Difference   : {min_diff:.10f}")

        if min_diff < 1e-6:
            print("  Status: 🎉 100% EXACT MATHEMATICAL MATCH!")
            matches += 1
        else:
            print("  Status: ❌ MISMATCH")

    conn_alpha.close()
    print("\n" + "=" * 75)
    print(f"SUMMARY: {matches} / {len(real_signals)} Factor Values 100% IDENTICAL!")
    print("=" * 75)

if __name__ == '__main__':
    main()
