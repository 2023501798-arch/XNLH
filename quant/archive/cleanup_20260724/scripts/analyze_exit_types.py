import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD

def main():
    print("=" * 85)
    print("      DEEP EXIT-TYPE BREAKDOWN (2025-05-01 TO 2026-07-22)      ")
    print("=" * 85)

    db_oi = 'D:/XNLH/data/alpha_os.db'
    db_price = 'D:/XNLH/data/clean_data.db'

    conn_oi = sqlite3.connect(db_oi)
    conn_price = sqlite3.connect(db_price)

    symbols = ['BTC', 'HYPE', 'ZEC']
    start_date = '2025-05-01'
    end_date = '2026-07-22'

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)

    all_trades = []

    for sym in symbols:
        price_sym = f"{sym}-BINANCE"
        df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol='{price_sym}' AND ts >= '2025-04-15' AND ts <= '{end_date}' ORDER BY ts ASC", conn_price)
        df_o = pd.read_sql_query(f"SELECT ts, oi_value AS sum_open_interest FROM open_interest WHERE symbol='{sym}' AND ts >= '2025-04-15' AND ts <= '{end_date}' ORDER BY ts ASC", conn_oi)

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

        start_ts = pd.to_datetime(start_date)
        max_idx = len(merged_6h) - 1
        for t in trades:
            e_idx = min(t['entry_idx'], max_idx)
            e_ts = merged_6h.index[e_idx]
            if e_ts >= start_ts:
                t['symbol'] = sym
                t['entry_time'] = e_ts
                all_trades.append(t)

    df_t = pd.DataFrame(all_trades)
    total_count = len(df_t)
    win_count = len(df_t[df_t['return'] > 0])
    win_rate = win_count / total_count if total_count > 0 else 0

    print(f"Total Trades Analyzed (2025.05 - 2026.07): {total_count} 笔")
    print(f"Overall Win Rate                          : {win_rate*100:.2f}% ({win_count}/{total_count})\n")

    # Group by exit_type
    exit_groups = df_t.groupby('exit_type')

    print(f"{'Exit Type (离场类型)':<22} | {'笔数 (Count)':<12} | {'占总笔数比例':<12} | {'其中盈利笔数':<12} | {'其中亏损笔数':<12} | {'平均单笔收益':<14}")
    print("-" * 105)

    for etype, group in exit_groups:
        cnt = len(group)
        pct_of_total = (cnt / total_count) * 100
        wins = len(group[group['return'] > 0])
        losses = len(group[group['return'] < 0])
        avg_ret = group['return'].mean() * 100
        print(f"{etype:<25} | {cnt:<12} | {pct_of_total:>10.1f}% | {wins:<12} | {losses:<12} | {avg_ret:>+13.2f}%")

    print("\n--- DETAILED SUB-BREAKDOWN BY EXIT TYPE ---")
    
    # 1. Take Profit 5%
    tp_df = df_t[df_t['exit_type'].str.contains('take_profit', case=False, na=False)]
    print(f"1. 硬止盈 5% (Take Profit) : {len(tp_df)} 笔 (占总交易 {len(tp_df)/total_count*100:.1f}%), 平均收益 {tp_df['return'].mean()*100:+.2f}%")

    # 2. Trailing SL 4%
    trail_df = df_t[df_t['exit_type'].str.contains('trailing_sl', case=False, na=False)]
    trail_wins = len(trail_df[trail_df['return'] > 0])
    trail_losses = len(trail_df[trail_df['return'] < 0])
    print(f"2. 动态移动止损 (Trailing SL): {len(trail_df)} 笔 (占总交易 {len(trail_df)/total_count*100:.1f}%), 盈利 {trail_wins} 笔 / 亏损 {trail_losses} 笔, 平均收益 {trail_df['return'].mean()*100:+.2f}%")

    # 3. Fixed SL 5%
    sl_df = df_t[df_t['exit_type'].str.contains('fixed_sl|stop_loss', case=False, na=False)]
    print(f"3. 5% 硬止损 (Fixed Stop Loss): {len(sl_df)} 笔 (占总交易 {len(sl_df)/total_count*100:.1f}%), 平均亏损 {sl_df['return'].mean()*100:+.2f}%")

    # 4. Signal Exit / Reversal
    sig_df = df_t[df_t['exit_type'].str.contains('signal', case=False, na=False)]
    sig_wins = len(sig_df[sig_df['return'] > 0])
    sig_losses = len(sig_df[sig_df['return'] < 0])
    print(f"4. 信号调仓/反转平仓 (Signal Exit): {len(sig_df)} 笔 (占总交易 {len(sig_df)/total_count*100:.1f}%), 盈利 {sig_wins} 笔 / 亏损 {sig_losses} 笔, 平均收益 {sig_df['return'].mean()*100:+.2f}%")

    # 5. Timeout
    tout_df = df_t[df_t['exit_type'].str.contains('timeout', case=False, na=False)]
    if len(tout_df) > 0:
        print(f"5. 24h 超时强平 (Timeout Exit) : {len(tout_df)} 笔 (占总交易 {len(tout_df)/total_count*100:.1f}%), 平均收益 {tout_df['return'].mean()*100:+.2f}%")

    conn_oi.close()
    conn_price.close()

if __name__ == '__main__':
    main()
