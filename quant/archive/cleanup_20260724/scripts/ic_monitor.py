"""
IC Decay Monitor
================
Weekly IC calculation for factor health monitoring.
Alerts if IC drops below threshold.
"""
import os
import sys
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

sys.path.insert(0, '/opt/xnlh')
from trading.alert import TelegramAlert

DB_PATH = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data') + '/alpha_os.db'
IC_THRESHOLD = 0.03  # Minimum acceptable IC


def calculate_ic(symbol, lookback_days=7):
    conn = sqlite3.connect(DB_PATH)
    data = pd.read_sql(
        f'SELECT oi.ts, oi.oi_value, p.close FROM open_interest oi '
        f'JOIN ohlcv_1h p ON oi.ts = p.ts AND oi.symbol = p.symbol '
        f'WHERE oi.symbol="{symbol}" ORDER BY oi.ts DESC LIMIT {lookback_days * 24 + 48}',
        conn
    )
    conn.close()

    if len(data) < lookback_days * 24 + 24:
        return None

    data['ts'] = pd.to_datetime(data['ts'])
    data = data.set_index('ts').sort_index()
    data['oi_chg'] = data['oi_value'].pct_change(24)
    data['ret_6h'] = data['close'].pct_change(6)
    data = data.dropna()

    if len(data) < lookback_days * 24:
        return None

    # Rolling IC (last 7 days)
    recent = data.iloc[-lookback_days * 24:]
    ic = recent['oi_chg'].corr(recent['ret_6h'])
    return ic


def check_factor_health():
    alert = TelegramAlert()
    results = {}

    for symbol in ['BTC', 'HYPE', 'ZEC']:
        ic = calculate_ic(symbol, lookback_days=7)
        if ic is not None:
            results[symbol] = ic
            status = '✅' if abs(ic) >= IC_THRESHOLD else '⚠️'
            print(f'  {status} {symbol}: IC = {ic:.4f}')

            if abs(ic) < IC_THRESHOLD:
                alert.send(
                    f'⚠️ <b>IC Warning</b>\n'
                    f'Coin: {symbol}\n'
                    f'IC (7d): {ic:.4f}\n'
                    f'Threshold: {IC_THRESHOLD}\n'
                    f'Time: {datetime.now().strftime("%Y-%m-%d %H:%M")}'
                )
        else:
            print(f'  ❓ {symbol}: Insufficient data')

    return results


if __name__ == '__main__':
    print(f'IC Monitor: {datetime.now()}')
    check_factor_health()
