"""Verify real US stock 1h data feed (SNDK/MU) via yfinance.

Checks: availability, session hours (13:30-20:00 UTC weekdays only),
volume sanity, date coverage. Saves nothing yet - pure validation.
"""
import os, sys
sys.stdout.reconfigure(encoding='utf-8')

import platformdirs
platformdirs.user_cache_dir = lambda *a, **k: r'd:\XNLH\tmp_cache'

import yfinance as yf

for sym in ['SNDK', 'MU']:
    t = yf.Ticker(sym)
    h = t.history(period='3mo', interval='1h')
    if h.empty:
        print(f'{sym}: EMPTY - feed broken')
        continue
    h = h.reset_index()
    h['utc'] = h['Datetime'].dt.tz_convert('UTC')
    h['hour'] = h['utc'].dt.hour + h['utc'].dt.minute / 60
    h['dow'] = h['utc'].dt.dayofweek
    dates = sorted(h['utc'].dt.date.unique())
    weekday_only = bool((h['dow'] < 5).all())
    hrs = h['hour']
    in_session = ((hrs >= 13.5) & (hrs <= 20)).mean()
    print(f'--- {sym}: {len(h)} bars / {len(dates)} days ({dates[0]} .. {dates[-1]})')
    print(f'    weekdays_only={weekday_only} | bars in 13:30-20:00 UTC: {in_session:.0%} | {len(h)/len(dates):.1f} bars/day')
    v = h['Volume']
    print(f'    volume min/med/max: {v.min():.0f} / {v.median():.0f} / {v.max():.0f}')
