"""A local backup only counts if it was checked the way a restore would use it."""
import gzip
import hashlib
import importlib.util
import io
import json
import shutil
import sqlite3
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('pull_backups', ROOT / 'quant/scripts/pull_backups.py')
pb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pb)

NOW = datetime(2026, 11, 7, 12, 0, tzinfo=timezone.utc)
TAKEN = NOW - timedelta(hours=9)


def make_ledger(path, trades=39, last_equity='2026-11-07 02:59:30', keys=pb.REQUIRED_KEYS, pool=5):
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT)')
        db.execute('CREATE TABLE trades (id INTEGER)')
        db.execute('CREATE TABLE equity (ts TEXT)')
        db.execute('CREATE TABLE pool_symbols (symbol TEXT)')
        db.executemany('INSERT INTO shadow_state VALUES (?, ?)', [(k, '1') for k in keys])
        db.executemany('INSERT INTO trades VALUES (?)', [(i,) for i in range(trades)])
        if last_equity:
            db.execute('INSERT INTO equity VALUES (?)', (last_equity,))
        db.executemany('INSERT INTO pool_symbols VALUES (?)', [(str(i),) for i in range(pool)])


def make_universe(path, production=5):
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE symbols (symbol TEXT, state TEXT)')
        db.execute('CREATE TABLE kv (k TEXT, v TEXT)')
        db.execute("INSERT INTO kv VALUES ('last_rotation_date', '2026-10-27')")
        db.executemany('INSERT INTO symbols VALUES (?, ?)',
                       [(str(i), 'PRODUCTION' if i < production else 'SHADOW') for i in range(20)])


def squeeze(plain, target):
    with open(plain, 'rb') as source, gzip.open(target, 'wb') as out:
        shutil.copyfileobj(source, out)


GOOD_CANDLES = gzip.compress(b't,o,h,l,c,v,n\n1794000000000,1,1,1,1,1,1\n')
GOOD_HOUR = gzip.compress(b'{"ts":1794000000000,"coin":"BTC"}\n')


class FakeServer:
    """Serves real gzip files. Only the transport is replaced."""

    def __init__(self, folder, taken_at=TAKEN, corrupt_copy=False, candles=None, onchain=None):
        self.folder, self.taken_at, self.corrupt_copy = Path(folder), taken_at, corrupt_copy
        self.candles = {'NVDA/20261106.csv.gz': GOOD_CANDLES} if candles is None else candles
        self.onchain = {'trade/BTC/20261107_09.jsonl.gz': GOOD_HOUR} if onchain is None else onchain

    def newest(self, name):
        path = self.folder / f'{name}.db.gz'
        if not path.exists():
            raise pb.BackupProblem(f'no {name} backup on the server')
        return str(path), hashlib.sha256(path.read_bytes()).hexdigest(), self.taken_at

    def candle_sizes(self):
        return {name: len(data) for name, data in self.candles.items()}

    def fetch_candles(self, names, local):
        with tarfile.open(local, 'w') as tar:
            for name in names:
                info = tarfile.TarInfo(name)
                info.size = len(self.candles[name])
                tar.addfile(info, io.BytesIO(self.candles[name]))

    def onchain_sizes(self):
        return {name: len(data) for name, data in self.onchain.items()}

    def fetch_onchain(self, names, local):
        with tarfile.open(local, 'w') as tar:
            for name in names:
                info = tarfile.TarInfo(name)
                info.size = len(self.onchain[name])
                tar.addfile(info, io.BytesIO(self.onchain[name]))

    def fetch(self, remote, local):
        shutil.copy(remote, local)
        if self.corrupt_copy:
            with open(local, 'ab') as f:
                f.write(b'x')


@pytest.fixture
def server_dir(tmp_path):
    folder = tmp_path / 'server'
    folder.mkdir()
    make_ledger(tmp_path / 'l.db')
    make_universe(tmp_path / 'u.db')
    squeeze(tmp_path / 'l.db', folder / 'trading_log.db.gz')
    squeeze(tmp_path / 'u.db', folder / 'universe.db.gz')
    return folder


def test_a_good_pull_keeps_checked_copies_and_their_facts(server_dir, tmp_path):
    dest = tmp_path / 'local'
    assert pb.pull(FakeServer(server_dir), dest, NOW, 30) == []
    latest = json.loads((dest / 'latest.json').read_text(encoding='utf-8'))
    assert latest['trading_log']['trades'] == 39 and latest['universe']['production'] == 5
    assert (dest / '2026-11-07' / 'trading_log.db.gz').exists()
    assert not list(dest.rglob('*.part'))
    assert pb.status(dest, NOW) == []


