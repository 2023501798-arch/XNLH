"""Emergency control: only a real ack or a real stopped state counts as done."""
import importlib.util
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'quant/scripts'))
spec = importlib.util.spec_from_file_location('xnlh_control', ROOT / 'quant/scripts/control.py')
control = importlib.util.module_from_spec(spec)
spec.loader.exec_module(control)
NOW = datetime(2026, 11, 7, 3, 0, tzinfo=timezone.utc)


class FakeServer:
    """A real sqlite file behind the same run() the real link uses."""

    def __init__(self, path, ack_after=None, fail_write=False, link_dies_after_write=False):
        self.path, self.ack_after, self.fail_write = path, ack_after, fail_write
        self.link_dies = link_dies_after_write
        self.commands, self.reads = [], 0

    def run(self, command, timeout=90, stdin_text=None):
        self.commands.append(command)
        if stdin_text is not None:
            if self.fail_write:
                return SimpleNamespace(returncode=1, stdout='', stderr='database is locked')
            with sqlite3.connect(self.path) as db:
                db.executescript(stdin_text.replace('.timeout 5000\n', ''))
            return SimpleNamespace(returncode=0, stdout='', stderr='')
        if self.link_dies:
            raise control.LinkDown('gone')
        self.reads += 1
        with sqlite3.connect(self.path) as db:
            request = json.loads(db.execute(
                "SELECT value FROM shadow_state WHERE key='breaker_control_request'").fetchone()[0])
        adopted = self.ack_after is not None and self.reads >= self.ack_after
        return SimpleNamespace(returncode=0, stdout=(request['id'] + '\n') if adopted else 'older-id\n', stderr='')


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = tmp_path / 'ledger.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT)')
        db.execute("INSERT INTO shadow_state VALUES ('peak_equity', '805.65')")
    monkeypatch.setattr(control, 'ACK_GAP_S', 0)
    return path


def stored_request(path):
    with sqlite3.connect(path) as db:
        return json.loads(db.execute("SELECT value FROM shadow_state WHERE key='breaker_control_request'").fetchone()[0])


def test_the_engine_gets_the_fields_it_reads(ledger):
    assert control.submit(FakeServer(ledger, ack_after=1), 'trip', 'manual', NOW) == 0
    request = stored_request(ledger)
    assert set(request) == {'id', 'action', 'reason'}
    assert request['action'] == 'trip' and request['reason'] == 'manual' and request['id'].endswith('-trip')


@pytest.mark.parametrize('reason', ["it's bad", '双引号 " 和 ; DROP TABLE shadow_state; --', '换行\n第二行', "'); DELETE FROM shadow_state; --"])
def test_a_reason_cannot_break_out_of_the_statement(ledger, reason):
    assert control.submit(FakeServer(ledger, ack_after=1), 'resume_review', reason, NOW) == 0
    assert stored_request(ledger)['reason'] == reason
    with sqlite3.connect(ledger) as db:
        assert db.execute("SELECT value FROM shadow_state WHERE key='peak_equity'").fetchone()[0] == '805.65'


def test_adopted_on_a_later_poll(ledger):
    server = FakeServer(ledger, ack_after=4)
    assert control.submit(server, 'trip', 'x', NOW) == 0
    assert server.reads == 4


def test_an_older_ack_is_not_adoption(ledger, capsys):
    server = FakeServer(ledger, ack_after=None)
    assert control.submit(server, 'trip', 'x', NOW) == 2
    assert server.reads == control.ACK_POLLS
    assert 'UNCONFIRMED' in capsys.readouterr().out


def test_a_failed_write_never_reads_the_ack(ledger):
    server = FakeServer(ledger, ack_after=1, fail_write=True)
    assert control.submit(server, 'trip', 'x', NOW) == 1
    assert server.reads == 0


def test_a_link_lost_after_writing_is_unconfirmed_not_failed(ledger, capsys):
    assert control.submit(FakeServer(ledger, link_dies_after_write=True), 'trip', 'x', NOW) == 2
    assert 'UNCONFIRMED' in capsys.readouterr().out


@pytest.mark.parametrize('state,code', [('inactive\n', 0), ('failed\n', 0), ('active\n', 1), ('deactivating\n', 1), ('', 1)])
def test_halt_reports_the_real_state(state, code):
    class Halting:
        def run(self, command, timeout=90, stdin_text=None):
            assert 'systemctl stop xnlh-real.service' in command and 'is-active' in command
            return SimpleNamespace(returncode=0, stdout=state, stderr='')
    assert control.halt(Halting()) == code


@pytest.mark.parametrize('argv', [['trip', '--reason', 'x'], ['untrip'], ['halt'], ['resume-review', '--reason', 'x']])
def test_writes_need_confirm_and_touch_nothing_without_it(argv, monkeypatch):
    def forbidden():
        raise AssertionError('connected without --confirm')
    monkeypatch.setattr(control, 'Server', forbidden)
    assert control.main(argv) == 1


@pytest.mark.parametrize('argv', [['trip', '--confirm'], ['resume-review', '--confirm'], ['trip', '--reason', '   ', '--confirm']])
def test_a_reason_is_required(argv, monkeypatch):
    def forbidden():
        raise AssertionError('connected without a reason')
    monkeypatch.setattr(control, 'Server', forbidden)
    assert control.main(argv) == 1


def test_resume_review_sends_the_action_the_engine_matches(ledger, monkeypatch):
    monkeypatch.setattr(control, 'Server', lambda: FakeServer(ledger, ack_after=1))
    assert control.main(['resume-review', '--reason', '复盘结论', '--confirm']) == 0
    assert stored_request(ledger)['action'] == 'resume_review'


def test_no_link_is_reported(monkeypatch, capsys):
    def down():
        raise control.LinkDown('both ports dead')
    monkeypatch.setattr(control, 'Server', down)
    assert control.main(['halt', '--confirm']) == 1
    assert control.main(['trip', '--reason', 'x', '--confirm']) == 2
    assert 'both ports dead' in capsys.readouterr().out


def test_status_fails_when_the_engine_is_not_active(monkeypatch):
    class Stopped:
        def run(self, command, timeout=90, stdin_text=None):
            return SimpleNamespace(returncode=0, stdout='inactive\nNRestarts=0\n', stderr='')
    assert control.status(Stopped()) == 1


def test_the_comparison_tool_cannot_reach_production():
    source = (ROOT / 'quant/scripts/compare_trades.py').read_text(encoding='utf-8')
    assert 'ssh' not in source.lower() and '/opt/xnlh' not in source
    assert "'--live-db', required=True" in source
