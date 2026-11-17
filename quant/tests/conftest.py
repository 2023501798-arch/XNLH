"""pytest 全局引导。

验收复核 note (2026-08-22): 单文件运行 (pytest quant/tests/xxx.py, 从仓库根)
时 sys.path 没有 quant/, import trading 报 ModuleNotFoundError。
此处统一把 quant/ 插入 path, 所有测试单文件可跑。
"""
import os
import sys
import tempfile

# Tests import modules that initialize SQLite tables. Isolate before collection,
# not in a fixture (fixtures run after those module-level side effects).
_TEST_DATA = tempfile.TemporaryDirectory(prefix='xnlh-pytest-')
os.environ['XNLH_DATA_DIR'] = _TEST_DATA.name
os.environ['PYTHON_DOTENV_DISABLED'] = '1'
for _name in ('HL_AGENT_PRIVATE_KEY', 'HL_MASTER_ADDRESS', 'HL_ACCOUNT_ADDRESS',
              'TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID', 'TG_BOT_TOKEN', 'TG_CHAT_ID'):
    os.environ.pop(_name, None)

QUANT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT_DIR = os.path.dirname(QUANT_DIR)
for _directory in (_ROOT_DIR, QUANT_DIR):
    if _directory not in sys.path:
        sys.path.insert(0, _directory)


import pytest


@pytest.fixture(autouse=True)
def _no_live_network(monkeypatch):
    """A missed mock must never submit an order or contact a live service."""
    import socket
    import requests

    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex

    def _is_loopback(sock, address):
        return (sock.family in (socket.AF_INET, socket.AF_INET6)
                and isinstance(address, tuple) and address
                and address[0] in ('127.0.0.1', '::1'))

    def guard_connect(self, address, *args, **kwargs):
        # Windows asyncio.ProactorEventLoop._make_self_pipe uses socketpair() over 127.0.0.1 loopback.
        if _is_loopback(self, address):
            return orig_connect(self, address, *args, **kwargs)
        raise AssertionError('Live network access is forbidden in quant/tests')

    def guard_connect_ex(self, address, *args, **kwargs):
        if _is_loopback(self, address):
            return orig_connect_ex(self, address, *args, **kwargs)
        raise AssertionError('Live network access is forbidden in quant/tests')

    def blocked(*args, **kwargs):
        raise AssertionError('Live network access is forbidden in quant/tests')

    monkeypatch.setattr(socket.socket, 'connect', guard_connect)
    monkeypatch.setattr(socket.socket, 'connect_ex', guard_connect_ex)
    monkeypatch.setattr(requests.sessions.Session, 'request', blocked)
