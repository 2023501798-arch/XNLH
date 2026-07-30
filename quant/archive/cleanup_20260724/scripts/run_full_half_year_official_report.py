import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 85)
    print("      OFFICIAL 6-MONTH (JAN 01 - JUL 20) COMPOUNDING BACKTEST REPORT      ")
    print("=" * 85)

    db_oi = 'D:/XNLH/data/alpha_os.db'
    db_price = 'D:/XNLH/data/clean_data.db'

    conn_oi = sqlite3.connect(db_oi)
    conn_price = sqlite3.connect(db_price)

    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.33, 'HYPE': 0.33, 'ZEC': 0.34}

    start_date = '2026-01-01'
    end_date = '2026-07-20'

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)

    perfs = {}
    trades_all = {}
    eqs = {}
    dfs_6h = {}

    for sym in symbols:
        df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol='{sym}' AND ts >= '{start_date}' AND ts <= '{end_date}' ORDER BY ts ASC", conn_price)
        df_o = pd.read_sql_query(f"SELECT ts, oi_value AS sum_open_interest FROM open_interest WHERE symbol='{sym}' AND ts >= '{start_date}' AND ts <= '{end_date}' ORDER BY ts ASC", conn_oi)

        if len(df_p) == 0:
            # Fallback to alpha_os ohlcv_1h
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
        perfs[sym] = perf
        trades_all[sym] = trades
        eqs[sym] = eq
        dfs_6h[sym] = merged_6h

    # Reindex to common timeline
    common_idx = dfs_6h['BTC'].index
    portfolio_eq = np.ones(len(common_idx)) * 547.0 # Initial $547 USDT

    for i in range(1, len(common_idx)):
        bar_ret = 0.0
        for sym in symbols:
            eq_sym = eqs[sym].reindex(common_idx).ffill().bfill()
            ret_i = (eq_sym.iloc[i] - eq_sym.iloc[i-1]) / eq_sym.iloc[i-1]
            bar_ret += ret_i * weights[sym]
        portfolio_eq[i] = portfolio_eq[i-1] * (1.0 + bar_ret)

    final_capital = portfolio_eq[-1]
    total_return = (final_capital - 547.0) / 547.0

    print(f"\n--- COMPOUNDING PORTFOLIO PERFORMANCE (JAN 01 - JUL 20) ---")
    print(f"  Initial Capital      : $547.00 USDT")
    print(f"  Final Equity         : ${final_capital:.2f} USDT")
    print(f"  Total Return         : +{total_return * 100:.2f}%")
    print(f"  Total Profit         : +${final_capital - 547.0:.2f} USDT")

    print("\n--- INDIVIDUAL SYMBOL STATS (JAN 01 - JUL 20) ---")
    for sym in symbols:
        t_count = len(trades_all[sym])
        win_count = sum(1 for t in trades_all[sym] if t['return'] > 0)
        win_rate = win_count / t_count if t_count > 0 else 0.0
        single_ret = (eqs[sym].iloc[-1] - eqs[sym].iloc[0]) / eqs[sym].iloc[0]
        print(f"  [{sym}] Total Trades: {t_count} | Win Rate: {win_rate*100:.1f}% ({win_count}/{t_count}) | Single Asset Return: {single_ret*100:+.2f}%")

    conn_oi.close()
    conn_price.close()

if __name__ == '__main__':
    main()
