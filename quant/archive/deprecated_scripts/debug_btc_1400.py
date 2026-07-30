import sys
sys.path.insert(0, '/opt/xnlh')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timezone
from trading.alpha_engine import AlphaEngine

def debug_step_by_step(symbol):
    engine = AlphaEngine()
    print(f"\n================ STEP BY STEP DEBUG FOR {symbol} ================")
    conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

    limit = (engine.lookback + 48) * 6
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT ?', conn, params=(symbol, limit))
    print(f"1. Raw OI rows fetched: {len(oi)} (required min: {(engine.lookback + 24) * 6})")
    if len(oi) < (engine.lookback + 24) * 6:
        print("  --> FAILED AT STEP 1: Not enough raw OI rows")
        return

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()

    oi_1h = oi.resample('1h').last().dropna()
    oi_6h = oi_1h.resample('6h').last().dropna()
    print(f"2. oi_6h length: {len(oi_6h)}")
    print(f"   oi_6h tail:\n{oi_6h.tail(3)}")

    now_utc = datetime.now(timezone.utc)
    current_hour = now_utc.hour
    current_6h = (current_hour // 6) * 6
    print(f"3. now_utc: {now_utc}, current_hour: {current_hour}, current_6h: {current_6h}")
    print(f"   oi_6h.index[-1].hour: {oi_6h.index[-1].hour}")

    if len(oi_6h) >= 2 and oi_6h.index[-1].hour == current_6h:
        print(f"   --> MATCHED Line 58! Popping latest bar {oi_6h.index[-1]}")
        oi_6h = oi_6h.iloc[:-1]

    factor = oi_6h['oi_value'].pct_change(1).dropna()
    print(f"4. factor length: {len(factor)}")
    print(f"   factor tail:\n{factor.tail(3)}")

    current_period = f"{now_utc.strftime('%Y-%m-%d')}-{str(current_6h).zfill(2)}"
    signal_id_flat = f"{symbol}_FLAT_{current_period}"
    print(f"5. Current Period: {current_period}, Signal ID: {signal_id_flat}")

    conn_db = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    row = conn_db.execute("SELECT id FROM processed_signals WHERE id=?", (signal_id_flat,)).fetchone()
    conn_db.close()
    if row:
        print(f"  --> FAILED AT STEP 5: {signal_id_flat} is ALREADY in processed_signals! Skipped!")

if __name__ == '__main__':
    for sym in ['BTC', 'HYPE', 'ZEC']:
        debug_step_by_step(sym)
