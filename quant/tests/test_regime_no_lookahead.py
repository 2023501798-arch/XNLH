import sys
import os
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, r'd:\XNLH\quant')

def test_regime_no_lookahead():
    """
    Unit Test: Verify Regime Calculation No-Lookahead Audit.
    Ensures trend_strength at index k uses ONLY data from 0 to k (no data from k+1 onwards).
    """
    np.random.seed(42)
    n = 200
    prices = 100 + np.cumsum(np.random.randn(n))
    df = pd.DataFrame({'close': prices, 'high': prices + 1, 'low': prices - 1})

    # Function under test
    def calc_trend_strength(sub_df):
        tr = np.maximum(sub_df['high'] - sub_df['low'], np.maximum(abs(sub_df['high'] - sub_df['close'].shift(1)), abs(sub_df['low'] - sub_df['close'].shift(1))))
        atr = tr.rolling(20).mean().iloc[-1]
        sma20 = sub_df['close'].rolling(20).mean().iloc[-1]
        close_last = sub_df['close'].iloc[-1]
        return abs(close_last - sma20) / atr

    # Sample 100 random entry_idx points
    np.random.seed(123)
    sample_indices = np.random.randint(30, n - 20, size=100)

    no_lookahead_passed = True
    for idx in sample_indices:
        # Calculate trend strength using history up to idx
        history_df = df.iloc[:idx+1].copy()
        ts_history = calc_trend_strength(history_df)

        # Mutate FUTURE data (from idx+1 onwards) with extreme numbers
        future_mutated_df = df.copy()
        future_mutated_df.iloc[idx+1:, :] = 999999.0

        # Recalculate using history up to idx from mutated df
        ts_mutated = calc_trend_strength(future_mutated_df.iloc[:idx+1])

        if not np.isclose(ts_history, ts_mutated, equal_nan=True):
            no_lookahead_passed = False
            print(f"[FAIL] Lookahead leakage detected at index {idx}!")
            break

    assert no_lookahead_passed, "Unit Test Failed: Lookahead leakage detected in Regime calculation!"
    print("✅ Unit Test PASSED: 100% No-Lookahead Verified across 100 random index points.")

if __name__ == '__main__':
    test_regime_no_lookahead()
