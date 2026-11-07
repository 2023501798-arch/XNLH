"""Acceptance receipts must preserve failures and correct timing statistics."""

import importlib.util
import os
import sys
from pathlib import Path

MODULE = (
    Path(__file__).resolve().parents[1] / "research/engineering_validation_20261024.py"
)
spec = importlib.util.spec_from_file_location("engineering_validation", MODULE)
validation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validation)


def test_engineering_receipt_preserves_real_exit_code_and_raw_output(tmp_path):
    receipt = validation.command(
        [sys.executable, "-c", "print('12/12 PASS'); raise SystemExit(7)"],
        tmp_path,
        dict(os.environ),
        tmp_path / "failed.log",
        5,
    )
    assert receipt["proc_returncode"] == 7
    assert not receipt["timed_out"]
    assert Path(receipt["log"]).read_text().strip() == "12/12 PASS"
    assert validation.digest(Path(receipt["log"])) == receipt["log_sha256"]


def test_engineering_timeout_is_explicit_and_log_is_not_overwritten(tmp_path):
    import pytest

    path = tmp_path / "timeout.log"
    receipt = validation.command(
        [sys.executable, "-c", "import time; time.sleep(10)"],
        tmp_path,
        dict(os.environ),
        path,
        1,
    )
    assert receipt["proc_returncode"] == 124 and receipt["timed_out"]
    with pytest.raises(FileExistsError):
        validation.command(
            [sys.executable, "-c", "pass"], tmp_path, dict(os.environ), path, 5
        )


def test_engineering_statistics_use_standard_median_and_nearest_rank_p95():
    numbers = list(range(1, 21))
    actual = validation.statistics_for(numbers)
    assert actual == {
        "samples": 20,
        "min_s": 1,
        "median_s": 10.5,
        "p95_nearest_rank_s": 19,
        "max_s": 20,
    }
