import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD

def main():
    print("=" * 85)
    print("      OFFICIAL 2025 FULL-YEAR BACKTEST REPORT (JAN 01, 2025 - DEC 31, 2025)      ")
    print("=" * 85)

    db_oi = 'D:/XNLH/data/alpha_os.db'
    db_price = 'D:/XNLH/data/clean_data.db'

    conn_oi = sqlite3.connect(db_oi)
    conn_price = sqlite3.connect(db_price)

    symbols = ['BTC', 'ZEC', 'HYPE']
    weights = {'BTC': 0.33, 'HYPE': 0.33, 'ZEC': 0.34}

    start_date = '2025-01-01'
    end_date = '2025-12-31'

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)

    eqs = {}
    dfs_6h = {}
    perfs = {}
    trades_all = {}

    for sym in symbols:
        price_sym = f"{sym}-BINANCE"
        df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol='{price_sym}' AND ts >= '2024-12-15' AND ts <= '2026-01-05' ORDER BY ts ASC", conn_price)
        df_o = pd.read_sql_query(f"SELECT ts, oi_value AS sum_open_interest FROM open_interest WHERE symbol='{sym}' AND ts >= '2024-12-15' AND ts <= '2026-01-05' ORDER BY ts ASC", conn_oi)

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

        # Slice to 2025
        start_ts = pd.to_datetime('2025-01-01 00:00:00')
        end_ts = pd.to_datetime('2025-12-31 23:59:59')

        # For HYPE, it started on 2025-05-30
        if sym == 'HYPE':
            start_ts = pd.to_datetime('2025-05-30 18:00:00')

        eq_window = eq.loc[start_ts:end_ts]
        eq_norm = eq_window / eq_window.iloc[0]

        eqs[sym] = eq_norm
        dfs_6h[sym] = merged_6h.loc[start_ts:end_ts]
        perfs[sym] = perf

        # Trades in 2025
        t_win = []
        max_idx = len(merged_6h) - 1
        for t in trades:
            e_idx = min(t['entry_idx'], max_idx)
            e_ts = merged_6h.index[e_idx]
            if e_ts >= start_ts and e_ts <= end_ts:
                t_win.append(t)
        trades_all[sym] = t_win

    # 1. Individual Symbol Results
    print("\n--- 2025 INDIVIDUAL SYMBOL PERFORMANCE ---")
    for sym in symbols:
        t_count = len(trades_all[sym])
        win_count = sum(1 for t in trades_all[sym] if t['return'] > 0)
        win_rate = (win_count / t_count * 100) if t_count > 0 else 0.0
        ret_val = (eqs[sym].iloc[-1] - 1.0) * 100
        data_note = "(Full Year 2025)" if sym != 'HYPE' else "(Listed May 30, 2025 -> Dec 31)"
        print(f"  [{sym:<4}] {data_note:<32} Trades: {t_count:<3} | Win Rate: {win_rate:.1f}% ({win_count}/{t_count}) | Return: {ret_val:+.2f}% ({eqs[sym].iloc[-1]:.2f}x)")

    # 2. Portfolio Compounding Result in 2025
    # Use BTC timeline as base
    common_idx = dfs_6h['BTC'].index
    portfolio_eq = np.ones(len(common_idx)) * 547.0

    for i in range(1, len(common_idx)):
        bar_ret = 0.0
        for sym in symbols:
            # Reindex each symbol eq to common_idx
            eq_sym = eqs[sym].reindex(common_idx).ffill().bfill()
            ret_i = (eq_sym.iloc[i] - eq_sym.iloc[i-1]) / eq_sym.iloc[i-1]
            bar_ret += ret_i * weights[sym]
        portfolio_eq[i] = portfolio_eq[i-1] * (1.0 + bar_ret)

    df_res = pd.DataFrame({'equity': portfolio_eq}, index=common_idx)
    tot_ret = (df_res['equity'].iloc[-1] / df_res['equity'].iloc[0]) - 1.0

    # MDD
    df_res['cummax'] = df_res['equity'].cummax()
    df_res['drawdown'] = (df_res['equity'] - df_res['cummax']) / df_res['cummax']
    max_dd = df_res['drawdown'].min()

    print(f"\n--- 2025 COMPOUNDING PORTFOLIO SUMMARY ---")
    print(f"  Initial Equity (Jan 01, 2025) : $547.00 USDT")
    print(f"  Final Equity (Dec 31, 2025)   : ${df_res['equity'].iloc[-1]:.2f} USDT")
    print(f"  2025 Full-Year Return         : +{tot_ret * 100:.2f}% ({(tot_ret+1):.2f} 倍复利翻倍！)")
    print(f"  2025 Max Drawdown (MDD)       : {max_dd * 100:.2f}%")

    conn_oi.close()
    conn_price.close()

if __name__ == '__main__':
    main()