def test_an_old_server_backup_is_reported(server_dir, tmp_path):
    problems = pb.pull(FakeServer(server_dir, taken_at=NOW - timedelta(hours=40)), tmp_path / 'local', NOW, 30)
    assert len(problems) == 2 and 'newest server backup' in problems[0]


def test_a_damaged_copy_is_not_kept(server_dir, tmp_path):
    dest = tmp_path / 'local'
    problems = pb.pull(FakeServer(server_dir, corrupt_copy=True, candles={}), dest, NOW, 30)
    assert 'digest' in problems[0]
    assert not list(dest.rglob('*.db.gz')) and not list(dest.rglob('*.part'))


def test_shrinking_trades_keep_the_earlier_copy(server_dir, tmp_path):
    dest = tmp_path / 'local'
    assert pb.pull(FakeServer(server_dir), dest, NOW, 30) == []
    make_ledger(tmp_path / 'less.db', trades=3)
    squeeze(tmp_path / 'less.db', server_dir / 'trading_log.db.gz')
    problems = pb.pull(FakeServer(server_dir, taken_at=TAKEN + timedelta(hours=1)), dest, NOW, 30)
    assert 'down from 39' in problems[0]
    assert json.loads((dest / 'latest.json').read_text(encoding='utf-8'))['trading_log']['trades'] == 39


@pytest.mark.parametrize('build,expected', [
    (lambda p: p.write_bytes(b'not a database at all' * 100), 'not a usable'),
    (lambda p: make_ledger(p, keys=('capital',)), 'risk state'),
    (lambda p: make_ledger(p, pool=0), 'empty trading pool'),
    (lambda p: make_ledger(p, last_equity=None), 'no equity'),
    (lambda p: make_ledger(p, last_equity='2026-11-01 00:00:00'), 'stopped recording'),
])
def test_an_unusable_ledger_is_refused(tmp_path, build, expected):
    plain = tmp_path / 'bad.db'
    build(plain)
    squeeze(plain, tmp_path / 'bad.gz')
    with pytest.raises(pb.BackupProblem, match=expected):
        pb.verify(tmp_path / 'bad.gz', pb.check_ledger, TAKEN)


