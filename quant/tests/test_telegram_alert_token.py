"""Python alerts go through xnlh-ops notify; a failure is reported and never raises."""
import os
import stat
import sys

import pytest

from quant.core import alert as module
from quant.core.alert import TelegramAlert


def fake_ops(tmp_path, monkeypatch, body):
    if os.name == 'nt':
        # Windows CreateProcess cannot execute #!/bin/sh scripts; wrap equivalent behavior via Python .cmd.
        helper = tmp_path / 'fake_ops_impl.py'
        helper.write_text(
            "import sys, time\n"
            f"cmd = {body!r}\n"
            "data = sys.stdin.buffer.read()\n"
            "if 'sleep 30' in cmd:\n"
            "    time.sleep(30)\n"
            "elif 'HTTP 401' in cmd:\n"
            "    print('[WARN] telegram rejected: HTTP 401', flush=True)\n"
            "    raise SystemExit(1)\n"
            "else:\n"
            "    import pathlib\n"
            "    arg_idx = cmd.find('> ') + 2\n"
            "    out = cmd.rsplit('> ', 1)[1].strip()\n"
            "    if '.arg' in cmd:\n"
            "        arg_out = cmd.split('> ', 1)[1].split(';')[0].strip()\n"
            "        pathlib.Path(arg_out).write_text(sys.argv[1] + '\\n', encoding='utf-8')\n"
            "    pathlib.Path(out).write_bytes(data)\n",
            encoding='utf-8',
        )
        path = tmp_path / 'xnlh-ops.cmd'
        path.write_text(f'@echo off\n"{sys.executable}" "{helper}" %*\n', encoding='utf-8')
        monkeypatch.setattr(module, '_OPS', path)
        return path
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
