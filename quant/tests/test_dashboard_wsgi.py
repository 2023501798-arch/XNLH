"""Real production entrypoint, dedicated bind env, bounded HTTP and credential refusal."""
from concurrent.futures import ThreadPoolExecutor
import base64
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import urllib.error

import pytest


ROOT = Path(__file__).resolve().parents[2]
_CONNECT = socket.socket.connect


@pytest.mark.skipif(os.name == 'nt', reason='gunicorn requires POSIX fcntl and only runs on Linux')
def test_real_wsgi_private_env_http_and_restart(tmp_path, monkeypatch):
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    def private_connect(sock, address):
        assert address == ('127.0.0.1', port), 'Only this test server is permitted'
        return _CONNECT(sock, address)
    monkeypatch.setattr(socket.socket, 'connect', private_connect)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    env_file = tmp_path / '.env.dashboard'
    env_file.write_text(f'DASHBOARD_HOST=127.0.0.1\nDASHBOARD_PORT={port}\nDASHBOARD_USER=fixture\nDASHBOARD_PASS=fixture-pass\n')
    env = {k: v for k,v in os.environ.items() if not k.startswith(('DASHBOARD_', 'HL_', 'BINANCE_', 'OKX_', 'TELEGRAM_', 'API_SECRET', 'XNLH_TESTNET_'))}
    env.update(DASHBOARD_ENV_FILE=str(env_file), XNLH_DATA_DIR=str(tmp_path / 'absent'), PYTHON_DOTENV_DISABLED='0', PYTHONDONTWRITEBYTECODE='1', TZ='UTC')
    cmd = [sys.executable, '-m', 'gunicorn', '--config', str(ROOT/'quant/dashboard/gunicorn.conf.py'), 'dashboard.app:create_production_app()']
    def request(path, auth=True):
        req = urllib.request.Request(f'http://127.0.0.1:{port}' + path)
        if auth:
            req.add_header('Authorization', 'Basic ' + base64.b64encode(b'fixture:fixture-pass').decode())
        try:
            with opener.open(req, timeout=3) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
    for attempt in range(2):
        with (tmp_path/f'server-{attempt}.log').open('w') as log:
            p = subprocess.Popen(cmd, cwd=ROOT/'quant', env=env, stdout=log, stderr=log, start_new_session=True)
            try:
                deadline = time.monotonic()+25
                while True:
                    assert p.poll() is None, (tmp_path/f'server-{attempt}.log').read_text()
                    try:
                        assert request('/api/overview', auth=False) == 401
                        break
                    except (OSError, AssertionError):
                        if time.monotonic() > deadline:
                            raise
                        time.sleep(.1)
                with ThreadPoolExecutor(max_workers=8) as pool:
                    assert list(pool.map(lambda _: request('/api/overview'), range(16))) == [200]*16
                assert request('/api/stream') == 404
                assert not (tmp_path/'absent').exists()
            finally:
                os.killpg(p.pid, signal.SIGTERM)
                p.wait(timeout=15)
    env['HL_AGENT_PRIVATE_KEY'] = 'fixture-not-a-key'
    refused = subprocess.run(cmd, cwd=ROOT/'quant', env=env, capture_output=True, text=True, timeout=25)
    assert refused.returncode != 0
    assert 'trading credentials present' in refused.stderr
