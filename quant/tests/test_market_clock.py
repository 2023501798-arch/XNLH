"""Cash calendar and display tests; frozen signal/engine files stay untouched."""
import ast
import json
import shutil
import subprocess
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from quant.config.market_calendar import session_schedule, market_clock, is_regular_session

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('day,opening,closing', [
    ('2026-10-30', '13:30', '20:00'), ('2026-11-02', '14:30', '21:00'),
    ('2026-11-27', '14:30', '18:00'), ('2026-12-24', '14:30', '18:00'),
    ('2027-11-26', '14:30', '18:00')])
def test_calendar_boundaries(day, opening, closing):
    row = session_schedule('US', date.fromisoformat(day))
    assert row['open_utc'][11:16] == opening
    assert row['close_utc'][11:16] == closing
    a = datetime.fromisoformat(row['open_utc']).replace(tzinfo=timezone.utc)
    b = datetime.fromisoformat(row['close_utc']).replace(tzinfo=timezone.utc)
    assert is_regular_session('US', a)
    assert not is_regular_session('US', b)


@pytest.mark.parametrize('day', ['2026-10-31', '2026-11-26', '2027-01-01'])
def test_closed_dates(day):
    row = session_schedule('US', date.fromisoformat(day))
    assert row['valid'] and not row['trading_day'] and row['open_utc'] is None


def test_cross_year_and_separate_live_eod():
    assert session_schedule('US', date(2027, 1, 4))['valid']
    assert not session_schedule('US', date(2028, 1, 4))['valid']
    row = session_schedule('US', date(2026, 11, 27))
    assert row['close_utc'].endswith('18:00:00')
    assert row['engine_eod_utc'].endswith('21:00:00')
    preview = market_clock(datetime(2026, 12, 31, 23, tzinfo=timezone.utc))
    assert preview['markets']['US']['valid']
    assert all(r['valid'] for r in preview['markets']['US']['sessions'])


def test_local_cli_no_runtime_dependencies(capsys):
    from quant.scripts.check_market_calendar import main
    assert main(['--at', '2026-11-02 14:30:00']) == 0
    assert json.loads(capsys.readouterr().out)['markets']['US']['state'] == 'OPEN'
    assert main(['--at', '2028-01-04 15:00:00']) == 1
    with pytest.raises(SystemExit):
        main(['--at', 'not-a-date'])


def test_standalone_cli_without_pytest_path(tmp_path):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHON_DOTENV_DISABLED='1')
    env.pop('PYTHONPATH', None)
    script = ROOT / 'quant/scripts/check_market_calendar.py'
    proc = subprocess.run([sys.executable, str(script), '--at', '2026-11-02 14:30:00'],
                          cwd=tmp_path, env=env, text=True, capture_output=True, timeout=15)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)['markets']['US']['state'] == 'OPEN'
    assert not list(tmp_path.iterdir())
