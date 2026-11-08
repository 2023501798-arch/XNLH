"""Python alerts go through xnlh-ops notify; a failure is reported and never raises."""
import stat

import pytest

from quant.core import alert as module
from quant.core.alert import TelegramAlert


def fake_ops(tmp_path, monkeypatch, body):
    path = tmp_path / 'xnlh-ops'
    path.write_text(f'#!/bin/sh\n{body}\n', encoding='utf-8')
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(module, '_OPS', path)
    return path


def test_the_message_reaches_notify_on_stdin(tmp_path, monkeypatch):
    out = tmp_path / 'seen'
    fake_ops(tmp_path, monkeypatch, f'echo "$1" > {out}.arg; cat > {out}')
    assert TelegramAlert().send('🔄 换池完成 <b>x</b>') is True
    assert (tmp_path / 'seen.arg').read_text(encoding='utf-8').strip() == 'notify'
    assert out.read_text(encoding='utf-8') == '🔄 换池完成 <b>x</b>'


def test_a_refused_send_is_false_and_says_why(tmp_path, monkeypatch, capsys):
    fake_ops(tmp_path, monkeypatch, 'cat > /dev/null; echo "[WARN] telegram rejected: HTTP 401"; exit 1')
    assert TelegramAlert().send('x') is False
    assert 'HTTP 401' in capsys.readouterr().out


def test_a_missing_binary_is_false_not_an_exception(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(module, '_OPS', tmp_path / 'absent')
    assert TelegramAlert().send('x') is False
    assert 'FileNotFoundError' in capsys.readouterr().out


def test_a_hung_binary_is_false_not_an_exception(tmp_path, monkeypatch, capsys):
    fake_ops(tmp_path, monkeypatch, 'exec sleep 30')
    monkeypatch.setattr(module, '_TIMEOUT_S', 0.2)
    assert TelegramAlert().send('x') is False
    assert 'TimeoutExpired' in capsys.readouterr().out


@pytest.mark.parametrize('text', ['a < b & c', '<script>'])
def test_error_escapes_what_it_quotes(tmp_path, monkeypatch, text):
    out = tmp_path / 'seen'
    fake_ops(tmp_path, monkeypatch, f'cat > {out}')
    assert TelegramAlert().error(text) is True
    sent = out.read_text(encoding='utf-8')
    assert text not in sent and '系统异常报警' in sent
