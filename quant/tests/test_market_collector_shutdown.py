"""Collector shutdown through real run/session/main paths; private data, no live API."""
import asyncio
import gzip
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from quant.scripts import market_collector as module

# Import/OS scheduling precedes the lifecycle under test. Keep it bounded separately
# from the strict 3/4-second post-signal shutdown assertions below.
STARTUP_TIMEOUT_S = 30


@pytest.fixture
def collector_factory(monkeypatch, tmp_path):
    monkeypatch.setattr(module, 'get_symbol_resolver', lambda: SimpleNamespace(has_symbol=lambda s: False))
    def make(**kwargs):
        return module.WsMarketCollector(symbols=['NVDA'], data_dir=tmp_path / 'market_data',
                                        trades_dir=tmp_path / 'trades', **kwargs)
    return make


class IdleSocket:
    def __init__(self, ready, blocked_send=False):
        self.ready = ready
        self.blocked_send = blocked_send

    async def send(self, _):
        if self.blocked_send:
            self.ready.set()
            await asyncio.Future()

    def __aiter__(self):
        return self

    async def __anext__(self):
        self.ready.set()
        await asyncio.Future()


class Connection:
    def __init__(self, ws):
        self.ws = ws
        self.closed = False

    async def __aenter__(self):
        return self.ws

    async def __aexit__(self, *args):
        self.closed = True


@pytest.mark.parametrize('stage', ['receiving', 'subscribing', 'connecting', 'backoff'])
def test_ws_stop_interrupts_each_wait_and_joins_tasks(collector_factory, monkeypatch, stage):
    async def scenario():
        collector = collector_factory()
        ready = asyncio.Event()
        connection = Connection(IdleSocket(ready, stage == 'subscribing'))
        calls = []
        def connect(*args, **kwargs):
            calls.append(kwargs)
            if stage == 'backoff':
                ready.set()
                raise OSError('offline connection failure')
            if stage == 'connecting':
                class BlockedConnection(Connection):
                    async def __aenter__(self):
                        ready.set()
                        await asyncio.Future()
                return BlockedConnection(connection.ws)
            return connection
        monkeypatch.setattr(module, 'websockets', SimpleNamespace(connect=connect))
        runner = asyncio.create_task(collector.run_async())
        try:
            await asyncio.wait_for(ready.wait(), 1)
            await asyncio.sleep(0.02)
            # This is the pre-fix SIGTERM path; the fixed handler uses request_stop.
            stop = getattr(collector, 'request_stop', lambda: setattr(collector, 'running', False))
            stop()
            await asyncio.wait_for(asyncio.shield(runner), 0.5)
            assert len(calls) == 1
            if stage in ('receiving', 'subscribing'):
                assert connection.closed
            assert not [t for t in asyncio.all_tasks()
                        if t not in (asyncio.current_task(),) and not t.done()]
        finally:
            runner.cancel()
            await asyncio.gather(runner, return_exceptions=True)
    asyncio.run(scenario())


def test_ws_duration_drains_unsampled_book_and_trade(collector_factory, monkeypatch, tmp_path):
    async def scenario():
        collector = collector_factory(interval_s=100)
        class OneMessageSocket(IdleSocket):
            def __init__(self):
                super().__init__(asyncio.Event())
                self.items = iter([
                    {'channel': 'l2Book', 'data': {'coin': 'xyz:NVDA', 'time': 1793000000000,
                     'levels': [[{'px': '100', 'sz': '2'}], [{'px': '101', 'sz': '3'}]]}},
                    {'channel': 'trades', 'data': [{'coin': 'xyz:NVDA', 'time': 1793000000000,
                       'px': '100', 'sz': '2', 'side': 'B', 'tid': 42}]},
                ])
            async def __anext__(self):
                try:
                    return json.dumps(next(self.items))
                except StopIteration:
                    await asyncio.Future()
        connection = Connection(OneMessageSocket())
        monkeypatch.setattr(module, 'websockets', SimpleNamespace(connect=lambda *a, **k: connection))
        await asyncio.wait_for(collector.run_async(duration_s=0.05), 1)
        assert collector.stats['trades_recv'] == 1
        assert collector.stats['trades_written'] == 1
    asyncio.run(scenario())
    files = list(tmp_path.glob('*/*/*.jsonl.gz'))
    assert len(files) == 2
    records = [json.loads(gzip.decompress(f.read_bytes())) for f in files]
    assert {r['data_kind'] for r in records} == {'l2_snapshot', 'trade'}
    assert next(r for r in records if r['data_kind'] == 'trade')['tid'] == 42


