import sqlite3
import pandas as pd
import numpy as np

def inspect_1400_signals():
    conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

    print("=== 2026-07-25 14:00 (06:00 UTC) 实时信号全量诊断 ===")

    for sym in ['BTC', 'HYPE', 'ZEC']:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts')

        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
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

        target_ts = pd.to_datetime('2026-07-25 06:00:00')
        if target_ts in factor.index:
            idx = factor.index.get_loc(target_ts)
            current = factor.iloc[idx]
            window = factor.iloc[idx-24:idx]

            p_high = np.percentile(window, 80)
            p_low = np.percentile(window, 20)

            if current >= p_high:
                sig = 'LONG (+1)'
            elif current <= p_low:
                sig = 'SHORT (-1)'
            else:
                sig = 'FLAT (0)'

            print(f"\n--- {sym} at 2026-07-25 06:00:00 UTC (14:00 CST) ---")
            print(f"  当前 6H 因子值 (Current Factor) : {current:+.8f}")
            print(f"  前 24 根 6H 窗口 80% 上分位 (p_high): {p_high:+.8f}")
            print(f"  前 24 根 6H 窗口 20% 下分位 (p_low) : {p_low:+.8f}")
            print(f"  诊断算出的信号 (Signal Output)    : {sig}")
        else:
            print(f"\n[WARN] {sym} 没有 06:00:00 UTC 时间戳，最新时间戳为: {factor.index[-1]}")

    conn.close()

if __name__ == '__main__':
    inspect_1400_signals()
