import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD

def main():
    print("=" * 85)
    print("      COMPREHENSIVE PROFESSIONAL QUANT METRICS CALCULATOR      ")
    print("=" * 85)

    db_oi = 'D:/XNLH/data/alpha_os.db'
    db_price = 'D:/XNLH/data/clean_data.db'

    conn_oi = sqlite3.connect(db_oi)
    conn_price = sqlite3.connect(db_price)

    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.33, 'HYPE': 0.33, 'ZEC': 0.34}

    start_date = '2026-01-01'
    end_date = '2026-07-22'

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)

    perfs = {}
    trades_all = {}
    eqs = {}
    dfs_6h = {}
    all_trade_records = []

    for sym in symbols:
        df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol='{sym}' AND ts >= '{start_date}' AND ts <= '{end_date}' ORDER BY ts ASC", conn_price)
        df_o = pd.read_sql_query(f"SELECT ts, oi_value AS sum_open_interest FROM open_interest WHERE symbol='{sym}' AND ts >= '{start_date}' AND ts <= '{end_date}' ORDER BY ts ASC", conn_oi)

        if len(df_p) == 0:
            df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '{start_date}' AND ts <= '{end_date}' ORDER BY ts ASC", conn_oi)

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
        perfs[sym] = perf
        trades_all[sym] = trades
        for t in trades:
            t['symbol'] = sym
            all_trade_records.append(t)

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

    # Portfolio Returns
    df_res['returns'] = df_res['equity'].pct_change().fillna(0)
    
    # 1. Total Return & Compound Return
    total_ret = (df_res['equity'].iloc[-1] / df_res['equity'].iloc[0]) - 1.0
    days = (common_idx[-1] - common_idx[0]).days
    ann_ret = ((1.0 + total_ret) ** (365.0 / days)) - 1.0

    # 2. Volatility & Ratios
    # 4 bars per day -> 4 * 365 = 1460 6H bars per year
    ann_vol = df_res['returns'].std() * np.sqrt(1460)
    risk_free_rate = 0.02
    sharpe = (ann_ret - risk_free_rate) / ann_vol if ann_vol > 0 else 0

    downside_std = df_res[df_res['returns'] < 0]['returns'].std() * np.sqrt(1460)
    sortino = (ann_ret - risk_free_rate) / downside_std if downside_std > 0 else 0

    # MDD
    df_res['cummax'] = df_res['equity'].cummax()
    df_res['drawdown'] = (df_res['equity'] - df_res['cummax']) / df_res['cummax']
    max_dd = df_res['drawdown'].min()
    calmar = ann_ret / abs(max_dd) if max_dd < 0 else 0

    # Trade stats
    returns_arr = np.array([t['return'] for t in all_trade_records])
    win_trades = returns_arr[returns_arr > 0]
    loss_trades = returns_arr[returns_arr < 0]

    win_rate = len(win_trades) / len(returns_arr) if len(returns_arr) > 0 else 0
    avg_win = np.mean(win_trades) if len(win_trades) > 0 else 0
    avg_loss = abs(np.mean(loss_trades)) if len(loss_trades) > 0 else 0
    payoff_ratio = avg_win / avg_loss if avg_loss > 0 else 0

    gross_profit = np.sum(win_trades)
    gross_loss = abs(np.sum(loss_trades))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0

    print(f"\n--- PORTFOLIO METRICS SUMMARY ---")
    print(f"  Initial Equity       : ${df_res['equity'].iloc[0]:.2f}")
    print(f"  Final Equity         : ${df_res['equity'].iloc[-1]:.2f}")
    print(f"  Total Net Return     : +{total_ret * 100:.2f}% ({(total_ret+1):.2f}x)")
    print(f"  Annualized Return    : +{ann_ret * 100:.2f}%")
    print(f"  Annualized Volatility: {ann_vol * 100:.2f}%")
    print(f"  Sharpe Ratio         : {sharpe:.2f}")
    print(f"  Sortino Ratio        : {sortino:.2f}")
    print(f"  Max Drawdown (MDD)   : {max_dd * 100:.2f}%")
    print(f"  Calmar Ratio         : {calmar:.2f}")
    print(f"  Total Trades Count   : {len(all_trade_records)}")
    print(f"  Overall Win Rate     : {win_rate * 100:.2f}% ({len(win_trades)}/{len(all_trade_records)})")
    print(f"  Profit Factor (PF)   : {profit_factor:.2f}")
    print(f"  Payoff Ratio (Win/Loss): {payoff_ratio:.2f}")
    print(f"  Avg Win per Trade    : +{avg_win * 100:.2f}%")
    print(f"  Avg Loss per Trade   : -{avg_loss * 100:.2f}%")

    conn_oi.close()
    conn_price.close()

if __name__ == '__main__':
    main()
