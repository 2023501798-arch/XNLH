"""R01-R12 regression evidence: synthetic inputs, isolated DBs, no network."""
import copy
import gzip
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest


def test_r01_rolling_budget_counts_retries_without_burst_overflow():
    from quant.scripts.market_collector import RequestBudget
    now = [0.0]
    sleeps = []
    def wait(seconds):
        sleeps.append(seconds)
        now[0] += seconds
    budget = RequestBudget(limit=4, clock=lambda: now[0], sleep=wait)
    budget.acquire(2)
    budget.acquire(2)
    budget.acquire(2)
    assert sum(sleeps) == pytest.approx(60)
    assert sum(weight for _, weight in budget.calls) <= 4


def test_r01_client_charges_each_retry(monkeypatch):
    import quant.hl.client as module
    client = module.HyperliquidClient.__new__(module.HyperliquidClient)
    client.base_url = 'https://api.hyperliquid.xyz'
    client.timeout_s, client.max_retries = 1, 2
    client.request_limiter = MagicMock()
    client.http_429_count = 0
    client._session = MagicMock()
    client._session.post.side_effect = [
        SimpleNamespace(status_code=429, text='limited'),
        SimpleNamespace(status_code=200, json=lambda: {'levels': []})]
    monkeypatch.setattr(module.time, 'sleep', lambda seconds: None)
    client._post_info({'type': 'l2Book', 'coin': 'BTC'})
    assert client.request_limiter.acquire.call_count == 2
    assert client.http_429_count == 1


def parity_pair():
    common = {'entry_price': 100, 'exit_price': 101, 'direction': 1,
              'entry_time': '2026-09-10T14:00:00Z', 'exit_time': '2026-09-10T15:00:00Z',
              'bars_held': 1}
    return (dict(common, exit_type='signal', net_return=0.009, fee_total=0.001),
            dict(common, exit_reason='signal', net_pnl_pct=0.009, fee_paid=0.001))


def test_r02_injected_trade_mismatch_and_empty_inputs_fail():
    from quant.scripts.compare_rust_py import compare_trade_sequences
    left, right = parity_pair()
    assert compare_trade_sequences([left], [right]) == []
    for field, value in [('entry_price', 102), ('exit_time', '2026-09-11T00:00:00Z'),
                         ('net_pnl_pct', 0.1), ('fee_paid', 1), ('direction', -1)]:
        wrong = dict(right, **{field: value})
        assert compare_trade_sequences([left], [wrong]), field
    assert compare_trade_sequences([], [])
    assert compare_trade_sequences([left], [])


def test_r02_live_matching_rejects_duplicates_ambiguity_and_missing():
    from quant.scripts.compare_trades import compare_live_to_backtest
    live = {'trade_id': 'T1', 'symbol': 'SNDK', 'direction': 'LONG',
            'entry_time': '2026-09-10T14:00:05Z', 'entry_price': 100, 'exit_price': 101}
    bt = dict(live, direction=1, entry_time='2026-09-10T14:00:00Z')
    assert compare_live_to_backtest([live], [bt]) == []
    assert compare_live_to_backtest([live, live], [bt])
    assert compare_live_to_backtest([live], [bt, bt])
    assert compare_live_to_backtest([], [bt])
    assert compare_live_to_backtest([live], [dict(bt, exit_price=150)])


def test_r04_delayed_partial_and_failed_price_queries_never_become_fill_truth():
    from quant.hl.broker import HyperliquidBroker
    broker = HyperliquidBroker.__new__(HyperliquidBroker)
    broker.info = MagicMock()
    broker.account_address = 'synthetic'
    broker.info.query_order_by_cloid.return_value = {
        'status': 'order', 'order': {'status': 'filled', 'order': {
            'oid': 12, 'origSz': '10', 'limitPx': '999'}}}
    broker.get_price = MagicMock(side_effect=RuntimeError('price unavailable'))
    broker.info.user_fills.return_value = []
    result = broker.fetch_order_by_client_id('SNDK', '0x' + 'a' * 32)
    assert result['status'] == 'fill_pending'
    assert result['average'] is None and result['filled'] == 0
    broker.info.user_fills.return_value = [{'oid': 12, 'tid': 1, 'px': '100', 'sz': '4'}]
    assert broker.fetch_order_by_client_id('SNDK', '0x' + 'a' * 32)['status'] == 'fill_pending'
    broker.info.user_fills.return_value.append({'oid': 12, 'tid': 2, 'px': '102', 'sz': '6'})
    result = broker.fetch_order_by_client_id('SNDK', '0x' + 'a' * 32)
    assert result['status'] == 'closed' and result['fill_confirmed']
    assert result['average'] == pytest.approx(101.2)
    broker.get_price.assert_not_called()


