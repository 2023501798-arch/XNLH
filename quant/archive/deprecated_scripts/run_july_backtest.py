import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, 'D:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
import os

from backtest.engine import SLTPEngine

def run_july_backtest():
    print("======================================================================================")
    print("           【XNLH 策略回测审计: 2026-07-01 至 2026-07-27 (整个7月份)】")
    print("======================================================================================")

    os_db_path = '/opt/xnlh/data/alpha_os.db' if os.path.exists('/opt/xnlh/data/alpha_os.db') else 'D:/XNLH/data/alpha_os.db'
    conn = sqlite3.connect(os_db_path)

    symbols = ['BTC', 'HYPE', 'ZEC']
    data_dict = {}

    for sym in symbols:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
        if len(oi) == 0 or len(price) == 0:
            continue
        oi['ts'] = pd.to_datetime(oi['ts'])
        price['ts'] = pd.to_datetime(price['ts'])
        merged = oi.set_index('ts').join(price.set_index('ts'), how='inner').dropna()
        merged_6h = merged.resample('6h').agg({
            'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
        }).dropna()
        merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
        
        # 截取 2026-07-01 至今的数据 (向前多留 24 根算 percentile 预热)
        start_filter = pd.to_datetime('2026-06-25')
        end_filter = pd.to_datetime('2026-07-28')
        merged_july = merged_6h[(merged_6h.index >= start_filter) & (merged_6h.index <= end_filter)]
        data_dict[sym] = merged_july

    conn.close()

    LOOKBACK = 24
    THRESHOLD = 20
    engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33, fee=0.0005, slippage=0.0001, max_hold=4)

    # 各标的 7 月份独立与组合表现
    print("\n>>> 【一、 各标的在 7 月份 (07-01 ~ 07-27) 的独立回测表现】:\n")
    print(f"{'标的':<6} | {'总交易笔数':<10} | {'盈利笔数':<8} | {'胜率 (WinRate)':<14} | {'单币收益率':<12} | {'单币累计PnL (500U本金)'}")
    print("-" * 80)

    july_all_trades = []
    portfolio_eq = None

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

        # 只看 07-01 以后的交易
        metrics, t_list, eq = engine.run(data, signals)
        july_t = []
        for t in t_list:
            t_dict = dict(t) if isinstance(t, dict) else t.__dict__ if hasattr(t, '__dict__') else {}
            entry_idx = t_dict.get('entry_idx')
            if entry_idx is not None and entry_idx < len(data):
                entry_time = data.index[entry_idx]
                if entry_time >= pd.to_datetime('2026-07-01'):
                    t_dict['symbol'] = sym
                    t_dict['entry_time'] = entry_time
                    july_t.append(t_dict)
                    july_all_trades.append(t_dict)

        df_july_t = pd.DataFrame(july_t)
        if len(df_july_t) > 0:
            win_count = len(df_july_t[df_july_t['return'] > 0])
            win_rate = win_count / len(df_july_t) * 100
            ret_sum = df_july_t['return'].sum() * 100
            pnl_val = df_july_t['return'].sum() * (500 * 0.33)
            print(f"{sym:<6} | {len(df_july_t):<10} | {win_count:<8} | {win_rate:<14.1f}% | {ret_sum:<+12.2f}% | {pnl_val:<+15.2f} USDT")
        else:
            print(f"{sym:<6} | 0 笔交易")

    print("-" * 80)

    # 组合汇总统计
    print("\n>>> 【二、 7 月份组合整体对账与风控指标】:")
    df_all = pd.DataFrame(july_all_trades)
    if len(df_all) > 0:
        df_all['is_win'] = df_all['return'] > 0
        total_trades = len(df_all)
        win_trades = len(df_all[df_all['is_win']])
        loss_trades = total_trades - win_trades
        total_win_rate = win_trades / total_trades * 100

        # 简单等权组合累计收益
        # 每笔交易使用 33% 仓位
        trade_pnls = df_all['return'] * (500 * 0.33)
        total_pnl = trade_pnls.sum()
        total_ret_pct = (total_pnl / 500) * 100

        print(f"  - 7月份总成交笔数 : {total_trades} 笔")
        print(f"  - 盈利笔数 / 亏损笔数: {win_trades} 笔 / {loss_trades} 笔")
        print(f"  - 7月份总体胜率    : {total_win_rate:.1f}%")
        print(f"  - 500U本金基准净收益: {total_pnl:+.2f} USDT ({total_ret_pct:+.2f}%)")
        print(f"  - 平均单笔浮动收益  : {df_all['return'].mean()*100:+.2f}%")
    else:
        print("  7 月份无交易。")

    print("======================================================================================\n")

if __name__ == '__main__':
    run_july_backtest()
