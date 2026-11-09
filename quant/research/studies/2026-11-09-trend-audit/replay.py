"""Reproduce and audit C-20261108-TREND using sealed historical inputs."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

OLD_PATH = Path(__file__).resolve().parent.parent / '2026-11-08/trend_hl_20261108.py'
loader = importlib.util.spec_from_file_location('original_trend', OLD_PATH)
old = importlib.util.module_from_spec(loader)
loader.loader.exec_module(old)
DAY = pd.Timedelta(days=1)
HOUR_MS = 3_600_000
SEAL_MS = pd.Timestamp('2026-09-29 12:00:00', tz='UTC').value // 1_000_000
DAYS = pd.date_range(old.START, old.END)
STRESS_RATE = .0001


def inputs(root):
    opens, closes, volume, rates, counts, hashes = {}, {}, {}, {}, {}, {}
    for kind in ('candles', 'funding'):
        paths = sorted((root / kind).glob('*.json'))
        if not paths:
            raise ValueError(f'Missing {kind} files')
        for path in paths:
            raw = path.read_bytes()
            hashes[str(path.relative_to(root))] = hashlib.sha256(raw).hexdigest()
            rows = json.loads(raw)
            if not rows:
                continue
            asset = path.stem
            if kind == 'candles':
                times = np.array([r['t'] for r in rows], dtype=np.int64)
                ends = np.array([r['T'] for r in rows], dtype=np.int64)
                if (np.any(times < 0) or np.any(times % (24 * HOUR_MS))
                        or np.any(ends != times + 24 * HOUR_MS - 1) or np.any(ends >= SEAL_MS)):
                    raise ValueError(f'Invalid or sealed candle timing in {path}')
                index = pd.to_datetime(times, unit='ms')
                frame = pd.DataFrame([{k: float(r[k]) for k in ('o', 'c', 'v')} for r in rows], index=index)
                if (not index.is_unique or not np.isfinite(frame).all().all()
                        or (frame[['o', 'c']] <= 0).any().any() or (frame.v < 0).any()):
                    raise ValueError(f'Invalid candle data in {path}')
                opens[asset], closes[asset], volume[asset] = frame.o, frame.c, frame.c * frame.v
            else:
                times = np.array([r['time'] for r in rows], dtype=np.int64)
                hours = ((times + HOUR_MS // 2) // HOUR_MS) * HOUR_MS
                if (np.any(times < 0) or np.any(times >= SEAL_MS) or np.any(hours >= SEAL_MS)
                        or np.any(abs(times - hours) > 900_000)):
                    raise ValueError(f'Invalid or sealed funding time in {path}')
                values = np.array([float(r['fundingRate']) for r in rows])
                if not np.isfinite(values).all() or len(np.unique(hours)) != len(hours):
                    raise ValueError(f'Invalid or duplicate funding in {path}')
                day = pd.to_datetime(hours - 1, unit='ms').normalize()
                grouped = pd.Series(values, index=day).groupby(level=0)
                rates[asset], counts[asset] = grouped.sum(), grouped.size()
    close = pd.DataFrame(closes).sort_index()
    close = close.reindex(pd.date_range(close.index.min(), old.END))
    align = lambda values: pd.DataFrame(values).reindex_like(close)
    return align(opens), close, align(volume), align(rates), align(counts), hashes


def targets(close, notional, signal):
    pools = old.universes(close, notional)
    sigma = close.pct_change(fill_method=None).rolling(60, min_periods=40).std() * np.sqrt(365)
    weights = pd.DataFrame(0., index=DAYS, columns=close.columns)
    for day in DAYS:
        previous = day - DAY
        pool = pools.get(day.replace(day=1), [])
        for coin in pool:
            vol = sigma.at[previous, coin]
            if not np.isfinite(vol) or vol <= 0 or not np.isfinite(close.at[previous, coin]):
                continue
            direction = signal(close[coin], previous)
            if direction is not None:
                weights.at[day, coin] = np.clip(direction * old.TARGET_VOL / vol, -old.CAP, old.CAP) / len(pool)
    return weights


def replay(opening, close, rates, counts, weights):
    quantity = np.zeros(len(weights.columns))
    last = np.zeros_like(quantity)
    nav, rows = 1., []
    for day, row in weights.iterrows():
        initial_nav = nav
        o = opening.loc[day].to_numpy()
        c = close.loc[day].to_numpy()
        can_trade, can_mark = np.isfinite(o), np.isfinite(c)
        missing_open = int(np.count_nonzero(~can_trade & ((quantity != 0) | (row.to_numpy() != 0))))
        open_mark = np.where(can_trade, o, last)
        overnight = float(quantity @ (open_mark - last))
        nav += overnight
        if nav <= 0:
            raise ValueError(f'Portfolio equity exhausted at {day}')
        new_quantity = quantity.copy()
        new_quantity[can_trade] = row.to_numpy()[can_trade] * nav / o[can_trade]
        notionals = new_quantity * open_mark
        cost = old.COST * float(abs(new_quantity - quantity) @ open_mark)
        stale = ~can_mark & (new_quantity != 0)
        missing_close = int(np.count_nonzero(stale))
        last = np.where(can_mark, c, open_mark)
        gross = overnight + float(new_quantity @ (last - open_mark))
        fund = float(notionals @ rates.loc[day].fillna(0.).to_numpy())
        hours = 24 - counts.loc[day].fillna(0.).to_numpy()
        missing_hours = int(hours[notionals != 0].sum())
        total_hours = 24 * np.count_nonzero(notionals)
        missing_weight = float(abs(notionals) @ hours) / initial_nav
        total_weight = float(abs(notionals).sum() * 24 / initial_nav)
        if day == weights.index[-1]:
            cost += old.COST * float(abs(new_quantity[can_mark]) @ c[can_mark])
        nav = initial_nav + gross - cost - fund
        net = (nav - initial_nav) / initial_nav
        rows.append(dict(day=day, gross=gross / initial_nav, cost=cost / initial_nav,
                         funding=fund / initial_nav, known_net=net,
                         stressed_net=net - STRESS_RATE * missing_weight,
                         missing_open=missing_open, missing_close=missing_close,
                         missing_close_assets=" ".join(weights.columns[stale]),
                         stale_exposure=float(abs(notionals[stale]).sum() / initial_nav),
                         missing_hours=missing_hours, total_hours=total_hours,
                         missing_weight_hours=missing_weight, total_weight_hours=total_weight))
        quantity = new_quantity
    return pd.DataFrame(rows).set_index('day')


def describe(net):
    result = {}
    for name, sample in [('early', net[net.index < old.SPLIT]),
                         ('late', net[net.index >= old.SPLIT]), ('all', net)]:
        result[name] = old.metrics(sample)
        equity = (1 + sample).cumprod()
        result[name]['max_dd'] = float((equity / equity.cummax().clip(lower=1) - 1).min())
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    opening, close, volume, rates, counts, hashes = inputs(args.data)
    oc, ov, of = old.load(args.data)
    summary = {}
    actual = {}
    args.out.mkdir(parents=True, exist_ok=False)
    for label, signal in [('trend', old.momentum), ('long_only', old.long_only)]:
        original = old.run(oc, ov, of, signal)
        weights = targets(close, volume, signal)
        peek = weights.ne(0) & close.reindex(DAYS).isna()
        # Frozen diagnostic keeps the legacy target-weight turnover and funding treatment.
        legacy_ret = oc.pct_change(fill_method=None).reindex(DAYS).fillna(0.)
        legacy_fund = of.reindex(DAYS).fillna(0.)
        turnover = weights.diff().abs().sum(axis=1)
        turnover.iloc[0] = weights.iloc[0].abs().sum()
        causal_close = (weights * (legacy_ret - legacy_fund)).sum(axis=1) - old.COST * turnover
        now = replay(opening, close, rates, counts, weights)
        actual[label] = now.known_net
        now.to_csv(args.out / f'{label}.csv')
        original.to_csv(args.out / f'{label}-original.csv')
        summary[label] = dict(original=describe(original.net), causal_close_diagnostic=describe(causal_close),
                              open_known_funding=describe(now.known_net),
                              open_funding_stress=describe(now.stressed_net),
                              removed_nonzero_intents=int(peek.sum().sum()),
                              removed_intent_days=int(peek.any(axis=1).sum()),
                              missing_open=int(now.missing_open.sum()), missing_close=int(now.missing_close.sum()),
                              missing_funding_hours=int(now.missing_hours.sum()), total_funding_hours=int(now.total_hours.sum()),
                              missing_close_by_asset=now.missing_close_assets.str.split().explode().dropna().value_counts().to_dict(),
                              terminal_stale_assets=now.missing_close_assets.iloc[-1].split(),
                              terminal_stale_exposure=float(now.stale_exposure.iloc[-1]),
                              max_stale_exposure=float(now.stale_exposure.max()),
                              funding_notional_coverage=1 - float(now.missing_weight_hours.sum() / now.total_weight_hours.sum()))
    left, right = (actual[k].loc[old.SPLIT:] for k in ('trend', 'long_only'))
    summary['late_correlation'] = float(left.corr(right))
    t, b = (summary[k]['open_known_funding'] for k in ('trend', 'long_only'))
    summary['screen_known_funding'] = dict(early_sharpe=t['early']['sharpe'] > 0,
                                          late_sharpe=t['late']['sharpe'] >= .5,
                                          late_corr=summary['late_correlation'] < .5,
                                          late_drawdown=t['late']['max_dd'] >= b['late']['max_dd'])
    summary['complete_inputs'] = all(not summary[k][f] for k in ('trend', 'long_only')
                                     for f in ('missing_open', 'missing_close', 'missing_funding_hours'))
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False) + '\n')
    (args.out / 'input-sha256.json').write_text(json.dumps(hashes, indent=2) + '\n')
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
