import sys
import os
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine

def analyze():
    os_db_path = '/opt/xnlh/data/alpha_os.db' if os.path.exists('/opt/xnlh/data/alpha_os.db') else 'd:/XNLH/data/alpha_os.db'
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
        data_dict[sym] = merged_6h

    conn.close()

    LOOKBACK = 24
    THRESHOLD = 20
    engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33, fee=0.0005, slippage=0.0001, max_hold=4)

    all_trades = []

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
            entry_idx = t_dict.get('entry_idx')
            if entry_idx is not None and entry_idx < len(data):
                entry_time = data.index[entry_idx]
                t_dict['symbol'] = sym
                t_dict['entry_time'] = entry_time
                all_trades.append(t_dict)

    df_trades = pd.DataFrame(all_trades)
    df_trades['entry_time'] = pd.to_datetime(df_trades['entry_time'])
    df_trades['utc_hour'] = df_trades['entry_time'].dt.hour
    df_trades['bj_hour'] = (df_trades['utc_hour'] + 8) % 24

    tp_trades = df_trades[df_trades['exit_type'] == 'take_profit']

    print("=== 全历史数据 5% 止盈信号开仓节点统计 ===")
    print(f"总交易笔数: {len(df_trades)}, 触发5%止盈笔数: {len(tp_trades)}\n")

    for h in [2, 8, 14, 20]:
        t_sub = df_trades[df_trades['bj_hour'] == h]
        tp_sub = tp_trades[tp_trades['bj_hour'] == h]
        t_cnt = len(t_sub)
        tp_cnt = len(tp_sub)
        rate = (tp_cnt / t_cnt * 100) if t_cnt > 0 else 0.0
        utc_h = (h - 8) % 24
        print(f"BJ {h:02d}:00 (UTC {utc_h:02d}:00) -> 开仓 {t_cnt} 次 | 止盈 {tp_cnt} 次 | 止盈率: {rate:.1f}% | 占总止盈单: {len(tp_sub)/len(tp_trades)*100:.1f}%")

    july_trades = df_trades[df_trades['entry_time'] >= '2026-07-01']
    july_tp = july_trades[july_trades['exit_type'] == 'take_profit']
    print("\n=== 2026年7月份 5% 止盈开仓时间节点统计 ===")
    print(f"7月总交易笔数: {len(july_trades)}, 触发5%止盈笔数: {len(july_tp)}\n")
    for h in [2, 8, 14, 20]:
        t_sub = july_trades[july_trades['bj_hour'] == h]
        tp_sub = july_tp[july_tp['bj_hour'] == h]
        t_cnt = len(t_sub)
        tp_cnt = len(tp_sub)
        rate = (tp_cnt / t_cnt * 100) if t_cnt > 0 else 0.0
        utc_h = (h - 8) % 24
        print(f"7月 BJ {h:02d}:00 (UTC {utc_h:02d}:00) -> 开仓 {t_cnt} 次 | 止盈 {tp_cnt} 次 | 止盈率: {rate:.1f}% | 占7月总止盈单: {len(tp_sub)/len(july_tp)*100:.1f}%" if len(july_tp)>0 else f"7月 BJ {h:02d}:00 -> 开仓 {t_cnt} 次 | 止盈 0 次")

if __name__ == '__main__':
    analyze()
