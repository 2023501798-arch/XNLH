"""Data-free regression checks for the public Python/Rust boundary."""
import json
import math

import pytest
import quant_rs

BASE_MS = 1767225600000
BAR_COUNT = 16


def simulation(mode, direction, allowed=True):
    prices = [100.0] * BAR_COUNT
    highs = [100.2] * BAR_COUNT
    lows = [99.8] * BAR_COUNT
    times = [BASE_MS + i * 3600000 for i in range(BAR_COUNT)]
    permissions = [allowed] * BAR_COUNT
    if mode == "single":
        raw = quant_rs.run_sltp_simulation(
            prices, highs, lows, prices, times,
            [0, direction] + [0] * (BAR_COUNT - 2),
            symbol="PRIVATE", entry_allowed=permissions,
        )
    else:
        signal = dict(
            symbol="PRIVATE", timestamp_ms=BASE_MS, direction=direction,
            ref_price=100.0, sl_price=97.0 if direction == 1 else 103.0,
            tp_price=None, max_holding_sec=10800, order_qty=1.0,
        )
        raw = quant_rs.run_dual_resolution_simulation_py(
            json.dumps([signal]), prices, highs, lows, prices,
            [10000.0] * BAR_COUNT, times, entry_allowed=permissions,
        )
    return json.loads(raw)


@pytest.mark.parametrize("mode", ["single", "dual"])
@pytest.mark.parametrize("direction", [1, -1])
def test_pyo3_real_execution_and_entry_permission(mode, direction):
    result = simulation(mode, direction)
    assert result["trades"], "positive control must execute a trade"
    assert all(trade["direction"] == direction for trade in result["trades"])
    assert len(result["equity_curve"]) == BAR_COUNT
    assert all(math.isfinite(value) for value in result["equity_curve"])
    for trade in result["trades"]:
        assert trade["entry_idx"] <= trade["exit_idx"]
        assert trade["entry_time"].endswith("Z")
        assert trade["exit_time"].endswith("Z")
        assert math.isfinite(trade["net_return"])
    blocked = simulation(mode, direction, allowed=False)
    assert blocked["trades"] == []
    assert blocked["equity_curve"] == [1.0] * BAR_COUNT


@pytest.mark.parametrize("case", ["nan_price", "invalid_time", "permissions", "dual_json"])
def test_pyo3_invalid_inputs_remain_explicit_python_errors(case):
    if case == "dual_json":
        with pytest.raises(ValueError, match="Invalid signals_json"):
            quant_rs.run_dual_resolution_simulation_py(
                "{broken", [100.0], [101.0], [99.0], [100.0], [1.0], [BASE_MS]
            )
        return
    prices = [100.0, 100.0]
    times = [BASE_MS, BASE_MS + 3600000]
    permissions = [True, True]
    if case == "nan_price":
        prices[1] = float("nan")
    elif case == "invalid_time":
        times[1] = 0
    else:
        permissions.pop()
    with pytest.raises(ValueError):
        quant_rs.run_sltp_simulation(
            prices, [101.0, 101.0], [99.0, 99.0], [100.0, 100.0],
            times, [0, 1], entry_allowed=permissions,
        )