def test_writer_close_reports_failed_flush_and_keeps_buffer(tmp_path, monkeypatch):
    writer = module.MarketDataWriter(tmp_path)
    writer.write_record('NVDA', {'tid': 42}, '20261026_10')
    import builtins
    monkeypatch.setattr(builtins, 'open', lambda *a, **k: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError, match='NVDA'):
        writer.close_all()
    assert writer.buffers['NVDA']


def test_budget_stop_wakes_rate_waiter_without_new_request():
    stop = threading.Event()
    budget = module.RequestBudget(limit=2, stop_requested=stop.is_set)
    budget.acquire()
    errors = []
    def acquire():
        try:
            budget.acquire()
        except Exception as exc:
            errors.append(exc)
    waiter = threading.Thread(target=acquire)
    waiter.start()
    stop.set()
    waiter.join(0.5)
    assert not waiter.is_alive()
    assert len(errors) == 1
    assert len(budget.calls) == 1


# A child receives actual OS signals while running the unmodified CLI main().
# Fake transport only replaces public network I/O; writers/locks/handlers are real.
CHILD = r"""
import asyncio, json, socket, sys, time
from types import SimpleNamespace
from quant.scripts import market_collector as m
def blocked(*a, **k): raise AssertionError('network forbidden')
socket.socket.connect = blocked
m.get_symbol_resolver = lambda: SimpleNamespace(has_symbol=lambda s: False)
mode, root = sys.argv[1:3]
engine = 'rest' if mode.startswith('rest') else mode
class WS:
    def __init__(self): self.items = 0
    async def send(self, _): pass
    def __aiter__(self): return self
    async def __anext__(self):
        self.items += 1
        if self.items == 1:
            return json.dumps({'channel':'l2Book','data':{'coin':'xyz:NVDA','time':1793000000000,
                'levels':[[{'px':'100','sz':'2'}],[{'px':'101','sz':'3'}]]}})
        if self.items == 2:
            return json.dumps({'channel':'trades','data':[{'coin':'xyz:NVDA','time':1793000000000,
                'px':'100','sz':'2','side':'B','tid':42}]})
        print('READY', flush=True)
        await asyncio.Future()
class Conn:
    async def __aenter__(self): return WS()
    async def __aexit__(self,*a): pass
m.websockets = SimpleNamespace(connect=lambda *a,**k:Conn())
if mode.startswith('rest'):
    def book(self, symbol, depth_levels):
        if mode == 'rest': print('READY', flush=True)
        time.sleep(0.12)
        return {'bids':[(100,2)], 'asks':[(101,3)], 'time_utc':'2026-10-26 10:00:00'}
    m.HyperliquidClient.get_l2_book = book
    if mode == 'rest-sleep':
        # Inject only observation; production wait and signal handler execute.
        original_wait = m.MarketCollector._wait_interval
        def observed_wait(self, seconds):
            print('READY', flush=True)
            return original_wait(self, seconds)
        m.MarketCollector._wait_interval = observed_wait
sys.argv = ['market_collector', '--engine',engine,'--symbols','NVDA','--interval','30',
            '--data-dir',root+'/market_data','--trades-dir',root+'/trades']
m.main()
print('EXITED', flush=True)
"""


@pytest.mark.parametrize('mode,sig', [('ws', signal.SIGTERM), ('ws', signal.SIGINT),
                                     ('rest', signal.SIGTERM), ('rest-sleep', signal.SIGTERM)])