def test_r05_manifest_is_cwd_independent_and_code_only(monkeypatch, tmp_path):
    import importlib
    from quant.scripts import deploy, healthcheck
    before = list(deploy.FILES)
    monkeypatch.chdir(tmp_path)
    importlib.reload(deploy)
    assert deploy.FILES == before
    paths = {p for p, _ in deploy.FILES}
    assert {'quant/hl/broker.py', 'quant/backtest/presets.py', 'quant/trading/signal_builder.py'} <= paths
    assert not any(p.endswith(('.db', '.env')) for p in paths)
    assert set(healthcheck.PARITY_FILES) == paths
    monkeypatch.setattr('sys.argv', ['deploy.py', '--full'])
    monkeypatch.setattr(deploy, 'ssh', MagicMock(side_effect=AssertionError('must not contact cloud')))
    with pytest.raises(SystemExit) as exc:
        deploy.main()
    assert exc.value.code != 0
    deploy.ssh.assert_not_called()


def test_r06_no_credentials_and_public_http_refused(monkeypatch):
    import dashboard.app as module
    client = module.app.test_client()
    monkeypatch.delenv('DASHBOARD_USER', raising=False)
    monkeypatch.delenv('DASHBOARD_PASS', raising=False)
    assert client.get('/').status_code == 503
    monkeypatch.setenv('DASHBOARD_USER', 'test')
    monkeypatch.setenv('DASHBOARD_PASS', 'synthetic-password')
    # 默认允许公网直连 HTTP Basic Auth (未设 DASHBOARD_LOOPBACK_ONLY)
    assert client.get('/', environ_overrides={'REMOTE_ADDR': '203.0.113.12'}).status_code == 401
    assert client.get('/', auth=('test', 'synthetic-password'), environ_overrides={'REMOTE_ADDR': '203.0.113.12'}).status_code == 200
    # 若显式开启 DASHBOARD_LOOPBACK_ONLY，非回环访问应拦截 403
    monkeypatch.setenv('DASHBOARD_LOOPBACK_ONLY', '1')
    assert client.get('/', environ_overrides={'REMOTE_ADDR': '203.0.113.12'}).status_code == 403
    monkeypatch.delenv('DASHBOARD_LOOPBACK_ONLY', raising=False)
    assert client.get('/').status_code == 401
    assert client.get('/', auth=('test', 'synthetic-password')).status_code == 200
    source = Path(module.__file__).read_text(encoding='utf-8')
    assert "host = os.environ.get('DASHBOARD_HOST', '0.0.0.0')" in source
    assert 'Refusing to start dashboard without explicit credentials' in source


def test_r06_hl_cannot_use_binance_cache(monkeypatch):
    import dashboard.app as module
    monkeypatch.setenv('EXCHANGE_TYPE', 'hyperliquid')
    monkeypatch.setattr(module, '_ensure_price_thread', lambda: None)
    monkeypatch.setattr(module, 'pool_symbols', lambda: ['SNDK'])
    monkeypatch.setattr(module, 'PRICE_CACHE', {'data': {'SNDK': {'last': 999}}, 'last_updated': 9999999999})
    monkeypatch.setattr(module, 'query_db', lambda *a, **k: [{'close': 100, 'ts': '2026-09-10 00:00:00'}])
    quote = module.get_realtime_prices()['SNDK']
    assert quote['last'] == 100
    assert quote['venue'] == 'hyperliquid' and quote['stale']


def test_r08_latest_timestamp_is_not_continuity():
    from quant.universe.data_refresh import audit_hourly_grid
    good = ['2026-09-10 00:00:00', '2026-09-10 01:00:00', '2026-09-10 02:00:00']
    args = ('2026-09-10 00:00:00', '2026-09-10 03:00:00')
    assert audit_hourly_grid(good, *args)['ok']
    missing = audit_hourly_grid([good[0], good[2]], *args)
    assert not missing['ok'] and len(missing['missing']) == 1
    assert not audit_hourly_grid(good + [good[-1]], *args)['ok']
    assert not audit_hourly_grid(good + ['2026-09-10 03:00:00'], *args)['ok']


