import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 80)
    print("      OFFICIAL HALF-YEAR (JAN 01 - JUL 22) COMPOUNDING BACKTEST REPORT      ")
    print("=" * 80)

    db_path = 'quant/data/all_3_july.db'
    if not os.path.exists(db_path):
        db_path = 'D:/XNLH/quant/data/all_3_july.db'

    conn = sqlite3.connect(db_path)

    start_date = pd.to_datetime('2026-01-01 00:00:00+00:00')
    end_date = pd.to_datetime('2026-07-22 23:59:59+00:00')

    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.33, 'HYPE': 0.33, 'ZEC': 0.34}

    dfs_6h = {}
    signals_dict = {}

    for sym in symbols:
        df_k = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts ASC", conn)
        df_o = pd.read_sql_query(f"SELECT ts, oi AS sum_open_interest FROM open_interest WHERE symbol='{sym}' ORDER BY ts ASC", conn)

        df_k['ts'] = pd.to_datetime(df_k['ts'], utc=True)
        df_o['ts'] = pd.to_datetime(df_o['ts'], utc=True)

        merged = pd.merge_asof(df_k.sort_values('ts'), df_o[['ts', 'sum_open_interest']].sort_values('ts'), on='ts').set_index('ts')

        merged_6h = merged.resample('6h').agg({
            'sum_open_interest': 'last',
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
        }).dropna()

        merged_6h['factor'] = merged_6h['sum_open_interest'].pct_change(1)
        signals = generate_signals(merged_6h)

        # Slice from Jan 01 to Jul 22
        merged_6h_sub = merged_6h.loc[start_date:end_date]
        signals_sub = signals.reindex(merged_6h_sub.index).fillna(0)

        dfs_6h[sym] = merged_6h_sub
        signals_dict[sym] = signals_sub

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)

    perfs = {}
    trades_all = {}
    eqs = {}

    for sym in symbols:
        perf, trades, eq = engine.run(dfs_6h[sym], signals_dict[sym])
        perfs[sym] = perf
        trades_all[sym] = trades
        eqs[sym] = eq

    # Align Equity Curves for Portfolio Compounding
    common_idx = dfs_6h['BTC'].index
    portfolio_eq = np.ones(len(common_idx)) * 547.0 # Initial Capital $547 USDT

    for i in range(1, len(common_idx)):
        bar_ret = 0.0
        for sym in symbols:
            eq_sym = eqs[sym].reindex(common_idx).ffill().bfill()
            ret_i = (eq_sym.iloc[i] - eq_sym.iloc[i-1]) / eq_sym.iloc[i-1]
            bar_ret += ret_i * weights[sym]
        portfolio_eq[i] = portfolio_eq[i-1] * (1.0 + bar_ret)

    final_capital = portfolio_eq[-1]
    total_return = (final_capital - 547.0) / 547.0

    print(f"\n--- COMPOUNDING PORTFOLIO PERFORMANCE (JAN 01 - JUL 22) ---")
    print(f"  Initial Capital      : $547.00 USDT")
    print(f"  Final Equity         : ${final_capital:.2f} USDT")
    print(f"  Total Return         : +{total_return * 100:.2f}%")
    print(f"  Total Profit         : +${final_capital - 547.0:.2f} USDT")

    print("\n--- INDIVIDUAL SYMBOL STATS (JAN 01 - JUL 22) ---")
    for sym in symbols:
        t_count = len(trades_all[sym])
        win_count = sum(1 for t in trades_all[sym] if t['return'] > 0)
        win_rate = win_count / t_count if t_count > 0 else 0.0
        single_ret = (eqs[sym].iloc[-1] - eqs[sym].iloc[0]) / eqs[sym].iloc[0]
        print(f"  [{sym}] Total Trades: {t_count} | Win Rate: {win_rate*100:.1f}% ({win_count}/{t_count}) | Single Asset Return: {single_ret*100:+.2f}%")

    conn.close()

if __name__ == '__main__':
    main()