def test_cli_signal_flushes_and_releases_process_lock(tmp_path, mode, sig):
    env = dict(os.environ, PYTHON_DOTENV_DISABLED='1', PYTHONDONTWRITEBYTECODE='1',
               XNLH_DATA_DIR=str(tmp_path))
    root = Path(__file__).resolve().parents[2]
    env['PYTHONPATH'] = str(root) + ':' + str(root / 'quant')
    proc = subprocess.Popen([sys.executable, '-u', '-c', CHILD, mode, str(tmp_path)],
                            cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    ready = threading.Event()
    output = []
    def reader():
        for line in proc.stdout:
            output.append(line)
            if line.strip() == 'READY':
                ready.set()
    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    try:
        assert ready.wait(STARTUP_TIMEOUT_S), 'child did not reach transport wait'
        started = time.monotonic()
        proc.send_signal(sig)
        proc.wait(timeout=3)
        thread.join(1)
        stderr = proc.stderr.read()
        assert proc.returncode == 0, stderr
        assert time.monotonic() - started < 3
        assert 'EXITED' in ''.join(output)
        files = list(tmp_path.glob('market_data/*/*.jsonl.gz'))
        assert len(files) == 1
        assert len(gzip.decompress(files[0].read_bytes()).splitlines()) == 1
        if mode == 'ws':
            trades = list(tmp_path.glob('trades/*/*.jsonl.gz'))
            assert len(trades) == 1
            assert json.loads(gzip.decompress(trades[0].read_bytes()))['tid'] == 42
        lock = module.acquire_process_lock(tmp_path / 'market_collector.lock')
        lock.close()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate(timeout=2)


def test_ws_cancellation_drains_buffers_and_leaves_no_tasks(collector_factory, monkeypatch, tmp_path):
    async def scenario():
        collector = collector_factory()
        collector.trades_buf['NVDA'].append({'ts': 1793000000000, 'tid': 99})
        ready = asyncio.Event()
        connection = Connection(IdleSocket(ready))
        monkeypatch.setattr(module, 'websockets', SimpleNamespace(connect=lambda *a, **k: connection))
        runner = asyncio.create_task(collector.run_async())
        await asyncio.wait_for(ready.wait(), 1)
        runner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await runner
        assert connection.closed
        assert not [t for t in asyncio.all_tasks() if t != asyncio.current_task() and not t.done()]
    asyncio.run(scenario())
    records = list(tmp_path.glob('trades/*/*.jsonl.gz'))
    assert json.loads(gzip.decompress(records[0].read_bytes()))['tid'] == 99


def test_rest_stop_cancels_queued_fetches_and_drains_inflight(monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setattr(module, 'get_symbol_resolver', lambda: SimpleNamespace(has_symbol=lambda s: False))
    collector = module.MarketCollector(symbols=['NVDA', 'TSLA', 'AMD'], data_dir=tmp_path)
    started = threading.Event()
    release = threading.Event()
    calls = []
    def book(symbol, depth_levels):
        calls.append(symbol)
        started.set()
        assert release.wait(2)
        return {'bids': [(100, 2)], 'asks': [(101, 3)]}
    monkeypatch.setattr(collector.client, 'get_l2_book', book)
    result = []
    with ThreadPoolExecutor(max_workers=1) as executor:
        worker = threading.Thread(target=lambda: result.append(collector.run_cycle(executor, 'unused')))
        worker.start()
        assert started.wait(1)
        collector.request_stop()
        release.set()
        worker.join(1)
        assert not worker.is_alive()
    collector.writer.close_all()
    assert calls == ['xyz:NVDA']
    assert result == [1]
    assert len(list(tmp_path.glob('*/*.jsonl.gz'))) == 1


def test_shutdown_still_attempts_both_writers_after_one_failure(collector_factory, monkeypatch):
    collector = collector_factory()
    attempted = []
    def broken():
        attempted.append('l2')
        raise OSError('disk full')
    monkeypatch.setattr(collector.writer, 'close_all', broken)
    monkeypatch.setattr(collector.trades_writer, 'close_all', lambda: attempted.append('trades'))
    with pytest.raises(OSError, match='disk full'):
        collector._finish_writers()
    assert attempted == ['l2', 'trades']


def test_service_ssh_wait_exceeds_stop_start_and_readiness(monkeypatch):
    from quant.scripts import deploy
    calls = []
    def run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, stdout='done', stderr='')
    monkeypatch.setattr(deploy.subprocess, 'run', run)
    assert deploy.service_action('restart', ['xnlh-market-collector'])
    args, kwargs = calls[0]
    assert args[0] == 'ssh'
    assert args[-1] == 'sudo systemctl restart xnlh-market-collector'
    assert kwargs['timeout'] > 90 + 90 + 30
    assert kwargs.get('shell', False) is False


def test_service_ssh_timeout_preserves_uncertainty_without_retry(monkeypatch, capsys):
    from quant.scripts import deploy
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        raise subprocess.TimeoutExpired(args, kwargs['timeout'], output='stopping collector')
    monkeypatch.setattr(deploy.subprocess, 'run', run)
    assert deploy.service_action('restart', ['xnlh-market-collector']) is False
    assert len(calls) == 1
    assert '核查' in capsys.readouterr().out


def test_final_book_failure_does_not_skip_pending_trades(collector_factory, monkeypatch, tmp_path):
    collector = collector_factory()
    collector.trades_buf['NVDA'].append({'ts': 1793000000000, 'tid': 7})
    def broken():
        raise OSError('book output unavailable')
    monkeypatch.setattr(collector, '_sample_books', broken)
    with pytest.raises(OSError, match='book output unavailable'):
        collector._finish_writers()
    files = list(tmp_path.glob('trades/*/*.jsonl.gz'))
    assert json.loads(gzip.decompress(files[0].read_bytes()))['tid'] == 7


def test_trade_retry_does_not_transfer_accepted_prefix_twice(collector_factory, monkeypatch):
    collector = collector_factory()
    collector.trades_buf['NVDA'] = [{'ts': 1793000000000, 'tid': i} for i in (1, 2)]
    original = collector.trades_writer.write_record
    def write(symbol, record, hour):
        if record['tid'] == 2:
            raise OSError('second record failed')
        original(symbol, record, hour)
    monkeypatch.setattr(collector.trades_writer, 'write_record', write)
    with pytest.raises(OSError):
        collector._drain_trades()
    assert [r['tid'] for r in collector.trades_buf['NVDA']] == [2]
    assert len(collector.trades_writer.buffers['NVDA']) == 1
    monkeypatch.setattr(collector.trades_writer, 'write_record', original)
    collector._finish_writers()
    assert collector.stats['trades_written'] == 2


def test_rest_main_handler_does_not_enter_event_set(monkeypatch, tmp_path):
    collector = module.MarketCollector(symbols=['NVDA'], data_dir=tmp_path)
    def forbidden(*args):
        raise AssertionError('signal path must not acquire Event/Condition locks')
    monkeypatch.setattr(threading.Event, 'set', forbidden)
    collector.request_stop()
    assert collector.running is False


REAL_WS_CHILD = r"""
import asyncio, json, signal, socket, sys
from pathlib import Path
from types import SimpleNamespace
import websockets
from quant.scripts import market_collector as m
root = Path(sys.argv[1])
m.get_symbol_resolver = lambda: SimpleNamespace(has_symbol=lambda s: False)
original_connect = socket.socket.connect
def local_only(self, address):
    if self.family in (socket.AF_INET, socket.AF_INET6):
        assert address[0] in ('127.0.0.1','::1'), address
    return original_connect(self, address)
socket.socket.connect = local_only
async def main():
    lock = m.acquire_process_lock(root / 'market_collector.lock')
    collector = m.WsMarketCollector(symbols=['NVDA'], interval_s=30,
        data_dir=root/'market_data', trades_dir=root/'trades')
    async def peer(ws):
        await ws.recv()
        await ws.recv()
        await ws.send(json.dumps({'channel':'l2Book','data':{'coin':'xyz:NVDA','time':1793000000000,
            'levels':[[{'px':'100','sz':'2'}],[{'px':'101','sz':'3'}]]}}))
        await ws.send(json.dumps({'channel':'trades','data':[{'coin':'xyz:NVDA','time':1793000000000,
            'px':'100','sz':'2','side':'B','tid':42}]}))
        await ws.wait_closed()
        print('PEER_CLOSED', flush=True)
    try:
        async with websockets.serve(peer, '127.0.0.1', 0) as server:
            collector.WS_URL = 'ws://127.0.0.1:'+str(server.sockets[0].getsockname()[1])
            signal.signal(signal.SIGTERM, lambda *args: collector.request_stop())
            task = asyncio.create_task(collector.run_async())
            while collector.stats['trades_recv'] < 1:
                await asyncio.sleep(0.005)
            print('READY', flush=True)
            await task
    finally:
        lock.close()
asyncio.run(main())
"""
def test_real_loopback_ws_sigterm_closes_transport_and_flushes(tmp_path):
    root = Path(__file__).resolve().parents[2]
    env = dict(os.environ, PYTHON_DOTENV_DISABLED='1', PYTHONDONTWRITEBYTECODE='1',
               XNLH_DATA_DIR=str(tmp_path), PYTHONPATH=str(root)+':'+str(root/'quant'))
    proc = subprocess.Popen([sys.executable,'-u','-c',REAL_WS_CHILD,str(tmp_path)],
                            cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    output = []
    ready = threading.Event()
    def read():
        for line in proc.stdout:
            output.append(line)
            if line.strip() == 'READY': ready.set()
    thread = threading.Thread(target=read,daemon=True)
    thread.start()
    try:
        assert ready.wait(STARTUP_TIMEOUT_S)
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=4)
        thread.join(1)
        assert proc.returncode == 0, proc.stderr.read()
        assert 'PEER_CLOSED' in ''.join(output)
        assert len(list(tmp_path.glob('market_data/*/*.jsonl.gz'))) == 1
        files = list(tmp_path.glob('trades/*/*.jsonl.gz'))
        assert json.loads(gzip.decompress(files[0].read_bytes()))['tid'] == 42
        lock = module.acquire_process_lock(tmp_path/'market_collector.lock')
        lock.close()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_slow_child_start_keeps_strict_post_signal_shutdown_bound(tmp_path, monkeypatch):
    """A six-second preparation delay must not consume the three-second stop budget."""
    monkeypatch.setattr(sys.modules[__name__], 'CHILD',
                        'import time; time.sleep(6)\n' + CHILD)
    test_cli_signal_flushes_and_releases_process_lock(tmp_path, 'rest-sleep', signal.SIGTERM)
