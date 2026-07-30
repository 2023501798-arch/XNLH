import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 80)
    print("      MONTH-BY-MONTH PERFORMANCE BREAKDOWN (JAN 2026 - JUL 2026)      ")
    print("=" * 80)

    db_oi = 'D:/XNLH/data/alpha_os.db'
    db_price = 'D:/XNLH/data/clean_data.db'

    conn_oi = sqlite3.connect(db_oi)
    conn_price = sqlite3.connect(db_price)

    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.33, 'HYPE': 0.33, 'ZEC': 0.34}

    start_date = '2026-01-01'
    end_date = '2026-07-20'

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)

    eqs = {}
    dfs_6h = {}

    for sym in symbols:
        df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol='{sym}' AND ts >= '{start_date}' AND ts <= '{end_date}' ORDER BY ts ASC", conn_price)
        df_o = pd.read_sql_query(f"SELECT ts, oi_value AS sum_open_interest FROM open_interest WHERE symbol='{sym}' AND ts >= '{start_date}' AND ts <= '{end_date}' ORDER BY ts ASC", conn_oi)

        if len(df_p) == 0:
            df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '{start_date}' AND ts <= '{end_date}' ORDER BY ts ASC", conn_oi)

        df_p['ts'] = pd.to_datetime(df_p['ts'])
        df_o['ts'] = pd.to_datetime(df_o['ts'])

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

    # Reindex to common timeline
    common_idx = dfs_6h['BTC'].index
    portfolio_eq = np.ones(len(common_idx)) * 547.0

    for i in range(1, len(common_idx)):
        bar_ret = 0.0
        for sym in symbols:
            eq_sym = eqs[sym].reindex(common_idx).ffill().bfill()
            ret_i = (eq_sym.iloc[i] - eq_sym.iloc[i-1]) / eq_sym.iloc[i-1]
            bar_ret += ret_i * weights[sym]
        portfolio_eq[i] = portfolio_eq[i-1] * (1.0 + bar_ret)

    df_res = pd.DataFrame({'equity': portfolio_eq}, index=common_idx)
    
    # Resample monthly
    monthly = df_res.resample('M').agg({'equity': ['first', 'last']})
    monthly['monthly_return'] = (monthly[('equity', 'last')] - monthly[('equity', 'first')]) / monthly[('equity', 'first')]

    print("\nMonthly Equity & Returns (Starting Capital $547):")
    print(monthly[['equity', 'monthly_return']].to_string())

    conn_oi.close()
    conn_price.close()

if __name__ == '__main__':
    main()
