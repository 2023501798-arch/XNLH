"""The panel reads each part on its own, holds no key, and a lost request keeps recent numbers without faking them."""
import base64
import gzip
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from quant.dashboard import status

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 11, 8, 10, 30, tzinfo=timezone.utc)
HOUR = '20261108_10'


def gz(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b''.join(gzip.compress((json.dumps(r) + '\n').encode()) for r in records))


@pytest.fixture
def data_dir(tmp_path):
    on = tmp_path / 'onchain'
    gz(on / 'meta' / 'outcomes' / f'{HOUR}.jsonl.gz', [{'ts': 1, 'outcomes': [
        {'outcome': 27825, 'name': 'Recurring', 'description': 'class:priceBinary|underlying:BTC|expiry:20261109-0600|targetPrice:76012|period:1d'},
        {'outcome': 22102, 'name': 'template:priceTouch', 'description': 'perp:xyz:CL|target:105|time:20261201-0000'},
        {'outcome': 27949, 'name': 'template:sportsContestWinner', 'description': 'competition:NBA'}]}])
    gz(on / 'book' / 'o278250' / f'{HOUR}.jsonl.gz', [{'ts': 1, 'bids': [['0.40', '10', 1]], 'asks': [['0.44', '5', 1]]}])
    gz(on / 'ctx' / 'BTC' / f'{HOUR}.jsonl.gz', [{'ts': 1, 'markPx': '76100.5'}])
    gz(on / 'trade' / 'BTC' / f'{HOUR}.jsonl.gz', [{'ts': 1, 'px': '76100'}])
    (tmp_path / 'candles_1m' / 'BTC').mkdir(parents=True)
    (tmp_path / 'candles_1m' / 'BTC' / '20261107.csv.gz').write_bytes(b'x')
    gz(tmp_path / 'trades' / 'NVDA' / f'{HOUR}.jsonl.gz', [{'ts': 1}])
    (tmp_path / 'backup').mkdir()
    (tmp_path / 'backup' / 'trading_log_daily_Sun.db.gz').write_bytes(b'x')
    (tmp_path / 'last_local_pull').write_text('')
    return tmp_path


def fake_fetch(body):
    if body['type'] == 'openOrders':
        return [{'coin': '#278250', 'oid': 1}]
    if body['type'] == 'clearinghouseState':
        return {'marginSummary': {'accountValue': '700.5'}, 'withdrawable': '650',
                'assetPositions': [{'position': {'coin': 'BTC', 'szi': '0'}}]}
    return {'balances': [{'coin': 'USDC', 'total': '52.2', 'hold': '2.2'}, {'coin': '+278250', 'total': '20'}]}


def fake_run(cmd, **kw):
    return subprocess.CompletedProcess(cmd, 0, stdout='inactive\n' if cmd[-1] == 'xnlh-market-collector' else 'active\n')


def test_every_part_reads_from_the_data_folder(data_dir):
    o = status.overview(data_dir, '0xabc', 950.0, now=NOW, fetch=fake_fetch, run=fake_run)
    a = o['account']
    assert a['ok'] and a['equity'] == pytest.approx(752.7) and a['outcome_positions'] == 1 and a['perp_positions'] == 0
    assert a['open_orders'] == 1
    assert a['stop_room'] == pytest.approx(752.7 - 750.0)
    assert a['withdrawable'] == pytest.approx(650 + 50.0), 'spot USDC not held by orders counts as withdrawable'
    assert o['recorder']['ok'] and o['recorder']['outcomes_live'] == 3 and o['recorder']['today_files'] == 3
    rows = {r['outcome']: r for r in o['outcomes']['rows']}
    assert set(rows) == {27825, 22102}, 'sports outcomes are not price outcomes'
    assert rows[27825]['mid'] == pytest.approx(0.42) and rows[27825]['mark'] == pytest.approx(76100.5)
    assert rows[22102]['kind'] == 'touch' and rows[22102]['bid'] is None
    assert o['data']['ok'] and o['data']['candles_1m_day'] == '20261107' and o['data']['collector_age_s'] is not None
    assert o['services']['units'] == {'xnlh-dashboard': 'active', 'xnlh-market-collector': 'inactive', 'xnlh-onchain-recorder': 'active'}
    json.dumps(o, allow_nan=False)


def test_one_unreadable_part_leaves_the_others(data_dir):
    def broken(body):
        raise OSError('exchange unreachable')
    o = status.overview(data_dir, '0xabc', None, now=NOW, fetch=broken, run=fake_run)
    assert o['account']['ok'] is False and 'exchange unreachable' in o['account']['error']
    assert o['recorder']['ok'] and o['outcomes']['ok'] and o['data']['ok'] and o['services']['ok']


def test_no_address_means_no_exchange_call_and_no_stop_without_a_start(tmp_path):
    calls = []
    o = status.overview(tmp_path, '', None, now=NOW, fetch=calls.append, run=fake_run)
    assert o['account'] == {'ok': True, 'configured': False} and not calls
    assert o['recorder']['ok'] is False and o['outcomes']['ok'] is False
    assert not (tmp_path / 'onchain').exists(), 'reading never creates folders'


def test_a_half_written_tail_still_gives_the_last_complete_line(tmp_path):
    path = tmp_path / 'x.jsonl.gz'
    tail = gzip.compress(b'{"a": 2, "padding": "' + b'x' * 200 + b'"}\n')
    path.write_bytes(gzip.compress(b'{"a": 1}\n') + tail[:len(tail) // 2])
    assert status._last_line(path) == {'a': 1}


def test_the_page_needs_a_login_and_answers_with_json(monkeypatch, data_dir):
    from quant.dashboard import app as panel
    monkeypatch.setenv('DASHBOARD_USER', 'u')
    monkeypatch.setenv('DASHBOARD_PASS', 'p')
    monkeypatch.setattr(panel, 'DATA_DIR', str(data_dir))
    monkeypatch.setattr(panel.status, 'services', lambda run=None: {'units': {}})
    monkeypatch.setitem(panel._cache, 'body', None)
    client = panel.app.test_client()
    assert client.get('/api/overview').status_code == 401
    auth = {'Authorization': 'Basic ' + base64.b64encode(b'u:p').decode()}
    r = client.get('/api/overview', headers=auth)
    assert r.status_code == 200 and r.get_json()['recorder']['ok']
    assert client.get('/', headers=auth).status_code == 200


def test_a_lost_request_holds_recent_numbers_and_a_refusal_clears_them():
    node = shutil.which('node') or shutil.which('node.exe') or '/mnt/c/Program Files/nodejs/node.exe'
    if not Path(node).exists():
        pytest.skip('node is not available')
    src = (ROOT / 'quant/dashboard/static/js/panel.js').read_text(encoding='utf-8')
    pick = src[src.index('function pick('):src.index('function mark(')]
    script = f"""
let t = 0; const Date = {{now: () => t}};
const HOLD_MS = 90000; const last = {{}};
{pick}
const out = [];
out.push(pick('a', {{ok: true, v: 1}}, false).held);
t = 60000; const held = pick('a', null, true); out.push(held.held, held.body.v);
t = 100000; out.push(Boolean(pick('a', null, true).error));
pick('b', {{ok: true, v: 2}}, false); out.push(pick('b', {{ok: false, error: 'boom'}}, false).error);
t = 101000; out.push(Boolean(pick('b', null, true).error));
console.log(JSON.stringify(out));
"""
    r = subprocess.run([node, '-'], input=script, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [False, True, 1, True, 'boom', True]