def shard(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, 'wt', encoding='utf-8') as stream:
        for row in rows:
            stream.write(json.dumps(row) + '\n' if isinstance(row, dict) else row + '\n')


def sample(offset=0, mid=100, symbol='SNDK'):
    ts = int(datetime(2026, 9, 10, 14, tzinfo=timezone.utc).timestamp() * 1000)
    return {'ts': ts + offset, 'sym': symbol, 'mkt': 'US', 'mid': mid, 'sp_bps': 2,
            'bids': [[mid - 0.01, 10]], 'asks': [[mid + 0.01, 10]]}


def test_r09_cross_shard_minute_merge_and_idempotency(tmp_path):
    from quant.scripts.sync_market_data import ingest_all
    root, db = tmp_path / 'shards', tmp_path / 'summary.db'
    shard(root / 'SNDK' / 'a.jsonl.gz', [sample(0, 100)])
    shard(root / 'SNDK' / 'b.jsonl.gz', [sample(30000, 102)])
    assert ingest_all(root, db) == 2
    assert ingest_all(root, db) == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT samples,mid_open,mid_close,mid_high FROM minute_summary').fetchone() == (2, 100, 102, 102)


def test_r09_bad_shard_rollback_and_scoped_rebuild(tmp_path):
    from quant.scripts.sync_market_data import ingest_all
    root, db = tmp_path / 'shards', tmp_path / 'summary.db'
    a = root / 'SNDK' / 'a.jsonl.gz'
    shard(a, [sample()])
    shard(root / 'AAPL' / 'a.jsonl.gz', [sample(symbol='AAPL')])
    ingest_all(root, db)
    shard(a, [sample(mid=104), '{bad json'])
    with pytest.raises(ValueError):
        ingest_all(root, db, force_rebuild=True, target_symbols=['SNDK'])
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM minute_summary').fetchone()[0] == 2
        assert conn.execute("SELECT mid_open FROM minute_summary WHERE symbol='SNDK'").fetchone()[0] == 100
        assert conn.execute('SELECT count(*) FROM _ingest_failures').fetchone()[0] == 1
    shard(a, [sample(mid=103)])
    assert ingest_all(root, db, force_rebuild=True, target_symbols=['SNDK']) == 1
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM minute_summary WHERE symbol='AAPL'").fetchone()[0] == 1


def test_r10_regular_session_dst_and_holiday_separate_from_strategy():
    from quant.config.market_calendar import is_regular_session
    assert is_regular_session('US', datetime(2026, 9, 10, 13, 30, tzinfo=timezone.utc))
    assert not is_regular_session('US', datetime(2026, 12, 10, 13, 30, tzinfo=timezone.utc))
    assert is_regular_session('US', datetime(2026, 12, 10, 14, 30, tzinfo=timezone.utc))
    assert not is_regular_session('KR', datetime(2026, 9, 24, 1, tzinfo=timezone.utc))
    assert not is_regular_session('KR', datetime(2026, 9, 10, 6, 30, tzinfo=timezone.utc))
    assert is_regular_session('US', datetime(2027, 1, 4, 15, tzinfo=timezone.utc))
    assert not is_regular_session('US', datetime(2028, 1, 4, 15, tzinfo=timezone.utc))


def test_r10_runtime_breadth_open_end_and_exclusive_resume(monkeypatch):
    import pandas as pd
    from quant.scripts import check_breadth as module
    from quant.core.rust_accel import load_runtime_breadth_windows
    monkeypatch.setattr(module, 'load_breadth', lambda path: (pd.Series([0.5]), None, None, None))
    monkeypatch.setattr(module, 'scan_cycles', lambda *a: [
        {'trigger': pd.Timestamp('2026-10-01'), 'resume': pd.Timestamp('2026-10-03')},
        {'trigger': pd.Timestamp('2026-11-01'), 'resume': None}])
    windows = load_runtime_breadth_windows('synthetic')
    assert windows[0]['end'] == '2026-10-02'
    assert windows[1]['end'] is None