def test_a_truncated_archive_is_refused(tmp_path):
    make_ledger(tmp_path / 'l.db')
    squeeze(tmp_path / 'l.db', tmp_path / 'l.gz')
    data = (tmp_path / 'l.gz').read_bytes()
    (tmp_path / 'l.gz').write_bytes(data[:len(data) // 2])
    with pytest.raises(pb.BackupProblem, match='decompress'):
        pb.verify(tmp_path / 'l.gz', pb.check_ledger, TAKEN)


def test_a_universe_without_a_pool_is_refused(tmp_path):
    make_universe(tmp_path / 'u.db', production=0)
    squeeze(tmp_path / 'u.db', tmp_path / 'u.gz')
    with pytest.raises(pb.BackupProblem, match='0 in production'):
        pb.verify(tmp_path / 'u.gz', pb.check_universe, TAKEN)


def test_retention_only_touches_dated_folders(tmp_path):
    for name in ('2026-11-01', '2026-11-02', '2026-11-03', 'notes'):
        (tmp_path / name).mkdir()
    (tmp_path / 'latest.json').write_text('{}', encoding='utf-8')
    pb.prune(tmp_path, 2)
    assert sorted(p.name for p in tmp_path.iterdir()) == ['2026-11-02', '2026-11-03', 'latest.json', 'notes']


def test_a_failed_pull_prunes_nothing(server_dir, tmp_path):
    dest = tmp_path / 'local'
    for day in ('2026-10-01', '2026-10-02'):
        (dest / day).mkdir(parents=True)
    assert pb.pull(FakeServer(server_dir, corrupt_copy=True), dest, NOW, 1)
    assert (dest / '2026-10-01').exists() and (dest / '2026-10-02').exists()


def test_status_reports_stale_missing_and_empty(server_dir, tmp_path):
    dest = tmp_path / 'local'
    dest.mkdir()
    assert pb.status(dest, NOW)[0].endswith('nothing held locally')
    assert pb.pull(FakeServer(server_dir), dest, NOW, 30) == []
    assert 'days old' in pb.status(dest, NOW + timedelta(days=5))[0]
    (dest / '2026-11-07' / 'universe.db.gz').unlink()
    assert any('is gone' in p for p in pb.status(dest, NOW))


def ledger_with(path, **values):
    make_ledger(path)
    with sqlite3.connect(path) as db:
        db.executemany('INSERT OR REPLACE INTO shadow_state VALUES (?, ?)', list(values.items()))


@pytest.mark.parametrize('key,value', [
    ('peak_equity', 'NaN'), ('peak_equity', 'inf'), ('peak_equity', '-1'), ('peak_equity', ''),
    ('capital', 'NaN'), ('day_start_equity', 'x'),
    ('kill_switch_stopped', 'banana'), ('kill_switch_stopped', '2'),
    ('consecutive_losses', '-1'), ('consecutive_losses', '1.5'), ('consecutive_losses', '4294967296'),
    ('daily_anchor_day', '2026-13-01'), ('daily_anchor_day', '2026-1-1'),
    ('stopped_at', 'yesterday'), ('stopped_at', '2026-11-07 03:00:00'),
])
def test_risk_state_the_engine_would_refuse_is_refused(tmp_path, key, value):
    path = tmp_path / 'ledger.db'
    ledger_with(path, **{key: value})
    with pytest.raises(pb.BackupProblem, match=key):
        pb.check_ledger(path, TAKEN)


def test_risk_state_the_engine_accepts_passes(tmp_path):
    path = tmp_path / 'ledger.db'
    ledger_with(path, peak_equity='805.651642', capital='752.686439', day_start_equity='752.686439',
                kill_switch_stopped='0', consecutive_losses='4', daily_anchor_day='2026-11-07',
                stopped_at='2026-11-07T03:00:00+00:00')
    assert pb.check_ledger(path, TAKEN)['peak_equity'] == '805.651642'


@pytest.mark.parametrize('last_equity,ok', [
    ('2026-11-07 03:04:00', True), ('2026-11-07 03:06:00', False), ('2026-11-17 03:00:00', False)])
def test_equity_after_the_backup_is_refused(tmp_path, last_equity, ok):
    path = tmp_path / 'ledger.db'
    make_ledger(path, last_equity=last_equity)
    if ok:
        pb.check_ledger(path, TAKEN)
    else:
        with pytest.raises(pb.BackupProblem, match='after the backup'):
            pb.check_ledger(path, TAKEN)


def test_an_unreadable_equity_time_is_a_problem_not_a_crash(tmp_path):
    path = tmp_path / 'ledger.db'
    make_ledger(path, last_equity='not a time')
    with pytest.raises(pb.BackupProblem, match='unreadable'):
        pb.check_ledger(path, TAKEN)


class Reporting:
    def __init__(self, returncode=0, down=False):
        self.calls, self.returncode, self.down = [], returncode, down

    def run(self, command, timeout=90, stdin_text=None):
        if self.down:
            raise pb.LinkDown('gone')
        self.calls.append((command, stdin_text))
        return SimpleNamespace(returncode=self.returncode, stdout='', stderr='')


def test_a_good_pull_marks_the_server_and_sends_nothing():
    server = Reporting()
    assert pb.report(server, []) is True
    assert server.calls == [(f'touch {pb.PULL_MARKER}', None)]


def test_a_bad_pull_alerts_and_leaves_the_mark_alone():
    server = Reporting()
    assert pb.report(server, ['trading_log: <bad> & late']) is True
    (command, text), = server.calls
    assert command == f'{pb.OPS} notify'
    assert '&lt;bad&gt; &amp; late' in text and 'touch' not in command


@pytest.mark.parametrize('server', [Reporting(returncode=1), Reporting(down=True)])
def test_a_report_that_failed_is_not_hidden(server, capsys):
    assert pb.report(server, []) is False
    assert 'could not tell the server' in capsys.readouterr().out


@pytest.mark.parametrize('problems,reported,code', [([], True, 0), (['x'], True, 1), ([], False, 1)])
def test_exit_code_counts_the_pull_and_the_report(monkeypatch, tmp_path, problems, reported, code):
    monkeypatch.setattr(pb, 'BackupServer', lambda: object())
    monkeypatch.setattr(pb, 'pull', lambda *args: problems)
    monkeypatch.setattr(pb, 'report', lambda *args: reported)
    assert pb.main(['--dest', str(tmp_path)]) == code


def test_new_candle_days_are_copied_and_held_ones_are_not_asked_for(tmp_path):
    server = FakeServer(tmp_path)
    assert pb.pull_candles(server, tmp_path / 'c', NOW) == []
    assert (tmp_path / 'c' / 'NVDA' / '20261106.csv.gz').read_bytes() == GOOD_CANDLES
    assert not (tmp_path / 'c' / 'incoming.tar').exists()

    def nothing_to_fetch(_names, _local):
        raise AssertionError('already held')

    server.fetch_candles = nothing_to_fetch
    assert pb.pull_candles(server, tmp_path / 'c', NOW) == []


def test_a_missed_candle_run_is_reported_before_the_exchange_forgets(tmp_path):
    server = FakeServer(tmp_path, candles={'NVDA/20261104.csv.gz': GOOD_CANDLES})
    problems = pb.pull_candles(server, tmp_path / 'c', NOW)
    assert problems == ['1m candles: newest day is 2026-11-04, 3 days old']
    assert (tmp_path / 'c' / 'NVDA' / '20261104.csv.gz').exists()


def test_no_candles_at_all_is_reported(tmp_path):
    assert pb.pull_candles(FakeServer(tmp_path, candles={}), tmp_path / 'c', NOW) == ['1m candles: none on the server']


def test_a_damaged_candle_file_is_not_kept(tmp_path):
    server = FakeServer(tmp_path, candles={'NVDA/20261106.csv.gz': b'not gzip'})
    problems = pb.pull_candles(server, tmp_path / 'c', NOW)
    assert problems and problems[0].startswith('1m candles: BadGzipFile')
    assert not (tmp_path / 'c' / 'NVDA' / '20261106.csv.gz').exists()


def test_a_candle_name_with_a_path_in_it_is_ignored(tmp_path):
    server = FakeServer(tmp_path, candles={'../../evil/20261106.csv.gz': GOOD_CANDLES})
    assert pb.pull_candles(server, tmp_path / 'c', NOW) == ['1m candles: none on the server']


def test_a_candle_problem_does_not_undo_the_backup(server_dir, tmp_path):
    dest = tmp_path / 'local'
    problems = pb.pull(FakeServer(server_dir, candles={}), dest, NOW, 30)
    assert problems == ['1m candles: none on the server']
    assert json.loads((dest / 'latest.json').read_text(encoding='utf-8'))['trading_log']['trades'] == 39


def test_both_sides_agree_on_the_candle_format():
    from quant.scripts import sync_candles_1m as sync
    assert ','.join(sync.HEADER) == pb.CANDLE_HEADER


def test_a_day_the_server_filled_in_is_copied_again(tmp_path):
    server = FakeServer(tmp_path)
    assert pb.pull_candles(server, tmp_path / 'c', NOW) == []
    fuller = gzip.compress(b't,o,h,l,c,v,n\n1794000000000,1,1,1,1,1,1\n1794000060000,1,1,1,1,1,1\n')
    server.candles = {'NVDA/20261106.csv.gz': fuller}
    assert pb.pull_candles(server, tmp_path / 'c', NOW) == []
    assert (tmp_path / 'c' / 'NVDA' / '20261106.csv.gz').read_bytes() == fuller


def test_a_failed_bundle_still_clears_the_server_temp_file():
    commands = []
    server = pb.BackupServer.__new__(pb.BackupServer)

    def run(command, **_kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=1, stdout='')

    server.run = run
    with pytest.raises(pb.BackupProblem):
        server.fetch_candles(['NVDA/20261106.csv.gz'], 'unused')
    assert commands[-1].startswith('rm -f ')


def test_finished_recorder_hours_are_copied_and_the_open_hour_is_not(tmp_path):
    hours = {'trade/BTC/20261107_09.jsonl.gz': GOOD_HOUR, 'book/o278250/20261107_10.jsonl.gz': GOOD_HOUR,
             'ctx/BTC/20261107_11.jsonl.gz': GOOD_HOUR, 'trade/BTC/../x/20261107_09.jsonl.gz': GOOD_HOUR}
    dest = tmp_path / 'onchain'
    assert pb.pull_onchain(FakeServer(tmp_path, onchain=hours), dest, NOW) == []
    assert (dest / 'trade/BTC/20261107_09.jsonl.gz').read_bytes() == GOOD_HOUR
    assert (dest / 'book/o278250/20261107_10.jsonl.gz').exists()
    assert not (dest / 'ctx/BTC/20261107_11.jsonl.gz').exists(), 'the hour that just ended may still grow'


def test_a_stopped_recorder_is_reported(tmp_path):
    old = {'trade/BTC/20261107_05.jsonl.gz': GOOD_HOUR}
    problems = pb.pull_onchain(FakeServer(tmp_path, onchain=old), tmp_path / 'onchain', NOW)
    assert any('may have stopped' in p for p in problems)


def test_a_damaged_recorder_hour_is_not_kept(tmp_path):
    hours = {'trade/BTC/20261107_09.jsonl.gz': b'not gzip', 'trade/ETH/20261107_09.jsonl.gz': GOOD_HOUR}
    dest = tmp_path / 'onchain'
    problems = pb.pull_onchain(FakeServer(tmp_path, onchain=hours), dest, NOW)
    assert problems == ['onchain: 1 damaged hour files not kept']
    assert not (dest / 'trade/BTC/20261107_09.jsonl.gz').exists()
    assert (dest / 'trade/ETH/20261107_09.jsonl.gz').exists()
