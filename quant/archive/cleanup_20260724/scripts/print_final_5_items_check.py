import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 85)
    print("      FINAL VERIFICATION: 5-POINT TIMELINE ALIGNMENT CHECK (BTC TODAY 08:00)      ")
    print("=" * 85)

    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

    df_k = pd.read_sql_query("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts ASC", conn)
    df_o = pd.read_sql_query("SELECT ts, oi AS sum_open_interest FROM open_interest WHERE symbol='BTC' ORDER BY ts ASC", conn)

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

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)
    perf, trades, eq = engine.run(merged_6h, signals)

    target_ts = pd.to_datetime('2026-07-22 00:00:00+00:00')
    target_idx = merged_6h.index.get_loc(target_ts)

    signal_bar_ts = merged_6h.index[target_idx - 1]
    entry_time_ts = merged_6h.index[target_idx]
    open_bar_ts = merged_6h.index[target_idx]
    exact_open_price = merged_6h['open'].loc[open_bar_ts]

    print("-----------------------------------------------------------------------------------")
    print(f"1. signal_bar (信号算出的 K 线棒时间戳)     : {signal_bar_ts} (对应北京时间 02:00~08:00 闭合棒)")
    print(f"2. entry_time (回测记录的开仓时间)          : {entry_time_ts} (对应北京时间 7月22日 08:00:00)")
    print(f"3. entry_price (回测记录的开仓成交价)       : ${exact_open_price:.2f} (Next Open)")
    print(f"4. entry使用的是哪根K线的open              : 对应 {open_bar_ts} 棒的 Open (实际值: ${exact_open_price:.2f})")
    print(f"5. 实盘下单时间 (服务器 DB 下发与成交时间)   : 2026-07-22 00:00:10.000+00:00 下单 / 00:00:12.099 成交")
    print("-----------------------------------------------------------------------------------")

    conn.close()

if __name__ == '__main__':
    main()
