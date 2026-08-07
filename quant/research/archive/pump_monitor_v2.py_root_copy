"""
Pump Monitor v3 — Database Mode
=================================
Reads from local full_market.db instead of fetching from OKX.
Reduces API calls from 394/min to 0.
Memory efficient: only loads recent data per coin.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import json, sqlite3, time, pandas as pd, numpy as np
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = '/opt/xnlh/data/full_market.db'
ALERT_LOG = '/opt/xnlh/data/pump_alerts.log'
STATE_FILE = '/opt/xnlh/data/pump_state.json'
HOURLY_LOG = '/opt/xnlh/data/pump_hourly.log'

PARAMS = {
    'ret_24h_min': 0.03,
    'ret_6h_min': 0.01,
    'ema20_gap_min': 0.03,
    'vol_ratio_min': 1.2,
    'green_ratio_min': 0.55,
    'lookback': 12,
}


def load_recent_data(conn, hours=48):
    """Load only recent data for each coin."""
    cutoff = (datetime.utcnow() - timedelta(hours=hours)).strftime('%Y-%m-%d %H:%M:%S')
    df = pd.read_sql(
        f"SELECT inst_id, ts, close, vol FROM klines WHERE bar='1H' AND ts > '{cutoff}' ORDER BY inst_id, ts",
        conn
    )
    df['ts'] = pd.to_datetime(df['ts'])
    return df


def check_signal(df, params=None):
    if params is None:
        params = PARAMS
    if len(df) < 30:
        return None
    close = df['close']; ret = close.pct_change()
    vol = df['vol']; vol_ma = vol.rolling(20).mean()
    vol_ratio = vol / vol_ma
    ema20 = close.ewm(span=20).mean()
    i = len(df) - 1
    p = params

    ret_24h = close.iloc[i] / close.iloc[i-24] - 1 if i >= 24 else 0
    if ret_24h < p['ret_24h_min']:
        return None
    ret_6h = close.iloc[i] / close.iloc[i-6] - 1 if i >= 6 else 0
    if ret_6h < p['ret_6h_min']:
        return None
    gap = close.iloc[i] / ema20.iloc[i] - 1
    if gap < p['ema20_gap_min']:
        return None
    if vol_ratio.iloc[i] < p['vol_ratio_min']:
        return None
    lb = p['lookback']
    green_ratio = (ret.iloc[i-lb:i] > 0).mean()
    if green_ratio < p['green_ratio_min']:
        return None

    return {
        'price': close.iloc[i], 'ret_24h': ret_24h, 'ret_6h': ret_6h,
        'ema20_gap': gap, 'vol_ratio': vol_ratio.iloc[i],
        'green_ratio': green_ratio, 'timestamp': df['ts'].iloc[i],
    }


def load_prev_state():
    try:
        with open(STATE_FILE, 'r') as f:
            return json.load(f)
    except:
        return {}


def save_state(state):
    with open(STATE_FILE, 'w') as f:
        json.dump(state, f)


def run_scan():
    now = datetime.now(timezone.utc)
    now_str = now.strftime('%Y-%m-%d %H:%M UTC')

    conn = sqlite3.connect(DB_PATH)
    raw = load_recent_data(conn, hours=48)
    conn.close()

    signals = []
    for inst, group in raw.groupby('inst_id'):
        df = group.sort_values('ts').reset_index(drop=True)
        sig = check_signal(df)
        if sig:
            signals.append({
                'inst': inst, 'price': sig['price'],
                'ret_24h': sig['ret_24h'], 'ret_6h': sig['ret_6h'],
                'vol_ratio': sig['vol_ratio'], 'green_ratio': sig['green_ratio'],
            })

    # Compare with previous state
    prev = load_prev_state()
    new_state = {}
    alerts = []

    for s in signals:
        short = s['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
        new_state[short] = {
            'ret_24h': round(s['ret_24h'], 4),
            'ret_6h': round(s['ret_6h'], 4),
            'vol': round(s['vol_ratio'], 2),
            'price': s['price'],
            'time': now_str,
        }
        p = prev.get(short)
        if p is None:
            alerts.append(f'  NEW  {short:<10} +{s["ret_24h"]*100:.1f}% (24h) +{s["ret_6h"]*100:.1f}% (6h) vol={s["vol_ratio"]:.1f}x price={s["price"]:.6f}')
        elif abs(s['ret_24h'] - p.get('ret_24h', 0)) > 0.02:
            alerts.append(f'  UPD  {short:<10} +{s["ret_24h"]*100:.1f}% (was +{p["ret_24h"]*100:.1f}%) vol={s["vol_ratio"]:.1f}x')

    for key in prev:
        if key not in new_state:
            alerts.append(f'  OFF  {key}')

    if alerts:
        with open(ALERT_LOG, 'a', encoding='utf-8') as f:
            f.write(f'\n[{now_str}]\n')
            for a in alerts:
                f.write(a + '\n')

    save_state(new_state)

    # Hourly summary
    if now.minute < 2 and len(new_state) > 0:
        with open(HOURLY_LOG, 'a', encoding='utf-8') as f:
            f.write(f'\n[{now_str}] Active pumps: {len(new_state)}\n')
            for short, info in sorted(new_state.items(), key=lambda x: -x[1]['ret_24h']):
                f.write(f'  {short:<10} +{info["ret_24h"]*100:.1f}% (24h) +{info["ret_6h"]*100:.1f}% (6h) vol={info["vol"]:.1f}x\n')

    return signals


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--loop', action='store_true')
    parser.add_argument('--interval', type=int, default=60)
    args = parser.parse_args()

    if args.loop:
        print(f'Pump Monitor v3: scanning every {args.interval}s')
        while True:
            try:
                signals = run_scan()
                active = len(signals)
                if active > 0:
                    names = [s['inst'].split('-')[0] for s in signals[:5]]
                    print(f'{datetime.now(timezone.utc).strftime("%H:%M")} UTC: {active} pumps ({", ".join(names)})')
                else:
                    print(f'{datetime.now(timezone.utc).strftime("%H:%M")} UTC: no pumps')
            except Exception as e:
                print(f'Error: {e}')
            time.sleep(args.interval)
    else:
        signals = run_scan()
        print(f'Scan: {len(signals)} signals')


if __name__ == '__main__':
    main()