def test_r10_native_gate_requires_windows_before_reading_db(tmp_path):
    import quant_rs
    assert quant_rs.supports_runtime_breadth()
    pools = tmp_path / 'pools.json'
    pools.write_text(json.dumps({'2026-10-01': ['SNDK']}))
    db = tmp_path / 'candles.db'
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE ohlcv_1h (ts TEXT,symbol TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL)')
    args = (str(db), str(pools), 1, 14, 500, 'benchmark', False, True)
    with pytest.raises(ValueError, match='requires explicit runtime windows'):
        quant_rs.run_rolling_backtest(*args)
    raw = quant_rs.run_rolling_backtest(*args, breadth_windows_json=json.dumps([
        {'start': '2026-10-01', 'end': None, 'trigger': '2026-10-01'}]))
    result = json.loads(raw)
    assert result['n_periods'] == 1
    assert result['total_trades'] == 0 and result['final_equity'] == 500
    with pytest.raises(ValueError, match='Invalid breadth windows'):
        quant_rs.run_rolling_backtest(*args, breadth_windows_json='[{"start":"broken"}]')


@pytest.mark.parametrize('options', [[], ['--mode', 'momentum'], ['--mode', 'v2', '--factor', 'other'],
                                    ['--mode', 'v2', '--days', '7'], ['--mode', 'v2', '--weak-regime-mr']])
def test_r10_rust_cli_rejects_silent_option_loss(monkeypatch, options):
    from quant.universe import rolling_backtest
    args = ['rolling_backtest', '--engine', 'rust'] + options
    if options:
        args += ['--pools-json', 'synthetic.json']
    monkeypatch.setattr('sys.argv', args)
    with pytest.raises(SystemExit) as exc:
        rolling_backtest.main()
    assert exc.value.code == 2


def test_r08_overlap_repairs_middle_gap_without_inflating_counts(tmp_path, monkeypatch):
    import quant.universe.data_refresh as module
    base = datetime(2026, 9, 10, tzinfo=timezone.utc)
    base_ms = int(base.timestamp() * 1000)
    db = tmp_path / 'alpha.db'
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE ohlcv_1h (ts TEXT,symbol TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL,PRIMARY KEY(ts,symbol))')
        conn.executemany('INSERT INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', [
            ('2026-09-10 00:00:00', 'SNDK', 100, 101, 99, 100, 1),
            ('2026-09-10 02:00:00', 'SNDK', 100, 101, 99, 100, 1)])
    rows = [[base_ms + hour * 3600000, 100, 101, 99, 100, 1] for hour in range(3)]
    monkeypatch.setattr(module.time, 'sleep', lambda seconds: None)
    count, failed = module.refresh_alpha_os(db_path=str(db), fetch_page=lambda *a: rows)
    assert count == 1 and failed == []
    assert module.refresh_alpha_os(db_path=str(db), fetch_page=lambda *a: rows)[0] == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM ohlcv_1h').fetchone()[0] == 3


def test_r09_legacy_aggregate_requires_safe_migration(tmp_path):
    from quant.scripts.sync_market_data import ingest_all, get_db_connection
    db, root = tmp_path / 'legacy.db', tmp_path / 'shards'
    root.mkdir()
    with get_db_connection(db) as conn:
        conn.execute('INSERT INTO minute_summary VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                     ('SNDK', 60, 'legacy', 'US', 1, 10, 100, 100, 100, 100, 1, 1, 1, 1, 10, 10))
    with pytest.raises(ValueError, match='new empty database'):
        ingest_all(root, db, force_rebuild=True)
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT samples FROM minute_summary').fetchone()[0] == 10


def test_r07_legacy_tables_reject_a_second_strategy_without_overwrite(tmp_path):
    from quant.universe import db as module
    from quant.universe.models import RollingEval, AssetQualityScore
    from quant.universe.rolling_engine import evaluate_symbol
    db_path = str(tmp_path / 'universe.db')
    module.init_db(db_path)
    ev = RollingEval(symbol='SNDK', eval_date='2026-09-10', window='30D', trades=5)
    module.save_rolling_eval(ev, db_path)
    with pytest.raises(ValueError, match='single-strategy'):
        module.save_rolling_eval(ev, db_path, strategy_id='second_test_strategy')
    score = AssetQualityScore(symbol='SNDK', eval_date='2026-09-10')
    module.save_quality_score(score, db_path)
    with pytest.raises(ValueError, match='single-strategy'):
        module.save_quality_score(score, db_path, strategy_id='second_test_strategy')
    with pytest.raises(ValueError, match='dual_mode_1h only'):
        evaluate_symbol('SNDK', 'SNDK', strategy_id='second_test_strategy')
    with sqlite3.connect(db_path) as conn:
        assert conn.execute('SELECT trades FROM rolling_eval').fetchall() == [(5,)]
        assert conn.execute('SELECT count(*) FROM asset_scores').fetchone()[0] == 1
