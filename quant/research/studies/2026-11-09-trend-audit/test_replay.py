import pandas as pd
import pytest

import replay as r


def test_open_execution_and_terminal_fee():
    days = pd.date_range('2025-01-01', periods=2)
    frame = lambda values: pd.DataFrame({'X': values}, index=days)
    out = r.replay(frame([100., 120.]), frame([110., 125.]), frame([.01, .0]),
                   frame([24., 24.]), frame([.5, 0.]))
    assert out.known_net.iloc[0] == pytest.approx(.05 - .005 - .5 * r.old.COST)
    assert out.gross.iloc[1] == pytest.approx(.05 / (1 + out.known_net.iloc[0]))
    assert out.cost.iloc[1] == pytest.approx(.6 * r.old.COST / (1 + out.known_net.iloc[0]))
    terminal = r.replay(frame([100., 120.]), frame([110., 125.]), frame([0., 0.]),
                        frame([24., 24.]), frame([0., .5]))
    assert terminal.cost.iloc[-1] == pytest.approx((.5 + .5 * 125 / 120) * r.old.COST)


def test_missing_open_does_not_close_held_position():
    days = pd.date_range('2025-01-01', periods=2)
    frame = lambda values: pd.DataFrame({'X': values}, index=days)
    out = r.replay(frame([100., float('nan')]), frame([100., 110.]), frame([0., 0.]),
                   frame([24., 23.]), frame([.5, 0.]))
    assert out.missing_open.tolist() == [0, 1]
    assert out.missing_hours.tolist() == [0, 1]
    assert out.gross.iloc[-1] > 0
    assert out.stressed_net.iloc[-1] < out.known_net.iloc[-1]


def test_next_close_cannot_change_target(monkeypatch):
    dates = pd.date_range('2023-01-01', '2024-01-03')
    close = pd.DataFrame({'X': [100 + i + i % 2 for i in range(len(dates))]}, index=dates, dtype=float)
    notional = close.copy()
    monkeypatch.setattr(r, 'DAYS', dates[-3:])
    causal = r.targets(close, notional, r.old.momentum)
    close.loc[dates[-2], 'X'] = float('nan')
    changed = r.targets(close, notional, r.old.momentum)
    assert causal.loc[dates[-2], 'X'] != 0
    pd.testing.assert_series_equal(causal.loc[dates[-2]], changed.loc[dates[-2]])
