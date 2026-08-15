"""Check real US stock 1h data availability and session structure via yfinance."""
import sys
sys.stdout.reconfigure(encoding='utf-8')
import yfinance as yf
import pandas as pd

for sym in ['SNDK', 'MU']:
    t = yf.Ticker(sym)
    h = t.history(period='1mo', interval='1h')
    if h.empty:
        print(f'{sym}: EMPTY')
        continue
    h = h.reset_index()
    h['utc'] = h['Datetime'].dt.tz_convert('UTC')
    h['hour'] = h['utc'].dt.hour
    h['dow'] = h['utc'].dt.dayofweek
    dates = sorted(h['utc'].dt.date.unique())
    weekdays_only = (h['dow'] < 5).all()
    bars_per_day = len(h) / len(dates)
    print(f'--- {sym}: {len(h)} bars | {len(dates)} days | weekdays-only={weekdays_only}')
    print(f'  hour range: {h["hour"].min()}:00-{h["hour"].max()}:00 UTC | ~{bars_per_day:.0f} bars/day')
    print(f'  dates: {dates[0]} .. {dates[-1]}')
    vc = h['Volume'].describe()
    print(f'  volume min/median/max: {vc["min"]:.0f} / {vc["50%"]:.0f} / {vc["max"]:.0f}')
