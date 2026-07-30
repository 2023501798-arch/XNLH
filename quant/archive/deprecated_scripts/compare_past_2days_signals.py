import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np

def compare_past_2days():
    conn_os = sqlite3.connect('D:/XNLH/data/alpha_os.db')
    conn_log = sqlite3.connect('D:/XNLH/data/trading_log.db')
    conn_log.row_factory = sqlite3.Row

    live_signals = conn_log.execute('''
        SELECT ts, symbol, direction, score 
        FROM signals 
        WHERE ts >= '2026-07-23' 
        ORDER BY ts ASC
    ''').fetchall()

    live_df = pd.DataFrame([dict(r) for r in live_signals])
    live_df['bj_time'] = pd.to_datetime(live_df['ts'])

    def get_utc_bar_name(bj_dt):
        utc_dt = bj_dt - pd.Timedelta(hours=8)
        bar_hour = (utc_dt.hour // 6) * 6
        if utc_dt.minute < 30 and utc_dt.hour % 6 == 0:
            bar_ts = utc_dt.replace(minute=0, second=0, microsecond=0) - pd.Timedelta(hours=6)
        else:
            bar_ts = utc_dt.replace(hour=bar_hour, minute=0, second=0, microsecond=0)
        return bar_ts

    live_df['utc_bar_ts'] = live_df['bj_time'].apply(get_utc_bar_name)

    print("=== 过去两天 (2026-07-23 至 2026-07-25) 每一条实盘信号 vs 标准回测引擎 1对1核对表 ===")
    print(f"{'北京时间触发点':<19} | {'对应的6H Bar (UTC)':<19} | {'标的':<5} | {'实盘Signal':<12} | {'标准BT Signal':<14} | {'实盘Score':<13} | {'回测Score':<13} | {'状态'}")
    print("-" * 135)

    for sym in ['BTC', 'HYPE', 'ZEC']:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts')

        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        price['ts'] = pd.to_datetime(price['ts'])
        price = price.set_index('ts')

        merged = oi.join(price, how='inner').dropna()
        merged_6h = merged.resample('6h').agg({
            'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
        }).dropna()
        merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)

        factor = merged_6h['factor'].dropna()

        LOOKBACK = 24
        THRESHOLD = 20
        bt_sig_series = pd.Series('FLAT', index=factor.index)

        for i in range(LOOKBACK, len(factor)):
            current = factor.iloc[i]
            window = factor.iloc[i - LOOKBACK:i]
            if len(window) < 10:
                continue
            p_high = np.percentile(window, 100 - THRESHOLD)
            p_low = np.percentile(window, THRESHOLD)
            if current >= p_high:
                bt_sig_series.iloc[i] = 'LONG'
            elif current <= p_low:
                bt_sig_series.iloc[i] = 'SHORT'
            else:
                bt_sig_series.iloc[i] = 'FLAT'

        sub_live = live_df[live_df['symbol'] == sym].sort_values('bj_time')

        for _, row in sub_live.iterrows():
            bj_str = str(row['bj_time'])[:19]
            bar_ts = row['utc_bar_ts']
            live_dir = row['direction']
            live_score = row['score']

            if bar_ts in factor.index:
                bt_score = factor.loc[bar_ts]
                bt_dir = bt_sig_series.loc[bar_ts]

                status = "✅ 100% 完全一致" if (live_dir == bt_dir) else "❌ 信号不一致"
                # If live_score is 0 (old flat format), handle comparison display
                if live_score == 0 and live_dir == 'FLAT' and bt_dir == 'FLAT':
                    status = "✅ 100% 完全一致 (FLAT)"

                print(f"{bj_str:<19} | {str(bar_ts)[:19]:<19} | {sym:<5} | {live_dir:<12} | {bt_dir:<14} | {live_score:+13.8f} | {bt_score:+13.8f} | {status}")

    conn_os.close()
    conn_log.close()

if __name__ == '__main__':
    compare_past_2days()
