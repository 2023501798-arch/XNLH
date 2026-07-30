import sqlite3
import pandas as pd
import numpy as np

def main():
    conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    limit = (24 + 48) * 6
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol="BTC" ORDER BY ts DESC LIMIT ?', conn, params=(limit,))
    conn.close()

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()

    oi_1h = oi.resample('1h').last().dropna()
    oi_6h = oi_1h.resample('6h').last().dropna()

    from datetime import datetime, timezone
    now_utc = datetime.now(timezone.utc)
    current_hour = now_utc.hour
    current_6h = (current_hour // 6) * 6

    print(f"Now UTC: {now_utc} | Current 6H: {current_6h}")
    print(f"Raw oi_6h tail:\n{oi_6h.tail(4)}")

    if len(oi_6h) >= 2 and oi_6h.index[-1].hour == current_6h:
        print("Trimming unclosed 6H bar:", oi_6h.index[-1])
        oi_6h = oi_6h.iloc[:-1]

    factor = oi_6h['oi_value'].pct_change(1).dropna()
    print(f"Factor len: {len(factor)} | Latest TS: {factor.index[-1]} | Current Factor: {factor.iloc[-1]:+.6f}")

    current = factor.iloc[-1]
    window = factor.iloc[-25:-1]

    p_high = np.percentile(window, 80)
    p_low = np.percentile(window, 20)

    print(f"Window len: {len(window)}")
    print(f"p_low (20%): {p_low:+.6f} | current: {current:+.6f} | p_high (80%): {p_high:+.6f}")

    if current >= p_high:
        direction = 'LONG'
    elif current <= p_low:
        direction = 'SHORT'
    else:
        direction = 'FLAT'

    print(f"Calculated Direction: {direction}")

if __name__ == '__main__':
    main()
