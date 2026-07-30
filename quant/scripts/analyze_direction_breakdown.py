import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, 'D:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
import os

from backtest.engine import SLTPEngine

def analyze_direction_breakdown():
    print("======================================================================================")
    print("                 【XNLH 交易方向 (LONG vs SHORT) 多空统计细分报告】")
    print("======================================================================================")

    log_db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'D:/XNLH/data/trading_log.db'
    os_db_path = '/opt/xnlh/data/alpha_os.db' if os.path.exists('/opt/xnlh/data/alpha_os.db') else 'D:/XNLH/data/alpha_os.db'

    # -------------------------------------------------------------------------
    # PART 1: 实盘交易统计 (Live Trading Statistics)
    # -------------------------------------------------------------------------
    conn_log = sqlite3.connect(log_db_path)
    df_live = pd.read_sql('SELECT trade_id, symbol, direction, entry_price, exit_price, pnl, pnl_pct, reason FROM trades WHERE exit_price IS NOT NULL', conn_log)
    conn_log.close()

    print("\n>>> 【一、 实盘运行（7月20日~7月26日）多空方向细分统计】:")
    if len(df_live) > 0:
        df_live['direction'] = df_live['direction'].str.upper()
        df_live['is_win'] = df_live['pnl'] > 0

        long_trades = df_live[df_live['direction'] == 'LONG']
        short_trades = df_live[df_live['direction'] == 'SHORT']

        print(f"  总成交笔数: {len(df_live)} 笔 | 胜率: {(df_live['is_win'].mean()*100):.1f}% | 累计净收益: {df_live['pnl'].sum():+.4f} USDT")
        print("-" * 75)
        print(f"  1. 做多 (LONG) 统计:")
        print(f"     - 总做多笔数 : {len(long_trades)} 笔")
        print(f"     - 做多盈利笔数: {len(long_trades[long_trades['is_win']])} 笔 (胜率: {(len(long_trades[long_trades['is_win']])/len(long_trades)*100 if len(long_trades)>0 else 0):.1f}%)")
        print(f"     - 做多亏损笔数: {len(long_trades[~long_trades['is_win']])} 笔")
        print(f"     - 做多累计收益: {long_trades['pnl'].sum():+.4f} USDT")
        print("-" * 75)
        print(f"  2. 做空 (SHORT) 统计:")
        print(f"     - 总做空笔数 : {len(short_trades)} 笔")
        print(f"     - 做空盈利笔数: {len(short_trades[short_trades['is_win']])} 笔 (胜率: {(len(short_trades[short_trades['is_win']])/len(short_trades)*100 if len(short_trades)>0 else 0):.1f}%)")
        print(f"     - 做空亏损笔数: {len(short_trades[~short_trades['is_win']])} 笔")
        print(f"     - 做空累计收益: {short_trades['pnl'].sum():+.4f} USDT")
    else:
        print("  暂无已结实盘交易。")

    # -------------------------------------------------------------------------
    # PART 2: 2026 YTD 回测大样本统计 (Backtest 2026 YTD Statistics)
    # -------------------------------------------------------------------------
    conn_os = sqlite3.connect(os_db_path)
    symbols = ['BTC', 'HYPE', 'ZEC']
    data_dict = {}

    for sym in symbols:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        if len(oi) == 0 or len(price) == 0:
            continue
        oi['ts'] = pd.to_datetime(oi['ts'])
        price['ts'] = pd.to_datetime(price['ts'])
        merged = oi.set_index('ts').join(price.set_index('ts'), how='inner').dropna()
        merged_6h = merged.resample('6h').agg({
            'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
        }).dropna()
        merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
        data_dict[sym] = merged_6h

    conn_os.close()

    LOOKBACK = 24
    THRESHOLD = 20
    engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33, fee=0.0007, max_hold=4)

    bt_trades = []
    for sym, data in data_dict.items():
        factor = data['factor'].dropna()
        signals = pd.Series(0, index=factor.index)
        for i in range(LOOKBACK, len(factor)):
            current = factor.iloc[i]
            window = factor.iloc[i-LOOKBACK:i]
            p_high = np.percentile(window, 100 - THRESHOLD)
            p_low = np.percentile(window, THRESHOLD)
            if current >= p_high:
                signals.iloc[i] = 1
            elif current <= p_low:
                signals.iloc[i] = -1

        metrics, t_list, eq = engine.run(data, signals)
        for t in t_list:
            t_dict = dict(t) if isinstance(t, dict) else t.__dict__ if hasattr(t, '__dict__') else {}
            t_dict['symbol'] = sym
            t_dict['dir_str'] = 'LONG' if t_dict.get('direction', 1) == 1 else 'SHORT'
            bt_trades.append(t_dict)

    df_bt = pd.DataFrame(bt_trades)

    print("\n>>> 【二、 2026年至今回测大样本（2026-01-01~至今）多空方向细分统计】:")
    if len(df_bt) > 0:
        df_bt['is_win'] = df_bt['return'] > 0

        bt_long = df_bt[df_bt['dir_str'] == 'LONG']
        bt_short = df_bt[df_bt['dir_str'] == 'SHORT']

        print(f"  总回测笔数: {len(df_bt)} 笔 | 总体胜率: {(df_bt['is_win'].mean()*100):.1f}%")
        print("-" * 75)
        print(f"  1. 回测-做多 (LONG) 细分:")
        print(f"     - 做多总笔数  : {len(bt_long)} 笔")
        print(f"     - 做多盈利笔数: {len(bt_long[bt_long['is_win']])} 笔 (胜率: {(len(bt_long[bt_long['is_win']])/len(bt_long)*100):.1f}%)")
        print(f"       * 触发止盈 (Take Profit) : {len(bt_long[bt_long['exit_type']=='take_profit'])} 笔")
        print(f"       * 触发移动止盈/信号平仓   : {len(bt_long[(bt_long['is_win']) & (bt_long['exit_type']!='take_profit')])} 笔")
        print(f"     - 做多亏损笔数: {len(bt_long[~bt_long['is_win']])} 笔")
        print(f"       * 触发固定止损 (Fixed SL) : {len(bt_long[bt_long['exit_type']=='fixed_sl'])} 笔")
        print(f"       * 触发移动止损/信号出场   : {len(bt_long[(~bt_long['is_win']) & (bt_long['exit_type']!='fixed_sl')])} 笔")
        print(f"     - 做多平均单笔收益: {bt_long['return'].mean()*100:+.2f}%")

        print("-" * 75)
        print(f"  2. 回测-做空 (SHORT) 细分:")
        print(f"     - 做空总笔数  : {len(bt_short)} 笔")
        print(f"     - 做空盈利笔数: {len(bt_short[bt_short['is_win']])} 笔 (胜率: {(len(bt_short[bt_short['is_win']])/len(bt_short)*100):.1f}%)")
        print(f"       * 触发止盈 (Take Profit) : {len(bt_short[bt_short['exit_type']=='take_profit'])} 笔")
        print(f"       * 触发移动止盈/信号平仓   : {len(bt_short[(bt_short['is_win']) & (bt_short['exit_type']!='take_profit')])} 笔")
        print(f"     - 做空亏损笔数: {len(bt_short[~bt_short['is_win']])} 笔")
        print(f"       * 触发固定止损 (Fixed SL) : {len(bt_short[bt_short['exit_type']=='fixed_sl'])} 笔")
        print(f"       * 触发移动止损/信号出场   : {len(bt_short[(~bt_short['is_win']) & (bt_short['exit_type']!='fixed_sl')])} 笔")
        print(f"     - 做空平均单笔收益: {bt_short['return'].mean()*100:+.2f}%")

        print("======================================================================================\n")

if __name__ == '__main__':
    analyze_direction_breakdown()
