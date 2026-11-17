"""A local backup only counts if it was checked the way a restore would use it."""
import gzip
import hashlib
import importlib.util
import io
import json
import shutil
import sqlite3
import sys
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


def test_a_pull_copies_both_kinds_and_reports_only_their_problems(tmp_path):
    dest = tmp_path / 'local'
    assert pb.pull(FakeServer(tmp_path), dest, NOW) == []
    assert (dest / 'candles_1m' / 'NVDA' / '20261106.csv.gz').exists()
    assert (dest / 'onchain' / 'trade' / 'BTC' / '20261107_09.jsonl.gz').exists()
    assert pb.status(dest, NOW) == []
    assert pb.status(tmp_path / 'empty', NOW) == ['1m candles: nothing recent held locally', 'onchain: nothing recent held locally']


def test_a_backlog_comes_over_oldest_first_in_batches_and_a_timeout_keeps_what_arrived(tmp_path, monkeypatch):
    import subprocess
    hours = {f'trade/BTC/20261107_0{h}.jsonl.gz': GOOD_HOUR for h in range(1, 10)}
    server = FakeServer(tmp_path, onchain=hours)
    monkeypatch.setattr(pb, 'ONCHAIN_BATCH_BYTES', 3 * len(GOOD_HOUR))
    asked, real = [], server.fetch_onchain

    def slow_after_two(names, local):
        asked.append(list(names))
        if len(asked) == 3:
            raise subprocess.TimeoutExpired('scp', 600)
        real(names, local)
    server.fetch_onchain = slow_after_two
    dest = tmp_path / 'onchain'
    problems = pb.pull_onchain(server, dest, NOW)
    assert asked[0] == ['trade/BTC/20261107_01.jsonl.gz', 'trade/BTC/20261107_02.jsonl.gz', 'trade/BTC/20261107_03.jsonl.gz']
    assert len(list(dest.glob('trade/BTC/*.jsonl.gz'))) == 6
    assert problems == [p for p in problems if 'TimeoutExpired after 6 of 9' in p] and problems


def test_ssh_sends_utf8_lf_bytes_without_crlf_or_gbk_crash(monkeypatch):
    sl = sys.modules['server_link']
    captured = {}

    def fake_run(args, **kwargs):
        captured['args'] = args
        captured['kwargs'] = kwargs
        return sl.subprocess.CompletedProcess(args, 0, 'ok-中文'.encode('utf-8'), b'')

    monkeypatch.setattr(sl.subprocess, 'run', fake_run)
    res = sl.Server._ssh('proxy', 'tar -T -', 10, stdin_text='💾\na/b.gz\nc/d.gz\n')
    assert captured['kwargs']['input'] == b'\xf0\x9f\x92\xbe\na/b.gz\nc/d.gz\n'
    assert b'\r\n' not in captured['kwargs']['input']
    assert 'text' not in captured['kwargs']
    assert res.stdout == 'ok-中文'


def test_proxy_command_uses_connect_on_windows_and_nc_on_posix(monkeypatch, tmp_path):
    sl = sys.modules['server_link']
    fake_connect = tmp_path / 'Git' / 'mingw64' / 'bin' / 'connect.exe'
    fake_connect.parent.mkdir(parents=True)
    fake_connect.write_bytes(b'')

    monkeypatch.setattr(sl.os, 'name', 'nt')
    monkeypatch.setenv('XNLH_SSH_CONNECT', str(fake_connect))
    assert sl._proxy_command(10808) == f'"{fake_connect.as_posix()}" -S 127.0.0.1:10808 %h %p'

    monkeypatch.setattr(sl.os, 'name', 'posix')
    assert sl._proxy_command(10808) == 'nc -X 5 -x 127.0.0.1:10808 %h %p'
