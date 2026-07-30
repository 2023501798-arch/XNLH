import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 85)
    print("      OFFICIAL BINANCE DATASET JULY (JUL 01 - JUL 22) BACKTEST REPORT      ")
    print("=" * 85)

    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

    start_date = pd.to_datetime('2026-07-01 00:00:00+00:00')
    end_date = pd.to_datetime('2026-07-22 23:59:59+00:00')

    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.33, 'HYPE': 0.33, 'ZEC': 0.34}

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)

    perfs = {}
    trades_all = {}
    eqs = {}
    dfs_6h = {}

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

        # Run on full merged_6h, then slice equity curve to July
        perf, trades, eq = engine.run(merged_6h, signals)

        eq_july = eq.loc[start_date:end_date]
        eq_july_norm = eq_july / eq_july.iloc[0]

        eqs[sym] = eq_july_norm
        dfs_6h[sym] = merged_6h.loc[start_date:end_date]

        # Filter trades in July
        t_july = []
        for t in trades:
            e_ts = merged_6h.index[min(t['entry_idx'], len(merged_6h)-1)]
            if e_ts >= start_date and e_ts <= end_date:
                t_july.append(t)
        trades_all[sym] = t_july

    # Portfolio compounding in July
    common_idx = dfs_6h['BTC'].index
    portfolio_eq = np.ones(len(common_idx)) * 547.0 # Starting $547 USDT on Jul 01

    for i in range(1, len(common_idx)):
        bar_ret = 0.0
        for sym in symbols:
            eq_sym = eqs[sym].reindex(common_idx).ffill().bfill()
            ret_i = (eq_sym.iloc[i] - eq_sym.iloc[i-1]) / eq_sym.iloc[i-1]
            bar_ret += ret_i * weights[sym]
        portfolio_eq[i] = portfolio_eq[i-1] * (1.0 + bar_ret)

    final_capital = portfolio_eq[-1]
    total_return = (final_capital - 547.0) / 547.0

    print(f"\n--- JULY BINANCE OFFICIAL DATA PERFORMANCE (JUL 01 - JUL 22) ---")
    print(f"  Jul 01 Capital       : $547.00 USDT")
    print(f"  Jul 22 Equity        : ${final_capital:.2f} USDT")
    print(f"  July Net Return      : +{total_return * 100:.2f}%")
    print(f"  July Profit Amount   : +${final_capital - 547.0:.2f} USDT")

    print("\n--- JULY INDIVIDUAL SYMBOL STATS (JUL 01 - JUL 22) ---")
    for sym in symbols:
        t_count = len(trades_all[sym])
        win_count = sum(1 for t in trades_all[sym] if t['return'] > 0)
        win_rate = win_count / t_count if t_count > 0 else 0.0
        single_ret = (eqs[sym].iloc[-1] - 1.0)
        print(f"  [{sym}] July Trades: {t_count} | Win Rate: {win_rate*100:.1f}% ({win_count}/{t_count}) | July Return: {single_ret*100:+.2f}%")

    conn.close()

if __name__ == '__main__':
    main()
