import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 85)
    print("      AUDIT: 5.22 TO 7.22 EQUITY CURVE BREAKDOWN & DRAWDOWN NODES      ")
    print("=" * 85)

    db_oi = 'D:/XNLH/data/alpha_os.db'
    db_price = 'D:/XNLH/data/clean_data.db'

    conn_oi = sqlite3.connect(db_oi)
    conn_price = sqlite3.connect(db_price)

    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.33, 'HYPE': 0.33, 'ZEC': 0.34}

    start_date = '2026-05-22'
    end_date = '2026-07-22'

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)

    eqs = {}
    dfs_6h = {}

    for sym in symbols:
        df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol='{sym}' AND ts >= '2026-01-01' AND ts <= '{end_date}' ORDER BY ts ASC", conn_price)
        df_o = pd.read_sql_query(f"SELECT ts, oi_value AS sum_open_interest FROM open_interest WHERE symbol='{sym}' AND ts >= '2026-01-01' AND ts <= '{end_date}' ORDER BY ts ASC", conn_oi)

        if len(df_p) == 0:
            df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2026-01-01' AND ts <= '{end_date}' ORDER BY ts ASC", conn_oi)

        df_p['ts'] = pd.to_datetime(df_p['ts']).dt.tz_localize(None)
        df_o['ts'] = pd.to_datetime(df_o['ts']).dt.tz_localize(None)

        merged = pd.merge_asof(df_p.sort_values('ts'), df_o[['ts', 'sum_open_interest']].sort_values('ts'), on='ts').set_index('ts')

        merged_6h = merged.resample('6h').agg({
            'sum_open_interest': 'last',
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
        }).dropna()

        merged_6h['factor'] = merged_6h['sum_open_interest'].pct_change(1)
        signals = generate_signals(merged_6h)

        perf, trades, eq = engine.run(merged_6h, signals)
        eqs[sym] = eq
        dfs_6h[sym] = merged_6h

    # Reindex to 5.22 to 7.22 timeline
    start_ts = pd.to_datetime('2026-05-22 00:00:00')
    common_idx = dfs_6h['BTC'].loc[start_ts:].index
    portfolio_eq = np.ones(len(common_idx)) * 547.0

    for i in range(1, len(common_idx)):
        bar_ret = 0.0
        for sym in symbols:
            eq_sym = eqs[sym].loc[start_ts:].reindex(common_idx).ffill().bfill()
            ret_i = (eq_sym.iloc[i] - eq_sym.iloc[i-1]) / eq_sym.iloc[i-1]
            bar_ret += ret_i * weights[sym]
        portfolio_eq[i] = portfolio_eq[i-1] * (1.0 + bar_ret)

    df_res = pd.DataFrame({'equity': portfolio_eq}, index=common_idx)

    # Find peak, trough, and key dates
    print(f"\nEquity Curve Milestone Nodes (5.22 -> 7.22):")
    print(f"  Starting Capital (05-22) : ${df_res['equity'].iloc[0]:.2f}")
    
    # 6.14 - 6.17 Rally
    eq_0614 = df_res.loc['2026-06-14 00:00:00':'2026-06-18 00:00:00']
    print(f"  Pre-Rally (06-14)       : ${eq_0614['equity'].iloc[0]:.2f}")
    print(f"  Post-Rally Peak (06-17) : ${eq_0614['equity'].max():.2f} (Rally Growth: +{((eq_0614['equity'].max()/eq_0614['equity'].iloc[0])-1)*100:.2f}%)")

    # Post-Rally Washout (06-18 -> 07-05)
    peak_idx = df_res['equity'].idxmax()
    min_after_peak = df_res.loc[peak_idx:]['equity'].min()
    min_after_ts = df_res.loc[peak_idx:]['equity'].idxmin()

    print(f"  All-Time Peak in Window  : ${df_res['equity'].max():.2f} at {peak_idx}")
    print(f"  Drawdown Trough          : ${min_after_peak:.2f} at {min_after_ts}")
    print(f"  Final Equity (07-22)     : ${df_res['equity'].iloc[-1]:.2f}")

    conn_oi.close()
    conn_price.close()

if __name__ == '__main__':
    main()
