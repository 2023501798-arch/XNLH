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


def test_real_system_handler_without_financial_io():
    tree = ast.parse((ROOT/'quant/dashboard/app.py').read_text())
    fun = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'api_system_status')
    fun.decorator_list = []
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 10, 31, 15, tzinfo=timezone.utc)
    ns = dict(datetime=Clock, timezone=timezone, shutil=shutil, collect_services=lambda: [],
              build_runtime_status=lambda *a: {'checks':[dict(id='gate', status='unknown')]},
              _DATA_DIR='', DB_TRADING='', DB_ALPHA='', UNIVERSE_DB='', jsonify=lambda x:x)
    exec(compile(ast.Module(body=[fun],type_ignores=[]), '<handler>', 'exec'), ns)
    assert ns['api_system_status']()['us_market'] == 'CLOSED'
    with patch('config.market_calendar.market_clock', side_effect=ValueError('bad calendar')):
        result = ns['api_system_status']()
    assert result['us_market'] == 'UNKNOWN' and result['calendar'] is None


@pytest.mark.parametrize('target', ['quant/dashboard/static/js/panel.js'])
@pytest.mark.parametrize('stamp,phase,next_stamp,expected', [
    ('2026-11-02T20:30:00Z', '开盘中', '2026-11-03 16:00 UTC', '14:30 UTC'),
    ('2026-10-30T13:00:00Z', '盘前', '2026-10-30 15:00 UTC', '13:30 UTC'),
    ('2026-10-31T15:00:00Z', '休市', '2026-11-02 16:00 UTC', '信号K线'),
    ('2026-11-02T17:00:00Z', '入场时段', '2026-11-02 18:00 UTC', '21:00 UTC'),
    ('2026-11-27T18:30:00Z', '入场时段', '2026-11-30 16:00 UTC', '18:00 UTC'),
    ('2028-01-04T15:00:00Z', '日历未同步', '', '信号K线'),
])
def test_actual_frontend_clock(target, stamp, phase, next_stamp, expected):
    node = shutil.which('node') or shutil.which('node.exe') or '/mnt/c/Program Files/nodejs/node.exe'
    assert Path(node).exists(), 'Node is required for this frontend check'
    src = (ROOT/target).read_text()
    session = src[src.index('const SESSIONS = {'):src.index('function poolGroups()')]
    helpers = src[src.index('function calendarView('):src.index('// HELPERS')]
    countdown = src[src.index('function updateCountdown()'):src.index('setInterval(updateCountdown, 1000)')]
    payload = market_clock(datetime.fromisoformat(stamp.replace('Z','+00:00')))
    code = """const vm=require('vm'); const els={};
const RealDate=Date;class Fixed extends RealDate{constructor(...a){super(...(a.length?a:[STAMP]));}}
const ctx={Date:Fixed,Intl,DATA:{system:{calendar:PAYLOAD}},parseTrustedConfig:()=>({hold_hours:3}),
poolGroups:()=>({US:['NVDA'],KR:[]}),document:{getElementById:k=>els[k]||(els[k]={})}};
vm.createContext(ctx);vm.runInContext(SOURCE+';renderSessionPanel();updateCountdown();',ctx);
console.log(JSON.stringify(els));"""
    code = code.replace('STAMP',json.dumps(stamp)).replace('PAYLOAD',json.dumps(payload)).replace('SOURCE',json.dumps(session+helpers+countdown))
    p = subprocess.run([node,'-'],input=code,text=True,capture_output=True,timeout=20)
    assert p.returncode == 0, p.stderr
    result = json.loads(p.stdout)
    assert result['phase-pill']['textContent'] == phase
    assert expected in result['session-detail']['innerHTML']
    assert 'EOD FLAT' not in result['phase-pill']['textContent']
    assert next_stamp in result['countdown-sub']['textContent']
    ruler = result['day-ruler']['innerHTML']
    if stamp.startswith('2026-11-02'):
        # Monday: the three US entry moments are marked, and Korea's session has already finished.
        assert ruler.count('ruler-dot') == 3
        assert '今天不再开盘' in ruler
    if stamp.startswith('2026-10-31'):
        assert '今天休市' in ruler and 'ruler-dot' not in ruler
    if stamp.startswith('2028'):
        assert '日历未同步' in ruler
