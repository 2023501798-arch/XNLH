"""The HL outcome check reads only after the seal, drops stale inputs, and scores and trades the way SPEC.md says."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
spec_ = importlib.util.spec_from_file_location(
    'hl_outcome_check', ROOT / 'quant/research/studies/2026-11-22-hl-outcome/hl_outcome_check.py')
hc = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(hc)

EXP = datetime(2026, 11, 12, 8, tzinfo=timezone.utc)


def market(expiry=EXP, start_hours=30, mark=100.0, bid=0.40, ask=0.44, gap_s=1):
    t0 = int((expiry - timedelta(hours=start_hours)).timestamp() * 1000)
    ts = np.arange(t0, int(expiry.timestamp() * 1000), gap_s * 1000)
    rng = np.random.default_rng(1)
    px = mark * np.exp(np.cumsum(rng.normal(0, 0.0002, len(ts))))
    ctx = pd.DataFrame({'ts': ts, 'markPx': px})
    book = pd.DataFrame({'ts': ts[::5], 'bids': [[[str(bid), '100', 1]]] * len(ts[::5]),
                         'asks': [[[str(ask), '100', 1]]] * len(ts[::5])})
    return ctx, book


def test_contract_kinds_are_read_from_their_own_fields():
    above = {'outcome': 7, 'name': 'template:binaryPrice', 'description': 'perp:BTC|threshold:90000|time:20261112-0800'}
    touch = {'outcome': 8, 'name': 'template:priceTouch', 'description': 'perp:xyz:CL|target:70|time:20261201-0000'}
    rec = {'outcome': 9, 'name': 'Recurring', 'description': 'class:priceBinary|underlying:HYPE|expiry:20261109-0600|targetPrice:40'}
    assert hc.contract_spec(above) == {'oid': 7, 'kind': 'above', 'underlying': 'BTC', 'target': 90000.0, 'expiry': EXP}
    assert hc.contract_spec(touch)['kind'] == 'touch' and hc.contract_spec(touch)['underlying'] == 'xyz:CL'
    assert hc.contract_spec(rec)['underlying'] == 'HYPE'
    assert hc.contract_spec({'outcome': 1, 'name': 'template:sportsContestWinner'}) is None


def test_every_horizon_is_scored_when_inputs_are_fresh():
    ctx, book = market()
    spec = {'oid': 7, 'kind': 'above', 'underlying': 'HYPE', 'target': 100.0, 'expiry': EXP}
    rows = hc.decision_rows(spec, ctx, book, 1.0)
    assert [r['horizon'] for r in rows] == ['24h', '6h', '1h', '15m']
    assert all(0 < r['p_main'] < 1 and abs(r['mid'] - 0.42) < 1e-12 for r in rows)


def test_nothing_before_the_seal_is_used():
    early = datetime(2026, 11, 9, 6, tzinfo=timezone.utc)
    ctx, book = market(expiry=early)
    spec = {'oid': 7, 'kind': 'above', 'underlying': 'HYPE', 'target': 100.0, 'expiry': early}
    rows = hc.decision_rows(spec, ctx, book, 1.0)
    assert [r['horizon'] for r in rows] == ['1h', '15m'], 'look-back of 24h and 6h reaches into 11-08'


def test_stale_quotes_and_missing_dvol_drop_the_point():
    ctx, book = market()
    spec = {'oid': 7, 'kind': 'above', 'underlying': 'HYPE', 'target': 100.0, 'expiry': EXP}
    assert hc.decision_rows(spec, ctx, book.iloc[:10], 1.0) == []
    btc = dict(spec, underlying='BTC')
    assert hc.decision_rows(btc, ctx, book, 1.0, dvol=None) == []
    bars = pd.DataFrame({'ts': [int((EXP - timedelta(hours=h)).timestamp() * 1000) for h in range(30, 0, -1)],
                         'close': 50.0})
    assert len(hc.decision_rows(btc, ctx, book, 1.0, dvol=bars)) == 4


def test_a_touched_contract_is_not_scored_after_the_touch():
    ctx, book = market()
    spec = {'oid': 8, 'kind': 'touch', 'underlying': 'HYPE', 'target': float(ctx['markPx'].iloc[0]), 'expiry': EXP}
    assert hc.decision_rows(spec, ctx, book, 1.0) == []


def test_the_increment_regression_finds_real_information():
    rng = np.random.default_rng(3)
    n = 4000
    truth = rng.uniform(0.05, 0.95, n)
    mid = np.clip(truth + rng.normal(0, 0.15, n), 0.02, 0.98)
    y = (rng.uniform(size=n) < truth).astype(float)
    df = pd.DataFrame({'label': y, 'mid': mid, 'p_main': truth, 'day': np.repeat(np.arange(20), n // 20).astype(str)})
    out = hc.calibration(df)
    assert out['brier_gain'] > 0 and out['increment'] > 0 and out['increment_t'] > 2
    useless = df.assign(p_main=rng.uniform(0.05, 0.95, n))
    assert hc.calibration(useless)['increment_t'] < 2


def test_trades_follow_the_edge_rule_and_the_caps():
    base = {'kind': 'above', 'expiry': 'E', 'bid': 0.40, 'ask': 0.44, 'bid_sz': 1000, 'ask_sz': 1000}
    rows = pd.DataFrame([dict(base, oid=1, day='d1', t_ms=i, p_main=0.60, label=1.0) for i in range(5)]
                        + [dict(base, oid=2, day='d1', t_ms=10, p_main=0.20, label=0.0),
                           dict(base, oid=3, day='d1', t_ms=11, p_main=0.43, label=1.0)])
    t = hc.trades(rows)
    assert list(t['oid']) == [1, 1, 1, 2], 'three 10 U fills reach the 30 U contract cap; 0.43 has no edge'
    assert t['stake'].sum() == 40
    yes = t.iloc[0]
    assert abs(yes['pnl'] - 10 / 0.44 * (1 - 0.44 - hc.FEE)) < 1e-9
    no = t.iloc[3]
    assert no['side'] == 'no' and abs(no['pnl'] - 10 / 0.60 * (1 - 0.60 - hc.FEE)) < 1e-9


def test_the_verdict_needs_every_condition():
    good_cal = {'increment': 0.3, 'increment_t': 2.5}
    good_trd = {'pnl_daily_mean': 1, 'boot_lo': 0.1, 'first_half': 1, 'second_half': 1}
    assert hc.verdict(good_cal, good_trd) == {'calibration_pass': True, 'trading_pass': True}
    assert hc.verdict(dict(good_cal, increment_t=1.9), dict(good_trd, second_half=-1)) == {
        'calibration_pass': False, 'trading_pass': False}


def test_dvol_before_the_seal_is_refused():
    import pytest
    with pytest.raises(SystemExit):
        hc.fetch_dvol('BTC', datetime(2026, 11, 1, tzinfo=timezone.utc), EXP)
