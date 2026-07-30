import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 85)
    print("      OFFICIAL 5.1 TO NOW (MAY 01 - JUL 22) COMPOUNDING BACKTEST REPORT      ")
    print("=" * 85)

    db_oi = 'D:/XNLH/data/alpha_os.db'
    db_price = 'D:/XNLH/data/clean_data.db'

    conn_oi = sqlite3.connect(db_oi)
    conn_price = sqlite3.connect(db_price)

    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.33, 'HYPE': 0.33, 'ZEC': 0.34}

    start_date = '2026-05-01'
    end_date = '2026-07-22'

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)

    perfs = {}
    trades_all = {}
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

        # Slice to May 01 to Now
        start_ts = pd.to_datetime('2026-05-01 00:00:00')
        eq_sub = eq.loc[start_ts:]
        eq_sub_norm = eq_sub / eq_sub.iloc[0]

        eqs[sym] = eq_sub_norm
        dfs_6h[sym] = merged_6h.loc[start_ts:]

        t_sub = []
        max_idx = len(merged_6h) - 1
        for t in trades:
            e_idx = min(t['entry_idx'], max_idx)
            entry_ts = merged_6h.index[e_idx]
            if entry_ts >= start_ts:
                t_sub.append(t)
        trades_all[sym] = t_sub

    common_idx = dfs_6h['BTC'].index
    portfolio_eq = np.ones(len(common_idx)) * 547.0 # Initial $547 USDT on May 01

    for i in range(1, len(common_idx)):
        bar_ret = 0.0
        for sym in symbols:
            eq_sym = eqs[sym].reindex(common_idx).ffill().bfill()
            ret_i = (eq_sym.iloc[i] - eq_sym.iloc[i-1]) / eq_sym.iloc[i-1]
            bar_ret += ret_i * weights[sym]
        portfolio_eq[i] = portfolio_eq[i-1] * (1.0 + bar_ret)

    final_capital = portfolio_eq[-1]
    total_return = (final_capital - 547.0) / 547.0

    print(f"\n--- COMPOUNDING PORTFOLIO PERFORMANCE (MAY 01 - NOW) ---")
    print(f"  May 01 Capital       : $547.00 USDT")
    print(f"  Current Equity       : ${final_capital:.2f} USDT")
    print(f"  Net Return (5.1-Now) : +{total_return * 100:.2f}% ({(final_capital/547.0):.2f} 倍复利翻倍！)")
    print(f"  Net Profit Amount    : +${final_capital - 547.0:.2f} USDT")

    print("\n--- INDIVIDUAL SYMBOL STATS (MAY 01 - NOW) ---")
    for sym in symbols:
        t_count = len(trades_all[sym])
        win_count = sum(1 for t in trades_all[sym] if t['return'] > 0)
        win_rate = win_count / t_count if t_count > 0 else 0.0
        single_ret = (eqs[sym].iloc[-1] - 1.0)
        print(f"  [{sym}] Trades: {t_count} | Win Rate: {win_rate*100:.1f}% ({win_count}/{t_count}) | Return: {single_ret*100:+.2f}%")

    conn_oi.close()
    conn_price.close()

if __name__ == '__main__':
    main()
