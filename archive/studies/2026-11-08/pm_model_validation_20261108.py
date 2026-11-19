#!/usr/bin/env python3
"""First model validation on Polymarket BTC/ETH Up-or-Down markets.

Daily markets resolve on the Binance 1m close at the ET start/end minutes in
the market description. 1h markets resolve on the Binance 1H candle open/close.
15m markets are not included: they resolve on Chainlink BTC/USD TWAP 60s.

The model is quant.research.pm_pricing.binary_above with trailing 60-minute
realized volatility. All inputs at decision time t use data at or before t.
"""
import bisect
import csv
import io
import json
import os
import math
import re
import sys
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from quant.research.pm_pricing import MINUTES_PER_YEAR, binary_above  # noqa: E402

DATA = ROOT / 'data/research'
WINDOW = int(os.environ.get('SIGMA_WINDOW', '60'))
OUT = DATA / 'derived/pm_model_validation_20261108'
ET = ZoneInfo('America/New_York')
UTC = timezone.utc


def logit(p):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def load_binance(symbol, window=WINDOW):
    frames = []
    for folder in ('monthly', 'daily'):
        for path in sorted((DATA / 'raw/binance' / symbol / '1m' / folder).glob('*.zip')):
            with zipfile.ZipFile(path) as z:
                name = z.namelist()[0]
                with z.open(name) as raw:
                    reader = csv.reader(io.TextIOWrapper(raw, encoding='utf-8'))
                    rows = [(int(r[0]) // 60_000_000, float(r[1]), float(r[4]))
                            for r in reader if r and r[0].isdigit()]
            frames.extend(rows)
    frames.sort()
    minute = np.array([r[0] for r in frames], dtype=np.int64)
    open_ = np.array([r[1] for r in frames], dtype=float)
    close = np.array([r[2] for r in frames], dtype=float)
    ret = np.empty(len(close))
    ret[:] = np.nan
    ret[1:] = np.log(close[1:] / close[:-1])
    sigma = np.full(len(close), np.nan)
    for i in range(window, len(ret)):
        sigma[i] = np.std(ret[i - window + 1:i + 1], ddof=1) * math.sqrt(MINUTES_PER_YEAR)
    return {'minute': minute, 'open': open_, 'close': close, 'sigma': sigma}


def at_bar(series, minute):
    pos = bisect.bisect_left(series['minute'], minute)
    if pos >= len(series['minute']) or series['minute'][pos] != minute:
        return None
    return pos


TOKEN_RE = re.compile(r"(\d{1,2} [A-Z][a-z]{2}(?: '\d{2})? \d{1,2}:\d{2}|[A-Z][a-z]{2} \d{1,2},?(?: '\d{2}| \d{2,4})? \d{1,2}:\d{2})")
DAY_FIRST_RE = re.compile(r"^(\d{1,2}) ([A-Z][a-z]{2})(?: '(\d{2}))? (\d{1,2}:\d{2})$")
MONTH_FIRST_RE = re.compile(r"^([A-Z][a-z]{2}) (\d{1,2}),?(?: '(\d{2})| (\d{2,4}))? (\d{1,2}:\d{2})$")


def parse_token(text, end):
    m = DAY_FIRST_RE.match(text)
    if m:
        day, mon, year, clock = m.groups()
        mon = mon.title()
        if year:
            dt = datetime.strptime(f'{day} {mon} {year} {clock}', "%d %b %y %H:%M")
        else:
            dt = datetime.strptime(f'{day} {mon} {clock}', "%d %b %H:%M").replace(year=end.year)
        return dt.replace(tzinfo=ET)
    m = MONTH_FIRST_RE.match(text)
    if m:
        mon, day, year, year4, clock = m.groups()
        mon = mon.title()
        if year:
            dt = datetime.strptime(f'{mon} {day} {year} {clock}', "%b %d %y %H:%M")
        elif year4:
            fmt = "%b %d %y %H:%M" if len(year4) == 2 else "%b %d %Y %H:%M"
            dt = datetime.strptime(f'{mon} {day} {year4} {clock}', fmt)
        else:
            dt = datetime.strptime(f'{mon} {day} {clock}', "%b %d %H:%M").replace(year=end.year)
        return dt.replace(tzinfo=ET)
    raise ValueError(text)


def parse_daily_times(description, end_iso):
    end = datetime.fromisoformat(end_iso.replace('Z', '+00:00'))
    times = []
    for text in TOKEN_RE.findall(description):
        dt = parse_token(text, end)
        if dt > end + timedelta(days=2):
            dt = dt.replace(year=dt.year - 1)
        minute = int(dt.timestamp()) // 60
        if minute not in times:
            times.append(minute)
    return times


def load_prices(path):
    raw = json.loads(path.read_text(encoding='utf-8'))
    if isinstance(raw, dict):
        raw = raw.get('prices', [])
    if not isinstance(raw, list):
        return [], []
    pairs = sorted((int(x['t']), float(x['p'])) for x in raw if x.get('p') is not None)
    return [x[0] for x in pairs], [x[1] for x in pairs]


def market_price(prices, minute, tolerance):
    times, values = prices
    cutoff = minute * 60
    pos = bisect.bisect_right(times, cutoff) - 1
    if pos < 0 or cutoff - times[pos] > tolerance * 60:
        return None
    return values[pos]


def score_rows(rows, label, out):
    if not rows:
        out.append(f'## {label}: n=0')
        return
    y0 = np.array([r['y'] for r in rows], float)
    if len(rows) < 10 or y0.mean() in (0.0, 1.0):
        out.append(f'## {label}: n={len(rows)} insufficient/one-class')
        return
    p = np.clip(np.array([r['p_model'] for r in rows]), 1e-6, 1 - 1e-6)
    q = np.clip(np.array([r['p_mkt'] for r in rows]), 1e-6, 1 - 1e-6)
    y = np.array([r['y'] for r in rows], float)
    brier_m = float(np.mean((p - y) ** 2))
    brier_q = float(np.mean((q - y) ** 2))
    brier_base = float(np.mean((y.mean() - y) ** 2))
    ll_m = float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
    ll_q = float(-np.mean(y * np.log(q) + (1 - y) * np.log(1 - q)))
    ll_base = float(-np.mean(y * np.log(y.mean()) + (1 - y) * np.log(1 - y.mean())))
    # calibration slope y ~ 1 + p, cluster by resolution day
    days = np.array([r['day'] for r in rows])
    X = np.column_stack([np.ones(len(p)), p])
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    resid = y - X @ beta
    bread = np.linalg.inv(X.T @ X)
    meat = np.zeros((2, 2))
    for d in np.unique(days):
        idx = days == d
        score = (X[idx].T @ resid[idx])[:, None]
        meat += score @ score.T
    se = np.sqrt(np.diag(bread @ meat @ bread))
    slope_t = (beta[1] - 1) / se[1] if se[1] > 0 else float('nan')
    # incremental: y ~ logit(market) + logit(model)
    X2 = np.column_stack([np.ones(len(p)), logit(q), logit(p)])
    beta2 = np.linalg.lstsq(X2, y, rcond=None)[0]
    resid2 = y - X2 @ beta2
    bread2 = np.linalg.inv(X2.T @ X2)
    meat2 = np.zeros((3, 3))
    for d in np.unique(days):
        idx = days == d
        score = (X2[idx].T @ resid2[idx])[:, None]
        meat2 += score @ score.T
    se2 = np.sqrt(np.diag(bread2 @ meat2 @ bread2))
    # gross threshold PnL, before fees/slippage
    pnl_lines = []
    for threshold in (0.02, 0.05, 0.10):
        picks = [(r, 1) for r in rows if r['p_model'] - r['p_mkt'] >= threshold]
        picks += [(r, 0) for r in rows if r['p_mkt'] - r['p_model'] >= threshold]
        if not picks:
            pnl_lines.append(f'thr {threshold:.2f}: n=0')
            continue
        vals = []
        for r, side in picks:
            vals.append((r['y'] - r['p_mkt']) if side == 1 else (r['p_mkt'] - r['y']))
        vals = np.array(vals)
        fees = np.array([r.get('fee_rate', 0.0) * min(r['p_mkt'], 1 - r['p_mkt']) for r, _ in picks])
        net = vals - 0.02
        net_fee = net - fees
        pnl_days = np.array([r['day'] for r, _ in picks])
        means = []
        for d in np.unique(pnl_days):
            means.append(net_fee[pnl_days == d].mean())
        means = np.array(means)
        t = means.mean() / (means.std(ddof=1) / math.sqrt(len(means))) if len(means) > 1 else float('nan')
        pnl_lines.append(f'thr {threshold:.2f}: n={len(vals)} gross={vals.mean():+.4f} net2c={net.mean():+.4f} net_fee={net_fee.mean():+.4f} day_t={t:+.2f}')
    out.append(
        f'## {label}: n={len(rows)} days={len(np.unique(days))} range={min(days)}..{max(days)} '
        f'brier model={brier_m:.4f} market={brier_q:.4f} base={brier_base:.4f} '
        f'skill_vs_mkt={1 - brier_m / brier_q:+.4f} skill_vs_base={1 - brier_m / brier_base:+.4f}; '
        f'logloss model={ll_m:.4f} market={ll_q:.4f} base={ll_base:.4f}; '
        f'slope={beta[1]:.3f} t(slope-1)={slope_t:+.2f}; '
        f'incremental model coef={beta2[2]:+.3f} t={beta2[2] / se2[2]:+.2f}; '
        f'mean p_model={p.mean():.3f} p_mkt={q.mean():.3f} up-rate={y.mean():.3f}')
    out.extend('    ' + x for x in pnl_lines)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    btc = load_binance('BTCUSDT')
    eth = load_binance('ETHUSDT')
    daily_rows = []
    parse_fail = 0
    for sym, series in (('btc', btc), ('eth', eth)):
        for line in (DATA / 'raw/polymarket/daily' / sym / 'markets.jsonl').open(encoding='utf-8'):
            r = json.loads(line)
            times = parse_daily_times(r['description'], r['end'])
            if len(times) < 2:
                parse_fail += 1
                continue
            start, end_ref = times[0], times[1]
            kbar = at_bar(series, start)
            ebar = at_bar(series, end_ref)
            if kbar is None or ebar is None:
                continue
            outcome = json.loads(r['outcome_prices'])
            if outcome[0] == '0.5':
                continue
            y = 1 if outcome[0] == '1' else 0
            prices = load_prices(DATA / 'raw/polymarket/daily' / sym / 'prices' / (r['slug'] + '.json'))
            for horizon_h in (24, 12, 6):
                t = end_ref - horizon_h * 60
                if t <= start:
                    continue
                bar = t - 1
                pos = at_bar(series, bar)
                if pos is None or not np.isfinite(series['sigma'][pos]):
                    continue
                p_mkt = market_price(prices, t, tolerance=10)
                if p_mkt is None:
                    continue
                tau = (end_ref - t) / MINUTES_PER_YEAR
                daily_rows.append({
                    'kind': 'daily', 'symbol': sym, 'slug': r['slug'], 'horizon': horizon_h,
                    'day': datetime.fromtimestamp(end_ref * 60, tz=UTC).date().isoformat(),
                    'p_model': binary_above(series['close'][pos], series['close'][kbar],
                                            series['sigma'][pos], tau),
                    'p_mkt': p_mkt, 'y': y, 'fee_rate': 0.0,
                })
    hourly_rows = []
    series = btc
    for line in (DATA / 'raw/polymarket/week/btc1h/markets.jsonl').open(encoding='utf-8'):
        r = json.loads(line)
        start = int(datetime.fromisoformat(r['eventStartTime'].replace('Z', '+00:00')).timestamp()) // 60
        end = int(datetime.fromisoformat(r['endDate'].replace('Z', '+00:00')).timestamp()) // 60
        kbar = at_bar(series, start)
        ebar = at_bar(series, end - 1)
        if kbar is None or ebar is None:
            continue
        outcome = json.loads(r['outcomePrices'])
        if outcome[0] == '0.5':
            continue
        y = 1 if outcome[0] == '1' else 0
        prices = load_prices(DATA / 'raw/polymarket/week/btc1h' / (r['slug'] + '.json'))
        for horizon_m in (30, 15, 5):
            t = end - horizon_m
            bar = t - 1
            pos = at_bar(series, bar)
            if pos is None or not np.isfinite(series['sigma'][pos]):
                continue
            p_mkt = market_price(prices, t, tolerance=2)
            if p_mkt is None:
                continue
            tau = (end - t) / MINUTES_PER_YEAR
            hourly_rows.append({
                'kind': '1h', 'symbol': 'btc', 'slug': r['slug'], 'horizon': horizon_m,
                'day': datetime.fromtimestamp(end * 60, tz=UTC).date().isoformat(),
                'p_model': binary_above(series['close'][pos], series['open'][kbar],
                                        series['sigma'][pos], tau),
                'p_mkt': p_mkt, 'y': y, 'fee_rate': 0.07,
            })
    lines = ['# PM model validation (first pass)', f'parse_fail={parse_fail}']
    for h in (24, 12, 6):
        score_rows([r for r in daily_rows if r['horizon'] == h], f'daily {h}h', lines)
    for h in (30, 15, 5):
        score_rows([r for r in hourly_rows if r['horizon'] == h], f'1h {h}m', lines)
    score_rows(daily_rows, 'daily all horizons', lines)
    score_rows([r for r in daily_rows if r['day'] < '2026-01-01'], 'daily 2025', lines)
    score_rows([r for r in daily_rows if r['day'] >= '2026-01-01'], 'daily 2026', lines)
    score_rows(hourly_rows, '1h all horizons', lines)
    hdays = sorted({r['day'] for r in hourly_rows})
    cut = hdays[len(hdays) // 2]
    score_rows([r for r in hourly_rows if r['day'] < cut], f'1h first half (<{cut})', lines)
    score_rows([r for r in hourly_rows if r['day'] >= cut], f'1h second half (>={cut})', lines)
    (OUT / f'summary_w{WINDOW}.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    for name, rows in (('daily', daily_rows), ('hourly', hourly_rows)):
        with (OUT / f'{name}_panel_w{WINDOW}.jsonl').open('w', encoding='utf-8') as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
